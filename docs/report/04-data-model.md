# 4. Data model

## 4.1 From the class diagram to tables

The class diagrams in `docs/use-case and class diagram.pdf` describe an ERP
module (`Stock`, `SupplyOrder`, `Finance`, `Payable`, `Receivable`), a CRM
module (`Customer`, `CustomerSupport`, `SalesTracking`) and a role module
(`User` → `Manager`, `HR/Finance`, `Customer`). The implementation keeps the
diagram's **fields and operations** but applies two standard Django
simplifications:

1. `User` subclasses collapse into **one `accounts.User` table** with a `role`
   discriminator. The subclass fields (`id`, `name`, `emailAddress`, `phone`)
   live on `User`, and page access is enforced from `role`.
2. A class that exists only to describe one entity is realised as one model.
   The diagram's `CustomerSupport` + `Ticket` become `support.Ticket`;
   `SalesTracking` becomes `sales.SalesOpportunity`.

Legend: **✅** field/model copied from the diagram (possibly renamed);
**➕** addition implied by the diagram or required to make the use case work.

Conventions: `AutoField` primary keys; all money is
`DecimalField(max_digits=12, decimal_places=2)` in **BDT**; every model carries `created_at` (`auto_now_add`); mutable models also carry
`updated_at` (`auto_now`), while append-only audit rows (`StockMovement`) keep
`created_at` only. Every FK is indexed by Django.

## 4.2 Model map (24 models)

| App | Model | Diagram origin | Key fields | Marker |
|---|---|---|---|---|
| accounts | `User` | `User` + role subclasses | `email` (unique, login), `name`, `phone`, `role`, `customer` FK, `is_active`, `is_staff` | ✅ |
| inventory | `StockItem` | `Stock` (`itemName`, `quantity`, `location`, `status`) | `name`, `sku` (unique), `quantity`, `reorder_level`, `location`, `status`, `supplier` FK | ✅ |
| inventory | `StockMovement` | `updateStock` evidence trail | `stock` FK, `change`, `reason`, `user` FK | ➕ |
| supplychain | `Supplier` | implied by `supplierId` | `name`, `contact_person`, `phone`, `email`, `country`, `kind`, `is_active` | ➕ |
| supplychain | `SupplyOrder` | `SupplyOrder` (`supplyOrderId`, `supplierId`, `orderDate`) | `reference` (unique), `supplier` FK, `kind`, `region`, `order_date`, `expected_date`, `amount`, `status` | ✅ |
| supplychain | `SupplyOrderItem` | order composition | `order` FK, `stock_item` FK, `description`, `quantity`, `unit_price` | ➕ |
| finance | `LedgerEntry` | `Finance` (`type`, `amount`, `date`, `description`, `counterparty`) | `type`, `amount`, `date`, `description`, `counterparty`, `payable`/`receivable`/`payroll_run` FKs (one-of), `user` FK | ✅ |
| finance | `Payable` | `Payable` | `supplier` FK, `amount`, `due_date`, `status` | ✅ |
| finance | `Receivable` | `Receivable` (`customerName`) | `customer` FK, `amount`, `due_date`, `status` | ✅ |
| finance | `Invoice` | required by FR 2.1 | `number` (unique), `customer` FK, `issued_on`, `due_on`, `subtotal`, `tax`, `status` | ➕ |
| finance | `InvoiceLine` | invoice composition | `invoice` FK, `stock_item` FK (nullable), `description`, `quantity`, `unit_price` | ➕ |
| finance | `Employee` | implied by `trackPayroll` | `name`, `designation`, `phone`, `email`, `basic_salary`, `joined_on`, `is_active` | ➕ |
| finance | `PayrollRun` | `trackPayroll` | `employee` FK, `period_month`, `period_year`, `gross`, `deduction`, `status`; `net` property; unique per employee+period | ➕ |
| finance | `Budget` | explicit in requirements, absent from diagram | `category`, `year`, `month` (null = annual), `amount` | ➕ |
| support | `Customer` | `Customer` (`customerId`, `customerName`) | `name`, `company`, `email` (unique), `phone`, `area`, `since`, `notes`, `is_active` | ➕ |
| support | `Ticket` | `Ticket` + `CustomerSupport` | `customer` FK, `title`, `description`, `source`, `status`, `priority`, `assigned_to` FK, `created_by` FK | ✅ |
| support | `TicketMessage` | `getTicketHistory` | `ticket` FK, `sender_user` FK (null = external), `body`, `is_internal_note` | ➕ |
| sales | `SalesOpportunity` | `SalesTracking` | `customer` FK, `title`, `amount`, `stage`, `expected_close_date`, `owner` FK, `closed_at`, `lost_reason` | ✅ |
| sales | `StageEvent` | stage-change audit | `opportunity` FK, `from_stage`, `to_stage`, `user` FK | ➕ |
| automation | `FestivalEvent` | cultural requirement (NFR 4.1) | `name`, `date`, `kind`, `greeting_tag`, `remind_before_days` (default 21) | ➕ |
| automation | `Campaign` | "one-click bulk marketing" | `name`, `channel`, `festival` FK, `segment` JSON, `subject`, `body_template`, `status`, `scheduled_at`, `sent_count`, `failed_count`, `created_by` FK | ➕ |
| automation | `AutomationRule` | `ManagementAutomation` (`rule`, `isActive`) | `type`, `rule` JSON, `is_active`, `campaign`/`festival` FKs | ✅ |
| automation | `NotificationJob` | outbox for NFR 2.2 | `kind`, `campaign` FK, `status`, `payload` JSON, `error_text` | ➕ |
| automation | `RecipientLog` | per-message evidence | `job` FK, `email`, `ok`, `error` | ➕ |

