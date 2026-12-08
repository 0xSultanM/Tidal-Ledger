# 3. Architecture

## 3.1 Stack decisions

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.13 | Matches Django 5.2 LTS; the system Python 3.14 is deliberately not used |
| Web framework | **Django 5.2 LTS monolith** | One ORM, one auth system, one deployment; templates are the client |
| Client | Server-rendered Django templates + hand-written CSS + vanilla JS | No Node build step, no CDN; classroom Wi-Fi cannot break the demo |
| Charts | Vendored Chart.js | Offline-safe; progressive fallback data table |
| Auth | Django session cookie + `RoleRouteMiddleware` | Same-origin pages; no separate API client to authenticate |
| JSON | Plain Django views + `JsonResponse` | The only consumers are our own pages; DRF would add idioms without users |
| Dev database | SQLite (WAL, `timeout=20`) | Course requirement; zero setup; fast in-memory test suite |
| Production database | **Neon serverless Postgres** via `DATABASE_URL` | Vercel's filesystem is ephemeral; Postgres gives concurrency and restore points |
| Hosting | Vercel Python function (`a2wsgi` WSGI→ASGI bridge) + WhiteNoise | Free tier, one function, static from the same bundle |
| Background work | `NotificationJob` outbox table + `manage.py runworker` / Vercel Cron | No broker to operate; the table is the audit trail |
| Live updates | Polling (`setInterval` + `fetch`) | No persistent process on serverless; the requirement is a ≤5 s refresh, not push |

The proposal's "Django + FastAPI + SQLite" split was rejected. Two frameworks
sharing one SQLite file means two writers, two auth systems, two deployments
and `SQLITE_BUSY` risk for an analytics query Django can run as one
`GROUP BY`. The report keeps that decision visible because it is an
architectural choice, not an omission.

## 3.2 Final topology

This mirrors `planning/01-architecture.md` §2.12 and matches the deployed kit
(`api/index.py`, `vercel.json`, `config/settings_prod.py`).

```
Browser (desktop / tablet / phone)
   │  HTTPS, session cookie + CSRF token
   ▼
Vercel edge  ── rewrites everything (including /static/*) ──►  api/index.py
                                                               │ a2wsgi WSGIMiddleware
                                                               ▼
                                                    ┌──────────────────────────┐
                                                    │ Django 5.2 monolith      │
                                                    │  SecurityMiddleware      │
                                                    │  Session / CSRF / Auth   │
                                                    │  RoleRouteMiddleware ────┼── 403 for wrong role
                                                    │  views_*.py              │
                                                    │  services*.py ───────────┼── business rules, atomic
                                                    │  ORM / templates         │
                                                    └───────┬──────────┬───────┘
                                                            │          │
                       ┌────────────────────────────────────┘          └────────────────────┐
                       ▼                                                               ▼
        Neon serverless Postgres (prod)                              SMTP (Gmail app password)
        SQLite + WAL (local demo)                                    or console e-mail backend
        restore points + weekly dumpdata                             SMS: simulated (no gateway)
                                                            │
   Vercel Cron  */5 * * * *  ── GET /worker/run/ ── X-Cron-Secret ──► drain_once()
   local second terminal    ── manage.py runworker --loop ─────────► same drain_once()

Local dev/demo path:
   runserver 127.0.0.1:8000 + runworker --loop  ──►  db.sqlite3 (WAL) / data/demo/db.sqlite3
```

Two details examiners usually probe:

1. **The cron endpoint is not a second implementation.** Vercel Cron calls
   `POST/GET /worker/run/`, which verifies `X-Cron-Secret` (or Vercel's
   `Authorization: Bearer <CRON_SECRET>`) and calls the same
   `automation.services_send.drain_once()` used by `manage.py runworker`.
2. **The demo path does not depend on Vercel.** Every screenshot and the demo
   script run on localhost with SQLite; the cloud kit is a deploy option, not a
   runtime requirement.

