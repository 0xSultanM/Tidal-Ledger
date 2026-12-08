"""Inventory CSV import shortcut (WP-4.3).

``/inventory/import/`` is the module-facing entry point for the shared engine;
the canonical flow still lives at ``/import/stock/``.  ``core.gating`` keeps the
existing ``stock_import`` name MANAGER-only, so this wrapper simply forwards to
the generic screen (HR_FINANCE imports stock through ``/import/stock/``).
"""

from core.gating import FINANCE_ROLES
from core.mixins import role_required
from core.views_import import import_type


@role_required(*FINANCE_ROLES)
def stock_import(request):
    """Render the generic stock importer at the inventory shortcut URL."""
    return import_type(request, "stock")