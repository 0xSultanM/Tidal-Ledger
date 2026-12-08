import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-2.4 (H2/H3/H4) — general ledger, budgets and cash flow.
 *
 * The ledger assertions include the *filtered* totals row: the sum of the
 * visible inflow cells must equal the footer total, so a created entry is
 * proven to feed both the list and the aggregate.
 */

function moneyToNumber(text: string): number {
  const cleaned = text.replace(/[^\d.-]/g, "");
  return cleaned === "" ? 0 : Number.parseFloat(cleaned);
}

test.describe("finance screens", () => {
  test.beforeEach(async ({ page }) => {
    const loggedIn = await loginAs(page, "HR_FINANCE");
    test.skip(!loggedIn, "No HR_FINANCE credentials; seed the five role users.");
  });

  test("ledger lists, posts a sales receipt, filters by type and totals", async ({
    page,
  }) => {
    const stamp = Date.now();
    const description = `E2E Sales receipt ${stamp}`;
    const counterparty = `E2E Customer ${stamp}`;

    // --- Ledger list loads ------------------------------------------------
    const listResponse = await page.goto("/finance/ledger/");
    expect(listResponse?.status()).toBe(200);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "General ledger", exact: true }),
    ).toBeVisible();
    // A fresh database has no entries; the page still renders its empty state.
    await expect(page.locator(".filters")).toBeVisible();

    // --- Create a SALES_RECEIPT of ৳ 1,000.01 -----------------------------
    await page.goto("/finance/ledger/new/");
    await settle(page);
    await page.locator('select[name="type"]').selectOption("SALES_RECEIPT");
    await page.locator('input[name="amount"]').fill("1000.01");
    await page.locator('input[name="description"]').fill(description);
    await page.locator('input[name="counterparty"]').fill(counterparty);
    await page.getByRole("button", { name: "Post entry" }).click();

    await page.waitForURL(/\/finance\/ledger\/$/);
    await settle(page);
    await expect(page.locator(".toast").filter({ hasText: "Ledger entry posted." })).toBeVisible();

    // The seeded ledger is ordered newest-date first and holds 12 months of
    // entries, so a today-dated row is not on page 1. Search by the unique
    // counterparty (the one field `q` filters on) to make the assertion
    // pagination-proof — the same real UI path an operator would use.
    await page.goto(`/finance/ledger/?q=${encodeURIComponent(counterparty)}`);
    await settle(page);

    const postedRow = page.locator("table.table tbody tr").filter({ hasText: description });
    await expect(postedRow).toHaveCount(1);
    await expect(postedRow).toContainText("৳ 1,000.01");
    await expect(postedRow).toContainText("Sales receipt");

    // --- Filter by FinanceType (the search input keeps `q` in the form) ---
    await page.locator("#ledger-type").selectOption("SALES_RECEIPT");
    await page.getByRole("button", { name: "Apply", exact: true }).click();
    await page.waitForURL(/type=SALES_RECEIPT/);
    await settle(page);
    expect(new URL(page.url()).searchParams.get("q")).toBe(counterparty);
    await expect(
      page.locator("table.table tbody tr").filter({ hasText: description }),
    ).toHaveCount(1);

    const typeBadges = page.locator("table.table tbody tr td[data-label='Type'] .badge__label");
    const badgeCount = await typeBadges.count();
    expect(badgeCount).toBeGreaterThan(0);
    for (let i = 0; i < badgeCount; i += 1) {
      await expect(typeBadges.nth(i)).toHaveText("Sales receipt");
    }

    // --- Totals reflect the filtered set ---------------------------------
    const inflowCells = page.locator("table.table tbody tr td[data-label='Inflow']");
    const inflowValues: number[] = [];
    const inflowCount = await inflowCells.count();
    for (let i = 0; i < inflowCount; i += 1) {
      inflowValues.push(moneyToNumber((await inflowCells.nth(i).innerText()).trim()));
    }
    const inflowSum = inflowValues.reduce((total, value) => total + value, 0);
    expect(inflowSum).toBeGreaterThanOrEqual(1000.01);

    const inflowTotal = moneyToNumber(
      await page.locator("tfoot td[data-label='Inflow total']").innerText(),
    );
    if (inflowCount < 20) {
      // Fewer rows than the 20/page size: the footer must equal the page sum.
      expect(Math.abs(inflowTotal - inflowSum)).toBeLessThan(0.005);
    } else {
      // Later pages exist, so the footer is only an upper bound on this page.
      expect(inflowTotal).toBeGreaterThanOrEqual(inflowSum - 0.005);
    }

    const net = moneyToNumber(await page.locator(".finance-net__value").innerText());
    const outflowTotal = moneyToNumber(
      await page.locator("tfoot td[data-label='Outflow total']").innerText(),
    );
    expect(Math.abs(net - (inflowTotal - outflowTotal))).toBeLessThan(0.005);
  });

  test("budgets page creates a budget with a status badge", async ({ page }) => {
    const category = `E2E-${Date.now()}`;

    const response = await page.goto("/finance/budgets/");
    expect(response?.status()).toBe(200);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "Budgets", exact: true }),
    ).toBeVisible();

    await page.locator("#id_category").fill(category);
    await page.locator("#id_year").fill(String(new Date().getFullYear()));
    await page.locator("#id_month").fill("");
    await page.locator("#id_amount").fill("25000");
    await page.getByRole("button", { name: "Save budget" }).click();

    await page.waitForURL(/\/finance\/budgets\/$/);
    await settle(page);
    await expect(page.locator(".toast").filter({ hasText: "Budget saved." })).toBeVisible();

    const row = page.locator("li.budget-row").filter({ hasText: category });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText("৳ 25,000.00");
    await expect(row.locator(".badge__label")).toHaveText("On track");
  });

  test("cash flow renders the chart canvas and twelve monthly table rows", async ({
    page,
  }) => {
    const response = await page.goto("/finance/cashflow/");
    expect(response?.status()).toBe(200);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "Cash flow", exact: true }),
    ).toBeVisible();

    const canvas = page.locator("#chart-cashflow");
    await expect(canvas).toBeVisible();
    const box = await canvas.boundingBox();
    expect(box, "chart canvas should be laid out").not.toBeNull();
    expect(box!.width).toBeGreaterThan(200);
    expect(box!.height).toBeGreaterThan(100);

    const rows = page.locator("table.table tbody tr");
    await expect(rows).toHaveCount(12);
    const firstRow = rows.first();
    await expect(firstRow.locator("td[data-label='Month']")).not.toBeEmpty();
    await expect(firstRow.locator("td[data-label='Inflow']")).toContainText("৳");
    await expect(firstRow.locator("td[data-label='Outflow']")).toContainText("৳");
    await expect(firstRow.locator("td[data-label='Net']")).toContainText("৳");
  });
});