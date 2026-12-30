// A fake back end for the page: `GET /api/candles` answers from made-up candles, and
// `WS /ws/market`, `WS /ws/flow` and `WS /ws/account` are driven by the test (Playwright's routeWebSocket), so no
// server is needed.
import type { Page, WebSocketRoute } from "@playwright/test";
import type {
  AccountData,
  BookData,
  CandleData,
  CandleHistory,
  IndicatorData,
  MacroData,
  RankedWallData,
  RegimeData,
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

/** #416: the SMA200 starts at the 200th bar; `index` is the bar's place in its history (from 0).
 * Before it, none and how many more bars it needs. */
export const SMA200_BARS = 200;

export function bar(tf: Timeframe, start: number, close: number, closed = true, index = SMA200_BARS - 1) {
  const needs = Math.max(0, SMA200_BARS - (index + 1));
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
    sma200: needs === 0 ? close - 25 : null,
    sma200_needs: needs,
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
    bar(tf, first + i * step, base + wave(i), i < count - 1, i),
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
    flow_feed: "100ms",
    stream,
    since: iso(NOW - 3600),
  });
}

export const MID = 98_620;

let seq = 0;

/** A trade as `/ws/flow` sends it: 30 s before NOW, each one a millisecond after the last, so
 * each is its own print unless `at` (ms since the epoch) puts several in one millisecond. */
export function print(id: string, btc: number, side: "buy" | "sell" = "buy", price = MID, at?: number): TapeTrade {
  seq += 1;
  return {
    id,
    seq,
    time: new Date(at ?? (NOW - 30) * 1000 + seq).toISOString(),
    price,
    amount: btc * price,
    amount_btc: btc,
    side,
    large: btc >= 20,
    block: false,
  };
}

/** The server's day so far (#113): it counts the welcome's three trades and more. */
export const DAY_DELTA = {
  day: "2026-12-18",
  since: "2026-12-18T00:00:00.000Z",
  net: [
    [40, 0.4],
    [200, -2],
    [750, 7.5],
  ],
};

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
  return { rank, wall, low: wall - half, high: wall + half, oi: 2_140 / rank, gex: 277_000_000 / rank };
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
    // #249: the stable walls in shadow; the strong set's rank 1 a strike away from today's
    stable_strong: {
      put: [ranked(1, put - 100), ranked(2, put)],
      call: [ranked(1, call + 100), ranked(2, call)],
    },
    stable_safe: null,
  };
}

export const NO_WALLS: WallsData = {
  computed_at: iso(NOW),
  expiry: null,
  regime: null,
  flip: null,
  put: [],
  call: [],
  stable_strong: null,
  stable_safe: null,
};

/** Today's σ: the open at 98,600 and 1σ of 20 USD, so the σ lines cross the candles. */
export const SIGMA: SigmaData = {
  day: iso(NOW).slice(0, 10),
  open: 98_600,
  iv: 0.0074,
  sd: 20,
  levels: { "-2": 98_560, "-1": 98_580, "0": 98_600, "1": 98_620, "2": 98_640 },
  open_pct: {
    "+2.0": 100_572,
    "+1.5": 100_079,
    "+1.0": 99_586,
    "+0.5": 99_093,
    "-0.5": 98_107,
    "-1.0": 97_614,
    "-1.5": 97_121,
    "-2.0": 96_628,
  },
  late: false,
  iv_at: `${iso(NOW).slice(0, 10)}T00:00:00.000Z`,
};

/** #157, "the levels on the chart": the issue's open 45,709.5 and its % levels, as the server
 * sends them (1σ 2.5 %, so every % level sits inside 1σ, as on 2026-12-19). */
export const ISSUE_SIGMA: SigmaData = {
  ...SIGMA,
  open: 45_709.5,
  iv: 0.4776,
  sd: 1_142.7,
  levels: { "-2": 43_424.1, "-1": 44_566.8, "0": 45_709.5, "1": 46_852.2, "2": 47_994.9 },
  open_pct: {
    "+2.0": 46_623.7,
    "+1.5": 46_395.1,
    "+1.0": 46_166.6,
    "+0.5": 45_938.0,
    "-0.5": 45_481.0,
    "-1.0": 45_252.4,
    "-1.5": 45_023.9,
    "-2.0": 44_795.3,
  },
};

/** #119: the same σ recorded late, after a restart at 14:04 UTC (11:04 BRT). */
export const LATE_SIGMA: SigmaData = { ...SIGMA, late: true, iv_at: iso(NOW + 4 * 60) };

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

