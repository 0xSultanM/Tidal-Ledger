"""WP-4.6 — K9 send log, confirm modal and per-message evidence filters.

Covers:

* the send log renders jobs with status/campaign filters and pagination;
* the CSV export honours the same filters and matches the on-screen rows;
* the "Send now" confirm modal shows the exact ``resolve_recipients`` count on
  both the campaign list and the builder;
* cancelling leaves the outbox untouched, confirming creates exactly one job;
* the queued toast names the count and redirects to the job progress page;
* the job detail page filters ``RecipientLog`` rows by ok/failed and shows the
  error text;
* MANAGER/MARKETING can open the log + CSV, SUPPORT/HR_FINANCE get 403.
"""

from __future__ import annotations

import csv
import io
from datetime import date

from automation.models import Campaign, NotificationJob, RecipientLog
from automation.services_campaigns import queue_campaign, resolve_recipients
from core.tests.base import RoleTestCase
from support.models import Customer


class LogTestBase(RoleTestCase):
    def make_customer(self, name, email, area="Dhaka"):
        return Customer.objects.create(
            name=name,
            company=f"{name} Co",
            email=email,
            phone="+8801712345678",
            area=area,
            since=date(2025, 1, 15),
        )

    def make_campaign(self, name="Eid blast", segment=None, status=None):
        return Campaign.objects.create(
            name=name,
            channel=Campaign.CampaignChannel.EMAIL,
            segment=segment if segment is not None else {},
            subject="Eid Mubarak",
            body_template="Eid Mubarak, {name}!",
            status=status or Campaign.CampaignStatus.DRAFT,
            created_by=self.marketing,
        )

    def make_job(self, campaign=None, status=NotificationJob.JobStatus.DONE, count=2):
        job = NotificationJob.objects.create(
            kind="CAMPAIGN",
            campaign=campaign,
            status=status,
            payload={"channel": "EMAIL", "count": count},
        )
        return job

    def add_logs(self, job, ok=2, failed=1):
        for index in range(ok):
            RecipientLog.objects.create(
                job=job, email=f"ok{index}@example.com", ok=True
            )
        for index in range(failed):
            RecipientLog.objects.create(
                job=job,
                email=f"failed{index}@example.com",
                ok=False,
                error="550 mailbox unavailable",
            )


