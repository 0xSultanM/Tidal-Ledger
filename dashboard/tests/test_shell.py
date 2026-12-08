"""WP-1.6 dashboard shell tests.

Covers role dispatch (five distinct layouts), widget click-through targets,
the per-role query budget, the mobile 2-up stat grid hook, and the staff-only
``/_poll/`` badge endpoint.
"""

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from automation.models import AutomationRule, Campaign, FestivalEvent
from finance.models import (
    Budget,
    Employee,
    Invoice,
    InvoiceStatus,
    Payable,
    PayrollRun,
    PayStatus,
    Receivable,
)
from inventory.models import StockItem, StockStatus
from sales.models import SalesOpportunity, SalesStage
from supplychain.models import OrderKind, OrderStatus, Supplier, SupplyOrder
from support.models import Customer, Ticket

User = get_user_model()


ROLE_LAYOUTS = {
    Role.MANAGER: (
        "dashboard/home_manager.html",
        ["Stock value", "Supply monitor", "Receivables vs payables"],
    ),
    Role.HR_FINANCE: (
        "dashboard/home_hr.html",
        ["Payroll this month", "Overdue receivables", "Payables due soon", "New invoice"],
    ),
    Role.SUPPORT: (
        "dashboard/home_support.html",
        ["Inbox by source", "Open threads", "Today's service level", "Pending customer"],
    ),
    Role.MARKETING: (
        "dashboard/home_marketing.html",
        ["Next festival", "Loyal customers", "Pipeline funnel", "Scheduled campaigns"],
    ),
    Role.CUSTOMER: (
        "dashboard/home_customer.html",
        ["Active offers", "My tickets", "Recent purchases", "Create a ticket"],
    ),
}


class DashboardFixtureMixin:
    def setUp(self):
        self.today = timezone.localdate()
        self.customer = Customer.objects.create(
            name="Karim Traders",
            company="Karim Traders",
            email="karim@example.com",
            area="Dhaka",
            since=self.today - timedelta(days=400),
        )
        self.users = {}
        for role in Role.values:
            kwargs = {"customer": self.customer} if role == Role.CUSTOMER else {}
            self.users[role] = User.objects.create_user(
                email=f"{role.lower()}@example.com",
                name=f"{role.title()} User",
                password="StrongPass123!",
                role=role,
                **kwargs,
            )

        self.supplier = Supplier.objects.create(
            name="Shenzhen Guanghua",
            country="China",
            kind="INTERNATIONAL",
        )
        StockItem.objects.create(
            name="LED Driver", sku="LED-001", quantity=4, reorder_level=10, location="Dhaka"
        )
        StockItem.objects.create(
            name="Cotton Fabric", sku="FAB-002", quantity=0, reorder_level=5, location="CTG"
        )
        StockItem.objects.create(
            name="Packaging Roll", sku="PKG-003", quantity=80, reorder_level=10, location="Dhaka"
        )
        SupplyOrder.objects.create(
            reference="IMP-2026-001",
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            region="Dhaka",
            expected_date=self.today - timedelta(days=2),
            amount=Decimal("125000.00"),
            status=OrderStatus.AT_CUSTOMS,
        )
        SupplyOrder.objects.create(
            reference="IMP-2026-002",
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            region="CTG",
            expected_date=self.today + timedelta(days=6),
            amount=Decimal("80000.00"),
            status=OrderStatus.IN_TRANSIT,
        )
        Ticket.objects.create(
            customer=self.customer,
            title="Where is IMP-2026-001?",
            description="Still at customs?",
            source=Ticket.TicketSource.WHATSAPP,
            status=Ticket.TicketStatus.OPEN,
        )
        Ticket.objects.create(
            customer=self.customer,
            title="Damaged carton",
            description="Need a replacement",
            source=Ticket.TicketSource.MESSENGER,
            status=Ticket.TicketStatus.WAITING_CUSTOMER,
        )
        Ticket.objects.create(
            customer=self.customer,
            title="Price list",
            description="Cotton fabric",
            source=Ticket.TicketSource.EMAIL,
            status=Ticket.TicketStatus.RESOLVED,
        )
        Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("45000.00"),
            due_date=self.today - timedelta(days=9),
            status=PayStatus.OVERDUE,
        )
        Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("31000.00"),
            due_date=self.today + timedelta(days=3),
            status=PayStatus.UNPAID,
        )
        Invoice.objects.create(
            number="INV-2026-001",
            customer=self.customer,
            due_on=self.today - timedelta(days=3),
            subtotal=Decimal("20000.00"),
            tax=Decimal("1000.00"),
            status=InvoiceStatus.OVERDUE,
        )
        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Eid bulk order",
            amount=Decimal("150000.00"),
            stage=SalesStage.WON,
            expected_close_date=self.today,
            closed_at=self.today,
        )
        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Winter stock",
            amount=Decimal("90000.00"),
            stage=SalesStage.PROPOSAL_SENT,
            expected_close_date=self.today + timedelta(days=20),
        )
        FestivalEvent.objects.create(
            name="Pohela Boishakh",
            date=self.today + timedelta(days=21),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
        )
        Campaign.objects.create(
            name="Eid offer",
            status=Campaign.CampaignStatus.SCHEDULED,
            scheduled_at=timezone.now() + timedelta(days=2),
            subject="Eid Mubarak",
        )
        Campaign.objects.create(
            name="Winter sale",
            status=Campaign.CampaignStatus.SENT,
            subject="Winter clearance",
            body_template="Up to 20% off for loyal buyers.",
        )
        AutomationRule.objects.create(
            type=AutomationRule.AutomationType.FESTIVAL_OFFER,
            rule={"trigger": "festival_soon", "days": 21},
            is_active=True,
        )
        Budget.objects.create(
            category="Logistics",
            year=self.today.year,
            month=self.today.month,
            amount=Decimal("50000.00"),
        )
        employee = Employee.objects.create(
            name="Rahim",
            designation="Accounts",
            basic_salary=Decimal("40000.00"),
            joined_on=self.today - timedelta(days=500),
        )
        PayrollRun.objects.create(
            employee=employee,
            period_month=self.today.month,
            period_year=self.today.year,
            gross=Decimal("40000.00"),
            deduction=Decimal("2000.00"),
        )

    def login(self, role):
        self.client.force_login(self.users[role])


