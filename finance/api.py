"""JSON helpers for finance (01 §2.2 — plain ``serialize_x`` functions).

WP-2.2 uses these for the server-rendered cash-flow chart. WP-2.8 will expose
the same ``cashflow_payload()`` behind ``/api/dashboard/cashflow.json``; keeping
the shape here means the page and the future endpoint cannot drift.
"""

from __future__ import annotations

import calendar
import json
from decimal import Decimal

from django.utils import timezone

from finance.models import PayStatus, Payable, Receivable
from finance.services import cashflow_series

ZERO = Decimal("0.00")

#: Aging buckets shared by H5/H6 (02 §4.5 donut, 03 WP-2.6).
#: ``aging_days()`` returns days *past due* (0 when not due), so an item that
#: falls due today belongs to 0–30 and 91 days late belongs to 90+.
AGING_BUCKETS = (
    {"key": "0-30", "label": "0–30 days", "lower": 0, "upper": 30},
    {"key": "31-60", "label": "31–60 days", "lower": 31, "upper": 60},
    {"key": "61-90", "label": "61–90 days", "lower": 61, "upper": 90},
    {"key": "90+", "label": "90+ days", "lower": 91, "upper": None},
)

AGING_MODELS = {"payable": Payable, "receivable": Receivable}


def aging_bucket(days: int) -> str:
    """Return the bucket key for ``days`` past due (0/30/31/90/91 boundaries)."""
    days = max(int(days), 0)
    for bucket in AGING_BUCKETS:
        upper = bucket["upper"]
        if days >= bucket["lower"] and (upper is None or days <= upper):
            return bucket["key"]
    return AGING_BUCKETS[-1]["key"]


def _json_number(value: Decimal) -> float:
    """Decimal → JSON-safe number (charts do not need paise exactness)."""
    return float(value)


def _month_label(month_key: str) -> str:
    """``"2026-01"`` → ``"Jan 26"`` for the chart x-axis."""
    year, month = month_key.split("-")
    return f"{calendar.month_abbr[int(month)]} {year[2:]}"


def serialize_ledger(entry) -> dict:
    """Serialize one ``LedgerEntry`` for a JSON consumer/test."""
    return {
        "id": entry.pk,
        "type": entry.type,
        "type_label": entry.get_type_display(),
        "amount": str(entry.amount),
        "signed_amount": str(entry.signed_amount),
        "is_inflow": entry.is_inflow,
        "date": entry.date.isoformat(),
        "description": entry.description,
        "counterparty": entry.counterparty,
    }


def cashflow_payload(months: int = 12, *, as_of=None) -> dict:
    """Return the chart config + monthly rows for the cash-flow screen.

    ``config`` is exactly what ``static/js/charts.js`` expects inside a
    ``[data-chart]`` host: ``type``, ``labels``, ``datasets`` and optional
    ``options``. The same ``rows`` feed the accessible monthly table, so the
    chart is never the only copy of the data (02 §4.5).
    """
    series = cashflow_series(months, as_of=as_of)
    labels = [_month_label(row["month"]) for row in series]
    rows = [
        {
            "month": row["month"],
            "label": label,
            "inflow": row["inflow"],
            "outflow": row["outflow"],
            "net": row["inflow"] - row["outflow"],
        }
        for row, label in zip(series, labels)
    ]
    config = {
        "type": "bar",
        "labels": labels,
        "datasets": [
            {
                "label": "Inflow",
                "data": [_json_number(row["inflow"]) for row in rows],
            },
            {
                "label": "Outflow",
                "data": [_json_number(row["outflow"]) for row in rows],
            },
            {
                "label": "Net",
                "type": "line",
                "data": [_json_number(row["net"]) for row in rows],
                "fill": False,
            },
        ],
    }
    total_inflow = sum((row["inflow"] for row in rows), Decimal("0.00"))
    total_outflow = sum((row["outflow"] for row in rows), Decimal("0.00"))
    return {
        "labels": labels,
        "rows": rows,
        "totals": {
            "inflow": total_inflow,
            "outflow": total_outflow,
            "net": total_inflow - total_outflow,
        },
        "config": config,
        "config_json": json.dumps(config, separators=(",", ":")),
    }


def aging_payload(kind: str = "payable", *, as_of=None) -> dict:
    """Open-item aging buckets for payables or receivables (H5/H6).

    One query: every open (non-``PAID``) item's ``due_date`` and ``amount`` is
    streamed and bucketed with :func:`aging_bucket`, so bucket counts always
    sum to the open-item total. ``config`` is the Chart.js doughnut payload
    used inside a ``[data-chart]`` host; ``config_json`` is the same mapping
    serialized for the template.
    """
    kind = str(kind or "").strip().lower()
    model = AGING_MODELS.get(kind)
    if model is None:
        raise ValueError(f"Unknown aging kind: {kind!r}.")

    as_of = as_of or timezone.localdate()
    buckets = {
        bucket["key"]: {
            "key": bucket["key"],
            "label": bucket["label"],
            "count": 0,
            "amount": ZERO,
        }
        for bucket in AGING_BUCKETS
    }
    total_count = 0
    total_amount = ZERO
    rows = (
        model.objects.exclude(status=PayStatus.PAID)
        .values_list("due_date", "amount")
        .iterator()
    )
    for due_date, amount in rows:
        days = max((as_of - due_date).days, 0)
        key = aging_bucket(days)
        bucket = buckets[key]
        bucket["count"] += 1
        bucket["amount"] = (bucket["amount"] + amount).quantize(Decimal("0.01"))
        total_count += 1
        total_amount = (total_amount + amount).quantize(Decimal("0.01"))

    ordered = [buckets[bucket["key"]] for bucket in AGING_BUCKETS]
    config = {
        "type": "doughnut",
        "labels": [bucket["label"] for bucket in ordered],
        "datasets": [
            {
                "label": "Outstanding (BDT)",
                "data": [_json_number(bucket["amount"]) for bucket in ordered],
            }
        ],
        "bdt": True,
    }
    return {
        "kind": kind,
        "as_of": as_of.isoformat(),
        "buckets": ordered,
        "total": {"count": total_count, "amount": total_amount},
        "config": config,
        "config_json": json.dumps(config, separators=(",", ":")),
    }


def serialize_budget(budget, spent: Decimal) -> dict:
    """Serialize one budget + its computed spend for JSON/debug consumers."""
    amount = budget.amount
    remaining = amount - spent
    return {
        "id": budget.pk,
        "category": budget.category,
        "year": budget.year,
        "month": budget.month,
        "amount": str(amount),
        "spent": str(spent),
        "remaining": str(remaining),
        "over_budget": spent > amount,
    }