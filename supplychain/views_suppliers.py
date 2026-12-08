"""Supplier screens (M5 supplier master, 01 §6.4).

* ``supplier_list``   — search, supplier-kind filter, active filter, pagination.
* ``supplier_edit``   — one view for create (no pk) and edit (pk); the URL name
                        is unchanged from the W1 route map, with ``/new/``
                        pointing at the same view.
* ``supplier_export`` — streaming CSV of the filtered list.

Role access is enforced by ``core.middleware.RoleRouteMiddleware`` via
``core.gating.ROLE_ROUTES`` (MANAGER + HR_FINANCE).
"""

import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode

from supplychain.forms import SupplierForm
from supplychain.models import Supplier, SupplierKind

PAGE_SIZE = 25


# ---------------------------------------------------------------------------
# Query-string helpers
# ---------------------------------------------------------------------------
def _active_filter(request):
    raw = (request.GET.get("active") or "").strip().lower()
    if raw in {"1", "true", "yes", "active"}:
        return "active"
    if raw in {"0", "false", "no", "inactive"}:
        return "inactive"
    return ""


def _active_filters(request):
    return {
        "q": (request.GET.get("q") or "").strip(),
        "kind": (request.GET.get("kind") or "").strip(),
        "active": _active_filter(request),
    }


def _filtered_suppliers(request):
    qs = Supplier.objects.all()
    filters = _active_filters(request)

    if filters["q"]:
        qs = qs.filter(
            Q(name__icontains=filters["q"])
            | Q(contact_person__icontains=filters["q"])
            | Q(phone__icontains=filters["q"])
            | Q(email__icontains=filters["q"])
        )
    if filters["kind"] in SupplierKind.values:
        qs = qs.filter(kind=filters["kind"])
    if filters["active"] == "active":
        qs = qs.filter(is_active=True)
    elif filters["active"] == "inactive":
        qs = qs.filter(is_active=False)
    return qs, filters


def _url_with(request, **overrides):
    params = {
        key: value for key, value in request.GET.items() if key not in {"page"}
    }
    params.update(overrides)
    cleaned = {key: value for key, value in params.items() if value not in (None, "")}
    return "?" + urlencode(cleaned) if cleaned else "?"


def _querystring(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _filter_chips(request, filters):
    chips = [
        {
            "label": "All suppliers",
            "url": _url_with(request, kind="", active=""),
            "active": not (filters["kind"] or filters["active"]),
        },
        {
            "label": "International",
            "url": _url_with(request, kind=SupplierKind.INTERNATIONAL),
            "active": filters["kind"] == SupplierKind.INTERNATIONAL,
            "remove_url": _url_with(request, kind=""),
        },
        {
            "label": "Local vendors",
            "url": _url_with(request, kind=SupplierKind.LOCAL_VENDOR),
            "active": filters["kind"] == SupplierKind.LOCAL_VENDOR,
            "remove_url": _url_with(request, kind=""),
        },
        {
            "label": "Inactive",
            "url": _url_with(request, active="inactive"),
            "active": filters["active"] == "inactive",
            "remove_url": _url_with(request, active=""),
        },
    ]
    return chips, sum(bool(filters[key]) for key in ("kind", "active"))


def _export_url(request):
    params = {
        key: value for key, value in request.GET.items() if key != "page" and value
    }
    url = reverse("supplychain:supplier_export")
    return f"{url}?{urlencode(params)}" if params else url


# ---------------------------------------------------------------------------
# List + export
# ---------------------------------------------------------------------------
@login_required
def supplier_list(request):
    queryset, filters = _filtered_suppliers(request)
    paginator = Paginator(queryset, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    chips, filters_count = _filter_chips(request, filters)

    if filters["q"] or filters["kind"] or filters["active"]:
        empty_title = "No suppliers match these filters"
        empty_message = "Try another search or clear the filters."
        empty_action_label = "Clear filters"
        empty_action_url = reverse("supplychain:supplier_list")
    else:
        empty_title = "No suppliers yet"
        empty_message = (
            "Add the vendors and importers you buy stock from, then raise "
            "supply orders against them."
        )
        empty_action_label = "New supplier"
        empty_action_url = reverse("supplychain:supplier_edit")

    return render(
        request,
        "supplychain/supplier_list.html",
        {
            "page_title": "Suppliers",
            "page_obj": page_obj,
            "suppliers": page_obj.object_list,
            "total_count": paginator.count,
            "query": filters["q"],
            "kind_filter": filters["kind"],
            "active_filter": filters["active"],
            "kind_choices": SupplierKind.choices,
            "filter_chips": chips,
            "filters_count": filters_count,
            "export_url": _export_url(request),
            "querystring": _querystring(request),
            "empty_title": empty_title,
            "empty_message": empty_message,
            "empty_action_label": empty_action_label,
            "empty_action_url": empty_action_url,
        },
    )


class _Echo:
    """File-like shim so ``csv.writer`` can build one row at a time."""

    def write(self, value):
        return value


CSV_HEADERS = [
    "name",
    "contact_person",
    "phone",
    "email",
    "country",
    "kind",
    "is_active",
]


def _csv_rows(queryset):
    writer = csv.writer(_Echo())
    yield writer.writerow(CSV_HEADERS)
    for supplier in queryset.iterator():
        yield writer.writerow(
            [
                supplier.name,
                supplier.contact_person,
                supplier.phone,
                supplier.email,
                supplier.country,
                supplier.kind,
                "yes" if supplier.is_active else "no",
            ]
        )


@login_required
def supplier_export(request):
    """CSV of the filtered supplier list; same filters as the page."""
    queryset, _filters = _filtered_suppliers(request)
    response = StreamingHttpResponse(
        _csv_rows(queryset),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="suppliers-export.csv"'
    return response


# ---------------------------------------------------------------------------
# Create / edit
# ---------------------------------------------------------------------------
@login_required
def supplier_edit(request, pk=None):
    """Create when ``pk`` is omitted (``/suppliers/new/``), otherwise edit."""
    supplier = None
    if pk is not None:
        supplier = get_object_or_404(Supplier, pk=pk)

    if request.method == "POST":
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            saved = form.save()
            action = "updated" if supplier else "created"
            messages.success(request, f"Supplier “{saved.name}” {action}.")
            return redirect("supplychain:supplier_list")
    else:
        form = SupplierForm(instance=supplier)

    return render(
        request,
        "supplychain/supplier_form.html",
        {
            "page_title": "Edit supplier" if supplier else "New supplier",
            "form": form,
            "supplier": supplier,
        },
    )