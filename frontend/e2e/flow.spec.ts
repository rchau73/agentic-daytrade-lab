// Times & Trades and the DOM (#29), against the fake `/ws/flow` of fixtures.ts.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { book, envelope, fakeServer, MID, print } from "./fixtures";

async function box(page: Page, id: string) {
  return page.getByTestId(id).evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height };
  });
}

async function open(page: Page, width: number, height = 1000): Promise<WebSocketRoute[]> {
  await page.setViewportSize({ width, height });
  const flow: WebSocketRoute[] = [];
  await fakeServer(page, flow);
  await page.goto("/");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  return flow;
}

test("Scenario: the tape is live", async ({ page }) => {
  const flow = await open(page, 1600);
  // When a trade prints on Deribit (the server relays it)
  const sentAt = Date.now();
  flow.at(-1)!.send(envelope("trade", { trades: [print("live-1", 12.34, "sell")] }));
  // Then it is at the top of the tape within 1 second
  const top = page.getByTestId("tape-big").locator("tbody tr").first();
  await expect(top).toContainText("12.34", { timeout: 1000 });
  await expect(top).toContainText("▼ Sell");
  expect(Date.now() - sentAt).toBeLessThan(1000);
  await expect(page.getByTestId("tape-small").locator("tbody tr").first()).toContainText("12.34");
});

test("Scenario: the big-player tape", async ({ page }) => {
  // Given trades of 0.4, 2.0 and 7.5 BTC (the fake server's welcome)
  await open(page, 1600);
  // Then the >= 5 BTC tape shows only the 7.5 BTC trade and the >= 1 BTC tape shows 2.0 and 7.5
  const big = page.getByTestId("tape-big").locator("tbody tr");
  await expect(big).toHaveCount(1);
  await expect(big.first()).toContainText("7.50");
  const one = page.getByTestId("tape-small").locator("tbody tr td:nth-child(3)");
  await expect(one).toHaveText(["7.50", "2.00"]);
});

test("Scenario: liquidity pulled is visible", async ({ page }) => {
  const flow = await open(page, 1600);
  flow.at(-1)!.send(envelope("book", book(20, { asks: [[MID, 50], [MID + 1, 3]] })));
  const best = page.locator(`[data-testid="book-ask-row"][data-price="${MID}"]`);
  await expect(best).toContainText("50.00");
  // When 50 resting at the best ask disappear without a trade (the server flags it pulled)
  flow.at(-1)!.send(
    envelope("book", { ...book(0), snapshot: false, asks: [[MID, 0]], pulled: [[MID, 50]] }),
  );
  // Then that level flashes as pulled, and the flag goes after a second
  await expect(best.getByTestId("book-flag")).toHaveText("⚑ pulled");
  flow.at(-1)!.send(
    JSON.stringify({ ...JSON.parse(envelope("book", { ...book(0), snapshot: false })), ts: "2026-12-18T14:00:02.000Z" }),
  );
  await expect(best).toHaveCount(0);
});

