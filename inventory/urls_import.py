"""Inventory import URL module (WP-4.3).

Mounted before ``urls_stock`` so the live engine wins over the W1 placeholder
while the URL name (``stock_import``) and path (``/inventory/import/``) stay
exactly as the route map declares them.
"""

from django.urls import path

from . import views_import

urlpatterns = [
    path("import/", views_import.stock_import, name="stock_import"),
]