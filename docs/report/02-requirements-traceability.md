# 2. Requirements traceability

## 2.1 Method

The use-case figure in `docs/use-case and class diagram.pdf` contains **21 use
cases** across five actors: **Customer Support**, **Retail/General Users**,
**Marketing Team**, **System AI** and **Manager**. The figure is a scanned
image, so the names below were read from a 300 dpi render of page 2 and kept in
their original spelling; the parenthetical gloss explains what the team built
for ambiguous names.

For each use case the table gives:

- the **route** as Django reverses it (`namespace:name`) and the concrete path;
- one **real test** that exercises the use case, named in the
  `<file>.py::<test_name>` form exactly as it appears in the suite
  (815 tests at final gate).

Route names come from `ROLE_ROUTES` in `core/gating.py` (124 names) and are the
same identifiers the middleware gates. Tests come from the Django suite, not
from the Playwright specs; the browser suite is summarised in Chapter 6.

## 2.2 Use case → route → test

| # | Actor (diagram) | Use case (diagram) | Route (name → path) | Test (file::method) |
|---|---|---|---|---|
| 1 | Manager, HR/Finance | **Manage Order** | `supplychain:order_list` → `/supply/orders/`; `supplychain:order_status` → `/supply/orders/<pk>/status/`; `supplychain:order_receive` → `/supply/orders/<pk>/receive/` | `supplychain/tests/test_orders.py::test_legal_transition_posts_and_redirects` |
| 2 | Customer Support | **Response to open ticket** | `support:ticket_reply` → `/support/<pk>/reply/` | `support/tests/test_tickets.py::test_reply_appends_message_and_moves_new_open_in_progress` |
| 3 | Customer Support, Manager | **Contact with customer** | `support:ticket_create` → `/support/new/`; `support:customer_detail` → `/support/customers/<pk>/` | `support/tests/test_tickets.py::test_staff_creates_ticket_for_customer` |
| 4 | Manager, System AI | **Calculate fundings** (cash position / burn) | `finance:cashflow` → `/finance/cashflow/`; `finance:finance_overview` → `/finance/` | `finance/tests/test_services.py::test_cashflow_series_splits_inflow_and_outflow` |
| 5 | Customer Support, Retail/General Users | **View/create ticket** | `support:ticket_create` → `/support/new/`; `support:portal_ticket_create` → `/c/tickets/new/` | `support/tests/test_portal.py::test_create_ticket_forces_session_customer` |
| 6 | Customer Support | **Send complain updates to customer** | `support:ticket_reply` → `/support/<pk>/reply/` | `support/tests/test_tickets.py::test_internal_note_is_hidden_from_customer` |
| 7 | Customer Support | **update ticket staus** *(status)* | `support:ticket_status` → `/support/<pk>/status/` | `support/tests/test_tickets.py::test_manager_can_close_and_reopen` |
| 8 | Marketing Team, Retail/General Users | **Get/Send Offers and warnings** | `support:portal_offers` → `/c/offers/`; alert strip on `/` | `support/tests/test_portal.py::test_offers_page_lists_sent_campaigns_with_recipient_log` |
| 9 | Marketing Team | **View Marketing Campaigns** | `automation:campaign_list` → `/automation/campaigns/` | `automation/tests/test_campaigns.py::test_list_shows_status_badges_and_scheduled_column` |
| 10 | Marketing Team | **Manage Campaigns and recommendation** | `automation:campaign_create` → `/automation/campaigns/new/`; `automation:festival_suggest_campaign` → `/automation/festivals/suggest-campaign/` | `automation/tests/test_festivals.py::test_suggest_campaign_prefills_festival_greeting_and_lead_time` |
| 11 | System AI | **Make suggestions** (rule-driven campaign) | `automation:rule_list` → `/automation/rules/`; `automation:rule_run` → `/automation/rules/<pk>/run/` | `automation/tests/test_rules.py::test_due_festival_creates_one_campaign_and_queues_it` |
| 12 | Manager, Customer Support | **Report client satisfaction** | `support:reports_support` → `/support/reports/` | `finance/tests/test_reports.py::test_ticket_report_resolution_rate_and_first_response` |
| 13 | Manager, HR/Finance | **Track Supplies** | `supplychain:order_monitor` → `/supply/monitor/` | `supplychain/tests/test_monitor.py::test_board_shows_in_transit_and_customs_plus_local_placed` |
| 14 | Manager, HR/Finance | **Manage Funds** | `finance:finance_overview` → `/finance/`; `finance:ledger_list` → `/finance/ledger/` | `finance/tests/test_ledger.py::test_ledger_totals_equal_sum_inflow_minus_sum_outflow` |
| 15 | Manager | **Manage Security** | `admin:index` → `/admin/`; `accounts:profile_edit` → `/account/profile/` | `core/tests/test_nav.py::test_admin_namespace_is_manager_gated` |
| 16 | Manager | **Reporting** | `core:reports_hub` → `/reports/` | `finance/tests/test_reports.py::test_hub_cards_follow_role_visibility` |
| 17 | Manager, HR/Finance | **Generate Invoices** («extends» Reporting) | `finance:invoice_create` → `/finance/invoices/new/`; `finance:invoice_print` → `/finance/invoices/<pk>/print/` | `finance/tests/test_invoice.py::test_create_with_lines_stores_decimal_subtotal_tax_and_total` |
| 18 | Manager, HR/Finance | **Report Transaction** | `finance:reports_finance` → `/finance/reports/` | `finance/tests/test_reports.py::test_finance_totals_match_direct_orm_sums` |
| 19 | Manager, Marketing Team | **Report Sales and Inventory** | `sales:reports_sales` → `/sales/reports/`; `inventory:stock_report` → `/inventory/report/` | `finance/tests/test_reports.py::test_sales_report_inventory_value_and_totals` |
| 20 | Manager, Marketing Team | **Report trend and sales** | `dashboard:marketing_analytics` → `/marketing/analytics/` | `dashboard/tests/test_analytics.py::test_range_changes_bucket_count` |
| 21 | Manager, HR/Finance | **Resource Management** | `finance:payroll_list` → `/finance/payroll/`; `finance:employee_list` → `/finance/payroll/employees/` | `finance/tests/test_payroll.py::test_bulk_run_20_employees_under_two_seconds` |

