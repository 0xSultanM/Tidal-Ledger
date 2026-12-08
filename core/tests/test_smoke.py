"""WP-0.1 smoke tests: settings, user model, role enum, and the stub route map.

Every page prefix from 01 §6 must answer 200 (public) or 302 (login required)
in Wave 1. Feature waves replace the placeholder views behind these URLs.
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role
from core.tests.base import RoleTestCase

User = get_user_model()


class SettingsContractTests(TestCase):
    def test_auth_user_model_is_accounts_user(self):
        from django.conf import settings

        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.User")

    def test_role_enum_has_exactly_five_values(self):
        self.assertEqual(
            [value for value, _label in Role.choices],
            ["MANAGER", "HR_FINANCE", "SUPPORT", "MARKETING", "CUSTOMER"],
        )
        self.assertEqual(User.Role, Role)

    def test_timezone_and_login_url(self):
        from django.conf import settings

        self.assertEqual(settings.TIME_ZONE, "Asia/Dhaka")
        self.assertEqual(settings.LOGIN_URL, "/login/")


class UserModelTests(TestCase):
    def test_create_user_normalises_email_and_hashes_password(self):
        user = User.objects.create_user(
            email="Owner@Example.COM", name="Owner One", password="StrongPass123!"
        )
        self.assertEqual(user.email, "Owner@example.com")
        self.assertTrue(user.check_password("StrongPass123!"))
        self.assertEqual(user.USERNAME_FIELD, "email")
        self.assertEqual(user.get_username(), "Owner@example.com")

    def test_email_is_unique_and_role_defaults_to_support(self):
        User.objects.create_user(email="a@example.com", name="A", password="x")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(email="a@example.com", name="B", password="y")
        user = User.objects.get(email="a@example.com")
        self.assertEqual(user.role, Role.SUPPORT)
        self.assertFalse(user.is_staff)


class PublicPageTests(TestCase):
    def test_login_page_renders_with_base_blocks(self):
        response = self.client.get("/login/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertContains(response, 'name="email"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_signup_page_is_public(self):
        self.assertEqual(self.client.get("/signup/").status_code, 200)

    def test_webhooks_are_public_json_and_reject_get(self):
        for url in (
            "/support/webhook/whatsapp/",
            "/support/webhook/messenger/",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                # POST-only since WP-3.3: no token/body can arrive over GET.
                self.assertEqual(response.status_code, 405)
                self.assertEqual(response["Content-Type"], "application/json")

    def test_login_with_email_redirects_to_dashboard(self):
        User.objects.create_user(
            email="owner@example.com", name="Owner", password="StrongPass123!"
        )
        response = self.client.post(
            "/login/",
            {"email": "owner@example.com", "password": "StrongPass123!"},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_logout_clears_session_and_redirects(self):
        User.objects.create_user(
            email="owner@example.com", name="Owner", password="StrongPass123!"
        )
        self.client.login(username="owner@example.com", password="StrongPass123!")
        response = self.client.get("/logout/")
        self.assertRedirects(
            response, "/login/", fetch_redirect_response=False
        )
        self.assertEqual(self.client.get("/").status_code, 302)


class StaffJsonTests(TestCase):
    def setUp(self):
        User.objects.create_user(
            email="owner@example.com",
            name="Owner",
            password="StrongPass123!",
            role=Role.MANAGER,
        )
        self.client.login(username="owner@example.com", password="StrongPass123!")

    def test_api_stubs_return_empty_json(self):
        for url in (
            "/_poll/",
            "/api/dashboard/summary.json",
            "/api/dashboard/stock.json",
            "/api/dashboard/cashflow.json",
            "/api/dashboard/funnel.json",
            "/api/dashboard/leads.json",
            "/api/dashboard/tickets.json",
            "/api/dashboard/festivals.json",
            "/automation/segment/preview.json",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "application/json")


class RouteSweepTests(TestCase):
    """Concrete GET sweep of the W1 route map (01 §6)."""

    STAFF_PAGES = [
        "/",
        "/logout/",
        "/account/profile/",
        "/_poll/",
        "/inventory/",
        "/inventory/new/",
        "/inventory/1/",
        "/inventory/1/adjust/",
        "/inventory/import/",
        "/inventory/export.csv",
        "/inventory/report/",
        "/supply/orders/",
        "/supply/orders/new/",
        "/supply/orders/1/",
        "/supply/orders/1/status/",
        "/supply/orders/1/receive/",
        "/supply/monitor/",
        "/supply/suppliers/",
        "/supply/suppliers/export.csv",
        "/supply/suppliers/1/edit/",
        "/finance/",
        "/finance/ledger/",
        "/finance/ledger/new/",
        "/finance/ledger/export.csv",
        "/finance/payables/",
        "/finance/payables/1/mark-paid/",
        "/finance/receivables/",
        "/finance/receivables/1/mark-paid/",
        "/finance/payroll/",
        "/finance/payroll/1/process/",
        "/finance/budgets/",
        "/finance/budgets/1/edit/",
        "/finance/invoices/",
        "/finance/invoices/new/",
        "/finance/invoices/1/",
        "/finance/invoices/1/send/",
        "/finance/invoices/1/void/",
        "/finance/invoices/1/print/",
        "/support/",
        "/support/new/",
        "/support/1/",
        "/support/1/reply/",
        "/support/1/status/",
        "/support/1/assign/",
        "/support/my/",
        "/support/export.csv",
        "/support/simulate/",
        "/sales/pipeline/",
        "/sales/new/",
        "/sales/1/",
        "/sales/1/stage/",
        "/sales/1/follow-up/",
        "/sales/analytics/",
        "/sales/customers/1/history/",
        "/automation/campaigns/",
        "/automation/campaigns/new/",
        "/automation/campaigns/1/edit/",
        "/automation/campaigns/1/queue/",
        "/automation/rules/",
        "/automation/rules/1/toggle/",
        "/automation/festivals/",
        "/automation/festivals/suggest-campaign/",
        "/automation/segment/preview.json",
        "/api/dashboard/summary.json",
        "/api/dashboard/stock.json",
        "/api/dashboard/incoming.json",
        "/api/dashboard/cashflow.json",
        "/api/dashboard/funnel.json",
        "/api/dashboard/leads.json",
        "/api/dashboard/tickets.json",
        "/api/dashboard/festivals.json",
        "/admin/",
    ]

    def test_root_redirects_to_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/")

    def test_every_staff_page_redirects_anonymous_to_login(self):
        for url in self.STAFF_PAGES:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(
                    response.status_code,
                    (200, 302),
                    msg=f"{url} returned {response.status_code}",
                )
                if response.status_code == 302:
                    self.assertTrue(
                        response["Location"].startswith(("/login/", "/admin/login/")),
                        msg=f"{url} redirected to {response['Location']}",
                    )

    def test_public_routes_are_200(self):
        for url in (
            "/login/",
            "/signup/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class UrlNameTests(TestCase):
    """The naming contract (`<app>:<noun>_<verb>`) is usable via reverse()."""

    def test_named_routes_resolve(self):
        names = [
            "dashboard:home_view",
            "accounts:auth_login",
            "accounts:auth_logout",
            "accounts:profile_edit",
            "core:poll",
            "inventory:stock_list",
            "inventory:stock_create",
            "inventory:stock_export",
            "inventory:stock_report",
            "supplychain:order_list",
            "supplychain:order_create",
            "supplychain:supplier_list",
            "finance:finance_overview",
            "finance:ledger_list",
            "finance:payable_list",
            "finance:receivable_list",
            "finance:payroll_list",
            "finance:budget_list",
            "finance:invoice_list",
            "finance:invoice_create",
            "support:ticket_list",
            "support:ticket_create",
            "support:my_tickets",
            "support:whatsapp_webhook",
            "sales:pipeline",
            "sales:opportunity_create",
            "sales:sales_analytics",
            "automation:campaign_list",
            "automation:campaign_create",
            "automation:rule_list",
            "automation:festival_list",
            "dashboard:api_summary",
            "dashboard:api_cashflow",
        ]
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(reverse(name).startswith("/"))

        self.assertEqual(reverse("inventory:stock_detail", args=[7]), "/inventory/7/")
        self.assertEqual(
            reverse("finance:invoice_detail", args=[7]), "/finance/invoices/7/"
        )
        self.assertEqual(
            reverse("support:ticket_detail", args=[7]), "/support/7/"
        )

class AuthenticatedRouteSweepTests(RoleTestCase):
    """The same 01 §6 sweep, but signed in: no route may 500.

    POST-only endpoints may legitimately answer 405 to a GET; the point of
    this sweep is that every route stays *routable* and never crashes.
    """

    def test_manager_never_hits_a_500_on_the_route_map(self):
        self.login_as(Role.MANAGER)
        for url in RouteSweepTests.STAFF_PAGES:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(
                    response.status_code,
                    (200, 302, 405),
                    msg=f"{url} returned {response.status_code}",
                )


class HarnessSelfTests(RoleTestCase):
    """Prove the shared RoleTestCase helpers work for later app suites."""

    def test_one_user_per_role_is_seeded(self):
        self.assertEqual(set(self.users), set(Role))
        for role, user in self.users.items():
            self.assertEqual(user.role, role)
            self.assertTrue(user.check_password(self.password))
            self.assertTrue(user.email.endswith("@example.com"))

    def test_login_as_authenticates_and_url_of_reverses(self):
        self.login_as(Role.SUPPORT)
        self.assertEqual(self.user, self.users[Role.SUPPORT])
        self.assertTrue(self.client.get(self.url_of("dashboard:home_view")).status_code == 200)
        self.assertEqual(self.url_of("inventory:stock_detail", 7), "/inventory/7/")

    def test_assert_role_matrix_allows_every_role_on_a_shared_page(self):
        # WP-0.1 stubs do not gate by role yet; a page open to all five roles
        # exercises the helper without depending on RoleRequiredMixin (WP-0.7).
        self.assert_role_matrix(
            self.url_of("accounts:profile_edit"), allowed=list(Role)
        )
