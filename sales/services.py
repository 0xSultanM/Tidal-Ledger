"""Sales / CRM pipeline business rules (WP-1.8).

Thin functions over :class:`sales.models.SalesOpportunity`; the stage-event
audit row is written by the model method, so the service only adds the
cross-app bit (a draft invoice from a WON deal).

Follow-up notes: the frozen schema has no note model and ``StageEvent`` is an
audit row, not a thread. ``follow_up()`` therefore returns the note to the
caller (for a toast / future ticket-style thread) and only bumps
``updated_at``; note persistence is out of scope until a schema change.
"""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from sales.models import SalesOpportunity, SalesStage


def update_stage(opportunity_id, stage, user=None):
    """Move an opportunity to ``stage``; returns the new ``StageEvent``.

    Delegates to ``SalesOpportunity.update_stage()`` (which stamps ``closed_at``
    for WON/LOST and clears it when reopening). Same-stage calls are no-ops
    returning ``None``. When the result is WON the caller can offer
    :func:`create_draft_invoice_from_won`.
    """
    try:
        SalesStage(stage)
    except ValueError as exc:
        raise ValidationError(f"Unknown sales stage: {stage!r}.") from exc

    opportunity = SalesOpportunity.objects.get(pk=opportunity_id)
    return opportunity.update_stage(stage, user=user)


def follow_up(opportunity_id, note, user=None):
    """Record an attempted follow-up *without* persisting the note.

    The frozen schema has no follow-up/note model, so this returns
    ``{"opportunity", "note", "at"}`` for the UI and bumps the opportunity's
    ``updated_at`` (the only persistence the schema allows). ``lost_reason`` is
    deliberately untouched — it belongs to the LOST transition, not to notes.
    """
    note = str(note or "").strip()
    if not note:
        raise ValidationError("A follow-up needs a note.")
    opportunity = SalesOpportunity.objects.get(pk=opportunity_id)
    opportunity.save(update_fields=["updated_at"])
    return {
        "opportunity": opportunity,
        "note": note,
        "at": timezone.now(),
    }


@transaction.atomic
def create_draft_invoice_from_won(opportunity_id):
    """Create (or return) the DRAFT invoice for a WON opportunity.

    One line: ``Deal: <title>``, quantity 1, unit price = ``opportunity.amount``.
    Blocked unless the deal is WON. The schema has no opportunity→invoice FK,
    so an existing draft is recognised by customer + that line description and
    returned unchanged (idempotent double-click).
    """
    from finance.models import Invoice, InvoiceStatus
    from finance.services import create_invoice

    opportunity = SalesOpportunity.objects.get(pk=opportunity_id)
    if opportunity.stage != SalesStage.WON:
        raise ValidationError(
            "Only a WON opportunity can be invoiced "
            f"(currently {opportunity.get_stage_display()})."
        )

    description = f"Deal: {opportunity.title}"
    existing = (
        Invoice.objects.filter(
            customer=opportunity.customer,
            status=InvoiceStatus.DRAFT,
            lines__description=description,
        )
        .distinct()
        .order_by("id")
        .first()
    )
    if existing is not None:
        return existing

    return create_invoice(
        opportunity.customer,
        [
            {
                "description": description,
                "quantity": 1,
                "unit_price": opportunity.amount,
            }
        ],
        due_on=timezone.localdate() + timedelta(days=30),
    )