class SendLogPageTests(LogTestBase):
    def setUp(self):
        super().setUp()
        self.customer = self.make_customer("Nusrat", "nusrat@example.com")
        self.other = self.make_customer("Rahim", "rahim@example.com", "Chattogram")
        self.campaign = self.make_campaign()
        self.job = self.make_job(self.campaign)
        self.other_campaign = self.make_campaign("Friday SMS")
        self.other_job = self.make_job(
            self.other_campaign, status=NotificationJob.JobStatus.FAILED
        )

    def test_log_page_renders_jobs_and_links_to_detail(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:log_list"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "automation/log_list.html")
        self.assertContains(response, "Send log")
        self.assertContains(
            response, self.url_of("automation:job_detail", self.job.pk)
        )
        self.assertContains(response, "Eid blast")
        self.assertEqual(response.context["total_count"], 2)

    def test_status_filter_limits_the_batches(self):
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:log_list"),
            {"status": NotificationJob.JobStatus.FAILED},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [job.campaign.name for job in response.context["jobs"]], ["Friday SMS"]
        )
        self.assertEqual(response.context["total_count"], 1)

    def test_campaign_filter_limits_the_batches(self):
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:log_list"), {"campaign": self.campaign.pk}
        )

        self.assertEqual(response.context["total_count"], 1)
        self.assertEqual(
            [job.campaign.name for job in response.context["jobs"]], ["Eid blast"]
        )
        self.assertEqual(response.context["campaign_selected"], str(self.campaign.pk))

    def test_log_paginates_at_twenty_five_jobs(self):
        for index in range(28):
            self.make_job(self.campaign, count=1)
        self.login_as("MARKETING")

        first = self.client.get(self.url_of("automation:log_list"))
        second = self.client.get(self.url_of("automation:log_list"), {"page": 2})

        self.assertEqual(first.context["page_obj"].paginator.count, 30)
        self.assertEqual(len(first.context["jobs"]), 25)
        self.assertEqual(len(second.context["jobs"]), 5)

    def test_csv_export_matches_the_filtered_rows(self):
        self.add_logs(self.job, ok=2, failed=1)
        self.login_as("MARKETING")

        response = self.client.get(
            self.url_of("automation:log_export"), {"campaign": self.campaign.pk}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("send-log.csv", response["Content-Disposition"])

        text = b"".join(response.streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Job"], str(self.job.pk))
        self.assertEqual(rows[0]["Campaign"], "Eid blast")
        self.assertEqual(rows[0]["Channel"], "EMAIL")
        self.assertEqual(rows[0]["Status"], "Done")
        self.assertEqual(rows[0]["Sent"], "2")
        self.assertEqual(rows[0]["Failed"], "1")
        self.assertEqual(rows[0]["Recipients"], "2")

    def test_csv_export_without_filters_contains_every_batch(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:log_export"))
        text = b"".join(response.streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual({row["Job"] for row in rows}, {str(self.job.pk), str(self.other_job.pk)})


class ConfirmModalTests(LogTestBase):
    def setUp(self):
        super().setUp()
        self.make_customer("Nusrat", "nusrat@example.com", "Dhaka")
        self.make_customer("Rahim", "rahim@example.com", "Chattogram")
        self.campaign = self.make_campaign(segment={"area": "Dhaka"})

    def test_campaign_list_modal_shows_the_exact_recipient_count(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:campaign_list"))

        self.assertContains(response, 'data-modal-open="send-campaign-')
        self.assertContains(response, 'id="send-campaign-')
        self.assertContains(response, 'data-recipient-count="1"')
        self.assertContains(response, "for 1 recipient now")
        self.assertContains(response, "data-modal-close")
        self.assertEqual(resolve_recipients(self.campaign.segment).count(), 1)

    def test_builder_modal_shows_the_exact_recipient_count(self):
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:campaign_edit", self.campaign.pk)
        )

        self.assertContains(response, 'data-modal-open="send-campaign-')
        self.assertContains(response, 'data-recipient-count="1"')
        self.assertContains(response, "for 1 recipient now")
        self.assertContains(response, "data-modal-close")

    def test_cancelling_the_modal_queues_nothing(self):
        self.login_as("MARKETING")
        response = self.client.get(self.url_of("automation:campaign_list"))

        self.assertContains(response, "Cancel")
        self.assertContains(response, 'data-modal-close')
        self.assertEqual(NotificationJob.objects.count(), 0)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.status, Campaign.CampaignStatus.DRAFT)

    def test_confirm_queues_exactly_once_and_redirects_to_the_job(self):
        self.login_as("MARKETING")
        queue_url = self.url_of("automation:campaign_queue", self.campaign.pk)

        response = self.client.post(queue_url, follow=True)
        job = NotificationJob.objects.get(campaign=self.campaign)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Queued for 1 recipient")
        self.assertEqual(
            response.redirect_chain[-1][0],
            self.url_of("automation:job_detail", job.pk),
        )
        self.assertEqual(job.payload["count"], 1)

        # A second click cannot enqueue the same campaign again.
        self.client.post(queue_url)
        self.assertEqual(NotificationJob.objects.filter(campaign=self.campaign).count(), 1)


class JobEvidenceFilterTests(LogTestBase):
    def setUp(self):
        super().setUp()
        self.campaign = self.make_campaign()
        self.job = self.make_job(self.campaign, count=3)
        self.add_logs(self.job, ok=2, failed=1)

    def test_failed_filter_shows_only_error_rows_and_error_text(self):
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:job_detail", self.job.pk), {"result": "failed"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result_selected"], "failed")
        self.assertContains(response, "failed0@example.com")
        self.assertNotContains(response, "ok0@example.com")
        self.assertContains(response, "550 mailbox unavailable")

    def test_ok_filter_shows_only_delivered_rows(self):
        self.login_as("MARKETING")
        response = self.client.get(
            self.url_of("automation:job_detail", self.job.pk), {"result": "ok"}
        )

        self.assertContains(response, "ok0@example.com")
        self.assertNotContains(response, "failed0@example.com")
        self.assertEqual(response.context["log_total"], 2)


class SendLogRoleTests(LogTestBase):
    def test_log_pages_follow_the_marketing_role_matrix(self):
        list_url = self.url_of("automation:log_list")
        export_url = self.url_of("automation:log_export")
        self.assert_role_matrix(list_url, allowed=["MANAGER", "MARKETING"])
        self.assert_role_matrix(export_url, allowed=["MANAGER", "MARKETING"])

    def test_support_and_hr_get_403(self):
        for role in ("SUPPORT", "HR_FINANCE"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(
                    self.client.get(self.url_of("automation:log_list")).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(self.url_of("automation:log_export")).status_code,
                    403,
                )

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(self.url_of("automation:log_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])