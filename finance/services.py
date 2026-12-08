"""Finance business rules (WP-1.8).

Plain functions only — views stay thin (03 §2.2). Every write helper is
status-guarded and safe to retry: a repeated call never posts a second ledger
entry for the same business event.

Money is always :class:`~decimal.Decimal` with two places (01 §4). ``float``
is rejected rather than silently converted, because a binary float that reaches
the ledger is a rounding bug that is expensive to unwind later.

Invoice ↔ Receivable *link*: the frozen W4 schema has no FK between ``Invoice``
and ``Receivable`` (01 §4.9 calls it ``Invoice →1 Receivable`` but the field
never landed). Until an additive migration exists, the link is recognised by
the convention ``(customer, due_on, total)`` — see :func:`issue_invoice`.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from finance.models import (
    INFLOW_TYPES,
    Budget,
    FinanceType,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    LedgerEntry,
    PayStatus,
    Payable,
    PayrollRun,
    PayrollStatus,
    Receivable,
)

PAISE = Decimal("0.01")
ZERO = Decimal("0.00")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _money(value) -> Decimal:
    """Return ``value`` as a two-place :class:`Decimal`; floats are refused."""
    if isinstance(value, float):
        raise TypeError(
            "Money must be a Decimal (or str/int), never float — use "
            "Decimal('10.01') to keep paise exact."
        )
    if isinstance(value, Decimal):
        amount = value
    else:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValidationError(f"Invalid money value: {value!r}.") from exc
    if not amount.is_finite():
        raise ValidationError("Money must be a finite number.")
    return amount.quantize(PAISE, rounding=ROUND_HALF_UP)


def _resolve(link, model):
    """Accept either a model instance or a primary key for an optional FK."""
    if link is None or isinstance(link, model):
        return link
    if isinstance(link, int):
        return model.objects.get(pk=link)
    raise TypeError(f"Expected {model.__name__} instance or pk, got {type(link)!r}.")


def _finance_type(value) -> str:
    try:
        return FinanceType(value).value
    except ValueError as exc:
        raise ValidationError(f"Unknown finance type: {value!r}.") from exc


def _counterparty_name(person) -> str:
    return str(person) if person is not None else ""


def _month_start(reference: date, months_back: int = 0) -> date:
    """First day of the month ``months_back`` months before ``reference``."""
    index = reference.year * 12 + (reference.month - 1) - months_back
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def _next_month_start(reference: date) -> date:
    return _month_start(reference, -1)


def _receipt_total(receivable) -> Decimal:
    total = receivable.ledger_entries.filter(
        type=FinanceType.SALES_RECEIPT
    ).aggregate(total=Sum("amount"))["total"]
    return total if total is not None else ZERO


def _next_invoice_number(year: int) -> str:
    prefix = f"INV-{year}-"
    last = (
        Invoice.objects.filter(number__startswith=prefix)
        .order_by("-number")
        .values_list("number", flat=True)
        .first()
    )
    sequence = 1
    if last:
        try:
            sequence = int(last.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = Invoice.objects.filter(number__startswith=prefix).count() + 1
    return f"{prefix}{sequence:04d}"


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


def post_ledger(
    type,
    amount,
    date=None,
    description="",
    counterparty="",
    payable=None,
    receivable=None,
    payroll_run=None,
    user=None,
):
    """Create one :class:`LedgerEntry`.

    ``amount`` must be positive; the one-of traceability links are enforced
    here *and* by ``LedgerEntry.clean()``. Returns the created entry.
    """
    finance_type = _finance_type(type)
    amount = _money(amount)
    if amount <= ZERO:
        raise ValidationError("Ledger amount must be greater than zero.")
    if not str(description).strip():
        raise ValidationError("Ledger entry needs a description.")

    payable = _resolve(payable, Payable)
    receivable = _resolve(receivable, Receivable)
    payroll_run = _resolve(payroll_run, PayrollRun)
    links = (payable, receivable, payroll_run)
    if sum(link is not None for link in links) > 1:
        raise ValidationError(
            "A ledger entry may link to at most one of payable, receivable "
            "or payroll_run (one-of)."
        )

    entry = LedgerEntry(
        type=finance_type,
        amount=amount,
        date=date or timezone.localdate(),
        description=str(description).strip(),
        counterparty=counterparty or "",
        payable=payable,
        receivable=receivable,
        payroll_run=payroll_run,
        user=user,
    )
    entry.full_clean()
    entry.save()
    return entry


# ---------------------------------------------------------------------------
# Accounts payable / receivable
# ---------------------------------------------------------------------------


@transaction.atomic
def mark_paid(payable_id=None, receivable_id=None, user=None):
    """Settle one payable or receivable and post its matching ledger entry.

    * payable → one ``PURCHASE_PAYMENT`` entry for the outstanding amount;
    * receivable → one ``SALES_RECEIPT`` entry for the outstanding amount
      (partial receipts recorded earlier are subtracted, never double-counted).

    Idempotent: if the item is already ``PAID`` the existing entry is returned
    and nothing new is written. Returns the ledger entry (or ``None`` for a
    legacy ``PAID`` row that has no entry yet).
    """
    if (payable_id is None) == (receivable_id is None):
        raise ValidationError(
            "mark_paid() takes exactly one of payable_id or receivable_id."
        )

    if payable_id is not None:
        payable = Payable.objects.select_for_update().get(pk=payable_id)
        existing = (
            payable.ledger_entries.filter(type=FinanceType.PURCHASE_PAYMENT)
            .order_by("id")
            .first()
        )
        if payable.status == PayStatus.PAID:
            return existing
        if existing is None:
            existing = post_ledger(
                FinanceType.PURCHASE_PAYMENT,
                payable.amount,
                description=f"Payment of payable #{payable.pk}",
                counterparty=_counterparty_name(payable.supplier),
                payable=payable,
                user=user,
            )
        payable.status = PayStatus.PAID
        payable.save(update_fields=["status", "updated_at"])
        return existing

    receivable = Receivable.objects.select_for_update().get(pk=receivable_id)
    receipts = receivable.ledger_entries.filter(type=FinanceType.SALES_RECEIPT)
    existing = receipts.order_by("id").first()
    if receivable.status == PayStatus.PAID:
        return existing
    outstanding = _money(receivable.amount - _receipt_total(receivable))
    if outstanding > ZERO:
        existing = post_ledger(
            FinanceType.SALES_RECEIPT,
            outstanding,
            description=f"Receipt for receivable #{receivable.pk}",
            counterparty=_counterparty_name(receivable.customer),
            receivable=receivable,
            user=user,
        )
    receivable.status = PayStatus.PAID
    receivable.save(update_fields=["status", "updated_at"])
    return existing


@transaction.atomic
def record_receipt(receivable_id, amount, user=None):
    """Record a (possibly partial) customer payment against a receivable.

    Posts one ``SALES_RECEIPT`` for ``amount`` and moves the receivable to
    ``PARTIAL`` or ``PAID`` depending on the cumulative total. Overpayment,
    non-positive amounts and receipts against an already ``PAID`` item are
    rejected with :class:`ValidationError` (there is no idempotency key on the
    schema, so a retry of a *partial* receipt would be a second real receipt —
    the UI must disable double-submit).
    """
    amount = _money(amount)
    if amount <= ZERO:
        raise ValidationError("Receipt amount must be greater than zero.")

    receivable = Receivable.objects.select_for_update().get(pk=receivable_id)
    if receivable.status == PayStatus.PAID:
        raise ValidationError("This receivable is already PAID.")
    already = _receipt_total(receivable)
    outstanding = _money(receivable.amount - already)
    if amount > outstanding:
        raise ValidationError(
            f"Receipt of {amount} exceeds the outstanding {outstanding}."
        )

    entry = post_ledger(
        FinanceType.SALES_RECEIPT,
        amount,
        description=f"Receipt for receivable #{receivable.pk}",
        counterparty=_counterparty_name(receivable.customer),
        receivable=receivable,
        user=user,
    )
    new_total = _money(already + amount)
    receivable.status = (
        PayStatus.PAID if new_total >= _money(receivable.amount) else PayStatus.PARTIAL
    )
    receivable.save(update_fields=["status", "updated_at"])
    return entry


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------


def _normalise_line(line) -> dict:
    """Accept a mapping or ``(description, quantity, unit_price)`` tuple."""
    if isinstance(line, dict):
        description = line.get("description", "")
        quantity = line.get("quantity", line.get("qty", 1))
        unit_price = line.get("unit_price")
        stock_item = line.get("stock_item")
    else:
        try:
            description, quantity, unit_price = line
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                "Each invoice line must be a mapping or "
                "(description, quantity, unit_price)."
            ) from exc
        stock_item = None
    if not str(description).strip():
        raise ValidationError("Every invoice line needs a description.")
    if unit_price is None:
        raise ValidationError("Every invoice line needs a unit_price.")
    quantity = int(quantity)
    if quantity <= 0:
        raise ValidationError("Invoice line quantity must be positive.")
    return {
        "description": str(description).strip(),
        "quantity": quantity,
        "unit_price": _money(unit_price),
        "stock_item": stock_item,
    }


@transaction.atomic
def create_invoice(
    customer,
    lines,
    tax=ZERO,
    *,
    issued_on=None,
    due_on=None,
    status=InvoiceStatus.DRAFT,
):
    """Create a DRAFT invoice + lines, computing subtotal and tax in Decimal.

    ``lines`` items are mappings (``description``, ``quantity``, ``unit_price``,
    optional ``stock_item``) or ``(description, quantity, unit_price)`` tuples.
    ``Invoice.total`` stays a derived property (``subtotal + tax``).
    """
    issued_on = issued_on or timezone.localdate()
    due_on = due_on or (issued_on + timedelta(days=30))
    if due_on < issued_on:
        raise ValidationError("Invoice due date cannot precede the issue date.")

    normalised = [_normalise_line(line) for line in lines]
    if not normalised:
        raise ValidationError("An invoice needs at least one line.")

    subtotal = sum(
        (
            _money(Decimal(str(line["quantity"])) * line["unit_price"])
            for line in normalised
        ),
        ZERO,
    )
    tax = _money(tax)
    payload = {
        "customer": customer,
        "issued_on": issued_on,
        "due_on": due_on,
        "subtotal": _money(subtotal),
        "tax": tax,
        "status": InvoiceStatus(status).value,
    }

    invoice = None
    for _attempt in range(5):
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    number=_next_invoice_number(issued_on.year), **payload
                )
            break
        except IntegrityError:
            continue
    if invoice is None:
        raise ValidationError("Could not allocate a unique invoice number; retry.")

    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=invoice,
                description=line["description"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                stock_item=line["stock_item"],
            )
            for line in normalised
        ]
    )
    return invoice


@transaction.atomic
def issue_invoice(invoice_id, user=None):
    """Issue a DRAFT invoice: status → ``SENT`` and exactly one Receivable.

    The Receivable amount is the invoice total and its due date is the invoice
    ``due_on``. Existing ``PAID``/``VOID`` invoices are rejected; re-issuing a
    ``SENT`` invoice is idempotent. Because the schema has no
    Invoice→Receivable FK, an existing link is detected by
    ``(customer, due_on, total)`` and, when found, refreshed instead of
    duplicated (documented limitation: two identical invoices would share it).
    """
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status in {InvoiceStatus.PAID, InvoiceStatus.VOID}:
        raise ValidationError(
            f"Invoice {invoice.number} is {invoice.get_status_display()}; "
            "it cannot be issued."
        )

    receivable = (
        Receivable.objects.select_for_update()
        .filter(
            customer=invoice.customer,
            due_date=invoice.due_on,
            amount=_money(invoice.total),
        )
        .order_by("id")
        .first()
    )
    if receivable is None:
        receivable = Receivable.objects.create(
            customer=invoice.customer,
            amount=_money(invoice.total),
            due_date=invoice.due_on,
        )
    else:
        receivable.customer = invoice.customer
        receivable.amount = _money(invoice.total)
        receivable.due_date = invoice.due_on
        receivable.save(update_fields=["customer", "amount", "due_date", "updated_at"])

    if invoice.status != InvoiceStatus.SENT:
        invoice.status = InvoiceStatus.SENT
        invoice.save(update_fields=["status", "updated_at"])
    return receivable


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------


def _payroll_period_end(run) -> date:
    last_day = calendar.monthrange(run.period_year, run.period_month)[1]
    return date(run.period_year, run.period_month, last_day)


def _payroll_entry(run):
    return (
        run.ledger_entries.filter(type=FinanceType.PAYROLL).order_by("id").first()
    )


@transaction.atomic
def process_payroll_run(run_id):
    """Move a payroll run ``DRAFT → PROCESSED`` and post its ``PAYROLL`` entry.

    The entry amount is ``net == gross - deduction``. Idempotent: an already
    processed (or paid) run returns its existing entry without a new one.
    """
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    existing = _payroll_entry(run)
    if run.status in {PayrollStatus.PROCESSED, PayrollStatus.PAID}:
        return existing

    net = _money(run.net)
    if net <= ZERO:
        raise ValidationError("Payroll net pay must be greater than zero.")
    if existing is None:
        existing = post_ledger(
            FinanceType.PAYROLL,
            net,
            date=_payroll_period_end(run),
            description=(
                f"Payroll {run.employee.name} "
                f"{run.period_month:02d}/{run.period_year}"
            ),
            counterparty=_counterparty_name(run.employee),
            payroll_run=run,
        )
    run.status = PayrollStatus.PROCESSED
    run.save(update_fields=["status", "updated_at"])
    return existing


@transaction.atomic
def mark_payroll_paid(run_id, user=None, *, ensure_entry=False):
    """Mark a payroll run ``PAID``; never posts a second cash movement.

    ``PAYROLL`` is recognised once at process time (accrual), so paying only
    flips the status — posting again here would double the outflow on the
    cash-flow chart. ``ensure_entry=True`` repairs a run that reached
    ``PROCESSED``/``PAID`` without its ledger row. A ``DRAFT`` run is processed
    first so it can never be paid without an entry. Idempotent on ``PAID``.
    """
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    if run.status == PayrollStatus.PAID:
        return run
    if run.status == PayrollStatus.DRAFT:
        process_payroll_run(run.pk)
        run.refresh_from_db()
    elif ensure_entry and _payroll_entry(run) is None:
        post_ledger(
            FinanceType.PAYROLL,
            _money(run.net),
            date=_payroll_period_end(run),
            description=(
                f"Payroll {run.employee.name} "
                f"{run.period_month:02d}/{run.period_year}"
            ),
            counterparty=_counterparty_name(run.employee),
            payroll_run=run,
            user=user,
        )

    run.status = PayrollStatus.PAID
    run.save(update_fields=["status", "updated_at"])
    return run


# ---------------------------------------------------------------------------
# Budgets & cash flow
# ---------------------------------------------------------------------------


def _types_for_category(category: str) -> set[str]:
    """Map a free-text budget category onto ``FinanceType`` values.

    ``"RENT"``, ``"Rent"`` and the display label all resolve; an unmapped
    category (e.g. "Warehouse") falls back to a description match in
    :func:`budget_spent`.
    """
    raw = (category or "").strip()
    if not raw:
        return set()
    as_value = raw.upper().replace("-", "_").replace(" ", "_")
    if as_value in FinanceType.values:
        return {as_value}
    labels = {label.lower(): value for value, label in FinanceType.choices}
    match = labels.get(raw.lower())
    return {match} if match else set()


def budget_spent(budget_id, as_of=None, *, category=None):
    """Actual spend for a budget's category and period (01 §4.4).

    Annual budgets (``month is None``) sum the whole year; monthly budgets sum
    their month. ``as_of`` truncates the period at that date (dashboard "so
    far"). Mapped categories filter on ``LedgerEntry.type``; unmapped ones fall
    back to a case-insensitive description match. Returns ``Decimal("0.00")``
    when nothing matches.
    """
    budget = Budget.objects.get(pk=budget_id)
    if budget.month:
        start = date(budget.year, budget.month, 1)
        end = _next_month_start(start)
    else:
        start = date(budget.year, 1, 1)
        end = date(budget.year + 1, 1, 1)
    if as_of is not None and as_of < end:
        end = as_of + timedelta(days=1)
    if end <= start:
        return ZERO

    entries = LedgerEntry.objects.filter(date__gte=start, date__lt=end)
    types = _types_for_category(category or budget.category)
    if types:
        entries = entries.filter(type__in=types)
    else:
        entries = entries.filter(
            description__icontains=(category or budget.category).strip()
        )
    total = entries.aggregate(total=Sum("amount"))["total"]
    return _money(total) if total is not None else ZERO


def cashflow_series(months=12, *, as_of=None):
    """Monthly ``[{month, inflow, outflow}]`` for the last ``months`` months.

    Ascending by month, zeros included, so a Chart.js line never has gaps.
    Inflow/outflow buckets come from :data:`INFLOW_TYPES` / :data:`OUTFLOW_TYPES`.
    """
    months = int(months)
    if months <= 0:
        raise ValidationError("months must be a positive integer.")
    today = as_of or timezone.localdate()
    end = _next_month_start(today)
    start = _month_start(today, months - 1)

    buckets = {}
    cursor = start
    while cursor < end:
        buckets[f"{cursor.year:04d}-{cursor.month:02d}"] = {
            "inflow": ZERO,
            "outflow": ZERO,
        }
        cursor = _next_month_start(cursor)

    rows = (
        LedgerEntry.objects.filter(date__gte=start, date__lt=end)
        .values("date__year", "date__month", "type")
        .annotate(total=Sum("amount"))
    )
    for row in rows:
        key = f"{row['date__year']:04d}-{row['date__month']:02d}"
        bucket = buckets.setdefault(key, {"inflow": ZERO, "outflow": ZERO})
        side = "inflow" if row["type"] in INFLOW_TYPES else "outflow"
        bucket[side] = _money(bucket[side] + _money(row["total"]))

    return [
        {"month": key, "inflow": value["inflow"], "outflow": value["outflow"]}
        for key, value in sorted(buckets.items())
    ]