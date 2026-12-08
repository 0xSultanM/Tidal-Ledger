"""WP-0.2 layout contract tests: block contract, tokens, navigation shell."""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.template import engines
from django.test import RequestFactory, TestCase

from accounts.models import Role
from core.context_processors import nav as nav_context

User = get_user_model()

CSS_PATH = Path(settings.BASE_DIR) / "static" / "css" / "app.css"
BASE_PATH = Path(settings.BASE_DIR) / "templates" / "base.html"
BOTTOM_NAV_PATH = Path(settings.BASE_DIR) / "templates" / "partials" / "_bottom_nav.html"

# Every block from the frozen contract (03 §2.2), each with a marker string.
CHILD_TEMPLATE = """{% extends "base.html" %}
{% block title %}Layout test{% endblock %}
{% block page_class %}page-layout-test{% endblock %}
{% block breadcrumbs %}<div>MARKER-breadcrumbs</div>{% endblock %}
{% block page_actions %}<a href="/">MARKER-page-actions</a>{% endblock %}
{% block content %}<p>MARKER-content</p>{% endblock %}
{% block sticky_actions %}<div>MARKER-sticky-actions</div>{% endblock %}
{% block extra_js %}<script>/* MARKER-extra-js */</script>{% endblock %}
"""


def build_request(user):
    """Request with session, messages, user and resolver_match for rendering."""
    request = RequestFactory().get("/")
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    MessageMiddleware(lambda r: None).process_request(request)
    request.user = user
    request.resolver_match = None
    return request


def render_base(user, source=CHILD_TEMPLATE):
    template = engines["django"].from_string(source)
    return template.render({}, build_request(user))


class BaseContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="manager@example.com", name="Manager One", password="StrongPass123!",
            role=Role.MANAGER,
        )

    def test_all_seven_blocks_render(self):
        html = render_base(self.user)
        self.assertIn("<title>Layout test</title>", html)
        self.assertIn("page-layout-test", html)
        for marker in (
            "MARKER-breadcrumbs",
            "MARKER-page-actions",
            "MARKER-content",
            "MARKER-sticky-actions",
            "MARKER-extra-js",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, html)

    def test_base_file_declares_the_contract_blocks(self):
        blocks = set(re.findall(r"{%\s*block\s+(\w+)", BASE_PATH.read_text()))
        # The seven contract blocks plus the additive `extra_head` hook used by
        # per-app stylesheets (03 §2.5 rule 4). `extra_head` is additive-only.
        self.assertEqual(
            blocks,
            {
                "title",
                "page_class",
                "breadcrumbs",
                "page_actions",
                "content",
                "sticky_actions",
                "extra_js",
                "extra_head",
            },
        )

    def test_shell_has_css_and_nav_hooks(self):
        html = render_base(self.user)
        self.assertIn('href="/static/css/app.css"', html)
        self.assertIn('class="skip-link"', html)
        self.assertIn('class="app-topbar"', html)
        self.assertIn('class="app-sidebar"', html)
        self.assertIn('class="bottom-nav"', html)
        self.assertIn('id="main-content"', html)


class LoginShellTests(TestCase):
    def test_login_page_renders_anonymous_shell(self):
        response = self.client.get("/login/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "is-anonymous")
        self.assertContains(response, 'class="app-topbar"')
        self.assertContains(response, 'class="app-sidebar"')
        self.assertContains(response, "/static/css/app.css")


class NavRegistryTests(TestCase):
    def test_registry_has_all_five_roles_and_grouped_items(self):
        from core.nav import NAV_ITEMS

        self.assertEqual(
            set(NAV_ITEMS),
            {"MANAGER", "HR_FINANCE", "SUPPORT", "MARKETING", "CUSTOMER"},
        )
        for role, items in NAV_ITEMS.items():
            with self.subTest(role=role):
                self.assertGreater(len(items), 0)
                self.assertTrue(all(item.get("group") for item in items))
                home = (
                    "support:portal_home"
                    if role == "CUSTOMER"
                    else "dashboard:home_view"
                )
                self.assertIn(home, {item["url_name"] for item in items})

    def test_context_processor_filters_by_role(self):
        manager = User.objects.create_user(
            email="m@example.com", name="M", password="x", role=Role.MANAGER
        )
        ctx = nav_context(build_request(manager))
        self.assertEqual(ctx["current_role"], Role.MANAGER)
        self.assertGreaterEqual(len(ctx["nav_groups"]), 2)
        self.assertEqual(ctx["nav_groups"][0]["label"], "Dashboard")
        self.assertEqual(ctx["nav_groups"][0]["items"][0]["label"], "Dashboard")
        self.assertEqual(ctx["page_title"], "Dashboard")
        self.assertEqual(len(ctx["bottom_nav"]), 4)

        from django.contrib.auth.models import AnonymousUser

        anon = nav_context(build_request(AnonymousUser()))
        self.assertIsNone(anon["current_role"])
        self.assertEqual(anon["nav_groups"], [])
        self.assertEqual(anon["bottom_nav"], [])

    def test_bottom_nav_renders_five_slots(self):
        manager = User.objects.create_user(
            email="m2@example.com", name="M2", password="x", role=Role.MANAGER
        )
        html = render_base(manager)
        slots = re.findall(r'data-slot="(\d)"', html)
        self.assertEqual(len(slots), 5)
        self.assertEqual(len(set(slots)), 5)
        self.assertIn("More", html)

    def test_bottom_partial_source_always_ships_more_slot(self):
        source = BOTTOM_NAV_PATH.read_text()
        self.assertIn('data-slot="5"', source)
        self.assertIn('data-action="nav-open"', source)
        self.assertIn("More", source)


class TokenTests(TestCase):
    def test_no_hex_colour_outside_root_block(self):
        lines = CSS_PATH.read_text().splitlines()
        in_root = False
        depth = 0
        offending = []

        for lineno, line in enumerate(lines, 1):
            if not in_root and line.strip() == ":root {":
                in_root = True
                depth = 1
                continue
            if in_root:
                depth += line.count("{") - line.count("}")
                if depth <= 0:
                    in_root = False
                continue
            match = re.search(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b", line)
            if match:
                offending.append(f"{lineno}: {line.strip()}")

        self.assertEqual(offending, [], "hex colours outside the :root token block")

    def test_css_uses_no_important_or_inline_style(self):
        css = CSS_PATH.read_text()
        self.assertNotIn("!important", css)
        self.assertNotIn("style=", css)

    def test_css_declares_required_tokens(self):
        css = CSS_PATH.read_text()
        for token in (
            "--bg",
            "--surface",
            "--accent",
            "--ink-900",
            "--font-sans",
            "--font-num",
            "--text-base",
            "--tap",
            "--topbar-h",
            "--sidebar-w",
            "--bottom-nav-h",
            "--content-max",
            "--gutter",
            "--r-md",
            "--shadow-2",
            "--t-med",
        ):
            with self.subTest(token=token):
                self.assertIn(token + ":", css)