`dashboard` has no models; it is an aggregate layer over the tables above.

### Field-level traceability (the diagram's explicit fields)

| Diagram class | Diagram field / operation | Implementation | Marker |
|---|---|---|---|
| `User` | `id`, `name`, `emailAddress`, `phone`, `password` | `id`, `name`, `email`, `phone`, `password` | ✅ |
| `User` | role subclasses (`Manager`, `HR/Finance`, `Customer`) | `role` discriminator + `customer` FK | ➕ |
| `Stock` | `itemName`, `quantity`, `location`, `status` | `name`, `quantity`, `location`, `status` | ✅ |
| `Stock` | `checkAvailability`, `updateStock`, `stockReport` | `check_availability()`, `update_stock()`, `stock_report()` | ✅ |
| `Stock` | `sku`, `reorderLevel` | `sku`, `reorder_level` | ➕ |
| `SupplyOrder` | `supplyOrderId`, `supplierId`, `orderDate` | `reference`, `supplier` FK, `order_date` | ✅ |
| `SupplyOrder` | `trackIncoming`, `trackPending`, `trackAreaOrder`, `monitorStock` | service functions of the same names | ✅ |
| `Finance` | `type`, `amount`, `date`, `description`, `counterparty` | `LedgerEntry` fields of the same names | ✅ |
| `Payable` | `supplierName`, `amount`, `dueDate`, `status`, `markAsPaid` | `supplier` FK, `amount`, `due_date`, `status`, `mark_paid()` | ✅ |
| `Receivable` | `customerName`, `amount`, `dueDate`, `status`, `markAsPaid` | `customer` FK, `amount`, `due_date`, `status`, `mark_paid()` | ✅ |
| `Ticket` | `customerId`, `subject`, `message`, `source`, `status` | `customer` FK, `title`, `description`, `source`, `status` | ✅ |
| `CustomerSupport` | `createTicket`, `updateTicketStatus`, `getTicketHistory` | `ticket_create`, `ticket_status`, `Ticket.get_history()` | ✅ |
| `SalesTracking` | `customerId`, `amount`, `stage`, `expectedCloseDate` | `customer` FK, `amount`, `stage`, `expected_close_date` | ✅ |
| `SalesTracking` | `updateStage`, `followUpCustomer`, `salesReport` | `update_stage()`, `follow_up()`, `sales_analytics` | ✅ |
| `ManagementAutomation` | `type`, `rule`, `isActive`, `createAutomation`, `manageAutomation` | `AutomationRule.type/rule/is_active`, CRUD views | ✅ |

