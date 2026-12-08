"""Marketing automation schema: festivals, campaigns, rules and the job outbox.

Implements 01 §4.7. The worker (`core/management/commands/runworker.py`) drains
``NotificationJob`` rows; ``RecipientLog`` is the per-message evidence trail.
Nothing here talks to a provider yet — that is W10/W11 service work.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models


class FestivalEvent(models.Model):
    """A dated cultural/commercial event used to suggest campaigns."""

    class FestivalKind(models.TextChoices):
        FESTIVAL = "FESTIVAL", "Festival"
        NATIONAL_DAY = "NATIONAL_DAY", "National Day"
        COMMERCIAL = "COMMERCIAL", "Commercial"

    name = models.CharField(max_length=120)
    date = models.DateField()
    kind = models.CharField(
        max_length=20,
        choices=FestivalKind.choices,
        default=FestivalKind.FESTIVAL,
    )
    greeting_tag = models.CharField(
        max_length=120,
        blank=True,
        help_text='Ready-made greeting, e.g. "Eid Mubarak".',
    )
    remind_before_days = models.PositiveSmallIntegerField(
        default=21,
        help_text="How many days ahead the dashboard suggests a campaign.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "festival event"
        verbose_name_plural = "festival events"
        ordering = ["date", "name"]

    def __str__(self):
        return f"{self.name} ({self.date:%d/%m/%Y})"


class Campaign(models.Model):
    """A one-click bulk marketing send to a customer segment.

    ``segment`` is a JSON audience filter. Documented shape (all keys optional,
    ANDed together)::

        {"loyal": true, "area": "Dhaka", "stage": "WON"}

    ``loyal`` filters on :meth:`support.models.Customer.is_loyal`, ``area``
    matches ``Customer.area`` and ``stage`` matches the customer's latest
    ``sales.SalesOpportunity`` stage. Empty ``{}`` means "every active customer".
    """

    class CampaignChannel(models.TextChoices):
        EMAIL = "EMAIL", "Email"
        SMS = "SMS", "SMS"
        BOTH = "BOTH", "Email + SMS"

    class CampaignStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SCHEDULED = "SCHEDULED", "Scheduled"
        QUEUED = "QUEUED", "Queued"
        SENT = "SENT", "Sent"

    name = models.CharField(max_length=150)
    channel = models.CharField(
        max_length=10,
        choices=CampaignChannel.choices,
        default=CampaignChannel.EMAIL,
    )
    festival = models.ForeignKey(
        FestivalEvent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="campaigns",
    )
    segment = models.JSONField(
        default=dict,
        blank=True,
        help_text='Audience filter, e.g. {"loyal": true, "area": "Dhaka"}.',
    )
    subject = models.CharField(max_length=200, blank=True)
    body_template = models.TextField(
        blank=True,
        help_text="Supports {name} / {company} placeholders.",
    )
    status = models.CharField(
        max_length=20,
        choices=CampaignStatus.choices,
        default=CampaignStatus.DRAFT,
    )
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="campaigns",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "campaign"
        verbose_name_plural = "campaigns"
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class AutomationRule(models.Model):
    """ManagementAutomation: an active rule the worker evaluates nightly.

    ``rule`` is a JSON payload whose shape depends on ``type``. Example::

        {"trigger": "festival_soon", "days": 21, "channel": "EMAIL"}

    ``LOW_STOCK_ALERT`` rules instead carry ``{"reorder_level": 10}``.
    """

    class AutomationType(models.TextChoices):
        EMAIL_BLAST = "EMAIL_BLAST", "Email blast"
        SMS_BLAST = "SMS_BLAST", "SMS blast"
        FESTIVAL_OFFER = "FESTIVAL_OFFER", "Festival offer"
        LOW_STOCK_ALERT = "LOW_STOCK_ALERT", "Low stock alert"

    type = models.CharField(max_length=20, choices=AutomationType.choices)
    rule = models.JSONField(
        default=dict,
        blank=True,
        help_text='Type-specific config, e.g. {"trigger": "festival_soon"}.',
    )
    is_active = models.BooleanField(default=True)
    campaign = models.ForeignKey(
        Campaign,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rules",
    )
    festival = models.ForeignKey(
        FestivalEvent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "automation rule"
        verbose_name_plural = "automation rules"
        ordering = ["type"]

    def __str__(self):
        return f"{self.get_type_display()} ({'active' if self.is_active else 'off'})"


class NotificationJob(models.Model):
    """Outbox row drained by ``runworker`` / the Vercel cron endpoint (01 §2.5)."""

    class JobStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        DONE = "DONE", "Done"
        FAILED = "FAILED", "Failed"

    kind = models.CharField(
        max_length=40,
        help_text='Job type, e.g. "campaign_send" or "festival_offer".',
    )
    campaign = models.ForeignKey(
        Campaign,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jobs",
    )
    status = models.CharField(
        max_length=10,
        choices=JobStatus.choices,
        default=JobStatus.PENDING,
    )
    payload = models.JSONField(
        default=dict,
        blank=True,
        help_text="Recipients snapshot and send parameters.",
    )
    error_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "notification job"
        verbose_name_plural = "notification jobs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.kind} [{self.status}]"


class RecipientLog(models.Model):
    """Per-recipient send evidence for a :class:`NotificationJob`."""

    job = models.ForeignKey(
        NotificationJob,
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    email = models.EmailField()
    ok = models.BooleanField(default=True)
    error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "recipient log"
        verbose_name_plural = "recipient logs"
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.email} ({'ok' if self.ok else 'failed'})"