# 02 — UX & Design System Specification
**B2B Business Management System** · CSE347 Semester Project · Django templates + vanilla JS + SQLite

Grounded in: `docs/requirement analysis.pdf` (FR 1–5, NFR 1.2 responsive, 2.3 ≤2s analytics, 3.1–3.4 role security, 4.1/5.1 festival automation) and the class diagrams (Stock/StockStatus, SupplyChain/OrderStatus, Payable/Receivable, Ticket/TicketStatus/TicketSource, SalesTracking/SalesStage, ManagementAutomation/AutomationType, User→Customer/HR-Finance/Manager).

---

## 1. Design principles (tie to requirements)

| Principle | Why |
|---|---|
| **Calm surface, one job per screen** | Users span "all age groups incl. older non-technical"; every screen = 1 primary task + read-only context. |
| **Numbers first, decoration never** | Owners live in BDT amounts, stock counts, aging days. Tabular numerals, ৳ formatting, no chart junk. |
| **Never color-only meaning** | Every status badge = dot + text label (accessibility + projector/phone screens). |
| **Same information on every screen size** | NFR 1.2: mobile is a first-class view, not a crippled subset; tables reflow to cards instead of hiding columns. |
| **Server-rendered + ≤300 lines of JS** | No SPA framework; motion and interactivity are progressive enhancements on plain HTML. |
| **Local conventions** | Currency `৳ 12,500.00`, dates `DD/MM/YYYY`, festival list is Bangladeshi (Pohela Boishakh, Eid-ul-Fitr/Adha, Durga Puja, winter/holiday seasons). |

---

## 2. Information architecture

### 2.1 Navigation model

- **Desktop (≥1024px):** fixed left **sidebar 256px** (dark slate, always visible) + **topbar 64px** (page title, global search, user menu). Sidebar sections are role-filtered server-side (NFR 3.1–3.4).
- **Tablet (768–1023px):** sidebar collapses to a hamburger-triggered **drawer**; topbar remains.
- **Mobile (<768px):** **bottom nav bar, max 5 items** (thumb zone), centered in safe-area; overflow items live in a "More" sheet. Topbar keeps a 44px hamburger → full drawer for secondary links.
- The **dashboard home is the hub**: each role's most frequent task gets a primary button on the dashboard → guarantees **≤2 clicks to any core task** (see 2.3).

### 2.2 Complete screen inventory (grouped by role)

Routes are Django-usable suggestions; `R` = role access (M=Manager, H=HR/Finance, S=Support, K=Marketing, C=Customer-external, A=all staff).

**Global (all roles)**

| # | Screen | Route | Purpose / key components |
|---|---|---|---|
| G1 | Login | `/login/` | Single-column card form, 48px inputs, error summary |
| G2 | Logout / password reset | `/logout/`, `/password-reset/` | Plain forms |
| G3 | Role dashboard home | `/` (dispatches by role) | Widget grid — see §7 |
| G4 | Settings → profile & password | `/settings/` | Form; theme = light only (v1) |
| G5 | CSV import | `/import/<type>/` | Upload + column mapping + preview table + confirm |
| G6 | CSV export | action on any list page | Button → `HttpResponse`; toast "Preparing…" |
| G7 | Not-found / permission-denied | — | Friendly empty-state page, "Back to dashboard" CTA |

**Manager / B2B Owner (M)**

