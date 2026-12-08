"""Supply-chain import URL module (WP-4.3). Mounted at ``/supply/``."""

from django.urls import path

from . import views_import

urlpatterns = [
    path("import/", views_import.supplier_import, name="supplier_import"),
]