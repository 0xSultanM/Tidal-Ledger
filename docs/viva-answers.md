# Viva answers

Fourteen questions an examiner is likely to ask, with the short answer first
and the evidence second. Numbers to memorise:

| Fact | Value |
|---|---|
| Use cases in the submitted diagram | 21, all mapped |
| Gated routes | 124, all mapped, 0 untested |
| Django tests | 789 in ~11 s (WP-5.5 run; 8.3 s baseline) |
| Playwright | 12 specs, 92 cases, desktop + mobile |
| Money trail | ৳1,500 in, ৳1,500 out, net ৳0, 3 ledger rows |
| Roles | 5: Manager, HR/Finance, Support, Marketing, Customer |
| Demo DB | 50 SKUs, 30 customers, 100 tickets, 12 campaigns |

---

## 1. Why a Django monolith instead of Django + FastAPI, or microservices?

Because the proposed split bought nothing and cost a lot. Two frameworks
sharing one SQLite file means two writers (`SQLITE_BUSY`), two auth systems
(session for Django, JWT for FastAPI), two deployments and two cold starts — to
serve aggregates Django can compute as one `GROUP BY`. The only "API" consumers
are our own templates on the same origin with the session cookie already
present, so the JSON endpoints are plain Django views returning `JsonResponse`;
DRF would add serializers, policies and idioms we do not need. One codebase,
one ORM, one auth system, one deployable function. Evidence: `config/settings.py`
middleware order, `dashboard/api.py`, `api/index.py`.

## 2. Why session auth instead of JWT?

JWT exists to authenticate *separate clients* (a native app, a cross-origin
SPA). Here the client is Django's own HTML; a signed session cookie is exactly
what `login_required`, `request.user`, CSRF and the template context are built
on. JWT would mean writing token refresh, deciding where to store it
(localStorage is XSS-exposed) and adding custom auth middleware — for a project
whose requirements never mention a native app. The customer portal uses the
same login flow with `role=CUSTOMER`. Passwords use Django's validators
(minimum 10, similarity/common/numeric), the session cookie is `HttpOnly` +
`SameSite=Lax`, and login is throttled after five failures.

## 3. How is role isolation enforced, and how do you know it works?

In **one** place: `core.middleware.RoleRouteMiddleware` runs after
authentication and looks up the resolved leaf URL name in
`core.gating.ROLE_ROUTES`. A role outside the allow-list gets an immediate
**403**; anonymous requests pass through so the view's normal redirect to
`/login/?next=…` wins. Templates also hide links (`core/context_processors.nav`)
but that is cosmetic — typing a forbidden URL still gets 403. Every app's
`tests/test_roles.py` calls `assert_route_matrix` for its routes, and
`core/tests/test_routes.py` proves the union equals the 124-name map and that
every project URL is present. The matrix is 124 routes, 124 mapped, 0
untested; the test fails if someone adds an unmapped URL.

## 4. Why polling instead of Django Channels/WebSockets?

Channels needs an always-on ASGI process plus a channel layer (Redis), and
Vercel recycles functions between requests — there is no persistent process to
hold a socket. The requirement is "dashboard updates within a few seconds", not
"push". The support inbox polls `/support/poll.json` every 5 s (counts + latest
ids, cached 3 s); staff badges use `/_poll/`; the supply monitor polls its own
fragment; job progress polls `/automation/jobs/<id>/?status=1`. That is one
small endpoint and a 15-line `setInterval` helper in `static/js/app.js`. The
tests assert shape, cache and a sub-100 ms response. The honest boundary is
"≤5 s", not "instant".

## 5. What exactly is simulated, and what is real?

- **Real:** e-mail sending. The worker renders the template and calls Django's
  `send_mail`; the default backend is console (offline demo), and setting
  `EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD` switches to SMTP/Gmail. The outbox,
  recipient logs, retries/failure text and job state machine are real.
- **Simulated transport, real contract:** WhatsApp and Messenger. The endpoint
  requires `X-Ingest-Token`, accepts a provider-shaped JSON body and creates a
  `Ticket(source=WHATSAPP|MESSENGER)`. The Support UI's "Simulate incoming
  message" form posts through the same service. No Meta API call.
