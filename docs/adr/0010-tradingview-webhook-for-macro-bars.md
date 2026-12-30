# 0010. Macro bars from TradingView webhook alerts, through a Cloudflare tunnel

- Status: Accepted
- Date: 2026-12-28

## Context

The owner wants the Overview to show, on BTC's 5-minute time axis, the US 2, 5 and 10-year yields, VIX and the DXY, to judge "look to buy" against "look to sell" (the Cockpit design, approved 2026-12-28).
Binance, which the xmarkets recorder reads (#328), has none of them: no yields, no VIX (only UVXY, a decaying proxy), and only three of the DXY's six legs.
TradingView has all five at 5 minutes, and the owner pays for its data. It has **no data API for a personal account.** The Claude TradingView connector works in a chat only, under a daily limit, and the unofficial clients log in with the account's credentials, which breaks TradingView's terms.

## Options

| | For | Against |
|---|---|---|
| **TradingView webhook alerts** (chosen) | Official, on the owner's plan; one alert per symbol at each 5-minute close; no credential leaves TradingView | Needs an HTTPS address TradingView can reach; a missed alert is a missing bar (no backfill) |
| Unofficial TradingView clients | Backfill and history | The account's login in our code; against the terms. Refused |
| The TradingView MCP connector | Official | A chat tool with a daily quota; not reachable by a 24/7 recorder |
| A paid market-data API (yields, VIX, DXY) | History, backfill | A second subscription and key; the owner already pays TradingView |

**Reaching the receiver:** a **Cloudflare tunnel** (chosen) is outbound only, opens no port on this machine, and gives a fixed HTTPS hostname. Port forwarding with a certificate opens the router. Tailscale Funnel and ngrok also work and remain the fallback if the owner has no domain on Cloudflare.

## Decision

- **Receiver:** `adl-tvhook` (`data/tvhook.py`), one route, `POST /tv`, plus `GET /healthz`.
  - **Checks:** each alert carries a shared token (at least 32 characters, `ADL_TV_WEBHOOK_TOKEN`, compared in constant time), a symbol from an allow-list (`TVC:US02Y`, `US05Y`, `US10Y`, `VIX`, `DXY`, and the spot BTC ETFs `NASDAQ:IBIT` and `FBTC` with their volume, the owner, 2026-12-28), a 5-minute interval, consistent prices and a 5-minute bar time that is neither in the future nor older than 3 days (`data/tvbars.py`).
  - **What it reveals:** the body is at most 2 KB. A refusal answers 400 and logs its reason only, never the body or the token. There are no docs and no other routes.
- **Store:** `<data>/tv/<SYMBOL>/date=<day>.parquet`, one file per day of 5-minute bars, with atomic writes. A retry replaces its bar, and a missing alert stays a missing bar.
- **Tunnel:** a `cloudflared` service with the tunnel's token from `.env` (`ADL_CLOUDFLARE_TUNNEL_TOKEN`). The public hostname routes only `/tv` to `http://tvhook:8010`.
- **Running it:** both services are in the compose profile `tvhook`, off until the owner sets them up (`scripts/deploy.sh start-tvhook`). A deploy recreates the receiver when it is running.
- **The data's licence:** the bars are the owner's under their TradingView plan. They stay in the data volume and are never committed (the repository is public) or sent on.
- **The DXY:** TradingView's real index replaces the synthetic one on the chart. The synthetic DXY (`xmarkets.dxy_log`) stays as the fallback while an alert is missing.

## Consequences

- **This machine receives traffic from the internet,** on one route behind a token. A leaked token lets someone write fake bars: never orders, never the bot. The monitor marks a bar's source, and the token is rotated in `.env` and in the alerts.
- **No history before the alerts start.** The cross-asset study counts its weeks from the first day of bars.
- **The owner sets up 8 alerts in TradingView** (the Nasdaq 100 futures added 2026-12-30) (`docs/operations/tradingview-webhook.md`). An alert TradingView stops (the plan's alert limit, an expiry) shows as a stale pane, not as a flat line.
