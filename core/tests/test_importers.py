"""WP-4.3 — CSV importers wired to all five modules (03 §3 WP-4.3).

Acceptance coverage:

1. each of the five importers passes a dry-run + commit with its own sample file;
2. duplicate SKU / email / composite keys update instead of duplicating;
3. a header typo is a clear per-column error, never a 500;
4. 1 000 rows finish in < 2 s;
5. per-app shortcut routes are MANAGER + HR_FINANCE only (inventory keeps the
   frozen W1 ``stock_import`` gate, which is MANAGER-only).
"""

from __future__ import annotations

import csv
import io
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import Role
from core.csvio import commit_rows, read_csv, validate_headers, validate_rows
from core.importers import (
    CUSTOMER_SPEC,
    IMPORT_SPECS,
    get_spec,
)
from core.tests.base import RoleTestCase
from finance.models import LedgerEntry
from inventory.models import StockItem
from sales.models import SalesOpportunity
from support.models import Customer
from supplychain.models import Supplier

DATA_DIR = Path(settings.BASE_DIR) / "data" / "csv"

SAMPLE_SPECS = (
    ("stock.csv", "stock"),
    ("suppliers.csv", "suppliers"),
    ("customers.csv", "customers"),
    ("pipeline.csv", "pipeline"),
    ("ledger.csv", "ledger"),
)


def sample_path(filename: str) -> Path:
    return DATA_DIR / filename


