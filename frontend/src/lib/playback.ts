// The trade playback (#322): the pure maths behind the review's play button. Unit-tested
// without a page; `lib/reviewPlayer.ts` drives it with requestAnimationFrame.
//
// Playback only moves `t` (UTC seconds) inside the review's window; what the charts show at `t`
// is `reviewAt` (`lib/tradeReview.ts`). Here: the clock (speed × elapsed), the 30 s steps, the
// bot's events to jump between, the cursor that says when the frame changes (so the charts are
// touched only when a candle closes or an event happens, not every animation frame), the event
// log's lines and the 30 s flow.
import type { CandleData, FlowStateChange, TradeEventData, TradeTargetChange } from "../schema";
import { formatPrice } from "../chart/chartData";
import { changeReason, changeText } from "./flowState";
import { toTime } from "./messages";
import { closesAt, swingKnownAt, type ReviewData, type ReviewTimeframe } from "./tradeReview";

/** The playback speeds (owner, #322): market seconds per real second. */
export const SPEEDS = [1.5, 2, 3, 5, 10, 15, 20] as const;
export type Speed = (typeof SPEEDS)[number];
export const DEFAULT_SPEED: Speed = 10;

/** One step back or forward: a 30 s candle. */
export const STEP_S = 30;

/** The most real time one animation frame counts: a tab coming back from the background does
 * not jump minutes ahead. */
export const MAX_FRAME_MS = 250;

/** The playback time after `elapsedMs` of real time at `speed`, never past the window's end. */
export function advance(t: number, elapsedMs: number, speed: number, end: number): number {
  const ms = Math.min(Math.max(0, elapsedMs), MAX_FRAME_MS);
  return Math.min(end, t + (ms / 1000) * speed);
}

/** `t` kept inside the window. */
export function clampTime(t: number, window: { from: number; to: number }): number {
  return Math.min(window.to, Math.max(window.from, t));
}

/** One 30 s candle on or back, on the candles' UTC grid: from 10:00:12 forward to 10:00:30, back
 * to 10:00:00; from 10:00:30 back to 10:00:00. */
export function stepTime(t: number, direction: 1 | -1, window: { from: number; to: number }): number {
  const next = direction > 0 ? Math.floor(t / STEP_S) * STEP_S + STEP_S : Math.ceil(t / STEP_S) * STEP_S - STEP_S;
  return clampTime(next, window);
}

/** The times of the trade's journal events (its marks and its target changes), sorted, once each. */
export function eventTimes(review: { events: readonly TradeEventData[]; targets: readonly TradeTargetChange[] }): number[] {
  const times = new Set<number>();
  for (const e of review.events) times.add(toTime(e.time));
  for (const c of review.targets) times.add(toTime(c.time));
  return [...times].sort((a, b) => a - b);
}

/** The next event after `t`, or the previous one before it; null when there is none. */
export function nextEvent(times: readonly number[], t: number, direction: 1 | -1): number | null {
  if (direction > 0) return times.find((x) => x > t) ?? null;
  return times.findLast((x) => x < t) ?? null;
}

/** How many of the sorted `times` are at or before `t` (binary search: once per frame). */
export function countAtOrBefore(times: readonly number[], t: number): number {
  return search(times, (x) => x <= t);
}

/** How many of the sorted `times` are strictly before `t`. */
export function countBefore(times: readonly number[], t: number): number {
  return search(times, (x) => x < t);
}

