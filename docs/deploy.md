# Deploying to Vercel + Neon

Production topology (01 §2.12): browser → Vercel edge → one Python function
(`api/index.py`, `a2wsgi` bridge) → Django → Neon Postgres. Static files are
served by WhiteNoise inside the function and/or Vercel's collected-static CDN.
Cron hits `/worker/run/` every 5 minutes.

Local development is unchanged: SQLite + `runserver` + `runworker`.

> **Do not run these steps for the classroom demo unless you have the team
> accounts.** The primary demo path is localhost (see the fallback at the end).

---

## 1. Create the Neon database

1. Sign in at <https://console.neon.tech> and **Create project**.
2. Name it `b2b-crm`, choose the region closest to Dhaka
   (`aws-ap-southeast-1`, Singapore, is the usual choice).
3. On the project dashboard copy the **pooled** connection string. It looks
   like:

   ```text
   postgresql://neondb_owner:AbC123...@ep-cool-name-123456-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```

4. Keep `?sslmode=require` on the URL. If the string you copied lacks it, append
   it manually. The `-pooler` host is required for serverless functions; the
   direct host exhausts connections.

Check the URL parses before deploying:

```bash
export DATABASE_URL="postgresql://...-pooler...neon.tech/neondb?sslmode=require"
.venv/bin/python -c "import dj_database_url, os; print(dj_database_url.parse(os.environ['DATABASE_URL'])['ENGINE'])"
# django.db.backends.postgresql
```

## 2. Create the Vercel project

```bash
npm i -g vercel          # already present in this repo's dev environment
vercel login
cd "/path/to/Project"
vercel link              # create/link the Vercel project
```

`vercel.json` already defines:

| Setting | Value |
|---|---|
| Framework | `null` — disables the Django preset so the `api/index.py` shim + WhiteNoise serve the app |
| Build command | `DJANGO_SETTINGS_MODULE=config.settings_prod python manage.py migrate --noinput && … collectstatic --noinput` |
| Function | `api/index.py` (`@vercel/python`, 60 s max duration) |
| Rewrites | every path (including `/static/*`) → `/api` (the `api/index.py` function) |
| Cron | `GET /worker/run/` every 5 minutes |

The build command pins `config.settings_prod` inline; without it `manage.py`
falls back to `config.settings` (SQLite) and migrations would run against a
throw-away local file instead of Neon. Migrations run in the **build step**,
once per deployment, before traffic moves to the new function. This is a
single-team demo assumption; do not deploy two branches concurrently against
one Neon database.

## 3. Environment variables

Set these for **Production** (and Preview if you use preview URLs):

| Variable | Required | Example / notes |
|---|---|---|
| `DATABASE_URL` | yes | Neon pooled URL with `?sslmode=require` |
| `DJANGO_SETTINGS_MODULE` | yes | `config.settings_prod` — also pin this in the project settings so any Vercel-detected entrypoint uses production config |
| `DJANGO_SECRET_KEY` | yes | `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `WORKER_CRON_SECRET` | yes | random 32+ chars; endpoint rejects the dev default |
| `CRON_SECRET` | yes | **same value** as `WORKER_CRON_SECRET`; Vercel automatically adds `Authorization: Bearer <CRON_SECRET>` to cron requests |
| `INTAKE_TOKEN` | recommended | secret for the simulated WhatsApp/Messenger webhooks |
| `DJANGO_ALLOWED_HOSTS` | optional | comma-separated custom domains, e.g. `crm.example.com` (`.vercel.app` is built in) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | optional | comma-separated origins for custom domains, e.g. `https://crm.example.com` |
| `EMAIL_HOST_USER` | optional | Gmail address for real campaign e-mail |
| `EMAIL_HOST_PASSWORD` | optional | 16-character Google App Password |
| `DEFAULT_FROM_EMAIL` | optional | `B2B Demo <you@gmail.com>` |

Copy-paste shape:

```bash
vercel env add DATABASE_URL production
vercel env add DJANGO_SETTINGS_MODULE production # config.settings_prod
vercel env add DJANGO_SECRET_KEY production
vercel env add WORKER_CRON_SECRET production
vercel env add CRON_SECRET production          # paste the same value
vercel env add INTAKE_TOKEN production
vercel env add DJANGO_ALLOWED_HOSTS production # optional; press Enter to skip
```

Generate the two secrets once:

```bash
python -c "import secrets; print('SECRET=' + secrets.token_urlsafe(50))"
python -c "import secrets; print('CRON='   + secrets.token_urlsafe(32))"
```

## 4. Deploy

```bash
vercel --prod
```

Expected output ends with a production URL such as
`https://b2b-crm-xxxx.vercel.app`. Open `/login/`, sign in as the manager, and
perform one write (create a stock item or post a ledger entry) to prove the
Neon connection.

If the build reports `ImproperlyConfigured` for `DATABASE_URL`,
`DJANGO_SECRET_KEY`, or `WORKER_CRON_SECRET`, the corresponding env var is
missing for the environment Vercel built.

## 5. Cron / worker queue

`vercel.json` schedules:

```json
{ "path": "/worker/run/", "schedule": "*/5 * * * *" }
```

Security: the endpoint is CSRF-exempt but **not** public. It returns `403`
unless the request carries `X-Cron-Secret: <WORKER_CRON_SECRET>` or Vercel's
`Authorization: Bearer <CRON_SECRET>`. It drains at most three
`NotificationJob` rows per call and returns JSON counts.

Vercel Cron sends `GET` (not `POST`); the endpoint accepts both. The documented
manual contract is:

```bash
curl -X POST "https://YOUR-APP.vercel.app/worker/run/" \
  -H "X-Cron-Secret: $WORKER_CRON_SECRET"
# {"ok": true, "drained": 0, "sent": 0, "failed": 0, "pending": 0, "jobs": []}
```

**Plan limitation:** Vercel Hobby projects may restrict cron frequency to once
per day. The free demo still works because the staff UI keeps the manual
**Run queue** button (and the local `runworker` command). If Vercel rejects the
5-minute schedule, change it to `0 6 * * *` for the deployed copy; the local
demo path does not depend on cron at all.

## 6. Demo fallback (recommended in class)

Venue Wi-Fi, Neon cold starts, or a Vercel quota failure must not sink the
presentation. The primary demo is **localhost + SQLite**:

```bash
source .venv/bin/activate
python manage.py migrate
python manage.py seed_demo --reset --scale demo   # or use the golden DB
bash scripts/run.sh                               # runserver + runworker
```

Open <http://127.0.0.1:8000/login/>. Campaign sends are drained by the local
`runworker`; the **Run queue** button remains the manual fallback. Take a
snapshot before the demo:

```bash
python manage.py backup_db --keep 14
```

Logins are listed in the README (all demo users use `Demo12345!`).

---

## What was verified locally (WP-5.1, no cloud credentials)

Verified with the production settings module and a disposable SQLite file:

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

Also verified: `backup_db` output opens and passes `PRAGMA integrity_check`;
`--keep` retains exactly N snapshots; the command no-ops with `DATABASE_URL`
set; `/worker/run/` returns 403 without the secret and drains with it;
`vercel --version` reports `66.5.0`.

**Pending user action (requires accounts):** creating the Neon project,
`vercel login`/`vercel link`, setting the production env vars, `vercel --prod`,
one production login + write, and observing a real cron invocation. No real
deploy was attempted here because no credentials are available.