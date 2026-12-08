"""Customer directory and 360 profile (M12/S4, 01 §4.5, WP-3.6).

The CRM record is ``support.Customer`` — the same row tickets, opportunities
and invoices point at.  These screens are read-only by design; the only write
affordance is the "Create ticket for this customer" shortcut, which hands off
to the existing ticket form.

W12 wiring note: the 360 action emits ``support:ticket_create?customer=<id>``
as agreed in WP-3.6, but the WP-3.1 ``ticket_create`` view currently ignores
the query string.  W12 should construct ``TicketCreateForm(initial={"customer":
request.GET.get("customer")})`` (validating that the id exists) so the customer
field arrives pre-selected.  The link is intentionally not changed in W11
because ticket views are outside this work package's write scope.

Routes are mounted under ``/support/`` by ``support/urls.py``:

* ``customer_list``   — searchable directory (name/company/email/phone/area),
                        area filter, pagination, CSV export.
* ``customer_detail`` — 360 profile: purchase history (invoices), open tickets
                        and sales deals, each block backed by one query.
* ``customer_export`` — UTF-8-BOM CSV using the ``data/csv/customers.csv``
                        header, so the future core ``customers`` import spec
                        (currently a W13 stub) can re-import it unchanged.

Roles (01 §5 / 02 §2.4): MANAGER + MARKETING full, HR_FINANCE + SUPPORT
read-only, CUSTOMER blocked.  Write shortcuts are hidden per role because the
destination pages have their own gates (ticket create is MANAGER/SUPPORT;
invoice detail is MANAGER/HR_FINANCE; the pipeline is MANAGER/MARKETING).
"""

from __future__ import annotations

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse

from accounts.models import Role
from core.csvio import write_csv
from core.mixins import role_required
from finance.models import Invoice
from sales.models import SalesOpportunity
from support.models import Customer, Ticket
from support.services_loyalty import is_loyal

PAGE_SIZE = 20
BLOCK_LIMIT = 10

#: Everything except resolved/closed: the work still owed to the customer.
OPEN_TICKET_STATUSES = (
    Ticket.TicketStatus.NEW,
    Ticket.TicketStatus.OPEN,
    Ticket.TicketStatus.IN_PROGRESS,
    Ticket.TicketStatus.WAITING_CUSTOMER,
)

#: Must match ``data/csv/customers.csv`` (01 §4.5 field order) so the segment
#: export round-trips through the core CSV engine once W13 registers the spec.
CUSTOMER_CSV_HEADER = ("name", "company", "email", "phone", "area", "since", "notes")

_DIRECTORY_ROLES = (Role.MANAGER, Role.MARKETING, Role.HR_FINANCE, Role.SUPPORT)


# ---------------------------------------------------------------------------
# Shared helpers (also used by the sales loyal list for the same CSV shape)
# ---------------------------------------------------------------------------
def customer_csv_values(customer):
    """Return one customer as the ordered values for ``CUSTOMER_CSV_HEADER``."""
    return [
        customer.name,
        customer.company,
        customer.email,
        customer.phone,
        customer.area,
        customer.since.isoformat() if customer.since else "",
        customer.notes,
    ]


def _role(user):
    return str(getattr(user, "role", ""))


def _can_create_ticket(user):
    return _role(user) in {Role.MANAGER, Role.SUPPORT}


def _can_view_invoices(user):
    return _role(user) in {Role.MANAGER, Role.HR_FINANCE}


def _can_view_pipeline(user):
    return _role(user) in {Role.MANAGER, Role.MARKETING}


def _areas():
    """Distinct non-blank customer areas, alphabetical."""
    return list(
        Customer.objects.exclude(area="")
        .order_by("area")
        .values_list("area", flat=True)
        .distinct()
    )


