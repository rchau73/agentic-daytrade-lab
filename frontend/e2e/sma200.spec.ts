// #416: the SMA200 in purple on the 30 s, 5 min, 15 min and 1 h charts (each on its own closes,
// the server's), "needs N more bars" while a chart's history is short, the 5-minute SMA200's tag on
// the DOM, the volume and RSI 14 panes on the 15 min and 1 h charts, and VAH in pink. Against the
// mocked API (e2e/fixtures.ts: the SMA200 starts at a history's 200th bar); what a chart drew is
// read from its test hook (`window.__adlCharts`). The layout is checked at 1600 and 1366 px, in the
// browser's font and in a wide one (Verdana, about CI's DejaVu Sans: #392).
import { expect, test, type Locator, type Page } from "@playwright/test";
import type { CandleHistory, Timeframe, VolumeProfileData } from "../src/schema";
import { fakeServer, history, MID, NOW } from "./fixtures";

const PURPLE = "#9C40F8";
const PINK = "#D420B4";
const OLD_PURPLE = "#A66EFA";
const TIMEFRAMES: Timeframe[] = ["30s", "5m", "15m", "1h"];
const WIDE_FONT = 'html body { font-family: Verdana, "DejaVu Sans", sans-serif !important; }';
const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

const PROFILE: VolumeProfileData = {
  asset: "BTC", as_of: iso(NOW), found: true, anchor_time: iso(NOW - 3 * 3600), anchor_price: 99_200, anchor_kind: "swing high",
  ranges_crossed: 1, close: MID, bin: 5, poc: 98_602.5, va_low: 98_590, va_high: 98_615, node_low: null, node_high: null,
  position: null,
  bins: [
    { low: 98_590, high: 98_595, buy: 30, sell: 30, delta: 0 },
    { low: 98_600, high: 98_605, buy: 20, sell: 60, delta: -40 },
    { low: 98_610, high: 98_615, buy: 20, sell: 10, delta: 10 },
  ],
};

/** Each chart's history: `bars` candles (240 by default: the SMA200 drawn from the 200th). */
async function open(
  page: Page,
  bars: Partial<Record<Timeframe, number>> = {},
  width = 1600,
  font = "",
  patch: (h: CandleHistory) => void = () => {},
): Promise<void> {
  if (font) {
    await page.addInitScript((css) => document.addEventListener("DOMContentLoaded", () => {
      const style = document.createElement("style");
      style.textContent = css;
      document.head.appendChild(style);
    }), font);
  }
  await page.setViewportSize({ width, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/candles?*", (route) => {
    const tf = new URL(route.request().url()).searchParams.get("tf") as Timeframe;
    const h = history(tf, bars[tf] ?? 240);
    patch(h);
    return route.fulfill({ json: h });
  });
  await page.route("**/api/volume-profile", (route) => route.fulfill({ json: PROFILE }));
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
}

async function lines(page: Page, tf: Timeframe) {
  return page.evaluate((name) => window.__adlCharts?.[name]?.lines() ?? null, tf);
}

async function panes(page: Page, tf: Timeframe) {
  return page.evaluate((name) => window.__adlCharts?.[name]?.panes() ?? null, tf);
}

/** Show the 15 min or 1 h chart (tabs of the 5 min panel); the 5 min and 30 s are always shown. */
async function show(page: Page, tf: Timeframe): Promise<void> {
  if (tf === "15m" || tf === "1h") await page.getByTestId(`tab-${tf}`).click();
  else if (tf === "5m") await page.getByTestId("tab-5m").click();
  await expect(page.getByTestId(`chart-${tf}`)).toBeVisible();
}

const price = (value: number) => value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

test("Scenario: SMA200 everywhere: each chart shows a purple SMA200 of its own closes", async ({ page }) => {
  await open(page);
  for (const tf of TIMEFRAMES) {
    await show(page, tf);
    const h = history(tf, 240);
    const last = h.indicators.at(-1)!.sma200!;
    await expect.poll(async () => (await lines(page, tf))?.sma200.last).toBe(last);
    const drawn = (await lines(page, tf))!;
    // purple, as wide as the SMA 20, on the price pane, from the 200th bar: 41 of the 240
    expect(drawn.sma200).toMatchObject({ color: PURPLE, width: drawn.sma20.width, pane: 0, visible: true, points: 41 });
    await expect(page.getByTestId(`sma200-${tf}`)).toHaveText(`SMA200 ${price(last)}`);
    await expect(page.getByTestId(`sma200-${tf}`)).toHaveCSS("color", "rgb(156, 64, 248)");
  }
});

