// From the store's bars to Lightweight Charts' data: pure, so it is unit-tested without a canvas.
import type {
  CandlestickData,
  HistogramData,
  LineData,
  SeriesMarker,
  UTCTimestamp,
  WhitespaceData,
} from "lightweight-charts";
import type { IndicatorData } from "../schema";
import type { Bar } from "../lib/market";
import { tokens, withAlpha } from "../lib/tokens";

type Time = UTCTimestamp;
export type LinePoint = LineData<Time> | WhitespaceData<Time>;
export type LineKey =
  | "ema9"
  | "sma20"
  | "sma200"
  | "vwap"
  | "vwap_p1"
  | "vwap_m1"
  | "vwap_p2"
  | "vwap_m2"
  | "rsi14";

export interface Point {
  candle: CandlestickData<Time> | WhitespaceData<Time>;
  volume: HistogramData<Time> | WhitespaceData<Time>;
  delta: HistogramData<Time> | WhitespaceData<Time>;
  lines: Record<LineKey, LinePoint>;
}

export const LINE_KEYS: readonly LineKey[] = [
  "ema9",
  "sma20",
  "sma200",
  "vwap",
  "vwap_p1",
  "vwap_m1",
  "vwap_p2",
  "vwap_m2",
  "rsi14",
];

export function toPoint(bar: Bar): Point {
  const time = bar.time as Time;
  const c = bar.candle;
  const ind = bar.indicator;
  const lines = Object.fromEntries(LINE_KEYS.map((k) => [k, line(time, ind, k)])) as Record<
    LineKey,
    LinePoint
  >;
  return {
    candle: c ? { time, open: c.open, high: c.high, low: c.low, close: c.close } : { time },
    volume: c
      ? {
          time,
          value: c.volume_btc,
          color: withAlpha(c.close >= c.open ? tokens.up : tokens.down, 0.5),
        }
      : { time },
    delta: ind
      ? { time, value: ind.delta, color: ind.delta >= 0 ? tokens.up : tokens.down }
      : { time },
    lines,
  };
}

function line(time: Time, ind: IndicatorData | undefined, key: LineKey): LinePoint {
  const value = ind?.[key];
  return typeof value === "number" ? { time, value } : { time };
}

/** Swings as small mint dots (`tokens.swing`): highs above the candle, lows under it (handoff "Markers"). */
export function swingMarkers(bars: readonly Bar[]): SeriesMarker<Time>[] {
  const out: SeriesMarker<Time>[] = [];
  for (const bar of bars) {
    const swing = bar.indicator?.swing;
    if (!swing) continue;
    out.push({
      time: bar.time as Time,
      position: swing === "high" ? "aboveBar" : "belowBar",
      shape: "circle",
      color: tokens.swing,
      size: 0.5,
    });
  }
  return out;
}

/** #416: the SMA200's legend: "SMA200 98,512.3", or "SMA200 · needs 50 more bars" while the
 * timeframe has fewer than 200 closed candles (the server counts them: the chart loads only part
 * of the history). Nothing before the bar's indicators come. */
export function sma200Legend(ind: IndicatorData | undefined): string | null {
  if (!ind) return null;
  if (typeof ind.sma200 === "number") return `SMA200 ${formatPrice(ind.sma200)}`;
  const n = ind.sma200_needs;
  return n > 0 ? `SMA200 · needs ${n} more ${n === 1 ? "bar" : "bars"}` : "SMA200 –";
}

/** The legend's numbers for a bar: "O 98,620.5 H … L … C …". */
export function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  return value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}
