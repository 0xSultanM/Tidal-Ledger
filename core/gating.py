"""Central URL-name → role map (01 §5 permission matrix + 02 §2.4).

``RoleRouteMiddleware`` (``core.middleware``) looks up the resolved URL name
here and raises ``PermissionDenied`` for an authenticated user whose role is
not in the allow-list.  Views stay untouched; this is the one enforcement
point for page-level isolation, complementing server-side nav hiding.

Keys are leaf URL names (``request.resolver_match.url_name``) because the W1
route map keeps them unique across apps.  Bootstrap/account/password-reset
routes are open to any authenticated role (anonymous visitors are skipped by
the middleware and handled by each view's normal login redirect).

Anything under the Django admin namespace is manager-only and gated by
``ADMIN_ROLES``; the admin app itself still enforces ``is_staff``.
Superusers bypass the whole map in the middleware.
"""

# Role groups (keep in sync with accounts.models.Role values).
MANAGER = "MANAGER"
HR_FINANCE = "HR_FINANCE"
SUPPORT = "SUPPORT"
MARKETING = "MARKETING"
CUSTOMER = "CUSTOMER"

ALL_ROLES = (MANAGER, HR_FINANCE, SUPPORT, MARKETING, CUSTOMER)
STAFF_ROLES = (MANAGER, HR_FINANCE, SUPPORT, MARKETING)
FINANCE_ROLES = (MANAGER, HR_FINANCE)
SUPPORT_ROLES = (MANAGER, SUPPORT)
MARKETING_ROLES = (MANAGER, MARKETING)
MANAGER_ONLY = (MANAGER,)
#: ERP dashboard cards (stock, inbound supply, cash-flow) — finance sees them
#: and support keeps the low-stock alert context, but marketing does not
#: (01 §5 "marketing cannot see inventory dashboards" / WP-2.8 gating).
ERP_CARD_ROLES = (MANAGER, HR_FINANCE, SUPPORT)

# Django admin namespace (01 §5: /admin is manager-only).
ADMIN_ROLES = MANAGER_ONLY

