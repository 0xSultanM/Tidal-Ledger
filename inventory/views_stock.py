"""Inventory screens M1/M2/M3 (01 §6.3, 02 §2.2).

Routes and URL names are fixed by the W1 route map — this module only fills in
the implementations:

* ``stock_list``    — search + StockStatus/location/import-vs-local filters,
                      pagination (25/page), low-stock row emphasis, CSV export.
* ``stock_detail``  — master fields, supplier link, movement history, adjust form.
* ``stock_create``  — new product; opening quantity goes through the service.
* ``stock_adjust``  — POST-only signed delta; the *only* write path and it calls
                      ``inventory.services.update_stock`` (never the model).
* ``stock_export``  — streaming CSV using the exact same filters as the list.
* ``stock_report``  — printable stock-by-location report with totals.
* ``stock_import``  — placeholder that points at the shared import engine.

Role access is enforced by ``core.middleware.RoleRouteMiddleware`` via
``core.gating.ROLE_ROUTES``; ``login_required`` keeps anonymous visitors on the
normal ``/login/?next=…`` path.
"""

import csv
from collections import OrderedDict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode

from inventory.forms import StockAdjustForm, StockItemForm
from inventory.models import StockItem, StockStatus
from inventory.services import update_stock
from supplychain.models import SupplierKind

PAGE_SIZE = 25
UNASSIGNED_LOCATION = "Unassigned"


# ---------------------------------------------------------------------------
# Query-string helpers
# ---------------------------------------------------------------------------
def _normalise_source(request):
    """Map the import-vs-local filter to ``import`` / ``local`` / ``""``.

    ``source`` is the primary parameter; ``supplier_kind`` and ``kind`` are
    accepted as aliases so deep links written by other screens keep working.
    """
    raw = (
        request.GET.get("source")
        or request.GET.get("supplier_kind")
        or request.GET.get("kind")
        or ""
    ).strip()
    value = raw.lower().replace("-", "_")
    if value in {"import", "international", "international_import"}:
        return "import"
    if value in {"local", "local_vendor"}:
        return "local"
    return ""


def _active_filters(request):
    return {
        "q": (request.GET.get("q") or "").strip(),
        "status": (request.GET.get("status") or "").strip(),
        "location": (request.GET.get("location") or "").strip(),
        "source": _normalise_source(request),
    }


def _filtered_stock(request):
    """Apply the list filters — shared by the page and the CSV export."""
    qs = StockItem.objects.select_related("supplier")
    filters = _active_filters(request)

    if filters["q"]:
        qs = qs.filter(
            Q(name__icontains=filters["q"]) | Q(sku__icontains=filters["q"])
        )
    if filters["status"] in StockStatus.values:
        qs = qs.filter(status=filters["status"])
    if filters["location"]:
        qs = qs.filter(location__icontains=filters["location"])
    if filters["source"] == "import":
        qs = qs.filter(supplier__kind=SupplierKind.INTERNATIONAL)
    elif filters["source"] == "local":
        qs = qs.filter(supplier__kind=SupplierKind.LOCAL_VENDOR)
    return qs, filters


def _url_with(request, **overrides):
    """Return ``?…`` preserving the current filters, with ``overrides`` applied."""
    params = {
        key: value
        for key, value in request.GET.items()
        if key not in {"page"}
    }
    params.update(overrides)
    cleaned = {key: value for key, value in params.items() if value not in (None, "")}
    return "?" + urlencode(cleaned) if cleaned else "?"


