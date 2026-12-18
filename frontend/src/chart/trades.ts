// The bot's trades on a chart (#109, handoff "Markers"): pure, so it is unit-tested without a
// canvas. The events come from the bot's journal as the server sends them (`trade_event`).
//
// - signal: a blue square with its text ("Look to buy"), under the bar for a buy, over it for a sell;
//   hovering it shows which rule fired (#122): "Look to sell: rejected at the call range, positive
//   gamma" or "Look to sell: close inside the call range, positive gamma" (the decision's reason);
// - entry: a blue ▲ E1–E5 under the bar; exit: an orange ▼ X1–X5 (or "Close") over it, a red one
//   for "Stop" (protective stops fired);
// - stop: a red dashed step line per resting stop price. The stops usually share one price, but
//   after exit 1 two slices sit at break-even and the others lower, so each distinct price gets
//   its own line ("slot", by price order) and the lines join again when the stops unify. A
//   `stop` event with no stops ends every line (the trade is flat).
import type { LineData, SeriesMarker, UTCTimestamp, WhitespaceData } from "lightweight-charts";
import type { TradeEventData } from "../schema";
import { toTime } from "../lib/messages";
import { tokens } from "../lib/tokens";

type Time = UTCTimestamp;
export type StopPoint = LineData<Time> | WhitespaceData<Time>;

/** The bar of a chart (its step in seconds) that holds a time, never after the last bar. */
export function barTime(iso: string, step: number, lastBar: number | null): Time {
  const t = toTime(iso);
  const bar = t - (((t % step) + step) % step);
  return (lastBar !== null && bar > lastBar ? lastBar : bar) as Time;
}

export function tradeMarkers(
  events: readonly TradeEventData[],
  step: number,
  lastBar: number | null,
  show: { signals: boolean; trades: boolean } = { signals: true, trades: true },
): SeriesMarker<Time>[] {
  const out: SeriesMarker<Time>[] = [];
  events.forEach((e, index) => {
    const time = barTime(e.time, step, lastBar);
    if (e.kind === "signal" ? !show.signals : !show.trades) return;
    if (e.kind === "signal") {
      out.push({
        id: signalId(index),
        time,
        position: e.side === "buy" ? "belowBar" : "aboveBar",
        shape: "square",
        color: tokens.entry,
        text: e.label,
      });
    } else if (e.kind === "entry") {
      out.push({ time, position: "belowBar", shape: "arrowUp", color: tokens.entry, text: e.label });
    } else if (e.kind === "exit") {
      const color = e.label === "Stop" ? tokens.stop : tokens.exit;
      out.push({ time, position: "aboveBar", shape: "arrowDown", color, text: e.label });
    }
  });
  return out;
}

const signalId = (index: number) => `signal-${index}`;

/** The signal markers' tooltips by marker id (#122): the label and the rule that fired, as the
 * decision's reason says it. A signal without a reason has no tooltip. */
export function signalTooltips(events: readonly TradeEventData[]): Map<string, string> {
  const out = new Map<string, string>();
  events.forEach((e, index) => {
    if (e.kind === "signal" && e.reason) out.set(signalId(index), `${e.label}: ${e.reason}`);
  });
  return out;
}

/** One step line per stop slot: its points, oldest first, whitespace where the slot is empty. */
export function stopLines(
  events: readonly TradeEventData[],
  step: number,
  lastBar: number | null,
): StopPoint[][] {
  // The stops at each bar: the last event of a bar wins.
  const byBar = new Map<number, number[]>();
  for (const e of events) {
    if (e.kind !== "stop") continue;
    const prices = e.stops.map((s) => s.price).sort((a, b) => a - b);
    byBar.set(barTime(e.time, step, lastBar), prices);
  }
  const bars = [...byBar.keys()].sort((a, b) => a - b);
  const slots = Math.max(0, ...[...byBar.values()].map((p) => p.length));
  const lines: StopPoint[][] = Array.from({ length: slots }, () => []);
  let current: number[] = [];
  for (const bar of bars) {
    current = byBar.get(bar) ?? [];
    for (let i = 0; i < slots; i += 1) {
      const price = current[i];
      lines[i]?.push(price === undefined ? { time: bar as Time } : { time: bar as Time, value: price });
    }
  }
  // The stops still resting reach the last bar.
  const last = bars.at(-1);
  if (lastBar !== null && last !== undefined && lastBar > last && current.length > 0) {
    current.forEach((price, i) => lines[i]?.push({ time: lastBar as Time, value: price }));
    for (let i = current.length; i < slots; i += 1) lines[i]?.push({ time: lastBar as Time });
  }
  return lines;
}
