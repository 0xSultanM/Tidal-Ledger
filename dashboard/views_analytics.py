"""Marketing analytics dashboard (K1, FR 4.2, WP-4.2).

Server-rendered ``.chart-card`` grid: sales trend, demand by period, pipeline
funnel, lead sources and ticket volume.  The five aggregates are built here
(one query each) so the view can also answer a filtered fragment request for
the range chips without a full page reload.

Filter contract
---------------
``?range=month|quarter|year|all`` selects the bucket window.  The same view
serves two representations:

* a normal GET returns the full page; and
* a GET with ``X-Requested-With: XMLHttpRequest`` returns only
  ``templates/dashboard/analytics_charts.html``, which the inline filter script
  swaps into the grid (02 §6 skeleton→chart).

Nothing in this module writes HTML strings or reaches into sibling lanes'
``views_api``/``services``.  Roles are enforced locally *and* centrally by
``core.middleware.RoleRouteMiddleware`` once ``marketing_analytics`` is added
to ``core.gating.ROLE_ROUTES`` (MANAGER + MARKETING, 02 §2.4 K1).
"""

from __future__ import annotations

import calendar
import json
from datetime import date
from decimal import Decimal

from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone

from accounts.models import Role
from core.mixins import role_required
from sales.models import SalesOpportunity, SalesStage
from support.models import Ticket

ZERO = Decimal("0.00")
ANALYTICS_ROLES = (Role.MANAGER, Role.MARKETING)
RANGE_LABELS = {
    "month": "This month",
    "quarter": "This quarter",
    "year": "This year",
    "all": "All time",
}
DEFAULT_RANGE = "month"


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------
def _month_bounds(year: int, month: int, today: date) -> tuple[date, date]:
    """First/last day of a month, clipped to ``today`` for the current month."""
    start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    end = date(year, month, last_day)
    return start, min(end, today)


def _month_periods(year: int, first_month: int, today: date) -> list[dict]:
    """Month buckets from ``first_month`` through today's month."""
    periods = []
    month = first_month
    while year < today.year or (year == today.year and month <= today.month):
        start, end = _month_bounds(year, month, today)
        periods.append(
            {
                "label": f"{calendar.month_abbr[month]} {year % 100:02d}",
                "start": start,
                "end": end,
            }
        )
        month += 1
        if month > 12:
            month = 1
            year += 1
    return periods