# ---------------------------------------------------------------------------
# Route map — every real URL name in the project (introspected from urls_*.py)
# ---------------------------------------------------------------------------
ROLE_ROUTES = {
    # -- Global auth / account (G1–G4) ------------------------------------
    "auth_login": ALL_ROLES,
    "auth_logout": ALL_ROLES,
    "auth_signup": ALL_ROLES,
    "profile_edit": ALL_ROLES,
    "password_reset": ALL_ROLES,
    "password_reset_done": ALL_ROLES,
    "password_reset_complete": ALL_ROLES,
    "password_reset_confirm": ALL_ROLES,
    "search": ALL_ROLES,
    # -- Core -------------------------------------------------------------
    "poll": STAFF_ROLES,
    "poll_badges": STAFF_ROLES,
    "styleguide": MANAGER_ONLY,
    "import_type": FINANCE_ROLES,
    "reports_hub": STAFF_ROLES,
    "worker_run": MANAGER_ONLY,
    # -- Dashboard home + JSON (staff analytics) --------------------------
    "home_view": ALL_ROLES,
    "api_summary": STAFF_ROLES,
    "marketing_analytics": MARKETING_ROLES,
    "api_stock": ERP_CARD_ROLES,
    "api_incoming": ERP_CARD_ROLES,
    "api_cashflow": ERP_CARD_ROLES,
    "api_funnel": MARKETING_ROLES,
    "api_leads": MARKETING_ROLES,
    "api_tickets": SUPPORT_ROLES,
    "api_festivals": MARKETING_ROLES,
    # -- Inventory (M full; H read-only, 01 §5 / 02 §2.4) ------------------
    "stock_list": FINANCE_ROLES,
    "stock_detail": FINANCE_ROLES,
    "stock_export": FINANCE_ROLES,
    "stock_report": FINANCE_ROLES,
    "stock_needs_import": FINANCE_ROLES,
    "stock_movements": FINANCE_ROLES,
    "stock_create": MANAGER_ONLY,
    "stock_adjust": MANAGER_ONLY,
    "stock_import": MANAGER_ONLY,
    # -- Supply chain (M and H full, 01 §5) -------------------------------
    "order_list": FINANCE_ROLES,
    "order_create": FINANCE_ROLES,
    "order_detail": FINANCE_ROLES,
    "order_status": FINANCE_ROLES,
    "order_receive": FINANCE_ROLES,
    "order_monitor": FINANCE_ROLES,
    "supplier_list": FINANCE_ROLES,
    "supplier_export": FINANCE_ROLES,
    "supplier_edit": FINANCE_ROLES,
    "supplier_import": FINANCE_ROLES,
    # -- Finance (M and H, 01 §5) -----------------------------------------
    "finance_overview": FINANCE_ROLES,
    "ledger_import": FINANCE_ROLES,
    "reports_finance": FINANCE_ROLES,
    "reports_finance_export": FINANCE_ROLES,
    "ledger_list": FINANCE_ROLES,
    "ledger_create": FINANCE_ROLES,
    "ledger_export": FINANCE_ROLES,
    "cashflow": FINANCE_ROLES,
    "payable_list": FINANCE_ROLES,
    "payable_mark_paid": FINANCE_ROLES,
    "receivable_list": FINANCE_ROLES,
    "receivable_mark_paid": FINANCE_ROLES,
    "receivable_remind": FINANCE_ROLES,
    "aging_data": FINANCE_ROLES,
    "payroll_list": FINANCE_ROLES,
    "payroll_process": FINANCE_ROLES,
    "employee_list": FINANCE_ROLES,
    "employee_create": FINANCE_ROLES,
    "employee_edit": FINANCE_ROLES,
    "budget_list": FINANCE_ROLES,
    "budget_edit": FINANCE_ROLES,
    "invoice_list": FINANCE_ROLES,
    "invoice_create": FINANCE_ROLES,
    "invoice_detail": FINANCE_ROLES,
    "invoice_send": FINANCE_ROLES,
    "invoice_void": FINANCE_ROLES,
    "invoice_print": FINANCE_ROLES,
    # -- Support (M + S staff; CUSTOMER only own portal/thread) ------------
    "ticket_list": SUPPORT_ROLES,
    "ticket_create": SUPPORT_ROLES,
    "ticket_export": SUPPORT_ROLES,
    "ticket_simulate": SUPPORT_ROLES,
    "ticket_status": SUPPORT_ROLES,
    "ticket_assign": SUPPORT_ROLES,
    "ticket_reply": SUPPORT_ROLES,
    "support_poll": SUPPORT_ROLES,
    # Customer portal (WP-3.11) — the external customer's own pages only.
    "portal_home": (CUSTOMER,),
    "portal_ticket_create": (CUSTOMER,),
    "portal_ticket_detail": (CUSTOMER,),
    "portal_offers": (CUSTOMER,),
    # Customer directory + 360 (WP-3.6): staff read, HR/support read-only.
    "customer_list": STAFF_ROLES,
    "customer_detail": STAFF_ROLES,
    "customer_export": STAFF_ROLES,
    "customer_import": FINANCE_ROLES,
    "reports_support": SUPPORT_ROLES,
    "reports_support_export": SUPPORT_ROLES,
    # Object-level ownership is enforced by the view/queryset; the router
    # only knows the role can open a thread at all.
    "ticket_detail": (MANAGER, SUPPORT, CUSTOMER),
    "my_tickets": (MANAGER, SUPPORT, CUSTOMER),
    # Token-gated public webhooks (anonymous passes through the middleware).
    "whatsapp_webhook": SUPPORT_ROLES,
    "messenger_webhook": SUPPORT_ROLES,
    # -- Sales pipeline (M + K; customer history read for support/HR) ------
    "pipeline": MARKETING_ROLES,
    "opportunity_create": MARKETING_ROLES,
    "opportunity_detail": MARKETING_ROLES,
    "opportunity_stage": MARKETING_ROLES,
    "opportunity_follow_up": MARKETING_ROLES,
    "sales_analytics": MARKETING_ROLES,
    "customer_history": STAFF_ROLES,
    "pipeline_import": FINANCE_ROLES,
    "reports_sales": MARKETING_ROLES,
    "reports_sales_export": MARKETING_ROLES,
    "loyal_customers": MARKETING_ROLES,
    "loyal_export": MARKETING_ROLES,
    # -- Automation & campaigns (M + K) -----------------------------------
    "campaign_list": MARKETING_ROLES,
    "campaign_create": MARKETING_ROLES,
    "campaign_edit": MARKETING_ROLES,
    "campaign_queue": MARKETING_ROLES,
    "segment_preview": STAFF_ROLES,
    "job_list": MARKETING_ROLES,
    "job_detail": MARKETING_ROLES,
    "log_list": MARKETING_ROLES,
    "log_export": MARKETING_ROLES,
    "rule_list": MARKETING_ROLES,
    "rule_toggle": MARKETING_ROLES,
    "festival_list": MARKETING_ROLES,
    "festival_suggest_campaign": MARKETING_ROLES,
    "festival_create": MARKETING_ROLES,
    "festival_edit": MARKETING_ROLES,
    "festival_delete": MARKETING_ROLES,
    "rule_create": MARKETING_ROLES,
    "rule_edit": MARKETING_ROLES,
    "rule_run": MARKETING_ROLES,
}


def allowed_roles(match):
    """Return the allow-list for a resolver match, or ``None`` when unmapped.

    Admin URLs share one namespace, so their (many) leaf names are handled by
    the ``admin:`` prefix instead of being listed individually.
    """
    view_name = getattr(match, "view_name", "") or ""
    if view_name.startswith("admin:"):
        return ADMIN_ROLES
    return ROLE_ROUTES.get(getattr(match, "url_name", None))


def role_allowed(role, match):
    """True when ``role`` may open ``match`` (unmapped routes pass through)."""
    roles = allowed_roles(match)
    return roles is None or str(role) in roles