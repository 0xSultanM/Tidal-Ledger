"""Automation-rule validation and execution engine (WP-3.10, 01 §4.7).

The rule payload is type-specific JSON.  ``validate_rule`` is the single
validator shared by the CRUD form, the "Run now" button and the nightly pass,
so a rule that saves can always run (and a broken rule fails loudly in the
form, never with a 500).

Documented JSON shapes
----------------------

``FESTIVAL_OFFER`` — one campaign per festival per calendar day::

    {
      "festival_id": 3,
      "channel": "EMAIL",          # EMAIL | SMS
      "subject": "Eid Mubarak — a gift for you",
      "body_template": "Eid Mubarak, {name}! ..."
    }

``EMAIL_BLAST`` / ``SMS_BLAST`` — one campaign each time the rule runs::

    {
      "segment": {"loyal": true, "area": "Dhaka", "stage": "WON"},
      "subject": "Winter collection",
      "body_template": "Hello {name}, ..."
    }

``segment`` is the same filter documented on :class:`automation.models.Campaign`
(all keys optional, ANDed; ``{}`` = every active customer).  The channel is
implied by the rule type.

``LOW_STOCK_ALERT`` — minimal documented shape; the engine currently records
the rule but does not queue a customer campaign (operator alerting is a later
addition)::

    {"reorder_level": 10}

``run_rule`` is status-guarded: an inactive rule short-circuits immediately,
and ``FESTIVAL_OFFER`` is idempotent per festival per calendar day by using a
deterministic campaign name (festival + ISO date) as the idempotency key.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from automation.models import AutomationRule, Campaign, FestivalEvent, NotificationJob
from automation.services_campaigns import clean_segment, queue_campaign
from sales.models import SalesStage

VALID_CHANNELS = {Campaign.CampaignChannel.EMAIL, Campaign.CampaignChannel.SMS}
SEGMENT_KEYS = {"loyal", "area", "stage"}
DEFAULT_REORDER_LEVEL = 10

#: Result statuses printed by ``manage.py run_rules``.
STATUS_QUEUED = "QUEUED"
STATUS_SKIPPED = "SKIPPED"
STATUS_INVALID = "INVALID"
STATUS_ERROR = "ERROR"


@dataclass(frozen=True)
class RuleRunResult:
    """One rule's outcome from :func:`run_rule` / :func:`run_active_rules`."""

    rule: AutomationRule
    status: str
    campaign: Campaign | None = None
    job: NotificationJob | None = None
    detail: str = ""

    @property
    def queued(self) -> bool:
        return self.status == STATUS_QUEUED


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _fail(message: str):
    raise ValidationError(message)


def _require_text(payload: dict, key: str, *, max_length: int | None = None) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        _fail(f"“{key}” is required and must be text.")
    value = value.strip()
    if max_length is not None and len(value) > max_length:
        _fail(f"“{key}” must be at most {max_length} characters.")
    return value


