"""WP-3.12 — the CRM demo story in one Django test (03 §7 steps 5–6).

A simulated WhatsApp message arrives and becomes a ticket in the inbox; the
support agent replies (NEW → OPEN → IN_PROGRESS) and resolves it. The same
customer then wins a sales deal, which produces a one-line DRAFT invoice. An
Eid campaign for ``segment={}`` is queued (one ``PENDING`` outbox job), and the
worker drains it to ``DONE`` with every recipient counted in Decimal-safe
integers. No sleeps, no wall-clock waits: every step calls the same service or
view the browser does.

The invoice total is asserted as :class:`~decimal.Decimal` to the paisa, and the
campaign counters are exact integers — the proof the M3 gate asks for.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from automation.models import Campaign, FestivalEvent, NotificationJob
from automation.services_campaigns import queue_campaign, resolve_recipients
from automation.services_send import drain_once, job_counts
from core.tests.base import RoleTestCase
from finance.models import Invoice, InvoiceStatus
from sales.models import SalesOpportunity, SalesStage
from sales.services import create_draft_invoice_from_won, update_stage
from support.models import Ticket
from support.services_intake import create_external_ticket


class CrmStoryTestCase(RoleTestCase):
    """One continuous story: intake → ticket thread → WON → invoice → send."""

    def test_intake_to_send_story(self):
        # ------------------------------------------------------------------
        # 1. Simulated WhatsApp intake → ticket in the unified inbox
        # ------------------------------------------------------------------
        phone = "+8801700009999"
        message = "E2E Story — LED panels arrived damaged"
        ticket = create_external_ticket(
            source=Ticket.TicketSource.WHATSAPP,
            phone=phone,
            name="E2E Story Buyer",
            message=message,
            external_id="crm-story-0001",
        )

        self.assertEqual(ticket.source, Ticket.TicketSource.WHATSAPP)
        self.assertEqual(ticket.status, Ticket.TicketStatus.NEW)
        self.assertIsNone(ticket.created_by)
        self.assertEqual(ticket.title, message)
        self.assertEqual(ticket.customer.phone, "8801700009999")

        self.login_as(Role.SUPPORT)
        inbox = self.client.get(reverse("support:ticket_list"))
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, ticket.title)

        # ------------------------------------------------------------------
        # 2. Reply through the thread view → OPEN; resolve through the
        #    status view → RESOLVED (the workflow needs the second reply to
        #    reach IN_PROGRESS, which is the only state RESOLVED may leave).
        # ------------------------------------------------------------------
        reply_url = reverse("support:ticket_reply", args=[ticket.pk])
        self.client.post(
            reply_url,
            {"body": "Thanks for reaching out — we are sending a replacement."},
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.TicketStatus.OPEN)
        self.assertEqual(ticket.messages.count(), 1)

        self.client.post(
            reply_url,
            {"body": "The courier will call you today with a slot."},
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.TicketStatus.IN_PROGRESS)
        self.assertEqual(ticket.messages.count(), 2)

        self.client.post(
            reverse("support:ticket_status", args=[ticket.pk]),
            {"status": Ticket.TicketStatus.RESOLVED},
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.TicketStatus.RESOLVED)

        # ------------------------------------------------------------------
        # 3. Same customer wins a deal → one-line DRAFT invoice, exact total
        # ------------------------------------------------------------------
        self.login_as(Role.MARKETING)
        amount = Decimal("12345.67")
        opportunity = SalesOpportunity.objects.create(
            customer=ticket.customer,
            title="E2E Story deal",
            amount=amount,
            stage=SalesStage.NEW_LEAD,
            expected_close_date=timezone.localdate() + timedelta(days=30),
            owner=self.marketing,
        )

        event = update_stage(opportunity.pk, SalesStage.WON, user=self.marketing)
        self.assertIsNotNone(event)
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.stage, SalesStage.WON)
        self.assertEqual(opportunity.closed_at, timezone.localdate())

        invoice = create_draft_invoice_from_won(opportunity.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, InvoiceStatus.DRAFT)
        self.assertEqual(invoice.customer_id, ticket.customer_id)
        self.assertEqual(invoice.lines.count(), 1)
        line = invoice.lines.get()
        self.assertEqual(line.quantity, 1)
        self.assertEqual(line.unit_price, amount)
        self.assertEqual(invoice.subtotal, amount)
        self.assertEqual(invoice.tax, Decimal("0.00"))
        self.assertEqual(invoice.total, amount)

        # ------------------------------------------------------------------
        # 4. Eid campaign (segment {}) → ONE PENDING job → worker DONE/SENT
        # ------------------------------------------------------------------
        festival = FestivalEvent.objects.create(
            name="Eid-ul-Fitr",
            date=timezone.localdate() + timedelta(days=45),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
            greeting_tag="Eid Mubarak",
        )
        campaign = Campaign.objects.create(
            name="Eid Story Blast",
            channel=Campaign.CampaignChannel.EMAIL,
            festival=festival,
            segment={},
            subject="Eid Mubarak — a festive offer",
            body_template="Eid Mubarak, {name}! Visit us for the festive collection.",
            created_by=self.marketing,
        )
        recipients = resolve_recipients({}).count()
        self.assertGreater(recipients, 0)

        job = queue_campaign(campaign, user=self.marketing)
        campaign.refresh_from_db()
        self.assertEqual(job.status, NotificationJob.JobStatus.PENDING)
        self.assertEqual(job.payload["count"], recipients)
        self.assertEqual(
            NotificationJob.objects.filter(
                campaign=campaign,
                status=NotificationJob.JobStatus.PENDING,
            ).count(),
            1,
        )
        self.assertEqual(campaign.status, Campaign.CampaignStatus.QUEUED)

        processed = drain_once()
        self.assertIsNotNone(processed)
        self.assertEqual(processed.pk, job.pk)
        processed.refresh_from_db()
        campaign.refresh_from_db()

        self.assertEqual(processed.status, NotificationJob.JobStatus.DONE)
        counts = job_counts(processed)
        self.assertEqual(counts["sent"], recipients)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(campaign.status, Campaign.CampaignStatus.SENT)
        self.assertEqual(campaign.sent_count, recipients)
        self.assertEqual(campaign.failed_count, 0)
        self.assertFalse(
            NotificationJob.objects.filter(
                status=NotificationJob.JobStatus.PENDING
            ).exists()
        )