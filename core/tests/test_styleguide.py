"""Styleguide view tests (WP-0.3): manager access and full component coverage."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class StyleguideAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(
            email="manager@example.com",
            name="Manager One",
            password="StrongPass123!",
            role="MANAGER",
        )
        cls.support = User.objects.create_user(
            email="support@example.com",
            name="Support One",
            password="StrongPass123!",
            role="SUPPORT",
        )

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("core:styleguide"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/login/?next="))

    def test_non_manager_gets_403(self):
        self.client.force_login(self.support)
        response = self.client.get(reverse("core:styleguide"))
        self.assertEqual(response.status_code, 403)

    def test_manager_renders_the_styleguide(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("core:styleguide"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "styleguide.html")
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, "Component library")


class StyleguideCoverageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(
            email="manager@example.com",
            name="Manager One",
            password="StrongPass123!",
            role="MANAGER",
        )

    def setUp(self):
        self.client.force_login(self.manager)
        self.response = self.client.get(reverse("core:styleguide"))

    def test_all_twelve_component_sections_are_present(self):
        for anchor in (
            "stat-cards",
            "tables",
            "fields",
            "badges",
            "charts",
            "empty",
            "toasts",
            "modals",
            "thread",
            "pipeline",
            "scheduler",
            "nav",
        ):
            with self.subTest(anchor=anchor):
                self.assertContains(self.response, f'id="{anchor}"')

    def test_every_badge_family_is_rendered_with_dot_and_text(self):
        for css in (
            "badge--green",
            "badge--amber",
            "badge--red",
            "badge--blue",
            "badge--teal",
            "badge--gray",
        ):
            with self.subTest(css=css):
                self.assertContains(self.response, css)
        self.assertContains(self.response, "badge__dot")
        self.assertContains(self.response, "In Progress")
        self.assertContains(self.response, "Out of Stock")

    def test_table_emits_data_labels_for_mobile_reflow(self):
        self.assertContains(self.response, 'data-label="Item"')
        self.assertContains(self.response, 'data-label="Status"')
        self.assertContains(self.response, 'data-label="Stock value"')

    def test_chart_card_has_canvas_and_accessible_table(self):
        self.assertContains(self.response, 'id="chart-sales-trend"')
        self.assertContains(self.response, 'role="img"')
        self.assertContains(self.response, "View data table")
        self.assertContains(self.response, "December")

    def test_no_native_alert_or_confirm_is_used(self):
        content = self.response.content.decode()
        self.assertNotIn("alert(", content)
        self.assertNotIn("confirm(", content)