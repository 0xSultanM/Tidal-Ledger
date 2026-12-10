"""Role-aware dashboard home + alert poll endpoint (WP-1.6 / WP-4.5).

``home`` dispatches the five layouts from 02 §7.  It intentionally does not
enforce role access: that is the navigation/gating lane's middleware.  The
view only chooses the layout for the signed-in user's role.

Each layout is assembled from ``dashboard.services`` helpers (one or two
aggregates per widget, no joins that could N+1) so the page stays inside the
15-query budget and every card has a server-rendered fallback.

``poll`` powers the topbar alert badge with open-ticket and low-stock counts.
It is staff-only; customers get a 403 (they never see the badge).
"""

import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from core.templatetags.ui import taka

from . import api, services

ROLE_TEMPLATES = {
    Role.MANAGER: "dashboard/home_manager.html",
    Role.HR_FINANCE: "dashboard/home_hr.html",
    Role.SUPPORT: "dashboard/home_support.html",
    Role.MARKETING: "dashboard/home_marketing.html",
    Role.CUSTOMER: "dashboard/home_customer.html",
}

ROLE_TITLES = {
    Role.MANAGER: "Manager dashboard",
    Role.HR_FINANCE: "HR / Finance dashboard",
    Role.SUPPORT: "Support dashboard",
    Role.MARKETING: "Marketing dashboard",
    Role.CUSTOMER: "Customer portal",
}

ROLE_SUBTITLES = {
    Role.MANAGER: "Stock & supply, funds, security and reports at a glance.",
    Role.HR_FINANCE: "Payroll, aging, invoices and the ledger — today's money tasks.",
    Role.SUPPORT: "Answer the oldest ticket first; the queue is ranked for you.",
    Role.MARKETING: "Trends, campaigns, pipeline and sends.",
    Role.CUSTOMER: "Your requests, offers and recent purchases.",
}

ZERO = Decimal("0.00")

#: Marketing trend windows (02 §7.2 filter chips).
TREND_RANGES = (
    ("30", "30 days", 30),
    ("90", "90 days", 90),
    ("365", "12 months", 365),
)
TREND_SEGMENTS = (("all", "All customers"), ("loyal", "Loyal top-10"))


def _age_label(created_at):
    """Compact age for the support hero card (e.g. ``2d 4h``)."""
    if not created_at:
        return "—"
    delta = timezone.now() - created_at
    days, seconds = delta.days, delta.seconds
    hours = seconds // 3600
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h"
    return f"{max(delta.seconds // 60, 1)}m"


def _trend_payload(trend, *, chips=None, reports_url=""):
    """Attach the Chart.js config + filter chips to a ``sales_trend`` payload."""
    config = {
        "type": "line",
        "labels": trend["labels"],
        "datasets": [
            {
                "label": "Won value",
                "data": [float(value) for value in trend["values"]],
            }
        ],
    }
    return {
        **trend,
        "config_json": json.dumps(config, separators=(",", ":")),
        "chips": chips or [],
        "reports_url": reports_url,
    }


def _trend_chips(active_range, active_segment):
    """Range/segment chip links that re-render the home grid server-side."""
    base = reverse("dashboard:home_view")
    ranges = [
        {
            "label": label,
            "url": f"{base}?trend_range={key}&trend_segment={active_segment}",
            "active": key == active_range,
        }
        for key, label, _days in TREND_RANGES
    ]
    segments = [
        {
            "label": label,
            "url": f"{base}?trend_range={active_range}&trend_segment={key}",
            "active": key == active_segment,
        }
        for key, label in TREND_SEGMENTS
    ]
    return {"ranges": ranges, "segments": segments}


def _manager_context(summary):
    monitor = list(services.supply_monitor(5))
    team = services.team_summary()
    trend = _trend_payload(
        services.sales_trend(30),
        reports_url=reverse("dashboard:marketing_analytics"),
    )
    return {
        "summary": summary,
        "monitor": monitor,
        "team": team,
        "aging": api.aging_config(summary),
        "trend": trend,
        "stat_cards": [
            {
                "label": "Stock value",
                "value": taka(summary["stock_value"]),
                "hint": f'{summary["stock_count"]} SKUs · {summary["stock_units"]} units',
                "url": reverse("inventory:stock_list"),
            },
            {
                "label": "In-transit orders",
                "value": summary["in_transit_orders"],
                "hint": f'{summary["overdue_shipments"]} past expected date',
                "url": reverse("supplychain:order_list") + "?track=incoming",
            },
            {
                "label": "Cash position",
                "value": taka(summary["receivables_due"] - summary["payables_due"]),
                "hint": "Receivables less payables due",
                "url": reverse("finance:finance_overview"),
            },
            {
                "label": "Open tickets",
                "value": summary["open_tickets"],
                "hint": f'{summary["pending_customer"]} waiting on customer',
                "url": reverse("support:ticket_list") + "?status=OPEN",
            },
        ],
    }


