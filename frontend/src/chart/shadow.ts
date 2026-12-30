// Defended levels and shadow trades on a chart (#179, handoff "Defended levels and shadow
// trades"): pure, so it is unit-tested without a canvas; `shadowPrimitive.ts` only paints it.
//
// - a defended level: a short line at its price, from its first test to a little after the
//   signal (to the right edge while it is new, or while its shadow trade is open), with a badge
//   at its right end, "S 46,520 · 74 · new". Its status is drawn by style and by the badge's
//   word: new and entered solid 2 px, skipped dashed, expired and invalidated dotted and faded;
// - a shadow trade, drawn like the bot's (`trades.ts`): each entry and exit on its bar at its
//   exact price, a buy as ▲ under the price and a sell as ▼ over it, the tip on the price; but
//   hollow, in the `shadow` colour and labelled "Shadow E", "Shadow partial", "Shadow stop"…;
//   its stops are dashed lines labelled "Shadow stop". A pullback slice (#222), a hypothetical
//   slice added to the live trade, is drawn the same way, its entry labelled "Shadow PB"; the flow
//   exits on the live trade (#248) too, labelled "Shadow FX", their exits "Shadow trailed target",
//   "Shadow reversal exit"...; the direction shadows (PRD v3.48) "Shadow σD" and "Shadow PA".
// Each level and mark carries its tooltip (the detector's reason, the hypothetical order).
import type { ShadowDay, ShadowSignalData, ShadowSignalStatus, ShadowTradeData } from "../schema";
import { toTime } from "../lib/messages";
import {
  entryText,
  exitSide,
  exitText,
  isEdgeExit,
  isFlowExit,
  isPhaseA,
  isPullback,
  isSigmaDefence,
  levelBadge,
  levelTooltip,
} from "../lib/shadow";
import { barTime } from "./trades";
import type { Dash } from "./levels";

/** How long an ended level (skipped, expired, invalidated) stays drawn after its signal. */
export const LEVEL_TAIL_S = 15 * 60;

export interface ShadowLevel {
  id: string;
  price: number;
  /** Seconds since the epoch. */
  from: number;
  /** Null: to the chart's right edge. */
  to: number | null;
  status: ShadowSignalStatus;
  badge: string;
  tooltip: string;
  dash: Dash;
  width: 1 | 2;
  /** The colour's opacity: an ended level is faded. */
  alpha: number;
}

export interface ShadowMark {
  id: string;
  /** The bar that holds it (the chart's timeframe). */
  time: number;
  price: number;
  /** ▲ under the price (a buy), ▼ over it (a sell). */
  shape: "arrowUp" | "arrowDown";
  text: string;
  tooltip: string;
}

export interface ShadowStop {
  id: string;
  price: number;
  from: number;
  to: number | null;
  text: string;
}

export interface ShadowModel {
  levels: ShadowLevel[];
  marks: ShadowMark[];
  stops: ShadowStop[];
}

export const EMPTY_SHADOW: ShadowModel = { levels: [], marks: [], stops: [] };

const STYLE: Record<ShadowSignalStatus, { dash: Dash; width: 1 | 2; alpha: number }> = {
  new: { dash: "solid", width: 2, alpha: 1 },
  entered: { dash: "solid", width: 2, alpha: 1 },
  skipped: { dash: "dashed", width: 1, alpha: 0.7 },
  expired: { dash: "dotted", width: 1, alpha: 0.5 },
  invalidated: { dash: "dotted", width: 1, alpha: 0.5 },
};

/** What a chart draws of the day: the levels always (every chart), the trades only when `trades`
 * (the 5 min and 30 s charts, as the bot's, #136). Nothing when the "Shadow" switch is off. */
export function buildShadow(
  day: ShadowDay | null,
  show: { shadow: boolean; trades: boolean },
  step: number,
  lastBar: number | null,
): ShadowModel {
  if (!day || !show.shadow) return EMPTY_SHADOW;
  const byId = new Map(day.trades.map((t) => [t.id, t]));
  return {
    levels: day.signals.map((s) => level(s, byId.get(s.id))),
    marks: show.trades ? day.trades.flatMap((t) => marks(t, step, lastBar)) : [],
    stops: show.trades ? day.trades.flatMap(stops) : [],
  };
}

function level(s: ShadowSignalData, trade: ShadowTradeData | undefined): ShadowLevel {
  const from = toTime(s.test_times[0] ?? s.rejection_start);
  const at = toTime(s.time);
  let to: number | null = at + LEVEL_TAIL_S;
  if (s.status === "new") to = null;
  else if (s.status === "entered") to = trade && trade.status === "closed" ? lastTime(trade) : null;
  return {
    id: `level-${s.id}`,
    price: s.level,
    from: Math.min(from, at),
    to,
    status: s.status,
    badge: levelBadge(s),
    tooltip: levelTooltip(s),
    ...STYLE[s.status],
  };
}

function lastTime(t: ShadowTradeData): number {
  const last = t.exits.at(-1);
  return toTime(last?.time ?? t.entry_time);
}

function marks(t: ShadowTradeData, step: number, lastBar: number | null): ShadowMark[] {
  const buy = t.side === "buy";
  const out: ShadowMark[] = [
    {
      id: `shadow-${t.id}-entry`,
      time: barTime(t.entry_time, step, lastBar),
      price: t.entry,
      shape: buy ? "arrowUp" : "arrowDown",
      text: entryLabel(t),
      tooltip: entryText(t),
    },
  ];
  const exitBuy = exitSide(t) === "buy";
  t.exits.forEach((e, i) =>
    out.push({
      id: `shadow-${t.id}-exit-${i}`,
      time: barTime(e.time, step, lastBar),
      price: e.price,
      shape: exitBuy ? "arrowUp" : "arrowDown",
      text: `Shadow ${e.label}`,
      tooltip: exitText(t, e, i === t.exits.length - 1),
    }),
  );
  return out;
}

/** The entry's label: "Shadow E" (a defended level), "Shadow PB", "Shadow FX", "Shadow EF", and
 * the direction shadows (PRD v3.48) "Shadow σD" (σ defence) and "Shadow PA" (phase A). */
export function entryLabel(t: ShadowTradeData): string {
  if (isPullback(t)) return "Shadow PB";
  if (isFlowExit(t)) return "Shadow FX";
  if (isEdgeExit(t)) return "Shadow EF";
  if (isSigmaDefence(t)) return "Shadow σD";
  if (isPhaseA(t)) return "Shadow PA";
  return "Shadow E";
}

/** The initial stop from the entry; a moved stop (break-even, trail) from the last exit, both to
 * the trade's end (the right edge while it is open). */
function stops(t: ShadowTradeData): ShadowStop[] {
  const from = toTime(t.entry_time);
  const to = t.status === "closed" ? lastTime(t) : null;
  const out: ShadowStop[] = [
    { id: `shadow-${t.id}-stop`, price: t.initial_stop, from, to, text: "Shadow stop" },
  ];
  if (t.stop !== t.initial_stop) {
    const moved = t.exits.length > 0 ? toTime(t.exits[0]?.time ?? t.entry_time) : from;
    out.push({ id: `shadow-${t.id}-stop-moved`, price: t.stop, from: moved, to, text: "Shadow stop (moved)" });
  }
  return out;
}

/** Every tooltip of a model, by id. */
export function shadowTooltips(model: ShadowModel): Map<string, string> {
  const out = new Map<string, string>();
  for (const l of model.levels) out.set(l.id, l.tooltip);
  for (const m of model.marks) out.set(m.id, m.tooltip);
  return out;
}
