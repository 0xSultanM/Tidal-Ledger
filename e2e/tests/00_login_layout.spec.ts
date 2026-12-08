import { expect, test, type Page } from "@playwright/test";

/**
 * Regression guard for the login split screen (static/css/apps/auth.css).
 *
 * Desktop (≥1024px): 50 / 50 columns, each exactly the viewport height, the
 * "Tidal Ledger" plate covering the whole left half. Mobile (<1024px): a
 * 168px-tall plate strip above the form. No horizontal scrolling anywhere.
 *
 * Viewports are set per test so the suite does not depend on the configured
 * Playwright projects.
 */

const DESKTOP_CASES = [
  { width: 1920, height: 1080 },
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
] as const;

const MOBILE_CASE = { width: 390, height: 844 } as const;

async function openLogin(
  page: Page,
  viewport: { width: number; height: number },
): Promise<void> {
  await page.setViewportSize(viewport);
  await page.goto("/login/");

  const image = page.locator(".auth-aside img");
  await expect(image).toBeAttached();
  // Wait for the plate itself to decode; object-fit geometry is meaningless
  // before the resource has a natural size.
  await expect
    .poll(() => image.evaluate((img: HTMLImageElement) => img.naturalWidth), {
      message: "login plate image should load",
    })
    .toBeGreaterThan(0);

  await expect(page.locator(".auth-card")).toBeVisible();
}

async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const scroll = await page.evaluate(() => ({
    docScroll: document.documentElement.scrollWidth,
    docClient: document.documentElement.clientWidth,
    bodyScroll: document.body.scrollWidth,
  }));
  expect(scroll.docScroll, "document scrollWidth").toBeLessThanOrEqual(
    scroll.docClient + 1,
  );
  expect(scroll.bodyScroll, "body scrollWidth").toBeLessThanOrEqual(
    scroll.docClient + 1,
  );
}

test.describe("login layout — split screen", () => {
  for (const viewport of DESKTOP_CASES) {
    test(`${viewport.width}×${viewport.height}: plate fills the left half`, async ({
      page,
    }) => {
      await openLogin(page, viewport);

      const aside = await page.locator(".auth-aside").boundingBox();
      expect(aside, "aside bounding box").not.toBeNull();

      // Left half, full viewport height.
      expect(Math.abs(aside!.x)).toBeLessThanOrEqual(1);
      expect(Math.abs(aside!.width - viewport.width / 2)).toBeLessThanOrEqual(2);
      expect(Math.abs(aside!.height - viewport.height)).toBeLessThanOrEqual(1);

      // The plate is absolutely positioned and covers the aside edge-to-edge.
      const image = page.locator(".auth-aside img");
      const imageBox = await image.boundingBox();
      expect(imageBox, "image bounding box").not.toBeNull();
      expect(Math.abs(imageBox!.x - aside!.x)).toBeLessThanOrEqual(1);
      expect(Math.abs(imageBox!.y - aside!.y)).toBeLessThanOrEqual(1);
      expect(Math.abs(imageBox!.width - aside!.width)).toBeLessThanOrEqual(1);
      expect(Math.abs(imageBox!.height - aside!.height)).toBeLessThanOrEqual(1);
      await expect(image).toHaveCSS("object-fit", "cover");

      // The card sits in the right-hand column, vertically centred, ≤420px.
      const card = await page.locator(".auth-card").boundingBox();
      expect(card, "auth card bounding box").not.toBeNull();
      expect(card!.x).toBeGreaterThanOrEqual(viewport.width / 2);
      expect(card!.width).toBeLessThanOrEqual(421);
      const cardCentre = card!.y + card!.height / 2;
      expect(
        Math.abs(cardCentre - viewport.height / 2),
        "form column should be vertically centred",
      ).toBeLessThanOrEqual(30);

      await expectNoHorizontalScroll(page);
    });
  }

  test(`${MOBILE_CASE.width}×${MOBILE_CASE.height}: 168px strip above the form`, async ({
    page,
  }) => {
    await openLogin(page, MOBILE_CASE);

    const aside = await page.locator(".auth-aside").boundingBox();
    expect(aside, "aside bounding box").not.toBeNull();
    expect(Math.abs(aside!.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(aside!.width - MOBILE_CASE.width)).toBeLessThanOrEqual(1);
    expect(Math.abs(aside!.height - 168)).toBeLessThanOrEqual(1);

    await expect(page.locator(".auth-aside img")).toHaveCSS("object-fit", "cover");

    // Single column: the form follows the strip and is visible without
    // horizontal scrolling.
    const card = await page.locator(".auth-card").boundingBox();
    expect(card, "auth card bounding box").not.toBeNull();
    expect(card!.y).toBeGreaterThanOrEqual(168);
    await expect(page.locator('input[name="email"]')).toBeVisible();
    await expect(page.locator('input[name="password"]')).toBeVisible();
    await expect(page.locator('form button[type="submit"]')).toBeVisible();

    await expectNoHorizontalScroll(page);
  });
});