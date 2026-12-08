# 03 — Build Roadmap for Agentic Coding
**Project:** B2B Business Management System (ERP + CRM) · CSE-347 · 4 students · 9 weeks
**Consumes:** `planning/01-architecture.md` (stack, models, routes, roles — FINAL), `planning/02-ux-design-system.md` (tokens, 12 components, screens, motion — FINAL)
**Produces:** a wave-based work-package plan where **1 work package (WP) = 1 agent session**, **≤4 WPs run concurrently**, and **no two WPs in a wave touch the same file**.

Aligned to the course CPM: Phase 1 Market research & architecture (2 wk) → **M0** · Phase 2 UI/UX & DB design (1 wk) → **M1** · Phase 3 ERP dev (2 wk) → **M2** · Phase 4 CRM dev (2 wk) → **M3** · Phase 5 Bug fixing (1 wk) → **M4 + M5 entry** · Phase 6 Documentation & submission (1 wk) → **M5**.

---

## 0. Settled context (do not re-litigate in a coding agent prompt)

| Topic | Decision | Source |
|---|---|---|
| Frameworks | **Django 5 monolith only. FastAPI is dropped.** One codebase, one ORM, one server. | 01 §1, §2.1 |
| API | Plain Django views returning `JsonResponse` at `/api/dashboard/*.json` + `/_poll/`. **No DRF.** | 01 §2.2 |
| Auth | **Django session auth. No JWT.** `LoginRequiredMixin` + `RoleRequiredMixin(allowed_roles=[...])`. Password min 10 + `UserAttributeSimilarityValidator`. | 01 §2.4, §5 |
| DB | **SQLite (dev: WAL, `timeout=20`) / Neon Postgres (production on Vercel)** via `DATABASE_URL` + `dj-database-url`. Migrations portable across both; no raw SQL. | 01 §2.3 |
| Background jobs | `NotificationJob` outbox table + `manage.py runworker` (dev) + Vercel Cron → `POST /worker/run/` w/ `X-Cron-Secret` (prod), both calling one `drain_once()` service. No Celery, no threads. | 01 §2.5 |
| "Real-time" | `GET /_poll/` + `GET /support/poll.json` polled every 5 s. No Channels. | 01 §2.6 |
| WhatsApp/social intake | **Simulated webhook** `POST /support/webhook/whatsapp/` + `X-Ingest-Token` + "Simulate incoming" form. Meta Cloud API out of scope. | 01 §2.7 |
| CSS | **Hand-written `static/css/app.css` from 02 §3.2–3.5. No Tailwind. No CDN. No build step.** | 02 §3.1 |
| Charts | **Vendored** `static/vendor/chart.umd.min.js` (Chart.js v4). | 02 §3.1 |
| JS | `static/js/app.js`, **~300-line budget**, vanilla, `prefers-reduced-motion` respected. | 02 §6 |
| Apps | `config`, `core`, `accounts`, `inventory`, `supplychain`, `finance`, `support`, `sales`, `automation`, `dashboard` | 01 §3 |
| Currency/locale | BDT `৳ 12,500.00` via `taka` filter, dates `DD/MM/YYYY` via `dmy` filter, system font stack | 02 §1, §8 |

**One deliberate deviation from 02 §3.1, for parallel-safety:** the single `app.css` is split into three hand-written files that are concatenated by load order — `app.css` (tokens/base/layout/utilities), `components.css` (the 12 components), `static/css/apps/<app>.css` (feature-specific). Same no-build, no-Tailwind, no-CDN outcome; the reason is that four agents cannot append to one stylesheet in one wave without colliding. See §2.5.

---

## 1. Milestones

| ID | Milestone | CPM phase | Weeks | Waves | WPs | Exit gate (one sentence) |
|---|---|---|---|---|---|---|
| **M0** | Scaffold: repo, project, apps, settings, design tokens, base layout, components, JS, test harness, auth skeleton | Phase 1 | 1–2 | W1–W3 | 7 | `git log` has tagged `m0`; styleguide page renders all 12 components at 375 px and 1280 px; `manage.py test` and `npx playwright test` both green on the skeleton. |
| **M1** | Accounts, roles, login, role-based nav, dashboard shell, **all DB models + migrations frozen** | Phase 2 | 3 | W4–W6 | 10 | Five seeded users (one per role) can log in, see only their own nav, land on a role dashboard, and every sidebar link resolves to a real (possibly empty) page. |
| **M2** | ERP: inventory → supply chain (imports + local vendor pending) → finance (ledger, budgets, AR/AP, invoices, payroll) | Phase 3 | 4–5 | W7–W9 | 12 | The money trail works end-to-end: stock low → import order → receive → payable → paid → invoice → receivable → paid, with correct ledger and dashboard numbers. |
| **M3** | CRM: unified ticket inbox (WhatsApp/social) → customer ticket creation → sales pipeline → buyer history → campaigns/bulk send → festival automation | Phase 4 | 6–7 | W10–W12 | 12 | A simulated WhatsApp message becomes a ticket in the inbox within one 5 s poll, is replied to and resolved; a festival-suggested Eid campaign queues and sends in <2 s request time. |
| **M4** | Analytics dashboards, CSV import/export everywhere, festival calendar integration | Phase 4 tail + 5 | 7–8 | W13–W14 | 6 | Every role dashboard matches 02 §7 widget ranking, all 8 `/api/dashboard/*.json` endpoints answer <2 s, and CSV import+export works for Stock, Suppliers, Customers, Ledger, Pipeline. |
| **M5** | Polish, responsive QA, test hardening, demo seed data, backup/deploy, docs & submission | Phase 5–6 | 8–9 | W15–W16 | 8 | `seed_demo --scale demo` + `backup_db` run clean; full suite green; golden `db.sqlite3` looks alive; **Vercel + Neon deploy live** (localhost remains the primary demo path); demo rehearsed twice. |

**Totals: 55 work packages across 16 waves, max 4 concurrent per wave.**

---

## 2. Shared conventions for coding agents

Every agent prompt must start with: *"Read `planning/01-architecture.md`, `planning/02-ux-design-system.md`, and `planning/03-build-roadmap.md` §2. Touch only files in your WP's scope. Do not add pip/npm dependencies. Do not run bare `makemigrations`."*

### 2.1 Project layout (fixed)

```
Project/
├── manage.py  requirements.txt  requirements-dev.txt  README.md  .gitignore  .env.example
├── config/                 # settings/, urls.py (pre-wired), wsgi.py, asgi.py
├── core/                   # mixins, nav registry, csvio, templatetags/ui.py, context_processors,
│   ├── management/commands/#   seed_demo.py, runworker.py, backup_db.py
│   └── tests/
├── accounts/ inventory/ supplychain/ finance/ support/ sales/ automation/ dashboard/
│   ├── models.py  services.py  api.py  forms.py  admin.py  tests/  fixtures/
│   ├── urls_<feature>.py   # see 2.2 URL split contract
│   └── views_<feature>.py
├── templates/
│   ├── base.html  styleguide.html
│   ├── partials/           # 12 component partials (02 §4)
│   └── <app>/<noun>_<verb>.html
├── static/css/  app.css  components.css  apps/<app>.css
├── static/js/app.js  static/vendor/chart.umd.min.js
├── data/csv/               # import samples (Stock, Suppliers, Customers, Ledger, Pipeline)
├── data/demo/db.sqlite3    # golden demo DB (committed, ~small)
├── backups/                # gitignored except .gitkeep
├── e2e/                    # Playwright: playwright.config.ts, helpers.ts, tests/NN_<module>.spec.ts
├── scripts/                # verify.sh, test.sh, run.sh, css-check.sh
└── planning/               # 01, 02, 03, 04-demo-data-spec.md, 05-scope-decisions.md, blockers-<lane>.md
```

### 2.2 Naming contracts (agents must not invent alternatives)

| Thing | Rule | Example |
|---|---|---|
| App label | lowercase singular-ish domain name from 01 §3, never renamed after W1 | `supplychain` |
| Model | exactly as 01 §4 | `StockItem`, `SupplyOrder`, `LedgerEntry`, `SalesOpportunity`, `FestivalEvent`, `NotificationJob` |
| Enum | `TextChoices` nested in the model named `<Noun>Status` / `<Noun>Kind` / `Role` / `Stage` / `Source` / `Type`, values = UPPER_SNAKE | `TicketStatus.NEW`, `SupplierKind.LOCAL_VENDOR` |
| Timestamps | every model gets `created_at auto_now_add`, `updated_at auto_now` (never re-listed in prompts) | — |
| Money | `DecimalField(max_digits=12, decimal_places=2)`, BDT fixed, no currency field | — |
| URL names | `<app>:<noun>_<verb>` | `inventory:stock_list`, `finance:invoice_print` |
| **URL split contract** | `<app>/urls.py` is written **once in W1** and only `include()`s `urls_<feature>.py` modules. Feature packages own their own `urls_<feature>.py` + `views_<feature>.py`. Two packages may then work in one app in the same wave without collision. | `finance/urls.py` includes `urls_ledger`, `urls_aging`, `urls_invoice`, `urls_payroll` |
| Business logic | lives in `<app>/services.py` as plain functions (`receive_order()`, `mark_paid()`, `process_payroll_run()`, `queue_campaign()`), never in views. Views stay thin; services are idempotent and status-guarded. | — |
| JSON | `<app>/api.py` with `serialize_x(obj) -> dict` helpers (~10 lines) | 01 §2.2 |
| Templates | `templates/<app>/<noun>_<verb>.html`, extends `base.html`, uses only the block contract below | `templates/inventory/stock_list.html` |
| Tests | `<app>/tests/test_<area>.py`, one `test_roles.py` per app for the 403 matrix | 01 §8 |

