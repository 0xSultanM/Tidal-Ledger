"""01 §5 role matrix for the automation routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class AutomationRoleMatrixTests(RoleTestCase):
    def test_automation_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["automation"]), 19)
        for name in APP_ROUTES["automation"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)