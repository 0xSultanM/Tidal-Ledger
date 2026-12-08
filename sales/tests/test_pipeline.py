"""WP-3.2 — sales pipeline screens (K3/K4).

Acceptance rules covered here:

* a stage move writes one ``StageEvent`` and shows a toast; the same stage is
  a documented no-op;
* column counts and totals equal the exact ``Decimal`` sum per stage;
* overdue expected-close dates render with ``.is-overdue`` / the red date class;
* the mobile stage chips list all seven stages and the selected stage only;
* WON → draft invoice goes through ``sales.services.create_draft_invoice_from_won``
  (patched here, so a direct ``Invoice.objects.create`` would fail the test);
* the invoice button is guarded when the deal is not WON / already invoiced;
* MANAGER + MARKETING get 200, SUPPORT + HR/FINANCE get 403;
* the pipeline stays inside the 15-query budget with 50 deals.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.db.models import Sum
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.models import Invoice, InvoiceStatus
from sales.models import SalesOpportunity, SalesStage, StageEvent
from sales.services import create_draft_invoice_from_won
from support.models import Customer


class PipelineTestCase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.customer = Customer.objects.create(
            name="Nusrat Jahan",
            company="Nusrat Enterprise",
            email="nusrat@example.com",
            phone="+8801712345678",
            area="Dhaka",
            since=date(2025, 1, 15),
        )
        self.other_customer = Customer.objects.create(
            name="Rahim Uddin",
            company="Rahim Traders",
            email="rahim@example.com",
            area="Chattogram",
            since=date(2024, 11, 1),
        )

    # -- helpers ----------------------------------------------------------
    def make_deal(
        self,
        title="LED panel restock",
        amount="100000.00",
        stage=SalesStage.NEW_LEAD,
        *,
        customer=None,
        close=None,
        owner=None,
    ):
        return SalesOpportunity.objects.create(
            customer=customer or self.customer,
            title=title,
            amount=Decimal(amount),
            stage=stage,
            expected_close_date=close or (self.today + timedelta(days=21)),
            owner=owner,
        )

    def messages_of(self, response):
        return [str(message) for message in response.context["messages"]]

    # -- pipeline rendering ----------------------------------------------
    def test_pipeline_renders_seven_stage_columns(self):
        self.make_deal()
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:pipeline"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "sales/pipeline.html")

        columns = response.context["stage_columns"]
        self.assertEqual(len(columns), 7)
        self.assertEqual(
            [column["key"] for column in columns],
            [key for key, _label in SalesStage.choices],
        )
        self.assertEqual(
            columns[0]["label"], SalesStage.NEW_LEAD.label
        )

    def test_column_totals_equal_sum_of_stage_amounts(self):
        """Counts and totals are the exact Decimal sum per stage."""
        amounts = {
            SalesStage.NEW_LEAD: ["0.01", "10.10"],
            SalesStage.QUALIFIED: ["100000.01", "2500.50", "0.99"],
            SalesStage.WON: ["420000.00"],
            SalesStage.LOST: ["75.25", "24.75"],
        }
        for stage, stage_amounts in amounts.items():
            for index, amount in enumerate(stage_amounts):
                self.make_deal(
                    title=f"{stage} {index}", amount=amount, stage=stage
                )

        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:pipeline"))
        columns = {column["key"]: column for column in response.context["stage_columns"]}

        for stage, stage_amounts in amounts.items():
            expected = sum((Decimal(value) for value in stage_amounts), Decimal("0.00"))
            with self.subTest(stage=stage):
                self.assertEqual(columns[stage]["count"], len(stage_amounts))
                self.assertEqual(columns[stage]["total"], expected)

        # And the page agrees with a direct ORM aggregate (both directions).
        for stage in SalesStage.values:
            orm_total = SalesOpportunity.objects.filter(stage=stage).aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
            with self.subTest(stage=stage):
                self.assertEqual(columns[stage]["total"], orm_total)

        self.assertEqual(
            columns[SalesStage.QUALIFIED]["total"], Decimal("102501.50")
        )

    def test_overdue_expected_close_date_renders_red(self):
        overdue = self.make_deal(
            title="Overdue customs restock",
            close=self.today - timedelta(days=3),
        )
        future = self.make_deal(
            title="Future deal", close=self.today + timedelta(days=9)
        )

        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:pipeline"))
        columns = {column["key"]: column for column in response.context["stage_columns"]}
        cards = {
            card["title"]: card for card in columns[SalesStage.NEW_LEAD]["cards"]
        }
        self.assertTrue(cards[overdue.title]["overdue"])
        self.assertFalse(cards[future.title]["overdue"])
        self.assertContains(response, "is-overdue")
        self.assertContains(response, "pipeline__date--overdue")
        self.assertContains(response, "Overdue")

    def test_mobile_chips_contain_all_stages_with_counts(self):
        self.make_deal(stage=SalesStage.NEW_LEAD)
        self.make_deal(title="Contacted deal", stage=SalesStage.CONTACTED)
        self.make_deal(title="Won deal", stage=SalesStage.WON)

        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:pipeline"))
        for key, label in SalesStage.choices:
            with self.subTest(stage=key):
                self.assertContains(response, f"?stage={key}")
                self.assertContains(response, label)
        counts = {
            column["key"]: column["count"]
            for column in response.context["stage_columns"]
        }
        self.assertEqual(counts[SalesStage.NEW_LEAD], 1)
        self.assertEqual(counts[SalesStage.CONTACTED], 1)
        self.assertEqual(counts[SalesStage.WON], 1)
        self.assertEqual(counts[SalesStage.LOST], 0)

    def test_mobile_selected_stage_lists_only_that_stage(self):
        qualified = self.make_deal(title="Qualified deal", stage=SalesStage.QUALIFIED)
        self.make_deal(title="Won deal", stage=SalesStage.WON)

        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("sales:pipeline"), {"stage": SalesStage.QUALIFIED}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_stage"], SalesStage.QUALIFIED)
        self.assertEqual(response.context["selected_column"]["count"], 1)
        self.assertEqual(
            [card["title"] for card in response.context["selected_column"]["cards"]],
            [qualified.title],
        )
        self.assertContains(response, "pipeline__chip--active")

    def test_pipeline_query_budget_with_fifty_deals(self):
        stages = list(SalesStage.values)
        for index in range(50):
            self.make_deal(
                title=f"Deal {index}",
                amount="1000.00",
                stage=stages[index % len(stages)],
                customer=self.customer if index % 2 else self.other_customer,
                owner=self.marketing,
            )

        self.login_as("MARKETING")
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url_of("sales:pipeline"))
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 15)

    # -- stage moves ------------------------------------------------------
    def test_stage_change_writes_event_and_shows_toast(self):
        deal = self.make_deal()
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("sales:opportunity_stage", deal.pk),
            {"stage": SalesStage.CONTACTED},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StageEvent.objects.filter(opportunity=deal).count(), 1)
        event = StageEvent.objects.get(opportunity=deal)
        self.assertEqual(event.from_stage, SalesStage.NEW_LEAD)
        self.assertEqual(event.to_stage, SalesStage.CONTACTED)
        self.assertEqual(event.user, self.marketing)
        deal.refresh_from_db()
        self.assertEqual(deal.stage, SalesStage.CONTACTED)
        self.assertTrue(
            any("moved to Contacted" in message for message in self.messages_of(response))
        )

    def test_stage_change_to_same_stage_is_noop(self):
        deal = self.make_deal()
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("sales:opportunity_stage", deal.pk),
            {"stage": SalesStage.NEW_LEAD},
            follow=True,
        )
        self.assertEqual(StageEvent.objects.count(), 0)
        deal.refresh_from_db()
        self.assertEqual(deal.stage, SalesStage.NEW_LEAD)
        self.assertTrue(
            any("no change recorded" in message for message in self.messages_of(response))
        )

    def test_stage_change_get_redirects_to_detail(self):
        deal = self.make_deal()
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:opportunity_stage", deal.pk))
        self.assertRedirects(
            response, self.url_of("sales:opportunity_detail", deal.pk)
        )
        self.assertEqual(StageEvent.objects.count(), 0)

    # -- WON → draft invoice ---------------------------------------------
    def test_won_creates_draft_invoice_through_service(self):
        deal = self.make_deal(
            title="Annual LED panel restock",
            amount="420000.01",
            stage=SalesStage.WON,
        )
        self.login_as("MANAGER")
        with patch(
            "sales.views_pipeline.create_draft_invoice_from_won",
            wraps=create_draft_invoice_from_won,
        ) as service:
            response = self.client.post(
                self.url_of("sales:opportunity_detail", deal.pk),
                {"action": "create_invoice"},
            )

        service.assert_called_once_with(deal.pk)
        invoice = Invoice.objects.get(customer=self.customer)
        self.assertEqual(invoice.status, InvoiceStatus.DRAFT)
        self.assertEqual(invoice.subtotal, Decimal("420000.01"))
        self.assertEqual(invoice.lines.count(), 1)
        self.assertEqual(invoice.lines.get().description, "Deal: Annual LED panel restock")
        self.assertRedirects(
            response,
            reverse("finance:invoice_detail", args=[invoice.pk]),
            fetch_redirect_response=False,
        )

    def test_invoice_guard_when_deal_is_not_won(self):
        deal = self.make_deal(stage=SalesStage.NEGOTIATION)
        self.login_as("MANAGER")
        with patch(
            "sales.views_pipeline.create_draft_invoice_from_won",
            wraps=create_draft_invoice_from_won,
        ) as service:
            response = self.client.post(
                self.url_of("sales:opportunity_detail", deal.pk),
                {"action": "create_invoice"},
                follow=True,
            )
        service.assert_not_called()
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertTrue(
            any("Only a WON deal can be invoiced" in m for m in self.messages_of(response))
        )

    def test_invoice_guard_when_already_invoiced(self):
        deal = self.make_deal(amount="900.00", stage=SalesStage.WON)
        existing = create_draft_invoice_from_won(deal.pk)

        self.login_as("MANAGER")
        with patch(
            "sales.views_pipeline.create_draft_invoice_from_won",
            wraps=create_draft_invoice_from_won,
        ) as service:
            response = self.client.post(
                self.url_of("sales:opportunity_detail", deal.pk),
                {"action": "create_invoice"},
                follow=True,
            )
        service.assert_not_called()
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertTrue(
            any("already has draft invoice" in m for m in self.messages_of(response))
        )
        self.assertContains(response, existing.number)

    def test_marketing_returns_to_deal_after_invoice(self):
        """Invoices are finance-only, so marketing lands back on the deal."""
        deal = self.make_deal(stage=SalesStage.WON)
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("sales:opportunity_detail", deal.pk),
            {"action": "create_invoice"},
        )
        self.assertRedirects(
            response,
            self.url_of("sales:opportunity_detail", deal.pk),
            fetch_redirect_response=False,
        )
        self.assertEqual(Invoice.objects.count(), 1)

    # -- follow-ups -------------------------------------------------------
    def test_follow_up_shows_note_toast_without_persisting(self):
        deal = self.make_deal()
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("sales:opportunity_follow_up", deal.pk),
            {"note": "  Called the buyer, asked for a revised quote  "},
            follow=True,
        )
        self.assertEqual(StageEvent.objects.count(), 0)
        self.assertTrue(
            any(
                "Called the buyer, asked for a revised quote" in message
                for message in self.messages_of(response)
            )
        )
        # The persisted activity log is stage events, so it stays empty.
        self.assertContains(response, "No stage changes yet")

    def test_follow_up_requires_a_note(self):
        deal = self.make_deal()
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("sales:opportunity_follow_up", deal.pk),
            {"note": "   "},
            follow=True,
        )
        self.assertTrue(
            any("needs a note" in message for message in self.messages_of(response))
        )

    # -- create + detail --------------------------------------------------
    def test_opportunity_create_defaults_to_new_lead_and_assigns_owner(self):
        self.login_as("MARKETING")
        form_response = self.client.get(self.url_of("sales:opportunity_create"))
        self.assertEqual(form_response.status_code, 200)
        self.assertEqual(
            form_response.context["form"].fields["stage"].initial,
            SalesStage.NEW_LEAD,
        )

        response = self.client.post(
            self.url_of("sales:opportunity_create"),
            {
                "customer": self.other_customer.pk,
                "title": "Cotton fabric bulk order",
                "amount": "125000.50",
                "stage": SalesStage.NEW_LEAD,
                "expected_close_date": (self.today + timedelta(days=30)).isoformat(),
            },
        )
        deal = SalesOpportunity.objects.get(title="Cotton fabric bulk order")
        self.assertRedirects(
            response, self.url_of("sales:opportunity_detail", deal.pk)
        )
        self.assertEqual(deal.amount, Decimal("125000.50"))
        self.assertEqual(deal.stage, SalesStage.NEW_LEAD)
        self.assertEqual(deal.owner, self.marketing)

    def test_detail_renders_facts_stepper_and_activity_log(self):
        deal = self.make_deal(title="Warehouse LED retrofit", amount="75000.00")
        deal.update_stage(SalesStage.QUALIFIED, user=self.marketing)

        self.login_as("MARKETING")
        response = self.client.get(self.url_of("sales:opportunity_detail", deal.pk))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Warehouse LED retrofit")
        self.assertContains(response, "Nusrat Enterprise")
        self.assertContains(response, "75,000.00")
        self.assertContains(response, "pipe-stepper")
        self.assertContains(response, "Activity log")
        self.assertContains(response, "New Lead")
        self.assertContains(response, "Qualified")
        self.assertContains(response, "Move deal")
        # Not WON yet, so the invoice action is explained, not offered.
        self.assertContains(response, "to create a draft invoice")
        self.assertNotContains(response, "Create draft invoice")

    # -- role matrix ------------------------------------------------------
    def test_pipeline_routes_are_manager_and_marketing_only(self):
        deal = self.make_deal()
        urls = [
            self.url_of("sales:pipeline"),
            self.url_of("sales:opportunity_create"),
            self.url_of("sales:opportunity_detail", deal.pk),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assert_role_matrix(url, allowed=["MANAGER", "MARKETING"])