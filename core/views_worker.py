"""Vercel Cron entry point for the outbox worker (01 §2.5).

``manage.py runworker`` and this endpoint both call
``automation.services_send.drain_once()`` — one code path, two triggers. The
endpoint is deliberately *not* session-authenticated: a scheduler has no
cookie. Authentication is the shared ``X-Cron-Secret`` header checked against
``settings.WORKER_CRON_SECRET`` (constant-time compare). It is CSRF-exempt
because no browser/session participates, but every request still needs the
secret — a missing or wrong value is a 403.

Vercel Cron issues ``GET`` requests and injects ``Authorization: Bearer
<CRON_SECRET>`` when that environment variable is set, so both shapes are
accepted. The documented manual contract remains ``POST`` + ``X-Cron-Secret``.
"""

from __future__ import annotations

import hmac
import logging

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from automation.models import NotificationJob
from automation.services_send import drain_once, job_counts

logger = logging.getLogger(__name__)

MAX_JOBS_PER_RUN = 3


def _supplied_secret(request) -> str:
    secret = request.headers.get("X-Cron-Secret", "").strip()
    if secret:
        return secret

    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer":
        return token.strip()
    return ""


def _secret_is_valid(request) -> bool:
    expected = str(getattr(settings, "WORKER_CRON_SECRET", "") or "")
    supplied = _supplied_secret(request)
    if not expected or not supplied:
        return False
    return hmac.compare_digest(supplied, expected)


@csrf_exempt
def worker_run(request):
    """Drain up to ``MAX_JOBS_PER_RUN`` pending jobs and return JSON counts."""
    if request.method not in {"GET", "POST"}:
        return JsonResponse(
            {"error": "method not allowed; use GET (Vercel Cron) or POST"},
            status=405,
        )

    if not _secret_is_valid(request):
        return JsonResponse(
            {"error": "invalid or missing X-Cron-Secret"},
            status=403,
        )

    jobs: list[dict] = []
    sent = failed = 0
    try:
        for _ in range(MAX_JOBS_PER_RUN):
            job = drain_once()
            if job is None:
                break
            counts = job_counts(job)
            sent += counts["sent"]
            failed += counts["failed"]
            jobs.append(
                {
                    "id": job.pk,
                    "status": str(job.status),
                    "error": job.error_text or "",
                    "sent": counts["sent"],
                    "failed": counts["failed"],
                }
            )
    except Exception:  # pragma: no cover - drain_once already guards per job
        logger.exception("Cron worker run failed")
        return JsonResponse({"error": "worker run failed"}, status=503)

    pending = NotificationJob.objects.filter(
        status=NotificationJob.JobStatus.PENDING
    ).count()

    return JsonResponse(
        {
            "ok": True,
            "drained": len(jobs),
            "sent": sent,
            "failed": failed,
            "pending": pending,
            "jobs": jobs,
        }
    )