def _require_int(value, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool):
        _fail(f"“{name}” must be a whole number.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        _fail(f"“{name}” must be a whole number.")
    if number < minimum:
        _fail(f"“{name}” must be {minimum} or greater.")
    return number


def _clean_channel(value) -> str:
    channel = str(value or Campaign.CampaignChannel.EMAIL).strip().upper()
    if channel not in VALID_CHANNELS:
        _fail("“channel” must be EMAIL or SMS.")
    return channel


def _validate_festival_offer(payload: dict) -> dict:
    festival_id = _require_int(payload.get("festival_id"), "festival_id")
    if not FestivalEvent.objects.filter(pk=festival_id).exists():
        _fail(f"Festival #{festival_id} does not exist.")
    return {
        "festival_id": festival_id,
        "channel": _clean_channel(payload.get("channel")),
        "subject": _require_text(payload, "subject", max_length=200),
        "body_template": _require_text(payload, "body_template"),
    }


def _validate_segment(value) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        _fail("“segment” must be a JSON object.")
    unknown = set(value) - SEGMENT_KEYS
    if unknown:
        _fail(
            "“segment” has unknown key(s): "
            + ", ".join(sorted(unknown))
            + ". Allowed: loyal, area, stage."
        )
    stage = str(value.get("stage") or "").strip().upper()
    if stage and stage not in SalesStage.values:
        _fail(f"“segment.stage” must be one of {', '.join(SalesStage.values)}.")
    area = value.get("area", "")
    if area is not None and not isinstance(area, str):
        _fail("“segment.area” must be text.")
    loyal = value.get("loyal", False)
    if not isinstance(loyal, (bool, int)):
        _fail("“segment.loyal” must be true or false.")
    return clean_segment(loyal=loyal, area=area or "", stage=stage)


def _validate_blast(payload: dict) -> dict:
    return {
        "segment": _validate_segment(payload.get("segment")),
        "subject": _require_text(payload, "subject", max_length=200),
        "body_template": _require_text(payload, "body_template"),
    }


def _validate_low_stock(payload: dict) -> dict:
    return {
        "reorder_level": _require_int(
            payload.get("reorder_level", DEFAULT_REORDER_LEVEL),
            "reorder_level",
            minimum=0,
        )
    }


def validate_rule(rule_type: str, payload) -> dict:
    """Return the normalised payload for ``rule_type`` or raise ValidationError.

    ``payload`` must be a JSON object.  The returned dict is safe to store in
    ``AutomationRule.rule`` and is exactly what :func:`run_rule` consumes.
    """
    if rule_type not in AutomationRule.AutomationType.values:
        _fail("Choose a valid rule type.")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        _fail("The rule payload must be a JSON object.")

    if rule_type == AutomationRule.AutomationType.FESTIVAL_OFFER:
        return _validate_festival_offer(payload)
    if rule_type in {
        AutomationRule.AutomationType.EMAIL_BLAST,
        AutomationRule.AutomationType.SMS_BLAST,
    }:
        return _validate_blast(payload)
    return _validate_low_stock(payload)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def _local_date(now):
    """Accept an aware/naive datetime or a plain date (tests pin the date)."""
    if isinstance(now, datetime):
        return timezone.localtime(now).date() if timezone.is_aware(now) else now.date()
    if isinstance(now, date):
        return now
    return now.date()


def _festival_campaign_name(festival: FestivalEvent, run_date) -> str:
    """Deterministic idempotency key: festival + calendar date."""
    return f"{festival.name} · festival offer — {run_date.isoformat()}"


def _created_by(user):
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


def _run_festival_offer(rule, payload: dict, user, run_date) -> RuleRunResult:
    festival = FestivalEvent.objects.get(pk=payload["festival_id"])
    days_until = (festival.date - run_date).days
    if days_until < 0:
        return RuleRunResult(
            rule,
            STATUS_SKIPPED,
            detail=f"“{festival.name}” already passed ({festival.date:%d/%m/%Y}).",
        )
    if days_until > festival.remind_before_days:
        return RuleRunResult(
            rule,
            STATUS_SKIPPED,
            detail=(
                f"“{festival.name}” is {days_until} days away; the reminder "
                f"window is {festival.remind_before_days} days."
            ),
        )

    name = _festival_campaign_name(festival, run_date)
    # Idempotency: one campaign per festival per calendar day. The name is the
    # primary key; the created_at check catches a campaign pre-created today
    # under a different name (e.g. via the festival "suggest campaign" flow).
    existing = (
        Campaign.objects.filter(festival=festival)
        .filter(Q(name=name) | Q(created_at__date=run_date))
        .first()
    )
    if existing is not None:
        return RuleRunResult(
            rule,
            STATUS_SKIPPED,
            campaign=existing,
            detail=(
                f"“{festival.name}” already has a campaign for "
                f"{run_date:%d/%m/%Y}."
            ),
        )

    campaign = Campaign.objects.create(
        name=name,
        channel=payload["channel"],
        festival=festival,
        segment={},
        subject=payload["subject"],
        body_template=payload["body_template"],
        status=Campaign.CampaignStatus.DRAFT,
        created_by=_created_by(user),
    )
    job = queue_campaign(campaign, user=user)
    return RuleRunResult(
        rule,
        STATUS_QUEUED,
        campaign=campaign,
        job=job,
        detail=f"Queued “{campaign.name}” ({job.payload.get('count', 0)} recipients).",
    )


def _run_blast(rule, payload: dict, user, run_date) -> RuleRunResult:
    channel = (
        Campaign.CampaignChannel.EMAIL
        if rule.type == AutomationRule.AutomationType.EMAIL_BLAST
        else Campaign.CampaignChannel.SMS
    )
    campaign = Campaign.objects.create(
        name=f"{rule.get_type_display()} · {run_date.isoformat()} · rule #{rule.pk}",
        channel=channel,
        segment=payload["segment"],
        subject=payload["subject"],
        body_template=payload["body_template"],
        status=Campaign.CampaignStatus.DRAFT,
        created_by=_created_by(user),
    )
    job = queue_campaign(campaign, user=user)
    return RuleRunResult(
        rule,
        STATUS_QUEUED,
        campaign=campaign,
        job=job,
        detail=f"Queued “{campaign.name}” ({job.payload.get('count', 0)} recipients).",
    )


def run_rule(rule: AutomationRule, now=None, user=None) -> RuleRunResult:
    """Evaluate one rule now, returning a :class:`RuleRunResult`.

    Never raises for bad rule data: invalid JSON shapes become an ``INVALID``
    result so the nightly pass can continue.  ``is_active=False`` wins over
    everything else and short-circuits before any campaign is created.
    """
    if not rule.is_active:
        return RuleRunResult(rule, STATUS_SKIPPED, detail="Rule is inactive.")

    now = now or timezone.now()
    run_date = _local_date(now)
    payload = dict(rule.rule or {})
    if (
        rule.type == AutomationRule.AutomationType.FESTIVAL_OFFER
        and "festival_id" not in payload
        and rule.festival_id
    ):
        payload["festival_id"] = rule.festival_id

    try:
        cleaned = validate_rule(rule.type, payload)
    except ValidationError as exc:
        return RuleRunResult(
            rule, STATUS_INVALID, detail=" ".join(exc.messages)
        )

    try:
        if rule.type == AutomationRule.AutomationType.FESTIVAL_OFFER:
            return _run_festival_offer(rule, cleaned, user, run_date)
        if rule.type in {
            AutomationRule.AutomationType.EMAIL_BLAST,
            AutomationRule.AutomationType.SMS_BLAST,
        }:
            return _run_blast(rule, cleaned, user, run_date)
        # LOW_STOCK_ALERT: validated and recorded, but notify-only for now.
        return RuleRunResult(
            rule,
            STATUS_SKIPPED,
            detail=(
                "Low-stock alert recorded; operator notification is not "
                "wired to the campaign queue."
            ),
        )
    except ValidationError as exc:
        return RuleRunResult(
            rule, STATUS_ERROR, detail=" ".join(exc.messages)
        )
    except Exception as exc:  # noqa: BLE001 - nightly pass must not stop
        return RuleRunResult(rule, STATUS_ERROR, detail=str(exc))


def run_active_rules(now=None) -> list[RuleRunResult]:
    """Run every active rule once (used by ``manage.py run_rules``).

    ``now`` is injectable so tests can pin the calendar date; production code
    omits it and gets the current local time.
    """
    results: list[RuleRunResult] = []
    rules = AutomationRule.objects.filter(is_active=True).select_related(
        "festival", "campaign"
    )
    for rule in rules.order_by("pk"):
        results.append(run_rule(rule, now=now))
    return results