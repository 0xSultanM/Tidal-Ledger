"""Server-side navigation registry (02 §2.4).

This module is the *only* place nav items are declared: the context processor
(``core.context_processors.nav``) filters by ``request.user.role`` before the
templates see anything, so a role never receives a link it cannot open
(NFR 3.1–3.4).  Hidden is not the defence — ``core.gating`` enforces the same
matrix on direct URL visits.

Item shape (stable)::

    {"label": "Stock list", "url_name": "inventory:stock_list",
     "icon": "box", "group": "Inventory & Supply"}

``url_name`` must resolve through ``{% url %}``; ``icon`` maps to a symbol in
``templates/partials/_nav.html`` (``#i-<icon>``), falling back to ``grid``.

Coverage note (WP-1.5): the UX spec lists Customers (M/S/K) and Team & Security
(M) screens, but no routable URL exists for them yet (``/customers/``,
``/settings/team/`` are not in the W1 route map).  Every rendered link must
resolve, so those groups are omitted rather than pointed at a placeholder.
Manager's Invoices group is folded into "Finance & Invoices" to keep the
sidebar at the hard limit of seven groups.
"""

# ---------------------------------------------------------------------------
# Sidebar registry — one list per role, rendered in order (02 §2.4)
# ---------------------------------------------------------------------------
NAV_ITEMS = {
    "MANAGER": [
        {
            "label": "Dashboard",
            "url_name": "dashboard:home_view",
            "icon": "grid",
            "group": "Dashboard",
        },
        # Inventory & Supply (M full CRUD, 01 §5)
        {
            "label": "Stock list",
            "url_name": "inventory:stock_list",
            "icon": "box",
            "group": "Inventory & Supply",
        },
        {
            "label": "Supply orders",
            "url_name": "supplychain:order_list",
            "icon": "truck",
            "group": "Inventory & Supply",
        },
        {
            "label": "Supply monitor",
            "url_name": "supplychain:order_monitor",
            "icon": "truck",
            "group": "Inventory & Supply",
        },
        {
            "label": "Suppliers",
            "url_name": "supplychain:supplier_list",
            "icon": "users",
            "group": "Inventory & Supply",
        },
        # Finance + Invoices (02 §2.4 lists them separately; merged for the
        # seven-group cap)
        {
            "label": "Funds overview",
            "url_name": "finance:finance_overview",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Ledger",
            "url_name": "finance:ledger_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Payables",
            "url_name": "finance:payable_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Receivables",
            "url_name": "finance:receivable_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Payroll",
            "url_name": "finance:payroll_list",
            "icon": "users",
            "group": "Finance & Invoices",
        },
        {
            "label": "Budgets",
            "url_name": "finance:budget_list",
            "icon": "chart",
            "group": "Finance & Invoices",
        },
        {
            "label": "Invoices",
            "url_name": "finance:invoice_list",
            "icon": "receipt",
            "group": "Finance & Invoices",
        },
        {
            "label": "New invoice",
            "url_name": "finance:invoice_create",
            "icon": "plus",
            "group": "Finance & Invoices",
        },
        # Reports
        {
            "label": "Sales analytics",
            "url_name": "dashboard:marketing_analytics",
            "icon": "chart",
            "group": "Reports",
        },
        {
            "label": "Stock report",
            "url_name": "inventory:stock_report",
            "icon": "chart",
            "group": "Reports",
        },
        # Tickets (01 §5 grants managers the queue; 02 §2.4 does not list it)
        {
            "label": "Ticket inbox",
            "url_name": "support:ticket_list",
            "icon": "ticket",
            "group": "Tickets",
        },
        # Pipeline
        {
            "label": "Sales pipeline",
            "url_name": "sales:pipeline",
            "icon": "funnel",
            "group": "Pipeline",
        },
        # Team & Security — only the profile/security screen exists today
        {
            "label": "Profile & security",
            "url_name": "accounts:profile_edit",
            "icon": "shield",
            "group": "Team & Security",
        },
    ],
    "HR_FINANCE": [
        {
            "label": "Dashboard",
            "url_name": "dashboard:home_view",
            "icon": "grid",
            "group": "Dashboard",
        },
        # NFR 3.4: read + update supply data (02 §2.4 footnote 1)
        {
            "label": "Stock list",
            "url_name": "inventory:stock_list",
            "icon": "box",
            "group": "Inventory & Supply",
        },
        {
            "label": "Supply orders",
            "url_name": "supplychain:order_list",
            "icon": "truck",
            "group": "Inventory & Supply",
        },
        {
            "label": "Supply monitor",
            "url_name": "supplychain:order_monitor",
            "icon": "truck",
            "group": "Inventory & Supply",
        },
        {
            "label": "Suppliers",
            "url_name": "supplychain:supplier_list",
            "icon": "users",
            "group": "Inventory & Supply",
        },
        # Finance + Invoices
        {
            "label": "Funds overview",
            "url_name": "finance:finance_overview",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Ledger",
            "url_name": "finance:ledger_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "New ledger entry",
            "url_name": "finance:ledger_create",
            "icon": "plus",
            "group": "Finance & Invoices",
        },
        {
            "label": "Payables",
            "url_name": "finance:payable_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Receivables",
            "url_name": "finance:receivable_list",
            "icon": "wallet",
            "group": "Finance & Invoices",
        },
        {
            "label": "Payroll",
            "url_name": "finance:payroll_list",
            "icon": "users",
            "group": "Finance & Invoices",
        },
        {
            "label": "Budgets",
            "url_name": "finance:budget_list",
            "icon": "chart",
            "group": "Finance & Invoices",
        },
        {
            "label": "Invoices",
            "url_name": "finance:invoice_list",
            "icon": "receipt",
            "group": "Finance & Invoices",
        },
        {
            "label": "New invoice",
            "url_name": "finance:invoice_create",
            "icon": "plus",
            "group": "Finance & Invoices",
        },
        # Reports
        {
            "label": "Stock report",
            "url_name": "inventory:stock_report",
            "icon": "chart",
            "group": "Reports",
        },
        {
            "label": "Ledger CSV",
            "url_name": "finance:ledger_export",
            "icon": "chart",
            "group": "Reports",
        },
    ],
    "SUPPORT": [
        {
            "label": "Dashboard",
            "url_name": "dashboard:home_view",
            "icon": "grid",
            "group": "Dashboard",
        },
        {
            "label": "Ticket inbox",
            "url_name": "support:ticket_list",
            "icon": "ticket",
            "group": "Tickets",
        },
        {
            "label": "New ticket",
            "url_name": "support:ticket_create",
            "icon": "plus",
            "group": "Tickets",
        },
        {
            "label": "Simulate intake",
            "url_name": "support:ticket_simulate",
            "icon": "megaphone",
            "group": "Tickets",
        },
    ],
    "MARKETING": [
        {
            "label": "Dashboard",
            "url_name": "dashboard:home_view",
            "icon": "grid",
            "group": "Dashboard",
        },
        {
            "label": "Sales analytics",
            "url_name": "dashboard:marketing_analytics",
            "icon": "chart",
            "group": "Reports",
        },
        {
            "label": "Sales pipeline",
            "url_name": "sales:pipeline",
            "icon": "funnel",
            "group": "Pipeline",
        },
        {
            "label": "New opportunity",
            "url_name": "sales:opportunity_create",
            "icon": "plus",
            "group": "Pipeline",
        },
        {
            "label": "Campaigns",
            "url_name": "automation:campaign_list",
            "icon": "megaphone",
            "group": "Campaigns & Automation",
        },
        {
            "label": "Festival calendar",
            "url_name": "automation:festival_list",
            "icon": "calendar",
            "group": "Campaigns & Automation",
        },
        {
            "label": "Automation rules",
            "url_name": "automation:rule_list",
            "icon": "settings",
            "group": "Campaigns & Automation",
        },
    ],
    # Customer portal: only links that exist today (WP-1.5 brief, WP-3.11).
    "CUSTOMER": [
        {
            "label": "Portal home",
            "url_name": "support:portal_home",
            "icon": "grid",
            "group": "Dashboard",
        },
        {
            "label": "My tickets",
            "url_name": "support:my_tickets",
            "icon": "ticket",
            "group": "Tickets",
        },
        {
            "label": "New ticket",
            "url_name": "support:portal_ticket_create",
            "icon": "plus",
            "group": "Tickets",
        },
        {
            "label": "Offers",
            "url_name": "support:portal_offers",
            "icon": "megaphone",
            "group": "Offers",
        },
        {
            "label": "Settings",
            "url_name": "accounts:profile_edit",
            "icon": "settings",
            "group": "Account",
        },
    ],
}

