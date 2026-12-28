// Manual trading from the monitor (#270, PRD v3.32 E9, decision 2026-12-24): the pure rules the
// chart, the toolbar, the panels and the top bar's Auto switch read. No DOM, no fetch.
//
// The bot executes every order (#269): the page only says what a click would send, and shows the
// desk's state (`manual_state` on /ws/market). The order type comes from the price, as the bot's
// `trading/manual.py` decides it:
//   - a long above the last price is a buy-stop (stop-limit): it fills only if the price comes up
//     to it, "the move"; at or below it, a buy limit, "a region";
//   - a short mirrors it: below the last price a sell-stop, at or above it a sell limit.
// Every entry carries a stop 50 points against it and a target from the bot's exit rules (X1–X5),
// 50 points in its favour only when no level exists.
import type {
  BotAutoData,
  ManualOrderData,
  ManualResult,
  ManualStateData,
  ManualTradeData,
  TradeSide,
} from "../schema";
import { formatPnlBtc, formatPnlUsd, signed } from "./account";
import { hhmm, ZONE_LABEL } from "./time";

/** BTC-PERPETUAL's price step. */
export const TICK = 0.5;
/** The bracket's stop, this many USD against the entry (`manual_stop_points`). */
export const STOP_POINTS = 50;
/** The target when the exit rules give no level (`manual_target_points`). */
export const TARGET_POINTS = 50;
/** What the bot answers while it has a trade open (`bot/manual.py` BOT_BUSY). */
export const BOT_BUSY = "the bot has a trade open";
/** The Auto switch's tooltip when it is on: what turning it off does (the owner, 2026-12-24). */
export const AUTO_OFF_NOTE =
  "The bot takes no new trades; a trade already open finishes with its stops and exits.";
export const AUTO_ON_NOTE = "The bot takes new trades by its rules again.";

const MINUS = "−";

/** `price` on the tick grid (nearest). */
export function onTick(price: number, tick = TICK): number {
  return Math.round(Math.round(price / tick) * tick * 1e8) / 1e8;
}

/** A manual price: "47,100", "47,100.5" (decimals only when the tick needs them). */
export function priceText(price: number): string {
  return price.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 1 });
}

export type EntryKind = "stop" | "limit";

/** The order a click at `price` sends (`entry_order` of the bot): beyond the last price in the
 * trade's direction, a stop (the move); at or before it, a limit (a region). */
export function entryKind(side: TradeSide, price: number, last: number): EntryKind {
  const at = onTick(price);
  return (side === "buy" ? at > last : at < last) ? "stop" : "limit";
}

/** "buy-stop", "sell limit": an entry's type in the owner's words. */
export function kindWord(side: TradeSide, kind: EntryKind): string {
  return `${side}${kind === "stop" ? "-stop" : " limit"}`;
}

export function stopFor(side: TradeSide, entry: number): number {
  return onTick(side === "buy" ? entry - STOP_POINTS : entry + STOP_POINTS);
}

export function fallbackTarget(side: TradeSide, entry: number): number {
  return onTick(side === "buy" ? entry + TARGET_POINTS : entry - TARGET_POINTS);
}

/** The order the held key (Shift: buy, Alt: sell) or an armed button would send at the mouse. */
export interface Preview {
  side: TradeSide;
  price: number;
  kind: EntryKind;
  stop: number;
  target: number;
  /** "buy-stop 47,100 · 1 slice". */
  title: string;
  /** "stop 47,050 (50 points) · target: the rule's level, or +50 at 47,150". */
  detail: string;
}

export function preview(side: TradeSide, raw: number, last: number): Preview {
  const price = onTick(raw);
  const kind = entryKind(side, price, last);
  const stop = stopFor(side, price);
  const target = fallbackTarget(side, price);
  return {
    side,
    price,
    kind,
    stop,
    target,
    title: `${kindWord(side, kind)} ${priceText(price)} · 1 slice`,
    detail: `stop ${priceText(stop)} (${STOP_POINTS} points) · target: the rule's level, or +${TARGET_POINTS} at ${priceText(target)}`,
  };
}

// --- what the controls may do -----------------------------------------------------------------

