# Tidal Ledger — B2B Business Manager (CRM + ERP)

<p align="center">
  <img src="docs/design/tidal-ledger-cover.png"
       alt="Tidal Ledger — an abstract plate of ledger strata, a customs seal and shipping lanes"
       width="100%">
</p>

**Tidal Ledger** is the project name; **B2B Manager** is the product interface.
A CSE-347 semester project: a single **Django 5.2 LTS** monolith for a
Bangladeshi B2B importer/distributor. Inventory, supply chain, finance,
payroll, support tickets, sales pipeline, festival marketing and a customer
portal share one schema, five roles and one deployment.

- **Local demo:** SQLite + `runserver` + `runworker`, fully offline.
- **Production kit:** Vercel Python function + Neon Postgres + a 5-minute cron
  worker. See [`docs/deploy.md`](docs/deploy.md).
- **Current state:** all features through M4/M5; **815 Django tests** green,
  **98 Playwright cases** (94 pass, 4 intentional skips), golden database
  committed, deploy kit smoke-tested.

## Clean-machine setup (5 commands)

Requires **Python 3.13** (do not use the system 3.14) and a shell.

```bash
python3.13 -m venv .venv
source .venv/bin/activate && pip install -r requirements.txt
python manage.py migrate
cp data/demo/db.sqlite3 db.sqlite3
python manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/> — anonymous visitors are redirected to `/login/`.
The fourth command loads the committed golden database; if you prefer a fresh
deterministic seed instead, run `python manage.py seed_demo --reset --scale demo`.

> The project does **not** load `.env` automatically (no `python-dotenv`
> dependency). Development defaults work as-is; export variables in your shell
> only when you want to override them.

## Demo credentials

All demo users use password **`Demo12345!`**.

| Role | Email | What they see |
|---|---|---|
| MANAGER | `manager@b2bdemo.com` | everything; `/admin` (staff) |
| HR_FINANCE | `hr@b2bdemo.com` | payroll, ledger, invoices, supply |
| SUPPORT | `support@b2bdemo.com` | ticket inbox, simulate intake, customer 360 |
| MARKETING | `marketing@b2bdemo.com` | campaigns, festivals, pipeline, analytics |
| CUSTOMER | `rafiq@rahmantraders.com.bd` | Rahman Traders portal only |

The customer login is linked to **Rahman Traders**, the first customer record.

## Run

```bash
source .venv/bin/activate
python manage.py runserver 127.0.0.1:8000   # terminal 1
python manage.py runworker --loop           # terminal 2 (campaign sends)
```

`runworker` drains `NotificationJob` rows; without `--loop` it makes one pass
and exits. The staff UI's **Run queue** button is the manual fallback. In
production the same `drain_once()` is triggered by Vercel Cron at
`GET/POST /worker/run/` (guarded by `X-Cron-Secret`).

### Scripts

| Command | Purpose |
|---|---|
| `bash scripts/run.sh` | start `runserver` + a **single-pass** `runworker` (Playwright/one-shot demo) |
| `bash scripts/test.sh` | run the Django suite with `config.settings_test`; forwards app labels |
| `bash scripts/verify.sh` | full gate: check → migrate → seed minimal → migration drift → 815 tests → CSS/JS guard |
| `python manage.py backup_db --keep 14` | WAL-safe SQLite snapshot into `backups/` |
| `python manage.py seed_demo --reset --scale demo` | rebuild the deterministic demo data |

### Tests

```bash
# canonical, fast (in-memory DB, MD5 test hasher, locmem e-mail)
.venv/bin/python manage.py test --settings=config.settings_test

# one app
.venv/bin/python manage.py test finance --settings=config.settings_test

