# 5. Non-functional requirements

## 5.1 Compliance table

Source: `docs/requirement analysis.pdf`, "Non-Functional Requirements" 1.1–4.2.
The "where tested" column names a real test; the browser-level checks are in
`e2e/tests/` and are not part of `manage.py test`.

### 1 · Operational

| NFR | Requirement | How met | Where tested |
|---|---|---|---|
| **1.1** | Accessible via web browser on mobile, PC/laptop, tablet with internet | One responsive Django template shell; no native client; login on any viewport | `e2e/tests/11_responsive.spec.ts` (375/768/1024/1280, no horizontal scroll); `core/tests/test_css_contract.py::test_tap_token_is_44px_and_referenced_by_components` |
| **1.2** | Responsive webview on mobile/tablet | Mobile-first CSS; tables reflow to labelled cards below 768 px; 16 px inputs; 44 px tap targets; bottom nav with five slots | `core/tests/test_css_contract.py::test_table_partial_reflows_to_cards_below_768`, `::test_table_partial_emits_data_label_on_every_td`, `::test_form_inputs_use_16px_text` |
| **1.3** | Backup the specific database at the end of the day | `manage.py backup_db` uses SQLite's online backup API under WAL, writes `backups/db-YYYYMMDD-HHMMSS.sqlite3`, prunes to `--keep N`; production uses Neon restore points | `core/tests/test_backup.py::test_backup_file_opens_and_passes_integrity_check`, `::test_keep_prunes_to_exactly_n_newest_snapshots` |
| **1.4** | Real-time analytical dashboard within a few seconds | KPI cards are 1–2 indexed aggregates each, server-cached 3 s; role homes ≤15 queries; staff badge poll every 5 s | `dashboard/tests/test_api.py::test_summary_is_one_query`, `::test_all_four_endpoints_under_two_seconds`; `dashboard/tests/test_shell.py::test_poll_returns_badge_counts_for_staff` |
| **1.5** | Import product data / export analytical data on demand | CSV engine with UTF-8/BOM, dry-run validation, row/column errors, confirm-in-one-transaction; UTF-8 export streams | `core/tests/test_csvio.py::test_1000_row_import_finishes_under_two_seconds`, `::test_utf8_bom_round_trip_preserves_bengali`; `inventory/tests/test_views.py::test_export_streams_header_and_rows` |

### 2 · Performance

| NFR | Requirement | How met | Where tested |
|---|---|---|---|
| **2.1** | Handle tickets in real time without delays | Ticket creation is one insert; the inbox polls a cheap counts endpoint every 5 s while open, cached 3 s. **Honest boundary:** the refresh is ≤5 s, not a push socket | `support/tests/test_inbox.py::test_poll_payload_answers_in_under_100ms`, `::test_poll_payload_is_cached_for_three_seconds` |
| **2.2** | Deliver promotional e-mail/SMS in bulk within 2 s | The request only resolves the segment, snapshots it and inserts one `PENDING` job; delivery is the worker's job. "Send now" is bounded work, not a loop over recipients | `automation/tests/test_campaigns.py::test_send_now_under_two_seconds_for_500_recipients`; `automation/tests/test_worker.py::test_twenty_contact_email_campaign_is_done_with_twenty_rows` |
| **2.3** | Filter and show the updated analytical dashboard within 2 s | Server-rendered analytics with range chips; the AJAX fragment swaps only the chart grid; ≤15 queries; page asserted under 2 s | `dashboard/tests/test_analytics.py::test_page_renders_under_two_seconds`, `::test_page_stays_within_fifteen_queries` |
| **2.4** | Generate invoices or financial reports within 2 s | Invoice detail is a single row + prefetched lines; print is one HTML page with print CSS; reports are server-rendered with one summary query per section | `finance/tests/test_invoice.py::test_print_renders_under_two_seconds`; `finance/tests/test_reports.py::test_report_generation_stays_under_two_seconds` |
| **2.5** | Product tracking in real time without downtime | Supply monitor reads live orders with `select_related`; the shared 5 s poll refreshes counts without a full page reload; no external tracking service to go down | `supplychain/tests/test_monitor.py::test_fragment_refresh_reflects_a_status_change_on_same_route`, `::test_poll_uses_shared_helper_and_never_set_interval` |

