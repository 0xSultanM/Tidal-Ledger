"""JSON serialization helpers (``serialize_x(obj) -> dict``).

WP-2.8's four dashboard endpoints all share one contract: the service layer
returns Python primitives / querysets, this module turns them into the stable
JSON keys documented on each helper, and ``views_api`` stays a thin
``JsonResponse`` wrapper (01 §2.2 — no DRF).

Money is serialized as a two-place string (``"45000.00"``) so paise survive a
``JSON.parse`` round-trip; Chart.js configs use floats because charts do not
need exact paise. Dates are ISO-8601.
"""

from __future__ import annotations

import calendar
import json
from decimal import Decimal

from automation import api as automation_api
from sales import api as sales_api
from support import api as support_api

from .services import CACHE_TTL, ZERO  # re-exported for the endpoint docs

__all__ = [
    "CACHE_TTL",
    "aging_config",
    "serialize_cashflow",
    "serialize_festivals",
    "serialize_funnel",
    "serialize_incoming_orders",
    "serialize_leads",
    "serialize_stock_overview",
    "serialize_summary",
    "serialize_tickets",
]


def _money(value) -> str:
    """Decimal/None → ``"0.00"``-style string."""
    amount = value if isinstance(value, Decimal) else Decimal(str(value or 0))
    return f"{amount:.2f}"


def _month_label(month_key: str) -> str:
    """``"2026-01"`` → ``"Jan 26"`` for the chart x-axis."""
    year, month = month_key.split("-")
    return f"{calendar.month_abbr[int(month)]} {year[2:]}"


# ---------------------------------------------------------------------------
# /api/dashboard/summary.json
# ---------------------------------------------------------------------------
def serialize_summary(data: dict) -> dict:
    """KPI tiles: stock, supply, AR/AP, tickets and sales.

    Keys: ``stock_value``, ``stock_count``, ``stock_units``, ``low_stock``,
    ``out_of_stock``, ``in_transit_orders``, ``overdue_shipments``,
    ``receivables_due``, ``receivables_count``, ``receivables_overdue``,
    ``receivables_overdue_total``, ``payables_due``, ``payables_count``,
    ``payables_overdue``, ``payables_overdue_total``, ``open_tickets``,
    ``pending_customer``, ``resolved_today``, ``won_this_month``,
    ``won_this_month_count``, ``pipeline_value``, ``pipeline_count``,
    ``currency`` and ``role``.
    """
    return {
        "role": getattr(data.get("role"), "value", data.get("role")),
        "currency": "BDT",
        "stock_value": _money(data.get("stock_value")),
        "stock_count": int(data.get("stock_count") or 0),
        "stock_units": int(data.get("stock_units") or 0),
        "low_stock": int(data.get("low_stock") or 0),
        "out_of_stock": int(data.get("out_of_stock") or 0),
        "in_transit_orders": int(data.get("in_transit_orders") or 0),
        "overdue_shipments": int(data.get("overdue_shipments") or 0),
        "receivables_due": _money(data.get("receivables_due")),
        "receivables_count": int(data.get("receivables_count") or 0),
        "receivables_overdue": int(data.get("receivables_overdue") or 0),
        "receivables_overdue_total": _money(
            data.get("receivables_overdue_total")
        ),
        "payables_due": _money(data.get("payables_due")),
        "payables_count": int(data.get("payables_count") or 0),
        "payables_overdue": int(data.get("payables_overdue") or 0),
        "payables_overdue_total": _money(data.get("payables_overdue_total")),
        "open_tickets": int(data.get("open_tickets") or 0),
        "pending_customer": int(data.get("pending_customer") or 0),
        "resolved_today": int(data.get("resolved_today") or 0),
        "won_this_month": _money(data.get("won_this_month")),
        "won_this_month_count": int(data.get("won_this_month_count") or 0),
        "pipeline_value": _money(data.get("pipeline_value")),
        "pipeline_count": int(data.get("pipeline_count") or 0),
    }


# ---------------------------------------------------------------------------
# /api/dashboard/stock.json
# ---------------------------------------------------------------------------
def serialize_stock_item(item) -> dict:
    """One low/out-of-stock row in the stock widget."""
    return {
        "id": item.pk,
        "name": item.name,
        "sku": item.sku,
        "quantity": item.quantity,
        "reorder_level": item.reorder_level,
        "status": item.status,
        "status_label": item.get_status_display(),
        "location": item.location,
        "supplier": item.supplier.name if item.supplier_id else None,
    }


