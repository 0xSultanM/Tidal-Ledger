# QA report — full Playwright run (WP-5.6, W16)
**Date:** 2026-12-08 · **Lane:** A · **Scope:** whole browser suite, desktop + mobile
**Verdict:** **GREEN twice in a row — 0 failures, 0 flakes.**

## 1. Environment and data

| Item | Value |
|---|---|
| App | Django 5.2 monolith, `127.0.0.1:8000` via Playwright `webServer` → `bash scripts/run.sh` |
| Browser | Playwright Chromium (`@playwright/test` 1.49) |
| Projects | `desktop` 1280×800, `mobile` 375×812 (`isMobile`, `hasTouch`) |
| Workers | 1 (shared SQLite dev DB), `retries: 0` |
| Data | `.venv/bin/python manage.py seed_demo --reset --scale demo` (1 488 rows, deterministic seed 20260347) |
| Golden DB | untouched: `data/demo/db.sqlite3` (committed fallback remains the seeded 2027-02-17 snapshot) |

Commands executed, in order:

```bash
.venv/bin/python manage.py seed_demo --reset --scale demo
cd e2e && npx playwright test            # run 1 (after triage/fixes)
cd e2e && npx playwright test            # run 2 (flake check)
cd e2e && npx playwright test --project=desktop
cd e2e && npx playwright test --project=mobile
cd e2e && npx playwright test --list
bash scripts/css-check.sh
```

## 2. Results

### Diagnostic run (before triage)

`92 tests` → **77 passed, 9 failed, 6 skipped**, 2.2 min. Failures: CUSTOMER nav
matrix (5), ledger list after post (2), campaign send (2) — desktop and mobile as
listed in §4.

### Green run 1 — `npx playwright test`

| Project | Passed | Failed | Skipped | Time |
|---|---:|---:|---:|---:|
| desktop (1280) | 47 | 0 | 2 | — |
| mobile (375) | 47 | 0 | 2 | — |
| **Total** | **94** | **0** | **4** | **1.5 min** |

### Green run 2 — `npx playwright test` (immediately after)

| Project | Passed | Failed | Skipped | Time |
|---|---:|---:|---:|---:|
| desktop (1280) | 47 | 0 | 2 | — |
| mobile (375) | 47 | 0 | 2 | — |
| **Total** | **94** | **0** | **4** | **1.4 min** |

Identical results: same 94 passing tests, same 4 intentional skips, zero retries.
Per-project confirmation runs: desktop **47 passed / 2 skipped (45.1 s)**, mobile
**47 passed / 2 skipped (47.2 s)**.

`npx playwright test --list` → **98 tests in 12 files**, matching the 94 + 4
accounting above.

### Why 4 skips are expected (not coverage gaps)

| Skip | Count | Reason |
|---|---:|---|
| `MANAGER: direct navigation to a forbidden route` | 2 (one per project) | The MANAGER is allowed on every implemented route, so the spec has no forbidden URL to visit (`test.skip(target === null)`). |
| `00_scaffold` sidebar assertion on mobile + bottom-nav assertion on desktop | 2 | Each assertion is explicitly viewport-specific; the opposite project skips it by design. |

The styleguide spec previously skipped on both projects (role gate); it now signs
in as MANAGER and asserts the page + zero console errors, so those two skips are
gone.

## 3. Artifacts

| Artifact | Path / policy |
|---|---|
| HTML report | `e2e/playwright-report/index.html` (`npx playwright show-report` from `e2e/`) |
| Failure traces | `e2e/test-results/<spec>-<project>/trace.zip` — written only on failure (`trace: retain-on-failure`); view with `npx playwright show-trace <zip>` |
| Failure screenshots | `e2e/test-results/<spec>-<project>/test-failed-1.png` (same policy) |
| Error context | `e2e/test-results/<spec>-<project>/error-context.md` (ARIA snapshot + call log) |
| Final green run | `e2e/test-results/` contains only `.last-run.json`; Playwright clears stale failure dirs at the start of each run, so the diagnostic-run traces were consumed during triage and are intentionally not retained in the submitted tree. |
| Console/errors | No unexpected console errors: specs for styleguide, tickets, pipeline and campaigns fail on any `console.error`/`pageerror` (favicon noise excluded). |

## 4. Triage: fixed vs deferred

### Fixed in `e2e/**` (no app code touched)

