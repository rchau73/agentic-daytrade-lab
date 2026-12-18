// Messages for the unit tests, shaped as the server sends them (src/schema.ts).
import type { CandleData, FreshnessData, IndicatorData, MarketMessage } from "../schema";

export const T0 = "2026-12-18T12:00:00.000Z";

export function candle(over: Partial<CandleData> = {}): CandleData {
  return {
    tf: "5m",
    start: T0,
    open: 100_000,
    high: 100_050,
    low: 99_950,
    close: 100_020,
    volume: 2_000_000,
    buy_volume: 1_200_000,
    sell_volume: 800_000,
    volume_btc: 20,
    closed: false,
    ...over,
  };
}

export function indicator(over: Partial<IndicatorData> = {}): IndicatorData {
  return {
    tf: "5m",
    start: T0,
    ema9: 100_010,
    sma20: 99_990,
    vwap: 100_000,
    vwap_p1: 100_100,
    vwap_m1: 99_900,
    vwap_p2: 100_200,
    vwap_m2: 99_800,
    rsi14: 55,
    delta: 4,
    swing: null,
    ...over,
  };
}

export function freshness(over: Partial<FreshnessData> = {}, ts = T0): MarketMessage {
  return {
    v: 1,
    type: "freshness",
    asset: "BTC",
    ts,
    data: { candles_30s: 12, walls: 30, flow: 0.4, stream: "live", since: T0, ...over },
  };
}

export function message(data: CandleData | IndicatorData): MarketMessage {
  const type = "closed" in data ? "candle" : "indicator";
  return { v: 1, type, asset: "BTC", ts: T0, data } as MarketMessage;
}
