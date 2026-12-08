# B2B Business Manager — user manual

This manual walks through the system **per role** with the exact click paths,
the screen you should see, and what the action changes in the database. It is
written for the demo dataset (`data/demo/db.sqlite3`) and the five demo logins
in the README.

## 0. Before you start

```bash
source .venv/bin/activate
cp data/demo/db.sqlite3 db.sqlite3           # golden snapshot
python manage.py runserver 127.0.0.1:8000    # terminal 1
python manage.py runworker --loop            # terminal 2 (campaign demo)
```

Open <http://127.0.0.1:8000/>. Every page requires a login except `/login/`,
`/signup/` and the token-gated intake webhooks.

| Role | Email | Password | Lands on |
|---|---|---|---|
| Manager | `manager@b2bdemo.com` | `Demo12345!` | Manager dashboard |
| HR / Finance | `hr@b2bdemo.com` | `Demo12345!` | HR/Finance dashboard |
| Support | `support@b2bdemo.com` | `Demo12345!` | Support dashboard |
| Marketing | `marketing@b2bdemo.com` | `Demo12345!` | Marketing dashboard |
| Customer | `rafiq@rahmantraders.com.bd` | `Demo12345!` | Customer portal (Rahman Traders) |

> **Screenshot note.** The eight screenshots below were captured from a copy of
> the golden database on 2026-12-08 (the ticket thread adds one simulated
> WhatsApp message on that copy). The seed anchor is 2027-02-17, so the
> festival countdowns show the real "today" (Victory Day in 8 days, Eid-ul-Fitr
> in 92 days), not the anchor. The records, amounts and layouts are the seeded
> ones.

---

## 1. Logging in (all roles)

![Login card](screenshots/01-login.png)

1. Open `/login/` (or `/` — anonymous visitors are redirected).
2. Type the work e-mail (not a username) and the password.
3. Click **Log in**.

Wrong credentials re-render the form with an error; five failures from the same
e-mail + IP within 300 s trigger the login throttle. **Log out** is in the
top-right account menu; the session cookie is cleared.

The role decides the landing page and the entire navigation. You cannot reach
another role's page by typing its URL: the middleware returns **403**. That is
intentional and is demonstrated in the demo.

---

## 2. Manager (owner)

The manager sees the widest navigation: Inventory & Supply, Finance & Invoices,
Reports, Tickets, Pipeline, and Profile & security.

### 2.1 Dashboard

![Manager dashboard](screenshots/02-manager-dashboard.png)

**Path:** log in as `manager@b2bdemo.com` → `/`.

What to read:

- **Alert strip:** "12 low · 5 out of stock · 0 shipments past expected date".
  The three links filter the stock list / supply monitor.
- **KPI tiles:** Stock value (approximation — see the report), in-transit
  orders, cash position (receivables − payables due), open tickets.
- **Supply monitor:** the top five moving shipments with status badges.
- **Receivables vs payables:** ageing donut, read-only.
- **Sales trend:** won deal value for the last 30 days; the chip row re-renders
  server-side.
- **Team & security:** active staff and the most recent login.

### 2.2 Stock list and low-stock filter

![Stock list](screenshots/03-stock-list.png)

**Path:** sidebar **Inventory & Supply → Stock list** (`/inventory/`).

1. The search box matches product name or SKU.
2. Chips: **All stock / Low stock / Out of stock / Imports**.
3. The filter card adds **Status**, **Location** (text) and **Supplier**; click
   **Apply filters**.
4. **Export CSV** downloads the filtered set (not just the page).
5. Click a product name to open its detail: facts, stock-movement history and
   the **Adjust stock** form (manager only; a reason is required and every
   change is logged with your name).

### 2.3 Products that need importing

**Path:** `/inventory/needs-import/` (linked from the stock screen and the
dashboard alert).

The list contains low/out-of-stock items **without an open purchase order**.
Each row shows the shortfall and a **Create order** button that pre-fills the
order form with that item.

1. Find **LED Driver 24W** (SKU `EG-005`, qty 0, reorder 50, Shenzhen Guanghua
   Electronics).
2. Click **Create order**.
3. On `/supply/orders/new/` the item and a suggested quantity are pre-filled.
   Choose supplier **Shenzhen Guanghua Electronics Co.**, kind **Import**,
   region **Dhaka**, an expected date, and **Create order**.
4. The order opens as **Placed** with a generated reference (`IMP-2027-…`) and
   an amount equal to the sum of the lines.

### 2.4 Supply monitor and receiving

**Path:** sidebar **Inventory & Supply → Supply monitor** (`/supply/monitor/`).

