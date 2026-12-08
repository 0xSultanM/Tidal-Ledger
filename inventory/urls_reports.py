"""Report-feature URLconf (WP-2.11) — included by ``inventory/urls.py``."""

from django.urls import path

from . import views_reports

urlpatterns = [
    path(
        "needs-import/",
        views_reports.stock_needs_import,
        name="stock_needs_import",
    ),
    path(
        "movements/",
        views_reports.stock_movements,
        name="stock_movements",
    ),
]