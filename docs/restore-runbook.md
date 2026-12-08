# Restore runbook

Two backup tiers (01 §2.8):

| Tier | Where | How to restore |
|---|---|---|
| Production | Neon Postgres restore points / branches | §1 below |
| Local dev/demo | `backups/db-YYYYMMDD-HHMMSS.sqlite3` from `manage.py backup_db` | §2 below |

The rule for both: **stop writes first, restore, verify, then reopen traffic.**
Never restore over a live database while `runserver` or `runworker` is writing.

---

## 1. Production — Neon restore

Neon keeps a restore window on every branch (plan-dependent; the free tier
retains history, not unlimited PITR). Restores are non-destructive: you create
a new branch at a past timestamp and point the app at it.

1. Open <https://console.neon.tech> → project `b2b-crm` → **Branches**.
2. Choose the production branch (`main` / `production`) → **Restore**.
3. Pick a timestamp **before** the bad write/deploy (from the incident notes or
   the deploy log) and create the restored branch, e.g. `restore-20261208-1015`.
4. Open the restored branch and copy its **pooled** connection string.
5. Smoke-test the restored data from a laptop before touching production:

   ```bash
   export DATABASE_URL="postgresql://...-pooler...neon.tech/neondb?sslmode=require"
   export DJANGO_SETTINGS_MODULE=config.settings_prod
   export DJANGO_SECRET_KEY="<existing production value>"
   export WORKER_CRON_SECRET="<existing production value>"
   .venv/bin/python manage.py migrate --noinput       # forward-only, idempotent
   .venv/bin/python manage.py shell -c "from accounts.models import User; print(User.objects.count())"
   ```

6. Repoint Vercel at the restored branch:

   ```bash
   vercel env rm DATABASE_URL production
   vercel env add DATABASE_URL production        # paste restored pooled URL
   vercel --prod
   ```

7. Verify: open the production `/login/`, sign in, read one dashboard KPI and
   perform one harmless write (create then delete a stock item, or post and
   void a test invoice).
8. Keep the old branch until the demo/assignment is over; delete it only after
   the restored branch has run cleanly for a day.

If the production database is completely gone, create a fresh Neon project and
repeat `docs/deploy.md` §1–§4. Migrations rebuild an empty schema; data comes
from the last Neon branch/restore point or the weekly `dumpdata` export.

### Portable JSON export (optional, manual)

Neon restore points live inside Neon. For a copy the team owns:

```bash
export DATABASE_URL="<production URL>"
export DJANGO_SETTINGS_MODULE=config.settings_prod
export DJANGO_SECRET_KEY="<existing production value>"
export WORKER_CRON_SECRET="<existing production value>"
.venv/bin/python manage.py dumpdata --natural-foreign --natural-primary \
  --indent 2 -o "backups/prod-dump-$(date +%Y%m%d).json"
```

Restore a dump into an empty database with `loaddata backups/prod-dump-*.json`
(after `migrate`). This is a manual safety net; the Vercel deployment does not
schedule it automatically.

---

## 2. Local — SQLite snapshot restore

### 2.1 Find and validate a snapshot

```bash
ls -lt backups/db-*.sqlite3 | head -5
sqlite3 backups/db-20261208-101500.sqlite3 "PRAGMA integrity_check;"
# must print: ok
```

If `integrity_check` does not print `ok`, try the next newest snapshot. A
snapshot that fails the check was not produced by `backup_db` (the command
verifies every copy before keeping it) or has been damaged on disk.

### 2.2 Stop writers

Stop `runserver` and `runworker` (Ctrl-C both terminals, or stop
`scripts/run.sh`). Do not skip this — a `.sqlite3-wal` file left behind belongs
to the old database.

### 2.3 Preserve the broken database, then restore

```bash
cp db.sqlite3 "db.sqlite3.broken-$(date +%Y%m%d-%H%M%S)"
rm -f db.sqlite3-wal db.sqlite3-shm
cp backups/db-20261208-101500.sqlite3 db.sqlite3
```

### 2.4 Migrate forward and verify

```bash
source .venv/bin/activate
python manage.py migrate            # forward-only; applies migrations newer than the snapshot
python manage.py check
python manage.py test core.tests.test_backup
bash scripts/run.sh
```

Open <http://127.0.0.1:8000/login/>, sign in as `manager@b2bdemo.com` /
`Demo12345!`, and check a list page + the dashboard. If the snapshot predates
the current code, `migrate` brings the schema forward; data added after the
snapshot is intentionally gone.

### 2.5 Close the incident

- Take a fresh snapshot once the restored DB is confirmed good:

  ```bash
  python manage.py backup_db --keep 14
  ```

- Record the snapshot filename, restore time, and data-loss window in the team
  notes.
- Delete `db.sqlite3.broken-*` only after the demo is over (it may still be the
  only copy of the most recent rows).

### 2.6 Golden demo database

If `data/demo/db.sqlite3` exists (WP-5.4), it is a **read-only reference** seed,
not a backup. To reset the demo to its known-good state:

```bash
cp data/demo/db.sqlite3 db.sqlite3
rm -f db.sqlite3-wal db.sqlite3-shm
python manage.py migrate
```

Do not overwrite `data/demo/db.sqlite3` with a live database; it is committed
to git as the deterministic demo seed.