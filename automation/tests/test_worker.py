"""WP-3.8 — outbox worker, email/SMS delivery and job progress pages.

Documented behaviour asserted here:

* a 20-contact EMAIL campaign ends ``DONE`` with sent=20, failed=0 and exactly
  20 ``RecipientLog`` rows;
* a forced single-address SMTP failure records an error row, increments
  ``failed`` and still ends ``DONE`` (partial success — the rest is delivered);
* an exception *outside* the per-message send ends ``FAILED`` with
  ``error_text`` and never leaves the row ``RUNNING``;
* claiming is atomic/idempotent: a second ``drain_once()`` on the same PENDING
  job returns ``None`` and no message is sent twice;
* SMS is simulated: console output plus ``ok=True`` rows whose error text is
  the explicit ``SIMULATED: no gateway configured`` marker;
* campaign counters/status are updated; ``runworker`` drains the queue;
* the K9 job pages are MANAGER + MARKETING only, paginate and expose both a
  ``?fragment=1`` partial and a ``?status=1`` poll summary.
"""

from __future__ import annotations

import io
from datetime import date

from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from unittest.mock import patch

from automation.models import Campaign, NotificationJob, RecipientLog
from automation.services_campaigns import queue_campaign
from automation.services_send import (
    SIMULATED_SMS_MARKER,
    drain_once,
    job_counts,
)
from core.tests.base import RoleTestCase
from support.models import Customer


class WorkerTestBase(RoleTestCase):
    def make_customers(self, count, start=1):
        return [
            Customer.objects.create(
                name=f"Customer {index:02d}",
                company=f"Company {index:02d}",
                email=f"customer{index:02d}@example.com",
                phone=f"+880170000{index:04d}",
                area="Dhaka",
                since=date(2025, 1, 15),
            )
            for index in range(start, start + count)
        ]

    def make_campaign(self, channel=Campaign.CampaignChannel.EMAIL, name="Eid blast"):
        return Campaign.objects.create(
            name=name,
            channel=channel,
            segment={},
            subject="Eid Mubarak, {name}",
            body_template="Dear {name} of {company}, Eid Mubarak!",
            created_by=self.marketing,
        )

    def queue(self, count=20, channel=Campaign.CampaignChannel.EMAIL, name="Eid blast"):
        self.make_customers(count)
        campaign = self.make_campaign(channel=channel, name=name)
        return campaign, queue_campaign(campaign, user=self.marketing)


class DrainOnceTests(WorkerTestBase):
    def test_twenty_contact_email_campaign_is_done_with_twenty_rows(self):
        campaign, job = self.queue(20)

        processed = drain_once()

        self.assertIsNotNone(processed)
        self.assertEqual(processed.pk, job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, NotificationJob.JobStatus.DONE)
        self.assertEqual(job.error_text, "")
        self.assertEqual(job.recipients.count(), 20)
        self.assertEqual(job.recipients.filter(ok=False).count(), 0)
        self.assertEqual(len(mail.outbox), 20)
        self.assertEqual(job_counts(job), {"sent": 20, "failed": 0, "total": 20})

    def test_campaign_counters_and_sent_status_are_updated(self):
        campaign, job = self.queue(20)

        drain_once()

        campaign.refresh_from_db()
        self.assertEqual(campaign.status, Campaign.CampaignStatus.SENT)
        self.assertEqual(campaign.sent_count, 20)
        self.assertEqual(campaign.failed_count, 0)

    def test_email_body_placeholders_are_rendered_per_recipient(self):
        campaign, job = self.queue(2)

        drain_once()

        bodies = [message.body for message in mail.outbox]
        self.assertTrue(any("Company 01" in body for body in bodies))
        self.assertTrue(any("Company 02" in body for body in bodies))
        self.assertFalse(any("{name}" in body for body in bodies))

    def test_forced_single_address_failure_is_partial_done(self):
        campaign, job = self.queue(20)
        real_send = mail.send_mail

        def flaky_send(subject, body, from_email, recipients, **kwargs):
            if recipients and recipients[0] == "customer07@example.com":
                raise RuntimeError("550 mailbox unavailable")
            return real_send(subject, body, from_email, recipients, **kwargs)

        with patch("automation.services_send.send_mail", side_effect=flaky_send):
            processed = drain_once()

        self.assertEqual(processed.status, NotificationJob.JobStatus.DONE)
        failed_row = RecipientLog.objects.get(
            job=job, email="customer07@example.com", ok=False
        )
        self.assertIn("550 mailbox unavailable", failed_row.error)
        self.assertEqual(job.recipients.filter(ok=True).count(), 19)
        self.assertEqual(job_counts(job)["failed"], 1)
        campaign.refresh_from_db()
        self.assertEqual(campaign.sent_count, 19)
        self.assertEqual(campaign.failed_count, 1)

    def test_exception_outside_sends_marks_job_failed_never_running(self):
        campaign, job = self.queue(3)

        with patch(
            "automation.services_send._read_payload",
            side_effect=RuntimeError("payload corrupt"),
        ):
            processed = drain_once()

        job.refresh_from_db()
        self.assertEqual(job.status, NotificationJob.JobStatus.FAILED)
        self.assertIn("payload corrupt", job.error_text)
        self.assertEqual(job.recipients.count(), 0)
        self.assertEqual(processed.status, NotificationJob.JobStatus.FAILED)

    def test_second_claim_of_same_pending_job_returns_none(self):
        campaign, job = self.queue(3)

        first = drain_once()
        second = drain_once()

        self.assertIsNotNone(first)
        self.assertIsNone(second)
        job.refresh_from_db()
        self.assertEqual(job.status, NotificationJob.JobStatus.DONE)
        self.assertEqual(job.recipients.count(), 3)
        self.assertEqual(len(mail.outbox), 3)

    def test_job_is_running_while_sending(self):
        campaign, job = self.queue(1)
        seen = {}

        def inspect(subject, body, from_email, recipients, **kwargs):
            seen["status"] = NotificationJob.objects.get(pk=job.pk).status
            return 1

        with patch("automation.services_send.send_mail", side_effect=inspect):
            drain_once()

        self.assertEqual(seen["status"], NotificationJob.JobStatus.RUNNING)

    def test_sms_channel_is_simulated_with_explicit_marker(self):
        campaign, job = self.queue(20, channel=Campaign.CampaignChannel.SMS)
        captured = io.StringIO()

        from contextlib import redirect_stdout

        with redirect_stdout(captured):
            drain_once()

        job.refresh_from_db()
        self.assertEqual(job.status, NotificationJob.JobStatus.DONE)
        self.assertEqual(job.recipients.count(), 20)
        self.assertEqual(job.recipients.filter(ok=True).count(), 20)
        self.assertEqual(
            list(job.recipients.values_list("error", flat=True)),
            [SIMULATED_SMS_MARKER] * 20,
        )
        self.assertIn("[SIMULATED SMS]", captured.getvalue())
        self.assertEqual(len(mail.outbox), 0)

    def test_both_channel_sends_email_and_simulated_sms(self):
        campaign, job = self.queue(3, channel=Campaign.CampaignChannel.BOTH)

        drain_once()

        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(job.recipients.count(), 6)
        self.assertEqual(job.recipients.filter(error=SIMULATED_SMS_MARKER).count(), 3)
        self.assertEqual(job_counts(job)["sent"], 6)
        campaign.refresh_from_db()
        self.assertEqual(campaign.sent_count, 6)

    def test_empty_queue_returns_none(self):
        self.assertIsNone(drain_once())


