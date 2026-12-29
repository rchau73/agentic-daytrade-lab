// The DOM's left column (#390, "VP · Δ"): a volume profile as gray bars, its POC, VAH and VAL
// marked, and over it the same profile's aggression delta per price (buy − sell) in green or red.
// #396: the profile is the owner's pick in the column's header, Swing (the chart's anchored VPVR,
// #247, `GET /api/volume-profile`) or Day (since 00:00 UTC, `GET /api/volume-profile/day`); the
// gray bars, the lines and the delta all follow it.
// The delta's scale is the largest |delta| of the whole shown profile, every row of it, not only
// the rows on screen: the profile's most one-sided price fills the "Δ bar width" setting (20–100 %,
// 30 % by default, saved per DOM) and every other row is in proportion, maxPct × |delta| / scale.
// Two earlier scales failed:
// - #396, the biggest |delta| on screen: on a breakout into a price not yet traded today every row
//   on screen had a similar one-sided delta, so every delta bar filled the column and a small delta
//   looked full. The whole profile's largest keeps such a region small unless its delta really
//   rivals the profile's biggest.
// - #421, the gray bars' scale (the profile's busiest volume): net delta is tiny against gross
//   volume. Live on 2026-12-29 the largest |delta| was 1.4 % of the largest volume on Day and
//   1.6 % on Swing, so even at 100 % every bar stayed under 2 % of the column, the 2 px minimum
//   always won and the setting changed nothing.
//
// The server's bins (0.02 % of the price, about 9.5 USD) are not the DOM's rows (5 USD and up):
// each bin's volume and delta go to the rows it overlaps, in proportion to the overlap (a bin is
// spread evenly across its width, as the server spreads a candle). A row no bin overlaps has no
// value at all, so it draws no bar: never a zero made up (AGENTS.md rule 11). A row's price range
// is its price to the next row's ([price, price + step)), as the level memory and the averages
// place their values. Pure, but for the fetches.
import type { VolumeBinData, VolumeProfileData } from "../schema";
import { bucketOf } from "./book";
import type { DomSpan } from "./profileSpan";

export type ProfileMark = "POC" | "VAH" | "VAL";

export interface ProfileRows {
  /** Volume (USD) by row price; only rows a bin overlaps. */
  volume: Map<number, number>;
  /** Buy − sell (USD) by row price; only rows a bin overlaps. */
  delta: Map<number, number>;
}

const cents = (usd: number) => Math.round(usd * 100);

/** The rows' step: the group, or the tick below it (as the ladder). */
export function rowStep(group: number, tick: number): number {
  return Math.max(group, tick);
}

/** Each bin's volume and delta spread over the rows it overlaps, in proportion to the overlap. */
export function binsToRows(bins: readonly VolumeBinData[], group: number, tick: number): ProfileRows {
  const out: ProfileRows = { volume: new Map(), delta: new Map() };
  const step = cents(rowStep(group, tick));
  for (const bin of bins) {
    const low = cents(bin.low);
    const high = cents(bin.high);
    const width = high - low;
    if (width <= 0) continue;
    for (let row = cents(bucketOf(bin.low, group, "bid", tick)); row < high; row += step) {
      const overlap = Math.min(high, row + step) - Math.max(low, row);
      if (overlap <= 0) continue;
      const share = overlap / width;
      const price = row / 100;
      out.volume.set(price, (out.volume.get(price) ?? 0) + (bin.buy + bin.sell) * share);
      out.delta.set(price, (out.delta.get(price) ?? 0) + bin.delta * share);
    }
  }
  return out;
}

/** The rows of the anchored profile's POC, VAH and VAL. The value area's high is its top bin's
 * upper edge, which belongs to the row below it. */
export function profileMarks(p: VolumeProfileData | null, group: number, tick: number): Map<number, ProfileMark[]> {
  const out = new Map<number, ProfileMark[]>();
  if (!p || !p.found) return out;
  const put = (price: number | null, mark: ProfileMark, upperEdge = false) => {
    if (price === null) return;
    const at = upperEdge ? (cents(price) - 1) / 100 : price;
    const row = bucketOf(at, group, "bid", tick);
    out.set(row, [...(out.get(row) ?? []), mark]);
  };
  put(p.poc, "POC");
  put(p.va_high, "VAH", true);
  put(p.va_low, "VAL");
  return out;
}

/** The largest value of a map by its absolute size, or 0 when empty. */
export function largest(values: Map<number, number>): number {
  let max = 0;
  for (const v of values.values()) max = Math.max(max, Math.abs(v));
  return max;
}

/** #396: where a mark's line sits in its row (the ladder runs high prices first): the value
 * area's high at the top of its row (its upper edge), its low at the bottom, the POC across the
 * middle. */
