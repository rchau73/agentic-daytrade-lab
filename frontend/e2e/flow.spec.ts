// Times & Trades and the DOM (#29, #102, #113), against the fake `/ws/flow` of fixtures.ts.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { book, envelope, fakeServer, MID, NOW, print } from "./fixtures";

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

/** The thresholds of #29 and #102 (5 and 1 BTC), which the older scenarios are written for. */
async function oldFilters(page: Page) {
  await page.getByTestId("tape-big-filter").selectOption("5");
  await page.getByTestId("tape-small-filter").selectOption("1");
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
  await oldFilters(page);
  // Then the >= 5 BTC tape shows only the 7.5 BTC trade and the >= 1 BTC tape shows 2.0 and 7.5
  const big = page.getByTestId("tape-big").locator("tbody tr");
  await expect(big).toHaveCount(1);
  await expect(big.first()).toContainText("7.50");
  // the BTC column, after the S column (#182) and Time and Price
  const one = page.getByTestId("tape-small").locator("tbody tr td:nth-child(4)");
  await expect(one).toHaveText(["7.50", "2.00"]);
});

test("Scenario: liquidity pulled is visible", async ({ page }) => {
  const flow = await open(page, 1600);
  flow.at(-1)!.send(envelope("book", book(20, { asks: [[MID, 50], [MID + 1, 3]] })));
  const best = page.locator(`[data-testid="ladder-row"][data-price="${MID}"]`);
  await expect(best.getByTestId("ladder-ask")).toHaveText("50.0"); // #348: one decimal
  // When 50 resting at the best ask disappear without a trade (the server flags it pulled)
  flow.at(-1)!.send(
    envelope("book", { ...book(0), snapshot: false, asks: [[MID, 0]], pulled: [[MID, 50]] }),
  );
  // Then that level flashes as pulled (#182: in the Shadow lane, 3 s, then a 2 s fade), and the
  // flag goes after 5 s of the server's clock
  await expect(best.getByTestId("book-flag")).toHaveText("⚑ pulled");
  flow.at(-1)!.send(
    JSON.stringify({ ...JSON.parse(envelope("book", { ...book(0), snapshot: false })), ts: "2026-12-18T14:00:05.000Z" }),
  );
  await expect(best.getByTestId("book-flag")).toHaveCount(0);
  await expect(best.getByTestId("ladder-ask")).toHaveText("");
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
  const big = page.getByRole("tab", { name: "≥ 1 BTC" });
  await expect(big).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  await expect(page.getByTestId("tape-big").locator("tbody tr")).toHaveCount(2);
  await expect(page.getByTestId("dom")).toHaveCount(0);
  const tabs = page.getByRole("tab");
  for (const tab of await tabs.all()) expect((await tab.boundingBox())!.height).toBeGreaterThanOrEqual(44);

  await page.getByRole("tab", { name: "≥ 0.1 BTC" }).click();
  await expect(page.getByTestId("tape-small").locator("tbody tr")).toHaveCount(3);
  await expect(page.getByTestId("tape-big")).toHaveCount(0);

  await page.getByRole("tab", { name: "Book" }).click();
  await expect(page.getByRole("tab", { name: "Book" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("ladder-row")).toHaveCount(28);
  const dom = await box(page, "dom");
  expect(dom.y).toBeGreaterThan(thirty.y + thirty.height);
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});

test("desktop: the DOM is a full-height right column, grouped by 1 to 1000, 5 by default", async ({ page }) => {
  await open(page, 1600);
  const dom = await box(page, "dom");
  const five = await box(page, "chart-5m");
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  // right of the charts and the flow column, from the top of the panels to the bottom (#156: the
  // top bar spans the page above the panels)
  expect(dom.x).toBeGreaterThan(five.x + five.width);
  expect(dom.x + dom.width).toBeGreaterThan(1600 - 20);
  expect(dom.y).toBeLessThanOrEqual(five.y);
  expect(dom.y + dom.height).toBeGreaterThan(height - 20);
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
  // the middle column sits between them
  const tape = await box(page, "tape-big");
  expect(tape.x).toBeGreaterThan(five.x + five.width);
  expect(tape.x + tape.width).toBeLessThanOrEqual(dom.x);

  // #348: the columns are Bid | Price | Ask | the memory mark, and 5 USD is the default group
  await expect(page.getByTestId("ladder").locator("thead th")).toHaveText(["Bid", "Price", "Ask", "Level memory", /Shadow/]);
  const fiveUsd = page.getByRole("button", { name: "5", exact: true });
  await expect(fiveUsd).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "10", exact: true }).click();
  await expect(page.getByRole("button", { name: "10", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(fiveUsd).toHaveAttribute("aria-pressed", "false");
  // 40 bids 0.5 apart under 98,620: buckets 98,610 and 98,600, on a ladder of 10 USD rows
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
  const bids = page.getByTestId("ladder-bid").filter({ hasText: /\d/ });
  await expect(bids).toHaveCount(2);
  await expect(page.locator('[data-testid="ladder-row"][data-price="98610"]')).toContainText("98,610");
  await page.getByRole("button", { name: "0.1", exact: true }).click();
  await expect(page.getByTestId("below-tick")).toContainText("Below the tick size (0.5)");
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
});

// --- #102: owner-set size filters, the feed's kind, green and red rows ------------------------

test("Scenario: the owner lowers the big-player filter", async ({ page }) => {
  // Given the big-player tape at 5 BTC
  await open(page, 1600);
  await page.getByTestId("tape-big-filter").selectOption("5");
  const big = page.getByTestId("tape-big");
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 5 BTC");
  await expect(big.locator("tbody tr")).toHaveCount(1);
  // When the owner picks 2 BTC
  await page.getByTestId("tape-big-filter").selectOption("2");
  // Then trades of 2 BTC or more show, the title reads "Big players ≥ 2 BTC"
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 2 BTC");
  await expect(big.locator("tbody tr td:nth-child(4)")).toHaveText(["7.50", "2.00"]);
  await expect(page.getByTestId("tape-big-summary")).toContainText("Last 5 min ≥ 2 BTC: 2 prints");
  // the aggression meter follows the lower threshold (0.1 BTC, the other tape)
  await expect(page.getByTestId("aggression")).toContainText("Aggression ≥ 0.1 BTC");
  // and the choice survives a reload
  await page.reload();
  await expect(page.getByTestId("tape-big-title")).toHaveText("Big players ≥ 2 BTC");
  await expect(page.getByTestId("tape-big-filter")).toHaveValue("2");
  await expect(big.locator("tbody tr")).toHaveCount(2);
});

test("a custom filter from 0.01 to 1000 BTC, and the aggression meter on the lower one", async ({ page }) => {
  await open(page, 1600);
  await page.getByTestId("tape-small-filter").selectOption("custom");
  const custom = page.getByTestId("tape-small-custom");
  await custom.fill("0.001");
  await expect(page.getByRole("button", { name: "Set", exact: true })).toBeDisabled();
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
  await page.getByTestId("tape-big-filter").selectOption("5");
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

// --- #113: aggregated prints, tapes sized in rows, the meter, the ladder ----------------------

test("the tapes show at least 15 and 30 rows, at a height that does not shrink or grow", async ({ page }) => {
  const flow = await open(page, 1600);
  const big = page.getByTestId("tape-big");
  await expect(big.locator("tbody tr")).toHaveCount(2); // 7.5 and 2.0 at the new 1 BTC default
  const rowHeight = await big.locator("tbody tr").first().evaluate((el) => el.getBoundingClientRect().height);
  const height = (id: string) => page.getByTestId(id).evaluate((el) => el.clientHeight);
  const bigBox = await height("tape-big-box");
  const smallBox = await height("tape-small-box");
  // a header row and 15 (30) rows
  expect(bigBox).toBeGreaterThanOrEqual(16 * rowHeight);
  expect(bigBox).toBeLessThan(17 * rowHeight);
  expect(smallBox).toBeGreaterThanOrEqual(31 * rowHeight);
  expect(smallBox).toBeLessThan(32 * rowHeight);
  // Many more prints: the boxes keep their height and scroll
  flow.at(-1)!.send(envelope("trade", { trades: Array.from({ length: 40 }, (_, i) => print(`m${i}`, 2 + i)) }));
  await expect(big.locator("tbody tr")).toHaveCount(42);
  expect(await height("tape-big-box")).toBe(bigBox);
  expect(await height("tape-small-box")).toBe(smallBox);
});

test("Scenario: one sweep is one print, and aggregation can be turned off", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given 7 buy fills at the same millisecond, 0.3 BTC in total, from 44,250.0 to 44,253.5
  const at = NOW * 1000 - 10_000;
  const prices = [44_250.0, 44_250.5, 44_251.0, 44_251.5, 44_252.0, 44_253.0, 44_253.5];
  const sizes = [0.03, 0.05, 0.04, 0.06, 0.04, 0.05, 0.03];
  flow.at(-1)!.send(
    envelope("trade", { trades: prices.map((p, i) => print(`f${i}`, sizes[i]!, "buy", p, at)) }),
  );
  // Then the tape shows one buy row of 0.3 BTC, 44,250.0→44,253.5, ×7
  const top = page.getByTestId("tape-small").locator("tbody tr").first();
  await expect(top).toContainText("44,250.0→44,253.5");
  await expect(top.locator("td").nth(3)).toHaveText("0.30"); // BTC, after the S column (#182)
  await expect(top).toContainText("▲ Buy×7");
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "true");
  // With aggregation off, each fill is a row, filtered by its own size (>= 0.1 BTC: none)
  await page.getByTestId("aggregate-switch").click();
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "false");
  await page.getByTestId("tape-small-filter").selectOption("0.05");
  await expect(page.getByTestId("tape-small").locator("tbody tr").filter({ hasText: "44,25" })).toHaveCount(3);
  await page.reload();
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "false");
});

test("the aggression meter: decayed buy and sell, the net's speed, the day's delta, the half-life", async ({ page }) => {
  await open(page, 1600);
  const meter = page.getByTestId("aggression");
  await expect(meter).toContainText("Aggression ≥ 0.1 BTC");
  await expect(page.getByTestId("aggression-meter")).toBeVisible();
  // 7.9 BTC of buys and 2 of sells, 30 s old at a 15 s half-life: a quarter of each
  await expect(page.getByTestId("aggression-buy")).toHaveText("▲ Buy 1.98 BTC");
  await expect(page.getByTestId("aggression-sell")).toHaveText("▼ Sell 0.50 BTC");
  await expect(page.getByTestId("aggression-net")).toContainText("Net +1.48 BTC ▲");
  await expect(page.getByTestId("aggression-net")).toContainText("BTC/s");
  // the server's day so far, at the 0.1 BTC filter
  await expect(page.getByTestId("aggression-day")).toHaveText("Since 21:00 BRT (00:00 UTC): net +5.90 BTC");
  const sixty = page.getByRole("button", { name: "Half-life 60 s" });
  await sixty.click();
  await expect(sixty).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(page.getByRole("button", { name: "Half-life 60 s" })).toHaveAttribute("aria-pressed", "true");
});

test("a new row flashes, except under reduced motion", async ({ page }) => {
  const flow = await open(page, 1600);
  const top = page.getByTestId("tape-big").locator("tbody tr").first();
  // the welcome's 30 s old prints do not flash
  await expect(top).not.toHaveClass(/row-flash/);
  flow.at(-1)!.send(envelope("trade", { trades: [print("new-1", 3, "buy", MID, NOW * 1000 - 200)] }));
  await expect(top).toContainText("3.00");
  await expect(top).toHaveClass(/row-flash/);
  await page.emulateMedia({ reducedMotion: "reduce" });
  flow.at(-1)!.send(envelope("trade", { trades: [print("new-2", 4, "buy", MID, NOW * 1000 - 100)] }));
  await expect(top).toContainText("4.00");
  await expect(top).not.toHaveClass(/row-flash/);
});

test("Scenario: the ladder recenters near the edge", async ({ page }) => {
  const flow = await open(page, 1600);
  await page.getByRole("button", { name: "1", exact: true }).click(); // the scenario's 1 USD rows
  const rows = page.getByTestId("ladder-row");
  await expect(rows).toHaveCount(40);
  const top = () => rows.first().getAttribute("data-price");
  const lastIndex = () =>
    rows.evaluateAll((els) => els.findIndex((el) => el.getAttribute("data-last") === "true"));
  // centred on the last price (98,620): 98,640 at the top
  await expect.poll(top).toBe("98640");
  expect(await lastIndex()).toBe(20);
  // Given a ladder of 40 rows and the price 6 rows from the top: it recenters on the price
  flow.at(-1)!.send(envelope("trade", { trades: [print("up", 0.5, "buy", 98_634)] }));
  await expect.poll(top).toBe("98654");
  expect(await lastIndex()).toBe(20);
  // And it does not recenter while the price stays in the middle 60 %
  flow.at(-1)!.send(envelope("trade", { trades: [print("mid", 0.2, "sell", 98_630)] }));
  await expect.poll(lastIndex).toBe(24);
  expect(await top()).toBe("98654");
  // ⟳ Center forces it
  await page.getByTestId("ladder-center").click();
  await expect.poll(top).toBe("98650");
  // With auto-center off, the price may reach the edge
  await page.getByTestId("ladder-auto").click();
  await expect(page.getByTestId("ladder-auto")).toHaveAttribute("aria-pressed", "false");
  flow.at(-1)!.send(envelope("trade", { trades: [print("edge", 0.2, "buy", 98_648)] }));
  await expect.poll(lastIndex).toBe(2);
  expect(await top()).toBe("98650");
});
