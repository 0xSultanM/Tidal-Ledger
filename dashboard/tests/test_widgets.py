"""WP-4.5 role-widget contract tests (02 §7).

Evidence for the wave:

* the top-level ``data-widget`` order on every home matches 02 §7 numbering;
* every role home renders on an empty database (no 500);
* each role stays inside the 15-query page budget;
* alert-strip links carry the filter they describe and the marketing banner
  prefills the festival builder;
* customer widgets only link into the ``/c/`` portal, never staff routes;
* widget services do not N+1 (``select_related`` keeps each list at one query).
"""

from datetime import timedelta
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from dashboard import services
from dashboard.tests.test_shell import DashboardFixtureMixin
from finance.models import Invoice, InvoiceStatus
from support.models import TicketMessage

User = get_user_model()


#: 02 §7 numbering, top-level widgets in DOM order.
WIDGET_ORDER = {
    Role.MANAGER: [
        "alert-strip",          # §7.1
        "stat-grid",            # §7.2
        "supply-monitor",       # §7.3
        "aging-chart",          # §7.4
        "sales-trend",          # §7.5
        "team-summary",         # §7.6
    ],
    Role.HR_FINANCE: [
        "payroll",              # §7.1
        "aging-lists",          # §7.2 (receivables + payables)
        "cashflow-chart",       # §7.3
        "invoice-stats",        # §7.4
        "budgets",              # §7.5
        "quick-links",          # §7.6
    ],
    Role.SUPPORT: [
        "support-hero",         # §7.1
        "ticket-sources",       # §7.2
        "open-threads",         # §7.3
        "support-stats",        # §7.4
        "pending-customer",     # §7.5
    ],
    Role.MARKETING: [
        "festival-banner",      # §7.1
        "sales-trend",          # §7.2
        "loyal-customers",      # §7.3
        "pipeline-funnel",      # §7.4
        "scheduled-campaigns",  # §7.5
        "automation-rules",     # §7.6
        "analytics-link",       # K1 utility card (not ranked by §7)
    ],
    Role.CUSTOMER: [
        "offers",               # §7.1
        "help-cta",             # §7.2
        "my-tickets",           # §7.3
        "purchase-summary",     # §7.4
    ],
}

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class _GridWidgetParser(HTMLParser):
    """Collect one widget marker per direct child of the first ``.dash-grid``.

    Layouts wrap each widget in a ``dash-span-*`` cell, so the marker sits one
    level below the grid child; HR's aging block puts the marker on the cell
    itself. Either way, only the *first* marker inside each cell counts, which
    keeps nested widget markup from inflating the snapshot.
    """

    def __init__(self):
        super().__init__()
        self.stack = []
        self.grid_depth = None
        self.child_captured = False
        self.widgets = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        depth = len(self.stack) + 1
        if self.grid_depth is None:
            if "dash-grid" in classes:
                self.grid_depth = depth
        else:
            if depth == self.grid_depth + 1:
                self.child_captured = False
            if (
                depth > self.grid_depth
                and not self.child_captured
                and attributes.get("data-widget")
            ):
                self.widgets.append(attributes["data-widget"])
                self.child_captured = True
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.stack.pop()

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()
        if self.grid_depth is not None and len(self.stack) < self.grid_depth:
            self.grid_depth = None


def widget_sequence(html):
    parser = _GridWidgetParser()
    parser.feed(html)
    return parser.widgets


def _tables(captured):
    names = []
    for query in captured:
        sql = query["sql"]
        marker = 'FROM "'
        index = sql.find(marker)
        while index != -1:
            start = index + len(marker)
            end = sql.find('"', start)
            names.append(sql[start:end])
            index = sql.find(marker, end)
    return names


class WidgetOrderTests(DashboardFixtureMixin, TestCase):
    def test_widget_order_snapshot_matches_02_section_7(self):
        for role, expected in WIDGET_ORDER.items():
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(widget_sequence(response.content.decode()), expected)


class EmptyDatabaseTests(TestCase):
    def setUp(self):
        self.users = {
            role: User.objects.create_user(
                email=f"empty-{role.lower()}@example.com",
                name=f"{role.title()} User",
                password="StrongPass123!",
                role=role,
            )
            for role in Role.values
        }

    def test_every_role_home_renders_on_empty_database(self):
        for role in Role.values:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                # The layout is real markup, not an error page.
                self.assertEqual(
                    widget_sequence(response.content.decode()), WIDGET_ORDER[role]
                )


class QueryBudgetTests(DashboardFixtureMixin, TestCase):
    def test_each_role_home_stays_at_or_below_fifteen_queries(self):
        for role in Role.values:
            with self.subTest(role=role):
                self.login(role)
                with CaptureQueriesContext(connection) as captured:
                    response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                self.assertLessEqual(len(captured), 15)

    def test_widget_aggregates_stay_within_two_queries(self):
        cases = {
            "sales_trend": lambda: services.sales_trend(30),
            "budget_overruns": lambda: services.budget_overruns(3),
            "avg_first_response": services.avg_first_response,
            "oldest_unanswered": services.oldest_unanswered,
            "ticket_source_counts": services.ticket_source_counts,
            "invoice_stats": services.invoice_stats,
            "cashflow_12m": lambda: services.cashflow_12m(12),
        }
        for name, call in cases.items():
            with self.subTest(widget=name):
                with CaptureQueriesContext(connection) as captured:
                    call()
                self.assertLessEqual(len(captured), 2)