export type LineEdge = "top" | "middle" | "bottom";
export const LINE_EDGE: Record<ProfileMark, LineEdge> = { VAH: "top", POC: "middle", VAL: "bottom" };

/** A bar's width in percent of its cell: `value` against the scale's largest. */
export function barPct(value: number, scale: number): number {
  return scale > 0 ? Math.min(100, (100 * Math.abs(value)) / scale) : 0;
}

/** The delta bar's width in percent of its cell: maxPct × |delta| / deltaScale, where
 * `deltaScale` is the shown profile's largest |delta| over all its rows (`largest(vp.delta)`, not
 * #396's rows on screen nor #421's largest volume) and `maxPct` the "Δ bar width" setting. */
export function deltaBarPct(delta: number, deltaScale: number, maxPct: number): number {
  return (barPct(delta, deltaScale) * maxPct) / 100;
}

/** A non-zero delta's bar is never thinner than this (px), so a small delta is never invisible;
 * a row with no data still draws nothing. */
export const DELTA_MIN_PX = 2;

/** The "Δ bar width" choices (% of the column) and the default (the owner's). */
export const DELTA_WIDTHS: readonly number[] = [20, 30, 40, 50, 60, 70, 80, 90, 100];
export const DEFAULT_DELTA_WIDTH = 30;
export const DELTA_WIDTH_KEY = "adl.monitor.deltaWidth.v1";

function readWidths(storage: Pick<Storage, "getItem"> | undefined): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(storage?.getItem(DELTA_WIDTH_KEY) ?? "null");
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
  } catch {
    // Not JSON (an old or hand-edited value): the default
    return {};
  }
}

/** One DOM's saved "Δ bar width" ("panel", "phone"); anything else is the default. */
export function loadDeltaWidth(storage: Pick<Storage, "getItem"> | undefined, instance: string): number {
  const saved = readWidths(storage)[instance];
  return DELTA_WIDTHS.find((w) => w === saved) ?? DEFAULT_DELTA_WIDTH;
}

export function saveDeltaWidth(storage: Pick<Storage, "getItem" | "setItem"> | undefined, instance: string, pct: number): void {
  const all = { ...readWidths(storage), [instance]: pct };
  try {
    storage?.setItem(DELTA_WIDTH_KEY, JSON.stringify(all));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** USD, short and signed when asked: "1.2M", "+340K", "−85K". */
export function shortUsd(usd: number, signed = false): string {
  const text = compact.format(Math.abs(usd));
  if (!signed || text === "0") return text;
  return usd > 0 ? `+${text}` : `−${text}`;
}

/** The left cell's words (its title and accessible name): "VP 1.2M USD · Δ day +340K USD
 * (buyers) · POC"; "Δ swing" for the anchored profile (#396); "" when the row has nothing. */
export function profileCellLabel(
  volume: number | undefined,
  delta: number | undefined,
  marks: readonly ProfileMark[],
  span: DomSpan = "day",
): string {
  const parts: string[] = [];
  if (volume !== undefined) parts.push(`VP ${shortUsd(volume)} USD`);
  if (delta !== undefined) {
    const who = delta > 0 ? " (buyers)" : delta < 0 ? " (sellers)" : "";
    parts.push(`Δ ${span} ${shortUsd(delta, true)} USD${who}`);
  }
  parts.push(...marks);
  return parts.join(" · ");
}

/** #396: the VP column header's words, the longest that fits the column (`columnPx`, the text
 * measured by `measure` in the ladder's font, plus `padPx`): "VP · Δ Swing", "Swing", "S"; ""
 * when even the letter would clip (the column's title and the toggle above the ladder name it). */
export const SPAN_HEADS: Record<DomSpan, readonly string[]> = {
  swing: ["VP · Δ Swing", "Swing", "S"],
  day: ["VP · Δ Day", "Day", "D"],
};
export function spanHead(span: DomSpan, columnPx: number | null, measure: ((text: string) => number) | null, padPx: number): string {
  const choices = SPAN_HEADS[span];
  if (columnPx === null || measure === null) return choices[0] ?? "";
  return choices.find((text) => measure(text) + padPx <= columnPx) ?? "";
}

/** `GET /api/volume-profile/day`: the UTC day's volume profile (#390); with `at` (#396, the trade
 * playback, ISO UTC) as it stood then. */
export async function fetchDayProfile(signal?: AbortSignal, at?: string): Promise<VolumeProfileData> {
  const url = at ? `/api/volume-profile/day?${new URLSearchParams({ at }).toString()}` : "/api/volume-profile/day";
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`GET ${url}: ${response.status}`);
  return (await response.json()) as VolumeProfileData;
}
