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
  await expect(page.getByTestId("tape-5")).toContainText("7.50");
  return flow;
}

test("Scenario: the tape is live", async ({ page }) => {
  const flow = await open(page, 1600);
  // When a trade prints on Deribit (the server relays it)
  const sentAt = Date.now();
  flow.at(-1)!.send(envelope("trade", { trades: [print("live-1", 12.34, "sell")] }));
  // Then it is at the top of the tape within 1 second
  const top = page.getByTestId("tape-5").locator("tbody tr").first();
  await expect(top).toContainText("12.34", { timeout: 1000 });
  await expect(top).toContainText("▼ Sell");
  expect(Date.now() - sentAt).toBeLessThan(1000);
  await expect(page.getByTestId("tape-1").locator("tbody tr").first()).toContainText("12.34");
});

test("Scenario: the big-player tape", async ({ page }) => {
  // Given trades of 0.4, 2.0 and 7.5 BTC (the fake server's welcome)
  await open(page, 1600);
  // Then the >= 5 BTC tape shows only the 7.5 BTC trade and the >= 1 BTC tape shows 2.0 and 7.5
  const big = page.getByTestId("tape-5").locator("tbody tr");
  await expect(big).toHaveCount(1);
  await expect(big.first()).toContainText("7.50");
  const one = page.getByTestId("tape-1").locator("tbody tr td:nth-child(3)");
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
  await expect(page.getByTestId("tape-5")).toContainText("7.50");
  await expect(page.getByTestId("dom")).toHaveCount(0);
  const tabs = page.getByRole("tab");
  for (const tab of await tabs.all()) expect((await tab.boundingBox())!.height).toBeGreaterThanOrEqual(44);

  await page.getByRole("tab", { name: "≥ 1 BTC" }).click();
  await expect(page.getByTestId("tape-1").locator("tbody tr")).toHaveCount(2);
  await expect(page.getByTestId("tape-5")).toHaveCount(0);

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
  const tape = await box(page, "tape-5");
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
