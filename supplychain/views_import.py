"""Supply-chain CSV import shortcut (WP-4.3).

``/supply/import/`` opens the shared engine's supplier importer.  The URL name
is new in W13; the role gate is applied here because ``core.gating`` is frozen
this wave (the canonical ``/import/suppliers/`` route is already gated
MANAGER + HR_FINANCE).
"""

from core.gating import FINANCE_ROLES
from core.mixins import role_required
from core.views_import import import_type


@role_required(*FINANCE_ROLES)
def supplier_import(request):
    """Render the generic supplier importer at the supply-chain shortcut URL."""
    return import_type(request, "suppliers")