def _filtered_customers(request):
    """Apply the directory search + area filter (both compose)."""
    customers = Customer.objects.all()
    query = (request.GET.get("q") or "").strip()
    if query:
        customers = customers.filter(
            Q(name__icontains=query)
            | Q(company__icontains=query)
            | Q(email__icontains=query)
            | Q(phone__icontains=query)
            | Q(area__icontains=query)
        )

    area = (request.GET.get("area") or "").strip()
    if area:
        customers = customers.filter(area__iexact=area)
    return customers, query, area


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _url_with(request, **overrides):
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in overrides.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


def _filter_chips(request, areas, area):
    """At most four area chips: All + the selected area + up to two others."""
    ordered = []
    if area:
        ordered.append(area)
    ordered.extend(value for value in areas if value != area)
    chips = [
        {
            "label": "All areas",
            "active": not area,
            "url": _url_with(request, area=None),
        }
    ]
    for value in ordered[:3]:
        chips.append(
            {
                "label": value,
                "active": area == value,
                "url": _url_with(request, area=value),
            }
        )
    return chips


# ---------------------------------------------------------------------------
# S4 — customer directory
# ---------------------------------------------------------------------------
@role_required(*_DIRECTORY_ROLES)
def customer_list(request):
    customers, query, area = _filtered_customers(request)
    paginator = Paginator(customers.order_by("name", "pk"), PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    areas = _areas()

    export_url = reverse("support:customer_export")
    querystring = _querystring_without_page(request)
    if querystring:
        export_url = f"{export_url}?{querystring}"

    return render(
        request,
        "support/customer_list.html",
        {
            "page_title": "Customers",
            "customers": page_obj.object_list,
            "page_obj": page_obj,
            "query": query,
            "areas": areas,
            "area_filter": area,
            "filter_chips": _filter_chips(request, areas, area),
            "filters_count": 1 if area else 0,
            "querystring": querystring,
            "export_url": export_url,
            "total_count": paginator.count,
            "can_view_loyal": _role(request.user) in {Role.MANAGER, Role.MARKETING},
            "can_create_ticket": _can_create_ticket(request.user),
        },
    )


# ---------------------------------------------------------------------------
# M12 — customer 360 (one query per block)
# ---------------------------------------------------------------------------
def _purchase_history(customer):
    """Invoices for this customer, newest first (one query)."""
    return Invoice.objects.filter(customer=customer).order_by(
        "-issued_on", "-pk"
    )[:BLOCK_LIMIT]


def _open_tickets(customer):
    """Open work for this customer, newest first (one query)."""
    return (
        Ticket.objects.filter(customer=customer, status__in=OPEN_TICKET_STATUSES)
        .select_related("assigned_to")
        .order_by("-created_at", "-pk")[:BLOCK_LIMIT]
    )


def _deals(customer):
    """Sales opportunities for this customer (one query)."""
    return (
        SalesOpportunity.objects.filter(customer=customer)
        .select_related("owner")
        .order_by("-created_at", "-pk")[:BLOCK_LIMIT]
    )


@role_required(*_DIRECTORY_ROLES)
def customer_detail(request, pk):
    customer = Customer.objects.filter(pk=pk).first()
    if customer is None:
        messages.error(request, "That customer no longer exists.")
        return redirect("support:customer_list")

    return render(
        request,
        "support/customer_detail.html",
        {
            "page_title": customer.company or customer.name,
            "customer": customer,
            "loyal": is_loyal(customer),
            "invoices": _purchase_history(customer),
            "tickets": _open_tickets(customer),
            "deals": _deals(customer),
            "can_create_ticket": _can_create_ticket(request.user),
            "can_view_invoices": _can_view_invoices(request.user),
            "can_view_pipeline": _can_view_pipeline(request.user),
        },
    )


# ---------------------------------------------------------------------------
# G6 — directory/segment CSV (UTF-8 BOM via core.csvio)
# ---------------------------------------------------------------------------
@role_required(*_DIRECTORY_ROLES)
def customer_export(request):
    customers, _query, _area = _filtered_customers(request)
    return write_csv(
        CUSTOMER_CSV_HEADER,
        (customer_csv_values(customer) for customer in customers.iterator()),
        filename="customers.csv",
    )