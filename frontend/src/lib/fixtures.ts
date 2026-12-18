// Messages for the unit tests, shaped as the server sends them (src/schema.ts).
import type {
  CandleData,
  FreshnessData,
  IndicatorData,
  MarketMessage,
  RankedWallData,
  SigmaData,
  WallsData,
} from "../schema";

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
    data: { candles_30s: 12, walls: 30, flow: 0.4, stream: "live", since: T0, flow_feed: "100ms", ...over },
  };
}

export function message(data: CandleData | IndicatorData): MarketMessage {
  const type = "closed" in data ? "candle" : "indicator";
  return { v: 1, type, asset: "BTC", ts: T0, data } as MarketMessage;
}

/** A wall of rank `rank` at `wall`, its range ±500, with its side's open interest and gamma. */
export function ranked(
  rank: number,
  wall: number,
  oi: number | null = 2_140,
  gex: number | null = 277_373_204,
): RankedWallData {
  return { rank, wall, low: wall - 500, high: wall + 500, oi, gex };
}

/** A walls row: the put walls at 40,000, 39,000, 38,000 and the calls at 44,000, 45,000, 46,000. */
export function walls(over: Partial<WallsData> = {}): WallsData {
  return {
    computed_at: T0,
    expiry: "2026-12-19T08:00:00.000Z",
    regime: "positive",
    flip: 42_000,
    put: [ranked(1, 40_000), ranked(2, 39_000, 900), ranked(3, 38_000, 400)],
    call: [ranked(1, 44_000), ranked(2, 45_000, 900), ranked(3, 46_000, 400)],
    ...over,
  };
}

export function sigma(over: Partial<SigmaData> = {}): SigmaData {
  return {
    day: "2026-12-18",
    open: 100_000,
    iv: 0.4,
    sd: 2_000,
    levels: { "-2": 96_000, "-1": 98_000, "0": 100_000, "1": 102_000, "2": 104_000 },
    ...over,
  };
}

export function wallsMessage(data: WallsData): MarketMessage {
  return { v: 1, type: "walls", asset: "BTC", ts: T0, data };
}

export function sigmaMessage(data: SigmaData | null): MarketMessage {
  return { v: 1, type: "sigma", asset: "BTC", ts: T0, data };
}
