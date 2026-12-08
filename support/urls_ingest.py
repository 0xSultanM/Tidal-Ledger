from django.urls import path

from . import views_ingest

urlpatterns = [
    path("webhook/whatsapp/", views_ingest.whatsapp_webhook, name="whatsapp_webhook"),
    path("webhook/messenger/", views_ingest.messenger_webhook, name="messenger_webhook"),
    # Demo form for WP-3.3; intentionally declared here (and included before
    # urls_tickets) so it replaces the W1 stub while both share the single
    # `ticket_simulate` role-matrix entry.
    path("simulate/", views_ingest.ticket_simulate, name="ticket_simulate"),
]