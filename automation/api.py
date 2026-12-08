"""JSON payloads for campaign previews and lists (WP-3.7).

Serializers are plain functions returning dictionaries: no DRF, no extra
dependency, and the same shape can be unit-tested without a request.
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from automation.services_campaigns import snapshot_recipient


def _iso(value):
    return value.isoformat() if value else None


def _job_channel(job) -> str:
    """The channel stored in the job snapshot (fallback: campaign channel)."""
    payload = job.payload if isinstance(job.payload, dict) else {}
    return str(
        payload.get("channel") or getattr(job.campaign, "channel", "") or ""
    ).upper()


def serialize_log_row(job) -> dict:
    """One K9 send-log row (also the CSV row shape)."""
    created = timezone.localtime(job.created_at) if job.created_at else None
    return {
        "Job": job.pk,
        "Campaign": (
            job.campaign.name if getattr(job, "campaign", None) is not None else ""
        ),
        "Channel": _job_channel(job),
        "Status": job.get_status_display(),
        "Sent": getattr(job, "ok_count", 0) or 0,
        "Failed": getattr(job, "fail_count", 0) or 0,
        "Recipients": int((job.payload or {}).get("count") or 0),
        "Created": created.strftime("%d/%m/%Y %H:%M") if created else "",
    }


def log_summary(jobs) -> dict:
    """Aggregate batch counters for the K9 header.

    Expects the annotated log queryset (``ok_count`` / ``fail_count``) and
    aggregates in the database, so a large filtered set is still two queries.
    """
    totals = jobs.aggregate(sent=Sum("ok_count"), failed=Sum("fail_count"))
    return {
        "jobs": jobs.count(),
        "sent": totals["sent"] or 0,
        "failed": totals["failed"] or 0,
    }


def serialize_recipient(customer) -> dict:
    """One audience row in a preview response."""
    return snapshot_recipient(customer)


def serialize_campaign(campaign) -> dict:
    """Campaign summary used by the list rows / future API clients."""
    return {
        "id": campaign.pk,
        "name": campaign.name,
        "channel": campaign.channel,
        "status": campaign.status,
        "segment": campaign.segment or {},
        "subject": campaign.subject,
        "scheduled_at": _iso(campaign.scheduled_at),
        "sent_count": campaign.sent_count,
        "failed_count": campaign.failed_count,
        "job_count": getattr(campaign, "job_count", None),
        "created_at": _iso(campaign.created_at),
    }


def serialize_segment_preview(segment, recipients, count) -> dict:
    """The live-preview payload: exact count plus a small sample of names.

    ``count`` is the full audience size; ``recipients`` is deliberately a
    sample (the queueing snapshot is the authoritative full list).
    """
    sample = list(recipients)
    return {
        "count": count,
        "segment": segment or {},
        "sample_size": len(sample),
        "recipients": [serialize_recipient(customer) for customer in sample],
    }


def serialize_festival(event, *, today) -> dict:
    """One upcoming festival row plus its suggested campaign window.

    ``window_start`` is ``remind_before_days`` ahead of the event (the same
    lead time the suggest-campaign flow uses); ``window_open`` tells the
    dashboard whether it is already time to schedule.
    """
    days_until = (event.date - today).days
    window_start = event.date - timedelta(days=event.remind_before_days)
    return {
        "id": event.pk,
        "name": event.name,
        "date": event.date.isoformat(),
        "kind": event.kind,
        "kind_label": event.get_kind_display(),
        "greeting_tag": event.greeting_tag,
        "days_until": days_until,
        "remind_before_days": event.remind_before_days,
        "window_start": window_start.isoformat(),
        "window_end": event.date.isoformat(),
        "window_open": days_until <= event.remind_before_days,
        "campaign_count": int(getattr(event, "campaign_count", 0) or 0),
    }
