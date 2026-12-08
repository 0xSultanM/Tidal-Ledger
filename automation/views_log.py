"""K9 — send log with batch filters, pagination and CSV export (WP-4.6).

This is the audit view over the outbox: one row per ``NotificationJob`` with
the per-message ``RecipientLog`` counters annoted in a single query, plus
campaign/status filters and a CSV export that honours the same filters.

The existing job progress pages (``views_jobs``) remain the drill-down; every
row here links to ``automation:job_detail``. Access is MANAGER + MARKETING
(01 §5), enforced with ``role_required`` here as well as centrally by the
orchestrator's route map.
"""

from __future__ import annotations

from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse

from accounts.models import Role
from automation.api import log_summary, serialize_log_row
from automation.models import Campaign, NotificationJob
from core.csvio import write_csv
from core.mixins import role_required

PAGE_SIZE = 25

#: Stable CSV column order shared by the export and its tests.
LOG_CSV_HEADER = [
    "Job",
    "Campaign",
    "Channel",
    "Status",
    "Sent",
    "Failed",
    "Recipients",
    "Created",
]


def _job_queryset():
    """Jobs with sent/failed counters annotated from RecipientLog."""
    return NotificationJob.objects.select_related("campaign").annotate(
        ok_count=Count("recipients", filter=Q(recipients__ok=True)),
        fail_count=Count("recipients", filter=Q(recipients__ok=False)),
    )


def _filter_values(request):
    """Parse and validate the K9 filter query string."""
    query = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip().upper()
    if status not in NotificationJob.JobStatus.values:
        status = ""

    raw_campaign = (
        request.GET.get("campaign") or request.GET.get("campaign_id") or ""
    ).strip()
    campaign_id = int(raw_campaign) if raw_campaign.isdigit() else None
    if campaign_id is not None and not Campaign.objects.filter(pk=campaign_id).exists():
        campaign_id = None

    return query, status, campaign_id


def _filtered_jobs(request):
    """The filtered log queryset (used by both the page and the CSV)."""
    query, status, campaign_id = _filter_values(request)
    jobs = _job_queryset()
    if query:
        jobs = jobs.filter(
            Q(campaign__name__icontains=query) | Q(kind__icontains=query)
        )
    if status:
        jobs = jobs.filter(status=status)
    if campaign_id is not None:
        jobs = jobs.filter(campaign_id=campaign_id)
    return jobs.order_by("-created_at", "-id"), query, status, campaign_id


def _campaign_choices():
    """Campaigns that actually appear in the log, alphabetically."""
    return (
        Campaign.objects.filter(jobs__isnull=False)
        .distinct()
        .order_by("name", "pk")
    )


def _querystring_without_page(request) -> str:
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _export_url(request) -> str:
    query = _querystring_without_page(request)
    url = reverse("automation:log_export")
    return f"{url}?{query}" if query else url


@role_required(Role.MANAGER, Role.MARKETING)
def log_list(request):
    from django.core.paginator import Paginator

    jobs, query, status, campaign_id = _filtered_jobs(request)
    summary = log_summary(jobs)
    paginator = Paginator(jobs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "automation/log_list.html",
        {
            "page_title": "Send log",
            "jobs": page_obj.object_list,
            "page_obj": page_obj,
            "total_count": paginator.count,
            "summary": summary,
            "query": query,
            "status_selected": status,
            "status_options": NotificationJob.JobStatus.choices,
            "campaign_selected": str(campaign_id) if campaign_id else "",
            "campaign_options": _campaign_choices(),
            "has_filters": bool(query or status or campaign_id),
            "querystring": _querystring_without_page(request),
            "export_url": _export_url(request),
            "queued_count": NotificationJob.objects.filter(
                status=NotificationJob.JobStatus.PENDING
            ).count(),
        },
    )


@role_required(Role.MANAGER, Role.MARKETING)
def log_export(request):
    jobs, *_ = _filtered_jobs(request)
    rows = (serialize_log_row(job) for job in jobs)
    return write_csv(LOG_CSV_HEADER, rows, filename="send-log.csv")