**Coverage: 21 of 21 use cases mapped; 0 TBD cells.**

### Notes on the ambiguous names

- **"Make suggestions" / "Manage Campaigns and recommendation."** The proposal
  sketch implies an automated recommendation engine. The built version is
  honest about what it is: `AutomationRule` is a small rule engine
  (`festival_offer`, `email_blast`, `sms_blast`, `low_stock_alert`) that runs
  nightly or on demand and creates a campaign; the festival "Create campaign"
  button is the human-in-the-loop recommendation. There is no machine-learning
  model, and the report does not claim one.
- **"Manage Security."** There is no separate user-administration screen. Role
  changes are performed in Django admin (`/admin/`, manager-only), while
  password/profile self-service lives at `/account/profile/`. The enforcement
  point for page access is `core.middleware.RoleRouteMiddleware`, not the admin
  site.
- **"Get/Send Offers and warnings."** "Offers" is the customer portal
  (`/c/offers/`, fed by a `RecipientLog` row from a sent campaign). "Warnings"
  is the dashboard alert strip (low stock, out of stock, overdue shipments) on
  the role home page.
- **Use case 3 vs 5.** Both create tickets. Use case 3 is the staff-initiated
  "contact/log a call for a customer" path; use case 5 includes the customer's
  own portal form. The route names differ (`support:ticket_create` vs
  `support:portal_ticket_create`) even though the model is the same.

## 2.3 Functional requirements cross-check

The ten functional requirements in `docs/requirement analysis.pdf` fall inside
the 21 use cases above:

| FR | Requirement | Covered by use cases |
|---|---|---|
| 1.1 | Manager filters demand and supply | 13 (Track Supplies), 19 (Report Sales and Inventory) |
| 1.2 | Generate a list of products needing import | 1 (Manage Order), 13 (Track Supplies) |
| 1.3 | HR collects updated supply-chain data | 1 (Manage Order), 13 (Track Supplies) |
| 2.1 | Owner generates invoices for clients | 17 (Generate Invoices) |
| 2.2 | HR generates daily/weekly/monthly financial reports | 16 (Reporting), 18 (Report Transaction) |
| 2.3 | HR generates a most-sold-products list | 19 (Report Sales and Inventory) |
| 3.1 | Support responds to opened tickets | 2, 6, 7 |
| 3.2 | Clients create new tickets | 5 (View/create ticket) |
| 4.1 | Marketing finds loyal/long-term clients | 8 (Offers), 20 (Report trend and sales) |
| 4.2 | Marketing finds demand and sales trends | 19, 20 |

## 2.4 How to reproduce this table

```bash
# every route name and its allow-list
.venv/bin/python manage.py shell -c "from core.gating import ROLE_ROUTES; print(len(ROLE_ROUTES))"

# every test method in a file
grep -n "def test_" support/tests/test_tickets.py

# prove the route map is complete (124 mapped, 0 untested)
.venv/bin/python manage.py test core.tests.test_routes --settings=config.settings_test
```

The completeness assertion lives in
`core/tests/test_routes.py::test_every_project_url_name_is_mapped` and
`::test_every_mapped_route_is_exercised_by_one_app_matrix`; the number 124 is
printed by the test, not maintained by hand.