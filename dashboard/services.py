"""Dashboard aggregate helpers (WP-1.6).

Every helper is a plain function returning primitives or small querysets so
the home views stay thin.  The full JSON endpoints (WP-4.1) will reuse these
same helpers; nothing here renders HTML.

Query budget: the home views are expected to stay at or below 15 queries.
Each function below is deliberately one aggregate / one queryset, and the
``select_related`` calls keep list widgets free of N+1 queries.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import (
    Avg,
    Count,
    DecimalField,
    F,
    IntegerField,
    Max,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from automation.models import AutomationRule, Campaign, FestivalEvent
from finance.models import (
    Budget,
    FinanceType,
    Invoice,
    InvoiceStatus,
    LedgerEntry,
    Payable,
    PayrollRun,
    PayrollStatus,
    PayStatus,
    Receivable,
)
from finance.services import cashflow_series
from inventory.models import StockItem, StockStatus
from sales.models import SalesOpportunity, SalesStage
from supplychain.models import OrderStatus, SupplyOrder, SupplyOrderItem
from support.api import first_staff_reply_expression
from support.models import Customer, Ticket

User = get_user_model()

#: Ticket statuses that still need work from the support team.
OPEN_TICKET_STATUSES = (
    Ticket.TicketStatus.NEW,
    Ticket.TicketStatus.OPEN,
    Ticket.TicketStatus.IN_PROGRESS,
)

#: Shipment statuses that count as "in transit" for the monitor widget.
IN_TRANSIT_STATUSES = (
    OrderStatus.IN_TRANSIT,
    OrderStatus.AT_CUSTOMS,
)

#: AR/AP statuses that are still outstanding.
ACTIVE_PAY_STATUSES = (PayStatus.UNPAID, PayStatus.PARTIAL, PayStatus.OVERDUE)

ZERO = Decimal("0.00")


def _money(value):
    """Return a ``Decimal`` (never ``None``) for a ``Sum`` aggregate."""
    return value if value is not None else ZERO


#: Locmem payload cache lifetime. Long enough that a burst of widget fetches
#: shares one aggregate, short enough that a status change appears on the next
#: manual refresh (01 §4.8 / WP-2.8). No version counter: a 3 s TTL is the
#: whole invalidation story, per the work package.
CACHE_TTL = 3


def _count_subquery(queryset):
    """One-row ``COUNT(id)`` scalar subquery for ``.aggregate()``."""
    return Subquery(
        queryset.order_by()
        .values(_anchor=Value(1))
        .annotate(value=Count("id"))
        .values("value")[:1],
        output_field=IntegerField(),
    )


def _sum_subquery(queryset, field="amount", *, filter=None, output_field=None):
    """One-row ``SUM(field)`` scalar subquery for ``.aggregate()``."""
    return Subquery(
        queryset.order_by()
        .values(_anchor=Value(1))
        .annotate(value=Sum(field, filter=filter))
        .values("value")[:1],
        output_field=output_field
        or DecimalField(max_digits=14, decimal_places=2),
    )


def _stock_value_subquery():
    """Best-effort stock valuation in ONE scalar subquery.

    ``StockItem`` has no cost column (schema frozen), so the newest purchase
    price seen on a supply-order line is used as the unit cost; items with no
    purchase history contribute zero.  Documented as an approximation — the
    exact figures always live on order/invoice lines.
    """
    latest_price = (
        SupplyOrderItem.objects.filter(stock_item=OuterRef("pk"))
        .order_by("-order__order_date", "-id")
        .values("unit_price")[:1]
    )
    return Subquery(
        StockItem.objects.annotate(
            latest_price=Coalesce(
                Subquery(
                    latest_price,
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        )
        .order_by()
        .values(_anchor=Value(1))
        .annotate(
            value=Sum(
                F("quantity") * F("latest_price"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )
        .values("value")[:1],
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )


def summary(role=None, *, as_of=None):
    """Return every KPI tile in **one** SQL statement (01 §4.8).

    ``aggregate()`` needs a base table, so the query is anchored on the
    ``accounts_user`` table (always non-empty on a signed-in dashboard) and
    every other source is a scalar ``Subquery``. ``Max()`` wraps each scalar so
    Django treats it as an aggregate expression; an uncorrelated subquery
    returns the same value for every anchor row. This keeps ``summary`` at one
    round-trip instead of one per KPI card; each card is still a single
    aggregate and easily split out if the schema grows.
    """
    today = as_of or timezone.localdate()
    month_start = today.replace(day=1)
    active_receivables = Receivable.objects.exclude(status=PayStatus.PAID)
    active_payables = Payable.objects.exclude(status=PayStatus.PAID)
    overdue_filter = Q(due_date__lt=today)

    values = User.objects.aggregate(
        stock_value=Max(_stock_value_subquery()),
        stock_count=Max(_count_subquery(StockItem.objects.all())),
        stock_units=Max(
            _sum_subquery(
                StockItem.objects.all(), "quantity", output_field=IntegerField()
            )
        ),
        low_stock=Max(
            _count_subquery(
                StockItem.objects.filter(status=StockStatus.LOW_STOCK)
            )
        ),
        out_of_stock=Max(
            _count_subquery(
                StockItem.objects.filter(status=StockStatus.OUT_OF_STOCK)
            )
        ),
        open_tickets=Max(
            _count_subquery(
                Ticket.objects.filter(status__in=OPEN_TICKET_STATUSES)
            )
        ),
        pending_customer=Max(
            _count_subquery(
                Ticket.objects.filter(
                    status=Ticket.TicketStatus.WAITING_CUSTOMER
                )
            )
        ),
        resolved_today=Max(
            _count_subquery(
                Ticket.objects.filter(
                    status=Ticket.TicketStatus.RESOLVED,
                    updated_at__date=today,
                )
            )
        ),
        receivables_due=Max(_sum_subquery(active_receivables)),
        receivables_count=Max(_count_subquery(active_receivables)),
        receivables_overdue=Max(
            _count_subquery(active_receivables.filter(overdue_filter))
        ),
        receivables_overdue_total=Max(
            _sum_subquery(active_receivables, filter=overdue_filter)
        ),
        payables_due=Max(_sum_subquery(active_payables)),
        payables_count=Max(_count_subquery(active_payables)),
        payables_overdue=Max(
            _count_subquery(active_payables.filter(overdue_filter))
        ),
        payables_overdue_total=Max(
            _sum_subquery(active_payables, filter=overdue_filter)
        ),
        in_transit_orders=Max(
            _count_subquery(
                SupplyOrder.objects.filter(status__in=IN_TRANSIT_STATUSES)
            )
        ),
        overdue_shipments=Max(
            _count_subquery(
                SupplyOrder.objects.filter(expected_date__lt=today).exclude(
                    status__in=(OrderStatus.DELIVERED, OrderStatus.CANCELLED)
                )
            )
        ),
        won_this_month=Max(
            _sum_subquery(
                SalesOpportunity.objects.filter(
                    stage=SalesStage.WON, closed_at__gte=month_start
                )
            )
        ),
        won_this_month_count=Max(
            _count_subquery(
                SalesOpportunity.objects.filter(
                    stage=SalesStage.WON, closed_at__gte=month_start
                )
            )
        ),
        pipeline_value=Max(
            _sum_subquery(
                SalesOpportunity.objects.exclude(
                    stage__in=(SalesStage.WON, SalesStage.LOST)
                )
            )
        ),
        pipeline_count=Max(
            _count_subquery(
                SalesOpportunity.objects.exclude(
                    stage__in=(SalesStage.WON, SalesStage.LOST)
                )
            )
        ),
    )

    return {
        "role": role,
        # Best-effort valuation: qty × newest purchase unit price (see
        # _stock_value_subquery; the schema has no cost column by design).
        "stock_value": _money(values["stock_value"]),
        "stock_count": values["stock_count"] or 0,
        "stock_units": values["stock_units"] or 0,
        "low_stock": values["low_stock"] or 0,
        "out_of_stock": values["out_of_stock"] or 0,
        "open_tickets": values["open_tickets"] or 0,
        "pending_customer": values["pending_customer"] or 0,
        "resolved_today": values["resolved_today"] or 0,
        "receivables_due": _money(values["receivables_due"]),
        "receivables_count": values["receivables_count"] or 0,
        "receivables_overdue": values["receivables_overdue"] or 0,
        "receivables_overdue_total": _money(
            values["receivables_overdue_total"]
        ),
        "payables_due": _money(values["payables_due"]),
        "payables_count": values["payables_count"] or 0,
        "payables_overdue": values["payables_overdue"] or 0,
        "payables_overdue_total": _money(values["payables_overdue_total"]),
        "in_transit_orders": values["in_transit_orders"] or 0,
        "overdue_shipments": values["overdue_shipments"] or 0,
        "won_this_month": _money(values["won_this_month"]),
        "won_this_month_count": values["won_this_month_count"] or 0,
        "pipeline_value": _money(values["pipeline_value"]),
        "pipeline_count": values["pipeline_count"] or 0,
    }


#: Backwards-compatible name for the WP-1.6 home view / shell tests.
summary_for = summary


# ---------------------------------------------------------------------------
# Cached payload gateways (WP-2.8 — 3 s locmem cache)
# ---------------------------------------------------------------------------
def _cached(section, builder, *, role=None, params="", ttl=CACHE_TTL):
    """Return a cached payload, building it on a miss.

    Keys are ``dashboard:<section>:<role>:<params>``. The payloads are small
    plain dicts/lists, so locmem pickling is cheap; ``params`` carries the
    date/limit so midnight or a different ``limit`` never reuses a stale row.
    """
    role_key = getattr(role, "value", role) or "-"
    key = f"dashboard:{section}:{role_key}:{params}"
    payload = cache.get(key)
    if payload is None:
        payload = builder()
        cache.set(key, payload, ttl)
    return payload


def cached_summary(role=None, *, as_of=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "summary",
        lambda: summary(role, as_of=today),
        role=role,
        params=today.isoformat(),
        ttl=ttl,
    )


def cached_stock_overview(limit=8, *, as_of=None, role=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "stock",
        lambda: stock_overview(limit, as_of=today),
        role=role,
        params=f"{today.isoformat()}:{limit}",
        ttl=ttl,
    )


def cached_incoming_orders(limit=5, *, as_of=None, role=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "incoming",
        lambda: incoming_orders(limit, as_of=today),
        role=role,
        params=f"{today.isoformat()}:{limit}",
        ttl=ttl,
    )


def cached_cashflow_12m(months=12, *, as_of=None, role=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "cashflow",
        lambda: cashflow_12m(months, as_of=today),
        role=role,
        params=f"{today.isoformat()}:{months}",
        ttl=ttl,
    )


def cached_funnel(role=None, *, as_of=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "funnel",
        opportunity_funnel,
        role=role,
        params=today.isoformat(),
        ttl=ttl,
    )


def cached_leads(months=12, *, as_of=None, role=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "leads",
        lambda: lead_trend(months, as_of=today),
        role=role,
        params=f"{today.isoformat()}:{months}",
        ttl=ttl,
    )


def cached_ticket_stats(role=None, *, as_of=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "tickets",
        ticket_stats,
        role=role,
        params=today.isoformat(),
        ttl=ttl,
    )


def cached_festivals(limit=8, *, as_of=None, role=None, ttl=CACHE_TTL):
    today = as_of or timezone.localdate()
    return _cached(
        "festivals",
        lambda: upcoming_festivals(limit, as_of=today),
        role=role,
        params=f"{today.isoformat()}:{limit}",
        ttl=ttl,
    )


# ---------------------------------------------------------------------------
# Widget aggregate payloads (WP-2.8 JSON endpoints)
# ---------------------------------------------------------------------------
def stock_overview(limit=8, *, as_of=None):
    """Status distribution plus the lowest-stock items (two queries).

    Query 1 groups every item by status (count + units); query 2 fetches the
    LOW/OUT list with the supplier pre-joined for the widget row.
    """
    rows = {
        row["status"]: row
        for row in StockItem.objects.values("status").annotate(
            count=Count("id"), units=Sum("quantity")
        )
    }
    counts = {}
    units = {}
    statuses = []
    for value, label in StockStatus.choices:
        row = rows.get(value, {})
        counts[value] = row.get("count", 0) or 0
        units[value] = row.get("units", 0) or 0
        statuses.append(
            {
                "status": value,
                "label": label,
                "count": counts[value],
                "units": units[value],
            }
        )

    low_stock = list(
        StockItem.objects.filter(
            status__in=(StockStatus.LOW_STOCK, StockStatus.OUT_OF_STOCK)
        )
        .select_related("supplier")
        .order_by("quantity", "name", "id")[:limit]
    )
    return {
        "total_items": sum(counts.values()),
        "total_units": sum(units.values()),
        "counts": counts,
        "statuses": statuses,
        "low_stock": low_stock,
    }


def incoming_orders(limit=5, *, as_of=None):
    """Orders grouped by ``OrderStatus`` plus the next ETAs (two queries).

    ``upcoming`` includes overdue orders (negative ``days_until`` at
    serialization time) so the widget can flag a late shipment instead of
    silently dropping it.
    """
    today = as_of or timezone.localdate()
    rows = {
        row["status"]: row
        for row in SupplyOrder.objects.values("status").annotate(
            count=Count("id"), total=Sum("amount")
        )
    }
    counts = {}
    totals = {}
    statuses = []
    for value, label in OrderStatus.choices:
        row = rows.get(value, {})
        counts[value] = row.get("count", 0) or 0
        totals[value] = _money(row.get("total"))
        statuses.append(
            {
                "status": value,
                "label": label,
                "count": counts[value],
                "total": totals[value],
            }
        )

    upcoming = list(
        SupplyOrder.objects.exclude(
            status__in=(
                OrderStatus.DRAFT,
                OrderStatus.DELIVERED,
                OrderStatus.CANCELLED,
            )
        )
        .filter(expected_date__isnull=False)
        .select_related("supplier")
        .order_by("expected_date", "id")[:limit]
    )
    return {
        "as_of": today,
        "counts": counts,
        "totals": totals,
        "statuses": statuses,
        "in_transit": counts[OrderStatus.IN_TRANSIT]
        + counts[OrderStatus.AT_CUSTOMS],
        "upcoming": upcoming,
    }


def cashflow_12m(months=12, *, as_of=None):
    """Monthly inflow/outflow series, reusing ``finance.services`` (one query)."""
    return cashflow_series(months, as_of=as_of)


# ---------------------------------------------------------------------------
# Marketing / support analytics payloads (WP-4.1)
# ---------------------------------------------------------------------------
def opportunity_funnel():
    """Opportunity count and value per ``SalesStage`` in enum order (one query).

    Stages are zero-filled so the chart always renders all seven steps
    NEW_LEAD → LOST, and ``totals`` sums the rows (not a second query).
    """
    rows = {
        row["stage"]: row
        for row in SalesOpportunity.objects.values("stage").annotate(
            count=Count("id"), value=Sum("amount")
        )
    }
    stages = []
    total_count = 0
    total_value = ZERO
    for value, _label in SalesStage.choices:
        row = rows.get(value) or {}
        count = int(row.get("count") or 0)
        amount = _money(row.get("value"))
        total_count += count
        total_value += amount
        stages.append({"stage": value, "count": count, "value": amount})
    return {
        "stages": stages,
        "totals": {"count": total_count, "value": total_value},
    }


def _month_keys(months, today):
    """``["2025-01", …]`` for the trailing ``months`` window ending today."""
    end_index = today.year * 12 + today.month - 1
    keys = []
    for offset in range(months - 1, -1, -1):
        index = end_index - offset
        keys.append(f"{index // 12:04d}-{index % 12 + 1:02d}")
    return keys


def lead_trend(months=12, *, as_of=None):
    """Leads created and deals closed per month for the trailing window.

    Two grouped aggregates, one per date axis: ``created_at`` answers "how
    many leads arrived", ``closed_at`` answers "what did we win/lose" — they
    cannot share a ``GROUP BY`` because a deal can be created in one month
    and closed in another. Close rate is ``won / (won + lost)``.
    """
    today = as_of or timezone.localdate()
    keys = _month_keys(months, today)
    start = date.fromisoformat(f"{keys[0]}-01")

    created = (
        SalesOpportunity.objects.filter(created_at__date__gte=start)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(leads=Count("id"))
    )
    leads_by_month = {
        row["month"].strftime("%Y-%m"): int(row["leads"] or 0) for row in created
    }

    closed = (
        SalesOpportunity.objects.filter(
            stage__in=(SalesStage.WON, SalesStage.LOST),
            closed_at__gte=start,
        )
        .annotate(month=TruncMonth("closed_at"))
        .values("month", "stage")
        .annotate(count=Count("id"), value=Sum("amount"))
    )
    won_by_month = {}
    lost_by_month = {}
    value_by_month = {}
    for row in closed:
        key = row["month"].strftime("%Y-%m")
        if row["stage"] == SalesStage.WON:
            won_by_month[key] = won_by_month.get(key, 0) + int(row["count"] or 0)
            value_by_month[key] = value_by_month.get(key, ZERO) + _money(
                row["value"]
            )
        else:
            lost_by_month[key] = lost_by_month.get(key, 0) + int(row["count"] or 0)

    rows = []
    for key in keys:
        won = won_by_month.get(key, 0)
        lost = lost_by_month.get(key, 0)
        decided = won + lost
        rows.append(
            {
                "month": key,
                "leads": leads_by_month.get(key, 0),
                "won": won,
                "lost": lost,
                "won_value": value_by_month.get(key, ZERO),
                "close_rate": round(won / decided, 4) if decided else 0.0,
            }
        )

    total_won = sum(row["won"] for row in rows)
    total_lost = sum(row["lost"] for row in rows)
    decided = total_won + total_lost
    return {
        "months": int(months),
        "rows": rows,
        "totals": {
            "leads": sum(row["leads"] for row in rows),
            "won": total_won,
            "lost": total_lost,
            "won_value": sum((row["won_value"] for row in rows), ZERO),
            "close_rate": round(total_won / decided, 4) if decided else 0.0,
        },
    }


def ticket_stats(*, as_of=None):
    """Status/source counts, SLA aging and first-response average (2 queries).

    Query 1 is one conditional aggregate over ``Ticket`` (no joins, so counts
    stay independent); query 2 annotates the first public staff reply and
    averages ``first_reply - created_at``. Aging buckets match the WP-3.5
    inbox: open tickets are bucketed by the age of ``created_at``.
    """
    now = timezone.now()
    active = Q(status__in=OPEN_TICKET_STATUSES)
    fields = {
        "total": Count("id"),
        "active": Count("id", filter=active),
    }
    for value, _label in Ticket.TicketStatus.choices:
        fields[f"status_{value}"] = Count("id", filter=Q(status=value))
    for value, _label in Ticket.TicketSource.choices:
        fields[f"source_{value}"] = Count("id", filter=Q(source=value))
    fields.update(
        age_lt1h=Count(
            "id", filter=active & Q(created_at__gt=now - timedelta(hours=1))
        ),
        age_1to4h=Count(
            "id",
            filter=active
            & Q(
                created_at__gt=now - timedelta(hours=4),
                created_at__lte=now - timedelta(hours=1),
            ),
        ),
        age_4to24h=Count(
            "id",
            filter=active
            & Q(
                created_at__gt=now - timedelta(hours=24),
                created_at__lte=now - timedelta(hours=4),
            ),
        ),
        age_gt24h=Count(
            "id", filter=active & Q(created_at__lte=now - timedelta(hours=24))
        ),
    )
    values = Ticket.objects.aggregate(**fields)

    response = Ticket.objects.annotate(
        first_reply=first_staff_reply_expression()
    ).aggregate(average=Avg(F("first_reply") - F("created_at")))["average"]
    seconds = response.total_seconds() if response is not None else None

    return {
        "total": values["total"] or 0,
        "active": values["active"] or 0,
        "status_counts": {
            value: values[f"status_{value}"] or 0
            for value, _label in Ticket.TicketStatus.choices
        },
        "source_counts": {
            value: values[f"source_{value}"] or 0
            for value, _label in Ticket.TicketSource.choices
        },
        "age_counts": {
            key: values[f"age_{key}"] or 0
            for key in ("lt1h", "1to4h", "4to24h", "gt24h")
        },
        "avg_first_response_seconds": seconds,
    }


def upcoming_festivals(limit=8, *, as_of=None):
    """Next festivals with a campaign count pre-joined (one query, no N+1)."""
    today = as_of or timezone.localdate()
    events = (
        FestivalEvent.objects.filter(date__gte=today)
        .annotate(campaign_count=Count("campaigns"))
        .order_by("date", "id")[:limit]
    )
    return {"as_of": today, "festivals": list(events)}


# ---------------------------------------------------------------------------
# Poll badge counts (GET /_poll/, two queries)
# ---------------------------------------------------------------------------
def poll_counts():
    """Return the topbar badge counts plus a pre-summed ``value`` for app.js.

    ``app.js`` writes ``data.value`` into the poll target; the individual keys
    stay available to other consumers (tests, future endpoints).
    """
    open_tickets = Ticket.objects.filter(status__in=OPEN_TICKET_STATUSES).count()
    low_stock = StockItem.objects.filter(
        status__in=(StockStatus.LOW_STOCK, StockStatus.OUT_OF_STOCK)
    ).count()
    total = open_tickets + low_stock
    return {
        "open_tickets": open_tickets,
        "low_stock": low_stock,
        "value": total,
        "text": str(total),
    }


# ---------------------------------------------------------------------------
# Manager widgets
# ---------------------------------------------------------------------------
def supply_monitor(limit=5):
    """Top in-transit / at-customs shipments for the mini-board."""
    return (
        SupplyOrder.objects.filter(status__in=IN_TRANSIT_STATUSES)
        .select_related("supplier")
        .order_by("expected_date", "id")[:limit]
    )


def team_summary():
    """Active staff count + most recent login, one query."""
    return User.objects.aggregate(
        active=Count("id", filter=Q(is_active=True, is_staff=True)),
        last_login=Max("last_login"),
    )


def _trend_buckets(days, today):
    """Bucket boundaries for the trend chart (daily → weekly → monthly).

    A 30-day manager chart is plotted per day; longer marketing windows are
    grouped so the x-axis stays readable on a phone.
    """
    if days <= 31:
        size = 1
    elif days <= 92:
        size = 7
    else:
        size = 30
    start = today - timedelta(days=days - 1)
    buckets = []
    while start <= today:
        end = min(start + timedelta(days=size - 1), today)
        buckets.append((start, end))
        start = end + timedelta(days=1)
    return buckets


def sales_trend(days=30, *, segment="all", customer_ids=None, as_of=None):
    """Won-deal value over a trailing window (one query).

    ``segment="loyal"`` restricts the series to ``customer_ids`` (the loyal
    top-10 already loaded by the marketing grid), so the widget never adds a
    second query of its own.
    """
    today = as_of or timezone.localdate()
    start = today - timedelta(days=days - 1)
    queryset = SalesOpportunity.objects.filter(
        stage=SalesStage.WON,
        closed_at__gte=start,
        closed_at__lte=today,
    )
    if segment == "loyal" and customer_ids is not None:
        queryset = queryset.filter(customer_id__in=customer_ids)

    totals = {
        row[0]: _money(row[1])
        for row in queryset.values("closed_at")
        .annotate(total=Sum("amount"))
        .values_list("closed_at", "total")
    }

    buckets = _trend_buckets(days, today)
    labels = []
    values = []
    rows = []
    for bucket_start, bucket_end in buckets:
        if bucket_start == bucket_end:
            label = bucket_start.strftime("%d/%m")
        else:
            label = f"{bucket_start:%d/%m}–{bucket_end:%d/%m}"
        value = sum(
            (
                amount
                for day, amount in totals.items()
                if day is not None and bucket_start <= day <= bucket_end
            ),
            ZERO,
        )
        labels.append(label)
        values.append(value)
        rows.append({"label": label, "value": value})

    total = sum(values, ZERO)
    return {
        "days": int(days),
        "segment": segment,
        "start": start,
        "end": today,
        "labels": labels,
        "values": values,
        "rows": rows,
        "total": total,
        "empty": total == ZERO,
    }


# ---------------------------------------------------------------------------
# HR / Finance widgets
# ---------------------------------------------------------------------------
def payroll_snapshot(today=None):
    """This-month payroll totals (paid vs pending) in one aggregate."""
    today = today or timezone.localdate()
    return PayrollRun.objects.filter(
        period_month=today.month, period_year=today.year
    ).aggregate(
        net=Sum(F("gross") - F("deduction")),
        count=Count("id"),
        paid=Count("id", filter=Q(status=PayrollStatus.PAID)),
        pending=Count("id", filter=Q(status=PayrollStatus.DRAFT)),
    )


def overdue_receivables(limit=5, today=None):
    """Oldest overdue receivables, customer pre-joined for display."""
    today = today or timezone.localdate()
    return (
        Receivable.objects.filter(status__in=ACTIVE_PAY_STATUSES, due_date__lt=today)
        .select_related("customer")
        .order_by("due_date", "id")[:limit]
    )


def payables_due_soon(limit=5, today=None, days=14):
    """Payables falling due in the next ``days`` days."""
    today = today or timezone.localdate()
    return (
        Payable.objects.filter(
            status__in=ACTIVE_PAY_STATUSES,
            due_date__range=(today, today + timedelta(days=days)),
        )
        .select_related("supplier")
        .order_by("due_date", "id")[:limit]
    )


def invoice_stats():
    """``[{status, label, count, total}]`` in ``InvoiceStatus`` order."""
    rows = {
        row["status"]: row
        for row in Invoice.objects.values("status").annotate(
            count=Count("id"), total=Sum(F("subtotal") + F("tax"))
        )
    }
    return [
        {
            "status": value,
            "label": label,
            "count": rows.get(value, {}).get("count", 0),
            "total": _money(rows.get(value, {}).get("total")),
        }
        for value, label in InvoiceStatus.choices
    ]


def budgets_this_month(limit=3, today=None):
    """Budget rows for the current month (actual-vs-budget is WP-2.2)."""
    today = today or timezone.localdate()
    return Budget.objects.filter(year=today.year, month=today.month)[:limit]


def _budget_ledger_type(category):
    """Map a budget category to a ``FinanceType`` (``None`` when unmapped)."""
    raw = (category or "").strip()
    if not raw:
        return None
    as_value = raw.upper().replace("-", "_").replace(" ", "_")
    if as_value in FinanceType.values:
        return as_value
    labels = {label.lower(): value for value, label in FinanceType.choices}
    return labels.get(raw.lower())


def budget_overruns(limit=3, today=None):
    """Top budget-vs-actual gaps for this month (two queries).

    One query loads the month's budgets, one groups the ledger by type and
    description. Spend is matched with the same rule as
    ``finance.services.budget_spent`` (mapped category → ledger type, otherwise
    a description match), so the widget stays at two round-trips.
    """
    today = today or timezone.localdate()
    budgets = list(Budget.objects.filter(year=today.year, month=today.month))
    if not budgets:
        return []

    entries = list(
        LedgerEntry.objects.filter(date__year=today.year, date__month=today.month)
        .values("type", "description")
        .annotate(total=Sum("amount"))
    )

    rows = []
    for budget in budgets:
        ledger_type = _budget_ledger_type(budget.category)
        needle = (budget.category or "").strip().lower()
        spent = ZERO
        for entry in entries:
            if ledger_type:
                if entry["type"] == ledger_type:
                    spent += _money(entry["total"])
            elif needle and needle in (entry["description"] or "").lower():
                spent += _money(entry["total"])
        over = spent - budget.amount
        pct = (
            int((spent / budget.amount) * 100)
            if budget.amount
            else 0
        )
        rows.append(
            {
                "category": budget.category,
                "amount": budget.amount,
                "spent": spent,
                "over": over,
                "pct": pct,
                "is_over": over > 0,
            }
        )

    rows.sort(key=lambda row: (row["over"] > 0, row["over"], row["spent"]), reverse=True)
    return rows[:limit]


# ---------------------------------------------------------------------------
# Support widgets
# ---------------------------------------------------------------------------
def ticket_source_counts():
    """Ticket counts for every ``TicketSource`` value, zero-filled."""
    counts = {
        row["source"]: row["count"]
        for row in Ticket.objects.values("source").annotate(count=Count("id"))
    }
    return [
        {
            "value": value,
            "label": label,
            "count": counts.get(value, 0),
        }
        for value, label in Ticket.TicketSource.choices
    ]


def open_threads(limit=5):
    """Oldest open threads (first response is a WP-2.x metric)."""
    return (
        Ticket.objects.filter(status__in=OPEN_TICKET_STATUSES)
        .select_related("customer")
        .order_by("created_at", "id")[:limit]
    )


def my_open_threads(user, limit=5):
    """The signed-in agent's open queue, falling back to unassigned work.

    Two list queries at most (assigned → unassigned) and both rows carry the
    customer pre-joined, so the widget never N+1s.
    """
    base = (
        Ticket.objects.filter(status__in=OPEN_TICKET_STATUSES)
        .select_related("customer")
        .order_by("created_at", "id")
    )
    rows = list(base.filter(assigned_to=user)[:limit])
    if not rows:
        rows = list(base.filter(assigned_to__isnull=True)[:limit])
    return rows


def oldest_unanswered():
    """Oldest active ticket with no public staff reply yet (one query)."""
    return (
        Ticket.objects.filter(status__in=OPEN_TICKET_STATUSES)
        .annotate(first_reply=first_staff_reply_expression())
        .filter(first_reply__isnull=True)
        .select_related("customer")
        .order_by("created_at", "id")
        .first()
    )


def format_seconds(seconds):
    """``3672`` → ``"1h 01m"`` for the first-response stat."""
    if seconds is None:
        return "—"
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return f"{minutes}m"
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


def avg_first_response():
    """Average time to the first public staff reply (one query)."""
    average = Ticket.objects.annotate(
        first_reply=first_staff_reply_expression()
    ).aggregate(average=Avg(F("first_reply") - F("created_at")))["average"]
    seconds = average.total_seconds() if average is not None else None
    return {"seconds": seconds, "display": format_seconds(seconds)}


def pending_customer_threads(limit=5):
    return (
        Ticket.objects.filter(status=Ticket.TicketStatus.WAITING_CUSTOMER)
        .select_related("customer")
        .order_by("updated_at", "id")[:limit]
    )


# ---------------------------------------------------------------------------
# Marketing widgets
# ---------------------------------------------------------------------------
def next_festival(today=None):
    """Next upcoming festival with a ``days_until`` attribute attached.

    Cultural festivals drive greeting campaigns, so they take priority over
    national days/commercial dates when both are upcoming; if no true festival
    is ahead, fall back to the next dated event of any kind.
    """
    today = today or timezone.localdate()
    upcoming = FestivalEvent.objects.filter(date__gte=today)
    festival = (
        upcoming.filter(kind=FestivalEvent.FestivalKind.FESTIVAL)
        .order_by("date", "id")
        .first()
        or upcoming.order_by("date", "id").first()
    )
    if festival:
        festival.days_until = max((festival.date - today).days, 0)
    return festival


def loyal_customers(limit=10):
    """Customers ranked by won-deal value (FR 4.1)."""
    return (
        Customer.objects.annotate(
            won_deals=Count(
                "opportunities",
                filter=Q(opportunities__stage=SalesStage.WON),
            ),
            won_value=Sum(
                "opportunities__amount",
                filter=Q(opportunities__stage=SalesStage.WON),
            ),
        )
        .filter(won_deals__gt=0)
        .order_by("-won_value", "name")[:limit]
    )


def pipeline_stages():
    """Funnel rows in ``SalesStage`` order with count and value."""
    rows = {
        row["stage"]: row
        for row in SalesOpportunity.objects.values("stage").annotate(
            count=Count("id"), total=Sum("amount")
        )
    }
    return [
        {
            "stage": value,
            "label": label,
            "count": rows.get(value, {}).get("count", 0),
            "total": _money(rows.get(value, {}).get("total")),
        }
        for value, label in SalesStage.choices
    ]


def scheduled_campaigns(limit=3):
    return (
        Campaign.objects.filter(status=Campaign.CampaignStatus.SCHEDULED)
        .select_related("festival")
        .order_by("scheduled_at", "id")[:limit]
    )


def active_rules(limit=5):
    return AutomationRule.objects.select_related("campaign", "festival")[:limit]


# ---------------------------------------------------------------------------
# Customer portal widgets
# ---------------------------------------------------------------------------
def customer_tickets(user, limit=10):
    """Tickets belonging to the signed-in customer (or created by them)."""
    qs = Ticket.objects.select_related("customer")
    if getattr(user, "customer_id", None):
        qs = qs.filter(customer_id=user.customer_id)
    else:
        qs = qs.filter(created_by=user)
    return qs.order_by("-updated_at", "-id")[:limit]


def active_offers(limit=4):
    """Sent campaigns double as the customer-facing offer cards (C5)."""
    return Campaign.objects.filter(status=Campaign.CampaignStatus.SENT).order_by(
        "-updated_at", "-id"
    )[:limit]


def customer_invoices(user, limit=3):
    if not getattr(user, "customer_id", None):
        return Invoice.objects.none()
    return Invoice.objects.filter(
        customer_id=user.customer_id,
        status__in=(
            InvoiceStatus.SENT,
            InvoiceStatus.PAID,
            InvoiceStatus.OVERDUE,
        ),
    ).order_by("-issued_on", "-id")[:limit]