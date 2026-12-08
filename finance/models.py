"""Finance schema — ledger, AR/AP, invoices, payroll, budgets (01 §4.4).

Wave W4 (WP-1.3) lands the schema only. Business rules (ledger side effects,
invoice issuance, payroll processing) arrive in ``finance/services.py`` in
WP-1.8; the model methods here deliberately stop at the status flip and
document the service hook.

Money is BDT, always ``DecimalField(max_digits=12, decimal_places=2)``
(01 §4 conventions). Cross-app FKs use string references because the owning
apps (supplychain / support / inventory) are written concurrently in the same
wave.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class FinanceType(models.TextChoices):
    """Ledger entry buckets. The cash-flow chart groups on these (01 §4.4)."""

    SALES_RECEIPT = "SALES_RECEIPT", "Sales receipt"
    OTHER_INCOME = "OTHER_INCOME", "Other income"
    PURCHASE_PAYMENT = "PURCHASE_PAYMENT", "Purchase payment"
    PAYROLL = "PAYROLL", "Payroll"
    RENT = "RENT", "Rent"
    UTILITIES = "UTILITIES", "Utilities"
    LOGISTICS = "LOGISTICS", "Logistics"
    TAX = "TAX", "Tax"
    MISC_EXPENSE = "MISC_EXPENSE", "Misc. expense"


#: Types that count as money coming in. Everything else is an outflow.
INFLOW_TYPES = frozenset(
    {
        FinanceType.SALES_RECEIPT.value,
        FinanceType.OTHER_INCOME.value,
    }
)
#: Complement of :data:`INFLOW_TYPES` — every other ``FinanceType`` value.
OUTFLOW_TYPES = frozenset(
    value for value, _label in FinanceType.choices if value not in INFLOW_TYPES
)


class PayStatus(models.TextChoices):
    """Shared status for :class:`Payable` and :class:`Receivable`."""

    UNPAID = "UNPAID", "Unpaid"
    PARTIAL = "PARTIAL", "Partially paid"
    PAID = "PAID", "Paid"
    OVERDUE = "OVERDUE", "Overdue"


class InvoiceStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    SENT = "SENT", "Sent"
    PAID = "PAID", "Paid"
    OVERDUE = "OVERDUE", "Overdue"
    VOID = "VOID", "Void"


class PayrollStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PROCESSED = "PROCESSED", "Processed"
    PAID = "PAID", "Paid"


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


class LedgerEntry(models.Model):
    """One cash movement (the class diagram's ``Finance``).

    ``payable`` / ``receivable`` / ``payroll_run`` are traceability links:
    at most one of the three may be set (a one-of, enforced by :meth:`clean`).
    """

    FinanceType = FinanceType

    type = models.CharField(max_length=20, choices=FinanceType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField(default=timezone.localdate)
    description = models.CharField(max_length=255)
    counterparty = models.CharField(
        max_length=100,
        blank=True,
        help_text="Denormalised customer/supplier name kept from the diagram.",
    )
    payable = models.ForeignKey(
        "finance.Payable",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ledger_entries",
    )
    receivable = models.ForeignKey(
        "finance.Receivable",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ledger_entries",
    )
    payroll_run = models.ForeignKey(
        "finance.PayrollRun",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ledger_entries",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "ledger entry"
        verbose_name_plural = "ledger entries"

    def __str__(self):
        return f"{self.get_type_display()} {self.amount} ({self.date})"

    @property
    def is_inflow(self):
        """True for ``SALES_RECEIPT`` and ``OTHER_INCOME`` only."""
        return self.type in INFLOW_TYPES

    @property
    def signed_amount(self):
        """Positive for inflows, negative for outflows."""
        return self.amount if self.is_inflow else -self.amount

    def clean(self):
        super().clean()
        links = (self.payable_id, self.receivable_id, self.payroll_run_id)
        if sum(link is not None for link in links) > 1:
            raise ValidationError(
                "A ledger entry may link to at most one of "
                "payable, receivable or payroll_run (one-of)."
            )


# ---------------------------------------------------------------------------
# Accounts payable / receivable
# ---------------------------------------------------------------------------


class Payable(models.Model):
    """Money the business owes a supplier (01 §4.4)."""

    PayStatus = PayStatus

    supplier = models.ForeignKey(
        "supplychain.Supplier",
        on_delete=models.PROTECT,
        related_name="payables",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(
        max_length=10, choices=PayStatus.choices, default=PayStatus.UNPAID
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "id"]
        verbose_name = "payable"
        verbose_name_plural = "payables"

    def __str__(self):
        return f"Payable {self.amount} to {self.supplier} due {self.due_date}"

    def aging_days(self, as_of=None):
        """Days past due; ``0`` when the item is not yet due."""
        as_of = as_of or timezone.localdate()
        return max((as_of - self.due_date).days, 0)

    def mark_paid(self):
        """Flip the status to PAID.

        WP-1.8 replaces this call site with ``finance.services.mark_paid()``,
        which flips the status *and* posts the matching ``PURCHASE_PAYMENT``
        ledger entry in one transaction. Returns ``None`` as the placeholder
        for that future ledger entry.
        """
        self.status = PayStatus.PAID
        self.save(update_fields=["status", "updated_at"])
        return None


class Receivable(models.Model):
    """Money a customer owes the business (01 §4.4)."""

    PayStatus = PayStatus

    customer = models.ForeignKey(
        "support.Customer",
        on_delete=models.PROTECT,
        related_name="receivables",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(
        max_length=10, choices=PayStatus.choices, default=PayStatus.UNPAID
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "id"]
        verbose_name = "receivable"
        verbose_name_plural = "receivables"

    def __str__(self):
        return f"Receivable {self.amount} from {self.customer} due {self.due_date}"

    def aging_days(self, as_of=None):
        """Days past due; ``0`` when the item is not yet due."""
        as_of = as_of or timezone.localdate()
        return max((as_of - self.due_date).days, 0)

    def mark_paid(self):
        """Flip the status to PAID.

        WP-1.8's ``finance.services.mark_paid()`` wraps this and posts the
        matching ``SALES_RECEIPT`` ledger entry; returns ``None`` as the
        placeholder for that entry.
        """
        self.status = PayStatus.PAID
        self.save(update_fields=["status", "updated_at"])
        return None


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------


class Invoice(models.Model):
    """Customer invoice. ``total`` is derived, never stored (01 §4.4)."""

    InvoiceStatus = InvoiceStatus

    number = models.CharField(max_length=30, unique=True)
    customer = models.ForeignKey(
        "support.Customer",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    issued_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(
        max_length=10, choices=InvoiceStatus.choices, default=InvoiceStatus.DRAFT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issued_on", "-id"]
        verbose_name = "invoice"
        verbose_name_plural = "invoices"

    def __str__(self):
        return f"{self.number} — {self.customer}"

    @property
    def total(self):
        return self.subtotal + self.tax


class InvoiceLine(models.Model):
    """A single invoice line; ``stock_item`` is optional for free-text lines."""

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="lines"
    )
    stock_item = models.ForeignKey(
        "inventory.StockItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoice_lines",
    )
    description = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["invoice", "id"]
        verbose_name = "invoice line"
        verbose_name_plural = "invoice lines"

    def __str__(self):
        return f"{self.description} × {self.quantity}"

    @property
    def line_total(self):
        return (Decimal(self.quantity) * self.unit_price).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# HR / payroll
# ---------------------------------------------------------------------------


class Employee(models.Model):
    name = models.CharField(max_length=100)
    designation = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    joined_on = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        verbose_name = "employee"
        verbose_name_plural = "employees"

    def __str__(self):
        return f"{self.name} — {self.designation}"


class PayrollRun(models.Model):
    PayrollStatus = PayrollStatus

    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name="payroll_runs"
    )
    period_month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    period_year = models.PositiveSmallIntegerField()
    gross = models.DecimalField(max_digits=12, decimal_places=2)
    deduction = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    status = models.CharField(
        max_length=10, choices=PayrollStatus.choices, default=PayrollStatus.DRAFT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period_year", "-period_month", "employee"]
        unique_together = [("employee", "period_month", "period_year")]
        verbose_name = "payroll run"
        verbose_name_plural = "payroll runs"

    def __str__(self):
        return f"{self.employee} {self.period_month:02d}/{self.period_year}"

    @property
    def net(self):
        return self.gross - self.deduction


class Budget(models.Model):
    """Optional Tier-3 model required by the requirements (01 §4.4).

    ``month=None`` means an annual budget; ``spent`` is computed in a view from
    the ledger (see WP-1.8 ``budget_spent()``).
    """

    category = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text="Leave blank for an annual budget.",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-year", "month", "category"]
        verbose_name = "budget"
        verbose_name_plural = "budgets"

    def __str__(self):
        period = f"{self.month:02d}/{self.year}" if self.month else str(self.year)
        return f"{self.category} — {period}"