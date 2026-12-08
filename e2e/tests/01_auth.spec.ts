import { expect, test } from "@playwright/test";

import {
  ROLES,
  Role,
  credentialsFor,
  loginAs,
  settle,
} from "../helpers";

/**
 * WP-1.9 — auth smoke for the five seeded demo users.
 *
 * `seed_demo --reset --scale minimal` provisions one user per role with the
 * password `Demo12345!`. Each test gets a fresh browser context, so the session
 * cookie never leaks between roles.
 */

const DASHBOARD_TITLE: Record<Role, string> = {
  MANAGER: "Manager dashboard",
  HR_FINANCE: "HR / Finance dashboard",
  SUPPORT: "Support dashboard",
  MARKETING: "Marketing dashboard",
  CUSTOMER: "Customer portal",
};

// `User.get_role_display()` values rendered in the dashboard eyebrow.
const ROLE_LABEL: Record<Role, string> = {
  MANAGER: "Owner / Manager",
  HR_FINANCE: "HR / Finance",
  SUPPORT: "Customer Support",
  MARKETING: "Marketing",
  CUSTOMER: "Customer",
};

test.describe("auth", () => {
  for (const role of ROLES) {
    test(`${role}: login lands on the role dashboard`, async ({ page }) => {
      expect(credentialsFor(role), `credentials for ${role}`).not.toBeNull();

      const loggedIn = await loginAs(page, role);
      expect(loggedIn, `${role} should authenticate`).toBe(true);

      // `loginAs` already follows the POST → "/" redirect; adding a second
      // `goto("/")` here can race the redirect chain and lose the session.
      await page.locator("[data-dashboard-role]").waitFor({ state: "attached" });
      await settle(page);
      await expect(page).toHaveURL(/\/$/);

      await expect(page.locator(".topbar__title")).toHaveText(
        DASHBOARD_TITLE[role],
      );
      await expect(
        page.locator(".dashboard__intro .dashboard__eyebrow").first(),
      ).toHaveText(ROLE_LABEL[role]);
      await expect(page.locator("[data-dashboard-role]")).toHaveAttribute(
        "data-dashboard-role",
        role,
      );
      await expect(page.locator(".dashboard__title")).toContainText(
        "Welcome,",
      );
    });
  }

  test("wrong password stays on /login/ with an error", async ({ page }) => {
    const manager = credentialsFor("MANAGER");
    expect(manager).not.toBeNull();

    await page.goto("/login/");
    await page.locator('input[name="email"]').fill(manager!.email);
    await page
      .locator('input[name="password"]')
      .fill("DefinitelyWrong!123");
    await page.locator('form button[type="submit"]').click();

    await expect(page).toHaveURL(/\/login\/$/);
    const errors = page.locator(".form-errors");
    await expect(errors).toBeVisible();
    await expect(errors).toContainText("Invalid email or password.");
  });

  test("logout returns to /login/ and the session is gone", async ({ page }) => {
    const loggedIn = await loginAs(page, "MANAGER");
    expect(loggedIn).toBe(true);

    await page.locator("details.user-menu > summary").click();
    await page.locator('a[href="/logout/"]').click();

    await expect(page).toHaveURL(/\/login\/$/);
    await expect(page.locator('input[name="email"]')).toBeVisible();

    // A signed-out visit to / must redirect back to the login page.
    await page.goto("/");
    await expect(page).toHaveURL(/\/login\/\?next=/);
  });
});