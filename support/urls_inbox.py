"""Unified inbox URLs (WP-3.5).

Included *before* ``urls_tickets`` so the S1 inbox owns ``/support/`` while
keeping the frozen ``ticket_list`` URL name (nav + M1 route matrix).
"""

from django.urls import path

from . import views_inbox

urlpatterns = [
    path("", views_inbox.inbox, name="ticket_list"),
    path("poll.json", views_inbox.support_poll, name="support_poll"),
]