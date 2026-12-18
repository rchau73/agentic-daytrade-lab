// A fake back end for the page: `GET /api/candles` answers from made-up candles, and
// `WS /ws/market` and `WS /ws/flow` are driven by the test (Playwright's routeWebSocket), so no
// server is needed.
import type { Page, WebSocketRoute } from "@playwright/test";
import type {
  BookData,
  CandleData,
  CandleHistory,
  IndicatorData,
  RankedWallData,
  SigmaData,
  TapeTrade,
  Timeframe,
  WallsData,
} from "../src/schema";

const SECONDS: Record<Timeframe, number> = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 };
export const NOW = Date.UTC(2026, 11, 18, 14, 0) / 1000;

function iso(seconds: number): string {
  return new Date(seconds * 1000).toISOString();
}

export function bar(tf: Timeframe, start: number, close: number, closed = true) {
  const candle: CandleData = {
    tf,
    start: iso(start),
    open: close - 10,
    high: close + 15,
    low: close - 20,
    close,
    volume: 1_000_000,
    buy_volume: 600_000,
    sell_volume: 400_000,
    volume_btc: 10,
    closed,
  };
  const indicator: IndicatorData = {
    tf,
    start: iso(start),
    ema9: close - 5,
    sma20: close - 8,
    vwap: close - 3,
    vwap_p1: close + 40,
    vwap_m1: close - 40,
    vwap_p2: close + 80,
    vwap_m2: close - 80,
    rsi14: 55,
    delta: 2,
    swing: null,
  };
  return { candle, indicator };
}

/** Made-up candles around 98,600; with `last`, shifted so the last close is exactly `last`. */
export function history(tf: Timeframe, count = 120, last?: number): CandleHistory {
  const step = SECONDS[tf];
  const first = Math.floor(NOW / step) * step - (count - 1) * step;
  const wave = (i: number) => Math.round(40 * Math.sin(i / 5));
  const base = last === undefined ? 98_600 : last - wave(count - 1);
  const bars = Array.from({ length: count }, (_, i) =>
    bar(tf, first + i * step, base + wave(i), i < count - 1),
  );
  return {
    asset: "BTC",
    tf,
    candles: bars.map((b) => b.candle),
    indicators: bars.map((b) => b.indicator),
  };
}

export function envelope(type: string, data: object | null) {
  return JSON.stringify({ v: 1, type, asset: "BTC", ts: iso(NOW), data });
}

export function freshness(stream = "live", candles = 5) {
  return envelope("freshness", {
    candles_30s: candles,
    walls: 20,
    flow: 0.3,
    stream,
    since: iso(NOW - 3600),
  });
}

export const MID = 98_620;

/** A trade as `/ws/flow` sends it. */
export function print(id: string, btc: number, side: "buy" | "sell" = "buy", price = MID): TapeTrade {
  return {
    id,
    time: iso(NOW - 30),
    price,
    amount: btc * price,
    amount_btc: btc,
    side,
    large: btc >= 20,
    block: false,
  };
}

/** A book around MID: `count` levels a side, 0.5 apart, sizes 1 to 30 BTC. */
export function book(count = 40, over: Partial<BookData> = {}): BookData {
  const size = (i: number) => 1 + ((i * 7) % 30);
  return {
    snapshot: true,
    tick_size: 0.5,
    bids: Array.from({ length: count }, (_, i): [number, number] => [MID - 0.5 * (i + 1), size(i)]),
    asks: Array.from({ length: count }, (_, i): [number, number] => [MID + 0.5 * i, size(i + 3)]),
    added: [],
    pulled: [],
    ...over,
  };
}

function ranked(rank: number, wall: number, half = 80): RankedWallData {
  return { rank, wall, dominance: 2_140 / rank, low: wall - half, high: wall + half };
}

/** Walls around the made-up candles (98,560–98,640): the main put wall's range covers them. */
export function wallsRow(minutesAgo: number, put = 98_560, call = 98_800): WallsData {
  return {
    computed_at: iso(NOW - minutesAgo * 60),
    expiry: iso(NOW + 18 * 3600),
    regime: "negative",
    flip: 98_700,
    put: [ranked(1, put), ranked(2, put - 260), ranked(3, put - 360)],
    call: [ranked(1, call), ranked(2, call + 200), ranked(3, call + 300)],
  };
}

export const NO_WALLS: WallsData = {
  computed_at: iso(NOW),
  expiry: null,
  regime: null,
  flip: null,
  put: [],
  call: [],
};

/** Today's σ: the open at 98,600 and 1σ of 20 USD, so the σ lines cross the candles. */
export const SIGMA: SigmaData = {
  day: iso(NOW).slice(0, 10),
  open: 98_600,
  iv: 0.0074,
  sd: 20,
  levels: { "-2": 98_560, "-1": 98_580, "0": 98_600, "1": 98_620, "2": 98_640 },
};

export interface Levels {
  /** The walls history (`GET /api/walls`); the last one is also sent on connect. */
  walls: WallsData[];
  sigma: SigmaData | null;
}

/** One row a minute for the last 6 hours, as the recorder writes them; the main put wall moved
 * from 98,540 to 98,560 an hour ago. */
export const LEVELS: Levels = {
  walls: Array.from({ length: 360 }, (_, i) => 360 - i).map((ago) =>
    wallsRow(ago, ago > 60 ? 98_540 : 98_560),
  ),
  sigma: SIGMA,
};

/** Mock the API; returns the open market sockets, newest last, as the page connects. The flow
 * sockets go to `flow`: each opens with 3 trades and a book, as the server's welcome. The market
 * socket opens with the age, the latest walls and the day's σ of `levels`; `GET /api/walls`
 * answers with the walls before it. */
export async function fakeServer(
  page: Page,
  flow: WebSocketRoute[] = [],
  levels: Levels = LEVELS,
  /** The last price of every chart's history (default: the made-up 98,561). */
  last?: number,
): Promise<WebSocketRoute[]> {
  await page.routeWebSocket("**/ws/flow", (ws) => {
    flow.push(ws);
    ws.send(envelope("trade", { trades: [print("w1", 0.4), print("w2", 2.0, "sell"), print("w3", 7.5)] }));
    ws.send(envelope("book", book()));
  });
  const sockets: WebSocketRoute[] = [];
  await page.route("**/api/walls*", (route) =>
    route.fulfill({ json: { asset: "BTC", walls: levels.walls.slice(0, -1) } }),
  );
  await page.route("**/api/candles?*", (route) => {
    const tf = new URL(route.request().url()).searchParams.get("tf") as Timeframe;
    return route.fulfill({ json: history(tf, 120, last) });
  });
  await page.routeWebSocket("**/ws/market", (ws) => {
    sockets.push(ws);
    ws.send(freshness());
    ws.send(envelope("walls", levels.walls.at(-1) ?? NO_WALLS));
    ws.send(envelope("sigma", levels.sigma));
  });
  return sockets;
}
