# Ten-minute demo script

**Goal:** tell one continuous story across five roles on one laptop, Wi-Fi off,
golden database loaded. Timings are cumulative and sum to **10:00**. The
narrative follows `planning/03-build-roadmap.md` §7 step for step; the two
places where the committed golden data differs from the plan's illustrative
numbers are called out in the script (payroll month, campaign recipients) so
nobody is surprised on stage.

## Logins (all passwords `Demo12345!`)

| Role | Email | Used in |
|---|---|---|
| Manager | `manager@b2bdemo.com` | steps 1–3, 9–10 |
| HR / Finance | `hr@b2bdemo.com` | step 4 |
| Support | `support@b2bdemo.com` | step 5 |
| Marketing | `marketing@b2bdemo.com` | steps 6–7 |
| Customer | `rafiq@rahmantraders.com.bd` | step 8 |

## Pre-flight (0:00 – 0:45)

Do this **before** the clock starts, then again at 0:00 as a visible check:

- [ ] Wi-Fi is **off** (Control Center → Wi-Fi off). The app never needs it.
- [ ] `cp data/demo/db.sqlite3 db.sqlite3` (golden snapshot; the committed file
      is the fallback if the working DB was mutated).
- [ ] Terminal 1: `python manage.py runserver 127.0.0.1:8000`
- [ ] Terminal 2: `python manage.py runworker --loop`
- [ ] Browser at `http://127.0.0.1:8000/login/`, zoom 100%, one clean tab.
- [ ] `python manage.py backup_db --keep 14` has produced a timestamped file.
- [ ] The traceability slide (use case → URL → test) is the last tab.

> If `runworker --loop` is not running, the campaign will stay `QUEUED`. The
> manual **Run queue** button is the fallback, but start the loop now.

---

## Step 1 — Manager login and alert strip (0:45 – 1:30)

1. Log in as **`manager@b2bdemo.com`** / `Demo12345!`.
2. Land on `/` (Manager dashboard). Point at the alert strip:
   **"12 low · 5 out of stock · 0 shipments past expected date"**.
3. Point at the KPI tiles: stock value, 7 in-transit orders, cash position,
   50 open tickets. Say: "one query per card, cached three seconds."
4. Do **not** tour the sidebar. The story starts in stock.

**Time check:** 45 s. If the dashboard is slow, the data is not golden — stop
and restore the snapshot (fallback §F1).

## Step 2 — Low stock → needs import → Shenzhen order (1:30 – 2:45)

1. Sidebar **Inventory & Supply → Stock list** (`/inventory/`).
2. Click the **Low stock** chip. The count drops to 12.
3. Open `/inventory/needs-import/` (linked from the stock screen). Say: "this is
   the generated list of products to import — low stock with no open order."
4. Find **LED Driver 24W** (SKU `EG-005`, qty 0, reorder 50, supplier
   **Shenzhen Guanghua Electronics Co.**).
5. Click **Create order**. The form is pre-filled with the item and a suggested
   quantity. Set region **Dhaka**, expected date +14 days, click
   **Create order**.
6. The order detail opens as **Placed**, reference `IMP-2027-…`, amount equal to
   the line total.

**Time check:** 75 s. The point is the prefill, not typing a product.

## Step 3 — Monitor → customs → receive (≤2 s per action) (2:45 – 3:45)

1. Sidebar **Supply monitor** (`/supply/monitor/`). The new order is under
   **Incoming**; three seeded shipments are **At customs**.
2. On the new row, set **In transit** → click **Update status** (≤2 s).
3. Set **At customs** → **Update status** (≤2 s).
4. Click **Receive order** (≤2 s). The row leaves the live board.
5. Open **Ledger** (`/finance/ledger/`): a new **Purchase payment** for the
   order amount is at the top, and the stock item is now **In stock** with a
   movement history entry.
6. Say the double-receive guard out loud: "the button disables, and the service
   rejects a second POST before writing anything."

**Time check:** 60 s. If a status select is missing, the order is already past
that state; open the order detail and use its status panel.

## Step 4 — HR: payroll → invoice → print → receivable → payment (3:45 – 5:15)

1. Log out (top-right) and log in as **`hr@b2bdemo.com`**.
2. **Payroll** (`/finance/payroll/`). Note: December 2026 is already processed
   in the golden data, so demonstrate a clean month:
   set month **March**, year **2027**, click **Run payroll** → 12 draft runs.
