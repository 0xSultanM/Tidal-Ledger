"""WP-0.6 tests: the seed command contract and the CSV data contract.

These tests deliberately avoid the ORM — WP-0.6 ships no models beyond
``accounts.User`` and must stay runnable on the W1 skeleton. They pin the
deterministic seed, the scale-specific plan, and the CSV headers that later
importers (WP-4.3) will consume.
"""

import csv
import io
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase

DATA_DIR = Path(settings.BASE_DIR) / "data" / "csv"
SPEC_PATH = Path(settings.BASE_DIR) / "planning" / "04-demo-data-spec.md"

# Exact 01 §4 field names, in declaration order. Keep in lock-step with
# planning/04-demo-data-spec.md §6.
EXPECTED_HEADERS = {
    "stock.csv": [
        "name",
        "sku",
        "quantity",
        "reorder_level",
        "location",
        "status",
        "supplier",
    ],
    "suppliers.csv": [
        "name",
        "contact_person",
        "phone",
        "email",
        "country",
        "kind",
        "is_active",
    ],
    "customers.csv": [
        "name",
        "company",
        "email",
        "phone",
        "area",
        "since",
        "notes",
    ],
    "ledger.csv": [
        "type",
        "amount",
        "date",
        "description",
        "counterparty",
        "payable",
        "receivable",
        "payroll_run",
    ],
    "pipeline.csv": [
        "customer",
        "title",
        "amount",
        "stage",
        "expected_close_date",
        "owner",
        "closed_at",
        "lost_reason",
    ],
}


def _run_seed(*args):
    out = io.StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


class SeedCommandTests(SimpleTestCase):
    def test_minimal_dry_run_prints_deterministic_plan(self):
        output = _run_seed("--scale", "minimal", "--dry-run")

        self.assertIn("seed=20260347", output)
        self.assertIn("scale=minimal", output)
        self.assertIn("DRY RUN", output)
        self.assertIn("random.Random(20260347)", output)
        self.assertIn("accounts.User", output)
        self.assertIn("support.Ticket", output)
        self.assertIn("total rows", output)
        # 240 = the minimal column of planning/04-demo-data-spec.md §3.
        self.assertIn("240", output)

    def test_demo_is_the_default_scale(self):
        output = _run_seed("--dry-run")

        self.assertIn("scale=demo", output)
        self.assertIn("support.Customer", output)
        self.assertIn("automation.FestivalEvent", output)
        # 1488 = the demo column of planning/04-demo-data-spec.md §3 (the
        # 8 staff, 5 customer logins and the CSV-owner alias).
        self.assertIn("1488", output)

    def test_plan_is_identical_across_runs(self):
        first = _run_seed("--scale", "demo", "--dry-run")
        second = _run_seed("--scale", "demo", "--dry-run")

        self.assertEqual(first, second)

    def test_reset_is_a_guarded_noop(self):
        output = _run_seed("--reset", "--scale", "minimal", "--dry-run")

        self.assertIn("reset=on", output)
        self.assertIn("guarded no-op", output)
        self.assertIn("0 rows deleted", output)


class CsvContractTests(SimpleTestCase):
    def test_every_csv_header_matches_the_spec_declared_columns(self):
        spec_text = SPEC_PATH.read_text(encoding="utf-8")

        for filename, expected in EXPECTED_HEADERS.items():
            with self.subTest(file=filename):
                path = DATA_DIR / filename
                self.assertTrue(path.is_file(), msg=f"missing {path}")

                raw = path.read_bytes()
                self.assertFalse(
                    raw.startswith(b"\xef\xbb\xbf"),
                    msg=f"{filename} must be UTF-8 without BOM",
                )

                with path.open(encoding="utf-8", newline="") as handle:
                    rows = list(csv.reader(handle))

                self.assertEqual(rows[0], expected)
                self.assertEqual(
                    len(rows),
                    4,
                    msg=f"{filename} must hold header + 3 sample rows",
                )
                for row in rows[1:]:
                    self.assertEqual(
                        len(row),
                        len(expected),
                        msg=f"{filename} row has the wrong cell count: {row}",
                    )

                # The spec is the human-readable contract: it declares the
                # same header line that the CSV ships.
                self.assertIn(",".join(expected), spec_text)

    def test_csv_amounts_are_plain_numeric_bdt(self):
        for filename in EXPECTED_HEADERS:
            with self.subTest(file=filename):
                text = (DATA_DIR / filename).read_text(encoding="utf-8")
                self.assertNotIn("৳", text)


class DemoDataSpecTests(SimpleTestCase):
    def test_spec_exists_and_pins_the_seed_and_conventions(self):
        self.assertTrue(SPEC_PATH.is_file(), msg=f"missing {SPEC_PATH}")

        spec = SPEC_PATH.read_text(encoding="utf-8")
        for required in (
            "20260347",
            "random.Random",
            "SEED_ANCHOR",
            "2027-02-17",
            "Asia/Dhaka",
            "--scale minimal",
            "--scale demo",
        ):
            with self.subTest(required=required):
                self.assertIn(required, spec)

    def test_spec_declares_every_volume_model(self):
        spec = SPEC_PATH.read_text(encoding="utf-8")
        for model in (
            "accounts.User",
            "inventory.StockItem",
            "supplychain.Supplier",
            "finance.LedgerEntry",
            "sales.SalesOpportunity",
            "automation.FestivalEvent",
            "support.Ticket",
            "finance.Invoice",
        ):
            with self.subTest(model=model):
                self.assertIn(model, spec)