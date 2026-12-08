"""Styleguide route (WP-0.3) — 02 §4 living component library."""

from django.urls import path

from . import views

urlpatterns = [
    path("styleguide/", views.styleguide, name="styleguide"),
]