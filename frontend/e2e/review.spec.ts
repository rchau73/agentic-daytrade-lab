// #321: a trade clicked on the Performance page opens the Overview with the 5 min and 30 s
// charts on it (its entries, exits, stops and targets), a banner, "Back to live", and the
// browser's Back; #322: its playback (events, steps, play and pause). Against the mocked API (e2e/fixtures.ts); what the charts drew is read from
// their test hook.
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { fakeServer, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const all = JSON.parse(readFileSync(new URL("../src/lib/performance.fixture.json", import.meta.url), "utf8")).all as Record<
  string,
  unknown
>;
const T = NOW - 3600; // 13:00 UTC, 10:00 BRT: the decision (the mocked candles end at NOW)

function mark(kind: string, at: number, label: string, price: number | null, over: object = {}) {
  return { kind, time: iso(at), price, side: "buy", label, trade_id: "5992083", amount: 200, stops: [], reason: null, mode: "counted", ...over };
}

const REVIEW = {
  asset: "BTC",
  trade_id: "5992083",
  found: true,
  side: "buy",
  mode: "counted",
  rule: "close inside",
  reason: "close inside the put range, positive gamma",
  decided_at: iso(T),
  first_fill: iso(T + 40),
  last_fill: iso(T + 1200),
  closed_at: iso(T + 1201),
  events: [
    mark("signal", T, "Look to buy", 98_560, { amount: null, reason: "close inside the put range" }),
    mark("entry", T + 40, "E1", 98_570),
    mark("stop", T + 41, "Stop", 98_500, { stops: [{ price: 98_500, amount: 200 }] }),
    mark("exit", T + 600, "X1", 98_640, { amount: 100, reason: "exit step 1" }),
    mark("stop", T + 601, "Stop", 98_570, { stops: [{ price: 98_570, amount: 100 }] }),
    mark("exit", T + 1200, "Stop", 98_570, { amount: 100, reason: "a protective stop fired" }),
    mark("stop", T + 1200, "Stop", null, { stops: [] }),
  ],
  targets: [
    { time: iso(T + 60), label: "x1", step: 1, action: "place", price: 98_640, amount: 100, levels: ["X1"], reason: null },
    { time: iso(T + 600), label: "x1", step: 1, action: "fill", price: 98_640, amount: 100, levels: [], reason: null },
    { time: iso(T + 60), label: "x2", step: 2, action: "place", price: 98_680, amount: 100, levels: ["X2"], reason: null },
    { time: iso(T + 900), label: "x2", step: 2, action: "move", price: 98_660, amount: 100, levels: ["X2"], reason: null },
  ],
  days_read: ["2026-12-18"],
  as_of: iso(NOW),
};

test("Scenario: open a past trade, then back to live", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/performance?*", (route) => route.fulfill({ json: { ...all, period: "1d", unit: "btc" } }));
  const asked: string[] = [];
  await page.route("**/api/trade-review?*", (route) => {
    asked.push(new URL(route.request().url()).search);
    return route.fulfill({ json: REVIEW });
  });
  await page.goto("/performance?test");

  // Given the Performance page shows trade 5992083, when I click it
  await page.getByTestId("review-5992083").click();

  // Then the Overview opens on it (paused at the window's end), with its banner in BRT
  await expect(page).toHaveURL(/\/\?trade=5992083&date=2026-12-18$/);
  expect(asked).toEqual(["?trade=5992083&date=2026-12-18"]);
  const banner = page.getByTestId("review-banner");
  await expect(page.getByTestId("review-title")).toHaveText("Reviewing trade 5992083 · 18/12 10:00 BRT");
  await expect(banner).toContainText("Back to live");
  await expect(page.getByTestId("review-chip-5m")).toBeVisible();
  await expect(page.getByTestId("review-chip-30s")).toBeVisible();

  // And its entries, exits, stops and targets are drawn at their times and prices
  const drawn = () => page.evaluate(() => window.__adlCharts?.["30s"]?.trades() ?? null);
  await expect.poll(async () => (await drawn())?.markers.map((m) => m.text)).toEqual(["Look to buy", "E1", "X1", "Stop"]);
  const thirty = (await drawn())!;
  expect(thirty.markers.find((m) => m.text === "X1")?.tooltip).toBe("X1 · sell 100 USD (0.0010 BTC) at 98,640.0 · exit step 1");
  expect(thirty.stops[0]?.[0]).toEqual({ time: T + 30, price: 98_500 });
  expect(thirty.stops[0]?.at(-1)).toEqual({ time: T + 1200, price: 98_570 });
  expect(thirty.targets.map((t) => t.title)).toEqual(["X1 · X1 EMA 9", "X2 · X2 SMA 20"]);
  expect(thirty.targets[0]?.points).toEqual([
    { time: T + 60, price: 98_640 },
    { time: T + 600, price: 98_640 },
  ]);
  expect(thirty.targets[1]?.points.at(-1)).toEqual({ time: T + 1200, price: 98_660 });
  await expect.poll(async () => (await page.evaluate(() => window.__adlCharts?.["5m"]?.trades() ?? null))?.targets.length).toBe(2);
  await page.screenshot({ path: "test-results/review-mode.png" });

  // #322: it opens paused at the window's end; "previous event" walks back through the journal,
  // and nothing after the playback time is drawn
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  await page.getByTestId("playback-prev-event").click(); // 10:20:00: the stop fired
  await page.getByTestId("playback-prev-event").click(); // 10:15:00: X2 moved
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:00 BRT");
  await expect(page.getByTestId("event-log-latest")).toHaveText("10:15:00 X2 moved to 98,660.0");
  await expect.poll(async () => (await drawn())?.markers.map((m) => m.text)).toEqual(["Look to buy", "E1", "X1"]);
  await expect.poll(async () => (await drawn())?.targets.map((t) => t.points.at(-1)?.price)).toEqual([98_640, 98_660]);
  // Given it is paused, when I press → it steps one 30 s candle; Space plays at the speed chosen
  await page.getByTestId("playback-speed-20").click();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:30 BRT");
  await page.getByTestId("review-title").click(); // focus off the buttons: Space is the page's
  await page.keyboard.press(" ");
  await expect(page.getByTestId("playback-play")).toHaveText("❚❚ Pause");
  await expect(page.getByTestId("playback-time")).not.toHaveText("10:15:30 BRT");
  await page.keyboard.press(" ");
  await expect(page.getByTestId("playback-play")).toHaveText("▶ Play");
  await expect(page.getByTestId("flow-strip")).toBeVisible();

  // When I click "Back to live", both charts stream again, and Back returns to the review
  await page.getByTestId("review-back").click();
  await expect(page).toHaveURL(/\/$/);
  await expect(banner).toHaveCount(0);
  await expect(page.getByTestId("review-chip-5m")).toHaveCount(0);
  await expect.poll(async () => (await page.evaluate(() => window.__adlCharts?.["30s"]?.trades() ?? null))?.targets).toEqual([]);
  await page.goBack();
  await expect(page.getByTestId("review-title")).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/performance/);
});
