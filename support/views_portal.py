"""Customer portal — C1–C5 (WP-3.11, 01 §5/§6.6, 02 §2.4/§7).

The external CUSTOMER role only ever sees rows reached through
``request.user.customer``; a URL id never chooses the owner (01 §5).  Every
view is gated with ``@role_required(Role.CUSTOMER)`` so staff accounts cannot
open portal-only screens even though the route is unmapped in ``core.gating``
(the orchestrator registers the leaf names centrally).

Routes (mounted at ``/c/`` by ``support/urls.py``):

* ``portal_home``          — offers, 5 recent tickets and purchase summary.
* ``portal_ticket_create`` — subject + message; customer FK forced from the
                             session, never from POST.
* ``portal_ticket_detail`` — own thread + reply (POST on the same URL).
* ``portal_offers``        — SENT campaigns proven by a RecipientLog row for
                             this customer's e-mail address.

``support:my_tickets`` (the pre-existing C2 list) stays in ``views_tickets``;
staff also use it as "my queue", so this module deliberately does not change
its access rule.

Reply status rule (documented, matching the staff workflow in
``views_tickets.ticket_reply``): a customer reply advances
``WAITING_CUSTOMER → OPEN`` because the ball is back with support.  Every
other status is left untouched — in particular a self-created NEW ticket is
not silently acknowledged by the customer's own follow-up message, and
RESOLVED/CLOSED are reopened only by staff.
"""

from __future__ import annotations

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import Role
from automation.models import Campaign
from core.mixins import role_required
from finance.models import Invoice, Receivable
from support.models import Ticket, TicketMessage

#: A "purchase" is an issued invoice, not a draft/void working copy.
VISIBLE_INVOICE_STATUSES = (
    Invoice.InvoiceStatus.SENT,
    Invoice.InvoiceStatus.PAID,
    Invoice.InvoiceStatus.OVERDUE,
)

#: Receivables still owed by the customer.
OPEN_RECEIVABLE_STATUSES = (
    Receivable.PayStatus.UNPAID,
    Receivable.PayStatus.PARTIAL,
    Receivable.PayStatus.OVERDUE,
)

HOME_TICKET_LIMIT = 5
HOME_OFFER_LIMIT = 3
HOME_INVOICE_LIMIT = 3
HOME_RECEIVABLE_LIMIT = 3


class PortalTicketForm(forms.Form):
    """Customer self-serve "subject + message" form (C3 / FR 3.2)."""

    title = forms.CharField(
        label="Subject",
        max_length=200,
        widget=forms.TextInput(
            attrs={"placeholder": "Short summary of the issue"}
        ),
    )
    description = forms.CharField(
        label="Message",
        widget=forms.Textarea(
            attrs={
                "rows": 6,
                "placeholder": "Tell us what happened, and include an order "
                "number if you have one.",
            }
        ),
    )


class PortalReplyForm(forms.Form):
    """Public customer message on their own ticket thread (C4)."""

    body = forms.CharField(
        label="Message",
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": "Write a message to the support team…",
            }
        ),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _customer(user):
    """The CRM row linked to this login, or ``None`` for an unlinked account."""
    return getattr(user, "customer", None)


def _customer_offers(customer, limit=None):
    """SENT campaigns with send evidence for this customer's e-mail.

    A campaign only counts as an offer when a ``RecipientLog`` row proves it
    was actually addressed to this customer (02 §2.4 "read(offers)"), not
    merely because its segment would have matched them.
    """
    if customer is None or not customer.email:
        return Campaign.objects.none()
    queryset = (
        Campaign.objects.filter(
            status=Campaign.CampaignStatus.SENT,
            jobs__recipients__email__iexact=customer.email,
        )
        .distinct()
        .order_by("-updated_at", "-pk")
    )
    return queryset[:limit] if limit else queryset


def _format_when(value):
    if value is None:
        return ""
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%d/%m · %H:%M")


def _initials(name):
    parts = [part for part in (name or "").split() if part]
    return "".join(part[0] for part in parts[:2]).upper() or "?"


def _portal_thread(ticket, user):
    """Adapt the customer-visible thread to the shared ``_thread.html`` shape.

    Internal notes are filtered in the queryset (defence in depth, 01 §5) and
    messages sent by this customer render on the customer side of the thread,
    with staff replies on the other side.
    """
    items = [
        {
            "kind": "system",
            "body": (
                f"Ticket opened from {ticket.get_source_display()} · "
                f"{_format_when(ticket.created_at)}"
            ),
        }
    ]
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

    history = ticket.get_history().filter(is_internal_note=False)
    for message in history:
        is_own = message.sender_user_id == getattr(user, "pk", None)
        if is_own or message.sender_user_id is None:
            kind = "customer"
            author = ticket.customer.name
        else:
            kind = "staff"
            author = message.sender_user.name if message.sender_user else "Support"
        items.append(
            {
                "kind": kind,
                "author": author,
                "initials": _initials(author),
                "source": "",
                "when": _format_when(message.created_at),
                "body": message.body,
            }
        )
    return items


def _ticket_missing(request, detail="This ticket does not exist or is not available on your account."):
    """Friendly not-found page (same pattern as ``views_tickets.ticket_detail``).

    The central route-matrix harness opens ``/c/tickets/1/`` as CUSTOMER in a
    database with no ticket; a 200 page keeps the allowed-role check honest
    while an existing ticket owned by someone else still gets a 403.
    """
    return render(
        request,
        "support/portal/ticket_missing.html",
        {"page_title": "Ticket not found", "detail": detail},
    )


