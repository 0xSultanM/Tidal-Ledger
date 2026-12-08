import { expect, test, type Page } from "@playwright/test";

import { loginAs, settle } from "../helpers";

/**
 * WP-2.4 — ERP responsive sweep (02 §4.2 table→card, §5 mobile rules).
 *
 * For every W7 ERP screen this checks, at 375 / 768 / 1024 / 1280:
 *   - `documentElement.scrollWidth <= clientWidth + 1` (no horizontal scroll)
 * At 375 additionally:
 *   - every `.table` row computes to `display:block` (a card, not a row)
 *   - each visible row exposes ≤5 data fields (a placeholder "—" isn't data;
 *     the ledger's inflow/outflow pair always carries one dash and one amount)
 *   - nav / filter / button / form-control tap targets are ≥44px high
 */

const WIDTHS = [375, 768, 1024, 1280] as const;
const VIEWPORT_HEIGHT = 900;

type Target = { name: string; path: string };

async function ensureStockItem(page: Page): Promise<string> {
  await page.goto("/inventory/");
  await settle(page);

  const firstLink = page
    .locator("table.table tbody tr td.table__cell--primary a")
    .first();
  if ((await firstLink.count()) > 0) {
    const href = await firstLink.getAttribute("href");
    if (href) return href;
  }

  const stamp = Date.now();
  await page.goto("/inventory/new/");
  await settle(page);
  await page.locator('input[name="name"]').fill(`E2E Responsive ${stamp}`);
  await page.locator('input[name="sku"]').fill(`E2E-R-${stamp}`);
  await page.locator('input[name="quantity"]').fill("5");
  await page.locator('input[name="reorder_level"]').fill("2");
  await page.locator('input[name="location"]').fill("Dhaka Warehouse");
  await page.getByRole("button", { name: "Create product" }).click();
  await page.waitForURL(/\/inventory\/\d+\/$/);
  return new URL(page.url()).pathname;
}

async function ensureLedgerEntry(page: Page): Promise<void> {
  await page.goto("/finance/ledger/");
  await settle(page);
  if ((await page.locator("table.table tbody tr").count()) > 0) return;

  await page.goto("/finance/ledger/new/");
  await settle(page);
  await page.locator('select[name="type"]').selectOption("SALES_RECEIPT");
  await page.locator('input[name="amount"]').fill("1000.01");
  await page
    .locator('input[name="description"]')
    .fill(`E2E responsive ledger ${Date.now()}`);
  await page.getByRole("button", { name: "Post entry" }).click();
  await page.waitForURL(/\/finance\/ledger\/$/);
}

async function resolveTargets(page: Page): Promise<Target[]> {
  const detailPath = await ensureStockItem(page);
  await ensureLedgerEntry(page);

  return [
    { name: "stock list", path: "/inventory/" },
    { name: "new product form", path: "/inventory/new/" },
    { name: "stock detail", path: detailPath },
    { name: "stock report", path: "/inventory/report/" },
    { name: "general ledger", path: "/finance/ledger/" },
    { name: "new ledger entry", path: "/finance/ledger/new/" },
    { name: "budgets", path: "/finance/budgets/" },
    { name: "cash flow", path: "/finance/cashflow/" },
  ];
}

/** Elements the design system promises a ≥44px tap target for (02 §5). */
const TAP_SELECTOR = [
  ".bottom-nav__item",
  ".nav__item",
  ".topbar__menu",
  ".filters input",
  ".filters select",
  ".filters button",
  ".filters a",
  ".inv-filters input",
  ".inv-filters select",
  ".inv-filters button",
  ".finance-filter__control",
  ".chip",
  "a.btn",
  "button.btn",
  ".field__input",
  // WP-5.2 wrap: record links and sheet controls now carry min-height --tap.
  ".table td a",
  ".dash-card__link",
  ".dash-list a.dash-list__main",
  ".pipeline__card-title a",
  ".sc-link",
  ".inv-link",
  ".support-ticket-link",
  ".filters__toggle",
].join(",");

/** First visible match's href, or null when the page has no such record. */
async function firstHref(page: Page, selector: string): Promise<string | null> {
  const node = page.locator(selector).first();
  if ((await node.count()) === 0) return null;
  return (await node.getAttribute("href")) ?? null;
}

/**
 * CRM / analytics / reports screens swept at all four widths (WP-5.2 request
 * in planning/blockers-A.md). Dynamic ids are read from the seeded demo data
 * so the spec never hard-codes a row that a reseed would renumber.
 */
