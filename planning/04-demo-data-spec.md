# 04 — Demo Data Specification (Bangladesh B2B)

**Project:** B2B Business Management System (ERP + CRM) · CSE-347
**Status:** Authoritative data contract from **WP-0.6 (Wave W2)** onward. WP-1.9 loads the reference
fixtures; WP-5.4 (W15) implements full generation and produces the golden DB. Feature lanes must
generate rows that fit this document — do not invent field names, enum values, areas, or volumes.
**Consumes:** `planning/01-architecture.md` §4 (models — field names are exact), `planning/03-build-roadmap.md`
§2.6 (fixture/seed strategy) and §4 (demo data strategy).

> **Rule of precedence.** 01 §4 wins on model/field names and enum values. 03 §4 wins on demo
> volumes and the named Bangladesh content. This document reconciles the two and is the only place
> where CSV headers, the seed constant, the date anchor, and load order are declared.

---

## 1. Determinism contract

### 1.1 Seed constant

```python
SEED = 20260347
rng = random.Random(SEED)          # exactly one instance per seed run
```

- **`20260347` is the only seed.** Every generated value comes from this `Random` instance; no
  `random.random()` module-level calls, no `secrets`, no UUID randomness.
- **Draw order is part of the contract.** Models are generated in the load order of §7. Reordering
  generation without bumping `SEED` changes every downstream row and invalidates the golden DB.
- Tests and `seed_demo --dry-run` pin the same constant, so the plan table is stable from day one.
- Two `seed_demo --reset --scale {minimal,demo}` runs on the same commit must produce identical row
  counts, identical enum distributions, and identical KPI aggregates (WP-5.4 acceptance).

### 1.2 Fixed "today" anchor

```python
SEED_ANCHOR = date(2027, 2, 17)    # the seed's only notion of "today"
```

- Every relative date is computed as `SEED_ANCHOR ± timedelta(days=n)`. No generator may call
  `date.today()`, `datetime.now()`, or `time.time()`.
- The anchor is the **demo-week anchor** (W15–W16 land in February 2027). If the demo date moves,
  WP-5.4 changes this one constant, regenerates the golden DB once, and records the change in §8.
  It must stay within ±7 days of the real demo day, because dashboards use the wall clock.
- Countdown/“next festival” logic must accept an injected `as_of` argument. Tests pass
  `as_of=SEED_ANCHOR`; views pass `timezone.localdate()`. No test may depend on the machine clock.
- `created_at` / `updated_at` are `auto_now*` fields. After creation the seeder overwrites them with
  deterministic timestamps derived from `SEED_ANCHOR` using a single queryset `update()` per model.

### 1.3 Money, dates, timezone

| Topic | Rule |
|---|---|
| Currency | **BDT only.** `DecimalField(max_digits=12, decimal_places=2)`. Never a currency column, never USD. |
| Money maths | `Decimal` everywhere; quantize to `Decimal("0.01")`. Floats are forbidden in generators. |
| Stored datetimes | UTC (`USE_TZ=True`). Seed aware datetimes in `Asia/Dhaka`, let Django convert to UTC. |
| Display datetimes | Convert with `timezone.localtime()` and render through the `dmy` filter (`DD/MM/YYYY`). Never format in a view. |
| DateFields | Calendar dates (`since`, `due_date`, `issued_on`, `expected_date`). No timezone shift is ever applied. |
| CSV dates | ISO `YYYY-MM-DD`. CSV money | plain decimal, 2 dp, **no `৳`, no thousands separators**. |
| Text | UTF-8, Bengali allowed in festival greeting tags and ticket bodies; names/companies in English. |

### 1.4 Determinism rules for generators

1. One `random.Random(20260347)` instance, passed down to every builder function.
2. Fixed phrase pools (§4.5) are ordered lists; pick with `rng.choice(pool)` only.
3. No wall-clock, no locale-dependent formatting, no `set` iteration when order affects draws.
4. Generated transactions may only reference reference rows loaded at the same scale (§7.3).
5. `--scale demo` never runs inside CI/tests; `--scale minimal` must finish in <10 s; demo <60 s.
6. All writes for one scale run in one transaction per app phase; a failure rolls back the phase.

---

## 2. Identity and access model (who exists)

### 2.1 Staff users — 8 at demo scale, 4 at minimal

Password for **every** seeded user is `Demo12345!` (documented in README for the demo; WP-1.9).

| Role | Name | Email | Minimal |
|---|---|---|---|
| MANAGER | Ayesha Siddiqua | `owner@b2bdemo.com.bd` | yes |
| MANAGER | Rezaul Karim | `manager@b2bdemo.com.bd` | no |
| HR_FINANCE | Tanvir Ahmed | `hr@b2bdemo.com.bd` | yes |
| HR_FINANCE | Sharmin Chowdhury | `finance@b2bdemo.com.bd` | no |
| SUPPORT | Fahim Hassan | `support1@b2bdemo.com.bd` | yes |
| SUPPORT | Mitu Barua | `support2@b2bdemo.com.bd` | no |
| MARKETING | Sadia Islam | `marketing1@b2bdemo.com.bd` | yes |
| MARKETING | Arif Mahmud | `marketing2@b2bdemo.com.bd` | no |

### 2.2 Customer logins — 5 at demo scale, 1 at minimal

`User.role = CUSTOMER` and `User.customer` points at the matching `support.Customer` row.
These are staff-created accounts (01 §4.1 open item resolved: no self-signup for the demo).

| Customer record | Email | Password | Minimal |
|---|---|---|---|
| Rahman Traders | `rafiq@rahmantraders.com.bd` | `Demo12345!` | yes |
| Chattogram Steel Mart | `karim@ctgsteelmart.com.bd` | `Demo12345!` | no |
| Sylhet Hardware House | `golam@sylhethardware.com.bd` | `Demo12345!` | no |
| Khulna Trading Co. | `habib@khulnatrading.bd` | `Demo12345!` | no |
| Rajshahi Distributors | `aziz@rajshahidist.bd` | `Demo12345!` | no |

> **Total `accounts.User`:** 14 at demo (9 staff + 5 customers), 5 at minimal
> (4 staff + 1 customer). The ninth staff row is the legacy
> `marketing1@b2bdemo.com.bd` login: the WP-1.9 fixtures and Playwright suite use
> the shorter `manager@`/`hr@`/`support@`/`marketing@` addresses, while
> `data/csv/pipeline.csv` names `marketing1@`/`marketing2@` in its `owner`
> column. Keeping the alias makes the shipped CSV import-clean on a seeded DB.