## 3.3 Request lifecycle and middleware gating

`config/settings.py` registers middleware in this order:

```
SecurityMiddleware → SessionMiddleware → CommonMiddleware → CsrfViewMiddleware
→ AuthenticationMiddleware → core.middleware.RoleRouteMiddleware
→ MessageMiddleware → XFrameOptionsMiddleware
```

`RoleRouteMiddleware` runs after authentication and before the view. For a
signed-in, non-superuser request it resolves `request.path_info` and looks up
the **leaf URL name** in `core.gating.ROLE_ROUTES`:

- mapped name + role in the allow-list → continue to the view;
- mapped name + role outside the allow-list → `PermissionDenied` (HTTP 403);
- unmapped name → pass through (admin's many URLs are handled by the
  `admin:` prefix rule, manager-only);
- anonymous request → pass through, so the view's normal
  `login_required` / `RoleRequiredMixin` redirect to `/login/?next=…` wins.

This is **one enforcement point for page-level isolation**. Templates also hide
links by role (`core/context_processors.nav`), but hiding is cosmetic; a typed
URL still gets a 403. The map currently has **124 route names, all 124 covered
by a role test**, and `core/tests/test_routes.py` fails if a new leaf URL is not
mapped. `RoleRequiredMixin` / `@role_required` remain for views that need
defence in depth; `is_superuser` bypasses both, which is the documented
break-glass path.

## 3.4 Services layer

Views are deliberately thin. Multi-row writes, money arithmetic and
idempotency live in service functions so that the browser, a management
command and a test all execute the same code.

| Module | Representative functions | Invariant enforced |
|---|---|---|
| `inventory/services.py` | `update_stock`, `check_availability`, `reorder_candidates`, `apply_import_receipt` | Negative stock rejected before writing; every change logs a `StockMovement`; status recomputed |
| `supplychain/services.py` | `create_order`, `receive_order`, `track_incoming`, `track_pending`, `track_area_order`, `monitor_stock` | Receiving locks the order, applies stock once, posts exactly one `PURCHASE_PAYMENT`, rejects a second receive |
| `finance/services.py` | `post_ledger`, `mark_paid`, `record_receipt`, `create_invoice`, `issue_invoice`, `process_payroll_run`, `mark_payroll_paid`, `budget_spent`, `cashflow_series` | Decimal-only money; one-of `payable`/`receivable`/`payroll_run` link; overpayment and double-posting rejected; one receivable per invoice |
| `support/services_intake.py` | `create_external_ticket`, `normalize_phone` | Provider-shaped body → `Ticket(source, created_by=None)`; optional `external_id` dedupe |
| `support/services_loyalty.py` | loyalty annotation helpers | One loyalty rule shared by list, export and campaign segment |
| `sales/services.py` | `update_stage`, `follow_up`, `create_draft_invoice_from_won` | Stage change writes a `StageEvent`; WON stamps `closed_at`; invoice creation is idempotent |
| `automation/services_campaigns.py` | `resolve_recipients`, `queue_campaign`, `clean_segment` | Preview and queue use the same resolver, so the count cannot disagree |
| `automation/services_send.py` | `render_template`, `process_job`, `drain_once`, `job_counts` | Claim-then-run state machine; per-recipient `RecipientLog`; no double claim |
| `dashboard/services.py` | `summary`, `cached_*`, `poll_counts` | 1–2 queries per card, 3 s cache, role-aware payloads |

## 3.5 Outbox and worker

Bulk send must acknowledge in under two seconds; it does not have to deliver in
under two seconds. The flow is:

