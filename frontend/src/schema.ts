// Generated from src/agentic_daytrade_lab/monitor/schema.py: do not edit.
// Regenerate: python -m agentic_daytrade_lab.monitor.schema_ts (CI fails when this file drifts).

export const SCHEMA_VERSION = 1;

export type Timeframe = "30s" | "5m" | "15m" | "1h";
export type StreamState = "live" | "reconnecting" | "closed";
export type SwingKind = "high" | "low";

/** One candle; `closed` is false while it is still forming. */
export interface CandleData {
  tf: Timeframe;
  start: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  buy_volume: number;
  sell_volume: number;
  volume_btc: number;
  closed: boolean;
}

/** The indicators of the candle that starts at `start`, from `data/indicators.py`. */
export interface IndicatorData {
  tf: Timeframe;
  start: string;
  ema9: number | null;
  sma20: number | null;
  vwap: number;
  vwap_p1: number;
  vwap_m1: number;
  vwap_p2: number;
  vwap_m2: number;
  rsi14: number | null;
  delta: number;
  swing: SwingKind | null;
}

/** The age in seconds of each feed C10 reads (None: never seen), and the stream's state. */
export interface FreshnessData {
  candles_30s: number | null;
  walls: number | null;
  flow: number | null;
  stream: StreamState;
  since: string;
}

export interface CandleMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "candle";
  data: CandleData;
}

export interface IndicatorMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "indicator";
  data: IndicatorData;
}

export interface FreshnessMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "freshness";
  data: FreshnessData;
}

/** `GET /api/candles`: the window's candles and their indicators, oldest first. */
export interface CandleHistory {
  asset: string;
  tf: Timeframe;
  candles: CandleData[];
  indicators: IndicatorData[];
}

/** `GET /api/health`: the server answers, and the state of its Deribit stream. */
export interface Health {
  asset: string;
  stream: StreamState;
}

export type MarketMessage = CandleMessage | IndicatorMessage | FreshnessMessage;
