"""Core URLconf — only includes feature URL modules (01 §6, 03 §2.2).

``/reports/`` (M10) is mounted here because the hub belongs to no single
business app.  Each report keeps its own app namespace so reverses stay
``finance:reports_finance`` / ``sales:reports_sales`` /
``support:reports_support`` (WP-4.4).
"""

from django.urls import include, path

from .reports import reports_hub

app_name = "core"

urlpatterns = [
    path("", include("core.urls_global")),
    path("", include("core.urls_styleguide")),
    # Reports hub (WP-4.4). The three report screens are mounted at the project
    # root next to this path so each keeps its own app namespace (see
    # config/urls.py); the hub itself belongs to no single business app.
    path("reports/", reports_hub, name="reports_hub"),
    # Vercel Cron → POST/GET /worker/run/ (WP-5.1, 01 §2.5).
    path("", include("core.urls_worker")),
]