---

## 3. Volume contract (`--scale minimal` vs `--scale demo`)

`minimal` is the **test** scale (fast, deterministic, used by `TestCase`); `demo` is the
**presentation** scale. Counts are for a fresh `seed_demo --reset`.

| # | Model | minimal | demo | Notes |
|---|---|---:|---:|---|
| 1 | `accounts.User` | 5 | 14 | §2 (9 staff incl. CSV alias + 5 customer logins) |
| 2 | `support.Customer` | 6 | 30 | 5 areas; 6 loyal at demo |
| 3 | `inventory.StockItem` | 12 | 50 | 33 IN_STOCK / 12 LOW / 5 OUT at demo |
| 4 | `supplychain.Supplier` | 4 | 10 | 6 international + 4 local vendor |
| 5 | `finance.Employee` | 4 | 12 | §4.4 |
| 6 | `automation.FestivalEvent` | 8 | 14 | §5 |
| 7 | `supplychain.SupplyOrder` | 6 | 40 | 14 IMPORT + 26 LOCAL at demo |
| 8 | `supplychain.SupplyOrderItem` | 18 | 120 | 3 lines per order |
| 9 | `inventory.StockMovement` † | 24 | 120 | optional but recommended (01 §4.2) |
| 10 | `finance.LedgerEntry` | 25 | 220 | 12 months, all 9 `FinanceType` values |
| 11 | `finance.Payable` | 4 | 30 | all 4 aging buckets at demo |
| 12 | `finance.Receivable` | 6 | 45 | all 4 aging buckets at demo |
| 13 | `finance.Invoice` | 8 | 60 | 5 DRAFT/20 SENT/25 PAID/8 OVERDUE/2 VOID |
| 14 | `finance.InvoiceLine` | 16 | 120 | 2 lines per invoice |
| 15 | `finance.PayrollRun` | 8 | 48 | 4 employees × 2 months / 12 × 4 months |
| 16 | `finance.Budget` † | 3 | 12 | optional Tier-3 model (01 §4.4) |
| 17 | `support.Ticket` | 10 | 100 | source mix §3.3 |
| 18 | `support.TicketMessage` | 26 | 260 | 1 opening + 160 replies at demo |
| 19 | `sales.SalesOpportunity` | 10 | 55 | all 7 stages; 18 WON / 10 LOST |
| 20 | `sales.StageEvent` † | 8 | 40 | optional funnel-duration evidence |
| 21 | `automation.Campaign` | 3 | 12 | 5 DRAFT/2 SCHEDULED/2 QUEUED/3 SENT |
| 22 | `automation.NotificationJob` | 2 | 12 | 8 DONE / 2 PENDING / 2 FAILED |
| 23 | `automation.AutomationRule` | 4 | 4 | one per `AutomationType` |
| 24 | `automation.RecipientLog` † | 20 | 60 | optional per-message send evidence |
| — | **Total rows** | **240** | **1488** | † optional models included |

### 3.1 Inventory status split (demo)

- **OUT_OF_STOCK (5, quantity 0):** `EG-005`, `TX-003`, `HM-001`, `HM-009`, `HM-015`.
- **LOW_STOCK (12, quantity `1 .. reorder_level - 1`):** `EG-007`, `EG-010`, `EG-012`,
  `EG-016`, `TX-001`, `TX-006`, `TX-009`, `TX-014`, `HM-002`, `HM-007`, `HM-012`, `HM-018`.
- **IN_STOCK (33):** quantity `reorder_level + rng.randint(5, max(10, reorder_level))`.

Minimal scale takes the prefix SKU subset `EG-001..EG-004, EG-007, EG-008..EG-010, TX-001,
TX-003, TX-005, TX-008` (suppliers S1/S3/S7/S8 only).

### 3.2 Supply orders (demo)

| Kind | DRAFT | PLACED | IN_TRANSIT | AT_CUSTOMS | DELIVERED | CANCELLED | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| IMPORT | 1 | 2 | 4 | 3 | 4 | 0 | 14 |
| LOCAL_VENDOR | 2 | 8 | 0 | 0 | 14 | 2 | 26 |

- References: `IMP-2027-001` … `IMP-2027-014` and `LCL-2027-001` … `LCL-2027-026`
  (`reference` is unique, 01 §4.3). Amount = sum of the 3 line totals.
- `AT_CUSTOMS` rows have `expected_date` on `2027-02-19/20/22`, so the monitor board is amber at
  the anchor. 8 LOCAL_VENDOR `PLACED` rows are the “local vendor pending” tab.
- `region` values: `Dhaka`, `Chattogram`, `Sylhet` (each non-empty, so `track_area_order()` works).
- Minimal: 2 IMPORT (1 PLACED, 1 AT_CUSTOMS) + 4 LOCAL_VENDOR (2 PLACED, 2 DELIVERED).

### 3.3 Tickets (demo)

| Source | Count | | Status | Count |
|---|---:|---|---|---:|
| WHATSAPP | 45 | | NEW | 12 |
| MESSENGER | 20 | | OPEN | 20 |
| EMAIL | 15 | | IN_PROGRESS | 18 |
| PHONE | 10 | | WAITING_CUSTOMER | 10 |
| PORTAL | 10 | | RESOLVED | 30 |
| **Total** | **100** | | CLOSED | 10 |

- 30 RESOLVED tickets carry a 3-message thread so first-response stats are non-zero.
- 2 tickets are created on `SEED_ANCHOR` itself; the rest span the previous 45 days.
- At least one URGENT phone escalation and one WhatsApp customs question use the §4.5 phrases.
- Minimal: 10 tickets — WhatsApp 4, Messenger 2, Email 2, Phone 1, Portal 1; statuses
  NEW 2, OPEN 2, IN_PROGRESS 1, WAITING_CUSTOMER 1, RESOLVED 3, CLOSED 1.

### 3.4 Invoices and aging (demo)

| `InvoiceStatus` | DRAFT | SENT | PAID | OVERDUE | VOID | Total |
|---|---:|---:|---:|---:|---:|---:|
| Count | 5 | 20 | 25 | 8 | 2 | 60 |

