# 05 — Scope decisions: shipped, cut and deferred
**Owner:** Lane A (WP-5.6, Wave W16) · **Date:** 2026-12-08 · **Status:** final for submission

This is the authoritative cut/defer register. It records what the demo ships, which
roadmap cut-order candidates were nevertheless delivered, and the small set of
NICE-TO-HAVE items that remain out of scope. Any known issue that WP-5.6 could not
close is listed with a severity and a one-line rationale so WP-5.7 (ERP) and WP-5.8
(CRM) can pick it up without re-triaging.

## 1. Verdict

- **Tier 1 (never cut):** all shipped — roles/nav, stock → import → receive, invoice
  → receivable → paid → ledger, ticket inbox + reply + resolve, one-click campaign
  send, festival calendar/banner, `seed_demo` + `backup_db`.
- **Tier 2 (should have):** all shipped on localhost/SQLite — payroll, AR/AP aging,
  simulated WhatsApp/Messenger intake + 5 s poll, pipeline board, 8 analytics
  endpoints + charts with table fallbacks, CSV export **and** import, ledger +
  cash-flow, reports hub.
- **Tier 3 (nice to have):** almost all shipped (StockMovement history, StageEvent,
  internal notes, automation `festival_soon` rule, CSV import, budgets). Only the
  items in §2 were deliberately not built.

The roadmap's cut order therefore never had to be invoked. Budgets shipped, so the
first cut candidate was not cut; the demo story in `planning/03-build-roadmap.md` §7
runs on the primary localhost path.

## 2. NICE-TO-HAVE not shipped

| # | Item | Severity if it mattered | Rationale / demo impact |
|---|---|---|---|
| 1 | **Unit-cost column on stock** (and valuation at cost) | Low | The schema has no cost field by design; stock value is a best-effort `quantity × newest supply-order unit price` in the dashboard query. The stock list/report show quantity, reorder level, status and location, which is what the ERP demo needs. Adding the column is a data-model change (frozen after M1), not a UI omission. |
| 2 | **Durable intake idempotency** | Medium | `external_id` dedupe lives in Django's cache for 24 h (`support/services_intake.py`), not in an indexed `Ticket` field. A cache flush, multi-process restart or >24 h retry can duplicate a simulated webhook ticket. The transport is simulated and the demo uses one process, so the contract is demonstrable; a durable key needs an additive schema change post-freeze. Candidate for WP-5.8 only if a schema slot opens. |
| 3 | **Real SMS gateway** | Low | No affordable Bangladesh gateway was available, so SMS is explicitly simulated (`SIMULATED: no gateway configured`, logged to DB + console). Email is genuinely sent via the configured backend. This is a documented integration boundary (01 §2.7), not a defect. |
| 4 | **Multi-currency, real Meta Cloud API, dark mode, `/admin` polish** | Low | Out of scope from M0 (01 §8). Currency is fixed BDT via the `taka` filter; the WhatsApp/Messenger transport is a token-gated simulated webhook; theme and admin styling add no demo value. |

## 3. Known issues accepted for this submission

| # | Title | Severity | Area / owner | Rationale |
|---|---|---|---|---|
| K-1 | **Seed "today" anchor (2027-02-17) is ahead of the wall clock** | Low | data / WP-5.7 | The deterministic seed anchors dashboard windows to 2027-02-17, so a ledger entry posted on the real current date sorts below future-dated seeded rows and is not on page 1. The e2e spec now searches by counterparty (the real operator path); for the staged demo either run on/after the anchor date or load the golden DB, which carries the same anchor. Reseeding is the documented fix. |
| K-2 | **Campaign recipient count can drift between preview and queue** | Low | automation / WP-5.8 | The preview endpoint resolves the segment, then "Send now" re-resolves it when queueing. A customer created in between (e.g. concurrent intake) changes the queued count. The demo is single-operator and the migration-free fix would be a signed segment snapshot token; not worth the risk in W16. |
| K-3 | **Invoice print scrolls the A4 sheet internally at 375 px** | Low (accepted) | finance / design | WP-5.2 deliberately made `.invoice-sheet` internally scrollable rather than widening the viewport, so the responsive sweep's `scrollWidth <= clientWidth + 1` assertion holds. The printed desktop sheet is unaffected. |

No **product** defect was found by the W16 full e2e run: all nine initial failures
were stale specs or shared-demo-data assumptions (see `docs/qa-report.md` §4), and
were fixed in `e2e/**` without touching application code.

## 4. Out of scope by policy

- No CDN assets, JS frameworks, Tailwind or build step (02 §3.1); Chart.js is vendored.
- No FastAPI/DRF/JWT/Celery/Channels (01 §2).
- Production path (Vercel + Neon) is a showcase; the graded demo is localhost + SQLite,
  where all NFR timings were measured.

## 5. WP-5.8 addendum (CRM audit + rehearsal, 2026-12-08)

Two **proven webhook 500s** were fixed in `support/**` with regression tests (the
rehearsal notes carry the repro): (a) a non-ASCII `X-Ingest-Token` raised `TypeError`
inside `hmac.compare_digest` instead of returning 401; (b) a `customer_phone` with no
digits created an undeliverable `@intake.local` customer, and the second such message
tripped `Customer.email`'s UNIQUE constraint instead of returning 400. No schema,
migration, seed or golden-DB change was made.

One further issue found during the audit is recorded here rather than patched, because
the only fixes lie outside the W16 no-seed/no-schema boundary:

| # | Title | Severity | Area / owner | Rationale |
|---|---|---|---|---|
| K-4 | **Seeded automation rules #1–#3 are INVALID under the WP-3.10 validator** | Low (not on the demo path) | automation / seed (WP-5.4); found by WP-5.8 | The golden seed stores legacy payloads (`{trigger: "festival_soon", days: 21}`, `{batch_size: …}`); `run_rules` requires `subject` + `body_template` and reports INVALID. The §7 story uses the festival banner → builder → Send now, never the rules engine. Fixing it means either changing `seed_demo`/fixtures or widening `validate_rule`, both out of this lane's boundary. |