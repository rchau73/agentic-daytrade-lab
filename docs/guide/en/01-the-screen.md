---
id: the-screen
title: The screen
covers:
  - frontend/src/components/StatusStrip.tsx
  - frontend/src/lib/strip.ts
  - frontend/src/lib/status.ts
  - frontend/src/lib/openTrade.ts
  - frontend/src/components/MacroPanel.tsx
  - frontend/src/lib/layers.ts
  - frontend/src/chart/volumeProfilePrimitive.ts
  - frontend/src/components/CandleCountdown.tsx
  - frontend/src/lib/countdown.ts
  - frontend/src/chart/PriceChart.tsx
  - frontend/src/chart/setup.ts
checked: 2026-12-28
---

# 01 · The screen {#the-screen}

The Overview is the live page. At the top is the status strip; under it are the charts, the Flow card, the DOM and the two tapes.

## The status strip {#status-strip}

One row of chips at the top of the Overview. Click a chip for the full story in a popover; its last line links to this guide. Esc or a click outside closes it.

### BTC-PERPETUAL · Live {#stream}

The stream from Deribit through our server. "Stream lost" with an amber dot means the page is reconnecting.

"! Bot offline since 16:47 BRT" under it, in amber, means the bot's own link to Deribit has not been connected for over 30 seconds: an internet outage, or the bot is not running (a restart, a power cut). The stops stay on the exchange meanwhile. When the bot is back it reads the position, the orders and the fills from the exchange and journals what it found ("reconciled while down"). The same line is in the Data popover.

### Auto · mode {#auto-mode}

For example "Auto on · Counted". Amber means paused. Red means the kill switch is set. A dashed pink border means the mode is "Test · not counted".
Chapter 02 explains it: [The Auto chip](/help/auto-test-paused#auto-chip).

### Day P&L {#day-pnl}

Today's counted result in BTC (the UTC day). Beside it is the progress to the day target (+1 % of B) or to the daily drawdown limit (−0.5 % of B).
"⚠" appears from 75 % of the drawdown. Losses are shown as large as gains.
The popover adds the week. Test trades and manual trades are not in these figures.

### Balance {#balance}

The testnet margin balance in USD. The popover shows B and its DVOL band.
"½ size" appears on quiet days: weekends, NYSE holidays and 24 Dec – 1 Jan. On those days a slice is half as big.

### Gamma · 0DTE {#gamma}

The dealers' gamma regime from today's options walls, with the flip price.
▲ Positive: the ranges tend to hold. ▼ Negative: moves run, and ranges break more easily. ◆ Neutral: little dealer gamma near the price.

### Bot trade {#bot-trade}

"Flat", or for example "Long 3/5 · avg 94,180.0 · +7.1 bp": 3 of at most 5 slices open, the average entry, and the move in basis points.
The chip's name becomes "Bot trade · manual open" while you hold a manual trade, and "Bot trade · taken over" while you manage a bot trade you took over (with Auto off its popover shows "Take over…": see 03 · Manual trades).

### Data · C10 {#data}

"✓ All fresh · oldest 0.4 s", or the stale feed named in red, for example "× Walls 3 min".
The limits: 30 s candles 45 s, walls 2 min, flow 1.5 s. With a stale feed the bot takes no entry (C10).
The flow's age is the time since its recorder last confirmed it was up to date with Deribit, several times a second: a quiet market stays fresh; a lost connection, a book gap or a recorder behind goes stale within 1.5 s.

### Layers ▾ {#layers}

What the charts draw: walls, averages, shadow marks, your cases and more. Three presets: "Trading", "Walls only" and "Review". Your choice is saved on this device.

### Volume profile {#volume-profile}

The 5 min and 30 s charts draw the volume profile at their right edge ("Volume profile" in Layers ▾). "VP: Swing | Day | Both" in each chart's header picks which; each chart keeps its own choice on this device.
- Swing: the anchored profile (VPVR), from the swing where the move started, in blue, with its node band.
- Day: from 00:00 UTC (21:00 BRT), in gray.
- Both: the two side by side, Swing at the edge and Day just left of it.
- Each profile has its lines across the chart: POC red, VAH pink, VAL orange, each with a tag ("POC 48,500.0"). The day's lines are dashed and tagged "Day POC".
- In a trade playback, both profiles are as they stood at the playback time.
- Drawn only: no rule reads them.

### Candle countdown {#candle-countdown}

Every price chart (5 min, 30 s, 15 min, 1 h, and a trade's review) shows a badge at its bottom-right, above the time axis: "⏱ 5m 02:41", the time left until the forming candle closes and the next one starts.
- Format: "02:41" on the 5 min and 15 min charts, "0:27" on the 30 s chart, "0:57:41" on the 1 h chart.
- White; bold amber in the last 5 s. It flashes once as the new candle starts (not with reduced motion on).
- It counts on the server's clock, not this device's, to the candle's UTC boundary. In a trade's review it counts the playback time, at the playback speed.
- "— —", dimmed, when the stream is stale or the server's clock has not arrived yet; hover it to see why.
- The chart keeps room right of the last candle for it, so it never covers a candle or the price axis.

## The charts {#charts}

Four charts: 5 min, 30 s, 15 min and 1 h. Each draws its candles with EMA 9 (green), SMA 20 (yellow), VWAP (white) and SMA200 (purple), all from its own candles.
- SMA200: the average of the last 200 closed candles of that chart. It starts at the 200th candle. With less history it is not drawn, and the header says how many bars it still needs, for example "SMA200 · needs 50 more bars". A missing candle is skipped, never filled. On 1 h it needs about 8.3 days of history; the monitor keeps 9 days of candles.
- Purple is only the SMA200. VAH is pink. The day σ lines (±1σ, ±2σ) and the swing dots are mint.
- Under every chart: volume (BTC) and RSI 14 with guides at 70, 50 and 30. The 5 min and 30 s charts also show the delta (BTC). Drag the line between two panes to change their heights.
- In a trade playback, the averages are as they stood at the playback time.
- The SMA200 is drawn only: no rule reads it.

## Exit names {#exits}

- X1 EMA 9 · X2 SMA 20 · X3 VWAP.
- X4: the previous swing high (the swing low for a short).
- X5: the next wall range. X5-edge is its near edge, X5-wall its middle, X5 its far edge.
- X6: the same three levels of the range after it.

An exit rests on the exchange and fills on touch. The levels are read again at each 5-minute close.
On the trade card, "Exit 1 · X5-edge 48,144.0 · 20 % resting" means exit number 1, resting at the X5-edge level. The number is not the level.

## Macro panes {#macro}

Under the 5-minute chart: DVOL, VIX, DXY, the US yields and the ETF volume.
Each shows its last value, its 30-minute change, its correlation ρ with BTC over 24 h, and its source. Context, not a signal.
