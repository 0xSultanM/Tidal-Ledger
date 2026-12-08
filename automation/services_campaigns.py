"""Campaign audience resolution and one-click queueing (WP-3.7).

The builder stores an audience *filter*, not a recipient list::

    {"loyal": true, "area": "Dhaka", "stage": "WON"}

All keys are optional and ANDed together. ``{}`` means "every active
customer". :func:`resolve_recipients` is the single resolver shared by the
live preview endpoint and :func:`queue_campaign`, which is why the preview
count and the queued snapshot can never disagree.

``queue_campaign`` is deliberately small and bounded: resolve at most a few
hundred customers, snapshot them into one ``NotificationJob.payload`` JSON
document, mark the campaign ``QUEUED`` and return. Delivery is the worker's
job (WP-3.8), so the request acknowledges well inside the 2 s NFR.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone

from automation.models import Campaign, NotificationJob
from support.models import Customer

#: The whole SMS counter is defined here so template, form and tests agree.
SMS_SEGMENT_SIZE = 160
#: ``Customer.is_loyal`` default (3 WON deals) — the segment resolver mirrors it.
LOYAL_MIN_WON_DEALS = 3
#: How many sample names the live preview returns to the browser.
PREVIEW_SAMPLE_SIZE = 5

VALID_STAGES = {
    "NEW_LEAD",
    "CONTACTED",
    "QUALIFIED",
    "PROPOSAL_SENT",
    "NEGOTIATION",
    "WON",
    "LOST",
}
TRUTHY = {"1", "true", "on", "yes"}


def _is_truthy(value) -> bool:
    return str(value).strip().lower() in TRUTHY


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------
def sms_segment_count(text: str | None) -> int:
    """Return the number of 160-character SMS segments in ``text``.

    Empty text is zero segments; any non-empty text is at least one segment.
    """
    text = text or ""
    if not text:
        return 0
    return (len(text) + SMS_SEGMENT_SIZE - 1) // SMS_SEGMENT_SIZE


def clean_segment(*, loyal=False, area="", stage="") -> dict:
    """Build the documented JSON shape, dropping empty filters."""
    segment: dict = {}
    if _is_truthy(loyal):
        segment["loyal"] = True
    area = (area or "").strip()
    if area:
        segment["area"] = area
    stage = (stage or "").strip().upper()
    if stage in VALID_STAGES:
        segment["stage"] = stage
    return segment


def segment_from_params(params) -> dict:
    """Parse ``?loyal=&area=&stage=`` (the preview endpoint) into a segment."""
    loyal = str(params.get("loyal", "")).lower() in {"1", "true", "on", "yes"}
    return clean_segment(
        loyal=loyal,
        area=params.get("area", ""),
        stage=params.get("stage", ""),
    )


def describe_segment(segment: dict) -> str:
    """Human summary for the builder: ``Loyal customers · Dhaka · Won``."""
    parts = []
    if _is_truthy(segment.get("loyal")):
        parts.append("Loyal customers")
    if segment.get("area"):
        parts.append(segment["area"])
    if segment.get("stage"):
        parts.append(segment["stage"].replace("_", " ").title())
    return " · ".join(parts) or "All active customers"


# ---------------------------------------------------------------------------
# Audience resolver
# ---------------------------------------------------------------------------
def resolve_recipients(segment: dict | None):
    """Return active customers matching ``segment`` (ordered, de-duplicated).

    ``loyal`` uses the same rule as :meth:`support.models.Customer.is_loyal`:
    at least three WON sales opportunities. ``stage`` matches the customer's
    *latest* opportunity (never an old one). The queryset also annotates
    ``latest_stage`` so the snapshot does not need a query per row.
    """
    from sales.models import SalesOpportunity, SalesStage

    segment = segment or {}
    latest_stage = Subquery(
        SalesOpportunity.objects.filter(customer=OuterRef("pk"))
        .order_by("-created_at", "-id")
        .values("stage")[:1]
    )
    queryset = Customer.objects.filter(is_active=True).annotate(
        latest_stage=latest_stage,
        won_deals=Count(
            "opportunities",
            filter=Q(opportunities__stage=SalesStage.WON),
            distinct=True,
        ),
    )

    if _is_truthy(segment.get("loyal")):
        queryset = queryset.filter(won_deals__gte=LOYAL_MIN_WON_DEALS)
    if segment.get("area"):
        queryset = queryset.filter(area__iexact=str(segment["area"]).strip())
    stage = str(segment.get("stage") or "").strip().upper()
    if stage in VALID_STAGES:
        queryset = queryset.filter(latest_stage=stage)

    return queryset.order_by("name", "pk")


def segment_count(segment: dict | None) -> int:
    """The preview number (one ``COUNT(*)`` query)."""
    return resolve_recipients(segment).count()


def snapshot_recipient(customer) -> dict:
    """One compact recipient row stored in ``NotificationJob.payload``."""
    return {
        "customer_id": customer.pk,
        "name": customer.name,
        "company": customer.company,
        "email": customer.email,
        "phone": customer.phone,
        "area": customer.area,
        "stage": getattr(customer, "latest_stage", "") or "",
    }


def build_job_payload(campaign: Campaign, recipients, user=None) -> dict:
    """The complete, self-contained snapshot the worker will drain."""
    return {
        "campaign_id": campaign.pk,
        "campaign_name": campaign.name,
        "channel": campaign.channel,
        "subject": campaign.subject,
        "body_template": campaign.body_template,
        "segment": campaign.segment or {},
        "scheduled_at": (
            campaign.scheduled_at.isoformat() if campaign.scheduled_at else None
        ),
        "queued_at": timezone.now().isoformat(),
        "queued_by": getattr(user, "pk", None),
        "count": len(recipients),
        "recipients": [snapshot_recipient(customer) for customer in recipients],
    }


# ---------------------------------------------------------------------------
# The one-click demo
# ---------------------------------------------------------------------------
@transaction.atomic
def queue_campaign(campaign: Campaign, user=None) -> NotificationJob:
    """Snapshot the audience and enqueue one ``PENDING`` campaign job.

    Runs in one transaction with a row lock so two "Send now" clicks cannot
    enqueue the same draft twice. Raises :class:`ValidationError` when the
    campaign is already queued/sent.
    """
    locked = Campaign.objects.select_for_update().get(pk=campaign.pk)
    if locked.status not in {
        Campaign.CampaignStatus.DRAFT,
        Campaign.CampaignStatus.SCHEDULED,
    }:
        raise ValidationError(
            f"“{locked.name}” is already {locked.get_status_display().lower()}."
        )

    recipients = list(resolve_recipients(locked.segment))
    job = NotificationJob.objects.create(
        kind="CAMPAIGN",
        campaign=locked,
        status=NotificationJob.JobStatus.PENDING,
        payload=build_job_payload(locked, recipients, user),
    )
    locked.status = Campaign.CampaignStatus.QUEUED
    locked.save(update_fields=["status", "updated_at"])

    # Keep the instance the caller passed in in sync for the redirect/toast.
    campaign.status = locked.status
    return job