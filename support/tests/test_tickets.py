"""Ticket workflow tests — WP-3.1 (S1/S2/S3/S5, FR 3.1).

Covers the queue, thread, reply/status automation, internal-note privacy,
assignment limits, the customer IDOR boundary, staff creation, CSV export and
the list-page query budget.
"""

from __future__ import annotations

import csv
import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from support.forms import TicketAssignForm
from support.models import Customer, Ticket, TicketMessage
from support.views_tickets import REPLY_TEMPLATES

User = get_user_model()

PASSWORD = "testpass123"


class TicketWorkflowTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer_a = Customer.objects.create(
            name="Rahman Traders",
            company="Rahman Traders",
            email="rafiq@rahmantraders.test",
            phone="+8801812345601",
            area="Dhaka",
            since="2019-03-12",
        )
        cls.customer_b = Customer.objects.create(
            name="Alam Electronics",
            company="Alam Electronics & Lighting",
            email="shahid@alamelectronics.test",
            phone="+8801812345603",
            area="Chattogram",
            since="2020-06-01",
        )

        cls.manager = User.objects.create_user(
            email="manager@test.local",
            name="Mina Manager",
            password=PASSWORD,
            role=Role.MANAGER,
        )
        cls.support = User.objects.create_user(
            email="support@test.local",
            name="Sajid Support",
            password=PASSWORD,
            role=Role.SUPPORT,
        )
        cls.support_two = User.objects.create_user(
            email="support2@test.local",
            name="Shila Support",
            password=PASSWORD,
            role=Role.SUPPORT,
        )
        cls.marketing = User.objects.create_user(
            email="marketing@test.local",
            name="Mitu Marketing",
            password=PASSWORD,
            role=Role.MARKETING,
        )
        cls.customer_user_a = User.objects.create_user(
            email="customer-a@test.local",
            name="Rafiq Customer",
            password=PASSWORD,
            role=Role.CUSTOMER,
            customer=cls.customer_a,
        )
        cls.customer_user_b = User.objects.create_user(
            email="customer-b@test.local",
            name="Shahid Customer",
            password=PASSWORD,
            role=Role.CUSTOMER,
            customer=cls.customer_b,
        )

    def setUp(self):
        self.ticket = self.make_ticket(title="Damaged fan delivery")

    # -- helpers ----------------------------------------------------------
    def make_ticket(self, *, customer=None, title="Printer not working",
                    status=Ticket.TicketStatus.NEW, source=Ticket.TicketSource.WHATSAPP,
                    assigned_to=None, created_at=None):
        ticket = Ticket.objects.create(
            customer=customer or self.customer_a,
            title=title,
            description="Customer reports an issue.",
            source=source,
            status=status,
            assigned_to=assigned_to,
        )
        if created_at:
            Ticket.objects.filter(pk=ticket.pk).update(created_at=created_at)
            ticket.refresh_from_db()
        return ticket

    def login(self, user):
        self.client.force_login(user)

    def post(self, name, *args, data=None):
        return self.client.post(reverse(name, args=args), data or {})

    # -- queue ------------------------------------------------------------
    def test_queue_defaults_to_active_oldest_first_with_source_badges(self):
        oldest = self.make_ticket(
            title="Oldest unresolved",
            created_at=timezone.now() - timedelta(days=3),
        )
        newer = self.make_ticket(
            title="Newer unresolved",
            created_at=timezone.now() - timedelta(days=1),
        )
        closed = self.make_ticket(
            title="Already resolved",
            status=Ticket.TicketStatus.RESOLVED,
        )

        self.login(self.support)
        response = self.client.get(reverse("support:ticket_list"))

        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn(oldest.title, body)
        self.assertIn(newer.title, body)
        self.assertNotIn(closed.title, body)
        self.assertLess(body.index(oldest.title), body.index(newer.title))
        self.assertIn("WhatsApp", body)
        self.assertIn("ticket-source--whatsapp", body)

    def test_search_matches_title_and_customer(self):
        self.make_ticket(title="Refund request for mixer")
        self.make_ticket(customer=self.customer_b, title="Unrelated cable")

        self.login(self.support)
        by_title = self.client.get(reverse("support:ticket_list"), {"q": "mixer"})
        self.assertIn("Refund request for mixer", by_title.content.decode())
        self.assertNotIn("Unrelated cable", by_title.content.decode())

        by_customer = self.client.get(
            reverse("support:ticket_list"), {"q": "Alam Electronics"}
        )
        self.assertIn("Unrelated cable", by_customer.content.decode())
        self.assertNotIn("Refund request for mixer", by_customer.content.decode())

    def test_status_and_assignee_filters(self):
        self.make_ticket(title="Resolved one", status=Ticket.TicketStatus.RESOLVED)
        mine = self.make_ticket(title="Mine to handle", assigned_to=self.support)
        self.make_ticket(title="Nobody owns me")

        self.login(self.support)
        closed = self.client.get(reverse("support:ticket_list"), {"status": "RESOLVED"})
        self.assertIn("Resolved one", closed.content.decode())
        self.assertNotIn("Mine to handle", closed.content.decode())

        assigned = self.client.get(reverse("support:ticket_list"), {"assignee": "me"})
        self.assertIn("Mine to handle", assigned.content.decode())
        self.assertNotIn("Nobody owns me", assigned.content.decode())

        unassigned = self.client.get(
            reverse("support:ticket_list"), {"assignee": "none"}
        )
        self.assertIn("Nobody owns me", unassigned.content.decode())
        self.assertNotIn("Mine to handle", unassigned.content.decode())
        self.assertIsNotNone(mine.pk)

    def test_queue_paginates_at_twenty(self):
        for number in range(24):
            self.make_ticket(title=f"Bulk ticket {number:02d}")

        self.login(self.support)
        first = self.client.get(reverse("support:ticket_list"))
        second = self.client.get(reverse("support:ticket_list"), {"page": 2})

        self.assertEqual(first.context["page_obj"].paginator.num_pages, 2)
        self.assertEqual(len(first.context["tickets"]), 20)
        self.assertEqual(len(second.context["tickets"]), 5)

    def test_query_budget_on_list_with_fifty_tickets(self):
        for number in range(50):
            self.make_ticket(title=f"Scale ticket {number:02d}")

        self.login(self.support)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse("support:ticket_list"))
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(captured), 15)

    # -- reply + status automation ---------------------------------------
    def test_reply_appends_message_and_moves_new_open_in_progress(self):
        self.login(self.support)

        first = self.post(
            "support:ticket_reply",
            self.ticket.pk,
            data={"body": "We are checking with the courier."},
        )
        self.assertRedirects(
            first, reverse("support:ticket_detail", args=[self.ticket.pk])
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.TicketStatus.OPEN)
        self.assertEqual(self.ticket.messages.count(), 1)
        self.assertEqual(self.ticket.messages.first().sender_user, self.support)

        self.post(
            "support:ticket_reply",
            self.ticket.pk,
            data={"body": "The courier will call you today."},
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.TicketStatus.IN_PROGRESS)
        self.assertEqual(self.ticket.messages.count(), 2)

    def test_internal_note_is_hidden_from_customer(self):
        self.login(self.support)
        self.post(
            "support:ticket_reply",
            self.ticket.pk,
            data={"body": "Public answer: replacement approved."},
        )
        self.post(
            "support:ticket_reply",
            self.ticket.pk,
            data={
                "body": "SECRET internal margin note",
                "is_internal_note": "on",
            },
        )
        self.assertTrue(
            TicketMessage.objects.filter(
                ticket=self.ticket, is_internal_note=True
            ).exists()
        )

        self.login(self.customer_user_a)
        response = self.client.get(
            reverse("support:ticket_detail", args=[self.ticket.pk])
        )
        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Public answer: replacement approved.", body)
        self.assertNotIn("SECRET internal margin note", body)

        self.login(self.support)
        staff_view = self.client.get(
            reverse("support:ticket_detail", args=[self.ticket.pk])
        )
        self.assertIn("SECRET internal margin note", staff_view.content.decode())

    def test_reply_templates_render_as_chips(self):
        self.login(self.support)
        response = self.client.get(
            reverse("support:ticket_detail", args=[self.ticket.pk])
        )
        body = response.content.decode()
        for name in REPLY_TEMPLATES:
            with self.subTest(template=name):
                self.assertIn(name, body)
        self.assertIn("data-reply-template", body)
        self.assertIn("data-template-text", body)

    def test_illegal_transition_is_rejected(self):
        self.login(self.support)
        response = self.post(
            "support:ticket_status",
            self.ticket.pk,
            data={"status": Ticket.TicketStatus.CLOSED},
        )
        self.assertRedirects(
            response, reverse("support:ticket_detail", args=[self.ticket.pk])
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.TicketStatus.NEW)

    def test_manager_can_close_and_reopen(self):
        self.ticket.status = Ticket.TicketStatus.IN_PROGRESS
        self.ticket.save(update_fields=["status"])
        self.login(self.manager)

        self.post(
            "support:ticket_status",
            self.ticket.pk,
            data={"status": Ticket.TicketStatus.CLOSED},
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.TicketStatus.CLOSED)

        self.post(
            "support:ticket_status",
            self.ticket.pk,
            data={"status": Ticket.TicketStatus.OPEN},
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.TicketStatus.OPEN)

    # -- assignment -------------------------------------------------------
    def test_assignee_queryset_excludes_non_support(self):
        form = TicketAssignForm(user=self.manager)
        roles = set(form.fields["assignee"].queryset.values_list("role", flat=True))
        self.assertEqual(roles, {Role.SUPPORT})
        self.assertFalse(
            form.fields["assignee"].queryset.filter(pk=self.marketing.pk).exists()
        )
        self.assertFalse(
            form.fields["assignee"].queryset.filter(pk=self.manager.pk).exists()
        )

    def test_support_can_only_assign_themselves(self):
        self.login(self.support)
        self.post(
            "support:ticket_assign",
            self.ticket.pk,
            data={"assignee": self.support_two.pk},
        )
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.assigned_to)

        self.post(
            "support:ticket_assign",
            self.ticket.pk,
            data={"assignee": self.support.pk},
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assigned_to, self.support)

    def test_manager_can_assign_any_support_agent(self):
        self.login(self.manager)
        self.post(
            "support:ticket_assign",
            self.ticket.pk,
            data={"assignee": self.support_two.pk},
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assigned_to, self.support_two)

    # -- creation ---------------------------------------------------------
    def test_staff_creates_ticket_for_customer(self):
        self.login(self.support)
        response = self.post(
            "support:ticket_create",
            data={
                "customer": self.customer_b.pk,
                "title": "Phone order never arrived",
                "description": "Customer called about a missing order.",
                "source": Ticket.TicketSource.PHONE,
                "priority": Ticket.Priority.HIGH,
            },
        )
        created = Ticket.objects.get(title="Phone order never arrived")
        self.assertRedirects(
            response, reverse("support:ticket_detail", args=[created.pk])
        )
        self.assertEqual(created.customer, self.customer_b)
        self.assertEqual(created.created_by, self.support)
        self.assertEqual(created.status, Ticket.TicketStatus.NEW)

    # -- customer isolation (IDOR) ---------------------------------------
    def test_customer_cannot_open_another_customers_ticket(self):
        other = self.make_ticket(customer=self.customer_b, title="Their ticket")
        self.login(self.customer_user_a)
        response = self.client.get(
            reverse("support:ticket_detail", args=[other.pk])
        )
        self.assertIn(response.status_code, (403, 302))
        if response.status_code == 403:
            self.assertNotIn("Their ticket", response.content.decode())

    def test_customer_list_shows_only_own_tickets(self):
        own = self.make_ticket(customer=self.customer_a, title="My own ticket")
        self.make_ticket(customer=self.customer_b, title="Other customer ticket")

        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:my_tickets"))
        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn(own.title, body)
        self.assertNotIn("Other customer ticket", body)

    # -- export + role gate ----------------------------------------------
    def test_export_respects_filters(self):
        self.make_ticket(title="Exported resolved", status=Ticket.TicketStatus.RESOLVED)
        self.make_ticket(title="Still open")

        self.login(self.support)
        response = self.client.get(
            reverse("support:ticket_export"), {"status": "RESOLVED"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0][0], "ID")
        joined = " ".join(" ".join(row) for row in rows[1:])
        self.assertIn("Exported resolved", joined)
        self.assertNotIn("Still open", joined)

    def test_marketing_is_blocked_from_support_routes(self):
        self.login(self.marketing)
        for name in ("support:ticket_list", "support:ticket_export"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_non_post_hits_redirect_instead_of_erroring(self):
        self.login(self.support)
        for name in ("support:ticket_reply", "support:ticket_status",
                     "support:ticket_assign"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name, args=[self.ticket.pk]))
                self.assertEqual(response.status_code, 302)