test("Scenario: not enough history: 150 closed 1 h bars, no SMA200, 50 more bars needed", async ({ page }) => {
  await open(page, { "1h": 150 });
  await show(page, "1h");
  await expect(page.getByTestId("sma200-1h")).toHaveText("SMA200 · needs 50 more bars");
  expect((await lines(page, "1h"))!.sma200.points).toBe(0);
  // the 5 min chart, with its 240 bars, draws its own
  expect((await lines(page, "5m"))!.sma200.points).toBe(41);
  await expect(page.getByTestId("chart-1h").getByRole("img", { name: /chart, time in/ })).toHaveAttribute("aria-label", /no SMA200 yet \(it starts at the 200th closed bar: 50 more\)/);
});

test("Scenario: the DOM: the 5-minute SMA200's row shows a purple SMA200 tag", async ({ page }) => {
  // the newest closed 5-minute bar's SMA200 (the forming bar's is not read); its EMA 9, SMA 20
  // and VWAP off the ladder (98,720 to 98,525), so the SMA200 is its row's only average
  const h = history("5m", 240);
  const value = h.indicators.at(-2)!.sma200!;
  await open(page, {}, 1600, "", (got) => {
    if (got.tf !== "5m") return;
    const i = got.indicators.length - 2;
    got.indicators[i] = { ...got.indicators[i]!, ema9: 99_000, sma20: 99_100, vwap: 98_000 };
  });
  const row = Math.floor(value / 5) * 5;
  const cell = page.locator(`[data-testid="ladder-row"][data-price="${row}"]`).getByTestId("ladder-price");
  await expect(cell).toHaveAttribute("data-average", `SMA200 ${price(value)} (5 min)`);
  await expect(cell).toHaveAttribute("title", `SMA200 ${price(value)} (5 min)`);
  await expect(cell).toContainText(`SMA200 ${price(value)} (5 min)`); // its words for a screen reader
  await expect(cell).toHaveCSS("color", "rgb(156, 64, 248)");
  // the same placement as the other averages: the purple bar at the cell's left
  await expect(cell).toHaveCSS("box-shadow", "rgb(156, 64, 248) 2px 0px 0px 0px inset");
  // only that row carries it
  await expect(page.locator('[data-testid="ladder-price"][data-average*="SMA200"]')).toHaveCount(1);
  // the legend under the ladder names it in its colour
  await expect(page.getByTestId("dom-legend").getByText("SMA200", { exact: true })).toHaveCSS("color", "rgb(156, 64, 248)");
});

test("Scenario: 15 min and 1 h panes: volume and RSI 14 under the candles", async ({ page }) => {
  await open(page);
  for (const tf of ["15m", "1h"] as const) {
    await show(page, tf);
    const drawn = (await panes(page, tf))!;
    expect(drawn.map((p) => p.titles.filter(Boolean))).toEqual([[], ["Vol BTC"], ["RSI 14"]]);
    for (const pane of drawn) expect(pane.height).toBeGreaterThan(20);
    // the same look as the 5 min chart's: the RSI line in the info blue, 1 px
    const rsi = (await lines(page, tf))!.rsi14;
    expect(rsi).toMatchObject({ color: (await lines(page, "5m"))!.rsi14.color, width: 1, pane: 2 });
    expect(rsi.points).toBeGreaterThan(0);
    await expect(page.getByTestId(`chart-${tf}`).getByRole("img", { name: /chart, time in/ })).toHaveAttribute(
      "aria-label",
      /panes: volume in BTC, RSI 14 with guides at 70, 50 and 30$/,
    );
  }
  // the 5 min chart keeps its delta pane
  await show(page, "5m");
  expect((await panes(page, "5m"))!.map((p) => p.titles.filter(Boolean))).toEqual([[], ["Vol BTC"], ["RSI 14"], ["Delta BTC"]]);
});

