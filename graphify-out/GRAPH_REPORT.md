# Graph Report - Project  (2026-12-09)

## Corpus Check
- 495 files · ~229,076 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 9 file(s) not represented in the graph (top: .csv 5, (none) 2, .example 1)

## Summary
- 4080 nodes · 10245 edges · 203 communities (122 shown, 81 thin omitted)
- Extraction: 88% EXTRACTED · 12% INFERRED · 0% AMBIGUOUS · INFERRED: 1192 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Demo Data Seeding
- Dashboard Services & Tests
- ERP Money-Trail Proof
- Inventory Models & Tests
- Accounts Model & Auth Tests
- Campaign Builder & Tests
- User Model & Roles
- Migrations & Automation Tests
- CSV Streaming & Loyalty
- Campaign Segment Preview
- Notification Outbox & Logs
- Sales Pipeline Forms
- Product Design Concepts
- Festival CRUD & Tests
- Inventory JSON & Forms
- CSV Import Engine
- CSV Coercion Helpers
- Poll Badges & Inventory Admin
- URL Routing & Middleware
- Navigation & Context
- Seed Determinism & Fixtures
- Invoice Forms & Billing
- Django Core
- Run Rules Py
- Festivalevent
- Customer Support
- Ui Py
- Test Views Py
- Fbv Equivalent Of
- Automation Models Py
- Accesstests
- Csv Import Upload
- Fingerprint
- Pagination Partial
- Analyticsapifixture
- Base Layout Template
- Setup
- Commit Rows
- Employee
- Test Importers Py
- B2b Operator Business
- Ordercreatetests
- Automation Api Py
- Order Header Supplier
- Core Init Py
- Create Edit A
- Services Rules Py
- Django Utils Dateparse
- Agingbuckettests
- Customerresolutiontests
- Accounts Apps Py
- Movementhistorytests
- Return The Next
- Inboxtestcase
- Amount Str
- Activity A Market
- Atomic
- Avg First Response
- Accesstests
- Dashboard Views Analytics
- Alerts Badge
- Create Order
- Month Start
- Publicpagetests
- Dashboard Api Py
- Portaltestcase
- Testcase
- Views Inbox Py
- Reporttestcase
- Pipelinetestcase
- Invoice Print Sheet
- Csv Response
- App Js
- Accounts Admin Py
- Dashboard Init Py
- Alert Drill Down
- Agent Identity Chip
- Add Line
- Views Portal Py
- Accounts Forms Py
- Area Filter All
- Test Css Contract
- Demo Rehearsal Notes
- Need An Account
- Charts Js
- Customermodeltests
- One Upcoming Festival
- Mixins Py
- Login
- Budgetadmin
- Accounts Services Py
- Badgecontracttests
- Active Rules
- Bangladeshi Taka Money
- Package Json
- Backup Db Py
- Count Subquery
- Report Chapter 3
- Hmac
- Test Backup Py
- Testcase
- Ticket Status Source
- Advanced Filter Panel
- Add Festival Primary
- Customerdirectorytestcase
- Campaigntestbase
- Reports Py
- Backupcommandtests
- Csvcontracttests
- Chattogram Coordinates Marker
- Helpers Ts
- Settle
- Loginform
- Campaignlisttests
- Return File Level
- Django Forms
- Vercel Neon Deploy
- Credentialsfor
- Services Intake Py
- Cellerror
- Csvimportviewtests
- Cron Worker Endpoint
- Report Chapter 2
- Five Second Polling
- Ledgerviewtests
- Hr Quick Links
- Vercel Json
- Loginflowtests
- Passwordvalidatortests
- Jobpagetests
- Get Spec
- Bucket Series
- Employeeform
- Supplychain Admin Py
- Automation Admin Py
- Allowed Roles
- Project Url Names
- Visual Language Strata
- Scripts
- Passwordresetflowtests
- Return A Get
- Gridwidgetparser
- Manager For A
- Loginthrottletests
- Testcase
- Festivalruleidempotencytests
- Festivalevent Model
- Css Check Sh
- 00 Login Layout
- Invoicelineform
- Staff Creates A
- Client Ip
- Commitresult
- Project Url Names
- Baseinvoicelineformset
- Support Hero Open
- Run Sh
- Test Sh
- Mobile Bottom Navigation
- Campaign Scheduler Component
- Phase 5 Bug
- Phase 6 Documentation
- Chart Card Component
- Django Messages Toast
- Modal Bottom Sheet
- Topbar Partial

## God Nodes (most connected - your core abstractions)
1. `Role` - 120 edges
2. `role_required()` - 104 edges
3. `RoleTestCase` - 103 edges
4. `Ticket` - 101 edges
5. `Customer` - 96 edges
6. `StockItem` - 89 edges
7. `Campaign` - 72 edges
8. `SalesOpportunity` - 69 edges
9. `SalesStage` - 68 edges
10. `Supplier` - 67 edges

## Surprising Connections (you probably didn't know these)
- `Marketing Analytics Page (All-time view)` --references--> `marketing_analytics()`  [INFERRED]
  docs/screenshots/08-analytics.png → dashboard/views_analytics.py
- `Taka Tick Prefix Rendering Artifact` --references--> `compact()`  [INFERRED]
  docs/screenshots/08-analytics.png → static/js/charts.js
- `_pipeline_find_existing()` --uses--> `SalesOpportunity`  [INFERRED]
  core/importers.py → sales/models.py
- `_ledger_find_existing()` --uses--> `LedgerEntry`  [INFERRED]
  core/importers.py → finance/models.py
- `reset_demo_rows()` --uses--> `User`  [INFERRED]
  core/management/commands/seed_demo.py → accounts/models.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Money Trail: Stock to Order to Ledger to Invoice to Receipt** — docs_report_04_data_model_stock_item, docs_report_04_data_model_supply_order, docs_report_04_data_model_ledger_entry, docs_report_04_data_model_invoice_receivable_invariant, docs_report_04_data_model_payable_receivable, docs_report_06_testing_evidence_money_trail_test [EXTRACTED 1.00]
