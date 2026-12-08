import fs from "node:fs";
import path from "node:path";
import { Page, expect } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";

/**
 * Role-login helper for the Playwright suite (03 §2.7, WP-0.5).
 *
 * Credential resolution order for a role:
 *   1. env  E2E_<ROLE>_EMAIL / E2E_<ROLE>_PASSWORD   (e.g. E2E_MANAGER_EMAIL)
 *   2. e2e/fixtures/users.json  (created by WP-1.9 seeding) — either
 *        { "MANAGER": { "email": "...", "password": "..." }, ... }
 *      or an array of { "role": "MANAGER", "email": "...", "password": "..." }
 *   3. nothing -> `loginAs` returns false and the spec skips with a clear note.
 *
 * WP-1.9 seeds all five roles with password `Demo12345!`; until then the
 * auth-dependent assertions skip instead of failing the W2 gate.
 */
export const ROLES = [
  "MANAGER",
  "HR_FINANCE",
  "SUPPORT",
  "MARKETING",
  "CUSTOMER",
] as const;

export type Role = (typeof ROLES)[number];

export type Credentials = { email: string; password: string };

const FIXTURE_PATH = path.resolve(__dirname, "fixtures", "users.json");
const FALLBACK_PASSWORD = "Demo12345!";

type FixtureEntry = Partial<Credentials> & { role?: string };

function readFixture(role: Role): Credentials | null {
  if (!fs.existsSync(FIXTURE_PATH)) return null;
  try {
    const raw = JSON.parse(fs.readFileSync(FIXTURE_PATH, "utf8")) as
      | Record<string, FixtureEntry>
      | FixtureEntry[];
    const entry = Array.isArray(raw)
      ? raw.find((item) => item.role === role)
      : raw[role];
    if (!entry?.email) return null;
    return {
      email: entry.email,
      password: entry.password ?? FALLBACK_PASSWORD,
    };
  } catch {
    return null;
  }
}

export function credentialsFor(role: Role): Credentials | null {
  const email = process.env[`E2E_${role}_EMAIL`];
  const password = process.env[`E2E_${role}_PASSWORD`];
  if (email) return { email, password: password ?? FALLBACK_PASSWORD };
  return readFixture(role);
}

/**
 * Log in as `role`. Returns false (rather than throwing) when no credentials
 * are available, so specs can `test.skip(...)` cleanly during early waves.
 */
export async function loginAs(page: Page, role: Role): Promise<boolean> {
  const credentials = credentialsFor(role);
  if (!credentials) return false;

  await page.goto("/login/");

  // A reused storage state (or a live session) may already be signed in.
  const emailInput = page.locator('input[name="email"]');
  if ((await emailInput.count()) === 0) {
    return !page.url().includes("/login/");
  }

  await emailInput.fill(credentials.email);
  await page.locator('input[name="password"]').fill(credentials.password);

  const submit = page
    .locator(
      'form button[type="submit"], form input[type="submit"], form button:not([type])',
    )
    .first();
  await submit.click();

  await page
    .waitForURL((url) => !url.pathname.startsWith("/login/"), { timeout: 5_000 })
    .catch(() => undefined);

  return !page.url().includes("/login/");
}

/**
 * Nav-shell selectors. WP-0.2 owns the markup; these cover the documented
 * class names and `data-testid` hooks so the harness does not hard-code one.
 */
export const SIDEBAR_SELECTOR =
  '[data-testid="sidebar"], .app-sidebar, .sidebar, .nav.sidebar, .nav--sidebar, aside.nav';

export const BOTTOM_NAV_SELECTOR =
  '[data-testid="bottom-nav"], .bottom-nav, .nav.bottom-nav, .nav--bottom, nav.bottom';

/** Wait for the page to settle (fonts/layout) before geometry assertions. */
export async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("domcontentloaded");
  await expect(page.locator("body")).toBeVisible();
}

export type IntakePayload = {
  customer_phone: string;
  customer_name?: string;
  message: string;
  external_id?: string;
};

/**
 * POST the simulated WhatsApp webhook (01 §2.7, WP-3.3).
 *
 * The endpoint is CSRF-exempt and token-gated, so it works without a staff
 * session; the same call the demo's "Simulate incoming" form makes server-side.
 * Returns the created ticket id and fails loudly (with the response body) when
 * the token/body is rejected.
 */
export async function postIntake(
  request: APIRequestContext,
  payload: IntakePayload,
): Promise<{ ticket_id: number }> {
  const response = await request.post("/support/webhook/whatsapp/", {
    headers: {
      "X-Ingest-Token": process.env.E2E_INTAKE_TOKEN ?? "dev-intake-token",
    },
    data: payload,
  });
  const body = await response.text();
  expect(response.status(), `webhook rejected: ${body}`).toBe(201);
  return JSON.parse(body) as { ticket_id: number };
}