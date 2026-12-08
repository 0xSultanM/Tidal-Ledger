"""Finance import URL module (WP-4.3). Mounted at ``/finance/``."""

from django.urls import path

from . import views_import

urlpatterns = [
    path("import/", views_import.ledger_import, name="ledger_import"),
]