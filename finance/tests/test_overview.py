"""Funds overview (H1) — KPI totals, lists and role access."""

from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.models import Payable, PayStatus, Receivable
from supplychain.models import Supplier
from support.models import Customer


class FundsOverviewTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.customer = Customer.objects.create(
            name="Rahim Traders",
            company="Rahim Traders",
            email="rahim@example.com",
            phone="01700000000",
            area="Dhaka",
            since=self.today - timedelta(days=365),
        )
        self.supplier = Supplier.objects.create(
            name="Shenzhen Parts",
            contact_person="Li Wei",
            email="li@example.com",
            country="China",
        )
        self.receivable = Receivable.objects.create(
            customer=self.customer,
            amount=Decimal("1500.00"),
            due_date=self.today - timedelta(days=5),
            status=PayStatus.UNPAID,
        )
        self.payable = Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("500.00"),
            due_date=self.today + timedelta(days=3),
            status=PayStatus.UNPAID,
        )

    def test_overview_is_finance_only(self):
        self.assert_role_matrix(
            reverse("finance:finance_overview"),
            allowed=["MANAGER", "HR_FINANCE"],
        )

    def test_overview_shows_cash_position_and_open_items(self):
        self.login_as("MANAGER")
        response = self.client.get(reverse("finance:finance_overview"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "finance/overview.html")
        self.assertEqual(response.context["ar_total"], Decimal("1500.00"))
        self.assertEqual(response.context["ap_total"], Decimal("500.00"))
        self.assertEqual(response.context["cash_position"], Decimal("1000.00"))
        self.assertEqual(response.context["ar_overdue_count"], 1)
        self.assertContains(response, "Funds overview")
        self.assertContains(response, "Cash position")
        self.assertContains(response, "Rahim Traders")
        self.assertContains(response, "Shenzhen Parts")
        self.assertNotContains(response, "This module arrives in a later build phase.")

    def test_overview_is_empty_state_safe(self):
        Receivable.objects.all().delete()
        Payable.objects.all().delete()
        self.login_as("HR_FINANCE")
        response = self.client.get(reverse("finance:finance_overview"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No ledger entries yet")