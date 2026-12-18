// Reading what `WS /ws/market` sends (ADR 0008). The server is trusted, but a message of
// another schema version is refused: the page then shows the stream as lost rather than
// drawing numbers it may misread.
import {
  SCHEMA_VERSION,
  type CandleData,
  type FreshnessData,
  type IndicatorData,
  type MarketMessage,
  type RankedWallData,
  type SigmaData,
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
  // `sigma` alone may carry `data: null` (a day with no IV).
  const nullData = raw.type === "sigma" && raw.data === null;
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
      return { ok: true, message: { v: 1, type: "walls", asset: raw.asset, ts: raw.ts, data } };
    case "sigma":
      if (nullData) return { ok: true, message: { v: 1, type: "sigma", asset: raw.asset, ts: raw.ts, data: null } };
      if (!isSigma(data)) return bad("sigma");
      return { ok: true, message: { v: 1, type: "sigma", asset: raw.asset, ts: raw.ts, data } };
    default:
      // A type this page does not draw yet (trade events... in later stories): ignored.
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
    ["ema9", "sma20", "rsi14"].every((k) => numOrNull(d[k])) &&
    (d.swing === null || d.swing === "high" || d.swing === "low")
  );
}

function isFreshness(d: Record<string, unknown>): d is Record<string, unknown> & FreshnessData {
  return (
    ["candles_30s", "walls", "flow"].every((k) => numOrNull(d[k])) &&
    (d.stream === "live" || d.stream === "reconnecting" || d.stream === "closed") &&
    typeof d.since === "string" &&
    (d.flow_feed === undefined || d.flow_feed === null || d.flow_feed === "raw" || d.flow_feed === "100ms")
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

function isWalls(d: Record<string, unknown>): d is Record<string, unknown> & WallsData {
  return (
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

/** Seconds since the epoch, as Lightweight Charts wants a bar's time. */
export function toTime(iso: string): number {
  return Math.floor(Date.parse(iso) / 1000);
}
