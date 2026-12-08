"""K5/K6/K8 — campaign list, 4-step builder and one-click queue (WP-3.7).

Routes are fixed by the W1 map (01 §6.8). Role access is enforced centrally by
``core.middleware.RoleRouteMiddleware`` / ``core.gating`` (MANAGER +
MARKETING); ``login_required`` keeps anonymous visitors on the normal
``/login/?next=…`` path.

The heavy lifting lives in ``automation.services_campaigns``:
``resolve_recipients`` is shared by the preview endpoint and the queue, so the
number shown to the user is exactly the number snapshotted into the job.
"""

from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render

from automation.api import serialize_segment_preview
from automation.forms import CampaignForm
from automation.models import Campaign, FestivalEvent, NotificationJob
from automation.services_campaigns import (
    PREVIEW_SAMPLE_SIZE,
    describe_segment,
    queue_campaign,
    resolve_recipients,
    segment_from_params,
    sms_segment_count,
)
from automation.services_festival import suggest_campaign


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_campaign(pk):
    return Campaign.objects.filter(pk=pk).first()


def _missing_campaign(request):
    messages.error(request, "That campaign no longer exists.")
    return redirect("automation:campaign_list")


def _festival_from_request(request):
    """The ``?festival=<id>`` prefill source (GET on create, POST after it)."""
    raw = request.POST.get("festival") or request.GET.get("festival") or ""
    if not str(raw).isdigit():
        return None
    return FestivalEvent.objects.filter(pk=int(raw)).first()


def _status_counts():
    """Global counts for the list header (one aggregate query)."""
    row = Campaign.objects.aggregate(
        total=Count("id"),
        draft=Count("id", filter=Q(status=Campaign.CampaignStatus.DRAFT)),
        scheduled=Count(
            "id", filter=Q(status=Campaign.CampaignStatus.SCHEDULED)
        ),
        queued=Count("id", filter=Q(status=Campaign.CampaignStatus.QUEUED)),
        sent=Count("id", filter=Q(status=Campaign.CampaignStatus.SENT)),
    )
    return {
        "total": row["total"],
        "draft": row["draft"],
        "scheduled": row["scheduled"],
        "queued": row["queued"],
        "sent": row["sent"],
    }


def _builder_context(form, campaign=None):
    """Preview values for the numbered cards (count, names, SMS segments)."""
    segment = form.current_segment()
    audience = resolve_recipients(segment)
    count = audience.count()
    sample = list(audience[:PREVIEW_SAMPLE_SIZE])
    sample_name = sample[0].name if sample else "Nusrat"
    sample_company = sample[0].company if sample else "Nusrat Enterprise"

    body = form["body_template"].value() or ""
    preview_body = (
        body.replace("{name}", sample_name)
        .replace("{company}", sample_company)
        .strip()
    )
    return {
        "form": form,
        "campaign": campaign,
        "is_edit": campaign is not None,
        "segment": segment,
        "audience_label": describe_segment(segment),
        "audience_count": count,
        "sample_recipients": sample,
        "sample_name": sample_name,
        "sample_company": sample_company,
        "preview_subject": (form["subject"].value() or ""),
        "preview_body": preview_body or "Your message preview appears here.",
        "sms_length": len(body),
        "sms_segments": sms_segment_count(body),
        "queue_message": (
            f"This will queue “{campaign.name}” for {count} "
            f"recipient{'s' if count != 1 else ''} now. "
            "The worker delivers it in the background."
            if campaign is not None
            else ""
        ),
        "queue_modal_id": (
            f"send-campaign-{campaign.pk}" if campaign is not None else ""
        ),
    }