async function resolveStaffExtraTargets(page: Page): Promise<Target[]> {
  const targets: Target[] = [
    { name: "ticket inbox", path: "/support/" },
    { name: "customer directory", path: "/support/customers/" },
    { name: "support report", path: "/support/reports/" },
    { name: "marketing analytics", path: "/marketing/analytics/" },
    { name: "sales pipeline", path: "/sales/pipeline/" },
    { name: "loyal customers", path: "/sales/customers/loyal/" },
    { name: "campaign list", path: "/automation/campaigns/" },
    { name: "festival calendar", path: "/automation/festivals/" },
    { name: "job list", path: "/automation/jobs/" },
    { name: "send log", path: "/automation/log/" },
    { name: "automation rules", path: "/automation/rules/" },
    { name: "reports hub", path: "/reports/" },
    { name: "finance reports", path: "/finance/reports/" },
  ];

  await page.goto("/support/");
  await settle(page);
  const ticketHref = await firstHref(page, "a.support-ticket-link");
  if (ticketHref) targets.push({ name: "ticket thread", path: ticketHref });

  await page.goto("/sales/pipeline/");
  await settle(page);
  const opportunityHref = await firstHref(page, ".pipeline__card-title a");
  if (opportunityHref) {
    targets.push({ name: "opportunity detail", path: opportunityHref });
  }

  await page.goto("/finance/invoices/");
  await settle(page);
  const invoiceHref = await firstHref(page, "a.invoice-number");
  if (invoiceHref) {
    targets.push({
      name: "invoice print",
      path: `${invoiceHref.replace(/\/$/, "")}/print/`,
    });
  }

  return targets;
}

async function horizontalOverflow(page: Page): Promise<{
  scrollWidth: number;
  clientWidth: number;
  offenders: string[];
}> {
  return page.evaluate(() => {
    const doc = document.documentElement;
    const offenders: string[] = [];
    for (const el of Array.from(document.body.querySelectorAll("*"))) {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.right <= doc.clientWidth + 1) continue;
      const style = getComputedStyle(el);
      if (style.position === "fixed") continue;
      offenders.push(
        `${el.tagName.toLowerCase()}.${String(el.className)
          .split(/\s+/)
          .filter(Boolean)
          .slice(0, 3)
          .join(".")} right=${Math.round(rect.right)}`,
      );
      if (offenders.length === 5) break;
    }
    return {
      scrollWidth: doc.scrollWidth,
      clientWidth: doc.clientWidth,
      offenders,
    };
  });
}

/**
 * Rendered badge contract (WP-5.2 request): every `.badge` carries a dot and a
 * non-empty label, and its ink/background pair reaches AA contrast (≥4.5:1).
 */
async function badgeContractViolations(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const failures: string[] = [];

    const channel = (value: number) => {
      const c = value / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    };
    const luminance = (rgb: number[]) =>
      0.2126 * channel(rgb[0]) +
      0.7152 * channel(rgb[1]) +
      0.0722 * channel(rgb[2]);
    const parse = (text: string): number[] => {
      const parts = text.match(/[\d.]+/g);
      return parts ? parts.slice(0, 3).map(Number) : [0, 0, 0];
    };
    const contrast = (a: number[], b: number[]) => {
      const la = luminance(a);
      const lb = luminance(b);
      return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
    };

    const badges = Array.from(document.querySelectorAll(".badge")).filter(
      (el) => {
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      },
    );

    for (const badge of badges) {
      const label = badge.querySelector(".badge__label");
      const dot = badge.querySelector(".badge__dot");
      const text = (label?.textContent ?? "").trim();

      if (!dot) failures.push(`missing .badge__dot for “${text}”`);
      if (!text) failures.push("empty .badge__label");

      const style = getComputedStyle(badge);
      const fg = parse(style.color);
      let bg = parse(style.backgroundColor);

      // Transparent badge backgrounds inherit the surface behind them.
      if (style.backgroundColor === "rgba(0, 0, 0, 0)") {
        let node: Element | null = badge;
        while (node && node !== document.documentElement) {
          const candidate = getComputedStyle(node).backgroundColor;
          if (candidate !== "rgba(0, 0, 0, 0)" && candidate !== "transparent") {
            bg = parse(candidate);
            break;
          }
          node = node.parentElement;
        }
      }

      const ratio = contrast(fg, bg);
      if (ratio < 4.5) {
        failures.push(
          `low contrast ${ratio.toFixed(2)}:1 on “${text}” ` +
            `(${style.color} on ${style.backgroundColor})`,
        );
      }
    }

    return failures;
  });
}

