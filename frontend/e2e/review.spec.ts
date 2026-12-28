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

/** #330: one chunk of the recorded book and trades, as `GET /api/replay/book-tape` serves it: the
 * recorder runs from 10:00:30 BRT; a book every second (its best bid 98,000 + the seconds since
 * 10:00 − 0.5) and a 2 BTC trade at each half second, priced 98,000 + its whole seconds. */
function bookTape(from: number, to: number) {
  const recordedFrom = T + 30;
  const seconds = Array.from({ length: to - from }, (_, i) => from + i).filter((t) => t >= recordedFrom);
  const price = (t: number) => 98_000 + Math.floor(t - T);
  return {
    asset: "BTC",
    start: iso(from),
    end: iso(to),
    tick_size: 0.5,
    recorded: seconds.length ? [{ start: iso(Math.max(from, recordedFrom)), end: iso(to) }] : [],
    books: seconds.map((t) => ({ time: iso(t), bids: [[price(t) - 0.5, 3]], asks: [[price(t) + 0.5, 4]] })),
    trades: seconds.map((t, i) => ({
      id: `r${t}`, seq: i + 1, time: iso(t + 0.5), price: price(t), amount: 2 * price(t), amount_btc: 2,
      side: i % 2 ? "buy" : "sell", large: false, block: false,
    })),
  };
}

test("Scenario: the DOM and the tape follow the playback (#330)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  const asked: number[] = [];
  await page.route("**/api/replay/book-tape?*", (route) => {
    const url = new URL(route.request().url());
    const from = Date.parse(url.searchParams.get("from") ?? "") / 1000;
    const to = Date.parse(url.searchParams.get("to") ?? "") / 1000;
    asked.push(to - from);
    return route.fulfill({ json: bookTape(from, to) });
  });
  await page.goto("/?trade=5992083&date=2026-12-18&test");
  const dom = page.getByTestId("dom");
  const mid = page.getByTestId("book-mid");

  // Given I play back the trade and pause at 10:15:00 BRT
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  await page.getByTestId("playback-prev-event").click(); // 10:20:00
  await page.getByTestId("playback-prev-event").click(); // 10:15:00
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:00 BRT");

  // Then the DOM shows the recorded book at 10:15:00 and the tape the trades up to it
  await expect(dom.getByTestId("flow-replay-notice")).toHaveText("Replay: recorded at the playback time");
  await expect(mid).toHaveText("Last 98,899.0 · spread 1.0");
  await expect(page.getByTestId("tape-big").locator("tbody tr").first()).toContainText("98,899.0");
  await expect(page.getByTestId("tape-small").getByTestId("flow-replay-notice")).toBeVisible();
  // And neither moves while paused
  await page.waitForTimeout(600);
  await expect(mid).toHaveText("Last 98,899.0 · spread 1.0");
  expect(Math.max(...asked)).toBeLessThanOrEqual(300);

  // Given a time before the book was recorded (the signal at 10:00:00), the panels say so
  for (let i = 0; i < 6; i++) await page.getByTestId("playback-prev-event").click();
  await expect(page.getByTestId("playback-time")).toHaveText("10:00:00 BRT");
  await expect(dom.getByTestId("flow-replay-notice")).toHaveText("No recorded book for this time");
  await expect(page.getByTestId("tape-small").getByTestId("flow-replay-notice")).toHaveText("No recorded book for this time");
  await page.screenshot({ path: "test-results/review-replay.png" });

  // When I go back to live, the panels are the live stream again, with no replay label
  await page.getByTestId("review-back").click();
  await expect(page.getByTestId("flow-replay-notice")).toHaveCount(0);
  await expect(page.getByTestId("flow-live-notice")).toHaveCount(0);
});

test("Scenario: play after a seek back moves the charts on, not only the tape", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  await page.goto("/?trade=5992083&date=2026-12-18&test");
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  const drawn = (tf: string) => page.evaluate((name) => window.__adlCharts?.[name]?.drawn() ?? null, tf);
  // Given I drag the timeline back to 10:15 BRT
  await page.getByTestId("playback-prev-event").click();
  await page.getByTestId("playback-prev-event").click();
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:00 BRT");
  const before = (await drawn("30s"))!;
  // When I press play at 20×
  await page.getByTestId("playback-speed-20").click();
  await page.getByTestId("playback-play").click();
  // Then the 30 s chart draws new candles as the time moves on
  await expect.poll(async () => (await drawn("30s"))?.last ?? 0, { timeout: 10_000 }).toBeGreaterThan(before.last ?? 0);
  const after = (await drawn("30s"))!;
  expect(after.visibleTo ?? 0).toBeGreaterThanOrEqual(after.last ?? 0);
});

