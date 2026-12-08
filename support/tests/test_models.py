"""Model tests for the support (CRM) schema — WP-1.4."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import Role
from support.models import Customer, Ticket, TicketMessage

User = get_user_model()


class CustomerModelTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Rahman Traders",
            company="Rahman Traders",
            email="rahman@example.com",
            phone="01711000000",
            area="Dhaka",
            since=date(2021, 3, 15),
        )

    def test_customer_defaults_and_str(self):
        self.assertTrue(self.customer.is_active)
        self.assertEqual(self.customer.notes, "")
        self.assertEqual(str(self.customer), "Rahman Traders")

    def test_email_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Customer.objects.create(
                    name="Duplicate",
                    email="rahman@example.com",
                    since=date(2022, 1, 1),
                )

    def test_is_loyal_is_a_documented_stub_with_stable_signature(self):
        # Full aggregate lands with sales/finance services (W5/W10).
        self.assertFalse(self.customer.is_loyal())
        self.assertFalse(
            self.customer.is_loyal(
                min_won_deals=3, lifetime_threshold=Decimal("50000.00")
            )
        )


class TicketModelTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Alam Electronics",
            company="Alam Electronics & Lighting",
            email="alam@example.com",
            area="Chattogram",
            since=date(2020, 6, 1),
        )
        self.agent = User.objects.create_user(
            email="agent@example.com",
            name="Support Agent",
            password="testpass123",
            role=Role.SUPPORT,
        )

    def make_ticket(self, **overrides):
        data = {
            "customer": self.customer,
            "title": "Delivery status",
            "description": "Where is my order?",
            "source": Ticket.TicketSource.WHATSAPP,
        }
        data.update(overrides)
        return Ticket.objects.create(**data)

    def test_ticket_source_values_are_exact(self):
        self.assertEqual(
            list(Ticket.TicketSource.values),
            ["WHATSAPP", "MESSENGER", "EMAIL", "PHONE", "PORTAL"],
        )

    def test_ticket_status_and_priority_values_are_exact(self):
        self.assertEqual(
            list(Ticket.TicketStatus.values),
            [
                "NEW",
                "OPEN",
                "IN_PROGRESS",
                "WAITING_CUSTOMER",
                "RESOLVED",
                "CLOSED",
            ],
        )
        self.assertEqual(
            list(Ticket.Priority.values), ["LOW", "MEDIUM", "HIGH", "URGENT"]
        )

    def test_defaults_new_status_medium_priority(self):
        ticket = self.make_ticket()
        self.assertEqual(ticket.status, Ticket.TicketStatus.NEW)
        self.assertEqual(ticket.priority, Ticket.Priority.MEDIUM)

    def test_created_by_none_means_external_intake(self):
        external = self.make_ticket(source=Ticket.TicketSource.MESSENGER)
        self.assertIsNone(external.created_by)

        internal = self.make_ticket(
            source=Ticket.TicketSource.PHONE, created_by=self.agent
        )
        self.assertEqual(internal.created_by, self.agent)

    def test_assigned_to_links_support_agent(self):
        ticket = self.make_ticket(assigned_to=self.agent)
        self.assertEqual(ticket.assigned_to, self.agent)
        self.assertIn(ticket, self.agent.assigned_tickets.all())

    def test_customer_related_name_tickets(self):
        ticket = self.make_ticket()
        self.assertEqual(list(self.customer.tickets.all()), [ticket])

    def test_ticket_meta_ordering_is_newest_first(self):
        old = self.make_ticket(title="Old")
        new = self.make_ticket(title="New")
        Ticket.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        self.assertEqual(list(Ticket.objects.all()), [new, old])

    def test_get_history_returns_thread_ordered_oldest_first(self):
        ticket = self.make_ticket()
        first = TicketMessage.objects.create(
            ticket=ticket, body="Customer opening message"
        )
        second = TicketMessage.objects.create(
            ticket=ticket, body="Agent reply", sender_user=self.agent
        )
        third = TicketMessage.objects.create(
            ticket=ticket, body="Internal note", sender_user=self.agent,
            is_internal_note=True,
        )
        # Force a known order that differs from creation order.
        TicketMessage.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - timedelta(minutes=10)
        )
        TicketMessage.objects.filter(pk=second.pk).update(
            created_at=timezone.now() - timedelta(minutes=5)
        )
        TicketMessage.objects.filter(pk=third.pk).update(created_at=timezone.now())

        self.assertEqual(list(ticket.get_history()), [first, second, third])

    def test_ticket_message_external_sender_is_null(self):
        ticket = self.make_ticket()
        message = TicketMessage.objects.create(ticket=ticket, body="Hello")
        self.assertIsNone(message.sender_user)
        self.assertFalse(message.is_internal_note)
        self.assertEqual(list(ticket.messages.all()), [message])