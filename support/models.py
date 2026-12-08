"""CRM support schema: the customer record, tickets and their message thread.

Implements 01 §4.5. ``Customer`` is *the* CRM record referenced from tickets,
sales opportunities, receivables and campaign segments. ``Ticket`` merges the
class diagram's ``CustomerSupport`` (the app) and ``Ticket`` (the entity).

The ``accounts.User.customer`` FK is declared on the accounts side (WP-1.4)
because ``support`` already depends on ``accounts`` for ``Ticket.created_by``;
adding it here would create a circular import. Use ``customer.users`` to reach
the linked logins.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models


class Customer(models.Model):
    """A B2B buyer: the single CRM record for tickets, sales and invoices."""

    name = models.CharField(max_length=150)
    company = models.CharField(max_length=150, blank=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    area = models.CharField(
        max_length=60,
        blank=True,
        help_text="Regional sales tracking, e.g. Dhaka, Chattogram, Sylhet.",
    )
    since = models.DateField(help_text="Date the customer relationship started.")
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "customer"
        verbose_name_plural = "customers"
        ordering = ["name"]

    def __str__(self):
        return self.company or self.name

    def is_loyal(
        self,
        *,
        min_won_deals: int = 3,
        lifetime_threshold: Decimal = Decimal("50000.00"),
    ) -> bool:
        """Loyalty rule: ≥3 WON deals **or** lifetime invoices above threshold.

        The cross-app aggregate (``sales.SalesOpportunity`` +
        ``finance.Invoice``) is wired up with the services layer in W5/W10;
        the signature is frozen now so campaign segment previews and the demo
        seed can call one stable helper instead of duplicating the rule.
        """
        return False


class Ticket(models.Model):
    """One customer conversation, opened from any intake channel."""

    class TicketSource(models.TextChoices):
        WHATSAPP = "WHATSAPP", "WhatsApp"
        MESSENGER = "MESSENGER", "Messenger"
        EMAIL = "EMAIL", "Email"
        PHONE = "PHONE", "Phone"
        PORTAL = "PORTAL", "Portal"

    class TicketStatus(models.TextChoices):
        NEW = "NEW", "New"
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        WAITING_CUSTOMER = "WAITING_CUSTOMER", "Waiting Customer"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="tickets",
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    source = models.CharField(max_length=20, choices=TicketSource.choices)
    status = models.CharField(
        max_length=20,
        choices=TicketStatus.choices,
        default=TicketStatus.NEW,
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tickets",
        limit_choices_to={"role": "SUPPORT"},
        help_text="Support agents only; a MANAGER may still assign/reassign.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_tickets",
        help_text="Null means external intake (webhook or customer portal).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ticket"
        verbose_name_plural = "tickets"
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.pk} {self.title}"

    def get_history(self):
        """Return the thread (``messages``) oldest-first, for rendering."""
        return self.messages.select_related("sender_user").order_by(
            "created_at", "pk"
        )


class TicketMessage(models.Model):
    """A single reply or internal note on a :class:`Ticket`."""

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ticket_messages",
        help_text="Null means the customer / an external channel sent it.",
    )
    body = models.TextField()
    is_internal_note = models.BooleanField(
        default=False,
        help_text="Internal notes are never shown to the customer.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ticket message"
        verbose_name_plural = "ticket messages"
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"Message on ticket #{self.ticket_id}"