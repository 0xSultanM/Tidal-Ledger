"""Ledger and cash-flow screens (WP-2.2 — H2/H4).

Views stay thin (03 §2.2): the only ledger write path is
``finance.services.post_ledger()``. Totals and cash-flow figures come from the
frozen service layer (``cashflow_series``); no view recomputes cash rules on
its own. Budget CRUD lives in ``views_budget.py`` next to its URL module.
"""

from __future__ import annotations

import csv
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.models import Role
from core.mixins import role_required
from finance.api import cashflow_payload
from finance.forms import LedgerEntryForm
from finance.models import (
    INFLOW_TYPES,
    OUTFLOW_TYPES,
    FinanceType,
    LedgerEntry,
    Payable,
    PayStatus,
    Receivable,
)
from finance.services import post_ledger

ZERO = Decimal("0.00")
PAGE_SIZE = 20

_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)


# ---------------------------------------------------------------------------
# H1 — Funds overview
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def finance_overview(request):
    """Cash position, open AR/AP and the last 12 months of cash movement."""
    today = timezone.localdate()
    horizon = today + timedelta(days=14)

    receivables = Receivable.objects.exclude(status=PayStatus.PAID)
    payables = Payable.objects.exclude(status=PayStatus.PAID)

    ar = receivables.aggregate(total=Sum("amount"), count=Count("id"))
    ap = payables.aggregate(total=Sum("amount"), count=Count("id"))
    ar_total = ar["total"] or ZERO
    ap_total = ap["total"] or ZERO

    ar_overdue = receivables.filter(due_date__lt=today)
    ap_overdue = payables.filter(due_date__lt=today)
    ar_overdue_stats = ar_overdue.aggregate(
        total=Sum("amount"), count=Count("id")
    )
    ap_overdue_stats = ap_overdue.aggregate(
        total=Sum("amount"), count=Count("id")
    )

    payables_soon = payables.filter(due_date__gte=today, due_date__lte=horizon)
    payables_soon_stats = payables_soon.aggregate(
        total=Sum("amount"), count=Count("id")
    )

    cashflow = cashflow_payload(months=12)
    overdue_receivables = list(
        ar_overdue.select_related("customer").order_by("due_date", "id")[:5]
    )
    payables_due = list(
        payables_soon.select_related("supplier").order_by("due_date", "id")[:5]
    )
    recent_entries = list(
        LedgerEntry.objects.filter(date__lte=today).order_by("-date", "-id")[:8]
    )

    return render(
        request,
        "finance/overview.html",
        {
            "page_title": "Funds overview",
            "cash_position": ar_total - ap_total,
            "ar_total": ar_total,
            "ar_count": ar["count"] or 0,
            "ar_overdue_count": ar_overdue_stats["count"] or 0,
            "ar_overdue_total": ar_overdue_stats["total"] or ZERO,
            "ap_total": ap_total,
            "ap_count": ap["count"] or 0,
            "ap_overdue_count": ap_overdue_stats["count"] or 0,
            "ap_overdue_total": ap_overdue_stats["total"] or ZERO,
            "payables_soon_total": payables_soon_stats["total"] or ZERO,
            "payables_soon_count": payables_soon_stats["count"] or 0,
            "cashflow": cashflow,
            "overdue_receivables": overdue_receivables,
            "payables_due": payables_due,
            "recent_entries": recent_entries,
        },
    )


# ---------------------------------------------------------------------------
# Shared filtering helpers
# ---------------------------------------------------------------------------


def _financial_queryset(request):
    """Apply the ledger filters (type / direction / dates / counterparty)."""
    entries = LedgerEntry.objects.all()

    finance_type = request.GET.get("type", "").strip()
    if finance_type in FinanceType.values:
        entries = entries.filter(type=finance_type)
    else:
        finance_type = ""

    direction = request.GET.get("direction", "").strip().lower()
    if direction == "inflow":
        entries = entries.filter(type__in=INFLOW_TYPES)
    elif direction == "outflow":
        entries = entries.filter(type__in=OUTFLOW_TYPES)
    else:
        direction = ""

    date_from = parse_date(request.GET.get("date_from", "").strip())
    date_to = parse_date(request.GET.get("date_to", "").strip())
    if date_from:
        entries = entries.filter(date__gte=date_from)
    if date_to:
        entries = entries.filter(date__lte=date_to)

    query = request.GET.get("q", "").strip()
    if query:
        entries = entries.filter(counterparty__icontains=query)

    return {
        "entries": entries,
        "finance_type": finance_type,
        "direction": direction,
        "date_from": date_from,
        "date_to": date_to,
        "query": query,
    }