test.describe("ERP responsive sweep", () => {
  test.beforeEach(async ({ page }) => {
    const loggedIn = await loginAs(page, "MANAGER");
    test.skip(!loggedIn, "No MANAGER credentials; seed the five role users.");
  });

  test("no horizontal scroll at 375 / 768 / 1024 / 1280", async ({ page }) => {
    const targets = [
      ...(await resolveTargets(page)),
      ...(await resolveStaffExtraTargets(page)),
    ];
    const findings: string[] = [];

    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: VIEWPORT_HEIGHT });

      for (const target of targets) {
        const response = await page.goto(target.path);
        expect(
          response?.status(),
          `${target.name} (${target.path}) should render at ${width}px`,
        ).toBe(200);
        await settle(page);

        const metrics = await horizontalOverflow(page);

        findings.push(
          `${width}px ${target.name}: ${metrics.scrollWidth}/${metrics.clientWidth}`,
        );
        expect(
          metrics.scrollWidth,
          `${target.name} overflows horizontally at ${width}px ` +
            `(scrollWidth ${metrics.scrollWidth} > clientWidth ${metrics.clientWidth})` +
            (metrics.offenders.length
              ? `; widest: ${metrics.offenders.join(", ")}`
              : ""),
        ).toBeLessThanOrEqual(metrics.clientWidth + 1);
      }
    }

    test.info().annotations.push({
      type: "scroll",
      description: findings.join(" · "),
    });
  });

  test("375px: tables reflow to cards with at most five data fields", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 375, height: VIEWPORT_HEIGHT });
    const targets = await resolveTargets(page);
    const swept: string[] = [];

    for (const target of targets) {
      await page.goto(target.path);
      await settle(page);

      const tables = page.locator("table.table");
      const tableCount = await tables.count();
      if (tableCount === 0) continue;

      for (let t = 0; t < tableCount; t += 1) {
        const table = tables.nth(t);
        const rows = table.locator("tbody tr");
        const rowCount = await rows.count();

        for (let r = 0; r < rowCount; r += 1) {
          const row = rows.nth(r);
          const layout = await row.evaluate((el) => {
            const cells = Array.from(el.querySelectorAll("td")).filter((td) => {
              const style = getComputedStyle(td);
              return style.display !== "none" && style.visibility !== "hidden";
            });
            const fields = cells.filter((td) => {
              const text = (td.textContent ?? "").trim();
              return text !== "" && text !== "—";
            });
            return {
              display: getComputedStyle(el).display,
              cells: cells.length,
              fields: fields.length,
              labels: cells.map((td) => td.getAttribute("data-label") ?? ""),
            };
          });

          expect(
            layout.display,
            `${target.name} row ${r + 1} should be a block card at 375px`,
          ).toBe("block");
          expect(
            layout.fields,
            `${target.name} row ${r + 1} exposes ${layout.fields} data fields ` +
              `(${layout.labels.join(", ")}); cards allow at most 5`,
          ).toBeLessThanOrEqual(5);
          expect(
            layout.cells,
            `${target.name} row ${r + 1} grew beyond the six-column design`,
          ).toBeLessThanOrEqual(6);
        }
        swept.push(`${target.name} table ${t + 1}: ${rowCount} rows`);
      }
    }

    // These three pages always have a table on this sweep.
    expect(swept.some((entry) => entry.startsWith("stock list"))).toBe(true);
    expect(swept.some((entry) => entry.startsWith("stock report"))).toBe(true);
    expect(swept.some((entry) => entry.startsWith("cash flow"))).toBe(true);

    test.info().annotations.push({ type: "cards", description: swept.join(" · ") });
  });

  test("375px: nav, filter and button tap targets are at least 44px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 375, height: VIEWPORT_HEIGHT });
    const targets = await resolveTargets(page);
    const measurements: string[] = [];

    for (const target of targets) {
      await page.goto(target.path);
      await settle(page);

      const targetsInPage = await page.evaluate((selector) => {
        const seen = new Set<Element>();
        for (const el of Array.from(document.querySelectorAll(selector))) seen.add(el);

        return Array.from(seen)
          .map((el) => {
            const rect = el.getBoundingClientRect();
            const style = getComputedStyle(el);
            if (
              style.display === "none" ||
              style.visibility === "hidden" ||
              rect.width === 0 ||
              rect.height === 0
            ) {
              return null;
            }
            return {
              kind: `${el.tagName.toLowerCase()}${el.className ? "." + String(el.className).split(/\s+/).filter(Boolean).slice(0, 2).join(".") : ""}`,
              height: Math.round(rect.height * 100) / 100,
              width: Math.round(rect.width * 100) / 100,
            };
          })
          .filter((item): item is { kind: string; height: number; width: number } => item !== null);
      }, TAP_SELECTOR);

      expect(targetsInPage.length, `${target.name} should expose tap targets`).toBeGreaterThan(0);

      const short = targetsInPage.filter((item) => item.height < 44);
      expect(
        short,
        `${target.name}: tap targets under 44px high — ` +
          short.map((item) => `${item.kind} ${item.height}px`).join(", "),
      ).toEqual([]);

      const min = Math.min(...targetsInPage.map((item) => item.height));
      measurements.push(`${target.name}: ${min}px min (${targetsInPage.length} targets)`);
    }

    test.info().annotations.push({
      type: "tap-targets",
      description: measurements.join(" · "),
    });
  });

  test("filters open in a mobile bottom sheet and close again", async ({
    page,
  }, testInfo) => {
    await page.goto("/inventory/");
    await settle(page);

    const toggle = page.locator(".filters__toggle");
    if (testInfo.project.name !== "mobile") {
      // ≥768px the chips are inline and the trigger is deliberately absent.
      await expect(toggle).toBeHidden();
      return;
    }

    await page.setViewportSize({ width: 375, height: VIEWPORT_HEIGHT });
    await expect(toggle).toBeVisible();
    await toggle.click();

    const panel = page.locator("#filters-panel");
    await expect(panel).toBeVisible();
    expect(
      await panel.evaluate((el) => el.matches(":popover-open")),
      "the filters panel should be an open popover",
    ).toBe(true);

    const chips = panel.locator(".chip");
    await expect(chips.first()).toBeVisible();
    const chipHeights = await chips.evaluateAll((els) =>
      els.map((el) => el.getBoundingClientRect().height),
    );
    expect(
      Math.min(...chipHeights),
      "sheet chips must stay ≥44px tall",
    ).toBeGreaterThanOrEqual(44);

    await panel.locator(".filters__close").click();
    await expect(panel).toBeHidden();

    // Light dismiss: Esc closes the sheet too.
    await toggle.click();
    await expect(panel).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
  });

  test("rendered badges keep a dot, a text label and AA contrast", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 375, height: VIEWPORT_HEIGHT });

    const targets: Target[] = [
      { name: "ticket inbox", path: "/support/" },
      { name: "stock list", path: "/inventory/" },
    ];

    await page.goto("/support/");
    await settle(page);
    const ticketHref = await firstHref(page, "a.support-ticket-link");
    if (ticketHref) targets.push({ name: "ticket thread", path: ticketHref });

    let checked = 0;
    for (const target of targets) {
      await page.goto(target.path);
      await settle(page);
      const violations = await badgeContractViolations(page);
      expect(
        violations,
        `${target.name} badge contract: ${violations.join("; ")}`,
      ).toEqual([]);
      checked += await page.locator(".badge").count();
      expect(
        await page.locator(".badge").count(),
        `${target.name} should render at least one badge`,
      ).toBeGreaterThan(0);
    }

    test.info().annotations.push({
      type: "badges",
      description: `${checked} rendered badges on ${targets.length} screens`,
    });
  });
});