| # | Screen | Route | Purpose |
|---|---|---|---|
| M1 | Inventory list | `/stock/` | Searchable table→cards; filters: StockStatus, location, import-vs-local; low-stock highlighted |
| M2 | Stock detail | `/stock/<id>/` | Quantity history, location, linked supply orders, checkAvailability stat |
| M3 | Add / edit product | `/stock/new/` | Form (item, qty, cost, location, supplier) |
| M4 | Import list (needs importing) | `/stock/import-list/` | FR 1.2: generated list of products to import; "Create order" per row |
| M5 | Supply orders list | `/supply/orders/` | Tabs: International imports · Local vendor pending; OrderStatus badges |
| M6 | Supply order detail | `/supply/orders/<id>/` | Timeline (Ordered→In transit→Customs→Delivered), amount, supplier |
| M7 | New supply order | `/supply/orders/new/` | Form; pulls from M4 prefill |
| M8 | Supply-chain monitor | `/supply/monitor/` | FR 1.1/2.5: map-free status board of all in-transit shipments, auto-refresh ≤5s |
| M9 | Funds overview | `/finance/summary/` | Read-only cash position, receivable/payable totals, burn |
| M10 | Reports hub | `/reports/` | FR 2: sales & inventory, transactions, trend, client satisfaction; date-range picker; CSV export |
| M11 | Team & security | `/settings/team/` | User list, role assignment (User.role), login activity |
| M12 | Buyer profile | `/customers/<id>/` | 360 view: purchase history, open tickets, deals |

**HR / Finance (H)**

| # | Screen | Route | Purpose |
|---|---|---|---|
| H1 | Payroll | `/hr/payroll/` | Staff table + stats cards (total this month, paid/pending); "Run payroll" |
| H2 | General ledger | `/finance/ledger/` | FinanceType-filtered ledger; "New entry" form |
| H3 | Budgets | `/finance/budgets/` | Budget vs actual bars per category; create/edit |
| H4 | Cash flow | `/finance/cashflow/` | Inflow/outflow chart + monthly table |
| H5 | Payables aging | `/finance/payables/` | Buckets 0–30/31–60/61–90/90+; row → record payment |
| H6 | Receivables aging | `/finance/receivables/` | Same; overdue rows red-flagged; "Send reminder" |
| H7 | Invoice list | `/invoices/` | Status: Draft/Sent/Paid/Overdue |
| H8 | Invoice create | `/invoices/new/` | Line-item form, live total, FR 2.1 |
| H9 | Invoice detail | `/invoices/<id>/` | Print-ready A4 view (NFR 2.4 ≤2s) |
| H10 | Supply-chain data entry | `/supply/update/` | FR 1.3: HR records updated supply-chain status per order |
| H11 | Financial reports | `/reports/finance/` | Daily/weekly/monthly (FR 2.2) + top-selling list (FR 2.3) |

**Customer Support (S)**

| # | Screen | Route | Purpose |
|---|---|---|---|
| S1 | Unified ticket inbox | `/tickets/` | Master list: source badge (WhatsApp / Social / Web / Email), TicketStatus, age; filter chips; default = Open, oldest first |
| S2 | Ticket detail (thread) | `/tickets/<id>/` | Conversation timeline, reply box, status dropdown, assignee, linked customer |
| S3 | New internal ticket / log call | `/tickets/new/` | Form |
| S4 | Customer lookup | `/customers/` | Read-only list + purchase history; "Create ticket for" shortcut |
| S5 | Complaint-update templates | `/tickets/templates/` | FR 3.1 + "Send complain updates": canned replies, one tap inserts into thread |

**Marketing (K)**

| # | Screen | Route | Purpose |
|---|---|---|---|
| K1 | Analytics dashboard | `/marketing/analytics/` | FR 4: sales trend, demand charts, filters apply ≤2s (NFR 2.3) |
| K2 | Loyal customers | `/marketing/customers/loyal/` | FR 4.1: ranked list (frequency, value, tenure), segment export CSV |
| K3 | Sales pipeline | `/sales/pipeline/` | SalesStage board (kanban desktop / grouped list mobile) |
| K4 | Deal detail | `/sales/<id>/` | Amount, expectedCloseDate, stage stepper, follow-up log (followUpCustomer) |
| K5 | Campaign list | `/marketing/campaigns/` | Draft/Scheduled/Sent statuses; AutomationType badges |
| K6 | Campaign builder | `/marketing/campaigns/new/` | Channel (email/SMS), audience segment, message editor, schedule picker |
| K7 | Festival calendar | `/marketing/calendar/` | FR 4.1/5.1: upcoming BD festivals with countdowns + "Create campaign" prefilled |
| K8 | Bulk send | `/marketing/bulk/` | FR 5.2: one-click email/SMS to selected segment; confirm modal with recipient count; ≤2s dispatch (NFR 2.2) |
| K9 | Send log | `/marketing/bulk/log/` | Delivered/failed counts per batch |
| K10 | Automation rules | `/marketing/automation/` | ManagementAutomation list: rule text, isActive toggle, run-now |

