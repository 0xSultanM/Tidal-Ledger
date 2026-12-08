"""01 §5 role matrix for the dashboard home + JSON API routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class DashboardRoleMatrixTests(RoleTestCase):
    def test_dashboard_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["dashboard"]), 11)
        for name in APP_ROUTES["dashboard"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)