def serialize_stock_overview(data: dict) -> dict:
    """Status distribution + low-stock list.

    Keys: ``total_items``, ``total_units``, ``counts`` (status → count),
    ``statuses`` (zero-filled ``[{status, label, count, units}]``) and
    ``low_stock`` (top N low/out rows).
    """
    return {
        "total_items": int(data.get("total_items") or 0),
        "total_units": int(data.get("total_units") or 0),
        "counts": {
            str(status): int(count or 0)
            for status, count in (data.get("counts") or {}).items()
        },
        "statuses": [
            {
                "status": row["status"],
                "label": row["label"],
                "count": int(row.get("count") or 0),
                "units": int(row.get("units") or 0),
            }
            for row in data.get("statuses") or []
        ],
        "low_stock": [
            serialize_stock_item(item) for item in data.get("low_stock") or []
        ],
    }


# ---------------------------------------------------------------------------
# /api/dashboard/incoming.json
# ---------------------------------------------------------------------------
def serialize_supply_order(order, *, as_of) -> dict:
    """One upcoming-ETA row; ``days_until`` is negative when overdue."""
    expected = order.expected_date
    days_until = (expected - as_of).days if expected else None
    return {
        "id": order.pk,
        "reference": order.reference,
        "supplier": order.supplier.name if order.supplier_id else None,
        "kind": order.kind,
        "kind_label": order.get_kind_display(),
        "status": order.status,
        "status_label": order.get_status_display(),
        "expected_date": expected.isoformat() if expected else None,
        "amount": _money(order.amount),
        "days_until": days_until,
        "overdue": bool(days_until is not None and days_until < 0),
    }


def serialize_incoming_orders(data: dict) -> dict:
    """Orders by status + the next ETAs.

    Keys: ``in_transit`` (IN_TRANSIT + AT_CUSTOMS), ``counts`` (status →
    count), ``statuses`` (zero-filled ``[{status, label, count, total}]``) and
    ``upcoming`` (top N non-closed orders with an ETA).
    """
    as_of = data.get("as_of")
    return {
        "in_transit": int(data.get("in_transit") or 0),
        "counts": {
            str(status): int(count or 0)
            for status, count in (data.get("counts") or {}).items()
        },
        "statuses": [
            {
                "status": row["status"],
                "label": row["label"],
                "count": int(row.get("count") or 0),
                "total": _money(row.get("total")),
            }
            for row in data.get("statuses") or []
        ],
        "upcoming": [
            serialize_supply_order(order, as_of=as_of)
            for order in data.get("upcoming") or []
        ],
    }


# ---------------------------------------------------------------------------
# /api/dashboard/cashflow.json
# ---------------------------------------------------------------------------
def serialize_cashflow(series, months: int = 12) -> dict:
    """12-month inflow/outflow series + Chart.js config.

    Keys: ``months``, ``labels`` (``"Jan 26"``), ``rows``
    (``[{month, label, inflow, outflow, net}]`` strings), ``totals`` (strings),
    ``config`` (the object ``charts.js`` consumes) and ``config_json`` (the
    same object pre-serialized for inline ``<script type="application/json">``).
    """
    labels = []
    rows = []
    for row in series:
        label = _month_label(row["month"])
        labels.append(label)
        rows.append(
            {
                "month": row["month"],
                "label": label,
                "inflow": _money(row["inflow"]),
                "outflow": _money(row["outflow"]),
                "net": _money(row["inflow"] - row["outflow"]),
            }
        )

    totals = {
        "inflow": sum((row["inflow"] for row in series), ZERO),
        "outflow": sum((row["outflow"] for row in series), ZERO),
    }
    totals["net"] = totals["inflow"] - totals["outflow"]

    config = {
        "type": "bar",
        "labels": labels,
        "datasets": [
            {
                "label": "Inflow",
                "data": [float(row["inflow"]) for row in series],
            },
            {
                "label": "Outflow",
                "data": [float(row["outflow"]) for row in series],
            },
            {
                "label": "Net",
                "type": "line",
                "data": [
                    float(row["inflow"] - row["outflow"]) for row in series
                ],
                "fill": False,
            },
        ],
    }
    return {
        "months": int(months),
        "labels": labels,
        "rows": rows,
        "totals": {
            "inflow": _money(totals["inflow"]),
            "outflow": _money(totals["outflow"]),
            "net": _money(totals["net"]),
        },
        "config": config,
        "config_json": json.dumps(config, separators=(",", ":")),
    }


