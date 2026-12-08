"""``manage.py backup_db`` — daily SQLite snapshot via the online-backup API.

Local/dev only (01 §2.8): a raw ``cp db.sqlite3`` can capture a torn WAL write,
so this command uses the stdlib ``sqlite3`` connection's :meth:`backup` method
while the server and worker keep running. Files land in ``backups/`` as
``db-YYYYMMDD-HHMMSS.sqlite3``; ``--keep N`` prunes older snapshots.

Production runs on Neon Postgres, where platform restore points are the
backup (01 §2.8). When ``DATABASE_URL`` is exported the command prints a
warning and exits successfully without touching the filesystem — a harmless
no-op that keeps ``vercel.json``'s build/release step and habitual local
commands safe to run against prod settings.
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

STAMP_FORMAT = "%Y%m%d-%H%M%S"
BACKUP_RE = re.compile(r"^db-(\d{8}-\d{6})(?:-(\d{2,}))?\.sqlite3$")
DEFAULT_KEEP = 14


def _sort_key(path: Path) -> tuple[str, int, str]:
    """Order by embedded timestamp then collision suffix (never mtime)."""
    match = BACKUP_RE.match(path.name)
    if match is None:  # pragma: no cover - filtered by the caller's regex
        return ("", 0, path.name)
    return (match.group(1), int(match.group(2) or 0), path.name)


class Command(BaseCommand):
    help = "Snapshot the local SQLite database safely (no-op under DATABASE_URL)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--keep",
            type=int,
            default=DEFAULT_KEEP,
            metavar="N",
            help=f"How many timestamped snapshots to retain (default: {DEFAULT_KEEP}).",
        )
        parser.add_argument(
            "--output-dir",
            default=None,
            metavar="DIR",
            help=(
                "Destination directory (default: <project>/backups). "
                "Used by tests and by the restore runbook."
            ),
        )

    def handle(self, *args, **options):
        keep = options["keep"]
        if keep < 1:
            raise CommandError("--keep must be at least 1.")

        if os.environ.get("DATABASE_URL"):
            self.stdout.write(
                self.style.WARNING(
                    "DATABASE_URL is set — production uses Neon restore points "
                    "(01 §2.8). Local SQLite backup skipped; nothing to do."
                )
            )
            return

        db_config = settings.DATABASES["default"]
        engine = str(db_config.get("ENGINE", ""))
        if not engine.endswith("sqlite3"):
            self.stdout.write(
                self.style.WARNING(
                    f"Database engine is {engine or 'unknown'}, not SQLite. "
                    "backup_db only snapshots local SQLite; nothing to do."
                )
            )
            return

        source = Path(str(db_config.get("NAME", "")))
        if str(source) == ":memory:" or not source.is_file():
            raise CommandError(
                f"SQLite database not found at {source}. Run `manage.py migrate` first."
            )

        output_dir = (
            Path(options["output_dir"]).expanduser()
            if options["output_dir"]
            else Path(settings.BASE_DIR) / "backups"
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        destination = self._next_path(output_dir)
        self._backup(source, destination)
        self._verify(destination)

        self.stdout.write(
            self.style.SUCCESS(
                f"Backed up {source} → {destination} "
                f"({destination.stat().st_size:,} bytes)."
            )
        )

        removed = self._prune(output_dir, keep)
        if removed:
            self.stdout.write(f"Pruned {removed} old snapshot(s); kept the newest {keep}.")
        else:
            self.stdout.write(f"No snapshots pruned; retention is {keep}.")

    # -- internals --------------------------------------------------------
    def _next_path(self, output_dir: Path) -> Path:
        stamp = timezone.localtime().strftime(STAMP_FORMAT)
        base = output_dir / f"db-{stamp}.sqlite3"

        # Same-second collisions: once any name with this stamp exists, keep
        # using suffixed names even if a prune deleted the plain one — reusing
        # the plain name would sort it ahead of its older suffixed siblings.
        highest = -1
        for path in output_dir.iterdir():
            match = BACKUP_RE.match(path.name)
            if match and match.group(1) == stamp:
                highest = max(highest, int(match.group(2) or 0))
        if highest < 0:
            return base
        return output_dir / f"db-{stamp}-{highest + 1:02d}.sqlite3"

    def _backup(self, source: Path, destination: Path) -> None:
        """Copy via SQLite's online backup API, then atomically publish."""
        temporary = destination.with_name(destination.name + ".tmp")
        if temporary.exists():
            temporary.unlink()

        src_conn = sqlite3.connect(str(source), timeout=20)
        try:
            dst_conn = sqlite3.connect(str(temporary))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        finally:
            src_conn.close()

        os.replace(temporary, destination)

    def _verify(self, destination: Path) -> None:
        conn = sqlite3.connect(str(destination))
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
        finally:
            conn.close()
        result = row[0] if row else ""
        if result != "ok":
            destination.unlink(missing_ok=True)
            raise CommandError(f"Backup failed PRAGMA integrity_check: {result or 'no result'}")

    def _prune(self, output_dir: Path, keep: int) -> int:
        snapshots = sorted(
            (path for path in output_dir.iterdir() if BACKUP_RE.match(path.name)),
            key=_sort_key,
            reverse=True,
        )
        stale = snapshots[keep:]
        for path in stale:
            path.unlink(missing_ok=True)
        return len(stale)