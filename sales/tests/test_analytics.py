"""The legacy ``sales:analytics`` route points at the one analytics board."""

from django.urls import reverse

from core.tests.base import RoleTestCase


class SalesAnalyticsRedirectTests(RoleTestCase):
    def test_manager_is_redirected_to_marketing_analytics(self):
        self.login_as("MANAGER")
        response = self.client.get(reverse("sales:sales_analytics"))
        self.assertRedirects(
            response,
            reverse("dashboard:marketing_analytics"),
            fetch_redirect_response=False,
        )

    def test_marketing_is_redirected_to_marketing_analytics(self):
        self.login_as("MARKETING")
        response = self.client.get(reverse("sales:sales_analytics"))
        self.assertRedirects(
            response,
            reverse("dashboard:marketing_analytics"),
            fetch_redirect_response=False,
        )