- **CRM Flow: Simulated WhatsApp to Ticket to Campaign to Worker DONE** — planning_01_architecture_simulated_whatsapp_intake, docs_report_04_data_model_ticket, docs_report_04_data_model_campaign, docs_report_03_architecture_outbox_worker, docs_report_06_testing_evidence_crm_story_test [EXTRACTED 1.00]
- **Role Isolation: One Middleware, One Route Map, One Matrix Test** — docs_report_03_architecture_role_route_middleware, docs_report_02_requirements_traceability_role_routes, docs_testing_role_matrix_harness, planning_01_architecture_role_matrix [EXTRACTED 1.00]
- **Password reset flow pages** — templates_accounts_password_reset_form_form_page, templates_accounts_password_reset_done_done_page, templates_accounts_password_reset_email_email_body, templates_accounts_password_reset_subject_subject_line, templates_accounts_password_reset_confirm_confirm_page, templates_accounts_password_reset_complete_complete_page [EXTRACTED 1.00]
- **Campaign to delivery pipeline (build, queue, track, log)** — templates_automation_campaign_form_campaign_builder, templates_automation_campaign_list_campaign_list_page, templates_automation_job_detail_job_detail_page, templates_automation_job_list_job_list_page, templates_automation_log_list_send_log_page, templates_automation__job_progress_job_progress_panel, automation_notification_job_queue [INFERRED 0.95]
- **Two-phase CSV import screens** — templates_core_import_review_review_page, templates_core_import_done_done_page, core_two_phase_import_flow [EXTRACTED 1.00]
- **HR dashboard finance widget composition** — templates_dashboard_home_hr, templates_dashboard_widgets_payroll_panel, templates_dashboard_widgets_overdue_receivables, templates_dashboard_widgets_payables_due, templates_dashboard_widgets_cashflow_chart, templates_dashboard_widgets_invoice_stats, templates_dashboard_widgets_budget_list [EXTRACTED 1.00]
- **Server-rendered chart config family consumed by charts.js** — templates_dashboard_widgets_aging_chart, templates_dashboard_widgets_cashflow_chart, templates_dashboard_analytics_charts, templates_dashboard_widgets_cashflow_chart_progressive_enhancement [INFERRED 0.85]
- **Dashboard fragment poll and refresh family** — templates_dashboard_base, templates_dashboard_base_badge_poll, templates_dashboard_widgets_alert_strip, templates_dashboard_widgets_cashflow_chart, templates_dashboard_widgets_alert_strip_fragment_swap_contract [INFERRED 0.85]
- **Payables/Receivables Aging + Record-Payment Flow** — templates_finance_aging_payables, templates_finance_aging_receivables, templates_finance_aging__aging_row, templates_finance_aging__aging_donut, templates_finance_aging__payment_drawer, templates_finance_aging__drawer_script [EXTRACTED 1.00]
- **Invoice Lifecycle (list -> new -> detail)** — templates_finance_invoice_list, templates_finance_invoice_form, templates_finance_invoice_detail, templates_finance__base [INFERRED 0.85]
- **Support Dashboard Widget Set** — templates_dashboard_widgets__support_hero, templates_dashboard_widgets__support_stats, templates_dashboard_widgets__thread_list, templates_dashboard_widgets__ticket_sources [INFERRED 0.85]
- **Payroll Processing Flow (Employees to Payslip to Ledger)** — templates_finance_payroll_employee_list_employee_list, templates_finance_payroll_employee_form_employee_form, templates_finance_payroll_list_payroll_list, templates_finance_payroll_list_payroll_run_flow, templates_finance_payroll_payslip_payslip, templates_finance_ledger_list_ledger_list [EXTRACTED 0.95]
- **Inventory Audit and Replenishment Surface** — templates_inventory_stock_list_stock_list, templates_inventory_stock_detail_stock_detail, templates_inventory_movement_history_movement_history, templates_inventory_stock_needs_import_stock_needs_import, templates_inventory_stock_import_stock_import, templates_inventory_stock_report_stock_report [INFERRED 0.85]
- **Shared UI Component Partials (Design System)** — templates_partials__badge_badge, templates_partials__field_field, templates_partials__empty_empty, templates_partials__filters_filters, templates_partials__messages_messages, templates_partials__modal_modal, templates_partials__chart_card_chart_card [EXTRACTED 1.00]
- **Reports Suite (Hub, Range Bar, Three Report Screens)** — templates_reports_hub_page, templates_reports__range_bar_component, templates_reports_finance_report_page, templates_reports_sales_report_page, templates_reports_support_report_page [EXTRACTED 1.00]
- **Supply Order Lifecycle Flow (List → Form → Detail → Monitor)** — templates_supplychain_order_list_page, templates_supplychain_order_form_page, templates_supplychain_order_detail_page, templates_supplychain_monitor_page, templates_supplychain_monitor_board_component [INFERRED 0.85]
- **Sales Pipeline Screens Sharing Stage and Deal Data** — templates_sales_pipeline_page, templates_sales__deal_card_component, templates_partials__pipeline_component, templates_sales_opportunity_detail_page, templates_sales_opportunity_form_page, templates_sales_loyal_list_page [INFERRED 0.75]
- **Support Agent Inbox-to-Ticket Flow** — templates_support_inbox, templates_support__inbox_list, templates_support_ticket_list, templates_support_ticket_detail, templates_support_ticket_create, templates_support_simulate [INFERRED 0.85]
- **Customer Portal Self-Service Flow** — templates_support_portal_home, templates_support_portal_offers, templates_support_portal_ticket_form, templates_support_portal_ticket_detail, templates_support_portal_ticket_missing [INFERRED 0.85]
- **Agent Ticket Triage Controls** — templates_support_ticket_detail, templates_support_ticket_detail_ticket_status_transition, templates_support_ticket_detail_ticket_assignment, templates_support_ticket_detail_quick_replies [EXTRACTED 1.00]
- **CPM critical path (zero slack) A-B-C-F-G-N-P-Q totaling 43 units** — docs_cpm_and_pert_activity_a, docs_cpm_and_pert_activity_b, docs_cpm_and_pert_activity_c, docs_cpm_and_pert_activity_f, docs_cpm_and_pert_activity_g, docs_cpm_and_pert_activity_n, docs_cpm_and_pert_activity_p, docs_cpm_and_pert_activity_q [INFERRED 0.95]
- **Parallel design and build block between requirement analysis and delivery (C, D, E, F, H, I, J, K, L)** — docs_cpm_and_pert_activity_c, docs_cpm_and_pert_activity_d, docs_cpm_and_pert_activity_e, docs_cpm_and_pert_activity_f, docs_cpm_and_pert_activity_h, docs_cpm_and_pert_activity_i, docs_cpm_and_pert_activity_j, docs_cpm_and_pert_activity_k, docs_cpm_and_pert_activity_l [INFERRED 0.85]
- **Six-phase project implementation plan (Phase 1 to Phase 6, 9 weeks total)** — docs_cpm_and_pert_phase_1, docs_cpm_and_pert_phase_2, docs_cpm_and_pert_phase_3, docs_cpm_and_pert_phase_4, docs_cpm_and_pert_phase_5, docs_cpm_and_pert_phase_6 [EXTRACTED 1.00]
- **Non-Functional Requirement Taxonomy** — docs_requirement_analysis_non_functional_requirements, docs_requirement_analysis_operational_requirements, docs_requirement_analysis_performance_requirements, docs_requirement_analysis_security_requirements, docs_requirement_analysis_cultural_political_requirements [EXTRACTED 1.00]
- **Five Functional Requirement Areas** — docs_requirement_analysis_functional_requirements, docs_requirement_analysis_inventory_supply_chain_information, docs_requirement_analysis_financial_report_generation, docs_requirement_analysis_ticket_system_management, docs_requirement_analysis_analytical_dashboard_usage, docs_requirement_analysis_marketing_automation_scheduling [EXTRACTED 1.00]
- **Actor-to-Dashboard Access Matrix** — docs_requirement_analysis_role_based_access_control, docs_requirement_analysis_actor_b2b_operator, docs_requirement_analysis_actor_marketing_team, docs_requirement_analysis_actor_customer_support_team, docs_requirement_analysis_actor_hr, docs_requirement_analysis_actor_business_owner_manager [EXTRACTED 1.00]
- **Ticket Handling Flow** — docs_use_case_and_class_diagram_uc_view_create_ticket, docs_use_case_and_class_diagram_uc_response_to_open_ticket, docs_use_case_and_class_diagram_uc_send_complain_updates_to_customer, docs_use_case_and_class_diagram_uc_update_ticket_status, docs_use_case_and_class_diagram_uc_contact_with_customer, docs_use_case_and_class_diagram_customersupport, docs_use_case_and_class_diagram_ticket [INFERRED 0.85]
- **Reporting Use-Case Suite** — docs_use_case_and_class_diagram_uc_reporting, docs_use_case_and_class_diagram_uc_report_transaction, docs_use_case_and_class_diagram_uc_report_sales_and_inventory, docs_use_case_and_class_diagram_uc_report_trend_and_sales, docs_use_case_and_class_diagram_uc_generate_invoices, docs_use_case_and_class_diagram_uc_report_client_satisfaction [INFERRED 0.85]
- **ERP Module Structure** — docs_use_case_and_class_diagram_erpmodule, docs_use_case_and_class_diagram_stock, docs_use_case_and_class_diagram_supplychain, docs_use_case_and_class_diagram_finance, docs_use_case_and_class_diagram_supplyorder, docs_use_case_and_class_diagram_payable, docs_use_case_and_class_diagram_receivable [EXTRACTED 1.00]
- **Nautical Cartography Identity System** — docs_design_tidal_ledger_cover_wordmark, docs_design_tidal_ledger_cover_compass_dial_motif, docs_design_tidal_ledger_cover_chattogram_coordinates, docs_design_tidal_ledger_cover_route_bar [INFERRED 0.85]
- **Engineering-Plate Typographic System** — docs_design_tidal_ledger_cover_display_type, docs_design_tidal_ledger_cover_microtype_system, docs_design_tidal_ledger_cover_ledger_serial, docs_design_tidal_ledger_cover_plate_frame [INFERRED 0.85]
- **Data-Texture Baseline Band** — docs_design_tidal_ledger_cover_tick_strip_texture, docs_design_tidal_ledger_cover_route_bar, docs_design_tidal_ledger_cover_histogram [INFERRED 0.75]
- **Email + Password Credential Authentication Flow** — docs_screenshots_01_login_email_field, docs_screenshots_01_login_password_field, docs_screenshots_01_login_login_button, docs_screenshots_01_login_admin_provisioning_notice [EXTRACTED 0.95]
- **Maritime Chart Brand Panel Composition** — docs_screenshots_01_login_flow_wordmark, docs_screenshots_01_login_compass_dial, docs_screenshots_01_login_tide_chart_motif, docs_screenshots_01_login_plate_metadata [INFERRED 0.85]
- **Manager Dashboard KPI Band (alert triage + four headline metrics)** — docs_screenshots_02_manager_dashboard_alert_strip, docs_screenshots_02_manager_dashboard_stock_value_kpi, docs_screenshots_02_manager_dashboard_in_transit_orders_kpi, docs_screenshots_02_manager_dashboard_cash_position_kpi, docs_screenshots_02_manager_dashboard_open_tickets_kpi, docs_screenshots_02_manager_dashboard_reorder_stock_cta [INFERRED 0.85]
- **Application Shell (sidebar + top bar + global search + identity)** — docs_screenshots_02_manager_dashboard_manager_dashboard_view, docs_screenshots_02_manager_dashboard_sidebar_navigation, docs_screenshots_02_manager_dashboard_topbar, docs_screenshots_02_manager_dashboard_global_search, docs_screenshots_02_manager_dashboard_user_identity_chip [EXTRACTED 1.00]
- **Stock Triage Flow (quick chips + advanced filters + table + status badges)** — docs_screenshots_03_stock_list_quick_filter_pills, docs_screenshots_03_stock_list_advanced_filter_panel, docs_screenshots_03_stock_list_stock_table, docs_screenshots_03_stock_list_stock_status_badges [INFERRED 0.85]
- **Row Anatomy of a Stock Entry (identity, quantity, threshold, location, supplier, verdict)** — docs_screenshots_03_stock_list_product_cell_identity, docs_screenshots_03_stock_list_reorder_threshold, docs_screenshots_03_stock_list_location_column, docs_screenshots_03_stock_list_supplier_country_sublabel, docs_screenshots_03_stock_list_stock_status_badges [EXTRACTED 1.00]
- **Filter-to-Totals Ledger Reading Flow** — docs_screenshots_04_ledger_filter_bar, docs_screenshots_04_ledger_type_chips, docs_screenshots_04_ledger_entries_table, docs_screenshots_04_ledger_inflow_outflow_columns, docs_screenshots_04_ledger_filtered_totals_scope [INFERRED 0.85]
- **B2B Manager ERP App Shell (Sidebar + Top Bar + Content)** — docs_screenshots_04_ledger_sidebar_nav, docs_screenshots_04_ledger_topbar, docs_screenshots_04_ledger_general_ledger_page, docs_screenshots_04_ledger_teal_primary_palette [INFERRED 0.85]
- **Ticket Conversation Flow (thread, bubbles, composer)** — docs_screenshots_05_ticket_thread_conversation_card, docs_screenshots_05_ticket_thread_inbound_message_bubble, docs_screenshots_05_ticket_thread_outbound_message_bubble, docs_screenshots_05_ticket_thread_reply_composer [EXTRACTED 1.00]
- **Right-Rail Ticket Context (facts, status, header badges)** — docs_screenshots_05_ticket_thread_ticket_facts_panel, docs_screenshots_05_ticket_thread_status_transition_control, docs_screenshots_05_ticket_thread_ticket_header, docs_screenshots_05_ticket_thread_whatsapp_channel_badge [INFERRED 0.85]
- **Assisted Reply Flow (quick replies, composer, toast)** — docs_screenshots_05_ticket_thread_quick_reply_chips, docs_screenshots_05_ticket_thread_reply_composer, docs_screenshots_05_ticket_thread_toast_confirmation [INFERRED 0.85]
- **Live Audience Segmentation Flow** — docs_screenshots_06_campaign_builder_audience_step, docs_screenshots_06_campaign_builder_loyal_customers_toggle, docs_screenshots_06_campaign_builder_area_filter, docs_screenshots_06_campaign_builder_deal_stage_filter, docs_screenshots_06_campaign_builder_live_audience_preview [EXTRACTED 1.00]
- **Campaign Creation Wizard Steps** — docs_screenshots_06_campaign_builder_audience_step, docs_screenshots_06_campaign_builder_channel_step, docs_screenshots_06_campaign_builder_message_step, docs_screenshots_06_campaign_builder_schedule_step [EXTRACTED 1.00]
- **Shared Application Shell Chrome** — docs_screenshots_06_campaign_builder_grouped_sidebar_navigation, docs_screenshots_06_campaign_builder_global_search_bar, docs_screenshots_06_campaign_builder_breadcrumb_navigation, docs_screenshots_06_campaign_builder_owner_manager_role_badge [INFERRED 0.85]
- **Festival-to-Campaign Planning Flow** — docs_screenshots_07_festival_calendar_festival_calendar_page, docs_screenshots_07_festival_calendar_festival_day_markers, docs_screenshots_07_festival_calendar_upcoming_festival_list, docs_screenshots_07_festival_calendar_campaign_prefill_workflow, docs_screenshots_07_festival_calendar_campaigns_cross_link [INFERRED 0.85]
- **ERP Application Shell Composition** — docs_screenshots_07_festival_calendar_festival_calendar_page, docs_screenshots_07_festival_calendar_sidebar_navigation, docs_screenshots_07_festival_calendar_global_search, docs_screenshots_07_festival_calendar_user_account_chip, docs_screenshots_07_festival_calendar_add_festival_cta [EXTRACTED 1.00]
- **Marketing Analytics Chart Suite** — docs_screenshots_08_analytics_sales_trend_chart, docs_screenshots_08_analytics_demand_by_period_chart, docs_screenshots_08_analytics_pipeline_funnel_chart, docs_screenshots_08_analytics_lead_sources_chart [EXTRACTED 1.00]
- **ERP Sidebar Information Architecture** — docs_screenshots_08_analytics_sidebar_navigation, docs_screenshots_08_analytics_dashboard_nav_group, docs_screenshots_08_analytics_inventory_supply_nav_group, docs_screenshots_08_analytics_finance_invoices_nav_group, docs_screenshots_08_analytics_reports_nav_group [EXTRACTED 1.00]
- **Range-Chip Chart Refresh Flow** — docs_screenshots_08_analytics_period_filter, docs_screenshots_08_analytics_sales_trend_chart, docs_screenshots_08_analytics_demand_by_period_chart, docs_screenshots_08_analytics_pipeline_funnel_chart, docs_screenshots_08_analytics_lead_sources_chart, docs_screenshots_08_analytics_charts_refresh_in_place [INFERRED 0.95]