def _ledger_totals(entries):
    """Inflow/outflow totals + net in a single aggregate query."""
    totals = entries.aggregate(
        inflow=Sum("amount", filter=Q(type__in=INFLOW_TYPES)),
        outflow=Sum("amount", filter=Q(type__in=OUTFLOW_TYPES)),
    )
    inflow = totals["inflow"] or ZERO
    outflow = totals["outflow"] or ZERO
    return {"inflow": inflow, "outflow": outflow, "net": inflow - outflow}


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _chip_url(request, **overrides):
    """Current filters with ``overrides`` applied (``None`` removes a key)."""
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in overrides.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = value
    querystring = params.urlencode()
    return f"?{querystring}" if querystring else "?"


def _ledger_export_rows(entries):
    for entry in entries:
        yield [
            entry.date.isoformat(),
            entry.get_type_display(),
            entry.description,
            entry.counterparty,
            entry.amount if entry.is_inflow else "",
            entry.amount if not entry.is_inflow else "",
        ]


# ---------------------------------------------------------------------------
# H2 — General ledger
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def ledger_list(request):
    filtered = _financial_queryset(request)
    entries = filtered["entries"]
    totals = _ledger_totals(entries)

    paginator = Paginator(entries, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    chips = [
        {
            "label": "All types",
            "active": not filtered["direction"] and not filtered["finance_type"],
            "url": _chip_url(request, type=None, direction=None),
        },
        {
            "label": "Inflow",
            "active": filtered["direction"] == "inflow",
            "url": _chip_url(request, direction="inflow", type=None),
        },
        {
            "label": "Outflow",
            "active": filtered["direction"] == "outflow",
            "url": _chip_url(request, direction="outflow", type=None),
        },
    ]

    export_url = reverse("finance:ledger_export")
    if _querystring_without_page(request):
        export_url = f"{export_url}?{_querystring_without_page(request)}"

    return render(
        request,
        "finance/ledger_list.html",
        {
            "page_title": "General ledger",
            "entries": page_obj.object_list,
            "page_obj": page_obj,
            "totals": totals,
            "type_choices": FinanceType.choices,
            "selected_type": filtered["finance_type"],
            "direction": filtered["direction"],
            "date_from": filtered["date_from"],
            "date_to": filtered["date_to"],
            "query": filtered["query"],
            "filter_chips": chips,
            "querystring": _querystring_without_page(request),
            "export_url": export_url,
        },
    )


@role_required(*_FINANCE_ROLES)
def ledger_create(request):
    if request.method == "POST":
        form = LedgerEntryForm(request.POST)
        if form.is_valid():
            try:
                post_ledger(
                    type=form.cleaned_data["type"],
                    amount=form.cleaned_data["amount"],
                    date=form.cleaned_data["date"],
                    description=form.cleaned_data["description"],
                    counterparty=form.cleaned_data["counterparty"],
                    user=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Ledger entry posted.")
                return redirect("finance:ledger_list")
    else:
        form = LedgerEntryForm()

    return render(
        request,
        "finance/ledger_create.html",
        {"page_title": "New ledger entry", "form": form},
    )


@role_required(*_FINANCE_ROLES)
def ledger_export(request):
    filtered = _financial_queryset(request)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="ledger.csv"'
    writer = csv.writer(response)
    writer.writerow(
        ["Date", "Type", "Description", "Counterparty", "Inflow", "Outflow"]
    )
    writer.writerows(_ledger_export_rows(filtered["entries"]))
    return response


# ---------------------------------------------------------------------------
# H4 — Cash flow
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def cashflow(request):
    """12-month inflow/outflow chart + monthly table.

    The series is rendered server-side today (WP-2.2). WP-2.8 moves the same
    payload behind ``/api/dashboard/cashflow.json`` and this page will fetch it;
    ``finance.api.cashflow_payload`` is the shared shape so the switch is a
    template-only change.
    """
    payload = cashflow_payload(months=12)
    return render(
        request,
        "finance/cashflow.html",
        {
            "page_title": "Cash flow",
            "chart_config_json": payload["config_json"],
            "rows": payload["rows"],
            "labels": payload["labels"],
            "totals": payload["totals"],
        },
    )