3. Click **Process** on one draft. A single `PAYROLL` ledger entry is posted;
   the row becomes **Processed**. **Mark paid** flips it to **Paid** without a
   second entry. (Optional, 5 s: open **Payslip**.)
4. **New invoice** (`/finance/invoices/new/`): customer **Chattogram Steel
   Mart**, one line (e.g. "LED Panel Light 40W", qty 10, unit price 1500.00),
   tax 0. **Save draft** → detail shows total ৳15,000.00.
5. Click **Send invoice** → status **Sent**, exactly one receivable created.
6. Click **Print** → A4 sheet opens; say "browser print-to-PDF, no PDF library."
7. **Receivables** (`/finance/receivables/`): find the new row → **Record
   payment** → full amount → submit. The row moves to **Paid** and leaves the
   ageing bucket; the ledger shows one **Sales receipt**.
8. Say the accounting split in one sentence: "the import receipt is cash-basis;
   supplier bills and customer invoices are accrual, and each has its own
   ledger entry when settled."

**Time check:** 90 s. If the invoice line form resists, use the seeded overdue
receivable and just record a partial payment — the ageing update is the point.

## Step 5 — Support: simulated WhatsApp → inbox poll → reply → resolve (5:15 – 6:15)

1. Log out, log in as **`support@b2bdemo.com`**.
2. Open **Ticket inbox** (`/support/`) in a **second tab** and leave it there.
3. In tab 1: sidebar **Simulate intake** (`/support/simulate/`).
4. Phone `+8801711000777`, name `Demo Buyer`, channel **WhatsApp**, message
   `Our LED panels arrived damaged — can you replace them?`
5. Click **Send demo WhatsApp message**. The page confirms the new ticket.
6. Switch to the inbox tab: within **one 5 s poll cycle (≤6 s including
   render)** the new **WhatsApp / NEW** ticket appears without a reload.
7. Open it. Click a **Quick reply** (Acknowledge) → **Send reply** → status
   becomes **OPEN**. Send a second reply → **IN_PROGRESS**.
8. Set **Status → Resolved → Update status**. Say: "the same service the real
   webhook uses; the transport is simulated, the contract is not."

**Time check:** 60 s. If the inbox did not refresh, click the status chip or
reload once — the ticket is already in the database.

## Step 6 — Marketing: Eid campaign → preview → queue → worker DONE (6:15 – 7:45)

1. Log out, log in as **`marketing@b2bdemo.com`**.
2. **Festival calendar** (`/automation/festivals/`). Point at the countdown
   cards. On 2026-12-08 the top banner is Christmas (the next true festival); for the
   Eid story click **Create campaign** on the **Eid-ul-Fitr** card (10/03/2027, 92 days out).
3. The builder opens pre-filled with the festival, greeting, subject and a
   suggested schedule. Set **Loyal customers only** + **Area: Dhaka**.
4. Point at the live preview: **3 recipients** on the golden data (Rahman
   Traders, Alam Electronics, Chowdhury Distribution). Say: "the preview and
   the queued job call the same resolver, so the count cannot disagree."
5. Click **Save draft**, then in **Campaigns** click **Send now** → confirm the
   modal (3 recipients).
6. The job page opens; the campaign is **Queued**, job **Pending**. In terminal
   2 the worker picks it up (2 s poll), prints
   `Job #… → DONE (sent 3 · failed 0)`.
7. Refresh or wait one poll: job **DONE**, campaign **SENT**, counters 3/0.
8. **Send log** (`/automation/log/`) shows the batch with delivered rows.

**Time check:** 90 s. Deviation from the plan's "18 recipients": 18 is the
number of WON deals in the golden data, not the loyal+Dhaka audience. Use the
real 3. If you want a bigger number on screen, switch the segment to **All
active customers** (30) — the story is the same.

## Step 7 — Analytics and CSV (7:45 – 8:30)

1. Marketing dashboard → **Marketing analytics → Open analytics**
   (`/marketing/analytics/`).
2. Click **All time** (the default "This month" is empty because the seed
   anchor is February 2027). The five charts re-render in place; say "≤2 s,
   ≤15 queries."
3. Click **This year**, then **All time** again — the change is server-rendered
   and the URL is shareable.
4. For the CSV: **Reports** (`/reports/`) → **Sales & inventory** →
   **Export selected CSV** (trend table). Say: "the analytics page is the
   visual; the reports hub is the export."

**Time check:** 45 s. Do not wait for animations.

## Step 8 — Customer portal isolation (8:30 – 9:00)

