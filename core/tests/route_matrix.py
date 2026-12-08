"""Shared route lists for the WP-1.10 role-matrix harness.

``core.gating.ROLE_ROUTES`` is the single source of truth for page-level role
access (01 §5 / 02 §2.4). This module splits its 91 leaf URL names by owning
app so that:

* each ``<app>/tests/test_roles.py`` imports exactly its own list and asserts
  the allow/deny matrix (03 §2.7), and
* ``core/tests/test_routes.py`` unions every list to prove there are no
  unmapped and no untested routes (the M1 gate).

Route names are leaf names (no namespace) because that is how the middleware
keys them. ``route_url()`` resolves the owning namespace for ``reverse()``.
"""

from __future__ import annotations

from django.urls import NoReverseMatch, reverse

from accounts.models import Role
from core.gating import ROLE_ROUTES

# ---------------------------------------------------------------------------
# App ownership — every ROLE_ROUTES key appears in exactly one tuple below
# ---------------------------------------------------------------------------
ACCOUNTS_ROUTES = (
    "auth_login",
    "auth_logout",
    "auth_signup",
    "profile_edit",
    "password_reset",
    "password_reset_done",
    "password_reset_complete",
    "password_reset_confirm",
)

CORE_ROUTES = (
    "poll",
    "search",
    "styleguide",
    "import_type",
    "reports_hub",
    "worker_run",
)

DASHBOARD_ROUTES = (
    "home_view",
    "poll_badges",
    "api_summary",
    "api_stock",
    "api_incoming",
    "api_cashflow",
    "api_funnel",
    "api_leads",
    "api_tickets",
    "api_festivals",
    "marketing_analytics",
)

INVENTORY_ROUTES = (
    "stock_list",
    "stock_detail",
    "stock_export",
    "stock_report",
    "stock_needs_import",
    "stock_movements",
    "stock_create",
    "stock_adjust",
    "stock_import",
)

SUPPLYCHAIN_ROUTES = (
    "order_list",
    "order_create",
    "order_detail",
    "order_status",
    "order_receive",
    "order_monitor",
    "supplier_list",
    "supplier_export",
    "supplier_edit",
    "supplier_import",
)

FINANCE_ROUTES = (
    "finance_overview",
    "ledger_list",
    "ledger_create",
    "ledger_export",
    "cashflow",
    "payable_list",
    "payable_mark_paid",
    "receivable_list",
    "receivable_mark_paid",
    "receivable_remind",
    "aging_data",
    "payroll_list",
    "payroll_process",
    "employee_list",
    "employee_create",
    "employee_edit",
    "budget_list",
    "budget_edit",
    "invoice_list",
    "invoice_create",
    "invoice_detail",
    "invoice_send",
    "invoice_void",
    "invoice_print",
    "ledger_import",
    "reports_finance",
    "reports_finance_export",
)

SUPPORT_ROUTES = (
    "ticket_list",
    "ticket_create",
    "ticket_export",
    "ticket_simulate",
    "ticket_status",
    "ticket_assign",
    "ticket_reply",
    "ticket_detail",
    "my_tickets",
    "support_poll",
    "customer_list",
    "customer_detail",
    "customer_export",
    "portal_home",
    "portal_ticket_create",
    "portal_ticket_detail",
    "portal_offers",
    "customer_import",
    "reports_support",
    "reports_support_export",
    "whatsapp_webhook",
    "messenger_webhook",
)

SALES_ROUTES = (
    "pipeline",
    "opportunity_create",
    "opportunity_detail",
    "opportunity_stage",
    "opportunity_follow_up",
    "sales_analytics",
    "customer_history",
    "loyal_customers",
    "loyal_export",
    "pipeline_import",
    "reports_sales",
    "reports_sales_export",
)

AUTOMATION_ROUTES = (
    "campaign_list",
    "campaign_create",
    "campaign_edit",
    "campaign_queue",
    "segment_preview",
    "job_list",
    "job_detail",
    "log_list",
    "log_export",
    "rule_list",
    "rule_toggle",
    "festival_list",
    "festival_suggest_campaign",
    "festival_create",
    "festival_edit",
    "festival_delete",
    "rule_create",
    "rule_edit",
    "rule_run",
)

