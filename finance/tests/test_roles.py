"""01 §5 role matrix for the finance routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class FinanceRoleMatrixTests(RoleTestCase):
    def test_finance_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["finance"]), 27)
        for name in APP_ROUTES["finance"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)