- `issued_on` spans `2026-08-15 .. 2027-02-15`; `due_on = issued_on + 15 or 30 days`.
  The older rows exist so the `90+` receivable bucket can hold six invoices — with
  a November start no due date can be more than 74 days past the anchor.
- `total == subtotal + tax`, tax = 5 % VAT on subtotal, `Decimal` only. 2 lines/invoice.
- 45 of the 53 issued invoices create a receivable (25 PAID, 12 SENT, 8 OVERDUE).
  The other 8 SENT invoices are legacy/imported documents with no AR link; the
  receivable count is the §3 volume, not the invoice count.
- **Aging buckets** (`aging_days()` = `SEED_ANCHOR - due_date`):

| Bucket | Payable | Receivable |
|---|---:|---:|
| 0–30 | 16 | 20 |
| 31–60 | 8 | 11 |
| 61–90 | 4 | 8 |
| 90+ | 2 | 6 |
| **Overdue rows** | **1** | **8** |

Total overdue = **9** (03 §4). Minimal: payable 4 / receivable 6, buckets 0–30 and 90+ only,
2 overdue rows.

### 3.5 Ledger (12 months) — demo

Span `2026-03-01 .. 2027-02-28`; one entry per meaningful business event plus monthly rent/utilities.

| `FinanceType` | Count | Inflow? |
|---|---:|:---:|
| SALES_RECEIPT | 78 | ● |
| OTHER_INCOME | 8 | ● |
| PURCHASE_PAYMENT | 50 | |
| PAYROLL | 24 | |
| RENT | 12 | |
| UTILITIES | 12 | |
| LOGISTICS | 14 | |
| TAX | 8 | |
| MISC_EXPENSE | 14 | |
| **Total** | **220** | |

Minimal 25: SALES_RECEIPT 8, OTHER_INCOME 2, PURCHASE_PAYMENT 5, PAYROLL 4, RENT 2,
UTILITIES 1, LOGISTICS 1, TAX 1, MISC_EXPENSE 1 — still spans 12 months and all 9 types.

### 3.6 Payroll (demo)

- 12 employees × 4 recent periods: **2026-11, 2026-12, 2027-01, 2027-02**.
- 2026-11 and 2026-12 are **Processed** (24 runs → 24 `PAYROLL` ledger entries).
- 2027-01 and 2027-02 are **Draft** (24 runs, no ledger entry yet) — the payroll demo starts here.
- `gross = basic_salary`, `deduction` = 5 % tax + a fixed advance for 3 employees; `net = gross - deduction`.
- Minimal: 4 employees × 2 periods (2026-12 Processed, 2027-02 Draft).

### 3.7 Pipeline (demo)

| `SalesStage` | Count |
|---|---:|
| NEW_LEAD | 7 |
| CONTACTED | 6 |
| QUALIFIED | 5 |
| PROPOSAL_SENT | 5 |
| NEGOTIATION | 4 |
| WON | 18 |
| LOST | 10 |
| **Total** | **55** |

- 6 loyal customers (≥3 WON deals each): Rahman Traders, Alam Electronics & Lighting,
  Chowdhury Distribution Ltd, Chattogram Steel Mart, Sylhet Hardware House, Rajshahi Distributors.
- 4 open opportunities have `expected_close_date < SEED_ANCHOR` (red overdue rows).
- WON rows have `closed_at`; LOST rows have `closed_at` + one of the fixed `lost_reason` phrases.
- Minimal 10: NEW_LEAD 2, CONTACTED 1, QUALIFIED 2, PROPOSAL_SENT 1, NEGOTIATION 1, WON 2, LOST 1.

### 3.8 Campaigns and jobs (demo)

| `CampaignStatus` | DRAFT | SCHEDULED | QUEUED | SENT | Total |
|---|---:|---:|---:|---:|---:|
| Count | 5 | 2 | 2 | 3 | 12 |

- SCHEDULED: **Eid-ul-Fitr** (`scheduled_at = 2027-03-03 10:00` Asia/Dhaka) and
  **Pohela Boishakh** (`2027-04-07 10:00`) — festival date minus 7 days.
- QUEUED: Language Day offer and Ramadan iftar bundle. SENT: Durga Puja 2026, winter clearance,
  Eid-ul-Adha 2026 (historical).
- `NotificationJob` 12: 8 DONE (3 current SENT + 5 historical one-offs), 2 PENDING (QUEUED),
  2 FAILED (retry evidence for the send log). No row is left RUNNING.
- Minimal: 1 SENT (job DONE), 1 QUEUED (job PENDING), 1 DRAFT (no job).

### 3.9 Automation rules (both scales)

One row per `AutomationType`: `EMAIL_BLAST`, `SMS_BLAST`, `FESTIVAL_OFFER`, `LOW_STOCK_ALERT`.
`FESTIVAL_OFFER` is active with `{"trigger": "festival_soon", "days": 21, "channel": "EMAIL"}`.

---

## 4. Reference catalogues

### 4.1 Customers — 30 (all five areas)

Loyal customers are marked ★. `since` drives loyalty age; `notes` is short and human.

