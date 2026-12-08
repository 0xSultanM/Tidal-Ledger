"""Payables / receivables aging screens (WP-2.6 — H5/H6).

Both lists share one implementation because the aging rules are identical:
open items (anything not ``PAID``) are bucketed by ``aging_days()`` into
0–30 / 31–60 / 61–90 / 90+, and overdue rows are flagged with the shared
``.table tr.is-overdue`` hook (4 px danger bar, 02 §3.3).

Writes stay in the service layer (03 §2.2):

* payables settle in full through ``finance.services.mark_paid()``;
* receivables accept a partial amount through
  ``finance.services.record_receipt()`` and move ``UNPAID → PARTIAL → PAID``.

The record-payment drawer posts with ``fetch`` and receives the re-rendered
row plus fresh bucket totals; without JS the same POST redirects back to the
list (PRG) and the ``messages`` framework renders the toast.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone

from accounts.models import Role
from core.mixins import role_required
from core.templatetags.ui import taka
from finance.api import aging_payload
from finance.models import FinanceType, PayStatus, Payable, Receivable
from finance.services import mark_paid, record_receipt

ZERO = Decimal("0.00")
PAGE_SIZE = 20
_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_overdue(item, as_of):
    """True when an open item is past due (explicit OVERDUE also counts)."""
    if item.status == PayStatus.PAID:
        return False
    return item.status == PayStatus.OVERDUE or item.aging_days(as_of) > 0


def _received_total(receivable):
    """Sum of ``SALES_RECEIPT`` entries already posted for one receivable."""
    total = receivable.ledger_entries.filter(
        type=FinanceType.SALES_RECEIPT
    ).aggregate(total=Sum("amount"))["total"]
    return total if total is not None else ZERO


def _aging_row(item, kind, as_of, *, received=None):
    """Enrich one payable/receivable with the fields the row template needs."""
    days = item.aging_days(as_of)
    overdue = _is_overdue(item, as_of)
    if kind == "payable":
        party = item.supplier
        received = ZERO
    else:
        party = item.customer
        received = received if received is not None else ZERO
    outstanding = item.amount - received
    if outstanding < ZERO:
        outstanding = ZERO
    return {
        "item": item,
        "kind": kind,
        "party": str(party),
        "party_email": getattr(party, "email", "") or "",
        "aging_days": days,
        "overdue": overdue,
        "status_key": "OVERDUE" if overdue else item.status,
        "status_label": "Overdue" if overdue else item.get_status_display(),
        "received": received,
        "outstanding": outstanding,
    }


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _wants_json(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _money(raw):
    """Parse a POSTed amount; blank means "settle the outstanding balance"."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValidationError("Enter a valid amount (for example 1250.50).")
    if not value.is_finite() or value <= ZERO:
        raise ValidationError("Amount must be greater than zero.")
    return value.quantize(Decimal("0.01"))


def _fresh_payload(kind):
    """Recompute bucket totals after a payment (one open-item query)."""
    return aging_payload(kind)


def _row_json(request, row, message, *, paid=False):
    """JSON envelope consumed by the drawer's fetch handler."""
    kind = row["kind"]
    row_html = ""
    if not paid:
        row_html = render_to_string(
            "finance/aging/_aging_row.html",
            {"row": row, "kind": kind},
            request=request,
        )
    payload = _fresh_payload(kind)
    return JsonResponse(
        {
            "ok": True,
            "message": message,
            "row_id": row["item"].pk,
            "row_html": row_html,
            "paid": paid,
            "status": row["status_key"],
            "outstanding": f"{row['outstanding']:.2f}",
            "buckets": [
                {
                    "key": bucket["key"],
                    "count": bucket["count"],
                    "amount_display": taka(bucket["amount"]),
                }
                for bucket in payload["buckets"]
            ],
            "open_total": payload["total"]["count"],
        }
    )


def _error_json_or_message(request, message):
    if _wants_json(request):
        return JsonResponse({"ok": False, "message": message}, status=400)
    messages.error(request, message)
    return None


# ---------------------------------------------------------------------------
# List views
# ---------------------------------------------------------------------------


def _aging_list(request, kind):
    as_of = timezone.localdate()
    query = request.GET.get("q", "").strip()

    if kind == "payable":
        items = Payable.objects.exclude(status=PayStatus.PAID).select_related(
            "supplier"
        )
        if query:
            items = items.filter(supplier__name__icontains=query)
        template = "finance/aging/payables.html"
        title = "Payables aging"
    else:
        items = (
            Receivable.objects.exclude(status=PayStatus.PAID)
            .select_related("customer")
            .annotate(
                received=Sum(
                    "ledger_entries__amount",
                    filter=Q(
                        ledger_entries__type=FinanceType.SALES_RECEIPT
                    ),
                )
            )
        )
        if query:
            items = items.filter(
                Q(customer__name__icontains=query)
                | Q(customer__company__icontains=query)
            )
        template = "finance/aging/receivables.html"
        title = "Receivables aging"

    items = items.order_by("due_date", "id")
    page_obj = Paginator(items, PAGE_SIZE).get_page(request.GET.get("page"))
    rows = [
        _aging_row(item, kind, as_of, received=getattr(item, "received", None))
        for item in page_obj.object_list
    ]

    payload = aging_payload(kind)
    return render(
        request,
        template,
        {
            "page_title": title,
            "kind": kind,
            "rows": rows,
            "page_obj": page_obj,
            "querystring": _querystring_without_page(request),
            "query": query,
            "buckets": payload["buckets"],
            "open_total": payload["total"]["count"],
            "open_amount": payload["total"]["amount"],
            "chart_config_json": payload["config_json"],
            "as_of": as_of,
        },
    )


