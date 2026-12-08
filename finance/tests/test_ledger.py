"""WP-2.2 — ledger, budgets and cash-flow views.

Covers the acceptance rules: ledger totals are ``sum(inflow) - sum(outflow)``,
the only write path is ``post_ledger()``, budgets show spent vs amount with an
overrun flag, cash flow renders its chart config plus a monthly table, and the
finance role matrix holds (MANAGER/HR_FINANCE only).
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.models import Budget, FinanceType, LedgerEntry
from finance.services import post_ledger


class LedgerViewTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def _entry(self, finance_type, amount, *, day=None, counterparty="", description="Test"):
        return LedgerEntry.objects.create(
            type=finance_type,
            amount=Decimal(amount),
            date=day or self.today,
            description=description,
            counterparty=counterparty,
        )

    # -- role matrix ------------------------------------------------------
    def test_ledger_pages_are_finance_only(self):
        for name in ("finance:ledger_list", "finance:ledger_create"):
            with self.subTest(route=name):
                self.assert_role_matrix(
                    self.url_of(name), allowed=["MANAGER", "HR_FINANCE"]
                )

    # -- totals -----------------------------------------------------------
    def test_ledger_totals_equal_sum_inflow_minus_sum_outflow(self):
        inflows = [Decimal("1000.10"), Decimal("500.25"), Decimal("0.01")]
        outflows = [Decimal("300.40"), Decimal("100.01"), Decimal("49.99")]
        for amount in inflows:
            self._entry(FinanceType.SALES_RECEIPT, amount)
        for amount in outflows:
            self._entry(FinanceType.RENT, amount)

        self.login_as("HR_FINANCE")
        response = self.client.get(self.url_of("finance:ledger_list"))
        totals = response.context["totals"]

        self.assertEqual(totals["inflow"], sum(inflows, Decimal("0.00")))
        self.assertEqual(totals["outflow"], sum(outflows, Decimal("0.00")))
        self.assertEqual(
            totals["net"], totals["inflow"] - totals["outflow"]
        )
        self.assertEqual(
            totals["net"],
            sum(inflows, Decimal("0.00")) - sum(outflows, Decimal("0.00")),
        )

    def test_totals_follow_the_filtered_set(self):
        self._entry(FinanceType.SALES_RECEIPT, "100.00")
        self._entry(FinanceType.RENT, "40.00")
        self._entry(FinanceType.TAX, "10.00")

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:ledger_list"), {"type": FinanceType.RENT}
        )
        totals = response.context["totals"]
        self.assertEqual(totals["inflow"], Decimal("0.00"))
        self.assertEqual(totals["outflow"], Decimal("40.00"))
        self.assertEqual(totals["net"], Decimal("-40.00"))

    # -- filters ----------------------------------------------------------
    def test_type_filter_narrows_the_ledger(self):
        self._entry(FinanceType.SALES_RECEIPT, "10.00", counterparty="Acme")
        self._entry(FinanceType.RENT, "20.00", counterparty="Landlord")
        self._entry(FinanceType.RENT, "30.00", counterparty="Landlord")

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:ledger_list"), {"type": FinanceType.RENT}
        )
        entries = list(response.context["entries"])
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(entry.type == FinanceType.RENT for entry in entries))

    def test_date_range_filter_is_inclusive(self):
        self._entry(FinanceType.RENT, "10.00", day=date(2026, 1, 15))
        self._entry(FinanceType.RENT, "20.00", day=date(2026, 6, 15))
        self._entry(FinanceType.RENT, "30.00", day=date(2025, 12, 31))

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:ledger_list"),
            {"date_from": "2026-01-01", "date_to": "2026-06-30"},
        )
        dates = {entry.date for entry in response.context["entries"]}
        self.assertEqual(dates, {date(2026, 1, 15), date(2026, 6, 15)})

    def test_counterparty_search_is_case_insensitive(self):
        self._entry(FinanceType.SALES_RECEIPT, "10.00", counterparty="Acme Traders")
        self._entry(FinanceType.RENT, "20.00", counterparty="Landlord Ltd")

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:ledger_list"), {"q": "acme"}
        )
        entries = list(response.context["entries"])
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].counterparty, "Acme Traders")

    def test_empty_ledger_shows_empty_state(self):
        self.login_as("MANAGER")
        response = self.client.get(self.url_of("finance:ledger_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "empty-state")
        self.assertContains(response, "No ledger entries yet")

    def test_ledger_list_query_budget_with_fifty_rows(self):
        LedgerEntry.objects.bulk_create(
            [
                LedgerEntry(
                    type=FinanceType.MISC_EXPENSE,
                    amount=Decimal("10.00"),
                    date=self.today - timedelta(days=index % 30),
                    description=f"Entry {index}",
                    counterparty=f"Vendor {index}",
                )
                for index in range(50)
            ]
        )
        self.login_as("HR_FINANCE")

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url_of("finance:ledger_list"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context["entries"]), 20)

        self.assertLessEqual(
            len(queries), 15, msg=f"ledger list used {len(queries)} queries"
        )

    def test_export_csv_matches_filters(self):
        self._entry(FinanceType.RENT, "40.00", counterparty="Landlord")
        self._entry(FinanceType.SALES_RECEIPT, "100.00", counterparty="Acme")

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:ledger_export"), {"type": FinanceType.RENT}
        )
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("Date,Type,Description,Counterparty,Inflow,Outflow", body)
        self.assertIn("Landlord", body)
        self.assertNotIn("Acme", body)


class LedgerCreateTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_new_entry_posts_through_service_and_redirects(self):
        self.login_as("HR_FINANCE")
        with patch(
            "finance.views_ledger.post_ledger", wraps=post_ledger
        ) as service:
            response = self.client.post(
                self.url_of("finance:ledger_create"),
                {
                    "type": FinanceType.SALES_RECEIPT,
                    "amount": "1250.50",
                    "date": self.today.isoformat(),
                    "description": "Counter sale",
                    "counterparty": "Acme Traders",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("finance:ledger_list"))
        service.assert_called_once()
        entry = LedgerEntry.objects.get()
        self.assertEqual(entry.amount, Decimal("1250.50"))
        self.assertEqual(entry.counterparty, "Acme Traders")
        self.assertEqual(entry.user, self.user)

    def test_invalid_entry_is_not_saved(self):
        self.login_as("MANAGER")
        response = self.client.post(
            self.url_of("finance:ledger_create"),
            {
                "type": FinanceType.RENT,
                "amount": "0",
                "date": self.today.isoformat(),
                "description": "Zero rent",
                "counterparty": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LedgerEntry.objects.count(), 0)
        self.assertContains(response, "field--error")


class BudgetViewTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_budget_is_finance_only(self):
        self.assert_role_matrix(
            self.url_of("finance:budget_list"), allowed=["MANAGER", "HR_FINANCE"]
        )

    def test_budget_create_inline_then_redirect(self):
        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:budget_list"),
            {
                "category": "RENT",
                "year": self.today.year,
                "month": self.today.month,
                "amount": "5000.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        budget = Budget.objects.get()
        self.assertEqual(budget.category, "RENT")
        self.assertEqual(budget.amount, Decimal("5000.00"))

    def test_budget_spent_and_overrun_flag(self):
        budget = Budget.objects.create(
            category="RENT",
            year=self.today.year,
            month=self.today.month,
            amount=Decimal("100.00"),
        )
        post_ledger(
            FinanceType.RENT,
            "250.00",
            date=self.today,
            description="Shop rent",
        )

        self.login_as("MANAGER")
        response = self.client.get(self.url_of("finance:budget_list"))
        row = response.context["rows"][0]
        self.assertEqual(row["budget"], budget)
        self.assertEqual(row["spent"], Decimal("250.00"))
        self.assertTrue(row["over_budget"])
        self.assertContains(response, "Over budget")
        self.assertContains(response, "budget-bar--over")

    def test_budget_under_target_shows_on_track(self):
        Budget.objects.create(
            category="LOGISTICS",
            year=self.today.year,
            month=None,
            amount=Decimal("1000.00"),
        )
        post_ledger(
            FinanceType.LOGISTICS,
            "400.00",
            date=self.today,
            description="Courier",
        )

        self.login_as("MANAGER")
        response = self.client.get(self.url_of("finance:budget_list"))
        row = response.context["rows"][0]
        self.assertFalse(row["over_budget"])
        self.assertEqual(row["percent"], Decimal("40.0"))
        self.assertContains(response, "On track")

    def test_budget_edit_updates_the_row(self):
        budget = Budget.objects.create(
            category="RENT",
            year=self.today.year,
            month=None,
            amount=Decimal("1000.00"),
        )
        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:budget_edit", budget.pk),
            {
                "category": "RENT",
                "year": self.today.year,
                "month": "",
                "amount": "1500.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        budget.refresh_from_db()
        self.assertEqual(budget.amount, Decimal("1500.00"))

    def test_budget_delete(self):
        budget = Budget.objects.create(
            category="RENT",
            year=self.today.year,
            month=None,
            amount=Decimal("1000.00"),
        )
        self.login_as("MANAGER")
        response = self.client.post(
            self.url_of("finance:budget_edit", budget.pk), {"action": "delete"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Budget.objects.filter(pk=budget.pk).exists())

    def test_empty_budget_page_shows_empty_state(self):
        self.login_as("MANAGER")
        response = self.client.get(self.url_of("finance:budget_list"))
        self.assertContains(response, "No budgets yet")


class CashflowViewTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_cashflow_page_renders_chart_config_and_monthly_rows(self):
        post_ledger(
            FinanceType.SALES_RECEIPT,
            "1000.00",
            date=self.today,
            description="Sale",
        )
        post_ledger(
            FinanceType.RENT,
            "400.00",
            date=self.today,
            description="Rent",
        )

        self.login_as("HR_FINANCE")
        response = self.client.get(self.url_of("finance:cashflow"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-chart")
        self.assertContains(response, '"type":"bar"')
        self.assertContains(response, '"Inflow"')
        self.assertContains(response, "Monthly detail")
        self.assertEqual(len(response.context["rows"]), 12)

        current_row = response.context["rows"][-1]
        self.assertEqual(current_row["month"], f"{self.today.year:04d}-{self.today.month:02d}")
        self.assertEqual(current_row["inflow"], Decimal("1000.00"))
        self.assertEqual(current_row["outflow"], Decimal("400.00"))
        self.assertEqual(current_row["net"], Decimal("600.00"))
        self.assertEqual(
            response.context["totals"]["net"], Decimal("600.00")
        )

    def test_cashflow_is_finance_only(self):
        self.assert_role_matrix(
            self.url_of("finance:cashflow"), allowed=["MANAGER", "HR_FINANCE"]
        )