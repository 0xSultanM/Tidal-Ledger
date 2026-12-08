"""WP-1.10 route-coverage harness — the M1 gate (03 §3).

Three acceptance checks from the work package:

1. Every leaf URL name in the project (excluding the ``admin:`` namespace) is
   present in ``core.gating.ROLE_ROUTES`` — 0 unmapped routes.
2. Every ``ROLE_ROUTES`` key is exercised by exactly one per-app route list in
   ``core.tests.route_matrix`` — 0 untested routes.
3. Every stub/list route reachable by MANAGER renders the app shell plus the
   shared ``.empty-state`` component, and no allowed role ever hits a 500.

Core-owned routes (``poll``, ``search``, ``styleguide``, ``import_type``) run
their matrix here because core has no separate ``test_roles.py``; the other
eight apps own their lists in ``<app>/tests/test_roles.py``.
"""

from django.test import TestCase
from django.urls import get_resolver, resolve

from core.gating import ROLE_ROUTES
from core.tests.base import RoleTestCase
from core.tests.route_matrix import (
    APP_ROUTES,
    assert_route_matrix,
    route_url,
)

ADMIN_PREFIX = "admin/"


def project_url_names():
    """Every named leaf URL outside the Django admin namespace."""
    names = set()

    def walk(patterns, prefix=""):
        for pattern in patterns:
            path_prefix = prefix + str(pattern.pattern)
            if path_prefix.startswith(ADMIN_PREFIX):
                continue
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, path_prefix)
            elif pattern.name:
                names.add(pattern.name)

    walk(get_resolver().url_patterns)
    return names


class RouteCoverageTests(TestCase):
    """Static checks: the map and the tests cover the whole project."""

    def test_every_project_url_name_is_mapped(self):
        discovered = project_url_names()
        mapped = set(ROLE_ROUTES)
        self.assertEqual(
            discovered - mapped,
            set(),
            msg=f"URL names missing from ROLE_ROUTES: {sorted(discovered - mapped)}",
        )
        self.assertEqual(
            mapped - discovered,
            set(),
            msg=f"ROLE_ROUTES names with no route: {sorted(mapped - discovered)}",
        )

    def test_every_mapped_route_is_exercised_by_one_app_matrix(self):
        union = set()
        for app, names in APP_ROUTES.items():
            for name in names:
                self.assertIn(
                    name,
                    ROLE_ROUTES,
                    msg=f"{app} route list contains unknown name {name!r}",
                )
                self.assertNotIn(
                    name,
                    union,
                    msg=f"route {name!r} is owned by more than one app list",
                )
                union.add(name)
        self.assertEqual(
            set(ROLE_ROUTES) - union,
            set(),
            msg=f"Untested routes: {sorted(set(ROLE_ROUTES) - union)}",
        )
        self.assertEqual(union - set(ROLE_ROUTES), set())


class CoreRoleMatrixTests(RoleTestCase):
    """Core has no separate test_roles.py; its three routes run here."""

    def test_core_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["core"]), 6)
        for name in APP_ROUTES["core"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)


class StubEmptyStateTests(RoleTestCase):
    """Every MANAGER-reachable stub page renders base.html + .empty-state."""

    def _stub_names(self):
        found = []
        for name in ROLE_ROUTES:
            match = resolve(route_url(name))
            if getattr(match.func, "is_stub_page", False):
                found.append(name)
        return found

    def test_manager_stub_pages_render_empty_state(self):
        names = self._stub_names()
        self.assertTrue(names, "No stub_page routes found — marker lost?")
        self.login_as("MANAGER")
        for name in sorted(names):
            with self.subTest(route=name):
                self.assertIn("MANAGER", ROLE_ROUTES[name])
                response = self.client.get(route_url(name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "base.html")
                self.assertTemplateUsed(response, "core/stub.html")
                self.assertContains(response, "empty-state")
                self.assertContains(
                    response, "This module arrives in a later build phase."
                )
                self.assertContains(response, "Back to dashboard")

    def test_no_allowed_role_gets_a_500(self):
        for name, roles in ROLE_ROUTES.items():
            url = route_url(name)
            for role in roles:
                with self.subTest(route=name, role=role):
                    self.login_as(role)
                    response = self.client.get(url)
                    self.assertLess(
                        response.status_code,
                        500,
                        msg=f"{role} hit {response.status_code} on {url}",
                    )