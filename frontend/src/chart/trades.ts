// The bot's trades on a chart (#109, handoff "Markers"): pure, so it is unit-tested without a
// canvas. The events come from the bot's journal as the server sends them (`trade_event`).
//
// Every marker sits at its event's price (#153), not over or under the bar: Lightweight Charts'
// `atPriceBottom` puts the marker's top edge on the price, `atPriceTop` its bottom edge, so an
// arrow's tip points at the exact fill.
//
// - signal: a blue square with its text ("Look to buy") at the decision's close price, under it
//   for a buy, over it for a sell; hovering it shows which rule fired (#122): "Look to sell:
//   rejected at the call range, positive gamma" (the decision's reason);
// - entry: a blue arrow E1-E5 at the slice's fill price; exit: an orange arrow X1-X5 (or
//   "Close") at the step's fill price, a red one for "Stop" (protective stops fired). A buy is a
//   ▲ under its price, a sell a ▼ over it: a long's entries are buys and its exits sells, a
//   short's the other way round. Hovering one names the order: "E2 · buy 14,870 USD
//   (0.3221 BTC) at 45,610.0";
// - stop: a red dashed step line per resting stop price. The stops usually share one price, but
//   after exit 1 two slices sit at break-even and the others lower, so each distinct price gets
//   its own line ("slot", by price order) and the lines join again when the stops unify. A
//   `stop` event with no stops ends every line (the trade is flat).
//
// A test trade's events (#227, `mode` "test": real testnet orders that count in no metric) have
// their own marker: the test colour and a "T·" before the label ("T·E1"), so it never rests on
// colour alone; their tooltips start "Test trade ·".
//
// An event without a price (an older journal) falls back to under or over the bar.
import type {
  LineData,
  SeriesMarker,
  SeriesMarkerBarPosition,
  SeriesMarkerPricePosition,
  UTCTimestamp,
  WhitespaceData,
} from "lightweight-charts";
import type { TradeEventData } from "../schema";
import { toTime } from "../lib/messages";
import { tokens } from "../lib/tokens";
import { formatPrice } from "./chartData";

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
    if (e.kind === "stop") return;
    if (e.kind === "signal" ? !show.signals : !show.trades) return;
    const time = barTime(e.time, step, lastBar);
    const buy = orderSide(e) === "buy";
    const at = place(buy, e.price);
    const test = e.mode === "test";
    const text = test ? `${TEST_PREFIX}${e.label}` : e.label;
    if (e.kind === "signal") {
      out.push({ ...at, id: signalId(index), time, shape: "square", color: test ? tokens.test : tokens.entry, text });
    } else {
      const color = test ? tokens.test : e.kind === "entry" ? tokens.entry : e.label === "Stop" ? tokens.stop : tokens.exit;
      const shape = buy ? "arrowUp" : "arrowDown";
      out.push({ ...at, id: tradeId(index), time, shape, color, text });
    }
  });
  return out;
}

/** Under the price for a buy, over it for a sell; under or over the bar without a price. */
function place(
  buy: boolean,
  price: number | null,
): { position: SeriesMarkerBarPosition } | { position: SeriesMarkerPricePosition; price: number } {
  if (price === null) return { position: buy ? "belowBar" : "aboveBar" };
  return { position: buy ? "atPriceBottom" : "atPriceTop", price };
}

/** The side of the order an event shows: a signal's and an entry's are the trade's, an exit's
 * the other one (a long exits by selling). */
export function orderSide(e: TradeEventData): "buy" | "sell" {
  if (e.kind !== "exit") return e.side;
  return e.side === "buy" ? "sell" : "buy";
}

/** Before a test trade's marker label (#227): "T·E1". */
export const TEST_PREFIX = "T·";

const signalId = (index: number) => `signal-${index}`;
const tradeId = (index: number) => `trade-${index}`;

const usd = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 0 });
const btc = (value: number) => value.toLocaleString("en-US", { minimumFractionDigits: 4, maximumFractionDigits: 4 });

/** An entry's or exit's tooltip (#153): "E2 · buy 14,870 USD (0.3221 BTC) at 45,610.0". The
 * amount is the order's USD (Deribit's inverse perpetual); the BTC is that USD at the fill. */
export function orderText(e: TradeEventData): string {
  const side = orderSide(e);
  if (e.price === null) return `${e.label} · ${side}`;
  const amount =
    e.amount === null || e.price <= 0 ? "" : ` ${usd(e.amount)} USD (${btc(e.amount / e.price)} BTC)`;
  return `${e.label} · ${side}${amount} at ${formatPrice(e.price)}`;
}

/** The markers' tooltips by marker id: a signal's label and the rule that fired, as the
 * decision's reason says it (#122; none without a reason), and each entry's and exit's order
 * (#153), with its reason when `reasons` (#321, the trade review). Only the markers the switches
 * draw. */
export function markerTooltips(
  events: readonly TradeEventData[],
  show: { signals: boolean; trades: boolean } = { signals: true, trades: true },
  reasons = false,
): Map<string, string> {
  const out = new Map<string, string>();
  events.forEach((e, index) => {
    const test = e.mode === "test" ? "Test trade · " : "";
    if (e.kind === "signal") {
      if (show.signals && e.reason) out.set(signalId(index), `${test}${e.label}: ${e.reason}`);
    } else if (e.kind !== "stop" && show.trades) {
      // #321: the trade review adds each fill's reason ("exit step 2", "a protective stop fired")
      const why = reasons && e.reason ? ` · ${e.reason}` : "";
      out.set(tradeId(index), `${test}${orderText(e)}${why}`);
    }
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