# ---------------------------------------------------------------------------
# Manager aging donut (server-rendered chart config, no extra query)
# ---------------------------------------------------------------------------
def aging_config(summary: dict) -> dict:
    """Split AR/AP into current vs overdue for the Manager donut."""
    ar_total = summary.get("receivables_due") or ZERO
    ar_overdue = summary.get("receivables_overdue_total") or ZERO
    ap_total = summary.get("payables_due") or ZERO
    ap_overdue = summary.get("payables_overdue_total") or ZERO

    labels = [
        "Receivables current",
        "Receivables overdue",
        "Payables current",
        "Payables overdue",
    ]
    values = [
        ar_total - ar_overdue,
        ar_overdue,
        ap_total - ap_overdue,
        ap_overdue,
    ]
    config = {
        "type": "doughnut",
        "labels": labels,
        "datasets": [
            {
                "label": "Outstanding",
                "data": [float(value) for value in values],
            }
        ],
    }
    return {
        "labels": labels,
        "values": [_money(value) for value in values],
        "rows": [
            {"label": label, "value": _money(value)}
            for label, value in zip(labels, values)
        ],
        "config": config,
        "config_json": json.dumps(config, separators=(",", ":")),
    }


# ---------------------------------------------------------------------------
# /api/dashboard/funnel.json  (WP-4.1)
# ---------------------------------------------------------------------------
def serialize_funnel(data: dict) -> dict:
    """Opportunity count + value for all seven stages, NEW_LEAD → LOST.

    Keys: ``currency``, ``stages`` (``[{stage, label, count, value}]`` in
    enum order) and ``totals`` (``count`` + BDT ``value``).
    """
    totals = data.get("totals") or {}
    return {
        "currency": "BDT",
        "stages": [
            sales_api.serialize_stage_row(row)
            for row in data.get("stages") or []
        ],
        "totals": {
            "count": int(totals.get("count") or 0),
            "value": _money(totals.get("value")),
        },
    }


# ---------------------------------------------------------------------------
# /api/dashboard/leads.json  (WP-4.1)
# ---------------------------------------------------------------------------
def serialize_leads(data: dict) -> dict:
    """Trailing 12-month lead acquisition + closed-deal trend.

    Keys: ``months``, ``labels`` (``"Jan 26"``), ``rows``
    (``[{month, label, leads, won, lost, won_value, close_rate}]``) and
    ``totals`` (``leads``, ``won``, ``lost``, ``won_value``, ``close_rate``).
    """
    rows = []
    labels = []
    for row in data.get("rows") or []:
        label = _month_label(row["month"])
        labels.append(label)
        rows.append(
            {
                "month": row["month"],
                "label": label,
                "leads": int(row.get("leads") or 0),
                "won": int(row.get("won") or 0),
                "lost": int(row.get("lost") or 0),
                "won_value": _money(row.get("won_value")),
                "close_rate": round(float(row.get("close_rate") or 0), 4),
            }
        )
    totals = data.get("totals") or {}
    return {
        "months": int(data.get("months") or 12),
        "labels": labels,
        "rows": rows,
        "totals": {
            "leads": int(totals.get("leads") or 0),
            "won": int(totals.get("won") or 0),
            "lost": int(totals.get("lost") or 0),
            "won_value": _money(totals.get("won_value")),
            "close_rate": round(float(totals.get("close_rate") or 0), 4),
        },
    }


# ---------------------------------------------------------------------------
# /api/dashboard/tickets.json  (WP-4.1)
# ---------------------------------------------------------------------------
def serialize_tickets(data: dict) -> dict:
    """Ticket status/source mix, SLA aging and average first response.

    Keys: ``total``, ``active``, ``counts`` (``status`` / ``source`` maps),
    ``statuses``, ``sources`` (zero-filled rows) and ``sla``
    (``buckets`` + ``avg_first_response_seconds``, ``null`` when no replies).
    """
    return {
        "total": int(data.get("total") or 0),
        "active": int(data.get("active") or 0),
        "counts": support_api.serialize_ticket_counts(data),
        "statuses": support_api.serialize_ticket_status_rows(data),
        "sources": support_api.serialize_ticket_source_rows(data),
        "sla": support_api.serialize_ticket_sla(data),
    }


# ---------------------------------------------------------------------------
# /api/dashboard/festivals.json  (WP-4.1)
# ---------------------------------------------------------------------------
def serialize_festivals(data: dict) -> dict:
    """Upcoming festivals plus their suggested campaign windows.

    Keys: ``as_of``, ``count``, ``festivals`` (``[{id, name, date, kind,
    kind_label, greeting_tag, days_until, remind_before_days, window_start,
    window_end, window_open, campaign_count}]``) and ``next`` (first row or
    ``null``).
    """
    today = data.get("as_of")
    rows = [
        automation_api.serialize_festival(event, today=today)
        for event in data.get("festivals") or []
    ]
    return {
        "as_of": today.isoformat() if today else None,
        "count": len(rows),
        "festivals": rows,
        "next": rows[0] if rows else None,
    }