/** The `account` message with no key (the server's "no key" state). */
export function account(over: Partial<AccountData> = {}): string {
  const data: AccountData = {
    connected: false,
    status: "account not connected: no read-only Deribit key (DERIBIT_READ_CLIENT_ID and DERIBIT_READ_CLIENT_SECRET)",
    environment: null,
    balance: null,
    balance_coin: null,
    currency: "BTC",
    b: null,
    margin_band_pct: null,
    im_rate: null,
    day_pnl: null,
    week_pnl: null,
    day_pnl_pct: null,
    week_pnl_pct: null,
    open_pnl_usd: null,
    realized_pnl_usd: null,
    open_pnl_pct: null,
    realized_pnl_pct: null,
    day_limit: 0.5,
    day_target: 1,
    week_limit: 1.5,
    week_goal: 3,
    day_limit_usd: null,
    day_target_usd: null,
    week_limit_usd: null,
    week_goal_usd: null,
    to_day_target: null,
    to_day_limit: null,
    to_week_goal: null,
    to_week_limit: null,
    day_limit_reached: null,
    missing: ["No book for 2026-12-18: the books service records the balance at 00:00 UTC"],
    flags: [],
    book_late: false,
    book_taken_at: null,
    as_of: null,
    b_btc: null,
    index_usd: null,
    day_pnl_btc: null,
    week_pnl_btc: null,
    open_pnl_btc: null,
    realized_pnl_btc: null,
    day_limit_btc: null,
    day_target_btc: null,
    week_limit_btc: null,
    week_goal_btc: null,
    to_day_target_btc: null,
    to_day_limit_btc: null,
    to_week_goal_btc: null,
    to_week_limit_btc: null,
    size_factor: null,
    size_reason: null,
    trading_mode: null,
    account_day_pnl_btc: null,
    account_day_pnl: null,
    test_day_pnl_btc: null,
    test_day_pnl: null,
    test_week_pnl_btc: null,
    test_week_pnl: null,
    ...over,
  };
  return envelope("account", data);
}

/** The `regime` message: unknown (no walls) unless given. */
export function regime(over: Partial<RegimeData> = {}): string {
  const data: RegimeData = {
    regime: null,
    flip: null,
    spot: null,
    distance: null,
    distance_pct: null,
    computed_at: null,
    expiry: null,
    reason: "No walls yet: the first walls are computed at the next full minute",
    ...over,
  };
  return envelope("regime", data);
}

/** What the fake `/ws/account` does: its sockets go to `sockets` as the page connects, and each
 * opens with `welcome` (no key and no walls by default). */
export interface AccountServer {
  sockets?: WebSocketRoute[];
  welcome?: string[];
}

/** Mock the API; returns the open market sockets, newest last, as the page connects. The flow
 * sockets go to `flow`: each opens with 3 trades, the day's delta and a book, as the server's welcome. The market
 * socket opens with the age, the latest walls and the day's σ of `levels`, and no open trade; `GET /api/walls`
 * answers with the walls before it. `/ws/account` follows `accountServer`. */
/** #350: `GET /api/macro` before any source has sent a bar: every pane waiting. */
export function macroWaiting(): MacroData {
  const keys = [
    ["DVOL", "dvol", "DVOL", "price", "index pts"],
    ["VIX", "vix", "VIX", "price", "index pts"],
    ["DXY", "dxy", "DXY", "price", "index pts"],
    ["US02Y", "yields", "US 2y", "price", "%"],
    ["US05Y", "yields", "US 5y", "price", "%"],
    ["US10Y", "yields", "US 10y", "price", "%"],
    ["IBIT", "etf", "IBIT", "volume", "shares"],
    ["FBTC", "etf", "FBTC", "volume", "shares"],
  ] as const;
  return {
    start: iso(NOW - 86_400),
    end: iso(NOW + 60),
    as_of: iso(NOW),
    series: keys.map(([key, pane, label, kind, unit]) => ({
      key, pane, label, kind, unit, source: null, bars: [], last_start: null, age_s: null, stale: false,
      stale_after_s: 900, market_open: true, change_30m: null, rho_24h: null, rho_n: 0,
      waiting: "waiting for TradingView alerts (docs/operations/tradingview-webhook.md)", note: null, closed: [],
    })),
  };
}

/** The token `fakeServer` hands out on GET /api/manual/session (#370). */
export const SESSION_TOKEN = "tok-e2e";

