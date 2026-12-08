"""01 §5 role matrix for the accounts routes (WP-1.10)."""

from core.tests.base import RoleTestCase
from core.tests.route_matrix import APP_ROUTES, assert_route_matrix


class AccountsRoleMatrixTests(RoleTestCase):
    def test_accounts_routes_follow_role_matrix(self):
        self.assertEqual(len(APP_ROUTES["accounts"]), 8)
        for name in APP_ROUTES["accounts"]:
            with self.subTest(route=name):
                assert_route_matrix(self, name)