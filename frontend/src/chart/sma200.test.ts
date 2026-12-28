// #416: the SMA200 (purple, every chart and the DOM), the 15 min and 1 h panes, VAH pink.
import { describe, expect, it } from "vitest";
import type { Timeframe } from "../schema";
import { averageLabel, latestAverages, placeAverages } from "../lib/averages";
import { candle, indicator } from "../lib/fixtures";
import { tokens } from "../lib/tokens";
import { LINE_KEYS, sma200Legend, toPoint } from "./chartData";
import { chartSetup, drawsDelta } from "./setup";

describe("the SMA200 series", () => {
  it("is one of the chart's lines, drawn from the server's value", () => {
    expect(LINE_KEYS).toContain("sma200");
    const p = toPoint({ time: 100, candle: candle(), indicator: indicator({ sma200: 98_512.3 }) });
    expect(p.lines.sma200).toEqual({ time: 100, value: 98_512.3 });
  });

  it("before the 200th closed bar it is a gap, never a zero or a copy", () => {
    const p = toPoint({ time: 100, candle: candle(), indicator: indicator({ sma200: null, sma200_needs: 50 }) });
    expect(p.lines.sma200).toEqual({ time: 100 });
    expect(toPoint({ time: 30 }).lines.sma200).toEqual({ time: 30 });
  });
});

describe("the SMA200's legend", () => {
  it("shows the value once drawn", () => {
    expect(sma200Legend(indicator({ sma200: 98_512.3, sma200_needs: 0 }))).toBe("SMA200 98,512.3");
  });

  it("Scenario: not enough history: 150 closed 1 h bars need 50 more", () => {
    expect(sma200Legend(indicator({ tf: "1h", sma200: null, sma200_needs: 50 }))).toBe("SMA200 · needs 50 more bars");
    expect(sma200Legend(indicator({ sma200: null, sma200_needs: 1 }))).toBe("SMA200 · needs 1 more bar");
  });

  it("says nothing without the bar's indicators", () => {
    expect(sma200Legend(undefined)).toBeNull();
  });
});

describe("the 5-minute SMA200 on the DOM", () => {
  const bar = (sma200: number | null) => ({
    time: 0,
    candle: candle({ tf: "5m", closed: true }),
    indicator: indicator({ ema9: 48_687.5, sma20: 48_813.4, vwap: 49_013.1, sma200, sma200_needs: sma200 === null ? 3 : 0 }),
  });
  const PRICES = Array.from({ length: 40 }, (_, i) => 48_730 - 5 * i);

  it("Scenario: the row holding the 5-minute SMA200's price shows a purple SMA200 tag", () => {
    const found = latestAverages([bar(48_702.2)]);
    const sma = found.find((a) => a.id === "sma200");
    expect(sma).toMatchObject({ name: "SMA200", value: 48_702.2, color: tokens.sma200 });
    const placed = placeAverages(found, PRICES, 5, 0.5);
    expect(placed.rows.get(48_700)).toEqual([sma]);
    expect(averageLabel(sma!)).toBe("SMA200 48,702.2 (5 min)");
  });

  it("is not drawn before the 200th closed bar", () => {
    expect(latestAverages([bar(null)]).map((a) => a.id)).toEqual(["ema9", "sma20", "vwap"]);
  });
});

describe("#416: the 15 min and 1 h charts' panes", () => {
  it.each<[Timeframe, boolean]>([
    ["30s", true],
    ["5m", true],
    ["15m", false],
    ["1h", false],
  ])("the %s chart has the volume and RSI 14 panes, the delta pane: %s", (tf, delta) => {
    const setup = chartSetup(tf, true, tf === "5m" || tf === "30s");
    expect(setup.panes).toBe(true);
    expect(setup.delta).toBe(delta);
    expect(drawsDelta(tf)).toBe(delta);
  });
});

/** WCAG 2 contrast of two `#RRGGBB` colours. */
function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * bl!;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe("#416: the colours", () => {
  it("the SMA200 is purple and VAH pink, no longer the same purple", () => {
    expect(tokens.sma200).toBe("#9C40F8");
    expect(tokens.vah).toBe("#D420B4");
    expect(tokens.vah).not.toBe(tokens.sma200);
  });

  it.each(["sma200", "vah"] as const)("%s is 3:1 or more on every background and against white", (key) => {
    for (const bg of [tokens.chart, tokens.surface, tokens.bg, "#FFFFFF"]) {
      expect(contrast(tokens[key], bg)).toBeGreaterThanOrEqual(3);
    }
  });
});