The board shows every order that is physically moving (`IN_TRANSIT`,
`AT_CUSTOMS`) plus local-vendor orders still at `PLACED`. Tabs: **Incoming /
Pending / By area**; the region filter narrows Dhaka / Chattogram / Sylhet.

1. On your new import order, use the row's status select to move
   **Placed → In transit** and click **Update status**.
2. Move **In transit → At customs** the same way.
3. Click **Receive order** on the row (or open the order detail and use the
   **Receive order** button). The order becomes **Delivered**, stock increments
   by the received quantity, a `StockMovement` is logged and exactly one
   `PURCHASE_PAYMENT` ledger entry is posted.
4. The button is disabled after receipt; a second POST is rejected by the
   service. That is the double-receive guard.

### 2.5 Ledger

![General ledger](screenshots/04-ledger.png)

**Path:** sidebar **Finance & Invoices → Ledger** (`/finance/ledger/`).

1. Filter by **Type** (All / Inflow / Outflow), date range, or counterparty
   search; click **Apply**.
2. Totals at the bottom are for the **filtered set**, not the page.
3. **Export CSV** downloads the same filtered rows.
4. **New entry** (`/finance/ledger/new/`) posts through the service; a ledger
   row may link to at most one of payable, receivable or payroll run.

### 2.6 Reports and team/security

- **Reports hub:** `/reports/` — Financial, Sales & inventory, Client
  satisfaction. Each report has a date range, prints cleanly and exports CSV.
- **Profile & security:** `/account/profile/` — change your name/phone and
  password. Role changes are done in `/admin/` (manager-only, `is_staff`
  required).

---

## 3. HR / Finance

The HR/Finance role sees inventory and supply read/update, the full finance
module, payroll, budgets and reports — but not support or marketing pages.

### 3.1 Payroll

**Path:** sidebar **Finance & Invoices → Payroll** (`/finance/payroll/`).

1. The **Run payroll** card has month/year selects (default: the current month).
2. Click **Run payroll**. It creates one `DRAFT` run per active employee and
   **skips employees who already have a run for that month** — the form reports
   "already exists" rather than duplicating.
3. In the runs table click **Process** on a draft. This posts exactly one
   `PAYROLL` ledger entry for the net amount and flips the run to `PROCESSED`.
4. **Mark paid** flips the status to `PAID` without posting a second entry.
5. **Payslip** opens a standalone print page.

### 3.2 Invoice → receivable → payment

1. **New invoice** (`/finance/invoices/new/`): choose the customer, issue/due
   dates, add at least one line (description, quantity, unit price) and tax.
   The total is `subtotal + tax`, Decimal to the paisa.
2. **Save draft** → the invoice detail page. Click **Send invoice**. This
   creates **exactly one** receivable for the total and sets the invoice
   `SENT`.
3. Click **Print** to open the A4 sheet (`/finance/invoices/<id>/print/`) and
   use the browser's print-to-PDF for a file.
4. **Path:** sidebar **Receivables** (`/finance/receivables/`). Find the new
   row, click **Record payment**, enter the amount (full or partial) and submit.
   The row's ageing bucket updates in place; a full payment moves it to `PAID`
   and posts one `SALES_RECEIPT`.
5. Re-sending an invoice reuses the same receivable; overpayment is rejected;
   a paid invoice cannot be voided.

### 3.3 Payables, budgets, cash flow

- **Payables** (`/finance/payables/`): ageing buckets 0–30 / 31–60 / 61–90 /
  90+; **Record payment** settles a supplier bill and posts a
  `PURCHASE_PAYMENT`. Bills themselves are seeded or created in Django admin; the UI settles them.
- **Budgets** (`/finance/budgets/`): budget vs actual per category/period;
  overruns are flagged.
- **Funds overview** (`/finance/`): cash position, receivables/payables totals,
  cash-flow chart; **Cash flow** (`/finance/cashflow/`) shows the 12-month
  inflow/outflow table.

---

## 4. Customer Support

Support sees **Ticket inbox**, **New ticket**, **Simulate intake**, the
customer directory and support reports. Marketing and finance pages return 403.

### 4.1 Inbox

**Path:** sidebar **Tickets → Ticket inbox** (`/support/`).

- Default queue is active tickets, **NEW pinned first**, oldest-first inside
  each group.
- Chips filter by status and source (WhatsApp / Messenger / E-mail / Phone /
  Portal), plus assignee and age.
- The header count refreshes every 5 s through `/support/poll.json`; the page
  does not reload.

### 4.2 Simulated WhatsApp intake

