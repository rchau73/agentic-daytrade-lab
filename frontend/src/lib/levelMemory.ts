// The DOM's level memory (#348, design option A "Cockpit", owner 2026-12-28): each flow event the
// monitor saw, kept at its price with its time and figures (`GET /api/level-memory`), so a
// revisited level shows what it did before. The ladder shows the newest event of each row as a
// glyph in a 12 px column; clicking it writes a line under the ladder with the figures and the
// revisits since ("Revisited once since: held."). The server reads the revisits from the 30 s
// candles; the page only words them (ADR 0008). Pure, but for `fetchLevelMemory`.
import type { LevelMemoryData, LevelMemoryEvent, LevelMemoryKind, LevelOutcome } from "../schema";
import { bucketOf } from "./book";
import { formatPrice } from "./tape";
import { dayTime, hhmm, ZONE_LABEL } from "./time";

export interface KindStyle {
  /** The glyph; a defended resistance reads R. */
  glyph: string;
  /** The legend's word, and the line's. */
  word: string;
  /** A design token (index.css), >= 6:1 on the panel's surface. */
  color: string;
}

export const KIND_STYLE: Record<LevelMemoryKind, KindStyle> = {
  absorbed: { glyph: "⊠", word: "absorbed", color: "var(--color-shadow)" },
  "delta turned": { glyph: "↺", word: "delta turned", color: "var(--color-info)" },
  defended: { glyph: "S", word: "defended", color: "var(--color-case)" },
  iceberg: { glyph: "◇", word: "iceberg?", color: "var(--color-flip)" },
  pulled: { glyph: "⇣", word: "pulled", color: "var(--color-wall)" },
};

/** The legend's order (the issue's). */
export const KINDS: readonly LevelMemoryKind[] = ["absorbed", "delta turned", "defended", "iceberg", "pulled"];

/** Of events at the same moment (a signal and its signs) the one shown first, as the server. */
const PRIORITY: Record<LevelMemoryKind, number> = { pulled: 0, iceberg: 1, "delta turned": 2, absorbed: 3, defended: 4 };

export function glyphOf(e: LevelMemoryEvent): string {
  return e.kind === "defended" && e.side === "resistance" ? "R" : KIND_STYLE[e.kind].glyph;
}

const newestFirst = (a: LevelMemoryEvent, b: LevelMemoryEvent) =>
  a.time !== b.time ? (a.time < b.time ? 1 : -1) : PRIORITY[b.kind] - PRIORITY[a.kind];

/** The events by ladder row (the grouping's bucket, rounded down as a bid's), newest first. */
export function memoryRows(data: LevelMemoryData | null, group: number, tick: number): Map<number, LevelMemoryEvent[]> {
  const out = new Map<number, LevelMemoryEvent[]>();
  if (!data) return out;
  for (const level of data.levels) {
    for (const e of level.events) {
      const row = bucketOf(e.price, group, "bid", tick);
      out.set(row, [...(out.get(row) ?? []), e]);
    }
  }
  for (const events of out.values()) events.sort(newestFirst);
  return out;
}

/** "23:31 BRT", or "27/12 23:31 BRT" on another day than `asOf` (BRT). */
export function whenText(t: string, asOf: string): string {
  const sameDay = dayTime(t).slice(0, 5) === dayTime(asOf).slice(0, 5);
  return `${sameDay ? hhmm(t) : dayTime(t)} ${ZONE_LABEL}`;
}

const TIMES = ["", "once", "twice"];
const outcomeWord = (o: LevelOutcome) => (o === "testing" ? "testing it now" : o);

/** What the price did at the level since the event: "Not revisited since.", "Revisited once
 * since: held.", "Revisited 3 times since: held, broke, testing it now.", or that no candle has
 * been read since (nothing is known yet). */
export function revisitText(e: LevelMemoryEvent): string {
  if (e.checked_until === null) return "No price recorded since: revisits not known yet.";
  if (e.revisit_count === 0) return "Not revisited since.";
  const times = TIMES[e.revisit_count] ?? `${e.revisit_count} times`;
  const outcomes = e.revisits.map((r) => outcomeWord(r.outcome)).join(", ");
  const kept = e.revisits.length < e.revisit_count ? ` (the last ${e.revisits.length})` : "";
  return `Revisited ${times} since${kept}: ${outcomes}.`;
}

/** The line under the ladder: "48,700: absorbed. 1.21M USD sold, …, bids held, 23:31 BRT.
 * Revisited once since: held." and the row's earlier events, briefly. */
export function detailLine(row: number, decimals: number, events: readonly LevelMemoryEvent[], asOf: string): string {
  const [e, ...earlier] = events;
  if (e === undefined) return "";
  const word = KIND_STYLE[e.kind].word;
  const head = `${formatPrice(row, decimals)}: ${word}. ${e.text}, ${whenText(e.time, asOf)}. ${revisitText(e)}`;
  if (earlier.length === 0) return head;
  const rest = earlier.map((x) => `${glyphOf(x)} ${KIND_STYLE[x.kind].word} ${whenText(x.time, asOf)}`).join(", ");
  return `${head} Earlier here: ${rest}.`;
}

/** The mark's accessible name: "48,700: absorbed, 23:31 BRT; 2 more here. Show the details". */
export function markLabel(row: number, decimals: number, events: readonly LevelMemoryEvent[], asOf: string): string {
  const [e, ...earlier] = events;
  if (e === undefined) return "";
  const more = earlier.length ? `; ${earlier.length} more here` : "";
  return `${formatPrice(row, decimals)}: ${KIND_STYLE[e.kind].word}, ${whenText(e.time, asOf)}${more}. Show the details`;
}

/** `GET /api/level-memory`. */
export async function fetchLevelMemory(signal?: AbortSignal): Promise<LevelMemoryData> {
  const response = await fetch("/api/level-memory", { signal });
  if (!response.ok) throw new Error(`GET /api/level-memory: ${response.status}`);
  return (await response.json()) as LevelMemoryData;
}
