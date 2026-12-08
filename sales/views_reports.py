"""Sales & inventory reports (WP-4.4 — M10, FR 2.3/4.2).

Three read-only tables, all driven by the shared report range:

* **Stock by status** — units and an *indicative* value per ``StockStatus``.
  ``StockItem`` has no unit-cost column (01 §4.2), so the value marks each item
  at its most recent sold price from ``InvoiceLine``; an item never invoiced
  values at ``৳ 0.00`` rather than inventing a price (same honest fallback as
  the dashboard stock card).
* **Sales by period** — invoice subtotal + tax (issued ``SENT`` / ``PAID`` /
  ``OVERDUE``; drafts and voids excluded), daily / weekly / monthly.
* **12-month trend** — a rolling twelve-month monthly series, independent of
  the preset so the chart always has a year of history.
* **Stage funnel** — ``SalesOpportunity`` count and value per ``SalesStage``
  for opportunities whose expected close falls inside the range.

Each table has an ``Export selected CSV`` link carrying the current preset.
Roles: MANAGER + MARKETING (01 §5; finance sees its own reports instead).
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Count, Sum
from django.shortcuts import render
from django.urls import reverse

from accounts.models import Role
from core.mixins import role_required
from core.reports import (
    ZERO,
    amount_str,
    bucket_series,
    csv_response,
    default_granularity,
    granularity_chips,
    month_start,
    normalise_granularity,
    parse_range,
    preset_chips,
    period_key,
    shift_months,
    url_with_query,
)
from finance.models import Invoice, InvoiceLine, InvoiceStatus
from inventory.models import StockItem, StockStatus
from sales.models import SalesOpportunity, SalesStage

_SALES_ROLES = (Role.MANAGER, Role.MARKETING)

#: Statuses that represent real sales (draft / void excluded).
SALES_INVOICE_STATUSES = (
    InvoiceStatus.SENT,
    InvoiceStatus.PAID,
    InvoiceStatus.OVERDUE,
)


# ---------------------------------------------------------------------------
# Data builders
# ---------------------------------------------------------------------------


def _invoice_queryset():
    return Invoice.objects.filter(status__in=SALES_INVOICE_STATUSES)


def _latest_unit_prices():
    """``{stock_item_id: last sold unit_price}`` for indicative stock value."""
    prices = {}
    lines = (
        InvoiceLine.objects.filter(
            stock_item__isnull=False,
            invoice__status__in=SALES_INVOICE_STATUSES,
        )
        .order_by("invoice__issued_on", "id")
        .values_list("stock_item_id", "unit_price")
    )
    # Ascending order means the last assignment is the most recent price.
    for stock_item_id, unit_price in lines:
        prices[stock_item_id] = unit_price
    return prices


def _stock_rows():
    """Units + indicative value for every ``StockStatus`` (zeros included)."""
    prices = _latest_unit_prices()
    buckets = {
        status.value: {
            "status": status.value,
            "label": status.label,
            "items": 0,
            "units": 0,
            "value": ZERO,
        }
        for status in StockStatus
    }
    for item in StockItem.objects.all():
        bucket = buckets[item.status]
        bucket["items"] += 1
        bucket["units"] += item.quantity
        bucket["value"] += Decimal(item.quantity) * prices.get(
            item.pk, ZERO
        )
    rows = [buckets[status.value] for status in StockStatus]
    return rows, sum((row["units"] for row in rows), 0), sum(
        (row["value"] for row in rows), ZERO
    )


def _sales_rows(invoices, start, end, granularity):
    rows = bucket_series(
        invoices,
        start,
        end,
        granularity,
        date_of=lambda invoice: invoice.issued_on,
        value_of={
            "sales": lambda invoice: invoice.subtotal,
            "tax": lambda invoice: invoice.tax,
        },
    )
    counts = {}
    for invoice in invoices:
        key = period_key(invoice.issued_on, granularity)
        counts[key] = counts.get(key, 0) + 1
    for row in rows:
        row["invoices"] = counts.get(row["key"], 0)
        row["total"] = row["sales"] + row["tax"]
    return rows


def _trend_rows(end):
    """Rolling 12 monthly buckets ending in ``end``'s month."""
    start = shift_months(month_start(end), -11)
    invoices = _invoice_queryset().filter(
        issued_on__gte=start, issued_on__lte=end
    )
    rows = bucket_series(
        invoices,
        start,
        end,
        "monthly",
        date_of=lambda invoice: invoice.issued_on,
        value_of={"sales": lambda invoice: invoice.subtotal},
    )
    counts = {}
    for invoice in invoices:
        key = period_key(invoice.issued_on, "monthly")
        counts[key] = counts.get(key, 0) + 1
    for row in rows:
        row["invoices"] = counts.get(row["key"], 0)
    return rows


