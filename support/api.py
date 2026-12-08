"""JSON serializers for the support app (01 §2.2 — no DRF).

Keep these tiny and view-agnostic: a payload dict built here is safe to cache
and pass straight to ``JsonResponse``. The first-response expression is also
kept here because it defines the ticket SLA metric itself (WP-3.5 semantics):
the first *public staff* message, never an internal note or customer reply.
"""

from __future__ import annotations

from django.db.models import Min, Q

from .models import Ticket


def serialize_ticket_brief(ticket):
    """The five-field ticket row the poll endpoint publishes."""
    return {
        "id": ticket.pk,
        "title": ticket.title,
        "status": ticket.status,
        "source": ticket.source,
        "created_at": ticket.created_at.isoformat(timespec="seconds"),
    }


def first_staff_reply_expression():
    """First public staff reply per ticket (internal notes never count)."""
    return Min(
        "messages__created_at",
        filter=Q(messages__sender_user__isnull=False)
        & Q(messages__is_internal_note=False),
    )


#: SLA aging buckets shared by the inbox and the dashboard ticket chart.
SLA_BUCKETS = (
    ("lt1h", "<1h"),
    ("1to4h", "1–4h"),
    ("4to24h", "4–24h"),
    ("gt24h", ">24h"),
)


def serialize_ticket_counts(stats) -> dict:
    """Status/source count maps, zero-filled over the enum choices."""
    status_counts = stats.get("status_counts") or {}
    source_counts = stats.get("source_counts") or {}
    return {
        "status": {
            value: int(status_counts.get(value) or 0)
            for value, _label in Ticket.TicketStatus.choices
        },
        "source": {
            value: int(source_counts.get(value) or 0)
            for value, _label in Ticket.TicketSource.choices
        },
    }


def serialize_ticket_status_rows(stats) -> list[dict]:
    """Status rows for a chart/table: value, label and count."""
    counts = stats.get("status_counts") or {}
    return [
        {"value": value, "label": label, "count": int(counts.get(value) or 0)}
        for value, label in Ticket.TicketStatus.choices
    ]


def serialize_ticket_source_rows(stats) -> list[dict]:
    """Source rows for a chart/table: value, label and count."""
    counts = stats.get("source_counts") or {}
    return [
        {"value": value, "label": label, "count": int(counts.get(value) or 0)}
        for value, label in Ticket.TicketSource.choices
    ]


def serialize_ticket_sla(stats) -> dict:
    """SLA aging buckets plus the average first-response seconds (or null)."""
    counts = stats.get("age_counts") or {}
    seconds = stats.get("avg_first_response_seconds")
    return {
        "buckets": [
            {"key": key, "label": label, "count": int(counts.get(key) or 0)}
            for key, label in SLA_BUCKETS
        ],
        "avg_first_response_seconds": (
            round(float(seconds), 3) if seconds is not None else None
        ),
    }