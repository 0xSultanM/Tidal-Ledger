"""Model-level tests for the finance schema (WP-1.3).

Cross-app FK targets (supplychain.Supplier, support.Customer,
inventory.StockItem) are produced by ``make_model()``, which fills in whatever
required fields each concurrently-owned model declares. That keeps these tests
green no matter which optional fields the owning lane adds.
"""

from datetime import date, timedelta
from decimal import Decimal
from itertools import count

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from finance.models import (
    INFLOW_TYPES,
    OUTFLOW_TYPES,
    Budget,
    Employee,
    FinanceType,
    Invoice,
    InvoiceLine,
    LedgerEntry,
    PayStatus,
    Payable,
    PayrollRun,
    Receivable,
)

_seq = count(1)


def _sample_value(field):
    """A harmless value for a required field on a model owned by another lane."""
    if field.choices:
        return field.choices[0][0]
    internal = field.get_internal_type()
    if internal in {"CharField", "TextField", "SlugField"}:
        return f"Test {next(_seq)}"
    if internal == "EmailField":
        return f"test{next(_seq)}@example.com"
    if internal in {
        "IntegerField",
        "BigIntegerField",
        "SmallIntegerField",
        "PositiveIntegerField",
        "PositiveSmallIntegerField",
        "PositiveBigIntegerField",
    }:
        return next(_seq)
    if internal == "DecimalField":
        return Decimal("10.00")
    if internal == "DateField":
        return date(2027, 1, 1)
    if internal == "DateTimeField":
        return timezone.now()
    if internal == "BooleanField":
        return True
    if internal == "JSONField":
        return {}
    raise RuntimeError(f"No test factory value for {field.model.__name__}.{field.name}")


def make_model(label, **overrides):
    Model = apps.get_model(label)
    values = {}
    for field in Model._meta.concrete_fields:
        if field.auto_created or field.primary_key:
            continue
        if field.name in overrides:
            continue
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue
        if field.has_default() or field.null:
            continue
        if field.is_relation:
            raise RuntimeError(
                f"Required FK {label}.{field.name} needs an explicit override"
            )
        values[field.name] = _sample_value(field)
    values.update(overrides)
    return Model.objects.create(**values)


class FinanceTypeTests(SimpleTestCase):
    def test_finance_type_values_are_exact(self):
        self.assertEqual(
            list(FinanceType.values),
            [
                "SALES_RECEIPT",
                "OTHER_INCOME",
                "PURCHASE_PAYMENT",
                "PAYROLL",
                "RENT",
                "UTILITIES",
                "LOGISTICS",
                "TAX",
                "MISC_EXPENSE",
            ],
        )

    def test_inflow_outflow_split(self):
        self.assertEqual(
            set(INFLOW_TYPES), {"SALES_RECEIPT", "OTHER_INCOME"}
        )
        self.assertEqual(
            set(OUTFLOW_TYPES),
            {
                "PURCHASE_PAYMENT",
                "PAYROLL",
                "RENT",
                "UTILITIES",
                "LOGISTICS",
                "TAX",
                "MISC_EXPENSE",
            },
        )
        self.assertEqual(
            set(INFLOW_TYPES) | set(OUTFLOW_TYPES), set(FinanceType.values)
        )
        self.assertFalse(set(INFLOW_TYPES) & set(OUTFLOW_TYPES))


class LedgerEntryTests(TestCase):
    def test_is_inflow_matches_module_split(self):
        values = {
            FinanceType.SALES_RECEIPT: True,
            FinanceType.OTHER_INCOME: True,
            FinanceType.RENT: False,
            FinanceType.TAX: False,
        }
        for finance_type, expected in values.items():
            entry = LedgerEntry(type=finance_type, amount=Decimal("100.00"))
            self.assertIs(entry.is_inflow, expected, finance_type)

    def test_signed_amount_flips_sign_for_outflows(self):
        self.assertEqual(
            LedgerEntry(type=FinanceType.SALES_RECEIPT, amount=Decimal("10.01")).signed_amount,
            Decimal("10.01"),
        )
        self.assertEqual(
            LedgerEntry(type=FinanceType.RENT, amount=Decimal("10.01")).signed_amount,
            Decimal("-10.01"),
        )

    def test_one_of_link_violation_is_rejected(self):
        supplier = make_model("supplychain.Supplier")
        customer = make_model("support.Customer")
        payable = Payable.objects.create(
            supplier=supplier, amount=Decimal("5.00"), due_date=date(2027, 1, 1)
        )
        receivable = Receivable.objects.create(
            customer=customer, amount=Decimal("5.00"), due_date=date(2027, 1, 1)
        )
        entry = LedgerEntry(
            type=FinanceType.MISC_EXPENSE,
            amount=Decimal("5.00"),
            payable=payable,
            receivable=receivable,
        )
        with self.assertRaises(ValidationError):
            entry.full_clean()


