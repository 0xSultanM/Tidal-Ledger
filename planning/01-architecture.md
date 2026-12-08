# 01 — Software Architecture
**Project:** B2B Business Management System (CRM + ERP) · CSE-347 Semester Project
**Team:** 4 students · ~9 weeks · Target deploy: **Vercel + free Neon Postgres** (primary demo path: localhost) — DECIDED 2026-12-08, supersedes the earlier PythonAnywhere assumption
**Status:** DECISIONS ARE FINAL unless the team raises a hard conflict. This document is the single source of truth for stack, models, routes, and roles. It maps 1:1 to the ISAD class diagrams (`docs/use-case and class diagram.pdf`).

---

## 1. Executive decision summary

| # | Question | Decision |
|---|----------|----------|
| 1 | Django **and** FastAPI? | **No. Single Django monolith.** FastAPI is dropped entirely (§2.1) |
| 2 | API layer | Plain Django views returning `JsonResponse` for dashboard charts & ticket polling. **No DRF** (§2.2) |
| 3 | Database | SQLite in **WAL mode**, single process, `timeout` raised (§2.3) |
| 4 | Auth | **Django session auth** (server-rendered templates + same-origin JSON). No JWT (§2.4) |
| 5 | Roles | One `role` CharField on a custom User model + a `RoleRequiredMixin`. No Django Groups as the enforcement mechanism (§5) |
| 6 | Bulk email/SMS jobs | **DB-backed job table + `runworker` command** (dev) + **Vercel Cron → `POST /worker/run/`** w/ `X-Cron-Secret` (prod), one shared `drain_once()`. No Celery, no raw threads (§2.5) |
| 7 | "Real-time" tickets | **Short polling every 5s** against one tiny JSON endpoint. No Django Channels (§2.6) |
| 8 | WhatsApp/social intake | **Simulated webhook** (`POST /support/webhook/whatsapp/` + secret token) + "simulate incoming" button. Real Meta API is out of scope (§2.7) |
| 9 | Backups | Dev: `backup_db` via SQLite online-backup API → `backups/`. Prod: Neon restore points + weekly `dumpdata` export cron (§2.8) |
| 10 | CSV import/export | Stdlib `csv` module, per-module import/export views, dry-run validation on import (§2.9) |
| 11 | Invoices/reports | Server-rendered **print-ready HTML** (`window.print()` → PDF). No PDF library (§2.10) |
| 12 | Frontend CSS/JS | **Hand-written CSS from the 02 design tokens — no Tailwind, no build step** (`app.css` + `components.css` + per-app files, split for parallel-agent safety); Chart.js vendored into `/static`. No CDN dependency at demo time (§2.11) |

---

## 2. Stack critique & resolved architecture

### 2.1 Kill the FastAPI half of the plan
The proposal ("Django + FastAPI + SQLite") contains a contradiction: **two frameworks sharing one SQLite database means two writers, two auth systems, and two deployments for zero benefit.**

- **Vercel runs each Python app as its own serverless bundle.** Vercel *can* host FastAPI (ASGI) — but that means a second function group, a second cold start, a second set of env vars, and duplicated auth wiring, all to serve aggregates Django already computes. The two-service design buys nothing at deployment and doubles it.
- **SQLite multi-process write risk:** WAL mode gives *many readers + one writer*. Django + a separate FastAPI writer process = `SQLITE_BUSY` lock errors under concurrent requests (bulk payroll runs, stock updates, ticket creation) unless every writer except one is read-only. Making FastAPI "thin, read-only analytics" technically works — but then it duplicates Django's auth session validation (JWT or cookie-parsing), shares schema via copied models, and doubles migrations/deployment for an aggregate query that is a `SELECT … GROUP BY` Django can do natively.
- **Team size math:** 4 students, 9 weeks, an ERP+CRM scope. The most expensive resource is context-switching between frameworks. One codebase, one ORM, one auth system, one server.

**Decision:** Django 5.x monolith. The "API" requirement in the stack table is satisfied by JSON endpoints *inside* Django (§2.2) — this also maps directly to the diagram's `getDashboard` operation.

### 2.2 JSON endpoints: plain Django views, not DRF
Every JSON consumer is **our own templates**, same origin, session cookie already present. DRF buys serializers/browsable API/auth policies we don't need, at the cost of one more framework's idioms to learn. Decision: regular views using `JsonResponse` + small `def serialize_x(obj) -> dict` helpers per app (a plain-Python version of a serializer, ~10 lines each). This is honest "API" work for the report: REST-ish endpoints, status codes, POST CSRF handling.

### 2.3 Databases: SQLite for dev, Neon Postgres for production (Vercel)
**Vercel's serverless filesystem is ephemeral — SQLite cannot persist there** (every deploy or idle reclaim wipes `db.sqlite3`). Decision (2026-12-08): deploy on **Vercel + free Neon serverless Postgres**; local development keeps SQLite exactly as the course docs specify.

