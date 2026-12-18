# 0008. Monitor frontend: React, Vite, TypeScript, Tailwind, Lightweight Charts; one WebSocket schema

- Status: Proposed (accepted when the owner approves the monitor v1 prototype, issue #26)
- Date: 2026-12-18

## Context

Monitor v1 (E9, decision `docs/product/decisions/2026-12-17-monitor-v1.md`) is one live page, on a phone and a desktop: the money first (balance, B, day and week P&L against the limits), the 5-minute chart with its indicators and wall ranges, Times & Trades and the DOM beside it, and the 15-minute and 1-hour charts below.
The owner decided React and Tailwind, a mobile view, and live streaming relayed by our FastAPI back end (never the browser straight to Deribit, so the screen shows what the bot computes).

Two things were left open: the rest of the frontend stack, and the messages between the back end and the browser.
The build stories (#27 chart, #28 wall ranges, #29 Times & Trades and DOM, #30 top bar) all depend on both, so they are fixed here once.

The prototype is a private claude.ai artifact linked from epic #9: https://claude.ai/artifact/PkieM9wbXfvmELqhcYJV2q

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
| `WS /ws/market` | `candle`, `indicator`, `walls`, `freshness` | the forming candle at most 4 times a second; indicators with it; walls each minute |
| `WS /ws/flow` | `trade`, `book`, `flow` | trades batched every 100 ms; book snapshots at most 10 a second; flow features every second |
| `WS /ws/account` | `account` | every 5 s |

History for the visible window comes from REST: `GET /api/candles?tf=5m|15m|1h&from=&to=`, `GET /api/walls?from=&to=`.

**Messages.** JSON, one object per message, all of this shape:

```json
{"v": 1, "type": "candle", "asset": "BTC", "ts": "2026-12-18T14:35:12.250Z", "data": { }}
```

`v` is the schema version (the browser refuses a version it does not know and shows the stream as lost), `ts` is when the server sent it (UTC, ISO 8601, milliseconds), `asset` is the bot's one asset.
Prices are in USD as numbers; amounts on Deribit's inverse perpetuals are in USD; times are ISO 8601 UTC strings.

| `type` | `data` |
|---|---|
| `candle` | `tf` (`5m`, `15m`, `1h`), `start`, `open`, `high`, `low`, `close`, `volume`, `buy_volume`, `sell_volume`, `closed` (false while forming) |
| `indicator` | `tf`, `start`, `ema9`, `sma20`, `vwap` (session from 00:00 UTC), `rsi14`, `delta` (buy − sell volume), `swing` (`high`, `low` or null) |
| `walls` | `computed_at`, `regime` (`positive`, `negative`), `flip`, `put` and `call`, each `{wall, low, high}` (the range), or null for "no walls yet" |
| `trade` | `trades`: a list of `{time, price, amount, side ("buy" or "sell"), large (bool), block (bool)}` |
| `book` | `snapshot` (bool), `bids` and `asks`: 10 levels each, `[price, size]`, best first; `added` and `pulled`: the levels that changed in the last second, `[price, size]` |
| `flow` | one flow row of #20: `time`, `buy_volume`, `sell_volume`, `delta`, `cvd`, `slope_5s`, `slope_15s`, `slope_30s`, `large_prints`, `book_ok`, `bid_absorption`, `ask_absorption` |
| `freshness` | the age of each feed C10 reads, in seconds: `candles_30s`, `walls`, `flow`; and `stream` (`live`, `reconnecting`, `closed`) with `since` |
| `account` | `balance`, `b`, `band_pct`, `day_pnl`, `week_pnl` (USD, open P&L included), `day_limit`, `day_target`, `week_limit`, `week_goal` (in B), and `as_of` |

The browser does no trading arithmetic: B, P&L in B, the limits and the data ages come from the server, computed as the constitution computes them (E3), so the screen and the bot never disagree.

The JSON schema lives in `src/agentic_daytrade_lab/monitor/schema.py` (Pydantic models); the TypeScript types in `frontend/src/schema.ts` are generated from it in CI, and CI fails when they drift.

## Consequences

- Build stories #27–#30 share one schema; each adds its message types and tests on both sides.
- A version bump (`v`) is needed for any change that removes or renames a field; adding a field is not a bump.
- The browser shows stale data as stale from `freshness` alone; it never computes an age from its own clock, which on a phone can be minutes off.
- Lightweight Charts has no built-in band: wall ranges are a custom series primitive (about 100 lines), tested with a screenshot test in #28.
- The account socket needs a Deribit testnet key with read-only scope (#30): the owner creates it.
