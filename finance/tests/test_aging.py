"""WP-2.6 — payables / receivables aging, payment drawer and reminders.

Covers the acceptance rules: bucket counts sum to the open-item total,
``aging_days()`` boundary values (0/30/31/90/91), overdue rows carry the
shared red flag, full/partial payments flow through the service layer, the
reminder uses Django's mail backend, the donut endpoint stays cheap, and the
finance role matrix (MANAGER/HR_FINANCE only) holds.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from decimal import Decimal

from django.core import mail
from django.db import connection
from django.db.models import Sum
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.api import aging_bucket, aging_payload
from finance.models import (
    FinanceType,
    LedgerEntry,
    PayStatus,
    Payable,
    Receivable,
)
from finance.views_aging import aging_data
from support.models import Customer
from supplychain.models import Supplier


class AgingTestBase(RoleTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.today = timezone.localdate()
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            company="Rahim Traders",
            email="rahim@example.com",
            since=date(2024, 1, 1),
        )
        self.supplier = Supplier.objects.create(
            name="Shenzhen LED Co", email="sales@szled.example"
        )

    # -- factories -------------------------------------------------------
    def payable(self, amount="1000.00", *, days_ago=10, supplier=None, status=None):
        return Payable.objects.create(
            supplier=supplier or self.supplier,
            amount=Decimal(amount),
            due_date=self.today - timedelta(days=days_ago),
            status=status or PayStatus.UNPAID,
        )

    def receivable(
        self, amount="1000.00", *, days_ago=10, customer=None, status=None
    ):
        return Receivable.objects.create(
            customer=customer or self.customer,
            amount=Decimal(amount),
            due_date=self.today - timedelta(days=days_ago),
            status=status or PayStatus.UNPAID,
        )


class AgingBucketTests(AgingTestBase):
    def test_bucket_counts_sum_to_open_item_total(self):
        self.payable("100.00", days_ago=0)
        self.payable("200.00", days_ago=31)
        self.payable("300.00", days_ago=61)
        self.payable("400.00", days_ago=200)
        self.payable("999.00", days_ago=5, status=PayStatus.PAID)

        self.login_as("HR_FINANCE")
        response = self.client.get(self.url_of("finance:payable_list"))

        buckets = response.context["buckets"]
        open_total = response.context["open_total"]
        self.assertEqual(len(buckets), 4)
        self.assertEqual(sum(bucket["count"] for bucket in buckets), 4)
        self.assertEqual(open_total, 4)
        self.assertEqual(
            sum(bucket["amount"] for bucket in buckets), Decimal("1000.00")
        )

    def test_bucket_boundaries_0_30_31_90_91(self):
        for days in (0, 30, 31, 90, 91):
            self.payable("100.00", days_ago=days)

        payload = aging_payload("payable")
        counts = {bucket["key"]: bucket["count"] for bucket in payload["buckets"]}

        self.assertEqual(counts["0-30"], 2)  # 0 and 30
        self.assertEqual(counts["31-60"], 1)  # 31
        self.assertEqual(counts["61-90"], 1)  # 90
        self.assertEqual(counts["90+"], 1)  # 91
        self.assertEqual(payload["total"]["count"], 5)

    def test_aging_days_boundaries_and_not_yet_due(self):
        self.assertEqual(self.payable(days_ago=0).aging_days(self.today), 0)
        self.assertEqual(self.payable(days_ago=30).aging_days(self.today), 30)
        self.assertEqual(self.payable(days_ago=31).aging_days(self.today), 31)
        self.assertEqual(self.payable(days_ago=90).aging_days(self.today), 90)
        self.assertEqual(self.payable(days_ago=91).aging_days(self.today), 91)
        # A bill due in the future is "current", never negative.
        self.assertEqual(self.payable(days_ago=-15).aging_days(self.today), 0)
        self.assertEqual(aging_bucket(0), "0-30")
        self.assertEqual(aging_bucket(90), "61-90")
        self.assertEqual(aging_bucket(91), "90+")

    def test_overdue_rows_carry_red_flag_and_badge(self):
        self.receivable("100.00", days_ago=5)
        self.receivable("200.00", days_ago=-10)

        self.login_as("MANAGER")
        response = self.client.get(self.url_of("finance:receivable_list"))
        body = response.content.decode()

        self.assertEqual(body.count("class=\"aging-row is-overdue\""), 1)
        self.assertContains(response, "Overdue")
        self.assertContains(response, "Days past due")

    def test_search_filters_by_counterparty(self):
        other = Supplier.objects.create(name="Dhaka Packaging")
        self.payable("100.00", supplier=self.supplier)
        self.payable("200.00", supplier=other)

        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:payable_list"), {"q": "shenzhen"}
        )
        rows = response.context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party"], "Shenzhen LED Co")


class PaymentDrawerTests(AgingTestBase):
    def test_payable_mark_paid_updates_status_and_posts_ledger(self):
        payable = self.payable("1500.01", days_ago=12)

        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:payable_mark_paid", payable.pk),
            {"amount": "1500.01"},
        )

        self.assertRedirects(response, self.url_of("finance:payable_list"))
        payable.refresh_from_db()
        self.assertEqual(payable.status, PayStatus.PAID)
        entry = LedgerEntry.objects.get(payable=payable)
        self.assertEqual(entry.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(entry.amount, Decimal("1500.01"))
        self.assertEqual(entry.user, self.user)

    def test_ajax_payment_returns_swapped_row_envelope_and_buckets(self):
        payable = self.payable("800.00", days_ago=45)

        self.login_as("MANAGER")
        response = self.client.post(
            self.url_of("finance:payable_mark_paid", payable.pk),
            {"amount": "800.00"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["paid"])
        self.assertEqual(data["row_id"], payable.pk)
        self.assertEqual(data["row_html"], "")
        self.assertEqual(data["open_total"], 0)
        self.assertEqual(len(data["buckets"]), 4)
        self.assertEqual(sum(bucket["count"] for bucket in data["buckets"]), 0)

    def test_partial_receipt_moves_to_partial_then_paid(self):
        receivable = self.receivable("1000.00")

        self.login_as("HR_FINANCE")
        self.client.post(
            self.url_of("finance:receivable_mark_paid", receivable.pk),
            {"amount": "400.00"},
        )
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.PARTIAL)
        self.assertEqual(
            LedgerEntry.objects.filter(receivable=receivable).aggregate(
                total=Sum("amount")
            )["total"],
            Decimal("400.00"),
        )

        self.client.post(
            self.url_of("finance:receivable_mark_paid", receivable.pk),
            {"amount": "600.00"},
        )
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.PAID)

        entries = LedgerEntry.objects.filter(receivable=receivable)
        self.assertEqual(entries.count(), 2)
        self.assertEqual(
            sum(entry.amount for entry in entries), Decimal("1000.00")
        )

    def test_partial_receipt_row_keeps_outstanding_balance(self):
        receivable = self.receivable("1000.00", days_ago=-5)
        self.login_as("MANAGER")
        self.client.post(
            self.url_of("finance:receivable_mark_paid", receivable.pk),
            {"amount": "250.00"},
        )

        response = self.client.get(self.url_of("finance:receivable_list"))
        row = next(r for r in response.context["rows"] if r["item"] == receivable)
        self.assertEqual(row["outstanding"], Decimal("750.00"))
        self.assertFalse(row["overdue"])

    def test_ajax_partial_receipt_returns_updated_row_and_badge(self):
        receivable = self.receivable("1000.00", days_ago=-3)

        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:receivable_mark_paid", receivable.pk),
            {"amount": "300.00"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["paid"])
        self.assertEqual(data["status"], PayStatus.PARTIAL)
        self.assertEqual(data["outstanding"], "700.00")
        self.assertIn('data-aging-row="%s"' % receivable.pk, data["row_html"])
        self.assertIn("Partially paid", data["row_html"])
        self.assertEqual(sum(b["count"] for b in data["buckets"]), 1)

    def test_overpayment_is_rejected_without_a_ledger_entry(self):
        receivable = self.receivable("500.00")

        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:receivable_mark_paid", receivable.pk),
            {"amount": "900.00"},
        )

        self.assertRedirects(response, self.url_of("finance:receivable_list"))
        receivable.refresh_from_db()
        self.assertEqual(receivable.status, PayStatus.UNPAID)
        self.assertFalse(
            LedgerEntry.objects.filter(receivable=receivable).exists()
        )

    def test_payable_amount_mismatch_is_rejected(self):
        payable = self.payable("500.00")

        self.login_as("MANAGER")
        response = self.client.post(
            self.url_of("finance:payable_mark_paid", payable.pk),
            {"amount": "100.00"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        payable.refresh_from_db()
        self.assertEqual(payable.status, PayStatus.UNPAID)
        self.assertFalse(LedgerEntry.objects.filter(payable=payable).exists())


class ReminderTests(AgingTestBase):
    def test_reminder_sends_email_to_customer(self):
        receivable = self.receivable("1250.50", days_ago=40)

        self.login_as("HR_FINANCE")
        response = self.client.post(
            self.url_of("finance:receivable_remind", receivable.pk)
        )

        self.assertRedirects(response, self.url_of("finance:receivable_list"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["rahim@example.com"])
        self.assertIn("reminder", message.subject.lower())
        self.assertIn("1,250.50", message.body)

    def test_reminder_without_email_is_a_safe_no_op(self):
        customer = Customer.objects.create(
            name="No Mail Buyer", email="", since=date(2024, 6, 1)
        )
        receivable = self.receivable("300.00", customer=customer)

        self.login_as("MANAGER")
        response = self.client.post(
            self.url_of("finance:receivable_remind", receivable.pk),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertIn("no email on file", response.json()["message"])
        self.assertEqual(len(mail.outbox), 0)

    def test_reminder_on_settled_receivable_sends_nothing(self):
        receivable = self.receivable(
            "300.00", status=PayStatus.PAID
        )

        self.login_as("MANAGER")
        self.client.post(self.url_of("finance:receivable_remind", receivable.pk))

        self.assertEqual(len(mail.outbox), 0)


class AgingEndpointTests(AgingTestBase):
    def test_donut_endpoint_shape_and_speed(self):
        self.receivable("100.00", days_ago=5)
        self.receivable("200.00", days_ago=70)
        self.login_as("HR_FINANCE")

        started = time.perf_counter()
        response = self.client.get(
            self.url_of("finance:aging_data"), {"kind": "receivable"}
        )
        elapsed = time.perf_counter() - started

        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 2.0)
        data = response.json()
        self.assertEqual(data["kind"], "receivable")
        self.assertEqual(len(data["buckets"]), 4)
        self.assertEqual(
            [bucket["key"] for bucket in data["buckets"]],
            ["0-30", "31-60", "61-90", "90+"],
        )
        self.assertEqual(sum(b["count"] for b in data["buckets"]), 2)
        self.assertEqual(data["total"]["count"], 2)
        self.assertEqual(data["total"]["amount"], "300.00")
        self.assertEqual(data["config"]["type"], "doughnut")
        self.assertEqual(len(data["config"]["labels"]), 4)

    def test_donut_payload_uses_at_most_two_queries(self):
        for index in range(12):
            self.payable("100.00", days_ago=index * 9)

        request = RequestFactory().get(
            "/finance/aging/data/", {"kind": "payable"}
        )
        request.user = self.hr_finance
        with CaptureQueriesContext(connection) as queries:
            response = aging_data(request)

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(
            len(queries), 2, msg=f"donut payload used {len(queries)} queries"
        )

    def test_unknown_kind_is_rejected(self):
        self.login_as("MANAGER")
        response = self.client.get(
            self.url_of("finance:aging_data"), {"kind": "payroll"}
        )
        self.assertEqual(response.status_code, 400)


class AgingRoleAndBudgetTests(AgingTestBase):
    def test_aging_screens_are_finance_only(self):
        for name in (
            "finance:payable_list",
            "finance:receivable_list",
            "finance:aging_data",
        ):
            with self.subTest(route=name):
                self.assert_role_matrix(
                    self.url_of(name), allowed=["MANAGER", "HR_FINANCE"]
                )

    def test_aging_actions_are_finance_only(self):
        for name in (
            "finance:payable_mark_paid",
            "finance:receivable_mark_paid",
            "finance:receivable_remind",
        ):
            with self.subTest(route=name):
                self.assert_role_matrix(
                    self.url_of(name, 1),
                    allowed=["MANAGER", "HR_FINANCE"],
                    allowed_status=(302,),
                )

    def test_aging_list_query_budget_with_fifty_rows(self):
        Payable.objects.bulk_create(
            [
                Payable(
                    supplier=self.supplier,
                    amount=Decimal("100.00"),
                    due_date=self.today - timedelta(days=index % 100),
                )
                for index in range(50)
            ]
        )
        self.login_as("HR_FINANCE")

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url_of("finance:payable_list"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context["rows"]), 20)

        self.assertLessEqual(
            len(queries), 15, msg=f"aging list used {len(queries)} queries"
        )

    def test_receivable_list_query_budget_with_fifty_rows(self):
        Receivable.objects.bulk_create(
            [
                Receivable(
                    customer=self.customer,
                    amount=Decimal("100.00"),
                    due_date=self.today - timedelta(days=index % 100),
                )
                for index in range(50)
            ]
        )
        self.login_as("MANAGER")

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url_of("finance:receivable_list"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.context["rows"]), 20)

        self.assertLessEqual(
            len(queries), 15, msg=f"receivable list used {len(queries)} queries"
        )

class AgingChartAssetsTests(AgingTestBase):
    """Regression: the aging donut needs the vendored chart runtime (WP-5.4 demo)."""

    def test_aging_pages_load_the_chart_runtime(self):
        self.login_as("MANAGER")
        for name in ("finance:payable_list", "finance:receivable_list"):
            with self.subTest(route=name):
                response = self.client.get(self.url_of(name))
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn("data-chart", html)
                self.assertIn("js/charts.js", html)