**Customer — external retail user (C)**

| # | Screen | Route | Purpose |
|---|---|---|---|
| C1 | Portal login / register | `/account/login/` | Minimal, big inputs |
| C2 | My tickets | `/c/tickets/` | List with TicketStatus badges |
| C3 | Create ticket | `/c/tickets/new/` | FR 3.2: subject + message form |
| C4 | Ticket thread | `/c/tickets/<id>/` | View replies, add message |
| C5 | Offers & campaigns | `/c/offers/` | Read-only cards of active offers (Get/Send Offers use case) |

Total: **~45 screens**, heavy reuse of 12 components (§4).

### 2.3 Click-depth map (≤2 clicks to every core task)

| Core task | Path | Clicks |
|---|---|---|
| Support: answer a ticket | Dashboard → "Open tickets (12)" widget row | 1 → thread |
| Manager: reorder stock | Stock list → row → "New order" (pre-filled) | 2 |
| Manager: check in-transit shipment | Dashboard "Supply monitor" widget → monitor | 1 |
| HR: pay a receivable | Dashboard "Overdue receivables" → row → "Record payment" (drawer) | 2 |
| HR: generate invoice | Dashboard → "New invoice" primary button | 1 |
| Marketing: schedule Eid campaign | Dashboard "Next festival" card → builder (prefilled) | 1 |
| Marketing: bulk SMS | Campaign list → row → "Send now" | 2 |
| Customer: raise ticket | Portal home → "Create ticket" | 1 |

Sidebar reaches every module in 1 click; every dashboard primary button reaches the module's *action* in 1 click.

### 2.4 Role × sidebar matrix (server-rendered; hidden ≠ merely disabled)

| Sidebar group | M | H | S | K | C |
|---|:-:|:-:|:-:|:-:|:-:|
| Dashboard | ✓ | ✓ | ✓ | ✓ | ✓(portal) |
| Inventory & Supply | ✓ | read+update¹ | — | — | — |
| Finance (payroll/ledger/budget/aging) | read-only | ✓ | — | — | — |
| Invoices | ✓ | ✓ | — | — | — |
| Reports | ✓ | ✓ | — | — | — |
| Tickets | — | — | ✓ | — | ✓(own) |
| Customers | ✓ | — | read | ✓ | — |
| Pipeline | ✓ | — | — | ✓ | — |
| Campaigns & Automation | — | — | — | ✓ | read(offers) |
| Team & Security | ✓ | — | — | — | — |

¹ NFR 3.4 gives HR the supply-chain dashboard; implement as read + "update data" (H10).

---

## 3. Design tokens

### 3.1 CSS delivery decision — **hand-written single stylesheet, no Tailwind**

**Recommendation: one hand-authored `static/css/app.css` (~800–900 lines) built from the tokens below. No Node, no build step.**

| Option | Verdict for this team |
|---|---|
| Tailwind via CLI | Requires Node.js + `npx tailwindcss --watch` on every laptop and a build step before deploy; class soup in Django templates makes diffs unreadable; students lose time to tooling, not the project. **Rejected.** |
| Tailwind Play CDN | Officially "not for production"; JITs in-browser on every page load — violates the ≤2s NFRs and breaks the localhost demo if offline. **Rejected.** |
| **Hand-written utility+component CSS** | Zero dependencies, works identically on localhost and Vercel, fully inspectable, tokens map 1:1 to this spec, and component classes (`.card`, `.table`, `.badge`) keep templates semantic. A **small utility layer** (~25 classes: `.mt-2 .flex .gap-2 .text-right .hide-mobile`) is included in the same file for layout tweaks. **Chosen — CONFIRMED 2026-12-08.** |

File layout:

