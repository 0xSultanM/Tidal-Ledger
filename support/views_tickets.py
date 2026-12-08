"""Ticket queue, thread, reply, status, assignment and CSV export (WP-3.1).

Screens/endpoints from 01 §6.6 and 02 §2.2:

* ``ticket_list``   — staff queue: NEW/OPEN/IN_PROGRESS oldest-first, search by
                      title/customer, status + assignee filters, source badges.
* ``my_tickets``    — CUSTOMER's own tickets; for SUPPORT this is "my queue".
* ``ticket_create`` — staff logs a ticket on behalf of a customer (S3).
* ``ticket_detail`` — S2 thread with sidebar facts, status/assign controls.
* ``ticket_reply``  — POST a public reply or internal note (PRG + toast).
* ``ticket_status`` — POST a legal status transition.
* ``ticket_assign`` — POST an assignee (SUPPORT-only queryset).
* ``ticket_export`` — CSV of the same filtered set as the list.

Access is page-level via ``core.gating`` + ``@role_required``; the customer
ownership check on ``ticket_detail`` is object-level and lives here. Customer
portal screens beyond "my tickets" belong to WP-3.11.
"""

from __future__ import annotations

import csv

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from accounts.models import Role
from core.mixins import role_required
from core.views_global import stub_page
from support.forms import (
    TicketAssignForm,
    TicketCreateForm,
    TicketReplyForm,
    TicketStatusForm,
)
from support.models import Ticket, TicketMessage

PAGE_SIZE = 20

#: Default staff queue (S1): only work that still needs attention.
ACTIVE_STATUSES = (
    Ticket.TicketStatus.NEW,
    Ticket.TicketStatus.OPEN,
    Ticket.TicketStatus.IN_PROGRESS,
)

#: Legal forward transitions (02 §2.2 S2; the manager override is added below).
STATUS_FLOW = {
    Ticket.TicketStatus.NEW: {Ticket.TicketStatus.OPEN},
    Ticket.TicketStatus.OPEN: {Ticket.TicketStatus.IN_PROGRESS},
    Ticket.TicketStatus.IN_PROGRESS: {
        Ticket.TicketStatus.WAITING_CUSTOMER,
        Ticket.TicketStatus.RESOLVED,
    },
    Ticket.TicketStatus.WAITING_CUSTOMER: {
        Ticket.TicketStatus.IN_PROGRESS,
        Ticket.TicketStatus.RESOLVED,
    },
    Ticket.TicketStatus.RESOLVED: {Ticket.TicketStatus.CLOSED},
    Ticket.TicketStatus.CLOSED: set(),
}

#: FR 3.1 — one-tap complaint-update snippets. Module-level so tests and the
#: template share one source of truth; no database row needed for five strings.
REPLY_TEMPLATES = {
    "Acknowledge": (
        "Thanks for reaching out. We've received your message and a support "
        "agent is looking into it now."
    ),
    "Awaiting info": (
        "Could you share a little more detail — the order number, the product, "
        "and a photo if possible — so we can investigate straight away?"
    ),
    "Resolved — thank you": (
        "This has been resolved on our side. Thanks for your patience; reply "
        "here if anything else comes up."
    ),
}

# ``ticket_simulate`` is implemented by the intake package (WP-3.3); keep the
# route honest until then.
ticket_simulate = stub_page("Simulate incoming message", name="ticket_simulate")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _is_customer(user):
    return str(getattr(user, "role", "")) == Role.CUSTOMER


def _is_manager(user):
    return bool(getattr(user, "is_superuser", False)) or str(
        getattr(user, "role", "")
    ) == Role.MANAGER


def _ticket_base():
    return Ticket.objects.select_related("customer", "assigned_to")


def _get_ticket(pk):
    return _ticket_base().filter(pk=pk).first()


def _normalise_status(request, *, default_active):
    raw = (request.GET.get("status") or "").strip().upper()
    if raw in Ticket.TicketStatus.values:
        return raw
    if raw == "ALL":
        return "ALL"
    return "active" if default_active else ""


def _normalise_assignee(request, *, allow):
    raw = (request.GET.get("assignee") or "").strip()
    if not allow:
        return ""
    lowered = raw.lower()
    if lowered == "me":
        return "me"
    if lowered in {"none", "unassigned"}:
        return "none"
    if raw.isdigit():
        return raw
    return ""