test("Scenario: drag the timeline back, then play: the chart moves on (not frozen)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  await page.goto("/?trade=5992083&date=2026-12-18&test");
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  const chart = (tf: string) => page.evaluate((name) => window.__adlCharts?.[name] ?? null, tf);
  const lastX = (tf: string) =>
    page.evaluate((name) => {
      const probe = window.__adlCharts?.[name];
      const last = probe?.drawn().last ?? null;
      if (!probe || last === null) return null;
      const view = probe.view();
      return { last, x: probe.point(last, 98_600)?.x ?? null, spacing: view?.barSpacing ?? null };
    }, tf);
  expect(await chart("30s")).not.toBeNull();
  // Given I drag the timeline back to about 10:06 BRT
  const box = (await page.getByTestId("playback-scrubber").boundingBox())!;
  const y = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width - 2, y);
  await page.mouse.down();
  for (let i = 1; i <= 20; i++) await page.mouse.move(box.x + box.width - 2 - (i * box.width * 0.4) / 20, y);
  await page.mouse.up();
  const before = (await lastX("30s"))!;
  expect(before.x).not.toBeNull();
  // When I press play at 20×
  await page.getByTestId("playback-speed-20").click();
  await page.getByTestId("playback-play").click();
  // Then new 30 s candles are drawn, and the last one moves to the right on the screen (the bars
  // keep their places; the chart is not pinned to its right edge)
  await expect.poll(async () => (await lastX("30s"))?.last ?? 0, { timeout: 10_000 }).toBeGreaterThan(before.last + 60);
  const after = (await lastX("30s"))!;
  expect(after.x! - before.x!).toBeGreaterThan(2 * (before.spacing ?? 1));
});

test("Scenario: both volume profiles follow the playback time (#396)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  await page.route("**/api/replay/book-tape?*", (route) => {
    const url = new URL(route.request().url());
    return route.fulfill({ json: bookTape(Date.parse(url.searchParams.get("from") ?? "") / 1000, Date.parse(url.searchParams.get("to") ?? "") / 1000) });
  });
  // each profile's POC says the time it was read at: the playback's 30 s step
  const asked: string[] = [];
  const profileAt = (kind: "swing" | "day", at: string) => {
    const t = Date.parse(at) / 1000;
    const poc = 98_800 + ((t / 30) % 100) + (kind === "day" ? 0.5 : 0);
    return {
      asset: "BTC", as_of: at, found: true, anchor_time: iso(kind === "day" ? Date.UTC(2026, 11, 18) / 1000 : T - 3600),
      anchor_price: 98_700, anchor_kind: kind === "day" ? "day open" : "swing low", ranges_crossed: kind === "day" ? 0 : 1,
      close: 98_900, bin: 10, poc, va_low: poc - 20, va_high: poc + 20, node_low: null, node_high: null, position: null,
      bins: [0, 1, 2, 3, 4].map((i) => ({ low: poc - 25 + i * 10, high: poc - 15 + i * 10, buy: 5 + i, sell: 3, delta: 2 + i })),
    };
  };
  await page.route("**/api/volume-profile?*", (route) => {
    const at = new URL(route.request().url()).searchParams.get("at") ?? "";
    asked.push(`swing ${at}`);
    return route.fulfill({ json: profileAt("swing", at) });
  });
  await page.route("**/api/volume-profile/day?*", (route) => {
    const at = new URL(route.request().url()).searchParams.get("at") ?? "";
    asked.push(`day ${at}`);
    return route.fulfill({ json: profileAt("day", at) });
  });
  await page.addInitScript(() =>
    window.localStorage.setItem("adl.monitor.profileSpan.v1", JSON.stringify({ "chart:5m": "both", "dom:panel": "day" })),
  );
  await page.goto("/?trade=5992083&date=2026-12-18&test");
  // the playback opens at the trade's close, 10:50:01 BRT: both profiles as of 13:50:00 UTC
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  const end = iso(T + 3000);
  await expect.poll(() => asked).toEqual(expect.arrayContaining([`swing ${end}`, `day ${end}`]));
  const poc = (t: number, day: boolean) => 98_800 + ((t / 30) % 100) + (day ? 0.5 : 0);
  const pocs = () =>
    page.evaluate(() => {
      const chart = window.__adlCharts?.["5m"];
      return chart ? [chart.volumeProfile().poc, chart.dayVolumeProfile().poc] : null;
    });
  await expect.poll(pocs).toEqual([poc(T + 3000, false), poc(T + 3000, true)]);
  // When the playback goes back to 10:15:00 BRT, both are read again as of then
  await page.getByTestId("playback-prev-event").click();
  await page.getByTestId("playback-prev-event").click();
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:00 BRT");
  await expect.poll(pocs).toEqual([poc(T + 900, false), poc(T + 900, true)]);
  expect(asked).toEqual(expect.arrayContaining([`swing ${iso(T + 900)}`, `day ${iso(T + 900)}`]));
  // the replayed DOM draws the day's (its saved span), with its POC line, as of then
  await expect(page.getByTestId("head-vp")).toHaveAttribute("data-span", "day");
  await expect(page.locator('[data-testid="ladder-vp"][data-marks~="POC"]').first()).toBeVisible();
  // never a read for each frame: one per 30 s step reached
  expect(new Set(asked).size).toBe(asked.length);
});
