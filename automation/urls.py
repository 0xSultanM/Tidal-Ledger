"""Automation URLconf — includes feature URL modules only."""

from django.urls import include, path

app_name = "automation"

urlpatterns = [
    path("", include("automation.urls_campaigns")),
    path("", include("automation.urls_jobs")),
    path("", include("automation.urls_log")),
    path("", include("automation.urls_rules")),
    path("", include("automation.urls_festivals")),
]