| # | Contact | Company | Email | Phone | Area | Since |
|---|---|---|---|---|---|---|
| 1 | Md. Rafiqul Islam ★ | Rahman Traders | `rafiq@rahmantraders.com.bd` | +8801812345601 | Dhaka | 2019-03-12 |
| 2 | Nusrat Jahan | Nusrat Fashion House | `nusrat@nusratfashion.bd` | +8801812345602 | Dhaka | 2021-07-05 |
| 3 | Shahidul Alam ★ | Alam Electronics & Lighting | `shahid@alamelectronics.com.bd` | +8801812345603 | Dhaka | 2018-01-22 |
| 4 | Farhana Akter | Farhana Boutique | `farhana@farhanaboutique.bd` | +8801812345604 | Dhaka | 2022-09-14 |
| 5 | Kamrul Hasan | Hasan Hardware Mart | `kamrul@hasanhardware.com.bd` | +8801812345605 | Dhaka | 2017-05-30 |
| 6 | Taslima Begum | Taslima Home Kitchen | `taslima@taslimahome.bd` | +8801812345606 | Dhaka | 2020-11-08 |
| 7 | Imran Chowdhury ★ | Chowdhury Distribution Ltd | `imran@chowdhurydist.com.bd` | +8801812345607 | Dhaka | 2016-08-19 |
| 8 | Rina Sultana | Rina Cosmetics Corner | `rina@rinacosmetics.bd` | +8801812345608 | Dhaka | 2023-02-11 |
| 9 | Anwar Hossain | Anwar Steel & Fittings | `anwar@anwarsteel.com.bd` | +8801812345609 | Dhaka | 2015-12-03 |
| 10 | Salma Khatun | Salma General Store | `salma@salmastore.bd` | +8801812345610 | Dhaka | 2021-04-27 |
| 11 | Mizanur Rahman | Mizan Packaging Supplies | `mizan@mizanpack.com.bd` | +8801812345611 | Dhaka | 2019-10-16 |
| 12 | Jannatul Ferdous | Jannat Fabrics | `jannat@jannatfabrics.bd` | +8801812345612 | Dhaka | 2022-06-01 |
| 13 | Abdul Karim ★ | Chattogram Steel Mart | `karim@ctgsteelmart.com.bd` | +8801812345613 | Chattogram | 2018-11-20 |
| 14 | Rubel Das | Rubel Lighting House | `rubel@rubellighting.com.bd` | +8801812345614 | Chattogram | 2020-03-09 |
| 15 | Nazma Akter | Nazma Textile Depot | `nazma@nazmatextile.bd` | +8801812345615 | Chattogram | 2017-09-25 |
| 16 | Faisal Mahmud | Faisal Frozen Foods | `faisal@faisalfrozen.bd` | +8801812345616 | Chattogram | 2021-01-18 |
| 17 | Sheuli Rani Das | Sheuli Home Decor | `sheuli@sheulidecor.bd` | +8801812345617 | Chattogram | 2023-05-07 |
| 18 | Belal Uddin | Belal Traders | `belal@belaltraders.com.bd` | +8801812345618 | Chattogram | 2016-07-12 |
| 19 | Marium Chowdhury | Marium Kitchenware | `marium@mariumkitchen.bd` | +8801812345619 | Chattogram | 2022-12-02 |
| 20 | Golam Kibria ★ | Sylhet Hardware House | `golam@sylhethardware.com.bd` | +8801812345620 | Sylhet | 2019-06-14 |
| 21 | Runa Laila | Runa Fashion Point | `runa@runafashion.bd` | +8801812345621 | Sylhet | 2021-08-23 |
| 22 | Shafiq Ahmed | Shafiq Enterprise | `shafiq@shafiqenterprise.bd` | +8801812345622 | Sylhet | 2018-04-06 |
| 23 | Priya Sen | Priya Home & Living | `priya@priyahome.bd` | +8801812345623 | Sylhet | 2023-03-19 |
| 24 | Habibur Rahman | Khulna Trading Co. | `habib@khulnatrading.bd` | +8801812345624 | Khulna | 2017-02-28 |
| 25 | Sharmin Sultana | Sharmin Cosmetics | `sharmin@sharmincosmetics.bd` | +8801812345625 | Khulna | 2022-10-10 |
| 26 | Delwar Hossain | Delwar Electricals | `delwar@delwarelectricals.bd` | +8801812345626 | Khulna | 2019-12-15 |
| 27 | Nasrin Akter | Nasrin Variety Store | `nasrin@nasrinvariety.bd` | +8801812345627 | Khulna | 2020-05-21 |
| 28 | Azizur Rahman ★ | Rajshahi Distributors | `aziz@rajshahidist.bd` | +8801812345628 | Rajshahi | 2016-11-11 |
| 29 | Sabina Yasmin | Sabina Textiles | `sabina@sabinatextiles.bd` | +8801812345629 | Rajshahi | 2021-03-04 |
| 30 | Mahfuz Alam | Mahfuz Packaging | `mahfuz@mahfuzpack.bd` | +8801812345630 | Rajshahi | 2023-07-27 |

Notes pool: “monthly restock”, “seasonal buyer”, “credit terms 30 days”, “prefers WhatsApp”,
“bulk fabric buyer”, “needs delivery to project site”. Minimal scale loads #1, #3, #13, #20, #24, #28
(all five areas covered).

### 4.2 Suppliers — 10 (6 international + 4 local vendor)

| Code | Name | Contact | Phone | Email | Country | Kind |
|---|---|---|---|---|---|---|
| S1 | Shenzhen Guanghua Electronics Co. | Li Wei | +8675588001200 | `sales@guanghua-elec.cn` | China | INTERNATIONAL |
| S2 | Ningbo Yijia Hardware | Chen Hao | +8657487713300 | `export@ningboyijia.cn` | China | INTERNATIONAL |
| S3 | Guangzhou Textile Group | Zhou Min | +8620838812000 | `trade@gztextilegroup.cn` | China | INTERNATIONAL |
| S4 | Busan Marine Foods Co. | Park Ji-hoon | +82517402200 | `export@busanmarine.kr` | South Korea | INTERNATIONAL |
| S5 | Seoul Cosmetics Lab | Kim Seo-yeon | +82327205500 | `b2b@seoulcosmetics.kr` | South Korea | INTERNATIONAL |
| S6 | Dongguan PolyPack | Liu Fang | +8676988221100 | `sales@dgpolypack.cn` | China | INTERNATIONAL |
| S7 | Karim Bhai Electronics | Md. Karim Mia | +8801711223344 | `karim@karimbhaielectronics.bd` | Bangladesh | LOCAL_VENDOR |
| S8 | Shanti Textiles Ltd | Md. Shahidul Islam | +8801711234567 | `sales@shantitextiles.com.bd` | Bangladesh | LOCAL_VENDOR |
| S9 | Chattogram Trading House | Nurul Absar | +8801811556677 | `info@ctgtradinghouse.bd` | Bangladesh | LOCAL_VENDOR |
| S10 | Rupganj Packaging | Abdul Barek | +8801911667788 | `orders@rupganjpack.bd` | Bangladesh | LOCAL_VENDOR |

Local addresses (for realism, not a model field): S7 Idgah Bazar, Dhaka; S8 Tejgaon I/A, Dhaka;
S9 Agrabad, Chattogram; S10 Rupganj, Narayanganj. 03 §4 also names **Rana Steel & Hardware**
(Nawabganj, Dhaka) and **Meghna Cold Chain** (Chattogram) — keep them as reserve vendors for the
report's supplier table, not seeded, so the demo total stays at 10.