```
POST /automation/campaigns/<id>/queue/
  → queue_campaign()  [transaction]
      resolve_recipients(segment)         one query
      build_job_payload(recipients)       bounded snapshot
      NotificationJob(status=PENDING)     one row
      Campaign.status = QUEUED
  → redirect to job detail               request returns in ~50 ms

runworker --loop  (or Vercel Cron → /worker/run/)
  → drain_once()
      claim next PENDING → RUNNING        (guarded update)
      render {name}/{company} per recipient
      e-mail: Django send_mail (console or SMTP)
      SMS: simulated marker, no network call
      write RecipientLog(ok/error) per recipient
      job DONE (or FAILED), campaign sent_count/failed_count, status SENT
```

`NotificationJob` statuses are `PENDING → RUNNING → DONE|FAILED`. Vercel Cron
drains at most three jobs per call and returns JSON counts; the staff UI's
**Run queue** button is the manual fallback, and `runworker --loop` is the local
demo mode. A single job's per-recipient rows are the evidence trail the send log
renders.

## 3.6 Polling instead of Channels

Django Channels needs an always-on ASGI process and a channel layer. Vercel
functions are recycled between requests, so there is no process to hold a
socket. The requirement ("dashboard update within a few seconds") is met with
small, indexed endpoints:

| Poll | Interval | Payload |
|---|---|---|
| `/support/poll.json` | 5 s while the inbox is open | counts by status + latest ticket ids, cached 3 s |
| `/_poll/` and `/_poll/badges.json` | 5 s on staff pages | unread tickets + low-stock badge counts |
| `/supply/monitor/?fragment=1&sync=1` | 5 s | plain-text live shipment counts for the monitor |
| `/automation/jobs/<id>/?status=1` | 5 s | job progress (sent/failed/pending) |

`static/js/app.js` provides the shared `data-poll` helper: `setInterval` plus
`fetch`, pause while the tab is hidden, no framework. The tests assert the
payload shape, the 3 s cache, and a sub-100 ms response on demo-scale data.

## 3.7 Security posture

- Session cookie: `HttpOnly`, `SameSite=Lax`; CSRF cookie readable by
  same-origin JS so `fetch` can send `X-CSRFToken`.
- Passwords: Django's validators, minimum length 10, similarity/common/numeric
  checks; login throttled after five failures per e-mail + IP in a 300 s window.
- Production: `SECURE_SSL_REDIRECT`, HSTS (1 year, subdomains, preload),
  `X_FRAME_OPTIONS=DENY`, `nosniff`, `Referrer-Policy: same-origin`, secure
  cookies; `config.settings_prod` refuses to boot with the dev secret, a short
  secret, or a missing cron secret.
- Webhooks: token-gated (`X-Ingest-Token`) and CSRF-exempt; the worker endpoint
  is token-gated and returns 403 without the secret.
- Object-level access: customer portal querysets filter by
  `request.user.customer`, never by a URL id alone; opening another customer's
  ticket returns a friendly block.

## 3.8 Project layout

```
config/        settings.py, settings_prod.py, settings_test.py, urls.py, wsgi/asgi
api/           Vercel Python entrypoint (WSGI → ASGI bridge)
core/          gating, middleware, mixins, nav, csvio, backup_db, runworker, seed_demo
accounts/      custom User (email login) + Role + auth views
inventory/     StockItem, StockMovement, stock/needs-import/report screens
supplychain/   Supplier, SupplyOrder(+Item), order list/detail/monitor
finance/       Ledger, Payable/Receivable, Invoice, Payroll, Budget, reports
support/       Customer, Ticket(+Message), inbox, portal, intake webhooks
sales/         SalesOpportunity, StageEvent, pipeline, loyalty, sales reports
automation/    Festival, Campaign, AutomationRule, NotificationJob, RecipientLog
dashboard/     role home, analytics, JSON endpoints, cached aggregates
templates/     base shell, partials, per-app templates
static/        hand-written CSS (tokens/components/apps), vendored Chart.js
```

URL convention: each app's `urls.py` only `include()`s its `urls_<feature>.py`
modules; views live in `views_<feature>.py`; names follow
`<app>:<noun>_<verb>`.