```
static/css/app.css        # tokens → base → layout → components → utilities → media queries
static/js/app.js          # ~300 lines: nav drawer, dropdowns, toasts, count-up, skeleton fill, chart init
static/vendor/chart.umd.min.js   # Chart.js v4 vendored (no CDN dependency for demos)
templates/base.html       # sidebar + bottom-nav + topbar partials, {% block content %}
templates/partials/…      # table, badge, stat-card, form-field, empty-state, pagination
```

### 3.2 Color palette — neutral slate base + **one accent (deep teal)**

Light theme only in v1 (predictable for older users; no dark-mode QA cost).

| Token | Hex | Use | Contrast on it |
|---|---|---|---|
| `--bg` | `#F6F8FA` | page background | ink-900: 16.9:1 |
| `--surface` | `#FFFFFF` | cards, tables, sheets | — |
| `--surface-2` | `#EEF2F5` | hover rows, input bg, skeleton | — |
| `--line` | `#DDE3E9` | borders, dividers | — |
| `--ink-900` | `#111A24` | headings, body text | 15.8:1 on surface |
| `--ink-600` | `#4B5A69` | secondary text, labels | 7.0:1 |
| `--ink-400` | `#7C8BA0` | placeholder, meta — **never body text** | 4.6:1 |
| `--accent` | `#0F766E` | primary buttons, links, active nav, focus ring | white text 5.5:1 ✓AA |
| `--accent-hover` | `#0B5F58` | pressed state | 6.6:1 |
| `--accent-soft` | `#E6F4F1` | selected rows, active chip bg | ink-900 13:1 |
| `--accent-line` | `#94CFC7` | focus ring 2px offset | — |
| `--nav-bg` | `#111A24` | desktop sidebar / mobile bottom bar | white 15.8:1; nav text `#C7D0DA` |
| `--danger` | `#B42318` | destructive buttons, errors | white 5.9:1 |
| `--success` | `#15803D` | positive deltas, "paid" | white 5.1:1 |
| `--warning-ink` | `#B45309` | warning text | on `#FEF3C7` 4.5:1 ✓ |

Semantic tints for badges (all **700-level text on 100-level tint**, AA-checked):

| Family | Bg | Text |
|---|---|---|
| Green | `#DCFCE7` | `#166534` |
| Amber | `#FEF3C7` | `#B45309` |
| Red | `#FEE2E2` | `#B91C1C` |
| Blue | `#DBEAFE` | `#1D4ED8` |
| Teal (accent) | `#E6F4F1` | `#0F766E` |
| Gray | `#EEF2F5` | `#4B5A69` |

Chart series order (colorblind-safe, all ≥3:1 on white): `#0F766E, #1D4ED8, #B45309, #7C3AED, #0891B2, #4B5A69`.

### 3.3 Status badge color map

| Enum | Value | Badge |
|---|---|---|
| **TicketStatus** | Open | Blue |
| | In Progress | Teal |
| | Pending Customer | Amber |
| | Resolved | Green |
| | Closed | Gray |
| **OrderStatus** (supply) | Pending / Draft | Gray |
| | Confirmed | Blue |
| | In Transit (imports: customs) | Amber |
| | Delivered | Green |
| | Cancelled / Delayed | Red |
| **SalesStage** (pipeline) | Lead | Gray |
| | Contacted | Blue |
| | Qualified | Teal |
| | Proposal | Amber |
| | Won | Green |
| | Lost | Red |
| **StockStatus** | In Stock | Green |
| | Low Stock | Amber (row also gets 4px amber left-border in list) |
| | Out of Stock | Red |
| | On Order / Incoming | Blue |
| Invoice / aging | Draft Gray · Sent Blue · Paid Green · Overdue Red | |
| TicketSource (icon+text) | WhatsApp / Social / Web / Email — gray outline chips, never colored (not statuses) | |

### 3.4 Typography

**System font stack — no Google font.** Zero network requests (offline localhost demos, slow BD mobile data), no FOUT, and Segoe/SF/Roboto are all highly legible for older users.

```css
--font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
             "Helvetica Neue", Arial, "Noto Sans Bengali", sans-serif;
--font-num:  "Segoe UI", Roboto, Arial, sans-serif; /* + font-variant-numeric: tabular-nums */
```

