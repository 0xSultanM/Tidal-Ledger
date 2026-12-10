"""Sales pipeline screens K3/K4 (01 §6.7, 02 §2.2/§4.10, WP-3.2).

Routes and URL names are fixed by the W1 route map:

* ``pipeline``            — desktop 7-column kanban; mobile stage chips plus a
                            single-column list for the selected stage
                            (``?stage=``). Totals are computed in Python from
                            one ``select_related`` query, so the page stays
                            inside the query budget with 50 deals.
* ``opportunity_create``  — the New deal form (default stage NEW_LEAD).
* ``opportunity_detail``  — facts, stage stepper, follow-up form, StageEvent
                            activity log, and the WON → draft-invoice action.
* ``opportunity_stage``   — POST-only stage move through
                            ``sales.services.update_stage`` (no drag-and-drop).
* ``opportunity_follow_up`` — POST-only note; the frozen schema has no note
                            model, so the service returns it for a toast (see
                            the note on the detail page).

Role access is enforced by ``core.middleware.RoleRouteMiddleware`` via
``core.gating.ROLE_ROUTES`` (MANAGER + MARKETING); ``login_required`` keeps
anonymous visitors on the normal ``/login/?next=…`` path.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from core.views_global import stub_page
from sales.forms import FollowUpForm, OpportunityForm, StageMoveForm
from sales.models import CLOSED_STAGES, SalesOpportunity, SalesStage, StageEvent
from sales.services import (
    create_draft_invoice_from_won,
    follow_up,
    update_stage,
)

#: The seven columns in pipeline order — used for the board, the mobile chips
#: and the deal-detail stepper so the three never drift.
STAGES = tuple(SalesStage.choices)
STAGE_KEYS = tuple(key for key, _label in STAGES)
OPEN_STAGE_KEYS = tuple(key for key in STAGE_KEYS if key not in CLOSED_STAGES)
#: Roles allowed to open the finance invoice detail (01 §5 matrix).
INVOICE_VIEW_ROLES = {"MANAGER", "HR_FINANCE"}
ZERO = Decimal("0.00")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _selected_stage(request):
    """The mobile-list stage from ``?stage=`` (falls back to NEW_LEAD)."""
    value = (request.GET.get("stage") or "").strip().upper()
    return value if value in STAGE_KEYS else SalesStage.NEW_LEAD.value


def _overdue(opportunity, today):
    """True when the expected close date has passed on an open deal."""
    return (
        opportunity.expected_close_date < today
        and opportunity.stage not in CLOSED_STAGES
    )


def _card(opportunity, today):
    """Template-friendly dict for one pipeline card."""
    customer = opportunity.customer
    return {
        "id": opportunity.pk,
        "title": opportunity.title,
        "customer": customer.company or customer.name,
        "amount": opportunity.amount,
        "stage": opportunity.stage,
        "close_date": opportunity.expected_close_date,
        "overdue": _overdue(opportunity, today),
        "owner": opportunity.owner.name if opportunity.owner_id else "",
        "url": reverse("sales:opportunity_detail", args=[opportunity.pk]),
    }


def _stage_columns(opportunities, today):
    """Group cards by stage and compute the exact Decimal count + total."""
    grouped = {
        key: {"key": key, "label": label, "count": 0, "total": ZERO, "cards": []}
        for key, label in STAGES
    }
    for opportunity in opportunities:
        column = grouped[opportunity.stage]
        column["cards"].append(_card(opportunity, today))
        column["count"] += 1
        column["total"] += opportunity.amount
    return [grouped[key] for key in STAGE_KEYS]


def _stepper(current_stage):
    """Stage-stepper state: ``done`` / ``current`` / ``todo`` per stage.

    WON and LOST are alternative endings, so only reached stages are marked
    done — a LOST deal does not tick WON.
    """
    order = {
        SalesStage.NEW_LEAD.value: 0,
        SalesStage.CONTACTED.value: 1,
        SalesStage.QUALIFIED.value: 2,
        SalesStage.PROPOSAL_SENT.value: 3,
        SalesStage.NEGOTIATION.value: 4,
        SalesStage.WON.value: 5,
        SalesStage.LOST.value: 5,
    }
    current_index = order[current_stage]
    current_is_open = current_stage in OPEN_STAGE_KEYS
    steps = []
    for key, label in STAGES:
        index = order[key]
        if key == current_stage:
            state = "current"
        elif current_is_open and index < current_index:
            state = "done"
        elif not current_is_open and key in OPEN_STAGE_KEYS:
            # WON/LOST: every earlier pipeline stage was passed through.
            state = "done" if index < current_index else "todo"
        else:
            state = "todo"
        steps.append({"key": key, "label": label, "state": state})
    return steps


def _get_opportunity(pk):
    return (
        SalesOpportunity.objects.select_related("customer", "owner")
        .filter(pk=pk)
        .first()
    )


def _missing_opportunity(request):
    messages.error(request, "That deal no longer exists.")
    return redirect("sales:pipeline")


def _invoice_description(opportunity):
    """The line description ``create_draft_invoice_from_won`` recognises."""
    return f"Deal: {opportunity.title}"


def _existing_draft_invoice(opportunity):
    """Read-only lookup of the draft this deal already produced.

    Mirrors the recognition rule documented in
    ``sales.services.create_draft_invoice_from_won`` (customer + line
    description + DRAFT) so the page can show an "already invoiced" toast
    instead of silently returning the same invoice.
    """
    from finance.models import Invoice, InvoiceStatus

    return (
        Invoice.objects.filter(
            customer=opportunity.customer,
            status=InvoiceStatus.DRAFT,
            lines__description=_invoice_description(opportunity),
        )
        .distinct()
        .order_by("id")
        .first()
    )


def _can_view_invoices(user):
    """Invoices are finance-only (01 §5), so marketing lands back on the deal."""
    return bool(user.is_superuser) or str(getattr(user, "role", "")) in INVOICE_VIEW_ROLES


def _safe_next(request, fallback):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return target
    return fallback


# ---------------------------------------------------------------------------
# K3 — pipeline
# ---------------------------------------------------------------------------
@login_required
def pipeline(request):
    """Desktop kanban + mobile stage-chip list with exact column totals."""
    today = timezone.localdate()
    opportunities = list(
        SalesOpportunity.objects.select_related("customer", "owner").order_by(
            "expected_close_date", "id"
        )
    )
    columns = _stage_columns(opportunities, today)
    selected_stage = _selected_stage(request)
    selected_column = next(
        column for column in columns if column["key"] == selected_stage
    )

    open_value = sum(
        (
            opportunity.amount
            for opportunity in opportunities
            if opportunity.stage not in CLOSED_STAGES
        ),
        ZERO,
    )

    return render(
        request,
        "sales/pipeline.html",
        {
            "page_title": "Sales pipeline",
            "stage_columns": columns,
            "stage_choices": STAGES,
            "selected_stage": selected_stage,
            "selected_column": selected_column,
            "deal_count": len(opportunities),
            "open_value": open_value,
            "today": today,
            "has_deals": bool(opportunities),
        },
    )


# ---------------------------------------------------------------------------
# New deal
# ---------------------------------------------------------------------------
@login_required
def opportunity_create(request):
    if request.method == "POST":
        form = OpportunityForm(request.POST)
        if form.is_valid():
            opportunity = form.save(commit=False)
            if opportunity.owner_id is None:
                opportunity.owner = request.user
            opportunity.save()
            messages.success(
                request,
                f"Deal “{opportunity.title}” added to "
                f"{opportunity.get_stage_display()}.",
            )
            return redirect("sales:opportunity_detail", pk=opportunity.pk)
    else:
        form = OpportunityForm()

    return render(
        request,
        "sales/opportunity_form.html",
        {"page_title": "New deal", "form": form},
    )


# ---------------------------------------------------------------------------
# K4 — deal detail (facts, stepper, follow-up, activity, invoice)
# ---------------------------------------------------------------------------
@login_required
def opportunity_detail(request, pk):
    opportunity = _get_opportunity(pk)
    if opportunity is None:
        return _missing_opportunity(request)

    today = timezone.localdate()
    existing_invoice = _existing_draft_invoice(opportunity)

    if request.method == "POST":
        if request.POST.get("action") != "create_invoice":
            return redirect("sales:opportunity_detail", pk=opportunity.pk)
        return _create_invoice(request, opportunity)

    events = (
        StageEvent.objects.filter(opportunity=opportunity)
        .select_related("user")
        .order_by("-created_at", "-id")[:20]
    )

    return render(
        request,
        "sales/opportunity_detail.html",
        {
            "page_title": opportunity.title,
            "opportunity": opportunity,
            "stage": opportunity.stage,
            "stepper": _stepper(opportunity.stage),
            "is_overdue": _overdue(opportunity, today),
            "stage_form": StageMoveForm(initial={"stage": opportunity.stage}),
            "follow_up_form": FollowUpForm(),
            "stage_events": events,
            "is_won": opportunity.stage == SalesStage.WON,
            "existing_invoice": existing_invoice,
            "can_view_invoices": _can_view_invoices(request.user),
            "invoice_view_roles": INVOICE_VIEW_ROLES,
        },
    )


def _create_invoice(request, opportunity):
    """WON → draft invoice, always through the service (never a model write)."""
    if opportunity.stage != SalesStage.WON:
        messages.error(
            request,
            "Only a WON deal can be invoiced — "
            f"“{opportunity.title}” is {opportunity.get_stage_display()}.",
        )
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    existing = _existing_draft_invoice(opportunity)
    if existing is not None:
        messages.error(
            request,
            f"This deal already has draft invoice {existing.number}.",
        )
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    try:
        invoice = create_draft_invoice_from_won(opportunity.pk)
    except ValidationError as exc:
        messages.error(
            request,
            exc.messages[0] if exc.messages else "Could not create the invoice.",
        )
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    messages.success(
        request,
        f"Draft invoice {invoice.number} created from “{opportunity.title}”.",
    )
    if _can_view_invoices(request.user):
        return redirect("finance:invoice_detail", pk=invoice.pk)
    # Invoices are finance-only (01 §5): marketing returns to the deal, where
    # the new draft is listed, instead of hitting a 403.
    return redirect("sales:opportunity_detail", pk=opportunity.pk)


# ---------------------------------------------------------------------------
# POST-only actions
# ---------------------------------------------------------------------------
@login_required
def opportunity_stage(request, pk):
    """Stage dropdown → ``sales.services.update_stage`` (same stage = no-op)."""
    opportunity = _get_opportunity(pk)
    if opportunity is None:
        return _missing_opportunity(request)
    if request.method != "POST":
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    form = StageMoveForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a valid sales stage.")
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    new_stage = form.cleaned_data["stage"]
    try:
        event = update_stage(pk, new_stage, user=request.user)
    except ValidationError as exc:
        messages.error(
            request,
            exc.messages[0] if exc.messages else "Could not move that deal.",
        )
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    label = SalesStage(new_stage).label
    if event is None:
        messages.info(
            request,
            f"“{opportunity.title}” is already in {label}; no change recorded.",
        )
    else:
        messages.success(
            request,
            f"“{opportunity.title}” moved to {label}.",
        )

    fallback = reverse("sales:pipeline") + f"?stage={new_stage}"
    return redirect(_safe_next(request, fallback))


@login_required
def opportunity_follow_up(request, pk):
    """Follow-up note → ``sales.services.follow_up`` (returned note → toast)."""
    opportunity = _get_opportunity(pk)
    if opportunity is None:
        return _missing_opportunity(request)
    if request.method != "POST":
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    form = FollowUpForm(request.POST)
    if not form.is_valid():
        messages.error(request, "A follow-up needs a note.")
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    try:
        result = follow_up(pk, form.cleaned_data["note"], request.user)
    except ValidationError as exc:
        messages.error(
            request,
            exc.messages[0] if exc.messages else "Could not log that follow-up.",
        )
        return redirect("sales:opportunity_detail", pk=opportunity.pk)

    # The note itself is not persisted (no schema field); it is shown back as
    # a toast and the activity log below lists StageEvents instead.
    messages.success(
        request,
        f"Follow-up noted for “{opportunity.title}”: {result['note']}",
    )
    return redirect("sales:opportunity_detail", pk=opportunity.pk)


# ---------------------------------------------------------------------------
# Analytics + customer history
# ---------------------------------------------------------------------------
@login_required
def sales_analytics(request):
    """Compatibility route for the sales analytics board.

    The actual analytics page is ``dashboard:marketing_analytics``; keeping
    this redirect means old bookmarks and the route matrix still resolve
    without a second implementation drifting from the dashboard view.
    """
    return redirect("dashboard:marketing_analytics")


customer_history = stub_page("Customer purchase history", name="customer_history")
