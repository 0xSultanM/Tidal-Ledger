"""Inventory URLconf — includes feature URL modules only."""

from django.urls import include, path

app_name = "inventory"

urlpatterns = [
    path("", include("inventory.urls_reports")),
    # WP-4.3: the live engine mounts `/inventory/import/` before the W1
    # placeholder in urls_stock, keeping the `stock_import` URL name.
    path("", include("inventory.urls_import")),
    path("", include("inventory.urls_stock")),
]