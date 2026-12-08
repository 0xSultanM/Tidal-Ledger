# 7. Deployment

## 7.1 Target topology

Production is **Vercel (Python function) + Neon Postgres**:

```
Git push / vercel --prod
   │
   ├─ build: DJANGO_SETTINGS_MODULE=config.settings_prod
   │         python manage.py migrate --noinput
   │         python manage.py collectstatic --noinput
   │
   ├─ function: api/index.py  (a2wsgi WSGIMiddleware → Django WSGI)
   │            maxDuration 60 s, includes templates + staticfiles
   │
   ├─ static: WhiteNoise inside the function; every /static/* rewrite
   │          also lands on /api, so there is no separate static bundle
   │
   ├─ database: Neon pooled Postgres (?sslmode=require)
   │            migrations run once per deployment in the build step
   │
   └─ cron: GET /worker/run/ every 5 minutes
            header X-Cron-Secret or Vercel's Authorization: Bearer
```

Local development and the classroom demo are unchanged: SQLite + `runserver` +
`runworker` (two terminals), no cloud account needed.

## 7.2 Environment variables

Set these for the Vercel **Production** environment (Preview too if used).

| Variable | Required | Purpose / example |
|---|---|---|
| `DATABASE_URL` | **yes** | Neon **pooled** URL ending `?sslmode=require`. The `-pooler` host is required for serverless; the direct host exhausts connections |
| `DJANGO_SETTINGS_MODULE` | **yes** | `config.settings_prod`; also pinned by `api/index.py` |
| `DJANGO_SECRET_KEY` | **yes** | ≥50 random chars; the module refuses to boot with the dev default |
| `WORKER_CRON_SECRET` | **yes** | random 32+ chars; `/worker/run/` returns 403 without it |
| `CRON_SECRET` | **yes** | **same value** as `WORKER_CRON_SECRET`; Vercel adds `Authorization: Bearer <CRON_SECRET>` to cron calls |
| `INTAKE_TOKEN` | recommended | shared secret for the simulated WhatsApp/Messenger webhook (`X-Ingest-Token`) |
| `DJANGO_ALLOWED_HOSTS` | optional | comma-separated custom domains; `.vercel.app` is built in |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | optional | comma-separated origins for a custom domain |
| `EMAIL_HOST_USER` | optional | Gmail address for **real** campaign e-mail |
| `EMAIL_HOST_PASSWORD` | optional | 16-character Google App Password (not the account password) |
| `DEFAULT_FROM_EMAIL` | optional | `B2B Demo <you@gmail.com>` |
| `EMAIL_BACKEND` | optional | defaults to SMTP when `EMAIL_HOST_USER` is set, otherwise console |

Generate the two secrets once:

```bash
python -c "import secrets; print('SECRET=' + secrets.token_urlsafe(50))"
python -c "import secrets; print('CRON='   + secrets.token_urlsafe(32))"
```

## 7.3 Build and first deploy

```bash
npm i -g vercel
vercel login
vercel link

vercel env add DATABASE_URL production
vercel env add DJANGO_SETTINGS_MODULE production   # config.settings_prod
vercel env add DJANGO_SECRET_KEY production
vercel env add WORKER_CRON_SECRET production
vercel env add CRON_SECRET production              # same value
vercel env add INTAKE_TOKEN production
vercel --prod
```

The complete step-by-step Neon project creation, pooled-URL check and
troubleshooting are in [`docs/deploy.md`](../deploy.md). The build command is
declared in `vercel.json`; it pins `config.settings_prod` inline so migrations
cannot accidentally run against a throw-away SQLite file.

Two deployment assumptions are deliberate:

- **Migrations run in the build step**, once per deployment, before traffic
  moves. Do not deploy two branches concurrently against the same Neon
  database.
- **`/admin` is manager-only** through `RoleRouteMiddleware`, and the admin app
  still requires `is_staff`. The demo manager is not a superuser by default.

## 7.4 Cron worker

`vercel.json` schedules:

```json
{ "path": "/worker/run/", "schedule": "*/5 * * * *" }
```

`core/views_worker.py` accepts `GET` (what Vercel sends) and `POST` (the
documented manual contract), is CSRF-exempt, and uses a constant-time compare
against `WORKER_CRON_SECRET`. It drains at most **three** `NotificationJob`
rows per call and returns JSON:

```bash
curl -X POST "https://YOUR-APP.vercel.app/worker/run/" \
  -H "X-Cron-Secret: $WORKER_CRON_SECRET"
# {"ok": true, "drained": 1, "sent": 24, "failed": 0, "pending": 0, "jobs": [...]}
```

The code path is `automation.services_send.drain_once()`, the same function
`manage.py runworker` calls. There is no second sender.