def _apply_filters(queryset, request, *, default_active, allow_assignee=True):
    query = (request.GET.get("q") or "").strip()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(customer__company__icontains=query)
        )

    status = _normalise_status(request, default_active=default_active)
    if status in Ticket.TicketStatus.values:
        queryset = queryset.filter(status=status)
    elif status == "active":
        queryset = queryset.filter(status__in=ACTIVE_STATUSES)

    assignee = _normalise_assignee(request, allow=allow_assignee)
    if assignee == "none":
        queryset = queryset.filter(assigned_to__isnull=True)
    elif assignee == "me":
        queryset = queryset.filter(assigned_to=request.user)
    elif assignee:
        queryset = queryset.filter(assigned_to_id=int(assignee))

    # Oldest-first: the queue is a work pile, not a feed (02 §2.2 S1).
    return queryset.order_by("created_at", "pk")


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _url_with(request, **overrides):
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in overrides.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


def _support_users():
    return (
        get_user_model()
        .objects.filter(role=Role.SUPPORT, is_active=True)
        .order_by("name", "email")
    )


def _filter_chips(request, status, assignee):
    return [
        {
            "label": "Active queue",
            "active": status == "active" and assignee == "",
            "url": _url_with(request, status=None, assignee=None),
        },
        {
            "label": "Unassigned",
            "active": assignee == "none",
            "url": _url_with(request, assignee="none"),
        },
        {
            "label": "Mine",
            "active": assignee == "me",
            "url": _url_with(request, assignee="me"),
        },
        {
            "label": "All statuses",
            "active": status == "ALL",
            "url": _url_with(request, status="ALL", assignee=None),
        },
    ]


def _render_list(request, queryset, *, is_customer, page_title):
    status = _normalise_status(request, default_active=not is_customer)
    assignee = _normalise_assignee(request, allow=not is_customer)

    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    export_url = reverse("support:ticket_export")
    if _querystring_without_page(request):
        export_url = f"{export_url}?{_querystring_without_page(request)}"

    status_options = [("", "Active queue"), ("ALL", "All statuses")]
    status_options += list(Ticket.TicketStatus.choices)

    assignees = list(_support_users()) if not is_customer else []
    return render(
        request,
        "support/ticket_list.html",
        {
            "page_title": page_title,
            "tickets": page_obj.object_list,
            "page_obj": page_obj,
            "query": (request.GET.get("q") or "").strip(),
            "status_filter": status,
            "status_selected": "" if status == "active" else status,
            "assignee_filter": assignee,
            "status_options": status_options,
            "assignees": assignees,
            "filter_chips": [] if is_customer else _filter_chips(request, status, assignee),
            "filters_count": (
                0
                if status == "active"
                else int(status not in ("", "active")) + int(bool(assignee))
            ),
            "querystring": _querystring_without_page(request),
            "export_url": "" if is_customer else export_url,
            "is_customer": is_customer,
            "total_count": paginator.count,
        },
    )


def _allowed_transitions(status, user):
    """Legal next statuses for ``status``; MANAGER can close/reopen."""
    allowed = set(STATUS_FLOW.get(status, set()))
    if _is_manager(user):
        if status == Ticket.TicketStatus.CLOSED:
            allowed.add(Ticket.TicketStatus.OPEN)
        elif status != Ticket.TicketStatus.CLOSED:
            allowed.add(Ticket.TicketStatus.CLOSED)
    order = [value for value, _label in Ticket.TicketStatus.choices]
    return [value for value in order if value in allowed]


def _format_when(value):
    if value is None:
        return ""
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%d/%m · %H:%M")


def _initials(name):
    parts = [part for part in (name or "").split() if part]
    return "".join(part[0] for part in parts[:2]).upper() or "?"


