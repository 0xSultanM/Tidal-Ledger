"""01 §5 role matrix for the sales routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class SalesRoleMatrixTests(RoleTestCase):
    def test_sales_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["sales"]), 12)
        for name in APP_ROUTES["sales"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)