## Communities (203 total, 81 thin omitted)

### Community 0 - "Demo Data Seeding"
Cohesion: 0.03
Nodes (43): _owned_customer_emails(), _owned_user_emails(), reset_demo_rows(), budgets_this_month(), payroll_snapshot(), InvoiceLineInline, BudgetForm, Meta (+35 more)

### Community 1 - "Dashboard Services & Tests"
Cohesion: 0.04
Nodes (37): _budget_ledger_type(), budget_overruns(), _cached(), cached_cashflow_12m(), cached_festivals(), cached_funnel(), cached_incoming_orders(), cached_leads() (+29 more)

### Community 2 - "ERP Money-Trail Proof"
Cohesion: 0.05
Nodes (29): MoneyTrailTestCase, FinanceType, Receivable, Meta, budget_spent(), cashflow_series(), _counterparty_name(), create_invoice() (+21 more)

### Community 3 - "Inventory Models & Tests"
Cohesion: 0.06
Nodes (35): ReportsTestCase, StockCsvUpsertTests, OrderKind, OrderStatus, Supplier, Meta, SupplierKind, SupplyOrder (+27 more)

### Community 4 - "Accounts Model & Auth Tests"
Cohesion: 0.05
Nodes (16): Migration, Role, AccountsRoleMatrixTests, AutomationRoleMatrixTests, RoleTestCase, assert_route_matrix(), CrmStoryTestCase, RoleRequiredInitTests (+8 more)