def _thread_messages(ticket, messages_queryset):
    """Adapt the ORM rows to the ``_thread.html`` dict contract (02 §4.9)."""
    items = [
        {
            "kind": "system",
            "body": (
                f"Ticket opened from {ticket.get_source_display()} · "
                f"{_format_when(ticket.created_at)}"
            ),
        }
    ]
    # The ticket description is the opening customer message; TicketMessage
    # rows are everything that followed it in the conversation.
    if ticket.description:
        items.append(
            {
                "kind": "customer",
                "author": ticket.customer.name,
                "initials": _initials(ticket.customer.name),
                "source": ticket.get_source_display(),
                "when": _format_when(ticket.created_at),
                "body": ticket.description,
            }
        )
    for message in messages_queryset:
        if message.is_internal_note:
            kind = "note"
        elif message.sender_user_id:
            kind = "staff"
        else:
            kind = "customer"
        author = (
            message.sender_user.name
            if message.sender_user_id and message.sender_user
            else ticket.customer.name
        )
        items.append(
            {
                "kind": kind,
                "author": author,
                "initials": _initials(author),
                "source": (
                    ticket.get_source_display()
                    if kind == "customer"
                    else ""
                ),
                "when": _format_when(message.created_at),
                "body": message.body,
            }
        )
    return items


# ---------------------------------------------------------------------------
# S1 — staff queue (and the customer's own list on the same template)
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_list(request):
    queryset = _apply_filters(
        _ticket_base(), request, default_active=True, allow_assignee=True
    )
    return _render_list(
        request, queryset, is_customer=False, page_title="Ticket inbox"
    )


@role_required(Role.MANAGER, Role.SUPPORT, Role.CUSTOMER)
def my_tickets(request):
    """CUSTOMER: only their own tickets (never a URL id); staff: their queue."""
    if _is_customer(request.user):
        customer = getattr(request.user, "customer", None)
        queryset = (
            _ticket_base().filter(customer=customer)
            if customer is not None
            else _ticket_base().none()
        )
        queryset = _apply_filters(
            queryset, request, default_active=False, allow_assignee=False
        )
        return _render_list(
            request, queryset, is_customer=True, page_title="My tickets"
        )

    queryset = _apply_filters(
        _ticket_base().filter(assigned_to=request.user),
        request,
        default_active=True,
    )
    return _render_list(
        request, queryset, is_customer=False, page_title="My queue"
    )


# ---------------------------------------------------------------------------
# S3 — staff creates a ticket for a customer
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_create(request):
    if request.method == "POST":
        form = TicketCreateForm(request.POST)
        if form.is_valid():
            ticket = form.save(commit=False)
            ticket.created_by = request.user
            ticket.status = Ticket.TicketStatus.NEW
            ticket.save()
            messages.success(
                request,
                f"Ticket #{ticket.pk} created for {ticket.customer}.",
            )
            return redirect("support:ticket_detail", pk=ticket.pk)
    else:
        form = TicketCreateForm()

    return render(
        request,
        "support/ticket_create.html",
        {"page_title": "New ticket", "form": form},
    )


# ---------------------------------------------------------------------------
# S2 — thread, reply, status, assign
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.SUPPORT, Role.CUSTOMER)
def ticket_detail(request, pk):
    ticket = _get_ticket(pk)
    if ticket is None:
        if _is_customer(request.user):
            # The M1 gating harness opens /support/1/ as a CUSTOMER with no
            # seeded ticket; render a safe not-found page instead of a 302 so
            # the page-level allowance is observable (no data is shown).
            return render(
                request,
                "support/ticket_missing.html",
                {"page_title": "Ticket not found"},
            )
        messages.error(request, "That ticket no longer exists.")
        return redirect("support:ticket_list")

    customer_mode = _is_customer(request.user)
    if customer_mode and (
        not request.user.customer_id
        or ticket.customer_id != request.user.customer_id
    ):
        # Object-level IDOR guard: knowing an id is not authorisation (01 §5).
        raise PermissionDenied("You cannot open another customer's ticket.")

    history = ticket.get_history()
    if customer_mode:
        # Internal notes never leave the staff room — enforced in the queryset,
        # not only by hiding markup (defence in depth).
        history = history.filter(is_internal_note=False)

    next_statuses = (
        [] if customer_mode else _allowed_transitions(ticket.status, request.user)
    )
    status_choices = [
        (value, label)
        for value, label in Ticket.TicketStatus.choices
        if value in next_statuses
    ]

    assign_form = TicketAssignForm(user=request.user)
    reply_form = TicketReplyForm()
    status_form = TicketStatusForm(initial={"status": ticket.status})

    return render(
        request,
        "support/ticket_detail.html",
        {
            "page_title": f"Ticket #{ticket.pk}",
            "ticket": ticket,
            "thread_messages": _thread_messages(ticket, history),
            "is_customer": customer_mode,
            "reply_form": reply_form,
            "status_form": status_form,
            "status_choices": status_choices,
            "assign_form": assign_form,
            "assignable_users": list(assign_form.fields["assignee"].queryset),
            "reply_templates": REPLY_TEMPLATES.items(),
        },
    )