| Failure | Root cause | Fix | Severity |
|---|---|---|---|
| `02_nav_roles` CUSTOMER (sidebar groups, sidebar links, bottom bar) ×3 | Spec frozen before WP-3.11 added the customer portal: sidebar is now Dashboard / Tickets / **Offers** / Account and the bottom bar is Home / My tickets / **New ticket** / Offers / More. Stale expectation, not a nav bug. | Updated `EXPECTATIONS.CUSTOMER` and the targeted-label list to the real rendered nav. | — (spec drift) |
| `04_finance` ledger post ×2 | The seeded ledger spans 12 months anchored at 2027-02-17 and is ordered `-date, -id` with 20/page. A real-today entry lands below future-dated seed rows, so it is not on page 1. The page and POST were correct. | Gave the entry a unique counterparty and scoped the list to `?q=<counterparty>` after posting, then filtered by type with `q` retained. This is the operator's own search path and is pagination-proof; totals now compare against that filtered set. | — (shared-data assumption) |
| `08_campaign` send ×2 | WP-4.6 replaced the direct POST with a confirm modal and redirects to the job progress page (`automation:job_detail`); the spec still expected an immediate toast and stayed on the list. | Assert the confirm modal quotes the preview count, confirm it, wait for `/automation/jobs/<id>/`, assert `Queued for N recipients`, then return to the list for the QUEUED + PENDING assertions. This also closes the WP-4.6 e2e request in `planning/blockers-A.md`. | — (spec drift) |

### Deferred / accepted issues

Written to `planning/05-scope-decisions.md` §2–§3 with severity and rationale:

| Title | Severity | Owner | One-line reason |
|---|---|---|---|
| Seed "today" anchor (2027-02-17) is ahead of the wall clock | Low | WP-5.7 (data) | Deterministic seed anchors dashboard windows to the demo date; reseed on/after the anchor or use the golden DB. E2E no longer depends on page-1 ordering. |
| Campaign recipient count can drift between preview and queue | Low | WP-5.8 | Segment is resolved twice; single-operator demo makes the race negligible, and a snapshot token is not worth a W16 change. |
| Durable intake idempotency (cache-only, 24 h) | Medium | WP-5.8 (if schema slot) | `external_id` dedupe is cache-backed; a durable key needs an additive `Ticket` field after the M1 freeze. |
| Unit-cost column on stock | Low (nice-to-have) | not scheduled | No cost field by design; dashboard valuation uses newest purchase unit price. |
| Real SMS gateway | Low (nice-to-have) | not scheduled | No affordable BD gateway; SMS is explicitly simulated and logged. |

No real product bug was found: the 9 initial failures were all stale specs or
shared-demo-data assumptions.

## 5. Responsive assertions added (`11_responsive.spec.ts`)

Driven by the WP-5.2 requests appended to `planning/blockers-A.md`:

1. **CRM/analytics/reports sweep** at 375/768/1024/1280 — `/support/`,
   `/support/<id>/`, `/support/customers/`, `/support/reports/`,
   `/marketing/analytics/`, `/sales/pipeline/`, `/sales/<id>/`,
   `/sales/customers/loyal/`, `/automation/campaigns/`, `/automation/festivals/`,
   `/automation/jobs/`, `/automation/log/`, `/automation/rules/`, `/reports/`,
   `/finance/reports/`, plus `/finance/invoices/<id>/print/`; each asserts
   `scrollWidth <= clientWidth + 1` and reports the five widest offenders.
2. **Customer portal sweep** at the same four widths — `/c/`, `/c/tickets/<id>/`,
   `/c/offers/` — in its own CUSTOMER context (a live MANAGER session cannot be
   swapped in place).
3. **Mobile filter sheet** — at 375 a click on `.filters__toggle` opens
   `#filters-panel` as a real `:popover-open` popover, every `.chip` is ≥44 px
   tall, and Done / Esc both dismiss it; at desktop ≥768 the trigger is hidden
   and chips stay inline.
4. **Widened tap-target selector** — `.table td a`, `.dash-card__link`,
   `.dash-list a.dash-list__main`, `.pipeline__card-title a`, `.sc-link`,
   `.inv-link`, `.support-ticket-link`, `.filters__toggle` are now measured
   ≥44 px alongside the original nav/filter/button set.
5. **Rendered badge contract** — on inbox, ticket thread and stock list every
   `.badge` has a `.badge__dot`, a non-empty `.badge__label`, and computed
   ink/background contrast ≥4.5:1 (walks up to the first opaque ancestor).
6. **Invoice print** — `/finance/invoices/<pk>/print/` is in the 375 sweep with
   body `invoice-print`; the A4 sheet scrolls internally, the document does not.

`bash scripts/css-check.sh` → **CSS CHECK OK** (exit 0) after the changes.

## 6. Offline check

No spec depends on the internet:

```text
grep -rE "https?://" e2e/tests e2e/helpers.ts e2e/playwright.config.ts
→ only http://127.0.0.1:8000 (baseURL and webServer probe)
```

All pages, CSS, JS and the vendored Chart.js are served by the local Django
server; the webhook specs POST to the local `/support/webhook/whatsapp/`. No
external host is referenced by any spec, helper or config file, and every browser
request observed in this run targeted `127.0.0.1`.