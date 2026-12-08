"""Model tests for the automation schema — WP-1.4."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import Role
from automation.models import (
    AutomationRule,
    Campaign,
    FestivalEvent,
    NotificationJob,
    RecipientLog,
)

User = get_user_model()


class FestivalEventTests(TestCase):
    def test_remind_before_days_defaults_to_21(self):
        event = FestivalEvent.objects.create(
            name="Eid-ul-Fitr", date=date(2027, 3, 20), kind=FestivalEvent.FestivalKind.FESTIVAL
        )
        self.assertEqual(event.remind_before_days, 21)

    def test_kind_values_are_exact(self):
        self.assertEqual(
            list(FestivalEvent.FestivalKind.values),
            ["FESTIVAL", "NATIONAL_DAY", "COMMERCIAL"],
        )

    def test_ordering_is_by_date_then_name(self):
        later = FestivalEvent.objects.create(name="Victory Day", date=date(2027, 12, 16))
        earlier = FestivalEvent.objects.create(name="Pohela Boishakh", date=date(2027, 4, 14))
        same_day = FestivalEvent.objects.create(
            name="Eid-ul-Adha", date=date(2027, 4, 14)
        )
        self.assertEqual(
            list(FestivalEvent.objects.all()), [same_day, earlier, later]
        )


class CampaignTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="marketer@example.com",
            name="Marketer",
            password="testpass123",
            role=Role.MARKETING,
        )

    def test_segment_json_round_trip(self):
        segment = {"loyal": True, "area": "Dhaka", "stage": "WON"}
        campaign = Campaign.objects.create(
            name="Eid loyal Dhaka",
            channel=Campaign.CampaignChannel.BOTH,
            segment=segment,
            created_by=self.user,
        )
        campaign.refresh_from_db()
        self.assertEqual(campaign.segment, segment)
        self.assertIs(campaign.segment["loyal"], True)

    def test_defaults(self):
        campaign = Campaign.objects.create(name="Draft blast")
        self.assertEqual(campaign.status, Campaign.CampaignStatus.DRAFT)
        self.assertEqual(campaign.channel, Campaign.CampaignChannel.EMAIL)
        self.assertEqual(campaign.segment, {})
        self.assertEqual(campaign.sent_count, 0)
        self.assertEqual(campaign.failed_count, 0)
        self.assertIsNone(campaign.scheduled_at)
        self.assertIsNone(campaign.festival)

    def test_status_values_are_closed_set(self):
        self.assertEqual(
            list(Campaign.CampaignStatus.values),
            ["DRAFT", "SCHEDULED", "QUEUED", "SENT"],
        )

    def test_channel_values_are_exact(self):
        self.assertEqual(
            list(Campaign.CampaignChannel.values), ["EMAIL", "SMS", "BOTH"]
        )


class AutomationRuleTests(TestCase):
    def test_automation_type_values_are_exact(self):
        self.assertEqual(
            list(AutomationRule.AutomationType.values),
            ["EMAIL_BLAST", "SMS_BLAST", "FESTIVAL_OFFER", "LOW_STOCK_ALERT"],
        )

    def test_rule_json_and_active_default(self):
        rule = AutomationRule.objects.create(
            type=AutomationRule.AutomationType.FESTIVAL_OFFER,
            rule={"trigger": "festival_soon", "days": 21, "channel": "EMAIL"},
        )
        rule.refresh_from_db()
        self.assertTrue(rule.is_active)
        self.assertEqual(rule.rule["trigger"], "festival_soon")
        self.assertIsNone(rule.campaign)
        self.assertIsNone(rule.festival)


class NotificationJobTests(TestCase):
    def test_status_values_are_closed_set_and_default_pending(self):
        self.assertEqual(
            list(NotificationJob.JobStatus.values),
            ["PENDING", "RUNNING", "DONE", "FAILED"],
        )
        job = NotificationJob.objects.create(kind="campaign_send")
        self.assertEqual(job.status, NotificationJob.JobStatus.PENDING)
        self.assertEqual(job.payload, {})
        self.assertEqual(job.error_text, "")

    def test_recipient_logs_hang_off_job(self):
        job = NotificationJob.objects.create(kind="campaign_send")
        ok = RecipientLog.objects.create(job=job, email="a@example.com", ok=True)
        failed = RecipientLog.objects.create(
            job=job, email="b@example.com", ok=False, error="SMTP timeout"
        )
        self.assertEqual(list(job.recipients.all()), [ok, failed])
        self.assertFalse(failed.ok)
        self.assertEqual(failed.error, "SMTP timeout")