export interface Controls {
  /** Why no new order can go (Buy, Sell, Shift/Alt + click, market); null: they can. */
  orders: string | null;
  /** Why a line cannot be moved or cancelled, or the trade flattened; null: it can. Only the
   * bot not answering stops these: a stop is never locked in place by a rule. */
  manage: string | null;
}

/** The toolbar's reason (#270 §3): the bot has a trade open, the manual daily limit, a release
 * window, stale data... as the bot states it in `disabled_reason`, or the page's own. */
export function controls(state: ManualStateData | null | undefined, streamLive: boolean): Controls {
  if (!state) {
    const why = "manual trading unavailable: no state from the bot yet";
    return { orders: why, manage: why };
  }
  if (state.stale) {
    const why = `stale data: ${state.disabled_reason ?? "the bot's state is older than 5 s"}`;
    return { orders: why, manage: why };
  }
  if (!streamLive) {
    const why = "stale data: the market stream is not live";
    return { orders: why, manage: why };
  }
  const manage = null;
  if (state.bot_trade_open) return { orders: BOT_BUSY, manage };
  if (state.book.blocked) return { orders: state.book.reason ?? "C13: the manual book's limit is reached", manage };
  if (!state.enabled) return { orders: state.disabled_reason ?? "disabled by the bot", manage };
  if (state.last_price === null) return { orders: "no last price yet", manage };
  if (state.trade && state.trade.slices >= state.max_slices) {
    return { orders: `C2: ${state.max_slices} of ${state.max_slices} slices open`, manage };
  }
  return { orders: null, manage };
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** What Flatten will do, shown on the toolbar (it asks no confirmation): "Flatten: close 3
 * slices, cancel 4 orders"; null when nothing is open. */
export function flattenSummary(state: ManualStateData | null | undefined): string | null {
  if (!state) return null;
  const slices = state.trade?.slices ?? 0;
  const orders = state.orders.length;
  if (slices === 0 && orders === 0) return null;
  const parts = [
    slices > 0 && `close ${plural(slices, "slice", "slices")}`,
    orders > 0 && `cancel ${plural(orders, "order", "orders")}`,
  ].filter(Boolean);
  return `Flatten: ${parts.join(", ")}`;
}

// --- the lines on the charts ------------------------------------------------------------------

/** A move in flight or just refused (the drag-to-move contract): the line stays at `to` with
 * "pending" until the bot confirms; refused, it goes back to `from` and shows the reason. */
export interface PendingMove {
  label: string;
  from: number;
  to: number;
  status: "pending" | "done" | "refused";
  reason: string | null;
  /** When it was sent or refused (ms, the page's clock). */
  at: number;
}

export type Moves = ReadonlyMap<string, PendingMove>;

/** A refused move's reason shows this long on its line. */
export const REFUSED_SHOWN_MS = 6000;
/** A move the bot confirmed (or did not answer in 2 s) waits this long for the state to show it. */
export const CONFIRM_WAIT_MS = 10_000;

export function startMove(moves: Moves, label: string, from: number, to: number, now: number): Map<string, PendingMove> {
  const next = new Map(moves);
  next.set(label, { label, from, to: onTick(to), status: "pending", reason: null, at: now });
  return next;
}

/** The bot's answer to a move: done or pending keeps the line where it was dropped until the
 * state shows it; refused, expired or an error puts it back, with the reason. */
export function settleMove(moves: Moves, label: string, answer: Answer, now: number): Map<string, PendingMove> {
  const next = new Map(moves);
  const move = next.get(label);
  if (!move) return next;
  const status = answer.result?.status;
  if (status === "done" || status === "pending" || (answer.http === 200 && !status)) {
    next.set(label, { ...move, status: status === "pending" ? "pending" : "done", at: now });
  } else {
    next.set(label, { ...move, status: "refused", reason: answerReason(answer), at: now });
  }
  return next;
}

/** The moves still to show after a new state: a confirmed move is dropped once the state has
 * the order at its new price (or the order is gone); a refused one after `REFUSED_SHOWN_MS`. */
export function reconcileMoves(
  moves: Moves,
  orders: readonly ManualOrderData[],
  now: number,
): Map<string, PendingMove> {
  const next = new Map<string, PendingMove>();
  for (const [label, move] of moves) {
    const order = orders.find((o) => o.label === label);
    if (!order && move.status !== "refused") continue;
    if (move.status === "refused") {
      if (now - move.at < REFUSED_SHOWN_MS) next.set(label, move);
      continue;
    }
    if (order && Math.abs(order.price - move.to) < 1e-9) continue;
    if (now - move.at > CONFIRM_WAIT_MS) continue;
    next.set(label, move);
  }
  return next;
}

export type LineRole = ManualOrderData["role"];

/** One line to draw on the 5 min and 30 s charts. */
export interface ManualLine {
  label: string;
  role: LineRole;
  price: number;
  /** "Entry 1 · buy-stop · 200 USD · 47,100". */
  text: string;
  /** "pending", "refused: …", or null. */
  note: string | null;
  refused: boolean;
  /** A pending entry: an X on its line cancels it with its bracket. */
  cancellable: boolean;
  draggable: boolean;
}

/** A target's label (#270 §2): its rule level ("X4", "X1+X2"), "pinned" once dragged, or "+50"
 * for the fallback. */
export function targetLevel(order: ManualOrderData): string {
  if (order.pinned) return "pinned";
  return order.levels.length > 0 ? order.levels.join("+") : `+${TARGET_POINTS}`;
}

export function usd(amount: number): string {
  return `${amount.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD`;
}

export function entryType(order: Pick<ManualOrderData, "side" | "type">): string {
  if (order.type === "market" || order.type === "stop_market") return `${order.side} market`;
  return kindWord(order.side, order.type === "stop_limit" ? "stop" : "limit");
}

export function lineText(order: ManualOrderData, price: number = order.price): string {
  const at = priceText(price);
  if (order.role === "entry") return `Entry ${order.slice} · ${entryType(order)} · ${usd(order.amount)} · ${at}`;
  if (order.role === "stop") return `Stop ${order.slice} · ${usd(order.amount)} · ${at}`;
  return `Target ${order.slice} · ${targetLevel(order)} · ${usd(order.amount)} · ${at}`;
}

/** The lines as drawn: each order at its price, or where a move in flight put it. Orders of an
 * entry being cancelled (`hidden`) are left out. A taken-over bot trade's (PRD E9) read "Taken
 * over · …", and its targets have an X (a target may be cancelled; a stop never, C7). */
export function manualLines(
  state: ManualStateData | null | undefined,
  moves: Moves = new Map(),
  hidden: ReadonlySet<string> = new Set(),
): ManualLine[] {
  if (!state) return [];
  const taken = !!state.taken_over;
  return state.orders
    .filter((o) => !hidden.has(o.entry_label))
    .map((order) => {
      const move = moves.get(order.label);
      const moving = move && move.status !== "refused";
      const price = moving ? move.to : order.price;
      return {
        label: order.label,
        role: order.role,
        price,
        text: taken ? `Taken over · ${lineText(order, price)}` : lineText(order, price),
        note:
          move?.status === "refused"
            ? `refused: ${move.reason ?? "no reason given"}`
            : move?.status === "pending"
              ? "pending"
              : null,
        refused: move?.status === "refused",
        cancellable: order.role === "entry" || (taken && order.role === "target"),
        draggable: true,
      };
    });
}

// --- the position ----------------------------------------------------------------------------

/** What a position line and its P&L read: the manual trade, or the bot's (its open-trade card). */
export type PositionOf = Pick<ManualTradeData, "side" | "slices" | "open" | "average_entry" | "unrealized_pnl_usd">;

/** The open manual trade's unrealised P&L in USD at `last` (the inverse perpetual: a long of
 * `open` USD from `entry` is worth `open × (last / entry − 1)` USD); the bot's own figure when
 * there is no last price yet. */
export function livePnlUsd(trade: PositionOf, last: number | null | undefined): number | null {
  const entry = trade.average_entry;
  if (entry === null || entry <= 0 || last === null || last === undefined || !(last > 0)) return trade.unrealized_pnl_usd;
  const move = last / entry - 1;
  return trade.open * (trade.side === "buy" ? move : -move);
}

/** The position line on the 5 min and 30 s charts: solid at the average entry, not draggable. */
export interface PositionLine {
  price: number;
  long: boolean;
  /** "Long 1/5 · 7,170 USD · 48,215.5 · −0.37 USD". */
  text: string;
}

/** The open manual trade's line, its P&L at `last`; null with no trade, nothing open or no entry. */
export function positionLine(state: ManualStateData | null | undefined, last: number | null | undefined): PositionLine | null {
  const trade = state?.trade;
  if (!state || !trade) return null;
  return positionLineOf(trade, state.max_slices, last, state.taken_over ? "Taken over" : null);
}

/** A position's line: solid at its average entry, "Long 2/5 · 400 USD · 48,215.5 · +1.20 USD",
 * after `prefix` when given ("Bot · Long 2/5 · …"); null with nothing open or no entry. */
export function positionLineOf(
  trade: PositionOf,
  maxSlices: number,
  last: number | null | undefined,
  prefix: string | null = null,
): PositionLine | null {
  if (!(trade.open > 0) || trade.average_entry === null) return null;
  const pnl = livePnlUsd(trade, last);
  const long = trade.side === "buy";
  return {
    price: trade.average_entry,
    long,
    text: [
      ...(prefix ? [prefix] : []),
      `${long ? "Long" : "Short"} ${trade.slices}/${maxSlices}`,
      usd(trade.open),
      priceText(trade.average_entry),
      pnl === null ? "–" : formatPnlUsd(pnl),
    ].join(" · "),
  };
}

/** The manual trade in the Open trade box: what is open, its P&L at `last`, its stops and targets. */
export interface ManualOpenView {
  side: string;
  long: boolean;
  slices: string;
  usd: string;
  entry: string;
  pnlUsd: string;
  pnlBp: string;
  stops: string;
  targets: string;
}

function pricesOf(orders: readonly ManualOrderData[], role: LineRole): string {
  const prices = [...new Set(orders.filter((o) => o.role === role).map((o) => o.price))];
  return prices.length === 0 ? "–" : prices.map(priceText).join(", ");
}

export function manualOpenView(state: ManualStateData | null | undefined, last: number | null | undefined): ManualOpenView | null {
  const trade = state?.trade;
  if (!state || !trade || !(trade.open > 0)) return null;
  const pnl = livePnlUsd(trade, last);
  const bp = pnl !== null ? (pnl / trade.open) * 10_000 : null;
  return {
    side: trade.side === "buy" ? "Long" : "Short",
    long: trade.side === "buy",
    slices: `${trade.slices}/${state.max_slices}`,
    usd: usd(trade.open),
    entry: trade.average_entry === null ? "–" : priceText(trade.average_entry),
    pnlUsd: pnl === null ? "–" : formatPnlUsd(pnl),
    pnlBp: bp === null ? "–" : `${signed(bp, 1)} bp`,
    stops: pricesOf(state.orders, "stop"),
    targets: pricesOf(state.orders, "target"),
  };
}

// --- the panels -------------------------------------------------------------------------------

export interface PositionView {
  side: string;
  long: boolean;
  slices: string;
  usd: string;
  entry: string;
  pnlUsd: string;
  pnlBp: string;
  /** "−0.5 % of B" is the C13 limit. */
  day: string;
  week: string;
}

function limitText(pnl: number | null, limit: number | null, pct: string): string {
  const now = pnl === null ? "–" : formatPnlBtc(pnl, 5);
  return limit === null ? `${now} · limit ${MINUS}${pct} % of B` : `${now} of ${formatPnlBtc(limit, 5)} (${MINUS}${pct} % of B)`;
}

/** The book's day and week against C13, with or without a trade. */
export function bookView(state: ManualStateData): { day: string; week: string } {
  return {
    day: limitText(state.book.day_pnl_btc, state.book.daily_drawdown_btc, "0.5"),
    week: limitText(state.book.week_pnl_btc, state.book.weekly_drawdown_btc, "1.5"),
  };
}

/** The manual book's daily goal (PRD v3.33): +1 % of B in BTC, not scaled with the 3x size, and
 * the day's manual P&L against it: "Goal +1 % of B: 0.0153 BTC · today 0.0049 BTC (32 %)". Shown,
 * not a lock. Null with no goal (no B, or a bot from before the goal). */
export function goalText(book: ManualStateData["book"]): string | null {
  const goal = book.goal_btc;
  if (goal === null || goal === undefined || goal <= 0) return null;
  const head = `Goal +1 % of B: ${goal.toFixed(4)} BTC`;
  const day = book.day_pnl_btc;
  if (day === null) return head;
  const today = `${Math.abs(day) < 0.00005 ? "0.0000" : `${day < 0 ? MINUS : ""}${Math.abs(day).toFixed(4)}`} BTC`;
  const progress = book.goal_progress ?? day / goal;
  const pct = Math.round(progress * 100);
  return `${head} · today ${today} (${pct < 0 ? MINUS : ""}${Math.abs(pct)} %)`;
}

/** The Position panel (#270 §3): side, slices (n of 5), USD, average entry, unrealised P&L in
 * USD and bp; null with no manual trade. */
export function positionView(state: ManualStateData | null | undefined): PositionView | null {
  const trade = state?.trade;
  if (!state || !trade) return null;
  const pnl = trade.unrealized_pnl_usd;
  const bp = pnl !== null && trade.open > 0 ? (pnl / trade.open) * 10_000 : null;
  return {
    side: trade.side === "buy" ? "Long" : "Short",
    long: trade.side === "buy",
    slices: `${trade.slices} of ${state.max_slices}`,
    usd: usd(trade.open),
    entry: trade.average_entry === null ? "–" : priceText(trade.average_entry),
    pnlUsd: pnl === null ? "–" : formatPnlUsd(pnl),
    pnlBp: bp === null ? "–" : `${signed(bp, 1)} bp`,
    ...bookView(state),
  };
}

/** An open order's bracket, for the Open orders panel: an entry's stop and target, or the entry
 * a stop or target belongs to. */
export function bracketText(order: ManualOrderData, orders: readonly ManualOrderData[]): string {
  if (order.role !== "entry") return `slice ${order.slice}${order.status === "planned" ? " · rests at the fill" : ""}`;
  const mine = orders.filter((o) => o.entry_label === order.label);
  const stop = mine.find((o) => o.role === "stop");
  const target = mine.find((o) => o.role === "target");
  return [
    stop && `stop ${priceText(stop.price)}`,
    target && `target ${priceText(target.price)} (${targetLevel(target)})`,
  ]
    .filter(Boolean)
    .join(" · ") || "–";
}

// --- answers and toasts -----------------------------------------------------------------------

/** What a POST came back with: the HTTP status, the bot's `ManualResult` (when it answered),
 * and the monitor's `detail` (a 403, a 422) or the network error. */
export interface Answer {
  http: number;
  result: ManualResult | null;
  detail: string | null;
}

export function answerReason(answer: Answer): string {
  const r = answer.result;
  if (r?.status === "expired") return r.reason ?? "expired: the bot read it more than 5 s late, not executed";
  if (r?.reason) return r.reason;
  if (r?.status === "error") return "the exchange failed";
  if (answer.http === 403) return `refused by the monitor: ${answer.detail ?? "no session"} (reload the page)`;
  if (answer.http === 0) return `the monitor did not answer: ${answer.detail ?? "network error"}`;
  return answer.detail ?? `HTTP ${answer.http}`;
}

export type ToastTone = "ok" | "info" | "warn" | "error";

export interface ToastText {
  tone: ToastTone;
  text: string;
}

/** The toast for an answer (#270 §5): every order and refusal shows one, with the price. */
export function answerToast(what: string, answer: Answer): ToastText {
  const status = answer.result?.status;
  if (status === "done") return { tone: "ok", text: `${what}: done` };
  if (status === "pending") return { tone: "info", text: `${what}: sent, waiting for the bot…` };
  if (status === "error") return { tone: "error", text: `${what}: ${answerReason(answer)}` };
  if (status === "expired") return { tone: "warn", text: `${what}: expired, not executed` };
  return { tone: "warn", text: `${what}: ${answerReason(answer)}` };
}

/** Toasts for what changed between two states: fills of entries, stops and targets, and the
 * trade's end (#270 §5). */
export function fillToasts(
  prev: ManualStateData | null | undefined,
  next: ManualStateData | null | undefined,
): ToastText[] {
  if (!prev || !next || prev.stale || next.stale) return [];
  const out: ToastText[] = [];
  const gone = prev.orders.filter((o) => !next.orders.some((n) => n.label === o.label));
  const before = prev.trade;
  const after = next.trade;
  const filledMore = (after?.filled ?? 0) > (before?.filled ?? 0) + 1e-9 || (!before && after);
  const openLess = (after?.open ?? 0) < (before?.open ?? 0) - 1e-9;
  for (const o of gone) {
    if (o.role === "entry" && filledMore) {
      out.push({ tone: "ok", text: `Entry ${o.slice} filled · ${entryType(o)} ${priceText(o.price)}` });
    } else if (o.role === "stop" && openLess) {
      out.push({ tone: "warn", text: `Stop ${o.slice} filled at ${priceText(o.price)}` });
    } else if (o.role === "target" && openLess) {
      out.push({ tone: "ok", text: `Target ${o.slice} filled at ${priceText(o.price)} (${targetLevel(o)})` });
    }
  }
  if (before && !after) {
    const taken = prev.taken_over;
    out.push({
      tone: "info",
      text: taken
        ? `Taken-over trade #${taken.trade_id} closed: in the bot's book`
        : "Manual trade closed: its orders are cancelled",
    });
  }
  return out;
}

// --- the Auto switch ---------------------------------------------------------------------------

export interface AutoView {
  label: string;
  tone: "on" | "paused" | "kill" | "unknown";
  /** What the toggle does, as its tooltip. */
  note: string;
  /** The toggle's text; null: no toggle. */
  action: string | null;
  /** The value the toggle sends. */
  next: boolean;
  /** Why the toggle is disabled; null: it is not. */
  disabled: string | null;
  /** Who changed it last, as the bot saw it. */
  by: string | null;
}

/** The top bar's Auto switch (#270, the owner's scope addition): "Auto: on", "Auto: paused since
 * 01:10 BRT", "Auto: paused, finishing trade 59…" while a bot trade is still open. */
export function autoView(
  auto: BotAutoData | null | undefined,
  botTradeOpen: boolean,
  botTradeId: string | null,
  stale: boolean,
  takenOver = false,
): AutoView {
  if (!auto) {
    return {
      label: "Auto: unknown",
      tone: "unknown",
      note: "No state from the bot yet.",
      action: null,
      next: false,
      disabled: "no state from the bot yet",
      by: null,
    };
  }
  const by = auto.by ? `by ${auto.by}` : null;
  const down = stale ? "the bot is not running: its state is older than 5 s" : null;
  if (auto.switch === "flatten") {
    return {
      label: "Auto: off · kill switch",
      tone: "kill",
      note: "The kill switch (C11) is set: the bot flattened and takes no trade. Only deploy.sh start-bot clears it.",
      action: "Turn auto on",
      next: true,
      disabled: "the kill switch is set: only deploy.sh start-bot clears it",
      by,
    };
  }
  // PRD E9: a taken-over trade stays the owner's, Auto on or off, until it closes
  const owners = takenOver && botTradeOpen ? `trade ${botTradeId ?? "the bot's trade"} taken over` : null;
  if (auto.on) {
    const note = owners ? `${AUTO_OFF_NOTE} The ${owners} stays yours: no new bot entry until it closes.` : AUTO_OFF_NOTE;
    return { label: owners ? `Auto: on · ${owners}` : "Auto: on", tone: "on", note, action: "Turn auto off", next: false, disabled: down, by };
  }
  const label = owners
    ? `Auto: paused · ${owners}`
    : botTradeOpen
    ? `Auto: paused, finishing trade ${botTradeId ?? "the bot's trade"}…`
    : auto.since
      ? `Auto: paused since ${hhmm(auto.since)} ${ZONE_LABEL}`
      : "Auto: paused";
  return { label, tone: "paused", note: AUTO_ON_NOTE, action: "Turn auto on", next: true, disabled: down, by };
}