**Path:** sidebar **Tickets → Simulate intake** (`/support/simulate/`).

1. Customer phone: e.g. `+8801711000777` (a new number creates a customer in
   Dhaka) or an existing seeded number.
2. Customer name (used only for a new phone).
3. Channel: **WhatsApp** (or Messenger).
4. Message: e.g. "Our LED panels arrived damaged — can you replace them?"
5. Click **Send demo WhatsApp message**.

The page confirms "Ticket #N was created" and links to it. This posts through
the **same service** as the real webhook (`X-Ingest-Token`); no Meta API is
involved. To see the "live" moment, keep the inbox open in another tab before
submitting — its 5 s poll picks up the new ticket within one cycle (≤6 s
including render).

### 4.3 Ticket thread, reply, status, assign

![Ticket thread](screenshots/05-ticket-thread.png)

**Path:** click a ticket subject (e.g. `#101`) → `/support/<id>/`.

1. The conversation shows customer and agent messages; internal notes are
   styled and **never shown in the customer portal**.
2. **Quick replies** (Acknowledge / Awaiting info / Resolved — thank you) insert
   a canned response into the reply box.
3. Type a reply, tick **Internal note** if it is not for the customer, click
   **Send reply**. The first reply moves `NEW → OPEN`; a second moves
   `OPEN → IN_PROGRESS`.
4. **Status → Update status** follows the legal workflow:
   `NEW → OPEN → IN_PROGRESS → WAITING_CUSTOMER / RESOLVED → CLOSED`. A manager
   may close/reopen; an illegal jump is rejected with a message, not a 500.
5. **Assignee → Assign** lets a support agent claim the ticket; a manager can
   assign any support agent.

### 4.4 Customer directory and reports

- **Customers** (`/support/customers/`): search by name/company/e-mail/phone/
  area; open a 360 view with invoices, open tickets, deals and the loyalty flag.
- **Reports** (`/support/reports/`): status/source/resolution-rate/first-response
  report, printable and CSV-exportable.

---

## 5. Marketing

Marketing sees **Sales analytics**, **Sales pipeline**, **New opportunity**,
**Campaigns**, **Festival calendar**, **Automation rules**, and a Marketing
analytics card on the dashboard. Inventory/finance pages are 403.

### 5.1 Festival calendar and pre-filled campaign

![Festival calendar](screenshots/07-festival-calendar.png)

**Path:** sidebar **Campaigns & Automation → Festival calendar**
(`/automation/festivals/`).

- Month grid plus an **Upcoming** agenda. Each card shows the date, kind
  (Festival / National day / Commercial), greeting and a countdown.
- **Create campaign** on a card opens the builder with the festival, greeting,
  subject and suggested schedule already filled. On the golden data,
  **Eid-ul-Fitr (10/03/2027)** is the Eid story; the top banner on the
  dashboard shows whichever festival is next on the machine's date.

### 5.2 Campaign builder

![Campaign builder](screenshots/06-campaign-builder.png)

**Path:** **Create campaign** from a festival, or sidebar
**Campaigns → New campaign** (`/automation/campaigns/new/`).

Four numbered steps on one page:

1. **Audience** — name, **Loyal customers only** (≥3 won deals), **Area**,
   **Latest deal stage**. The live preview calls
   `/automation/segment/preview.json` and shows the exact count and five sample
   names.
2. **Channel** — Email, SMS, or Email + SMS; the SMS counter shows
   160-character segments.
3. **Message** — subject and body template with `{name}` / `{company}`; the
   preview renders a sample name.
4. **Schedule** — optional date/time; a scheduled campaign stays editable until
   someone clicks Send now.

Click **Save draft** (or **Save & schedule**). The campaign appears in the list
with a Draft/Scheduled badge.

### 5.3 Send now → outbox → worker

**Path:** sidebar **Campaigns** (`/automation/campaigns/`).

1. Find the campaign. The row shows the audience count and a **Send now**
   button.
2. Click **Send now** → a confirmation modal states the recipient count. Confirm.
3. The request resolves the segment, creates **one** `NotificationJob`
   (`PENDING`) and redirects to the job page. It returns in well under 2 s; the
   sending has not happened yet.
4. In the second terminal, `runworker --loop` claims the job, renders each
   message, sends e-mail (console or SMTP) / simulates SMS, writes a
   `RecipientLog` row per recipient, and marks the job **DONE** (or **FAILED**
   with error text). The job page polls every 5 s and the campaign row flips to
   **SENT** with sent/failed counts.
