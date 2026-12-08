"""Root URLconf for the B2B CRM + ERP project (route map: 01 §6).

Each app's ``urls.py`` includes its own ``urls_<feature>.py`` modules; this
file only mounts those app URLconfs at their prefixes.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("core.urls")),
    path("", include("dashboard.urls")),
    path("inventory/", include("inventory.urls")),
    path("supply/", include("supplychain.urls")),
    path("finance/", include("finance.urls")),
    # The support URLconf mounts its own ``/support/`` staff routes and the
    # ``/c/`` customer portal (WP-3.11) inside one namespace.
    path("", include("support.urls")),
    path("sales/", include("sales.urls")),
    path("automation/", include("automation.urls")),
]