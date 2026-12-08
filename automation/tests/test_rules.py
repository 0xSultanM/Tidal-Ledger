"""WP-3.10 — automation-rule validation, engine, CRUD and the nightly pass.

Acceptance rules covered here:

* the documented JSON shapes validate for every ``AutomationType``;
* a bad payload is a form field error (200), never a 500;
* ``is_active=False`` short-circuits before any campaign/job is created;
* ``FESTIVAL_OFFER`` creates at most one campaign per festival per day;
* segment blasts create a campaign from the payload and queue it;
* "Run now" redirects to the created job page;
* ``run_active_rules`` processes only active rules against a fixed date;
* ``manage.py run_rules`` prints a per-rule summary;
* MANAGER + MARKETING get 200, SUPPORT + HR_FINANCE get 403.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from automation.models import AutomationRule, Campaign, FestivalEvent, NotificationJob
from automation.services_rules import (
    STATUS_INVALID,
    STATUS_QUEUED,
    STATUS_SKIPPED,
    run_active_rules,
    run_rule,
    validate_rule,
)
from core.tests.base import RoleTestCase
from support.models import Customer


class RuleTestBase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.now = timezone.make_aware(datetime.combine(self.today, time(9, 0)))
        self.festival = FestivalEvent.objects.create(
            name="Eid-ul-Fitr",
            date=self.today + timedelta(days=10),
            remind_before_days=21,
            greeting_tag="Eid Mubarak",
        )

    # -- fixtures ---------------------------------------------------------
    def make_customer(self, name, email, area="Dhaka"):
        return Customer.objects.create(
            name=name,
            company=f"{name} Co",
            email=email,
            phone="+8801712345678",
            area=area,
            since=date(2025, 1, 15),
        )

    def festival_payload(self, **overrides):
        payload = {
            "festival_id": self.festival.pk,
            "channel": "EMAIL",
            "subject": "Eid Mubarak — a gift for you",
            "body_template": "Eid Mubarak, {name}!",
        }
        payload.update(overrides)
        return payload

    def blast_payload(self, **overrides):
        payload = {
            "segment": {"area": "Dhaka"},
            "subject": "Winter collection",
            "body_template": "Hello {name}, our winter range is here.",
        }
        payload.update(overrides)
        return payload

    def make_rule(self, rule_type=AutomationRule.AutomationType.FESTIVAL_OFFER,
                  payload=None, is_active=True, festival=None):
        return AutomationRule.objects.create(
            type=rule_type,
            rule=self.festival_payload() if payload is None else payload,
            is_active=is_active,
            festival=festival,
        )


class ValidateRuleTests(RuleTestBase):
    def test_festival_offer_shape_is_normalised(self):
        cleaned = validate_rule(
            "FESTIVAL_OFFER", self.festival_payload(channel="sms", subject="  Eid  ")
        )
        self.assertEqual(cleaned["festival_id"], self.festival.pk)
        self.assertEqual(cleaned["channel"], "SMS")
        self.assertEqual(cleaned["subject"], "Eid")
        self.assertEqual(cleaned["body_template"], "Eid Mubarak, {name}!")

    def test_festival_offer_requires_an_existing_festival_and_channel(self):
        with self.assertRaises(ValidationError):
            validate_rule("FESTIVAL_OFFER", self.festival_payload(festival_id=99999))
        with self.assertRaises(ValidationError):
            validate_rule("FESTIVAL_OFFER", self.festival_payload(channel="PIGEON"))
        with self.assertRaises(ValidationError):
            validate_rule("FESTIVAL_OFFER", self.festival_payload(subject=" "))

    def test_blast_segment_is_cleaned_and_unknown_keys_rejected(self):
        cleaned = validate_rule(
            "EMAIL_BLAST",
            self.blast_payload(
                segment={"loyal": True, "area": " Dhaka ", "stage": "won"}
            ),
        )
        self.assertEqual(
            cleaned["segment"], {"loyal": True, "area": "Dhaka", "stage": "WON"}
        )
        with self.assertRaises(ValidationError):
            validate_rule(
                "SMS_BLAST", self.blast_payload(segment={"postcode": "1207"})
            )

    def test_low_stock_alert_minimal_shape_and_bad_type_are_validated(self):
        self.assertEqual(validate_rule("LOW_STOCK_ALERT", {}), {"reorder_level": 10})
        self.assertEqual(
            validate_rule("LOW_STOCK_ALERT", {"reorder_level": 3}),
            {"reorder_level": 3},
        )
        with self.assertRaises(ValidationError):
            validate_rule("LOW_STOCK_ALERT", {"reorder_level": -1})
        with self.assertRaises(ValidationError):
            validate_rule("NOT_A_TYPE", {})


class FestivalTriggerTests(RuleTestBase):
    def test_inactive_rule_short_circuits_before_creating_anything(self):
        rule = self.make_rule(is_active=False)

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.status, STATUS_SKIPPED)
        self.assertIsNone(result.job)
        self.assertEqual(Campaign.objects.count(), 0)
        self.assertEqual(NotificationJob.objects.count(), 0)

    def test_due_festival_creates_one_campaign_and_queues_it(self):
        self.make_customer("Nusrat", "nusrat@example.com", area="Dhaka")
        rule = self.make_rule()

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.status, STATUS_QUEUED)
        self.assertIsNotNone(result.job)
        campaign = Campaign.objects.get()
        self.assertEqual(campaign.festival, self.festival)
        self.assertEqual(campaign.channel, Campaign.CampaignChannel.EMAIL)
        self.assertEqual(campaign.status, Campaign.CampaignStatus.QUEUED)
        self.assertIn(self.festival.name, campaign.name)
        self.assertIn(self.today.isoformat(), campaign.name)
        self.assertEqual(result.job.campaign, campaign)
        self.assertEqual(result.job.payload["count"], 1)

    def test_running_twice_on_the_same_day_creates_only_one_campaign(self):
        rule = self.make_rule()

        first = run_rule(rule, now=self.now)
        second = run_rule(rule, now=self.now)

        self.assertEqual(first.status, STATUS_QUEUED)
        self.assertEqual(second.status, STATUS_SKIPPED)
        self.assertEqual(Campaign.objects.count(), 1)
        self.assertEqual(NotificationJob.objects.count(), 1)

    def test_festival_outside_the_reminder_window_is_skipped(self):
        far = FestivalEvent.objects.create(
            name="Durga Puja",
            date=self.today + timedelta(days=80),
            remind_before_days=21,
        )
        rule = self.make_rule(
            payload=self.festival_payload(festival_id=far.pk), festival=far
        )

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.status, STATUS_SKIPPED)
        self.assertIn("reminder window", result.detail)
        self.assertEqual(Campaign.objects.count(), 0)

    def test_past_festival_is_skipped(self):
        past = FestivalEvent.objects.create(
            name="Victory Day", date=self.today - timedelta(days=1)
        )
        rule = self.make_rule(
            payload=self.festival_payload(festival_id=past.pk), festival=past
        )

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.status, STATUS_SKIPPED)
        self.assertIn("already passed", result.detail)

    def test_invalid_payload_on_an_active_rule_is_an_invalid_result_not_a_crash(self):
        rule = self.make_rule(payload={"festival_id": self.festival.pk})

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.status, STATUS_INVALID)
        self.assertEqual(Campaign.objects.count(), 0)


class BlastRuleTests(RuleTestBase):
    def test_email_blast_queues_a_campaign_for_its_segment(self):
        self.make_customer("Nusrat", "nusrat@example.com", area="Dhaka")
        self.make_customer("Rahim", "rahim@example.com", area="Dhaka")
        self.make_customer("Sylheti", "sylhet@example.com", area="Sylhet")
        rule = self.make_rule(
            rule_type=AutomationRule.AutomationType.EMAIL_BLAST,
            payload=self.blast_payload(),
        )

        result = run_rule(rule, now=self.now, user=self.marketing)

        self.assertEqual(result.status, STATUS_QUEUED)
        campaign = result.campaign
        self.assertEqual(campaign.channel, Campaign.CampaignChannel.EMAIL)
        self.assertEqual(campaign.segment, {"area": "Dhaka"})
        self.assertEqual(campaign.created_by, self.marketing)
        self.assertEqual(result.job.payload["count"], 2)
        self.assertEqual(result.job.status, NotificationJob.JobStatus.PENDING)

    def test_sms_blast_uses_the_sms_channel(self):
        rule = self.make_rule(
            rule_type=AutomationRule.AutomationType.SMS_BLAST,
            payload=self.blast_payload(segment={}),
        )

        result = run_rule(rule, now=self.now)

        self.assertEqual(result.campaign.channel, Campaign.CampaignChannel.SMS)
        self.assertEqual(result.campaign.segment, {})


class RunActiveRulesTests(RuleTestBase):
    def test_fixed_date_runs_only_active_rules_once(self):
        fixed = timezone.make_aware(datetime(2026, 12, 1, 20, 0))
        due = FestivalEvent.objects.create(
            name="Winter Festival", date=fixed.date() + timedelta(days=5)
        )
        active_festival = self.make_rule(
            payload=self.festival_payload(festival_id=due.pk), festival=due
        )
        active_blast = self.make_rule(
            rule_type=AutomationRule.AutomationType.SMS_BLAST,
            payload=self.blast_payload(segment={}),
        )
        self.make_rule(
            is_active=False,
            payload=self.festival_payload(festival_id=due.pk),
            festival=due,
        )

        results = run_active_rules(now=fixed)

        self.assertEqual(len(results), 2)
        self.assertEqual({result.rule.pk for result in results},
                         {active_festival.pk, active_blast.pk})
        self.assertTrue(all(result.status == STATUS_QUEUED for result in results))
        self.assertEqual(Campaign.objects.count(), 2)
        self.assertEqual(
            NotificationJob.objects.filter(status=NotificationJob.JobStatus.PENDING).count(),
            2,
        )

    def test_management_command_prints_a_per_rule_summary(self):
        self.make_rule()
        out = StringIO()

        call_command("run_rules", stdout=out)

        text = out.getvalue()
        self.assertIn("FESTIVAL_OFFER", text)
        self.assertIn("QUEUED", text)
        self.assertIn("1 rule evaluated", text)


class RuleViewTests(RuleTestBase):
    def test_list_shows_type_and_active_badges(self):
        active = self.make_rule()
        paused = self.make_rule(
            rule_type=AutomationRule.AutomationType.EMAIL_BLAST,
            payload=self.blast_payload(),
            is_active=False,
        )
        self.login_as("MARKETING")

        response = self.client.get(reverse("automation:rule_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Active")
        self.assertContains(response, "Paused")
        self.assertContains(response, "Run now")
        self.assertContains(response, "Festival Offer")
        self.assertContains(response, "Email Blast")

        filtered = self.client.get(
            reverse("automation:rule_list"), {"status": "paused"}
        )
        self.assertContains(filtered, "Winter collection")
        self.assertNotContains(filtered, "Eid Mubarak — a gift for you")
        self.assertTrue(active.pk)

    def test_create_validates_and_saves_the_cleaned_payload(self):
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_create"),
            {
                "type": "FESTIVAL_OFFER",
                "rule_text": (
                    '{"festival_id": %d, "channel": "SMS", '
                    '"subject": "Eid Mubarak", '
                    '"body_template": "Eid Mubarak, {name}!"}'
                )
                % self.festival.pk,
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        rule = AutomationRule.objects.get()
        self.assertEqual(rule.type, AutomationRule.AutomationType.FESTIVAL_OFFER)
        self.assertEqual(rule.rule["channel"], "SMS")
        self.assertEqual(rule.festival, self.festival)
        self.assertTrue(rule.is_active)

    def test_invalid_json_is_a_form_error_not_a_500(self):
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_create"),
            {"type": "EMAIL_BLAST", "rule_text": "{not valid json", "is_active": "on"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not valid JSON")
        self.assertEqual(AutomationRule.objects.count(), 0)

    def test_valid_json_with_a_wrong_shape_is_also_a_form_error(self):
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_create"),
            {
                "type": "EMAIL_BLAST",
                "rule_text": '{"segment": {}, "subject": ""}',
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "body_template")
        self.assertEqual(AutomationRule.objects.count(), 0)

    def test_edit_updates_the_payload_and_active_flag(self):
        rule = self.make_rule()
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_edit", args=[rule.pk]),
            {
                "type": "EMAIL_BLAST",
                "rule_text": (
                    '{"segment": {"area": "Sylhet"}, '
                    '"subject": "New subject", '
                    '"body_template": "Hello {name}"}'
                ),
            },
        )

        self.assertEqual(response.status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.type, AutomationRule.AutomationType.EMAIL_BLAST)
        self.assertEqual(rule.rule["segment"], {"area": "Sylhet"})
        self.assertFalse(rule.is_active)
        self.assertIsNone(rule.festival)

    def test_toggle_pauses_the_rule_and_the_next_run_is_a_no_op(self):
        rule = self.make_rule()
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_toggle", args=[rule.pk])
        )

        self.assertEqual(response.status_code, 302)
        rule.refresh_from_db()
        self.assertFalse(rule.is_active)
        result = run_rule(rule, now=self.now)
        self.assertEqual(result.status, STATUS_SKIPPED)
        self.assertEqual(Campaign.objects.count(), 0)
        self.assertEqual(NotificationJob.objects.count(), 0)

    def test_toggle_get_does_not_change_state(self):
        rule = self.make_rule()
        self.login_as("MARKETING")

        response = self.client.get(reverse("automation:rule_toggle", args=[rule.pk]))

        self.assertEqual(response.status_code, 302)
        rule.refresh_from_db()
        self.assertTrue(rule.is_active)

    def test_run_now_enqueues_and_redirects_to_the_job_page(self):
        self.make_customer("Nusrat", "nusrat@example.com", area="Dhaka")
        rule = self.make_rule()
        self.login_as("MARKETING")

        response = self.client.post(reverse("automation:rule_run", args=[rule.pk]))

        job = NotificationJob.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url, reverse("automation:job_detail", args=[job.pk])
        )
        self.assertEqual(job.campaign.festival, self.festival)
        self.assertEqual(job.status, NotificationJob.JobStatus.PENDING)

    def test_run_now_without_a_job_returns_to_the_list_with_a_toast(self):
        rule = self.make_rule(is_active=False)
        self.login_as("MARKETING")

        response = self.client.post(
            reverse("automation:rule_run", args=[rule.pk]), follow=True
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rule is inactive")
        self.assertEqual(NotificationJob.objects.count(), 0)


class RuleRoleTests(RuleTestBase):
    def test_manager_and_marketing_can_open_rule_pages(self):
        rule = self.make_rule()
        for role in ("MANAGER", "MARKETING"):
            for name, args in (
                ("automation:rule_list", []),
                ("automation:rule_create", []),
                ("automation:rule_edit", [rule.pk]),
            ):
                with self.subTest(role=role, url=name):
                    self.login_as(role)
                    response = self.client.get(reverse(name, args=args))
                    self.assertEqual(response.status_code, 200)

    def test_support_and_hr_are_forbidden(self):
        rule = self.make_rule()
        for role in ("SUPPORT", "HR_FINANCE"):
            for name, args in (
                ("automation:rule_list", []),
                ("automation:rule_create", []),
                ("automation:rule_edit", [rule.pk]),
            ):
                with self.subTest(role=role, url=name):
                    self.login_as(role)
                    response = self.client.get(reverse(name, args=args))
                    self.assertEqual(response.status_code, 403)

    def test_support_cannot_run_a_rule(self):
        rule = self.make_rule()
        self.login_as("SUPPORT")

        response = self.client.post(reverse("automation:rule_run", args=[rule.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(NotificationJob.objects.count(), 0)

    def test_rule_matrix_helper_covers_list_and_create(self):
        for name in ("automation:rule_list", "automation:rule_create"):
            with self.subTest(url=name):
                self.assert_role_matrix(
                    reverse(name), allowed=[Role.MANAGER, Role.MARKETING]
                )