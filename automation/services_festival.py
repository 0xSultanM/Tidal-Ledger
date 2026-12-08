"""Festival calendar helpers (WP-3.9).

Everything date-related takes an injected ``today`` so countdown tests never
depend on the wall clock (03 §3 WP-3.9 acceptance 1). Views call these helpers
with no argument, which falls back to the project's local date.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.utils import timezone

from automation.models import Campaign, FestivalEvent

#: Default "upcoming" window used by the generic helper.
DEFAULT_WINDOW_DAYS = 90

#: A suggested campaign is scheduled this many days before the event.
CAMPAIGN_LEAD_DAYS = 7

#: Local send time used by the suggested schedule (quiet mid-morning).
SUGGESTED_SEND_TIME = time(10, 0)


def upcoming(days=DEFAULT_WINDOW_DAYS, today=None):
    """Return future :class:`FestivalEvent` rows ordered by date.

    ``days`` bounds the window (``today + days``); pass ``None`` for every
    future event. Past events are always excluded.
    """
    today = today or timezone.localdate()
    events = FestivalEvent.objects.filter(date__gte=today)
    if days is not None:
        events = events.filter(date__lte=today + timedelta(days=days))
    return events.order_by("date", "id")


def countdown_days(event, today=None):
    """Whole days from ``today`` to ``event.date`` (negative once past)."""
    today = today or timezone.localdate()
    return (event.date - today).days


def countdown_label(event, today=None):
    """Human label for the countdown chip: ``in 21 days`` / ``today``."""
    days = countdown_days(event, today=today)
    if days <= 0:
        return "today"
    return f"in {days} day{'s' if days != 1 else ''}"


def suggest_campaign(event):
    """Prefill kwargs for the campaign builder from one festival.

    The returned dict is passed straight to ``CampaignForm(initial=…)`` and
    carries the festival FK, an email greeting subject/body and a schedule
    seven days before the event.
    """
    greeting = event.greeting_tag or event.name
    send_date = event.date - timedelta(days=CAMPAIGN_LEAD_DAYS)
    scheduled_at = timezone.make_aware(
        datetime.combine(send_date, SUGGESTED_SEND_TIME),
        timezone.get_current_timezone(),
    )
    return {
        "festival": event,
        "channel": Campaign.CampaignChannel.EMAIL,
        "subject": f"{greeting} — a festive offer for you",
        "body_template": (
            f"{greeting}, {{name}}!\n\n"
            f"{event.name} is on {event.date:%d %B %Y}. "
            "Browse our festive collection and enjoy a special offer.\n\n"
            "Warm regards,\nThe team"
        ),
        "scheduled_at": scheduled_at,
    }