5. **Send log** (`/automation/log/`) lists every batch, filters by status and
   campaign, and exports CSV. **Run queue** on the staff UI is the manual
   fallback if no worker is running.

> Golden-data note: segment **Loyal + Dhaka** resolves to **3** customers
> (Rahman Traders, Alam Electronics, Chowdhury Distribution), not 18. Segment
> **All active customers** resolves to **30**. The preview count and the queued
> job count are guaranteed to agree because both call
> `resolve_recipients()`.

### 5.4 Analytics and pipeline

![Marketing analytics](screenshots/08-analytics.png)

**Path:** Marketing dashboard → **Marketing analytics → Open analytics**
(`/marketing/analytics/`). The sidebar's **Sales analytics** is the sales
funnel/lead view (`/sales/analytics/`).

- Range chips **This month / This quarter / This year / All time** re-render the
  five chart cards in place. On the golden data, choose **All time** — the
  default "This month" can be empty because the seed anchor is February 2027.
- Charts: sales trend, demand by period, pipeline funnel, lead sources, ticket
  volume; each has a "View data table" fallback.
- **Sales pipeline** (`/sales/pipeline/`): seven stage columns with totals,
  mobile chips, deal detail with stage stepper and follow-up; a WON deal can
  create a one-line draft invoice.
- **Loyal customers** (`/sales/customers/loyal/`): ranked list with frequency,
  value and tenure; export CSV.
- Reports hub → **Sales & inventory** (`/sales/reports/`) is where the
  analytics numbers are exported as CSV.

### 5.5 Automation rules

**Path:** sidebar **Campaigns & Automation → Automation rules**
(`/automation/rules/`).

Rules are JSON-backed: `festival_offer`, `email_blast`, `sms_blast`,
`low_stock_alert`. Toggle **Active**, **Edit** the payload, or **Run now**.
A due festival rule creates one campaign and queues it; running twice on the
same day does not duplicate. This is the built version of the diagram's
"System AI → Make suggestions".

---

## 6. Customer portal

The customer login is linked to **Rahman Traders**. The portal has its own
navigation (portal home, my tickets, new ticket, offers, settings) and never
exposes staff pages.

1. Log in as `rafiq@rahmantraders.com.bd` → the portal home (`/`).
2. **Active offers** — campaigns sent to this customer (evidence is a
   `RecipientLog` row), and **recent purchases** from their invoices.
3. **My tickets** (`/support/my/`) — only this customer's tickets. Opening
   another customer's ticket by URL is blocked; the queryset filters by
   `request.user.customer`.
4. **New ticket** (`/c/tickets/new/`) — subject + message; the customer is
   forced from the session, never from a form field.
5. **Offers** (`/c/offers/`) — read-only offer cards, empty state when nothing
   has been sent.

This is the role-isolation proof: the same URL that a support agent uses for the
whole queue shows only the customer's own rows here, and a staff-only URL
returns 403.

---

## 7. Keyboard and URL shortcuts

| Task | URL |
|---|---|
| Login | `/login/` |
| Role dashboard | `/` |
| Stock list | `/inventory/` |
| Needs import | `/inventory/needs-import/` |
| Supply monitor | `/supply/monitor/` |
| Ledger | `/finance/ledger/` |
| Payroll | `/finance/payroll/` |
| Invoices | `/finance/invoices/` |
| Receivables | `/finance/receivables/` |
| Ticket inbox | `/support/` |
| Simulate intake | `/support/simulate/` |
| Campaigns | `/automation/campaigns/` |
| Festival calendar | `/automation/festivals/` |
| Send log | `/automation/log/` |
| Marketing analytics | `/marketing/analytics/` |
| Reports hub | `/reports/` |
| Customer portal | `/c/` |

If a page returns **403**, you are signed in with the wrong role; log out and
use the role that owns the page. If it returns **302 to `/login/`**, the
session expired.

## 8. Troubleshooting the demo

| Symptom | Cause / fix |
|---|---|
| Campaign stays **QUEUED** | No worker loop running. Start `runworker --loop`, or click **Run queue** |
| Festival countdown shows a different event than the script | The seed anchor is 2027-02-17; the banner uses the machine date. Use the Festival calendar and pick Eid explicitly |
| Analytics looks empty | "This month" is outside the seeded window. Click **All time** |
| `database is locked` | A stale `runserver`/`runworker`/Playwright process is holding SQLite. Stop it; do not raise the timeout |
| Login throttled | Five failures in 300 s; wait or use another demo account |
| Customer sees "login is not linked" | The `User.customer` FK is empty; use the seeded `rafiq@…` account |