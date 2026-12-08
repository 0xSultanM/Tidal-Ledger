"""WP-1.5 navigation + central route-gating tests (02 §2.4, 01 §5)."""

import re

from django.contrib.auth import get_user_model
from django.test import RequestFactory
from django.urls import get_resolver, reverse

from accounts.models import Role
from core.context_processors import nav as nav_context
from core.gating import ROLE_ROUTES
from core.tests.base import RoleTestCase

User = get_user_model()

STAFF_PREFIXES = {"inventory", "supplychain", "finance", "sales", "automation"}


def build_request(user):
    """Minimal request for the context processor (no template rendering)."""
    request = RequestFactory().get("/")
    request.user = user
    request.resolver_match = None
    return request


def project_url_names():
    """Yield (leaf name, path) for every non-admin URL pattern in the project."""

    def walk(patterns, prefix=""):
        for pattern in patterns:
            path = prefix + str(pattern.pattern)
            if hasattr(pattern, "url_patterns"):
                yield from walk(pattern.url_patterns, path)
            elif pattern.name and not path.startswith("admin/"):
                yield pattern.name, path

    yield from walk(get_resolver().url_patterns)


class NavRegistryTests(RoleTestCase):
    def test_each_role_respects_group_and_bottom_limits(self):
        expected_groups = {
            Role.MANAGER: 7,
            Role.HR_FINANCE: 4,
            Role.SUPPORT: 2,
            Role.MARKETING: 4,
            Role.CUSTOMER: 4,
        }
        for role in Role:
            with self.subTest(role=role.value):
                context = nav_context(build_request(self.user_for(role)))
                groups = context["nav_groups"]
                self.assertLessEqual(len(groups), 7)
                self.assertEqual(len(groups), expected_groups[role])
                self.assertEqual(
                    len({group["label"] for group in groups}), len(groups)
                )
                self.assertLessEqual(len(context["bottom_nav"]), 4)
                self.assertGreater(len(context["bottom_nav"]), 0)

    def test_every_nav_item_reverses_and_is_unique(self):
        for role in Role:
            with self.subTest(role=role.value):
                context = nav_context(build_request(self.user_for(role)))
                url_names = []
                for group in context["nav_groups"]:
                    for item in group["items"]:
                        self.assertTrue(reverse(item["url_name"]).startswith("/"))
                        self.assertIn("icon", item)
                        self.assertTrue(item["label"])
                        url_names.append(item["url_name"])
                for item in context["bottom_nav"]:
                    self.assertTrue(reverse(item["url_name"]).startswith("/"))
                self.assertEqual(len(url_names), len(set(url_names)))

    def test_customer_nav_contains_only_portal_links(self):
        context = nav_context(build_request(self.user_for(Role.CUSTOMER)))
        url_names = {
            item["url_name"]
            for group in context["nav_groups"]
            for item in group["items"]
        }
        self.assertEqual(
            url_names,
            {
                "support:portal_home",
                "support:my_tickets",
                "support:portal_ticket_create",
                "support:portal_offers",
                "accounts:profile_edit",
            },
        )
        for name in url_names:
            self.assertNotIn(name.split(":")[0], STAFF_PREFIXES)

    def test_customer_sidebar_renders_no_staff_links(self):
        self.login_as(Role.CUSTOMER)
        response = self.client.get(reverse("accounts:profile_edit"))
        self.assertEqual(response.status_code, 200)
        for forbidden in (
            "Stock list",
            "Supply orders",
            "Funds overview",
            "Sales pipeline",
            "Campaigns",
            "Ticket inbox",
        ):
            with self.subTest(label=forbidden):
                self.assertNotContains(response, forbidden)

    def test_sidebar_active_item_uses_accent_hook(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("accounts:profile_edit"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, "nav__item is-active")
        self.assertContains(response, "Inventory &amp; Supply")

    def test_bottom_nav_renders_four_items_plus_more(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("accounts:profile_edit"))
        slots = re.findall(r'data-slot="(\d)"', response.content.decode())
        self.assertEqual(len(slots), 5)
        self.assertEqual(sorted(slots), ["1", "2", "3", "4", "5"])
        self.assertContains(response, "More")


class RouteGatingMapTests(RoleTestCase):
    def test_every_project_url_name_is_mapped(self):
        discovered = {name for name, _path in project_url_names()}
        self.assertEqual(discovered - set(ROLE_ROUTES), set())
        self.assertEqual(set(ROLE_ROUTES) - discovered, set())

    def test_forbidden_role_gets_403_on_four_wrong_role_samples(self):
        samples = [
            (Role.SUPPORT, "inventory:stock_list"),
            (Role.MARKETING, "finance:finance_overview"),
            (Role.CUSTOMER, "inventory:stock_list"),
            (Role.HR_FINANCE, "automation:campaign_list"),
        ]
        for role, name in samples:
            with self.subTest(role=role.value, name=name):
                self.login_as(role)
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_allowed_roles_get_200(self):
        samples = [
            (Role.MANAGER, "inventory:stock_list"),
            (Role.HR_FINANCE, "finance:finance_overview"),
            (Role.SUPPORT, "support:ticket_list"),
            (Role.MARKETING, "sales:pipeline"),
            (Role.CUSTOMER, "support:my_tickets"),
        ]
        for role, name in samples:
            with self.subTest(role=role.value, name=name):
                self.login_as(role)
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_customer_can_open_own_thread_but_not_staff_queues(self):
        self.login_as(Role.CUSTOMER)
        self.assertEqual(
            self.client.get(reverse("support:ticket_detail", args=[1])).status_code,
            200,
        )
        for name in ("support:ticket_list", "finance:invoice_list", "sales:pipeline"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_anonymous_is_redirected_to_login_not_403(self):
        for name in ("inventory:stock_list", "support:my_tickets", "finance:ledger_list"):
            with self.subTest(name=name):
                url = reverse(name)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], f"/login/?next={url}")

    def test_superuser_bypasses_the_role_map(self):
        superuser = User.objects.create_user(
            email="root@example.com",
            name="Root",
            password="StrongPass123!",
            role=Role.SUPPORT,
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(superuser)
        for name in ("inventory:stock_list", "finance:finance_overview", "admin:index"):
            with self.subTest(name=name):
                self.assertIn(
                    self.client.get(reverse(name)).status_code, (200, 302)
                )

    def test_admin_namespace_is_manager_gated(self):
        self.login_as(Role.SUPPORT)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 403)
        self.login_as(Role.MANAGER)
        self.assertIn(self.client.get(reverse("admin:index")).status_code, (200, 302))

    def test_staff_api_is_closed_to_customers(self):
        self.login_as(Role.CUSTOMER)
        self.assertEqual(
            self.client.get(reverse("dashboard:api_summary")).status_code, 403
        )


class SearchStubTests(RoleTestCase):
    def test_search_requires_login(self):
        response = self.client.get(reverse("core:search") + "?q=panjabi")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/login/"))

    def test_search_returns_empty_state_for_staff(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("core:search") + "?q=panjabi")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Search arrives in M4")
        self.assertContains(response, "panjabi")

    def test_topbar_form_posts_to_search(self):
        self.login_as(Role.MANAGER)
        response = self.client.get(reverse("core:search"))
        self.assertContains(response, 'action="/search/"')
        self.assertContains(response, 'name="q"')