test("Scenario: VAH pink: on the DOM and the charts, and no line purple but the SMA200", async ({ page }) => {
  await open(page);
  // the DOM's VP column: VAH's line at the top of its row, pink
  const vah = page.locator('[data-testid="ladder-row"][data-price="98610"]').getByTestId("ladder-vp").getByTestId("vp-line");
  await expect(vah).toHaveAttribute("data-mark", "VAH");
  await expect(vah).toHaveCSS("background-color", "rgb(212, 32, 180)");
  for (const tf of ["5m", "30s"] as const) {
    await expect.poll(async () => (await page.evaluate((n) => window.__adlCharts?.[n]?.volumeProfileLines().swing.length, tf))).toBe(3);
    const drawn = await page.evaluate((n) => window.__adlCharts![n]!.volumeProfileLines().swing, tf);
    expect(drawn.find((l) => l.mark === "VAH")?.color).toBe(PINK);
  }
  for (const tf of TIMEFRAMES) {
    const drawn = (await lines(page, tf))!;
    const purple = Object.entries(drawn).filter(([, l]) => l.color === PURPLE).map(([k]) => k);
    expect(purple, tf).toEqual(["sma200"]);
    expect(Object.values(drawn).some((l) => l.color === OLD_PURPLE), tf).toBe(false);
  }
});

/** No child of `box` sticks out of it or covers another (a wrapped row is fine). */
async function fits(box: Locator, what: string): Promise<void> {
  const report = await box.evaluate((el) => {
    const outer = el.getBoundingClientRect();
    const kids = [...el.children]
      .map((c) => ({ name: (c.textContent ?? "").slice(0, 30), r: c.getBoundingClientRect() }))
      .filter((k) => k.r.width > 0 && k.r.height > 0);
    const out: string[] = [];
    if (el.scrollWidth > el.clientWidth + 1) out.push(`scrolls: ${el.scrollWidth} > ${el.clientWidth}`);
    for (const k of kids) {
      if (k.r.left < outer.left - 1 || k.r.right > outer.right + 1) out.push(`out: ${k.name}`);
    }
    for (let i = 0; i < kids.length; i += 1) {
      for (let j = i + 1; j < kids.length; j += 1) {
        const [a, b] = [kids[i]!.r, kids[j]!.r];
        const x = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (x > 1 && y > 1) out.push(`overlap: ${kids[i]!.name} / ${kids[j]!.name}`);
      }
    }
    return out;
  });
  expect(report, what).toEqual([]);
}

for (const width of [1600, 1366]) {
  for (const [fontName, font] of [["browser font", ""], ["Verdana", WIDE_FONT]] as const) {
    test(`no clipping or overlap at ${width} px in the ${fontName}: the legends and the DOM tag`, async ({ page }) => {
      // the 1 h chart short of history, so its longest legend ("needs N more bars") is drawn
      await open(page, { "1h": 150 }, width, font);
      for (const tf of TIMEFRAMES) {
        await show(page, tf);
        const header = page.getByTestId(`chart-${tf}`).locator("header");
        await expect(page.getByTestId(`sma200-${tf}`)).toBeVisible();
        await fits(header, `${tf} header`);
        const averages = page.getByTestId(`sma200-${tf}`).locator("..");
        await fits(averages, `${tf} averages`);
        // each average on one line: a name never wraps apart from its value
        const split = await averages.evaluate((el) =>
          [...el.children]
            .filter((c) => c.getBoundingClientRect().height > 1.5 * Number.parseFloat(getComputedStyle(c).lineHeight))
            .map((c) => c.textContent),
        );
        expect(split, `${tf}: averages split over two lines`).toEqual([]);
        // the chart keeps a usable height under its header
        const box = await page.getByTestId(`chart-${tf}`).getByRole("img", { name: /chart, time in/ }).boundingBox();
        expect(box!.height, `${tf} chart height`).toBeGreaterThan(150);
        const sizes = (await panes(page, tf))!;
        for (const pane of sizes) expect(pane.height, `${tf} pane`).toBeGreaterThan(15);
      }
      // the DOM's SMA200 tag: the price is never cut, the legend fits its column
      const tagged = page.locator('[data-testid="ladder-price"][data-average*="SMA200"]');
      await expect(tagged).toHaveCount(1);
      const cut = await tagged.evaluate((el) => el.scrollWidth > el.clientWidth + 1);
      expect(cut, "the tagged price is cut").toBe(false);
      await fits(page.getByTestId("dom-legend").locator("p").nth(1), "the DOM's averages legend");
    });
  }
}