test("Scenario: phone layout", async ({ page }) => {
  // Given a 390 px wide viewport
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page);
  await page.goto("/");
  // Then the tape and the DOM sit below the chart as tabs
  const thirty = await box(page, "chart-30s");
  const aggression = await box(page, "aggression");
  expect(aggression.y).toBeGreaterThanOrEqual(thirty.y + thirty.height);
  const big = page.getByRole("tab", { name: "≥ 5 BTC" });
  await expect(big).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  await expect(page.getByTestId("dom")).toHaveCount(0);
  const tabs = page.getByRole("tab");
  for (const tab of await tabs.all()) expect((await tab.boundingBox())!.height).toBeGreaterThanOrEqual(44);

  await page.getByRole("tab", { name: "≥ 1 BTC" }).click();
  await expect(page.getByTestId("tape-small").locator("tbody tr")).toHaveCount(2);
  await expect(page.getByTestId("tape-big")).toHaveCount(0);

  await page.getByRole("tab", { name: "Book" }).click();
  await expect(page.getByRole("tab", { name: "Book" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("book-ask-row")).toHaveCount(14);
  await expect(page.getByTestId("book-bid-row")).toHaveCount(14);
  const dom = await box(page, "dom");
  expect(dom.y).toBeGreaterThan(thirty.y + thirty.height);
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});

test("desktop: the DOM is a full-height right column, grouped by 1 to 1000", async ({ page }) => {
  await open(page, 1600);
  const dom = await box(page, "dom");
  const top = await box(page, "stream-state");
  const five = await box(page, "chart-5m");
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  // right of the charts and the flow column, from the top of the page to the bottom
  expect(dom.x).toBeGreaterThan(five.x + five.width);
  expect(dom.x + dom.width).toBeGreaterThan(1600 - 20);
  expect(dom.y).toBeLessThanOrEqual(top.y);
  expect(dom.y + dom.height).toBeGreaterThan(height - 20);
  await expect(page.getByTestId("book-ask-row")).toHaveCount(20);
  await expect(page.getByTestId("book-bid-row")).toHaveCount(20);
  // the middle column sits between them
  const tape = await box(page, "tape-big");
  expect(tape.x).toBeGreaterThan(five.x + five.width);
  expect(tape.x + tape.width).toBeLessThanOrEqual(dom.x);

  const one = page.getByRole("button", { name: "1", exact: true });
  await expect(one).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "10", exact: true }).click();
  await expect(page.getByRole("button", { name: "10", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(one).toHaveAttribute("aria-pressed", "false");
  // 40 bids 0.5 apart under 98,620: buckets 98,610 and 98,600
  await expect(page.getByTestId("book-bid-row")).toHaveCount(2);
  await expect(page.getByTestId("book-bid-row").first()).toContainText("98,610");
  await page.getByRole("button", { name: "0.1", exact: true }).click();
  await expect(page.getByTestId("below-tick")).toContainText("Below the tick size (0.5)");
  await expect(page.getByTestId("book-bid-row")).toHaveCount(20);
});

// --- #102: owner-set size filters, the feed's kind, green and red rows ------------------------

test("Scenario: the owner lowers the big-player filter", async ({ page }) => {
  // Given the big-player tape at 5 BTC
  await open(page, 1600);
  const big = page.getByTestId("tape-big");
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 5 BTC");
  await expect(big.locator("tbody tr")).toHaveCount(1);
  // When the owner picks 2 BTC
  await page.getByTestId("tape-big-filter").selectOption("2");
  // Then trades of 2 BTC or more show, the title reads "Big players ≥ 2 BTC"
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 2 BTC");
  await expect(big.locator("tbody tr td:nth-child(3)")).toHaveText(["7.50", "2.00"]);
  await expect(page.getByTestId("tape-big-summary")).toContainText("Last 5 min ≥ 2 BTC: 2 prints");
  // the aggression bar follows the lower threshold (1 BTC, the other tape)
  await expect(page.getByTestId("aggression")).toContainText("Aggression ≥ 1 BTC");
  // and the choice survives a reload
  await page.reload();
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 2 BTC");
  await expect(page.getByTestId("tape-big-filter")).toHaveValue("2");
  await expect(big.locator("tbody tr")).toHaveCount(2);
});

test("a custom filter from 0.01 to 1000 BTC, and the aggression bar on the lower one", async ({ page }) => {
  await open(page, 1600);
  await page.getByTestId("tape-small-filter").selectOption("custom");
  const custom = page.getByTestId("tape-small-custom");
  await custom.fill("0.001");
  await expect(page.getByRole("button", { name: "Set" })).toBeDisabled();
  await custom.fill("0.3");
  await custom.press("Enter");
  await expect(page.getByTestId("tape-small-title")).toHaveText("Times & Trades ≥ 0.3 BTC");
  await expect(page.getByTestId("tape-small").locator("tbody tr")).toHaveCount(3);
  await expect(page.getByTestId("aggression")).toContainText("Aggression ≥ 0.3 BTC");
  await page.reload();
  await expect(page.getByTestId("tape-small-title")).toHaveText("Times & Trades ≥ 0.3 BTC");
});

test("Scenario: the flow's direction at a glance", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given 3 buys then 2 sells above the threshold (5 BTC)
  flow.at(-1)!.send(
    envelope("trade", {
      trades: [
        print("b1", 5, "buy"),
        print("b2", 8, "buy"),
        print("b3", 100, "buy"),
        print("s1", 6, "sell"),
        print("s2", 60, "sell"),
      ],
    }),
  );
  const rows = page.getByTestId("tape-big").locator("tbody tr");
  await expect(rows).toHaveCount(6); // and the welcome's 7.5 BTC buy
  // Then the buy rows have green backgrounds, the sell rows red, each with its text
  for (const row of await rows.all()) {
    const side = await row.getAttribute("data-side");
    const bg = await row.evaluate((el) => getComputedStyle(el).backgroundColor);
    if (side === "buy") {
      expect(bg).toMatch(/^rgba\(38, 166, 154, /);
      await expect(row).toContainText("▲ Buy");
    } else {
      expect(bg).toMatch(/^rgba\(239, 83, 80, /);
      await expect(row).toContainText("▼ Sell");
    }
  }
  const sides = await rows.evaluateAll((els) => els.map((el) => el.getAttribute("data-side")));
  expect(sides.filter((s) => s === "buy")).toHaveLength(4);
  expect(sides.filter((s) => s === "sell")).toHaveLength(2);
  // the alpha grows with size: 12 % at the threshold, 40 % from 20 x it
  const alpha = async (id: string) => {
    const row = rows.filter({ has: page.locator("td", { hasText: id }) });
    return row.evaluate((el) => Number(getComputedStyle(el).backgroundColor.split(",")[3]!.replace(")", "")));
  };
  expect(await alpha("5.00")).toBeCloseTo(0.12, 2);
  expect(await alpha("100.00")).toBeCloseTo(0.4, 2);
});

test("Scenario: no key", async ({ page }) => {
  // Given no read-only key (the server says the flow is on the 100 ms channels)
  await open(page, 1600);
  // Then the data-age card says "flow: 100 ms"
  await expect(page.getByTestId("flow-feed")).toHaveText("flow: 100 ms");
});
