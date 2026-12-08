# 6. Testing evidence

## 6.1 Canonical run

```bash
.venv/bin/python manage.py test --settings=config.settings_test
```

Measured at WP-5.5 on the demo laptop (2026-12-08):

```
Ran 815 tests in ~9.4s
OK
```

Two earlier runs during a parallel Playwright run took 11.3 s and 13.5 s; all
three were green, and the load-free run is the canonical number.
`docs/testing.md` records the WP-5.3 baseline as **787 tests in 8.3 s** under
the same settings. The count grows with each wave; the wall-clock budget does
not, because `config.settings_test` swaps PBKDF2 for `MD5PasswordHasher`,
uses `locmem` e-mail and an in-memory SQLite database. The <90 s acceptance
gate has roughly an order of magnitude of headroom.

The broader gate is `bash scripts/verify.sh`:

```
check → migrate → seed_demo --scale minimal → makemigrations --check
→ full suite → CSS/JS guard → VERIFY OK
```

## 6.2 Role matrix: 124 routes, 124 mapped, 0 untested

`ROLE_ROUTES` in `core/gating.py` is the single source of truth. Each app's
`tests/test_roles.py` imports its route list from `core/tests/route_matrix.py`
and calls `assert_route_matrix`. `core/tests/test_routes.py` proves the union of
those lists equals `ROLE_ROUTES`, and that every leaf URL name in the project
is present.

| App | Role test | Routes |
|---|---|---|
| accounts | `accounts/tests/test_roles.py` | 8 |
| core | `core/tests/test_routes.py` | 6 |
| dashboard | `dashboard/tests/test_roles.py` | 11 |
| inventory | `inventory/tests/test_roles.py` | 9 |
| supplychain | `supplychain/tests/test_roles.py` | 10 |
| finance | `finance/tests/test_roles.py` | 27 |
| support | `support/tests/test_roles.py` | 22 |
| sales | `sales/tests/test_roles.py` | 12 |
| automation | `automation/tests/test_roles.py` | 19 |
| **Total** | | **124** |

For every route the matrix asserts three things:

1. an allowed role gets 200 or a legitimate 302;
2. every other authenticated role gets an explicit **403** (not a redirect and
   not a 500);
3. an anonymous visitor is redirected to `/login/?next=…`, except public
   login/signup/reset routes and the token-gated intake webhooks.

`core/tests/test_routes.py::test_no_allowed_role_gets_a_500` walks the whole map
as a manager and confirms no allowed page crashes. The test that protects the
matrix itself is
`test_every_project_url_name_is_mapped` — adding a URL without a gating entry
fails the suite.

## 6.3 Money-trail proof

`core/tests/test_money_trail.py::test_money_trail_balances_to_zero` is one
continuous ERP story with Decimal assertions. The numbers:

| Step | Before | Action | After |
|---|---|---|---|
| Low stock | `LED Panel Light 40W`, qty **2**, reorder 10, status `LOW_STOCK` | Create import order from Shenzhen, qty 10 × ৳100.00 | `PLACED`, order amount **৳1,000.00**, 0 ledger rows |
| Ship | `PLACED` | `IN_TRANSIT` → `AT_CUSTOMS` | `AT_CUSTOMS` |
| Receive | qty 2 | `receive_order()` | qty **12**, `IN_STOCK`, 1 `PURCHASE_PAYMENT` **৳1,000.00**, 1 stock movement +10 |
| Supplier bill | — | `Payable` ৳500.00 → `mark_paid()` | second `PURCHASE_PAYMENT` ৳500.00, payable `PAID` |
| Customer invoice | — | 10 × ৳150.00, tax ৳0.00 → `issue_invoice()` | `SENT`, subtotal/total **৳1,500.00**, exactly 1 `Receivable` |
| Receipt | receivable `UNPAID` | `record_receipt(৳1,500.00)` | 1 `SALES_RECEIPT` ৳1,500.00, receivable `PAID` |
| Balance | — | aggregate inflow − outflow | inflow **৳1,500.00**, outflow **৳1,500.00**, net **৳0.00** |

Exact row counts after the story: `PURCHASE_PAYMENT × 2`, `SALES_RECEIPT × 1`,
3 ledger rows total. Guards are asserted, not assumed:

- a second `receive_order()` raises before writing (stock stays 12, one
  movement);
