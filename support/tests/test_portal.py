"""Customer portal tests — WP-3.11 (C1–C5, 01 §5/§6.6, 02 §2.4).

Every portal queryset is reached through ``request.user.customer``; the tests
prove that a posted foreign customer id, a foreign ticket id and another
customer's offers/invoices never leak across the boundary.  The suite also
covers anonymous redirects, staff being refused on portal-only routes, the
mobile bottom-bar slot cap and the reply status rule.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role
from automation.models import Campaign, NotificationJob, RecipientLog
from finance.models import Invoice, Receivable
from support.models import Customer, Ticket, TicketMessage

User = get_user_model()

PASSWORD = "testpass123"


class PortalTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer_a = Customer.objects.create(
            name="Rahman Traders",
            company="Rahman Traders",
            email="rafiq@rahmantraders.test",
            phone="+8801812345601",
            area="Dhaka",
            since=date(2019, 3, 12),
        )
        cls.customer_b = Customer.objects.create(
            name="Alam Electronics",
            company="Alam Electronics & Lighting",
            email="shahid@alamelectronics.test",
            phone="+8801812345603",
            area="Chattogram",
            since=date(2020, 6, 1),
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
        cls.unlinked_customer = User.objects.create_user(
            email="unlinked@test.local",
            name="Unlinked Customer",
            password=PASSWORD,
            role=Role.CUSTOMER,
        )
        cls.support = User.objects.create_user(
            email="support@test.local",
            name="Sajid Support",
            password=PASSWORD,
            role=Role.SUPPORT,
        )

        cls.ticket_a = Ticket.objects.create(
            customer=cls.customer_a,
            title="Damaged fan delivery (A)",
            description="The fan arrived with a cracked blade.",
            source=Ticket.TicketSource.PORTAL,
        )
        cls.ticket_b = Ticket.objects.create(
            customer=cls.customer_b,
            title="Wrong bulb order (B)",
            description="The bulbs are the wrong wattage.",
            source=Ticket.TicketSource.WHATSAPP,
        )

        # SENT campaign with real send evidence for A.
        cls.campaign_a = Campaign.objects.create(
            name="Eid offer for A",
            subject="Eid Mubarak — 15% off fans",
            body_template="Dear {name}, enjoy 15% off fans this Eid.",
            status=Campaign.CampaignStatus.SENT,
        )
        cls.job_a = NotificationJob.objects.create(
            kind="campaign_send",
            campaign=cls.campaign_a,
            status=NotificationJob.JobStatus.DONE,
        )
        RecipientLog.objects.create(job=cls.job_a, email=cls.customer_a.email)

        # SENT campaign that only reached B.
        cls.campaign_b = Campaign.objects.create(
            name="Chattogram lighting offer",
            subject="Chattogram lighting week",
            body_template="Special lighting prices for Chattogram.",
            status=Campaign.CampaignStatus.SENT,
        )
        cls.job_b = NotificationJob.objects.create(
            kind="campaign_send",
            campaign=cls.campaign_b,
            status=NotificationJob.JobStatus.DONE,
        )
        RecipientLog.objects.create(job=cls.job_b, email=cls.customer_b.email)

        # Draft campaign with a log for A — not an offer until it is SENT.
        cls.draft_campaign = Campaign.objects.create(
            name="Draft offer",
            subject="Draft subject — should never show",
            status=Campaign.CampaignStatus.DRAFT,
        )
        cls.draft_job = NotificationJob.objects.create(
            kind="campaign_send",
            campaign=cls.draft_campaign,
            status=NotificationJob.JobStatus.DONE,
        )
        RecipientLog.objects.create(
            job=cls.draft_job, email=cls.customer_a.email
        )

        cls.invoice_a = Invoice.objects.create(
            number="INV-A-001",
            customer=cls.customer_a,
            due_on=date(2026, 12, 31),
            subtotal=Decimal("1234.00"),
            status=Invoice.InvoiceStatus.SENT,
        )
        cls.invoice_b = Invoice.objects.create(
            number="INV-B-001",
            customer=cls.customer_b,
            due_on=date(2026, 12, 31),
            subtotal=Decimal("9876.00"),
            status=Invoice.InvoiceStatus.SENT,
        )
        cls.receivable_a = Receivable.objects.create(
            customer=cls.customer_a,
            amount=Decimal("555.00"),
            due_date=date(2026, 12, 20),
        )
        cls.receivable_b = Receivable.objects.create(
            customer=cls.customer_b,
            amount=Decimal("777.00"),
            due_date=date(2026, 12, 21),
        )

    # -- helpers ----------------------------------------------------------
    def login(self, user):
        self.client.force_login(user)

    def make_ticket(self, customer=None, title="Support request",
                    description="Please help.", status=None):
        return Ticket.objects.create(
            customer=customer or self.customer_a,
            title=title,
            description=description,
            source=Ticket.TicketSource.PORTAL,
            status=status or Ticket.TicketStatus.NEW,
        )

    def portal_urls(self):
        return [
            reverse("support:portal_home"),
            reverse("support:portal_ticket_create"),
            reverse("support:portal_offers"),
            reverse("support:portal_ticket_detail", args=[self.ticket_a.pk]),
        ]

    # -- portal home ------------------------------------------------------
    def test_portal_home_shows_only_own_tickets_and_offers(self):
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:portal_home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.ticket_a.title)
        self.assertNotContains(response, self.ticket_b.title)
        self.assertContains(response, self.campaign_a.subject)
        self.assertNotContains(response, self.campaign_b.subject)
        self.assertNotContains(response, self.draft_campaign.subject)

    def test_portal_home_purchase_summary_is_own_only(self):
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:portal_home"))

        self.assertContains(response, self.invoice_a.number)
        self.assertNotContains(response, self.invoice_b.number)
        self.assertContains(response, "1,234.00")
        self.assertNotContains(response, "9,876.00")
        self.assertContains(response, "555.00")
        self.assertNotContains(response, "777.00")

    def test_portal_home_shows_latest_five_tickets(self):
        for index in range(7):
            self.make_ticket(title=f"Bulk ticket {index}")
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:portal_home"))

        self.assertEqual(len(response.context["tickets"]), 5)

    def test_portal_home_without_customer_link_renders_empty_states(self):
        self.login(self.unlinked_customer)
        response = self.client.get(reverse("support:portal_home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No offers right now")
        self.assertContains(response, "No tickets yet")
        self.assertContains(response, "No purchases on file")

    # -- create -----------------------------------------------------------
    def test_create_ticket_forces_session_customer(self):
        self.login(self.customer_user_a)
        response = self.client.post(
            reverse("support:portal_ticket_create"),
            {
                "title": "Foreign customer id posted",
                "description": "Please attach this to someone else.",
                "customer": self.customer_b.pk,
                "source": Ticket.TicketSource.EMAIL,
                "status": Ticket.TicketStatus.CLOSED,
            },
        )

        ticket = Ticket.objects.get(title="Foreign customer id posted")
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse("support:portal_ticket_detail", args=[ticket.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(ticket.customer, self.customer_a)
        self.assertEqual(ticket.source, Ticket.TicketSource.PORTAL)
        self.assertEqual(ticket.status, Ticket.TicketStatus.NEW)
        self.assertIsNone(ticket.created_by)

    def test_create_ticket_without_customer_link_shows_friendly_error(self):
        self.login(self.unlinked_customer)
        before = Ticket.objects.count()
        response = self.client.post(
            reverse("support:portal_ticket_create"),
            {"title": "Cannot attach", "description": "No CRM row."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Account not linked")
        self.assertEqual(Ticket.objects.count(), before)

    # -- thread -----------------------------------------------------------
    def test_portal_ticket_detail_opens_own_ticket(self):
        self.login(self.customer_user_a)
        response = self.client.get(
            reverse("support:portal_ticket_detail", args=[self.ticket_a.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.ticket_a.title)
        self.assertContains(response, self.ticket_a.description)

    def test_portal_ticket_detail_foreign_and_missing_ids_are_blocked(self):
        self.login(self.customer_user_a)
        foreign = self.client.get(
            reverse("support:portal_ticket_detail", args=[self.ticket_b.pk])
        )
        missing = self.client.get(
            reverse("support:portal_ticket_detail", args=[999999])
        )
        # A real ticket owned by another customer is a hard 403 (IDOR guard);
        # an unknown id gets the friendly 200 not-found page, like the staff
        # thread, so the allowed-role route check never sees a 500/404.
        self.assertEqual(foreign.status_code, 403)
        self.assertEqual(missing.status_code, 200)
        self.assertContains(missing, "Ticket not found")

    def test_portal_ticket_detail_without_customer_link_is_friendly(self):
        self.login(self.unlinked_customer)
        response = self.client.get(
            reverse("support:portal_ticket_detail", args=[self.ticket_a.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not linked to a customer record")

    def test_customer_reply_opens_waiting_ticket_and_sets_sender(self):
        waiting = self.make_ticket(
            title="Waiting on me", status=Ticket.TicketStatus.WAITING_CUSTOMER
        )
        self.login(self.customer_user_a)
        response = self.client.post(
            reverse("support:portal_ticket_detail", args=[waiting.pk]),
            {"body": "Here is the photo you asked for."},
        )

        self.assertEqual(response.status_code, 302)
        waiting.refresh_from_db()
        message = waiting.messages.get()
        self.assertEqual(message.sender_user, self.customer_user_a)
        self.assertFalse(message.is_internal_note)
        self.assertEqual(waiting.status, Ticket.TicketStatus.OPEN)

    def test_customer_reply_keeps_other_statuses(self):
        in_progress = self.make_ticket(
            title="Being worked", status=Ticket.TicketStatus.IN_PROGRESS
        )
        self.login(self.customer_user_a)
        self.client.post(
            reverse("support:portal_ticket_detail", args=[in_progress.pk]),
            {"body": "Any update?"},
        )

        in_progress.refresh_from_db()
        self.assertEqual(in_progress.status, Ticket.TicketStatus.IN_PROGRESS)

    def test_portal_thread_hides_internal_notes(self):
        TicketMessage.objects.create(
            ticket=self.ticket_a,
            sender_user=self.support,
            body="SECRET-INTERNAL-NOTE",
            is_internal_note=True,
        )
        TicketMessage.objects.create(
            ticket=self.ticket_a,
            sender_user=self.support,
            body="VISIBLE-STAFF-REPLY",
            is_internal_note=False,
        )
        self.login(self.customer_user_a)
        response = self.client.get(
            reverse("support:portal_ticket_detail", args=[self.ticket_a.pk])
        )

        self.assertNotContains(response, "SECRET-INTERNAL-NOTE")
        self.assertContains(response, "VISIBLE-STAFF-REPLY")

    # -- offers -----------------------------------------------------------
    def test_offers_page_lists_sent_campaigns_with_recipient_log(self):
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:portal_offers"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.campaign_a.subject)
        self.assertNotContains(response, self.campaign_b.subject)
        self.assertNotContains(response, self.draft_campaign.subject)

    def test_offers_page_empty_state_without_send_evidence(self):
        customer_c = Customer.objects.create(
            name="No Offers Ltd",
            company="No Offers Ltd",
            email="no-offers@test.local",
            since=date(2021, 1, 1),
        )
        user_c = User.objects.create_user(
            email="customer-c@test.local",
            name="No Offers Customer",
            password=PASSWORD,
            role=Role.CUSTOMER,
            customer=customer_c,
        )
        self.login(user_c)
        response = self.client.get(reverse("support:portal_offers"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No offers right now")

    # -- access control ---------------------------------------------------
    def test_staff_cannot_open_portal_only_routes(self):
        self.login(self.support)
        for url in self.portal_urls():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_anonymous_visitors_are_redirected_to_login(self):
        for url in self.portal_urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:auth_login"), response["Location"])

    # -- existing my_tickets list (C2) ------------------------------------
    def test_customer_only_sees_own_tickets_on_my_tickets(self):
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:my_tickets"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.ticket_a.title)
        self.assertNotContains(response, self.ticket_b.title)

    def test_staff_created_ticket_appears_for_the_customer(self):
        Ticket.objects.create(
            customer=self.customer_a,
            title="Created by support on the phone",
            description="Logged during a call.",
            source=Ticket.TicketSource.PHONE,
            created_by=self.support,
        )
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:my_tickets"))

        self.assertContains(response, "Created by support on the phone")

    # -- mobile bottom bar ------------------------------------------------
    def test_customer_bottom_nav_has_at_most_five_slots(self):
        self.login(self.customer_user_a)
        response = self.client.get(reverse("support:portal_home"))

        # Four links max in the registry + the template's "More" slot.
        self.assertLessEqual(len(response.context["bottom_nav"]), 4)
        rendered = response.content.decode().count('class="bottom-nav__item')
        self.assertLessEqual(rendered, 5)
        self.assertGreaterEqual(rendered, 1)
        for item in response.context["bottom_nav"]:
            with self.subTest(item=item["label"]):
                self.assertTrue(reverse(item["url_name"]))