"""Sales CSV import shortcut (WP-4.3).

``/sales/import/`` opens the shared engine's pipeline importer.  New URL name
in W13; the role gate lives here because ``core.gating`` is frozen this wave.
"""

from core.gating import FINANCE_ROLES
from core.mixins import role_required
from core.views_import import import_type


@role_required(*FINANCE_ROLES)
def pipeline_import(request):
    """Render the generic pipeline importer at the sales shortcut URL."""
    return import_type(request, "pipeline")