/**
 * Portal screens need their own context: `loginAs` cannot swap a live MANAGER
 * session for a CUSTOMER one inside the same browser context.
 */
test.describe("Customer portal responsive sweep", () => {
  test("no horizontal scroll at 375 / 768 / 1024 / 1280", async ({ page }) => {
    const loggedIn = await loginAs(page, "CUSTOMER");
    test.skip(!loggedIn, "No CUSTOMER credentials; seed the five role users.");

    await page.goto("/c/");
    await settle(page);
    const portalTicketHref = await firstHref(page, 'a[href^="/c/tickets/"]');

    const targets: Target[] = [
      { name: "portal home", path: "/c/" },
      { name: "portal offers", path: "/c/offers/" },
    ];
    if (portalTicketHref) {
      targets.push({ name: "portal ticket", path: portalTicketHref });
    }

    const findings: string[] = [];
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: VIEWPORT_HEIGHT });

      for (const target of targets) {
        const response = await page.goto(target.path);
        expect(
          response?.status(),
          `${target.name} (${target.path}) should render at ${width}px`,
        ).toBe(200);
        await settle(page);

        const metrics = await horizontalOverflow(page);
        findings.push(
          `${width}px ${target.name}: ${metrics.scrollWidth}/${metrics.clientWidth}`,
        );
        expect(
          metrics.scrollWidth,
          `${target.name} overflows horizontally at ${width}px ` +
            `(scrollWidth ${metrics.scrollWidth} > clientWidth ${metrics.clientWidth})` +
            (metrics.offenders.length
              ? `; widest: ${metrics.offenders.join(", ")}`
              : ""),
        ).toBeLessThanOrEqual(metrics.clientWidth + 1);
      }
    }

    test.info().annotations.push({
      type: "portal-scroll",
      description: findings.join(" · "),
    });
  });
});