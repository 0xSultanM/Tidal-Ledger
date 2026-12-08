"""01 §5 role matrix for the supply-chain routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class SupplychainRoleMatrixTests(RoleTestCase):
    def test_supplychain_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["supplychain"]), 10)
        for name in APP_ROUTES["supplychain"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)