/** The length of the sorted list's prefix where `inside` holds. */
function search(times: readonly number[], inside: (x: number) => boolean): number {
  let lo = 0;
  let hi = times.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (inside(times[mid] ?? Infinity)) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

// --- the cursor: what the frame at `t` holds, in counts ----------------------------------------

/** One chart's sorted times, computed once per review. */
export interface ChartIndex {
  /** When each candle closes (start + step), in the server's order (oldest first). */
  candles: number[];
  /** When each indicator closes. */
  indicators: number[];
  /** The indicators with a swing: when it is known, and the indicator's index; by time. */
  swings: { at: number; index: number }[];
  /** `swings`' times alone, for the binary search. */
  swingTimes: number[];
}

/** The review's sorted times, computed once, so each frame costs a few binary searches. */
export interface ReviewIndex {
  charts: Record<ReviewTimeframe, ChartIndex>;
  /** Each 30 s candle's start. */
  starts30: number[];
  /** Each 5 min candle's start. */
  starts5: number[];
  events: number[];
  targets: number[];
  walls: number[];
  closedAt: number | null;
}

function chartIndex(data: ReviewData, tf: ReviewTimeframe): ChartIndex {
  const history = data.candles[tf];
  const swings = history.indicators
    .flatMap((i, index) => (i.swing === null ? [] : [{ at: swingKnownAt(i.start, tf), index }]))
    .sort((a, b) => a.at - b.at);
  return {
    candles: history.candles.map((c) => closesAt(c.start, tf)),
    indicators: history.indicators.map((i) => closesAt(i.start, tf)),
    swings,
    swingTimes: swings.map((s) => s.at),
  };
}

export function reviewIndex(data: ReviewData): ReviewIndex {
  return {
    charts: { "5m": chartIndex(data, "5m"), "30s": chartIndex(data, "30s") },
    starts30: data.candles["30s"].candles.map((c) => toTime(c.start)),
    starts5: data.candles["5m"].candles.map((c) => toTime(c.start)),
    events: data.review.events.map((e) => toTime(e.time)),
    targets: data.review.targets.map((c) => toTime(c.time)),
    walls: data.walls.walls.map((w) => toTime(w.computed_at)),
    closedAt: data.review.closed_at === null ? null : toTime(data.review.closed_at),
  };
}

/** One chart's counts at `t`. */
export interface ChartCursor {
  /** Closed candles shown (a prefix of the server's list). */
  candles: number;
  indicators: number;
  /** Swings known. */
  swings: number;
}

/** The 5 min candle forming at `t`: its index in the 5 min list and the 30 s candles in it so far. */
export interface Forming {
  index: number;
  /** The 30 s candles closed inside it: indexes [from, to) of the 30 s list. */
  from: number;
  to: number;
}

/** What the frame at `t` holds. Two cursors equal (`sameCursor`): the charts need no change. */
export interface Cursor {
  t: number;
  charts: Record<ReviewTimeframe, ChartCursor>;
  forming: Forming | null;
  events: number;
  targets: number;
  walls: number;
  closed: boolean;
}

function chartCursor(ix: ChartIndex, t: number): ChartCursor {
  return {
    candles: countAtOrBefore(ix.candles, t),
    indicators: countAtOrBefore(ix.indicators, t),
    swings: countAtOrBefore(ix.swingTimes, t),
  };
}

/** The forming 5 min candle at `t`, as `formingCandle` builds it, in indexes. Assumes the server's
 * candles are oldest first (as `/api/candles` sends them). */
function formingAt(ix: ReviewIndex, t: number): Forming | null {
  const index = countBefore(ix.starts5, t) - 1; // the last 5 min candle that started before t
  const start = ix.starts5[index];
  if (start === undefined || t >= start + 300) return null;
  const from = countBefore(ix.starts30, start); // the first 30 s candle at or after start
  const to = countAtOrBefore(ix.charts["30s"].candles, t); // the 30 s candles closed by t
  return to > from ? { index, from, to } : null;
}

export function cursorAt(ix: ReviewIndex, t: number): Cursor {
  return {
    t,
    charts: { "5m": chartCursor(ix.charts["5m"], t), "30s": chartCursor(ix.charts["30s"], t) },
    forming: formingAt(ix, t),
    events: countAtOrBefore(ix.events, t),
    targets: countAtOrBefore(ix.targets, t),
    walls: countAtOrBefore(ix.walls, t),
    closed: ix.closedAt !== null && ix.closedAt <= t,
  };
}

function sameChart(a: ChartCursor, b: ChartCursor): boolean {
  return a.candles === b.candles && a.indicators === b.indicators && a.swings === b.swings;
}

/** Whether a chart's bars are the same in both cursors (the 5 min one with its forming candle). */
export function sameBars(a: Cursor, b: Cursor, tf: ReviewTimeframe): boolean {
  if (!sameChart(a.charts[tf], b.charts[tf])) return false;
  if (tf === "30s") return true;
  return a.forming?.index === b.forming?.index && a.forming?.from === b.forming?.from && a.forming?.to === b.forming?.to;
}

/** Whether the bot's marks, targets or walls differ between the cursors. */
export function sameMarks(a: Cursor, b: Cursor): boolean {
  return a.events === b.events && a.targets === b.targets && a.closed === b.closed;
}

// --- the event log --------------------------------------------------------------------------------

/** One line of the event log: "04:08:01 X1 moved to 49,312.0: the first level paying the fees". */
export interface LogLine {
  key: string;
  time: number;
  text: string;
  reason: string | null;
}

function eventText(e: TradeEventData): string {
  const at = e.price === null ? "" : ` at ${formatPrice(e.price)}`;
  switch (e.kind) {
    case "signal":
      return `${e.label}${at}`;
    case "entry":
      return `${e.label} filled${e.amount === null ? "" : ` ${Math.round(e.amount).toLocaleString("en-US")} USD`}${at}`;
    case "exit":
      return `${e.label} filled${at}`;
    case "stop": {
      if (e.stops.length === 0) return "Stops removed";
      const prices = e.stops.map((s) => formatPrice(s.price)).join(" · ");
      return `${e.stops.length > 1 ? "Stops" : "Stop"} at ${prices}`;
    }
  }
}

function targetText(c: TradeTargetChange): string {
  const name = c.step !== null ? `X${c.step}` : c.label;
  const price = c.price === null ? "" : formatPrice(c.price);
  switch (c.action) {
    case "place":
      return `${name} placed at ${price}`;
    case "move":
      return `${name} moved to ${price}`;
    case "cancel":
      return `${name} cancelled`;
    case "skip":
      return `${name} not sent`;
    case "fill":
      return `${name} filled at ${price}`;
  }
}

/** The trade's journal events as log lines, oldest first, with its flow state's changes (#325). A
 * target's `fill` is left out: its exit mark says it ("X1 filled at …"). */
export function logLines(review: {
  events: readonly TradeEventData[];
  targets: readonly TradeTargetChange[];
  flow_states?: readonly FlowStateChange[];
}): LogLine[] {
  const lines: LogLine[] = [
    ...review.events.map((e, i) => ({ key: `e${i}`, time: toTime(e.time), text: eventText(e), reason: e.reason })),
    ...review.targets
      .flatMap((c, i) => (c.action === "fill" ? [] : [{ key: `t${i}`, time: toTime(c.time), text: targetText(c), reason: c.reason }])),
    // #325: the flow state's journaled changes (shadow), with their evidence
    ...(review.flow_states ?? []).map((f, i) => ({ key: `f${i}`, time: toTime(f.time), text: changeText(f), reason: changeReason(f) })),
  ];
  return lines.sort((a, b) => a.time - b.time);
}

// --- the 30 s flow ----------------------------------------------------------------------------------

/** One 30 s slot of the flow strip: buy − sell in USD, null where no candle was kept. */
export interface FlowBar {
  start: number;
  delta: number | null;
}

/** The last `slots` 30 s slots closed by `t`, oldest first: each candle's buy − sell volume (USD).
 * A slot with no candle stays empty (null), never zero. `closed` is how many 30 s candles are
 * closed at `t` (the cursor's count). */
export function flowBars(candles: readonly CandleData[], closed: number, slots: number): FlowBar[] {
  const shown = candles.slice(Math.max(0, closed - slots), closed);
  const last = shown.at(-1);
  if (!last) return [];
  const end = toTime(last.start);
  const byStart = new Map(shown.map((c) => [toTime(c.start), c.buy_volume - c.sell_volume]));
  return Array.from({ length: slots }, (_, i) => {
    const start = end - (slots - 1 - i) * STEP_S;
    return { start, delta: byStart.get(start) ?? null };
  });
}

/** Whether the candles carry the aggressor's side at all (an older file may not). */
export function hasFlow(candles: readonly CandleData[]): boolean {
  return candles.some((c) => c.buy_volume > 0 || c.sell_volume > 0);
}

/** The review with every list in time order (the server sends them so; the playback slices
 * prefixes, so it makes sure once). */
export function sortedReview(data: ReviewData): ReviewData {
  const by = <T>(list: readonly T[], at: (x: T) => string) => [...list].sort((a, b) => toTime(at(a)) - toTime(at(b)));
  const history = (tf: ReviewTimeframe) => ({
    ...data.candles[tf],
    candles: by(data.candles[tf].candles, (c) => c.start),
    indicators: by(data.candles[tf].indicators, (i) => i.start),
  });
  return {
    ...data,
    review: { ...data.review, events: by(data.review.events, (e) => e.time), targets: by(data.review.targets, (c) => c.time) },
    candles: { "5m": history("5m"), "30s": history("30s") },
    walls: { ...data.walls, walls: by(data.walls.walls, (w) => w.computed_at) },
  };
}
