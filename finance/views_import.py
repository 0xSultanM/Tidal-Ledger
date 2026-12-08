"""Finance CSV import shortcut (WP-4.3).

``/finance/import/`` opens the shared engine's ledger importer.  New URL name in
W13; the role gate lives here because ``core.gating`` is frozen this wave.
"""

from core.gating import FINANCE_ROLES
from core.mixins import role_required
from core.views_import import import_type


@role_required(*FINANCE_ROLES)
def ledger_import(request):
    """Render the generic ledger importer at the finance shortcut URL."""
    return import_type(request, "ledger")