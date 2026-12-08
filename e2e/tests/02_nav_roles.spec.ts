import { expect, test } from "@playwright/test";

import {
  BOTTOM_NAV_SELECTOR,
  ROLES,
  Role,
  SIDEBAR_SELECTOR,
  loginAs,
  settle,
} from "../helpers";

/**
 * WP-1.9 — role-based navigation (02 §2.4, 01 §5).
 *
 * The sidebar is filtered server-side: forbidden groups are absent from the
 * HTML, not merely hidden with CSS. Direct visits to a forbidden route are
 * denied by `core.middleware.RoleRouteMiddleware` with a 403.
 */

type NavExpectation = {
  groups: string[];
  forbiddenGroups: string[];
  forbiddenUrl: string | null;
  bottom: string[];
};

const EXPECTATIONS: Record<Role, NavExpectation> = {
  MANAGER: {
    groups: [
      "Dashboard",
      "Inventory & Supply",
      "Finance & Invoices",
      "Reports",
      "Tickets",
      "Pipeline",
      "Team & Security",
    ],
    forbiddenGroups: ["Campaigns & Automation", "Account"],
    forbiddenUrl: null, // the manager is allowed on every implemented route
    bottom: ["Home", "Stock", "Supply", "Inbox", "More"],
  },
  HR_FINANCE: {
    groups: [
      "Dashboard",
      "Inventory & Supply",
      "Finance & Invoices",
      "Reports",
    ],
    forbiddenGroups: [
      "Tickets",
      "Pipeline",
      "Campaigns & Automation",
      "Team & Security",
    ],
    forbiddenUrl: "/support/",
    bottom: ["Home", "Finance", "Invoices", "Payroll", "More"],
  },
  SUPPORT: {
    groups: ["Dashboard", "Tickets"],
    forbiddenGroups: [
      "Inventory & Supply",
      "Finance & Invoices",
      "Reports",
      "Pipeline",
      "Campaigns & Automation",
      "Team & Security",
    ],
    forbiddenUrl: "/inventory/",
    bottom: ["Home", "Inbox", "New", "My queue", "More"],
  },
  MARKETING: {
    groups: ["Dashboard", "Reports", "Pipeline", "Campaigns & Automation"],
    forbiddenGroups: [
      "Inventory & Supply",
      "Finance & Invoices",
      "Tickets",
      "Team & Security",
    ],
    forbiddenUrl: "/finance/",
    bottom: ["Home", "Pipeline", "Campaigns", "Calendar", "More"],
  },
  CUSTOMER: {
    // Portal navigation grew with WP-3.11: the 5-slot bottom bar carries
    // Home / My tickets / New ticket / Offers, and "Offers" is its own group.
    groups: ["Dashboard", "Tickets", "Offers", "Account"],
    forbiddenGroups: [
      "Inventory & Supply",
      "Finance & Invoices",
      "Reports",
      "Pipeline",
      "Campaigns & Automation",
      "Team & Security",
    ],
    forbiddenUrl: "/inventory/",
    bottom: ["Home", "My tickets", "New ticket", "Offers", "More"],
  },
};

async function signIn(page: Parameters<typeof loginAs>[0], role: Role) {
  const loggedIn = await loginAs(page, role);
  expect(loggedIn, `${role} should authenticate`).toBe(true);
  // Wait for the dashboard shell instead of issuing a second `goto("/")`,
  // which can race the login redirect chain on a slow first paint.
  await page.locator("[data-dashboard-role]").waitFor({ state: "attached" });
  await settle(page);
}

test.describe("role navigation", () => {
  for (const role of ROLES) {
    test(`${role}: sidebar groups are filtered for the role`, async ({
      page,
    }) => {
      await signIn(page, role);
      const sidebar = page.locator(SIDEBAR_SELECTOR).first();
      await expect(sidebar).toHaveCount(1);

      const expected = EXPECTATIONS[role];
      await expect(sidebar.locator(".nav__group-label")).toHaveText(
        expected.groups,
      );
      for (const group of expected.forbiddenGroups) {
        await expect(
          sidebar.locator(".nav__group-label").filter({
            hasText: new RegExp(`^${group.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`),
          }),
        ).toHaveCount(0);
      }
    });

    test(`${role}: targeted sidebar links match the matrix`, async ({
      page,
    }) => {
      await signIn(page, role);
      const sidebar = page.locator(SIDEBAR_SELECTOR).first();

      if (role === "MANAGER") {
        await expect(
          sidebar.getByRole("link", { name: "Stock list", exact: true }),
        ).toHaveCount(1);
        await expect(
          sidebar.getByRole("link", { name: "Ledger", exact: true }),
        ).toHaveCount(1);
      }

      if (role === "MARKETING") {
        await expect(
          sidebar.getByRole("link", { name: "Stock list", exact: true }),
        ).toHaveCount(0);
        await expect(
          sidebar.getByRole("link", { name: "Festival calendar", exact: true }),
        ).toHaveCount(1);
      }

      if (role === "CUSTOMER") {
        await expect(
          sidebar.locator("a.nav__item .nav__label"),
        ).toHaveText(["Portal home", "My tickets", "New ticket", "Offers", "Settings"]);
      }
    });

    test(`${role}: direct navigation to a forbidden route is a 403`, async ({
      page,
    }) => {
      const target = EXPECTATIONS[role].forbiddenUrl;
      test.skip(target === null, `${role} has no forbidden implemented route`);

      await signIn(page, role);
      const response = await page.goto(target!);

      expect(response?.status()).toBe(403);
      await expect(page.locator("body")).toContainText(
        /403 forbidden|permission denied/i,
      );
    });

    test(`${role}: bottom nav at 375px has only this role's slots`, async ({
      page,
    }, testInfo) => {
      await signIn(page, role);
      const bottomNav = page.locator(BOTTOM_NAV_SELECTOR).first();

      if (testInfo.project.name !== "mobile") {
        await expect(bottomNav).toBeHidden();
        return;
      }

      await expect(bottomNav).toBeVisible();
      await expect(bottomNav.locator(".bottom-nav__item span")).toHaveText(
        EXPECTATIONS[role].bottom,
      );
    });
  }
});