# Sidebar group headings in render order (kept for templates/introspection;
# the context processor preserves each role's first-seen order).
NAV_GROUP_LABELS = (
    "Dashboard",
    "Inventory & Supply",
    "Finance & Invoices",
    "Reports",
    "Tickets",
    "Pipeline",
    "Campaigns & Automation",
    "Team & Security",
    "Account",
)

# Mobile bottom bar: at most four primary slots; `_bottom_nav.html` appends the
# fifth "More" slot (02 §2.1: max 5 items, thumb zone).
ROLE_BOTTOM_NAV = {
    "MANAGER": [
        {"label": "Home", "url_name": "dashboard:home_view", "icon": "grid"},
        {"label": "Stock", "url_name": "inventory:stock_list", "icon": "box"},
        {"label": "Supply", "url_name": "supplychain:order_list", "icon": "truck"},
        {"label": "Inbox", "url_name": "support:ticket_list", "icon": "ticket"},
    ],
    "HR_FINANCE": [
        {"label": "Home", "url_name": "dashboard:home_view", "icon": "grid"},
        {"label": "Finance", "url_name": "finance:finance_overview", "icon": "wallet"},
        {"label": "Invoices", "url_name": "finance:invoice_list", "icon": "receipt"},
        {"label": "Payroll", "url_name": "finance:payroll_list", "icon": "users"},
    ],
    "SUPPORT": [
        {"label": "Home", "url_name": "dashboard:home_view", "icon": "grid"},
        {"label": "Inbox", "url_name": "support:ticket_list", "icon": "ticket"},
        {"label": "New", "url_name": "support:ticket_create", "icon": "plus"},
        {"label": "My queue", "url_name": "support:my_tickets", "icon": "user"},
    ],
    "MARKETING": [
        {"label": "Home", "url_name": "dashboard:home_view", "icon": "grid"},
        {"label": "Pipeline", "url_name": "sales:pipeline", "icon": "funnel"},
        {"label": "Campaigns", "url_name": "automation:campaign_list", "icon": "megaphone"},
        {"label": "Calendar", "url_name": "automation:festival_list", "icon": "calendar"},
    ],
    "CUSTOMER": [
        {"label": "Home", "url_name": "support:portal_home", "icon": "grid"},
        {"label": "My tickets", "url_name": "support:my_tickets", "icon": "ticket"},
        {"label": "New ticket", "url_name": "support:portal_ticket_create", "icon": "plus"},
        {"label": "Offers", "url_name": "support:portal_offers", "icon": "megaphone"},
    ],
}


def grouped_nav(role):
    """Return ``[{"label", "items"}]`` for ``role`` preserving item order."""
    groups = []
    index = {}
    for item in NAV_ITEMS.get(str(role), []):
        label = item.get("group") or "Main"
        if label not in index:
            index[label] = {"label": label, "items": []}
            groups.append(index[label])
        index[label]["items"].append(item)
    return groups