- re-marking a paid payable returns the existing entry;
- re-issuing an invoice reuses the same receivable;
- a second full receipt is rejected;
- an overpayment is rejected without a ledger row.

`finance/tests/test_services.py` adds the unit-level versions:
`test_mark_paid_payable_posts_one_entry_and_is_idempotent`,
`test_record_receipt_transitions_partial_then_paid`,
`test_issue_invoice_creates_exactly_one_receivable`,
`test_process_payroll_posts_net_once_then_paid`.

## 6.4 CRM story proof

`core/tests/test_crm_story.py::test_intake_to_send_story` is the CRM half:

- a simulated WhatsApp message (`external_id="crm-story-0001"`) creates a
  `Ticket(source=WHATSAPP, status=NEW, created_by=None)`;
- the support inbox contains it; two replies take it
  `OPEN → IN_PROGRESS`; the status POST takes it to `RESOLVED`;
- the same customer wins a **৳12,345.67** deal; `create_draft_invoice_from_won`
  produces one DRAFT invoice with one line and the exact total;
- an Eid campaign for segment `{}` resolves recipients, creates exactly **one
  PENDING** job with `payload["count"] == recipients`, sets the campaign
  `QUEUED`, and `drain_once()` moves it to `DONE` with
  `sent == recipients, failed == 0` and campaign `SENT`.

No sleeps and no wall-clock waits: each step calls the same service or view the
browser calls.

## 6.5 Query budgets

The suite treats query count as a contract, not advice.

| Surface | Budget | Test |
|---|---|---|
| Dashboard home, each role | ≤ 15 queries | `dashboard/tests/test_shell.py::test_each_role_home_stays_within_15_queries` |
| Dashboard widgets | aggregates ≤ 2 queries | `dashboard/tests/test_widgets.py::test_widget_aggregates_stay_within_two_queries` |
| `/api/dashboard/summary.json` | 1 query | `dashboard/tests/test_api.py::test_summary_is_one_query` |
| `/api/dashboard/stock.json` | 2 queries | `dashboard/tests/test_api.py::test_stock_is_two_queries` |
| `/api/dashboard/incoming.json` | 2 queries | `dashboard/tests/test_api.py::test_incoming_is_two_queries` |
| `/api/dashboard/cashflow.json` | 1 query | `dashboard/tests/test_api.py::test_cashflow_is_one_query` |
| `/api/dashboard/funnel.json` | 1 query | `dashboard/tests/test_api_full.py::test_funnel_is_one_query` |
| `/api/dashboard/leads.json` | 2 queries | `dashboard/tests/test_api_full.py::test_leads_is_two_queries` |
| `/api/dashboard/tickets.json` | 2 queries | `dashboard/tests/test_api_full.py::test_tickets_is_two_queries` |
| `/api/dashboard/festivals.json` | 1 query | `dashboard/tests/test_api_full.py::test_festivals_is_one_query` |
| Customer 360 page | ≤ 2 queries per section | `support/tests/test_customers.py::test_360_blocks_each_use_at_most_two_queries` |
| Analytics page | ≤ 15 queries, < 2 s | `dashboard/tests/test_analytics.py::test_page_stays_within_fifteen_queries`, `::test_page_renders_under_two_seconds` |
| List pages at 50 rows | ≤ 15 queries | `inventory`, `finance`, `support`, `automation` list budget tests |
| Support poll | < 100 ms, cached 3 s | `support/tests/test_inbox.py::test_poll_payload_answers_in_under_100ms` |

The cache is locmem with a 3 s TTL and is keyed by role, so a manager's payload
is never served to marketing. Tests that assert query counts clear the cache
first; a second hit is asserted to serve with zero data queries.

## 6.6 Performance assertions

The suite measures real calls with `time.perf_counter()`:

| Claim | Test | Assertion |
|---|---|---|
| Bulk send acknowledges < 2 s | `automation/tests/test_campaigns.py::test_send_now_under_two_seconds_for_500_recipients` | elapsed < 2.0 |
| Analytics page < 2 s | `dashboard/tests/test_analytics.py::test_page_renders_under_two_seconds` | elapsed < 2.0 |
| Invoice print < 2 s | `finance/tests/test_invoice.py::test_print_renders_under_two_seconds` | elapsed < 2.0 |
| Report generation < 2 s | `finance/tests/test_reports.py::test_report_generation_stays_under_two_seconds` | elapsed < 2.0 |
| 20-employee payroll < 2 s | `finance/tests/test_payroll.py::test_bulk_run_20_employees_under_two_seconds` | elapsed < 2.0 |
| 1,000-row CSV import < 2 s | `core/tests/test_csvio.py::test_1000_row_import_finishes_under_two_seconds` | elapsed < 2.0 |