### Community 5 - "Campaign Builder & Tests"
Cohesion: 0.05
Nodes (9): BuilderTests, CampaignRoleTests, ConfirmModalTests, SendLogRoleTests, HarnessSelfTests, AgingRoleAndBudgetTests, InvoiceScreenTestCase, BudgetViewTests (+1 more)

### Community 6 - "User Model & Roles"
Cohesion: 0.06
Nodes (14): User, Meta, _at(), Command, _fixture_fields(), _fixture_path(), _money(), _month_end() (+6 more)

### Community 7 - "Migrations & Automation Tests"
Cohesion: 0.05
Nodes (12): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+4 more)

### Community 8 - "CSV Streaming & Loyalty"
Cohesion: 0.06
Nodes (28): csv_stream(), write_csv(), LoyaltyTestCase, _areas(), _filter_chips(), loyal_customers(), loyal_export(), _loyal_rows() (+20 more)

### Community 9 - "Campaign Segment Preview"
Cohesion: 0.06
Nodes (29): serialize_recipient(), serialize_segment_preview(), _area_choices(), CampaignForm, Meta, Campaign, CampaignChannel, CampaignStatus (+21 more)

### Community 10 - "Notification Outbox & Logs"
Cohesion: 0.07
Nodes (29): NotificationJob, JobStatus, Meta, RecipientLog, Meta, _channel(), _claim_next(), _error_text() (+21 more)

### Community 11 - "Sales Pipeline Forms"
Cohesion: 0.06
Nodes (22): FollowUpForm, OpportunityForm, Meta, StageMoveForm, follow_up(), _can_view_invoices(), _card(), _create_invoice() (+14 more)

### Community 12 - "Product Design Concepts"
Cohesion: 0.09
Nodes (48): Password reset flow, Audience segment resolver, Campaign builder four-step flow, Festival-driven campaign prefill, Nightly rule evaluation pass, Notification job queue and worker, {name} / {company} placeholder personalisation, Automation rule types (festival offer, email/SMS blast, low stock) (+40 more)

### Community 13 - "Festival CRUD & Tests"
Cohesion: 0.05
Nodes (8): FestivalCrudTests, FestivalPageTests, WrapperRouteTests, RoleRequiredMixinTests, RouteGatingMapTests, SearchStubTests, AccessTests, SimulatePageTests

### Community 14 - "Inventory JSON & Forms"
Cohesion: 0.06
Nodes (24): serialize_stock_item(), StockAdjustForm, StockItemForm, Meta, StockStatus, _active_filters(), _csv_rows(), _Echo (+16 more)

### Community 15 - "CSV Import Engine"
Cohesion: 0.07
Nodes (19): CsvImportError, CsvRow, StubImportSpec, get_spec(), _drop_pending(), _get_pending(), import_type(), _import_url() (+11 more)

### Community 16 - "CSV Coercion Helpers"
Cohesion: 0.10
Nodes (25): clean_text(), _coerce_stock(), _coerce_supplier(), CsvFieldError, CsvRowError, parse_bool(), parse_date(), parse_decimal() (+17 more)

### Community 17 - "Poll Badges & Inventory Admin"
Cohesion: 0.07
Nodes (14): poll_counts(), StockItemAdmin, StockMovementAdmin, StockItem, Meta, StockMovement, Meta, apply_import_receipt() (+6 more)

### Community 18 - "URL Routing & Middleware"
Cohesion: 0.06
Nodes (10): LedgerEntryForm, cashflow(), _chip_url(), _financial_queryset(), ledger_create(), ledger_export(), _ledger_export_rows(), ledger_list() (+2 more)

### Community 19 - "Navigation & Context"
Cohesion: 0.06
Nodes (11): nav(), _page_title(), grouped_nav(), BaseContractTests, build_request(), LoginShellTests, NavRegistryTests, render_base() (+3 more)

### Community 20 - "Seed Determinism & Fixtures"
Cohesion: 0.06
Nodes (16): SeedDeterminismTests, SeedPresentationTests, DashboardApiFixture, PerformanceTests, DashboardFixtureMixin, EmptyDatabaseTests, NoNPlusOneTests, QueryBudgetTests (+8 more)

### Community 21 - "Invoice Forms & Billing"
Cohesion: 0.07
Nodes (20): customer_invoices(), InvoiceForm, Invoice, Meta, InvoiceStatus, _filtered_invoices(), _filtered_total(), invoice_create() (+12 more)

### Community 22 - "Django Core"
Cohesion: 0.07
Nodes (22): aging_bucket(), aging_payload(), cashflow_payload(), _json_number(), _month_label(), serialize_budget(), serialize_ledger(), aging_data() (+14 more)

### Community 23 - "Run Rules Py"
Cohesion: 0.09
Nodes (9): Command, run_active_rules(), run_rule(), BlastRuleTests, FestivalTriggerTests, RuleRoleTests, RuleTestBase, RuleViewTests (+1 more)

### Community 24 - "Festivalevent"
Cohesion: 0.08
Nodes (19): FestivalEvent, FestivalKind, Meta, countdown_days(), countdown_label(), suggest_campaign(), upcoming(), FestivalBannerTests (+11 more)

### Community 25 - "Customer Support"
Cohesion: 0.06
Nodes (43): Customer Support, Manager (Actor), Marketing Team, Retail/General Users, System AI, B2BManagementSystem, CRMModule, Customer (+35 more)

### Community 26 - "Ui Py"
Cohesion: 0.08
Nodes (13): badge_class(), dmy(), dot_label(), field_control(), _normalise(), taka(), ui_attr(), BadgeClassTests (+5 more)

