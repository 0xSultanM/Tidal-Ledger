import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-2.4 (M1/M2/M3) — stock list → create → search → filter → adjust → export.
 *
 * Runs unchanged in both viewport projects. The final test asserts the
 * table→card reflow from 02 §4.2/§5 only on the mobile project (at 375px a
 * `.table tr` must compute to `display:block` and expose its `data-label`
 * pieces); on desktop it asserts the table stays a table.
 */

function uniqueSku(): string {
  return `E2E-${Date.now()}`;
}

test.describe("stock screens", () => {
  test.beforeEach(async ({ page }) => {
    const loggedIn = await loginAs(page, "MANAGER");
    test.skip(!loggedIn, "No MANAGER credentials; seed the five role users.");
  });

  test("create, search, filter, adjust and export a product", async ({
    page,
  }, testInfo) => {
    const stamp = Date.now();
    const sku = uniqueSku();
    const name = `E2E Product ${stamp}`;

    // --- List loads -------------------------------------------------------
    const listResponse = await page.goto("/inventory/");
    expect(listResponse?.status()).toBe(200);
    await settle(page);
    await expect(page.getByRole("heading", { name: "Stock", exact: true })).toBeVisible();

    // --- Create -----------------------------------------------------------
    await page.goto("/inventory/new/");
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "New product", exact: true }),
    ).toBeVisible();

    await page.locator('input[name="name"]').fill(name);
    await page.locator('input[name="sku"]').fill(sku);
    await page.locator('input[name="quantity"]').fill("5");
    // Below the opening quantity, so the item stays IN_STOCK after create.
    await page.locator('input[name="reorder_level"]').fill("2");
    await page.locator('input[name="location"]').fill("Dhaka Warehouse");
    await page.locator('select[name="status"]').selectOption("IN_STOCK");

    await page.getByRole("button", { name: "Create product" }).click();
    await page.waitForURL(/\/inventory\/\d+\/$/);
    await settle(page);

    await expect(page.locator(".toast").filter({ hasText: "created with 5 in stock" })).toBeVisible();
    await expect(page.locator(".inv-qty").first()).toHaveText("5");

    const detailPath = new URL(page.url()).pathname;

    // --- Search -----------------------------------------------------------
    await page.goto("/inventory/");
    await settle(page);
    const search = page.locator(".filters__search-input");
    await search.fill(sku);
    await page.locator(".filters__search-btn").click();
    await page.waitForURL(/q=/);

    const searchedRow = page.locator("table.table tbody tr").filter({ hasText: sku });
    await expect(searchedRow).toHaveCount(1);
    await expect(searchedRow).toContainText(name);

    // --- Filter by StockStatus -------------------------------------------
    await page.goto(`/inventory/?q=${encodeURIComponent(sku)}`);
    await page.locator("#filter-status").selectOption("IN_STOCK");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await page.waitForURL(/status=IN_STOCK/);
    await expect(
      page.locator("table.table tbody tr").filter({ hasText: sku }),
    ).toHaveCount(1);

    // A non-matching status really filters the row out (not a silent no-op).
    await page.goto(`/inventory/?q=${encodeURIComponent(sku)}&status=LOW_STOCK`);
    await settle(page);
    await expect(page.getByText("No stock matches these filters")).toBeVisible();
    await expect(
      page.locator("table.table tbody tr").filter({ hasText: sku }),
    ).toHaveCount(0);

    // --- Adjust quantity +3 ----------------------------------------------
    await page.goto(detailPath);
    await settle(page);
    await page.locator('input[name="delta"]').fill("3");
    await page.locator('input[name="reason"]').fill("E2E stock receipt");
    await page.getByRole("button", { name: "Apply adjustment" }).click();
    await page.waitForURL(new RegExp(`${detailPath.replace(/\//g, "\\/")}$`));
    await settle(page);

    await expect(
      page.locator(".toast").filter({ hasText: "adjusted by +3; new quantity 8" }),
    ).toBeVisible();
    await expect(page.locator(".inv-qty").first()).toHaveText("8");
    await expect(
      page.locator("table.table tbody tr").filter({ hasText: "E2E stock receipt" }),
    ).toContainText("+3");

    // --- Export CSV -------------------------------------------------------
    const exportResponse = await page.request.get(
      `/inventory/export.csv?q=${encodeURIComponent(sku)}`,
    );
    expect(exportResponse.status()).toBe(200);
    expect(exportResponse.headers()["content-type"]).toContain("text/csv");

    const csv = await exportResponse.text();
    expect(csv.split(/\r?\n/)[0]).toBe(
      "name,sku,quantity,reorder_level,location,status,supplier,supplier_kind",
    );
    const row = csv.split(/\r?\n/).find((line) => line.includes(sku));
    expect(row, "exported CSV should contain the created product").toBeTruthy();
    expect(row).toContain(",8,");
    expect(row).toContain(",IN_STOCK,");

    testInfo.annotations.push({
      type: "note",
      description: `Created ${sku} (${detailPath}); quantity 5 → 8 via +3 adjust; CSV verified.`,
    });
  });

  test("table reflows to labelled cards at 375px", async ({ page }, testInfo) => {
    const sku = uniqueSku();
    await page.goto("/inventory/new/");
    await page.locator('input[name="name"]').fill(`E2E Mobile ${Date.now()}`);
    await page.locator('input[name="sku"]').fill(sku);
    await page.locator('input[name="quantity"]').fill("5");
    await page.locator('input[name="reorder_level"]').fill("2");
    await page.getByRole("button", { name: "Create product" }).click();
    await page.waitForURL(/\/inventory\/\d+\/$/);

    await page.goto(`/inventory/?q=${encodeURIComponent(sku)}`);
    await settle(page);

    const row = page.locator("table.table tbody tr").filter({ hasText: sku }).first();
    await expect(row).toHaveCount(1);

    if (testInfo.project.name !== "mobile") {
      expect(
        await row.evaluate((el) => getComputedStyle(el).display),
      ).toBe("table-row");
      return;
    }

    // At 375px the row is a card, not a table row (02 §4.2).
    const layout = await row.evaluate((el) => {
      const style = getComputedStyle(el);
      const labels = Array.from(el.querySelectorAll("td[data-label]"))
        .filter((cell) => {
          const before = getComputedStyle(cell, "::before");
          return (
            before.display !== "none" &&
            before.content !== "none" &&
            before.content !== '""'
          );
        })
        .map((cell) => cell.getAttribute("data-label") ?? "");
      return {
        display: style.display,
        borderRadius: style.borderRadius,
        background: style.backgroundColor,
        labels,
      };
    });

    expect(layout.display).toBe("block");
    expect(layout.borderRadius).not.toBe("0px");
    expect(layout.background).not.toBe("rgba(0, 0, 0, 0)");
    // The primary title cell hides its label; the remaining fields show theirs.
    expect(layout.labels).toEqual(
      expect.arrayContaining(["Quantity", "Location", "Supplier", "Status"]),
    );

    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth + 1,
    );
    expect(overflow, "stock list should not scroll horizontally at 375px").toBe(false);
  });
});