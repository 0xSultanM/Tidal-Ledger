"""01 §5 role matrix for the inventory routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class InventoryRoleMatrixTests(RoleTestCase):
    def test_inventory_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["inventory"]), 9)
        for name in APP_ROUTES["inventory"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)