class RunWorkerCommandTests(WorkerTestBase):
    def test_command_drains_all_pending_jobs_and_prints_summary(self):
        self.queue(2, name="First blast")
        self.make_customers(2, start=3)
        campaign = self.make_campaign(name="Second blast")
        queue_campaign(campaign, user=self.marketing)

        output = io.StringIO()
        call_command("runworker", stdout=output)

        self.assertEqual(
            NotificationJob.objects.filter(status=NotificationJob.JobStatus.DONE).count(),
            2,
        )
        self.assertIn("Job #", output.getvalue())
        self.assertIn("Drained 2 jobs", output.getvalue())

    def test_command_reports_empty_queue(self):
        output = io.StringIO()
        call_command("runworker", stdout=output)
        self.assertIn("No pending jobs", output.getvalue())


class JobPageTests(WorkerTestBase):
    def setUp(self):
        super().setUp()
        self.make_customers(30)
        self.campaign = Campaign.objects.create(
            name="Send log campaign",
            channel=Campaign.CampaignChannel.EMAIL,
            segment={},
            subject="Hello {name}",
            body_template="Hi {name}",
            created_by=self.marketing,
        )
        self.job = queue_campaign(self.campaign, user=self.marketing)

    def _drain(self):
        return drain_once(limit=40)

    def test_job_list_and_detail_follow_role_matrix(self):
        list_url = reverse("automation:job_list")
        detail_url = reverse("automation:job_detail", args=[self.job.pk])
        self.assert_role_matrix(list_url, allowed=["MANAGER", "MARKETING"])
        self.assert_role_matrix(detail_url, allowed=["MANAGER", "MARKETING"])

    def test_job_list_shows_status_and_links_to_detail(self):
        self.login_as("MARKETING")
        response = self.client.get(reverse("automation:job_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Send log")
        self.assertContains(
            response, reverse("automation:job_detail", args=[self.job.pk])
        )
        self.assertContains(response, "Pending")

    def test_job_detail_shows_counters_and_paginates_log(self):
        self._drain()
        self.login_as("MARKETING")

        response = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["sent_count"], 30)
        self.assertEqual(response.context["failed_count"], 0)
        self.assertEqual(response.context["audience_count"], 30)
        self.assertEqual(response.context["page_obj"].paginator.count, 30)
        self.assertContains(response, "customer01@example.com")
        self.assertNotContains(response, "customer30@example.com")

        page_two = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk]), {"page": 2}
        )
        self.assertContains(page_two, "customer30@example.com")

    def test_fragment_one_returns_progress_partial_only(self):
        self._drain()
        self.login_as("MARKETING")

        response = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk]),
            {"fragment": "1"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn("<html", body.lower())
        self.assertNotIn("breadcrumbs", body)
        self.assertIn('data-label="Recipient"', body)
        self.assertIn("Messages sent", body)

    def test_status_one_returns_json_poll_summary(self):
        self._drain()
        self.login_as("MARKETING")

        response = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk]),
            {"status": "1"},
        )

        payload = response.json()
        self.assertEqual(payload["status"], "DONE")
        self.assertEqual(payload["sent"], 30)
        self.assertEqual(payload["failed"], 0)
        self.assertTrue(payload["finished"])
        self.assertIn("Done", payload["value"])

    def test_detail_page_exposes_the_five_second_poll_hook(self):
        self.login_as("MARKETING")
        response = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk])
        )
        self.assertContains(response, 'data-poll="')
        self.assertContains(response, "?status=1")

    def test_fragment_rejects_other_roles(self):
        self.login_as("SUPPORT")
        response = self.client.get(
            reverse("automation:job_detail", args=[self.job.pk]),
            {"fragment": "1"},
        )
        self.assertIn(response.status_code, (403, 302))