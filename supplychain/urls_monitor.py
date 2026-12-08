"""Supply-chain monitor URLconf (WP-2.9).

Registers the existing ``order_monitor`` name from the W1 route map against the
real board view. No new URL names are introduced; the fragment/poll variants are
query parameters on this same route.
"""

from django.urls import path

from . import views_monitor

urlpatterns = [
    path("monitor/", views_monitor.order_monitor, name="order_monitor"),
]