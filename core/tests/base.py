"""Shared Django test harness (03 §2.7).

``RoleTestCase`` creates one user per ``accounts.Role`` and exposes the three
helpers every app's role/403 test needs:

    self.login_as("MANAGER")
    self.url_of("inventory:stock_list")
    self.assert_role_matrix(url, allowed=["MANAGER", "HR_FINANCE"])

The 01 §5 permission matrix is the source of truth for ``allowed``. Keep the
helper dumb: it only maps "allowed" to success and "not allowed" to 403/302.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role

User = get_user_model()

DEFAULT_PASSWORD = "testpass123"


class RoleTestCase(TestCase):
    """One user per role plus login/reverse/access-matrix helpers."""

    password = DEFAULT_PASSWORD

    def setUp(self):
        super().setUp()
        self.users = {}
        for role in Role:
            self.users[role] = User.objects.create_user(
                email=f"{role.value.lower()}@example.com",
                name=f"{role.label} Tester",
                password=self.password,
                role=role,
            )
        # Role is a TextChoices enum (a str subclass), so both
        # self.users["MANAGER"] and self.users[Role.MANAGER] work.
        self.manager = self.users[Role.MANAGER]
        self.hr_finance = self.users[Role.HR_FINANCE]
        self.support = self.users[Role.SUPPORT]
        self.marketing = self.users[Role.MARKETING]
        self.customer = self.users[Role.CUSTOMER]
        self.user = None

    # -- helpers ----------------------------------------------------------
    def user_for(self, role):
        """Return the seeded user for ``role`` (enum or string)."""
        key = role if isinstance(role, Role) else Role(role)
        return self.users[key]

    def login_as(self, role):
        """Authenticate the client as the seeded user for ``role``."""
        user = self.user_for(role)
        self.client.force_login(user)
        self.user = user
        return user

    def url_of(self, name, *args, **kwargs):
        """``reverse()`` shim so role tests read like the route table."""
        return reverse(name, args=args, kwargs=kwargs)

    def assert_role_matrix(
        self,
        url,
        allowed,
        *,
        method="get",
        allowed_status=(200,),
        denied_status=(403, 302),
    ):
        """Assert 01 §5 access for every role against ``url``.

        ``allowed`` is the list of roles that may see the page (strings or
        ``Role`` members). Allowed roles must answer one of ``allowed_status``;
        every other role must be rejected with 403 or a redirect/302.
        """
        allowed = {
            role if isinstance(role, Role) else Role(role) for role in allowed
        }
        for role in Role:
            with self.subTest(role=role.value, url=url):
                self.login_as(role)
                response = getattr(self.client, method)(url)
                if role in allowed:
                    self.assertIn(
                        response.status_code,
                        allowed_status,
                        msg=(
                            f"{role.value} should access {url} but got "
                            f"{response.status_code}"
                        ),
                    )
                else:
                    self.assertIn(
                        response.status_code,
                        denied_status,
                        msg=(
                            f"{role.value} should be denied {url} but got "
                            f"{response.status_code}"
                        ),
                    )