All `is_active = True`; minimal loads S1, S3, S7, S8 (2 international + 2 local).

### 4.3 Product catalogue — 50 StockItems

Locations: **DCW** = `Dhaka Central Warehouse`, **CBW** = `CTG Bond Warehouse`,
**SD** = `Sylhet Depot`. Price is the catalogue `unit_price` used on `SupplyOrderItem` /
`InvoiceLine`; `StockItem` itself has no price field (01 §4.2). Supplier names are abbreviated in
this table for width — the stored `Supplier.name` is always the **full** name from §4.2
(e.g. `Shenzhen Guanghua Electronics Co.`), and that full string is the CSV natural key.

| SKU | Product | Unit | Reorder | Location | Supplier | Price BDT |
|---|---|---|---:|---|---|---:|
| EG-001 | LED Panel Light 40W | pcs | 40 | DCW | Shenzhen Guanghua | 1150 |
| EG-002 | LED Panel Light 24W | pcs | 40 | DCW | Shenzhen Guanghua | 780 |
| EG-003 | LED Bulb 12W | pcs | 100 | DCW | Shenzhen Guanghua | 180 |
| EG-004 | LED Driver 40W | pcs | 50 | DCW | Shenzhen Guanghua | 420 |
| EG-005 | LED Driver 24W | pcs | 50 | CBW | Shenzhen Guanghua | 310 |
| EG-006 | LED Floodlight 100W | pcs | 25 | CBW | Shenzhen Guanghua | 2650 |
| EG-007 | LED Street Light 60W | pcs | 20 | DCW | Shenzhen Guanghua | 3900 |
| EG-008 | MCB Distribution Board 8-Way | pcs | 30 | DCW | Karim Bhai Electronics | 1450 |
| EG-009 | MCB Distribution Board 12-Way | pcs | 25 | CBW | Karim Bhai Electronics | 2100 |
| EG-010 | MCB 32A Single Pole | pcs | 120 | DCW | Karim Bhai Electronics | 240 |
| EG-011 | Copper Wire 2.5mm (100m coil) | coil | 35 | DCW | Ningbo Yijia | 4650 |
| EG-012 | Copper Wire 1.5mm (100m coil) | coil | 40 | CBW | Ningbo Yijia | 2950 |
| EG-013 | PVC Conduit Pipe 20mm (3m) | pcs | 200 | DCW | Ningbo Yijia | 95 |
| EG-014 | PVC Junction Box | pcs | 150 | SD | Ningbo Yijia | 65 |
| EG-015 | Digital Signage Stand 55 inch | pcs | 10 | DCW | Shenzhen Guanghua | 12500 |
| EG-016 | Digital Signage Stand 43 inch | pcs | 12 | CBW | Shenzhen Guanghua | 8900 |
| EG-017 | Smart Wi-Fi Switch 2-Gang | pcs | 60 | DCW | Karim Bhai Electronics | 1350 |
| EG-018 | IPS Battery 100Ah | pcs | 15 | CBW | Shenzhen Guanghua | 18500 |
| TX-001 | Woven Cotton Fabric 60 inch | metre | 150 | DCW | Guangzhou Textile Group | 210 |
| TX-002 | Printed Cotton Fabric 44 inch | metre | 150 | DCW | Guangzhou Textile Group | 245 |
| TX-003 | Denim Fabric 12oz | metre | 120 | DCW | Guangzhou Textile Group | 390 |
| TX-004 | Polyester Yarn 150D | kg | 200 | DCW | Guangzhou Textile Group | 185 |
| TX-005 | Cotton Yarn 30s | kg | 200 | DCW | Shanti Textiles | 165 |
| TX-006 | Viscose Fabric | metre | 100 | CBW | Guangzhou Textile Group | 275 |
| TX-007 | Georgette Fabric | metre | 100 | DCW | Guangzhou Textile Group | 230 |
| TX-008 | Muslin Fabric | metre | 80 | DCW | Shanti Textiles | 195 |
| TX-009 | Lining Fabric | metre | 100 | CBW | Shanti Textiles | 120 |
| TX-010 | Interlining Fabric | metre | 90 | DCW | Shanti Textiles | 110 |
| TX-011 | Cotton Thread Spool 5000m | spool | 150 | DCW | Shanti Textiles | 95 |
| TX-012 | Garment Button Set (gross) | gross | 60 | DCW | Shanti Textiles | 240 |
| TX-013 | Zipper 20cm (100 pcs) | pack | 50 | CBW | Shanti Textiles | 380 |
| TX-014 | Woven Label Roll (1000 pcs) | roll | 40 | DCW | Rupganj Packaging | 650 |
| HM-001 | Stainless Steel Pressure Cooker 5L | pcs | 20 | SD | Chattogram Trading House | 2850 |
| HM-002 | Non-Stick Frying Pan 28cm | pcs | 30 | DCW | Ningbo Yijia | 1350 |
| HM-003 | Melamine Dinner Set 32-pc | set | 25 | SD | Ningbo Yijia | 2250 |
| HM-004 | Stainless Steel Tiffin Carrier 4-Tier | pcs | 40 | DCW | Chattogram Trading House | 980 |
| HM-005 | Ceramic Tea Set 15-pc | set | 20 | SD | Ningbo Yijia | 1750 |
| HM-006 | Kitchen Knife Set 5-pc | set | 35 | DCW | Ningbo Yijia | 1250 |
| HM-007 | Cosmetic Gift Set — Skincare 5-pc | set | 25 | DCW | Seoul Cosmetics Lab | 2450 |
| HM-008 | Face Wash 100ml (pack of 12) | pack | 40 | DCW | Seoul Cosmetics Lab | 1680 |
| HM-009 | Body Lotion 200ml (pack of 12) | pack | 40 | CBW | Seoul Cosmetics Lab | 2160 |
| HM-010 | Lipstick Assortment (24 pcs) | box | 30 | DCW | Seoul Cosmetics Lab | 3600 |
| HM-011 | Corrugated Carton 5-Ply (25) | bundle | 60 | DCW | Dongguan PolyPack | 1450 |
| HM-012 | Corrugated Carton 3-Ply (25) | bundle | 80 | DCW | Dongguan PolyPack | 980 |
| HM-013 | PET Jar 500ml (100) | pack | 50 | DCW | Rupganj Packaging | 1650 |
| HM-014 | PET Jar 250ml (100) | pack | 50 | CBW | Rupganj Packaging | 1100 |
| HM-015 | Frozen Hilsa Fish 1kg | kg | 40 | CBW | Busan Marine Foods | 1450 |
| HM-016 | Frozen Rohu Fish 1kg | kg | 40 | CBW | Busan Marine Foods | 620 |
| HM-017 | Frozen Shrimp 500g | pack | 30 | CBW | Busan Marine Foods | 890 |
| HM-018 | Steel Almirah 4-Shelf | pcs | 10 | DCW | Chattogram Trading House | 16500 |

