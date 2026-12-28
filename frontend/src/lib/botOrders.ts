// The bot's own trade on the 5 min and 30 s charts, as the manual desk's (#270) but read only:
// the pure rules the chart's `BotPrimitive` and the Open trade box read. No DOM, no fetch.
//
// The bot publishes every order of its run that rests (`bot_orders` on /ws/market, sent when they
// change): its trade's entries (the build's working stop, a re-entry, a pullback slice, the
// breakout add, with the 30 s stop entries re-armed at each close), each slice's stop and each
// exit step's target. Generic: whatever rests is drawn with its role, so a new kind of entry
// needs no change here.
//
//   - the position: solid at the average entry in the side's colour, "Bot · Long 2/5 · …" (the
//     open-trade card's figures, its P&L at the last price), as the manual one;
//   - a stop per slice, or one line for the slices whose stops share a price, counted against the
//     slices the trade entered (the owner, 2026-12-28: "3/5", not the entries' names, which never
//     matched the exits' numbers): "BOT · Stop 2/5 slices · 400 USD · 43,100 · the trade's stop";
//   - a target per exit step: "BOT · X1 · X2 SMA 20 · 200 USD · 43,759" (the step, then the level
//     its order rests at), and the runner's once X5 is taken (planned: no order rests);
//   - each resting entry, dashed at its trigger: "BOT · re-entry buy-stop · 200 USD · trigger
//     48,215.5".
//
// When the bot moves an order (the 5 min re-read of the targets, a 30 s re-arm, a stop to
// break-even), the line goes to its new price and, for `MOVE_SHOWN_MS`, a faint line stays where it
// was and its label says "moved from 43,100". The lines are never dragged and have no X: the bot
// owns them. They read "BOT" and use their own dashes, so they never pass for the owner's.
import type { BotOrderData, BotOrdersData, OpenTradeData } from "../schema";
import { entryType, positionLineOf, priceText, usd, type LineRole, type PositionLine } from "./manual";

export const BOT_PREFIX = "BOT";
/** How long a moved line keeps its "moved from" tag and its faint trail. */
export const MOVE_SHOWN_MS = 5000;

/** The bot's dashes, apart from the manual lines' (entries [6, 4], stops and targets solid). */
export const BOT_DASH = { entry: [10, 3, 2, 3], stop: [4, 3], target: [4, 3] } as const satisfies Record<
  LineRole,
  readonly number[]
>;

/** What each exit level is (`trading/exits.py`, PRD E4 §5). */
export const LEVEL_NAMES: Readonly<Record<string, string>> = {
  X1: "EMA 9",
  X2: "SMA 20",
  X3: "VWAP",
  X4: "swing",
  X5: "wall range",
  // PRD v3.42's wall ladder (`trading/exits.py` WALL_LADDER): the next ranges' levels
  "X5-edge": "next range edge",
  "X5-wall": "next wall",
  "X6-edge": "range after edge",
  "X6-wall": "range after wall",
  X6: "range after",
};

/** "X2 SMA 20"; merged levels "X1 EMA 9 + X2 SMA 20"; none: "". */
export function levelText(levels: readonly string[]): string {
  return levels
    .filter((l) => l !== "runner")
    .map((l) => (LEVEL_NAMES[l] ? `${l} ${LEVEL_NAMES[l]}` : l))
    .join(" + ");
}

/** A move the bot made: the order's label, where it was and where it went, when it was seen
 * (the page's monotonic ms). */
export interface BotMove {
  label: string;
  from: number;
  to: number;
  at: number;
}

export type BotMoves = ReadonlyMap<string, BotMove>;

/** The moves to show after a new `bot_orders`: each order now at another price than before is a
 * move (from where the last message had it); a move already shown stays until `MOVE_SHOWN_MS`
 * while its order is still where it went. */
export function trackBotMoves(
  prev: BotOrdersData | null | undefined,
  next: BotOrdersData | null | undefined,
  moves: BotMoves,
  now: number,
): Map<string, BotMove> {
  const out = new Map<string, BotMove>();
  const was = new Map((prev?.orders ?? []).map((o) => [o.label, o.price]));
  for (const order of next?.orders ?? []) {
    const before = was.get(order.label);
    const shown = moves.get(order.label);
    if (before !== undefined && Math.abs(before - order.price) > 1e-9) {
      // moved again while still tagged: keep where it first was, so the trail shows the whole move
      const from = shown && now - shown.at < MOVE_SHOWN_MS ? shown.from : before;
      out.set(order.label, { label: order.label, from, to: order.price, at: now });
    } else if (shown && now - shown.at < MOVE_SHOWN_MS && Math.abs(shown.to - order.price) < 1e-9) {
      out.set(order.label, shown);
    }
  }
  return out;
}