@role_required(*_FINANCE_ROLES)
def payable_list(request):
    return _aging_list(request, "payable")


@role_required(*_FINANCE_ROLES)
def receivable_list(request):
    return _aging_list(request, "receivable")


# ---------------------------------------------------------------------------
# Record payment
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def payable_mark_paid(request, pk):
    """Settle one payable in full through ``mark_paid()`` (POST only)."""
    if request.method != "POST":
        return redirect("finance:payable_list")
    payable = get_object_or_404(Payable.objects.select_related("supplier"), pk=pk)

    try:
        amount = _money(request.POST.get("amount"))
        if amount is not None and amount != payable.amount:
            raise ValidationError(
                "Payables settle in full in this release; "
                f"the amount must be {payable.amount}."
            )
        before = payable.status
        mark_paid(payable_id=payable.pk, user=request.user)
    except ValidationError as exc:
        message = exc.messages[0] if exc.messages else "Could not record payment."
        error_response = _error_json_or_message(request, message)
        if error_response is not None:
            return error_response
        return redirect("finance:payable_list")

    payable.refresh_from_db()
    if before == PayStatus.PAID:
        message = "This payable was already settled."
    else:
        message = f"Payable to {payable.supplier} settled."
    messages.success(request, message)

    if _wants_json(request):
        row = _aging_row(payable, "payable", timezone.localdate())
        return _row_json(request, row, message, paid=True)
    return redirect("finance:payable_list")


@role_required(*_FINANCE_ROLES)
def receivable_mark_paid(request, pk):
    """Record a full or partial receipt through ``record_receipt()``."""
    if request.method != "POST":
        return redirect("finance:receivable_list")
    receivable = get_object_or_404(
        Receivable.objects.select_related("customer"), pk=pk
    )

    received = _received_total(receivable)
    outstanding = receivable.amount - received
    try:
        amount = _money(request.POST.get("amount"))
        if amount is None:
            amount = outstanding
        before = receivable.status
        record_receipt(receivable.pk, amount, user=request.user)
    except ValidationError as exc:
        message = exc.messages[0] if exc.messages else "Could not record receipt."
        error_response = _error_json_or_message(request, message)
        if error_response is not None:
            return error_response
        return redirect("finance:receivable_list")

    receivable.refresh_from_db()
    received = _received_total(receivable)
    row = _aging_row(
        receivable, "receivable", timezone.localdate(), received=received
    )
    if receivable.status == PayStatus.PAID:
        message = f"Receivable from {receivable.customer} settled."
    elif before == receivable.status:
        message = f"Partial receipt of {taka(amount)} recorded."
    else:
        message = f"Partial receipt of {taka(amount)} recorded — {taka(row['outstanding'])} outstanding."
    messages.success(request, message)

    if _wants_json(request):
        return _row_json(
            request,
            row,
            message,
            paid=receivable.status == PayStatus.PAID,
        )
    return redirect("finance:receivable_list")


# ---------------------------------------------------------------------------
# Send reminder (receivable only)
# ---------------------------------------------------------------------------


def _reminder_message(receivable):
    days = receivable.aging_days()
    due = receivable.due_date.strftime("%d/%m/%Y")
    lines = [
        f"Dear {receivable.customer.name},",
        "",
        f"This is a friendly reminder that {taka(receivable.amount)} is due on {due}"
        + (f" ({days} days overdue)." if days else "."),
        "",
        "Please arrange payment at your earliest convenience. If you have "
        "already paid, kindly disregard this message.",
        "",
        "B2B Business Manager",
    ]
    return "\n".join(lines)


@role_required(*_FINANCE_ROLES)
def receivable_remind(request, pk):
    """Email one payment reminder through the configured mail backend."""
    if request.method != "POST":
        return redirect("finance:receivable_list")
    receivable = get_object_or_404(
        Receivable.objects.select_related("customer"), pk=pk
    )

    email = (receivable.customer.email or "").strip()
    if receivable.status == PayStatus.PAID:
        message = f"{receivable.customer} has already settled this receivable — no reminder sent."
    elif not email:
        message = (
            f"{receivable.customer} has no email on file — no reminder sent."
        )
    else:
        send_mail(
            subject=f"Payment reminder — {taka(receivable.amount)} due "
            f"{receivable.due_date.strftime('%d/%m/%Y')}",
            message=_reminder_message(receivable),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )
        message = f"Reminder sent to {email}."

    messages.success(request, message)
    if _wants_json(request):
        return JsonResponse({"ok": True, "message": message})
    return redirect("finance:receivable_list")


# ---------------------------------------------------------------------------
# Donut data endpoint
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def aging_data(request):
    """JSON bucket counts/amounts for the aging donuts (≤1 query)."""
    kind = request.GET.get("kind", "payable").strip().lower()
    try:
        payload = aging_payload(kind)
    except ValueError:
        return JsonResponse(
            {"error": "kind must be 'payable' or 'receivable'."}, status=400
        )

    return JsonResponse(
        {
            "kind": payload["kind"],
            "as_of": payload["as_of"],
            "buckets": [
                {
                    "key": bucket["key"],
                    "label": bucket["label"],
                    "count": bucket["count"],
                    "amount": f"{bucket['amount']:.2f}",
                }
                for bucket in payload["buckets"]
            ],
            "total": {
                "count": payload["total"]["count"],
                "amount": f"{payload['total']['amount']:.2f}",
            },
            "config": payload["config"],
        }
    )