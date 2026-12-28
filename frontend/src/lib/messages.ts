// Reading what `WS /ws/market` sends (ADR 0008). The server is trusted, but a message of
// another schema version is refused: the page then shows the stream as lost rather than
// drawing numbers it may misread.
import {
  SCHEMA_VERSION,
  type BotOrderData,
  type BotOrdersData,
  type CandleData,
  type FreshnessData,
  type IndicatorData,
  type ManualOrderData,
  type ManualStateData,
  type MarketMessage,
  type OpenTradeData,
  type RankedWallData,
  type SigmaData,
  type TradeEventData,
  type TradeStopData,
  type WallsData,
} from "../schema";

export type Parsed =
  | { ok: true; message: MarketMessage }
  | { ok: false; reason: "version" | "malformed" | "unknown-type"; detail: string };

const TIMEFRAMES = new Set(["30s", "5m", "15m", "1h"]);

export function parseMessage(text: string): Parsed {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, reason: "malformed", detail: "not JSON" };
  }
  if (!isObject(raw)) return { ok: false, reason: "malformed", detail: "not an object" };
  if (raw.v !== SCHEMA_VERSION) {
    return { ok: false, reason: "version", detail: `schema version ${String(raw.v)}` };
  }
  // `sigma` (a day with no IV), `open_trade` (no open trade), `manual_state` (#269: the bot
  // never wrote one) and `bot_orders` (the same) may carry `data: null`.
  const nullData =
    (raw.type === "sigma" ||
      raw.type === "open_trade" ||
      raw.type === "manual_state" ||
      raw.type === "bot_orders") &&
    raw.data === null;
  if (typeof raw.asset !== "string" || typeof raw.ts !== "string" || !(isObject(raw.data) || nullData)) {
    return { ok: false, reason: "malformed", detail: "no asset, ts or data" };
  }
  const data = (raw.data ?? {}) as Record<string, unknown>;
  switch (raw.type) {
    case "candle":
      if (!isCandle(data)) return bad("candle");
      return { ok: true, message: { v: 1, type: "candle", asset: raw.asset, ts: raw.ts, data } };
    case "indicator":
      if (!isIndicator(data)) return bad("indicator");
      return { ok: true, message: { v: 1, type: "indicator", asset: raw.asset, ts: raw.ts, data } };
    case "freshness":
      if (!isFreshness(data)) return bad("freshness");
      return { ok: true, message: { v: 1, type: "freshness", asset: raw.asset, ts: raw.ts, data } };
    case "walls":
      if (!isWalls(data)) return bad("walls");
      return { ok: true, message: { v: 1, type: "walls", asset: raw.asset, ts: raw.ts, data: withStable(data) } };
    case "sigma":
      if (nullData) return { ok: true, message: { v: 1, type: "sigma", asset: raw.asset, ts: raw.ts, data: null } };
      if (!isSigma(data)) return bad("sigma");
      return { ok: true, message: { v: 1, type: "sigma", asset: raw.asset, ts: raw.ts, data } };
    case "trade_event":
      if (!isTradeEvent(data)) return bad("trade_event");
      return { ok: true, message: { v: 1, type: "trade_event", asset: raw.asset, ts: raw.ts, data } };
    case "open_trade":
      if (nullData) return { ok: true, message: { v: 1, type: "open_trade", asset: raw.asset, ts: raw.ts, data: null } };
      if (!isOpenTrade(data)) return bad("open_trade");
      return { ok: true, message: { v: 1, type: "open_trade", asset: raw.asset, ts: raw.ts, data } };
    case "manual_state":
      if (nullData) return { ok: true, message: { v: 1, type: "manual_state", asset: raw.asset, ts: raw.ts, data: null } };
      if (!isManualState(data)) return bad("manual_state");
      return { ok: true, message: { v: 1, type: "manual_state", asset: raw.asset, ts: raw.ts, data } };
    case "bot_orders":
      if (nullData) return { ok: true, message: { v: 1, type: "bot_orders", asset: raw.asset, ts: raw.ts, data: null } };
      if (!isBotOrders(data)) return bad("bot_orders");
      return { ok: true, message: { v: 1, type: "bot_orders", asset: raw.asset, ts: raw.ts, data } };
    default:
      // A type this page does not draw: ignored.
      return { ok: false, reason: "unknown-type", detail: String(raw.type) };
  }
}

