"""01 §5 role matrix for the support routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class SupportRoleMatrixTests(RoleTestCase):
    def test_support_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["support"]), 22)
        for name in APP_ROUTES["support"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)