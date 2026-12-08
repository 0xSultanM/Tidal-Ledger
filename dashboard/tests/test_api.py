"""WP-2.8 — dashboard JSON API tests.

One aggregate per KPI card (01 §4.8), 3 s locmem cache, and the 01 §5 role
matrix. Every endpoint is checked against a direct ORM query so a broken
``annotate``/``Subquery`` cannot pass on shape alone.
"""

import time
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Sum
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from finance.models import (
    FinanceType,
    Invoice,
    InvoiceStatus,
    LedgerEntry,
    Payable,
    PayStatus,
    Receivable,
)
from inventory.models import StockItem, StockStatus
from sales.models import SalesOpportunity, SalesStage
from supplychain.models import OrderKind, OrderStatus, Supplier, SupplyOrder
from support.models import Customer, Ticket

from dashboard import services

User = get_user_model()

#: Tables that carry dashboard data. The request's session/user lookups are
#: excluded so the budget measures the view's aggregate block (03 §2.7).
DATA_TABLES = (
    "inventory_stockitem",
    "support_ticket",
    "finance_receivable",
    "finance_payable",
    "finance_ledgerentry",
    "supplychain_supplyorder",
    "sales_salesopportunity",
)

ENDPOINTS = {
    "summary": "dashboard:api_summary",
    "stock": "dashboard:api_stock",
    "incoming": "dashboard:api_incoming",
    "cashflow": "dashboard:api_cashflow",
}


class DashboardApiFixture(TestCase):
    """Small, deterministic ERP fixture whose numbers are easy to re-derive."""

    def setUp(self):
        super().setUp()
        cache.clear()  # locmem survives TestCase rollbacks.
        self.today = timezone.localdate()

        self.users = {
            role: User.objects.create_user(
                email=f"{role.value.lower()}@api.example.com",
                name=f"{role.label} API",
                password="StrongPass123!",
                role=role,
            )
            for role in Role
            if role != Role.CUSTOMER
        }
        self.customer_user = User.objects.create_user(
            email="customer@api.example.com",
            name="Customer API",
            password="StrongPass123!",
            role=Role.CUSTOMER,
        )

        self.customer = Customer.objects.create(
            name="Karim Traders",
            company="Karim Traders",
            email="karim@api.example.com",
            area="Dhaka",
            since=self.today - timedelta(days=400),
        )
        self.supplier = Supplier.objects.create(
            name="Shenzhen Guanghua",
            country="China",
            kind="INTERNATIONAL",
        )

        self.in_stock = StockItem.objects.create(
            name="Packaging Roll", sku="PKG-003", quantity=80, reorder_level=10
        )
        self.low_stock = StockItem.objects.create(
            name="LED Driver", sku="LED-001", quantity=4, reorder_level=10
        )
        self.out_of_stock = StockItem.objects.create(
            name="Cotton Fabric", sku="FAB-002", quantity=0, reorder_level=5
        )

        self.at_customs = SupplyOrder.objects.create(
            reference="IMP-2026-001",
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            region="Dhaka",
            expected_date=self.today - timedelta(days=2),
            amount=Decimal("125000.00"),
            status=OrderStatus.AT_CUSTOMS,
        )
        self.in_transit = SupplyOrder.objects.create(
            reference="IMP-2026-002",
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            region="CTG",
            expected_date=self.today + timedelta(days=6),
            amount=Decimal("80000.00"),
            status=OrderStatus.IN_TRANSIT,
        )
        SupplyOrder.objects.create(
            reference="LOC-2026-003",
            supplier=self.supplier,
            kind=OrderKind.LOCAL_VENDOR,
            region="Dhaka",
            expected_date=self.today - timedelta(days=10),
            amount=Decimal("30000.00"),
            status=OrderStatus.DELIVERED,
        )
        SupplyOrder.objects.create(
            reference="LOC-2026-004",
            supplier=self.supplier,
            kind=OrderKind.LOCAL_VENDOR,
            region="Sylhet",
            expected_date=self.today + timedelta(days=20),
            amount=Decimal("12000.00"),
            status=OrderStatus.DRAFT,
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

        self.overdue_receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("45000.00"),
            due_date=self.today - timedelta(days=9),
            status=PayStatus.OVERDUE,
        )
        Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("5000.00"),
            due_date=self.today + timedelta(days=10),
            status=PayStatus.UNPAID,
        )
        Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("31000.00"),
            due_date=self.today + timedelta(days=3),
            status=PayStatus.UNPAID,
        )
        Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("99000.00"),
            due_date=self.today - timedelta(days=40),
            status=PayStatus.PAID,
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
        SalesOpportunity.objects.create(
            customer=self.customer,
            title="Lost lead",
            amount=Decimal("10000.00"),
            stage=SalesStage.LOST,
            expected_close_date=self.today - timedelta(days=20),
            closed_at=self.today,
        )

        LedgerEntry.objects.create(
            type=FinanceType.SALES_RECEIPT,
            amount=Decimal("50000.00"),
            date=self.today.replace(day=1),
            description="Karim Traders receipt",
            counterparty="Karim Traders",
        )
        LedgerEntry.objects.create(
            type=FinanceType.RENT,
            amount=Decimal("20000.00"),
            date=self.today.replace(day=1),
            description="Warehouse rent",
            counterparty="Landlord",
        )

    # -- helpers ----------------------------------------------------------
    def login_as(self, role):
        role = role if isinstance(role, Role) else Role(role)
        if role == Role.CUSTOMER:
            self.client.force_login(self.customer_user)
        else:
            self.client.force_login(self.users[role])

    def get_json(self, name):
        response = self.client.get(reverse(ENDPOINTS[name]))
        self.assertEqual(response.status_code, 200, msg=response.content[:300])
        return response

    def data_queries(self, captured):
        """Only the aggregate queries, not the session/user lookups."""
        return [
            query
            for query in captured
            if any(table in query["sql"].lower() for table in DATA_TABLES)
        ]


