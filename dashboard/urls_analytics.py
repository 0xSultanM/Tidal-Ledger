"""Marketing analytics URL module (K1, WP-4.2). Mounted at the site root."""

from django.urls import path

from . import views_analytics

urlpatterns = [
    path(
        "marketing/analytics/",
        views_analytics.marketing_analytics,
        name="marketing_analytics",
    ),
]