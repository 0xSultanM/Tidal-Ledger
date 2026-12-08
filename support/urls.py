"""Support URLconf — includes feature URL modules only.

Mounted at the project root so the customer portal can live at ``/c/`` while
every staff route keeps its ``/support/`` prefix (both stay inside the
``support`` namespace, so ``reverse("support:my_tickets")`` is unchanged).
"""

from django.urls import include, path

from . import views_tickets

app_name = "support"

urlpatterns = [
    # Ingest is included first so its real `/simulate/` view wins over the W1
    # stub with the same leaf name in urls_tickets (WP-3.3).
    path("support/", include("support.urls_ingest")),
    # The unified inbox owns `/support/`; it is included before urls_tickets
    # so the S1 view (not views_tickets.ticket_list) wins at the same path.
    path("support/", include("support.urls_inbox")),
    path("support/", include("support.urls_import")),
    path("support/", include("support.urls_tickets")),
    # CUSTOMER's own list keeps its W1 path/name; staff also use it as queue.
    path("support/my/", views_tickets.my_tickets, name="my_tickets"),
    # Customer portal (C1–C5) — WP-3.11.
    path("c/", include("support.urls_portal")),
    path("support/", include("support.urls_customers")),
    # Client-satisfaction report (WP-4.4) at /support/reports/.
    path("support/reports/", include("support.urls_reports")),
]