| Token | Size / weight / line-height | Use |
|---|---|---|
| `--text-base` | **16px** / 400 / 1.55 | body, table cells, inputs (**never below 16px for inputs — prevents iOS zoom**) |
| `--text-sm` | 14px / 500 / 1.4 | badges, meta, pagination only |
| `--text-md` | 18px / 600 | card titles |
| `--text-lg` | 22px / 700 / 1.3 | page titles (topbar) |
| `--text-xl` | 28px / 700 / 1.2 | stat-card numbers (tabular-nums) |
| `--text-hero` | 34px / 700 | dashboard greeting (desktop only) |

All clickable text ≥16px; labels above inputs (never placeholder-only); helper text 14px `--ink-600`.

### 3.5 Spacing, radius, shadow, motion tokens

```css
/* spacing: 4px scale */
--s-1:4px --s-2:8px --s-3:12px --s-4:16px --s-5:24px --s-6:32px --s-7:48px --s-8:64px
/* page gutters: 16px mobile / 24px desktop; card padding 16px (24px on stat cards) */
--r-sm:6px  --r-md:10px  --r-lg:14px  --r-full:999px     /* radius: inputs=sm, cards=md, sheets=lg, chips=full */
--shadow-1:0 1px 2px rgba(17,26,36,.06)                  /* cards */
--shadow-2:0 4px 12px rgba(17,26,36,.10)                 /* dropdowns, toasts */
--shadow-3:0 -8px 24px rgba(17,26,36,.16)                /* mobile bottom sheet (upward) */
--t-fast:120ms --t-med:200ms --ease:cubic-bezier(.2,.8,.25,1)
--tap:44px                                                /* min touch target everywhere */
```

Breakpoints: `sm 480 / md 768 / lg 1024 / xl 1280` (content max-width 1200px).

---

## 4. Component inventory (12 components, behavior notes)

