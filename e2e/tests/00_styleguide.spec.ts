import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-0.5 styleguide smoke — WP-0.3 owns `/styleguide/` and the page is
 * MANAGER-only. At W16 the five demo users exist, so sign in as MANAGER and
 * assert the living component library renders with zero console errors (the
 * WP-0.4 acceptance).
 */
test("styleguide renders with zero console errors", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => {
    consoleErrors.push(`pageerror: ${error.message}`);
  });

  const loggedIn = await loginAs(page, "MANAGER");
  test.skip(!loggedIn, "No MANAGER credentials; seed the five role users.");

  const response = await page.goto("/styleguide/");
  expect(response?.status()).toBe(200);
  await settle(page);

  await expect(page.locator("body")).toContainText(/\S/);
  // The styleguide is the design-system contract: the 12 components must be
  // represented, not an empty admin shell.
  await expect(page.locator(".badge").first()).toBeVisible();
  await expect(page.locator(".table").first()).toBeVisible();

  // Ignore browser favicon noise; everything else must be clean.
  const realErrors = consoleErrors.filter((text) => !/favicon/i.test(text));
  expect(
    realErrors,
    `unexpected console errors:\n${realErrors.join("\n")}`,
  ).toEqual([]);
});