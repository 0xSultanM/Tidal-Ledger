import { expect, test } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-3.12 — K7 festival calendar → prefilled campaign (03 §7 step 6).
 *
 * The agenda shows a countdown for every upcoming event. Clicking an event's
 * "Create campaign" opens the builder with the greeting in the subject and a
 * send date exactly seven days before the event. Saving the draft and finding
 * it in the list closes the festival loop.
 */

function stamp(): string {
  return `${Date.now()}-${Math.floor(Math.random() * 1_000_000)}`;
}

test.describe("automation · festival calendar and suggested campaign", () => {
  test("countdown, prefill, save draft appears in the list", async ({ page }) => {
    const loggedIn = await loginAs(page, "MARKETING");
    test.skip(!loggedIn, "No MARKETING credentials; seed the five role users.");

    await page.goto("/automation/festivals/");
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "Festival calendar", exact: true }),
    ).toBeVisible();

    // Prefer an event with a real greeting tag (the seeded Bangladesh calendar
    // has one, e.g. Christmas / Eid-ul-Fitr) so the subject check is precise.
    const eventItem = page
      .locator(".festival-calendar__event")
      .filter({ has: page.locator(".festival-calendar__greeting") })
      .first();
    await expect(eventItem).toBeVisible();

    const countdown = eventItem.locator(".festival-calendar__countdown");
    await expect(countdown).toBeVisible();
    await expect(countdown).toHaveText(/in \d+ days?|today/);

    const greeting = (
      (await eventItem.locator(".festival-calendar__greeting").textContent()) ??
      ""
    ).trim();
    const dateText =
      (await eventItem.locator(".festival-calendar__event-date").textContent()) ??
      "";
    const parts = dateText.match(/(\d{2})\/(\d{2})\/(\d{4})/);
    expect(parts, `no DD/MM/YYYY date in "${dateText}"`).not.toBeNull();

    const [, day, month, year] = parts as RegExpMatchArray;
    const eventDate = Date.UTC(Number(year), Number(month) - 1, Number(day));
    const expectedSendDate = new Date(eventDate - 7 * 86_400_000)
      .toISOString()
      .slice(0, 10);

    await eventItem.getByRole("link", { name: "Create campaign" }).click();
    await page.waitForURL(/\/automation\/campaigns\/new\/\?festival=\d+$/);
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "New campaign", exact: true }),
    ).toBeVisible();
    await expect(page.locator("[data-festival-prefill]")).toBeVisible();

    const subject = await page.locator('input[name="subject"]').inputValue();
    expect(subject.toLowerCase()).toContain(greeting.toLowerCase());

    const scheduled = await page
      .locator('input[name="scheduled_at"]')
      .inputValue();
    expect(scheduled.slice(0, 10)).toBe(expectedSendDate);

    // ---- Save it and find the draft in the campaign list ----
    const id = stamp();
    const name = `E2E Festival ${id}`;
    await page.locator('input[name="name"]').fill(name);
    await page.getByRole("button", { name: "Save draft" }).click();
    await page.waitForURL(/\/automation\/campaigns\/$/);
    await expect(
      page.locator(".toast").filter({ hasText: "saved as a draft" }),
    ).toBeVisible();
    await expect(page.locator("tbody tr").filter({ hasText: name })).toBeVisible();
  });
});