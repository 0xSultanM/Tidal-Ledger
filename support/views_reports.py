"""Client-satisfaction / ticket report (WP-4.4 — M10, FR 3.1).

Read-only aggregates over tickets created inside the shared report range:

* volume by ``TicketStatus`` and by ``TicketSource`` (every enum value shown,
  zeros included, so the shape never jumps between ranges);
* **resolution rate** = resolved or closed tickets ÷ all tickets in range;
* **average first response** = mean hours from ``Ticket.created_at`` to the
  first staff reply (``TicketMessage.sender_user`` set, not an internal note).
  Tickets with no staff reply are excluded from the average and counted
  separately.

Roles: MANAGER + SUPPORT (01 §5; marketing never receives ticket data).
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from django.shortcuts import render
from django.urls import reverse

from accounts.models import Role
from core.mixins import role_required
from core.reports import ZERO, csv_response, parse_range, preset_chips, url_with_query
from support.models import Ticket

_SUPPORT_ROLES = (Role.MANAGER, Role.SUPPORT)

CLOSED_STATUSES = (
    Ticket.TicketStatus.RESOLVED,
    Ticket.TicketStatus.CLOSED,
)


def _count_rows(counts, choices):
    """One row per enum value with its count (zero rows included)."""
    return [
        {"value": value, "label": label, "count": counts.get(value, 0)}
        for value, label in choices
    ]


def _first_response_hours(tickets):
    """Mean hours to the first staff reply (``None`` when nobody replied)."""
    durations = []
    for ticket in tickets:
        first = next(
            (
                message
                for message in ticket.messages.all()
                if message.sender_user_id and not message.is_internal_note
            ),
            None,
        )
        if first is None:
            continue
        seconds = (first.created_at - ticket.created_at).total_seconds()
        durations.append(max(seconds, 0) / 3600)
    if not durations:
        return None
    return Decimal(str(sum(durations) / len(durations))).quantize(Decimal("0.1"))


def _report_data(start, end):
    tickets = Ticket.objects.filter(
        created_at__date__gte=start, created_at__date__lte=end
    ).prefetch_related("messages")
    ticket_list = list(tickets)
    total = len(ticket_list)
    status_counts = Counter(ticket.status for ticket in ticket_list)
    source_counts = Counter(ticket.source for ticket in ticket_list)
    resolved = sum(1 for ticket in ticket_list if ticket.status in CLOSED_STATUSES)
    rate = (
        (Decimal(resolved) * Decimal("100") / Decimal(total)).quantize(
            Decimal("0.1")
        )
        if total
        else ZERO
    )
    avg = _first_response_hours(ticket_list)
    return {
        "ticket_rows": _count_rows(status_counts, Ticket.TicketStatus.choices),
        "source_rows": _count_rows(source_counts, Ticket.TicketSource.choices),
        "ticket_total": total,
        "resolved_count": resolved,
        "open_count": total - resolved,
        "resolution_rate": rate,
        "resolution_display": f"{rate:.1f}%",
        "avg_first_response": avg,
        "avg_first_response_display": f"{avg:.1f} h" if avg is not None else "—",
        "replied_count": sum(
            1
            for ticket in ticket_list
            if any(
                message.sender_user_id and not message.is_internal_note
                for message in ticket.messages.all()
            )
        ),
    }


def _export_urls(request):
    base = reverse("support:reports_support_export")
    return {
        table: url_with_query(base, request, table=table)
        for table in ("status", "source", "summary")
    }


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@role_required(*_SUPPORT_ROLES)
def reports_support(request):
    """M10 — ticket volume, first-response and resolution rate."""
    start, end, label = parse_range(request)
    return render(
        request,
        "reports/support_report.html",
        {
            "page_title": "Client satisfaction report",
            "date_start": start,
            "date_end": end,
            "range_label": label,
            "preset": request.GET.get("preset", ""),
            "preset_chips": preset_chips(request),
            "export_urls": _export_urls(request),
            **_report_data(start, end),
        },
    )


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


@role_required(*_SUPPORT_ROLES)
def reports_support_export(request):
    """CSV for ticket status / source volume or the summary line."""
    start, end, _label = parse_range(request)
    data = _report_data(start, end)
    table = (request.GET.get("table") or "summary").strip().lower()

    if table == "status":
        return csv_response(
            "tickets_by_status.csv",
            ["Status", "Tickets"],
            [[row["label"], row["count"]] for row in data["ticket_rows"]],
        )
    if table == "source":
        return csv_response(
            "tickets_by_source.csv",
            ["Source", "Tickets"],
            [[row["label"], row["count"]] for row in data["source_rows"]],
        )
    average = data["avg_first_response"]
    return csv_response(
        "client_satisfaction_summary.csv",
        ["Tickets", "Resolved", "Resolution rate %", "Avg first response (h)"],
        [
            [
                data["ticket_total"],
                data["resolved_count"],
                f"{data['resolution_rate']:.1f}",
                "" if average is None else f"{average:.1f}",
            ]
        ],
    )