**Vercel Hobby caveat:** Hobby projects may restrict cron frequency to once per
day. The free demo still works because the staff UI keeps the manual **Run
queue** button and the local `runworker` command. If Vercel rejects the
5-minute schedule, change it to `0 6 * * *`; the localhost demo does not depend
on cron.

## 7.5 Backups: two tiers

| Tier | Mechanism | Restore |
|---|---|---|
| **Local/dev (SQLite, NFR 1.3)** | `manage.py backup_db` uses Python's `sqlite3` **online backup API**, WAL-safe, writes `backups/db-YYYYMMDD-HHMMSS.sqlite3`, prunes to `--keep N` (default 14). Run at the start of the day and before/after a demo | stop `runserver`/`runworker`, copy the snapshot over `db.sqlite3`, verify, restart |
| **Production (Neon)** | Neon branch/restore points are the platform backup; the team-owned portable copy is a **manual** `manage.py dumpdata` export documented in the restore runbook (no weekly cron is configured in `vercel.json`) | create a branch at a timestamp before the bad write, smoke-test the pooled URL, repoint `DATABASE_URL`, redeploy |

`backup_db` is a harmless no-op when `DATABASE_URL` is set or the engine is not
SQLite, so the command is safe to leave in a runbook. The full restore sequence
(including the "stop writes first" rule) is in
[`docs/restore-runbook.md`](../restore-runbook.md).

## 7.6 Integration boundary — what is real and what is simulated

This is the most important paragraph for the viva.

| Channel | Status | What exists in the code |
|---|---|---|
| **E-mail** | **Live** | `automation/services_send.py` renders `{name}`/`{company}` per recipient and calls Django's `send_mail`. Default backend is **console** (the worker prints the message; fully offline). Setting `EMAIL_HOST_USER` + `EMAIL_HOST_PASSWORD` switches to **SMTP/Gmail** with an app password. The test suite uses `locmem` |
| **WhatsApp** | **Simulated transport, real contract** | `POST /support/webhook/whatsapp/` requires `X-Ingest-Token`, accepts provider-shaped JSON `{customer_phone, customer_name, message, external_id?}` and creates `Ticket(source=WHATSAPP)`. The Support UI's **Simulate incoming message** form posts through the same service. No Meta Cloud API call is made |
| **Messenger** | **Simulated transport, real contract** | `POST /support/webhook/messenger/`, same handler, `source=MESSENGER` |
| **SMS** | **Simulated** | The worker records a per-recipient `RecipientLog` with an explicit simulated marker; there is no gateway call, no merchant account, no delivery receipt. SMS segment maths (160 chars) is real and shown in the builder |
| **Payments** | **Recorded, not processed** | `record_receipt()` records a receipt against a receivable; no bKash/bank API is called |

Why this boundary is defensible: Meta's WhatsApp Cloud API needs a Meta
Business account, app review, a verified number and a public HTTPS webhook with
signature checks. A real BD SMS gateway needs a paid merchant account. Neither
can be demonstrated in a classroom without the provider cooperating. The
system builds the **contract** (token, JSON shape, source enum, idempotency
hook) so a real provider is a view-layer change, not a schema change. The
report and the UI both say "simulated" rather than implying a live integration.

## 7.7 Local demo fallback (recommended in class)

Venue Wi-Fi, a Neon cold start or a Vercel quota failure must not sink the
presentation. The primary path is localhost with the golden database:

```bash
source .venv/bin/activate
cp data/demo/db.sqlite3 db.sqlite3          # golden snapshot
python manage.py runserver 127.0.0.1:8000   # terminal 1
python manage.py runworker --loop           # terminal 2
```

Open <http://127.0.0.1:8000/login/> and use the credentials in the README.
Take a backup before the demo:

```bash
python manage.py backup_db --keep 14
```

`bash scripts/run.sh` starts both processes in one foreground command, but its
worker makes a **single pass** (it drains pre-existing jobs then exits). For the
campaign demo, where a newly queued job must be drained live, keep the separate
`runworker --loop` terminal or use the **Run queue** button.

## 7.8 What was actually verified

The deploy kit was smoke-tested with production settings and a disposable
SQLite file:

```bash
export DJANGO_SETTINGS_MODULE=config.settings_prod
export DATABASE_URL="sqlite:////tmp/wp51-prod-smoke.sqlite3"
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
export WORKER_CRON_SECRET="local-smoke-cron-secret"
export DJANGO_ALLOWED_HOSTS="127.0.0.1,localhost"
.venv/bin/python manage.py check --deploy
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput
```

Also verified locally: `backup_db` snapshots pass `PRAGMA integrity_check`;
`--keep` retains exactly N; the command no-ops with `DATABASE_URL` set;
`/worker/run/` returns 403 without the secret and drains with it.

**Not verified:** creating the Neon project, `vercel login`/`link`, setting real
environment variables, `vercel --prod`, a production login/write and a real
cron invocation. No cloud credentials were available. The report states this
rather than claiming a deployment that did not happen.