class ClickThroughTests(DashboardFixtureMixin, TestCase):
    def test_alert_strip_links_carry_the_status_filter(self):
        self.login(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        for url in (
            reverse("inventory:stock_list") + "?status=LOW_STOCK",
            reverse("inventory:stock_list") + "?status=OUT_OF_STOCK",
            reverse("supplychain:order_list") + "?status=IN_TRANSIT",
        ):
            with self.subTest(url=url):
                self.assertContains(response, f'href="{url}"')

    def test_marketing_banner_prefills_the_festival_builder(self):
        self.login(Role.MARKETING)
        festival = services.next_festival()
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(
            response,
            f'href="{reverse("automation:festival_suggest_campaign")}'
            f'?festival={festival.pk}"',
        )

    def test_marketing_send_now_and_rule_toggles_post(self):
        self.login(Role.MARKETING)
        response = self.client.get(reverse("dashboard:home_view"))
        campaign = services.scheduled_campaigns(1)[0]
        rule = services.active_rules(1)[0]
        self.assertContains(
            response,
            f'action="{reverse("automation:campaign_queue", args=[campaign.pk])}"',
        )
        self.assertContains(
            response,
            f'action="{reverse("automation:rule_toggle", args=[rule.pk])}"',
        )
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_marketing_loyal_export_and_trend_chips(self):
        self.login(Role.MARKETING)
        response = self.client.get(
            reverse("dashboard:home_view"),
            {"trend_range": "90", "trend_segment": "loyal"},
        )
        self.assertContains(response, f'href="{reverse("sales:loyal_export")}"')
        self.assertContains(response, "last 90 days")
        self.assertContains(response, "Loyal top-10")
        self.assertContains(response, "chip--active")

    def test_customer_widgets_link_only_into_the_portal(self):
        self.login(Role.CUSTOMER)
        response = self.client.get(reverse("dashboard:home_view"))
        portal_urls = [
            reverse("support:portal_ticket_create"),
            reverse("support:portal_offers"),
            reverse("support:portal_home"),
            reverse("support:my_tickets"),
        ]
        for ticket in services.customer_tickets(self.users[Role.CUSTOMER], 10):
            portal_urls.append(
                reverse("support:portal_ticket_detail", args=[ticket.pk])
            )
        for url in portal_urls:
            with self.subTest(url=url):
                self.assertContains(response, f'href="{url}"')
        # The staff ticket screen is not a customer destination.
        self.assertNotContains(
            response, f'href="{reverse("support:ticket_create")}"'
        )

    def test_stat_cards_are_two_up_on_mobile(self):
        self.login(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        html = response.content.decode()
        self.assertIn('class="stat-grid"', html)
        css = (Path(settings.BASE_DIR) / "static/css/apps/dashboard.css").read_text()
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", css)
        self.assertIn("grid-template-columns: repeat(4, minmax(0, 1fr))", css)


class NoNPlusOneTests(DashboardFixtureMixin, TestCase):
    def test_widget_services_prejoin_their_related_rows(self):
        cases = {
            "supply_monitor": (
                lambda: services.supply_monitor(5),
                lambda row: row.supplier.name,
            ),
            "overdue_receivables": (
                lambda: services.overdue_receivables(5),
                lambda row: row.customer.name,
            ),
            "payables_due_soon": (
                lambda: services.payables_due_soon(5),
                lambda row: row.supplier.name,
            ),
            "open_threads": (
                lambda: services.open_threads(5),
                lambda row: row.customer.name,
            ),
            "scheduled_campaigns": (
                lambda: services.scheduled_campaigns(3),
                lambda row: row.get_channel_display(),
            ),
        }
        for name, (fetch, read) in cases.items():
            with self.subTest(widget=name):
                with CaptureQueriesContext(connection) as captured:
                    rows = list(fetch())
                    for row in rows:
                        read(row)
                self.assertLessEqual(len(captured), 1)

    def test_page_does_not_refetch_lookup_tables(self):
        for role, forbidden in (
            (Role.MANAGER, "supplychain_supplier"),
            (Role.SUPPORT, "support_customer"),
            (Role.CUSTOMER, "support_customer"),
        ):
            with self.subTest(role=role):
                self.login(role)
                with CaptureQueriesContext(connection) as captured:
                    response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(forbidden, _tables(captured))


class WidgetDataTests(DashboardFixtureMixin, TestCase):
    def test_support_renders_a_real_average_first_response(self):
        self.login(Role.SUPPORT)
        ticket = services.open_threads(1)[0]
        old = timezone.now() - timedelta(hours=2)
        ticket.__class__.objects.filter(pk=ticket.pk).update(created_at=old)
        TicketMessage.objects.create(
            ticket=ticket,
            sender_user=self.users[Role.SUPPORT],
            body="On it now.",
        )
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(response, "2h 00m")

    def test_customer_purchase_summary_hides_draft_invoices(self):
        self.login(Role.CUSTOMER)
        Invoice.objects.create(
            number="INV-DRAFT-001",
            customer=self.customer,
            due_on=self.today,
            subtotal=Decimal("1000.00"),
            tax=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
        )
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertNotContains(response, "INV-DRAFT-001")
        self.assertContains(response, "INV-2026-001")

    def test_hr_budget_overruns_are_real_spend_rows(self):
        response_rows = services.budget_overruns(3)
        self.assertEqual(len(response_rows), 1)
        self.assertEqual(response_rows[0]["category"], "Logistics")
        self.assertEqual(response_rows[0]["spent"], Decimal("0.00"))
        self.assertFalse(response_rows[0]["is_over"])