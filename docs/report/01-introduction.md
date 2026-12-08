# 1. Introduction

## 1.1 Context

The project is a web-based business management system for a **Bangladeshi B2B
importer and distributor**. The reference business buys electronics, textile
and hardware lines from international suppliers (mainly China and South Korea),
clears them through customs, holds them in Dhaka/Chattogram/Sylhet warehouses,
and sells on credit to retail shops and corporate buyers.

That business runs on a familiar combination of spreadsheets, a paper ledger,
phone calls and WhatsApp. The pain is not a missing chart; it is that the same
facts live in four places and disagree:

- stock is counted by hand, so a product can be "in stock" on the shelf and
  "out of stock" in the sales conversation;
- an import shipment has no single status (ordered, on the water, at customs,
  received), so the owner cannot answer "what is arriving this week?";
- invoices, receipts, supplier bills and payroll are separate spreadsheets, so
  the cash position is reconstructed at month end;
- customer questions arrive on WhatsApp, Messenger, phone and in person, and
  are answered from whoever remembers the thread;
- festival campaigns (Eid, Pohela Boishakh, winter clearance) are planned late
  because nobody watches the calendar.

The system replaces those disconnected tools with **one Django monolith** and a
single SQLite/Postgres schema. It is deliberately an integrated CRM + ERP, not a
collection of demos: the same customer record that opens a support ticket also
owns a sales opportunity, an invoice and a campaign segment.

## 1.2 Problem statement

> A small B2B importer cannot see, in one place and in time, what it owns, what
> it owes, what it is owed, what is arriving, and what its customers are asking.
> Staff roles need different slices of that picture, and the owner needs the
> numbers to reconcile to the paisa.

## 1.3 Goals

### Functional goals

1. **Inventory and supply chain** — a searchable stock list with low-stock
   alerts, a generated "needs import" list, international/local purchase
   orders, a live shipment monitor, and a receive action that updates stock and
   the ledger exactly once (FR 1.1–1.3).
2. **Finance** — a general ledger, payables/receivables with ageing buckets,
   invoice creation and print-ready A4 output, payroll runs, budgets, and
   daily/weekly/monthly reports including top-selling products (FR 2.1–2.3).
3. **Support** — a unified ticket inbox across WhatsApp, Messenger, e-mail,
   phone and portal, threaded replies, status workflow, assignment, canned
   responses, and a customer portal limited to the customer's own records
   (FR 3.1–3.2).
4. **Marketing analytics** — sales trend, demand, pipeline funnel, lead
   sources, ticket volume, and a ranked loyal-customer list (FR 4.1–4.2).
5. **Marketing automation** — a Bangladesh festival calendar, campaign builder
   with a live audience preview, one-click bulk send through a durable outbox,
   automation rules, and a send log (FR 5.1–5.2).
6. **Role isolation** — five roles (Manager, HR/Finance, Support, Marketing,
   Customer) see only the pages their job needs (NFR 3.1–3.4).

### Non-functional goals

The requirement document asks for browser access on any device, daily backup,
real-time-ish dashboards, bulk sends and reports in under two seconds, strong
role separation, and festival awareness. Chapter 5 maps each NFR to the
mechanism that satisfies it and the test that proves it. Two boundaries are
stated honestly up front:

- **WhatsApp and SMS transport is simulated.** The webhook contract, the
  ticket source enum and the SMS segment maths are real; no Meta or gateway
  account is involved.
- **E-mail is live.** The worker sends through Django's console backend by
  default (offline demo) and through SMTP/Gmail when `EMAIL_HOST_USER` is set.

## 1.4 Scope and audience

In scope: a single-tenant deployment for one company, five roles, the modules
above, a seeded Bangladesh-scale demo dataset, and a Vercel + Neon deploy kit.

Out of scope (and named again in Chapter 8): multi-tenant organisations, real
WhatsApp/SMS providers, per-unit cost accounting (FIFO/average cost), native
mobile apps, payment-gateway integration, and generated PDF files (the invoice
is print-to-PDF from an A4 HTML sheet).

The report is written for the course examiner and for the next maintainer. Every
route and test name in Chapter 2 was taken from the repository, not from the
proposal, and the demo in `docs/demo-script.md` runs on the committed golden
database without internet access.

## 1.5 Team and course context

CSE-347 *Information System Analysis and Design*, East West University,
Fall 2026, Section 2.

| Name | Student ID |
|---|---|
| Ahmed Mahathir Ali | 2023-3-60-134 |
| Abdul Kaium | 2024-3-60-358 |
| Sultan Mahmud Prince | 2024-3-60-294 |
| Syed Ahmed Reza | 2023-3-60-363 |

Submitted to Dr. Hosney Jahan, Department of Computer Science and Engineering.