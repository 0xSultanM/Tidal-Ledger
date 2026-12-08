"""Sales import URL module (WP-4.3). Mounted at ``/sales/``."""

from django.urls import path

from . import views_import

urlpatterns = [
    path("import/", views_import.pipeline_import, name="pipeline_import"),
]