APP_ROUTES = {
    "accounts": ACCOUNTS_ROUTES,
    "core": CORE_ROUTES,
    "dashboard": DASHBOARD_ROUTES,
    "inventory": INVENTORY_ROUTES,
    "supplychain": SUPPLYCHAIN_ROUTES,
    "finance": FINANCE_ROUTES,
    "support": SUPPORT_ROUTES,
    "sales": SALES_ROUTES,
    "automation": AUTOMATION_ROUTES,
}

# Leaf name -> owning app/namespace.  Leaf names are unique across the project
# (enforced by the middleware contract and by core/tests/test_routes.py), so
# the reverse mapping is unambiguous.
NAMESPACE_BY_NAME = {
    name: f"{app}" for app, names in APP_ROUTES.items() for name in names
}

# Routes that intentionally answer anonymous visitors (login/signup, password
# reset, and the token-gated public webhooks — 01 §2.7/§6.1).  Every other
# route must redirect anonymous visitors to the login page.
PUBLIC_ROUTES = frozenset(
    {
        "auth_login",
        "auth_logout",
        "auth_signup",
        "password_reset",
        "password_reset_done",
        "password_reset_complete",
        "password_reset_confirm",
        "whatsapp_webhook",
        "messenger_webhook",
    }
)

#: Public routes that are POST-only and correctly answer a GET with 405
#: (the intake webhooks, WP-3.3). The matrix therefore cannot demand 200.
POST_ONLY_PUBLIC_ROUTES = frozenset({"whatsapp_webhook", "messenger_webhook"})


#: Secret-only endpoints (Vercel cron worker). No session role can open them
#: without the shared secret header, so the role matrix asserts 403 for
#: everyone and anonymous alike; the secret path is covered by its own tests.
SECRET_ONLY_ROUTES = frozenset({"worker_run"})


def route_url(name):
    """Return a GET-able URL for ``name`` (placeholder pk/token where needed)."""
    namespace = NAMESPACE_BY_NAME[name]
    for kwargs in (
        {},
        {"pk": 1},
        {"type_key": "stock"},
        {"uidb64": "MQ", "token": "invalid-token"},
    ):
        try:
            return reverse(f"{namespace}:{name}", kwargs=kwargs)
        except NoReverseMatch:
            continue
    raise NoReverseMatch(f"Could not reverse {namespace}:{name}")


def assert_route_matrix(case, name):
    """Assert the 01 §5 matrix for one route name.

    Allowed roles must get 200/302; every other role must get 403 from
    ``core.middleware.RoleRouteMiddleware``; anonymous visitors must be sent to
    the login page unless the route is public.
    """
    allowed = {Role(value) for value in ROLE_ROUTES[name]}
    url = route_url(name)

    if name in SECRET_ONLY_ROUTES:
        for role in Role:
            with case.subTest(route=name, role=role.value):
                case.login_as(role)
                case.assertEqual(case.client.get(url).status_code, 403)
        with case.subTest(route=name, role="anonymous"):
            case.assertEqual(case.client.get(url).status_code, 403)
        return

    for role in Role:
        with case.subTest(route=name, role=role.value):
            case.login_as(role)
            response = case.client.get(url)
            if role in allowed:
                allowed_status = (200, 302)
                if name in POST_ONLY_PUBLIC_ROUTES:
                    allowed_status = (200, 302, 405)
                case.assertIn(
                    response.status_code,
                    allowed_status,
                    msg=(
                        f"{role.value} should access {url} but got "
                        f"{response.status_code}"
                    ),
                )
            else:
                case.assertEqual(
                    response.status_code,
                    403,
                    msg=(
                        f"{role.value} should be denied {url} but got "
                        f"{response.status_code}"
                    ),
                )

    with case.subTest(route=name, role="anonymous"):
        case.client.logout()
        response = case.client.get(url)
        if name in PUBLIC_ROUTES:
            expected = (200, 302)
            if name in POST_ONLY_PUBLIC_ROUTES:
                expected = (200, 302, 405)
            case.assertIn(response.status_code, expected)
            case.assertNotEqual(response.status_code, 403)
        else:
            case.assertEqual(response.status_code, 302)
            case.assertIn("/login/", response.get("Location", ""))