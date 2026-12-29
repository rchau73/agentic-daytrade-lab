// #28: the walls, their ranges, the gamma flip and the day σ on the charts, against the mocked
// API (e2e/fixtures.ts). Pixels are read from the chart itself (`window.__adlCharts`, the
// chart's screenshot), so the test sees what the canvas drew, not only what was asked for.
import { expect, test, type Page } from "@playwright/test";
// The chart's test hook, `window.__adlCharts` (its type comes with the module).
import type { ChartProbe } from "../src/chart/controller";
import type { Timeframe } from "../src/schema";
import { envelope, fakeServer, history, ISSUE_SIGMA, LATE_SIGMA, LEVELS, NOW, SIGMA, wallsRow } from "./fixtures";
import type { WallsData } from "../src/schema";

const STEP: Record<Timeframe, number> = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 };
const UP = [0x26, 0xa6, 0x9a]; // the candles' up colour: every made-up candle closes up
const BG = [0x0e, 0x12, 0x1b]; // the chart's background

/** Only the candles and the levels: the VWAP bands and swings are switched off, and the history
 * comes without EMA 9, SMA 20 and VWAP, which have no switch (always on, owner 2026-12-18).
 * Call it after `fakeServer`: the route added last answers first. */
async function onlyCandlesAndLevels(page: Page) {
  await page.addInitScript(() => {
    const off = { vwapBands: false, swings: false };
    localStorage.setItem("adl.monitor.switches.v1", JSON.stringify(off));
  });
  await page.route("**/api/candles?*", async (route) => {
    const tf = new URL(route.request().url()).searchParams.get("tf") as Timeframe;
    const h = history(tf);
    const indicators = h.indicators.map((i) => ({ ...i, ema9: null, sma20: null, vwap: null }));
    await route.fulfill({ json: { ...h, indicators } });
  });
}

async function point(page: Page, tf: Timeframe, time: number, price: number) {
  const p = await page.evaluate(
    ([tf, time, price]) => window.__adlCharts?.[tf]?.point(time, price) ?? null,
    [tf, time, price] as const,
  );
  expect(p).not.toBeNull();
  return p!;
}

async function pixel(page: Page, tf: Timeframe, x: number, y: number): Promise<number[]> {
  return page.evaluate(([tf, x, y]) => window.__adlCharts?.[tf]?.pixel(x, y) ?? [], [tf, x, y] as const);
}

async function drawn(page: Page, tf: Timeframe): Promise<ReturnType<ChartProbe["levels"]> | null> {
  return page.evaluate((tf) => window.__adlCharts?.[tf]?.levels() ?? null, tf);
}

function near(actual: number[], expected: number[], tolerance = 3): boolean {
  return expected.every((v, i) => Math.abs((actual[i] ?? -999) - v) <= tolerance);
}

async function loaded(page: Page, tf: Timeframe) {
  await expect(page.getByTestId(`close-${tf}`)).not.toHaveText("–");
  await expect.poll(async () => (await drawn(page, tf))?.segments.length ?? 0).toBeGreaterThan(0);
}

test("Scenario: candles in front of the bands", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await onlyCandlesAndLevels(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  await loaded(page, "5m");
  // Given a wall range and the σ lines cross the visible candles
  const level = SIGMA.levels["1"]!; // +1σ, solid 2 px, inside the main put wall's range
  const band = LEVELS.walls.at(-1)!.put[0]!;
  expect(band.low < level && level < band.high).toBe(true);
  const bars = history("5m").candles.filter(
    (c) => c.open + 2 <= level && level <= c.close - 2 && Date.parse(c.start) / 1000 > NOW - 6 * 3600,
  );
  expect(bars.length).toBeGreaterThan(3);
  // Then the candles are drawn over them: where a candle's body crosses the σ line and the band,
  // the pixel is the candle's own colour, not a blend
  // (every pixel of a list from one screenshot: one screenshot a pixel timed out at #347's size)
  const SIDES = [[0, 0], [2, 0], [-2, 0], [2, -1], [2, 1], [-2, -1], [-2, 1]] as const;
  const samples = (times: number[]) =>
    page.evaluate(
      ([times, price, sides]) => {
        const chart = window.__adlCharts?.["5m"];
        if (!chart) return times.map(() => null);
        const at = times.map((t) => chart.point(t, price));
        const wanted = at.flatMap((p) => (p ? sides.map(([dx, dy]) => [p.x + dx, p.y + dy] as const) : []));
        const read = chart.pixels(wanted);
        let next = 0;
        return at.map((p) => (p ? sides.map(() => read[next++]!) : null));
      },
      [times, level, SIDES] as const,
    );
  const onBars = await samples(bars.map((c) => Date.parse(c.start) / 1000));
  bars.forEach((c, i) => {
    const read = onBars[i];
    expect(read, `the candle of ${c.start}: on the chart`).not.toBeNull();
    expect(near(read![0]!, UP), `the candle of ${c.start}`).toBe(true);
  });
  // and where no candle reaches the line, the σ line is drawn there (mint over the band, owner 2026-12-28: no longer purple)
  const below = history("5m").candles.filter(
    (c) => c.high < level - 3 && Date.parse(c.start) / 1000 > NOW - 6 * 3600,
  );
  expect(below.length).toBeGreaterThan(3);
  const onLine = await samples(below.map((c) => Date.parse(c.start) / 1000));
  below.forEach((c, i) => {
    const read = onLine[i];
    expect(read, `the σ line over ${c.start}: on the chart`).not.toBeNull();
    // beside the time axis' grid lines, across the 2 px line: at this chart's size (#347's grid) a
    // grid line (`line`, 1 px) can fall on one side of the point, or on the level's price when the
    // scale's ticks meet it (as the late σ test below reads it)
    const sides = read!.slice(1);
    // mint (#64ECBC at 50 %): green and blue well above red, unlike the band's gray or EMA 9's green
    const mint = sides.some(([r, g, b]) => g! > r! + 40 && b! > r! + 20);
    expect(mint, `the σ line over ${c.start}: ${sides.map(String).join(" / ")}`).toBe(true);
  });
});

