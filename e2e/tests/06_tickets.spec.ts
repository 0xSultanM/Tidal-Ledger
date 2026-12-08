import { expect, test } from "@playwright/test";

import { loginAs, postIntake, settle } from "../helpers";

/**
 * WP-3.4 (W11) — the live CRM demo moment (03 §3 WP-3.4, §7 step 5).
 *
 * 1. A SUPPORT agent has the unified inbox open (WP-3.5 swaps `#inbox-list`
 *    from `?fragment=1` every 5 s).
 * 2. A simulated WhatsApp message is POSTed to the token-gated webhook.
 * 3. The new ticket must appear *without a reload* inside one poll cycle
 *    (acceptance: <= 6 s after the POST) — the masthead live count must move
 *    too, because that is served by the separate `data-poll` helper in app.js.
 * 4. Replying with a canned template chip shows the toast and advances the
 *    status badge NEW -> OPEN -> IN_PROGRESS.
 * 5. A CUSTOMER only sees their own tickets; another customer's ticket is
 *    absent from `/support/my/` and its thread is a 403 when opened directly.
 *
 * Every run uses a unique phone/name/message plus an `external_id` so repeated
 * runs against the shared dev database stay independent (same convention as
 * `05_supply.spec.ts`). The inbox is opened with `?q=<unique message>` so the
 * oldest-first, 20-per-page queue cannot hide the new row as demo data grows:
 * the polled fragment honours the current filter, which is exactly the URL the
 * page's poller requests.
 */

const SEEDED_CUSTOMER_PHONE = "+8801812345601"; // Rahman Traders (seed 0003)
const INBOX_APPEAR_TIMEOUT_MS = 6_000;

function stamp(): string {
  return `${Date.now()}-${Math.floor(Math.random() * 1_000_000)}`;
}

function uniquePhone(prefix: string): string {
  // +880 1X XXXXXXXX — 13 digits, matching the seeded +8801… format.
  const tail = String(Math.floor(10_000_000 + Math.random() * 89_999_999));
  return `${prefix}${tail}`;
}