**base.html block contract (stable from W2 onward — write templates against it, don't wait for it):**
`{% block title %}` · `{% block page_class %}` · `{% block breadcrumbs %}` · `{% block page_actions %}` (topbar buttons) · `{% block content %}` · `{% block sticky_actions %}` (mobile save bar) · `{% block extra_js %}`.

### 2.3 Migration policy (the #1 agent-collision risk)

1. **`AUTH_USER_MODEL = "accounts.User"` is set in W1** (WP-0.1) together with a minimal `accounts/models.py`; `0001_initial` for accounts lands in W3 (WP-0.7). Nothing else may ever change the user model's identity.
2. **All models + migrations land in M1 (W4).** From W7 onward the schema is frozen: feature waves are view/service/template waves. Post-M1 migrations are **additive only** (new field with default/null, new model, new index).
3. **One migration runner per wave.** The wave table (§3) names it. Only that agent runs `python manage.py makemigrations <app>` — and always with the explicit app label. **Bare `makemigrations` is forbidden** (it sweeps other lanes' half-written models into your migration).
4. Never edit or squash a committed migration. Wrong migration → delete the *uncommitted* file only, regenerate. Committed files are immutable; fix forward.
5. `db.sqlite3` is disposable and **gitignored**. Rebuild with `python manage.py migrate && python manage.py seed_demo --reset`. Nobody hand-edits rows.
6. Wave-end gate: `python manage.py makemigrations --check --dry-run` must exit 0 (no un-generated drift) and `python manage.py migrate` on a fresh DB must succeed.

### 2.4 Git usage (repo does not exist yet)

- **WP-0.1 is the only package that runs `git init`.** Order inside that session: `git init` → write `.gitignore` **before** first commit → `git add -A` → commit → `git branch -M main`.
- `.gitignore` must contain: `db.sqlite3*`, `backups/` (keep `.gitkeep`), `__pycache__/`, `.venv/`, `venv/`, `.env`, `staticfiles/`, `node_modules/`, `e2e/.auth/`, `test-results/`, `playwright-report/`, `.DS_Store`.
- **Never commit:** `db.sqlite3`, `backups/*`, `node_modules`, `.env`. **Commit:** `data/demo/db.sqlite3` (golden demo DB, the offline fallback), `static/vendor/chart.umd.min.js`, all fixtures and `data/csv/*`.
- Branch model: trunk-based. Each WP works on a short branch `wp/<wave>-<id>` (e.g. `wp/8-2.5`), merges to `main` when its own tests are green. `main` must stay green at every wave boundary; a broken merge is reverted, not fixed forward on `main`.
- Commit message: `WP-2.5: supply order formset + receive_order() service`. One commit per logical step; the WP id makes history auditable for the report.
- Tags at milestone close: `m0` … `m5`. Screenshot the tagged commit graph for the submission.
- Merge order inside a wave: platform lane A first (shared files), then B, C, D. Whoever merges second rebases.

### 2.5 CSS conventions (settled: hand-written; rules that survive any future flip)

These rules are **generator-agnostic** — they hold whether styles come from `app.css` today or a Tailwind build later, because feature code never references raw colors or a build tool:

1. **Tokens are the only source of truth.** Any hex/px value used by a feature must exist as a CSS custom property from 02 §3.2–3.5 (`--accent`, `--s-4`, `--r-md`, `--t-med`, `--tap`). If a value is missing, the design lane adds the token — feature agents do not hardcode it.
2. **Feature templates use component classes from the styleguide contract only** (`.stat-card`, `.table`, `.field`, `.badge badge--amber`, `.chart-card`, `.empty-state`, `.toast`, `.modal`/`.sheet`, `.thread`, `.pipeline`, `.campaign-scheduler`, `.festival-calendar`, `.nav`). Adding a new component = a design-lane package, not a side effect of a feature package.
3. **No inline `style=` attributes**, no `!important`, no per-module colors (one accent + 6 semantic tints, 02 §8).
4. **Ownership by file:** `app.css` (design lane, frozen after W2) → `components.css` (design lane, frozen after W3) → `static/css/apps/<app>.css` (that app's lane, free to edit). A wave may contain only one package touching `app.css`/`components.css`.
5. Mobile-first: base rules = single column; `@media (min-width:768px)` adds sidebar/grid. Table→card reflow is CSS-only (`tr{display:block}` + `td::before{content:attr(data-label)}`) — templates must emit `data-label` on every `td`.
6. Status badges are dot + text (never color-only) and map enum→class in `core/templatetags/ui.py::badge_class` — one table, all apps.
7. Chart.js is vendored; charts live in fixed-height containers (240 px desktop / 200 px mobile), `maintainAspectRatio:false`, series colors in the documented order, `<table>` fallback for a11y.
8. `scripts/css-check.sh` greps feature templates for `style="`, `#[0-9a-f]{6}`, and class names not present in the styleguide; it must exit clean at each wave gate.

### 2.6 Fixture / seed strategy

- **Reference data = JSON fixtures per app** (`<app>/fixtures/<name>.json`), hand-curated and reviewed: roles/users, FestivalEvent calendar, Supplier list, product catalogue, employee list. Loaded by `seed_demo` in a fixed order (`accounts → support → inventory → supplychain → finance → sales → automation → dashboard`).
- **Volume data = generated** by `core/management/commands/seed_demo.py` with `--reset` (drops + recreates) and `--scale minimal|demo`. Deterministic: `random.Random(20260347)`; no `time.time()`-derived values, so two runs produce the same dashboard.
- **CSV samples = `data/csv/*.csv`** (01 §2.9) doubling as import-demo input and as a human-readable data contract.
- **Golden DB = `data/demo/db.sqlite3`**, produced once in W15 (WP-5.4) and committed: if seeding ever fails on stage, load the file and the demo still looks alive.
- `--scale minimal` is the **test** scale (fast, deterministic, used by `TestCase` fixtures); `--scale demo` is the **presentation** scale. Nobody runs `--scale demo` inside CI/tests.
- Full data spec and realistic BD content: **§4** of this document + `planning/04-demo-data-spec.md` (WP-0.6).

### 2.7 Test conventions

- **Unit/integration:** Django `TestCase` per app under `<app>/tests/`. Base class `core/tests/base.py::RoleTestCase` gives `self.login_as("MANAGER")`, `self.url_of("inventory:stock_list")`, and `self.assert_role_matrix(url, allowed=[...])`.
- **Every WP adds at least 3 tests:** 1 service/model, 1 happy-path view, 1 role/403. A WP that adds none is not done.
- **Role isolation is tested per app, not globally** (01 §8): `support/tests/test_roles.py` asserts MARKETING gets 403 on `/support/`, HR gets 403 on payroll, etc. — the 01 §5 matrix is the test table.
- **E2E:** exactly **one Playwright smoke suite** in `e2e/`, owned by lane A only. Specs are numbered by module (`01_auth`, `02_nav_roles`, `03_stock`, `04_finance`, `05_supply`, `06_tickets`, `07_pipeline`, `08_campaign`, `09_festival`, `10_analytics`, `11_responsive`). Feature-lane agents do **not** write Playwright specs; they file an "e2e request" line in `planning/blockers-A.md` (append-only, one file per lane, so nobody collides).
- **Performance assertions:** every dashboard/list view test wraps its call in `assertNumQueries(≤ 15)`; every `/api/dashboard/*.json` test asserts `assertLess(elapsed, 2.0)` on `--scale minimal` (NFR 2.3/2.4/2.2-ack).
- **Verification commands** (used in every WP row below):
  - `python manage.py test <app> -v 2` — app suite
  - `python manage.py test` — whole suite
  - `python scripts/verify.sh` — `check` + fresh `migrate` + `seed_demo --scale minimal` + `makemigrations --check --dry-run` + full tests + `css-check.sh`
  - `python scripts/run.sh` — starts `runserver 127.0.0.1:8000` **and** `runworker` (two processes, per 01 §2.5)
  - Playwright: run the **webapp-testing** skill against `http://127.0.0.1:8000` with `npx playwright test e2e/tests/<NN>_<name>.spec.ts` (config sets `webServer` to `scripts/run.sh`).

### 2.8 Agent-session rules (put these in the prompt)

1. Scope is the file list. Need another file? Append one line to `planning/blockers-<lane>.md` and stop; do not edit it.
2. Stub-first: if your page needs data from a not-yet-built module, call its `services.py` function and let the template render the `.empty-state` component. Never fake a model.
3. No new dependencies. No `alert()`/`confirm()` (02 §4.8). No CDN links. No JS framework.
4. PRG everywhere; disable buttons after submit; every list page ships search + ≤4 filter chips + "Export CSV" (02 §4.2).
5. Money through `{{ value|taka }}`, dates through `{{ value|dmy }}`. Never format in the view.
6. Session size check: if the work is drifting past ~1 file group or ~400 added lines, stop, commit, and hand the remainder to the next wave as a new WP.

---

## 3. Wave plan

Lanes (from 01 §3 ownership, extended): **A** = platform (`config`, `core`, `accounts`, `dashboard`, `e2e`, `app.css`/`components.css`) · **B** = `inventory`, `supplychain` · **C** = `finance`, `sales` · **D** = `support`, `automation`.
**MR** = the single migration runner for that wave (§2.3) — named even in waves that should need no schema change, so that "who may run `makemigrations`" always has exactly one answer.

### M0 — Scaffold (Phase 1, weeks 1–2)

**WP-0.1 · Repo + Django skeleton** — Lane A (MR) · Wave **W1** · depends: none
- Goal: `git init`, project + all 10 apps, settings per 01 §2.3/§2.4, all routes pre-wired as stubs, all `urls.py` includes per the URL split contract.
- Files: `.gitignore` `.env.example` `README.md` `requirements*.txt` `manage.py` `config/**` `<app>/__init__.py|apps.py|admin.py|models.py|urls.py|urls_<feature>.py|views_<feature>.py|services.py|api.py|tests/__init__.py` for all 10 apps · `templates/base.html` placeholder · `backups/.gitkeep`
- Acceptance: (1) `git log --oneline` shows ≥2 commits and `main` exists; (2) `manage.py check` → 0 issues; (3) `manage.py migrate` on a fresh DB succeeds; (4) every URL prefix in 01 §6 returns 200/302 from a stub view; (5) `AUTH_USER_MODEL == "accounts.User"`; (6) `db.sqlite3` is untracked (`git status` clean after `migrate`).
- Verify: `python scripts/verify.sh` · `git status --porcelain`
- Note: this is the only wave with 1 package — everything else depends on it.

**WP-0.2 · Tokens + base layout** — Lane A · Wave **W2** · depends: 0.1
- Goal: `app.css` sections 1–4 (tokens 02 §3.2/3.4/3.5, reset, base type, layout: 256 px sidebar ≥1024, drawer 768–1023, bottom nav 5 slots <768, topbar 64 px, ~25-class utility layer) + `base.html` with the block contract + nav partials + `core/context_processors.py`.
- Files: `static/css/app.css` `templates/base.html` `templates/partials/_nav.html` `_topbar.html` `_bottom_nav.html` `_messages.html` `core/context_processors.py` `core/nav.py` (empty registry)
- Acceptance: (1) base renders at 375/768/1024/1280 with no horizontal scroll; (2) no hex value outside the `:root` token block; (3) all 7 blocks present; (4) tap targets ≥44 px on nav rows; (5) `css-check.sh` green.
- Verify: `bash scripts/css-check.sh` · `npx playwright test e2e/tests/00_layout.spec.ts`

**WP-0.3 · 12-component library** — Lane D · Wave **W2** · depends: 0.1 (block contract)
- Goal: `components.css` + one partial per component in 02 §4 + `core/templatetags/ui.py` (`taka`, `dmy`, `badge_class`, `dot_label`) + living styleguide page.
- Files: `static/css/components.css` `templates/styleguide.html` `templates/partials/_stat_card.html` `_table.html` `_field.html` `_badge.html` `_chart_card.html` `_empty.html` `_toast.html` `_modal.html` `_thread.html` `_pipeline.html` `_campaign_scheduler.html` `_festival_calendar.html` `_filters.html` `_pagination.html` `_skeleton_chart.html` `core/templatetags/ui.py` `core/views.py` (styleguide route)
- Acceptance: (1) styleguide lists all 12 components with enum→badge mapping per 02 §3.3; (2) `taka(Decimal("12500")) == "৳ 12,500.00"`, `dmy` → `DD/MM/YYYY` (unit-tested); (3) `.table` reflows to cards <768 px with `data-label`; (4) every badge has dot + text; (5) no `alert()`/`confirm()` anywhere.
- Verify: `python manage.py test core` · `npx playwright test e2e/tests/00_styleguide.spec.ts`

**WP-0.5 · Test + e2e harness** — Lane A · Wave **W2** · depends: 0.1
- Goal: runnable verification scripts, Playwright scaffold with role-login helper, smoke test, `scripts/run.sh` two-process launch.
- Files: `scripts/verify.sh` `scripts/test.sh` `scripts/run.sh` `scripts/css-check.sh` `e2e/package.json` `e2e/playwright.config.ts` `e2e/helpers.ts` `e2e/tests/00_scaffold.spec.ts` `core/tests/test_smoke.py` `core/tests/base.py`
- Acceptance: (1) `scripts/verify.sh` exits 0 end-to-end; (2) `e2e/helpers.ts::loginAs(role)` logs in for all 5 roles; (3) scaffold spec loads `/`, asserts sidebar visible ≥1280 and bottom nav <768; (4) `run.sh` starts both server and worker and prints both PIDs.
- Verify: `bash scripts/verify.sh` · `npx playwright test`

**WP-0.6 · Demo-data contract** — Lane C · Wave **W2** · depends: 0.1
- Goal: write the data spec before any seeding exists, so feature lanes generate compatible rows.
- Files: `planning/04-demo-data-spec.md` `data/csv/stock.csv` `suppliers.csv` `customers.csv` `ledger.csv` `pipeline.csv` (headers + 3 sample rows) `core/management/commands/seed_demo.py` (skeleton, `--reset/--scale` flags, no-op body)
- Acceptance: (1) CSV headers match 01 §4 field names exactly; (2) spec §content lists volumes, BD vendor/product names, festival dates (see §4 here); (3) `manage.py seed_demo --scale minimal` exits 0 and prints a plan; (4) spec states the deterministic seed constant.
- Verify: `python manage.py seed_demo --scale minimal --dry-run`

**WP-0.4 · Vanilla JS + Chart.js vendor** — Lane D · Wave **W3** · depends: 0.2, 0.3
- Goal: `app.js` implementing 02 §6 (nav drawer, dropdown, toast, stat count-up, skeleton fill via `fetch`, modal/sheet with focus trap + Esc + scroll lock, badge cross-fade swap, 5 s poll helper, `prefers-reduced-motion` guard) + vendored Chart.js + chart init wrapper.
- Files: `static/js/app.js` `static/vendor/chart.umd.min.js` `static/js/charts.js` `templates/styleguide.html` *(edit: JS hooks only)*
- Acceptance: (1) `wc -l static/js/app.js` ≤ 320; (2) zero network requests to CDNs (offline test: block external hosts, all pages still render); (3) with `prefers-reduced-motion: reduce`, count-up/skeleton/poll animations are off; (4) chart wrapper honours fixed heights + `maintainAspectRatio:false` + a11y table fallback; (5) no console errors on the styleguide.
- Verify: `npx playwright test e2e/tests/00_styleguide.spec.ts --project=chromium` (asserts console error count 0)

**WP-0.7 · Auth skeleton + user model** — Lane A (MR) · Wave **W3** · depends: 0.1, 0.2
- Goal: `accounts.User` per 01 §4.1 (email USERNAME_FIELD, name, phone, role, `customer` FK as string ref), `Role` enum, `core/mixins.py::RoleRequiredMixin`, admin, `accounts/urls_auth.py` login/logout stub templates, `0001_initial`.
- Files: `accounts/models.py` `accounts/admin.py` `accounts/migrations/0001_initial.py` `accounts/urls_auth.py` `accounts/views_auth.py` `accounts/forms.py` `core/mixins.py` `templates/accounts/login.html` `config/settings.py` *(auth/password validators)* `config/urls.py` *(edit: login routes only)*
- Acceptance: (1) `migrate` clean; (2) `Role` has exactly `MANAGER, HR_FINANCE, SUPPORT, MARKETING, CUSTOMER`; (3) `RoleRequiredMixin(allowed_roles=[...])` returns 403 for a wrong role and redirects anonymous to `/login/?next=`; (4) login page uses `.field` + 48 px inputs and works with `email` not username; (5) password validators enforced (rejects <10 chars).
- Verify: `python manage.py test accounts core`

### M1 — Accounts, roles, nav, dashboard shell, schema freeze (Phase 2, week 3)

**WP-1.1 · Full auth flows** — Lane A · Wave **W4** · depends: 0.7
- Goal: login/logout, password reset, profile/settings (G4), customer signup-or-admin-created decision implemented as 01 §4.1 (admin-created + reset link; self-signup flagged optional), session hardening.
- Files: `accounts/views_auth.py` `accounts/forms.py` `accounts/urls_auth.py` `accounts/services.py` `templates/accounts/*` `core/tests/test_auth.py`
- Acceptance: (1) login → correct role landing; (2) `?next=` honoured, open-redirect rejected; (3) logout kills session; (4) password reset email → console backend works offline; (5) profile edit persists name/phone; (6) ≥8 auth tests green.
- Verify: `python manage.py test accounts` · `npx playwright test e2e/tests/01_auth.spec.ts`

**WP-1.2 · ERP models** — Lane B (MR) · Wave **W4** · depends: 0.1
- Goal: `inventory` + `supplychain` schema exactly per 01 §4.2/4.3, admin, model tests. No views.
- Files: `inventory/models.py` `inventory/admin.py` `inventory/migrations/*` `inventory/tests/test_models.py` · `supplychain/models.py` `supplychain/admin.py` `supplychain/migrations/*` `supplychain/tests/test_models.py`
- Acceptance: (1) `StockStatus`/`OrderStatus`/`OrderKind`/`SupplierKind` values match 01 verbatim; (2) `StockItem.set_status()` recomputes on quantity change (tested for 0/reorder/above); (3) `SupplyOrder.reference` unique, format `IMP-2026-014`; (4) `SupplyOrderItem` total sums; (5) `makemigrations --check` clean; (6) admin list displays + filters configured.
- Verify: `python manage.py test inventory supplychain`

**WP-1.3 · Money + pipeline models** — Lane C (co-MR, own apps only) · Wave **W4** · depends: 0.1
- Goal: `finance` (LedgerEntry, Payable, Receivable, Invoice, InvoiceLine, Employee, PayrollRun, Budget) + `sales` (SalesOpportunity, StageEvent) per 01 §4.4/4.6.
- Files: `finance/models.py` `finance/admin.py` `finance/migrations/*` `finance/tests/test_models.py` · `sales/models.py` `sales/admin.py` `sales/migrations/*` `sales/tests/test_models.py`
- Acceptance: (1) `FinanceType` inflow/outflow split documented and tested; (2) `Payable.mark_paid()` / `Receivable.aging_days()` signatures exist (logic lands W5); (3) `PayrollRun` `unique_together(employee, month, year)`; (4) `Invoice.total == subtotal + tax`; (5) `SalesStage` values match 01; (6) no bare `makemigrations` used.
- Verify: `python manage.py test finance sales`

**WP-1.4 · CRM models** — Lane D (co-MR, own apps only) · Wave **W4** · depends: 0.1
- Goal: `support` (Customer, Ticket, TicketMessage) + `automation` (FestivalEvent, Campaign, AutomationRule, NotificationJob, RecipientLog) per 01 §4.5/4.7.
- Files: `support/models.py` `support/admin.py` `support/migrations/*` `support/tests/test_models.py` · `automation/models.py` `automation/admin.py` `automation/migrations/*` `automation/tests/test_models.py`
- Acceptance: (1) `TicketSource` = `WHATSAPP, MESSENGER, EMAIL, PHONE, PORTAL`; (2) `Ticket.created_by=None` means external intake (tested); (3) `Campaign.segment` is JSONField with a documented shape; (4) `NotificationJob.status` transitions are a closed set; (5) `FestivalEvent.remind_before_days` default 21; (6) `accounts.User.customer` FK resolves (string ref from 0.7).
- Verify: `python manage.py test support automation`

**WP-1.5 · Role-based nav + route gating** — Lane A · Wave **W5** · depends: 1.1, 0.2
- Goal: `core/nav.py::NAV_ITEMS` keyed by role implementing 02 §2.4 exactly; sidebar/drawer/bottom-nav render role-filtered server-side (hidden ≠ disabled); global search jump-to-record stub.
- Files: `core/nav.py` `templates/partials/_nav.html` `_bottom_nav.html` `_topbar.html` `core/views.py` `core/tests/test_nav.py`
- Acceptance: (1) each role sees ≤7 sidebar groups and ≤5 mobile bottom items; (2) CUSTOMER sees only portal links; (3) direct URL to a forbidden page → 403, not a hidden-link-only defence; (4) nav snapshot tests for all 5 roles; (5) active item uses `--accent-soft` + teal left bar.
- Verify: `python manage.py test core` · `npx playwright test e2e/tests/02_nav_roles.spec.ts`

**WP-1.6 · Dashboard shell** — Lane D · Wave **W5** · depends: 1.1, 0.3
- Goal: role dispatch home (G3) rendering the 5 widget grids from 02 §7 with `.stat-card`, `.chart-card`, `.skeleton` placeholders; `/_poll/` badge endpoint stub; every widget has a click-through target.
- Files: `dashboard/views.py` `dashboard/urls.py` `dashboard/services.py` `templates/dashboard/*` `templates/dashboard/widgets/*` `dashboard/tests/test_shell.py`
- Acceptance: (1) 5 distinct layouts by role; (2) `<2 s` first paint with empty data; (3) mobile stacks in 02 §7 order, stat cards 2-up not 4-up; (4) skeletons swap to content on fetch; (5) `assertNumQueries ≤ 15` for each role home.
- Verify: `python manage.py test dashboard` · `npx playwright test e2e/tests/02_nav_roles.spec.ts -g dashboard`

**WP-1.7 · ERP services** — Lane B · Wave **W5** · depends: 1.2
- Goal: `inventory/services.py` (`update_stock`, `check_availability`, `reorder_candidates`) and `supplychain/services.py` (`receive_order`, `track_incoming`, `track_pending`, `track_area_order`) — the whole ERP business rule layer, status-guarded and idempotent.
- Files: `inventory/services.py` `inventory/tests/test_services.py` `supplychain/services.py` `supplychain/tests/test_services.py`
- Acceptance: (1) `receive_order()` twice → stock increments once (idempotency test); (2) `receive_order()` writes `StockMovement` + one `PURCHASE_PAYMENT` LedgerEntry in one transaction; (3) `track_*` return correct querysets against seeded rows; (4) no view code involved; (5) ≥12 tests green.
- Verify: `python manage.py test inventory supplychain`

**WP-1.8 · Money + CRM services** — Lane C · Wave **W5** · depends: 1.3
- Goal: `finance/services.py` (`post_ledger`, `mark_paid`, `record_receipt`, `issue_invoice` → creates Receivable, `process_payroll_run`, `budget_spent`) and `sales/services.py` (`update_stage`, `follow_up`, `create_draft_invoice_from_won`).
- Files: `finance/services.py` `finance/tests/test_services.py` `sales/services.py` `sales/tests/test_services.py`
- Acceptance: (1) `issue_invoice()` creates exactly one Receivable and is blocked on a PAID invoice; (2) `mark_paid()` creates the matching LedgerEntry and flips status to `PAID`; (3) `process_payroll_run()` creates one `PAYROLL` entry, `net == gross - deduction`; (4) `update_stage()` writes a `StageEvent` and is a no-op on the same stage; (5) all money math uses `Decimal`, tested with `.01`.
- Verify: `python manage.py test finance sales`

**WP-1.9 · Auth/nav e2e + seed users** — Lane A · Wave **W6** · depends: 1.5, 1.6, 0.6
- Goal: the first two Playwright specs, and `seed_demo` creating the 5 role users + reference fixtures so every later agent can log in.
- Files: `e2e/tests/01_auth.spec.ts` `e2e/tests/02_nav_roles.spec.ts` `core/management/commands/seed_demo.py` `accounts/fixtures/users.json` `support/fixtures/customers_small.json` `automation/fixtures/festivals.json`
- Acceptance: (1) specs pass for all 5 roles; (2) `seed_demo --reset` is idempotent and <10 s; (3) festival fixture covers the BD calendar in §4; (4) passwords are `Demo12345!` for every seeded user (documented in README for the demo).
- Verify: `python manage.py seed_demo --reset --scale minimal` · `npx playwright test e2e/tests/01_auth.spec.ts e2e/tests/02_nav_roles.spec.ts`

**WP-1.10 · M1 gate: role matrix + empty-state pass** — Lane D · Wave **W6** · depends: 1.5, 1.6, 1.7, 1.8
- Goal: per-app `test_roles.py` asserting the 01 §5 / 02 §2.4 matrix on every real route, and every list page rendering `.empty-state` with a primary action instead of a blank table.
- Files: `accounts/tests/test_roles.py` `inventory/tests/test_roles.py` `supplychain/tests/test_roles.py` `finance/tests/test_roles.py` `sales/tests/test_roles.py` `support/tests/test_roles.py` `automation/tests/test_roles.py` `dashboard/tests/test_roles.py` `core/tests/test_routes.py`
- Acceptance: (1) matrix test enumerates all routes in 01 §6 and asserts allow/deny per role — 0 untested routes; (2) every list page returns 200 with zero data rows; (3) `scripts/verify.sh` fully green; (4) tag `m1`.
- Verify: `python scripts/verify.sh` · `python manage.py test`

### M2 — ERP (Phase 3, weeks 4–5)

**WP-2.1 · Inventory screens** — Lane B · Wave **W7** · depends: 1.6, 1.7
- Goal: M1/M2/M3 stock list + detail + adjust + movements history; search, `StockStatus`/location/import-vs-local filters, low-stock amber left-border, CSV export, printable stock report.
- Files: `inventory/views_stock.py` `inventory/urls_stock.py` `inventory/forms.py` `inventory/api.py` `templates/inventory/*` `static/css/apps/inventory.css` `inventory/tests/test_views.py`
- Acceptance: (1) filters compose (status + location) and are reflected in the export CSV; (2) adjust posts through `update_stock()` (never writes the field directly) and shows a toast; (3) low-stock rows highlight amber with dot+text badge; (4) `assertNumQueries ≤ 15` on the list with 50 rows (select_related/prefetch proven); (5) 403 for SUPPORT/MARKETING.
- Verify: `python manage.py test inventory` · `npx playwright test e2e/tests/03_stock.spec.ts`

**WP-2.2 · Ledger, budgets, cash-flow** — Lane C · Wave **W7** · depends: 1.3, 1.8
- Goal: H2/H3/H4 — ledger list + new entry + `FinanceType` filter, budget CRUD with budget-vs-actual bars, cash-flow page (inflow/outflow series + monthly table).
- Files: `finance/views_ledger.py` `finance/urls_ledger.py` `finance/forms.py` `finance/api.py` `templates/finance/ledger*` `templates/finance/budget*` `templates/finance/cashflow*` `static/css/apps/finance.css` `finance/tests/test_ledger.py`
- Acceptance: (1) ledger totals equal `sum(inflow) - sum(outflow)` (property test); (2) new entry form is the only write path and calls `post_ledger()`; (3) budget bar shows spent vs amount and flags overruns; (4) cash-flow chart data comes from `/api/dashboard/cashflow.json` <2 s; (5) HR_FINANCE + MANAGER only.
- Verify: `python manage.py test finance` · `npx playwright test e2e/tests/04_finance.spec.ts`

**WP-2.3 · CSV import engine (core)** — Lane D · Wave **W7** · depends: 0.6, 0.3
- Goal: G5 — reusable upload → parse → **dry-run row-by-row validation** → confirm → single-transaction commit, with duplicate matching by SKU/email and UTF-8-safe writer (01 §2.9). Ships the generic screen; per-module wiring is W13.
- Files: `core/csvio.py` `core/views_import.py` `core/urls_import.py` `templates/core/import*.html` `core/tests/test_csvio.py`
- Acceptance: (1) a CSV with 2 bad rows reports the exact row+column errors and commits only valid rows on confirm; (2) cancel commits nothing; (3) 1 000-row import finishes <2 s; (4) Bengali/UTF-8 names round-trip; (5) MANAGER/HR_FINANCE only.
- Verify: `python manage.py test core`

**WP-2.4 · ERP responsive + e2e (lane A QA sweep)** — Lane A · Wave **W7** · depends: 2.1, 2.2
- Goal: write `03_stock` + `04_finance` specs; audit table→card reflow and touch targets on the new ERP pages; fix CSS gaps in `components.css`.
- Files: `e2e/tests/03_stock.spec.ts` `e2e/tests/04_finance.spec.ts` `static/css/components.css` `static/css/app.css` `e2e/tests/11_responsive.spec.ts`
- Acceptance: (1) specs cover create→filter→export→adjust happy paths; (2) at 375 px every ERP table is a card list with ≤5 fields and no horizontal scroll; (3) all tap targets ≥44 px; (4) `css-check.sh` green.
- Verify: `npx playwright test --project=mobile` · `bash scripts/css-check.sh`

**WP-2.5 · Suppliers + supply orders + receive** — Lane B · Wave **W8** · depends: 1.7, 2.1
- Goal: M5/M6/M7 — supplier CRUD, `SupplyOrder` with `SupplyOrderItem` formset, two tracks (International imports · Local vendor pending), status transitions, `receive_order()` button, `/supply/orders/new/` prefill from the import list.
- Files: `supplychain/views_orders.py` `supplychain/urls_orders.py` `supplychain/views_suppliers.py` `supplychain/urls_suppliers.py` `supplychain/forms.py` `templates/supplychain/*` `static/css/apps/supplychain.css` `supplychain/tests/test_orders.py`
- Acceptance: (1) status dropdown only offers legal transitions; (2) `DELIVERED` triggers stock + ledger and the button is then disabled (idempotent); (3) order total = sum of line totals; (4) tabs "International imports / Local vendor pending" filter on `OrderKind`; (5) double-submit cannot double-receive.
- Verify: `python manage.py test supplychain` · `npx playwright test e2e/tests/05_supply.spec.ts`

**WP-2.6 · Payables / receivables / aging** — Lane C · Wave **W8** · depends: 1.8, 2.2
- Goal: H5/H6 — aging buckets 0–30/31–60/61–90/90+, overdue red flags, record-payment modal (desktop) / bottom sheet (mobile), "Send reminder" action.
- Files: `finance/views_aging.py` `finance/urls_aging.py` `templates/finance/aging/*` `finance/tests/test_aging.py` `static/css/apps/finance.css`
- Acceptance: (1) bucket counts sum to the open-item total; (2) `mark_paid()` from the drawer updates row + badge + toast without full reload; (3) OVERDUE rows carry red dot+text and a 4 px red left-border; (4) donut data served by an endpoint <2 s; (5) SUPPORT/MARKETING/CUSTOMER → 403.
- Verify: `python manage.py test finance` · `npx playwright test e2e/tests/04_finance.spec.ts -g aging`

**WP-2.7 · Invoices + print** — Lane D · Wave **W8** · depends: 1.8, 2.2
- Goal: H7/H8/H9 — invoice list, line-item create form with live total, send/void, A4 print-ready detail with print CSS (01 §2.10), auto-creates Receivable on issue.
- Files: `finance/views_invoice.py` `finance/urls_invoice.py` `finance/forms_invoice.py` `templates/finance/invoice/*` `templates/finance/invoice_print.html` `finance/tests/test_invoice.py`
- Acceptance: (1) issue → exactly one Receivable; (2) print page renders on one A4 sheet, `@media print` hides nav/toast; (3) `GET /finance/invoices/<id>/print/` <2 s; (4) VOID cannot be re-issued; (5) line totals and tax use `Decimal` (tested).
- Collision note: `finance/forms.py` and `static/css/apps/finance.css` are owned by **2.6** in this wave, so 2.7 uses `forms_invoice.py` and adds invoice styles to `static/css/apps/invoice.css`. Convention: one `views_/urls_/forms_` cluster per feature module (§2.2).
- Verify: `python manage.py test finance` · `npx playwright test e2e/tests/04_finance.spec.ts -g invoice`

**WP-2.8 · ERP dashboard data + API** — Lane A · Wave **W8** · depends: 1.6, 2.1, 2.5, 2.6
- Goal: real aggregates behind the Manager/HR widgets: `/api/dashboard/summary.json`, `stock.json`, `incoming.json`, `cashflow.json` with 3 s server cache and ≤2 queries per card (01 §4.8).
- Files: `dashboard/api.py` `dashboard/services.py` `dashboard/urls_api.py` `templates/dashboard/widgets/*` `dashboard/tests/test_api.py`
- Acceptance: (1) each endpoint <2 s on `--scale minimal` (timed test); (2) `assertNumQueries ≤ 2` per card; (3) KPI tiles click through to the filtered list page; (4) numbers match a direct ORM query computed in the test; (5) anonymous → 403/redirect.
- Verify: `python manage.py test dashboard`

**WP-2.9 · Supply-chain monitor** — Lane B · Wave **W9** · depends: 2.5, 2.8
- Goal: M8 + H10 — status board of all in-transit shipments (auto-refresh ≤5 s via poll helper), `?track=incoming|pending|area&region=` views, HR data-entry update screen (FR 1.3, NFR 2.5).
- Files: `supplychain/views_monitor.py` `supplychain/urls_monitor.py` `templates/supplychain/monitor*` `supplychain/tests/test_monitor.py`
- Acceptance: (1) monitor shows IN_TRANSIT + AT_CUSTOMS orders and refreshes within one 5 s poll after a status change; (2) region filter (Dhaka/CTG/Sylhet) works; (3) HR_FINANCE can update status, MARKETING cannot; (4) page is usable at 375 px as a card list; (5) no `setInterval` leak (single helper from `app.js`).
- Verify: `python manage.py test supplychain` · `npx playwright test e2e/tests/05_supply.spec.ts -g monitor`

**WP-2.10 · Payroll + employees** — Lane C · Wave **W9** · depends: 1.8, 2.2
- Goal: H1 — employee CRUD, payroll grid with this-month stats, "Run payroll" (bulk create Draft runs), process → LedgerEntry, print payslip HTML.
- Files: `finance/views_payroll.py` `finance/urls_payroll.py` `finance/forms_payroll.py` `templates/finance/payroll*` `finance/tests/test_payroll.py`
- Acceptance: (1) `unique_together` blocks duplicate month runs (form error, not 500); (2) running payroll for 20 employees returns <2 s and creates 20 Draft rows in one transaction; (3) `process()` writes one PAYROLL entry per run; (4) MANAGER/HR_FINANCE only; (5) paid/pending stat cards correct.
- Verify: `python manage.py test finance`

**WP-2.11 · Needs-import list + stock report** — Lane D · Wave **W9** · depends: 1.7, 2.1
- Goal: M4 (FR 1.2) — generated list of products needing import with per-row "Create order" prefill link, plus printable stock report (FR 1.1) and movement history page.
- Files: `inventory/views_reports.py` `inventory/urls_reports.py` `templates/inventory/report*` `templates/inventory/movement*` `inventory/tests/test_reports.py`
- Acceptance: (1) list = `quantity <= reorder_level` minus orders already PLACED/IN_TRANSIT (tested with both cases); (2) "Create order" deep-links `supply/orders/new/?items=<ids>` and the prefill works; (3) stock report prints one page per location; (4) CSV export matches the on-screen rows.
- Verify: `python manage.py test inventory`

**WP-2.12 · M2 gate: ERP e2e + money-trail test** — Lane A · Wave **W9** · depends: 2.5–2.11
- Goal: `05_supply` spec + the single end-to-end **money-trail test** that is the ERP demo story, plus bug burn-down.
- Files: `e2e/tests/05_supply.spec.ts` `core/tests/test_money_trail.py` `planning/blockers-A.md` *(append)*
- Acceptance: (1) one Django test walks: low stock → import order → receive → payable → pay → invoice → receivable → receive payment, asserting the ledger balances to the exact BDT amount; (2) Playwright runs the same path in the browser; (3) `scripts/verify.sh` green; (4) tag `m2`.
- Verify: `python manage.py test core.tests.test_money_trail` · `npx playwright test e2e/tests/05_supply.spec.ts`

### M3 — CRM (Phase 4, weeks 6–7)

**WP-3.1 · Ticket create / reply / assign / templates** — Lane D · Wave **W10** · depends: 1.4, 1.8
- Goal: S2/S3/S5 — thread view with `.thread`, staff reply, internal notes, status change, assignment, canned complaint-update templates (FR 3.1), staff-creates-ticket-for-customer.
- Files: `support/views_tickets.py` `support/urls_tickets.py` `support/forms.py` `templates/support/ticket_*` `static/css/apps/support.css` `support/tests/test_tickets.py`
- Acceptance: (1) reply appends `TicketMessage` and moves `NEW → OPEN → IN_PROGRESS`; (2) internal note is invisible to CUSTOMER role (tested); (3) template chip inserts text in one tap; (4) assignee list is limited to `role=SUPPORT`; (5) a CUSTOMER cannot reach another customer's ticket (IDOR test).
- Verify: `python manage.py test support` · `npx playwright test e2e/tests/06_tickets.spec.ts`

**WP-3.2 · Sales pipeline** — Lane C · Wave **W10** · depends: 1.3, 1.8
- Goal: K3/K4 — `.pipeline` kanban (desktop) / stage-chip list (mobile), stage stepper via dropdown (no drag-and-drop, 02 §4.10), deal detail, follow-up log, WON → "Create draft invoice".
- Files: `sales/views_pipeline.py` `sales/urls_pipeline.py` `sales/forms.py` `templates/sales/*` `static/css/apps/sales.css` `sales/tests/test_pipeline.py`
- Acceptance: (1) stage change writes `StageEvent` and re-renders the column with a toast; (2) column totals per stage are correct; (3) WON → draft invoice created via `finance.services` (no direct model write); (4) overdue expected-close dates render red; (5) MANAGER/MARKETING only.
- Verify: `python manage.py test sales`

**WP-3.3 · Simulated intake webhook** — Lane B · Wave **W10** · depends: 1.4, 0.7
- Goal: 01 §2.7 — `POST /support/webhook/whatsapp/` (+ `/messenger/`) gated by `X-Ingest-Token`, creates `Ticket(source=WHATSAPP)`, idempotent by `external_id`; `/support/simulate/` demo form.
- Files: `support/views_ingest.py` `support/urls_ingest.py` `support/services_intake.py` `templates/support/simulate.html` `support/tests/test_ingest.py`
- Acceptance: (1) valid token + body → 201 and a ticket appears in the queue; (2) missing/bad token → 401; (3) same `external_id` twice → one ticket; (4) unknown `customer_phone` auto-creates a `Customer` (documented behaviour, tested); (5) CSRF-exempt but token-verified, asserted in test.
- Verify: `python manage.py test support.tests.test_ingest`

**WP-3.4 · CRM e2e + polling spec** — Lane A · Wave **W10** · depends: 3.1, 3.3
- Goal: `06_tickets` spec including the **live demo moment**: post a simulated WhatsApp message, assert it appears in the inbox within one poll cycle.
- Files: `e2e/tests/06_tickets.spec.ts` `e2e/helpers.ts` *(edit)* `static/js/app.js` *(edit: poll helper fix only)*
- Acceptance: (1) spec asserts appearance ≤6 s after the webhook POST; (2) reply → status badge cross-fade + toast; (3) CUSTOMER sees only own tickets; (4) no console errors; (5) `app.js` still ≤320 lines.
- Verify: `npx playwright test e2e/tests/06_tickets.spec.ts`

**WP-3.5 · Unified inbox + SLA + poll endpoint** — Lane D · Wave **W11** · depends: 3.1, 3.4
- Goal: S1 — master inbox with source badges/filter chips, oldest-first default, `GET /support/poll.json` (counts by status + latest ids, 3 s cache), SLA aging, resolved-today and first-response stats.
- Files: `support/views_inbox.py` `support/urls_inbox.py` `support/api.py` `templates/support/inbox.html` `support/tests/test_inbox.py`
- Acceptance: (1) poll endpoint <100 ms on demo scale and returns counts matching the DB; (2) source strip counts are clickable → filtered inbox; (3) oldest-unanswered card deep-links to the thread (1 click, 02 §2.3); (4) `assertNumQueries ≤ 15` on the inbox; (5) MARKETING/CUSTOMER blocked.
- Verify: `python manage.py test support` · `npx playwright test e2e/tests/06_tickets.spec.ts -g inbox`

**WP-3.6 · Customer 360 + loyal customers** — Lane C · Wave **W11** · depends: 1.4, 1.8, 3.2
- Goal: M12/K2/S4 — customer directory, 360 profile (purchase history from Invoices, open tickets, deals), loyal-customer ranked list (FR 4.1: ≥3 won deals or value threshold), segment CSV export.
- Files: `support/views_customers.py` `support/urls_customers.py` `sales/views_analytics.py` `sales/urls_analytics.py` `templates/support/customer*` `templates/sales/loyal*` `sales/tests/test_loyalty.py`
- Acceptance: (1) loyalty rule is a single tested function, threshold configurable; (2) 360 page shows invoices + tickets + deals with ≤2 queries each block; (3) "Create ticket for" pre-fills the ticket form; (4) exported segment CSV re-imports cleanly (round-trip test); (5) HR_FINANCE gets read-only.
- Verify: `python manage.py test support sales`

**WP-3.7 · Campaign builder + queue** — Lane B · Wave **W11** · depends: 1.4, 1.8
- Goal: K5/K6/K8 — 4-step builder (Audience → Channel → Message → Schedule) as one page of cards, `.campaign-scheduler` quick chips ("Tomorrow 10 AM", "Friday after Jummah 2 PM"), `{name}` placeholder preview, segment preview JSON, **"Send now" → `queue_campaign()`** (the one-click demo, never cut).
- Files: `automation/views_campaigns.py` `automation/urls_campaigns.py` `automation/forms.py` `automation/api.py` `templates/automation/campaign*` `static/css/apps/automation.css` `automation/tests/test_campaigns.py`
- Acceptance: (1) "Send now" returns <2 s and creates `PENDING` job + recipient snapshot rows in one transaction; (2) segment preview count equals the queued recipient count; (3) SMS counter shows 160-char segments; (4) DRAFT/SCHEDULED/QUEUED/SENT badges; (5) MANAGER/MARKETING only.
- Verify: `python manage.py test automation` · `npx playwright test e2e/tests/08_campaign.spec.ts`

**WP-3.8 · runworker + email/SMS backends** — Lane A · Wave **W11** · depends: 3.7
- Goal: `manage.py runworker` (~60 lines per 01 §2.5): claim PENDING → RUNNING → batch send → DONE/FAILED + error text; Gmail SMTP app-password config; **SMS simulated** to console/DB; job progress page K9.
- Files: `core/management/commands/runworker.py` `automation/services_send.py` `automation/views_jobs.py` `automation/urls_jobs.py` `templates/automation/job*.html` `config/settings.py` *(email block)* `automation/tests/test_worker.py`
- Acceptance: (1) 20-contact campaign reaches DONE with `sent`/`failed` counters correct; (2) a forced failure records `error` text and leaves the job FAILED, not stuck RUNNING; (3) worker claims are atomic (two workers, one job — tested); (4) SMS path logs to DB + console with an explicit "SIMULATED" marker; (5) progress page updates on poll.
- Verify: `python manage.py test automation core`

**WP-3.9 · Festival calendar + suggest campaign** — Lane B · Wave **W12** · depends: 3.7, 0.6
- Goal: K7 + FR 4.1/5.1 — `.festival-calendar` month grid + upcoming list with countdowns, FestivalEvent CRUD, "Create campaign" → builder pre-filled with festival name and date window, dashboard "next festival" banner.
- Files: `automation/views_festivals.py` `automation/urls_festivals.py` `automation/services_festival.py` `templates/automation/festival*` `automation/fixtures/festivals.json` *(edit)* `automation/tests/test_festivals.py`
- Acceptance: (1) countdown math correct for a fixed date (tested, no `today()` drift); (2) prefill carries `festival`, `subject`, `body_template` greeting tag, and `scheduled_at = date - 7d`; (3) BD calendar fixture from §4 present and displayed; (4) mobile shows agenda list only; (5) `remind_before_days` surfaces the event in the dashboard banner.
- Verify: `python manage.py test automation` · `npx playwright test e2e/tests/09_festival.spec.ts`

**WP-3.10 · Automation rules + festival trigger** — Lane C · Wave **W12** · depends: 3.8, 3.9
- Goal: K10 — `AutomationRule` CRUD + `isActive` toggle + "Run now", `festival_soon` rule auto-creating a QUEUED campaign inside the worker's nightly pass (01 §4.7).
- Files: `automation/views_rules.py` `automation/urls_rules.py` `automation/services_rules.py` `templates/automation/rule*` `automation/tests/test_rules.py`
- Acceptance: (1) toggling off stops the next run (tested); (2) `festival_soon` creates at most one campaign per festival per day (idempotency); (3) "Run now" enqueues and redirects to the job page; (4) rule JSON shape documented + validated in the form; (5) if this WP is cut, manual one-click send still works (asserted by 3.7's tests).
- Verify: `python manage.py test automation`

**WP-3.11 · Customer portal** — Lane D · Wave **W12** · depends: 3.1, 1.5
- Goal: C1–C5 — portal home, my tickets, create ticket, thread view, offers page; all querysets filtered by `request.user.customer`, never by URL id (01 §5).
- Files: `support/views_portal.py` `support/urls_portal.py` `templates/support/portal/*` `accounts/views_portal.py` `support/tests/test_portal.py`
- Acceptance: (1) CUSTOMER sees only own tickets and own invoices; (2) cross-customer ID attempts → 404/403 (tested for every portal route); (3) portal nav is the 5-slot bottom bar with ≤5 items; (4) staff-created ticket for a customer appears in that customer's list; (5) offers page lists SENT campaigns for that segment.
- Verify: `python manage.py test support tests.test_portal` · `npx playwright test e2e/tests/06_tickets.spec.ts -g portal`

**WP-3.12 · M3 gate: CRM e2e + bug burn-down** — Lane A · Wave **W12** · depends: 3.5–3.11
- Goal: `07_pipeline`, `08_campaign`, `09_festival` specs; the CRM **intake-to-send story test**; Phase-4 bug burn-down.
- Files: `e2e/tests/07_pipeline.spec.ts` `e2e/tests/08_campaign.spec.ts` `e2e/tests/09_festival.spec.ts` `core/tests/test_crm_story.py`
- Acceptance: (1) story test: simulate WhatsApp → ticket in inbox → reply → resolve → deal WON → invoice → Eid campaign queued → worker DONE, in one Django test; (2) all three specs green on desktop + mobile projects; (3) `scripts/verify.sh` green; (4) tag `m3`.
- Verify: `npx playwright test` · `python manage.py test core.tests.test_crm_story`

### M4 — Analytics, CSV, festival integration (Phase 4 tail + Phase 5, weeks 7–8)

**WP-4.1 · Full dashboard JSON set** — Lane A (MR) · Wave **W13** · depends: 2.8, 3.5, 3.6
- Goal: remaining endpoints `funnel.json`, `leads.json`, `tickets.json`, `festivals.json` + `serialize_x` helpers + 3 s cache + N+1 elimination (01 §7).
- Files: `dashboard/api.py` `dashboard/urls_api.py` `dashboard/services.py` `sales/api.py` `support/api.py` `automation/api.py` `dashboard/tests/test_api_full.py`
- Acceptance: (1) all 8 endpoints respond <2 s on `--scale minimal` (timed tests); (2) each is ≤2 queries (`assertNumQueries`); (3) payload shapes documented in `planning/04-demo-data-spec.md` and consumed by charts; (4) role filtering inside each endpoint (MARKETING never receives finance series).
- Verify: `python manage.py test dashboard sales support automation`

**WP-4.2 · Marketing analytics dashboard** — Lane D · Wave **W13** · depends: 4.1, 0.4
- Goal: K1 — sales trend line, demand/trend charts (FR 4.2), filter chips re-rendering ≤2 s (NFR 2.3), skeleton→chart swap, `<table>` a11y fallback.
- Files: `dashboard/views_analytics.py` `dashboard/urls_analytics.py` `templates/dashboard/analytics*` `static/js/charts.js` *(edit)* `static/css/apps/dashboard.css` `dashboard/tests/test_analytics.py`
- Acceptance: (1) filter change re-renders <2 s (timed Playwright test); (2) charts use the vendored build only, fixed heights, legend bottom, series colour order per 02 §3.2; (3) every chart has a data table fallback; (4) reduced-motion disables animation; (5) works with external hosts blocked.
- Verify: `npx playwright test e2e/tests/10_analytics.spec.ts`

**WP-4.3 · CSV import wired to all modules** — Lane B · Wave **W13** · depends: 2.3, 2.1, 2.5, 3.6
- Goal: register importers for Stock, Suppliers, Customers, Pipeline, Ledger on the generic engine; ship the `data/csv/*.csv` demo files; G5 route per type.
- Files: `inventory/views_import.py` `inventory/urls_import.py` `supplychain/views_import.py` `supplychain/urls_import.py` `support/views_import.py` `support/urls_import.py` `sales/views_import.py` `sales/urls_import.py` `finance/views_import.py` `finance/urls_import.py` `core/importers.py` `data/csv/*.csv` *(edit)* `core/tests/test_importers.py`
- Acceptance: (1) each of the 5 importers passes a dry-run + commit test using its own sample file; (2) duplicate SKU/email updates rather than duplicates (tested); (3) a file with a header typo fails with a clear column error, not a 500; (4) 1 000 rows <2 s; (5) MANAGER/HR_FINANCE only.
- Verify: `python manage.py test core inventory supplychain support sales finance`

**WP-4.4 · Reports hub + exports** — Lane C · Wave **W13** · depends: 2.2, 2.6, 2.7, 3.6
- Goal: M10/H11 — daily/weekly/monthly financial reports (FR 2.2), top-selling products (FR 2.3), sales & inventory report, trend report, client-satisfaction report; date-range presets; "Export selected CSV" on every table.
- Files: `finance/views_reports.py` `finance/urls_reports.py` `sales/views_reports.py` `sales/urls_reports.py` `support/views_reports.py` `support/urls_reports.py` `templates/reports/*` `core/reports.py` `finance/tests/test_reports.py`
- Acceptance: (1) report totals equal the money-trail test's expected BDT figures; (2) date-range presets (This month / Quarter) filter correctly and are reflected in CSV; (3) each report renders printable; (4) generation <2 s (NFR 2.4); (5) role matrix per 01 §5 (finance charts to HR, ticket charts to SUPPORT, sales charts to MARKETING).
- Verify: `python manage.py test finance sales support core`

**WP-4.5 · Role widget grids final** — Lane A · Wave **W14** · depends: 4.1, 4.2
- Goal: finish 02 §7 for all five roles: alert strip (low/out-of-stock + overdue shipments), 4 stat cards, supply mini-board, aging donut, sales trend, team/security summary; support hero + inbox-by-source strip; marketing next-festival banner + scheduled campaigns + rule toggles; HR payroll + overdue lists + invoice stats.
- Files: `dashboard/views.py` `dashboard/services.py` `templates/dashboard/*` `templates/dashboard/widgets/*` `dashboard/tests/test_widgets.py`
- Acceptance: (1) each role's grid order equals 02 §7 numbering (snapshot test); (2) every widget is ≤2 queries and click-through ≤1 hop to its detail screen (02 §2.3 map honoured); (3) alert strip links carry the filter applied; (4) mobile stacks in the same order, stat cards 2-up; (5) empty data still renders (no 500 on a fresh DB).
- Verify: `python manage.py test dashboard` · `npx playwright test e2e/tests/11_responsive.spec.ts`

**WP-4.6 · Send log + bulk UX + analytics e2e** — Lane D · Wave **W14** · depends: 3.8, 4.2
- Goal: K9 send log (delivered/failed per batch), job progress UX, confirm modal with recipient count, `10_analytics` spec, festival→campaign→send story hardening.
- Files: `automation/views_log.py` `automation/urls_log.py` `templates/automation/log*` `automation/api.py` `automation/tests/test_log.py` `static/css/apps/automation.css`
- Collision note: `e2e/**` is lane-A-owned forever, so **WP-4.6 writes no Playwright spec** — it appends one "analytics e2e request" line to `planning/blockers-A.md` and lane A's WP-5.6 picks it up. `automation/api.py` is free this wave (WP-4.1 finished it in W13).
- Acceptance: (1) send log shows per-message rows with ok/error and a filter; (2) confirm modal shows the exact recipient count before queueing; (3) job page reaches DONE via the worker; (4) story test from 3.12 still green.
- Verify: `python manage.py test automation`

### M5 — Polish, QA, seed, docs (Phase 5–6, weeks 8–9)

**WP-5.1 · Backup + Vercel/Neon deploy** — Lane A (MR) · Wave **W15** · depends: 0.1
- Goal: `backup_db --keep 14` via SQLite online backup API for dev (01 §2.8); **Vercel deploy**: `vercel.json` (Python runtime, crons → `POST /worker/run/` guarded by `X-Cron-Secret`, static rewrites), `api/index.py` WSGI shim (`a2wsgi`), WhiteNoise static serving, `dj-database-url` + Neon, `config/settings_prod.py`, `core/views_worker.py`/`core/urls_worker.py` (the cron endpoint calling `drain_once()`), weekly dumpdata export, README deploy + demo sections.
- Files: `core/management/commands/backup_db.py` `core/tests/test_backup.py` `core/views_worker.py` `core/urls_worker.py` `config/settings_prod.py` `api/index.py` `vercel.json` `requirements.txt` *(edit)* `README.md` `docs/deploy.md` `docs/restore-runbook.md` `e2e/tests/11_responsive.spec.ts` *(edit — lane A owns e2e)*
- Acceptance: (1) backup produces a file that opens and passes `PRAGMA integrity_check`; (2) pruning keeps exactly N copies; (3) WhiteNoise serves collected static with `DEBUG=False` locally; (4) **`vercel deploy --prod` succeeds; login + one happy-flow write works against Neon; migrations run via the release command**; (5) `/worker/run/` returns 403 without the secret and drains the queue with it; (6) runbook steps are copy-pasteable; (7) `manage.py check --deploy` has no high-severity findings.
- Verify: `python manage.py backup_db --keep 3 && python manage.py test core.tests.test_backup && vercel ls`

**WP-5.2 · Responsive + visual QA** — Lane B · Wave **W15** · depends: all M2–M4 screens
- Goal: sweep every screen in 02 §2.2 at 375/768/1024/1280; fix table→card, thumb-zone sticky bars, filter sheets, badge contrast, focus rings, skeleton states; `components.css`/`app.css` final pass.
- Files: `static/css/app.css` `static/css/components.css` `static/css/apps/*.css` `templates/partials/*` `core/tests/test_css_contract.py` *(no `e2e/**` file — responsive-spec lines go to `planning/blockers-A.md`)*
- Acceptance: (1) zero horizontal scroll at 375 px on all ~45 screens (scripted check); (2) all tap targets ≥44 px; (3) text ≥16 px in inputs; (4) contrast AA on every badge pair from 02 §3.2; (5) `css-check.sh` green; (6) no page uses `alert()`/`confirm()`.
- Verify: `bash scripts/css-check.sh` · `npx playwright test --project=mobile`

**WP-5.3 · Test hardening** — Lane C · Wave **W15** · depends: all
- Goal: make the suite the submission's evidence: full green run, role matrix coverage for every route, query-count guards, flake elimination, `--scale minimal` fixtures instead of ad-hoc object creation.
- Files: `<app>/tests/**` for `accounts inventory supplychain finance sales support automation dashboard` (explicitly **not** `core/tests/`, which 5.1 and 5.2 own this wave) `scripts/test.sh` `docs/testing.md`
- Acceptance: (1) `python manage.py test` green with 0 skips; (2) every route in 01 §6 appears in at least one role test; (3) no test creates data outside `RoleTestCase`/fixtures; (4) suite runs <90 s; (5) `makemigrations --check` clean.
- Verify: `python scripts/verify.sh` · `python manage.py test --timing`

**WP-5.4 · Demo seed realism + golden DB** — Lane D · Wave **W15** · depends: 0.6, 1.9, all features
- Goal: full `seed_demo --scale demo` producing the Bangladesh B2B dataset in §4, plus the committed golden `data/demo/db.sqlite3`.
- Files: `core/management/commands/seed_demo.py` `*/fixtures/*.json` `data/csv/*.csv` `data/demo/db.sqlite3` `planning/04-demo-data-spec.md` *(edit)*
- Acceptance: (1) volumes met (§4 table); (2) deterministic — two runs produce identical row counts and identical KPI values; (3) every dashboard KPI is non-zero and no list page is empty; (4) money trail balances (reuses `test_money_trail` assertions on seeded data); (5) `seed_demo --scale demo` finishes <60 s; (6) golden DB loads and passes `integrity_check`.
- Verify: `python manage.py seed_demo --reset --scale demo && python manage.py test core.tests.test_money_trail`

**WP-5.5 · Documentation & submission pack** — Lane A · Wave **W16** · depends: 5.1–5.4
- Goal: report chapters that map diagrams→code (01 §4 ✅ markers), user manual per role with screenshots, architecture write-up, NFR compliance table (01 §7), test evidence, demo script, viva answers on the simulated-integration boundary.
- Files: `docs/report/*.md` `docs/user-manual.md` `docs/demo-script.md` `README.md` *(final)* `docs/viva-answers.md`
- Acceptance: (1) every use case in `docs/use-case and class diagram.pdf` maps to a URL + a test name; (2) demo script is timed ≤10 min with named logins per role; (3) README's setup works on a clean machine in ≤5 commands; (4) NFR table has a "how we met it" line per NFR from `docs/requirement analysis.pdf`; (5) tag `m5`.
- Verify: `python manage.py test` · `npx playwright test` · human review of `docs/`

**WP-5.6 · Full e2e run + triage** — Lane A · Wave **W16** · depends: 5.2, 5.3
- Goal: run the whole Playwright suite on desktop + mobile projects, triage findings, record cut-list decisions.
- Files: `e2e/tests/**` `planning/05-scope-decisions.md` `docs/qa-report.md`
- Acceptance: (1) all specs green twice in a row; (2) every failure is either fixed or written into `05-scope-decisions.md` with a rationale; (3) no spec depends on the internet.
- Verify: `npx playwright test && npx playwright test`

**WP-5.7 · Money-trail bug burn-down** — Lane C · Wave **W16** · depends: 5.6
- Goal: bounded fix package for ERP defects found in W15/W16 (max 6 named issues: rounding, aging buckets, double-receive, payroll dupes, invoice totals, CSV dupes).
- Files: `finance/**` `inventory/**` `supplychain/**` (fixes + regression tests only)
- Acceptance: (1) each fix ships a regression test that fails without it; (2) money-trail totals unchanged or corrected with a note; (3) `python manage.py test finance inventory supplychain` green.
- Verify: `python manage.py test finance inventory supplychain`

**WP-5.8 · CRM bug burn-down + demo rehearsal** — Lane D · Wave **W16** · depends: 5.6
- Goal: bounded fixes for intake/poll/campaign/festival defects + two full rehearsals of the demo story with the golden DB.
- Files: `support/**` `automation/**` `sales/**` (fixes + regression tests) `docs/demo-rehearsal-notes.md`
- Acceptance: (1) regression test per fix; (2) rehearsal run recorded as a checklist with timings, all steps ≤2 s where NFR-bound; (3) simulated WhatsApp moment works on the demo laptop with Wi-Fi off; (4) `python manage.py test support automation sales` green.
- Verify: `npx playwright test e2e/tests/06_tickets.spec.ts e2e/tests/08_campaign.spec.ts e2e/tests/09_festival.spec.ts`

---

## 4. Demo data strategy (Bangladesh B2B)

Full spec lives in `planning/04-demo-data-spec.md` (WP-0.6, finalised by WP-5.4). Everything below is deterministic: `random.Random(20260347)`, fixed "today" anchor for countdown tests, BDT only.

**Volumes (`--scale demo`)** — sized so every chart, aging bucket, and funnel has visible mass but SQLite stays instant:

| Entity | Rows | Notes |
|---|---|---|
| User (staff) | 8 | 2 MANAGER, 2 HR_FINANCE, 2 SUPPORT, 2 MARKETING |
| Customer | 30 | trading houses, retailers, pharma/LED/textile distributors; areas: Dhaka, Chattogram, Sylhet, Khulna, Rajshahi |
| StockItem | 50 | SKU `EG-###`/`TX-###`/`HM-###`; 12 below reorder level, 5 at zero |
| Supplier | 10 | 6 international, 4 local vendor |
| SupplyOrder (+items) | 40 | 14 IMPORT (3 AT_CUSTOMS, 4 IN_TRANSIT), 26 LOCAL_VENDOR (8 PLACED = "pending") |
| LedgerEntry | 220 | 12 months, spread over all `FinanceType` values |
| Payable / Receivable | 30 / 45 | deliberately populated across all four aging buckets, 9 overdue |
| Invoice (+lines) | 60 | 5 DRAFT, 20 SENT, 25 PAID, 8 OVERDUE, 2 VOID |
| Employee / PayrollRun | 12 / 48 | 12 staff × 4 recent months; 2 months still Draft |
| Ticket / TicketMessage | 100 / 260 | sources ≈ WhatsApp 45, Messenger 20, Email 15, Phone 10, Portal 10 |
| SalesOpportunity | 55 | spread across all 7 stages, 18 WON, 10 LOST, 4 overdue close dates |
| Campaign / NotificationJob | 12 / 12 | 3 SENT, 2 QUEUED, 2 SCHEDULED (Eid, Pohela Boishakh, Durga Puja), 5 DRAFT |
| AutomationRule | 4 | one per `AutomationType`, `festival_soon` active |
| FestivalEvent | 14 | see below |

**International imports (China / Korea):** Shenzhen Guanghua Electronics Co. (LED drivers, Shenzhen, CN), Ningbo Yijia Hardware (fittings, Ningbo, CN), Guangzhou Textile Group (woven fabric, Guangzhou, CN), Busan Marine Foods Co. (frozen fish, Busan, KR), Seoul Cosmetics Lab (skincare, Incheon, KR), Dongguan PolyPack (packaging, CN). Orders use `IMP-2026-0NN`, amounts converted to BDT at a documented rate (multi-currency is cut, 01 §8), `AT_CUSTOMS` rows dated so the monitor board always has something amber.

**Local vendors (Dhaka / Chattogram):** Karim Bhai Electronics (Idgah Bazar, Dhaka), Rana Steel & Hardware (Nawabganj, Dhaka), Shanti Textiles Ltd (Tejgaon I/A, Dhaka), Chattogram Trading House (Agrabad, Chattogram), Rupganj Packaging (Narayanganj), Meghna Cold Chain (Chattogram). Phone format `+8801XXXXXXXXX`, addresses in real areas so `trackAreaOrder(region)` returns non-empty results for Dhaka / CTG / Sylhet.

**Products:** LED panel lights 40 W, LED drivers, MCB distribution boards, copper wire 2.5 mm, PVC fittings, woven cotton fabric (meters), polyester yarn, cosmetic gift sets, frozen fish 1 kg, corrugated cartons, PET jars, digital signage stands. Each with `reorder_level`, `location` ("Dhaka Central Warehouse", "CTG Bond Warehouse", "Sylhet Depot").

**Payroll:** 12 employees with BD designations (Accounts Officer, Warehouse In-charge, Sales Officer, Support Executive, Field Delivery Man), basic 22 000–85 000 BDT, deductions (advance, tax), one `PAYROLL` ledger entry per processed run.

**Tickets:** realistic WhatsApp/social bodies — "Assalamu alaikum, our last order of LED drivers (IMP-2026-041) is still at customs, when will it arrive?", "Bhai 2 boxes damaged, need replacement", "Price list please for cotton fabric", Messenger-origin complaints, an URGENT phone escalation, and 30 RESOLVED with reply threads so the support dashboard has first-response stats.

**Festival calendar (`automation/fixtures/festivals.json`)** — the cultural NFR (4.1) and the campaign demo:

| Event | Date (2026–27 window) | Kind | Greeting tag |
|---|---|---|---|
| Victory Day | 16 Dec 2026 | NATIONAL_DAY | — |
| Winter Jamai Shashthi | Jan 2027 (approx.) | COMMERCIAL | — |
| Shaheed Day / Language Day | 21 Feb 2027 | NATIONAL_DAY | — |
| Pohela Boishakh (1434) | 14 Apr 2027 | FESTIVAL | "শুভ নববর্ষ" |
| Eid-ul-Fitr | ≈ 20–22 Mar 2027 | FESTIVAL | "Eid Mubarak" |
| Eid-ul-Adha | ≈ 16–19 May 2027 | FESTIVAL | "Eid Mubarak" |
| Durga Puja (Bijoya Dashami) | Oct 2026 (approx.) | FESTIVAL | "Joy Ma Durga" |
| Buddha Purnima | May 2026 (approx.) | FESTIVAL | — |
| Christmas | 25 Dec 2026 | FESTIVAL | "Merry Christmas" |
| Pohela Falgun | Feb/Mar 2027 (approx.) | COMMERCIAL | — |
| Ramadan start / Chaand Raat | Jan–Feb 2027 (approx.) | COMMERCIAL | — |
| Summer clearance / monsoon offer | Apr–Jun 2027 | COMMERCIAL | — |

*Religious dates are approximate — the team must confirm them against a printed calendar before the demo (WP-5.4 acceptance item 2 uses fixed dates so countdown tests never drift).* At least 3 events must fall inside the next 30 days from the demo date so the Marketing "next-festival" banner and `festival_soon` rule always fire on stage.

**Why fixtures, not hand-entered rows:** the demo must be reproducible from a bare `git clone` in one command (`migrate && seed_demo --scale demo`), the golden DB is only the offline fallback, and the same data feeds the tests (`--scale minimal`) so what is graded is what is shown.

---

## 5. Wave summary table

| Wave | Week | Packages (≤4) | Lane map | MR | Gate |
|---|---|---|---|---|---|
| W1 | 1 | 0.1 | A | A | repo + skeleton boots |
| W2 | 1–2 | 0.2 · 0.5 · 0.6 · 0.3 | A · A · C · D | — | styleguide renders |
| W3 | 2 | 0.4 · 0.7 | D · A | A | `m0` tag |
| W4 | 3 | 1.1 · 1.2 · 1.3 · 1.4 | A · B · C · D | B (+ per-app C/D) | schema frozen |
| W5 | 3 | 1.5 · 1.6 · 1.7 · 1.8 | A · D · B · C | — | services tested |
| W6 | 3 | 1.9 · 1.10 | A · D | — | `m1` tag, role matrix 100 % |
| W7 | 4 | 2.1 · 2.2 · 2.3 · 2.4 | B · C · D · A | — | stock + ledger live |
| W8 | 5 | 2.5 · 2.6 · 2.7 · 2.8 | B · C · D · A | — | orders/AR/AP/invoices |
| W9 | 5 | 2.9 · 2.10 · 2.11 · 2.12 | B · C · D · A | — | `m2` tag, money trail green |
| W10 | 6 | 3.1 · 3.2 · 3.3 · 3.4 | D · C · B · A | — | ticket + intake |
| W11 | 6–7 | 3.5 · 3.6 · 3.7 · 3.8 | D · C · B · A | — | inbox + campaign + worker |
| W12 | 7 | 3.9 · 3.10 · 3.11 · 3.12 | B · C · D · A | — | `m3` tag, CRM story green |
| W13 | 7–8 | 4.1 · 4.2 · 4.3 · 4.4 | A · D · B · C | A | 8 endpoints <2 s |
| W14 | 8 | 4.5 · 4.6 | A · D | — | grids match 02 §7 |
| W15 | 8–9 | 5.1 · 5.2 · 5.3 · 5.4 | A · B · C · D | A | suite green, golden DB |
| W16 | 9 | 5.5 · 5.6 · 5.7 · 5.8 | A · A · C · D | C | `m5` tag, rehearsed ×2 |

**Collision invariants — why every wave above is safe.** The rule is *no file has two writers inside one wave*, enforced by five mechanisms: (1) the **URL/view/forms split contract** (§2.2) lets two packages work in the same app only when each owns its own `views_<feature>.py` / `urls_<feature>.py` / `forms_<feature>.py` cluster — used in W8 (finance aging vs invoice), W11 (support inbox vs customers; automation campaigns vs worker), W12 (automation festivals vs rules), W13 (dashboard api vs analytics, and the five per-app importers); (2) `app.css`, `components.css`, `base.html` and `templates/partials/*` have exactly one owner per wave (lane A, except W15 where lane B holds the design files); (3) `e2e/**` is **lane-A-only forever** — other lanes request specs through `planning/blockers-A.md`; (4) `planning/blockers-<lane>.md` is append-only and one file per lane, so requests never collide; (5) one migration runner per wave (named in the table, and designated even in waves that should not need one) always invoked with an explicit app label. Ownership of a file may **transfer between waves** (e.g. `components.css`: A→A→B), but never within one.

---

## 6. Risk buffer & cut ranking

Ranked against the team's own feature list (FR 1–5, NFR 1–4). **Tier 1 = never cut** (the demo story collapses without it), **Tier 2 = should have**, **Tier 3 = nice, cut first**.

| Tier | Feature | Why | If cut |
|---|---|---|---|
| **1** | Login + 5 roles + role-based nav (01 §5) | NFR 3.1–3.4, the security demo | never cut |
| **1** | Stock list → supply order → receive → stock increments | FR 1.1/1.2, the ERP spine | never cut |
| **1** | Invoice → receivable → paid → ledger | FR 2.1, the money trail | never cut |
| **1** | Ticket inbox + reply + resolve | FR 3.1/3.2, the CRM spine | never cut |
| **1** | One-click bulk send (Campaign → job → DONE) | FR 5.2, the "<2 s" showpiece | never cut |
| **1** | Festival calendar + next-festival banner | NFR 4.1, the cultural requirement | never cut |
| **1** | `backup_db` + `seed_demo` | NFR 1.3 + demo reproducibility | never cut |
| **2** | Payroll run + process | FR 2.2 | cut payslip print first, then Draft-only |
| **2** | Payables/receivables aging buckets | FR 2.2 | collapse to a plain overdue list |
| **2** | Simulated WhatsApp/Messenger webhook + poll | FR 3.1, best demo moment | keep the simulate form, drop `/messenger/` |
| **2** | Sales pipeline board + stage events | FR 4.2 | keep a grouped list, drop kanban styling |
| **2** | Analytics charts (8 endpoints) | NFR 1.4/2.3 | ship HTML tables, charts as enhancement (01 §8) |
| **2** | CSV export | NFR 1.5 | keep export, cut import |
| **2** | Ledger + cash-flow page | FR 2.2 | keep ledger, drop cash-flow chart |
| **3** | Budgets vs actual (H3) | FR-implied, diagram-absent | **cut first** (01 §8) |
| **3** | Warehouse model / multi-location | optional | location stays free text |
| **3** | StockMovement history page | evidence trail | cut if 2 weeks behind |
| **3** | `AutomationRule` auto-trigger (festival_soon) | 01 §4.7 | cut the trigger, keep manual send |
| **3** | `StageEvent` duration analytics | optional | won/lost timestamps suffice |
| **3** | TicketMessage internal notes | optional | replies only |
| **3** | Customer self-signup / portal register | 01 §4.1 | staff create tickets for them |
| **3** | SMS channel | no paid BD gateway | email-only campaigns |
| **3** | CSV **import** (W13 WP-4.3) | NFR 1.5 | keep export + sample files |
| **3** | Reports hub beyond top-selling | FR 2.3 | one report, print-ready |
| **3** | `/admin` polish, theme/dark mode, multi-currency, real Meta API | out of scope | never scheduled |

**Cut order (write this into `planning/05-scope-decisions.md`):** budgets → Warehouse → StockMovement → payslip print → StageEvent → internal notes → self-signup → automation auto-trigger → SMS → CSV import → extra reports.

**Schedule risks and the pre-agreed response**

| Risk | Trigger | Response |
|---|---|---|
| **Schema churn after M1** — an agent adds a field mid-M2 and two waves collide on migrations | any `makemigrations` outside the wave's MR | freeze at W4 (this plan already does); post-M1 changes are additive-only and batched into the next wave's MR; if a lane needs a breaking change, it stops and the change becomes its own 1-package wave |
| **Shared-file collisions from parallel agents** (base.html, app.css, `e2e/`, `finance/forms.py`) | two packages editing one file in a wave | the URL split contract + per-app CSS + lane-A-only e2e + `forms_<feature>.py` naming; violations are rejected at merge, not patched |
| **Chart/JS time sink** — template + `fetch` debugging eats a week | W13 slips | tables first, charts as progressive enhancement; `10_analytics` is the first thing to drop to Tier 3 |
| **Scope = two full systems** (01 §8, biggest threat) | mid-M2 | protect Tier 1 only; run the cut order; the demo story is the money trail + ticket + one-click send, everything else is garnish |
| **External-integration expectations** (WhatsApp/SMS) | examiner asks "is it real?" | state the boundary in the report (01 §2.7): contract implemented, transport simulated; email is genuinely live via Gmail app-password (≈100/day cap → 20-contact demo segment) |
| **Vercel cold starts / Neon free-tier limits vs <2s NFRs** | W15 deploy | primary demo = localhost + golden SQLite DB (same code path; NFRs measured and reported there); Vercel is the public showcase; nearest Vercel+Neon region pair, `CONN_MAX_AGE=600`; manual "Run queue" button always exists |
| **SQLite `SQLITE_BUSY` under demo clicking** | double-submit | WAL + `timeout=20` + idempotent services (tested in 1.7/1.8) + PRG + buttons disabled after submit |
| **Agent session overruns / half-merged WPs** | any wave | WP scope is the file list; §2.8 rule 6 forces a commit-and-split. A wave does not start until `main` is green, and an unfinished WP's tail becomes a named package in the **next** wave — never a 5th concurrent agent |
| **Team availability (students, exams)** | any week | waves are independent of calendar dates; the critical path is W1→W4→W7→W8→W10→W11→W15; anything not on it can slip a week without breaking the demo |

**Feature freeze:** end of W13. W14 onward is integration, QA, data, and docs only — no new screens.

---

## 7. The demo story (what the plan is protecting)

Ten minutes, one laptop, Wi-Fi off, golden DB loaded:

1. Log in as **Manager** → alert strip shows 12 low-stock items and 3 shipments at customs.
2. Stock list → filter to low → **"needs import"** → create an international import order (Shenzhen) → status `PLACED`.
3. Monitor board → mark `AT_CUSTOMS` → **Receive** → stock increments, payable + ledger entry appear. (≤2 s each.)
4. Switch to **HR/Finance** → payroll run for the month → process → invoice for a Chattogram customer → print-ready A4 → receivable → **record payment** → aging bucket empties.
5. Switch to **Support** → **"Simulate incoming message"** (WhatsApp) → ticket appears in the inbox within one 5 s poll → reply with a canned template → resolve.
6. Switch to **Marketing** → next-festival banner: "Eid-ul-Fitr in 21 days" → **Create campaign** (pre-filled) → segment "loyal, Dhaka" → preview 18 recipients → **Send now** → job queued <2 s → worker (second terminal) drains it → send log shows delivered/failed.
7. **Analytics** → sales trend + funnel + cash-flow re-render under filter chips in <2 s → export CSV.
8. **Customer** login → sees only their own tickets and offers (role isolation demoed, not described).
9. Run `manage.py backup_db` → show the timestamped copy; point at Neon's restore dashboard as the production backup tier.
10. Close on the traceability slide: use case → URL → test name.

If any step fails, the cut order in §6 guarantees steps 1–6 still work, because those are Tier 1.

---

## 8. Assumptions & open items

1. Weeks 1–2 of Phase 1 already produced `01`/`02`; M0 runs in parallel with the report's research writing, not after it.
2. `01` §3 keeps `dashboard` and `core` separate — this roadmap assumes **both exist**. If the team merges them, re-map lane A's file lists (mechanical, W1 only).
3. Open questions from `01` §9: ~~PythonAnywhere plan~~ **RESOLVED 2026-12-08: Vercel + free Neon Postgres** (localhost stays the demo path). Still open before W15: whether customers log in (this plan assumes admin-created accounts + password reset), single-tenant confirmation, payroll formula scope.
4. `02`'s open items resolved here: intake is simulated (01 §2.7), portal registration is admin-created.
5. `planning/04-demo-data-spec.md` (WP-0.6) and `planning/05-scope-decisions.md` (WP-5.5/5.6) are the two remaining planning documents this roadmap expects to exist.
