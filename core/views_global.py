"""Global views shared across apps.

``stub_page`` keeps the W1 route map honest: every page exists, requires a
login, renders inside the app shell, and shows the shared empty-state with a
route back to the dashboard. Later waves replace these views one by one.
"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


def stub_page(title, name=None, requires_login=True):
    """Build a placeholder view for a page that lands in a later package.

    The rendered page extends ``base.html`` (so the role-filtered nav, topbar
    and mobile layout are exercised from day one) and includes
    ``partials/_empty.html`` with a primary action. ``is_stub_page`` marks the
    function for the WP-1.10 empty-state coverage harness.
    """

    def view(request, *args, **kwargs):
        return render(
            request,
            "core/stub.html",
            {
                "page_title": title,
                "stub_title": title,
            },
        )

    view.is_stub_page = True
    if name:
        view.__name__ = name
    if requires_login:
        return login_required(view)
    return view


@login_required
def poll(request):
    """Global alert badge stub (unread tickets + low stock)."""
    return JsonResponse({"unread_tickets": 0, "low_stock": 0})