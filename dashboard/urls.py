"""Dashboard URLconf — home (root) + JSON API."""

from django.urls import include, path

app_name = "dashboard"

urlpatterns = [
    path("", include("dashboard.urls_home")),
    path("", include("dashboard.urls_analytics")),
    path("", include("dashboard.urls_api")),
]