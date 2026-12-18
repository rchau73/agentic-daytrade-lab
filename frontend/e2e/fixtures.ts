// A fake back end for the page: `GET /api/candles` answers from made-up candles, and
// `WS /ws/market` and `WS /ws/flow` are driven by the test (Playwright's routeWebSocket), so no
// server is needed.
import type { Page, WebSocketRoute } from "@playwright/test";
import type {
  BookData,
  CandleData,
  CandleHistory,
  IndicatorData,
  TapeTrade,
  Timeframe,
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

export function history(tf: Timeframe, count = 120): CandleHistory {
  const step = SECONDS[tf];
  const first = Math.floor(NOW / step) * step - (count - 1) * step;
  const bars = Array.from({ length: count }, (_, i) =>
    bar(tf, first + i * step, 98_600 + Math.round(40 * Math.sin(i / 5)), i < count - 1),
  );
  return {
    asset: "BTC",
    tf,
    candles: bars.map((b) => b.candle),
    indicators: bars.map((b) => b.indicator),
  };
}

export function envelope(type: string, data: object) {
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

/** Mock the API; returns the open market sockets, newest last, as the page connects. The flow
 * sockets go to `flow`: each opens with 3 trades and a book, as the server's welcome. */
export async function fakeServer(page: Page, flow: WebSocketRoute[] = []): Promise<WebSocketRoute[]> {
  await page.routeWebSocket("**/ws/flow", (ws) => {
    flow.push(ws);
    ws.send(envelope("trade", { trades: [print("w1", 0.4), print("w2", 2.0, "sell"), print("w3", 7.5)] }));
    ws.send(envelope("book", book()));
  });
  const sockets: WebSocketRoute[] = [];
  await page.route("**/api/candles?*", (route) => {
    const tf = new URL(route.request().url()).searchParams.get("tf") as Timeframe;
    return route.fulfill({ json: history(tf) });
  });
  await page.routeWebSocket("**/ws/market", (ws) => {
    sockets.push(ws);
    ws.send(freshness());
  });
  return sockets;
}
