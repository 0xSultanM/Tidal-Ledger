# 00 — Master Plan
**B2B Business Management System (CRM + ERP)** · CSE347 · Fall 2026 · Team of 4
**Status: PLANNING COMPLETE — awaiting the team's "GO" to begin agentic coding.**
Produced by three planning agents (architect / UX / delivery), synthesized and patched 2026-12-08.

---

## 1. Final decision log (signed off by the owner)

| # | Topic | Decision | Detail lives in |
|---|---|---|---|
| D1 | Frameworks | **Django 5 monolith. FastAPI dropped.** "API" = plain `JsonResponse` views. No DRF. | 01 §2.1–2.2 |
| D2 | Auth | **Django session auth. No JWT.** `LoginRequiredMixin` + `RoleRequiredMixin`. | 01 §2.4, §5 |
| D3 | Deployment | **Vercel + free Neon Postgres** (production). **SQLite stays the dev + demo database** — Vercel's filesystem is ephemeral, so the stack switch is mandatory, done via `DATABASE_URL` + `dj-database-url`. Localhost + golden DB is the primary demo path. | 01 §2.3, §2.12 |
| D4 | CSS | **Hand-written, no Tailwind, no build step, no CDN.** Three files for parallel-agent safety: `app.css` (tokens/base) + `components.css` (12 components) + `apps/<app>.css`. Chart.js vendored. | 02 §3.1, 03 §0 |
| D5 | Background jobs | Outbox table + `runworker` (dev) + Vercel Cron → `POST /worker/run/` w/ `X-Cron-Secret` (prod), one shared `drain_once()`. No Celery. | 01 §2.5 |
| D6 | "Real-time" | 5 s polling of one indexed JSON endpoint. No Channels (serverless has no persistent process). | 01 §2.6 |
| D7 | WhatsApp/social | Simulated token-gated webhook + "simulate incoming" demo button; `TicketSource` enum keeps the real Meta swap a view-layer change. Email live via Gmail app-password; SMS simulated. | 01 §2.7 |
| D8 | Backups | Dev: `backup_db` (SQLite online-backup API). Prod: Neon restore points + weekly `dumpdata` export. | 01 §2.8 |
| D9 | Roles | One `User.role` field (MANAGER, HR_FINANCE, SUPPORT, MARKETING, CUSTOMER) + mixin enforcement + per-app 403-matrix tests. | 01 §5 |
| D10 | Scope guard | BDT only, single tenant, light theme only, feature freeze end of W13, ranked cut list protects the Tier-1 demo story. | 01 §8, 03 §6 |

## 2. Source documents (all verified against `docs/`)

| Doc | Contents | Grounded in |
|---|---|---|
| `01-architecture.md` | Stack decisions, project layout (10 apps), full data model with ✅ diagram-traceability markers, enums, role×page matrix, route map, NFR compliance map, cut list | class + use-case diagrams, requirement analysis |
| `02-ux-design-system.md` | ~45 screens by role, ≤2-click map, design tokens (AA-checked slate + `#0F766E` teal), 12 components, mobile-first rules, motion spec, per-role dashboards | NFR 1.2/2.3/3.1–3.4, FR 4/5 |
| `03-build-roadmap.md` | 6 milestones → **55 work packages → 16 waves (≤4 concurrent)**, file-level scope + acceptance + verify command per WP, parallel-safety contracts, Bangladesh seed-data spec, demo story | CPM phases 1–6 |
| `04-demo-data-spec.md`, `05-scope-decisions.md` | Created during the build (WP-0.6, WP-5.5/5.6) — not pre-planning deliverables | — |

## 3. Build shape (what agentic coding will execute)

```
M0 scaffold      W1–W3   git init · Django skeleton · tokens/base/12 components · test harness
M1 auth+models   W4–W6   roles · nav · dashboard shell · ALL MODELS + MIGRATIONS FROZEN (W4)
M2 ERP           W7–W9   inventory → supply chain → finance/payroll/AR/AP/invoices  (money trail)
M3 CRM           W10–W12 tickets → intake sim → pipeline → campaigns → festivals
M4 analytics     W13–W14 8 JSON chart endpoints · CSV · dashboard grids   (feature freeze: end W13)
M5 polish+deploy W15–W16 responsive QA · seed + golden DB · Vercel/Neon deploy · docs
```

**Parallel-safety contracts (why ≤4 agents never collide):** per-feature `views_/urls_/forms_` file clusters · one CSS owner per wave · `e2e/**` is lane-A-only · exactly one designated migration runner per wave (`makemigrations <app>` only) · violations go through `planning/blockers-<lane>.md`, never a 5th agent.

**Critical path:** W1 → W4 → W7 → W8 → W10 → W11 → W15.

## 4. Skill usage map for the build phase

| Skill | Used when | For |
|---|---|---|
| `frontend-design` | M0 (components), M2–M4 screens, M5 polish | aesthetic direction, typography, avoiding templated-UI tells — executes 02's spec |
| `webapp-testing` | every wave's acceptance step; M5 responsive sweep | Playwright against the running Django app at 375/768/1024/1280 |
| `theme-factory` | M5 + submission artifacts | keeping report/slides/demo assets on the 02 §3.2 token theme |
| `figma-generate-design` | *optional, pre-M0* | only if the team wants screens mocked in Figma first (needs Figma access) |
| `figma-implement-motion` | *optional* | only pairs with the above; 02 §6 motion is already vanilla JS |
| `canvas-design` | *optional* | only if a submission poster is required — not for the app |
| `web-artifacts-builder` | **not used** | for claude.ai React artifacts; this is a Django project |
| `frontend-patterns` / `backend-patterns` / `coding-standards` | **not installed here** | their role is covered by 03 §2 "shared conventions" (naming, migrations, tests, CSS contract) which every coding-agent prompt must cite |

## 5. Open questions before/at W15 (non-blocking for M0)

1. **Customer login** — plan assumes admin-created accounts + password reset (not self-signup). Confirm with the rubric.
2. **Single tenant** — one company per deployment. Confirm nobody proposes multi-tenant.
3. **Real external API in the rubric?** — email SMTP is genuinely live; WhatsApp/SMS stay simulated with the boundary stated in the report.
4. **Payroll formula scope** — basic + deduction per run; no advance/loan/EOT unless required.
5. **Seed-data owner** — WP-0.6 creates `04-demo-data-spec.md`; assign one student to sanity-check the Bangladesh dataset.

## 6. Kickoff checklist (before saying "GO")

- [ ] Python 3.12+ and Git installed on all laptops
- [ ] GitHub org/repo created (WP-0.1 runs `git init` locally and pushes)
- [ ] Vercel account + Neon free project created (needed by W15, not W1)
- [ ] Gmail app-password ready for the SMTP demo (20-contact test segment)
- [ ] Team read-through of 01 §4 (models) and 03 §2 (conventions) — these two sections go verbatim into every coding-agent prompt
