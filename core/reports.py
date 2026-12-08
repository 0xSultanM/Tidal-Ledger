"""Shared report plumbing for the reports hub (WP-4.4 — M10/H11).

Every report screen (finance, sales & inventory, ticket satisfaction) uses the
same three primitives so a preset means the same thing everywhere and a CSV can
never disagree with the table it was exported from:

* :func:`parse_range` — ``this_month`` / ``quarter`` / ``year`` / ``custom``
  presets plus explicit ``start`` / ``end`` dates, returning an inclusive
  ``(start, end, label)`` triple.  ``as_of`` is injectable so tests never
  drift with the wall clock.
* :func:`csv_response` — UTF-8-BOM ``text/csv`` download (Excel-safe Bengali and
  ``৳`` text, 01 §2.9).
* :func:`bucket_series` — date-bucketed sums (daily / weekly / monthly) with
  empty buckets included, so a report table and an export share one shape.

:func:`reports_hub` lives here too: the hub is the only report route that
belongs to no single business app, so it sits with the helpers and is mounted
from ``core/urls.py`` as ``/reports/`` (name ``reports_hub``).
"""

from __future__ import annotations

import calendar
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.models import Role
from core.mixins import role_required

ZERO = Decimal("0.00")

#: Preset keys accepted by ``?preset=`` (anything else falls back to this month).
PRESET_LABELS = {
    "this_month": "This month",
    "quarter": "This quarter",
    "year": "This year",
    "custom": "Custom range",
}
PRESETS = tuple(PRESET_LABELS)

#: Bucket sizes for the P&L / sales-by-period tables.
GRANULARITIES = (
    ("daily", "Daily"),
    ("weekly", "Weekly"),
    ("monthly", "Monthly"),
)
GRANULARITY_VALUES = tuple(value for value, _label in GRANULARITIES)


# ---------------------------------------------------------------------------
# Date ranges
# ---------------------------------------------------------------------------