> **Schema limitation (WP-5.4).** `inventory.StockItem` has no `unit_cost` or
> `price` column (01 §4.2 is frozen). The prices above are catalogue values used
> on `SupplyOrderItem.unit_price` and `InvoiceLine.unit_price`; the Manager
> dashboard's "stock value" tile is hard-coded to `৳ 0.00` by
> `dashboard.services.summary`. The seed cannot make that one KPI non-zero
> without a schema change, so it is called out in the W15 report instead.

### 4.4 Employees — 12 (payroll roster)

| # | Name | Designation | Phone | Email | Basic BDT | Joined |
|---|---|---|---:|---|---:|---|
| 1 | Md. Jasim Uddin | Accounts Officer | +8801611002201 | `jasim@b2bdemo.com.bd` | 42000 | 2021-02-01 |
| 2 | Farzana Yesmin | Senior Accountant | +8801611002202 | `farzana@b2bdemo.com.bd` | 56000 | 2019-07-15 |
| 3 | Shahin Alam | Warehouse In-charge (Dhaka) | +8801611002203 | `shahin@b2bdemo.com.bd` | 38000 | 2020-09-01 |
| 4 | Nazmul Hossain | Warehouse In-charge (Chattogram) | +8801611002204 | `nazmul@b2bdemo.com.bd` | 36000 | 2022-01-10 |
| 5 | Rakibul Islam | Sales Officer | +8801611002205 | `rakib@b2bdemo.com.bd` | 45000 | 2021-11-20 |
| 6 | Sumaiya Akter | Sales Officer | +8801611002206 | `sumaiya@b2bdemo.com.bd` | 45000 | 2023-03-06 |
| 7 | Tanjila Rahman | Support Executive | +8801611002207 | `tanjila@b2bdemo.com.bd` | 32000 | 2022-08-14 |
| 8 | Sabbir Ahmed | Support Executive | +8801611002208 | `sabbir@b2bdemo.com.bd` | 30000 | 2023-05-22 |
| 9 | Abdul Malek | Field Delivery Man | +8801611002209 | `malek@b2bdemo.com.bd` | 24000 | 2018-06-03 |
| 10 | Rashed Mia | Field Delivery Man | +8801611002210 | `rashed@b2bdemo.com.bd` | 22000 | 2019-09-17 |
| 11 | Nusrat Parvin | HR & Admin Manager | +8801611002211 | `parvin@b2bdemo.com.bd` | 85000 | 2017-04-11 |
| 12 | Mokbul Hossain | Office Assistant | +8801611002212 | `mokbul@b2bdemo.com.bd` | 22000 | 2020-12-01 |

Minimal: #1, #3, #5, #7. All 12 are `is_active=True`; payroll runs exist only for active employees.

### 4.5 Ticket body phrase pool

Use these verbatim (with `{name}`, `{sku}`, `{reference}` filled) so the inbox reads like a real
Bangladeshi B2B support queue:

1. “Assalamu alaikum, our last order of LED drivers ({reference}) is still at customs — when will it arrive?”
2. “Bhai, 2 boxes damaged in the last delivery, need replacement urgently.”
3. “Price list please for cotton fabric, we need 500 metres this month.”
4. “Payment done yesterday via bKash, please check and update our ledger.”
5. “The MCB boards you sent are 8-way, we ordered 12-way. Please advise.”
6. “Can you deliver to our Sylhet outlet by Thursday? Customer pickup is Friday.”
7. “Messenger: Is the 55 inch signage stand available in stock? Need 4 units.”
8. “URGENT — the frozen fish consignment temperature log shows a break. Call me.”

Staff replies use the canned complaint-update template (WP-3.1) + `Sohel`/`Farzana` signatures.

---

## 5. Festival calendar (2026–2027)

`automation/fixtures/festivals.json` must hold these 14 rows. `date` is a fixed `DateField`;
countdowns are computed against an injected `as_of`. **Religious dates are lunar estimates — WP-5.4
must re-verify them against the printed Bangladesh government calendar before the demo** and update
only `date` values, never the model fields.

| # | Event | Date | Kind | Greeting tag | Remind |
|---|---|---|---|---:|---:|
| 1 | Victory Day | 2026-12-16 | NATIONAL_DAY | — | 14 |
| 2 | Christmas | 2026-12-25 | FESTIVAL | Merry Christmas | 21 |
| 3 | Winter Jamai Shashthi | 2027-01-12 | COMMERCIAL | — | 21 |
| 4 | Ramadan Start | 2027-02-09 | COMMERCIAL | Ramadan Mubarak | 21 |
| 5 | Pohela Falgun | 2027-02-14 | COMMERCIAL | শুভ বসন্ত | 21 |
| 6 | International Mother Language Day (Shaheed Day) | 2027-02-21 | NATIONAL_DAY | — | 14 |
| 7 | Chaand Raat | 2027-03-09 | COMMERCIAL | Chaand Raat Mubarak | 14 |
| 8 | Eid-ul-Fitr | 2027-03-10 | FESTIVAL | Eid Mubarak | 21 |
| 9 | Independence Day | 2027-03-26 | NATIONAL_DAY | — | 14 |
| 10 | Pohela Boishakh (1434) | 2027-04-14 | FESTIVAL | শুভ নববর্ষ | 21 |
| 11 | May Day | 2027-05-01 | NATIONAL_DAY | — | 14 |
| 12 | Eid-ul-Adha | 2027-05-17 | FESTIVAL | Eid Mubarak | 21 |
| 13 | Summer Monsoon Clearance | 2027-06-01 | COMMERCIAL | — | 14 |
| 14 | Durga Puja (Bijoya Dashami) | 2027-10-10 | FESTIVAL | Joy Ma Durga | 21 |

