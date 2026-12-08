"""Support import URL module (WP-4.3). Mounted under ``/support/``."""

from django.urls import path

from . import views_import

urlpatterns = [
    path("import/", views_import.customer_import, name="customer_import"),
]