# browser suite (desktop + mobile, one worker, starts its own server)
cd e2e && npx playwright test
```

The Django suite is the submission gate; Playwright is the browser evidence. Do
not add `@skip`/`expectedFailure` to make a wave pass. Query budgets, role
matrices and the 2-second assertions are documented in
[`docs/testing.md`](docs/testing.md) and
[`docs/report/06-testing-evidence.md`](docs/report/06-testing-evidence.md).

## Demo data on Vercel

The production build seeds the demo only when `DEMO_SEED=1` is set in the
Vercel Production environment. The guard runs after `migrate` and
`collectstatic`:

```bash
DEMO_SEED=1 python manage.py ensure_demo_data --refresh-stale
```

An empty database receives the full `--scale demo` dataset. A partial database,
or one whose CRM dates are still anchored in the future, is rebuilt with
presentation dates so the funds overview and analytics screens show the story.
A current dataset is left unchanged, so later deploys do not duplicate rows.
Remove `DEMO_SEED` to disable the build-time seed.

## Golden database

`data/demo/db.sqlite3` is the committed offline fallback, built with
`seed_demo --reset --scale demo` (seed `20260347`, anchor `2027-02-17`) and
checked with `PRAGMA integrity_check`.

```bash
cp data/demo/db.sqlite3 db.sqlite3
python manage.py runserver 127.0.0.1:8000
```

It contains 50 SKUs (12 low, 5 out of stock), 10 suppliers, 30 customers, 40
supply orders (3 at customs), 60 invoices, 220 ledger entries over 12 months,
48 payroll runs, 100 tickets with threads, 55 opportunities across seven
stages, 12 campaigns and 14 festival events. Re-running the seed produces
identical counts and KPI values; `--dry-run` prints the plan without writing.

> The seed anchor is a **data** date, not a frozen clock. Festival countdowns
> and "this month" analytics use the machine's date, so use the Festival
> calendar to pick Eid explicitly and click **All time** on analytics if the
> current month looks empty.

## Deploy (Vercel + Neon)

Production swaps SQLite for Neon Postgres and serves Django through
`api/index.py` (a2wsgi) on Vercel; static files come from WhiteNoise in the same
function. `vercel.json` runs migrations + `collectstatic` in the build and
schedules `GET /worker/run/` every 5 minutes.

```bash
vercel login
vercel link
vercel env add DATABASE_URL production            # Neon pooled URL, ?sslmode=require
vercel env add DJANGO_SETTINGS_MODULE production  # config.settings_prod
vercel env add DJANGO_SECRET_KEY production
vercel env add WORKER_CRON_SECRET production
vercel env add CRON_SECRET production             # same value
vercel --prod
```

Full env-var table, Neon project steps, cron contract and the Hobby-plan cron
caveat: [`docs/deploy.md`](docs/deploy.md). Backups and restore:
[`docs/restore-runbook.md`](docs/restore-runbook.md). **The classroom demo
still runs locally** — the cloud kit is optional, not a runtime dependency.

### Integration boundary

- **E-mail is live:** the worker calls Django's mail backend; default is
  **console** (offline demo), SMTP/Gmail when `EMAIL_HOST_USER` and
  `EMAIL_HOST_PASSWORD` are set.
- **WhatsApp/Messenger transport is simulated:** the token-gated webhook
  contract, JSON shape and `TicketSource` enum are real; no Meta API call. The
  Support UI's **Simulate incoming message** form uses the same service.
- **SMS is simulated:** a per-recipient `RecipientLog` with an explicit marker;
  no gateway, cost or delivery receipt.

## Project map

```
config/        settings (+ settings_prod, settings_test), root URLconf, WSGI/ASGI
api/           Vercel Python entrypoint (WSGI → ASGI bridge)
core/          gating, middleware, mixins, nav, csvio, backup_db, runworker, seed_demo
accounts/      custom User (email login) + Role + auth/profile views
inventory/     StockItem, StockMovement, stock list/detail/needs-import/report
supplychain/   Supplier, SupplyOrder(+Item), order list/detail/monitor
finance/       Ledger, Payable/Receivable, Invoice, Payroll, Budget, reports
support/       Customer, Ticket(+Message), inbox, portal, intake webhooks
sales/         SalesOpportunity, StageEvent, pipeline, loyalty, sales reports
automation/    FestivalEvent, Campaign, AutomationRule, NotificationJob, RecipientLog
dashboard/     role home, marketing analytics, JSON endpoints, cached aggregates
templates/     base shell, partials, per-app templates
static/        hand-written CSS (tokens/components/apps), vendored Chart.js
data/demo/     golden SQLite database
docs/          report, user manual, demo script, viva answers, testing, deploy
e2e/           Playwright specs (desktop + mobile)
scripts/       run.sh, test.sh, verify.sh, css-check.sh
```

URL convention: each app's `urls.py` only `include()`s its `urls_<feature>.py`
modules; views live in `views_<feature>.py`; names follow
`<app>:<noun>_<verb>`. Page access is enforced centrally by
`core.middleware.RoleRouteMiddleware` against `core.gating.ROLE_ROUTES`
(124 routes, all tested).

## Documentation

| Document | Contents |
|---|---|
| [`docs/report/01-introduction.md`](docs/report/01-introduction.md) | problem, context, goals, scope |
| [`docs/report/02-requirements-traceability.md`](docs/report/02-requirements-traceability.md) | 21 use cases → route → real test |
| [`docs/report/03-architecture.md`](docs/report/03-architecture.md) | monolith, middleware, services, outbox, polling, topology |
| [`docs/report/04-data-model.md`](docs/report/04-data-model.md) | 24 models with ✅ markers, enums, ER sketch |
| [`docs/report/05-nfrs.md`](docs/report/05-nfrs.md) | every NFR → mechanism → test |
| [`docs/report/06-testing-evidence.md`](docs/report/06-testing-evidence.md) | counts, role matrix, money trail, query budgets |
| [`docs/report/07-deployment.md`](docs/report/07-deployment.md) | Vercel + Neon, cron, backups, integration boundary |
| [`docs/report/08-conclusion-future-work.md`](docs/report/08-conclusion-future-work.md) | limitations and next steps |
| [`docs/user-manual.md`](docs/user-manual.md) | per-role walkthrough + 8 screenshots |
| [`docs/demo-script.md`](docs/demo-script.md) | timed 10-minute demo + fallbacks |
| [`docs/viva-answers.md`](docs/viva-answers.md) | 15 likely questions with evidence |
| [`docs/testing.md`](docs/testing.md) | suite settings, route matrix, query budgets |
| [`docs/deploy.md`](docs/deploy.md) | step-by-step Vercel + Neon |
| [`docs/restore-runbook.md`](docs/restore-runbook.md) | local and Neon restore |

## Notes

- `db.sqlite3` is disposable and gitignored; rebuild it from the golden file or
  `seed_demo`. `data/demo/db.sqlite3` is the committed artifact.
- No frontend build step, no CDN assets, no JS framework. Production-only Python
  deps are `dj-database-url`, `whitenoise`, `a2wsgi` and `psycopg[binary]`; the
  local SQLite demo never needs Postgres.
- `accounts.User.customer` links a CUSTOMER login to its `support.Customer`
  record; the seed links the demo customer login to Rahman Traders.
- `/worker/run/` is secret-authenticated (`X-Cron-Secret`), not role-gated; do
  not expose it without setting `WORKER_CRON_SECRET` in production.
- `/admin/` is manager-only through the role map; the admin app still requires
  `is_staff`. The demo manager is staff but not a superuser.