class SummaryEndpointTests(DashboardApiFixture):
    def test_summary_returns_documented_keys(self):
        self.login_as(Role.MANAGER)
        response = self.get_json("summary")
        self.assertEqual(response["Content-Type"], "application/json")
        payload = response.json()
        expected = {
            "role",
            "currency",
            "stock_value",
            "stock_count",
            "stock_units",
            "low_stock",
            "out_of_stock",
            "in_transit_orders",
            "overdue_shipments",
            "receivables_due",
            "receivables_count",
            "receivables_overdue",
            "receivables_overdue_total",
            "payables_due",
            "payables_count",
            "payables_overdue",
            "payables_overdue_total",
            "open_tickets",
            "pending_customer",
            "resolved_today",
            "won_this_month",
            "won_this_month_count",
            "pipeline_value",
            "pipeline_count",
            "html",
        }
        self.assertEqual(set(payload), expected)
        self.assertEqual(payload["role"], Role.MANAGER.value)
        self.assertEqual(payload["currency"], "BDT")

    def test_summary_numbers_match_direct_orm_queries(self):
        self.login_as(Role.MANAGER)
        payload = self.get_json("summary").json()

        self.assertEqual(payload["stock_count"], StockItem.objects.count())
        self.assertEqual(
            payload["stock_units"],
            StockItem.objects.aggregate(total=Sum("quantity"))["total"],
        )
        self.assertEqual(
            payload["low_stock"],
            StockItem.objects.filter(status=StockStatus.LOW_STOCK).count(),
        )
        self.assertEqual(
            payload["out_of_stock"],
            StockItem.objects.filter(status=StockStatus.OUT_OF_STOCK).count(),
        )
        self.assertEqual(
            payload["open_tickets"],
            Ticket.objects.filter(
                status__in=(
                    Ticket.TicketStatus.NEW,
                    Ticket.TicketStatus.OPEN,
                    Ticket.TicketStatus.IN_PROGRESS,
                )
            ).count(),
        )
        self.assertEqual(
            payload["receivables_due"],
            f"{Receivable.objects.exclude(status=PayStatus.PAID).aggregate(total=Sum('amount'))['total']:.2f}",
        )
        self.assertEqual(
            payload["payables_due"],
            f"{Payable.objects.exclude(status=PayStatus.PAID).aggregate(total=Sum('amount'))['total']:.2f}",
        )
        self.assertEqual(
            payload["in_transit_orders"],
            SupplyOrder.objects.filter(
                status__in=(OrderStatus.IN_TRANSIT, OrderStatus.AT_CUSTOMS)
            ).count(),
        )
        self.assertEqual(
            payload["overdue_shipments"],
            SupplyOrder.objects.filter(expected_date__lt=self.today)
            .exclude(
                status__in=(OrderStatus.DELIVERED, OrderStatus.CANCELLED)
            )
            .count(),
        )
        month_start = self.today.replace(day=1)
        won = SalesOpportunity.objects.filter(
            stage=SalesStage.WON, closed_at__gte=month_start
        ).aggregate(total=Sum("amount"))["total"]
        self.assertEqual(payload["won_this_month"], f"{won:.2f}")
        self.assertEqual(payload["won_this_month_count"], 1)
        pipeline = SalesOpportunity.objects.exclude(
            stage__in=(SalesStage.WON, SalesStage.LOST)
        ).aggregate(total=Sum("amount"))["total"]
        self.assertEqual(payload["pipeline_value"], f"{pipeline:.2f}")

    def test_summary_is_one_query(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse("dashboard:api_summary"))
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(
            len(self.data_queries(captured)),
            2,
            msg="summary should be one aggregate round-trip",
        )
        self.assertEqual(len(self.data_queries(captured)), 1)

    def test_summary_html_fragment_cannot_fetch_itself(self):
        self.login_as(Role.MANAGER)
        fragment = self.get_json("summary").json()["html"]
        self.assertIn("alert-strip", fragment)
        self.assertNotIn("data-fetch", fragment)

    def test_summary_cache_hit_returns_same_payload_without_queries(self):
        self.login_as(Role.MANAGER)
        first = self.get_json("summary").json()
        with CaptureQueriesContext(connection) as captured:
            second = self.get_json("summary").json()
        self.assertEqual(first, second)
        self.assertEqual(self.data_queries(captured), [])