### Community 27 - "Test Views Py"
Cohesion: 0.10
Nodes (7): InventoryViewTestCase, StockCreateTests, StockDetailTests, StockExportTests, StockListTests, StockPermissionTests, StockReportTests

### Community 28 - "Fbv Equivalent Of"
Cohesion: 0.11
Nodes (29): role_required(), hr_only_view(), TicketAssignForm, TicketReplyForm, TicketStatusForm, _allowed_transitions(), _apply_filters(), _filter_chips() (+21 more)

### Community 29 - "Automation Models Py"
Cohesion: 0.08
Nodes (15): AutomationRule, AutomationType, Meta, AutomationRuleTests, CampaignTests, FestivalEventTests, NotificationJobTests, _form_initial() (+7 more)

### Community 30 - "Accesstests"
Cohesion: 0.10
Nodes (6): AccessTests, CashflowEndpointTests, DashboardWiringTests, IncomingEndpointTests, StockEndpointTests, SummaryEndpointTests

### Community 31 - "Csv Import Upload"
Cohesion: 0.10
Nodes (31): CSV Import Upload Page, Global Search Page (M4 stub), Module Stub Page, Marketing Analytics Dashboard, Analytics Chart Grid Fragment, Chart Data Table Fallback Inside details, Analytics Range Chip In-Place Refresh, Dashboard Shell Base Template (+23 more)

### Community 32 - "Fingerprint"
Cohesion: 0.07
Nodes (5): _fingerprint(), _seed(), SeedRuleShapeTests, SeedVolumeTests, StockItemStatusTests

### Community 33 - "Pagination Partial"
Cohesion: 0.09
Nodes (27): Pagination Partial, Sales Pipeline Partial, Chart Skeleton Partial, Stat Card Partial, Table Partial with Mobile Card Reflow, Ticket Thread Partial, Toast Partial, Reports Range Bar Partial (+19 more)

### Community 34 - "Analyticsapifixture"
Cohesion: 0.11
Nodes (9): AnalyticsApiFixture, CacheTests, FestivalsEndpointTests, FunnelEndpointTests, LeadsEndpointTests, PerformanceTests, ServiceBudgetTests, TicketsEndpointTests (+1 more)

### Community 35 - "Base Layout Template"
Cohesion: 0.15
Nodes (34): Base Layout Template, Recent Purchases Dashboard Widget, Supply Monitor Dashboard Widget, Team and Security Summary Widget, Status Badge Partial, Empty State Partial, Pagination Partial, Supplier Form Page (+26 more)

### Community 36 - "Setup"
Cohesion: 0.08
Nodes (3): JobEvidenceFilterTests, LogTestBase, SendLogPageTests

### Community 37 - "Commit Rows"
Cohesion: 0.15
Nodes (7): commit_rows(), _natural_key_value(), read_csv(), validate_rows(), csv_bytes(), CsvEngineTests, upload_file()

### Community 38 - "Employee"
Cohesion: 0.09
Nodes (6): _employee(), EmployeeCrudTests, PayrollBulkRunTests, PayrollProcessTests, PayrollRoleAndCoverageTests, PayrollStatsAndPayslipTests

### Community 39 - "Test Importers Py"
Cohesion: 0.13
Nodes (9): csv_bytes(), ImportViewTests, load_sample(), RowErrorTests, sample_path(), SampleImportTests, SeedMixin, ThroughputTests (+1 more)

### Community 40 - "B2b Operator Business"
Cohesion: 0.09
Nodes (29): B2B Operator / Business Owner Actor, Business Owner / Manager Actor, Customer Support Team Actor, HR Actor, Marketing Team Actor, Use Analytical Dashboard, Bulk Email and SMS Delivery, Festival-Based Campaign Scheduling (+21 more)

### Community 41 - "Ordercreatetests"
Cohesion: 0.12
Nodes (7): OrderCreateTests, OrderListTests, ReceiveTests, RoleAndEdgeTests, SupplierViewTests, SupplyBase, TransitionTests

### Community 42 - "Automation Api Py"
Cohesion: 0.09
Nodes (13): _iso(), _job_channel(), log_summary(), serialize_campaign(), serialize_log_row(), _campaign_choices(), _export_url(), _filter_values() (+5 more)

### Community 43 - "Order Header Supplier"
Cohesion: 0.11
Nodes (19): SupplyOrderForm, Meta, can_receive(), _filtered_orders(), _get_order(), _item_rows(), order_create(), order_detail() (+11 more)

### Community 44 - "Core Init Py"
Cohesion: 0.09
Nodes (10): _badge_groups(), _festival_weeks(), poll(), _pipeline_stages(), search(), styleguide(), _styleguide_context(), StyleguideForm (+2 more)

### Community 45 - "Create Edit A"
Cohesion: 0.10
Nodes (14): SupplierForm, Meta, _active_filter(), _active_filters(), _csv_rows(), _Echo, _export_url(), _filter_chips() (+6 more)

### Community 46 - "Services Rules Py"
Cohesion: 0.13
Nodes (16): _clean_channel(), _created_by(), _fail(), _festival_campaign_name(), _local_date(), _require_int(), _require_text(), RuleRunResult (+8 more)

### Community 47 - "Django Utils Dateparse"
Cohesion: 0.11
Nodes (13): _clean(), covered_stock_ids(), _filtered_movements(), _filtered_needs(), _movement_chips(), _movement_filters(), _needs_chips(), _needs_filters() (+5 more)

### Community 48 - "Agingbuckettests"
Cohesion: 0.11
Nodes (6): AgingBucketTests, AgingChartAssetsTests, AgingEndpointTests, AgingTestBase, PaymentDrawerTests, ReminderTests

### Community 49 - "Customerresolutiontests"
Cohesion: 0.14
Nodes (4): CustomerResolutionTests, IdempotencyTests, IngestTestCase, WebhookAuthTests

### Community 50 - "Accounts Apps Py"
Cohesion: 0.07
Nodes (9): AccountsConfig, AutomationConfig, CoreConfig, DashboardConfig, FinanceConfig, InventoryConfig, SalesConfig, SupplychainConfig (+1 more)

### Community 51 - "Movementhistorytests"
Cohesion: 0.15
Nodes (3): MovementHistoryTests, NeedsImportTests, ReportAndExportTests

### Community 54 - "Amount Str"
Cohesion: 0.11
Nodes (13): amount_str(), default_granularity(), granularity_chips(), _aging_rows(), _bucket_rows(), _export_urls(), _ledger_totals(), _report_data() (+5 more)

### Community 55 - "Activity A Market"
Cohesion: 0.11
Nodes (25): Activity A - Market/Product Research (O=3.2, M=4, P=4.8, TE=4, sigma^2=0.0711), Activity B - Requirement Analysis (O=8, M=10, P=12, TE=10, sigma^2=0.4444), Activity C - UI/UX Design for ERP Module (O=3.2, M=4, P=4.8, TE=4, sigma^2=0.0711), Activity D - UI/UX Design for CRM Module (O=2.4, M=3, P=3.6, TE=3, sigma^2=0.0400), Activity E - Database Design for ERP & CRM Module (O=0.8, M=1, P=1.2, TE=1, sigma^2=0.0044), Activity F (duration 2, ES/EF 18-20, critical), Activity G (duration 1, ES/EF 20-21, critical), Activity H (duration 1, ES/EF 18-19, LS/LF 20-21) (+17 more)

### Community 56 - "Atomic"
Cohesion: 0.15
Nodes (5): queue_campaign(), drain_once(), DrainOnceTests, RunWorkerCommandTests, WorkerTestBase

