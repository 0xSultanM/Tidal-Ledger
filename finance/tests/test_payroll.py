"""WP-2.10 acceptance tests — employees + payroll (H1).

Covers the five work-package checks plus the gating contract:

1. employee CRUD and deactivation;
2. bulk Run payroll for 20 employees is fast and atomic (20 Draft rows);
3. re-runs skip existing ``(employee, month, year)`` rows — form error, not 500;
4. process/mark-paid write exactly one PAYROLL entry through the service layer;
5. this-month paid/pending stat cards;
6. payslip print sheet (no nav) and MANAGER/HR_FINANCE-only access.
"""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.gating import ROLE_ROUTES
from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES
from finance.models import Employee, FinanceType, LedgerEntry, PayrollRun, PayrollStatus


def _employee(index=1, **overrides):
    values = {
        "name": f"Employee {index:02d}",
        "designation": "Accounts Officer",
        "phone": f"+88017000000{index:02d}",
        "email": f"employee{index}@example.com",
        "basic_salary": Decimal("25000.00"),
        "joined_on": date(2024, 1, 15),
    }
    values.update(overrides)
    return Employee.objects.create(**values)


class EmployeeCrudTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("MANAGER")

    def test_employee_create_saves_all_fields(self):
        response = self.client.post(
            reverse("finance:employee_create"),
            {
                "name": "Nusrat Jahan",
                "designation": "Payroll Officer",
                "phone": "+8801811223344",
                "email": "nusrat@example.com",
                "basic_salary": "41500.50",
                "joined_on": "2025-04-01",
                "is_active": "on",
            },
        )
        self.assertRedirects(response, reverse("finance:employee_list"))
        employee = Employee.objects.get(name="Nusrat Jahan")
        self.assertEqual(employee.basic_salary, Decimal("41500.50"))
        self.assertEqual(employee.joined_on, date(2025, 4, 1))
        self.assertTrue(employee.is_active)

    def test_employee_create_rejects_zero_salary(self):
        response = self.client.post(
            reverse("finance:employee_create"),
            {
                "name": "Zero Pay",
                "designation": "Trainee",
                "basic_salary": "0.00",
                "joined_on": "2025-04-01",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Basic salary must be greater than zero.")
        self.assertFalse(Employee.objects.filter(name="Zero Pay").exists())

    def test_employee_edit_updates_record(self):
        employee = _employee()
        response = self.client.post(
            reverse("finance:employee_edit", args=[employee.pk]),
            {
                "name": "Updated Name",
                "designation": "Senior Officer",
                "phone": employee.phone,
                "email": employee.email,
                "basic_salary": "30000.00",
                "joined_on": employee.joined_on.isoformat(),
                "is_active": "on",
            },
        )
        self.assertRedirects(response, reverse("finance:employee_list"))
        employee.refresh_from_db()
        self.assertEqual(employee.name, "Updated Name")
        self.assertEqual(employee.basic_salary, Decimal("30000.00"))

    def test_employee_deactivate_and_reactivate(self):
        employee = _employee()
        url = reverse("finance:employee_edit", args=[employee.pk])

        self.client.post(url, {"action": "deactivate"})
        employee.refresh_from_db()
        self.assertFalse(employee.is_active)

        self.client.post(url, {"action": "activate"})
        employee.refresh_from_db()
        self.assertTrue(employee.is_active)

    def test_employee_list_filters_by_state_and_search(self):
        _employee(1, name="Active Person")
        _employee(2, name="Retired Person", is_active=False)

        response = self.client.get(reverse("finance:employee_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Active Person")
        self.assertContains(response, "Retired Person")

        response = self.client.get(reverse("finance:employee_list"), {"state": "inactive"})
        self.assertContains(response, "Retired Person")
        self.assertNotContains(response, "Active Person")

        response = self.client.get(reverse("finance:employee_list"), {"q": "Active"})
        self.assertContains(response, "Active Person")
        self.assertNotContains(response, "Retired Person")


class PayrollBulkRunTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("HR_FINANCE")
        self.today = timezone.localdate()

    def _run(self, **extra):
        payload = {
            "action": "run_payroll",
            "month": self.today.month,
            "year": self.today.year,
        }
        payload.update(extra)
        return self.client.post(reverse("finance:payroll_list"), payload)

    def test_bulk_run_20_employees_under_two_seconds(self):
        for index in range(1, 21):
            _employee(index)

        started = time.monotonic()
        response = self._run()
        elapsed = time.monotonic() - started

        self.assertRedirects(response, reverse("finance:payroll_list"))
        runs = PayrollRun.objects.filter(
            period_month=self.today.month, period_year=self.today.year
        )
        self.assertEqual(runs.count(), 20)
        self.assertFalse(runs.exclude(status=PayrollStatus.DRAFT).exists())
        self.assertFalse(runs.exclude(gross=Decimal("25000.00")).exists())
        self.assertLess(elapsed, 2.0, f"Run payroll took {elapsed:.2f}s")

    def test_bulk_run_skips_inactive_employees(self):
        _employee(1)
        _employee(2, is_active=False)

        self._run()
        self.assertEqual(
            PayrollRun.objects.filter(
                period_month=self.today.month, period_year=self.today.year
            ).count(),
            1,
        )

    def test_rerun_skips_existing_and_creates_only_missing(self):
        _employee(1)
        _employee(2)
        self._run()
        _employee(3)

        response = self._run()
        self.assertRedirects(response, reverse("finance:payroll_list"))
        self.assertEqual(
            PayrollRun.objects.filter(
                period_month=self.today.month, period_year=self.today.year
            ).count(),
            3,
        )
        self.assertTrue(
            PayrollRun.objects.filter(employee__name="Employee 03").exists()
        )

    def test_rerun_all_existing_shows_form_error_not_500(self):
        _employee(1)
        self._run()

        response = self._run()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PayrollRun.objects.count(), 1)
        self.assertContains(response, "already have a payroll run")
        self.assertNotContains(response, "Server Error")


class PayrollProcessTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("MANAGER")
        self.employee = _employee()
        self.today = timezone.localdate()
        self.run = PayrollRun.objects.create(
            employee=self.employee,
            period_month=self.today.month,
            period_year=self.today.year,
            gross=Decimal("50000.01"),
            deduction=Decimal("2500.02"),
        )

    def test_process_writes_exactly_one_payroll_entry(self):
        url = reverse("finance:payroll_process", args=[self.run.pk])
        response = self.client.post(url, {"action": "process"})
        self.assertRedirects(response, reverse("finance:payroll_list"))

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, PayrollStatus.PROCESSED)
        entries = LedgerEntry.objects.filter(payroll_run=self.run)
        self.assertEqual(entries.count(), 1)
        entry = entries.get()
        self.assertEqual(entry.type, FinanceType.PAYROLL)
        self.assertEqual(entry.amount, self.run.net)

        # Idempotent: a repeated click never posts a second cash movement.
        self.client.post(url, {"action": "process"})
        self.assertEqual(
            LedgerEntry.objects.filter(payroll_run=self.run).count(), 1
        )

    def test_mark_paid_does_not_double_post(self):
        url = reverse("finance:payroll_process", args=[self.run.pk])
        self.client.post(url, {"action": "mark_paid"})

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, PayrollStatus.PAID)
        self.assertEqual(
            LedgerEntry.objects.filter(payroll_run=self.run).count(), 1
        )

    def test_mark_paid_on_processed_run_flips_status_only(self):
        process_url = reverse("finance:payroll_process", args=[self.run.pk])
        mark_url = process_url
        self.client.post(process_url, {"action": "process"})
        self.client.post(mark_url, {"action": "mark_paid"})

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, PayrollStatus.PAID)
        self.assertEqual(
            LedgerEntry.objects.filter(payroll_run=self.run).count(), 1
        )

    def test_process_unknown_run_redirects_with_message(self):
        response = self.client.post(
            reverse("finance:payroll_process", args=[999999]),
            {"action": "process"},
        )
        self.assertRedirects(response, reverse("finance:payroll_list"))


class PayrollStatsAndPayslipTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("HR_FINANCE")
        self.today = timezone.localdate()

    def _run(self, employee, gross, deduction, status):
        return PayrollRun.objects.create(
            employee=employee,
            period_month=self.today.month,
            period_year=self.today.year,
            gross=gross,
            deduction=deduction,
            status=status,
        )

    def test_stats_cards_count_paid_and_pending_for_this_month(self):
        self._run(
            _employee(1),
            Decimal("10000.00"),
            Decimal("1000.00"),
            PayrollStatus.DRAFT,
        )
        self._run(
            _employee(2),
            Decimal("20000.00"),
            Decimal("2000.00"),
            PayrollStatus.PROCESSED,
        )
        self._run(
            _employee(3),
            Decimal("30000.00"),
            Decimal("3000.00"),
            PayrollStatus.PAID,
        )
        # Old month must not leak into this-month cards.
        old = PayrollRun.objects.create(
            employee=_employee(4),
            period_month=1 if self.today.month != 1 else 2,
            period_year=self.today.year,
            gross=Decimal("99999.00"),
            deduction=Decimal("0.00"),
        )
        self.assertIsNotNone(old.pk)

        response = self.client.get(reverse("finance:payroll_list"))
        self.assertEqual(response.status_code, 200)
        stats = response.context["stats"]
        self.assertEqual(stats["total_gross"], Decimal("60000.00"))
        self.assertEqual(stats["total_net"], Decimal("54000.00"))
        self.assertEqual(stats["run_count"], 3)
        self.assertEqual(stats["paid"], 1)
        self.assertEqual(stats["pending"], 2)
        self.assertContains(response, "৳ 60,000.00")
        self.assertContains(response, "৳ 54,000.00")

    def test_status_filter_limits_runs_table(self):
        self._run(
            _employee(1), Decimal("10000.00"), Decimal("0.00"), PayrollStatus.PAID
        )
        self._run(
            _employee(2), Decimal("20000.00"), Decimal("0.00"), PayrollStatus.DRAFT
        )

        response = self.client.get(
            reverse("finance:payroll_list"), {"status": "PAID"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["runs"]), 1)
        self.assertEqual(response.context["runs"][0].status, PayrollStatus.PAID)

    def test_payslip_print_is_standalone_and_has_no_nav(self):
        run = self._run(
            _employee(1, name="Payslip Person"),
            Decimal("42000.00"),
            Decimal("2000.00"),
            PayrollStatus.PROCESSED,
        )
        response = self.client.get(f"/finance/payroll/{run.pk}/payslip/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "finance/payroll/payslip.html")
        self.assertContains(response, "Payslip Person")
        self.assertContains(response, "Payslip")
        self.assertContains(response, "৳ 40,000.00")
        self.assertNotContains(response, "app-topbar")
        self.assertNotContains(response, "<nav")
        self.assertNotContains(response, "app-content")


class PayrollRoleAndCoverageTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.employee = _employee()
        self.run = PayrollRun.objects.create(
            employee=self.employee,
            period_month=timezone.localdate().month,
            period_year=timezone.localdate().year,
            gross=Decimal("25000.00"),
        )

    def _urls(self):
        return [
            reverse("finance:payroll_list"),
            reverse("finance:employee_list"),
            reverse("finance:employee_create"),
            reverse("finance:employee_edit", args=[self.employee.pk]),
            reverse("finance:payroll_process", args=[self.run.pk]),
            f"/finance/payroll/{self.run.pk}/payslip/",
        ]

    def test_manager_and_hr_allowed_support_and_marketing_denied(self):
        for role in ("MANAGER", "HR_FINANCE"):
            self.login_as(role)
            for url in self._urls():
                with self.subTest(role=role, url=url):
                    response = self.client.get(url)
                    self.assertIn(response.status_code, (200, 302))

        for role in ("SUPPORT", "MARKETING", "CUSTOMER"):
            self.login_as(role)
            for url in self._urls():
                with self.subTest(role=role, url=url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 403)

    def test_new_employee_routes_are_mapped_and_owned_by_finance(self):
        for name in ("employee_list", "employee_create", "employee_edit"):
            with self.subTest(name=name):
                self.assertIn(name, ROLE_ROUTES)
                self.assertIn(name, APP_ROUTES["finance"])
                self.assertEqual(ROLE_ROUTES[name], ("MANAGER", "HR_FINANCE"))

    def test_anonymous_visitors_redirect_to_login(self):
        self.client.logout()
        for url in self._urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response.get("Location", ""))