test.describe("support · live ticket intake and reply", () => {
  test("WhatsApp webhook appears in the polled inbox, reply advances NEW→OPEN→IN_PROGRESS", async ({
    page,
    request,
  }, testInfo) => {
    const loggedIn = await loginAs(page, "SUPPORT");
    test.skip(!loggedIn, "No SUPPORT credentials; seed the five role users.");

    const consoleErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") consoleErrors.push(message.text());
    });
    page.on("pageerror", (error) => {
      consoleErrors.push(`pageerror: ${error.message}`);
    });

    const id = stamp();
    const message = `E2E ${id} — LED drivers are stuck at customs, please advise.`;
    const phone = uniquePhone("+88017");

    // Keep the inbox open on a filter that only this run's ticket can match.
    await page.goto(`/support/?q=${encodeURIComponent(message)}`);
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "Ticket inbox", exact: true }),
    ).toBeVisible();
    await expect(page.locator("#inbox-list")).toContainText("No tickets match");

    const masthead = page.locator("#inbox-live");
    const mastheadBefore = (await masthead.innerText()).trim();

    // ---- The demo moment: webhook POST -> polled list swap, no reload ----
    const postedAt = Date.now();
    const ticket = await postIntake(request, {
      customer_phone: phone,
      customer_name: `E2E Buyer ${id}`,
      message,
      external_id: `e2e-whatsapp-${id}`,
    });

    const ticketLink = page
      .locator("#inbox-list")
      .getByRole("link", { name: message, exact: true });

    await Promise.all([
      // The list fragment is the polled target (inline poller, 5 s).
      expect(ticketLink).toBeVisible({ timeout: INBOX_APPEAR_TIMEOUT_MS }),
      // The masthead count comes from `data-poll` in static/js/app.js.
      expect(masthead).not.toHaveText(mastheadBefore, {
        timeout: INBOX_APPEAR_TIMEOUT_MS,
      }),
    ]);

    const appearanceMs = Date.now() - postedAt;
    expect(
      appearanceMs,
      `ticket took ${appearanceMs} ms to appear (budget ${INBOX_APPEAR_TIMEOUT_MS} ms)`,
    ).toBeLessThanOrEqual(INBOX_APPEAR_TIMEOUT_MS);
    console.log(
      `[06_tickets] ${testInfo.project.name}: ticket #${ticket.ticket_id} appeared ` +
        `${appearanceMs} ms after the webhook POST (no reload)`,
    );

    // ---- Open the thread; the fresh external ticket starts as NEW ----
    await ticketLink.click();
    await page.waitForURL(new RegExp(`/support/${ticket.ticket_id}/$`));
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: message, exact: true }),
    ).toBeVisible();

    const statusLabel = page.locator(".support-badges .badge__label").first();
    await expect(statusLabel).toHaveText("New");

    // ---- Canned template #1 -> reply -> NEW becomes OPEN ----
    const replyBox = page.locator("textarea[data-ticket-reply]");
    await page
      .getByRole("button", { name: "Acknowledge", exact: true })
      .click();
    await expect(replyBox).toHaveValue(/We've received your message/);

    await page.getByRole("button", { name: "Send reply" }).click();
    await expect(
      page.locator(".toast").filter({ hasText: "Reply sent to customer." }),
    ).toBeVisible();
    await expect(statusLabel).toHaveText("Open");
    await expect(page.locator(".thread")).toContainText(
      "We've received your message",
    );

    // ---- Canned template #2 -> reply -> OPEN becomes IN_PROGRESS ----
    await page
      .getByRole("button", { name: "Awaiting info", exact: true })
      .click();
    await expect(replyBox).toHaveValue(/share a little more detail/);

    await page.getByRole("button", { name: "Send reply" }).click();
    await expect(
      page.locator(".toast").filter({ hasText: "Reply sent to customer." }),
    ).toBeVisible();
    await expect(statusLabel).toHaveText("In Progress");
    await expect(page.locator(".thread")).toContainText(
      "share a little more detail",
    );

    // ---- The CRM pages must stay free of JS errors ----
    const realErrors = consoleErrors.filter((text) => !/favicon/i.test(text));
    expect(
      realErrors,
      `unexpected console errors:\n${realErrors.join("\n")}`,
    ).toEqual([]);
  });

  test("customer portal lists only the customer's own tickets", async ({
    page,
    request,
  }) => {
    const id = stamp();
    const ownMessage = `E2E ${id} — please send the cotton fabric price list.`;
    const otherMessage = `E2E ${id} — internal message for a different buyer.`;

    // The webhook is token-authenticated, not session-authenticated: create
    // one ticket for the seeded customer and one for a throwaway customer
    // before logging in through the portal.
    const ownTicket = await postIntake(request, {
      customer_phone: SEEDED_CUSTOMER_PHONE,
      customer_name: "Rahman Traders",
      message: ownMessage,
      external_id: `e2e-own-${id}`,
    });
    const otherTicket = await postIntake(request, {
      customer_phone: uniquePhone("+88019"),
      customer_name: `E2E Other Buyer ${id}`,
      message: otherMessage,
      external_id: `e2e-other-${id}`,
    });

    const loggedIn = await loginAs(page, "CUSTOMER");
    test.skip(!loggedIn, "No CUSTOMER credentials; seed the five role users.");

    await page.goto("/support/my/");
    await settle(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "My tickets", exact: true }),
    ).toBeVisible();

    // A ticket belonging to another customer is never in this queryset.
    await expect(page.getByText(otherMessage, { exact: true })).toHaveCount(0);

    // The customer's own ticket is there (search keeps it pagination-proof).
    await page.goto(`/support/my/?q=${encodeURIComponent(ownMessage)}`);
    await settle(page);
    await expect(
      page.getByRole("link", { name: ownMessage, exact: true }),
    ).toBeVisible();
    await expect(page.getByText(otherMessage, { exact: true })).toHaveCount(0);

    // Defence in depth: knowing the other ticket id is not authorisation.
    const forbidden = await page.goto(`/support/${otherTicket.ticket_id}/`);
    expect(forbidden?.status()).toBe(403);

    // Sanity: the created ids are distinct tickets (guards against bad dedupe).
    expect(otherTicket.ticket_id).not.toBe(ownTicket.ticket_id);
  });
});