def _funnel_rows(start, end):
    """Count + value per stage for opportunities closing inside the range."""
    values = {
        row["stage"]: row
        for row in SalesOpportunity.objects.filter(
            expected_close_date__gte=start,
            expected_close_date__lte=end,
        )
        .values("stage")
        .annotate(count=Count("id"), amount=Sum("amount"))
    }
    rows = []
    for stage in SalesStage:
        bucket = values.get(stage.value, {})
        rows.append(
            {
                "stage": stage.value,
                "label": stage.label,
                "count": bucket.get("count", 0),
                "amount": bucket.get("amount") or ZERO,
            }
        )
    return rows


def _report_data(start, end, granularity):
    invoices = _invoice_queryset().filter(
        issued_on__gte=start, issued_on__lte=end
    )
    totals = invoices.aggregate(
        sales=Sum("subtotal"), tax=Sum("tax"), count=Count("id")
    )
    stock_rows, stock_units, stock_value = _stock_rows()
    sales_rows = _sales_rows(invoices, start, end, granularity)
    trend_rows = _trend_rows(end)
    funnel_rows = _funnel_rows(start, end)
    return {
        "stock_rows": stock_rows,
        "stock_units": stock_units,
        "stock_value": stock_value,
        "sales_rows": sales_rows,
        "sales_totals": {
            "sales": totals["sales"] or ZERO,
            "tax": totals["tax"] or ZERO,
            "count": totals["count"] or 0,
            "total": (totals["sales"] or ZERO) + (totals["tax"] or ZERO),
        },
        "trend_rows": trend_rows,
        "trend_total": sum((row["sales"] for row in trend_rows), ZERO),
        "funnel_rows": funnel_rows,
        "funnel_total": sum((row["amount"] for row in funnel_rows), ZERO),
    }


def _resolve(request):
    start, end, label = parse_range(request)
    granularity = normalise_granularity(
        request.GET.get("granularity"), default_granularity(start, end)
    )
    return start, end, label, granularity, _report_data(start, end, granularity)


def _export_urls(request):
    base = reverse("sales:reports_sales_export")
    return {
        table: url_with_query(base, request, table=table)
        for table in ("inventory", "sales", "trend", "funnel")
    }


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@role_required(*_SALES_ROLES)
def reports_sales(request):
    """M10 — stock value by status, sales by period, trend and funnel."""
    start, end, label, granularity, data = _resolve(request)
    return render(
        request,
        "reports/sales_report.html",
        {
            "page_title": "Sales & inventory report",
            "date_start": start,
            "date_end": end,
            "range_label": label,
            "granularity": granularity,
            "preset": request.GET.get("preset", ""),
            "preset_chips": preset_chips(request),
            "granularity_chips": granularity_chips(request, granularity),
            "export_urls": _export_urls(request),
            **data,
        },
    )


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


@role_required(*_SALES_ROLES)
def reports_sales_export(request):
    """CSV for the requested table, with exactly the on-screen filters."""
    _start, _end, _label, _granularity, data = _resolve(request)
    table = (request.GET.get("table") or "sales").strip().lower()

    if table == "inventory":
        return csv_response(
            "inventory_by_status.csv",
            ["Status", "Products", "Units", "Indicative value"],
            [
                [
                    row["label"],
                    row["items"],
                    row["units"],
                    amount_str(row["value"]),
                ]
                for row in data["stock_rows"]
            ],
        )
    if table == "trend":
        return csv_response(
            "sales_trend_12m.csv",
            ["Month", "Invoices", "Sales"],
            [
                [row["period"], row["invoices"], amount_str(row["sales"])]
                for row in data["trend_rows"]
            ],
        )
    if table == "funnel":
        return csv_response(
            "stage_funnel.csv",
            ["Stage", "Deals", "Value"],
            [
                [row["label"], row["count"], amount_str(row["amount"])]
                for row in data["funnel_rows"]
            ],
        )
    return csv_response(
        "sales_by_period.csv",
        ["Period", "Invoices", "Sales", "Tax", "Total"],
        [
            [
                row["period"],
                row["invoices"],
                amount_str(row["sales"]),
                amount_str(row["tax"]),
                amount_str(row["total"]),
            ]
            for row in data["sales_rows"]
        ],
    )