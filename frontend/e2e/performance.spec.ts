// #155: the Performance page against the mocked API (e2e/fixtures.ts). The answers are the
// server's own (src/lib/performance.fixture.json, checked against the server by
// tests/test_monitor_performance.py): snapshots every minute for 3 days up to 2026-12-22 21:00
// UTC, books from 2026-12-18, trade 5992083 of 2026-12-18.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { fakeServer } from "./fixtures";

type Answer = Record<string, unknown>;
const answers = JSON.parse(
  readFileSync(new URL("../src/lib/performance.fixture.json", import.meta.url), "utf8"),
) as Record<"8h" | "8h_usd" | "all", Answer>;

/** Answers every period with the fixture's (8h's for the hour and day periods), as asked. */
async function fakePerformance(page: Page, change: (answer: Answer) => Answer = (a) => a) {
  const asked: string[] = [];
  await page.route("**/api/performance?*", (route) => {
    const query = new URL(route.request().url()).searchParams;
    const period = query.get("period") ?? "";
    const unit = query.get("unit") ?? "";
    asked.push(`${period} ${unit}`);
    const base = period === "all" ? answers.all : unit === "usd" ? answers["8h_usd"] : answers["8h"];
    return route.fulfill({ json: change({ ...base, period, unit }) });
  });
  return asked;
}

test("Scenario: the period switch", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  const asked = await fakePerformance(page);
  await page.goto("/performance");
  await expect(page.getByTestId("nav-performance")).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("period-1d")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("performance-chart")).toBeVisible();
  expect(asked[0]).toBe("1d btc");

  // the owner picks 8h, from the keyboard
  await page.getByTestId("period-8h").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/performance\?period=8h$/);
  await expect(page.getByTestId("period-8h")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("period-1d")).toHaveAttribute("aria-pressed", "false");
  expect(asked).toContain("8h btc");
  // the chart shows the last 8 hours, from 0
  const chart = page.getByTestId("performance-chart");
  await expect(chart).toHaveAttribute("data-first", "2026-12-22T13:00:00.000Z");
  await expect(chart).toHaveAttribute("data-last", "2026-12-22T21:00:00.000Z");
  await expect(chart).toHaveAttribute("data-first-pnl", "0");
  await expect(page.getByTestId("performance-window")).toHaveText("22/12 10:00 to 22/12 18:00 BRT");
  // and the tile that period's P&L in BTC and USD
  const tiles = page.getByTestId("performance-tiles");
  await expect(tiles).toContainText("P&L · the last 8 hours");
  await expect(tiles).toContainText("+0.00001060 BTC");
  await expect(tiles).toContainText("+0.82 USD · +0.11 % of B");
  await expect(page.getByTestId("tile-today")).toContainText("+0.00001871 BTC · +0.19 % of B · ≈ +0.84 USD");
  await expect(page.getByTestId("tile-today")).toContainText("19 % of the daily target");
  await expect(page.getByTestId("performance-no-trades")).toBeVisible();
});

test("Scenario: from the start, and the unit switch", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  const asked = await fakePerformance(page);
  await page.goto("/performance?period=all");
  const chart = page.getByTestId("performance-chart");
  // the line starts at the first book row (2026-12-18) at 0
  await expect(chart).toHaveAttribute("data-first", "2026-12-18T00:00:00.000Z");
  await expect(chart).toHaveAttribute("data-first-pnl", "0");
  await expect(page.getByTestId("performance-start")).toContainText(
    "Starts at 0 on 17/12 21:00 BRT, the book of 2026-12-18 (UTC)",
  );
  // the closed trade: a marker and a row that opens its day in Detail
  await expect(chart).toHaveAttribute("data-markers", "1");
  const trades = page.getByTestId("performance-trades");
  await expect(trades).toContainText("▲ Long · closed 18/12 17:40:10 BRT · −57.73 USD");
  await expect(trades).toContainText("P&L (net of fees)");
  // today's fees (#215): no trade today in this world, the account's change is all funding & other
  await expect(page.getByTestId("tile-fees-today")).toContainText("Fees today");
  await expect(page.getByTestId("tile-fees-today")).toContainText("funding & other +0.84 USD");
  await expect(trades.getByRole("link", { name: "Open 2026-12-18 in Detail" })).toHaveAttribute(
    "href",
    "/detail?date=2026-12-18",
  );

  // the unit switch: USD, then back to BTC
  await page.getByTestId("unit-usd").click();
  await expect(page).toHaveURL(/\/performance\?period=all&unit=usd$/);
  await expect(page.getByTestId("unit-usd")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "Accumulated P&L in USD" })).toBeVisible();
  expect(asked).toContain("all usd");
  await page.getByTestId("unit-btc").click();
  await expect(page.getByRole("heading", { name: "Accumulated P&L in BTC" })).toBeVisible();
  // nothing on the page can send an order
  await expect(page.locator("form")).toHaveCount(0);
});

test("stale data shows its age; an empty history says so", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  let empty = false;
  const stale = (a: Answer): Answer => ({ ...a, stale: true, age_s: 612 });
  const nothing = (a: Answer): Answer => ({
    ...a,
    points: [],
    trades: [],
    books_found: false,
    snapshots_found: false,
    first_book: null,
    first_snapshot: null,
    last_snapshot: null,
    age_s: null,
    stale: false,
  });
  await fakePerformance(page, (a) => (empty ? nothing(a) : stale(a)));
  await page.goto("/performance?period=8h");
  await expect(page.getByTestId("performance-stale")).toContainText(
    "The last equity snapshot is 10 min 12 s old (18:00:00 BRT)",
  );

  empty = true;
  await page.getByTestId("period-4h").click();
  await expect(page.getByTestId("performance-empty")).toContainText("No history yet");
  await expect(page.getByTestId("performance-stale")).toHaveCount(0);
});
