"""Sales URLconf — includes feature URL modules only."""

from django.urls import include, path

app_name = "sales"

urlpatterns = [
    path("", include("sales.urls_pipeline")),
    path("", include("sales.urls_import")),
    path("", include("sales.urls_analytics")),
    # Sales & inventory report (WP-4.4) at /sales/reports/.
    path("reports/", include("sales.urls_reports")),
]