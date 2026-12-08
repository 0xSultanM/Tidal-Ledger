"""Sales / CRM pipeline schema (01 §4.6).

A lead is a ``SalesOpportunity`` at stage ``NEW_LEAD`` — there is deliberately
no separate Lead model. Every stage transition appends a ``StageEvent`` so the
funnel-duration analytics can be built without extra timestamps.

Wave W4 (WP-1.3) lands the schema; WP-1.8 moves the transition rules into
``sales.services.update_stage()``. The model method already writes the event
and is a no-op when the stage does not change.
"""

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


class SalesStage(models.TextChoices):
    NEW_LEAD = "NEW_LEAD", "New lead"
    CONTACTED = "CONTACTED", "Contacted"
    QUALIFIED = "QUALIFIED", "Qualified"
    PROPOSAL_SENT = "PROPOSAL_SENT", "Proposal sent"
    NEGOTIATION = "NEGOTIATION", "Negotiation"
    WON = "WON", "Won"
    LOST = "LOST", "Lost"


#: Stages that close the opportunity (and therefore stamp ``closed_at``).
CLOSED_STAGES = frozenset({SalesStage.WON.value, SalesStage.LOST.value})


class SalesOpportunity(models.Model):
    SalesStage = SalesStage

    customer = models.ForeignKey(
        "support.Customer",
        on_delete=models.PROTECT,
        related_name="opportunities",
    )
    title = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    stage = models.CharField(
        max_length=20, choices=SalesStage.choices, default=SalesStage.NEW_LEAD
    )
    expected_close_date = models.DateField()
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="opportunities",
    )
    closed_at = models.DateField(null=True, blank=True)
    lost_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "sales opportunity"
        verbose_name_plural = "sales opportunities"

    def __str__(self):
        return f"{self.title} — {self.get_stage_display()}"

    def update_stage(self, stage, user=None):
        """Move the deal to ``stage`` and record a :class:`StageEvent`.

        Returns the new ``StageEvent``, or ``None`` when the stage is unchanged
        (no event is written). WP-1.8's ``sales.services.update_stage()`` keeps
        this same contract and adds follow-up notifications.
        """
        new_stage = SalesStage(stage).value
        if new_stage == self.stage:
            return None

        old_stage = self.stage
        with transaction.atomic():
            self.stage = new_stage
            if new_stage in CLOSED_STAGES:
                if self.closed_at is None:
                    self.closed_at = timezone.localdate()
            else:
                self.closed_at = None
            self.save(update_fields=["stage", "closed_at", "updated_at"])
            event = StageEvent.objects.create(
                opportunity=self,
                from_stage=old_stage,
                to_stage=new_stage,
                user=user,
            )
        return event


class StageEvent(models.Model):
    """Audit row for one opportunity stage transition (01 §4.6)."""

    opportunity = models.ForeignKey(
        SalesOpportunity, on_delete=models.CASCADE, related_name="stage_events"
    )
    from_stage = models.CharField(max_length=20, choices=SalesStage.choices)
    to_stage = models.CharField(max_length=20, choices=SalesStage.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stage_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "stage event"
        verbose_name_plural = "stage events"

    def __str__(self):
        return f"{self.opportunity_id}: {self.from_stage} → {self.to_stage}"