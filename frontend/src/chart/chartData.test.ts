import { describe, expect, it } from "vitest";
import { candle, indicator } from "../lib/fixtures";
import { tokens } from "../lib/tokens";
import { formatPrice, LINE_KEYS, swingMarkers, toPoint } from "./chartData";

describe("chart data", () => {
  it("a bar becomes a candle, its lines and its panes", () => {
    const p = toPoint({ time: 100, candle: candle(), indicator: indicator({ sma20: null, delta: -2 }) });
    expect(p.candle).toEqual({ time: 100, open: 100_000, high: 100_050, low: 99_950, close: 100_020 });
    expect(p.lines.ema9).toEqual({ time: 100, value: 100_010 });
    expect(p.lines.sma20).toEqual({ time: 100 }); // warm-up: a gap, not a zero
    expect(p.lines.vwap_m2).toEqual({ time: 100, value: 99_800 });
    expect(p.volume).toMatchObject({ time: 100, value: 20 });
    expect(p.delta).toEqual({ time: 100, value: -2, color: tokens.down }); // red below zero
  });

  it("a bar without its indicator yet draws only the candle", () => {
    const p = toPoint({ time: 100, candle: candle() });
    expect(p.lines.vwap).toEqual({ time: 100 });
    expect(p.delta).toEqual({ time: 100 });
  });

  it("#369: a missing bar (a lost feed) is no point: nothing at its time, never a zero", () => {
    // 12:00:00 and 12:01:30 traded; 12:00:30 and 12:01:00 are missing (no candle from the server)
    const points = [
      { time: 0, candle: candle(), indicator: indicator() },
      { time: 90, candle: candle({ close: 100_040 }), indicator: indicator({ ema9: 100_030 }) },
    ].map(toPoint);
    expect(points.map((p) => p.candle.time)).toEqual([0, 90]);
    for (const p of points) {
      expect(p.candle).not.toMatchObject({ close: 0 });
      for (const key of LINE_KEYS) expect(p.lines[key]).not.toMatchObject({ value: 0 });
    }
    // a bar with neither a candle nor an indicator is whitespace, not a zero
    const empty = toPoint({ time: 30 });
    expect(empty.candle).toEqual({ time: 30 });
    expect(empty.volume).toEqual({ time: 30 });
    for (const key of LINE_KEYS) expect(empty.lines[key]).toEqual({ time: 30 });
  });

  it("swings are mint dots (never purple: #416), highs above and lows under", () => {
    const markers = swingMarkers([
      { time: 1, indicator: indicator({ swing: "high" }) },
      { time: 2, indicator: indicator() },
      { time: 3, indicator: indicator({ swing: "low" }) },
    ]);
    expect(markers.map((m) => [m.time, m.position, m.shape, m.color])).toEqual([
      [1, "aboveBar", "circle", tokens.swing],
      [3, "belowBar", "circle", tokens.swing],
    ]);
  });

  it("formats prices with thousands and one decimal", () => {
    expect(formatPrice(98620.5)).toBe("98,620.5");
    expect(formatPrice(null)).toBe("–");
  });
});