### Field notes that matter at viva

- `accounts.User.email` is the `USERNAME_FIELD`; `password` is the Django hash.
  `customer` is set only for `role=CUSTOMER` and is `SET_NULL` on delete.
- `StockItem.status` is recomputed by `set_status()` from `quantity` and
  `reorder_level`; `INCOMING` and `DISCONTINUED` are manual states and are never
  overwritten automatically.
- `SupplyOrder.kind` distinguishes `IMPORT` from `LOCAL_VENDOR`; legal status
  transitions differ (a local-vendor order may be received straight from
  `PLACED`, an import may not).
- `LedgerEntry.clean()` enforces that at most one of `payable`, `receivable`,
  `payroll_run` is set (a one-of link); the service layer calls full clean
  before writing. This is what makes the money trail traceable instead of a
  free-text cash book.
- `Invoice.number` is generated as `INV-<year>-<sequence>`; `InvoiceLine`
  keeps `quantity × unit_price` as Decimal.
- `Campaign.segment` is a JSON filter, not a recipient list. The list is
  snapshotted into `NotificationJob.payload` at queue time so the send is
  reproducible even if the customer table changes.
- `NotificationJob.payload` also carries the channel, subject, body template and
  per-recipient `{name, company, email, phone}` rows.

## 4.3 Enumerations

All enums are Django `TextChoices`, so values are stable strings in the
database and labels are presentation-only.

### Identity and inventory

| Enum | Values |
|---|---|
| `accounts.User.Role` | `MANAGER`, `HR_FINANCE`, `SUPPORT`, `MARKETING`, `CUSTOMER` |
| `inventory.StockStatus` | `IN_STOCK`, `LOW_STOCK`, `OUT_OF_STOCK`, `INCOMING`, `DISCONTINUED` |
| `supplychain.SupplierKind` | `INTERNATIONAL`, `LOCAL_VENDOR` |
| `supplychain.OrderKind` | `IMPORT`, `LOCAL_VENDOR` |
| `supplychain.OrderStatus` | `DRAFT`, `PLACED`, `IN_TRANSIT`, `AT_CUSTOMS`, `DELIVERED`, `CANCELLED` |

### Money

| Enum | Values |
|---|---|
| `finance.FinanceType` | `SALES_RECEIPT`, `OTHER_INCOME`, `PURCHASE_PAYMENT`, `PAYROLL`, `RENT`, `UTILITIES`, `LOGISTICS`, `TAX`, `MISC_EXPENSE` |
| `finance.PayStatus` (Payable and Receivable) | `UNPAID`, `PARTIAL`, `PAID`, `OVERDUE` |
| `finance.InvoiceStatus` | `DRAFT`, `SENT`, `PAID`, `OVERDUE`, `VOID` |
| `finance.PayrollStatus` | `DRAFT`, `PROCESSED`, `PAID` |

Inflow types are `SALES_RECEIPT` and `OTHER_INCOME`; every other finance type
is an outflow. `signed_amount` flips the sign for outflows so the cash-flow
chart and ledger totals share one convention.

### CRM, sales and automation

