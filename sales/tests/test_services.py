"""Service-level tests for the sales pipeline (WP-1.8).

Stage moves stay delegated to the model (which writes ``StageEvent`` and
``closed_at``); the service adds the WON→draft-invoice bridge.
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from finance.models import Invoice, InvoiceLine, InvoiceStatus
from sales.models import SalesOpportunity, SalesStage, StageEvent
from sales.services import (
    create_draft_invoice_from_won,
    follow_up,
    update_stage,
)
from support.models import Customer


class SalesServiceTestCase(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Nusrat Jahan",
            company="Nusrat Enterprise",
            email="nusrat@example.com",
            since=date(2025, 6, 1),
        )
        self.user = User.objects.create_user(
            email="marketing@example.com",
            name="Sadia Islam",
            password="Demo12345!",
            role=User.Role.MARKETING,
        )
        self.opportunity = SalesOpportunity.objects.create(
            customer=self.customer,
            title="Annual LED panel restock",
            amount=Decimal("420000.01"),
            stage=SalesStage.NEW_LEAD,
            expected_close_date=date(2027, 3, 5),
            owner=self.user,
        )

    def test_update_stage_writes_event_and_stamps_won(self):
        event = update_stage(
            self.opportunity.pk, SalesStage.CONTACTED, user=self.user
        )
        self.assertIsInstance(event, StageEvent)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.CONTACTED)
        self.assertEqual(event.from_stage, SalesStage.NEW_LEAD)
        self.assertEqual(event.to_stage, SalesStage.CONTACTED)

        update_stage(self.opportunity.pk, SalesStage.WON, user=self.user)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.WON)
        self.assertIsNotNone(self.opportunity.closed_at)
        self.assertEqual(
            StageEvent.objects.filter(opportunity=self.opportunity).count(), 2
        )

    def test_update_stage_same_stage_is_noop(self):
        result = update_stage(self.opportunity.pk, SalesStage.NEW_LEAD)
        self.assertIsNone(result)
        self.assertEqual(StageEvent.objects.count(), 0)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.NEW_LEAD)

    def test_follow_up_returns_note_without_writing_a_thread(self):
        result = follow_up(
            self.opportunity.pk, "  Called, asked for quote  ", self.user
        )
        self.assertEqual(result["opportunity"], self.opportunity)
        self.assertEqual(result["note"], "Called, asked for quote")
        self.assertIn("at", result)
        self.assertEqual(StageEvent.objects.count(), 0)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, SalesStage.NEW_LEAD)
        self.assertEqual(self.opportunity.lost_reason, "")

        with self.assertRaises(ValidationError):
            follow_up(self.opportunity.pk, "   ")

    def test_draft_invoice_from_won_requires_won(self):
        with self.assertRaises(ValidationError):
            create_draft_invoice_from_won(self.opportunity.pk)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_draft_invoice_from_won_creates_one_line_and_is_idempotent(self):
        update_stage(self.opportunity.pk, SalesStage.WON, user=self.user)
        invoice = create_draft_invoice_from_won(self.opportunity.pk)

        self.assertEqual(invoice.status, InvoiceStatus.DRAFT)
        self.assertEqual(invoice.customer, self.customer)
        self.assertEqual(invoice.subtotal, Decimal("420000.01"))
        self.assertEqual(invoice.total, Decimal("420000.01"))
        self.assertTrue(invoice.number.startswith("INV-"))
        lines = list(InvoiceLine.objects.filter(invoice=invoice))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].description, "Deal: Annual LED panel restock")
        self.assertEqual(lines[0].quantity, 1)
        self.assertEqual(lines[0].unit_price, Decimal("420000.01"))

        again = create_draft_invoice_from_won(self.opportunity.pk)
        self.assertEqual(again.pk, invoice.pk)
        self.assertEqual(Invoice.objects.count(), 1)