### Community 57 - "Avg First Response"
Cohesion: 0.09
Nodes (14): avg_first_response(), format_seconds(), my_open_threads(), oldest_unanswered(), open_threads(), pending_customer_threads(), ticket_source_counts(), _age_label() (+6 more)

### Community 58 - "Accesstests"
Cohesion: 0.16
Nodes (6): AccessTests, AnalyticsFixture, BudgetTests, EmptyDataTests, PageTests, WidgetLinkTests

### Community 59 - "Dashboard Views Analytics"
Cohesion: 0.15
Nodes (15): _as_date(), _bucket(), _bucket_sum(), _chart(), _demand(), _lead_sources(), marketing_analytics(), _month_bounds() (+7 more)

### Community 60 - "Alerts Badge"
Cohesion: 0.11
Nodes (21): Alerts Badge, B2B Manager ERP, Dashboard Nav Group, Deals Created in Range, Demand by Period Chart, Enquiries by Intake Channel, Finance & Invoices Nav Group, Global Search (customers, products, tickets) (+13 more)

### Community 61 - "Create Order"
Cohesion: 0.21
Nodes (3): create_order(), receive_order(), SupplyChainServiceTests

### Community 62 - "Month Start"
Cohesion: 0.13
Nodes (13): month_start(), normalise_granularity(), shift_months(), _export_urls(), _funnel_rows(), _invoice_queryset(), _latest_unit_prices(), _report_data() (+5 more)

### Community 63 - "Publicpagetests"
Cohesion: 0.08
Nodes (6): PublicPageTests, RouteSweepTests, SettingsContractTests, StaffJsonTests, UrlNameTests, UserModelTests

### Community 64 - "Dashboard Api Py"
Cohesion: 0.12
Nodes (11): aging_config(), _money(), _month_label(), serialize_cashflow(), serialize_funnel(), serialize_incoming_orders(), serialize_leads(), serialize_stock_item() (+3 more)

### Community 67 - "Views Inbox Py"
Cohesion: 0.16
Nodes (19): _age_chips(), _age_window(), _apply_filters(), _base_queryset(), _build_poll_payload(), _first_staff_reply(), _format_seconds(), inbox() (+11 more)

### Community 71 - "Invoice Print Sheet"
Cohesion: 0.17
Nodes (22): Invoice Print Sheet (A4), New Ledger Entry Page, post_ledger() Posting Service, General Ledger List Page, Employee Create/Edit Form, Payroll Employees List Page, Payroll Runs List Page, Payslip Print Sheet (+14 more)

### Community 72 - "Csv Response"
Cohesion: 0.14
Nodes (11): csv_response(), parse_range(), preset_chips(), query_with(), url_with_query(), _count_rows(), _export_urls(), _first_response_hours() (+3 more)

### Community 73 - "App Js"
Cohesion: 0.20
Nodes (20): closeModal(), countUp(), csrfToken(), dismissToast(), el(), init(), initBoxes(), initDropdowns() (+12 more)

### Community 74 - "Accounts Admin Py"
Cohesion: 0.11
Nodes (8): AccountAdmin, SalesOpportunityAdmin, StageEventAdmin, StageEventInline, CustomerAdmin, TicketAdmin, TicketMessageAdmin, TicketMessageInline

### Community 75 - "Dashboard Init Py"
Cohesion: 0.12
Nodes (8): active_offers(), supply_monitor(), team_summary(), _customer_context(), home(), _manager_context(), poll(), _trend_payload()

### Community 76 - "Alert Drill Down"
Cohesion: 0.13
Nodes (18): Alert Drill-down Links (Low stock / Out of stock / Overdue shipments), Amber Alert Strip (12 low, 5 out of stock, 0 overdue shipments), Alerts Count Badge (67), BDT Taka Currency Display Convention (৳ prefix, 2 decimals), Cash Position KPI (৳ -3,817,003.00 receivables less payables), Global Search Field (customers, products, tickets), In-Transit Orders KPI (7 orders, 0 past expected date), Four-up KPI Stat Card Grid (+10 more)

### Community 77 - "Agent Identity Chip"
Cohesion: 0.14
Nodes (17): Agent Identity Chip (Fahim Hassan, Customer Support), Ticket Thread Screen (Support Agent View), Back to Inbox Action, Channel-Agnostic Intake (WhatsApp-originated Tickets), Conversation Timeline Card, Global Search Bar (customers, products, tickets), Inbound Customer Message Bubble (left, grey), Outbound Agent Reply Bubble (right, mint) (+9 more)

### Community 79 - "Views Portal Py"
Cohesion: 0.16
Nodes (12): _customer(), _customer_offers(), _format_when(), _initials(), portal_home(), portal_offers(), _portal_thread(), portal_ticket_create() (+4 more)

### Community 80 - "Accounts Forms Py"
Cohesion: 0.12
Nodes (5): ProfileForm, Meta, logout_view(), profile_view(), stub_page()

### Community 81 - "Area Filter All"
Cohesion: 0.13
Nodes (17): Area Filter (All Areas), Audience Segmentation Filter Stack, Step 1: Audience, Breadcrumb (Dashboard / Campaigns / New), Campaign Builder Screen (New Campaign), Campaign Name Field with Seasonal Placeholder, Channel Radio-Card Selector (Email / SMS / Email + SMS), Step 2: Channel (+9 more)

### Community 82 - "Test Css Contract"
Cohesion: 0.16
Nodes (5): css_files(), CssTokenContractTests, rule_body(), strip_root_blocks(), TapAndInputContractTests

### Community 83 - "Demo Rehearsal Notes"
Cohesion: 0.18
Nodes (17): Demo Rehearsal Notes (WP-5.8), Offline Rehearsal with Zero External Requests, Seed Anchor vs Wall-Clock Date Gap, Demo Fallback Plan F1-F7, Ten-Minute Demo Script, Playwright QA Report (WP-5.6), Responsive and Badge Assertions (11_responsive), Playwright Browser Suite (12 Specs) (+9 more)

### Community 84 - "Need An Account"
Cohesion: 0.14
Nodes (16): "Need an account? Ask your administrator." (Admin-Provisioned Accounts), "B2B Manager" Product Badge with Teal Diamond Mark, Dark Editorial Brand Panel (Left Plate), Circular Nautical Compass / Radar Dial Instrument, "CRM + ERP" Category Label, Email Field (focused, placeholder you@company.com), "FLOW" Oversized Display Wordmark, Full-Width "Log in" Primary CTA (+8 more)

### Community 85 - "Charts Js"
Cohesion: 0.22
Nodes (17): alpha(), buildOptions(), compact(), findConfig(), initCharts(), initOne(), styleDatasets(), taka() (+9 more)

### Community 87 - "One Upcoming Festival"
Cohesion: 0.20
Nodes (11): serialize_festival(), serialize_festivals(), cashflow(), festivals(), funnel(), incoming(), _json(), leads() (+3 more)

### Community 88 - "Mixins Py"
Cohesion: 0.13
Nodes (5): _has_role(), decorator(), _wrapped(), RoleRequiredMixin, ManagerOnlyView

### Community 89 - "Login"
Cohesion: 0.18
Nodes (4): MobileLayoutTests, PollEndpointTests, QueryBudgetTests, RoleDispatchTests

### Community 90 - "Budgetadmin"
Cohesion: 0.15
Nodes (8): BudgetAdmin, EmployeeAdmin, InvoiceAdmin, InvoiceLineAdmin, LedgerEntryAdmin, PayableAdmin, PayrollRunAdmin, ReceivableAdmin

### Community 91 - "Accounts Services Py"
Cohesion: 0.19
Nodes (3): build_password_reset_url(), create_staff_account(), CreateStaffAccountTests