| Enum | Values |
|---|---|
| `support.TicketStatus` | `NEW`, `OPEN`, `IN_PROGRESS`, `WAITING_CUSTOMER`, `RESOLVED`, `CLOSED` |
| `support.TicketSource` | `WHATSAPP`, `MESSENGER`, `EMAIL`, `PHONE`, `PORTAL` |
| `support.Ticket.Priority` | `LOW`, `MEDIUM`, `HIGH`, `URGENT` |
| `sales.SalesStage` | `NEW_LEAD`, `CONTACTED`, `QUALIFIED`, `PROPOSAL_SENT`, `NEGOTIATION`, `WON`, `LOST` |
| `automation.FestivalEvent.FestivalKind` | `FESTIVAL`, `NATIONAL_DAY`, `COMMERCIAL` |
| `automation.Campaign.CampaignChannel` | `EMAIL`, `SMS`, `BOTH` |
| `automation.Campaign.CampaignStatus` | `DRAFT`, `SCHEDULED`, `QUEUED`, `SENT` |
| `automation.AutomationRule.AutomationType` | `EMAIL_BLAST`, `SMS_BLAST`, `FESTIVAL_OFFER`, `LOW_STOCK_ALERT` |
| `automation.NotificationJob.JobStatus` | `PENDING`, `RUNNING`, `DONE`, `FAILED` |

### Workflow rules attached to enums

- **Ticket:** `NEW → OPEN → IN_PROGRESS → WAITING_CUSTOMER/RESOLVED → CLOSED`.
  `RESOLVED` is reachable from `IN_PROGRESS`; a manager may close/reopen.
- **Order:** `DRAFT → PLACED → IN_TRANSIT → AT_CUSTOMS → DELIVERED`; only
  `IN_TRANSIT`/`AT_CUSTOMS` (or `PLACED` for local vendors) may be received.
- **Invoice:** `DRAFT → SENT → PAID`; `SENT → VOID`; a paid invoice cannot be
  re-issued or voided.
- **Job:** `PENDING → RUNNING → DONE|FAILED`; a second claim of the same job
  returns `None`, so two workers cannot send it twice.

## 4.4 ER sketch (FK directions)

The cardinalities below mirror `planning/01-architecture.md` §4.9 and the
actual migrations.

```
User.role ─(owner / assigned_to / created_by / user)─┐
                                                     │
Supplier ──< SupplyOrder ──< SupplyOrderItem >── StockItem ──< StockMovement
   │                                                    │
   └──< Payable ──(creates)──< LedgerEntry >──(one-of)── Receivable >── Customer
                                   │                        │
                                   └──(one-of)── PayrollRun  └──< Invoice ──< InvoiceLine >── StockItem
                                                     │
Customer ──< Ticket ──< TicketMessage                 │
   │                                                  │
   ├──< SalesOpportunity ──< StageEvent                │
   ├──< Receivable                                     │
   └──(segment match)── Campaign ── FestivalEvent      │
                          │                            │
                          └──< NotificationJob ──< RecipientLog
AutomationRule ── FestivalEvent (optional trigger link)
```

Read the arrows as "one → many". The important money edges are:

- `SupplyOrder` **is not** a `Payable`. Receiving an import posts a cash-basis
  `PURCHASE_PAYMENT` directly; a supplier bill is a separate accrual `Payable`
  that posts its own payment when marked paid. Chapter 5 and the viva answers
  explain why both exist.
- `Invoice` does not have a foreign key to `Receivable`; `issue_invoice()`
  creates exactly one receivable and the service refuses to create a second.
- `Campaign` → `NotificationJob` is one-to-many in the schema (rules can create
  several jobs over time), but `queue_campaign()` creates exactly one PENDING
  job per send.

## 4.5 Golden dataset

`data/demo/db.sqlite3` is built by
`python manage.py seed_demo --reset --scale demo` with seed `20260347` and
anchor date `2027-02-17`. It contains 50 SKUs (12 low, 5 out of stock), 10
suppliers, 30 customers, 40 supply orders (3 at customs), 60 invoices, 220
ledger entries over 12 months, 48 payroll runs, 100 tickets with threads, 55
opportunities across seven stages, 12 campaigns and 14 festival events. The
same seed and reset produce identical counts and KPI values; the golden file is
the offline fallback for the demo.