test("Scenario: switching off the ranges keeps the walls", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], { ...LEVELS, sigma: null });
  await onlyCandlesAndLevels(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  const charts: Timeframe[] = ["5m", "30s", "15m", "1h"];
  for (const tf of charts) await loaded(page, tf);
  // A point inside the main call wall's range, above every candle, away from its lines, halfway
  // between two bars (off the vertical grid lines), in the newest walls row
  const band = LEVELS.walls.at(-1)!.call[0]!;
  const price = band.high - 20;
  // #347: the 15 min and 1 h charts are the 5 min chart's tabs: the one sampled is shown
  const sample = async (tf: Timeframe) => {
    const last = Date.parse(history(tf).candles.at(-1)!.start) / 1000;
    if (tf !== "30s") {
      await page.getByTestId(`tab-${tf}`).click();
      // shown now: wait for the chart to take its size
      await expect
        .poll(() => page.evaluate(([n, t, v]) => window.__adlCharts?.[n]?.point(t, v) ?? null, [tf, last - STEP[tf] / 2, price] as const))
        .not.toBeNull();
    }
    const p = await point(page, tf, last - STEP[tf] / 2, price);
    return pixel(page, tf, p.x, p.y);
  };
  const before: Record<string, number[]> = {};
  for (const tf of charts) {
    before[tf] = await sample(tf);
    expect(near(before[tf], BG), `${tf}: the band is drawn (${before[tf]})`).toBe(false);
  }
  // When the owner turns off "Wall ranges"
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Wall ranges" }).click();
  await expect(page.getByRole("button", { name: "Wall ranges" })).toHaveAttribute("aria-pressed", "false");
  // Then the gray bands and their edges disappear on every chart and the wall lines stay
  for (const tf of charts) {
    await expect.poll(async () => near(await sample(tf), BG), `${tf}: no band`).toBe(true);
    const latest = (await drawn(page, tf))!.segments.at(-1)!;
    expect(latest.bands).toEqual([]);
    expect(latest.lines.filter((l) => l.dash === "dotted").map((l) => l.price)).toEqual([
      98_800, 99_000, 99_100, 98_560, 98_300, 98_200,
    ]);
  }
});

test("Scenario: walls move", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  await loaded(page, "5m");
  // When the walls are recomputed
  const sentAt = Date.now();
  sockets.at(-1)!.send(envelope("walls", { ...wallsRow(0, 98_450), computed_at: new Date(NOW * 1000).toISOString() }));
  // Then the band moves within 1 second and the old one stays in the history at its time
  const newest = async () => (await drawn(page, "5m"))!.segments.filter((s) => s.bands.length > 0).at(-1)!;
  await expect.poll(async () => (await newest()).bands.map((b) => b.low), { timeout: 1000 }).toContain(98_370);
  expect(Date.now() - sentAt).toBeLessThan(1000);
  const segments = (await drawn(page, "5m"))!.segments.filter((s) => s.bands.length > 0);
  expect(segments).toHaveLength(361);
  expect(segments.slice(-2).map((s) => [s.from, s.to])).toEqual([
    [NOW - 60, NOW],
    [NOW, null],
  ]);
  expect(segments.at(-2)!.bands.map((b) => b.low)).toContain(98_480); // the old band, at its time
  expect(segments.at(0)!.bands.map((b) => b.low)).toContain(98_460); // and the older ones
});

