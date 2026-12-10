"""Ensure the deployed demo database has a complete, current dataset.

The Vercel build calls this command only when ``DEMO_SEED=1``.  It is a
deliberate, guarded convenience for the public demo:

* an empty database is seeded with the full ``--scale demo`` dataset;
* a partial database is left alone unless ``--refresh-stale`` is passed;
* a database whose CRM dates are still anchored in the future is rebuilt with
  ``--refresh-stale`` so the analytics and funds screens show the story.

Nothing runs when the command is called without either condition.  The
seeder itself is idempotent at the reference-row level and owns only the demo
rows it created (``seed_demo.reset_demo_rows``).
"""

from __future__ import annotations

import os

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Seed the full demo dataset when the database is empty or stale."

    def add_arguments(self, parser):
        parser.add_argument(
            "--refresh-stale",
            action="store_true",
            help=(
                "Rebuild the demo rows when CRM dates are in the future or a "
                "core dataset is missing. Intended for the demo deployment."
            ),
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Run without the DEMO_SEED=1 build guard.",
        )

    def handle(self, *args, **options):
        if not options["force"] and os.environ.get("DEMO_SEED") != "1":
            self.stdout.write(
                "demo data: DEMO_SEED is not 1 — skipped (use --force locally)"
            )
            return

        from finance.models import LedgerEntry
        from sales.models import SalesOpportunity
        from support.models import Customer, Ticket

        refresh_stale = options["refresh_stale"]
        today = timezone.localdate()

        counts = {
            "customers": Customer.objects.count(),
            "ledger entries": LedgerEntry.objects.count(),
            "tickets": Ticket.objects.count(),
            "opportunities": SalesOpportunity.objects.count(),
        }
        empty = all(value == 0 for value in counts.values())
        partial = not empty and any(value == 0 for value in counts.values())

        future_tickets = Ticket.objects.filter(
            created_at__date__gt=today
        ).exists()
        future_opportunities = SalesOpportunity.objects.filter(
            created_at__date__gt=today
        ).exists() or SalesOpportunity.objects.filter(
            closed_at__gt=today
        ).exists()
        stale = future_tickets or future_opportunities

        if empty:
            self.stdout.write("demo data: empty database — seeding full demo")
            call_command("seed_demo", scale="demo", reset=True, present=True)
            return

        if partial or stale:
            reason = "partial dataset" if partial else "future-dated CRM data"
            if refresh_stale:
                self.stdout.write(
                    f"demo data: {reason} — rebuilding with presentation dates"
                )
                call_command("seed_demo", scale="demo", reset=True, present=True)
            else:
                self.stdout.write(
                    f"demo data: {reason} detected; left unchanged. "
                    "Re-run with --refresh-stale to rebuild."
                )
            return

        self.stdout.write(
            "demo data: present and current — nothing to do "
            f"({counts['customers']} customers, {counts['tickets']} tickets, "
            f"{counts['opportunities']} opportunities)"
        )