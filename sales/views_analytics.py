"""Marketing loyal-customer analytics (K2, FR 4.1, WP-3.6).

One ranked segment, no hidden second loyalty rule: the queryset annotates won
deal count/value once, then every row is tested with
``support.services_loyalty.is_loyal`` — the same function the customer 360
header uses.  Ranking is won-deal value descending, with deal count and tenure
alongside; area chips filter the segment and the CSV export reuses the
customer directory's header for a clean round-trip.

Routes (``sales/urls_analytics.py``) live under ``/sales/``:

* ``loyal_customers`` — ranked list + filter chips.
* ``loyal_export``    — UTF-8-BOM segment CSV (same seven customer columns).

Roles: MANAGER + MARKETING (01 §5, 02 §2.4 K2).  The central gating map will
register both names with ``MARKETING_ROLES``.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from core.csvio import write_csv
from core.mixins import role_required
from support.models import Customer
from support.services_loyalty import is_loyal
from support.views_customers import (
    CUSTOMER_CSV_HEADER,
    customer_csv_values,
)

ZERO = Decimal("0.00")
_ANALYTICS_ROLES = (Role.MANAGER, Role.MARKETING)


def _tenure_years(since, today):
    """Whole years since the relationship started (never negative)."""
    if since is None:
        return 0
    return max((today - since).days // 365, 0)


def _areas():
    return list(
        Customer.objects.exclude(area="")
        .order_by("area")
        .values_list("area", flat=True)
        .distinct()
    )


def _ranked_customers(area):
    """Annotated customers, won value descending (one query)."""
    customers = Customer.objects.annotate(
        won_deal_count=Count(
            "opportunities",
            filter=Q(opportunities__stage="WON"),
        ),
        won_deal_value=Coalesce(
            Sum(
                "opportunities__amount",
                filter=Q(opportunities__stage="WON"),
            ),
            Value(ZERO),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        ),
    )
    if area:
        customers = customers.filter(area__iexact=area)
    return customers.order_by("-won_deal_value", "name", "pk")


def _loyal_rows(request):
    """The loyal segment plus its filter state, shared by page and CSV."""
    area = (request.GET.get("area") or "").strip()
    today = timezone.localdate()
    rows = []
    for customer in _ranked_customers(area):
        # Annotations make this a pure Python threshold check (no N+1).
        if not is_loyal(customer):
            continue
        rows.append(
            {
                "customer": customer,
                "name": customer.company or customer.name,
                "person": customer.name,
                "area": customer.area or "—",
                "deals": customer.won_deal_count,
                "tenure": _tenure_years(customer.since, today),
                "value": customer.won_deal_value,
                "url": reverse("support:customer_detail", args=[customer.pk]),
            }
        )
    return rows, area


def _filter_chips(request, areas, area):
    """At most four area chips (All + three), same pattern as the directory."""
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


def _url_with(request, **overrides):
    params = request.GET.copy()
    for key, value in overrides.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


# ---------------------------------------------------------------------------
# K2 — loyal customer segment
# ---------------------------------------------------------------------------
@role_required(*_ANALYTICS_ROLES)
def loyal_customers(request):
    rows, area = _loyal_rows(request)
    areas = _areas()
    total_value = sum((row["value"] for row in rows), ZERO)

    export_url = reverse("sales:loyal_export")
    if area:
        export_url = f"{export_url}?area={area}"

    return render(
        request,
        "sales/loyal_list.html",
        {
            "page_title": "Loyal customers",
            "rows": rows,
            "row_count": len(rows),
            "total_value": total_value,
            "area_filter": area,
            "areas": areas,
            "filter_chips": _filter_chips(request, areas, area),
            "export_url": export_url,
        },
    )


# ---------------------------------------------------------------------------
# G6 — segment CSV (customer-directory shape, BOM via core.csvio)
# ---------------------------------------------------------------------------
@role_required(*_ANALYTICS_ROLES)
def loyal_export(request):
    rows, _area = _loyal_rows(request)
    return write_csv(
        CUSTOMER_CSV_HEADER,
        (customer_csv_values(row["customer"]) for row in rows),
        filename="loyal_customers.csv",
    )