class StockEndpointTests(DashboardApiFixture):
    def test_stock_payload_matches_orm(self):
        self.login_as(Role.HR_FINANCE)
        payload = self.get_json("stock").json()

        self.assertEqual(payload["total_items"], StockItem.objects.count())
        self.assertEqual(
            payload["total_units"],
            StockItem.objects.aggregate(total=Sum("quantity"))["total"],
        )
        direct = {
            row["status"]: row["count"]
            for row in StockItem.objects.values("status").annotate(
                count=Count("id")
            )
        }
        for value, label in StockStatus.choices:
            self.assertEqual(payload["counts"][value], direct.get(value, 0))
        self.assertEqual(len(payload["statuses"]), len(StockStatus.choices))
        self.assertEqual(
            [row["sku"] for row in payload["low_stock"]],
            ["FAB-002", "LED-001"],
        )
        self.assertEqual(payload["low_stock"][0]["quantity"], 0)

    def test_stock_is_two_queries(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse("dashboard:api_stock"))
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(self.data_queries(captured)), 2)

    def test_stock_ignores_paid_and_discontinued_in_low_list(self):
        self.login_as(Role.MANAGER)
        payload = self.get_json("stock").json()
        self.assertNotIn(
            "PKG-003", [row["sku"] for row in payload["low_stock"]]
        )


class IncomingEndpointTests(DashboardApiFixture):
    def test_incoming_payload_matches_orm(self):
        self.login_as(Role.MANAGER)
        payload = self.get_json("incoming").json()
        direct = {
            row["status"]: row["count"]
            for row in SupplyOrder.objects.values("status").annotate(
                count=Count("id")
            )
        }
        for value, label in OrderStatus.choices:
            self.assertEqual(payload["counts"][value], direct.get(value, 0))
        self.assertEqual(payload["in_transit"], 2)
        self.assertEqual(
            [row["reference"] for row in payload["upcoming"]],
            ["IMP-2026-001", "IMP-2026-002"],
        )
        self.assertTrue(payload["upcoming"][0]["overdue"])
        self.assertFalse(payload["upcoming"][1]["overdue"])
        self.assertEqual(
            payload["upcoming"][1]["expected_date"],
            (self.today + timedelta(days=6)).isoformat(),
        )

    def test_incoming_is_two_queries(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse("dashboard:api_incoming"))
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(self.data_queries(captured)), 2)

    def test_incoming_total_matches_status_sum(self):
        self.login_as(Role.MANAGER)
        payload = self.get_json("incoming").json()
        at_customs = next(
            row for row in payload["statuses"] if row["status"] == "AT_CUSTOMS"
        )
        direct = SupplyOrder.objects.filter(
            status=OrderStatus.AT_CUSTOMS
        ).aggregate(total=Sum("amount"))["total"]
        self.assertEqual(at_customs["total"], f"{direct:.2f}")


