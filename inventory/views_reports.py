"""Reports feature (WP-2.11): needs-import list + movement history.

Both screens are read-only work lists that sit beside the WP-2.1 stock pages:

* :func:`stock_needs_import` — M4/FR 1.2. Starts from
  :func:`inventory.services.reorder_candidates` (quantity at or below the
  reorder level) and removes every item already covered by a ``PLACED`` /
  ``IN_TRANSIT`` / ``AT_CUSTOMS`` supply order line, so a manager never buys
  the same product twice. Per-row and multi-row actions deep-link into the
  existing ``supply/orders/new/?items=<ids>`` prefill.
* :func:`stock_movements` — the full ``StockMovement`` audit trail with
  search (SKU/name), user, reason, direction and date filters.

The printable stock report itself lives in ``views_stock`` (WP-2.1); this
module only owns the two new pages. All access is enforced centrally by
``core.gating.ROLE_ROUTES`` (MANAGER + HR_FINANCE).
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.utils.http import urlencode

from inventory.models import StockMovement
from inventory.services import reorder_candidates
from supplychain.models import OrderStatus, SupplierKind, SupplyOrderItem

PAGE_SIZE = 25

#: Statuses that already commit stock, so the product is "on its way".
OPEN_ORDER_STATUSES = (
    OrderStatus.PLACED,
    OrderStatus.IN_TRANSIT,
    OrderStatus.AT_CUSTOMS,
)


# ---------------------------------------------------------------------------
# Query-string helpers
# ---------------------------------------------------------------------------
def _clean(value):
    return (value or "").strip()


def _url_with(request, **overrides):
    """``?…`` preserving current filters except ``page``, with overrides."""
    params = {
        key: value for key, value in request.GET.items() if key != "page"
    }
    params.update(overrides)
    cleaned = {
        key: value for key, value in params.items() if value not in (None, "")
    }
    return "?" + urlencode(cleaned) if cleaned else "?"


def _querystring(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


# ---------------------------------------------------------------------------
# Needs-import list (M4 / FR 1.2)
# ---------------------------------------------------------------------------
def covered_stock_ids():
    """Stock ids already on a placed, in-transit or at-customs order line."""
    return SupplyOrderItem.objects.filter(
        stock_item__isnull=False,
        order__status__in=OPEN_ORDER_STATUSES,
    ).values("stock_item")


def needs_import_queryset():
    """Low/out-of-stock items with no open supply order covering them."""
    return (
        reorder_candidates()
        .select_related("supplier")
        .exclude(pk__in=covered_stock_ids())
    )


def _needs_filters(request):
    source = _clean(request.GET.get("source")).lower().replace("-", "_")
    if source in {"import", "international"}:
        source = "import"
    elif source in {"local", "local_vendor"}:
        source = "local"
    else:
        source = ""
    return {"q": _clean(request.GET.get("q")), "source": source}


def _filtered_needs(request):
    queryset = needs_import_queryset()
    filters = _needs_filters(request)
    if filters["q"]:
        queryset = queryset.filter(
            Q(name__icontains=filters["q"]) | Q(sku__icontains=filters["q"])
        )
    if filters["source"] == "import":
        queryset = queryset.filter(supplier__kind=SupplierKind.INTERNATIONAL)
    elif filters["source"] == "local":
        queryset = queryset.filter(supplier__kind=SupplierKind.LOCAL_VENDOR)
    return queryset, filters


def _needs_chips(request, filters):
    """Up to four chips: all / imports / local vendors."""
    return [
        {
            "label": "All shortfalls",
            "url": _url_with(request, source=""),
            "active": not filters["source"],
        },
        {
            "label": "Imports",
            "url": _url_with(request, source="import"),
            "active": filters["source"] == "import",
            "remove_url": _url_with(request, source=""),
        },
        {
            "label": "Local vendors",
            "url": _url_with(request, source="local"),
            "active": filters["source"] == "local",
            "remove_url": _url_with(request, source=""),
        },
    ]


@login_required
def stock_needs_import(request):
    """M4 — generated import list with per-row and bulk order prefill links."""
    queryset, filters = _filtered_needs(request)
    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    rows = list(page_obj.object_list)
    for item in rows:
        # Restock gap: top back up to the reorder level, and at least one unit
        # when the item sits exactly on its level (shortfall == 0).
        item.suggested_qty = max(item.shortfall, 1)

    create_order_url = reverse("supplychain:order_create")
    has_filters = bool(filters["q"] or filters["source"])

    return render(
        request,
        "inventory/stock_needs_import.html",
        {
            "page_title": "Needs importing",
            "page_obj": page_obj,
            "items": rows,
            "total_count": paginator.count,
            "query": filters["q"],
            "source_filter": filters["source"],
            "filter_chips": _needs_chips(request, filters),
            "filters_count": sum(bool(value) for value in filters.values()),
            "create_order_url": create_order_url,
            "querystring": _querystring(request),
            "empty_title": (
                "No shortfalls match these filters"
                if has_filters
                else "Nothing needs importing"
            ),
            "empty_message": (
                "Try a different search or clear the filter to see every shortfall."
                if has_filters
                else "Every product is above its reorder level or already on an open supply order."
            ),
            "empty_action_label": "Clear filters" if has_filters else "Back to stock list",
            "empty_action_url": (
                reverse("inventory:stock_needs_import")
                if has_filters
                else reverse("inventory:stock_list")
            ),
        },
    )


# ---------------------------------------------------------------------------
# Movement history
# ---------------------------------------------------------------------------
def _movement_filters(request):
    change = _clean(request.GET.get("change")).lower()
    if change not in {"in", "out"}:
        change = ""
    user_id = _clean(request.GET.get("user"))
    return {
        "q": _clean(request.GET.get("q")),
        "user": user_id if user_id.isdigit() else "",
        "reason": _clean(request.GET.get("reason")),
        "change": change,
        "date_from": _clean(request.GET.get("date_from")),
        "date_to": _clean(request.GET.get("date_to")),
    }


def _filtered_movements(request):
    queryset = StockMovement.objects.select_related("stock", "user")
    filters = _movement_filters(request)

    if filters["q"]:
        queryset = queryset.filter(
            Q(stock__name__icontains=filters["q"])
            | Q(stock__sku__icontains=filters["q"])
        )
    if filters["user"]:
        queryset = queryset.filter(user_id=filters["user"])
    if filters["reason"]:
        queryset = queryset.filter(reason__icontains=filters["reason"])
    if filters["change"] == "in":
        queryset = queryset.filter(change__gt=0)
    elif filters["change"] == "out":
        queryset = queryset.filter(change__lt=0)

    date_from = parse_date(filters["date_from"]) if filters["date_from"] else None
    date_to = parse_date(filters["date_to"]) if filters["date_to"] else None
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)

    return queryset, filters


def _movement_chips(request, filters):
    return [
        {
            "label": "All activity",
            "url": _url_with(
                request, change="", date_from="", date_to="", user="", reason=""
            ),
            "active": not (filters["change"] or filters["date_from"] or filters["user"] or filters["reason"]),
        },
        {
            "label": "Stock in",
            "url": _url_with(request, change="in"),
            "active": filters["change"] == "in",
            "remove_url": _url_with(request, change=""),
        },
        {
            "label": "Stock out",
            "url": _url_with(request, change="out"),
            "active": filters["change"] == "out",
            "remove_url": _url_with(request, change=""),
        },
    ]


@login_required
def stock_movements(request):
    """Full StockMovement audit trail with search and filters."""
    queryset, filters = _filtered_movements(request)
    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    users = (
        get_user_model()
        .objects.filter(stock_movements__isnull=False)
        .order_by("name", "email")
        .distinct()
    )
    active_count = sum(
        bool(filters[key])
        for key in ("q", "user", "reason", "change", "date_from", "date_to")
    )

    return render(
        request,
        "inventory/movement_history.html",
        {
            "page_title": "Movement history",
            "page_obj": page_obj,
            "movements": page_obj.object_list,
            "total_count": paginator.count,
            "query": filters["q"],
            "user_filter": filters["user"],
            "reason_filter": filters["reason"],
            "change_filter": filters["change"],
            "date_from": filters["date_from"],
            "date_to": filters["date_to"],
            "users": users,
            "filter_chips": _movement_chips(request, filters),
            "filters_count": active_count,
            "querystring": _querystring(request),
            "empty_title": (
                "No movements match these filters"
                if active_count
                else "No stock movements yet"
            ),
            "empty_message": (
                "Try a wider date range or clear the filters."
                if active_count
                else "Adjustments and import receipts will appear here as they happen."
            ),
            "empty_action_label": "Clear filters" if active_count else "Back to stock list",
            "empty_action_url": (
                reverse("inventory:stock_movements")
                if active_count
                else reverse("inventory:stock_list")
            ),
        },
    )