1. **`.stat-card`** — label (14px caps) + big number (28px tabular) + delta chip (green/red ▲▼ with text "+8% MoM", never arrow-only). Whole card is a link to its detail screen (click-through affordance, `--tap` respected). Count-up on load (§6).
2. **`.table` → mobile card-list** — desktop: sortable headers, sticky header, row hover `--surface-2`, row click → detail, right-aligned numeric columns, 48px row height. **Mobile <768px:** same HTML reflows via CSS (`tr{display:block}` + `td::before{content:attr(data-label)}`) into a card per row: title + status badge on line 1, 2 key fields line 2, chevron right. No JS, no duplicate markup. Pagination = "Load more" button on mobile, numbered on desktop. Every list ships a search box + ≤4 filter chips + "Export CSV".
3. **`.field` forms** — label above input, 48px-high inputs (16px text), `--r-sm`, inline validation on blur (Django form errors rendered server-side + tiny JS mirror): red border + 14px message under field + `aria-describedby`; error summary block at top on failed submit (older users need the global view). One primary button per form; secondary "Cancel" as text link. Sticky bottom "Save" bar on mobile for long forms (thumb zone).
4. **`.badge`** — 12px radius-full chip: 8px dot + 13–14px label, colors per §3.3. Dot+text always paired (no color-only).
5. **`.chart-card`** — Chart.js v4 wrappers: `line` (sales trend, cash flow), `bar` (budget vs actual, top products), `donut` (payable aging buckets, ticket sources), `horizontal bar` (stage funnel). Fixed heights (240px desktop / 200px mobile), legend bottom, tooltips on, animation ≤400ms, `aria-label` + adjacent `<table>` fallback for a11y. BDT axis formatting `৳ 12.5k`.
6. **`.empty-state`** — icon + one-line cause + **primary action** ("No open tickets — inbox is clear ✓", "No campaigns yet → New campaign"). Used on every list page and as the skeleton→content end state.
7. **`.toast`** — top-center on mobile / bottom-right desktop, 4s auto-dismiss, ≤2 actions (Undo for archive/delete). Types: success (green bar), error (red), info. Fired by JS after fetch-based actions (status change, send campaign).
8. **`.modal` / `.sheet`** — desktop: centered modal (confirm deletes, record-payment form). Mobile: same component becomes a **bottom sheet** (`--shadow-3`, drag handle, 90vh max). Focus trap + Esc close, body scroll lock. Never use `alert()`/`confirm()`.
9. **`.thread` (ticket detail)** — vertical conversation timeline, newest at bottom; staff replies right-aligned teal, customer/WhatsApp-origin messages left gray with source icon; system events (status change) = centered 14px meta line. Reply composer sticky at bottom on mobile; template chips (S5) above composer for one-tap insert. Status dropdown + "Resolve" in topbar of detail.
10. **`.pipeline`** — desktop: 6-column kanban (SalesStage), cards = customer, ৳ amount, expected-close date, red if overdue; **stage change via card menu / "Move →" button, not drag-and-drop** (dnd is a JS trap for this team; a dropdown is equally fast and works on touch). Mobile: horizontal-scroll column headers (chips) + single-column card list for the selected stage; stage chips show counts.
11. **`.campaign-scheduler` + `.festival-calendar`** — builder = 4-step single page (Audience → Channel → Message → Schedule) with numbered stepper, each step a card; preview pane for email (rendered HTML) / SMS (160-char counter). Scheduler: datetime-local input + "Send at" quick chips (Tomorrow 10 AM, Friday after Jummah 2 PM — local context). **Festival calendar:** desktop = month grid with festival chips (Pohela Boishakh, Eid-ul-Fitr, Eid-ul-Adha, Durga Puja, winter season) + upcoming list with countdowns ("Eid-ul-Adha in 21 days"); mobile = agenda list only, countdown cards, each with "Create campaign" → builder prefilled with festival name + suggested date window (FR 5.1). Dashboard shows a "next festival" banner for Marketing.
12. **`.nav`** — desktop sidebar (44px+ rows, icon+label, active = `--accent-soft` bg + teal left bar); mobile bottom bar 5 slots (Dashboard, module×3, More); "More" opens drawer with the rest. Topbar: hamburger (drawer on tablet/mobile), page title, user avatar menu (settings/logout). Global search in topbar = jump-to-record (customer, product, ticket #).

Also: breadcrumbs (2 levels max: Module / Record), `.filters` bar, date-range picker (native `<input type="date">` pair + presets "This month / Quarter"), bulk-select checkboxes on tables (→ "Export selected CSV").

---

## 5. Mobile-first rules

- **Build CSS mobile-first**: base styles = single column; `@media (min-width:768px)` adds grid/sidebar. Matches Django template simplicity.
- **Touch targets ≥44×44px** for every tap: rows, chips, icon buttons, table sort headers; spacing between targets ≥8px (older users' precision).
- **Thumb zone**: primary actions bottom of viewport (sticky save bar, bottom nav, FAB "New ticket/New invoice" on list pages); destructive actions never bottom-right of a thumb arc without a confirm.
- **Table→card strategy**: §4.2 CSS reflow; keep max 5 columns per card (title, status, 2 data fields, chevron); secondary columns surface on the detail page instead.
- **Filters on small screens**: one "Filters" button opening a **bottom sheet** with chips + count badge ("Filters · 3"); applied filters show as removable chips under the search bar. No desktop-style sidebar filter panels on mobile.
- **One-column dashboards** on mobile: widgets stack by the role ranking in §7; charts full-width, fixed height; stat cards 2-up grid (never 4-up).
- Inputs 16px min (iOS zoom guard); `autocomplete`/`inputmode="numeric"` on money fields; date fields native.
- Keep desktop density, loosen mobile: row heights 56px mobile / 48px desktop; card gap `--s-3`.

---

## 6. Motion spec — restrained, all vanilla JS, all respecting `prefers-reduced-motion`

| Interaction | Spec | Implementation |
|---|---|---|
| Page transition | 150ms fade+4px rise on `main` after navigation | CSS keyframe on body load (or View Transitions API as progressive enhancement — one `@supports` block) |
| Stat count-up | dashboard numbers animate 0→value in 600ms, once per load | ~30-line `requestAnimationFrame` helper reading `data-count` |
| Skeleton loaders | **every chart-card and analytics widget** (NFR 2.3 ≤2s): server renders skeleton shimmer blocks; JS fetches partial HTML/JSON, swaps in; >4s → spinner + "Retry" | Django partial endpoint + `fetch()` + `.skeleton` CSS shimmer; charts init after data arrives |
| Row/press feedback | hover `--surface-2` 120ms; buttons scale 0.98 on `:active`; toast slide-in 200ms; sheet rise 250ms | CSS transitions only |
| Status change | badge cross-fades + toast (server re-renders row partial) | fetch + swap `outerHTML` |
| Never | parallax, autoplaying carousels, animated backgrounds, motion that delays content | — |

Everything else stays server-rendered HTML; total custom JS budget ≈300 lines + Chart.js.

---

## 7. Per-role dashboard layouts (widgets ranked by job-to-be-done)

Desktop: 12-col grid, 2–3 widget rows; mobile: same order, stacked.

**Manager / B2B Owner** *(jobs: stock & supply → funds → security → reports)*
1. Alert strip: low/out-of-stock count + overdue shipments (click → filtered stock list)
2. 4× stat cards: Stock value · In-transit orders · Cash position · Open tickets (all click-through)
3. Supply monitor mini-board (top 5 in-transit, "View all")
4. Receivables vs payables aging donut (read-only)
5. Sales trend line (30d) + Reports button · 6. Team/security summary: active users, last logins

**HR / Finance** *(jobs: payroll → aging → invoices → ledger)*
1. This-month payroll stat card (paid/pending) + "Run payroll"
2. Receivables overdue list (top 5, red) + Payables due-soon — both with "Record payment" drawer
3. Cash inflow/outflow bar (monthly) · 4. Invoice stats: Draft/Sent/Overdue counts + "New invoice"
5. Budget vs actual top-3 overruns · 6. Quick links: ledger entry, weekly report, supply update

**Customer Support** *(jobs: answer tickets, fastest-first)*
1. "Open tickets" hero stat + oldest-unanswered card (one click → thread)
2. Inbox-by-source strip: WhatsApp / Social / Web / Email counts (click → filtered inbox)
3. My open threads list (5) · 4. Resolved today / avg first-response stats · 5. Pending-customer list (nudge)

**Marketing** *(jobs: trends → campaigns → pipeline → sends)*
1. **Next-festival countdown banner** ("Eid-ul-Adha in 21 days — schedule a campaign") → prefilled builder
2. Sales-trend chart with filter chips (segment/period, ≤2s re-render)
3. Loyal-customers top-10 table + "Export segment" · 4. Pipeline funnel bar + open-deal value
5. Scheduled campaigns list (next 3) + one-click "Send now" bulk card · 6. Automation rules toggles

**Customer (portal home)** *(jobs: see offers → raise ticket → track)*
1. Active offers/campaign cards (images optional, text-first)
2. "Need help? Create a ticket" primary button · 3. My tickets status list with badges · 4. Recent order/purchase summary (if linked)

---

## 8. Implementation notes for the Django team

- `base.html` renders nav from a single `NAV_ITEMS` dict keyed by role group → one place to maintain §2.4; wrap URLs in `user_passes_test`/`PermissionRequiredMixin` server-side (NFR 3.1–3.4).
- Partials: `_stat_card.html`, `_table.html` (pass `columns` + `data-label`s), `_badge.html` (maps enum→class), `_pagination.html`, `_empty.html`, `_skeleton_chart.html`.
- Money/date formatting: template filters `taka` (`৳ 12,500.00`) and `dmy` (`DD/MM/YYYY`) in `templatetags/ui.py`.
- Print stylesheet only for invoice detail (H9).
- One accent color + 6 semantic tints = whole palette; do not introduce per-module colors.

**Open items for next planning doc:** ticket→WhatsApp channel mock vs real integration boundary; whether customer portal registration is email-verified (keep simple: admin-created accounts + password reset).
