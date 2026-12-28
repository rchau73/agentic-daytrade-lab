// The DOM's left column (#390, "VP · Δ day"): the chart's anchored volume profile (#247) as gray
// bars, its POC, VAH and VAL marked, and over it the UTC day's aggression delta per price (buy −
// sell since 00:00 UTC, `GET /api/volume-profile/day`) in green or red.
//
// The server's bins (0.02 % of the price, about 9.5 USD) are not the DOM's rows (5 USD and up):
// each bin's volume and delta go to the rows it overlaps, in proportion to the overlap (a bin is
// spread evenly across its width, as the server spreads a candle). A row no bin overlaps has no
// value at all, so it draws no bar: never a zero made up (AGENTS.md rule 11). A row's price range
// is its price to the next row's ([price, price + step)), as the level memory and the averages
// place their values. Pure, but for `fetchDayProfile`.
import type { VolumeBinData, VolumeProfileData } from "../schema";
import { bucketOf } from "./book";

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

/** A bar's width in percent of its cell: `value` against the scale's largest. */
export function barPct(value: number, scale: number): number {
  return scale > 0 ? Math.min(100, (100 * Math.abs(value)) / scale) : 0;
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** USD, short and signed when asked: "1.2M", "+340K", "−85K". */
export function shortUsd(usd: number, signed = false): string {
  const text = compact.format(Math.abs(usd));
  if (!signed || text === "0") return text;
  return usd > 0 ? `+${text}` : `−${text}`;
}

/** The left cell's words (its title and accessible name): "VP 1.2M USD · Δ day +340K USD
 * (buyers) · POC"; "" when the row has nothing. */
export function profileCellLabel(volume: number | undefined, delta: number | undefined, marks: readonly ProfileMark[]): string {
  const parts: string[] = [];
  if (volume !== undefined) parts.push(`VP ${shortUsd(volume)} USD`);
  if (delta !== undefined) {
    const who = delta > 0 ? " (buyers)" : delta < 0 ? " (sellers)" : "";
    parts.push(`Δ day ${shortUsd(delta, true)} USD${who}`);
  }
  parts.push(...marks);
  return parts.join(" · ");
}

/** `GET /api/volume-profile/day`: the UTC day's volume profile (#390). */
export async function fetchDayProfile(signal?: AbortSignal): Promise<VolumeProfileData> {
  const response = await fetch("/api/volume-profile/day", { signal });
  if (!response.ok) throw new Error(`GET /api/volume-profile/day: ${response.status}`);
  return (await response.json()) as VolumeProfileData;
}