class RoleDispatchTests(DashboardFixtureMixin, TestCase):
    def test_each_role_renders_its_own_layout_and_widgets(self):
        for role, (template, expected_texts) in ROLE_LAYOUTS.items():
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template)
                self.assertTemplateUsed(response, "dashboard/_base.html")
                for text in expected_texts:
                    self.assertContains(response, text)

    def test_primary_click_through_targets(self):
        expectations = {
            Role.MANAGER: [
                reverse("inventory:stock_list"),
                reverse("supplychain:order_list") + "?track=incoming",
                reverse("support:ticket_list") + "?status=OPEN",
            ],
            Role.HR_FINANCE: [
                reverse("finance:invoice_create"),
                reverse("finance:payroll_list"),
                reverse("finance:receivable_list"),
            ],
            Role.SUPPORT: [reverse("support:ticket_list") + "?status=OPEN"],
            Role.MARKETING: [reverse("automation:campaign_create")],
            Role.CUSTOMER: [reverse("support:portal_ticket_create")],
        }
        for role, urls in expectations.items():
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("dashboard:home_view"))
                for url in urls:
                    self.assertContains(response, f'href="{url}"')

    def test_anonymous_home_redirects_to_login(self):
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/")


class QueryBudgetTests(DashboardFixtureMixin, TestCase):
    def test_each_role_home_stays_within_15_queries(self):
        for role in Role.values:
            with self.subTest(role=role):
                self.login(role)
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(reverse("dashboard:home_view"))
                self.assertEqual(response.status_code, 200)
                # Printed by the suite so the report carries real budgets.
                print(f"dashboard query budget {role}: {len(queries)}")
                self.assertLessEqual(len(queries), 15)


class MobileLayoutTests(DashboardFixtureMixin, TestCase):
    def test_stat_grid_is_two_up_on_mobile_and_has_desktop_hook(self):
        self.login(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        html = response.content.decode()
        self.assertIn('class="stat-grid"', html)
        # Layout rules live in the sanctioned per-app stylesheet (03 §2.5 rule 4).
        self.assertIn('href="/static/css/apps/dashboard.css"', html)
        css = (Path(settings.BASE_DIR) / "static/css/apps/dashboard.css").read_text()
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", css)
        self.assertIn("grid-template-columns: repeat(4, minmax(0, 1fr))", css)
        # 02 §7 order: alert strip before stat cards, monitor before charts.
        self.assertLess(
            html.index('data-widget="alert-strip"'),
            html.index('data-widget="stat-grid"'),
        )
        self.assertLess(html.index("Supply monitor"), html.index("Receivables vs payables"))

    def test_mobile_stack_order_for_each_role(self):
        expected_pairs = {
            Role.MANAGER: ('data-widget="supply-monitor"', 'data-widget="aging-chart"'),
            Role.HR_FINANCE: ('data-widget="payroll"', 'data-widget="overdue-receivables"'),
            Role.SUPPORT: ('data-widget="ticket-sources"', 'data-widget="open-threads"'),
            Role.MARKETING: ('data-widget="festival-banner"', 'data-widget="pipeline-funnel"'),
            Role.CUSTOMER: ('data-widget="offers"', 'data-widget="my-tickets"'),
        }
        for role, (first, second) in expected_pairs.items():
            with self.subTest(role=role):
                self.login(role)
                html = self.client.get(reverse("dashboard:home_view")).content.decode()
                self.assertTrue(re.search(r"dash-span-\d+", html))
                self.assertLess(html.index(first), html.index(second))


class PollEndpointTests(DashboardFixtureMixin, TestCase):
    def test_poll_returns_badge_counts_for_staff(self):
        self.login(Role.MANAGER)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("dashboard:poll_badges"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        payload = response.json()
        self.assertEqual(
            set(payload), {"open_tickets", "low_stock", "value", "text"}
        )
        self.assertEqual(payload["open_tickets"], 1)
        self.assertEqual(payload["low_stock"], 2)
        self.assertEqual(payload["value"], 3)
        self.assertEqual(payload["text"], "3")
        # Two aggregate queries + Django's session/user lookups.
        data_queries = [
            query
            for query in queries
            if "inventory_stockitem" in query["sql"].lower()
            or "support_ticket" in query["sql"].lower()
        ]
        self.assertLessEqual(len(data_queries), 2)
        self.assertLessEqual(len(queries), 4)

    def test_poll_forbidden_for_customer(self):
        self.login(Role.CUSTOMER)
        response = self.client.get(reverse("dashboard:poll_badges"))
        self.assertEqual(response.status_code, 403)

    def test_poll_requires_login(self):
        response = self.client.get(reverse("dashboard:poll_badges"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_poll_badge_is_wired_into_staff_dashboard(self):
        self.login(Role.SUPPORT)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(response, 'data-poll="')
        self.assertContains(response, 'data-poll-target="#poll-count"')
        self.assertContains(response, 'id="poll-count"')

    def test_poll_badge_hidden_for_customer(self):
        self.login(Role.CUSTOMER)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertNotContains(response, 'data-poll="')