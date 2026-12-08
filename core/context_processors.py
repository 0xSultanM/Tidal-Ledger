"""Template context shared by every page (registered in config/settings.py).

``nav`` resolves the current user's role once and exposes:

* ``nav_groups``   – role-filtered sidebar groups (``[{"label", "items"}]``),
                     empty for anonymous users and empty roles.
* ``bottom_nav``   – up to four primary mobile slots for the role; the
                     template appends the fifth "More" slot.
* ``current_role`` – the raw ``Role`` value (``None`` when signed out) so
                     templates can add role-aware visibility hooks.
* ``page_title``   – topbar title: the matching nav label, else a readable
                     fallback derived from the resolved URL name.
"""

from .nav import NAV_ITEMS, NAV_GROUP_LABELS, ROLE_BOTTOM_NAV, grouped_nav


def _page_title(request, role):
    """Best-effort topbar title from the resolved view name."""
    match = getattr(request, "resolver_match", None)
    view_name = getattr(match, "view_name", "") or ""
    for item in NAV_ITEMS.get(role or "", []):
        if item["url_name"] == view_name:
            return item["label"]
    if view_name:
        leaf = view_name.rsplit(":", 1)[-1]
        return leaf.replace("_", " ").title()
    return "Dashboard"


def nav(request):
    """Return role-filtered navigation for ``base.html`` and its partials."""
    user = getattr(request, "user", None)
    role = None
    groups = []
    bottom_items = []
    role_label = ""
    page_title = "Dashboard"

    if user is not None and user.is_authenticated:
        role = getattr(user, "role", None)
        groups = grouped_nav(role)
        bottom_items = list(ROLE_BOTTOM_NAV.get(role, []))
        role_label = user.get_role_display() if hasattr(user, "get_role_display") else ""
        page_title = _page_title(request, role)

    return {
        "nav_groups": groups,
        "bottom_nav": bottom_items,
        "current_role": role,
        "current_role_label": role_label,
        "page_title": page_title,
    }