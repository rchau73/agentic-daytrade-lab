import { expect, test, type Page } from "@playwright/test";
import { bar, envelope, fakeServer, freshness, NOW } from "./fixtures";

const FORMING_5M = Math.floor(NOW / 300) * 300;

/** A test id's box in page coordinates (bounding boxes move when the page scrolls). */
async function box(page: Page, id: string) {
  return page.getByTestId(id).evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height };
  });
}

test("Scenario: live candles", async ({ page }) => {
  // Given the page is open
  const sockets = await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("close-5m")).toHaveText("98,561.0"); // the history's last
  await expect(page.getByTestId("stream-state")).toContainText("Live");
  // When a trade arrives on Deribit (the server sends the forming candle)
  const sentAt = Date.now();
  sockets.at(-1)!.send(envelope("candle", bar("5m", FORMING_5M, 98_712.5, false).candle));
  // Then the forming 5-minute candle updates within 1 second without a page reload
  await expect(page.getByTestId("close-5m")).toHaveText("98,712.5", { timeout: 1000 });
  expect(Date.now() - sentAt).toBeLessThan(1000);
  expect(sockets).toHaveLength(1);
});

test("Scenario: mobile", async ({ page }) => {
  // Given a 390 px wide viewport
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("close-30s")).not.toHaveText("–");
  // Then the chart, its panes and the 15 m / 1 h charts stack vertically with no horizontal scroll
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
  const five = await box(page, "chart-5m");
  const thirty = await box(page, "chart-30s");
  expect(thirty.y).toBeGreaterThanOrEqual(five.y + five.height);
  expect(five.width).toBeLessThanOrEqual(390);
  // the 15 m and 1 h charts are behind the phone switch (handoff "phone layout")
  await expect(page.getByTestId("chart-15m")).toHaveCount(0);
  await page.getByRole("tab", { name: "15 m and 1 h" }).click();
  const fifteen = await box(page, "chart-15m");
  const hour = await box(page, "chart-1h");
  expect(fifteen.y).toBeGreaterThan(thirty.y + thirty.height);
  expect(hour.y).toBeGreaterThanOrEqual(fifteen.y + fifteen.height);
  const after = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(after).toBeLessThanOrEqual(390);
  for (const tab of ["≥ 1 BTC", "0.1–1 BTC", "Book"]) {
    await expect(page.getByRole("tab", { name: tab })).toBeVisible();
  }
});

test("Scenario: the stream drops", async ({ page }) => {
  const sockets = await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("stream-state")).toContainText("Live");
  // Given the back end loses Deribit: the page shows the data's age
  sockets.at(-1)!.send(freshness("reconnecting", 30));
  await expect(page.getByTestId("stream-banner")).toContainText("Stream lost 3600 s ago");
  // the age keeps counting on the page after the message (30 s, 31 s, ...): not an exact value (#229)
  await expect(page.getByTestId("age-candles_30s")).toContainText(/\b3\d s\b/);
  await expect(page.getByTestId("below-top-bar")).toHaveClass(/opacity-45/);
  // and when the page loses the server, it reconnects by itself
  await sockets.at(-1)!.close();
  await expect(page.getByTestId("stream-banner")).toContainText("Reconnecting (attempt 1");
  await expect.poll(() => sockets.length, { timeout: 5000 }).toBe(2);
  await expect(page.getByTestId("stream-banner")).toHaveCount(0);
  await expect(page.getByTestId("stream-state")).toContainText("Live");
});

test("desktop: the 5 min and 30 s charts side by side, the switches remembered", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.goto("/");
  const five = await box(page, "chart-5m");
  const thirty = await box(page, "chart-30s");
  expect(Math.abs(five.y - thirty.y)).toBeLessThan(2);
  expect(thirty.x).toBeGreaterThan(five.x + five.width - 1);
  // #347: the 15 min and 1 h charts are the 5 min chart's tabs
  await expect(page.getByTestId("chart-15m")).toBeHidden();
  await page.getByRole("tab", { name: "15 min" }).click();
  await expect(page.getByTestId("chart-15m")).toBeVisible();
  await expect(page.getByTestId("chart-5m")).toBeHidden();
  await page.getByRole("tab", { name: "15 min" }).press("ArrowRight");
  await expect(page.getByTestId("chart-1h")).toBeVisible();
  await expect(page.getByRole("tab", { name: "1 h" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: "1 h" }).press("ArrowRight");
  await expect(page.getByTestId("chart-5m")).toBeVisible();
  // #347: the Show switches are in "Layers ▾"
  const layers = page.getByTestId("layers");
  await layers.click();
  await expect(layers).toHaveAttribute("aria-expanded", "true");
  const swings = page.getByRole("button", { name: "Swings" });
  await expect(swings).toHaveAttribute("aria-pressed", "true");
  await swings.click();
  await page.reload();
  await page.getByTestId("layers").click();
  await expect(page.getByRole("button", { name: "Swings" })).toHaveAttribute("aria-pressed", "false");
  // EMA 9, SMA 20 and VWAP are always on: no switch (owner, 2026-12-18)
  for (const always of ["EMA 9", "SMA 20", "VWAP"])
    await expect(page.getByRole("button", { name: always, exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Wall ranges" })).toBeVisible(); // #28's
  // a preset sets every layer at once: "Walls only" keeps the walls, ranges, labels and the flip
  await page.getByTestId("preset-walls").click();
  await expect(page.getByTestId("preset-walls")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Swings" })).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("button", { name: "Wall ranges" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("layers-label")).toHaveText("· Walls only");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Wall ranges" })).toHaveCount(0);
  await expect(layers).toBeFocused();
});

test("#325: the flow state chip shows both sides when flat, the evidence on hover", async ({ page }) => {
  await fakeServer(page);
  await page.goto("/");
  const chip = page.getByTestId("flow-state");
  await expect(chip).toContainText("flat: both sides");
  await expect(page.getByTestId("flow-state-buy")).toHaveText("Long · Neutral");
  const short = page.getByTestId("flow-state-sell");
  await expect(short).toHaveText("Short · Against");
  await expect(short).toHaveAttribute("title", /absorption: net sell 750k USD in 15 s with price \+10\.0/);
});