/** The moves still shown at `now` (none once each is `MOVE_SHOWN_MS` old). */
export function liveMoves(moves: BotMoves, now: number): BotMove[] {
  return [...moves.values()].filter((m) => now - m.at < MOVE_SHOWN_MS);
}

/** One of the bot's lines on the 5 min and 30 s charts. Read only: no drag, no X. */
export interface BotLine {
  key: string;
  role: LineRole;
  price: number;
  /** "BOT · Stop 2/5 slices · 400 USD · 43,100 · the trade's stop". */
  text: string;
  /** "moved from 43,100" for `MOVE_SHOWN_MS` after the bot moved it; null otherwise. */
  note: string | null;
  /** Where it was before the move (a faint trail), null when it did not move. */
  from: number | null;
  /** The trail's strength, 1 just after the move down to 0 at `MOVE_SHOWN_MS`. */
  fade: number;
  dash: readonly number[];
  /** Never dragged, never cancelled from the chart: the bot owns its orders. */
  readOnly: true;
}

/** "re-entry buy-stop", "entry buy limit": an entry in the owner's words, with its kind. */
export function botEntryWord(order: Pick<BotOrderData, "kind" | "side" | "type">): string {
  return `${order.kind} ${entryType(order)}`;
}

function prefixOf(data: BotOrdersData): string {
  return data.stale ? `${BOT_PREFIX} (stale)` : BOT_PREFIX;
}

/** A target's text: "BOT · X1 · X2 SMA 20 · 200 USD · 43,759"; the runner's "BOT · Runner ·
 * planned · 49,000 · a 5-minute close in or past … sells the rest". */
export function targetText(order: BotOrderData, prefix = BOT_PREFIX): string {
  const at = priceText(order.price);
  if (order.kind === "runner") {
    return [prefix, "Runner", "planned", at, order.reason].filter(Boolean).join(" · ");
  }
  const level = levelText(order.levels);
  const amount = order.amount > 0 ? usd(order.amount) : null;
  const sending = order.status === "sending" ? "sending" : null;
  return [prefix, order.name ?? `X${order.step ?? "?"}`, level || null, amount, at, sending].filter(Boolean).join(" · ");
}

/** An entry's text: "BOT · re-entry buy-stop · 200 USD · trigger 48,215.5"; a limit "… · 48,200". */
export function entryText(order: BotOrderData, prefix = BOT_PREFIX): string {
  const at = order.trigger_price !== null ? `trigger ${priceText(order.trigger_price)}` : priceText(order.price);
  const sending = order.status === "sending" ? "sending" : null;
  return [prefix, botEntryWord(order), usd(order.amount), at, sending].filter(Boolean).join(" · ");
}

/** How many slices a stop covers, against the slices the trade entered: "2/5 slices", "1/4
 * slices"; with `entered` unknown, "2 slices" ("1 slice"). */
export function sliceCount(open: number, entered: number | null = null): string {
  if (entered !== null && entered >= open) return `${open}/${entered} slices`;
  return `${open} ${open === 1 ? "slice" : "slices"}`;
}

/** The stops of the slices at one price, as one line: "BOT · Stop 2/5 slices · 400 USD · 43,100 ·
 * the trade's stop" (each reason once, in slice order); `entered` the slices the trade entered. */
export function stopText(stops: readonly BotOrderData[], prefix = BOT_PREFIX, entered: number | null = null): string {
  const sorted = [...stops].sort((a, b) => (a.slice ?? 0) - (b.slice ?? 0));
  const amount = sorted.reduce((sum, s) => sum + s.amount, 0);
  const reasons = [...new Set(sorted.map((s) => s.reason).filter((r): r is string => !!r))];
  const price = sorted[0]?.price ?? 0;
  return [prefix, `Stop ${sliceCount(sorted.length, entered)}`, usd(amount), priceText(price), ...reasons].join(" · ");
}

