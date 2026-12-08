"""WP-4.1 — full dashboard JSON set (funnel, leads, tickets, festivals).

The four analytics endpoints join the WP-2.8 four: one/two aggregates each,
3 s locmem cache keyed by role + date/params, and a role boundary narrower than
the central staff map (01 §5 — sales charts for Manager/Marketing, ticket
charts for Manager/Support). Every number is re-derived from the ORM in the
tests so a shape-only pass cannot hide a broken aggregate.
"""

from __future__ import annotations

import time
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.db.models import Avg, Count, F, Sum
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from automation.models import Campaign, FestivalEvent
from core.tests.base import RoleTestCase
from sales.models import SalesOpportunity, SalesStage
from support.api import first_staff_reply_expression
from support.models import Customer, Ticket, TicketMessage

from dashboard import services

ENDPOINTS = {
    "funnel": "dashboard:api_funnel",
    "leads": "dashboard:api_leads",
    "tickets": "dashboard:api_tickets",
    "festivals": "dashboard:api_festivals",
}

#: Tables that carry analytics data; session/user lookups are excluded so the
#: budget measures the view's aggregate block only (03 §2.7).
DATA_TABLES = (
    "sales_salesopportunity",
    "support_ticket",
    "support_ticketmessage",
    "automation_festivalevent",
)

QUERY_BUDGET = {"funnel": 1, "leads": 2, "tickets": 2, "festivals": 1}


