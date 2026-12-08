"""Dashboard JSON endpoints (WP-2.8).

Thin ``login_required`` wrappers: aggregate in ``services``, shape in ``api``,
respond with ``JsonResponse`` (01 §2.2). Role access is enforced centrally by
``core.middleware.RoleRouteMiddleware`` from ``core.gating.ROLE_ROUTES`` —
MARKETING/SUPPORT/inventory rules stay in one place.

Payloads are served through ``services.cached_*`` (3 s locmem TTL), so a burst
of widget fetches on one dashboard shares a single aggregate.
"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.template.loader import render_to_string

from accounts.models import Role
from core.mixins import role_required

from . import api, services


def _json(payload):
    response = JsonResponse(payload)
    # The client already asks for ``cache: no-store``; keep intermediary caches
    # from replaying a dashboard snapshot for longer than the 3 s TTL.
    response["Cache-Control"] = "no-store"
    return response


@login_required
def summary(request):
    role = getattr(request.user, "role", None)
    payload = api.serialize_summary(services.cached_summary(role))
    # Progressive enhancement for the Manager alert strip: app.js swaps the
    # ``html`` fragment in, and ``fragment=True`` keeps the refresh hook out of
    # the swapped copy so it cannot fetch itself in a loop.
    payload["html"] = render_to_string(
        "dashboard/widgets/_alert_strip.html",
        {"summary": payload, "fragment": True},
        request=request,
    )
    return _json(payload)


@login_required
def stock(request):
    role = getattr(request.user, "role", None)
    return _json(
        api.serialize_stock_overview(
            services.cached_stock_overview(role=role)
        )
    )


@login_required
def incoming(request):
    role = getattr(request.user, "role", None)
    return _json(
        api.serialize_incoming_orders(
            services.cached_incoming_orders(role=role)
        )
    )


@login_required
def cashflow(request):
    role = getattr(request.user, "role", None)
    payload = api.serialize_cashflow(
        services.cached_cashflow_12m(role=role)
    )
    payload["html"] = render_to_string(
        "dashboard/widgets/_cashflow_chart.html",
        {"cashflow": payload, "fragment": True},
        request=request,
    )
    return _json(payload)


# ---------------------------------------------------------------------------
# Analytics endpoints (WP-4.1). The central middleware gates these to staff;
# each one narrows further to the roles that own the data (01 §5): sales
# charts for Manager/Marketing, ticket charts for Manager/Support.
# ---------------------------------------------------------------------------
@role_required(Role.MANAGER, Role.MARKETING)
def funnel(request):
    role = getattr(request.user, "role", None)
    return _json(api.serialize_funnel(services.cached_funnel(role=role)))


@role_required(Role.MANAGER, Role.MARKETING)
def leads(request):
    role = getattr(request.user, "role", None)
    return _json(api.serialize_leads(services.cached_leads(role=role)))


@role_required(Role.MANAGER, Role.SUPPORT)
def tickets(request):
    role = getattr(request.user, "role", None)
    return _json(
        api.serialize_tickets(services.cached_ticket_stats(role=role))
    )


@role_required(Role.MANAGER, Role.MARKETING)
def festivals(request):
    role = getattr(request.user, "role", None)
    return _json(
        api.serialize_festivals(services.cached_festivals(role=role))
    )