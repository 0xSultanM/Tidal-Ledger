"""Sales analytics URL module (WP-3.6). Mounted at ``/sales/``."""

from django.urls import path

from . import views_analytics

urlpatterns = [
    path(
        "customers/loyal/",
        views_analytics.loyal_customers,
        name="loyal_customers",
    ),
    path(
        "customers/loyal/export.csv",
        views_analytics.loyal_export,
        name="loyal_export",
    ),
]