"""Outbox worker: claim a ``NotificationJob`` and deliver it (WP-3.8).

Delivery semantics (01 §2.5, 03 §3 WP-3.8):

* **Email** is real — ``django.core.mail.send_mail`` uses whatever
  ``EMAIL_BACKEND`` settings configure (console locally, SMTP/Gmail later).
* **SMS** is *simulated*: there is no affordable BD gateway, so the message is
  printed to the console **and** recorded as a successful ``RecipientLog`` row
  whose ``error`` reads ``"SIMULATED: no gateway configured"``. That marker is
  the honest integration boundary the report describes.
* ``BOTH`` sends the real email and the simulated SMS, logging one row each.

A per-recipient failure (e.g. SMTP rejects one address) is caught, recorded as
``RecipientLog(ok=False, error=…)`` and counted in ``failed``; the rest of the
batch still sends and the job ends ``DONE`` (partial success). Only an
unexpected exception *outside* the per-message send marks the whole job
``FAILED`` — the try/except around :func:`process_job` guarantees a job never
stays stuck in ``RUNNING``.

Claims are atomic: :func:`drain_once` locks the next ``PENDING`` row with
``select_for_update(skip_locked=True)`` inside one transaction and flips it to
``RUNNING`` before any network work. A second worker therefore sees no row (or
skips the locked one on Postgres) and gets ``None``.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from automation.models import Campaign, NotificationJob, RecipientLog

logger = logging.getLogger(__name__)

#: Explicit marker stored on every simulated SMS row (and printed to console).
SIMULATED_SMS_MARKER = "SIMULATED: no gateway configured"

EMAIL_CHANNELS = {"EMAIL", "BOTH"}
SMS_CHANNELS = {"SMS", "BOTH"}
KNOWN_CHANNELS = EMAIL_CHANNELS | SMS_CHANNELS


# ---------------------------------------------------------------------------
# Rendering + payload helpers
# ---------------------------------------------------------------------------
def _text(value) -> str:
    return "" if value is None else str(value)


def render_template(text, recipient: dict) -> str:
    """Expand the documented ``{name}`` / ``{company}`` placeholders."""
    return (
        _text(text)
        .replace("{name}", _text(recipient.get("name")))
        .replace("{company}", _text(recipient.get("company")))
    )


def _read_payload(job: NotificationJob):
    payload = job.payload if isinstance(job.payload, dict) else {}
    recipients = payload.get("recipients") or []
    if not isinstance(recipients, list):
        raise ValueError("job payload 'recipients' must be a list")
    return payload, recipients


def _channel(job: NotificationJob, payload: dict) -> str:
    channel = payload.get("channel") or getattr(job.campaign, "channel", "") or ""
    channel = str(channel).upper()
    if channel not in KNOWN_CHANNELS:
        raise ValueError(f"Unsupported campaign channel: {channel!r}")
    return channel


def _subject(job: NotificationJob, payload: dict, recipient: dict) -> str:
    subject = payload.get("subject") or getattr(job.campaign, "subject", "") or ""
    return render_template(subject, recipient).strip() or "Campaign update"


def _log_email(recipient: dict) -> str:
    """A valid-ish address for the ``RecipientLog.email`` column."""
    email = _text(recipient.get("email")).strip()
    return email or "simulated@example.invalid"


# ---------------------------------------------------------------------------
# Per-message senders
# ---------------------------------------------------------------------------
def _send_email(job, recipient, subject, body) -> bool:
    email = _text(recipient.get("email")).strip()
    if not email:
        RecipientLog.objects.create(
            job=job,
            email="missing@example.invalid",
            ok=False,
            error="No email address on the recipient snapshot",
        )
        return False
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=False,
        )
    except Exception as exc:  # SMTP/auth/recipient rejection — one bad row only
        message = _text(exc) or type(exc).__name__
        RecipientLog.objects.create(
            job=job, email=email, ok=False, error=message[:255]
        )
        return False
    RecipientLog.objects.create(job=job, email=email, ok=True)
    return True


def _simulate_sms(job, recipient, body) -> None:
    email = _log_email(recipient)
    target = _text(recipient.get("phone")).strip() or email
    line = f"[SIMULATED SMS] to {target}: {body}"
    print(line, flush=True)
    logger.info(line)
    # ok=True: the simulation itself succeeded; the marker says it was not sent
    # through a real gateway.
    RecipientLog.objects.create(
        job=job, email=email, ok=True, error=SIMULATED_SMS_MARKER
    )


# ---------------------------------------------------------------------------
# Job dispatch
# ---------------------------------------------------------------------------
def _finish_campaign(job: NotificationJob, sent: int, failed: int) -> None:
    campaign = job.campaign
    if campaign is None:
        return
    Campaign.objects.filter(pk=campaign.pk).update(
        status=Campaign.CampaignStatus.SENT,
        sent_count=sent,
        failed_count=failed,
        updated_at=timezone.now(),
    )
    # Keep the in-memory instance in sync for the worker summary.
    campaign.status = Campaign.CampaignStatus.SENT
    campaign.sent_count = sent
    campaign.failed_count = failed


def send_campaign_job(job: NotificationJob) -> dict:
    """Deliver every recipient in ``job.payload``; return ``{sent, failed}``.

    Counters are **per message**: ``BOTH`` contributes two messages per
    recipient (one real email + one simulated SMS).
    """
    payload, recipients = _read_payload(job)
    channel = _channel(job, payload)
    body_source = payload.get("body_template") or ""
    sent = 0
    failed = 0

    for recipient in recipients:
        if not isinstance(recipient, dict):
            raise ValueError("recipient snapshot rows must be objects")
        subject = _subject(job, payload, recipient)
        body = render_template(body_source, recipient)

        if channel in EMAIL_CHANNELS:
            if _send_email(job, recipient, subject, body):
                sent += 1
            else:
                failed += 1

        if channel in SMS_CHANNELS:
            _simulate_sms(job, recipient, body or subject)
            sent += 1

    _finish_campaign(job, sent, failed)
    return {"sent": sent, "failed": failed}


def _error_text(exc: BaseException) -> str:
    message = _text(exc) or type(exc).__name__
    return f"{type(exc).__name__}: {message}"[:2000]


# ---------------------------------------------------------------------------
# Public worker API
# ---------------------------------------------------------------------------
def process_job(job: NotificationJob) -> NotificationJob:
    """Run one job (normally already claimed ``RUNNING``) and stamp DONE/FAILED.

    Returns the same instance with its final status. A ``DONE``/``FAILED`` job
    is never re-sent, so a duplicate direct call is a no-op; accepting
    ``PENDING`` keeps the helper usable on its own (the worker still claims
    atomically first).
    """
    if job.status not in {
        NotificationJob.JobStatus.PENDING,
        NotificationJob.JobStatus.RUNNING,
    }:
        return job

    try:
        send_campaign_job(job)
    except Exception as exc:  # anything outside a single message send
        text = _error_text(exc)
        NotificationJob.objects.filter(pk=job.pk).update(
            status=NotificationJob.JobStatus.FAILED,
            error_text=text,
            updated_at=timezone.now(),
        )
        job.status = NotificationJob.JobStatus.FAILED
        job.error_text = text
        logger.exception("Notification job %s failed", job.pk)
        return job

    NotificationJob.objects.filter(pk=job.pk).update(
        status=NotificationJob.JobStatus.DONE, updated_at=timezone.now()
    )
    job.status = NotificationJob.JobStatus.DONE
    job.error_text = ""
    return job


def _claim_next() -> NotificationJob | None:
    """Atomically move one ``PENDING`` job to ``RUNNING`` (or return None)."""
    with transaction.atomic():
        job = (
            NotificationJob.objects.select_for_update(skip_locked=True)
            .filter(status=NotificationJob.JobStatus.PENDING)
            .order_by("created_at", "pk")
            .first()
        )
        if job is None:
            return None
        job.status = NotificationJob.JobStatus.RUNNING
        job.save(update_fields=["status", "updated_at"])
        return job


def drain_once(limit: int = 1) -> NotificationJob | None:
    """Claim and process up to ``limit`` jobs; return the last job or None.

    ``limit=1`` is the normal worker/cron call: one atomic claim, one job. The
    loop is a convenience for the management command; the returned value is
    always a single job (the last one processed) or ``None`` when the queue is
    empty — so callers can simply ``while drain_once(): ...``.
    """
    try:
        limit = max(1, int(limit))
    except (TypeError, ValueError):
        limit = 1

    processed = None
    for _ in range(limit):
        job = _claim_next()
        if job is None:
            break
        try:
            processed = process_job(job)
        except Exception as exc:  # belt-and-braces: never leave a job RUNNING
            text = _error_text(exc)
            NotificationJob.objects.filter(pk=job.pk).update(
                status=NotificationJob.JobStatus.FAILED,
                error_text=text,
                updated_at=timezone.now(),
            )
            job.status = NotificationJob.JobStatus.FAILED
            job.error_text = text
            processed = job
    return processed


def job_counts(job: NotificationJob) -> dict:
    """``{sent, failed, total}`` from the per-message evidence trail."""
    logs = RecipientLog.objects.filter(job=job)
    sent = logs.filter(ok=True).count()
    failed = logs.filter(ok=False).count()
    return {"sent": sent, "failed": failed, "total": sent + failed}