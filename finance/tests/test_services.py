"""Service-level tests for finance (WP-1.8).

Covers the money-trail rules: one ledger entry per business event, status
transitions, Decimal paise math, invoice→receivable issuance, payroll net pay,
budget actuals and the cash-flow bucket split.
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.test import TestCase

from accounts.models import User
from finance.models import (
    Budget,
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
    budget_spent,
    cashflow_series,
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


class FinanceServiceTestCase(TestCase):
    def setUp(self):
        self.today = date(2027, 3, 15)
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            company="Rahim Traders",
            email="rahim@example.com",
            since=date(2025, 1, 1),
        )
        self.supplier = Supplier.objects.create(name="Shenzhen LED Co")
        self.user = User.objects.create_user(
            email="finance@example.com",
            name="Farzana Akter",
            password="Demo12345!",
            role=User.Role.HR_FINANCE,
        )
        self.employee = Employee.objects.create(
            name="Md. Jasim Uddin",
            designation="Accounts Officer",
            basic_salary=Decimal("42000.00"),
            joined_on=date(2021, 2, 1),
        )

    # -- ledger ---------------------------------------------------------

    def test_post_ledger_stores_decimal_and_rejects_multiple_links(self):
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("100.00"),
            due_date=self.today,
        )
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("100.00"),
            due_date=self.today,
        )
        entry = post_ledger(
            FinanceType.RENT,
            Decimal("10.01"),
            self.today,
            "March office rent",
            counterparty="Landlord",
            user=self.user,
        )
        self.assertIsInstance(entry.amount, Decimal)
        self.assertEqual(entry.amount, Decimal("10.01"))
        self.assertEqual(entry.counterparty, "Landlord")
        self.assertEqual(entry.user, self.user)

        with self.assertRaises(ValidationError):
            post_ledger(
                FinanceType.MISC_EXPENSE,
                Decimal("5.00"),
                self.today,
                "bad one-of",
                payable=payable,
                receivable=receivable,
            )
        with self.assertRaises(TypeError):
            post_ledger(FinanceType.RENT, 10.01, self.today, "float is a bug")

    # -- payable / receivable ------------------------------------------

    def test_mark_paid_payable_posts_one_entry_and_is_idempotent(self):
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("1500.01"),
            due_date=self.today,
        )
        entry = mark_paid(payable_id=payable.pk, user=self.user)
        payable.refresh_from_db()

        self.assertEqual(payable.status, PayStatus.PAID)
        self.assertEqual(entry.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(entry.amount, Decimal("1500.01"))
        self.assertEqual(entry.payable_id, payable.pk)
        self.assertEqual(entry.counterparty, "Shenzhen LED Co")
        self.assertEqual(
            LedgerEntry.objects.filter(payable=payable).count(), 1
        )

        retry = mark_paid(payable_id=payable.pk, user=self.user)
        self.assertEqual(retry.pk, entry.pk)
        self.assertEqual(
            LedgerEntry.objects.filter(payable=payable).count(), 1
        )

    def test_mark_paid_receivable_posts_one_sales_receipt(self):
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("300.02"),
            due_date=self.today,
        )
        entry = mark_paid(receivable_id=receivable.pk, user=self.user)
        receivable.refresh_from_db()

        self.assertEqual(receivable.status, PayStatus.PAID)
        self.assertEqual(entry.type, FinanceType.SALES_RECEIPT)
        self.assertEqual(entry.amount, Decimal("300.02"))
        self.assertEqual(entry.receivable_id, receivable.pk)

        mark_paid(receivable_id=receivable.pk, user=self.user)
        self.assertEqual(receivable.ledger_entries.count(), 1)

    def test_record_receipt_transitions_partial_then_paid(self):
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("1000.00"),
            due_date=self.today,
        )
        first = record_receipt(receivable.pk, Decimal("400.01"), user=self.user)
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.PARTIAL)
        self.assertEqual(first.amount, Decimal("400.01"))

        second = record_receipt(receivable.pk, Decimal("599.99"), user=self.user)
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.PAID)
        self.assertEqual(second.amount, Decimal("599.99"))
        self.assertEqual(
            receivable.ledger_entries.filter(type=FinanceType.SALES_RECEIPT)
            .aggregate(total=Sum("amount"))["total"],
            Decimal("1000.00"),
        )

    def test_record_receipt_rejects_overpayment_and_paid_item(self):
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("100.00"),
            due_date=self.today,
        )
        with self.assertRaises(ValidationError):
            record_receipt(receivable.pk, Decimal("100.01"))

        record_receipt(receivable.pk, Decimal("100.00"))
        with self.assertRaises(ValidationError):
            record_receipt(receivable.pk, Decimal("1.00"))
        self.assertEqual(receivable.ledger_entries.count(), 1)

    # -- invoices -------------------------------------------------------

    def _invoice(self, **overrides):
        number = overrides.pop("number", f"INV-TEST-{Invoice.objects.count() + 1}")
        values = {
            "customer": self.customer,
            "issued_on": date(2027, 3, 1),
            "due_on": date(2027, 3, 31),
            "subtotal": Decimal("1000.01"),
            "tax": Decimal("50.00"),
        }
        values.update(overrides)
        return Invoice.objects.create(number=number, **values)

    def test_issue_invoice_creates_exactly_one_receivable(self):
        invoice = self._invoice()
        receivable = issue_invoice(invoice.pk, user=self.user)
        invoice.refresh_from_db()

        self.assertEqual(invoice.status, InvoiceStatus.SENT)
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(receivable.amount, Decimal("1050.01"))
        self.assertEqual(receivable.due_date, invoice.due_on)
        self.assertEqual(receivable.customer, self.customer)

        again = issue_invoice(invoice.pk, user=self.user)
        self.assertEqual(again.pk, receivable.pk)
        self.assertEqual(Receivable.objects.count(), 1)

    def test_issue_invoice_blocked_when_paid_or_void(self):
        paid = self._invoice(status=InvoiceStatus.PAID)
        with self.assertRaises(ValidationError):
            issue_invoice(paid.pk)

        void = self._invoice(
            status=InvoiceStatus.VOID,
            number="INV-TEST-VOID",
        )
        with self.assertRaises(ValidationError):
            issue_invoice(void.pk)
        self.assertEqual(Receivable.objects.count(), 0)

    def test_create_invoice_computes_decimal_totals(self):
        invoice = create_invoice(
            self.customer,
            [
                ("LED panel 40W", 3, Decimal("10.01")),
                {"description": "Installation", "quantity": 1, "unit_price": "5.99"},
            ],
            tax=Decimal("2.50"),
            issued_on=date(2027, 3, 1),
            due_on=date(2027, 3, 31),
        )
        self.assertEqual(invoice.subtotal, Decimal("36.02"))
        self.assertEqual(invoice.tax, Decimal("2.50"))
        self.assertEqual(invoice.total, Decimal("38.52"))
        self.assertEqual(invoice.status, InvoiceStatus.DRAFT)
        self.assertTrue(invoice.number.startswith("INV-2027-"))
        self.assertEqual(
            [line.line_total for line in invoice.lines.all()],
            [Decimal("30.03"), Decimal("5.99")],
        )

    # -- payroll --------------------------------------------------------

    def test_process_payroll_posts_net_once_then_paid(self):
        run = PayrollRun.objects.create(
            employee=self.employee,
            period_month=2,
            period_year=2027,
            gross=Decimal("50000.01"),
            deduction=Decimal("2500.02"),
        )
        self.assertEqual(run.net, Decimal("47499.99"))

        entry = process_payroll_run(run.pk)
        run.refresh_from_db()
        self.assertEqual(run.status, PayrollStatus.PROCESSED)
        self.assertEqual(entry.type, FinanceType.PAYROLL)
        self.assertEqual(entry.amount, run.net)
        self.assertEqual(entry.payroll_run_id, run.pk)
        self.assertEqual(run.ledger_entries.count(), 1)

        process_payroll_run(run.pk)
        self.assertEqual(run.ledger_entries.count(), 1)

        mark_payroll_paid(run.pk)
        run.refresh_from_db()
        self.assertEqual(run.status, PayrollStatus.PAID)
        self.assertEqual(run.ledger_entries.count(), 1)

    # -- budgets & cash flow -------------------------------------------

    def test_budget_spent_filters_category_and_period(self):
        budget = Budget.objects.create(
            category="RENT",
            year=2027,
            month=3,
            amount=Decimal("1000.00"),
        )
        post_ledger(FinanceType.RENT, Decimal("400.01"), date(2027, 3, 5), "rent")
        post_ledger(FinanceType.RENT, Decimal("100.00"), date(2027, 3, 20), "rent")
        post_ledger(FinanceType.RENT, Decimal("300.00"), date(2027, 4, 1), "rent")
        post_ledger(FinanceType.UTILITIES, Decimal("50.00"), date(2027, 3, 6), "bill")

        self.assertEqual(budget_spent(budget.pk), Decimal("500.01"))
        self.assertEqual(
            budget_spent(budget.pk, as_of=date(2027, 3, 10)), Decimal("400.01")
        )
        self.assertEqual(
            budget_spent(budget.pk, as_of=date(2027, 2, 28)), Decimal("0.00")
        )

    def test_cashflow_series_splits_inflow_and_outflow(self):
        post_ledger(
            FinanceType.SALES_RECEIPT, Decimal("100.01"), date(2027, 1, 10), "sale"
        )
        post_ledger(
            FinanceType.OTHER_INCOME, Decimal("20.00"), date(2027, 1, 11), "other"
        )
        post_ledger(FinanceType.RENT, Decimal("50.00"), date(2027, 2, 1), "rent")
        post_ledger(FinanceType.PAYROLL, Decimal("25.01"), date(2027, 3, 2), "pay")
        post_ledger(
            FinanceType.SALES_RECEIPT, Decimal("999.00"), date(2026, 12, 31), "old"
        )

        series = cashflow_series(3, as_of=date(2027, 3, 15))
        self.assertEqual(
            [row["month"] for row in series], ["2027-01", "2027-02", "2027-03"]
        )
        self.assertEqual(series[0]["inflow"], Decimal("120.01"))
        self.assertEqual(series[0]["outflow"], Decimal("0.00"))
        self.assertEqual(series[1]["inflow"], Decimal("0.00"))
        self.assertEqual(series[1]["outflow"], Decimal("50.00"))
        self.assertEqual(series[2]["outflow"], Decimal("25.01"))
        self.assertEqual(series[2]["inflow"], Decimal("0.00"))