Verification notes:

- Pohela Boishakh is fixed at **14 April** in the revised Bangladeshi calendar; Pohela Falgun is
  **14 February** (revised calendar, since 2020).
- Eid-ul-Fitr 2027 is expected **10 March** (Bangladesh government holiday list), Eid-ul-Adha
  **17 May 2027**. Both depend on moon sighting — confirm one week before the demo.
- Durga Puja 2027 runs 5–10 October; Vijaya Dashami is **10 October** (some gazettes list 9 October).
- The 2026 Durga Puja (18–20 October 2026) is history relative to the seed anchor; it is represented
  by a SENT campaign, not by a future calendar row.
- At `SEED_ANCHOR = 2027-02-17`, three events fall within 30 days: **Language Day (4)**,
  **Chaand Raat (20)**, **Eid-ul-Fitr (21)**. The dashboard “next festival” banner selects the
  nearest `kind=FESTIVAL` row, so it reads **“Eid-ul-Fitr in 21 days”** — matching 03 §7.
- Minimal scale loads 8 rows: #1, #4, #5, #6, #8, #10, #12, #14.
- **WP-5.4 verification (2026-12-08):** fixed national dates and both Eid dates
  match the Bangladesh 2027 holiday list (Eid-ul-Fitr **10 Mar**, Eid-ul-Adha
  **17 May**; Ramadan starts **9 Feb** after 30 fasting days). Durga Puja 2027
  runs 5–10 October and Vijaya Dashami is **10 Oct**. No date changes were needed.
- **Known banner gap (report, not fixed here):** `dashboard.services.next_festival`
  returns the nearest event of *any* kind, so at the anchor the Marketing banner
  shows Language Day (4 days) rather than Eid-ul-Fitr (21 days). The festival
  rows are correct; the `kind=FESTIVAL` filter belongs to the dashboard lane.

---

## 6. CSV contract (`data/csv/*.csv`)

Each file is UTF-8 (no BOM), comma-separated, RFC 4180 quoting, `\n` line endings, **header + 3
realistic sample rows**. Headers are exactly the 01 §4 model field names, in declaration order;
`created_at`/`updated_at` are never exported, and there is no `id` column. Booleans are `True`/`False`;
enums are UPPER_SNAKE; dates are ISO; money has 2 decimals and no `৳`.

**Foreign-key columns use natural keys, never database ids:** `supplier` = supplier name,
`customer` = customer email, `owner` = user email. Importers resolve them and reject unknown values.
`ledger.payable`, `ledger.receivable` and `ledger.payroll_run` are **traceability columns**: they are
present so the header set matches the model, must be blank in imports (services create links), and may
be filled with ids on export.

| File | Model | Columns (exact order) |
|---|---|---|
| `stock.csv` | `inventory.StockItem` | `name,sku,quantity,reorder_level,location,status,supplier` |
| `suppliers.csv` | `supplychain.Supplier` | `name,contact_person,phone,email,country,kind,is_active` |
| `customers.csv` | `support.Customer` | `name,company,email,phone,area,since,notes` |
| `ledger.csv` | `finance.LedgerEntry` | `type,amount,date,description,counterparty,payable,receivable,payroll_run` |
| `pipeline.csv` | `sales.SalesOpportunity` | `customer,title,amount,stage,expected_close_date,owner,closed_at,lost_reason` |

### 6.1 `data/csv/stock.csv`

```csv
name,sku,quantity,reorder_level,location,status,supplier
LED Panel Light 40W,EG-001,180,40,Dhaka Central Warehouse,IN_STOCK,Shenzhen Guanghua Electronics Co.
Woven Cotton Fabric 60 inch,TX-001,35,150,Dhaka Central Warehouse,LOW_STOCK,Guangzhou Textile Group
Stainless Steel Pressure Cooker 5L,HM-001,0,20,Sylhet Depot,OUT_OF_STOCK,Chattogram Trading House
```

`status` is derived by `StockItem.set_status()`; the importer recomputes it from `quantity` and
`reorder_level` and treats the file value as a warning if inconsistent.

### 6.2 `data/csv/suppliers.csv`

```csv
name,contact_person,phone,email,country,kind,is_active
Shenzhen Guanghua Electronics Co.,Li Wei,+8675588001200,sales@guanghua-elec.cn,China,INTERNATIONAL,True
Guangzhou Textile Group,Zhou Min,+8620838812000,trade@gztextilegroup.cn,China,INTERNATIONAL,True
Chattogram Trading House,Nurul Absar,+8801811556677,info@ctgtradinghouse.bd,Bangladesh,LOCAL_VENDOR,True
```

### 6.3 `data/csv/customers.csv`

```csv
name,company,email,phone,area,since,notes
Md. Rafiqul Islam,Rahman Traders,rafiq@rahmantraders.com.bd,+8801812345601,Dhaka,2019-03-12,Long-standing hardware retailer; orders monthly.
Nusrat Jahan,Nusrat Fashion House,nusrat@nusratfashion.bd,+8801812345602,Dhaka,2021-07-05,Boutique chain; buys printed cotton and georgette.
Abdul Karim,Chattogram Steel Mart,karim@ctgsteelmart.com.bd,+8801812345613,Chattogram,2018-11-20,LED and fittings distributor for Chattogram.
```

### 6.4 `data/csv/ledger.csv`

```csv
type,amount,date,description,counterparty,payable,receivable,payroll_run
SALES_RECEIPT,48500.00,2027-02-03,Payment received against invoice INV-2027-018,Rahman Traders,,,
PURCHASE_PAYMENT,212000.00,2027-02-08,Payment to Shenzhen Guanghua for IMP-2027-006,Shenzhen Guanghua Electronics Co.,,,
PAYROLL,318000.00,2027-01-31,January 2027 payroll run,Staff payroll,,,
```

### 6.5 `data/csv/pipeline.csv`

```csv
customer,title,amount,stage,expected_close_date,owner,closed_at,lost_reason
rafiq@rahmantraders.com.bd,Annual LED panel restock - 200 units,420000.00,NEGOTIATION,2027-03-05,marketing1@b2bdemo.com.bd,,
nusrat@nusratfashion.bd,Spring cotton fabric supply,185000.00,PROPOSAL_SENT,2027-03-18,marketing1@b2bdemo.com.bd,,
karim@ctgsteelmart.com.bd,Chattogram showroom lighting upgrade,260000.00,WON,2027-02-01,marketing2@b2bdemo.com.bd,2027-01-28,
```

