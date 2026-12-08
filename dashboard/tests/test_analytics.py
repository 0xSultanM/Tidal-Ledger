"""WP-4.2 — Marketing analytics dashboard (K1) tests.

Covers the five chart cards, the range chips (context + AJAX fragment), empty
data, role guards, token-only styling, chart-config JSON, the query budget and
the dashboard widget link that reaches the page.
"""

import json
import re
import time
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer, Ticket

User = get_user_model()

CHART_IDS = (
    "chart-sales-trend",
    "chart-demand",
    "chart-funnel",
    "chart-lead-sources",
    "chart-ticket-volume",
)


class AnalyticsFixture(TestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.users = {
            role: User.objects.create_user(
                email=f"{role.value.lower()}@analytics.example.com",
                name=f"{role.label} Analytics",
                password="StrongPass123!",
                role=role,
            )
            for role in Role
            if role != Role.CUSTOMER
        }
        self.customer = Customer.objects.create(
            name="Nadia Enterprise",
            company="Nadia Enterprise",
            email="nadia@analytics.example.com",
            area="Dhaka",
            since=self.today - timedelta(days=500),
        )

        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Eid campaign deal",
            amount=Decimal("150000.00"),
            stage=SalesStage.WON,
            expected_close_date=self.today,
            closed_at=self.today,
        )
        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Winter pipeline",
            amount=Decimal("90000.00"),
            stage=SalesStage.PROPOSAL_SENT,
            expected_close_date=self.today + timedelta(days=20),
        )
        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Old won deal",
            amount=Decimal("20000.00"),
            stage=SalesStage.WON,
            expected_close_date=self.today - timedelta(days=400),
            closed_at=self.today - timedelta(days=400),
        )

        self.tickets = [
            Ticket.objects.create(
                customer=self.customer,
                title=f"Enquiry {source}",
                description="Need a quote",
                source=source,
            )
            for source in (
                Ticket.TicketSource.WHATSAPP,
                Ticket.TicketSource.WHATSAPP,
                Ticket.TicketSource.EMAIL,
                Ticket.TicketSource.PORTAL,
            )
        ]

    def login_as(self, role):
        self.client.force_login(self.users[Role(role)])

    @property
    def url(self):
        return reverse("dashboard:marketing_analytics")


class AccessTests(AnalyticsFixture):
    def test_marketing_and_manager_get_200(self):
        for role in (Role.MARKETING, Role.MANAGER):
            with self.subTest(role=role):
                self.login_as(role)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, 200, response.content[:300])

    def test_support_and_hr_are_forbidden(self):
        for role in (Role.SUPPORT, Role.HR_FINANCE):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])


class PageTests(AnalyticsFixture):
    def test_all_five_chart_containers_and_fallback_tables_render(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(self.url)
        html = response.content.decode()
        for chart_id in CHART_IDS:
            with self.subTest(chart=chart_id):
                self.assertIn(f'id="{chart_id}"', html)
        self.assertEqual(response.content.count(b"data-chart-card="), 5)
        self.assertEqual(html.count("View data table"), 5)
        self.assertGreaterEqual(html.count("data-chart-skeleton"), 5)
        self.assertEqual(html.count('class="chart-card__data"'), 5)

    def test_range_chips_render_and_active_range_is_in_context(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(self.url, {"range": "quarter"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["range_key"], "quarter")
        self.assertEqual(response.context["range_label"], "This quarter")
        self.assertContains(response, "?range=month")
        self.assertContains(response, "?range=quarter")
        self.assertContains(response, "?range=year")
        self.assertContains(response, "?range=all")
        self.assertContains(response, 'href="?range=quarter"')
        self.assertContains(response, 'aria-current="true"')

    def test_unknown_range_falls_back_to_month(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(self.url, {"range": "decade"})
        self.assertEqual(response.context["range_key"], "month")

    def test_range_changes_bucket_count(self):
        self.login_as(Role.MARKETING)
        month = self.client.get(self.url, {"range": "month"})
        year = self.client.get(self.url, {"range": "all"})
        month_chart = month.context["charts"][0]
        year_chart = year.context["charts"][0]
        self.assertLess(len(month_chart["labels"]), len(year_chart["labels"]))
        self.assertEqual(len(year_chart["labels"]), 24)

    def test_lead_sources_use_ticket_channels(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(self.url)
        sources = next(
            chart for chart in response.context["charts"] if chart["key"] == "lead-sources"
        )
        self.assertEqual(
            sources["labels"],
            [label for _value, label in Ticket.TicketSource.choices],
        )
        self.assertEqual(sum(sources["rows"][i]["tickets"] for i in range(len(sources["rows"]))), 4)

    def test_ajax_fragment_returns_only_the_chart_grid(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(
            self.url, {"range": "year"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.templates[0].name,
            "dashboard/analytics_charts.html",
        )
        self.assertNotIn(
            "dashboard/analytics.html",
            [template.name for template in response.templates],
        )
        self.assertNotContains(response, "<html")
        self.assertContains(response, 'id="chart-funnel"')
        self.assertEqual(response.context["range_key"], "year")

    def test_no_inline_hex_or_style_attributes(self):
        self.login_as(Role.MARKETING)
        html = self.client.get(self.url).content.decode()
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{6}", html))
        self.assertNotIn('style="', html)

    def test_every_chart_config_is_valid_json(self):
        self.login_as(Role.MARKETING)
        html = self.client.get(self.url).content.decode()
        configs = re.findall(
            r'<script type="application/json">(.*?)</script>', html, re.S
        )
        self.assertEqual(len(configs), 5)
        parsed = [json.loads(blob) for blob in configs]
        types = [config["type"] for config in parsed]
        self.assertEqual(types.count("line"), 2)
        self.assertEqual(set(types), {"line", "bar", "hbar", "doughnut"})
        for config in parsed:
            with self.subTest(type=config["type"]):
                self.assertTrue(config["labels"])
                self.assertIn("datasets", config)
        money = next(config for config in parsed if config["type"] == "line")
        self.assertNotEqual(money.get("bdt"), False)


class EmptyDataTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="empty@analytics.example.com",
            name="Empty Analytics",
            password="StrongPass123!",
            role=Role.MARKETING,
        )

    def test_empty_database_renders_all_charts_without_error(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard:marketing_analytics"))
        self.assertEqual(response.status_code, 200)
        for chart_id in CHART_IDS:
            with self.subTest(chart=chart_id):
                self.assertContains(response, f'id="{chart_id}"')
        self.assertContains(response, "No data for this range yet.")


class BudgetTests(AnalyticsFixture):
    def test_page_stays_within_fifteen_queries(self):
        self.login_as(Role.MARKETING)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(self.url, {"range": "year"})
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(captured), 15)

    def test_page_renders_under_two_seconds(self):
        self.login_as(Role.MARKETING)
        started = time.perf_counter()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertLess(time.perf_counter() - started, 2.0)


class WidgetLinkTests(AnalyticsFixture):
    def test_marketing_dashboard_widget_links_to_analytics(self):
        self.login_as(Role.MARKETING)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-widget="analytics-link"')
        self.assertContains(
            response, f'href="{reverse("dashboard:marketing_analytics")}"'
        )