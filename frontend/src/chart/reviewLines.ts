// The trade review's stop and target lines (#321): step lines over time, rebuilt from the
// journal (the `stop` marks and the `exit order` / `fill` changes, `lib/tradeReview.ts`). Pure.
//
// Same visual language as the live bot lines (`botPrimitive.ts`, `lib/botOrders.ts`): stops red,
// targets green, both dashed, labelled by step ("X2 SMA 20"). Unlike the live lines, which only
// show where an order rests now, these show where it rested at every moment of the trade: a
// line starts when the order is placed, steps when it moves, and ends where it was cancelled,
// filled or the trade closed. A gap stays a gap (whitespace), never a line drawn through it.
import type { TradeEventData, TradeTargetChange } from "../schema";
import { levelText } from "../lib/botOrders";
import { toTime } from "../lib/messages";
import { barTime, type StopPoint } from "./trades";

type Time = StopPoint["time"];

/** USD below which a target counts as filled (as the server's `trades.DUST`). */
export const DUST_USD = 0.5;

/** One price over time: [bar, price or null (nothing rests)], oldest first, one per bar. */
export type StepState = readonly [bar: number, price: number | null];

/** The points of a step line from its states. A line ending at bar b runs to b; a new start
 * after a gap gets a whitespace point between, so the gap is not bridged. While it still rests
 * at the end it runs to `end` (the trade's close, or the chart's last bar). */
export function stepPoints(states: readonly StepState[], step: number, end: number | null): StopPoint[] {
  const out: StopPoint[] = [];
  let price: number | null = null;
  let endedAt: number | null = null;
  for (const [bar, next] of states) {
    if (next === price) continue;
    if (next !== null) {
      if (endedAt !== null && bar > endedAt + step) out.push({ time: (endedAt + step) as Time });
      out.push({ time: bar as Time, value: next });
      endedAt = null;
    } else if (price !== null) {
      const last = out.at(-1);
      if (!last || last.time < bar) out.push({ time: bar as Time, value: price });
      endedAt = bar;
    }
    price = next;
  }
  const last = out.at(-1);
  if (price !== null && end !== null && last && end > last.time) out.push({ time: end as Time, value: price });
  return out;
}

/** The state at the end of each bar: the last change of a bar wins. */
function byBar(changes: readonly (readonly [number, number | null])[]): StepState[] {
  const bars = new Map<number, number | null>();
  for (const [bar, price] of changes) bars.set(bar, price);
  return [...bars.entries()].sort(([a], [b]) => a - b);
}

/** A target's step line. */
export interface TargetLine {
  key: string;
  /** "X1 · X2 SMA 20" (the step, then the level it rests at), or "X2" without its levels. */
  title: string;
  points: StopPoint[];
}

/** Each exit target's line: where its limit rested over the trade. `place` and `move` set the
 * price; `cancel` ends it; a `fill` takes its USD and ends it once nothing rests; `skip` (the
 * guard sent nothing) changes nothing; the trade's close ends every one. */
export function targetLines(
  changes: readonly TradeTargetChange[],
  step: number,
  lastBar: number | null,
  closedAt: number | null,
): TargetLine[] {
  const labels = new Map<string, TradeTargetChange[]>();
  for (const c of changes) labels.set(c.label, [...(labels.get(c.label) ?? []), c]);
  const end = closedAt === null ? lastBar : Math.min(barOf(closedAt, step, lastBar), lastBar ?? Infinity);
  const out: TargetLine[] = [];
  for (const [label, list] of labels) {
    const sorted = [...list].sort((a, b) => toTime(a.time) - toTime(b.time));
    let resting = 0;
    let price: number | null = null;
    let stepNo: number | null = null;
    let levels: readonly string[] = [];
    const states: [number, number | null][] = [];
    for (const c of sorted) {
      if (c.action === "skip") continue;
      if (c.action === "place" || c.action === "move") {
        if (c.price === null) continue;
        price = c.price;
        resting = c.amount ?? resting;
        stepNo = c.step ?? stepNo;
        if (c.levels.length) levels = c.levels;
      } else if (c.action === "cancel") {
        price = null;
        resting = 0;
      } else if (price !== null) {
        resting -= c.amount ?? resting;
        if (resting < DUST_USD) price = null;
      }
      states.push([barTime(c.time, step, lastBar), price]);
    }
    if (states.length === 0 || states.every(([, p]) => p === null)) continue;
    const name = stepNo !== null ? `X${stepNo}` : label;
    const level = levelText(levels); // as the live target reads: "X1 · X2 SMA 20"
    out.push({ key: label, title: level ? `${name} · ${level}` : name, points: stepPoints(byBar(states), step, end) });
  }
  return out.sort((a, b) => a.title.localeCompare(b.title));
}

/** The resting stops as step lines, one per price slot (lowest first), as `stopLines` does live,
 * but each line runs to where its stop ended. */
export function reviewStopLines(
  events: readonly TradeEventData[],
  step: number,
  lastBar: number | null,
  closedAt: number | null = null,
): StopPoint[][] {
  const stops = events.filter((e) => e.kind === "stop");
  const bars = byBarList(stops, step, lastBar);
  const slots = Math.max(0, ...bars.map(([, prices]) => prices.length));
  const end = closedAt === null ? lastBar : Math.min(barOf(closedAt, step, lastBar), lastBar ?? Infinity);
  return Array.from({ length: slots }, (_, i) =>
    stepPoints(
      bars.map(([bar, prices]) => [bar, prices[i] ?? null] as const),
      step,
      end,
    ),
  );
}

function byBarList(stops: readonly TradeEventData[], step: number, lastBar: number | null): [number, number[]][] {
  const bars = new Map<number, number[]>();
  for (const e of stops) {
    bars.set(
      barTime(e.time, step, lastBar),
      e.stops.map((s) => s.price).sort((a, b) => a - b),
    );
  }
  return [...bars.entries()].sort(([a], [b]) => a - b);
}

function barOf(seconds: number, step: number, lastBar: number | null): number {
  return barTime(new Date(seconds * 1000).toISOString(), step, lastBar);
}
