"""``manage.py run_rules`` — the nightly automation pass (WP-3.10).

Evaluates every active :class:`automation.models.AutomationRule` exactly once
via :func:`automation.services_rules.run_active_rules` and prints a per-rule
summary.  ``FESTIVAL_OFFER`` rules create at most one campaign per festival per
calendar day (deterministic name key), so the command is safe to run from a
cron entry, a worker loop, or by hand from the demo terminal::

    # every evening at 20:00 — crontab example
    0 20 * * * cd /path/to/Project && .venv/bin/python manage.py run_rules

The command is deliberately a one-shot pass: scheduling belongs to cron (dev /
prod) or the existing Vercel cron endpoint, not to this process.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from automation.services_rules import run_active_rules


class Command(BaseCommand):
    help = "Evaluate active automation rules once (nightly pass)."

    def handle(self, *args, **options):
        results = run_active_rules()
        if not results:
            self.stdout.write("No active automation rules.")
            return

        queued = 0
        for result in results:
            rule = result.rule
            if result.job is not None:
                queued += 1
            self.stdout.write(
                f"Rule #{rule.pk} {rule.type}: {result.status} — {result.detail}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(results)} rule{'s' if len(results) != 1 else ''} "
                f"evaluated · {queued} campaign"
                f"{'s' if queued != 1 else ''} queued."
            )
        )