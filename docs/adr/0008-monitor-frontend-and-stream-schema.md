# 0008. Monitor frontend: React, Vite, TypeScript, Tailwind, Lightweight Charts; one WebSocket schema

- Status: Accepted (the owner approved the monitor v1 prototype, issue #26, on 2026-12-18)
- Date: 2026-12-18

## Context

Monitor v1 (E9, decision `docs/product/decisions/2026-12-17-monitor-v1.md`) is one live page, on a phone and a desktop: the money first (balance, B, day and week P&L against the limits), the 5-minute chart with its indicators and wall ranges, Times & Trades and the DOM beside it, and the 15-minute and 1-hour charts below.
The owner decided React and Tailwind, a mobile view, and live streaming relayed by our FastAPI back end (never the browser straight to Deribit, so the screen shows what the bot computes).

Two things were left open: the rest of the frontend stack, and the messages between the back end and the browser.
The build stories (#27 chart, #28 wall ranges, #29 Times & Trades and DOM, #30 top bar) all depend on both, so they are fixed here once.

The prototype is a private claude.ai artifact linked from epic #9: https://claude.ai/artifact/PkieM9wbXfvmELqhcYJV2q. It was built on Lightweight Charts 5.4 with mock data, which tested the choice below: four zoomable charts, panes, a wall-band primitive, markers, and switches that show or hide each overlay without rebuilding the chart.

## Options

| Option | For | Against |
|---|---|---|
| **React + Vite + TypeScript + Tailwind + Lightweight Charts** | The owner's choice of React and Tailwind; Vite builds a static bundle FastAPI can serve; TypeScript shares the message types with the server's JSON schema; Lightweight Charts (Apache 2.0, about 45 kB) is TradingView's open-source canvas chart: candles, lines, histogram panes, price lines and custom series (the wall band) | Wall ranges and swing markers need a small series primitive of our own |
| Next.js | Routing, server rendering | One page, no SEO, no server rendering needed: a second server for nothing |
| ECharts or Plotly | Many chart types | Heavier; financial charts look and pan less like TradingView, which the owner asked for |
| The TradingView Charting Library | The full TradingView UI | Licence by application only, closed source, and it wants its own datafeed protocol |

## Decision

**Stack:** React 19, Vite, TypeScript (strict), Tailwind CSS, TradingView Lightweight Charts v5, in `frontend/`.
Built to static files that FastAPI serves at `/`; no Node server in production.
No state library for v1: one store per stream (`useSyncExternalStore`); revisit if the page grows past one screen.

**Streams:** three WebSockets, each for a different rate, so a slow consumer of one never delays another:

| Socket | Carries | Rate to the browser |
|---|---|---|
| `WS /ws/market` | `candle`, `indicator`, `walls`, `sigma`, `trade_event`, `open_trade` (#109), `freshness` | the forming candle at most 4 times a second (5 min, 30 s, 15 min, 1 h); indicators with it; walls each minute; σ once a day; trade events as they happen |
| `WS /ws/flow` | `trade`, `book`, `day_delta`, `flow` | trades batched every 100 ms; book snapshots at most 10 a second; the day's delta once, when the page connects (#113); flow features every second. On Deribit's raw channels (#102) every 50 ms: trades as they come, the book's changes at most 20 a second, and the page redraws at most once per animation frame (at about 50 trades a second, only the rows that changed) |
| `WS /ws/account` | `account`, `regime` (added in #30) | every 5 s |

History for the visible window comes from REST: `GET /api/candles?tf=30s|5m|15m|1h&from=&to=`, `GET /api/walls?from=&to=`.
The Detail page (#154) reads the bot's journal of one UTC day from REST, `GET /api/journal?date=YYYY-MM-DD` (`JournalDay` in `schema.py`): one row per event with the evidence the bot journaled at that moment, and per trade the average entry, the P&L in USD, BTC and % of B and the duration, all computed on the server. The page has client-side routes `/`, `/detail`, `/performance` and `/settings` (#166); the server answers each with `index.html`. The Settings page reads `GET /api/settings/ranges`, asks `POST /api/settings/ranges/preview` for the ranges some widths would give today (computed on the server), and writes only the wall ranges' widths with `PUT` (reset: `DELETE`); it is the monitor's one write, to its one writable mount, the `settings` volume.

**Messages.** JSON, one object per message, all of this shape:

```json
{"v": 1, "type": "candle", "asset": "BTC", "ts": "2026-12-18T14:35:12.250Z", "data": { }}
```

`v` is the schema version (the browser refuses a version it does not know and shows the stream as lost), `ts` is when the server sent it (UTC, ISO 8601, milliseconds), `asset` is the bot's one asset.
Prices are in USD as numbers; amounts on Deribit's inverse perpetuals are in USD; times are ISO 8601 UTC strings.

| `type` | `data` |
|---|---|
| `candle` | `tf` (`30s`, `5m`, `15m`, `1h`), `start`, `open`, `high`, `low`, `close`, `volume`, `buy_volume`, `sell_volume`, `volume_btc` (added in #27: the volume pane is in BTC), `closed` (false while forming) |
| `indicator` | `tf`, `start`, `ema9`, `sma20`, `vwap` (session from 00:00 UTC), `vwap_p1`, `vwap_m1`, `vwap_p2`, `vwap_m2` (the VWAP σ bands, #85), `rsi14`, `delta` (buy − sell volume, BTC), `swing` (`high`, `low` or null) |
| `walls` | `computed_at`, `expiry` (the 0DTE expiry), `regime` (`positive`, `negative`, `neutral`), `flip` (null when the profile never crosses zero), `put` and `call`: lists ranked 1–3 of `{rank, wall, low, high, oi, gex}` (#84), ranked by gamma exposure, puts below the price and calls above it (#104); `oi` is the side's open interest at the strike (BTC) and `gex` its gamma exposure (USD), both null for walls recorded before #104 (they replace #84's `dominance`); empty lists mean "no walls yet" |
| `sigma` | `day`, `open` (price at 00:00 UTC), `iv` (0DTE ATM), `sd`, `levels` (`-2`…`2` → price), `open_pct` (#157: the open ±0.5, 1, 1.5 and 2 %, `+0.5`…`+2.0` and `-0.5`…`-2.0` → price rounded to 0.1 USD, computed on the server like the σ levels), `late` (the recorder missed 00:00 UTC: the IV is from later, #119), `iv_at` (when the IV was taken; null before #119); null for a day with no IV (#85) |
| `trade_event` (drawn on the 5 min and 30 s charts only, #136) | `kind` (`signal`, `entry`, `exit`, `stop`), `time`, `price`, `side`, `label` ("Look to buy", `E1`…`E5`, `X1`…`X5`), `trade_id`, and for `stop` the new stop price: what the chart's markers and stop line are drawn from, as the bot journals them. Built in #109: `label` is also "Close" (a close-all) or "Stop" (a protective stop fired, kind `exit`); `amount` (USD, null for a signal); `reason`; and `stops`, a list of `{price, amount}`, one per distinct resting stop price, so separate stops draw as separate lines (for `stop`, `price` is the first stop's or null; an empty list: no stop rests). A page gets every event of yesterday's and today's journal when it connects, then each new one as the bot writes it (within 1 s) |
| `open_trade` (#109) | the open-trade card, or null (no open trade): `trade_id`, `status` (`watching`, `building`, `open`), `side`, `decided_at`, `range_low`, `range_high`, `average_entry`, `slices`, `max_slices`, `filled` and `open` (USD), `stops` (as above), `exits` (the exit steps taken), `as_of`. Sent when a page connects and whenever it changes. The monitor reads it from the bot's journal (its volume mounted read only); it never holds the trading key |
| `trade` | `trades`: a list of `{id (added in #29), seq (added in #113), time, price, amount (USD), amount_btc, side ("buy" or "sell"), large (bool: 20 BTC or more), block (bool)}`. `time` is Deribit's millisecond and `seq` its trade sequence (0 when none): the browser aggregates the fills of one millisecond and one side into one aggressive order, first→last price by `seq` (#113), and filters the tapes on the order's BTC (or the fill's, with aggregation off), by the owner's thresholds (#102; #113: 1 and 0.1 BTC by default, 0.01–1000). A page's first `trade` message holds the last 5 minutes (at most 20,000 trades) |
| `book` | `snapshot` (bool), `tick_size` (added in #29), `bids` and `asks`: the levels within 3,000 USD of the mid, `[price, size_btc]`, best first, so the browser can group them by 0.01 to 1000 USD without another request. A page gets one snapshot when it connects, then only the levels that changed (size 0: gone). `added` and `pulled`: the levels where at least 5 BTC came or left without trading there since the last message (#29); the browser flags them for 1 s. An empty message at least once a second keeps the link alive |
| `day_delta` (#113) | sent once, after the welcome's `trade` message: `day` (UTC date), `since` (00:00 UTC, or when the server started counting if later that day), `net`: `[size in hundredths of BTC rounded down, net BTC (buy − sell)]` of the day's aggressive orders (fills of one millisecond and side, block trades excluded), sorted by size. The browser sums the buckets at or above its threshold for the cumulative delta since 00:00, then adds the orders of the `trade` messages that follow, so the server never needs the owner's filter. It counts every trade the page has been sent; a reconnect sends a new one |
| `flow` | one flow row of #20: `time`, `buy_volume`, `sell_volume`, `delta`, `cvd`, `slope_5s`, `slope_15s`, `slope_30s`, `large_prints`, `book_ok`, `bid_absorption`, `ask_absorption` |
| `freshness` | the age of each feed C10 reads, in seconds: `candles_30s`, `walls`, `flow`; and `stream` (`live`, `reconnecting`, `closed`) with `since`; added in #102: `flow_feed` (`raw`, `100ms`, or null without a flow stream), which the data-age card shows as "flow: raw" or "flow: 100 ms" |
| `account` | `balance`, `b`, `band_pct`, `day_pnl`, `week_pnl` (USD, open P&L included), `day_limit`, `day_target`, `week_limit`, `week_goal` (in B), and `as_of`; added in #30: `connected`, `status` (why not, e.g. "account not connected"), `environment`, `balance_coin`, `currency`, `day_pnl_b`, `week_pnl_b`, `day_limit_reached` (the constitution's C3), and `missing` (one line per figure the server cannot compute yet; that figure is null); `book_late` (the books service missed 00:00 UTC: B and the day P&L count from a book taken later, #123) and `book_taken_at` (when the day's book was taken; null with no book or before #123); added in #136: `open_pnl_usd` (the open position's floating P&L, `private/get_position`'s `floating_profit_loss` in BTC valued at the index; 0 with no position, null when the position was not read), `realized_pnl_usd` (`day_pnl` − `open_pnl_usd`: the closed trades plus the BTC price move on the balance; null when either is), and their shares of B, `open_pnl_b` and `realized_pnl_b` |
| `regime` (#30) | the top bar's gamma card, from the latest 0DTE wall row: `regime` (null: unknown, no walls), `flip`, `spot`, `distance` (spot − flip, USD), `distance_pct` (of the flip), `computed_at`, `expiry`, `reason`. Separate from `walls` because the card needs the row's own spot (the one its regime was read from) and the distance computed on the server; `walls` carries no spot. The day's range card reads `sigma` on `/ws/market` |

The browser does no trading arithmetic: B, P&L in B, the limits and the data ages come from the server, computed as the constitution computes them (E3), so the screen and the bot never disagree.

The JSON schema lives in `src/agentic_daytrade_lab/monitor/schema.py` (Pydantic models); the TypeScript types in `frontend/src/schema.ts` are generated from it in CI, and CI fails when they drift.

## Consequences

- Build stories #27–#30 share one schema; each adds its message types and tests on both sides. #84 (next walls) and #85 (σ) add the data behind `walls` and `sigma`.
- Grouping the book and filtering the tapes happen in the browser, on data the server already sends: they are views, not new streams. So do aggregating the prints, the decayed aggression meter and the DOM's price ladder with its recentering (#113); only the day's delta needs the server, because a page holds 5 minutes of trades, not the day.
- A version bump (`v`) is needed for any change that removes or renames a field; adding a field is not a bump.
- **Times (#114):** times on the wire, in the stored files and in the logs are UTC (ISO 8601 with Z), and so are the bot's rules (the books at 00:00 UTC, the 0DTE expiry at 08:00 UTC, the candles' boundaries). The display zone is BRT (`America/Sao_Paulo`, UTC−3), one constant in `frontend/src/lib/time.ts`, the only place a time is formatted for the screen; the device's own zone never matters. Lightweight Charts gets UTC timestamps and formats its labels with `localization.timeFormatter` and `timeScale.tickMarkFormatter`; the data are never shifted. Labels of UTC rules give both zones, "21:00 BRT (00:00 UTC)", and the exact UTC time is in the tooltip (handoff "Times").
- The browser shows stale data as stale from `freshness` alone; it never computes an age from its own clock, which on a phone can be minutes off.
- Lightweight Charts has no built-in band: wall ranges are a custom series primitive (about 100 lines), tested with a screenshot test in #28.
- **`/ws/flow`'s source (#102):** Deribit sends `trades.{instrument}.raw` and `book.{instrument}.raw` only to an authorized connection, and the page must show **mainnet** market data (the bot trades on the real market's walls and prices; testnet is for orders only). A Deribit key exists in one environment only, so the testnet read-only key below cannot authorize mainnet (Deribit answers `invalid_credentials`). The raw source therefore needs `ADL_FLOW_RAW=true` and a separate mainnet read-only key, `DERIBIT_MAINNET_READ_CLIENT_ID` / `DERIBIT_MAINNET_READ_CLIENT_SECRET` (`monitor/flow_feed.py`). With it: raw channels over one authorized mainnet WebSocket, authorized again before the session expires. Without it, when it is the testnet key, when Deribit refuses it, or when it has a `read_write` scope: the public 100 ms channels for the rest of the run, and `flow_feed` says `100ms`. The testnet key is never sent to mainnet, and testnet market data is never used for the page. The key travels only inside `public/auth` on the WebSocket; the access token in Deribit's answer is not kept, logged or sent to the browser. The recorders (`adl-flow`) are unchanged: they stay on the public 100 ms channels.
- The account socket needs a Deribit testnet key with read-only scope (#30): the owner creates it, separate from the trading key, as `DERIBIT_READ_CLIENT_ID` / `DERIBIT_READ_CLIENT_SECRET` with `DERIBIT_ENV=testnet`. Only the monitor's container gets them. A key with any `read_write` scope is refused and the bar says "read-only key needed". The reader calls only `public/auth`, `private/get_account_summary`, `private/get_position` (#136, the open P&L) and `public/get_index_price`; any other method is refused before the network.
