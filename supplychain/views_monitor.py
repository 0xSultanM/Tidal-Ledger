"""Supply-chain status board + HR data entry (WP-2.9, M8/H10, FR 1.3).

The board lives on the existing ``supplychain:order_monitor`` route. It shows
every shipment that is physically moving (``IN_TRANSIT`` / ``AT_CUSTOMS``) plus
local-vendor orders still waiting at ``PLACED``, filtered by track and region.

Reads go through the ``supplychain.services.track_*`` helpers so the monitor and
the supply-order list can never disagree about what "incoming" means.

HR/Finance and Managers update a status from the row itself. The POST handler
reuses the order-detail transition map (``views_orders.allowed_next_statuses``)
and routes ``DELIVERED`` through ``services.receive_order`` so stock and the
purchase ledger are applied exactly once.

Auto-refresh: the template uses the shared ``data-poll`` helper from
``static/js/app.js`` against this same URL with ``?fragment=1&sync=1`` (plain
count text every 5 s). ``?fragment=1`` alone renders the board partial and is
the hook a future HTML-swapping poller would use; no new URL name is added.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from supplychain.models import OrderKind, OrderStatus, SupplyOrder
from supplychain.services import (
    receive_order,
    track_area_order,
    track_incoming,
    track_pending,
)
from supplychain.views_orders import allowed_next_statuses

TRACKS = ("incoming", "pending", "area")
TRACK_LABELS = {
    "incoming": "Incoming",
    "pending": "Pending",
    "area": "By area",
}
#: The three delivery regions named by the requirements (01 §6.4 / 02 M8).
REGIONS = ("Dhaka", "Chattogram", "Sylhet")
#: A monitor only cares about live orders; delivered/cancelled leave the board.
CLOSED_STATUSES = (OrderStatus.DELIVERED, OrderStatus.CANCELLED)
#: Longest free-text note accepted on the inline update form.
NOTE_LIMIT = 140


# ---------------------------------------------------------------------------
# Query-string helpers
# ---------------------------------------------------------------------------
def _track(request):
    value = (request.GET.get("track") or "incoming").strip().lower()
    return value if value in TRACKS else "incoming"


def _region(request):
    return (request.GET.get("region") or "").strip()[:40]


def _posted_track(request):
    value = (request.POST.get("track") or "incoming").strip().lower()
    return value if value in TRACKS else "incoming"


def _posted_region(request):
    return (request.POST.get("region") or "").strip()[:40]


def _monitor_url(**params):
    """Same-route URL with only non-empty, known query parameters."""
    cleaned = {key: value for key, value in params.items() if value}
    # ``incoming`` is the default track, so leave it out of canonical URLs.
    if cleaned.get("track") == "incoming":
        cleaned.pop("track")
    url = reverse("supplychain:order_monitor")
    return f"{url}?{urlencode(cleaned)}" if cleaned else url


# ---------------------------------------------------------------------------
# Track querysets (thin wrappers over supplychain.services)
# ---------------------------------------------------------------------------
def _incoming(region=""):
    return track_incoming(region=region or None)


def _local_placed(region=""):
    queryset = track_pending().filter(kind=OrderKind.LOCAL_VENDOR)
    if region:
        queryset = queryset.filter(region__iexact=region)
    return queryset


def _pending(region=""):
    queryset = track_pending()
    if region:
        queryset = queryset.filter(region__iexact=region)
    return queryset


def _area(region=""):
    """Live orders delivering to ``region``; all regions when none is picked."""
    if region:
        return track_area_order(region).exclude(status__in=CLOSED_STATUSES)
    return SupplyOrder.objects.exclude(region="").exclude(
        status__in=CLOSED_STATUSES
    )


def _board_queryset(track, region):
    if track == "pending":
        return _pending(region)
    if track == "area":
        return _area(region)
    # The board's default "incoming" track: on the water + clearing customs,
    # plus local-vendor orders the shop is still waiting for.
    return _incoming(region) | _local_placed(region)


# ---------------------------------------------------------------------------
# Presentation helpers
# ---------------------------------------------------------------------------
def _regions():
    """The three named regions first, then any extra stored values."""
    canonical = list(REGIONS)
    seen = {value.lower() for value in canonical}
    stored = (
        SupplyOrder.objects.exclude(region="")
        .values_list("region", flat=True)
        .distinct()
    )
    extras = sorted(
        {value for value in stored if value.lower() not in seen},
        key=str.lower,
    )
    return canonical + extras


def _decorate(orders, today):
    """Attach overdue/remaining days and legal next statuses to each order."""
    for order in orders:
        overdue = 0
        remaining = None
        if order.expected_date:
            delta = (order.expected_date - today).days
            if delta < 0:
                overdue = -delta
            else:
                remaining = delta
        order.days_overdue = overdue
        order.days_remaining = remaining
        order.next_statuses = [
            {"value": value, "label": OrderStatus(value).label}
            for value in allowed_next_statuses(order)
        ]
    return orders


def _summary_text(orders, updated_at):
    """Live one-line count strip; text-only so the 5 s helper can set it."""
    in_transit = sum(1 for order in orders if order.status == OrderStatus.IN_TRANSIT)
    at_customs = sum(1 for order in orders if order.status == OrderStatus.AT_CUSTOMS)
    placed = sum(1 for order in orders if order.status == OrderStatus.PLACED)
    overdue = sum(1 for order in orders if order.days_overdue)
    return (
        f"{in_transit} in transit · {at_customs} at customs · "
        f"{placed} placed · {overdue} overdue · "
        f"updated {updated_at:%H:%M:%S}"
    )


def _tabs(track, region, counts):
    tabs = []
    for key in TRACKS:
        tabs.append(
            {
                "key": key,
                "label": TRACK_LABELS[key],
                "count": counts[key],
                "url": _monitor_url(track=key, region=region),
                "active": key == track,
            }
        )
    return tabs


def _context(request, track, region):
    today = timezone.localdate()
    orders = list(
        _board_queryset(track, region)
        .select_related("supplier")
        .order_by("-order_date", "-id")
    )
    _decorate(orders, today)
    updated_at = timezone.localtime()

    counts = {
        key: _board_queryset(key, region).count()
        for key in TRACKS
    }

    return {
        "page_title": "Supply monitor",
        "track": track,
        "region": region,
        "regions": _regions(),
        "orders": orders,
        "total_count": len(orders),
        "tabs": _tabs(track, region, counts),
        "sync_text": _summary_text(orders, updated_at),
        "updated_at": updated_at,
        "today": today,
        # Poll the same route: text every 5 s; the HTML fragment stays available
        # for a full-board swap without inventing a URL name.
        "poll_url": _monitor_url(
            fragment="1", sync="1", track=track, region=region
        ),
        "fragment_url": _monitor_url(fragment="1", track=track, region=region),
        "clear_region_url": _monitor_url(track=track),
    }


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
@login_required
def order_monitor(request):
    """M8 + H10 — live status board with inline HR status updates."""
    if request.method == "POST":
        return _update_order(request)

    track = _track(request)
    region = _region(request)
    context = _context(request, track, region)

    if request.GET.get("fragment") == "1":
        if request.GET.get("sync") == "1":
            return HttpResponse(
                context["sync_text"],
                content_type="text/plain; charset=utf-8",
            )
        return render(request, "supplychain/monitor_board.html", context)

    return render(request, "supplychain/monitor.html", context)


def _update_order(request):
    """Apply one legal status transition, then redirect back to the board."""
    redirect_url = _monitor_url(
        track=_posted_track(request), region=_posted_region(request)
    )
    order = (
        SupplyOrder.objects.select_related("supplier")
        .filter(pk=request.POST.get("order"))
        .first()
    )
    if order is None:
        messages.error(request, "That supply order no longer exists.")
        return redirect(redirect_url)

    target = (request.POST.get("status") or "").strip()
    note = (request.POST.get("note") or "").strip()[:NOTE_LIMIT]

    if target not in allowed_next_statuses(order):
        messages.error(
            request,
            f"“{target or 'That status'}” is not a legal next step for "
            f"{order.reference}.",
        )
        return redirect(redirect_url)

    if target == OrderStatus.DELIVERED:
        try:
            receive_order(order.pk, user=request.user)
        except ValidationError as exc:
            messages.error(
                request,
                exc.messages[0] if exc.messages else str(exc),
            )
            return redirect(redirect_url)
        message = f"{order.reference} received — stock and ledger updated."
    else:
        order.status = target
        order.save(update_fields=["status", "updated_at"])
        message = f"{order.reference} marked {order.get_status_display()}."

    if note:
        # SupplyOrder has no note column (schema frozen in M1), so the note is
        # carried in the confirmation toast instead of being persisted.
        message = f"{message} Note: {note}"
    messages.success(request, message)
    return redirect(redirect_url)