export async function fakeServer(
  page: Page,
  flow: WebSocketRoute[] = [],
  levels: Levels = LEVELS,
  /** The last price of every chart's history (default: the made-up 98,561). */
  last?: number,
  accountServer: AccountServer = {},
): Promise<WebSocketRoute[]> {
  const welcome = accountServer.welcome ?? [account(), regime()];
  await page.routeWebSocket("**/ws/account", (ws) => {
    accountServer.sockets?.push(ws);
    for (const message of welcome) ws.send(message);
  });
  await page.routeWebSocket("**/ws/flow", (ws) => {
    flow.push(ws);
    // 30 s old at fixed times: not shifted by the prints earlier tests in this worker made (`seq`)
    const at = (NOW - 30) * 1000;
    ws.send(envelope("trade", { trades: [print("w1", 0.4, "buy", MID, at + 1), print("w2", 2.0, "sell", MID, at + 2), print("w3", 7.5, "buy", MID, at + 3)] }));
    ws.send(envelope("day_delta", DAY_DELTA));
    ws.send(envelope("book", book()));
  });
  const sockets: WebSocketRoute[] = [];
  await page.route("**/api/walls*", (route) =>
    route.fulfill({ json: { asset: "BTC", walls: levels.walls.slice(0, -1) } }),
  );
  // #179: no defended level unless a test routes its own day (a later route wins)
  await page.route("**/api/shadow?*", (route) =>
    route.fulfill({
      json: { asset: "BTC", day: iso(NOW).slice(0, 10), journal_found: true, signals: [], trades: [], as_of: iso(NOW), touch_pct: 0.03, delta_turn_seconds: 10, absorption_volume_ratio: 1.5, decisions: [] },
    }),
  );
  // #247: no volume profile yet unless a test routes its own (a later route wins)
  await page.route("**/api/volume-profile", (route) =>
    route.fulfill({
      json: { asset: "BTC", as_of: iso(NOW), found: false, anchor_time: null, anchor_price: null, anchor_kind: null, ranges_crossed: null, close: null, bin: null, poc: null, va_low: null, va_high: null, node_low: null, node_high: null, position: null, bins: [] },
    }),
  );
  // #390: no day profile yet unless a test routes its own (a later route wins)
  await page.route("**/api/volume-profile/day", (route) =>
    route.fulfill({
      json: { asset: "BTC", as_of: iso(NOW), found: false, anchor_time: null, anchor_price: null, anchor_kind: null, ranges_crossed: null, close: null, bin: null, poc: null, va_low: null, va_high: null, node_low: null, node_high: null, position: null, bins: [] },
    }),
  );
  // #396: the trade playback's reads, as of a time (`?at=`): none unless a test routes its own
  for (const route of ["**/api/volume-profile?*", "**/api/volume-profile/day?*"]) {
    await page.route(route, (r) =>
      r.fulfill({
        json: { asset: "BTC", as_of: iso(NOW), found: false, anchor_time: null, anchor_price: null, anchor_kind: null, ranges_crossed: null, close: null, bin: null, poc: null, va_low: null, va_high: null, node_low: null, node_high: null, position: null, bins: [] },
      }),
    );
  }
  // #217: no markets summary unless a test routes its own (a later route wins)
  await page.route("**/api/research/markets", (route) =>
    route.fulfill({ json: { found: false, summary: null, trading_days_old: null, stale: false, problem: null } }),
  );
  // #203: no case unless a test routes its own (a later route wins)
  await page.route("**/api/cases", (route) =>
    route.fulfill({ json: { asset: "BTC", cases: [], writable: true, problem: null } }),
  );
  // #371: no flow label yet in the last 30 days unless a test routes its own (a later route wins)
  await page.route("**/api/flow-labels/coverage", (route) =>
    route.fulfill({
      json: {
        asset: "BTC", days: 30, first_day: "2026-11-19", last_day: "2026-12-18", total: 0, live: 0, writable: true, kinds: [],
        sessions: [{ session: "asia", count: 0 }, { session: "europe", count: 0 }, { session: "us", count: 0 }, { session: "late_us", count: 0 }],
      },
    }),
  );
  // #325: the flow state (shadow): a short would read against, a long neutral
  await page.route("**/api/flow-state", (route) =>
    route.fulfill({
      json: {
        asset: "BTC", as_of: iso(NOW), newest_end: iso(NOW), stale: false,
        buy: { direction: "buy", state: "neutral", score: 0.05, evidence: ["price +10.0 in 15 s, net -750k USD"], at: iso(NOW), effective_usd: [0, 0, 0], net_usd: -750000, price_change: 10, absorption: false, dom_bias: null, against_growing: false, spike: false },
        sell: { direction: "sell", state: "against", score: -0.76, evidence: ["price +10.0 in 15 s, net -750k USD", "absorption: net sell 750k USD in 15 s with price +10.0"], at: iso(NOW), effective_usd: [0, -562000, 0], net_usd: -750000, price_change: 10, absorption: true, dom_bias: null, against_growing: false, spike: false },
      },
    }),
  );
  // #347: the entries' flow gate as the bot reads it (`trading/entries.py`), unless a test routes its own
  await page.route("**/api/entry-gate", (route) =>
    route.fulfill({ json: { version: "2026-12-27-gate-1.2-slip-10", min_ratio: 1.2, min_net_usd: 0, half_life_s: 15 } }),
  );
  // #348: no level memory unless a test routes its own (a later route wins)
  await page.route("**/api/level-memory", (route) =>
    route.fulfill({
      json: {
        asset: "BTC", as_of: iso(NOW), since: "2026-12-17T00:00:00.000Z", live_since: null, candles_until: null,
        level_usd: 5, near_bp: 3, away_bp: 12, break_bp: 6, levels: [],
      },
    }),
  );
  // #350: the macro panes, every source waiting, unless a test routes its own (a later route wins)
  await page.route("**/api/macro?*", (route) => route.fulfill({ json: macroWaiting() }));
  // #370: the page's session token for the guarded writes (the cases, the test-mode switch),
  // unless a test routes its own (a later route wins)
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: SESSION_TOKEN } }));
  // #227: the test-mode switch, counted, unless a test routes its own (a later route wins)
  await page.route("**/api/settings/trading-mode", (route) =>
    route.fulfill({ json: { mode: "counted", source: "default", changed_at: null, by: null, problem: null, writable: true } }),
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
    ws.send(envelope("open_trade", null)); // #109: the bot's open trade, none
  });
  return sockets;
}