```python
# settings.py — one switch, no branches elsewhere in the codebase
import dj_database_url
if db_url := os.environ.get("DATABASE_URL"):        # production (Neon)
    DATABASES = {"default": dj_database_url.parse(db_url, conn_max_age=600)}
else:                                               # local dev (SQLite, per course docs)
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {"timeout": 20}}}
        # + connection_created signal: PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
```
- SQLite keeps WAL + `timeout=20` locally: the polling endpoint and the worker read *while* web requests write.
- Neon gives production real concurrency (the `SQLITE_BUSY` class of risk disappears) and its own restore points — §2.8.
- **Migrations must stay portable across both engines**: no raw SQL, `DecimalField` for money, Django's own `JSONField` only. Test suite runs on SQLite; one production-settings smoke run against Neon before each deploy.
- Keep `db.sqlite3` on **local disk only** — never on a network volume with WAL (locking breaks).

### 2.4 Auth: session, not JWT
JWT exists to authenticate *separate clients* (mobile app, cross-origin SPA) to an API. Here the client is Django's own pages; a signed session cookie is what `LoginRequiredMixin`, `request.user`, and CSRF protection are built on. Choosing JWT would mean writing token refresh, storage (localStorage = XSS), and a custom auth middleware **for a project whose NFRs never ask for a native app.** Customer portal uses the same login flow with `role=CUSTOMER`. Keep Django's `PasswordValidation` (B2B financial data ⇒ enforce `UserAttributeSimilarityValidator` + min length 10).

### 2.5 Background jobs (bulk email/SMS under the <2s NFR)
The NFR is satisfiable by *acknowledging in <2s*, not delivering in <2s. Decision: **an outbox/job table**.

1. User clicks "Send campaign" → view resolves recipients, creates `NotificationJob(status=PENDING)` + recipient snapshot rows (bounded work, ~1000 inserts is single-digit-ms in one transaction → comfortably <2s), returns success.
2. `python manage.py runworker` (management command, ~60 lines: claim next PENDING job → set RUNNING → send in batches → mark DONE/FAILED with error text) runs in a **second terminal** locally. On Vercel: **Vercel Cron** (`vercel.json`, every 5 min) hits `POST /worker/run/` guarded by an `X-Cron-Secret` header, which calls the same `drain_once()` service function the command uses — one code path, two triggers. The manual "Run queue" button remains as fallback *and* is the demo moment.
3. SMTP via Gmail app-password for demo; **SMS is simulated** (see §8 risks — real BD gateways need paid merchant accounts); the console/email log shows what "would" be sent.

Rejected: **Celery** (needs a broker — Redis/RabbitMQ — impossible on PythonAnywhere free; two more services for 4 students to operate). Rejected: **raw `threading`** (fire-and-forget threads die on `runserver` reload/process recycle, no retry, no audit trail; the table *is* the audit trail the report needs anyway).

### 2.6 Real-time-ish tickets: polling, not Channels
Django Channels requires an always-on ASGI process plus a channel layer; **serverless platforms recycle functions between requests, so there is no persistent process to hold one.** Meanwhile the actual requirement ("dashboard update, <2s") is fully met by **one endpoint, `GET /support/poll.json`, polled every 5 s** while a support page is open: it returns ticket counts by status + latest ticket ids (indexed `created_at`, sub-50ms query on demo-scale data; cache 3 s server-side). Implement with a 15-line `setInterval` + `fetch()`. Channels is a poster feature, not a grade feature.

### 2.7 WhatsApp / social intake: simulate honestly
Meta's WhatsApp Cloud API needs a Meta Business account, app review, a verified number, and a public HTTPS webhook with signature checks — weeks of admin for students, and it cannot be demoed from a classroom without Meta's servers cooperating. Decision: build the **contract** for the real thing but fake the transport:
- `POST /support/webhook/whatsapp/` — requires header `X-Ingest-Token: <secret>`; body `{customer_phone, customer_name, message}` → creates `Ticket(source=WHATSAPP)`. Idempotent by an optional `external_id`.
- Support UI gets a **"Simulate incoming message" form** that posts to that endpoint — this *is* the live demo moment: "a WhatsApp message arrived → ticket appears in the dashboard within one poll cycle."
- `TicketSource` enum (WHATSAPP, MESSENGER, EMAIL, PHONE, PORTAL) makes switching to a real provider later a view-layer change, not a data-model change. State "simulated intake" in the report — it demonstrates understanding of the integration boundary, which is what examiners reward.