def _periods(range_key: str, today: date) -> list[dict]:
    """Return the chart buckets for one range chip.

    Month uses four weekly buckets (a one-point line is not a trend), the
    other ranges use month buckets.  ``all`` is capped at the last 24 months
    so the x-axis stays legible on a phone.
    """
    if range_key == "month":
        edges = ((1, 7), (8, 14), (15, 21), (22, today.day))
        periods = []
        for start_day, end_day in edges:
            if start_day > today.day:
                break
            periods.append(
                {
                    "label": f"{start_day}-{end_day}",
                    "start": today.replace(day=start_day),
                    "end": today.replace(day=end_day),
                }
            )
        return periods

    if range_key == "quarter":
        first_month = ((today.month - 1) // 3) * 3 + 1
        return _month_periods(today.year, first_month, today)

    if range_key == "year":
        return _month_periods(today.year, 1, today)

    # ``all`` — 24 monthly buckets ending with the current month.
    start_month = today.month - 23
    start_year = today.year
    while start_month <= 0:
        start_month += 12
        start_year -= 1
    return _month_periods(start_year, start_month, today)


def _as_date(value) -> date | None:
    """Normalise a DateField value or an aware datetime to a local date."""
    if value is None:
        return None
    if isinstance(value, date) and not hasattr(value, "hour"):
        return value
    return timezone.localtime(value).date()


def _bucket(dates, periods) -> list[int]:
    """Count ``dates`` into the period whose closed range contains them."""
    counts = [0] * len(periods)
    for value in dates:
        day = _as_date(value)
        if day is None:
            continue
        for index, period in enumerate(periods):
            if period["start"] <= day <= period["end"]:
                counts[index] += 1
                break
    return counts


def _bucket_sum(rows, periods) -> list[Decimal]:
    """Sum ``(date, amount)`` rows into the period buckets."""
    totals = [ZERO] * len(periods)
    for value, amount in rows:
        day = _as_date(value)
        if day is None:
            continue
        for index, period in enumerate(periods):
            if period["start"] <= day <= period["end"]:
                totals[index] += amount or ZERO
                break
    return totals


def _window(periods) -> tuple[date, date]:
    return periods[0]["start"], periods[-1]["end"]


# ---------------------------------------------------------------------------
# Chart builders (one query each)
# ---------------------------------------------------------------------------
def _chart(
    *,
    key,
    title,
    subtitle,
    kind,
    labels,
    datasets,
    rows,
    columns,
    aria,
    bdt=False,
    empty=False,
    span="analytics-span-6",
):
    config = {"type": kind, "labels": labels, "datasets": datasets}
    if not bdt:
        config["bdt"] = False
    return {
        "key": key,
        "title": title,
        "subtitle": subtitle,
        "kind": kind,
        "span": span,
        "aria": aria,
        "empty": empty,
        "labels": labels,
        "config": config,
        "config_json": json.dumps(config, separators=(",", ":")),
        "columns": columns,
        "rows": rows,
    }


def _sales_trend(periods, start, end):
    won = list(
        SalesOpportunity.objects.filter(
            stage=SalesStage.WON,
            closed_at__gte=start,
            closed_at__lte=end,
        ).values_list("closed_at", "amount")
    )
    values = _bucket_sum(won, periods)
    total = sum(values, ZERO)
    labels = [period["label"] for period in periods]
    rows = [
        {"period": period["label"], "value": value}
        for period, value in zip(periods, values)
    ]
    return _chart(
        key="sales-trend",
        title="Sales trend",
        subtitle=f"Won deal value · {_window_label(periods)}",
        kind="line",
        labels=labels,
        datasets=[{"label": "Won value", "data": [float(v) for v in values]}],
        rows=rows,
        columns=[
            {"label": "Period", "key": "period", "type": "primary"},
            {"label": "Won value", "key": "value", "type": "taka"},
        ],
        aria="Won deal value per period for the selected range",
        bdt=True,
        empty=total == ZERO,
        span="analytics-span-7",
    )


def _demand(periods, start, end):
    created = list(
        SalesOpportunity.objects.filter(
            created_at__date__gte=start,
            created_at__date__lte=end,
        ).values_list("created_at", flat=True)
    )
    counts = _bucket(created, periods)
    labels = [period["label"] for period in periods]
    rows = [
        {"period": period["label"], "value": count}
        for period, count in zip(periods, counts)
    ]
    return _chart(
        key="demand",
        title="Demand by period",
        subtitle="New opportunities opened",
        kind="bar",
        labels=labels,
        datasets=[{"label": "New opportunities", "data": counts}],
        rows=rows,
        columns=[
            {"label": "Period", "key": "period", "type": "primary"},
            {"label": "Opportunities", "key": "value", "type": "numeric"},
        ],
        aria="New sales opportunities per period for the selected range",
        empty=not any(counts),
        span="analytics-span-5",
    )


def _pipeline_funnel(start, end):
    counts = {
        row["stage"]: row["count"]
        for row in SalesOpportunity.objects.filter(
            created_at__date__gte=start,
            created_at__date__lte=end,
        )
        .values("stage")
        .annotate(count=Count("id"))
    }
    labels = [label for _value, label in SalesStage.choices]
    values = [counts.get(value, 0) for value, _label in SalesStage.choices]
    rows = [
        {"stage": label, "deals": value}
        for label, value in zip(labels, values)
    ]
    return _chart(
        key="funnel",
        title="Pipeline funnel",
        subtitle="Deals created in the selected range",
        kind="hbar",
        labels=labels,
        datasets=[{"label": "Deals", "data": values}],
        rows=rows,
        columns=[
            {"label": "Stage", "key": "stage", "type": "primary"},
            {"label": "Deals", "key": "deals", "type": "numeric"},
        ],
        aria="Sales pipeline stage counts for the selected range",
        empty=not any(values),
        span="analytics-span-5",
    )


def _lead_sources(start, end):
    counts = {
        row["source"]: row["count"]
        for row in Ticket.objects.filter(
            created_at__date__gte=start,
            created_at__date__lte=end,
        )
        .values("source")
        .annotate(count=Count("id"))
    }
    labels = [label for _value, label in Ticket.TicketSource.choices]
    values = [counts.get(value, 0) for value, _label in Ticket.TicketSource.choices]
    rows = [
        {"source": label, "tickets": value}
        for label, value in zip(labels, values)
    ]
    return _chart(
        key="lead-sources",
        title="Lead sources",
        subtitle="Enquiries by intake channel",
        kind="doughnut",
        labels=labels,
        datasets=[{"label": "Tickets", "data": values}],
        rows=rows,
        columns=[
            {"label": "Channel", "key": "source", "type": "primary"},
            {"label": "Tickets", "key": "tickets", "type": "numeric"},
        ],
        aria="Share of enquiries by intake channel for the selected range",
        empty=not any(values),
        span="analytics-span-7",
    )


def _ticket_volume(periods, start, end):
    created = list(
        Ticket.objects.filter(
            created_at__date__gte=start,
            created_at__date__lte=end,
        ).values_list("created_at", flat=True)
    )
    counts = _bucket(created, periods)
    labels = [period["label"] for period in periods]
    rows = [
        {"period": period["label"], "value": count}
        for period, count in zip(periods, counts)
    ]
    return _chart(
        key="ticket-volume",
        title="Ticket volume",
        subtitle="Inbound conversations",
        kind="line",
        labels=labels,
        datasets=[{"label": "Tickets", "data": counts}],
        rows=rows,
        columns=[
            {"label": "Period", "key": "period", "type": "primary"},
            {"label": "Tickets", "key": "value", "type": "numeric"},
        ],
        aria="Inbound ticket volume per period for the selected range",
        empty=not any(counts),
        span="analytics-span-12",
    )


def _window_label(periods):
    """Human window for the sales chart subtitle (e.g. ``Oct 26 – Dec 26``)."""
    if not periods:
        return "selected range"
    first, last = periods[0]["start"], periods[-1]["end"]
    return f"{first:%b %y} – {last:%b %y}"


# ---------------------------------------------------------------------------
# View
# ---------------------------------------------------------------------------
@role_required(*ANALYTICS_ROLES)
def marketing_analytics(request):
    range_key = request.GET.get("range") or DEFAULT_RANGE
    if range_key not in RANGE_LABELS:
        range_key = DEFAULT_RANGE

    today = timezone.localdate()
    periods = _periods(range_key, today)
    start, end = _window(periods)

    charts = [
        _sales_trend(periods, start, end),
        _demand(periods, start, end),
        _pipeline_funnel(start, end),
        _lead_sources(start, end),
        _ticket_volume(periods, start, end),
    ]

    context = {
        "page_title": "Marketing analytics",
        "dashboard_subtitle": (
            "Sales, demand, pipeline, lead sources and ticket volume "
            "for the selected period."
        ),
        "role_label": request.user.get_role_display(),
        "current_role": request.user.role,
        "poll_count": "",
        "is_customer": False,
        "range_key": range_key,
        "range_label": RANGE_LABELS[range_key],
        "range_chips": [
            {
                "key": key,
                "label": label,
                "active": key == range_key,
                "url": f"?range={key}",
            }
            for key, label in RANGE_LABELS.items()
        ],
        "charts": charts,
        "generated_on": today,
    }

    template = (
        "dashboard/analytics_charts.html"
        if request.headers.get("X-Requested-With") == "XMLHttpRequest"
        else "dashboard/analytics.html"
    )
    return render(request, template, context)