class InvoiceTests(TestCase):
    def setUp(self):
        self.customer = make_model("support.Customer")
        self.invoice = Invoice.objects.create(
            number="INV-TEST-001",
            customer=self.customer,
            issued_on=date(2027, 1, 1),
            due_on=date(2027, 1, 31),
            subtotal=Decimal("12500.01"),
            tax=Decimal("625.00"),
        )

    def test_total_equals_subtotal_plus_tax(self):
        self.assertEqual(self.invoice.total, Decimal("13125.01"))

    def test_line_total_uses_decimal_math(self):
        line = InvoiceLine.objects.create(
            invoice=self.invoice,
            description="LED Panel Light 40W",
            quantity=3,
            unit_price=Decimal("10.01"),
        )
        self.assertEqual(line.line_total, Decimal("30.03"))

    def test_invoice_status_values_are_exact(self):
        self.assertEqual(
            list(Invoice.InvoiceStatus.values),
            ["DRAFT", "SENT", "PAID", "OVERDUE", "VOID"],
        )


class PayableReceivableTests(TestCase):
    def setUp(self):
        self.today = date(2027, 2, 17)
        self.supplier = make_model("supplychain.Supplier")
        self.customer = make_model("support.Customer")

    def test_aging_days_past_due(self):
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("100.00"),
            due_date=self.today - timedelta(days=10),
        )
        self.assertEqual(payable.aging_days(as_of=self.today), 10)

    def test_aging_days_not_due_is_zero(self):
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("100.00"),
            due_date=self.today + timedelta(days=5),
        )
        self.assertEqual(receivable.aging_days(as_of=self.today), 0)

    def test_mark_paid_flips_payable_status(self):
        payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("100.00"),
            due_date=self.today,
        )
        payable.mark_paid()
        payable.refresh_from_db()
        self.assertEqual(payable.status, PayStatus.PAID)

    def test_mark_paid_flips_receivable_status(self):
        receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("100.00"),
            due_date=self.today,
        )
        receivable.mark_paid()
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.PAID)


class PayrollTests(TestCase):
    def setUp(self):
        self.employee = Employee.objects.create(
            name="Md. Jasim Uddin",
            designation="Accounts Officer",
            basic_salary=Decimal("42000.00"),
            joined_on=date(2021, 2, 1),
        )

    def test_net_subtracts_deduction_with_paise(self):
        run = PayrollRun.objects.create(
            employee=self.employee,
            period_month=2,
            period_year=2027,
            gross=Decimal("1000.01"),
            deduction=Decimal("200.02"),
        )
        self.assertEqual(run.net, Decimal("799.99"))

    def test_unique_together_blocks_duplicate_month(self):
        PayrollRun.objects.create(
            employee=self.employee,
            period_month=2,
            period_year=2027,
            gross=Decimal("42000.00"),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PayrollRun.objects.create(
                    employee=self.employee,
                    period_month=2,
                    period_year=2027,
                    gross=Decimal("42000.00"),
                )

    def test_payroll_status_values_are_exact(self):
        self.assertEqual(
            list(PayrollRun.PayrollStatus.values),
            ["DRAFT", "PROCESSED", "PAID"],
        )


class BudgetTests(TestCase):
    def test_annual_budget_has_no_month(self):
        budget = Budget.objects.create(
            category="Rent", year=2027, month=None, amount=Decimal("360000.00")
        )
        self.assertIsNone(budget.month)
        self.assertEqual(budget.amount, Decimal("360000.00"))


# Guard against accidentally dropping the timestamp convention (03 §2.2).
class TimestampConventionTests(SimpleTestCase):
    def test_every_finance_model_has_created_and_updated_at(self):
        for model in (
            LedgerEntry,
            Payable,
            Receivable,
            Invoice,
            InvoiceLine,
            Employee,
            PayrollRun,
            Budget,
        ):
            names = {field.name for field in model._meta.fields}
            self.assertIn("created_at", names, model.__name__)
            self.assertIn("updated_at", names, model.__name__)