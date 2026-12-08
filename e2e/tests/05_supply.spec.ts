import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-2.12 (M2 gate) — the browser half of the ERP demo story (03 §7 steps 2–3):
 *
 *   supplier create/edit → product → import order → placed → in transit →
 *   at customs → monitor sees it → receive → stock + purchase ledger row.
 *
 * Every run uses a fresh timestamped supplier/product/order so the shared dev
 * database never makes one run depend on another. The spec runs unchanged in
 * the desktop and mobile projects; assertions are on the real server-rendered
 * DOM (badges, toasts, table rows), not on implementation details.
 */

function stamp(): string {
  return `${Date.now()}`;
}

function isoDaysFromNow(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

test.describe("supply chain money trail", () => {
  test.beforeEach(async ({ page }) => {
    const loggedIn = await loginAs(page, "MANAGER");
    test.skip(!loggedIn, "No MANAGER credentials; seed the five role users.");
  });

  test("supplier → import order → customs → receive → stock + ledger", async ({
    page,
  }, testInfo) => {
    const id = stamp();
    const supplierName = `E2E Import Co ${id}`;
    const supplierEmail = `e2e-supplier-${id}@example.com`;
    const productName = `E2E Customs Product ${id}`;
    const sku = `E2E-SUP-${id}`;

    // ------------------------------------------------------------------
    // 1. Suppliers list → create a supplier → edit it
    // ------------------------------------------------------------------
    const suppliersResponse = await page.goto("/supply/suppliers/");
    expect(suppliersResponse?.status()).toBe(200);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "Suppliers", exact: true }),
    ).toBeVisible();

    await page.getByRole("link", { name: "New supplier" }).first().click();
    await page.waitForURL(/\/supply\/suppliers\/new\/$/);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "New supplier", exact: true }),
    ).toBeVisible();

    await page.locator('input[name="name"]').fill(supplierName);
    await page.locator('input[name="contact_person"]').fill("Li Wei");
    await page.locator('input[name="phone"]').fill("+86 755 1234 5678");
    await page.locator('input[name="email"]').fill(supplierEmail);
    await page.locator('input[name="country"]').fill("China");
    await page.locator('select[name="kind"]').selectOption("INTERNATIONAL");

    await page.getByRole("button", { name: "Create supplier" }).click();
    await page.waitForURL(/\/supply\/suppliers\/$/);
    await settle(page);
    await expect(
      page.locator(".toast").filter({ hasText: supplierName }),
    ).toContainText("created");

    // Edit the supplier (search first so pagination can never hide it).
    await page.goto(`/supply/suppliers/?q=${encodeURIComponent(supplierName)}`);
    await settle(page);
    const supplierRow = page
      .locator("table.table tbody tr")
      .filter({ hasText: supplierName });
    await expect(supplierRow).toHaveCount(1);
    await supplierRow.locator("a.sc-link").click();
    await page.waitForURL(/\/supply\/suppliers\/\d+\/edit\/$/);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "Edit supplier", exact: true }),
    ).toBeVisible();

    await page.locator('input[name="contact_person"]').fill("E2E Contact Updated");
    await page.getByRole("button", { name: "Save changes" }).click();
    await page.waitForURL(/\/supply\/suppliers\/$/);
    await settle(page);
    await expect(page.locator(".toast").filter({ hasText: supplierName })).toContainText(
      "updated",
    );

    // ------------------------------------------------------------------
    // 2. Product to be received — opening 1, reorder 10 (low stock)
    // ------------------------------------------------------------------
    await page.goto("/inventory/new/");
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "New product", exact: true }),
    ).toBeVisible();

    await page.locator('input[name="name"]').fill(productName);
    await page.locator('input[name="sku"]').fill(sku);
    await page.locator('input[name="quantity"]').fill("1");
    await page.locator('input[name="reorder_level"]').fill("10");
    await page.locator('input[name="location"]').fill("Dhaka Central Warehouse");
    await page.locator('select[name="status"]').selectOption("IN_STOCK");
    await page.getByRole("button", { name: "Create product" }).click();
    await page.waitForURL(/\/inventory\/\d+\/$/);
    await settle(page);
    await expect(
      page.locator(".toast").filter({ hasText: "created with 1 in stock" }),
    ).toBeVisible();

    // ------------------------------------------------------------------
    // 3. New import order with one line for that product
    // ------------------------------------------------------------------
    await page.goto("/supply/orders/new/");
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "New supply order", exact: true }),
    ).toBeVisible();

    await page.locator('select[name="supplier"]').selectOption({ label: supplierName });
    await page.locator('select[name="kind"]').selectOption("IMPORT");
    await page.locator('input[name="region"]').fill("Dhaka");
    await page.locator('input[name="expected_date"]').fill(isoDaysFromNow(14));

    await page
      .locator('select[name="items-0-stock_item"]')
      .selectOption({ label: `${productName} (${sku})` });
    await page.locator('input[name="items-0-quantity"]').fill("10");
    await page.locator('input[name="items-0-unit_price"]').fill("100.00");

    await page.getByRole("button", { name: "Create order" }).click();
    await page.waitForURL(/\/supply\/orders\/\d+\/$/);
    await settle(page);

    const orderRef = (await page.locator(".sc-head__title").innerText()).trim();
    expect(orderRef).toMatch(/^IMP-\d{4}-\d{3}$/);
    await expect(page.locator(".toast").filter({ hasText: orderRef })).toContainText(
      "created for",
    );
    await expect(page.locator(".sc-head__subtitle .badge__label")).toHaveText(
      "Placed",
    );
    await expect(page.locator("table.table tbody tr")).toHaveCount(1);
    await expect(page.locator("table.table tbody tr")).toContainText(productName);

    const orderPath = new URL(page.url()).pathname;

    // ------------------------------------------------------------------
    // 4. Advance PLACED → IN_TRANSIT → AT_CUSTOMS (service starts at PLACED)
    // ------------------------------------------------------------------
    await page.locator("#next-status").selectOption("IN_TRANSIT");
    await page.getByRole("button", { name: "Update status" }).click();
    await settle(page);
    await expect(page.locator(".toast").filter({ hasText: orderRef })).toContainText(
      "marked In transit",
    );
    await expect(page.locator(".sc-head__subtitle .badge__label")).toHaveText(
      "In Transit",
    );

    await page.locator("#next-status").selectOption("AT_CUSTOMS");
    await page.getByRole("button", { name: "Update status" }).click();
    await settle(page);
    await expect(page.locator(".toast").filter({ hasText: orderRef })).toContainText(
      "marked At customs",
    );
    await expect(page.locator(".sc-head__subtitle .badge__label")).toHaveText(
      "At Customs",
    );

    // ------------------------------------------------------------------
    // 5. Monitor smoke: the shipment is on the board before delivery
    // ------------------------------------------------------------------
    await page.goto("/supply/monitor/");
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "Supply monitor", exact: true }),
    ).toBeVisible();
    const monitorRow = page
      .locator("table.table tbody tr")
      .filter({ hasText: orderRef });
    await expect(monitorRow).toHaveCount(1);
    await expect(monitorRow.locator(".badge__label")).toHaveText("At Customs");

    // ------------------------------------------------------------------
    // 6. Receive → success toast, Delivered badge, button disabled
    // ------------------------------------------------------------------
    await page.goto(orderPath);
    await settle(page);
    await page.getByRole("button", { name: "Receive order" }).click();
    await settle(page);

    await expect(
      page.locator(".toast").filter({ hasText: "received" }),
    ).toContainText("stock and ledger updated");
    await expect(page.locator(".sc-head__subtitle .badge__label")).toHaveText(
      "Delivered",
    );
    await expect(
      page.getByRole("button", { name: "Receive order" }),
    ).toBeDisabled();
    await expect(page.getByText("Received once", { exact: false })).toBeVisible();

    // ------------------------------------------------------------------
    // 7. Stock actually increased 1 → 11 on the inventory list
    // ------------------------------------------------------------------
    await page.goto(`/inventory/?q=${encodeURIComponent(sku)}`);
    await settle(page);
    const stockRow = page
      .locator("table.table tbody tr")
      .filter({ hasText: sku });
    await expect(stockRow).toHaveCount(1);
    await expect(stockRow.locator(".inv-qty")).toHaveText("11");
    await expect(stockRow).toContainText(productName);

    // ------------------------------------------------------------------
    // 8. The purchase payment reached the ledger
    // ------------------------------------------------------------------
    await page.goto(`/finance/ledger/?q=${encodeURIComponent(supplierName)}`);
    await settle(page);
    await expect(
      page.getByRole("heading", { name: "General ledger", exact: true }),
    ).toBeVisible();

    const ledgerRow = page
      .locator("table.table tbody tr")
      .filter({ hasText: orderRef });
    await expect(ledgerRow).toHaveCount(1);
    await expect(ledgerRow).toContainText("Purchase payment");
    await expect(ledgerRow).toContainText("৳ 1,000.00");
    await expect(ledgerRow).toContainText(supplierName);

    // ------------------------------------------------------------------
    // 9. Monitor smoke: delivered orders leave the board
    // ------------------------------------------------------------------
    await page.goto("/supply/monitor/");
    await settle(page);
    await expect(
      page.locator("table.table tbody tr").filter({ hasText: orderRef }),
    ).toHaveCount(0);

    testInfo.annotations.push({
      type: "note",
      description: `Money trail: ${orderRef} (${productName}, ${sku}) received; stock 1 → 11; PURCHASE_PAYMENT ৳1,000.00 in ledger.`,
    });
  });
});