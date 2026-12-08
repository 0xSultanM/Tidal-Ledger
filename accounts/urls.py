"""Accounts URLconf — includes feature URL modules only."""

from django.urls import include, path

app_name = "accounts"

urlpatterns = [
    path("", include("accounts.urls_auth")),
]