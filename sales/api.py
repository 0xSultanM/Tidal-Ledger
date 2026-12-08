"""JSON serialization helpers (``serialize_x(obj) -> dict``).

Sales owns the pipeline/funnel numbers, so the stage-row shape lives here
(01 §2.2 — no DRF). The dashboard endpoint composes these rows with its own
totals; the helper stays a pure function so it can be cached and unit-tested
without a request.
"""

from __future__ import annotations

from decimal import Decimal

from .models import SalesStage


def serialize_stage_row(row) -> dict:
    """One funnel stage: enum value, display label, deal count and BDT value.

    ``row`` is a ``values("stage").annotate(count=, value=)`` dict from the
    service layer; the label comes from ``SalesStage`` so callers never
    hard-code presentation strings.
    """
    value = row.get("value") or Decimal("0.00")
    return {
        "stage": row["stage"],
        "label": SalesStage(row["stage"]).label,
        "count": int(row.get("count") or 0),
        "value": f"{Decimal(value):.2f}",
    }