### Community 92 - "Badgecontracttests"
Cohesion: 0.12
Nodes (4): BadgeContractTests, MotionAndFocusContractTests, NoNativeDialogTests, TableContractTests

### Community 93 - "Active Rules"
Cohesion: 0.14
Nodes (7): active_rules(), customer_tickets(), next_festival(), scheduled_campaigns(), ClickThroughTests, _marketing_context(), _trend_chips()

### Community 94 - "Bangladeshi Taka Money"
Cohesion: 0.15
Nodes (14): Bangladeshi Taka (৳) Money Formatting, Ledger Entries Table (Date, Type, Description, Counterparty, Inflow, Outflow), Colored Entry-Type Badge (Sales receipt, Purchase payment, Logistics), Export CSV Action in Filter Bar, Ledger Filter Bar (Counterparty, Type, Date Range, Apply/Reset), General Ledger Screen, Split Inflow / Outflow Amount Columns with Signed Currency, Primary "New entry" Action (Header + Top Bar) (+6 more)

### Community 95 - "Package Json"
Cohesion: 0.13
Nodes (7): description, devDependencies, @playwright/test@^1.49.0, name, private, version, @playwright/test

### Community 97 - "Count Subquery"
Cohesion: 0.17
Nodes (5): _count_subquery(), _stock_value_subquery(), _sum_subquery(), summary(), StockValueTests

### Community 98 - "Report Chapter 3"
Cohesion: 0.21
Nodes (15): Report Chapter 3: Architecture, Security Posture: Sessions, CSP-adjacent Headers, Object Filtering, Service Layer with Atomic Invariants, Report Chapter 4: Data Model, Invoice to Exactly One Receivable Invariant, LedgerEntry with One-of Payable/Receivable/Payroll Link, Payable and Receivable Aging Buckets, StockItem with Recomputed Status (+7 more)

### Community 99 - "Hmac"
Cohesion: 0.22
Nodes (7): _error(), _ingest_payload(), messenger_webhook(), ticket_simulate(), _token_is_valid(), _webhook(), whatsapp_webhook()

### Community 103 - "Ticket Status Source"
Cohesion: 0.18
Nodes (6): serialize_tickets(), serialize_ticket_brief(), serialize_ticket_counts(), serialize_ticket_sla(), serialize_ticket_source_rows(), serialize_ticket_status_rows()

### Community 104 - "Advanced Filter Panel"
Cohesion: 0.23
Nodes (13): Advanced Filter Panel (Status / Location / Supplier), Location Column (Warehouse Names), Inventory Page Header (Eyebrow, Title, Count, CTAs), Product Cell (Name Link + SKU Subline), Stock Quick-Filter Pills (All / Low / Out / Imports), Reorder Threshold Cue ('reorder at N'), Grouped ERP Sidebar Navigation, Stock List Screen (Inventory) (+5 more)

### Community 105 - "Add Festival Primary"
Cohesion: 0.19
Nodes (13): Add Festival Primary CTA, Bangladesh Festival Calendar Dataset (14 upcoming), Campaigns Cross-Link Button, Festival Calendar Page, Festival Category Taxonomy (National Day vs Festival), Festival Day Markers (Victory Day, Christmas), Global Search Bar (customers, products, tickets), Marketing Section Context (Dashboard / Festival calendar breadcrumb with MARKETING eyebrow) (+5 more)

### Community 108 - "Reports Py"
Cohesion: 0.18
Nodes (4): hub_cards(), preset_key(), quarter_start(), reports_hub()

### Community 110 - "Csvcontracttests"
Cohesion: 0.19
Nodes (4): CsvContractTests, DemoDataSpecTests, _run_seed(), SeedCommandTests

### Community 111 - "Chattogram Coordinates Marker"
Cohesion: 0.26
Nodes (12): Chattogram Coordinates Marker (22 20N 91 50E), Compass / Astrolabe Dial Motif, Tidal Ledger Cover Plate (Plate 00 — Cover), B2B Business Management · CRM + ERP Positioning Line, Condensed Grotesque Display Title, Deep Petrol, Bone, Sage and Amber Duotone Palette, Outline Histogram / Skyline Bar Row, BDT · LEDGER 0147 Serial Metadata (+4 more)

### Community 112 - "Helpers Ts"
Cohesion: 0.19
Nodes (7): BOTTOM_NAV_SELECTOR, Credentials, FIXTURE_PATH, FixtureEntry, IntakePayload, postIntake(), SIDEBAR_SELECTOR

### Community 113 - "Settle"
Cohesion: 0.23
Nodes (9): settle(), ensureLedgerEntry(), ensureStockItem(), firstHref(), resolveStaffExtraTargets(), resolveTargets(), TAP_SELECTOR, Target (+1 more)

### Community 114 - "Loginform"
Cohesion: 0.24
Nodes (5): LoginForm, LoginFormTests, _landing_url(), login_view(), _safe_next()

### Community 116 - "Return File Level"
Cohesion: 0.18
Nodes (3): validate_headers(), RegistryTests, SupplierCsvUpsertTests

### Community 117 - "Django Forms"
Cohesion: 0.17
Nodes (3): BaseSupplyOrderItemFormSet, SupplyOrderItemForm, Meta

### Community 118 - "Vercel Neon Deploy"
Cohesion: 0.23
Nodes (12): Vercel + Neon Deploy Guide, Report Chapter 1: Introduction, Problem Statement: Scattered B2B Facts, Two-Tier Backup: SQLite Snapshot and Neon Restore Points, Report Chapter 7: Deployment, Restore Runbook, Two-Tier Restore Procedure, Customer Portal Isolated to Rahman Traders (+4 more)

### Community 119 - "Credentialsfor"
Cohesion: 0.23
Nodes (10): credentialsFor(), loginAs(), readFixture(), Role, ROLES, DASHBOARD_TITLE, ROLE_LABEL, EXPECTATIONS (+2 more)

### Community 120 - "Services Intake Py"
Cohesion: 0.24
Nodes (5): create_external_ticket(), _customer_for(), _find_customer(), normalize_phone(), _ticket_title()

### Community 121 - "Cellerror"
Cohesion: 0.20
Nodes (4): CellError, _chunks(), _mark_existing_rows(), RowResult

### Community 123 - "Cron Worker Endpoint"
Cohesion: 0.29
Nodes (9): Cron Worker Endpoint /worker/run/, Outbox Queue and drain_once Worker, Master Plan Decision Log D1-D10, Master Plan, Planning 01: Software Architecture, backup_db SQLite Online Backup Command, NotificationJob Outbox Table, Simulated WhatsApp/Messenger Intake Webhook (+1 more)

### Community 124 - "Report Chapter 2"
Cohesion: 0.24
Nodes (11): Report Chapter 2: Requirements Traceability, ROLE_ROUTES: 124 Gated Route Names, 21 Use Cases Mapped to Route and Test, RoleRouteMiddleware, CRM Intake-to-Send Story Test, Report Chapter 6: Testing Evidence, assert_route_matrix Test Harness, Testing Guide (+3 more)

### Community 125 - "Five Second Polling"
Cohesion: 0.25
Nodes (11): Five-Second Polling Endpoints, NFR Compliance Table (Requirement to Mechanism to Test), Report Chapter 5: NFR Compliance, Two-Second Claims Measured on Localhost SQLite, Query Budget Contracts, Integration Boundary: Real vs Simulated, Report Chapter 8: Conclusion and Future Work, Future Work Ranked by Value per Effort (+3 more)