- **Simulated:** SMS. The worker writes a `RecipientLog` with an explicit
  simulated marker; there is no gateway, cost or delivery receipt. SMS segment
  maths (160 chars) is real.
- **Recorded, not processed:** payments. `record_receipt()` records a receipt;
  no bKash/bank API is called.

We say "simulated" in the UI, the report and the viva because the integration
boundary is part of the engineering, not a secret.

## 6. Explain the accounting model — why both a purchase payment and a payable?

Two different business events, deliberately both visible:

- **Import receipt is cash-basis.** `receive_order()` posts exactly one
  `PURCHASE_PAYMENT` at the moment stock lands. That is the cash outflow the
  demo shows.
- **Supplier bills are accrual.** A `Payable` is money owed on a bill that is
  not the import receipt; `mark_paid()` posts its own `PURCHASE_PAYMENT` when
  it is settled. The two outflows are independent.
- **Customer invoices are accrual.** `issue_invoice()` creates exactly one
  `Receivable`; `record_receipt()` posts the matching `SALES_RECEIPT`.
- Ledger entries carry at most one of `payable`/`receivable`/`payroll_run`
  (`LedgerEntry.clean()`), so every cash row is traceable to a document.

`core/tests/test_money_trail.py` asserts ৳1,500 out (৳1,000 import + ৳500
bill), ৳1,500 in (invoice receipt), net ৳0, and exact row counts.

## 7. Why SQLite in development and Neon Postgres in production? Why not SQLite on Vercel?

SQLite is the course requirement and is perfect for one developer/demo: zero
setup, WAL gives many readers + one writer, and the in-memory test database is
fast. But Vercel's serverless filesystem is **ephemeral** — every deploy or idle
reclaim wipes `db.sqlite3`, and multiple function instances cannot share a file.
Neon gives real concurrency, a pooled connection string for serverless, and
restore points. The schema stays portable: no raw SQL, `DecimalField` for money,
Django's `JSONField`, migrations run on both. `config.settings_prod` selects
Postgres from `DATABASE_URL`; local `config.settings` always uses SQLite.

## 8. What is the intake idempotency limitation?

WhatsApp/Messenger dedupe is keyed on the optional `external_id` and stored in
Django's **cache for 24 hours** (`support/services_intake.py`). It is not
durable: a cache flush, a process restart in a multi-process deployment, or
expiry after 24 h can create a duplicate ticket for the same provider message.
A durable fix is an indexed `Ticket.external_id` (unique per source) or a
`ProviderMessage` table with a unique constraint. The schema was frozen for the
assignment, so the limitation is documented in the report and code rather than
papered over. Tests cover the cache hit and the "no external_id creates a
ticket each time" behaviour.

## 9. Why is stock value an approximation?

`StockItem` has no unit-cost column. `dashboard/services.py` values stock as
`quantity × unit_price of the newest SupplyOrderItem` for that item, or zero
when there is no purchase history. That is neither FIFO, LIFO nor weighted
average, and it ignores freight, customs duty and write-offs. It is good enough
for a demo KPI and is labelled an approximation in the report/code; a real
system needs a `StockLot` table (quantity, unit cost, received date) or a
moving-average field, backfilled from existing purchase lines.

## 10. Vercel cold starts vs the 2-second NFR — do you actually meet it?

On the demo path, yes: the suite measures real calls with
`time.perf_counter()` and asserts `<2.0` for analytics, invoice print, reports,
payroll bulk run, CSV import and campaign queueing. On Vercel, a **cold start**
can add hundreds of milliseconds to the first request, and we do not claim
otherwise. The NFR is defended by warm function instances, 1–2-query payloads,
`select_related`, a 3 s server cache and bounded request work (the campaign
request only enqueues). The classroom demo runs locally, where the measurement
is honest and repeatable. If a cloud SLA were required, we would add a warm-up
ping and measure p95 in production rather than quoting a laptop number.

## 11. Why an outbox table instead of Celery?

