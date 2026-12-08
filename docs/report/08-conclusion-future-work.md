# 8. Conclusion and future work

## 8.1 What was delivered

The system is a complete, demoable CRM + ERP for a small Bangladeshi B2B
importer/distributor, not a set of disconnected screens:

- **Inventory and supply chain.** Stock list with low-stock alerts and CSV
  import/export, a generated needs-import list, international and local
  purchase orders with line items, a live shipment monitor, and a receive
  action that updates stock and posts the purchase ledger exactly once.
- **Finance.** General ledger with inflow/outflow and filters, payables and
  receivables with ageing buckets and partial receipts, invoice creation with
  line items and a print-ready A4 sheet, payroll runs and payslips, budgets,
  and daily/weekly/monthly reports with CSV export.
- **Support.** Unified inbox across WhatsApp, Messenger, e-mail, phone and
  portal, threaded replies with internal notes, a legal status workflow,
  assignment, canned responses, a customer directory with 360 view, and a
  customer portal that only ever sees the signed-in customer's records.
- **Marketing.** Analytics with range chips, seven-stage pipeline, loyal-customer
  ranking, a 14-event Bangladesh festival calendar, a four-step campaign
  builder with live audience preview, one-click queueing, a durable outbox and
  a per-recipient send log, plus a small automation-rule engine.
- **Platform.** Five-role isolation enforced in middleware across 124 routes,
  session auth, a deterministic golden dataset, an 815-test Django suite, 12
  Playwright specs, and a Vercel + Neon deploy kit with a cron-driven worker.

The 21 use cases in the submitted diagram are mapped to a route and a real test
in Chapter 2 with no TBD cells. The money trail balances to the paisa
(৳1,500 in, ৳1,500 out, net ৳0) and the CRM story runs from a simulated WhatsApp
message to a `DONE` campaign job without a sleep or a wall-clock wait.

## 8.2 Limitations (stated, not hidden)

### 1. No per-unit cost column

`StockItem` has no `unit_cost`. Stock value on the dashboard is an
approximation: `quantity × unit_price of the newest SupplyOrderItem` for that
item, or zero when there is no purchase history. This is **not** FIFO, LIFO or
weighted average cost, and it does not reflect freight, customs duty or
write-offs. The UI label is simply "Stock value"; this report and the code
docstring label the number an approximation. A real cost layer needs a
`StockLot` or moving-average table.

### 2. Cache-based intake idempotency

WhatsApp/Messenger dedupe is keyed on the optional `external_id` and stored in
Django's cache for 24 hours (`support/services_intake.py`). A cache flush, a
process restart in a multi-process deployment, or expiry after 24 hours can
create a duplicate ticket for the same provider message. A durable mapping
needs an indexed `external_id` column (or a `ProviderMessage` table) with a
unique constraint. The schema was frozen for the assignment, so this is
documented rather than silently patched.

### 3. Single-tenant

There is no `Organisation`/`Tenant` model and no row-level tenant key. One
deployment serves one company. Running two companies would require a tenant FK
on every business table, tenant-aware querysets and an onboarding flow; role
isolation is not tenant isolation.

### 4. SMS gateway is simulated

SMS "delivery" writes a `RecipientLog` with an explicit simulated marker. There
is no gateway account, no delivery receipt and no per-message cost. SMS segment
maths (160 characters) is real. E-mail is live through console (offline) or
SMTP/Gmail; WhatsApp/Messenger transport is simulated behind a real webhook
contract.

### 5. Other honest boundaries

- **Polling, not push.** Tickets, badges, the monitor and job progress refresh
  every 5 s. The requirement is "within a few seconds"; a socket would be a
  different architecture and is not needed.
- **No generated PDF.** Invoices and payslips are print-ready HTML; "Download
  PDF" is the browser's print-to-PDF. A real PDF file would add ReportLab or a
  headless browser.
- **Accrual payables are not created in the UI.** The payables screen lists,
  ages and settles bills; a bill is seeded or created in Django admin. There is no "new supplier bill" form.
- **Invoice → receivable is a service invariant, not a database FK.** Exactly
  one receivable is created by `issue_invoice()` and re-issuing reuses it, but
  the schema does not enforce the cardinality.
- **Vercel cold starts can exceed 2 s.** The NFR measurements are localhost
  with SQLite; warm serverless requests are fast because each card is 1–2
  queries and cached 3 s, but a cold function can add latency. The demo
  therefore runs locally.
- **No load test beyond demo scale.** Fifty-row lists and a 1,000-row CSV
  import are covered; a public-SaaS workload is not.

## 8.3 Future work

Ordered by value per unit of effort:

1. **Durable intake idempotency.** Add `Ticket.external_id` (unique per source)
   and a `ProviderMessage` table, then keep the cache as a fast path. This is
   the smallest change with the largest correctness payoff.
2. **Cost layer.** Add `StockLot` (quantity, unit_cost, received_at) or a
   moving-average `StockItem.avg_cost`, and value stock from lots. Backfill
   from existing `SupplyOrderItem` rows.
3. **Real provider adapters.** Implement Meta WhatsApp Cloud API signature
   verification and a BD SMS gateway behind the existing `TicketSource` and
   `NotificationJob` contracts; keep the simulator as a dev adapter.
4. **Multi-tenant organisations.** Tenant FK + middleware scoping + per-tenant
   backups, only if the product is ever sold to more than one company.
5. **Push updates.** Server-Sent Events or Channels for ticket/job progress
   once the deployment has an always-on process (not Vercel functions).
6. **Generated documents.** ReportLab invoice/payslip PDFs and a real e-mail
   attachment, with the HTML print view kept as the zero-dependency fallback.
7. **Supplier bill entry.** A `Payable` create form and a three-way match
   (purchase order / receipt / bill), which is the natural next ERP step.
8. **Observability.** Structured request IDs, slow-query logging, and a
   production smoke test that runs after each deploy.

## 8.4 Closing

The project's strongest claim is not the feature count; it is that the
**diagrams, the routes, the tests and the demo tell the same story**. Every use
case has a URL and a named test, the role matrix is enforced in one middleware
and proven route by route, the money trail is asserted to the paisa, and the
integration boundary is labelled "simulated" where it is simulated. That is the
difference between a demo that survives questions and one that only survives a
script.