class AnalyticsApiFixture(RoleTestCase):
    """Deterministic pipeline, ticket and festival rows for the four charts."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.today = timezone.localdate()
        self.now = timezone.now()

        self.customer = Customer.objects.create(
            name="Karim Traders",
            company="Karim Traders",
            email="karim@analytics.example.com",
            area="Dhaka",
            since=self.today - timedelta(days=500),
        )

        # Current month: 3 arrivals, 2 won + 1 lost, ৳2,00,000 won.
        self.won_old = self.make_opportunity(
            "Eid bulk order",
            "50000.00",
            SalesStage.WON,
            created_at=self.now - timedelta(days=65),
            closed_at=self.today,
        )
        self.make_opportunity(
            "Winter stock",
            "150000.00",
            SalesStage.WON,
            closed_at=self.today,
        )
        self.make_opportunity(
            "Lost lead",
            "10000.00",
            SalesStage.LOST,
            closed_at=self.today,
        )
        self.make_opportunity(
            "Fresh enquiry",
            "90000.00",
            SalesStage.NEW_LEAD,
        )

        # Tickets: 5 total, 3 active, one staff reply 2h after creation.
        self.t_open = self.make_ticket(
            "Where is IMP-2026-001?",
            Ticket.TicketSource.WHATSAPP,
            Ticket.TicketStatus.OPEN,
            created_at=self.now - timedelta(hours=30),
        )
        self.t_new = self.make_ticket(
            "Damaged carton",
            Ticket.TicketSource.EMAIL,
            Ticket.TicketStatus.NEW,
            created_at=self.now - timedelta(hours=2),
        )
        self.make_ticket(
            "Size question",
            Ticket.TicketSource.MESSENGER,
            Ticket.TicketStatus.IN_PROGRESS,
            created_at=self.now - timedelta(minutes=10),
        )
        self.make_ticket(
            "Invoice copy",
            Ticket.TicketSource.PORTAL,
            Ticket.TicketStatus.WAITING_CUSTOMER,
            created_at=self.now - timedelta(hours=5),
        )
        self.make_ticket(
            "Phone call resolved",
            Ticket.TicketSource.PHONE,
            Ticket.TicketStatus.RESOLVED,
            created_at=self.now - timedelta(days=3),
        )
        self.add_message(
            self.t_open, staff=True, when=self.now - timedelta(hours=28)
        )
        self.add_message(
            self.t_new, staff=True, when=self.now - timedelta(hours=1), internal=True
        )

        # Festivals: near (window open), far (window closed), past (excluded).
        self.fest_near = FestivalEvent.objects.create(
            name="Eid-ul-Fitr",
            date=self.today + timedelta(days=10),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
            greeting_tag="Eid Mubarak",
            remind_before_days=21,
        )
        self.fest_far = FestivalEvent.objects.create(
            name="Victory Day",
            date=self.today + timedelta(days=40),
            kind=FestivalEvent.FestivalKind.NATIONAL_DAY,
        )
        FestivalEvent.objects.create(
            name="Past event",
            date=self.today - timedelta(days=5),
        )
        Campaign.objects.create(
            name="Eid offer",
            festival=self.fest_near,
            channel=Campaign.CampaignChannel.EMAIL,
            status=Campaign.CampaignStatus.DRAFT,
        )

    # -- fixture helpers --------------------------------------------------
    def make_opportunity(
        self, title, amount, stage, *, created_at=None, closed_at=None
    ):
        opportunity = SalesOpportunity.objects.create(
            customer=self.customer,
            title=title,
            amount=Decimal(amount),
            stage=stage,
            expected_close_date=self.today,
            closed_at=closed_at,
        )
        if created_at is not None:
            SalesOpportunity.objects.filter(pk=opportunity.pk).update(
                created_at=created_at
            )
        return opportunity

    def make_ticket(self, title, source, status, *, created_at=None):
        ticket = Ticket.objects.create(
            customer=self.customer,
            title=title,
            description="Customer reports an issue.",
            source=source,
            status=status,
        )
        if created_at is not None:
            Ticket.objects.filter(pk=ticket.pk).update(created_at=created_at)
        return ticket

    def add_message(self, ticket, *, staff, when, internal=False):
        message = TicketMessage.objects.create(
            ticket=ticket,
            sender_user=self.support if staff else None,
            body="Internal note." if internal else "Message body.",
            is_internal_note=internal,
        )
        TicketMessage.objects.filter(pk=message.pk).update(created_at=when)
        return message

    # -- request helpers --------------------------------------------------
    def get_json(self, name):
        response = self.client.get(reverse(ENDPOINTS[name]))
        self.assertEqual(response.status_code, 200, msg=response.content[:300])
        self.assertEqual(response["Content-Type"], "application/json")
        return response.json()

    def data_queries(self, captured):
        return [
            query
            for query in captured
            if any(table in query["sql"].lower() for table in DATA_TABLES)
        ]


class FunnelEndpointTests(AnalyticsApiFixture):
    def test_funnel_shape_and_stage_order(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("funnel")

        self.assertEqual(set(payload), {"currency", "stages", "totals"})
        self.assertEqual(payload["currency"], "BDT")
        self.assertEqual(
            [row["stage"] for row in payload["stages"]],
            [value for value, _label in SalesStage.choices],
        )
        self.assertEqual(
            set(payload["stages"][0]),
            {"stage", "label", "count", "value"},
        )

    def test_funnel_numbers_match_direct_orm(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("funnel")
        direct = {
            row["stage"]: row
            for row in SalesOpportunity.objects.values("stage").annotate(
                count=Count("id"), value=Sum("amount")
            )
        }
        for row in payload["stages"]:
            source = direct.get(row["stage"]) or {}
            self.assertEqual(row["count"], source.get("count", 0))
            expected = source.get("value") or Decimal("0.00")
            self.assertEqual(row["value"], f"{expected:.2f}")

        self.assertEqual(payload["totals"]["count"], SalesOpportunity.objects.count())
        self.assertEqual(payload["totals"]["value"], "300000.00")

    def test_funnel_is_one_query(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            self.get_json("funnel")
        self.assertEqual(len(self.data_queries(captured)), 1)


class LeadsEndpointTests(AnalyticsApiFixture):
    def test_leads_shape_and_twelve_month_window(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("leads")

        self.assertEqual(set(payload), {"months", "labels", "rows", "totals"})
        self.assertEqual(payload["months"], 12)
        self.assertEqual(len(payload["rows"]), 12)
        self.assertEqual(len(payload["labels"]), 12)
        self.assertEqual(
            set(payload["rows"][0]),
            {"month", "label", "leads", "won", "lost", "won_value", "close_rate"},
        )
        self.assertEqual(
            set(payload["totals"]),
            {"leads", "won", "lost", "won_value", "close_rate"},
        )

    def test_leads_numbers_match_direct_orm(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("leads")
        current = payload["rows"][-1]
        month_start = self.today.replace(day=1)

        self.assertEqual(
            current["month"], f"{self.today:%Y-%m}"
        )
        self.assertEqual(
            current["leads"],
            SalesOpportunity.objects.filter(
                created_at__date__gte=month_start
            ).count(),
        )
        won = SalesOpportunity.objects.filter(
            stage=SalesStage.WON, closed_at__gte=month_start
        )
        self.assertEqual(current["won"], won.count())
        self.assertEqual(
            current["won_value"],
            f"{won.aggregate(total=Sum('amount'))['total']:.2f}",
        )
        self.assertEqual(
            current["lost"],
            SalesOpportunity.objects.filter(
                stage=SalesStage.LOST, closed_at__gte=month_start
            ).count(),
        )
        self.assertEqual(current["close_rate"], 0.6667)
        self.assertEqual(payload["totals"]["leads"], 4)
        self.assertEqual(payload["totals"]["won"], 2)
        self.assertEqual(payload["totals"]["close_rate"], 0.6667)

    def test_leads_is_two_queries(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            self.get_json("leads")
        self.assertEqual(len(self.data_queries(captured)), 2)


class TicketsEndpointTests(AnalyticsApiFixture):
    def test_tickets_shape_and_counts(self):
        self.login_as(Role.SUPPORT)
        payload = self.get_json("tickets")

        self.assertEqual(
            set(payload),
            {"total", "active", "counts", "statuses", "sources", "sla"},
        )
        self.assertEqual(set(payload["counts"]), {"status", "source"})
        self.assertEqual(
            set(payload["sla"]), {"buckets", "avg_first_response_seconds"}
        )
        self.assertEqual(payload["total"], Ticket.objects.count())
        for value, _label in Ticket.TicketStatus.choices:
            self.assertEqual(
                payload["counts"]["status"][value],
                Ticket.objects.filter(status=value).count(),
            )
        for value, _label in Ticket.TicketSource.choices:
            self.assertEqual(
                payload["counts"]["source"][value],
                Ticket.objects.filter(source=value).count(),
            )
        self.assertEqual(len(payload["statuses"]), len(Ticket.TicketStatus.choices))
        self.assertEqual(len(payload["sources"]), len(Ticket.TicketSource.choices))

    def test_tickets_sla_and_first_response(self):
        self.login_as(Role.SUPPORT)
        payload = self.get_json("tickets")

        self.assertEqual(payload["active"], 3)
        buckets = {row["key"]: row["count"] for row in payload["sla"]["buckets"]}
        self.assertEqual(
            buckets, {"lt1h": 1, "1to4h": 1, "4to24h": 0, "gt24h": 1}
        )
        direct = (
            Ticket.objects.annotate(first_reply=first_staff_reply_expression())
            .aggregate(average=Avg(F("first_reply") - F("created_at")))["average"]
        )
        self.assertAlmostEqual(
            payload["sla"]["avg_first_response_seconds"],
            direct.total_seconds(),
            places=3,
        )
        self.assertAlmostEqual(
            payload["sla"]["avg_first_response_seconds"], 7200, places=3
        )

    def test_tickets_is_two_queries(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            self.get_json("tickets")
        self.assertEqual(len(self.data_queries(captured)), 2)


class FestivalsEndpointTests(AnalyticsApiFixture):
    def test_festivals_shape_and_upcoming_order(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("festivals")

        self.assertEqual(set(payload), {"as_of", "count", "festivals", "next"})
        self.assertEqual(
            set(payload["festivals"][0]),
            {
                "id",
                "name",
                "date",
                "kind",
                "kind_label",
                "greeting_tag",
                "days_until",
                "remind_before_days",
                "window_start",
                "window_end",
                "window_open",
                "campaign_count",
            },
        )
        self.assertEqual(
            [row["name"] for row in payload["festivals"]],
            ["Eid-ul-Fitr", "Victory Day"],
        )
        self.assertEqual(payload["next"]["name"], "Eid-ul-Fitr")
        self.assertEqual(payload["count"], 2)

    def test_festivals_countdown_and_campaign_window(self):
        self.login_as(Role.MARKETING)
        payload = self.get_json("festivals")
        near, far = payload["festivals"]

        self.assertEqual(near["days_until"], 10)
        self.assertTrue(near["window_open"])
        self.assertEqual(
            near["window_start"], (self.today - timedelta(days=11)).isoformat()
        )
        self.assertEqual(near["campaign_count"], 1)
        self.assertEqual(far["days_until"], 40)
        self.assertFalse(far["window_open"])
        self.assertEqual(far["campaign_count"], 0)

    def test_festivals_is_one_query(self):
        self.login_as(Role.MANAGER)
        with CaptureQueriesContext(connection) as captured:
            self.get_json("festivals")
        self.assertEqual(len(self.data_queries(captured)), 1)


class ServiceBudgetTests(AnalyticsApiFixture):
    """Direct service calls prove the SQL budget without auth overhead."""

    def test_service_query_counts(self):
        with self.assertNumQueries(1):
            services.opportunity_funnel()
        with self.assertNumQueries(2):
            services.lead_trend()
        with self.assertNumQueries(2):
            services.ticket_stats()
        with self.assertNumQueries(1):
            services.upcoming_festivals()

    def test_endpoint_query_budgets(self):
        self.login_as(Role.MANAGER)
        for name, budget in QUERY_BUDGET.items():
            cache.clear()
            with self.subTest(endpoint=name):
                with CaptureQueriesContext(connection) as captured:
                    self.get_json(name)
                self.assertLessEqual(len(self.data_queries(captured)), budget)


class CacheTests(AnalyticsApiFixture):
    def test_second_hit_serves_from_cache_with_zero_data_queries(self):
        self.login_as(Role.MANAGER)
        for name in ENDPOINTS:
            cache.clear()
            first = self.get_json(name)
            with self.subTest(endpoint=name):
                with CaptureQueriesContext(connection) as captured:
                    second = self.get_json(name)
                self.assertEqual(first, second)
                self.assertEqual(self.data_queries(captured), [])

    def test_cache_is_keyed_by_role(self):
        self.login_as(Role.MANAGER)
        manager = self.get_json("funnel")
        self.login_as(Role.MARKETING)
        with CaptureQueriesContext(connection) as captured:
            marketing = self.get_json("funnel")
        self.assertEqual(manager, marketing)
        # Different cache key, so marketing re-runs the aggregate.
        self.assertEqual(len(self.data_queries(captured)), 1)


class AccessTests(AnalyticsApiFixture):
    def test_anonymous_users_are_redirected_to_login(self):
        self.client.logout()
        for name in ENDPOINTS:
            with self.subTest(endpoint=name):
                response = self.client.get(reverse(ENDPOINTS[name]))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_marketing_is_blocked_from_tickets(self):
        self.login_as(Role.MARKETING)
        self.assertEqual(
            self.client.get(reverse(ENDPOINTS["tickets"])).status_code, 403
        )
        for name in ("funnel", "leads", "festivals"):
            with self.subTest(endpoint=name):
                self.assertEqual(
                    self.client.get(reverse(ENDPOINTS[name])).status_code, 200
                )

    def test_support_is_blocked_from_sales_analytics(self):
        self.login_as(Role.SUPPORT)
        for name in ("funnel", "leads", "festivals"):
            with self.subTest(endpoint=name):
                self.assertEqual(
                    self.client.get(reverse(ENDPOINTS[name])).status_code, 403
                )
        self.assertEqual(
            self.client.get(reverse(ENDPOINTS["tickets"])).status_code, 200
        )

    def test_hr_finance_and_customer_are_blocked_from_all_four(self):
        for role in (Role.HR_FINANCE, Role.CUSTOMER):
            self.login_as(role)
            for name in ENDPOINTS:
                with self.subTest(role=role.value, endpoint=name):
                    self.assertEqual(
                        self.client.get(reverse(ENDPOINTS[name])).status_code,
                        403,
                    )


class PerformanceTests(AnalyticsApiFixture):
    def test_all_four_endpoints_under_two_seconds(self):
        self.login_as(Role.MANAGER)
        started = time.perf_counter()
        for name in ENDPOINTS:
            self.get_json(name)
        self.assertLess(time.perf_counter() - started, 2.0)