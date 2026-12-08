"""K9 — job list and job progress pages (WP-3.8).

The worker drains ``NotificationJob`` rows; these two pages are the read-only
window onto that outbox:

* ``job_list`` — newest jobs with campaign, channel, status and counters.
* ``job_detail`` — one job's counters + paginated per-message evidence trail.

``?fragment=1`` returns only the progress partial (the HTML swap target for a
client refresh), and ``?status=1`` returns a small JSON summary the existing
5 s ``data-poll`` helper drops into the live status line.

Access is MANAGER + MARKETING (01 §5). The views use ``role_required`` as well
as the central route map so the pages stay safe even before the orchestrator
registers the new URL names in ``core/gating.py``.
"""

from __future__ import annotations

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render

from accounts.models import Role
from automation.models import NotificationJob, RecipientLog
from automation.services_send import job_counts
from core.mixins import role_required

PAGE_SIZE = 25


def _querystring_without_page(request) -> str:
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _job_queryset():
    return NotificationJob.objects.select_related("campaign").annotate(
        ok_count=Count("recipients", filter=Q(recipients__ok=True)),
        fail_count=Count("recipients", filter=Q(recipients__ok=False)),
    )


def _job_or_none(pk):
    return _job_queryset().filter(pk=pk).first()


def _status_text(job, counts=None) -> str:
    counts = counts or job_counts(job)
    return (
        f"{job.get_status_display()} · {counts['sent']} sent · "
        f"{counts['failed']} failed"
    )


@role_required(Role.MANAGER, Role.MARKETING)
def job_list(request):
    query = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip().upper()

    jobs = _job_queryset()
    if query:
        jobs = jobs.filter(
            Q(campaign__name__icontains=query) | Q(kind__icontains=query)
        )
    if status in NotificationJob.JobStatus.values:
        jobs = jobs.filter(status=status)
    else:
        status = ""
    jobs = jobs.order_by("-created_at", "-id")

    paginator = Paginator(jobs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "automation/job_list.html",
        {
            "page_title": "Send log",
            "jobs": page_obj.object_list,
            "page_obj": page_obj,
            "total_count": paginator.count,
            "query": query,
            "status_selected": status,
            "status_options": NotificationJob.JobStatus.choices,
            "has_filters": bool(query or status),
            "querystring": _querystring_without_page(request),
            "queued_count": NotificationJob.objects.filter(
                status=NotificationJob.JobStatus.PENDING
            ).count(),
        },
    )


@role_required(Role.MANAGER, Role.MARKETING)
def job_detail(request, pk):
    job = _job_or_none(pk)
    if job is None:
        # Consistent with the other detail screens: a missing record returns to
        # the module list rather than a 404 page (keeps the role-matrix contract).
        messages.info(request, "That job no longer exists.")
        return redirect("automation:job_list")

    counts = job_counts(job)
    audience_count = int((job.payload or {}).get("count") or 0)
    finished = job.status in {
        NotificationJob.JobStatus.DONE,
        NotificationJob.JobStatus.FAILED,
    }

    summary = {
        "value": _status_text(job, counts),
        "status": job.status,
        "sent": counts["sent"],
        "failed": counts["failed"],
        "audience": audience_count,
        "finished": finished,
    }

    if request.GET.get("status") == "1":
        return JsonResponse(summary)

    result = (request.GET.get("result") or "").strip().lower()
    if result not in {"ok", "failed"}:
        result = ""
    logs = RecipientLog.objects.filter(job=job)
    if result == "ok":
        logs = logs.filter(ok=True)
    elif result == "failed":
        logs = logs.filter(ok=False)
    logs = logs.order_by("created_at", "pk")

    paginator = Paginator(logs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "page_title": f"Job #{job.pk}",
        "job": job,
        "campaign": job.campaign,
        "channel": str((job.payload or {}).get("channel") or "").upper(),
        "audience_count": audience_count,
        "sent_count": counts["sent"],
        "failed_count": counts["failed"],
        "finished": finished,
        "page_obj": page_obj,
        "logs": page_obj.object_list,
        "log_total": paginator.count,
        "result_selected": result,
        "querystring": _querystring_without_page(request),
        "poll_status_url": f"{request.path}?status=1",
    }

    if request.GET.get("fragment") == "1":
        return render(request, "automation/_job_progress.html", context)
    return render(request, "automation/job_detail.html", context)