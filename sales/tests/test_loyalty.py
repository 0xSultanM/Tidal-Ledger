"""WP-3.6 — loyalty rule + ranked segment (FR 4.1, K2).

The rule under test is exactly one function,
``support.services_loyalty.is_loyal``.  Cases cover both threshold branches,
boundaries, ignored stages/customers, settings overrides, the annotated fast
path used by the ranked list, ranking/filters, the CSV round-trip and roles.
"""

from __future__ import annotations

import io
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.test import override_settings
from django.urls import reverse

from core.csvio import get_spec, read_csv, validate_rows
from core.tests.base import RoleTestCase
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer
from support.services_loyalty import is_loyal
from support.views_customers import CUSTOMER_CSV_HEADER


class LoyaltyTestCase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.customer = Customer.objects.create(
            name="Nusrat Jahan",
            company="Nusrat Fashion House",
            email="nusrat@example.com",
            phone="+8801812345602",
            area="Dhaka",
            since=date(2020, 7, 5),
        )
        self.other = Customer.objects.create(
            name="Abdul Karim",
            company="Chattogram Steel Mart",
            email="karim@example.com",
            phone="+8801812345613",
            area="Chattogram",
            since=date(2018, 11, 20),
        )

    def make_deal(
        self,
        amount="10000.00",
        *,
        customer=None,
        stage=SalesStage.WON,
        title="Deal",
    ):
        return SalesOpportunity.objects.create(
            customer=customer or self.customer,
            title=title,
            amount=Decimal(amount),
            stage=stage,
            expected_close_date=self.customer.since + timedelta(days=30),
        )

    # -- threshold branches ----------------------------------------------
    def test_two_won_deals_below_value_is_not_loyal(self):
        self.make_deal("10000.00", title="One")
        self.make_deal("10000.00", title="Two")
        self.assertFalse(is_loyal(self.customer))

    def test_three_won_deals_is_loyal_even_below_value(self):
        for index in range(3):
            self.make_deal("1000.00", title=f"Small {index}")
        self.assertTrue(is_loyal(self.customer))

    def test_value_boundary_is_inclusive(self):
        self.make_deal("50000.00")
        self.assertTrue(is_loyal(self.customer))

    def test_value_just_below_boundary_is_not_loyal(self):
        self.make_deal("49999.99")
        self.assertFalse(is_loyal(self.customer))

    def test_lost_and_open_deals_do_not_count(self):
        self.make_deal("200000.00", stage=SalesStage.LOST, title="Lost")
        self.make_deal("200000.00", stage=SalesStage.NEGOTIATION, title="Open")
        self.assertFalse(is_loyal(self.customer))

    def test_other_customers_won_deals_are_ignored(self):
        for index in range(3):
            self.make_deal("90000.00", customer=self.other, title=f"Other {index}")
        self.assertFalse(is_loyal(self.customer))
        self.assertTrue(is_loyal(self.other))

    # -- settings / explicit arguments -----------------------------------
    @override_settings(LOYALTY_MIN_WON_DEALS=2)
    def test_deal_threshold_reads_from_settings(self):
        self.make_deal("100.00", title="One")
        self.make_deal("100.00", title="Two")
        self.assertTrue(is_loyal(self.customer))

    @override_settings(LOYALTY_MIN_VALUE=Decimal("1500.00"))
    def test_value_threshold_reads_from_settings(self):
        self.make_deal("1500.00")
        self.assertTrue(is_loyal(self.customer))

    @override_settings(LOYALTY_MIN_WON_DEALS=99, LOYALTY_MIN_VALUE=Decimal("999999"))
    def test_explicit_arguments_override_settings(self):
        self.make_deal("50000.00")
        self.assertTrue(is_loyal(self.customer, min_won_deals=1, min_value=Decimal("0")))

    def test_annotated_counts_avoid_extra_queries(self):
        self.make_deal("50000.00")
        annotated = (
            Customer.objects.filter(pk=self.customer.pk)
            .annotate(
                won_deal_count=Count(
                    "opportunities", filter=Q(opportunities__stage="WON")
                ),
                won_deal_value=Coalesce(
                    Sum(
                        "opportunities__amount",
                        filter=Q(opportunities__stage="WON"),
                    ),
                    Value(Decimal("0.00")),
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
            )
            .get()
        )
        with self.assertNumQueries(0):
            self.assertTrue(is_loyal(annotated))

    # -- ranked segment ---------------------------------------------------
    def test_loyal_list_ranks_by_won_value_descending(self):
        # customer: three small deals (count branch); other: one large deal.
        for index in range(3):
            self.make_deal("1000.00", title=f"Count {index}")
        self.make_deal("250000.00", customer=self.other, title="Big")
        self.login_as("MARKETING")
        response = self.client.get(reverse("sales:loyal_customers"))
        self.assertEqual(response.status_code, 200)
        names = [row["name"] for row in response.context["rows"]]
        self.assertEqual(
            names,
            ["Chattogram Steel Mart", "Nusrat Fashion House"],
        )
        self.assertEqual(response.context["rows"][0]["value"], Decimal("250000.00"))

    def test_loyal_list_excludes_non_loyal_customers(self):
        self.make_deal("1000.00", title="Only one")
        self.login_as("MARKETING")
        response = self.client.get(reverse("sales:loyal_customers"))
        self.assertEqual(response.context["row_count"], 0)
        self.assertContains(response, "No loyal customers yet")

    def test_loyal_list_area_filter(self):
        self.make_deal("60000.00", title="Dhaka big")
        self.make_deal("70000.00", customer=self.other, title="Ctg big")
        self.login_as("MARKETING")
        response = self.client.get(
            reverse("sales:loyal_customers"), {"area": "Chattogram"}
        )
        self.assertEqual(response.context["row_count"], 1)
        self.assertEqual(
            response.context["rows"][0]["customer"].pk, self.other.pk
        )
        self.assertContains(response, "Chattogram Steel Mart")
        self.assertNotContains(response, "Nusrat Fashion House")

    def test_loyal_list_tenure_column(self):
        self.make_deal("60000.00")
        self.login_as("MARKETING")
        response = self.client.get(reverse("sales:loyal_customers"))
        self.assertGreaterEqual(response.context["rows"][0]["tenure"], 6)

    def test_loyal_export_round_trips_through_csv_engine(self):
        self.make_deal("60000.00")
        bengali = Customer.objects.create(
            name="রহমান ট্রেডার্স",
            company="Rahman Traders",
            email="bangla@example.com",
            phone="+8801812345699",
            area="Dhaka",
            since=date(2019, 3, 12),
        )
        self.make_deal("70000.00", customer=bengali, title="Bangla big")

        self.login_as("MARKETING")
        response = self.client.get(reverse("sales:loyal_export"))
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        headers, rows, _encoding = read_csv(io.BytesIO(content))
        self.assertEqual(headers, list(CUSTOMER_CSV_HEADER))

        spec = get_spec("customers")
        if getattr(spec, "available", False):  # pragma: no cover - W13+
            results = validate_rows(spec, rows)
            self.assertFalse([result for result in results if not result.is_valid])
        else:
            self.assertEqual(len(rows), 2)
            self.assertIn("রহমান ট্রেডার্স", {row["name"] for row in rows})

    # -- roles ------------------------------------------------------------
    def test_loyal_list_and_export_roles(self):
        url = reverse("sales:loyal_customers")
        for role in ("MANAGER", "MARKETING"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(url).status_code, 200)
        for role in ("HR_FINANCE", "SUPPORT", "CUSTOMER"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(url).status_code, 403)
        self.login_as("MARKETING")
        self.assertEqual(
            self.client.get(reverse("sales:loyal_export")).status_code, 200
        )