// Generated from src/agentic_daytrade_lab/monitor/schema.py: do not edit.
// Regenerate: python -m agentic_daytrade_lab.monitor.schema_ts (CI fails when this file drifts).

export const SCHEMA_VERSION = 1;

export type Timeframe = "30s" | "5m" | "15m" | "1h";
export type StreamState = "live" | "reconnecting" | "closed";
export type SwingKind = "high" | "low";
export type TradeSide = "buy" | "sell";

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

/** One trade on Times & Trades. `amount` is in USD, as Deribit counts the perpetual. */
export interface TapeTrade {
  id: string;
  time: string;
  price: number;
  amount: number;
  amount_btc: number;
  side: TradeSide;
  large: boolean;
  block: boolean;
}

/** The trades since the last `trade` message (every 100 ms), oldest first. */
export interface TradeData {
  trades: TapeTrade[];
}

/** The order book within 3,000 USD of the mid, sizes in the coin, best level first. */
export interface BookData {
  snapshot: boolean;
  tick_size: number;
  bids: [number, number][];
  asks: [number, number][];
  added: [number, number][];
  pulled: [number, number][];
}

export interface TradeMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "trade";
  data: TradeData;
}

export interface BookMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "book";
  data: BookData;
}

export type MarketMessage = CandleMessage | IndicatorMessage | FreshnessMessage;
export type FlowMessage = TradeMessage | BookMessage;
