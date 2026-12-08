"""Simulated WhatsApp / Messenger intake (01 §2.7; WP-3.3).

The transport is fake but the contract is real: a provider-shaped JSON body
(two channels: WhatsApp and Messenger) becomes a :class:`support.models.Ticket`
with ``created_by=None`` so the queue treats it as an external message.

Business rules
--------------
* Phone numbers are normalised to digits only before lookup/storage.
* A phone that matches no :class:`support.models.Customer` creates one with the
  supplied name, ``area="Dhaka"`` and ``since=today``. This is a documented
  demo behaviour: real CRM data would be reconciled by an operator.
* Idempotency is keyed on the optional ``external_id`` and stored in Django's
  cache for 24 hours (value = ticket primary key). No schema change is needed,
  but the mapping is *not durable*: a cache flush, a restart of a
  multi-process deployment or an expiry after 24 h can create a duplicate
  ticket for the same provider message. A durable mapping needs an indexed
  ``external_id`` field on ``Ticket`` (deliberately out of scope while the M1
  schema is frozen).
"""

from __future__ import annotations

import re
import uuid

from django.core.cache import cache
from django.utils import timezone

from .models import Customer, Ticket

#: How long an ``external_id`` → ticket-id mapping survives in the cache.
INTAKE_DEDUPE_TTL = 24 * 60 * 60  # 24 h, per 01 §2.7 demo expectations.
INTAKE_CACHE_PREFIX = "intake"


def normalize_phone(phone: str) -> str:
    """Return digits only: ``"+880 1711-000001"`` → ``"8801711000001"``."""
    return re.sub(r"\D", "", str(phone or ""))


def _find_customer(phone: str) -> Customer | None:
    """Match a stored phone, tolerating a leading ``+`` / separators.

    Seed data stores ``+880…`` while webhook callers send a bare number, so an
    exact match is tried first and a suffix match second.
    """
    if not phone:
        return None
    customer = Customer.objects.filter(phone=phone).first()
    if customer is None:
        customer = Customer.objects.filter(phone__endswith=phone).first()
    return customer


def _customer_for(phone: str, name: str) -> Customer:
    customer = _find_customer(phone)
    if customer is not None:
        return customer

    # Customer.email is unique and required, but the provider payload carries
    # no e-mail. Synthesise a stable placeholder so auto-created demo records
    # are valid and traceable back to the channel.
    local = phone or uuid.uuid4().hex
    return Customer.objects.create(
        name=name or f"Unknown {local}",
        email=f"{local}@intake.local",
        phone=phone,
        area="Dhaka",
        since=timezone.localdate(),
    )


def _ticket_title(message: str, source: str) -> str:
    first_line = message.strip().splitlines()[0].strip() if message.strip() else ""
    return (first_line or f"{source.title()} message")[:200]


def create_external_ticket(
    *,
    source: str,
    phone: str,
    name: str = "",
    message: str,
    external_id: str | None = None,
) -> Ticket:
    """Create (or return) the ticket for one inbound social message.

    ``source`` must be a :class:`Ticket.TicketSource` value; the webhook views
    pass only ``WHATSAPP`` / ``MESSENGER``. An ``external_id`` that was already
    seen in the last 24 h returns the original ticket instead of a duplicate.
    """
    message = (message or "").strip()
    if not message:
        raise ValueError("message is required")

    source = str(source).upper()
    if source not in Ticket.TicketSource.values:
        raise ValueError(f"unknown ticket source: {source!r}")

    normalized_phone = normalize_phone(phone)
    if not normalized_phone:
        # A payload whose phone has no digits cannot be matched to a customer.
        # Reject it before ``_customer_for`` synthesises an ``@intake.local``
        # address: that address is not deliverable and two such messages would
        # collide on ``Customer.email``'s unique constraint (a 500).
        raise ValueError("customer_phone must contain digits")
    cache_key = None
    if external_id:
        cache_key = f"{INTAKE_CACHE_PREFIX}:{source}:{external_id}"
        existing_pk = cache.get(cache_key)
        if existing_pk is not None:
            existing = Ticket.objects.filter(pk=existing_pk).first()
            if existing is not None:
                return existing
            cache.delete(cache_key)

    customer = _customer_for(normalized_phone, (name or "").strip())
    ticket = Ticket.objects.create(
        customer=customer,
        title=_ticket_title(message, source),
        description=message,
        source=source,
        status=Ticket.TicketStatus.NEW,
        priority=Ticket.Priority.MEDIUM,
        created_by=None,
    )

    if cache_key is not None:
        cache.set(cache_key, ticket.pk, INTAKE_DEDUPE_TTL)
    return ticket