from django.urls import path

from . import views_tickets

urlpatterns = [
    # `/support/` (ticket_list) lives in urls_inbox.py (WP-3.5 unified inbox).
    path("new/", views_tickets.ticket_create, name="ticket_create"),
    path("export.csv", views_tickets.ticket_export, name="ticket_export"),
    path("simulate/", views_tickets.ticket_simulate, name="ticket_simulate"),
    path("<int:pk>/", views_tickets.ticket_detail, name="ticket_detail"),
    path("<int:pk>/reply/", views_tickets.ticket_reply, name="ticket_reply"),
    path("<int:pk>/status/", views_tickets.ticket_status, name="ticket_status"),
    path("<int:pk>/assign/", views_tickets.ticket_assign, name="ticket_assign"),
]