Celery needs a broker (Redis/RabbitMQ) and a worker service — two more things
for four students to operate, and impossible on some free hosts. The outbox is a
`NotificationJob` table: the request resolves the segment, snapshots it and
inserts one `PENDING` row; `drain_once()` claims it, sends, writes
`RecipientLog` rows and marks `DONE`/`FAILED`. The same function is called by
`manage.py runworker` and by Vercel Cron (`/worker/run/`), so there is one code
path and two triggers. The table *is* the audit trail the report needs. Rejected
alternatives: raw `threading` (dies on reload, no retry/audit) and synchronous
sends (breaks the 2 s NFR).

## 12. How do you prevent double-receiving, double-paying or double-sending?

Three layers:

1. **Database/service guards.** `receive_order()` runs in a transaction with
   `select_for_update()` on the order, checks the status, and raises before any
   stock/ledger write on a second call. `mark_paid()` is idempotent and returns
   the existing entry; `issue_invoice()` reuses the same receivable;
   `record_receipt()` rejects overpayment and a second full receipt.
2. **State machines.** A job is claimed `PENDING → RUNNING` with a guarded
   update; a second claim returns `None`. Campaign queueing rejects an already
   queued/sent campaign.
3. **Tests.** The money-trail test explicitly calls each service twice and
   asserts the row counts do not change; worker tests assert a second claim is
   `None`.

## 13. How do you test 124 routes without writing 124 tests by hand?

Each app declares its routes once in `core/tests/route_matrix.py`; its
`tests/test_roles.py` loops over them and calls `assert_route_matrix`, which
checks allowed (200/302), forbidden (403) and anonymous (redirect). Then
`core/tests/test_routes.py` proves the union of the per-app lists equals
`ROLE_ROUTES`, and that every leaf URL name in the project appears in the map.
So the expensive part (the matrix) is data, and the contract is an assertion:
add a route without a gate and the suite fails. `test_no_allowed_role_gets_a_500`
walks the whole map as a manager to catch crashes.

## 14. What happens if two users act at once on SQLite?

SQLite in WAL mode allows many concurrent readers and **one writer**. Writes
are short (a stock update, a ledger insert, a ticket create), the connection has
`timeout=20`, and the worker is a second process that also writes — so in
principle a long write can make another writer wait, and a pathological case
returns `database is locked`. That is acceptable for a single-company demo and
is exactly why production uses Neon Postgres. The services that must not
interleave use `transaction.atomic()` + `select_for_update()` (receive, claim a
job), and the test suite runs on an in-memory database where this is not a
factor. We do not hide the trade-off: SQLite is a dev/demo engine, Postgres is
the production engine.

## 15. If you had two more weeks, what would you change first?

1. **Durable intake idempotency** — `Ticket.external_id` unique per source, with
   the cache kept as a fast path. Smallest change, largest correctness gain.
2. **Cost lots / moving average** — replace the newest-price approximation with
   real stock valuation.
3. **Real provider adapters** — Meta WhatsApp signature verification and a BD
   SMS gateway behind the existing contracts; keep the simulator for dev.
4. **Multi-tenant scoping** — only if the product is sold to more than one
   company.
5. **Push updates and generated PDFs** — SSE/Channels once there is an
   always-on process; ReportLab for invoice/payslip files.

Notice that these are improvements to boundaries the report already names, not
rewrites of the architecture.

---

## One-sentence answers if the examiner is in a hurry

- **Why Django?** One ORM/auth/deploy for a same-origin server-rendered app.
- **Why sessions?** The client is our own HTML; JWT solves a problem we do not
  have.
- **Role isolation?** One middleware + a 124-name allow-list + a route matrix
  test, with 403 on direct URLs.
- **Real-time?** 5 s polling of cheap indexed/cached endpoints; no persistent
  process needed.
- **Integrations?** E-mail live (console/SMTP); WhatsApp/Messenger contract real
  but transport simulated; SMS simulated.
- **Money?** Cash-basis import receipts, accrual payables/invoices, one ledger
  row per settlement, all Decimal.
- **Weakness?** Cache-based intake dedupe, no unit-cost layer, single-tenant,
  SMS simulated, cloud cold starts.