### 3 · Security

| NFR | Requirement | How met | Where tested |
|---|---|---|---|
| **3.1** | Only operator/owner tracks products and inventory dashboards | `ROLE_ROUTES` allows stock pages to Manager + HR/Finance; Marketing and Support get 403; stock mutations are Manager-only | `inventory/tests/test_views.py::test_stock_list_role_matrix`, `::test_support_and_marketing_are_forbidden`, `::test_create_and_adjust_are_manager_only` |
| **3.2** | Only marketing team accesses analytical/automation dashboards | Marketing analytics, funnel/lead APIs, sales pipeline and campaign/rule/festival pages are Manager + Marketing only | `dashboard/tests/test_analytics.py::test_support_and_hr_are_forbidden`; `automation/tests/test_campaigns.py::test_support_and_hr_cannot_open_campaigns` |
| **3.3** | Only customer support accesses the ticket system | Ticket queue, reply, status, assign, simulate and webhooks are Manager + Support; Marketing is blocked; Customer sees only the portal | `support/tests/test_tickets.py::test_marketing_is_blocked_from_support_routes`; `support/tests/test_inbox.py::test_inbox_is_blocked_for_marketing_and_customer` |
| **3.4** | Only HR accesses financial and supply-chain dashboards | Finance/supply routes allow Manager + HR/Finance; the middleware rejects the other roles with 403 | `finance/tests/test_roles.py::test_finance_routes_follow_role_matrix`; `supplychain/tests/test_orders.py::test_supply_routes_allow_manager_and_hr_only` |

### 4 · Cultural & political

| NFR | Requirement | How met | Where tested |
|---|---|---|---|
| **4.1** | Inform about upcoming festivals/cultural events and automate campaigns | 14-event Bangladesh fixture (Victory Day, Christmas, Ramadan, Pohela Falgun, Eid-ul-Fitr, Pohela Boishakh, Eid-ul-Adha, Durga Puja…), countdown banners, one-click pre-filled campaign builder | `automation/tests/test_festivals.py::test_marketing_banner_shows_next_festival_and_create_link`, `::test_countdown_days_for_fixed_dates` |
| **4.2** | No political requirements anticipated | No political entity, route or field exists; the route inventory test proves the surface area | `core/tests/test_routes.py::test_every_project_url_name_is_mapped` (no political module); not applicable by design |

### A note on the Manager role

NFR 3.1–3.4 name the functional team that owns each area. The **Manager** is the
owner/admin role and is granted oversight of every module (the permission matrix
in `planning/01-architecture.md` §5 marks it ● almost everywhere). Read the NFRs
as excluding the *other* functional roles — Marketing cannot open inventory or
tickets, HR cannot open campaigns, Support cannot open finance — not as removing
the owner's break-glass oversight. The 403 tests assert exactly that exclusion.

## 5.2 How the 2-second claims are measured

The suite uses `time.perf_counter()` around the real request or service call
and asserts `< 2.0`:

```python
started = time.perf_counter()
response = self.client.get(url)
elapsed = time.perf_counter() - started
self.assertLess(elapsed, 2.0)
```

Those measurements run on the demo laptop with SQLite at `--scale minimal` or
with the 50-SKU demo fixtures. They are **not** a cloud latency guarantee. On
Vercel a cold start can add hundreds of milliseconds to the first request; the
NFR is defended by (a) warm function instances, (b) 1–2-query payloads,
(c) a 3 s server cache, and (d) the localhost demo path. This caveat is stated
again in Chapter 8 and in the viva answers rather than hidden behind a green
test.

## 5.3 Requirement ↔ mechanism summary

| Requirement theme | Primary mechanism |
|---|---|
| Responsive, all-ages UI | Hand-written mobile-first CSS, 12 reusable components, large targets, plain labels |
| Speed | Indexed aggregates, `select_related`, 3 s cache, bounded request work, worker outbox |
| Backup | SQLite online backup locally; Neon restore points in production |
| Role isolation | One `RoleRouteMiddleware` + 124-name map; templates hide links, middleware enforces |
| Culture | Seeded BD festival calendar + campaign prefill |
| Integration honesty | Real webhook contract and enum; simulated WhatsApp/SMS transport; live e-mail via console/SMTP |