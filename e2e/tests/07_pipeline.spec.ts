import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-3.12 — K3/K4 sales pipeline browser story (03 §7 step 6).
 *
 * 1. MARKETING opens the pipeline, creates a unique deal, and records the
 *    QUALIFIED column total once the board exists.
 * 2. The deal moves NEW_LEAD → QUALIFIED through the detail page's stage
 *    dropdown (never drag-and-drop).
 * 3. Back on the board the QUALIFIED count is +1 and its Decimal total moved;
 *    the card is in the right column.
 * 4. The deal moves to WON and "Create draft invoice" toasts. MARKETING does
 *    not have finance access, so the view returns to the deal — the finance
 *    redirect is deliberately not asserted.
 */

function stamp(): string {
  return `${Date.now()}-${Math.floor(Math.random() * 1_000_000)}`;
}

async function columnTotal(
  page: import("@playwright/test").Page,
  stage: string,
): Promise<{ count: number; total: string }> {
  const column = page.locator(`#stage-${stage}`);
  const count = Number(
    (await column.locator(".pipeline__count").textContent())?.trim(),
  );
  const total = (
    (await column.locator(".pipeline__total").textContent()) ?? ""
  ).trim();
  return { count, total };
}

test.describe("sales · pipeline stage moves and WON invoice", () => {
  test("create deal, move stage via dropdown, WON -> draft invoice", async ({
    page,
  }) => {
    const loggedIn = await loginAs(page, "MARKETING");
    test.skip(!loggedIn, "No MARKETING credentials; seed the five role users.");

    const consoleErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") consoleErrors.push(message.text());
    });
    page.on("pageerror", (error) => {
      consoleErrors.push(`pageerror: ${error.message}`);
    });

    const id = stamp();
    const title = `E2E Pipeline ${id}`;
    const amount = "12345.67";

    await page.goto("/sales/pipeline/");
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "Sales pipeline", exact: true }),
    ).toBeVisible();

    // ---- Create the deal (the board only renders once a deal exists) ----
    await page.locator('a[href="/sales/new/"]:visible').first().click();
    await page.waitForURL(/\/sales\/new\/$/);
    await settle(page);
    await page.locator('select[name="customer"]').selectOption({ index: 1 });
    await page.locator('input[name="title"]').fill(title);
    await page.locator('input[name="amount"]').fill(amount);
    const closeDate = new Date(Date.now() + 30 * 86_400_000)
      .toISOString()
      .slice(0, 10);
    await page.locator('input[name="expected_close_date"]').fill(closeDate);
    await page.getByRole("button", { name: "Add deal" }).click();
    await page.waitForURL(/\/sales\/\d+\/$/);
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: title, exact: true }),
    ).toBeVisible();

    const dealPath = new URL(page.url()).pathname;

    // ---- Before: QUALIFIED column as it stands ----
    await page.goto("/sales/pipeline/");
    await settle(page);
    const before = await columnTotal(page, "QUALIFIED");

    // ---- NEW_LEAD -> QUALIFIED through the stage dropdown ----
    await page.goto(dealPath);
    await settle(page);
    await page.locator('form.sales-move select[name="stage"]').selectOption("QUALIFIED");
    await page.getByRole("button", { name: "Move deal" }).click();
    await expect(
      page.locator(".toast").filter({ hasText: "moved to Qualified" }),
    ).toBeVisible();

    // ---- After: count +1, Decimal total moved, card in the column ----
    await page.goto("/sales/pipeline/");
    await settle(page);
    const after = await columnTotal(page, "QUALIFIED");
    expect(after.count).toBe(before.count + 1);
    expect(after.total).not.toBe(before.total);
    await expect(
      page
        .locator("#stage-QUALIFIED .pipeline__card-title a")
        .filter({ hasText: title }),
    ).toHaveCount(1);

    // ---- Move it to WON from the deal detail ----
    await page.goto(dealPath);
    await settle(page);
    await page.locator('form.sales-move select[name="stage"]').selectOption("WON");
    await page.getByRole("button", { name: "Move deal" }).click();
    await expect(
      page.locator(".toast").filter({ hasText: "moved to Won" }),
    ).toBeVisible();

    // ---- WON -> one-line draft invoice (toast only; stays on the deal) ----
    const createInvoice = page.getByRole("button", {
      name: "Create draft invoice",
    });
    await expect(createInvoice).toBeVisible();
    await createInvoice.click();
    await expect(
      page.locator(".toast").filter({ hasText: "Draft invoice" }),
    ).toBeVisible();
    await expect(
      page.locator(".toast").filter({ hasText: "created from" }),
    ).toBeVisible();
    await expect(
      page.locator(".sales-note").filter({ hasText: "Draft invoice" }),
    ).toBeVisible();

    const realErrors = consoleErrors.filter((text) => !/favicon/i.test(text));
    expect(
      realErrors,
      `unexpected console errors:\n${realErrors.join("\n")}`,
    ).toEqual([]);
  });
});