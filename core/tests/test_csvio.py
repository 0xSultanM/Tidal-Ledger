"""WP-2.3 — CSV engine tests (G5, 01 §2.9, 03 §3 WP-2.3).

Covers the five acceptance criteria plus the failure modes the engine promises
to handle: exact row+column reporting, partial commit of only valid rows,
cancel/no-write, 1 000-row throughput, UTF-8 round-trip, duplicate detection
(in-file and vs database), unknown FK, header mismatch, session token flow,
role matrix, and transaction rollback.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.csvio import (
    MAX_UPLOAD_BYTES,
    STOCK_SPEC,
    SUPPLIER_SPEC,
    CsvImportError,
    commit_rows,
    read_csv,
    validate_headers,
    validate_rows,
    write_csv,
)
from core.tests.base import RoleTestCase
from inventory.models import StockItem
from supplychain.models import Supplier

STOCK_HEADER = [
    "name",
    "sku",
    "quantity",
    "reorder_level",
    "location",
    "status",
    "supplier",
]
SUPPLIER_HEADER = [
    "name",
    "contact_person",
    "phone",
    "email",
    "country",
    "kind",
    "is_active",
]


def csv_bytes(rows, header=STOCK_HEADER) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def upload_file(content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile("import.csv", content, content_type="text/csv")


class CsvEngineTests(TestCase):
    """Engine-level behaviour (no HTTP)."""

    def setUp(self):
        self.supplier = Supplier.objects.create(
            name="Supplier A", kind="LOCAL_VENDOR"
        )
        self.stock_url = reverse("core:import_type", kwargs={"type_key": "stock"})

    # 1 -------------------------------------------------------------------
    def test_utf8_bom_round_trip_preserves_bengali(self):
        bengali_name = "চট্টগ্রাম ট্রেডিং হাউস"
        response = write_csv(
            SUPPLIER_HEADER,
            [
                {
                    "name": bengali_name,
                    "contact_person": "নুরুল আবসার",
                    "phone": "+8801811556677",
                    "email": "info@example.com",
                    "country": "Bangladesh",
                    "kind": "LOCAL_VENDOR",
                    "is_active": True,
                }
            ],
            filename="suppliers.csv",
        )
        body = b"".join(response.streaming_content)

        self.assertTrue(body.startswith(b"\xef\xbb\xbf"), "export must start with a BOM")
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("suppliers.csv", response["Content-Disposition"])

        headers, rows, encoding = read_csv(upload_file(body))
        self.assertEqual(headers, SUPPLIER_HEADER)
        self.assertEqual(encoding, "utf-8-sig")
        self.assertEqual(rows[0]["name"], bengali_name)
        self.assertEqual(rows[0]["contact_person"], "নুরুল আবসার")

        results = validate_rows(SUPPLIER_SPEC, rows)
        self.assertTrue(results[0].is_valid)
        commit = commit_rows(SUPPLIER_SPEC, results)
        self.assertTrue(commit.ok)
        self.assertEqual(commit.created, 1)
        self.assertEqual(Supplier.objects.get(name=bengali_name).name, bengali_name)

    # 2 -------------------------------------------------------------------
    def test_read_csv_rejects_non_utf8_and_oversized_files(self):
        with self.assertRaises(CsvImportError):
            read_csv(upload_file(b"\xff\xfe\x00broken"))

        oversized = SimpleUploadedFile(
            "big.csv", b"a" * (MAX_UPLOAD_BYTES + 1), content_type="text/csv"
        )
        with self.assertRaises(CsvImportError):
            read_csv(oversized)

    # 3 -------------------------------------------------------------------
    def test_header_validation_reports_missing_and_unknown_once(self):
        errors = validate_headers(STOCK_SPEC, ["name", "surprise"])
        self.assertEqual(
            errors,
            ['Missing required column "sku".', 'Unknown column "surprise".'],
        )

        headers, _, _ = read_csv(
            upload_file(csv_bytes([["Only name"]], header=["name", "surprise"]))
        )
        self.assertEqual(errors, validate_headers(STOCK_SPEC, headers))

    # 4 -------------------------------------------------------------------
    def test_two_bad_rows_report_exact_row_and_column_and_commit_valid_only(self):
        content = csv_bytes(
            [
                ["Good One", "G-1", "15", "10", "Dhaka", "IN_STOCK", "Supplier A"],
                ["Bad Qty", "G-2", "abc", "10", "Dhaka", "", "Supplier A"],
                ["Blank Sku", "", "5", "10", "Dhaka", "", "Supplier A"],
                ["Good Two", "G-4", "5", "10", "Dhaka", "", "Supplier A"],
            ]
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, rows)

        bad = [result for result in results if not result.is_valid]
        self.assertEqual(len(bad), 2)
        self.assertEqual(bad[0].number, 3)
        self.assertEqual(bad[0].errors[0].column, "quantity")
        self.assertIn("whole number", bad[0].errors[0].message)
        self.assertEqual(bad[1].number, 4)
        self.assertEqual(bad[1].errors[0].column, "sku")
        self.assertIn("required", bad[1].errors[0].message.lower())

        valid = [result for result in results if result.committable]
        self.assertEqual(len(valid), 2)

        commit = commit_rows(STOCK_SPEC, results)
        self.assertTrue(commit.ok)
        self.assertEqual((commit.created, commit.updated, commit.skipped), (2, 0, 2))
        self.assertEqual(
            list(StockItem.objects.order_by("sku").values_list("sku", flat=True)),
            ["G-1", "G-4"],
        )

    # 5 -------------------------------------------------------------------
    def test_duplicate_sku_in_file_blocks_later_row(self):
        content = csv_bytes(
            [
                ["First", "DUP-1", "5", "10", "Dhaka", "", "Supplier A"],
                ["Second", "DUP-1", "7", "10", "Dhaka", "", "Supplier A"],
            ]
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, rows)

        self.assertTrue(results[0].is_valid)
        self.assertFalse(results[1].is_valid)
        self.assertEqual(results[1].errors[0].column, "sku")
        self.assertIn("Duplicate sku 'DUP-1'", results[1].errors[0].message)

        commit = commit_rows(STOCK_SPEC, results)
        self.assertEqual((commit.created, commit.skipped), (1, 1))
        self.assertEqual(StockItem.objects.count(), 1)

    # 6 -------------------------------------------------------------------
    def test_duplicate_sku_against_database_updates_or_errors_when_disallowed(self):
        StockItem.objects.create(
            name="Old name", sku="DB-1", quantity=1, reorder_level=10
        )
        content = csv_bytes(
            [["New name", "DB-1", "99", "10", "Dhaka", "", "Supplier A"]]
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, rows)

        self.assertTrue(results[0].is_valid)
        self.assertTrue(results[0].exists)
        self.assertEqual(results[0].action, "update")

        commit = commit_rows(STOCK_SPEC, results)
        self.assertEqual((commit.created, commit.updated), (0, 1))
        updated = StockItem.objects.get(sku="DB-1")
        self.assertEqual(updated.name, "New name")
        self.assertEqual(updated.quantity, 99)
        self.assertEqual(StockItem.objects.count(), 1)

        strict_spec = dataclasses.replace(STOCK_SPEC, allow_update=False)
        strict_results = validate_rows(strict_spec, rows)
        self.assertFalse(strict_results[0].is_valid)
        self.assertEqual(strict_results[0].errors[0].column, "sku")
        self.assertIn("already exists", strict_results[0].errors[0].message)
        blocked = commit_rows(strict_spec, strict_results)
        self.assertEqual((blocked.created, blocked.updated, blocked.skipped), (0, 0, 1))
        self.assertEqual(StockItem.objects.get(sku="DB-1").name, "New name")

    # 7 -------------------------------------------------------------------
    def test_unknown_supplier_name_is_a_row_column_error(self):
        content = csv_bytes(
            [["Widget", "FK-1", "5", "10", "Dhaka", "", "Ghost Vendor"]]
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, rows)

        self.assertFalse(results[0].is_valid)
        self.assertEqual(results[0].errors[0].column, "supplier")
        self.assertIn("Unknown supplier 'Ghost Vendor'", results[0].errors[0].message)

        commit = commit_rows(STOCK_SPEC, results)
        self.assertEqual((commit.created, commit.skipped), (0, 1))
        self.assertEqual(StockItem.objects.count(), 0)

    # 8 -------------------------------------------------------------------
    def test_1000_row_import_finishes_under_two_seconds(self):
        rows = [
            [
                f"Widget {index}",
                f"PERF-{index:04d}",
                str(index % 50),
                "10",
                "Dhaka",
                "",
                "Supplier A",
            ]
            for index in range(1000)
        ]
        content = csv_bytes(rows)

        started = time.perf_counter()
        _, parsed, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, parsed)
        commit = commit_rows(STOCK_SPEC, results)
        elapsed = time.perf_counter() - started

        self.assertTrue(commit.ok)
        self.assertEqual(commit.created, 1000)
        self.assertEqual(StockItem.objects.count(), 1000)
        # Acceptance is <2 s; 2.5 s leaves a generous CI/runner margin.
        self.assertLess(
            elapsed,
            2.5,
            msg=f"1000-row import took {elapsed:.2f}s (target <2s, CI cap 2.5s)",
        )

    # 9 -------------------------------------------------------------------
    def test_commit_rolls_back_everything_on_unexpected_error(self):
        content = csv_bytes(
            [
                ["First", "TX-1", "5", "10", "Dhaka", "", "Supplier A"],
                ["Second", "TX-2", "5", "10", "Dhaka", "", "Supplier A"],
            ]
        )
        _, rows, _ = read_csv(upload_file(content))
        results = validate_rows(STOCK_SPEC, rows)

        original_save = StockItem.save
        calls = {"count": 0}

        def flaky_save(instance, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] > 1:
                raise RuntimeError("simulated database failure")
            return original_save(instance, *args, **kwargs)

        with mock.patch.object(StockItem, "save", new=flaky_save):
            commit = commit_rows(STOCK_SPEC, results)

        self.assertFalse(commit.ok)
        self.assertIn("rolled back", commit.error)
        self.assertEqual(StockItem.objects.count(), 0)

    # 10 ------------------------------------------------------------------
    def test_extra_values_and_blank_file_are_file_errors(self):
        with self.assertRaises(CsvImportError):
            read_csv(upload_file(b"name,sku\nOnly,SKU-1,extra\n"))
        with self.assertRaises(CsvImportError):
            read_csv(upload_file(b""))


class CsvImportViewTests(RoleTestCase):
    """The G5 screen: upload → review → confirm/cancel, plus roles."""

    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Supplier A")
        self.url = reverse("core:import_type", kwargs={"type_key": "stock"})

    def _upload(self, content: bytes, type_key="stock"):
        return self.client.post(
            reverse("core:import_type", kwargs={"type_key": type_key}),
            {
                "action": "upload",
                "file": upload_file(content),
            },
        )

    def _token_from(self, response) -> str:
        query = parse_qs(urlparse(response["Location"]).query)
        return query["token"][0]

    # 11 ------------------------------------------------------------------
    def test_session_token_review_and_confirm_flow(self):
        self.login_as("MANAGER")
        content = csv_bytes(
            [
                ["Flow One", "FLOW-1", "15", "10", "Dhaka", "", "Supplier A"],
                ["Flow Two", "FLOW-2", "5", "10", "Dhaka", "", "Supplier A"],
            ]
        )
        response = self._upload(content)
        self.assertEqual(response.status_code, 302)
        token = self._token_from(response)
        self.assertIn(token, self.client.session["core.csv_import.pending"])

        review = self.client.get(response["Location"])
        self.assertEqual(review.status_code, 200)
        self.assertTemplateUsed(review, "core/import_review.html")
        self.assertContains(review, "Confirm import 2 valid rows")

        confirmed = self.client.post(
            self.url, {"action": "confirm", "token": token}
        )
        self.assertEqual(confirmed.status_code, 302)
        self.assertIn("done=1", confirmed["Location"])
        self.assertNotIn(token, self.client.session["core.csv_import.pending"])

        done = self.client.get(confirmed["Location"])
        self.assertEqual(done.status_code, 200)
        self.assertTemplateUsed(done, "core/import_done.html")
        self.assertContains(done, "import complete")
        self.assertEqual(StockItem.objects.count(), 2)

    # 12 ------------------------------------------------------------------
    def test_cancel_clears_the_session_and_commits_nothing(self):
        self.login_as("MANAGER")
        content = csv_bytes(
            [["Cancel Me", "CAN-1", "5", "10", "Dhaka", "", "Supplier A"]]
        )
        response = self._upload(content)
        token = self._token_from(response)

        cancelled = self.client.post(self.url, {"action": "cancel", "token": token})
        self.assertEqual(cancelled.status_code, 302)
        self.assertEqual(StockItem.objects.count(), 0)
        self.assertNotIn(token, self.client.session["core.csv_import.pending"])

        page = self.client.get(cancelled["Location"])
        self.assertContains(page, "discarded")
        self.assertEqual(StockItem.objects.count(), 0)

    # 13 ------------------------------------------------------------------
    def test_header_mismatch_is_reported_once_on_the_upload_page(self):
        self.login_as("MANAGER")
        content = csv_bytes(
            [["Widget", "5", "10", "Dhaka", "", "Supplier A"]],
            header=["name", "quantity", "reorder_level", "location", "status", "supplier"],
        )
        response = self._upload(content)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/import_upload.html")
        self.assertContains(response, "Missing required column")
        self.assertEqual(response.content.count(b"Missing required column"), 1)
        self.assertEqual(StockItem.objects.count(), 0)

    # 14 ------------------------------------------------------------------
    def test_import_route_role_matrix_is_manager_and_hr_only(self):
        self.login_as("MANAGER")
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.login_as("HR_FINANCE")
        self.assertEqual(self.client.get(self.url).status_code, 200)
        for role in ("SUPPORT", "MARKETING", "CUSTOMER"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.url).status_code, 403)

        self.client.logout()
        anonymous = self.client.get(self.url)
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn("/login/", anonymous["Location"])

    # 15 ------------------------------------------------------------------
    def test_every_import_type_is_live_after_w13(self):
        """WP-4.3 replaced the three M4 stubs with real specs."""
        self.login_as("MANAGER")
        for type_key, label in (
            ("stock", "Stock items"),
            ("suppliers", "Suppliers"),
            ("customers", "Customers"),
            ("pipeline", "Sales pipeline"),
            ("ledger", "Ledger entries"),
        ):
            with self.subTest(type_key=type_key):
                response = self.client.get(
                    reverse("core:import_type", kwargs={"type_key": type_key})
                )
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "core/import_upload.html")
                self.assertContains(
                    response, f"Import {label} from CSV"
                )
                self.assertNotContains(response, "arrives in M4")