Import rules (WP-4.3): duplicate matching by `sku` (stock), `email` (supplier/customer) and
`customer + title` (pipeline); a bad enum or unknown natural key is a row-level error, never a 500.
The same files are the demo uploads, so they must stay import-clean.

### 6.6 Importer contracts (WP-4.3)

`core/importers.py` registers one `ImportSpec` per module; the generic screen at
`/import/<type>/` is the canonical entry point, and each app exposes a shortcut that renders the
same screen:

| Import type (URL key) | Model | Natural key (upsert on) | App shortcut |
|---|---|---|---|
| `stock` | `inventory.StockItem` | `sku` | `/inventory/import/` (`stock_import`) |
| `suppliers` | `supplychain.Supplier` | `name` | `/supply/import/` (`supplier_import`) |
| `customers` | `support.Customer` | `email` | `/support/import/` (`customer_import`) |
| `pipeline` | `sales.SalesOpportunity` | `(title, customer email)` | `/sales/import/` (`pipeline_import`) |
| `ledger` | `finance.LedgerEntry` | `(date, description, amount)` | `/finance/import/` (`ledger_import`) |

- **Required columns**: `stock` = name, sku; `suppliers` = name; `customers` = name, email, since;
  `pipeline` = customer, title, amount, expected_close_date; `ledger` = type, amount, date,
  description. Every other column in §6 above is optional, and the shipped samples must always pass
  `validate_headers()` with zero errors.
- **Upserts**: a duplicate natural key updates the existing row (`updated` in the commit summary); a
  duplicate key *inside one file* is a row error naming the first line it appeared on.
- **Lookups**: `supplier` matches a supplier name, `customer` a customer email, `owner`/`user` a
  user email — case-insensitive; an unknown value is a row/column error, never a 500.
- **Enums**: `status` (StockStatus), `kind` (SupplierKind), `stage` (SalesStage) and `type`
  (FinanceType) accept UPPER_SNAKE, space or hyphen spellings; anything else lists the valid values.
- **Traceability**: `ledger.payable`, `ledger.receivable`, `ledger.payroll_run` must be blank on
  import (services create those links); `ledger.amount` must be positive. `stock.status` is
  recomputed from quantity vs reorder_level by `StockItem.save()`.
- **Dates/money**: ISO `YYYY-MM-DD` and plain decimal BDT (`420000.00`); UTF-8 with or without BOM is
  accepted, and Bengali text round-trips unchanged.

---

## 7. Load order and golden DB

### 7.1 Fixed order (03 §2.6)

```
accounts → support → inventory → supplychain → finance → sales → automation → dashboard
```

`dashboard` has no models; its step only warms caches / verifies aggregates. Within a phase:
reference rows first, then generated rows.

### 7.2 Dependency back-fills (because FKs are nullable by design)

The fixed order creates two forward references. Resolve them with explicit back-fill passes — do not
reorder the phases:

1. **`accounts` pass 1:** staff users. **Customer logins** are created here without `customer` (the
   FK target does not exist yet), then `support` pass 2 back-links them by email:
   `User.objects.filter(email=...).update(customer=customer)` for the 5 login rows.
2. **`inventory`:** stock items are created with `supplier=None` (Supplier lands next). `supplychain`
   pass 1 creates the 10 suppliers, then back-fills `StockItem.supplier` by supplier name.

Everything else is strictly forward: `SupplyOrder` → `SupplyOrderItem` (needs StockItem),
`Payable`/`Receivable` (need Supplier/Customer), `Invoice` → `InvoiceLine`, `Ticket` →
`TicketMessage`, `Campaign` → `NotificationJob` → `RecipientLog`.

### 7.3 Scale subsets

- Reference fixtures are sliced by scale, never duplicated: demo uses the full catalogue; minimal
  uses the subsets named in §§2–5.
- Generated rows sample only from rows loaded at that scale. A minimal run must never reference
  `HM-001` or `S6` if they were not loaded.

### 7.4 Golden DB rule (WP-5.4)

- `db.sqlite3` is disposable and gitignored. `data/demo/db.sqlite3` is the **only** committed DB.
- Produce it once from a clean checkout: `migrate` → `seed_demo --reset --scale demo` → stop the
  server → `PRAGMA integrity_check` → copy to `data/demo/db.sqlite3`.
- Golden DB is the offline fallback, not the source of truth. If the spec changes, regenerate it in
  the same commit; never hand-edit rows.
- Record the manifest here when produced:

| Field | Value |
|---|---|
| Produced by | WP-5.4 (W15) |
| Command | `python manage.py seed_demo --reset --scale demo` |
| Seed / anchor | `20260347` / `2027-02-17` |
| Row total | 1 488 |
| SHA-256 | `e7a94582cb04a1c11383b0c40d78ed779d7079c2fa05035eac50d48556dba922` (602 112 bytes) |
| Produced on | 2026-12-08 (Django 5.2 / Python 3.13, fresh `migrate`) |
| Integrity | `PRAGMA integrity_check` → `ok` |

---

## 8. Acceptance hooks for later lanes

| Lane / WP | Must consume |
|---|---|
| WP-1.9 | §2 users, §4.1–4.4 fixtures, `seed_demo --reset --scale minimal` idempotent <10 s |
| WP-2.x | §3.1 stock split, §3.2 supply orders, §3.4 aging buckets, §3.5 ledger months |
| WP-3.x | §3.3 ticket source/status mix, §3.7 stages, §3.8 campaigns, §5 festivals |
| WP-4.x | §3 volumes keep every chart non-empty; CSV files in §6 are the import tests |
| WP-5.4 | full generation, §3 totals, §7.4 golden DB, religious dates re-verified |

**Change log**

| Date | Change | By |
|---|---|---|
| 2026-12-08 | First version: seed/anchor, volumes, catalogues, festival calendar, CSV headers, load order | WP-0.6 |
| 2026-12-08 | WP-5.4: demo total 1 488 (CSV-owner alias), invoice issue span extended for the 90+ bucket, 45/53 issued invoices carry an AR link, stock-value schema limitation and festival verification recorded | WP-5.4 |