test("State: no walls yet", async ({ page }) => {
  await fakeServer(page, [], { walls: [], sigma: SIGMA });
  await page.goto("/?test"); // ?test: the chart's test hook
  await expect(page.getByTestId("no-walls-banner")).toHaveText(
    "No walls yet. The first walls are computed at the next full minute from today's 0DTE chain. " +
      "Until then the bot does not trade (no wall range).",
  );
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  const model = await drawn(page, "5m");
  expect(model!.segments.flatMap((s) => s.bands)).toEqual([]);
  expect(model!.tags.map((t) => t.text)).toEqual(["+2σ", "+1σ", "Open 21:00 BRT", "−1σ", "−2σ"]); // σ only
});

test("State: no σ today", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], { ...LEVELS, sigma: null });
  await page.goto("/?test"); // ?test: the chart's test hook
  await loaded(page, "5m");
  await expect(page.getByTestId("day-range").locator("visible=true")).toContainText("No day σ: the 0DTE chain had no IV at 21:00 BRT (00:00 UTC)");
  const model = await drawn(page, "5m");
  expect(model!.tags.some((t) => t.text.includes("σ"))).toBe(false);
  await expect(page.getByTestId("no-walls-banner")).toHaveCount(0);
});

test("the day's range line with σ (#347: one line of the Flow card)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  const card = page.getByTestId("day-range").locator("visible=true");
  await expect(card).toContainText("1σ 20 USD");
  await expect(card).toContainText("68 % 98,580.0 – 98,620.0");
  await expect(card).toContainText("95 % 98,560.0 – 98,640.0");
  await expect(card).toContainText("from the open");
});

test("Scenario: a far wall does not squash the candles", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  // Given the call wall is at 60,000, the put wall at 40,000 and the price 44,600 with no σ today
  const far: WallsData = {
    ...wallsRow(1),
    flip: 44_500,
    call: [{ rank: 1, wall: 60_000, low: 59_250, high: 60_750, oi: 2_210, gex: 1_500_000 }],
    put: [{ rank: 1, wall: 40_000, low: 39_500, high: 40_500, oi: 1_046, gex: 900_000 }],
  };
  await fakeServer(page, [], { walls: [far], sigma: null }, 44_600);
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).toHaveText("44,600.0");
  // Then the price scale fits the candles (44,540 – 44,655), not the walls
  await expect.poll(async () => {
    const range = await page.evaluate(() => window.__adlCharts?.["5m"]?.priceRange() ?? null);
    return range !== null && range.top < 45_000 && range.bottom > 44_200;
  }).toBe(true);
  // and the chart shows "▲ Call 1 · 60,000 · +34.5 %" at its top edge (and the put at the bottom)
  await expect
    .poll(() => page.evaluate(() => window.__adlCharts?.["5m"]?.edges() ?? []))
    .toEqual(["▲ Call 1 · 60,000 · +34.5 %", "▼ Put 1 · 40,000 · −10.3 %"]);
  // a far wall still draws when in view; with "Call/put walls" off, no edge marker
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Call/put walls" }).click();
  await expect.poll(() => page.evaluate(() => window.__adlCharts?.["5m"]?.edges() ?? [])).toEqual([]);
});

test("the chart's test hook is not on a normal page", async ({ page }) => {
  await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  expect(await page.evaluate(() => window.__adlCharts === undefined)).toBe(true);
});

test("Scenario: a restart after 00:00", async ({ page }) => {
  // #119: the recorder started at 14:04 UTC; the day's σ was recorded late, the IV at 11:04 BRT
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], { walls: [], sigma: LATE_SIGMA });
  await onlyCandlesAndLevels(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  const level = LATE_SIGMA.levels["1"]!;
  // Then the 5 min and 30 s charts show ±1σ and ±2σ with "IV at 11:04 BRT"
  for (const tf of ["5m", "30s"] as const) {
    await loaded(page, tf);
    const model = (await drawn(page, tf))!;
    expect(model.tags.map((t) => t.text)).toEqual([
      "+2σ · IV at 11:04 BRT",
      "+1σ · IV at 11:04 BRT",
      "Open 21:00 BRT",
      "−1σ · IV at 11:04 BRT",
      "−2σ · IV at 11:04 BRT",
    ]);
    // the +1σ line is painted where no candle reaches it, left of the tags at the pane's right edge
    const width = await page.evaluate((name) => window.__adlCharts?.[name]?.paneWidth() ?? 0, tf);
    const below: { start: string; x: number; y: number }[] = [];
    for (const c of history(tf).candles.filter((c) => c.high < level - 3)) {
      const p = await page.evaluate(
        ([name, time, price]) => window.__adlCharts?.[name]?.point(time, price) ?? null,
        [tf, Date.parse(c.start) / 1000, level] as const,
      );
      if (p && p.x > 0 && p.x < width - 160) below.push({ start: c.start, ...p });
    }
    expect(below.length).toBeGreaterThan(0);
    for (const p of below.slice(-4)) {
      // beside the bar, either side, across the 2 px line: a grid line (`line`, 1 px) can fall on
      // one side of the bar or on the level's price when the scale's ticks meet it
      const sides = [];
      for (const dx of [2, -2]) for (const dy of [0, -1, 1]) sides.push(await pixel(page, tf, p.x + dx, p.y + dy));
      // mint (#64ECBC at 50 %): green and blue well above red, unlike the band's gray or EMA 9's green
      const mint = sides.some(([r, g, b]) => g! > r! + 40 && b! > r! + 20);
      expect(mint, `${tf}: the σ line over ${p.start}: ${sides.map(String).join(" / ")}`).toBe(true);
    }
    const badge = page.getByTestId(`late-sigma-${tf}`);
    await expect(badge).toHaveText("σ · IV at 11:04 BRT");
    await expect(badge).toHaveAttribute("title", /IV was taken at 11:04 BRT, not at the open/);
  }
  await expect(page.getByTestId("day-range-late").locator("visible=true")).toHaveText(" · IV at 11:04 BRT");
});

