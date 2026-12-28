import { describe, expect, it } from "vitest";
import type { MacroBar, MacroSeries } from "../schema";
import {
  ageText,
  candleData,
  changeText,
  closedData,
  grid,
  lineData,
  paneLabel,
  paneState,
  PANES,
  rhoText,
  sourceFlag,
  stateText,
  valueText,
  volume30,
} from "./macro";

const T0 = Date.UTC(2026, 11, 21, 15, 0) / 1000; // a Monday, 12:00 BRT
const iso = (s: number) => new Date(s * 1000).toISOString();

function bar(t: number, close: number, extra: Partial<MacroBar> = {}): MacroBar {
  return { start: iso(t), open: close, high: close + 1, low: close - 1, close, volume: null, open_market: true, ...extra };
}

function series(extra: Partial<MacroSeries> = {}): MacroSeries {
  return {
    key: "DVOL",
    pane: "dvol",
    label: "DVOL",
    source: "deribit",
    kind: "price",
    unit: "index pts",
    bars: [bar(T0, 50), bar(T0 + 300, 51)],
    last_start: iso(T0 + 300),
    age_s: 30,
    stale: false,
    stale_after_s: 600,
    market_open: true,
    change_30m: 0.42,
    rho_24h: 0.318,
    rho_n: 280,
    waiting: null,
    note: null,
    closed: [],
    ...extra,
  };
}

const WAITING = "waiting for TradingView alerts (docs/operations/tradingview-webhook.md)";
const yields = (extra: Partial<MacroSeries> = {}) =>
  series({ key: "US10Y", pane: "yields", label: "US 10y", source: "tradingview", unit: "%", ...extra });

describe("the macro panes' states (#350)", () => {
  it("live, stale with its age, market closed, waiting for its source", () => {
    expect(paneState([series()])).toBe("live");
    expect(paneState([series({ stale: true, age_s: 1500 })])).toBe("stale");
    expect(stateText([series({ stale: true, age_s: 1500 })], "DVOL")).toBe("stale · last bar 25 min ago");
    expect(stateText([series({ stale: true, age_s: null, bars: [] })], "DVOL")).toBe("stale · no bar in this window");
    expect(paneState([yields({ market_open: false })])).toBe("closed");
    expect(stateText([yields({ market_open: false })], "US yields")).toBe("market closed");
    const none = yields({ source: null, bars: [], waiting: WAITING, change_30m: null, rho_24h: null });
    expect(paneState([none, none])).toBe("waiting");
    expect(stateText([none], "Yields")).toBe(`Yields: ${WAITING}`);
    expect(paneState([])).toBe("loading");
  });

  it("flags the source: TradingView, synthetic, proxy, Deribit", () => {
    expect(sourceFlag([series()])).toBe("Deribit");
    expect(sourceFlag([series({ source: "synthetic" })])).toBe("synthetic");
    expect(sourceFlag([series({ source: "proxy" })])).toBe("proxy");
    expect(sourceFlag([yields(), yields({ key: "US02Y" })])).toBe("TradingView");
    expect(sourceFlag([yields({ source: null })])).toBe("—");
  });

  it("writes the ages short", () => {
    expect(ageText(null)).toBe("no bar");
    expect(ageText(179)).toBe("2 min");
    expect(ageText(2 * 3600 + 5 * 60)).toBe("2 h 05");
    expect(ageText(28 * 3600)).toBe("1 d 4 h");
  });
});

describe("the legend's numbers", () => {
  it("shows the value with its unit and the 30-minute change in the pane's terms", () => {
    expect(valueText(series(), 52.314)).toBe("52.31");
    expect(changeText(series())).toBe("30 min +0.42");
    expect(valueText(yields(), 4.2153)).toBe("4.215 %");
    expect(changeText(yields({ change_30m: -0.032 }))).toBe("30 min −3.2 bp");
    const synthetic = series({ key: "DXY", pane: "dxy", source: "synthetic", unit: "% since window start", change_30m: 0.0412 });
    expect(changeText(synthetic)).toBe("30 min +0.041 %");
    expect(valueText(series({ key: "VIX", pane: "vix", source: "proxy", unit: "USD" }), 31.2)).toBe("$31.20");
    expect(changeText(series({ change_30m: null }))).toBe("30 min —");
  });

  it("shows ρ only where it means something", () => {
    expect(rhoText(series())).toBe("ρ +0.32");
    expect(rhoText(series({ rho_24h: -0.5 }))).toBe("ρ −0.50");
    expect(rhoText(series({ rho_24h: null }))).toBe("ρ —");
    expect(rhoText(series({ kind: "volume" }))).toBe("ρ n/a");
  });

  it("sums an ETF's last 30 minutes of volume", () => {
    const bars = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => bar(T0 + i * 300, 50, { volume: 1000 * (i + 1) }));
    const ibit = series({ key: "IBIT", pane: "etf", kind: "volume", unit: "shares", bars });
    expect(volume30(ibit)).toBe(3000 + 4000 + 5000 + 6000 + 7000 + 8000);
    expect(changeText(ibit)).toBe("30 min 33k");
    expect(valueText(ibit, 1_240_000)).toBe("1.24M");
  });

  it("reads the whole pane to a screen reader", () => {
    const def = PANES.find((p) => p.pane === "dvol")!;
    expect(paneLabel(def, [series()])).toBe(
      "DVOL, BTC implied volatility (Deribit): live. DVOL 51.00 (index pts), 30 min +0.42, ρ +0.32",
    );
  });
});

describe("the charts' data on the panes' grid", () => {
  it("is every 5-minute slot of the window", () => {
    expect(grid(T0 + 10, T0 + 1200)).toEqual([T0 + 300, T0 + 600, T0 + 900]);
  });

  it("leaves a missing bar as whitespace, never a value", () => {
    const s = series({ bars: [bar(T0, 50), bar(T0 + 600, 52)] });
    expect(lineData(s, grid(T0, T0 + 900))).toEqual([{ time: T0, value: 50 }, { time: T0 + 300 }, { time: T0 + 600, value: 52 }]);
    // a volume series draws its volume; a bar without one is whitespace
    const etf = series({ kind: "volume", bars: [bar(T0, 50, { volume: 10 }), bar(T0 + 300, 50, { volume: null })] });
    expect(lineData(etf, grid(T0, T0 + 600))).toEqual([{ time: T0, value: 10 }, { time: T0 + 300 }]);
  });

  it("draws the synthetic DXY's candles without wicks (no high or low known)", () => {
    const s = series({ pane: "dxy", bars: [bar(T0, 0.1, { open: 0.05, high: null, low: null })] });
    expect(candleData(s, [T0, T0 + 300])).toEqual([{ time: T0, open: 0.05, high: 0.1, low: 0.05, close: 0.1 }, { time: T0 + 300 }]);
  });

  it("shades the closed slots, a point on every slot (the pane keeps its time axis)", () => {
    const s = yields({ closed: [{ start: iso(T0 + 300), end: iso(T0 + 900) }] });
    const open = { value: 0, color: "rgba(0, 0, 0, 0)" };
    expect(closedData([s], grid(T0, T0 + 1200), "grey")).toEqual([
      { time: T0, ...open },
      { time: T0 + 300, value: 1, color: "grey" },
      { time: T0 + 600, value: 1, color: "grey" },
      { time: T0 + 900, ...open },
    ]);
  });
});
