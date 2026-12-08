"""Supply-order screens M5/M6/M7 (01 §6.4, 02 §2.2).

Routes and URL names are fixed by the W1 route map. This module owns:

* ``order_list``    — two tracks (International imports · Local vendor pending),
                      status/region filters, reference search, pagination.
* ``order_create``  — header + ``SupplyOrderItemFormSet``; POST delegates to
                      ``supplychain.services.create_order``.
* ``order_detail``  — facts, line table, status timeline and actions.
* ``order_status``  — POST-only transition endpoint. The select only renders
                      legal next statuses; ``DELIVERED`` is routed through
                      ``receive_order()`` so stock + ledger are applied exactly
                      once.
* ``order_receive`` — POST-only shortcut that calls ``receive_order()``.

``order_monitor`` moved to ``views_monitor`` in WP-2.9. All writes use PRG;
the service's status guard is the second line of defence against double-submit.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode

from inventory.models import StockItem
from supplychain.forms import SupplyOrderForm, SupplyOrderItemFormSet
from supplychain.models import (
    OrderKind,
    OrderStatus,
    SupplierKind,
    SupplyOrder,
)
from supplychain.services import create_order, receive_order

PAGE_SIZE = 25

# ---------------------------------------------------------------------------
# Transition map — the single source of truth for the status select.
# ---------------------------------------------------------------------------
# Imports follow Draft → Placed → In transit → At customs → Delivered. A
# shipment can also clear directly from In transit to Delivered (that is what
# ``receive_order`` allows). Local-vendor orders go Placed → Delivered.
STATUS_FLOW = {
    OrderKind.IMPORT: {
        OrderStatus.DRAFT: [OrderStatus.PLACED, OrderStatus.CANCELLED],
        OrderStatus.PLACED: [OrderStatus.IN_TRANSIT, OrderStatus.CANCELLED],
        OrderStatus.IN_TRANSIT: [
            OrderStatus.AT_CUSTOMS,
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ],
        OrderStatus.AT_CUSTOMS: [
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ],
        OrderStatus.DELIVERED: [],
        OrderStatus.CANCELLED: [],
    },
    OrderKind.LOCAL_VENDOR: {
        OrderStatus.DRAFT: [OrderStatus.PLACED, OrderStatus.CANCELLED],
        OrderStatus.PLACED: [OrderStatus.DELIVERED, OrderStatus.CANCELLED],
        OrderStatus.IN_TRANSIT: [
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ],
        OrderStatus.AT_CUSTOMS: [
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ],
        OrderStatus.DELIVERED: [],
        OrderStatus.CANCELLED: [],
    },
}

IMPORT_RECEIVABLE = {OrderStatus.IN_TRANSIT, OrderStatus.AT_CUSTOMS}
LOCAL_RECEIVABLE = {
    OrderStatus.PLACED,
    OrderStatus.IN_TRANSIT,
    OrderStatus.AT_CUSTOMS,
}

IMPORT_STEPS = [
    (OrderStatus.DRAFT, "Draft"),
    (OrderStatus.PLACED, "Placed"),
    (OrderStatus.IN_TRANSIT, "In transit"),
    (OrderStatus.AT_CUSTOMS, "At customs"),
    (OrderStatus.DELIVERED, "Delivered"),
]
LOCAL_STEPS = [
    (OrderStatus.DRAFT, "Draft"),
    (OrderStatus.PLACED, "Placed"),
    (OrderStatus.DELIVERED, "Delivered"),
]


def allowed_next_statuses(order):
    """Return the legal next ``OrderStatus`` values for ``order``."""
    return list(STATUS_FLOW.get(order.kind, {}).get(order.status, []))


def receive_statuses(order):
    """Statuses from which ``receive_order`` accepts this order."""
    if order.kind == OrderKind.LOCAL_VENDOR:
        return LOCAL_RECEIVABLE
    return IMPORT_RECEIVABLE


def can_receive(order):
    return order.status in receive_statuses(order)


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------
def _get_order(pk):
    return (
        SupplyOrder.objects.select_related("supplier")
        .prefetch_related("items__stock_item")
        .filter(pk=pk)
        .first()
    )


def _tab(request):
    value = (request.GET.get("tab") or "imports").strip().lower()
    return value if value in {"imports", "local"} else "imports"


def _filtered_orders(request, tab):
    qs = (
        SupplyOrder.objects.select_related("supplier")
        .annotate(line_count=Count("items"))
        .order_by("-order_date", "-id")
    )

    if tab == "imports":
        qs = qs.filter(kind=OrderKind.IMPORT)
    else:
        # The local-vendor track is the pending board: placed, not yet received.
        qs = qs.filter(
            kind=OrderKind.LOCAL_VENDOR,
            status__in=[OrderStatus.PLACED, OrderStatus.IN_TRANSIT],
        )

    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(reference__icontains=q)

    status = (request.GET.get("status") or "").strip()
    if status in OrderStatus.values:
        qs = qs.filter(status=status)

    region = (request.GET.get("region") or "").strip()
    if region:
        qs = qs.filter(region__iexact=region)

    return qs, {"q": q, "status": status, "region": region}


def _tab_url(request, tab):
    params = {
        key: value
        for key, value in request.GET.items()
        if key not in {"page", "status", "tab"}
    }
    params["tab"] = tab
    cleaned = {key: value for key, value in params.items() if value}
    return "?" + urlencode(cleaned)


def _querystring(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _status_choices(tab):
    if tab == "local":
        return [
            (OrderStatus.PLACED, OrderStatus.PLACED.label),
            (OrderStatus.IN_TRANSIT, OrderStatus.IN_TRANSIT.label),
        ]
    return list(OrderStatus.choices)


def _regions():
    return list(
        SupplyOrder.objects.exclude(region="")
        .values_list("region", flat=True)
        .distinct()
        .order_by("region")
    )


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
@login_required
def order_list(request):
    """M5 — imports tab and local-vendor pending tab."""
    tab = _tab(request)
    queryset, filters = _filtered_orders(request, tab)
    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    has_filters = bool(filters["q"] or filters["status"] or filters["region"])
    if has_filters:
        empty_title = "No orders match these filters"
        empty_message = "Try another reference, status or region."
        empty_action_label = "Clear filters"
        empty_action_url = reverse("supplychain:order_list") + f"?tab={tab}"
    elif tab == "local":
        empty_title = "No local-vendor orders pending"
        empty_message = (
            "Placed local-vendor orders appear here until they are received."
        )
        empty_action_label = "New supply order"
        empty_action_url = reverse("supplychain:order_create")
    else:
        empty_title = "No international imports yet"
        empty_message = (
            "Raise an import order from the stock list or start one here."
        )
        empty_action_label = "New supply order"
        empty_action_url = reverse("supplychain:order_create")

    return render(
        request,
        "supplychain/order_list.html",
        {
            "page_title": "Supply orders",
            "page_obj": page_obj,
            "orders": page_obj.object_list,
            "total_count": paginator.count,
            "tab": tab,
            "tabs": [
                {
                    "key": "imports",
                    "label": "International imports",
                    "url": _tab_url(request, "imports"),
                },
                {
                    "key": "local",
                    "label": "Local vendor pending",
                    "url": _tab_url(request, "local"),
                },
            ],
            "query": filters["q"],
            "status_filter": filters["status"],
            "region_filter": filters["region"],
            "status_choices": _status_choices(tab),
            "regions": _regions(),
            "querystring": _querystring(request),
            "empty_title": empty_title,
            "empty_message": empty_message,
            "empty_action_label": empty_action_label,
            "empty_action_url": empty_action_url,
        },
    )


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------
def _prefill(request):
    """Parse ``?items=1,2`` (or repeated ``?items=1&items=2``).

    One line per stock id; quantity = shortfall against the reorder level, or 1
    when the item is not below it. Returns ``(rows, supplier_id, kind)`` so the
    header can be prefilled when every item shares one supplier.
    """
    tokens = []
    for value in request.GET.getlist("items"):
        tokens.extend(value.split(","))

    ids = []
    for token in tokens:
        token = token.strip()
        if token.isdigit() and int(token) not in ids:
            ids.append(int(token))

    if not ids:
        return [], None, ""

    items = {
        item.pk: item
        for item in StockItem.objects.select_related("supplier").filter(pk__in=ids)
    }

    rows = []
    supplier_ids = set()
    supplier_kinds = set()
    for pk in ids:
        item = items.get(pk)
        if item is None:
            continue
        shortfall = item.reorder_level - item.quantity
        rows.append(
            {
                "stock_item": item.pk,
                "description": item.name,
                "quantity": shortfall if shortfall > 0 else 1,
                "unit_price": "0.00",
            }
        )
        if item.supplier_id:
            supplier_ids.add(item.supplier_id)
            supplier_kinds.add(item.supplier.kind)

    supplier_id = next(iter(supplier_ids)) if len(supplier_ids) == 1 else None
    kind = ""
    if supplier_kinds == {SupplierKind.INTERNATIONAL}:
        kind = OrderKind.IMPORT
    elif supplier_kinds == {SupplierKind.LOCAL_VENDOR}:
        kind = OrderKind.LOCAL_VENDOR

    return rows, supplier_id, kind


def _item_rows(formset):
    rows = []
    for form in formset.forms:
        data = getattr(form, "cleaned_data", None)
        if not data or data.get("DELETE"):
            continue
        stock_item = data.get("stock_item")
        description = (data.get("description") or "").strip()
        if not stock_item and not description:
            continue
        rows.append(
            {
                "stock_item": stock_item,
                "description": description or stock_item.name,
                "quantity": data.get("quantity"),
                "unit_price": data.get("unit_price"),
            }
        )
    return rows


@login_required
def order_create(request):
    """M7 — order header + line formset; POST calls ``create_order``."""
    prefill_rows, prefill_supplier, prefill_kind = _prefill(request)
    order_stub = SupplyOrder()

    if request.method == "POST":
        form = SupplyOrderForm(request.POST)
        formset = SupplyOrderItemFormSet(
            request.POST, instance=order_stub, prefix="items"
        )
        if form.is_valid() and formset.is_valid():
            rows = _item_rows(formset)
            if not rows:
                form.add_error(None, "Add at least one order line.")
            else:
                try:
                    order = create_order(
                        form.cleaned_data["supplier"].pk,
                        rows,
                        kind=form.cleaned_data["kind"],
                        region=form.cleaned_data["region"],
                        expected_date=form.cleaned_data["expected_date"],
                    )
                except ValidationError as exc:
                    form.add_error(
                        None,
                        exc.messages[0] if exc.messages else str(exc),
                    )
                else:
                    messages.success(
                        request,
                        f"Supply order {order.reference} created for "
                        f"{order.supplier.name}.",
                    )
                    return redirect("supplychain:order_detail", pk=order.pk)
    else:
        initial = {}
        if prefill_supplier:
            initial["supplier"] = prefill_supplier
        if prefill_kind:
            initial["kind"] = prefill_kind
        form = SupplyOrderForm(initial=initial)
        formset = SupplyOrderItemFormSet(
            instance=order_stub,
            initial=prefill_rows,
            prefix="items",
        )
        # Inline formsets only carry extra blank rows; widen the row count so
        # every id from the import-list deep link gets its own line plus one
        # blank row for an extra product.
        formset.extra = max(3, len(prefill_rows) + 1)

    return render(
        request,
        "supplychain/order_form.html",
        {
            "page_title": "New supply order",
            "form": form,
            "formset": formset,
            "prefill_count": len(prefill_rows),
        },
    )


# ---------------------------------------------------------------------------
# Detail + status actions
# ---------------------------------------------------------------------------
def _timeline(order):
    steps = LOCAL_STEPS if order.kind == OrderKind.LOCAL_VENDOR else IMPORT_STEPS
    values = [value for value, _label in steps]
    current = values.index(order.status) if order.status in values else -1
    timeline = []
    for index, (value, label) in enumerate(steps):
        if current > index:
            state = "done"
        elif current == index:
            state = "current"
        else:
            state = "todo"
        timeline.append({"value": value, "label": label, "state": state})
    return timeline


@login_required
def order_detail(request, pk):
    """M6 — order facts, line items, timeline, transitions and receive."""
    order = _get_order(pk)
    if order is None:
        messages.error(request, "That supply order no longer exists.")
        return redirect("supplychain:order_list")

    next_values = allowed_next_statuses(order)
    next_statuses = [
        {"value": value, "label": OrderStatus(value).label}
        for value in next_values
    ]

    return render(
        request,
        "supplychain/order_detail.html",
        {
            "page_title": order.reference,
            "order": order,
            "items": order.items.all(),
            "next_statuses": next_statuses,
            "can_receive": can_receive(order),
            "timeline": _timeline(order),
        },
    )


@login_required
def order_status(request, pk):
    """POST a legal next status. ``DELIVERED`` receives stock + ledger."""
    order = _get_order(pk)
    if order is None:
        messages.error(request, "That supply order no longer exists.")
        return redirect("supplychain:order_list")

    if request.method != "POST":
        return redirect("supplychain:order_detail", pk=order.pk)

    target = (request.POST.get("status") or "").strip()
    if target not in allowed_next_statuses(order):
        messages.error(
            request,
            f"{target or 'That status'} is not a legal next step for "
            f"{order.reference}.",
        )
        return redirect("supplychain:order_detail", pk=order.pk)

    if target == OrderStatus.DELIVERED:
        try:
            receive_order(order.pk, user=request.user)
        except ValidationError as exc:
            messages.error(
                request,
                exc.messages[0] if exc.messages else str(exc),
            )
        else:
            messages.success(
                request,
                f"{order.reference} received — stock and ledger updated.",
            )
    else:
        order.status = target
        order.save(update_fields=["status", "updated_at"])
        messages.success(
            request,
            f"{order.reference} marked {order.get_status_display()}.",
        )

    return redirect("supplychain:order_detail", pk=order.pk)


@login_required
def order_receive(request, pk):
    """POST-only receive shortcut; the service guards duplicates."""
    order = _get_order(pk)
    if order is None:
        messages.error(request, "That supply order no longer exists.")
        return redirect("supplychain:order_list")

    if request.method != "POST":
        return redirect("supplychain:order_detail", pk=order.pk)

    try:
        receive_order(order.pk, user=request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else str(exc))
    else:
        messages.success(
            request,
            f"{order.reference} received — stock and ledger updated.",
        )

    return redirect("supplychain:order_detail", pk=order.pk)