/** The orders the charts draw: the open bot trade's only (none with no trade). */
function tradeOrders(data: BotOrdersData | null | undefined): BotOrderData[] {
  if (!data || data.trade_id === null) return [];
  return data.orders.filter((o) => o.trade_id === data.trade_id);
}

/** The bot's lines at `now`: its stops (one per price), its targets and its resting entries, each
 * with its "moved from" tag while a move is fresh. None with no bot trade. `entered`: the slices
 * the open trade entered (its card's `slices`), for the stops' "2/5". */
export function botLines(
  data: BotOrdersData | null | undefined,
  moves: BotMoves = new Map(),
  now = 0,
  entered: number | null = null,
): BotLine[] {
  const orders = tradeOrders(data);
  if (!data || orders.length === 0) return [];
  const prefix = prefixOf(data);
  const moved = (labels: readonly string[]) => {
    const fresh = labels
      .map((l) => moves.get(l))
      .filter((m): m is BotMove => m !== undefined && now - m.at < MOVE_SHOWN_MS);
    return fresh[0] ?? null;
  };
  const line = (key: string, role: LineRole, price: number, text: string, labels: readonly string[]): BotLine => {
    const move = moved(labels);
    return {
      key,
      role,
      price,
      text,
      note: move ? `moved from ${priceText(move.from)}` : null,
      from: move ? move.from : null,
      fade: move ? Math.max(0, 1 - (now - move.at) / MOVE_SHOWN_MS) : 0,
      dash: BOT_DASH[role],
      readOnly: true,
    };
  };
  const out: BotLine[] = [];
  const stops = new Map<number, BotOrderData[]>();
  for (const order of orders) {
    if (order.role !== "stop") continue;
    stops.set(order.price, [...(stops.get(order.price) ?? []), order]);
  }
  for (const [price, group] of stops) {
    const labels = group.map((s) => s.label);
    out.push(line(`stop@${price}`, "stop", price, stopText(group, prefix, entered), labels));
  }
  for (const order of orders) {
    if (order.role === "target") out.push(line(order.label, "target", order.price, targetText(order, prefix), [order.label]));
    if (order.role === "entry") out.push(line(order.label, "entry", order.price, entryText(order, prefix), [order.label]));
  }
  return out;
}

/** The bot's position line: "Bot · Long 2/5 · 400 USD · 43,525.9 · +0.37 USD", solid at the
 * average entry, its P&L at `last`; null with no trade or nothing open. */
export function botPositionLine(trade: OpenTradeData | null | undefined, last: number | null | undefined): PositionLine | null {
  if (!trade) return null;
  return positionLineOf({ ...trade, unrealized_pnl_usd: null }, trade.max_slices, last, "Bot");
}

/** The bot's orders in the Open trade box, as the manual block lists its own. */
export interface BotOrdersView {
  stops: string[];
  targets: string[];
  entries: string[];
}

/** The box's lines: "Stop 2/5 slices · 400 USD · 43,100 · the trade's stop", "Exit 1 · X2 SMA
 * 20 · 200 USD · 43,759", "re-entry buy-stop · 200 USD · trigger 48,215.5"; null with no bot
 * trade. `entered`: the slices the trade entered. */
export function botOrdersView(data: BotOrdersData | null | undefined, entered: number | null = null): BotOrdersView | null {
  const orders = tradeOrders(data);
  if (!data || data.trade_id === null) return null;
  const strip = (text: string) => text.replace(/^BOT · /, "");
  const stops = new Map<number, BotOrderData[]>();
  for (const order of orders) if (order.role === "stop") stops.set(order.price, [...(stops.get(order.price) ?? []), order]);
  return {
    stops: [...stops.entries()]
      .sort(([a], [b]) => b - a)
      .map(([, group]) => strip(stopText(group, BOT_PREFIX, entered))),
    targets: orders
      .filter((o) => o.role === "target")
      .sort((a, b) => (a.step ?? 99) - (b.step ?? 99))
      // #347: "Exit 1 · X5-edge next range edge · …": the exit's number, then its level (the
      // chart's label keeps the bot's own name)
      .map((o) => strip(targetText(o.step !== null && o.kind !== "runner" ? { ...o, name: `Exit ${o.step}` } : o))),
    entries: orders.filter((o) => o.role === "entry").map((o) => strip(entryText(o))),
  };
}