def _querystring(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _filter_chips(request, filters):
    """The four list chips from 02 §4.2 (search/location stay in the form)."""
    any_filter = bool(filters["status"] or filters["location"] or filters["source"])
    chip_data = [
        {
            "label": "All stock",
            "url": _url_with(request, status="", source="", supplier_kind="", kind="", location=""),
            "active": not any_filter,
        },
        {
            "label": "Low stock",
            "url": _url_with(request, status=StockStatus.LOW_STOCK),
            "active": filters["status"] == StockStatus.LOW_STOCK,
            "remove_url": _url_with(request, status=""),
        },
        {
            "label": "Out of stock",
            "url": _url_with(request, status=StockStatus.OUT_OF_STOCK),
            "active": filters["status"] == StockStatus.OUT_OF_STOCK,
            "remove_url": _url_with(request, status=""),
        },
        {
            "label": "Imports",
            "url": _url_with(request, source="import", supplier_kind="", kind=""),
            "active": filters["source"] == "import",
            "remove_url": _url_with(request, source="", supplier_kind="", kind=""),
        },
    ]
    return chip_data, sum(
        bool(filters[key]) for key in ("status", "location", "source")
    )


def _export_url(request):
    params = {
        key: value
        for key, value in request.GET.items()
        if key != "page" and value
    }
    url = reverse("inventory:stock_export")
    return f"{url}?{urlencode(params)}" if params else url


# ---------------------------------------------------------------------------
# Stock list
# ---------------------------------------------------------------------------
@login_required
def stock_list(request):
    """M1 — searchable, filterable stock table with mobile card reflow."""
    queryset, filters = _filtered_stock(request)
    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    chips, filters_count = _filter_chips(request, filters)

    has_filters = bool(filters["q"] or filters["location"] or filters["status"] or filters["source"])
    if has_filters:
        empty_title = "No stock matches these filters"
        empty_message = "Try a different search or clear the filters to see every product."
        empty_action_label = "Clear filters"
        empty_action_url = reverse("inventory:stock_list")
    else:
        empty_title = "No stock items yet"
        empty_message = "Add the first product to start tracking quantity and movements."
        empty_action_label = "New product" if request.user.role == "MANAGER" else ""
        empty_action_url = (
            reverse("inventory:stock_create")
            if request.user.role == "MANAGER"
            else ""
        )

    context = {
        "page_title": "Stock list",
        "page_obj": page_obj,
        "items": page_obj.object_list,
        "total_count": paginator.count,
        "query": filters["q"],
        "status_filter": filters["status"],
        "location_filter": filters["location"],
        "source_filter": filters["source"],
        "status_choices": StockStatus.choices,
        "filter_chips": chips,
        "filters_count": filters_count,
        "export_url": _export_url(request),
        "querystring": _querystring(request),
        "empty_title": empty_title,
        "empty_message": empty_message,
        "empty_action_label": empty_action_label,
        "empty_action_url": empty_action_url,
    }
    return render(request, "inventory/stock_list.html", context)


# ---------------------------------------------------------------------------
# Detail + movements + adjust
# ---------------------------------------------------------------------------
def _get_item(pk):
    return (
        StockItem.objects.select_related("supplier").filter(pk=pk).first()
    )


def _missing_item(request):
    messages.error(request, "That stock item no longer exists.")
    return redirect("inventory:stock_list")


def _render_detail(request, item, form=None, status=200):
    movements = item.movements.select_related("user")[:100]
    return render(
        request,
        "inventory/stock_detail.html",
        {
            "page_title": item.name,
            "item": item,
            "movements": movements,
            "form": form or StockAdjustForm(),
            "can_adjust": str(getattr(request.user, "role", "")) == "MANAGER"
            or request.user.is_superuser,
        },
        status=status,
    )


@login_required
def stock_detail(request, pk):
    """M2 — product facts, supplier, movement history, adjust form."""
    item = _get_item(pk)
    if item is None:
        return _missing_item(request)
    if request.method != "GET":
        # The write path is the dedicated adjust URL (manager-only).
        return redirect("inventory:stock_detail", pk=item.pk)
    return _render_detail(request, item)


@login_required
def stock_adjust(request, pk):
    """POST signed delta → ``inventory.services.update_stock`` only."""
    item = _get_item(pk)
    if item is None:
        return _missing_item(request)

    if request.method != "POST":
        return redirect("inventory:stock_detail", pk=item.pk)

    form = StockAdjustForm(request.POST)
    if not form.is_valid():
        return _render_detail(request, item, form=form)

    delta = form.cleaned_data["delta"]
    reason = form.cleaned_data["reason"]
    try:
        update_stock(item.pk, delta, reason=reason, user=request.user)
    except ValidationError as exc:
        form.add_error("delta", exc.messages[0] if exc.messages else str(exc))
        return _render_detail(request, item, form=form)

    item.refresh_from_db()
    sign = f"{delta:+d}"
    messages.success(
        request,
        f"{item.name} ({item.sku}) adjusted by {sign}; new quantity {item.quantity}.",
    )
    return redirect("inventory:stock_detail", pk=item.pk)


# ---------------------------------------------------------------------------
# New product
# ---------------------------------------------------------------------------
@login_required
def stock_create(request):
    """M3 — create the product, then log the opening quantity via the service."""
    if request.method == "POST":
        form = StockItemForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            opening_quantity = item.quantity
            requested_status = item.status
            # Persist the master row at zero first; the service owns the
            # quantity write and the matching StockMovement.
            item.quantity = 0
            item.status = requested_status
            item.save()
            update_stock(
                item.pk,
                opening_quantity,
                reason="Opening stock",
                user=request.user,
            )
            item.refresh_from_db()
            messages.success(
                request,
                f"{item.name} ({item.sku}) created with {item.quantity} in stock.",
            )
            return redirect("inventory:stock_detail", pk=item.pk)
    else:
        form = StockItemForm()

    return render(
        request,
        "inventory/stock_form.html",
        {"page_title": "New product", "form": form},
    )


# ---------------------------------------------------------------------------
# CSV export (streaming, same filters as the list)
# ---------------------------------------------------------------------------
class _Echo:
    """File-like shim so ``csv.writer`` can build one row at a time."""

    def write(self, value):
        return value


CSV_HEADERS = [
    "name",
    "sku",
    "quantity",
    "reorder_level",
    "location",
    "status",
    "supplier",
    "supplier_kind",
]


def _csv_rows(queryset):
    writer = csv.writer(_Echo())
    yield writer.writerow(CSV_HEADERS)
    for item in queryset.iterator():
        yield writer.writerow(
            [
                item.name,
                item.sku,
                item.quantity,
                item.reorder_level,
                item.location,
                item.status,
                item.supplier.name if item.supplier_id else "",
                item.supplier.kind if item.supplier_id else "",
            ]
        )


@login_required
def stock_export(request):
    """GET CSV of the filtered stock list (Excel-friendly UTF-8)."""
    queryset, _filters = _filtered_stock(request)
    response = StreamingHttpResponse(
        _csv_rows(queryset),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="stock-export.csv"'
    return response


# ---------------------------------------------------------------------------
# Printable report + import placeholder
# ---------------------------------------------------------------------------
@login_required
def stock_report(request):
    """Printable stock-by-location report with per-location and grand totals."""
    items = list(
        StockItem.objects.select_related("supplier").order_by(
            "location", "name", "sku"
        )
    )

    grouped = OrderedDict()
    for item in items:
        location = item.location.strip() if item.location else UNASSIGNED_LOCATION
        grouped.setdefault(location, []).append(item)

    location_groups = []
    for location, group in grouped.items():
        location_groups.append(
            {
                "location": location,
                "items": group,
                "item_count": len(group),
                "total_quantity": sum(row.quantity for row in group),
                "low_count": sum(
                    1 for row in group if row.status == StockStatus.LOW_STOCK
                ),
            }
        )
    location_groups.sort(
        key=lambda group: (
            group["location"] == UNASSIGNED_LOCATION,
            group["location"].lower(),
        )
    )

    return render(
        request,
        "inventory/stock_report.html",
        {
            "page_title": "Stock report",
            "location_groups": location_groups,
            "total_items": len(items),
            "total_quantity": sum(row.quantity for row in items),
            "total_low": sum(
                1 for row in items if row.status == StockStatus.LOW_STOCK
            ),
            "unassigned_location": UNASSIGNED_LOCATION,
        },
    )


@login_required
def stock_import(request):
    """Placeholder for the shared CSV engine (WP-2.3 / WP-4.3)."""
    return render(
        request,
        "inventory/stock_import.html",
        {"page_title": "Import stock"},
    )