test("Scenario: the open % levels on the chart (#157)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  // Given the day's open 45,709.5 (the candles around it)
  await fakeServer(page, [], { ...LEVELS, sigma: ISSUE_SIGMA }, 45_709.5);
  await page.goto("/?test"); // ?test: the chart's test hook
  const tfs: Timeframe[] = ["5m", "30s", "15m", "1h"];
  for (const tf of tfs) await loaded(page, tf);
  const pctTags = async (tf: Timeframe) =>
    ((await drawn(page, tf))?.tags ?? []).filter((t) => t.text.endsWith(" %")).map((t) => `${t.text} ${t.price}`);
  // Off by default
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  const button = page.getByRole("button", { name: "Open % levels" });
  await expect(button).toHaveAttribute("aria-pressed", "false");
  expect(await pctTags("5m")).toEqual([]);
  // When the "Open % levels" switch is on
  await button.click();
  await expect(button).toHaveAttribute("aria-pressed", "true");
  // Then lines are drawn at the issue's prices, rounded to 0.1, on every timeframe
  const expected = [
    "+2.0 % 46623.7",
    "+1.5 % 46395.1",
    "+1.0 % 46166.6",
    "+0.5 % 45938",
    "−0.5 % 45481",
    "−1.0 % 45252.4",
    "−1.5 % 45023.9",
    "−2.0 % 44795.3",
  ];
  for (const tf of tfs) await expect.poll(() => pctTags(tf), { message: tf }).toEqual(expected);
  // and the choice is remembered on the device
  await page.reload();
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await expect(page.getByRole("button", { name: "Open % levels" })).toHaveAttribute("aria-pressed", "true");
});

test("Scenario: the owner compares the stable walls in shadow (#249)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.goto("/?test");
  await loaded(page, "5m");
  const selector = page.getByTestId("wall-set-5m");
  // Given the default: today's walls, the ones the bot trades
  await expect(selector.getByRole("button", { name: "today" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("wall-set-note-5m")).toHaveCount(0);
  const todays = wallsRow(0);
  const wallsDrawn = async () =>
    ((await drawn(page, "5m"))?.segments.filter((s) => s.main.length > 0).at(-1)?.main ?? [])
      .map((m) => m.wall)
      .sort((a, b) => a - b);
  await expect.poll(wallsDrawn).toContain(todays.call[0]!.wall);
  // When the owner picks "stable (strong)"
  await selector.getByRole("button", { name: "stable (strong)" }).click();
  // Then the chart draws the stable walls, labelled as shadow, not traded
  const strong = todays.stable_strong!;
  await expect.poll(wallsDrawn).toEqual([...strong.put, ...strong.call].map((w) => w.wall).sort((a, b) => a - b));
  await expect(page.getByTestId("wall-set-note-5m")).toHaveText("Shadow · not traded");
  const tags = (await drawn(page, "5m"))?.tags.map((t) => t.text) ?? [];
  expect(tags.some((t) => t.startsWith("Call 1 · stable (strong), not traded"))).toBe(true);
  // and the other charts keep today's walls
  await expect.poll(async () => (await drawn(page, "15m"))?.tags.some((t) => t.text.includes("not traded"))).toBe(false);
  // and the choice survives a reload
  await page.reload();
  await loaded(page, "5m");
  await expect(selector.getByRole("button", { name: "stable (strong)" })).toHaveAttribute("aria-pressed", "true");
  // A set with nothing recorded draws no walls and says so
  await selector.getByRole("button", { name: "stable (safe)" }).click();
  await expect(page.getByTestId("wall-set-note-5m")).toHaveText("Shadow · not traded · none recorded in this window");
});