function bad(type: string): Parsed {
  return { ok: false, reason: "malformed", detail: `bad ${type} data` };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const numOrNull = (v: unknown): boolean => v === null || num(v);

function isCandle(d: Record<string, unknown>): d is Record<string, unknown> & CandleData {
  return (
    TIMEFRAMES.has(d.tf as string) &&
    typeof d.start === "string" &&
    ["open", "high", "low", "close", "volume", "buy_volume", "sell_volume", "volume_btc"].every(
      (k) => num(d[k]),
    ) &&
    typeof d.closed === "boolean"
  );
}

function isIndicator(d: Record<string, unknown>): d is Record<string, unknown> & IndicatorData {
  return (
    TIMEFRAMES.has(d.tf as string) &&
    typeof d.start === "string" &&
    ["vwap", "vwap_p1", "vwap_m1", "vwap_p2", "vwap_m2", "delta"].every((k) => num(d[k])) &&
    ["ema9", "sma20", "sma200", "rsi14"].every((k) => numOrNull(d[k])) &&
    Number.isInteger(d.sma200_needs) &&
    (d.swing === null || d.swing === "high" || d.swing === "low")
  );
}

function isFreshness(d: Record<string, unknown>): d is Record<string, unknown> & FreshnessData {
  return (
    ["candles_30s", "walls", "flow"].every((k) => numOrNull(d[k])) &&
    (d.stream === "live" || d.stream === "reconnecting" || d.stream === "closed") &&
    typeof d.since === "string" &&
    (d.flow_feed === undefined || d.flow_feed === null || d.flow_feed === "raw" || d.flow_feed === "100ms") &&
    (d.disk === undefined || d.disk === null || isDisk(d.disk)) &&
    (d.candle_gap === undefined || d.candle_gap === null || isCandleGap(d.candle_gap)) &&
    (d.bot_link === undefined || d.bot_link === null || isBotLink(d.bot_link))
  );
}

/** `freshness.bot_link` (#393); an older server sends none. */
function isBotLink(d: unknown): boolean {
  return isObject(d) && typeof d.connected_at === "string" && num(d.age_s) && typeof d.connected === "boolean";
}

/** `freshness.candle_gap` (#294); an older server sends none. */
function isCandleGap(d: unknown): boolean {
  return isObject(d) && typeof d.start === "string" && typeof d.end === "string" && num(d.seconds);
}

/** `freshness.disk` (#240); an older server sends none. */
function isDisk(d: unknown): boolean {
  return (
    isObject(d) &&
    num(d.free_gb) &&
    num(d.total_gb) &&
    (d.state === "ok" || d.state === "low" || d.state === "critical")
  );
}

function isRankedWall(w: unknown): w is RankedWallData {
  return (
    isObject(w) &&
    ["rank", "wall", "low", "high"].every((k) => num(w[k])) &&
    numOrNull(w.oi) &&
    numOrNull(w.gex)
  );
}

/** #249: a stable set is null (none recorded) or the same shape as the row's own walls; a
 * server from before #249 does not send the field. */
function isStableOrNone(s: unknown): boolean {
  return (
    s === undefined ||
    s === null ||
    (isObject(s) && Array.isArray(s.put) && s.put.every(isRankedWall) && Array.isArray(s.call) && s.call.every(isRankedWall))
  );
}

/** A walls row with both stable sets present (null when not sent). */
export function withStable(d: WallsData): WallsData {
  return { ...d, stable_strong: d.stable_strong ?? null, stable_safe: d.stable_safe ?? null };
}

function isWalls(d: Record<string, unknown>): d is Record<string, unknown> & WallsData {
  return (
    isStableOrNone(d.stable_strong) &&
    isStableOrNone(d.stable_safe) &&
    typeof d.computed_at === "string" &&
    (d.expiry === null || typeof d.expiry === "string") &&
    (d.regime === null || d.regime === "positive" || d.regime === "negative" || d.regime === "neutral") &&
    numOrNull(d.flip) &&
    Array.isArray(d.put) &&
    d.put.every(isRankedWall) &&
    Array.isArray(d.call) &&
    d.call.every(isRankedWall)
  );
}

function isSigma(d: Record<string, unknown>): d is Record<string, unknown> & SigmaData {
  return (
    typeof d.day === "string" &&
    ["open", "iv", "sd"].every((k) => num(d[k])) &&
    isObject(d.levels) &&
    Object.values(d.levels).every(num)
  );
}

const strOrNull = (v: unknown): boolean => v === null || typeof v === "string";

function isStop(s: unknown): s is TradeStopData {
  return isObject(s) && num(s.price) && num(s.amount);
}

const SIDES = new Set(["buy", "sell"]);

function isTradeEvent(d: Record<string, unknown>): d is Record<string, unknown> & TradeEventData {
  return (
    ["signal", "entry", "exit", "stop"].includes(d.kind as string) &&
    typeof d.time === "string" &&
    numOrNull(d.price) &&
    SIDES.has(d.side as string) &&
    typeof d.label === "string" &&
    strOrNull(d.trade_id) &&
    numOrNull(d.amount) &&
    Array.isArray(d.stops) &&
    d.stops.every(isStop) &&
    strOrNull(d.reason)
  );
}

function isOpenTrade(d: Record<string, unknown>): d is Record<string, unknown> & OpenTradeData {
  return (
    typeof d.trade_id === "string" &&
    ["watching", "building", "open"].includes(d.status as string) &&
    SIDES.has(d.side as string) &&
    typeof d.decided_at === "string" &&
    typeof d.as_of === "string" &&
    ["range_low", "range_high", "slices", "max_slices", "filled", "open"].every((k) => num(d[k])) &&
    numOrNull(d.average_entry) &&
    Array.isArray(d.stops) &&
    d.stops.every(isStop) &&
    Array.isArray(d.exits) &&
    d.exits.every(num)
  );
}

const ROLES = new Set(["entry", "stop", "target"]);
const ORDER_STATUS = new Set(["planned", "sending", "resting"]);
const SWITCHES = new Set(["trading", "pause", "flatten"]);

function isManualOrder(d: unknown): d is ManualOrderData {
  return (
    isObject(d) &&
    typeof d.label === "string" &&
    ROLES.has(d.role as string) &&
    SIDES.has(d.side as string) &&
    typeof d.type === "string" &&
    ["slice", "price", "amount", "filled"].every((k) => num(d[k])) &&
    numOrNull(d.trigger_price) &&
    ORDER_STATUS.has(d.status as string) &&
    typeof d.entry_label === "string" &&
    typeof d.pinned === "boolean" &&
    Array.isArray(d.levels)
  );
}

function isBotOrder(d: unknown): d is BotOrderData {
  return (
    isObject(d) &&
    typeof d.label === "string" &&
    typeof d.trade_id === "string" &&
    ROLES.has(d.role as string) &&
    typeof d.kind === "string" &&
    SIDES.has(d.side as string) &&
    typeof d.type === "string" &&
    ["price", "amount"].every((k) => num(d[k])) &&
    ["slice", "step", "trigger_price"].every((k) => numOrNull(d[k])) &&
    ORDER_STATUS.has(d.status as string) &&
    Array.isArray(d.levels)
  );
}

/** The bot's own resting orders: its trade's lines, read only. */
function isBotOrders(d: Record<string, unknown>): d is Record<string, unknown> & BotOrdersData {
  return (
    (d.trade_id === null || typeof d.trade_id === "string") &&
    (d.side === null || SIDES.has(d.side as string)) &&
    typeof d.stale === "boolean" &&
    Array.isArray(d.orders) &&
    d.orders.every(isBotOrder)
  );
}

/** #269's manual desk: the lines to draw and drag, the position, the book and the Auto switch. */
function isManualState(d: Record<string, unknown>): d is Record<string, unknown> & ManualStateData {
  const trade = d.trade;
  const book = d.book;
  const auto = d.auto;
  return (
    typeof d.as_of === "string" &&
    typeof d.stale === "boolean" &&
    typeof d.enabled === "boolean" &&
    typeof d.bot_trade_open === "boolean" &&
    numOrNull(d.last_price) &&
    numOrNull(d.slice_usd) &&
    num(d.max_slices) &&
    (trade === null ||
      (isObject(trade) &&
        SIDES.has(trade.side as string) &&
        ["slices", "filled", "open"].every((k) => num(trade[k])) &&
        numOrNull(trade.average_entry))) &&
    Array.isArray(d.orders) &&
    d.orders.every(isManualOrder) &&
    isObject(book) &&
    typeof book.blocked === "boolean" &&
    isObject(auto) &&
    typeof auto.on === "boolean" &&
    SWITCHES.has(auto.switch as string)
  );
}

/** Seconds since the epoch, as Lightweight Charts wants a bar's time. */
export function toTime(iso: string): number {
  return Math.floor(Date.parse(iso) / 1000);
}
