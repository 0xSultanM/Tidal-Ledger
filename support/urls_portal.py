"""Customer portal URL module — C1–C5 (WP-3.11, 02 §2.2).

Mounted at ``/c/`` by ``support/urls.py`` (inside the ``support`` namespace),
next to the staff routes under ``/support/``.  ``my_tickets`` keeps its W1
path ``/support/my/`` and is registered in ``support/urls.py`` directly, so
staff keep using it as "my queue".
"""

from django.urls import path

from . import views_portal

urlpatterns = [
    path("", views_portal.portal_home, name="portal_home"),
    path(
        "tickets/new/",
        views_portal.portal_ticket_create,
        name="portal_ticket_create",
    ),
    path(
        "tickets/<int:pk>/",
        views_portal.portal_ticket_detail,
        name="portal_ticket_detail",
    ),
    path("offers/", views_portal.portal_offers, name="portal_offers"),
]