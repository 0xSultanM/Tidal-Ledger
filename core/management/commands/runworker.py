"""``manage.py runworker`` — drain the outbox from a second terminal (01 §2.5).

Default behaviour is one pass: claim PENDING ``NotificationJob`` rows until the
queue is empty, print a one-line summary per job, then exit. ``--loop`` keeps
polling forever (``--sleep`` seconds between empty polls), which is the local
demo mode; the Vercel cron endpoint calls the same ``drain_once()`` service.
"""

from __future__ import annotations

import time

from django.core.management.base import BaseCommand

from automation.services_send import drain_once, job_counts


class Command(BaseCommand):
    help = "Process pending notification jobs (email for real, SMS simulated)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Keep polling instead of exiting when the queue is empty.",
        )
        parser.add_argument(
            "--sleep",
            type=float,
            default=2.0,
            metavar="SECONDS",
            help="Seconds to wait between polls in --loop mode (default: 2).",
        )

    def handle(self, *args, **options):
        loop = options["loop"]
        sleep_for = max(0.0, options["sleep"])
        processed = 0

        while True:
            job = drain_once()
            if job is None:
                if not loop:
                    break
                time.sleep(sleep_for)
                continue

            processed += 1
            counts = job_counts(job)
            campaign = job.campaign.name if job.campaign else "—"
            self.stdout.write(
                f"Job #{job.pk} {job.kind} “{campaign}” → {job.status} "
                f"(sent {counts['sent']} · failed {counts['failed']})"
            )
            if job.error_text:
                self.stdout.write(f"  error: {job.error_text}")

        if processed == 0:
            self.stdout.write("No pending jobs.")
        else:
            self.stdout.write(
                self.style.SUCCESS(f"Drained {processed} job{'s' if processed != 1 else ''}.")
            )