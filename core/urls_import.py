"""CSV import routes (G5, 01 §2.9). Mounted at ``/import/`` by urls_global."""

from django.urls import path

from . import views_import

urlpatterns = [
    path(
        "<slug:type_key>/",
        views_import.import_type,
        name="import_type",
    ),
]