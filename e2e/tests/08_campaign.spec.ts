import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-3.12 — K5/K6/K8 campaign browser story (03 §7 step 6).
 *
 * The builder's preview uses the same resolver as "Send now", so the number the
 * user sees must equal the number snapshotted into the job. The worker is not
 * run here (it is started once by scripts/run.sh and exits after its first
 * pass), so the campaign stays QUEUED and its job PENDING — the Python tests
 * own the DONE path.
 */

function stamp(): string {
  return `${Date.now()}-${Math.floor(Math.random() * 1_000_000)}`;
}

test.describe("automation · campaign builder and one-click send", () => {
  test("segment preview matches the queued job", async ({ page }) => {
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
    const name = `E2E Campaign ${id}`;

    await page.goto("/automation/campaigns/new/");
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "New campaign", exact: true }),
    ).toBeVisible();

    await page.locator('input[name="name"]').fill(name);
    await page.locator('input[name="subject"]').fill(`E2E offer ${id}`);
    await page
      .locator('textarea[name="body_template"]')
      .fill(`Hello {name}, this is the E2E campaign ${id}.`);

    // ---- Choose a segment and wait for the live preview to resolve ----
    // The server-rendered count is "all active customers"; wait for the Dhaka
    // fetch so the captured number is the one "Send now" will snapshot.
    const countNode = page.locator("[data-segment-count]");
    const previewResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/automation/segment/preview.json") &&
        response.url().includes("area=Dhaka") &&
        response.status() === 200,
    );
    await page.locator('select[name="area"]').selectOption({ label: "Dhaka" });
    await previewResponse;
    await expect
      .poll(
        async () =>
          Number(((await countNode.textContent()) ?? "0").trim() || "0"),
        { timeout: 5_000 },
      )
      .toBeGreaterThan(0);
    const previewCount = Number(
      ((await countNode.textContent()) ?? "0").trim(),
    );

    // ---- Save the draft, then send it from the list ----
    await page.getByRole("button", { name: "Save draft" }).click();
    await page.waitForURL(/\/automation\/campaigns\/$/);
    await expect(
      page.locator(".toast").filter({ hasText: "saved as a draft" }),
    ).toBeVisible();

    const row = page.locator("tbody tr").filter({ hasText: name });
    await expect(row).toBeVisible();

    await row.getByRole("button", { name: "Send now" }).click();

    // WP-4.6 added the confirm modal: it must quote the same recipient count
    // the preview showed before the POST is sent.
    const modal = page.locator(".modal.is-open").filter({ hasText: name });
    await expect(modal).toBeVisible();
    await expect(modal.locator(".modal__body")).toContainText(
      new RegExp(`${previewCount} recipients?`),
    );
    await modal.getByRole("button", { name: "Send now" }).click();

    // The confirmation redirects to the job page (PRG), where the toast lives.
    await page.waitForURL(/\/automation\/jobs\/\d+\/$/);
    await expect(
      page
        .locator(".toast")
        .filter({ hasText: `Queued for ${previewCount} recipient` }),
    ).toBeVisible();

    // ---- Row is QUEUED; its one job carries a PENDING badge ----
    await page.goto("/automation/campaigns/");
    await settle(page);
    const queuedRow = page.locator("tbody tr").filter({ hasText: name });
    await expect(queuedRow).toBeVisible();
    await expect(
      queuedRow.locator('td[data-label="Status"] .badge__label'),
    ).toHaveText("Queued");
    const jobs = queuedRow.locator(".campaign-jobs__summary");
    await expect(jobs).toContainText("1 job");
    await jobs.click();
    await expect(
      queuedRow.locator(".campaign-jobs__item .badge__label").first(),
    ).toHaveText("Pending");

    const realErrors = consoleErrors.filter((text) => !/favicon/i.test(text));
    expect(
      realErrors,
      `unexpected console errors:\n${realErrors.join("\n")}`,
    ).toEqual([]);
  });
});