"""WP-3.7 — campaign builder, segment preview and one-click queue.

Acceptance rules covered here:

* "Send now" creates ONE PENDING ``NotificationJob`` with the recipient
  snapshot (and the status change is atomic);
* the live preview count equals the number of recipients queued;
* loyal / area / latest-stage segment filters are honoured;
* the SMS counter maths is 160-character segments;
* the builder is one page with four numbered cards and the local quick chips;
* the list shows status badges and the scheduled-at column;
* DRAFT → QUEUED, with the toast naming the recipient count;
* MANAGER + MARKETING get 200, SUPPORT + HR/FINANCE get 403;
* a 500-recipient "Send now" finishes under 2 s;
* the campaign list stays inside the 15-query budget.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from automation.models import Campaign, NotificationJob
from automation.services_campaigns import (
    queue_campaign,
    resolve_recipients,
    sms_segment_count,
)
from core.tests.base import RoleTestCase
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer


class CampaignTestBase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.customer = self.make_customer(
            "Nusrat Jahan", "nusrat@example.com", "Nusrat Enterprise", "Dhaka"
        )
        self.other = self.make_customer(
            "Rahim Uddin", "rahim@example.com", "Rahim Traders", "Chattogram"
        )

    def make_customer(self, name, email, company="", area="", active=True):
        return Customer.objects.create(
            name=name,
            company=company,
            email=email,
            phone="+8801712345678",
            area=area,
            since=date(2025, 1, 15),
            is_active=active,
        )

    def make_deal(self, customer, stage=SalesStage.WON, title="Deal", days_ago=0):
        return SalesOpportunity.objects.create(
            customer=customer,
            title=title,
            amount=Decimal("10000.00"),
            stage=stage,
            expected_close_date=self.today + timedelta(days=30),
            closed_at=self.today if stage in {SalesStage.WON, SalesStage.LOST} else None,
            created_at=timezone.now() - timedelta(days=days_ago),
        )

    def make_campaign(self, name="Eid blast", status=Campaign.CampaignStatus.DRAFT, segment=None):
        return Campaign.objects.create(
            name=name,
            channel=Campaign.CampaignChannel.BOTH,
            segment=segment or {},
            subject="Eid Mubarak",
            body_template="Eid Mubarak, {name}!",
            status=status,
            created_by=self.marketing,
        )

    def messages_of(self, response):
        return [str(message) for message in response.context["messages"]]


class QueueCampaignTests(CampaignTestBase):
    def test_queue_creates_one_pending_job_with_recipient_snapshot(self):
        campaign = self.make_campaign()

        job = queue_campaign(campaign, user=self.marketing)

        self.assertEqual(job.kind, "CAMPAIGN")
        self.assertEqual(job.status, NotificationJob.JobStatus.PENDING)
        self.assertEqual(job.campaign_id, campaign.pk)
        self.assertEqual(job.payload["count"], 2)
        self.assertEqual(
            [row["email"] for row in job.payload["recipients"]],
            ["nusrat@example.com", "rahim@example.com"],
        )
        self.assertEqual(NotificationJob.objects.filter(campaign=campaign).count(), 1)
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, Campaign.CampaignStatus.QUEUED)

    def test_queue_is_atomic_when_job_creation_fails(self):
        campaign = self.make_campaign()
        from unittest.mock import patch

        with patch(
            "automation.services_campaigns.NotificationJob.objects.create",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                queue_campaign(campaign, user=self.marketing)

        campaign.refresh_from_db()
        self.assertEqual(campaign.status, Campaign.CampaignStatus.DRAFT)
        self.assertEqual(NotificationJob.objects.count(), 0)

    def test_queue_rejects_an_already_queued_campaign(self):
        campaign = self.make_campaign(status=Campaign.CampaignStatus.QUEUED)
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            queue_campaign(campaign, user=self.marketing)
        self.assertEqual(NotificationJob.objects.count(), 0)

    def test_draft_to_queued_through_send_now_with_toast(self):
        campaign = self.make_campaign()
        self.login_as("MARKETING")

        response = self.client.post(
            self.url_of("automation:campaign_queue", campaign.pk), follow=True
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Queued for 2 recipients")
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, Campaign.CampaignStatus.QUEUED)
        job = NotificationJob.objects.get(campaign=campaign)
        self.assertEqual(job.status, NotificationJob.JobStatus.PENDING)

    def test_send_now_under_two_seconds_for_500_recipients(self):
        Customer.objects.bulk_create(
            [
                Customer(
                    name=f"Bulk Customer {index}",
                    company="Bulk Co",
                    email=f"bulk{index}@example.com",
                    phone="+8801700000000",
                    area="Sylhet",
                    since=date(2025, 1, 1),
                )
                for index in range(500)
            ]
        )
        campaign = self.make_campaign(segment={"area": "Sylhet"})
        self.login_as("MARKETING")

        started = time.perf_counter()
        response = self.client.post(
            self.url_of("automation:campaign_queue", campaign.pk)
        )
        elapsed = time.perf_counter() - started

        self.assertEqual(response.status_code, 302)
        self.assertLess(elapsed, 2.0, f"Send now took {elapsed:.3f}s")
        job = NotificationJob.objects.get(campaign=campaign)
        self.assertEqual(job.payload["count"], 500)
        self.assertEqual(len(job.payload["recipients"]), 500)

    def test_get_queue_redirects_without_creating_a_job(self):
        campaign = self.make_campaign()
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:campaign_queue", campaign.pk)
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(NotificationJob.objects.count(), 0)


class SegmentResolutionTests(CampaignTestBase):
    def test_preview_count_equals_queued_count(self):
        for index in range(3):
            self.make_customer(
                f"Dhaka {index}",
                f"dhaka{index}@example.com",
                area="Dhaka",
            )
        campaign = self.make_campaign(segment={"area": "Dhaka"})
        self.login_as("MARKETING")

        preview = self.client.get(
            self.url_of("automation:segment_preview"), {"area": "Dhaka"}
        )
        payload = preview.json()

        job = queue_campaign(campaign, user=self.marketing)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(payload["count"], job.payload["count"])
        self.assertEqual(payload["count"], 4)  # Nusrat + the three new rows

    def test_combined_segment_preview_equals_the_queued_snapshot(self):
        # The story's "loyal, Dhaka" filter (and the builder's three-chip
        # combination) must resolve identically in the live preview and in the
        # job snapshot; this pins the single-resolver contract for all three
        # filters at once.
        loyal_dhaka = self.make_customer(
            "Loyal Dhaka", "loyal.dhaka@example.com", area="Dhaka"
        )
        for index in range(3):
            self.make_deal(loyal_dhaka, title=f"Won {index}", days_ago=index)
        loyal_sylhet = self.make_customer(
            "Loyal Sylhet", "loyal.sylhet@example.com", area="Sylhet"
        )
        for index in range(3):
            self.make_deal(loyal_sylhet, title=f"Won S {index}", days_ago=index)
        self.make_deal(self.customer, title="One win")  # Dhaka, not loyal

        segment = {"loyal": True, "area": "Dhaka", "stage": "WON"}
        campaign = self.make_campaign(name="Loyal Dhaka Eid", segment=segment)
        self.login_as("MARKETING")

        preview = self.client.get(
            self.url_of("automation:segment_preview"),
            {"loyal": "on", "area": "Dhaka", "stage": "WON"},
        ).json()
        job = queue_campaign(campaign, user=self.marketing)

        self.assertEqual(preview["count"], 1)
        self.assertEqual(preview["count"], job.payload["count"])
        self.assertEqual(
            [row["email"] for row in job.payload["recipients"]],
            ["loyal.dhaka@example.com"],
        )

    def test_list_confirm_modal_count_equals_the_queued_snapshot(self):
        # K-2: the confirm modal and "Send now" resolve the segment at two
        # moments. With no concurrent write between them the numbers must be
        # identical; this guards the modal against drifting from the service
        # resolver.
        campaign = self.make_campaign(
            name="Dhaka blast", segment={"area": "Dhaka"}
        )
        self.login_as("MARKETING")

        listing = self.client.get(self.url_of("automation:campaign_list"))
        rendered = next(
            row
            for row in listing.context["campaigns"]
            if row.pk == campaign.pk
        )
        self.assertEqual(rendered.audience_count, 1)
        self.assertIn("1 recipient", rendered.queue_message)

        job = queue_campaign(campaign, user=self.marketing)
        self.assertEqual(job.payload["count"], rendered.audience_count)

    def test_loyal_filter_uses_won_deals(self):
        loyal = self.make_customer("Loyal", "loyal@example.com", area="Dhaka")
        for index in range(3):
            self.make_deal(loyal, title=f"Won {index}", days_ago=index)
        nearly = self.make_customer("Nearly", "nearly@example.com", area="Dhaka")
        for index in range(2):
            self.make_deal(nearly, title=f"Near {index}", days_ago=index)

        recipients = list(resolve_recipients({"loyal": True}))

        self.assertIn(loyal, recipients)
        self.assertNotIn(nearly, recipients)
        self.assertEqual(len(recipients), 1)

    def test_area_filter_is_case_insensitive(self):
        recipients = list(resolve_recipients({"area": "dhaka"}))
        self.assertEqual([customer.pk for customer in recipients], [self.customer.pk])

    def test_stage_filter_uses_the_latest_opportunity(self):
        moved_on = self.make_customer("Moved", "moved@example.com", area="Dhaka")
        self.make_deal(moved_on, stage=SalesStage.WON, title="Old win", days_ago=10)
        self.make_deal(
            moved_on, stage=SalesStage.CONTACTED, title="New contact", days_ago=0
        )
        still_won = self.make_customer("Still won", "won@example.com", area="Dhaka")
        self.make_deal(still_won, stage=SalesStage.WON, title="Current win", days_ago=0)

        recipients = list(resolve_recipients({"stage": "WON"}))

        self.assertIn(still_won, recipients)
        self.assertNotIn(moved_on, recipients)

    def test_inactive_customers_are_never_queued(self):
        self.make_customer(
            "Gone", "gone@example.com", area="Dhaka", active=False
        )
        recipients = list(resolve_recipients({"area": "Dhaka"}))
        self.assertEqual([customer.pk for customer in recipients], [self.customer.pk])

    def test_preview_json_shape(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:segment_preview"))
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["count"], 2)
        self.assertEqual(len(data["recipients"]), 2)
        self.assertEqual(
            set(data["recipients"][0]),
            {"customer_id", "name", "company", "email", "phone", "area", "stage"},
        )


class SmsCounterTests(TestCase):
    def test_sms_segment_maths(self):
        self.assertEqual(sms_segment_count(""), 0)
        self.assertEqual(sms_segment_count("a" * 1), 1)
        self.assertEqual(sms_segment_count("a" * 160), 1)
        self.assertEqual(sms_segment_count("a" * 161), 2)
        self.assertEqual(sms_segment_count("a" * 320), 2)
        self.assertEqual(sms_segment_count("a" * 321), 3)


class BuilderTests(CampaignTestBase):
    def test_builder_renders_four_numbered_steps_and_quick_chips(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:campaign_create"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "automation/campaign_form.html")
        for label in ["Audience", "Channel", "Message", "Schedule"]:
            self.assertContains(response, label)
        for chip in ["Tomorrow 10 AM", "Friday after Jummah 2 PM"]:
            self.assertContains(response, chip)
        self.assertContains(response, "0/160 characters")
        self.assertContains(response, "0 segments")

    def test_placeholder_is_rendered_with_a_sample_name(self):
        campaign = self.make_campaign()
        campaign.body_template = "Hello {name}, enjoy the offer."
        campaign.save(update_fields=["body_template"])
        self.login_as("MARKETING")

        response = self.client.get(
            self.url_of("automation:campaign_edit", campaign.pk)
        )

        preview = response.context["preview_body"]
        self.assertIn("Hello", preview)
        self.assertNotIn("{name}", preview)
        self.assertIn(self.customer.name, preview)

    def test_create_saves_a_draft_with_the_segment_json(self):
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("automation:campaign_create"),
            {
                "name": "Dhaka loyal Eid",
                "loyal": "on",
                "area": "Dhaka",
                "stage": "WON",
                "channel": "BOTH",
                "subject": "Eid Mubarak",
                "body_template": "Hi {name}, Eid Mubarak!",
                "action": "draft",
            },
        )

        self.assertEqual(response.status_code, 302)
        campaign = Campaign.objects.get(name="Dhaka loyal Eid")
        self.assertEqual(campaign.status, Campaign.CampaignStatus.DRAFT)
        self.assertEqual(
            campaign.segment, {"loyal": True, "area": "Dhaka", "stage": "WON"}
        )
        self.assertEqual(campaign.created_by, self.marketing)

    def test_create_can_schedule_with_a_time(self):
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("automation:campaign_create"),
            {
                "name": "Friday blast",
                "channel": "SMS",
                "subject": "",
                "body_template": "Jummah Mubarak, {name}!",
                "scheduled_at": "2026-12-18T14:00",
                "action": "schedule",
            },
        )

        self.assertEqual(response.status_code, 302)
        campaign = Campaign.objects.get(name="Friday blast")
        self.assertEqual(campaign.status, Campaign.CampaignStatus.SCHEDULED)
        self.assertIsNotNone(campaign.scheduled_at)
        self.assertEqual(campaign.segment, {})

    def test_schedule_without_a_time_is_rejected(self):
        self.login_as("MARKETING")
        response = self.client.post(
            self.url_of("automation:campaign_create"),
            {
                "name": "No when",
                "channel": "EMAIL",
                "subject": "Hello",
                "body_template": "Hi {name}",
                "action": "schedule",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pick a send time")
        self.assertFalse(Campaign.objects.filter(name="No when").exists())


class CampaignListTests(CampaignTestBase):
    def test_list_shows_status_badges_and_scheduled_column(self):
        self.make_campaign("Draft one", status=Campaign.CampaignStatus.DRAFT)
        scheduled = self.make_campaign(
            "Scheduled one", status=Campaign.CampaignStatus.SCHEDULED
        )
        scheduled.scheduled_at = timezone.localtime().replace(hour=10, minute=0, second=0, microsecond=0)
        scheduled.save(update_fields=["scheduled_at"])
        self.make_campaign("Queued one", status=Campaign.CampaignStatus.QUEUED)
        self.make_campaign("Sent one", status=Campaign.CampaignStatus.SENT)
        self.login_as("MARKETING")

        response = self.client.get(self.url_of("automation:campaign_list"))

        self.assertEqual(response.status_code, 200)
        for label in ["Draft", "Scheduled", "Queued", "Sent"]:
            self.assertContains(response, label)
        self.assertContains(response, "10:00")
        self.assertContains(response, "Send now")
        self.assertContains(response, "Total")

    def test_list_filters_by_name_channel_and_status(self):
        self.make_campaign("Eid email", status=Campaign.CampaignStatus.DRAFT)
        sms = self.make_campaign("Friday sms", status=Campaign.CampaignStatus.SCHEDULED)
        sms.channel = Campaign.CampaignChannel.SMS
        sms.save(update_fields=["channel"])
        self.login_as("MARKETING")

        response = self.client.get(
            self.url_of("automation:campaign_list"), {"status": "SCHEDULED"}
        )
        self.assertContains(response, "Friday sms")
        self.assertNotContains(response, "Eid email")

        response = self.client.get(
            self.url_of("automation:campaign_list"), {"channel": "SMS"}
        )
        self.assertContains(response, "Friday sms")
        self.assertNotContains(response, "Eid email")

        response = self.client.get(
            self.url_of("automation:campaign_list"), {"q": "Eid"}
        )
        self.assertContains(response, "Eid email")
        self.assertNotContains(response, "Friday sms")

    def test_list_query_budget_is_at_most_15(self):
        for index in range(10):
            campaign = self.make_campaign(f"Campaign {index}")
            NotificationJob.objects.create(
                kind="CAMPAIGN", campaign=campaign, status=NotificationJob.JobStatus.PENDING
            )
        self.login_as("MARKETING")

        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(self.url_of("automation:campaign_list"))

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(captured), 15)


class CampaignRoleTests(CampaignTestBase):
    def test_manager_and_marketing_can_open_campaigns(self):
        for role in ("MANAGER", "MARKETING"):
            with self.subTest(role=role):
                self.login_as(role)
                response = self.client.get(self.url_of("automation:campaign_list"))
                self.assertEqual(response.status_code, 200)

    def test_support_and_hr_cannot_open_campaigns(self):
        for role in ("SUPPORT", "HR_FINANCE"):
            with self.subTest(role=role):
                self.login_as(role)
                response = self.client.get(self.url_of("automation:campaign_list"))
                self.assertEqual(response.status_code, 403)

    def test_support_cannot_queue_a_campaign(self):
        campaign = self.make_campaign()
        self.login_as("SUPPORT")
        response = self.client.post(
            self.url_of("automation:campaign_queue", campaign.pk)
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(NotificationJob.objects.count(), 0)