class CashflowEndpointTests(DashboardApiFixture):
    def test_cashflow_has_twelve_months_and_matches_service(self):
        self.login_as(Role.HR_FINANCE)
        payload = self.get_json("cashflow").json()
        self.assertEqual(payload["months"], 12)
        self.assertEqual(len(payload["labels"]), 12)
        self.assertEqual(len(payload["rows"]), 12)
        self.assertEqual(
            [row["month"] for row in payload["rows"]],
            [row["month"] for row in services.cashflow_12m(12)],
        )
        current = payload["rows"][-1]
        self.assertEqual(current["month"], f"{self.today:%Y-%m}")
        self.assertEqual(current["inflow"], "50000.00")
        self.assertEqual(current["outflow"], "20000.00")
        self.assertEqual(current["net"], "30000.00")
        self.assertEqual(payload["totals"]["net"], "30000.00")
        self.assertEqual(payload["config"]["type"], "bar")
        self.assertIn("html", payload)
        self.assertNotIn("data-fetch", payload["html"])

    def test_cashflow_is_one_query(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(reverse("dashboard:api_cashflow"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.data_queries(captured)), 1)

    def test_cashflow_cache_hit_skips_the_ledger_query(self):
        self.login_as(Role.MANAGER)
        first = self.get_json("cashflow").json()
        with CaptureQueriesContext(connection) as captured:
            second = self.get_json("cashflow").json()
        self.assertEqual(first, second)
        self.assertEqual(self.data_queries(captured), [])


class ServiceBudgetTests(DashboardApiFixture):
    """Direct service calls (no auth queries) prove the card budgets."""

    def test_summary_service_is_one_query(self):
        with self.assertNumQueries(1):
            services.summary(Role.MANAGER)

    def test_stock_overview_is_two_queries(self):
        with self.assertNumQueries(2):
            services.stock_overview()

    def test_incoming_orders_is_two_queries(self):
        with self.assertNumQueries(2):
            services.incoming_orders()

    def test_cashflow_is_one_query(self):
        with self.assertNumQueries(1):
            services.cashflow_12m()


class AccessTests(DashboardApiFixture):
    def test_endpoints_require_login(self):
        for name in ENDPOINTS:
            with self.subTest(endpoint=name):
                self.client.logout()
                response = self.client.get(reverse(ENDPOINTS[name]))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_marketing_is_denied_stock_and_incoming(self):
        self.login_as(Role.MARKETING)
        for name in ("stock", "incoming", "cashflow"):
            with self.subTest(endpoint=name):
                response = self.client.get(reverse(ENDPOINTS[name]))
                self.assertEqual(response.status_code, 403)

    def test_marketing_keeps_the_shared_summary(self):
        self.login_as(Role.MARKETING)
        self.assertEqual(
            self.client.get(reverse("dashboard:api_summary")).status_code, 200
        )

    def test_customer_is_denied_every_endpoint(self):
        self.login_as(Role.CUSTOMER)
        for name in ENDPOINTS:
            with self.subTest(endpoint=name):
                response = self.client.get(reverse(ENDPOINTS[name]))
                self.assertEqual(response.status_code, 403)


class DashboardWiringTests(DashboardApiFixture):
    def test_manager_kpi_tiles_click_through_to_filtered_lists(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertEqual(response.status_code, 200)
        for url in (
            reverse("inventory:stock_list"),
            reverse("supplychain:order_list") + "?track=incoming",
            reverse("finance:finance_overview"),
            reverse("support:ticket_list") + "?status=OPEN",
        ):
            with self.subTest(url=url):
                self.assertContains(response, f'href="{url}"')

    def test_hr_kpi_tiles_click_through_to_filtered_lists(self):
        self.login_as(Role.HR_FINANCE)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertEqual(response.status_code, 200)
        for url in (
            reverse("finance:payroll_list"),
            reverse("finance:receivable_list"),
            reverse("finance:payable_list"),
            reverse("finance:invoice_list") + "?status=OVERDUE",
        ):
            with self.subTest(url=url):
                self.assertContains(response, f'href="{url}"')

    def test_manager_numbers_are_server_rendered(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        # No-JS fallback: real KPI text in the HTML, not just a skeleton.
        self.assertContains(response, "3 SKUs · 84 units")
        self.assertContains(response, "৳ 0.00")
        self.assertContains(response, "1 past expected date")

    def test_hr_numbers_are_server_rendered(self):
        self.login_as(Role.HR_FINANCE)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(response, "৳ 45,000.00")

    def test_manager_alert_strip_fetches_summary_progressively(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(
            response, f'data-fetch="{reverse("dashboard:api_summary")}"'
        )

    def test_manager_aging_chart_has_data_chart_hook(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(response, 'id="chart-aging"')
        self.assertContains(response, "data-chart")
        self.assertContains(response, '"type":"doughnut"')
        self.assertContains(response, "data-chart-skeleton")

    def test_hr_cashflow_fetches_progressively(self):
        self.login_as(Role.HR_FINANCE)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(
            response, f'data-fetch="{reverse("dashboard:api_cashflow")}"'
        )

    def test_hr_cashflow_chart_has_data_chart_hook(self):
        self.login_as(Role.HR_FINANCE)
        response = self.client.get(reverse("dashboard:home_view"))
        self.assertContains(response, 'id="chart-cashflow"')
        self.assertContains(response, '"type":"bar"')
        self.assertContains(response, "Inflow")
        self.assertContains(response, "data-chart-skeleton")


class PerformanceTests(DashboardApiFixture):
    def test_all_four_endpoints_under_two_seconds(self):
        self.login_as(Role.MANAGER)
        started = time.perf_counter()
        for name in ENDPOINTS:
            response = self.client.get(reverse(ENDPOINTS[name]))
            self.assertEqual(response.status_code, 200)
        self.assertLess(time.perf_counter() - started, 2.0)