### 2.8 Daily backup (two engines, two mechanisms)
- **Local/dev (SQLite, NFR 1.3):** `manage.py backup_db [--keep 14]` via Python stdlib `sqlite3` **online backup API** (`src.backup(dst)`), safe under WAL (a raw file copy can capture a corrupt mid-write state). Writes `backups/db-YYYYMMDD-HHMMSS.sqlite3`, prunes old copies. Run manually at day's start + before/after demos.
- **Production (Vercel + Neon):** platform-level — Neon's built-in restore points are the daily backup; plus a weekly Vercel Cron runs `manage.py dumpdata` to a token-gated endpoint so the team holds its own portable copy. Report wording: "two-tier backup (app-level export + platform-level PITR)."

### 2.9 CSV import/export
Stdlib `csv` + `UnicodeWriter` pattern (BD names/UTF-8). Per module: `export.csv` view (streaming `HttpResponse`, columns = the module's table) and `import` view (upload → parse → **dry-run validate** showing row-by-row errors → confirm button commits the valid rows in one transaction; duplicates matched by SKU/email). Import targets: Stock, Suppliers, Customers, SalesOpportunities, Ledger entries. Include ready-made sample CSVs in repo as the demo seed.

### 2.10 Invoices & reports
Invoice detail template rendered as a clean A4 sheet with print CSS; "Download PDF" = browser print-to-PDF. Zero dependency, always <2s, works offline. CSV export covers "report generation" for analytics. (If a committee demands a real PDF file: add `reportlab` **only in the final week** — do not fight WeasyPrint's system-font/pango setup.)

### 2.11 Frontend
Django templates + one `base.html` with a mobile-first layout (top navbar collapsing to hamburger, sidebar only ≥768px). **Hand-written CSS built from 02's token tables — no Tailwind, no Node, no build step** (DECIDED 2026-12-08, superseding this doc's earlier Tailwind suggestion): `static/css/app.css` (tokens/base/layout/utilities) + `static/css/components.css` (the 12 components) + `static/css/apps/<app>.css` per feature — the three-file split exists so four parallel agents never append to one stylesheet (03 §0). **Vendor `chart.js` into `/static/vendor/`** — no runtime CDN so the classroom Wi-Fi cannot sink the demo. This is exactly the team's stated "plain HTML/CSS/JS" plan.

### 2.12 Final topology (Vercel + Neon; localhost = demo path)
```
Browser ──HTTPS──> Vercel edge ──> serverless fn (a2wsgi WSGIMiddleware) ──> Django monolith
                    │ templates (session cookie) · WhiteNoise static
                    │ /api/*.json  (same session)
                    │ /support/webhook/*  (secret token)
                    │ /worker/run/  (Vercel Cron, X-Cron-Secret) ──> drain_once()
                    └── Neon serverless Postgres (prod)
                          └── restore points + weekly dumpdata export
                    ── SMTP (Gmail app-password) / SMS simulator

Local dev/demo: runserver + runworker (two terminals) ── SQLite (WAL) + golden db.sqlite3
```

---

## 3. Django project layout

```
project/
├── manage.py
├── requirements.txt              # django, dj-database-url, whitenoise, a2wsgi, psycopg[binary] (prod)
├── README.md                     # setup, runworker, backup, demo script
├── backups/                      # gitignored except .gitkeep
├── config/                       # settings/, urls/, wsgi.py  ("b2b" package name is fine too)
├── core/                         # base templates, mixins (RoleRequiredMixin), csv utils,
│   └── management/commands/      # backup_db, runworker, seed_demo_data
├── accounts/                     # custom User + roles, login/logout, staff profile
├── inventory/                    # Stock
├── supplychain/                  # Supplier, SupplyOrder (+items)
├── finance/                      # LedgerEntry, Payable, Receivable, Invoice, PayrollRun, Budget
├── support/                      # Customer, Ticket, TicketMessage, webhook ingest
├── sales/                        # SalesOpportunity, stage history
├── automation/                   # AutomationRule, Campaign, FestivalEvent, NotificationJob
└── dashboard/                    # role-aware home + all /api/*.json chart endpoints
```
8 feature apps is a lot for 4 students; they are **deliberately thin** (models+views+templates per diagram class) so each student owns 2 apps cleanly. `dashboard` + `core` may be merged into one `core` app if the team prefers 8 top-level dirs instead of 9. Do **not** merge inventory/supplychain/finance — the diagrams (and the report) grade on module parity.

Ownership suggestion: A = accounts+core+dashboard, B = inventory+supplychain, C = finance+sales, D = support+automation.

---

## 4. Data model (MODELS.md)

Conventions: UUID not needed — Django `AutoField` PKs. Money: `DecimalField(max_digits=12, decimal_places=2)`, currency fixed **BDT** (multi-currency = §8 cut-list). All models get `created_at auto_now_add`, `updated_at auto_now` (listed once here, not repeated). Every FK indexed (Django default). Fields copied verbatim from the class diagrams are marked ✅; additions the diagrams imply are marked ➕; **optional** models/fields are flagged and are the first things cut.

### 4.1 `accounts`

**User** ✅ (replaces diagram's User→{Customer, HR/Finance, Manager} subclassing with one table + role discriminator — standard Django practice; subclass fields `id, name, emailAddress, phone` live on User)
| Field | Type | Notes |
|---|---|---|
| email | EmailField | `USERNAME_FIELD`, unique ✅ |
| name | CharField(100) ✅ | |
| phone | CharField(20) ✅/➕ | shown for all roles, customers included |
| password | hashed (Django) ✅ | |
| role | CharField choices `Role` | see enum |
| is_active, is_staff | default | staff flag for /admin |
| customer | FK → support.Customer, null | ➕ set only when `role=CUSTOMER`; links login↔CRM record |

**Enum `Role`:** `MANAGER` (Owner/Manager), `HR_FINANCE` ("HR/Finance"), `SUPPORT`, `MARKETING`, `CUSTOMER`.

> Customer as a login (diagram `Customer(User)` with login/logout) is kept but minimal: customer users only ever see `support.MyTickets`. If build slips, customers stop self-registering and staff create tickets for them — the Customer *record* (needed for tickets/invoices/CRM) never goes away.

### 4.2 `inventory`

**StockItem** ✅ (`Stock`)
| Field | Type | Notes |
|---|---|---|
| name | CharField(200) ✅ `itemName` | |
| sku | CharField(50) unique | ➕ CSV import key, invoice lines |
| quantity | PositiveIntegerField ✅ | |
| reorder_level | PositiveIntegerField default 10 | ➕ powers LOW_STOCK + dashboard alerts ("monitor stock availability") |
| location | CharField(100) ✅ | text (warehouse/area). ➕ optional `Warehouse` model — **optional, cut first** |
| status | `StockStatus` ✅ | auto-recomputed on quantity change via `set_status()` |
| supplier | FK → supplychain.Supplier, null | ✅ composition link (imports) |

Methods (not persisted): `check_availability()` → bool; `update_stock(delta, reason)` → logs movement; `stock_report()`. ➕ **StockMovement** (stock, change, reason, user, date) — **optional but cheap; recommended**: it's the evidence trail for "updateStock" and makes the history page trivial.
**Enum `StockStatus`:** `IN_STOCK, LOW_STOCK, OUT_OF_STOCK, INCOMING, DISCONTINUED`.

### 4.3 `supplychain`

**Supplier** ➕ (diagram implies via `supplierId` + "international supplier imports")
| Field | Type |
|---|---|
| name, contact_person, phone, email | Char/Email |
| country | CharField(60) default "Bangladesh" (imports ≠ BD) |
| kind | `SupplierKind`: `INTERNATIONAL, LOCAL_VENDOR` |
| is_active | Bool |

**SupplyOrder** ✅ (`SupplyOrder` composition, `scId` = the module, realized as this model + its views)
| Field | Type | Notes |
|---|---|---|
| reference | CharField(30) unique ✅ `supplyOrderId` | e.g. `IMP-2026-014` |
| supplier | FK ✅ `supplierId` | |
| kind | `OrderKind`: `IMPORT, LOCAL_VENDOR` | ➕ drives the three diagram tracks |
| region | CharField(40), blank | ✅ `trackAreaOrder` (Dhaka/CTG/Sylhet…) |
| order_date, expected_date | DateField ✅ `orderDate` | |
| amount | Decimal ✅ | |
| status | `OrderStatus` ✅ | |

**SupplyOrderItem** ➕ (order: `SupplyOrder` FK, stock_item FK, quantity, unit_price) — recommended; total = sum. Without it we cannot do "new product ordering" properly; it's ~15 lines of formset.
Methods ↔ diagram ops: `track_incoming()` (status in IN_TRANSIT/AT_CUSTOMS), `track_pending()` (PLACED/LOCAL awaiting), `track_area_order(region)`, `monitor_stock()` = join to StockItem low-stock.
**Enum `OrderStatus`:** `DRAFT, PLACED, IN_TRANSIT, AT_CUSTOMS, DELIVERED, CANCELLED`.
On `DELIVERED`: stock increments + optional LedgerEntry `PURCHASE_PAYMENT` — one `receive_order()` service function.

### 4.4 `finance`

**LedgerEntry** ✅ (`Finance`)
| Field | Type |
|---|---|
| type | `FinanceType` ✅ |
| amount | Decimal ✅ |
| date | DateField ✅ |
| description | TextField/Char ✅ |
| counterparty | CharField(100), blank ✅ (customerName/supplierName denormalization — kept because diagram has it) |
| payable / receivable / payroll_run | FK, null, one-of | ➕ traceability |
| **Enum `FinanceType`:** `SALES_RECEIPT, OTHER_INCOME, PURCHASE_PAYMENT, PAYROLL, RENT, UTILITIES, LOGISTICS, TAX, MISC_EXPENSE` (inflow = first two; outflow = rest; cash-flow chart buckets on this).

**Payable** ✅: supplier FK ✅, amount ✅, due_date ✅, status `PayStatus: UNPAID, PARTIAL, PAID, OVERDUE`, `mark_paid()` ➔ creates LedgerEntry.
**Receivable** ✅: customer FK ✅(customerName→link), amount, due_date, same `PayStatus`, `mark_paid()` ➔ `SALES_RECEIPT`. **aging_days()** property = red/yellow dashboard.

**Invoice** ➕ **required** (NFR "invoice generation <2s"; also links Sales→Receivable):
number unique, customer FK, issued_on, due_on, subtotal, tax, total, status `InvoiceStatus: DRAFT, SENT, PAID, OVERDUE, VOID`, `Issue` → auto-creates Receivable. **InvoiceLine** (invoice FK, stock_item FK nullable, description, qty, unit_price, line_total) — recommended; if cut, invoice has a single free-text description + total.

**Employee** ➕ (diagram implies via `trackPayroll`; not in class model — HR needs it): name, designation, phone, email, basic_salary, joined_on, is_active. ~8 fields.
**PayrollRun** ➕: employee FK, period_month (1–12), period_year, gross, deduction, net (`@property`), status `Draft, Processed, Paid`; `process()` creates `PAYROLL` LedgerEntry. unique_together (employee, month, year). **Payslip PDF = cut** (print HTML only).

**Budget** ➕ **optional** (explicit in requirements but diagram-absent): category, year, month(null=annual), amount; spent = Ledger sum for month/category in the view. If behind schedule, ship a *cash-flow page* instead and mark budgets "post-project".

### 4.5 `support` (+ Customer)

**Customer** ➕ (diagram `customerId` everywhere; it is *the* CRM record):
| Field | Type |
|---|---|
| name, company, email unique, phone | |
| area | CharField — regional sales tracking |
| since | DateField (loyalty/campaign targeting: `is_loyal` = ≥3 won deals or purchases > X) |
| notes | Text |

**Ticket** ✅ (diagram's `CustomerSupport` and `Ticket` classes describe one entity — CustomerSupport = the app, Ticket = the model; `subject/message` merge in):
| Field | Type | Notes |
|---|---|---|
| customer | FK ✅ | |
| title/subject | CharField(200) ✅ | |
| description | TextField ✅ `message` | |
| source | `TicketSource` ✅ | |
| status | `TicketStatus` ✅ | |
| priority | `Priority`: LOW, MEDIUM, HIGH, URGENT | ➕ |
| assigned_to | FK User(SUPPORT), null | ✅ admin + ticket-manager roles → MANAGER can assign |
| created_by | FK User, null | ✅ `createTicket`; null = external/webhook |
Methods: `get_history()` (thread), `monitor()` (queue view).
**Enum `TicketStatus`:** `NEW, OPEN, IN_PROGRESS, WAITING_CUSTOMER, RESOLVED, CLOSED`.
**Enum `TicketSource`:** `WHATSAPP, MESSENGER, EMAIL, PHONE, PORTAL`.

**TicketMessage** ➕ recommended (ticket FK, sender_user null=customer, body, created_at, is_internal_note) — a ticket you can't reply to isn't a ticket system; **optional, cut only if truly behind**. `getTicketHistory` then = thread.

### 4.6 `sales`

**SalesOpportunity** ✅ (`SalesTracking`):
| Field | Type | Notes |
|---|---|---|
| customer | FK ✅ `customerId` | |
| title | CharField(200) | ➕ |
| amount | Decimal ✅ | expected value |
| stage | `SalesStage` ✅ | |
| expected_close_date | DateField ✅ | |
| owner | FK User (marketing) | ➕ |
| closed_at, lost_reason | date/char | ➕ funnel + win-rate stats; **optional** |
Methods: `follow_up()` (logs + email), `update_stage()` ✅, `sales_report()`.
**Enum `SalesStage`:** `NEW_LEAD, CONTACTED, QUALIFIED, PROPOSAL_SENT, NEGOTIATION, WON, LOST`.
> **Lead = SalesOpportunity at stage NEW_LEAD** — do not add a separate Lead model; the pipeline chart is a stage group-by. `StageEvent` (opportunity FK, from, to, user, at) ➕ **optional** — adds stage-duration analytics; skip if behind (last-won/lost timestamps cover most chart needs).
**Buyer purchase history** = read-only view over that customer's Invoices. **SalesOrder/Won→Invoice**: on stage→WON, one-click "Create draft invoice" (no new model).

### 4.7 `automation`

**FestivalEvent** ➕ **required** (cultural requirement):
name, date, kind `FESTIVAL, NATIONAL_DAY, COMMERCIAL` (year-specific dates), greeting_tag ("Eid Mubarak") optional, remind_before_days default 21. Seeded fixture with BD calendar: Pohela Boishakh, Eid-ul-Fitr, Eid-ul-Adha, Durga Puja, Victory Day, Language Day, Pohela Falgun, winter Jamai Shashthi… Dashboard widget: "next 30 days → suggest campaign" button pre-fills a Campaign.

**Campaign** ➕ (diagram implies via "one-click bulk marketing" + `rule` on automation):
name, channel `EMAIL, SMS, BOTH`, festival FK null, audience filter stored as `segment` JSON (`{"loyal": true, "area": "Dhaka"}`), subject, body_template ( `{name}` placeholders), status `DRAFT, SCHEDULED, QUEUED, SENT`, scheduled_at, counts (sent/failed) — sent/failed populated by worker.

**AutomationRule** ✅ (`ManagementAutomation`):
type `AutomationType`, rule JSONField (holds segment/channel/template ref — diagram's `rule`), is_active ✅, festival/campaign FK null. Engine: worker checks active rules nightly (`festival_soon` → auto-create QUEUED campaign). Manual `runAutomation` = "Run now" button → NotificationJob. `createAutomation`/`manageAutomation` = CRUD UI.
**Enum `AutomationType`:** `EMAIL_BLAST, SMS_BLAST, FESTIVAL_OFFER, LOW_STOCK_ALERT`.
> If one of Campaign/AutomationRule must be cut for time, cut **AutomationRule's** auto-trigger and keep Campaign with a manual "Send to segment" button (which literally is the demo's one-click requirement).

**NotificationJob** ➕ (§2.5): kind, campaign FK null, status `PENDING, RUNNING, DONE, FAILED`, payload JSON (recipients snapshot), error text. **RecipientLog** (job FK, email, ok, error) — optional per-message evidence.

### 4.8 `dashboard`
No models. Aggregates via `annotate/aggregate`; each card backed by ≤2 queries (verified in dev with django-debug-toolbar or logging). Diagram: `getDashboard` ✅ → `/api/dashboard/summary.json`.

### 4.9 ER sketch (FK directions)
```
User.role ─(owner/assigned_to/created_by)─┐
Supplier ──< SupplyOrder ──< SupplyOrderItem >── StockItem ── StockMovement
Supplier ──< Payable ──(creates)── LedgerEntry ──> (payable|receivable|payroll_run) one-of
Customer ──< Ticket ──< TicketMessage ;  Customer ──< SalesOpportunity ──(won)──> Invoice ──< InvoiceLine >── StockItem
Customer ──< Receivable ; Invoice →1 Receivable
Customer ──(segment match)── Campaign ── FestivalEvent ; Campaign ──< NotificationJob
AutomationRule ── FestivalEvent (optional trigger link)
```

---

## 5. Roles & permission matrix

**Mechanism (decision):** single `User.role` + `RoleRequiredMixin(allowed_roles=[...])` on class-based views, plus `role` checks inside templates for link visibility. Django Groups are used **only** for admin convenience/labeling, not enforcement — object-level permissions (`PermissionRequiredMixin` + model perms + per-object `owner_id` checks) would triple the testing surface for a fixed set of 5 roles with coarse, page-level needs. The diagram's role isolation ("marketing cannot see inventory dashboards") is page-level; that's exactly what the role field does in one line per view.

**Legend:** ● full CRUD · ◐ view/aggregate only · ✎ create+own records · – none

| Page / capability | MANAGER (owner) | HR_FINANCE | SUPPORT | MARKETING | CUSTOMER |
|---|---|---|---|---|---|
| Dashboard home (role cards) | ● | ◐ | ◐ | ◐ | – |
| Inventory: stock list, adjust, import/export, CSV report | ● | ◐ | – | – | – |
| Supply chain: suppliers, orders (incoming/pending/area), receive | ● | ● | – | – | – |
| Finance: ledger, payables/receivables, mark paid | ● | ● | – | – | – |
| Payroll, budgets, invoices (create/send) | ● | ● | – | – | – |
| Support: ticket queue, reply, assign, simulate intake | ● | – | ● | – | ✎ own |
| Support webhook endpoints | ● (config) | – | – | – | – |
| Sales pipeline, stage moves, follow-ups | ● | – | – | ● | – |
| Customer directory (CRM) | ● | ◐ | ◐ | ● | – |
| Analytics: funnel, cash-flow, lead stats charts | ● | ● (finance charts) | ● (ticket charts) | ● (sales/lead charts) | – |
| Campaigns, automation rules, run-now, festivals | ● | – | – | ● | – |
| User management (create staff) | ● | – | – | – | – |
| CSV export of analytics | ● | ● | ● | ● | – |
| CSV import of master data | ● | ● | – | – | – |
| /admin | ● | – | – | – | – |
| Backups command | ● (server console) | – | – | – | – |

Notes: "admin + ticket manager" roles from the requirements = MANAGER (can assign/close/reopen all) + SUPPORT (work the queue). External Customer sees only their own tickets + their invoices/receivables (optional page) — filter by `request.user.customer` in the queryset; **never** by a URL id alone.

---

## 6. Route map

All page routes are server-rendered and login-gated unless noted. `*` = JSON endpoint consumed by JS.

### 6.1 Global
| URL | Purpose | Roles |
|---|---|---|
| `/` | Role-aware dashboard home | staff roles |
| `/login/ /logout/ /signup/` | session auth (signup = customers only, or closed — §4.1) | all |
| `/account/profile/` | self name/phone | all |
| `/_poll/` | global alert badge (unread tickets + low stock) | staff |

### 6.2 Dashboard JSON (`/api/...`)
| URL | Data | Consumer |
|---|---|---|
| `/api/dashboard/summary.json` | KPI tiles: stock value, receivables, payables, open tickets, won this month, pipeline value | home cards |
| `/api/dashboard/stock.json` | status distribution + low-stock list | inventory cards |
| `/api/dashboard/incoming.json` | orders by status (pipeline of imports) | supply card |
| `/api/dashboard/cashflow.json` | monthly inflow/outflow series (12 mo) | finance chart |
| `/api/dashboard/funnel.json` | opportunity count+value by stage | sales funnel |
| `/api/dashboard/leads.json` | leads by source/month, close rate | marketing analytics |
| `/api/dashboard/tickets.json` | by status/source/agent, SLA aging | support chart |
| `/api/dashboard/festivals.json` | upcoming FestivalEvents | campaign widget |

### 6.3 inventory
`GET /inventory/` (search+filter, CSV export) · `GET/POST /inventory/new/` · `GET/POST /inventory/<id>/` (detail + movements) · `POST /inventory/<id>/adjust/` · `GET/POST /inventory/import/` · `GET /inventory/export.csv` · `GET /inventory/report/` (stock report = printable)

### 6.4 supplychain
`GET /supply/orders/?track=incoming|pending|area&region=` · `GET/POST /supply/orders/new/` · `GET /supply/orders/<id>/` · `POST /supply/orders/<id>/status/` · `POST /supply/orders/<id>/receive/` · `GET/POST /supply/suppliers/ (+<id>/edit)` · `GET /supply/suppliers/export.csv` · import same shape

### 6.5 finance
`GET /finance/` (cash-flow + ledger summary) · `GET/POST /finance/ledger/ (+new)` · `GET /finance/payables/` · `POST /finance/payables/<id>/mark-paid/` · `GET /finance/receivables/ (+mark-paid)` · `GET/POST /finance/payroll/` · `POST /finance/payroll/<id>/process/` · `GET/POST /finance/budgets/` (**optional**) · `GET/POST /finance/invoices/ (+new, +<id>/)` · `POST /finance/invoices/<id>/send|void` · `GET /finance/invoices/<id>/print/` · `GET /finance/ledger/export.csv` · ledger import

### 6.6 support
`GET /support/` (queue: open/assigned-to-me/by source) · `GET/POST /support/new/` (staff on-behalf **and** customer self-serve form) · `GET /support/<id>/` (thread) · `POST /support/<id>/reply/` · `POST /support/<id>/status/` · `POST /support/<id>/assign/` · `GET /support/my/` (CUSTOMER) · `GET /support/export.csv` · `POST /support/webhook/whatsapp/` (+ `/messenger/` same handler) — token-gated · `GET/POST /support/simulate/` (dev/demo helper)

### 6.7 sales
`GET /sales/pipeline/` (stage columns table + totals) · `GET/POST /sales/new/` · `GET /sales/<id>/` · `POST /sales/<id>/stage/` · `POST /sales/<id>/follow-up/` · `GET /sales/analytics/` (funnel, lead sources, close rate) · `GET /sales/customers/<id>/history/` (invoices + opportunities) · pipeline export/import CSV

### 6.8 automation
`GET/POST /automation/campaigns/ (+new, +<id>/edit)` · `POST /automation/campaigns/<id>/queue/` ("Send now" — the one-click demo) · `GET /automation/jobs/<id>/` (progress) · `GET/POST /automation/rules/ (+toggle)` · `GET /automation/festivals/` (+ CRUD) · `GET/POST /automation/festivals/suggest-campaign/` (prefill) · audience preview endpoint `GET /automation/segment/preview.json?…`

---

## 7. Non-functional compliance map

| NFR | How this design meets it |
|---|---|
| Mobile/tablet/PC responsive | one mobile-first CSS base; tables become card-lists under 768px; Chart.js `maintainAspectRatio:false` inside fixed-height containers |
| Minimalistic, all-ages UI | ≤7 nav items, large touch targets, status color badges, zero jargon labels ("Get Money In" not "Receivables"? — pick consistent plain wording) |
| Real-time-ish dashboard <2s | KPI tiles = 1–2 indexed aggregates per card, server cache 3s, poll 5s; SQLite on demo data (<50k rows) is trivially fast — **risk is missing indexes/N+1, so every list view uses `select_related`** |
| Bulk email/SMS <2s | request = enqueue job + redirect (p99 ~50ms); actual send async via worker; UI shows job progress from `DONE/FAILED` counters |
| Invoice/report gen <2s | single-row fetch + HTML print template |
| Daily DB backup | `backup_db` online-backup command, cron/manual |
| CSV import/export | §2.9, per module |
| Role isolation | §5 mixin at view level; querysets filtered by role |
| Cultural festivals surfaced | FestivalEvent fixture + dashboard widget + suggest-campaign flow |

---

## 8. Risks, simplifications, cut list (9-week reality)

| Risk | Mitigation / simplification |
|---|---|
| **Scope = two full systems (ERP+CRM).** Biggest threat by far. | Build read-write paths for *one happy flow per module* first (stock in → invoice → paid → ticket → campaign sent); polish is last, not first |
| No affordable BD SMS gateway (all need paid merchant accounts/verification) | SMS channel is **simulated** through `NotificationJob` + console/DB log; email real via Gmail app-password (note ~100/day send cap → demo sends to a 20-contact test segment). Report states the integration boundary explicitly |
| Vercel cold starts + Neon latency vs the <2s NFRs | First request after idle can take 2–5 s. Mitigate: nearest Vercel + Neon region pair, `CONN_MAX_AGE=600`, and **demo on localhost with the golden SQLite DB (same code path) — Vercel is the public showcase**; NFRs are measured and reported on the local run |
| SQLite locking under demo clicks (double-submit, two tabs) | WAL + timeout 20s + idempotent service funcs (`receive_order` guarded by status) + disable buttons after POST (Post/Redirect/Get everywhere) |
| Roles enforced in one place but forgotten in others → security demo failure | `RoleRequiredMixin` on every CBV; one `tests.py` per app asserting the 403 matrix; add a "view as role" note for the presentation |
| Chart/JS integration eats time (Django template + fetch bugs) | Ship pages with plain HTML tables first; charts are progressive enhancement |
| Multi-currency creep (international imports in USD) | Fix BDT; `amount_usd` on Supplier only if someone insists; currency field = cut |
| Team loses a week to env setup | Week 1 is *only* skeleton: users+login+layout+one empty page per app passing role tests; demoed at class |
| Examined artifacts need diagram↔code traceability | This document's ✅ markers are the mapping table; include §4 in the report |

**Cut first (in order):** budgets page → Warehouse model (already text) → StockMovement if crunch → payslip print → StageEvent analytics → TicketMessage internal notes → customer self-signup (staff create tickets for them) → automation auto-trigger (keep manual one-click send — never cut the one-click) → SMS channel entirely (email-only campaign) → CSV *import* (keep export). **Never cut:** login/roles, ticketing happy path, stock↔order↔invoice money trail, festival widget, backup command.

**Suggested milestones:** W1 skeleton+auth+layout · W2 inventory CRUD+CSV export · W3 suppliers+orders+receive→stock · W4 finance ledger/payable/receivable/invoice(+print) · W5 tickets+reply+polling+webhook simulate · W6 payroll+cash-flow chart+pipeline board · W7 campaigns one-click+festivals+analytics charts · W8 imports+backup+worker+seed data+responsive polish · W9 buffer+presentation script+rehearsed demo data (dump a "golden" `db.sqlite3`, ship `seed_demo_data`).

---

## 9. Open questions for the team

1. ~~PythonAnywhere plan~~ **RESOLVED 2026-12-08: Vercel + free Neon Postgres** (§2.3, §2.12). Only remaining ops choice: stay on Neon free tier (fine for a semester demo) vs paid later — decide before W15, not now.
2. Does the **rubric demand a real external API integration**? If yes, Meta WhatsApp is still out (verification timeline); the fallback worth fighting for is a real **email provider** (Gmail SMTP) — that is genuinely live today.
3. Do **customers log in** (signup link in tickets = needs email links, portal pages) or is "staff creates ticket for customer" acceptable for the demo? §4.1 assumes yes-but-minimal.
4. Single company or multi-tenant (several B2B owners per deployment)? This design assumes **single tenant** — multi-tenancy would be a schema change, not a patch.
5. Real data or seeded? Need 1 owner for the demo dataset (~50 stock, 30 customers, 100 tickets/orders/invoices, festival fixture).
6. Confirm payroll formula scope (basic + deduction per run) — anything like advance/loan/EOT tracking is a feature request, not a model change, but confirm no rubric item needs it.
