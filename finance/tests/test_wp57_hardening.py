"""WP-5.7 (W16) — regression tests for the finance money-trail audits.

The W16 audit of the six named ERP hardening areas found the services already
correct; these tests lock the exact behaviours the audit relied on so a future
refactor cannot reintroduce float drift, an off-by-one aging bucket, a duplicate
ledger post or a second receivable.

Covers:

* Decimal rounding — service writes quantise to 2 dp and repeated settlements
  leave the per-type ledger totals unchanged;
* aging bucket boundaries — 0/30/31/90/91 land in the same bucket for both AR
  and AP, and bucket counts/amounts always sum to the open total;
* payroll duplicates — the same month run twice creates no new rows, and
  process / mark-paid replays post exactly one ``PAYROLL`` entry;
* invoice totals — 0.01 line values stay exact through the derived total and
  issuance produces exactly one receivable; PAID/VOID cannot be re-issued.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.api import aging_payload
from finance.models import (
    Employee,
    FinanceType,
    Invoice,
    InvoiceStatus,
    LedgerEntry,
    PayStatus,
    Payable,
    PayrollRun,
    PayrollStatus,
    Receivable,
)
from finance.services import (
    create_invoice,
    issue_invoice,
    mark_paid,
    mark_payroll_paid,
    post_ledger,
    process_payroll_run,
    record_receipt,
)
from support.models import Customer
from supplychain.models import Supplier


class DecimalRoundingTests(RoleTestCase):
    """Audit 1 — no float leakage and stable totals across repeated posts."""

    def setUp(self):
        super().setUp()
        self.today = date(2027, 3, 15)
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            company="Rahim Traders",
            email="rahim@example.com",
            since=date(2025, 1, 1),
        )
        self.supplier = Supplier.objects.create(name="Shenzhen LED Co")

    def test_ledger_amount_quantises_half_up_and_rejects_float(self):
        entry = post_ledger(
            FinanceType.RENT,
            Decimal("10.005"),
            self.today,
            "Rent with sub-paisa input",
        )
        self.assertEqual(entry.amount, Decimal("10.01"))
        self.assertEqual(entry.amount.as_tuple().exponent, -2)

        with self.assertRaises(TypeError):
            post_ledger(
                FinanceType.RENT, 10.01, self.today, "float must never post"
            )
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_invoice_and_receipt_entry_points_reject_float_amounts(self):
        with self.assertRaises(TypeError):
            create_invoice(
                self.customer,
                [("Float line", 1, 1.50)],
                issued_on=self.today,
                due_on=self.today + timedelta(days=30),
            )
        with self.assertRaises(TypeError):
            create_invoice(
                self.customer,
                [("Exact line", 1, Decimal("1.00"))],
                tax=1.50,
                issued_on=self.today,
                due_on=self.today + timedelta(days=30),
            )

        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("5.00"),
            due_date=self.today,
        )
        with self.assertRaises(TypeError):
            record_receipt(receivable.pk, 1.50)

        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertFalse(receivable.ledger_entries.exists())

    def test_repeated_settlements_do_not_change_per_type_totals(self):
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("100.01"),
            due_date=self.today,
        )
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("200.02"),
            due_date=self.today,
        )
        employee = Employee.objects.create(
            name="Md. Jasim Uddin",
            designation="Accounts Officer",
            basic_salary=Decimal("300.03"),
            joined_on=date(2021, 2, 1),
        )
        run = PayrollRun.objects.create(
            employee=employee,
            period_month=3,
            period_year=2027,
            gross=Decimal("300.03"),
            deduction=Decimal("0.00"),
        )

        mark_paid(payable_id=payable.pk)
        mark_paid(receivable_id=receivable.pk)
        process_payroll_run(run.pk)
        mark_payroll_paid(run.pk)

        def totals():
            return {
                finance_type: LedgerEntry.objects.filter(
                    type=finance_type
                ).aggregate(total=Sum("amount"))["total"]
                for finance_type in (
                    FinanceType.PURCHASE_PAYMENT,
                    FinanceType.SALES_RECEIPT,
                    FinanceType.PAYROLL,
                )
            }

        before = totals()
        self.assertEqual(
            before,
            {
                FinanceType.PURCHASE_PAYMENT: Decimal("100.01"),
                FinanceType.SALES_RECEIPT: Decimal("200.02"),
                FinanceType.PAYROLL: Decimal("300.03"),
            },
        )

        # Replay every settlement path twice; the totals must not move.
        mark_paid(payable_id=payable.pk)
        mark_paid(receivable_id=receivable.pk)
        process_payroll_run(run.pk)
        mark_payroll_paid(run.pk)

        self.assertEqual(totals(), before)
        self.assertEqual(LedgerEntry.objects.count(), 3)


class AgingBoundaryTests(RoleTestCase):
    """Audit 2 — 0/30/31/90/91 boundaries and bucket sums for AR and AP."""

    def setUp(self):
        super().setUp()
        self.today = date(2027, 3, 15)
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            email="rahim@example.com",
            since=date(2025, 1, 1),
        )
        self.supplier = Supplier.objects.create(name="Shenzhen LED Co")

    def _items(self, offsets=(0, 30, 31, 60, 61, 90, 91)):
        expected_count = {key: 0 for key in ("0-30", "31-60", "61-90", "90+")}
        expected_amount = {key: Decimal("0.00") for key in expected_count}
        expected_total = Decimal("0.00")

        for index, days in enumerate(offsets):
            amount = Decimal("10.01") + Decimal(index) / Decimal("100")
            due = self.today - timedelta(days=days)
            Payable.objects.create(
                supplier=self.supplier, amount=amount, due_date=due
            )
            Receivable.objects.create(
                customer=self.customer, amount=amount, due_date=due
            )
            key = (
                "0-30"
                if days <= 30
                else "31-60"
                if days <= 60
                else "61-90"
                if days <= 90
                else "90+"
            )
            expected_count[key] += 1
            expected_amount[key] += amount
            expected_total += amount

        # A settled item must never land in a bucket.
        Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("999.99"),
            due_date=self.today - timedelta(days=91),
            status=PayStatus.PAID,
        )
        Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("999.99"),
            due_date=self.today - timedelta(days=91),
            status=PayStatus.PAID,
        )
        return expected_count, expected_amount, expected_total

    def test_bucket_boundaries_and_sums_match_for_payables_and_receivables(self):
        expected_count, expected_amount, expected_total = self._items()

        for kind in ("payable", "receivable"):
            with self.subTest(kind=kind):
                payload = aging_payload(kind, as_of=self.today)
                counts = {
                    bucket["key"]: bucket["count"]
                    for bucket in payload["buckets"]
                }
                amounts = {
                    bucket["key"]: bucket["amount"]
                    for bucket in payload["buckets"]
                }

                self.assertEqual(counts, expected_count)
                self.assertEqual(amounts, expected_amount)
                self.assertEqual(
                    sum(bucket["count"] for bucket in payload["buckets"]),
                    payload["total"]["count"],
                )
                self.assertEqual(
                    sum(
                        (bucket["amount"] for bucket in payload["buckets"]),
                        Decimal("0.00"),
                    ),
                    payload["total"]["amount"],
                )
                self.assertEqual(payload["total"]["count"], 7)
                self.assertEqual(payload["total"]["amount"], expected_total)


class PayrollDuplicateTests(RoleTestCase):
    """Audit 4 — monthly bulk runs skip, and process/mark-paid stay one-shot."""

    def setUp(self):
        super().setUp()
        self.login_as("HR_FINANCE")
        self.today = timezone.localdate()
        for index in (1, 2):
            Employee.objects.create(
                name=f"Employee {index:02d}",
                designation="Accounts Officer",
                basic_salary=Decimal("25000.01"),
                joined_on=date(2024, 1, 15),
            )

    def _bulk_run(self):
        return self.client.post(
            reverse("finance:payroll_list"),
            {
                "action": "run_payroll",
                "month": self.today.month,
                "year": self.today.year,
            },
        )

    def test_bulk_twice_then_process_and_mark_paid_twice_post_one_entry(self):
        self._bulk_run()
        first_count = PayrollRun.objects.count()
        self.assertEqual(first_count, 2)

        response = self._bulk_run()
        self.assertEqual(response.status_code, 200)  # form error, not a 500
        self.assertContains(response, "already have a payroll run")
        self.assertEqual(PayrollRun.objects.count(), first_count)

        run = PayrollRun.objects.order_by("pk").first()
        url = reverse("finance:payroll_process", args=[run.pk])

        self.client.post(url, {"action": "process"})
        self.client.post(url, {"action": "process"})
        run.refresh_from_db()
        self.assertEqual(run.status, PayrollStatus.PROCESSED)
        entries = LedgerEntry.objects.filter(payroll_run=run)
        self.assertEqual(entries.count(), 1)
        self.assertEqual(entries.get().amount, run.net)
        posted = entries.get().amount

        self.client.post(url, {"action": "mark_paid"})
        self.client.post(url, {"action": "mark_paid"})
        run.refresh_from_db()
        self.assertEqual(run.status, PayrollStatus.PAID)
        self.assertEqual(entries.count(), 1)
        self.assertEqual(entries.get().amount, posted)
        self.assertEqual(
            LedgerEntry.objects.filter(type=FinanceType.PAYROLL).aggregate(
                total=Sum("amount")
            )["total"],
            posted,
        )


class InvoicePaiseTests(RoleTestCase):
    """Audit 5 — 0.01 line values, one receivable, PAID/VOID guards."""

    def setUp(self):
        super().setUp()
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            email="rahim@example.com",
            since=date(2025, 1, 1),
        )

    def test_paise_totals_issue_once_and_paid_void_are_guarded(self):
        invoice = create_invoice(
            self.customer,
            [
                ("LED panel 40W", 3, Decimal("10.01")),
                ("Installation", 1, Decimal("0.01")),
            ],
            tax=Decimal("0.05"),
            issued_on=date(2027, 3, 1),
            due_on=date(2027, 3, 31),
        )

        self.assertEqual(invoice.subtotal, Decimal("30.04"))
        self.assertEqual(invoice.tax, Decimal("0.05"))
        self.assertEqual(invoice.total, Decimal("30.09"))
        self.assertEqual(
            [line.line_total for line in invoice.lines.order_by("id")],
            [Decimal("30.03"), Decimal("0.01")],
        )
        self.assertIsInstance(invoice.total, Decimal)

        receivable = issue_invoice(invoice.pk)
        issued_again = issue_invoice(invoice.pk)
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(issued_again.pk, receivable.pk)
        self.assertEqual(receivable.amount, Decimal("30.09"))
        self.assertEqual(invoice.lines.count(), 2)

        paid = create_invoice(
            self.customer,
            [("Paid line", 1, Decimal("0.01"))],
            issued_on=date(2027, 3, 2),
            due_on=date(2027, 4, 1),
            status=InvoiceStatus.PAID,
        )
        void = create_invoice(
            self.customer,
            [("Void line", 1, Decimal("0.01"))],
            issued_on=date(2027, 3, 3),
            due_on=date(2027, 4, 2),
            status=InvoiceStatus.VOID,
        )
        for guarded in (paid, void):
            with self.subTest(status=guarded.status):
                with self.assertRaises(ValidationError):
                    issue_invoice(guarded.pk)

        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(
            Invoice.objects.filter(status=InvoiceStatus.SENT).count(), 1
        )