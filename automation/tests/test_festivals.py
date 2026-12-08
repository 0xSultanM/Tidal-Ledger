"""WP-3.9 — festival calendar, suggest-campaign and dashboard banner.

Acceptance rules covered here (03 §3 WP-3.9):

* countdown maths for fixed dates — no ``today()`` drift (21 days, 0 days,
  past excluded);
* ``upcoming`` ordering and window limit;
* ``suggest_campaign`` schedules seven days before the event and puts the
  greeting in the subject and body;
* ``?festival=<id>`` fills the builder (festival FK, subject, scheduled_at)
  and survives the POST;
* the calendar renders the desktop month grid **and** the mobile agenda;
* FestivalEvent CRUD validates name/date/reminder window;
* the marketing dashboard banner shows the next festival with "Create campaign";
* MANAGER + MARKETING get 200; SUPPORT/HR_FINANCE/CUSTOMER get 403.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from automation.models import AutomationRule, Campaign, FestivalEvent
from automation.services_festival import (
    countdown_days,
    countdown_label,
    suggest_campaign,
    upcoming,
)
from automation.services_rules import STATUS_QUEUED, STATUS_SKIPPED, run_rule
from core.tests.base import RoleTestCase


class FestivalServiceTests(RoleTestCase):
    def make_event(self, name="Eid-ul-Fitr", day=None, greeting="Eid Mubarak"):
        return FestivalEvent.objects.create(
            name=name,
            date=day or date(2027, 3, 10),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
            greeting_tag=greeting,
        )

    def test_countdown_days_for_fixed_dates(self):
        today = date(2026, 12, 1)
        later = self.make_event(day=date(2026, 12, 22))
        on_the_day = self.make_event(name="Today", day=date(2026, 12, 1))

        self.assertEqual(countdown_days(later, today=today), 21)
        self.assertEqual(countdown_label(later, today=today), "in 21 days")
        self.assertEqual(countdown_days(on_the_day, today=today), 0)
        self.assertEqual(countdown_label(on_the_day, today=today), "today")

    def test_upcoming_excludes_past_orders_and_window_limits(self):
        today = date(2026, 12, 1)
        self.make_event(name="Past", day=date(2026, 11, 30), greeting="")
        near = self.make_event(name="Near", day=date(2026, 12, 10), greeting="")
        middle = self.make_event(name="Middle", day=date(2026, 12, 20), greeting="")
        far = self.make_event(name="Far", day=date(2027, 4, 14), greeting="")

        names = list(upcoming(days=30, today=today).values_list("name", flat=True))
        self.assertEqual(names, [near.name, middle.name])
        self.assertNotIn("Past", names)
        self.assertNotIn(far.name, names)

    def test_upcoming_without_window_includes_every_future_event(self):
        today = date(2026, 12, 1)
        self.make_event(name="Past", day=date(2026, 11, 30), greeting="")
        first = self.make_event(name="First", day=date(2026, 12, 16), greeting="")
        last = self.make_event(name="Last", day=date(2027, 10, 10), greeting="")

        self.assertEqual(
            list(upcoming(days=None, today=today)), [first, last]
        )

    def test_suggest_campaign_prefills_festival_greeting_and_lead_time(self):
        event = self.make_event(day=date(2027, 3, 10), greeting="Eid Mubarak")

        kwargs = suggest_campaign(event)

        self.assertEqual(kwargs["festival"], event)
        self.assertEqual(kwargs["channel"], Campaign.CampaignChannel.EMAIL)
        self.assertIn("Eid Mubarak", kwargs["subject"])
        self.assertIn("Eid Mubarak", kwargs["body_template"])
        self.assertIn("{name}", kwargs["body_template"])
        self.assertEqual(
            kwargs["scheduled_at"].date(), event.date - timedelta(days=7)
        )

    def test_suggest_campaign_lead_time_crosses_month_and_year_boundaries(self):
        # ``date - 7d`` is calendar subtraction, not "same day last week"; a
        # naive weekday calculation or a month-clamped replace() would drift.
        cases = {
            date(2027, 1, 3): date(2026, 12, 27),
            date(2027, 3, 4): date(2027, 2, 25),
            date(2027, 3, 10): date(2027, 3, 3),
            date(2028, 1, 1): date(2027, 12, 25),
        }
        for event_date, expected_send in cases.items():
            with self.subTest(event=event_date):
                event = self.make_event(
                    name=f"Event {event_date}", day=event_date, greeting=""
                )
                kwargs = suggest_campaign(event)
                self.assertEqual(kwargs["scheduled_at"].date(), expected_send)
                self.assertEqual(
                    kwargs["scheduled_at"].time(), time(10, 0)
                )


class FestivalRuleIdempotencyTests(RoleTestCase):
    """The ``festival_soon`` rule queues at most one campaign per local day."""

    def setUp(self):
        super().setUp()
        self.event = FestivalEvent.objects.create(
            name="Eid-ul-Fitr",
            date=timezone.localdate() + timedelta(days=10),
            remind_before_days=21,
            greeting_tag="Eid Mubarak",
        )
        self.rule = AutomationRule.objects.create(
            type=AutomationRule.AutomationType.FESTIVAL_OFFER,
            rule={
                "festival_id": self.event.pk,
                "channel": "EMAIL",
                "subject": "Eid Mubarak — a festive offer for you",
                "body_template": "Eid Mubarak, {name}!",
            },
            is_active=True,
            festival=self.event,
        )

    def _aware(self, day, hour, minute=0):
        return timezone.make_aware(datetime.combine(day, time(hour, minute)))

    def test_same_local_day_twice_queues_exactly_one_campaign(self):
        first = run_rule(self.rule, now=self._aware(timezone.localdate(), 9))
        second = run_rule(self.rule, now=self._aware(timezone.localdate(), 23, 59))

        self.assertEqual(first.status, STATUS_QUEUED)
        self.assertEqual(second.status, STATUS_SKIPPED)
        self.assertEqual(Campaign.objects.count(), 1)

    def test_next_local_day_queues_a_second_campaign(self):
        # Regression for the UTC-vs-Dhaka date boundary: run just after local
        # midnight (still the previous day in UTC) and the rule must treat it
        # as a new calendar day.
        day_one = timezone.localdate()
        day_two = day_one + timedelta(days=1)
        first = run_rule(self.rule, now=self._aware(day_one, 23, 59))
        second = run_rule(self.rule, now=self._aware(day_two, 0, 1))

        self.assertEqual(first.status, STATUS_QUEUED)
        self.assertEqual(second.status, STATUS_QUEUED)
        names = sorted(Campaign.objects.values_list("name", flat=True))
        self.assertEqual(names, [
            f"Eid-ul-Fitr · festival offer — {day_one.isoformat()}",
            f"Eid-ul-Fitr · festival offer — {day_two.isoformat()}",
        ])


class FestivalPageTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.event = FestivalEvent.objects.create(
            name="Eid-ul-Fitr",
            date=self.today + timedelta(days=21),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
            greeting_tag="Eid Mubarak",
            remind_before_days=21,
        )

    def test_calendar_renders_grid_and_agenda_with_countdown_and_cta(self):
        self.login_as("MARKETING")

        response = self.client.get(reverse("automation:festival_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-festival-grid")
        self.assertContains(response, "data-festival-agenda")
        self.assertContains(response, "Eid-ul-Fitr")
        self.assertContains(response, "in 21 days")
        self.assertContains(response, "Eid-ul-Fitr in 21 days")
        self.assertContains(response, "Create campaign")
        self.assertContains(response, f"?festival={self.event.pk}")

    def test_prefill_get_fills_builder_with_subject_and_schedule(self):
        self.login_as("MARKETING")
        send_day = (self.event.date - timedelta(days=7)).strftime("%Y-%m-%dT10:00")

        response = self.client.get(
            reverse("automation:campaign_create") + f"?festival={self.event.pk}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Eid Mubarak")
        self.assertContains(response, send_day)
        self.assertContains(response, "data-festival-prefill")
        self.assertContains(response, f'name="festival" value="{self.event.pk}"')
        self.assertEqual(response.context["festival"], self.event)

    def test_prefilled_builder_saves_the_festival_on_the_campaign(self):
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:campaign_create") + f"?festival={self.event.pk}",
            {
                "name": "Eid loyal Dhaka",
                "channel": Campaign.CampaignChannel.EMAIL,
                "subject": "Eid Mubarak — a festive offer",
                "body_template": "Eid Mubarak, {name}!",
                "scheduled_at": "",
                "action": "draft",
            },
        )

        self.assertRedirects(response, reverse("automation:campaign_list"))
        campaign = Campaign.objects.get(name="Eid loyal Dhaka")
        self.assertEqual(campaign.festival, self.event)

    def test_calendar_empty_state_when_no_upcoming_events(self):
        self.event.delete()
        self.login_as("MARKETING")

        response = self.client.get(reverse("automation:festival_list"))

        self.assertContains(response, "No upcoming festivals")
        self.assertContains(response, "empty-state")

    def test_suggest_campaign_redirects_to_prefilled_builder(self):
        self.login_as("MANAGER")

        response = self.client.get(
            reverse("automation:festival_suggest_campaign")
            + f"?festival={self.event.pk}"
        )

        self.assertRedirects(
            response,
            reverse("automation:campaign_create") + f"?festival={self.event.pk}",
        )


class FestivalCrudTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_create_festival_with_valid_form(self):
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:festival_create"),
            {
                "name": "Pohela Boishakh",
                "date": (self.today + timedelta(days=40)).isoformat(),
                "kind": FestivalEvent.FestivalKind.FESTIVAL,
                "greeting_tag": "শুভ নববর্ষ",
                "remind_before_days": 21,
            },
        )

        self.assertRedirects(response, reverse("automation:festival_list"))
        event = FestivalEvent.objects.get(name="Pohela Boishakh")
        self.assertEqual(event.greeting_tag, "শুভ নববর্ষ")
        self.assertEqual(event.remind_before_days, 21)

    def test_create_festival_validation_errors(self):
        self.login_as("MANAGER")

        response = self.client.post(
            reverse("automation:festival_create"),
            {
                "name": "",
                "date": "",
                "kind": FestivalEvent.FestivalKind.FESTIVAL,
                "greeting_tag": "",
                "remind_before_days": 400,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.", count=2)
        self.assertContains(response, "within a year")
        self.assertFalse(FestivalEvent.objects.exists())

    def test_edit_and_delete_festival(self):
        event = FestivalEvent.objects.create(
            name="Christmas",
            date=self.today + timedelta(days=17),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
        )
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:festival_edit", args=[event.pk]),
            {
                "name": "Christmas Day",
                "date": event.date.isoformat(),
                "kind": event.kind,
                "greeting_tag": "Merry Christmas",
                "remind_before_days": 14,
            },
        )

        self.assertRedirects(response, reverse("automation:festival_list"))
        event.refresh_from_db()
        self.assertEqual(event.name, "Christmas Day")
        self.assertEqual(event.remind_before_days, 14)

        response = self.client.get(
            reverse("automation:festival_delete", args=[event.pk])
        )
        self.assertContains(response, "Remove “Christmas Day”?")

        response = self.client.post(
            reverse("automation:festival_delete", args=[event.pk])
        )
        self.assertRedirects(response, reverse("automation:festival_list"))
        self.assertFalse(FestivalEvent.objects.filter(pk=event.pk).exists())


class FestivalBannerTests(RoleTestCase):
    def test_marketing_banner_shows_next_festival_and_create_link(self):
        today = timezone.localdate()
        event = FestivalEvent.objects.create(
            name="Eid-ul-Adha",
            date=today + timedelta(days=1),
            kind=FestivalEvent.FestivalKind.FESTIVAL,
            greeting_tag="Eid Mubarak",
            remind_before_days=21,
        )
        self.login_as("MARKETING")

        response = self.client.get(reverse("dashboard:home_view"))

        self.assertContains(response, "data-widget=\"festival-banner\"")
        self.assertContains(response, "Eid-ul-Adha")
        self.assertContains(response, "in 1 day")
        self.assertContains(response, "Create campaign")
        self.assertContains(
            response,
            reverse("automation:festival_suggest_campaign") + f"?festival={event.pk}",
        )


class FestivalRoleTests(RoleTestCase):
    def test_festival_routes_are_manager_and_marketing_only(self):
        event = FestivalEvent.objects.create(
            name="Victory Day",
            date=timezone.localdate() + timedelta(days=10),
        )
        allowed = ["MANAGER", "MARKETING"]

        self.assert_role_matrix(
            reverse("automation:festival_list"), allowed=allowed
        )
        self.assert_role_matrix(
            reverse("automation:festival_create"), allowed=allowed
        )
        self.assert_role_matrix(
            reverse("automation:festival_edit", args=[event.pk]), allowed=allowed
        )
        self.assert_role_matrix(
            reverse("automation:festival_delete", args=[event.pk]), allowed=allowed
        )
        self.assert_role_matrix(
            reverse("automation:festival_suggest_campaign") + f"?festival={event.pk}",
            allowed=allowed,
            allowed_status=(302,),
        )