"""WP-5.1 — local SQLite backup command + the Vercel Cron worker endpoint.

Backup contract (01 §2.8): ``backup_db --keep N`` writes a timestamped copy
through SQLite's online-backup API, the copy opens and passes
``PRAGMA integrity_check``, exactly N snapshots survive pruning, and the
command is a harmless no-op when ``DATABASE_URL`` selects production Neon.

Cron contract (01 §2.5): ``/worker/run/`` is 403 without ``X-Cron-Secret``,
drains at most three jobs with the correct secret, and is CSRF-exempt.
"""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings

STAMP_RE = re.compile(r"^db-\d{8}-\d{6}(?:-\d{2,})?\.sqlite3$")
SECRET = "unit-test-cron-secret"


class BackupCommandTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "db.sqlite3"
        self.out = self.root / "backups"
        self.out.mkdir()
        self._connect().close()
        self._apply("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")

    # -- helpers ----------------------------------------------------------
    def _connect(self):
        return sqlite3.connect(str(self.source), timeout=20)

    def _apply(self, sql, params=()):
        conn = self._connect()
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def _add_row(self, name):
        self._apply("INSERT INTO item (name) VALUES (?)", (name,))

    def _run(self, *args):
        with patch.dict(
            settings.DATABASES["default"],
            {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": str(self.source),
            },
        ):
            call_command("backup_db", "--output-dir", str(self.out), *args)

    def _snapshots(self):
        return sorted(path for path in self.out.iterdir() if STAMP_RE.match(path.name))

    def _row_count(self, path):
        conn = sqlite3.connect(str(path))
        try:
            return conn.execute("SELECT COUNT(*) FROM item").fetchone()[0]
        finally:
            conn.close()

    # -- tests ------------------------------------------------------------
    def test_backup_file_opens_and_passes_integrity_check(self):
        self._add_row("alpha")

        self._run()

        snapshots = self._snapshots()
        self.assertEqual(len(snapshots), 1)
        self.assertRegex(snapshots[0].name, r"^db-\d{8}-\d{6}\.sqlite3$")

        conn = sqlite3.connect(str(snapshots[0]))
        try:
            self.assertEqual(
                conn.execute("PRAGMA integrity_check").fetchone()[0], "ok"
            )
            self.assertEqual(
                conn.execute("SELECT name FROM item").fetchall(), [("alpha",)]
            )
        finally:
            conn.close()

    def test_keep_prunes_to_exactly_n_newest_snapshots(self):
        for index in range(1, 6):
            self._add_row(f"row-{index}")
            self._run("--keep", "3")

        snapshots = self._snapshots()
        self.assertEqual(len(snapshots), 3)
        self.assertEqual(
            sorted(self._row_count(path) for path in snapshots), [3, 4, 5]
        )

    def test_noop_when_database_url_is_set(self):
        self._add_row("alpha")
        with patch.dict(os.environ, {"DATABASE_URL": "postgres://user@neon/db"}):
            self._run("--keep", "3")

        self.assertEqual(self._snapshots(), [])
        self.assertFalse(any(self.out.iterdir()))

    def test_non_sqlite_engine_is_a_noop(self):
        with patch.dict(
            settings.DATABASES["default"],
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "prod",
            },
        ):
            call_command("backup_db", "--output-dir", str(self.out))

        self.assertEqual(self._snapshots(), [])


@override_settings(WORKER_CRON_SECRET=SECRET)
class WorkerCronEndpointTests(TestCase):
    url = "/worker/run/"

    def test_post_without_secret_is_403(self):
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json(), {"error": "invalid or missing X-Cron-Secret"}
        )

    def test_wrong_secret_is_403(self):
        response = self.client.post(self.url, HTTP_X_CRON_SECRET="wrong")

        self.assertEqual(response.status_code, 403)

    def test_get_without_secret_is_403_even_for_vercel_cron_shape(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    @patch("core.views_worker.drain_once", return_value=None)
    def test_secret_drains_and_reports_counts(self, drain_once):
        response = self.client.post(self.url, HTTP_X_CRON_SECRET=SECRET)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["drained"], 0)
        self.assertEqual(payload["pending"], 0)
        self.assertEqual(drain_once.call_count, 1)

    @patch("core.views_worker.job_counts", return_value={"sent": 2, "failed": 0, "total": 2})
    @patch("core.views_worker.drain_once")
    def test_at_most_three_jobs_per_run(self, drain_once, _job_counts):
        drain_once.side_effect = [
            SimpleNamespace(pk=1, status="DONE", error_text=""),
            SimpleNamespace(pk=2, status="DONE", error_text=""),
            SimpleNamespace(pk=3, status="DONE", error_text=""),
            SimpleNamespace(pk=4, status="DONE", error_text=""),
        ]

        response = self.client.post(self.url, HTTP_X_CRON_SECRET=SECRET)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["drained"], 3)
        self.assertEqual(payload["sent"], 6)
        self.assertEqual([job["id"] for job in payload["jobs"]], [1, 2, 3])
        self.assertEqual(drain_once.call_count, 3)

    @patch("core.views_worker.drain_once", return_value=None)
    def test_vercel_bearer_token_and_csrf_exempt_post_are_accepted(self, _drain):
        bearer = self.client.get(self.url, HTTP_AUTHORIZATION=f"Bearer {SECRET}")
        self.assertEqual(bearer.status_code, 200)

        csrf_client = Client(enforce_csrf_checks=True)
        post = csrf_client.post(self.url, HTTP_X_CRON_SECRET=SECRET)
        self.assertEqual(post.status_code, 200)