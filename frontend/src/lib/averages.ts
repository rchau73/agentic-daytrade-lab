// The 5-minute averages on the DOM's ladder (#348, design option A "Cockpit", owner 2026-12-28):
// the EMA 9, the SMA 20 and the VWAP of the newest closed 5-minute candle (read at each 5-minute
// close, as the charts draw them), each on the ladder row its value falls in, in the charts'
// colours; one outside the ladder is pinned above or below it with its distance from the last
// price. A value the server has not sent (an average's warm-up) is not drawn. Pure.
// #416: the 5-minute SMA200 too, purple, tagged "SMA200" (display only, as on the charts).
import type { Bar } from "./market";
import { bucketOf } from "./book";
import { formatPrice } from "./tape";
import { tokens } from "./tokens";

export type AverageId = "ema9" | "sma20" | "sma200" | "vwap";

export interface Average {
  id: AverageId;
  name: string;
  value: number;
  color: string;
}

const AVERAGES: readonly { id: AverageId; name: string; color: string }[] = [
  { id: "ema9", name: "EMA 9", color: tokens.ema9 },
  { id: "sma20", name: "SMA 20", color: tokens.sma20 },
  { id: "sma200", name: "SMA200", color: tokens.sma200 },
  { id: "vwap", name: "VWAP", color: tokens.vwap },
];

/** The averages of the newest closed 5-minute bar (oldest first in `bars`), none before one. */
export function latestAverages(bars: readonly Bar[]): Average[] {
  for (let i = bars.length - 1; i >= 0; i -= 1) {
    const bar = bars[i];
    if (!bar?.candle?.closed || !bar.indicator) continue;
    const ind = bar.indicator;
    const out: Average[] = [];
    for (const a of AVERAGES) {
      const value = ind[a.id];
      if (typeof value === "number" && Number.isFinite(value)) out.push({ ...a, value });
    }
    return out;
  }
  return [];
}

/** "EMA 9 48,687.5 (5 min)": an average's label on its row. */
export function averageLabel(a: Average): string {
  return `${a.name} ${formatPrice(a.value, 1)} (5 min)`;
}

/** "+383", "−120": the distance from the last price, in whole USD. */
export function distance(value: number, last: number): string {
  const d = Math.round(value - last);
  return d > 0 ? `+${d}` : d < 0 ? `−${Math.abs(d)}` : "0";
}

/** "▲ VWAP 49,013.1 +383": an average pinned above (▲) or below (▼) the ladder; no distance
 * without a last price. */
export function pinnedLabel(a: Average, where: "above" | "below", last: number | null): string {
  const arrow = where === "above" ? "▲" : "▼";
  const d = last === null ? "" : ` ${distance(a.value, last)}`;
  return `${arrow} ${a.name} ${formatPrice(a.value, 1)}${d}`;
}

export interface PlacedAverages {
  /** The averages on each ladder row (by its price), EMA 9 first. */
  rows: Map<number, Average[]>;
  above: Average[];
  below: Average[];
}

/** Each average on the row its value falls in (rounded down, as a bid's bucket), or above or
 * below the ladder (`prices`, top first). */
export function placeAverages(averages: readonly Average[], prices: readonly number[], group: number, tick: number): PlacedAverages {
  const out: PlacedAverages = { rows: new Map(), above: [], below: [] };
  const top = prices[0];
  const bottom = prices[prices.length - 1];
  if (top === undefined || bottom === undefined) return out;
  const shown = new Set(prices);
  for (const a of averages) {
    const row = bucketOf(a.value, group, "bid", tick);
    if (shown.has(row)) out.rows.set(row, [...(out.rows.get(row) ?? []), a]);
    else if (row > top) out.above.push(a);
    else if (row < bottom) out.below.push(a);
  }
  return out;
}