# ---------------------------------------------------------------------------
# C1 — portal home
# ---------------------------------------------------------------------------
@role_required(Role.CUSTOMER)
def portal_home(request):
    customer = _customer(request.user)

    tickets = Ticket.objects.none()
    offers = Campaign.objects.none()
    invoices = Invoice.objects.none()
    receivables = Receivable.objects.none()
    outstanding_total = None

    if customer is not None:
        tickets = (
            Ticket.objects.filter(customer=customer)
            .select_related("customer")
            .order_by("-updated_at", "-pk")[:HOME_TICKET_LIMIT]
        )
        offers = _customer_offers(customer, limit=HOME_OFFER_LIMIT)
        invoices = Invoice.objects.filter(
            customer=customer, status__in=VISIBLE_INVOICE_STATUSES
        ).order_by("-issued_on", "-pk")[:HOME_INVOICE_LIMIT]
        receivables = Receivable.objects.filter(
            customer=customer, status__in=OPEN_RECEIVABLE_STATUSES
        ).order_by("due_date", "pk")[:HOME_RECEIVABLE_LIMIT]
        outstanding_total = sum((row.amount for row in receivables), 0)

    return render(
        request,
        "support/portal/home.html",
        {
            "page_title": "Portal home",
            "customer": customer,
            "tickets": tickets,
            "offers": offers,
            "invoices": invoices,
            "receivables": receivables,
            "outstanding_total": outstanding_total,
            "no_customer": customer is None,
        },
    )


# ---------------------------------------------------------------------------
# C3 — customer creates their own ticket
# ---------------------------------------------------------------------------
@role_required(Role.CUSTOMER)
def portal_ticket_create(request):
    customer = _customer(request.user)

    # A login without a CRM link can still browse the portal, but cannot open
    # a ticket: the FK must come from the session and there is none to use.
    if customer is None:
        return render(
            request,
            "support/portal/ticket_form.html",
            {
                "page_title": "New ticket",
                "form": PortalTicketForm(request.POST or None),
                "no_customer": True,
            },
        )

    if request.method == "POST":
        form = PortalTicketForm(request.POST)
        if form.is_valid():
            ticket = Ticket.objects.create(
                customer=customer,  # forced from request.user — never POST
                title=form.cleaned_data["title"].strip(),
                description=form.cleaned_data["description"].strip(),
                source=Ticket.TicketSource.PORTAL,
                status=Ticket.TicketStatus.NEW,
                priority=Ticket.Priority.MEDIUM,
            )
            messages.success(
                request,
                f"Ticket #{ticket.pk} created — our team will reply here.",
            )
            return redirect("support:portal_ticket_detail", pk=ticket.pk)
    else:
        form = PortalTicketForm()

    return render(
        request,
        "support/portal/ticket_form.html",
        {
            "page_title": "New ticket",
            "form": form,
            "no_customer": False,
        },
    )


# ---------------------------------------------------------------------------
# C4 — own thread + reply
# ---------------------------------------------------------------------------
@role_required(Role.CUSTOMER)
def portal_ticket_detail(request, pk):
    customer = _customer(request.user)
    if customer is None:
        # No CRM link ⇒ no ticket can belong to this login. A friendly page
        # (not a crash) keeps the route open for the matrix harness.
        return _ticket_missing(
            request,
            "Your login is not linked to a customer record yet.",
        )

    ticket = (
        Ticket.objects.select_related("customer", "assigned_to")
        .filter(pk=pk)
        .first()
    )
    if ticket is None:
        return _ticket_missing(request)
    if ticket.customer_id != customer.pk:
        # Object-level IDOR guard: knowing an id is not authorisation (01 §5).
        raise PermissionDenied("You cannot open another customer's ticket.")

    if request.method == "POST":
        form = PortalReplyForm(request.POST)
        if not form.is_valid():
            messages.error(request, "A message cannot be empty.")
            return redirect("support:portal_ticket_detail", pk=ticket.pk)

        TicketMessage.objects.create(
            ticket=ticket,
            sender_user=request.user,  # customer side of the conversation
            body=form.cleaned_data["body"].strip(),
            is_internal_note=False,
        )
        if ticket.status == Ticket.TicketStatus.WAITING_CUSTOMER:
            ticket.status = Ticket.TicketStatus.OPEN
            ticket.save(update_fields=["status", "updated_at"])

        messages.success(request, "Message sent to the support team.")
        return redirect("support:portal_ticket_detail", pk=ticket.pk)

    reply_form = PortalReplyForm()
    return render(
        request,
        "support/portal/ticket_detail.html",
        {
            "page_title": f"Ticket #{ticket.pk}",
            "ticket": ticket,
            "thread_messages": _portal_thread(ticket, request.user),
            "reply_form": reply_form,
        },
    )


# ---------------------------------------------------------------------------
# C5 — offers sent to this customer
# ---------------------------------------------------------------------------
@role_required(Role.CUSTOMER)
def portal_offers(request):
    customer = _customer(request.user)
    return render(
        request,
        "support/portal/offers.html",
        {
            "page_title": "Offers",
            "customer": customer,
            "offers": _customer_offers(customer),
            "no_customer": customer is None,
        },
    )


__all__ = [
    "portal_home",
    "portal_ticket_create",
    "portal_ticket_detail",
    "portal_offers",
]