def upload_file(content: bytes, name: str = "import.csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="text/csv")


def csv_bytes(header, rows) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def load_sample(spec, filename: str):
    """Read a shipped sample and return its validated rows (dry run)."""
    headers, rows, _ = read_csv(upload_file(sample_path(filename).read_bytes(), filename))
    assert validate_headers(spec, headers) == [], f"header drift in {filename}"
    return validate_rows(spec, rows)


class SeedMixin:
    """Reference rows that the sample CSVs point at (natural keys)."""

    supplier_names = (
        "Shenzhen Guanghua Electronics Co.",
        "Guangzhou Textile Group",
        "Chattogram Trading House",
    )
    customer_emails = (
        ("Md. Rafiqul Islam", "rafiq@rahmantraders.com.bd", date(2019, 3, 12)),
        ("Nusrat Jahan", "nusrat@nusratfashion.bd", date(2021, 7, 5)),
        ("Abdul Karim", "karim@ctgsteelmart.com.bd", date(2018, 11, 20)),
    )

    def seed_suppliers(self):
        return [
            Supplier.objects.create(name=name)
            for name in self.supplier_names
        ]

    def seed_customers(self):
        return [
            Customer.objects.create(name=name, email=email, since=since)
            for name, email, since in self.customer_emails
        ]

    def seed_owners(self):
        from accounts.models import User

        return [
            User.objects.create_user(
                email="marketing1@b2bdemo.com.bd",
                name="Marketing One",
                password="testpass123",
                role=Role.MARKETING,
            ),
            User.objects.create_user(
                email="marketing2@b2bdemo.com.bd",
                name="Marketing Two",
                password="testpass123",
                role=Role.MARKETING,
            ),
        ]


class RegistryTests(SimpleTestCase):
    def test_all_five_modules_are_live(self):
        self.assertEqual(
            set(IMPORT_SPECS),
            {"stock", "suppliers", "customers", "pipeline", "ledger"},
        )
        for key, spec in IMPORT_SPECS.items():
            with self.subTest(key=key):
                self.assertEqual(spec.key, key)
                self.assertTrue(spec.available)
                self.assertIs(get_spec(key), spec)
        self.assertIsNone(get_spec("ghosts"))

    def test_every_sample_header_matches_its_spec_exactly(self):
        """Every CSV header is either required or optional — nothing unknown."""
        for filename, type_key in SAMPLE_SPECS:
            with self.subTest(file=filename):
                spec = get_spec(type_key)
                with sample_path(filename).open(encoding="utf-8", newline="") as fh:
                    headers = next(csv.reader(fh))
                self.assertEqual(validate_headers(spec, headers), [])
                documented = set(spec.required_columns) | set(spec.optional_columns)
                self.assertTrue(set(headers) <= documented)


class SampleImportTests(SeedMixin, TestCase):
    def test_stock_sample_dry_run_then_commit(self):
        self.seed_suppliers()
        results = load_sample(get_spec("stock"), "stock.csv")

        self.assertTrue(all(result.is_valid for result in results))
        self.assertEqual(StockItem.objects.count(), 0)  # dry run writes nothing

        commit = commit_rows(get_spec("stock"), results)
        self.assertTrue(commit.ok)
        self.assertEqual((commit.created, commit.updated), (3, 0))
        self.assertEqual(
            set(StockItem.objects.values_list("sku", flat=True)),
            {"EG-001", "TX-001", "HM-001"},
        )

    def test_duplicate_sku_updates_the_existing_item(self):
        self.seed_suppliers()
        StockItem.objects.create(name="Old panel", sku="EG-001", quantity=1)

        results = load_sample(get_spec("stock"), "stock.csv")
        target = next(r for r in results if r.data.get("sku") == "EG-001")
        self.assertTrue(target.exists)
        self.assertEqual(target.action, "update")

        commit = commit_rows(get_spec("stock"), results)
        self.assertEqual((commit.created, commit.updated), (2, 1))
        self.assertEqual(StockItem.objects.count(), 3)
        self.assertEqual(StockItem.objects.get(sku="EG-001").name, "LED Panel Light 40W")

    def test_suppliers_sample_commit_and_name_upsert(self):
        spec = get_spec("suppliers")
        first = load_sample(spec, "suppliers.csv")
        self.assertTrue(all(result.is_valid for result in first))
        self.assertEqual(commit_rows(spec, first).created, 3)

        again = load_sample(spec, "suppliers.csv")
        self.assertTrue(all(result.exists for result in again))
        commit = commit_rows(spec, again)
        self.assertEqual((commit.created, commit.updated), (0, 3))
        self.assertEqual(Supplier.objects.count(), 3)

    def test_customers_sample_commit_and_email_upsert(self):
        spec = get_spec("customers")
        first = load_sample(spec, "customers.csv")
        self.assertTrue(all(result.is_valid for result in first))
        self.assertEqual(commit_rows(spec, first).created, 3)

        Customer.objects.filter(email="rafiq@rahmantraders.com.bd").update(
            name="Stale name", company=""
        )
        again = load_sample(spec, "customers.csv")
        target = next(
            r for r in again if r.data.get("email") == "rafiq@rahmantraders.com.bd"
        )
        self.assertTrue(target.exists)
        self.assertEqual(target.action, "update")

        commit = commit_rows(spec, again)
        self.assertEqual((commit.created, commit.updated), (0, 3))
        self.assertEqual(Customer.objects.count(), 3)
        self.assertEqual(
            Customer.objects.get(email="rafiq@rahmantraders.com.bd").name,
            "Md. Rafiqul Islam",
        )

    def test_pipeline_sample_commit_and_composite_upsert(self):
        self.seed_customers()
        self.seed_owners()
        spec = get_spec("pipeline")

        first = load_sample(spec, "pipeline.csv")
        self.assertTrue(all(result.is_valid for result in first))
        self.assertEqual(commit_rows(spec, first).created, 3)
        self.assertEqual(SalesOpportunity.objects.count(), 3)

        again = load_sample(spec, "pipeline.csv")
        self.assertTrue(all(result.exists for result in again))
        commit = commit_rows(spec, again)
        self.assertEqual((commit.created, commit.updated), (0, 3))
        self.assertEqual(SalesOpportunity.objects.count(), 3)

        # Same title for a different customer is a different deal.
        header = [
            "customer",
            "title",
            "amount",
            "stage",
            "expected_close_date",
            "owner",
            "closed_at",
            "lost_reason",
        ]
        content = csv_bytes(
            header,
            [
                ["rafiq@rahmantraders.com.bd", "Shared title", "1000.00", "", "2027-03-01", "", "", ""],
                ["karim@ctgsteelmart.com.bd", "Shared title", "2000.00", "", "2027-03-02", "", "", ""],
            ],
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(spec, rows)
        self.assertTrue(all(result.is_valid for result in results))
        self.assertEqual(commit_rows(spec, results).created, 2)
        self.assertEqual(SalesOpportunity.objects.filter(title="Shared title").count(), 2)

    def test_ledger_sample_commit_and_composite_upsert(self):
        spec = get_spec("ledger")
        first = load_sample(spec, "ledger.csv")
        self.assertTrue(all(result.is_valid for result in first))
        self.assertEqual(commit_rows(spec, first).created, 3)

        again = load_sample(spec, "ledger.csv")
        self.assertTrue(all(result.exists for result in again))
        commit = commit_rows(spec, again)
        self.assertEqual((commit.created, commit.updated), (0, 3))
        self.assertEqual(LedgerEntry.objects.count(), 3)

    def test_ledger_traceability_columns_must_stay_blank(self):
        header = [
            "type",
            "amount",
            "date",
            "description",
            "counterparty",
            "payable",
            "receivable",
            "payroll_run",
        ]
        content = csv_bytes(
            header,
            [["SALES_RECEIPT", "100.00", "2027-02-03", "Cash", "Buyer", "1", "", ""]],
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(get_spec("ledger"), rows)

        self.assertFalse(results[0].is_valid)
        self.assertEqual(results[0].errors[0].column, "payable")
        self.assertIn("blank", results[0].errors[0].message)
        self.assertEqual(commit_rows(get_spec("ledger"), results).created, 0)


class RowErrorTests(SeedMixin, TestCase):
    def test_unknown_enum_values_are_row_errors(self):
        header = ["name", "sku", "quantity", "reorder_level", "location", "status", "supplier"]
        content = csv_bytes(
            header,
            [["Widget", "BAD-1", "5", "10", "Dhaka", "BANANA", ""]],
        )
        _, rows, _ = read_csv(upload_file(content))
        stock_results = validate_rows(get_spec("stock"), rows)

        self.assertFalse(stock_results[0].is_valid)
        self.assertEqual(stock_results[0].errors[0].column, "status")
        self.assertIn("is not valid", stock_results[0].errors[0].message)

        ledger_header = [
            "type",
            "amount",
            "date",
            "description",
            "counterparty",
            "payable",
            "receivable",
            "payroll_run",
        ]
        content = csv_bytes(
            ledger_header,
            [["FREE_MONEY", "100.00", "2027-02-03", "Cash", "", "", "", ""]],
        )
        _, rows, _ = read_csv(upload_file(content))
        ledger_results = validate_rows(get_spec("ledger"), rows)
        self.assertFalse(ledger_results[0].is_valid)
        self.assertEqual(ledger_results[0].errors[0].column, "type")

    def test_unknown_customer_and_owner_are_row_errors(self):
        self.seed_customers()
        header = [
            "customer",
            "title",
            "amount",
            "stage",
            "expected_close_date",
            "owner",
            "closed_at",
            "lost_reason",
        ]
        content = csv_bytes(
            header,
            [["ghost@nowhere.bd", "Deal", "500.00", "CONTACTED", "2027-03-01", "ghost@staff.bd", "", ""]],
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(get_spec("pipeline"), rows)

        self.assertFalse(results[0].is_valid)
        columns = {error.column: error.message for error in results[0].errors}
        self.assertIn("customer", columns)
        self.assertIn("Unknown customer", columns["customer"])
        self.assertIn("owner", columns)
        self.assertIn("Unknown user", columns["owner"])

    def test_bengali_names_round_trip(self):
        header = ["name", "company", "email", "phone", "area", "since", "notes"]
        content = csv_bytes(
            header,
            [
                [
                    "চট্টগ্রাম ট্রেডিং হাউস",
                    "চট্টগ্রাম ট্রেডিং",
                    "ctg@example.com.bd",
                    "+8801811556677",
                    "চট্টগ্রাম",
                    "2020-01-05",
                    "বাংলা নোট পরীক্ষা",
                ]
            ],
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(CUSTOMER_SPEC, rows)
        self.assertTrue(results[0].is_valid)
        self.assertEqual(commit_rows(CUSTOMER_SPEC, results).created, 1)

        customer = Customer.objects.get(email="ctg@example.com.bd")
        self.assertEqual(customer.name, "চট্টগ্রাম ট্রেডিং হাউস")
        self.assertEqual(customer.notes, "বাংলা নোট পরীক্ষা")


class ThroughputTests(SeedMixin, TestCase):
    def test_1000_customer_rows_import_under_two_seconds(self):
        header = ["name", "email", "since", "company"]
        rows = [
            [f"Customer {index}", f"buyer{index}@example.com", "2024-01-01", "Co"]
            for index in range(1000)
        ]
        content = csv_bytes(header, rows)

        started = time.perf_counter()
        _, parsed, _ = read_csv(upload_file(content))
        results = validate_rows(CUSTOMER_SPEC, parsed)
        commit = commit_rows(CUSTOMER_SPEC, results)
        elapsed = time.perf_counter() - started

        self.assertTrue(commit.ok)
        self.assertEqual(commit.created, 1000)
        self.assertLess(elapsed, 2.0, f"1000 rows took {elapsed:.2f}s")
        self.assertEqual(Customer.objects.count(), 1000)


class ImportViewTests(SeedMixin, RoleTestCase):
    def test_customers_upload_review_confirm_flow(self):
        self.login_as("MANAGER")
        url = reverse("core:import_type", kwargs={"type_key": "customers"})
        response = self.client.post(
            url,
            {
                "action": "upload",
                "file": upload_file(sample_path("customers.csv").read_bytes()),
            },
        )
        self.assertEqual(response.status_code, 302)
        token = parse_qs(urlparse(response["Location"]).query)["token"][0]

        review = self.client.get(response["Location"])
        self.assertEqual(review.status_code, 200)
        self.assertTemplateUsed(review, "core/import_review.html")
        self.assertContains(review, "Confirm import 3 valid rows")
        self.assertEqual(Customer.objects.count(), 0)

        confirmed = self.client.post(url, {"action": "confirm", "token": token})
        self.assertIn("done=1", confirmed["Location"])
        self.assertEqual(Customer.objects.count(), 3)

    def test_header_typo_is_a_column_error_not_a_500(self):
        self.login_as("MANAGER")
        url = reverse("core:import_type", kwargs={"type_key": "stock"})
        header = [
            "name",
            "skuu",
            "quantity",
            "reorder_level",
            "location",
            "status",
            "supplier",
        ]
        content = csv_bytes(header, [["Widget", "TYPO-1", "5", "10", "Dhaka", "", ""]])
        response = self.client.post(
            url, {"action": "upload", "file": upload_file(content)}
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/import_upload.html")
        self.assertContains(response, "Unknown column")
        self.assertContains(response, "skuu")
        self.assertContains(response, "Missing required column")
        self.assertContains(response, "sku")
        self.assertEqual(StockItem.objects.count(), 0)


class WrapperRouteTests(RoleTestCase):
    shortcuts = (
        ("inventory:stock_import", "stock"),
        ("supplychain:supplier_import", "suppliers"),
        ("support:customer_import", "customers"),
        ("sales:pipeline_import", "pipeline"),
        ("finance:ledger_import", "ledger"),
    )

    def test_each_shortcut_renders_the_shared_engine(self):
        self.login_as("MANAGER")
        for url_name, type_key in self.shortcuts:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "core/import_upload.html")
                self.assertContains(response, f"/import/{type_key}/")
                self.assertNotContains(response, "arrives in M4")

    def test_new_shortcuts_are_manager_and_hr_only(self):
        for url_name in (
            "supplychain:supplier_import",
            "support:customer_import",
            "sales:pipeline_import",
            "finance:ledger_import",
        ):
            url = reverse(url_name)
            with self.subTest(url_name=url_name):
                for role in ("MANAGER", "HR_FINANCE"):
                    self.login_as(role)
                    self.assertEqual(self.client.get(url).status_code, 200)
                for role in ("SUPPORT", "MARKETING", "CUSTOMER"):
                    self.login_as(role)
                    self.assertEqual(self.client.get(url).status_code, 403)
                self.client.logout()
                anonymous = self.client.get(url)
                self.assertEqual(anonymous.status_code, 302)
                self.assertIn("/login/", anonymous["Location"])

    def test_inventory_shortcut_keeps_the_frozen_manager_only_gate(self):
        """`stock_import` is MANAGER-only in core.gating (frozen this wave).

        HR_FINANCE still imports stock through the canonical /import/stock/.
        """
        url = reverse("inventory:stock_import")
        self.login_as("MANAGER")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.login_as("HR_FINANCE")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login_as("HR_FINANCE")
        self.assertEqual(
            self.client.get(
                reverse("core:import_type", kwargs={"type_key": "stock"})
            ).status_code,
            200,
        )
        for role in ("SUPPORT", "MARKETING", "CUSTOMER"):
            self.login_as(role)
            self.assertEqual(self.client.get(url).status_code, 403)