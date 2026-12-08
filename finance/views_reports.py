"""Financial reports (WP-4.4 — M10/H11, FR 2.2/2.3).

Read-only report screens; no ledger writes originate here.  Three tables share
one date range parsed by :func:`core.reports.parse_range`:

* **P&L summary** — inflow / outflow / net per day, week or month, computed
  from ``LedgerEntry`` and bucketed by :func:`core.reports.bucket_series`.
  Range totals come from one ORM aggregate so the header cards and the table
  footer can never disagree with ``Sum()``.
* **Top-selling products** — ``InvoiceLine`` revenue over issued invoices
  (``SENT`` / ``PAID`` / ``OVERDUE``; drafts and voids are excluded).
* **AR/AP aging** — open payables and receivables bucketed 0–30 / 31–60 /
  61–90 / 90+ as of the range end, reusing ``finance.api`` so the report and
  the aging screens cannot drift.

Every table ships an ``Export selected CSV`` button that carries the current
preset, custom dates and granularity to :func:`reports_finance_export`.
Roles: MANAGER + HR_FINANCE (01 §5).
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Q, Sum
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
    normalise_granularity,
    parse_range,
    preset_chips,
    url_with_query,
)
from finance.api import AGING_BUCKETS, aging_bucket
from finance.models import (
    INFLOW_TYPES,
    OUTFLOW_TYPES,
    InvoiceLine,
    InvoiceStatus,
    LedgerEntry,
    PayStatus,
    Payable,
    Receivable,
)

_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)

#: Invoices whose lines count as a sale for the report (not draft / void).
REVENUE_INVOICE_STATUSES = (
    InvoiceStatus.SENT,
    InvoiceStatus.PAID,
    InvoiceStatus.OVERDUE,
)




# ---------------------------------------------------------------------------
# Data builders (shared by the page and the CSV export)
# ---------------------------------------------------------------------------


def _ledger_totals(entries):
    """Inflow / outflow / net for the filtered ledger (one aggregate)."""
    values = entries.aggregate(
        inflow=Sum("amount", filter=Q(type__in=INFLOW_TYPES)),
        outflow=Sum("amount", filter=Q(type__in=OUTFLOW_TYPES)),
    )
    inflow = values["inflow"] or ZERO
    outflow = values["outflow"] or ZERO
    return {"inflow": inflow, "outflow": outflow, "net": inflow - outflow}


def _summary_rows(entries, start, end, granularity):
    """One P&L row per bucket, with a derived net column."""
    rows = bucket_series(
        entries,
        start,
        end,
        granularity,
        date_of=lambda entry: entry.date,
        value_of={"inflow": lambda entry: entry.amount if entry.is_inflow else ZERO,
                  "outflow": lambda entry: ZERO if entry.is_inflow else entry.amount},
    )
    for row in rows:
        row["net"] = row["inflow"] - row["outflow"]
    return rows


def _top_products(start, end, limit=10):
    """Revenue ranking from invoice lines (quantity × unit_price).

    Aggregated in Python over the (small) report range: ``line_total`` is the
    model property, so paise stay exact and the report cannot drift from the
    invoice screen.
    """
    buckets = {}
    lines = InvoiceLine.objects.filter(
        invoice__issued_on__gte=start,
        invoice__issued_on__lte=end,
        invoice__status__in=REVENUE_INVOICE_STATUSES,
        stock_item__isnull=False,
    ).select_related("stock_item")
    for line in lines:
        bucket = buckets.setdefault(
            line.stock_item_id,
            {
                "sku": line.stock_item.sku,
                "name": line.stock_item.name,
                "quantity": 0,
                "revenue": ZERO,
            },
        )
        bucket["quantity"] += line.quantity
        bucket["revenue"] += line.line_total
    rows = sorted(
        buckets.values(), key=lambda row: (-row["revenue"], row["name"])
    )
    return rows[:limit]


def _bucket_rows(model, as_of):
    """Open items (not PAID) grouped into the shared aging buckets."""
    buckets = {
        bucket["key"]: {"amount": ZERO, "count": 0} for bucket in AGING_BUCKETS
    }
    open_items = model.objects.exclude(status=PayStatus.PAID)
    for item in open_items:
        key = aging_bucket((as_of - item.due_date).days)
        buckets[key]["amount"] += item.amount
        buckets[key]["count"] += 1
    return buckets


def _aging_rows(start, end):
    """Two aging blocks + open totals, as of the range end."""
    payables = _bucket_rows(Payable, end)
    receivables = _bucket_rows(Receivable, end)
    rows = []
    totals = {"count": 0, "amount": ZERO}
    for kind, buckets in (("Payables", payables), ("Receivables", receivables)):
        for bucket in AGING_BUCKETS:
            values = buckets[bucket["key"]]
            rows.append(
                {
                    "kind": kind,
                    "bucket": bucket["label"],
                    "count": values["count"],
                    "amount": values["amount"],
                }
            )
            totals["count"] += values["count"]
            totals["amount"] += values["amount"]
    return rows, totals


def _report_data(start, end, granularity):
    """Everything the finance report needs, built once for page and CSV."""
    entries = LedgerEntry.objects.filter(date__gte=start, date__lte=end)
    summary_rows = _summary_rows(entries, start, end, granularity)
    totals = _ledger_totals(entries)
    products = _top_products(start, end)
    aging_rows, aging_totals = _aging_rows(start, end)
    return {
        "summary_rows": summary_rows,
        "totals": totals,
        "product_rows": products,
        "product_total": sum((row["revenue"] for row in products), ZERO),
        "aging_rows": aging_rows,
        "aging_totals": aging_totals,
    }


def _resolve(request):
    """Range + granularity + data for the current query string."""
    start, end, label = parse_range(request)
    granularity = normalise_granularity(
        request.GET.get("granularity"), default_granularity(start, end)
    )
    return start, end, label, granularity, _report_data(start, end, granularity)


def _export_urls(request):
    base = reverse("finance:reports_finance_export")
    return {
        table: url_with_query(base, request, table=table)
        for table in ("summary", "products", "aging")
    }


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def reports_finance(request):
    """M10/H11 — P&L summary, top products and aging for one range."""
    start, end, label, granularity, data = _resolve(request)
    return render(
        request,
        "reports/finance_report.html",
        {
            "page_title": "Financial report",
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
# CSV export — one endpoint, table selected by ``?table=``
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def reports_finance_export(request):
    """CSV for the requested table, with exactly the on-screen filters."""
    _start, _end, _label, _granularity, data = _resolve(request)
    table = (request.GET.get("table") or "summary").strip().lower()

    if table == "products":
        return csv_response(
            "top_selling_products.csv",
            ["SKU", "Product", "Quantity", "Revenue"],
            [
                [
                    row["sku"],
                    row["name"],
                    row["quantity"],
                    amount_str(row["revenue"]),
                ]
                for row in data["product_rows"]
            ],
        )
    if table == "aging":
        return csv_response(
            "aging_summary.csv",
            ["Kind", "Bucket", "Count", "Amount"],
            [
                [
                    row["kind"],
                    row["bucket"],
                    row["count"],
                    amount_str(row["amount"]),
                ]
                for row in data["aging_rows"]
            ],
        )
    return csv_response(
        "financial_summary.csv",
        ["Period", "Inflow", "Outflow", "Net"],
        [
            [
                row["period"],
                amount_str(row["inflow"]),
                amount_str(row["outflow"]),
                amount_str(row["net"]),
            ]
            for row in data["summary_rows"]
        ],
    )