def _hr_context(summary):
    payroll = services.payroll_snapshot()
    overdue = list(services.overdue_receivables(5))
    payables = list(services.payables_due_soon(5))
    payables_total = sum((row.amount for row in payables), ZERO)
    invoices = services.invoice_stats()
    budgets = services.budget_overruns(3)
    cashflow = api.serialize_cashflow(services.cashflow_12m(12))
    return {
        "summary": summary,
        "payroll": payroll,
        "overdue_receivables": overdue,
        "payables_due_soon": payables,
        "payables_total": payables_total,
        "invoice_stats": invoices,
        "budgets": budgets,
        "cashflow": cashflow,
    }


def _support_context(summary, user):
    threads = list(services.open_threads(5))
    my_threads = services.my_open_threads(user, 5)
    pending = list(services.pending_customer_threads(5))
    oldest = services.oldest_unanswered()
    return {
        "summary": summary,
        "sources": services.ticket_source_counts(),
        "threads": threads,
        "my_threads": my_threads,
        "pending_threads": pending,
        "oldest": oldest,
        "oldest_age": _age_label(oldest.created_at) if oldest else "—",
        "avg_response": services.avg_first_response(),
    }


def _marketing_context(summary, request):
    festival = services.next_festival()
    loyal = list(services.loyal_customers(10))
    stages = services.pipeline_stages()
    scheduled = list(services.scheduled_campaigns(3))
    rules = list(services.active_rules(5))

    range_key = (request.GET.get("trend_range") or "30").strip()
    segment = (request.GET.get("trend_segment") or "all").strip().lower()
    if range_key not in {key for key, _label, _days in TREND_RANGES}:
        range_key = "30"
    if segment not in {key for key, _label in TREND_SEGMENTS}:
        segment = "all"
    days = next(
        days for key, _label, days in TREND_RANGES if key == range_key
    )
    trend = _trend_payload(
        services.sales_trend(
            days,
            segment=segment,
            customer_ids=[customer.pk for customer in loyal]
            if segment == "loyal"
            else None,
        ),
        chips=_trend_chips(range_key, segment),
        reports_url=reverse("dashboard:marketing_analytics"),
    )

    return {
        "summary": summary,
        "festival": festival,
        "trend": trend,
        "loyal_customers": loyal,
        "loyal_columns": [
            {"label": "Customer", "key": "name", "type": "primary"},
            {"label": "Won deals", "key": "won_deals", "type": "numeric"},
            {"label": "Won value", "key": "won_value", "type": "taka"},
        ],
        "pipeline_stages": stages,
        "scheduled_campaigns": scheduled,
        "rules": rules,
    }


def _customer_context(user):
    tickets = list(services.customer_tickets(user, 10))
    offers = list(services.active_offers(4))
    invoices = list(services.customer_invoices(user, 3))
    open_count = sum(
        1
        for ticket in tickets
        if ticket.status
        in (
            ticket.TicketStatus.NEW,
            ticket.TicketStatus.OPEN,
            ticket.TicketStatus.IN_PROGRESS,
        )
    )
    resolved_count = sum(
        1 for ticket in tickets if ticket.status == ticket.TicketStatus.RESOLVED
    )
    return {
        "tickets": tickets,
        "offers": offers,
        "invoices": invoices,
        "open_count": open_count,
        "resolved_count": resolved_count,
    }


@login_required
def home(request):
    role = getattr(request.user, "role", Role.SUPPORT)
    template = ROLE_TEMPLATES.get(role, ROLE_TEMPLATES[Role.SUPPORT])
    is_customer = role == Role.CUSTOMER

    if is_customer:
        context = _customer_context(request.user)
    else:
        summary = services.summary(role)
        builders = {
            Role.MANAGER: lambda: _manager_context(summary),
            Role.HR_FINANCE: lambda: _hr_context(summary),
            Role.SUPPORT: lambda: _support_context(summary, request.user),
            Role.MARKETING: lambda: _marketing_context(summary, request),
        }
        context = builders.get(role, lambda: _support_context(summary, request.user))()
        context["poll_count"] = (
            summary["open_tickets"]
            + summary["low_stock"]
            + summary["out_of_stock"]
        )

    context.update(
        {
            "page_title": ROLE_TITLES.get(role, "Dashboard"),
            "dashboard_subtitle": ROLE_SUBTITLES.get(role, ""),
            "role_label": request.user.get_role_display(),
            "is_customer": is_customer,
            "current_role": getattr(role, "value", role),
        }
    )
    return render(request, template, context)


@login_required
def poll(request):
    """Global alert badge JSON.  Staff only; customers get a 403."""
    if getattr(request.user, "role", None) == Role.CUSTOMER:
        return HttpResponseForbidden("Staff only.")
    return JsonResponse(services.poll_counts())