def quarter_start(day: date) -> date:
    """First day of the calendar quarter containing ``day``."""
    month = ((day.month - 1) // 3) * 3 + 1
    return date(day.year, month, 1)


def month_start(day: date) -> date:
    """First day of the month containing ``day``."""
    return date(day.year, day.month, 1)


def shift_months(day: date, months: int) -> date:
    """First day of the month ``months`` away from ``day`` (negative = back)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def parse_range(request, *, as_of=None):
    """Return an inclusive ``(start, end, label)`` for the report page.

    Presets are clamped to ``as_of`` (default: today) so a report never shows
    future entries.  ``custom`` reads ``start`` / ``end`` from the query string;
    a missing or inverted pair falls back to the current month / swaps the
    bounds.  Explicit dates without ``preset`` are treated as ``custom``.
    """
    today = as_of or timezone.localdate()
    raw = (request.GET.get("preset") or "").strip().lower()
    explicit_start = parse_date((request.GET.get("start") or "").strip())
    explicit_end = parse_date((request.GET.get("end") or "").strip())
    if not raw and (explicit_start or explicit_end):
        raw = "custom"
    if raw not in PRESET_LABELS:
        raw = "this_month"

    if raw == "this_month":
        start, end = month_start(today), today
    elif raw == "quarter":
        start, end = quarter_start(today), today
    elif raw == "year":
        start, end = date(today.year, 1, 1), today
    else:
        start = explicit_start or month_start(today)
        end = explicit_end or today
        if end < start:
            start, end = end, start

    label = f"{PRESET_LABELS[raw]} · {start:%d/%m/%Y} – {end:%d/%m/%Y}"
    return start, end, label


def preset_key(request) -> str:
    """Normalised preset for the chips / export links (mirrors parse_range)."""
    raw = (request.GET.get("preset") or "").strip().lower()
    if raw in PRESET_LABELS:
        return raw
    if (request.GET.get("start") or "").strip() or (
        request.GET.get("end") or ""
    ).strip():
        return "custom"
    return "this_month"


def normalise_granularity(raw, default="daily"):
    """Return a supported granularity, falling back to ``default``."""
    value = (raw or "").strip().lower()
    return value if value in GRANULARITY_VALUES else default


# ---------------------------------------------------------------------------
# Query-string helpers (chips + exports always carry the same filters)
# ---------------------------------------------------------------------------


def query_with(request, **overrides):
    """Current query string with ``overrides`` applied (None/"" removes a key)."""
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in overrides.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return params.urlencode()


def url_with_query(url, request, **overrides):
    """Append the current filters (with overrides) to ``url``."""
    querystring = query_with(request, **overrides)
    return f"{url}?{querystring}" if querystring else url


def preset_chips(request):
    """Chip list for the four presets (custom keeps an existing range)."""
    active = preset_key(request)
    chips = []
    for key in PRESETS:
        chip = {
            "label": PRESET_LABELS[key],
            "active": active == key,
            "url": "?" + query_with(request, preset=key),
        }
        chips.append(chip)
    return chips


def granularity_chips(request, current):
    """Chip list for daily / weekly / monthly."""
    return [
        {
            "label": label,
            "active": current == value,
            "url": "?" + query_with(request, granularity=value),
        }
        for value, label in GRANULARITIES
    ]


def default_granularity(start, end):
    """Keep a year-long daily table from becoming 365 rows by default."""
    span = max((end - start).days, 0)
    if span > 92:
        return "monthly"
    if span > 31:
        return "weekly"
    return "daily"


# ---------------------------------------------------------------------------
# Date-bucketed aggregation
# ---------------------------------------------------------------------------


def period_key(value, granularity):
    """Bucket key for a date/datetime: ``2026-12-08`` / ``2026-W49`` / ``2026-12``."""
    if isinstance(value, datetime):
        value = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    if granularity == "monthly":
        return f"{value.year:04d}-{value.month:02d}"
    if granularity == "weekly":
        iso = value.isocalendar()
        return f"{iso.year:04d}-W{iso.week:02d}"
    return value.isoformat()


def period_label(key, granularity):
    """Human label for a bucket key (used by both the table and the CSV)."""
    if granularity == "monthly":
        year, month = key.split("-")
        return f"{calendar.month_abbr[int(month)]} {year}"
    if granularity == "weekly":
        year, week = key.split("-W")
        monday = date.fromisocalendar(int(year), int(week), 1)
        return f"Week of {monday:%d/%m/%Y}"
    year, month, day = key.split("-")
    return f"{day}/{month}/{year}"


def period_keys(start, end, granularity):
    """Every bucket key between ``start`` and ``end`` (inclusive), in order."""
    keys = []
    if granularity == "monthly":
        cursor = month_start(start)
        while cursor <= end:
            keys.append(period_key(cursor, granularity))
            cursor = shift_months(cursor, 1)
        return keys
    if granularity == "weekly":
        cursor = start - timedelta(days=start.weekday())
        while cursor <= end:
            keys.append(period_key(cursor, granularity))
            cursor += timedelta(days=7)
        return keys
    cursor = start
    while cursor <= end:
        keys.append(period_key(cursor, granularity))
        cursor += timedelta(days=1)
    return keys


def bucket_series(items, start, end, granularity, *, date_of, value_of):
    """Sum ``value_of`` getters into ``date_of(item)`` buckets.

    ``value_of`` maps a field name to a callable.  Returns one dict per bucket
    with ``period`` (label), ``key`` and the summed fields; empty buckets are
    included with ``Decimal("0.00")`` so tables and charts never have gaps.
    """
    buckets = {
        key: {"key": key, "period": period_label(key, granularity), **{
            name: ZERO for name in value_of
        }}
        for key in period_keys(start, end, granularity)
    }
    for item in items:
        key = period_key(date_of(item), granularity)
        bucket = buckets.get(key)
        if bucket is None:
            continue
        for name, getter in value_of.items():
            bucket[name] += getter(item)
    return list(buckets.values())


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


def amount_str(value):
    """Machine-readable two-place amount for CSV cells (no ``৳`` glyph)."""
    if value is None or value == "":
        value = ZERO
    return f"{Decimal(str(value)):.2f}"


def csv_response(filename, header, rows):
    """Return a UTF-8-BOM ``text/csv`` download.

    The BOM is written before the header so Excel on Windows opens Bengali
    names and currency text correctly (01 §2.9).  ``rows`` may be any iterable
    of sequences.
    """
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return response


# ---------------------------------------------------------------------------
# Reports hub (M10) — cards filtered by the viewer's role
# ---------------------------------------------------------------------------

_HUB_ROLES = (
    Role.MANAGER,
    Role.HR_FINANCE,
    Role.SUPPORT,
    Role.MARKETING,
)


def hub_cards(role):
    """Cards visible to ``role`` (02 §2.4: Reports for M/H, cards per role)."""
    role = str(role)
    cards = []
    if role in (Role.MANAGER, Role.HR_FINANCE):
        cards.append(
            {
                "key": "finance",
                "title": "Financial report",
                "description": (
                    "Daily, weekly or monthly inflow, outflow and net from the "
                    "ledger; top-selling products and AR/AP aging at a glance."
                ),
                "action": "Open financial report",
                "url": reverse("finance:reports_finance"),
            }
        )
    if role in (Role.MANAGER, Role.MARKETING):
        cards.append(
            {
                "key": "sales",
                "title": "Sales & inventory report",
                "description": (
                    "Stock units and indicative value by status, plus sales by "
                    "period for the selected date range."
                ),
                "action": "Open sales report",
                "url": reverse("sales:reports_sales"),
            }
        )
        cards.append(
            {
                "key": "trend",
                "title": "12-month sales trend",
                "description": (
                    "Rolling twelve-month sales trend and the stage funnel, "
                    "printable and exportable as CSV."
                ),
                "action": "Open trend report",
                "url": reverse("sales:reports_sales") + "#trend",
            }
        )
    if role in (Role.MANAGER, Role.SUPPORT):
        cards.append(
            {
                "key": "support",
                "title": "Client satisfaction report",
                "description": (
                    "Ticket volume by status and source, average first response "
                    "and the resolution rate for the selected range."
                ),
                "action": "Open ticket report",
                "url": reverse("support:reports_support"),
            }
        )
    return cards


@role_required(*_HUB_ROLES)
def reports_hub(request):
    """M10 — every report in one place, filtered server-side by role."""
    return render(
        request,
        "reports/hub.html",
        {
            "page_title": "Reports",
            "cards": hub_cards(request.user.role),
        },
    )