These are demo-laptop/SQLite numbers. Cloud cold starts are discussed in
Chapter 5 §5.2 and Chapter 8.

## 6.7 Playwright coverage

`e2e/` has **12 spec files / 92 test cases** across two projects (`desktop`
1280×800 and `mobile` 375×812), one worker because the Django server and SQLite
are shared state:

```
Total: 92 tests in 12 files
```

| Spec | What it proves |
|---|---|
| `00_scaffold.spec.ts` | login page responds; sidebar at 1280 px and bottom nav at 375 px after login; no horizontal scroll |
| `00_styleguide.spec.ts` | the 12-component styleguide renders for a manager |
| `01_auth.spec.ts` | each role's login lands on its dashboard; wrong password stays on the form; logout clears the session |
| `02_nav_roles.spec.ts` | per-role sidebar/bottom nav and direct-URL 403s |
| `03_stock.spec.ts` | create, search, filter, adjust, export; card reflow at 375 px |
| `04_finance.spec.ts` | ledger entry + totals, budget badge, cash-flow chart/rows |
| `05_supply.spec.ts` | supplier → import order → customs → receive → stock + ledger |
| `06_tickets.spec.ts` | WhatsApp webhook appears in the polled inbox; NEW→OPEN→IN_PROGRESS; portal isolation |
| `07_pipeline.spec.ts` | create deal, move stage, WON → draft invoice |
| `08_campaign.spec.ts` | segment preview count equals the queued job toast |
| `09_festival.spec.ts` | countdown, prefill, saved draft appears in the list |
| `11_responsive.spec.ts` | no horizontal scroll at four widths; table cards; 44 px tap targets; filter bottom sheet; badge contrast; portal sweep |

The specs use named demo logins (`manager@b2bdemo.com`, `hr@b2bdemo.com`,
`support@b2bdemo.com`, `marketing@b2bdemo.com`, `rafiq@rahmantraders.com.bd`,
all `Demo12345!`) and run with Wi-Fi off. They are not part of
`scripts/verify.sh`; the Django suite is the submission gate and Playwright is
the browser evidence.

## 6.8 Screenshot evidence

Eight screenshots were captured from the golden database through a real
Playwright login and are embedded in `docs/user-manual.md`:

| File | Screen |
|---|---|
| `docs/screenshots/01-login.png` | login card |
| `docs/screenshots/02-manager-dashboard.png` | manager home: alert strip, KPIs, supply monitor, ageing donut, trend |
| `docs/screenshots/03-stock-list.png` | stock list with status filters and badges |
| `docs/screenshots/04-ledger.png` | general ledger with type/date filters and totals |
| `docs/screenshots/05-ticket-thread.png` | ticket #101 (simulated WhatsApp) conversation, facts, status and reply box |
| `docs/screenshots/06-campaign-builder.png` | four-step builder with live audience count |
| `docs/screenshots/07-festival-calendar.png` | BD festival grid, countdowns, "Create campaign" |
| `docs/screenshots/08-analytics.png` | marketing analytics with All-time range selected |

The screenshots were taken against a **copy** of `data/demo/db.sqlite3` on
`127.0.0.1:8010`, so neither the golden file nor the working `db.sqlite3` was
mutated. Dashboard numbers (stock value ৳2,641,260.00, 12 low, 5 out of stock,
50 open tickets) are the seeded values for the 2027-02-17 anchor.

## 6.9 What is not covered

- The Vercel deploy itself was smoke-tested locally with
  `config.settings_prod` and a disposable SQLite URL; no Neon project or Vercel
  account was available, so cloud latency, cron delivery and HSTS are not
  measured in this report.
- Real WhatsApp/Meta and SMS gateways are not tested because they are simulated
  by design (Chapter 7).
- No load test beyond 50-row lists and 1,000-row CSV import; the NFR scale is a
  small distributor, not a public SaaS.