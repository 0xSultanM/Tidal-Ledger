"""Unified staff inbox, SLA aging and the 5 s poll endpoint (WP-3.5).

S1 from 02 §2.2: one master list for every channel, oldest-first, with
source/status/assignee/age chips, a title/customer search and pagination.
The page keeps the historical ``support:ticket_list`` URL name (nav and the
M1 route matrix point at it) but is backed by this module, never by
``views_tickets.ticket_list``.

``GET /support/poll.json`` (``support:support_poll``) returns ticket counts by
status plus the five newest tickets. The payload is cached in LocMem for
three seconds (01 §2.6) so a five-second browser poll is cheap; the inbox
masthead consumes the same JSON through ``data-poll`` in ``static/js/app.js``.

``?fragment=1`` on the inbox route renders only the list partial, which the
page's small poller swaps when a WhatsApp/Messenger message arrives.
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import (
    Avg,
    Case,
    Count,
    F,
    IntegerField,
    Min,
    Q,
    Value,
    When,
)
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from core.mixins import role_required
from support import api
from support.models import Ticket

PAGE_SIZE = 20

#: Work that still needs a human reply (02 §2.2 S1 default queue).
ACTIVE_STATUSES = (
    Ticket.TicketStatus.NEW,
    Ticket.TicketStatus.OPEN,
    Ticket.TicketStatus.IN_PROGRESS,
)

#: SLA buckets for the oldest-first queue (WP-3.5 acceptance 4).
AGE_BUCKETS = (
    ("lt1h", "<1h"),
    ("1to4h", "1–4h"),
    ("4to24h", "4–24h"),
    ("gt24h", ">24h"),
)
AGE_KEYS = tuple(key for key, _label in AGE_BUCKETS)

#: Poll cache — 3 s is enough for one browser cycle at 5 s (01 §2.6).
POLL_CACHE_KEY = "support:poll:v1"
POLL_CACHE_SECONDS = 3


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------
def _base_queryset():
    return Ticket.objects.select_related("customer", "assigned_to")


def _first_staff_reply():
    """First *public staff* message per ticket (internal notes never count)."""
    return Min(
        "messages__created_at",
        filter=Q(messages__sender_user__isnull=False)
        & Q(messages__is_internal_note=False),
    )


def _normalise_status(request):
    raw = (request.GET.get("status") or "").strip().upper()
    if raw in Ticket.TicketStatus.values:
        return raw
    if raw == "ALL":
        return "ALL"
    return "active"


def _normalise_source(request):
    raw = (request.GET.get("source") or "").strip().upper()
    return raw if raw in Ticket.TicketSource.values else ""


def _normalise_age(request):
    raw = (request.GET.get("age") or "").strip()
    return raw if raw in AGE_KEYS else ""


def _normalise_assignee(request):
    raw = (request.GET.get("assignee") or "").strip()
    lowered = raw.lower()
    if lowered == "me":
        return "me"
    if lowered in {"none", "unassigned"}:
        return "none"
    if raw.isdigit():
        return raw
    return ""


def _age_window(age):
    """Return the ``created_at`` filter for one SLA bucket (or ``None``)."""
    now = timezone.now()
    if age == "lt1h":
        return Q(created_at__gt=now - timedelta(hours=1))
    if age == "1to4h":
        return Q(
            created_at__gt=now - timedelta(hours=4),
            created_at__lte=now - timedelta(hours=1),
        )
    if age == "4to24h":
        return Q(
            created_at__gt=now - timedelta(hours=24),
            created_at__lte=now - timedelta(hours=4),
        )
    if age == "gt24h":
        return Q(created_at__lte=now - timedelta(hours=24))
    return None


def _apply_filters(request):
    """The inbox queryset: search, source, status, assignee, age; oldest first."""
    queryset = _base_queryset()

    query = (request.GET.get("q") or "").strip()
    if query:
        lookup = (
            Q(title__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(customer__company__icontains=query)
        )
        if query.isdigit():
            lookup |= Q(pk=int(query))
        queryset = queryset.filter(lookup)

    source = _normalise_source(request)
    if source:
        queryset = queryset.filter(source=source)

    status = _normalise_status(request)
    if status in Ticket.TicketStatus.values:
        queryset = queryset.filter(status=status)
    elif status == "active":
        queryset = queryset.filter(status__in=ACTIVE_STATUSES)

    assignee = _normalise_assignee(request)
    if assignee == "none":
        queryset = queryset.filter(assigned_to__isnull=True)
    elif assignee == "me":
        queryset = queryset.filter(assigned_to=request.user)
    elif assignee:
        queryset = queryset.filter(assigned_to_id=int(assignee))

    age = _normalise_age(request)
    window = _age_window(age)
    if window is not None:
        queryset = queryset.filter(window)

    # A work pile, not a feed: oldest first, ties broken by id. On the default
    # Active-queue view a brand-new external intake ticket is pinned above the
    # older backlog so a WhatsApp message is visible on page 1 of the live
    # demo; each group still runs oldest-first. Explicit status chips (NEW,
    # OPEN, … and ALL) keep the pure oldest-first order.
    if status == "active":
        return queryset.order_by(
            Case(
                When(status=Ticket.TicketStatus.NEW, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
            "created_at",
            "pk",
        )
    return queryset.order_by("created_at", "pk")


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("fragment", None)
    return params.urlencode()


def _url_with(request, **overrides):
    """Build an inbox URL from the current query string plus overrides."""
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("fragment", None)
    for key, value in overrides.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    base = reverse("support:ticket_list")
    return f"{base}?{encoded}" if encoded else base


def _support_users():
    return (
        get_user_model()
        .objects.filter(role=Role.SUPPORT, is_active=True)
        .order_by("name", "email")
    )


# ---------------------------------------------------------------------------
# Stats — status/source/age counts in one aggregate, response time in a second
# ---------------------------------------------------------------------------
def _queue_stats():
    now = timezone.now()
    today = timezone.localdate()
    active = Q(status__in=ACTIVE_STATUSES)

    values = Ticket.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=active),
        status_new=Count(
            "id", filter=Q(status=Ticket.TicketStatus.NEW)
        ),
        status_open=Count(
            "id", filter=Q(status=Ticket.TicketStatus.OPEN)
        ),
        status_in_progress=Count(
            "id", filter=Q(status=Ticket.TicketStatus.IN_PROGRESS)
        ),
        status_waiting=Count(
            "id", filter=Q(status=Ticket.TicketStatus.WAITING_CUSTOMER)
        ),
        status_resolved=Count(
            "id", filter=Q(status=Ticket.TicketStatus.RESOLVED)
        ),
        status_closed=Count(
            "id", filter=Q(status=Ticket.TicketStatus.CLOSED)
        ),
        src_whatsapp=Count(
            "id",
            filter=active & Q(source=Ticket.TicketSource.WHATSAPP),
        ),
        src_messenger=Count(
            "id",
            filter=active & Q(source=Ticket.TicketSource.MESSENGER),
        ),
        src_email=Count(
            "id", filter=active & Q(source=Ticket.TicketSource.EMAIL)
        ),
        src_phone=Count(
            "id", filter=active & Q(source=Ticket.TicketSource.PHONE)
        ),
        src_portal=Count(
            "id", filter=active & Q(source=Ticket.TicketSource.PORTAL)
        ),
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
        resolved_today=Count(
            "id",
            filter=Q(
                status=Ticket.TicketStatus.RESOLVED,
                updated_at__date=today,
            ),
        ),
    )

    response = Ticket.objects.annotate(
        first_reply=_first_staff_reply()
    ).aggregate(
        average=Avg(F("first_reply") - F("created_at"))
    )["average"]
    seconds = response.total_seconds() if response is not None else None

    values.update(
        avg_first_response_seconds=seconds,
        avg_first_response_display=_format_seconds(seconds),
    )
    return values


def _format_seconds(seconds):
    if seconds is None:
        return "—"
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return f"{minutes}m"
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


# ---------------------------------------------------------------------------
# Chips
# ---------------------------------------------------------------------------
def _source_chips(request, stats, selected):
    chips = [
        {
            "value": "",
            "label": "All sources",
            "count": stats["active"],
            "url": _url_with(request, source=None),
            "active": not selected,
        }
    ]
    for value, label in Ticket.TicketSource.choices:
        chips.append(
            {
                "value": value,
                "label": label,
                "count": stats[f"src_{value.lower()}"],
                "url": _url_with(request, source=value),
                "active": selected == value,
            }
        )
    return chips


def _status_chips(request, stats, selected):
    chips = [
        {
            "value": "active",
            "label": "Active queue",
            "count": stats["active"],
            "url": _url_with(request, status=None),
            "active": selected == "active",
        },
        {
            "value": "ALL",
            "label": "All statuses",
            "count": stats["total"],
            "url": _url_with(request, status="ALL"),
            "active": selected == "ALL",
        },
    ]
    aliases = {
        Ticket.TicketStatus.NEW: "status_new",
        Ticket.TicketStatus.OPEN: "status_open",
        Ticket.TicketStatus.IN_PROGRESS: "status_in_progress",
        Ticket.TicketStatus.WAITING_CUSTOMER: "status_waiting",
        Ticket.TicketStatus.RESOLVED: "status_resolved",
        Ticket.TicketStatus.CLOSED: "status_closed",
    }
    for value, label in Ticket.TicketStatus.choices:
        chips.append(
            {
                "value": value,
                "label": label,
                "count": stats[aliases[value]],
                "url": _url_with(request, status=value),
                "active": selected == value,
            }
        )
    return chips


def _age_chips(request, stats, selected):
    return [
        {
            "key": key,
            "label": label,
            "count": stats[f"age_{key}"],
            "url": _url_with(request, age=key),
            "active": selected == key,
        }
        for key, label in AGE_BUCKETS
    ]


# ---------------------------------------------------------------------------
# S1 — the unified inbox
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.SUPPORT)
def inbox(request):
    queryset = _apply_filters(request)
    status = _normalise_status(request)
    source = _normalise_source(request)
    age = _normalise_age(request)
    assignee = _normalise_assignee(request)

    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    list_context = {
        "page_title": "Ticket inbox",
        "tickets": page_obj.object_list,
        "page_obj": page_obj,
        "query": (request.GET.get("q") or "").strip(),
        "status_filter": status,
        "source_filter": source,
        "age_filter": age,
        "assignee_filter": assignee,
        "assignees": list(_support_users()),
        "querystring": _querystring_without_page(request),
        "total_count": paginator.count,
    }

    # The list partial is also the poll swap target; skip stats when only
    # markup is requested.
    if request.GET.get("fragment") == "1":
        return render(request, "support/_inbox_list.html", list_context)

    stats = _queue_stats()

    # Oldest *unanswered* thread inside the current filters — one click opens it.
    oldest_unanswered = (
        queryset.filter(status__in=ACTIVE_STATUSES)
        .annotate(first_reply=_first_staff_reply())
        .filter(first_reply__isnull=True)
        .select_related("customer")
        .order_by("created_at", "pk")
        .first()
    )

    context = {
        **list_context,
        "active_count": stats["active"],
        "new_count": stats["status_new"],
        "resolved_today": stats["resolved_today"],
        "avg_first_response_display": stats["avg_first_response_display"],
        "avg_first_response_seconds": stats["avg_first_response_seconds"],
        "sla_chips": _age_chips(request, stats, age),
        "sla_total": stats["active"],
        "source_chips": _source_chips(request, stats, source),
        "status_chips": _status_chips(request, stats, status),
        "oldest_unanswered": oldest_unanswered,
        "filters_applied": bool(
            (request.GET.get("q") or "").strip()
            or source
            or status not in ("", "active")
            or age
            or assignee
        ),
    }
    return render(request, "support/inbox.html", context)


# ---------------------------------------------------------------------------
# Poll endpoint — /support/poll.json
# ---------------------------------------------------------------------------
def _build_poll_payload():
    counts = {value: 0 for value, _label in Ticket.TicketStatus.choices}
    for row in Ticket.objects.values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]

    latest = [
        api.serialize_ticket_brief(ticket)
        for ticket in Ticket.objects.order_by("-created_at", "-pk")[:5]
    ]
    unresolved = sum(counts[value] for value in ACTIVE_STATUSES)
    return {
        "counts": counts,
        "unresolved": unresolved,
        "total": sum(counts.values()),
        "latest": latest,
        # ``value`` is what ``static/js/app.js [data-poll]`` writes into the
        # masthead target (it replaces textContent, not markup).
        "value": f"{unresolved} open · {counts[Ticket.TicketStatus.NEW]} new",
        "generated_at": timezone.now().isoformat(timespec="seconds"),
    }


@role_required(Role.MANAGER, Role.SUPPORT)
def support_poll(request):
    payload = cache.get(POLL_CACHE_KEY)
    if payload is None:
        payload = _build_poll_payload()
        cache.set(POLL_CACHE_KEY, payload, POLL_CACHE_SECONDS)

    response = JsonResponse(payload)
    response["Cache-Control"] = "no-store"
    return response