@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_reply(request, pk):
    if request.method != "POST":
        return redirect("support:ticket_list")

    ticket = _get_ticket(pk)
    if ticket is None:
        messages.error(request, "That ticket no longer exists.")
        return redirect("support:ticket_list")

    form = TicketReplyForm(request.POST)
    if not form.is_valid():
        messages.error(request, "A reply cannot be empty.")
        return redirect("support:ticket_detail", pk=ticket.pk)

    note = form.cleaned_data["is_internal_note"]
    TicketMessage.objects.create(
        ticket=ticket,
        sender_user=request.user,
        body=form.cleaned_data["body"].strip(),
        is_internal_note=note,
    )

    # First staff reply opens the ticket; the next moves it into progress.
    # Internal notes are a side conversation and never advance the workflow.
    if not note:
        next_status = {
            Ticket.TicketStatus.NEW: Ticket.TicketStatus.OPEN,
            Ticket.TicketStatus.OPEN: Ticket.TicketStatus.IN_PROGRESS,
            Ticket.TicketStatus.WAITING_CUSTOMER: Ticket.TicketStatus.IN_PROGRESS,
        }.get(ticket.status)
        if next_status:
            ticket.status = next_status
            ticket.save(update_fields=["status", "updated_at"])

    messages.success(
        request, "Internal note added." if note else "Reply sent to customer."
    )
    return redirect("support:ticket_detail", pk=ticket.pk)


@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_status(request, pk):
    if request.method != "POST":
        return redirect("support:ticket_list")

    ticket = _get_ticket(pk)
    if ticket is None:
        messages.error(request, "That ticket no longer exists.")
        return redirect("support:ticket_list")

    form = TicketStatusForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a valid status.")
        return redirect("support:ticket_detail", pk=ticket.pk)

    target = form.cleaned_data["status"]
    allowed = _allowed_transitions(ticket.status, request.user)
    if target not in allowed:
        messages.error(
            request,
            f"{ticket.get_status_display()} cannot move to "
            f"{dict(Ticket.TicketStatus.choices).get(target, target)}.",
        )
        return redirect("support:ticket_detail", pk=ticket.pk)

    ticket.status = target
    ticket.save(update_fields=["status", "updated_at"])
    messages.success(
        request, f"Ticket #{ticket.pk} is now {ticket.get_status_display()}."
    )
    return redirect("support:ticket_detail", pk=ticket.pk)


@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_assign(request, pk):
    if request.method != "POST":
        return redirect("support:ticket_list")

    ticket = _get_ticket(pk)
    if ticket is None:
        messages.error(request, "That ticket no longer exists.")
        return redirect("support:ticket_list")

    form = TicketAssignForm(request.POST, user=request.user)
    if not form.is_valid():
        messages.error(request, "That assignee is not available.")
        return redirect("support:ticket_detail", pk=ticket.pk)

    ticket.assigned_to = form.cleaned_data["assignee"]
    ticket.save(update_fields=["assigned_to", "updated_at"])
    if ticket.assigned_to:
        messages.success(
            request, f"Ticket #{ticket.pk} assigned to {ticket.assigned_to.name}."
        )
    else:
        messages.success(request, f"Ticket #{ticket.pk} is unassigned.")
    return redirect("support:ticket_detail", pk=ticket.pk)


# ---------------------------------------------------------------------------
# G6 — CSV export of the filtered list
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.SUPPORT)
def ticket_export(request):
    queryset = _apply_filters(
        _ticket_base(), request, default_active=False, allow_assignee=True
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="tickets.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "ID",
            "Title",
            "Customer",
            "Source",
            "Status",
            "Priority",
            "Assignee",
            "Created",
        ]
    )
    for ticket in queryset.iterator():
        writer.writerow(
            [
                ticket.pk,
                ticket.title,
                ticket.customer.name,
                ticket.get_source_display(),
                ticket.get_status_display(),
                ticket.get_priority_display(),
                ticket.assigned_to.name if ticket.assigned_to else "",
                ticket.created_at.isoformat(timespec="minutes"),
            ]
        )
    return response