1. Log out, log in as **`rafiq@rahmantraders.com.bd`**.
2. The portal opens with **Rahman Traders**, **Active offers**, **My tickets**
   and **recent purchases**. Only this customer's rows are visible.
3. Click **My tickets** (`/support/my/`) — only Rahman Traders tickets.
4. Try a staff URL in the address bar (e.g. `/support/`). It returns **403**.
5. Say: "the queryset filters by `request.user.customer`, not by a URL id; the
   middleware blocks the staff page."

**Time check:** 30 s. This is the role-isolation proof — show it, don't describe
it.

## Step 9 — Backup (9:00 – 9:25)

1. In terminal 1 (or a third tab):
   `python manage.py backup_db --keep 14`
2. Show the new `backups/db-YYYYMMDD-HHMMSS.sqlite3` file and say: "online
   SQLite backup API, WAL-safe, pruned to 14."
3. Point at the Neon restore dashboard as the production tier (do not open the
   network; the screenshot/slide is enough).

**Time check:** 25 s.

## Step 10 — Close on traceability (9:25 – 10:00)

Switch to the traceability slide and say:

> "Twenty-one use cases, each mapped to a URL name and a real test; 124 routes
> enforced by one middleware; 789 Django tests and 92 Playwright cases; the
> money trail balances to zero and the campaign job ends DONE. The WhatsApp and
> SMS transport is simulated; e-mail is live through console or SMTP. Questions
> welcome."

Stop talking at 10:00. Do not add a feature tour.

---

## Fallback plan

### F1 — The browser or database is in a bad state

```bash
# stop runserver/runworker, then:
cp data/demo/db.sqlite3 db.sqlite3
python manage.py runserver 127.0.0.1:8000
python manage.py runworker --loop
```

Reload `/login/`. The golden file is committed and integrity-checked; this
recovers every step. If the working DB was mutated by a previous rehearsal,
this is the **first** thing to do, not the last.

### F2 — No network at all

That is the intended state. The app uses no CDN, no Google Fonts and no
external API. Chart.js is vendored, CSS is local, e-mail is console. If a
laptop insists on a captive portal, turn Wi-Fi off rather than joining it.

### F3 — The worker is not draining

- Check terminal 2 for `runworker --loop`; restart it.
- Use the staff UI **Run queue** button (manager). It calls the same
  `drain_once()`.
- Worst case, show the job page **Pending → DONE** from the already-seeded
  DONE jobs in `/automation/log/` and explain the queue contract.

### F4 — A status transition is rejected

The workflow is intentionally strict. Open the order/ticket detail and use the
select that lists only legal next statuses. For the import order, the path is
`PLACED → IN_TRANSIT → AT_CUSTOMS → DELIVERED`; you cannot jump.

### F5 — Payroll month already has runs

The golden data has December 2026 processed and January/February 2027 drafts.
Use **March 2027** for a clean "Run payroll" demo (as in step 4), or process an
existing January draft and skip the run. Never delete payroll rows on stage.

### F6 — Time is running out (cut order)

`planning/03-build-roadmap.md` §6 protects Tier 1: **steps 1–6**. If you are
behind at 7:45, cut step 7 (analytics/CSV) to 15 s and step 9 (backup) to a
single sentence. Never cut step 5 (WhatsApp poll) or step 6 (campaign DONE) —
those are the two "integration boundary" moments examiners remember.

### F7 — Projector resolution

The layout is responsive. If the projector is 1024×768, use the browser at
100% and the desktop sidebar; if it is 800×600, zoom to 90% rather than
switching to the mobile layout. The 375 px layout is for the phone screenshot,
not the projector.

---

## Timing summary

| Step | Segment | Duration | Cumulative |
|---|---|---|---|
| 0 | Pre-flight | 0:45 | 0:45 |
| 1 | Manager dashboard | 0:45 | 1:30 |
| 2 | Stock → import order | 1:15 | 2:45 |
| 3 | Monitor → receive | 1:00 | 3:45 |
| 4 | Payroll → invoice → payment | 1:30 | 5:15 |
| 5 | WhatsApp → inbox → resolve | 1:00 | 6:15 |
| 6 | Eid campaign → worker DONE | 1:30 | 7:45 |
| 7 | Analytics + CSV | 0:45 | 8:30 |
| 8 | Customer portal | 0:30 | 9:00 |
| 9 | Backup | 0:25 | 9:25 |
| 10 | Traceability close | 0:35 | **10:00** |