# ---------------------------------------------------------------------------
# K5 — campaign list
# ---------------------------------------------------------------------------
@login_required
def campaign_list(request):
    query = (request.GET.get("q") or "").strip()
    channel = (request.GET.get("channel") or "").strip().upper()
    status = (request.GET.get("status") or "").strip().upper()

    jobs = NotificationJob.objects.select_related("campaign").order_by(
        "-created_at", "-id"
    )
    campaigns = Campaign.objects.select_related("created_by", "festival").annotate(
        job_count=Count("jobs", distinct=True)
    )
    if query:
        campaigns = campaigns.filter(name__icontains=query)
    if channel in Campaign.CampaignChannel.values:
        campaigns = campaigns.filter(channel=channel)
    else:
        channel = ""
    if status in Campaign.CampaignStatus.values:
        campaigns = campaigns.filter(status=status)
    else:
        status = ""

    campaigns = list(campaigns.prefetch_related(
        Prefetch("jobs", queryset=jobs, to_attr="recent_jobs")
    ))

    # The confirm modal must show the exact audience size. Counts are cached by
    # segment so ten drafts with the same filter cost one COUNT, not ten.
    sendable = {
        Campaign.CampaignStatus.DRAFT,
        Campaign.CampaignStatus.SCHEDULED,
    }
    audience_cache = {}
    for campaign in campaigns:
        if campaign.status not in sendable:
            continue
        key = json.dumps(campaign.segment or {}, sort_keys=True)
        if key not in audience_cache:
            audience_cache[key] = resolve_recipients(campaign.segment).count()
        count = audience_cache[key]
        campaign.audience_count = count
        campaign.modal_id = f"send-campaign-{campaign.pk}"
        campaign.queue_message = (
            f"This will queue “{campaign.name}” for {count} "
            f"recipient{'s' if count != 1 else ''} now. "
            "The worker delivers it in the background."
        )

    return render(
        request,
        "automation/campaign_list.html",
        {
            "page_title": "Campaigns",
            "campaigns": campaigns,
            "total_count": len(campaigns),
            "counts": _status_counts(),
            "query": query,
            "channel_selected": channel,
            "status_selected": status,
            "channel_options": Campaign.CampaignChannel.choices,
            "status_options": Campaign.CampaignStatus.choices,
            "has_filters": bool(query or channel or status),
            "sendable_statuses": {
                Campaign.CampaignStatus.DRAFT,
                Campaign.CampaignStatus.SCHEDULED,
            },
        },
    )


# ---------------------------------------------------------------------------
# K6 — builder (create + edit share one page)
# ---------------------------------------------------------------------------
@login_required
def campaign_create(request):
    festival = _festival_from_request(request)
    if request.method == "POST":
        form = CampaignForm(request.POST)
        if form.is_valid():
            campaign = form.save(commit=False)
            campaign.created_by = request.user
            if festival is not None:
                campaign.festival = festival
            campaign.save()
            verb = (
                "scheduled"
                if campaign.status == Campaign.CampaignStatus.SCHEDULED
                else "saved as a draft"
            )
            messages.success(request, f"Campaign “{campaign.name}” {verb}.")
            return redirect("automation:campaign_list")
    else:
        initial = suggest_campaign(festival) if festival else None
        form = CampaignForm(initial=initial)

    context = _builder_context(form)
    context["festival"] = festival
    context["festival_id"] = festival.pk if festival else ""
    context["page_title"] = "New campaign"
    return render(request, "automation/campaign_form.html", context)


@login_required
def campaign_edit(request, pk):
    campaign = _get_campaign(pk)
    if campaign is None:
        return _missing_campaign(request)
    if campaign.status in {
        Campaign.CampaignStatus.QUEUED,
        Campaign.CampaignStatus.SENT,
    }:
        messages.error(
            request,
            "A queued or sent campaign can no longer be edited.",
        )
        return redirect("automation:campaign_list")

    if request.method == "POST":
        form = CampaignForm(request.POST, instance=campaign)
        if form.is_valid():
            campaign = form.save()
            messages.success(request, f"Campaign “{campaign.name}” updated.")
            return redirect("automation:campaign_list")
    else:
        form = CampaignForm(instance=campaign)

    context = _builder_context(form, campaign=campaign)
    context["page_title"] = f"Edit {campaign.name}"
    return render(request, "automation/campaign_form.html", context)


# ---------------------------------------------------------------------------
# K8 — one-click "Send now"
# ---------------------------------------------------------------------------
@login_required
def campaign_queue(request, pk):
    campaign = _get_campaign(pk)
    if campaign is None:
        return _missing_campaign(request)
    if request.method != "POST":
        return redirect("automation:campaign_list")

    try:
        job = queue_campaign(campaign, user=request.user)
    except ValidationError as exc:
        messages.error(
            request,
            exc.messages[0] if exc.messages else "Could not queue that campaign.",
        )
        return redirect("automation:campaign_list")

    count = job.payload.get("count", 0)
    messages.success(
        request,
        f"Queued for {count} recipient{'s' if count != 1 else ''}.",
    )
    # Post/Redirect/Get into the progress page so the toast and the live
    # counters sit together (the campaign row still shows the QUEUED badge).
    return redirect("automation:job_detail", pk=job.pk)


# ---------------------------------------------------------------------------
# Live audience preview (JSON)
# ---------------------------------------------------------------------------
@login_required
def segment_preview(request):
    segment = segment_from_params(request.GET)
    audience = resolve_recipients(segment)
    count = audience.count()
    sample = list(audience[:PREVIEW_SAMPLE_SIZE])
    return JsonResponse(serialize_segment_preview(segment, sample, count))