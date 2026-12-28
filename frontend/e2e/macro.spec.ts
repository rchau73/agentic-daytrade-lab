// #350: the macro panes under the 5 min chart (Cockpit column 1), against the mocked API
// (e2e/fixtures.ts) and `GET /api/macro`: each pane's source, state, value, 30-minute change and
// ρ, the waiting state before TradingView's alerts, and the closed market.
import { expect, test } from "@playwright/test";
import type { MacroBar, MacroData, MacroSeries } from "../src/schema";
import { fakeServer, macroWaiting, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const STEP = 300;
const LAST = Math.floor(NOW / STEP) * STEP - STEP; // the newest closed bar

function bars(n: number, value: (i: number) => number, extra: Partial<MacroBar> = {}): MacroBar[] {
  return Array.from({ length: n }, (_, i) => {
    const v = value(i);
    return { start: iso(LAST - (n - 1 - i) * STEP), open: v, high: v + 0.1, low: v - 0.1, close: v, volume: null, open_market: true, ...extra };
  });
}

function withSeries(data: MacroData, key: string, patch: Partial<MacroSeries>): MacroData {
  return { ...data, series: data.series.map((s) => (s.key === key ? { ...s, ...patch } : s)) };
}

/** Today's sources: DVOL from Deribit, UVXY for VIX, the synthetic DXY; yields and ETFs waiting. */
function today(): MacroData {
  let data = macroWaiting();
  data = withSeries(data, "DVOL", {
    source: "deribit", bars: bars(48, (i) => 50 + i * 0.05), last_start: iso(LAST), age_s: 40,
    change_30m: 0.3, rho_24h: -0.21, rho_n: 287, waiting: null, note: "Deribit's DVOL index.",
  });
  data = withSeries(data, "VIX", {
    source: "proxy", label: "UVXY (VIX proxy)", unit: "USD", bars: bars(48, (i) => 31 + i * 0.01),
    last_start: iso(LAST), age_s: 40, change_30m: 0.06, rho_24h: -0.4, rho_n: 70, waiting: null,
  });
  data = withSeries(data, "DXY", {
    source: "synthetic", label: "DXY (synthetic)", unit: "% since window start",
    bars: bars(48, (i) => i * 0.001, { high: null, low: null }), last_start: iso(LAST), age_s: 40,
    change_30m: 0.006, rho_24h: null, rho_n: 12, waiting: null,
  });
  return data;
}

test("Scenario: the macro panes sit under the 5 min chart with today's sources, labelled", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1400 });
  await fakeServer(page);
  await page.route("**/api/macro?*", (route) => route.fulfill({ json: today() }));
  await page.goto("/");
  const panel = page.getByTestId("panel-macro");
  await expect(panel).toHaveAttribute("data-y", "27");
  await expect(panel).toHaveAttribute("data-x", "0");
  await expect(page.getByTestId("macro-caption")).toHaveText("context, not a signal");
  // DVOL from Deribit, live, with its value, change and ρ
  await expect(page.getByTestId("macro-source-dvol")).toHaveText("Deribit");
  await expect(page.getByTestId("macro-state-dvol")).toHaveText("live");
  await expect(page.getByTestId("macro-last-DVOL")).toHaveText("52.35");
  await expect(page.getByTestId("macro-rho-DVOL")).toHaveText("ρ −0.21");
  await expect(page.getByTestId("macro-unit-dvol")).toHaveText("Y: index pts");
  // VIX: UVXY as its proxy, said so, in USD
  await expect(page.getByTestId("macro-source-vix")).toHaveText("proxy");
  await expect(page.getByTestId("macro-legend-VIX")).toContainText("UVXY (VIX proxy)");
  await expect(page.getByTestId("macro-unit-vix")).toHaveText("Y: USD");
  // DXY: the synthetic one, said so; too few bars for ρ
  await expect(page.getByTestId("macro-source-dxy")).toHaveText("synthetic");
  await expect(page.getByTestId("macro-legend-DXY")).toContainText("DXY (synthetic)");
  await expect(page.getByTestId("macro-rho-DXY")).toHaveText("ρ —");
  // yields and the ETFs: waiting for TradingView, no line
  await expect(page.getByTestId("macro-waiting-yields")).toHaveText(
    "US yields: waiting for TradingView alerts (docs/operations/tradingview-webhook.md)",
  );
  await expect(page.getByTestId("macro-waiting-etf")).toContainText("waiting for TradingView alerts");
  await expect(page.getByTestId("macro-chart-yields")).toHaveAttribute("data-series", "0");
  await expect(page.getByTestId("macro-chart-dvol")).toHaveAttribute("data-series", "1");
  // a screen reader hears each pane's summary
  await expect(page.getByRole("region", { name: /^DVOL, BTC implied volatility \(Deribit\): live\./ })).toBeVisible();
});

test("Scenario: TradingView's yields and ETF volume appear once bars arrive; closed and stale say so", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1400 });
  await fakeServer(page);
  let data = today();
  for (const [key, base] of [["US02Y", 4.1], ["US05Y", 4.2], ["US10Y", 4.3]] as const) {
    data = withSeries(data, key, {
      source: "tradingview", bars: bars(24, (i) => base + i * 0.001, { open_market: false }), last_start: iso(LAST),
      age_s: 40, market_open: false, change_30m: -0.012, rho_24h: null, rho_n: 0, waiting: null,
      closed: [{ start: iso(LAST - 3600), end: iso(NOW + 60) }],
    });
  }
  data = withSeries(data, "IBIT", {
    source: "tradingview", bars: bars(12, () => 50, { volume: 1_240_000 }), last_start: iso(LAST - 1800),
    age_s: 1840, stale: true, waiting: null,
  });
  await page.route("**/api/macro?*", (route) => route.fulfill({ json: data }));
  await page.goto("/");
  await expect(page.getByTestId("macro-source-yields")).toHaveText("TradingView");
  await expect(page.getByTestId("macro-state-yields")).toHaveText("market closed");
  await expect(page.getByTestId("macro-rho-US10Y")).toHaveText("ρ —");
  await expect(page.getByTestId("macro-legend-US10Y")).toContainText("30 min −1.2 bp");
  await expect(page.getByTestId("macro-waiting-yields")).toHaveCount(0);
  await expect(page.getByTestId("macro-chart-yields")).toHaveAttribute("data-series", "3");
  await expect(page.getByTestId("macro-state-etf")).toHaveText("stale · last bar 30 min ago");
  await expect(page.getByTestId("macro-last-IBIT")).toHaveText("1.24M");
  await expect(page.getByTestId("macro-rho-IBIT")).toHaveText("ρ n/a");
});
