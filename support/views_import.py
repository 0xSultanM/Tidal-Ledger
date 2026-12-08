"""Support (CRM) CSV import shortcut (WP-4.3).

``/support/import/`` opens the shared engine's customer importer.  New URL name
in W13; the role gate lives here because ``core.gating`` is frozen this wave.
"""

from core.gating import FINANCE_ROLES
from core.mixins import role_required
from core.views_import import import_type


@role_required(*FINANCE_ROLES)
def customer_import(request):
    """Render the generic customer importer at the support shortcut URL."""
    return import_type(request, "customers")