### Community 127 - "Hr Quick Links"
Cohesion: 0.31
Nodes (11): HR Quick Links Dashboard Widget, Ranked Stat Card Grid Widget, Shared Finance App Shell Template, Budget Edit Page, Budgets List Page, Cash Flow Page, Invoice Detail Page, New Invoice Form Page (+3 more)

### Community 128 - "Vercel Json"
Cohesion: 0.18
Nodes (10): includeFiles, maxDuration, runtime, buildCommand, crons, framework, functions, api/index.py (+2 more)

### Community 132 - "Get Spec"
Cohesion: 0.24
Nodes (3): get_spec(), ImportSpec, _safe_label()

### Community 133 - "Bucket Series"
Cohesion: 0.28
Nodes (5): bucket_series(), period_key(), period_keys(), period_label(), _sales_rows()

### Community 134 - "Employeeform"
Cohesion: 0.22
Nodes (4): EmployeeForm, Meta, employee_create(), employee_edit()

### Community 135 - "Supplychain Admin Py"
Cohesion: 0.28
Nodes (4): SupplierAdmin, SupplyOrderAdmin, SupplyOrderItemAdmin, SupplyOrderItemInline

### Community 136 - "Automation Admin Py"
Cohesion: 0.39
Nodes (5): AutomationRuleAdmin, CampaignAdmin, FestivalEventAdmin, NotificationJobAdmin, RecipientLogAdmin

### Community 137 - "Allowed Roles"
Cohesion: 0.25
Nodes (3): allowed_roles(), role_allowed(), RoleRouteMiddleware

### Community 138 - "Project Url Names"
Cohesion: 0.25
Nodes (3): project_url_names(), walk(), RouteCoverageTests

### Community 139 - "Visual Language Strata"
Cohesion: 0.32
Nodes (8): Visual Language: Strata, Seal, Tally Marks, Tidal Ledger Visual Philosophy, Campaign with JSON Segment and Snapshotted Payload, Four-Step Campaign Builder, Design Tokens: Slate Base with Teal Accent, Mobile-First Rules and Button/Chip Targets, Twelve-Component UI Library, Planning 02: UX and Design System Specification

### Community 140 - "Scripts"
Cohesion: 0.25
Nodes (8): scripts, install-browsers, report, test, test:desktop, test:mobile, test:scaffold, test:styleguide

### Community 148 - "Festivalevent Model"
Cohesion: 0.40
Nodes (6): FestivalEvent Model, Planning 04: Demo Data Specification, Bangladesh Festival Calendar (14 Events), Seed Load Order and FK Back-Fill Passes, Deterministic Seed 20260347 with Anchor 2027-02-17, Golden Demo Database (data/demo/db.sqlite3)

### Community 149 - "Css Check Sh"
Cohesion: 0.47
Nodes (4): report_file(), css-check.sh script, section(), verify.sh script

### Community 157 - "Support Hero Open"
Cohesion: 0.50
Nodes (4): Support Hero Open-Ticket Widget, Today's Service Level Support Stats Widget, My Open Threads Dashboard Widget, Inbox by Source Strip Widget

## Ambiguous Edges - Review These
- `Supply Monitor Dashboard Widget` → `Team and Security Summary Widget`  [AMBIGUOUS]
  templates/dashboard/widgets/_supply_monitor.html · relation: conceptually_related_to
- `Activity E - Database Design for ERP & CRM Module (O=0.8, M=1, P=1.2, TE=1, sigma^2=0.0044)` → `Activity L (duration 2, ES/EF 17-19, LS/LF 18-20)`  [AMBIGUOUS]
  docs/cpm and pert.pdf · relation: conceptually_related_to
- `Provide Inventory or Supply Chain Information` → `HR Actor`  [AMBIGUOUS]
  docs/requirement analysis.pdf · relation: conceptually_related_to
- `Make suggestions` → `Reporting`  [AMBIGUOUS]
  docs/use-case and class diagram.pdf · relation: references

## Knowledge Gaps
- **99 isolated node(s):** `Tidal Ledger Visual Philosophy`, `Report Chapter 1: Introduction`, `Master Plan`, `Lane A Blockers and Observations`, `Demo Fallback Plan F1-F7` (+94 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1310 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **81 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Role` connect `Accounts Model & Auth Tests` to `Demo Data Seeding`, `Dashboard Services & Tests`, `Inventory Models & Tests`, `Campaign Builder & Tests`, `User Model & Roles`, `Migrations & Automation Tests`, `CSV Streaming & Loyalty`, `Notification Outbox & Logs`, `Festival CRUD & Tests`, `Testcase`, `Navigation & Context`, `Seed Determinism & Fixtures`, `Invoice Forms & Billing`, `Django Core`, `Run Rules Py`, `Festivalevent`, `URL Routing & Middleware`, `Fbv Equivalent Of`, `Automation Models Py`, `Accesstests`, `Analyticsapifixture`, `Test Importers Py`, `Automation Api Py`, `Inboxtestcase`, `Amount Str`, `Accesstests`, `Dashboard Views Analytics`, `Month Start`, `Publicpagetests`, `Portaltestcase`, `Testcase`, `Views Inbox Py`, `Csv Response`, `Dashboard Init Py`, `Views Portal Py`, `Customermodeltests`, `One Upcoming Festival`, `Mixins Py`, `Login`, `Active Rules`, `Count Subquery`, `Reports Py`?**
  _High betweenness centrality (0.081) - this node is a cross-community bridge._
- **Are the 70 inferred relationships involving `Role` (e.g. with `UserCustomerLinkTests` and `CampaignTests`) actually correct?**
  _`Role` has 70 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Tidal Ledger Visual Philosophy`, `Report Chapter 1: Introduction`, `Master Plan` to the rest of the system?**
  _99 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Demo Data Seeding` be split into smaller, more focused modules?**
  _Cohesion score 0.02947658402203857 - nodes in this community are weakly interconnected._
- **Why does `RoleTestCase` connect `Accounts Model & Auth Tests` to `Demo Data Seeding`, `Dashboard Services & Tests`, `ERP Money-Trail Proof`, `Inventory Models & Tests`, `Campaign Builder & Tests`, `Migrations & Automation Tests`, `CSV Streaming & Loyalty`, `Campaign Segment Preview`, `Festival CRUD & Tests`, `Return A Get`, `Festivalruleidempotencytests`, `Navigation & Context`, `Seed Determinism & Fixtures`, `Django Core`, `Run Rules Py`, `Festivalevent`, `Test Views Py`, `Analyticsapifixture`, `Setup`, `Commit Rows`, `Employee`, `Test Importers Py`, `Ordercreatetests`, `Agingbuckettests`, `Inboxtestcase`, `Atomic`, `Reporttestcase`, `Pipelinetestcase`, `Customerdirectorytestcase`, `Campaigntestbase`, `Csvimportviewtests`, `Ledgerviewtests`?**
  _High betweenness centrality (0.068) - this node is a cross-community bridge._

### Low-confidence Hints
_AMBIGUOUS edges — the extractor was unsure. Verify before acting on these._

- **What is the exact relationship between `Supply Monitor Dashboard Widget` and `Team and Security Summary Widget`?**
  _Edge tagged AMBIGUOUS (relation: conceptually_related_to) - confidence is low._
- **What is the exact relationship between `Activity E - Database Design for ERP & CRM Module (O=0.8, M=1, P=1.2, TE=1, sigma^2=0.0044)` and `Activity L (duration 2, ES/EF 17-19, LS/LF 18-20)`?**
  _Edge tagged AMBIGUOUS (relation: conceptually_related_to) - confidence is low._