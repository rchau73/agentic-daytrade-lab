# Design handoff: monitor v1 (prototype https://claude.ai/artifact/PkieM9wbXfvmELqhcYJV2q, approved 2026-12-18)

Issue #26. Stack and messages: ADR 0008. The build stories are #27 (charts), #28 (walls, flip and σ on the charts), #29 (Times & Trades and DOM) and #30 (top bar).

**Task and goal.** The owner opens one page, on a phone or a desktop, and within 5 seconds knows where the money stands today and this week against the limits, the gamma regime, and the market the way the playbook reads it: the 5-minute and 30-second charts with the walls and the day's probable range, and the flow of the big players beside them.
Measured by: from the first screen of a desktop, without scrolling, the owner can answer four questions:
- How close am I to the day's loss limit?
- Are we in positive or negative gamma, and where is the flip?
- Is the bot in a trade, and where is its stop?
- Are the big players buying or selling?

## Layout

| Width | Behaviour |
|---|---|
| ≥ 1600 px | Three columns. **Left:** top bar, then the indicator switches, then the **5 min and 30 s charts side by side**, then the 15 min and 1 h charts side by side. **Middle:** the day's range and the open trade, aggression, Times & Trades ≥ 5 BTC, Times & Trades ≥ 1 BTC. **Right:** the **DOM, full height**, from the top of the page to the bottom. |
| 1200–1599 px | The DOM keeps its full-height column; the middle column drops under the charts. |
| < 1200 px | The DOM drops under everything, full width. |
| < 768 px (phone) | One column: the top bar with the gamma card, the switches, the 5 min chart, the 30 s chart, aggression, then one switch for **≥ 5 BTC · ≥ 1 BTC · Book · 15 m and 1 h**. |

## Charts (TradingView Lightweight Charts)

- **Zoom and pan:** wheel or pinch, drag; time axis in UTC, with seconds on the 30 s chart. They open on the last 6 h (5 min), 1 h (30 s), 1 day (15 min) and 5 days (1 h).
- **Panes on the 5 min and 30 s charts:** volume (BTC), RSI 14 with dashed guides at **70, 50 and 30**, and delta (buy − sell aggression, BTC, green above zero, red below).
- **Drawing order, back to front:**
  1. wall ranges, walls, the gamma flip, the day σ and the VWAP σ bands, all semi-transparent with translucent axis labels;
  2. the candles;
  3. VWAP, SMA 20 and EMA 9;
  4. markers and the stop.
  The candles are always readable over the bands.
- **Walls:** 0DTE only, up to 3 a side (#84).
  - The main wall is yellow at 55 %, 2 px; the 2nd and 3rd are yellow at 30 %, 1 px.
  - Each wall's range is a gray band (12 % for the main wall, 5 % for the others) with dotted edges.
  - The axis label reads "Call 1 · 285 BTC OI · $111M γ": the side's open interest at the strike and its gamma exposure, in millions of USD (#104; one decimal under $10M). A wall recorded before #104 has neither and reads "Call 1".
  - A main wall (rank 1) and its range widen the price scale only when the wall is **near**: within the day's ±2σ when today's σ exists, otherwise within 3 % of the last price (on the limit counts as near). A far main wall, the 2nd and 3rd walls, the σ lines and the flip never widen it, so a far wall never squashes the candles; a far wall is still drawn when it is in view (zoom out and it appears).
  - **Edge marker:** a main wall off the screen gets a small pill pinned to the top of the price pane (above) or the bottom (below), in the wall's yellow at 55 %: "▲ Call 1 · 60,000 · +34.5 %" or "▼ Put 1 · 40,000 · −10.3 %" (the distance from the last price). Only with "Call/put walls" on; the 2nd and 3rd walls get none.
- **Gamma flip:** cyan dashed line, "Gamma flip" on the axis.
- **Day σ (implied, #85):** purple, today only. ±1σ solid 2 px, ±2σ dashed 1 px, the 00:00 open dotted at 30 %.
- **VWAP σ bands (#85):** light gray, ±1σ dashed, ±2σ long dashes.
- **Markers:**
  - swings: small purple dots;
  - signal: a blue square with its text ("Look to buy" or "Look to sell");
  - entry slices: blue ▲ E1–E5 under the candle;
  - exit steps: orange ▼ X1–X5 over the candle;
  - stop: a red dashed step line labeled "Stop", which moves to break-even after X1.
- **Show switches** (one row, every chart at once): EMA 9, SMA 20, VWAP, VWAP σ bands, Day σ, Call/put walls, Wall ranges, Wall labels, Gamma flip, Swings, Signals & trades. Turning off Wall ranges keeps the wall line. The choice is remembered on the device (`localStorage`), never sent to the server.

## Flow column

- **Aggression ≥ N BTC, last 5 min:** a buy/sell bar, with buy, sell and net in BTC. N is the lower of the two tapes' thresholds ("Aggression ≥ 1 BTC" by default; #102).
- **Times & Trades, two tapes**, identical apart from the filter:
  - **Big players ≥ 5 BTC** on top;
  - **Times & Trades ≥ 1 BTC** below it (the small trades filtered out).
  - **Size filters (#102):** each tape has its own threshold, picked in its header: presets 0.1 · 0.5 · 1 · 2 · 5 · 10 · 20 BTC, or "Custom…" (0.01–1000 BTC, to the hundredth; anything else is refused with "0.01–1000"). The defaults stay 5 and 1 BTC. The choice is kept on the device (`localStorage`, `adl.monitor.tapes.v1`), like the Show switches, never sent to the server. On a phone the tapes' tabs show the thresholds too.
  - The title shows the threshold ("Big players ≥ 2 BTC"), and so does the summary line.
  - Columns: Time UTC (to the second), Price, **BTC** (the trade's USD amount ÷ price; 2 decimals), USD (thousands), Side (▲ Buy or ▼ Sell).
  - **Row colours (#102):** buy rows get a green (`up`) background, sell rows a red (`down`) one. The alpha grows with size, linearly from 12 % at the tape's threshold to 40 % at 20 × the threshold (and stays at 40 % above). The text on a tinted row is `text` (≥ 4.5:1 on the 40 % tints of both colours), and the side keeps ▲ Buy / ▼ Sell, so colour is never the only signal.
  - Prints of 20 BTC or more are bold.
  - Each tape has a summary line: "Last 5 min ≥ 2 BTC: N prints · buy X · sell Y · net ±Z BTC".
  - **Live (#102):** with a mainnet read-only key the server reads Deribit's raw channels, so every trade is its own row within 250 ms; without one, the 100 ms channels (the same trades, grouped by the exchange). The data-age card says which: "flow: raw" or "flow: 100 ms". The DOM redraws at most once per animation frame however fast the book changes.
- **DOM (full height):**
  - 20 levels a side (14 on a phone), asks above the mid row, bids below.
  - Columns: Price, **BTC** with a size bar (one scale for both sides), USD.
  - **Group by 0.01 · 0.1 · 1 · 10 · 100 · 1000 USD**: sizes are summed per bucket; asks round up and bids round down, so a bucket never crosses the mid. Below the tick size (0.5 on BTC-PERPETUAL) each tick shows as it is, with a note saying so. The default is 1.
  - Levels of 25 BTC or more are bold; "⚑ pulled" and "⚑ added" flags in yellow last 1 s.

## Top bar

| Card | Content |
|---|---|
| Instrument | Name, stream state with a dot (live, connecting, lost, closed) |
| Margin balance | Balance, B and its DVOL band |
| **Gamma regime · 0DTE** | ▲ POSITIVE (cyan) or ▼ NEGATIVE (orange; the card border turns orange too); the flip level; "spot N above or below the flip (±x %)"; one line on what it means. Unknown when there are no walls yet. |
| Day P&L | USD, B, a meter from −1 B to +2 B, text state ("21 % of the daily target" or "⚠ 75 % of the daily loss limit") |
| Week P&L | USD, B, a meter from −3 B to +3 B |
| Data age | Candles, walls and flow against the C10 limits: ✓ / ! / ×; and which channels feed the tapes and the DOM, "flow: raw" or "flow: 100 ms" (#102) |

The middle column also opens with **the day's range and the open trade**:
- 1σ in USD, the 68 % and 95 % ranges, and where the price is now in σ;
- side, average entry, slices filled, what is left, the stop, and the exits taken.

## Design tokens

| Token | Value | Use |
|---|---|---|
| `bg` | `#0B0E14` | page |
| `surface` | `#121722` | cards |
| `chart` | `#0E121B` | chart background |
| `line` | `#1C2230` | borders, table rules |
| `text` | `#E6E8EB` | text |
| `muted` | `#9AA4B2` | labels (7.4:1 on `surface`) |
| `up` / `down` | `#26A69A` / `#EF5350` | candles, aggression bars |
| `up-text` / `down-text` | `#4CC9B0` / `#FF7A76` | green and red numbers (≥ 4.5:1 on `surface`) |
| `ema9` / `sma20` / `vwap` | `#3FB950` / `#E3B341` / `#F0F3F6` | indicator lines |
| `vwap-band` | `#F0F3F6` at 40 % (±1σ) and 25 % (±2σ) | VWAP σ bands |
| `sigma` | `#B48CFF` at 50 % | day σ lines; swings at 100 % |
| `wall` | `#F2C94C` at 55 % (rank 1), 30 % (ranks 2–3) | walls |
| `wall-band` | `#8B95A3` at 12 % / 5 % | ranges; edges at 45 % / 25 % |
| `flip` | `#22D3EE` at 60 % | gamma flip; positive regime |
| `entry` / `exit` / `stop` | `#4DA3FF` / `#FF9F43` / `#FF5C5C` | trade markers and stop |
| `warn` | `#FF9F43` | 75 % of a limit; negative gamma |
| `info` | `#7AB8FF` | RSI, signals, notices, focus ring |

Type: Inter, tabular figures for every number; 11–14 px body, 20 px for the P&L and regime figures. Radius: 10 px cards, 6 px charts, 999 px switches.

## Components

`TopBar` (`InstrumentCard`, `Balance`, `GammaRegime`, `PnlMeter` ×2, `FreshnessChips`), `StreamBanner`, `IndicatorSwitches`, `PriceChart` (the series above, the `WallBand` primitive, markers, panes), `HigherTimeframeChart`, `DayRangeCard`, `OpenTradeCard`, `AggressionBar` (prop `minBtc`: the lower threshold), `TapeTable` (props `minBtc`, `name`, `onChange`: the threshold picker), `BookColumn` (prop `group`), `PhoneSwitch`.

## States

| State | What the page does |
|---|---|
| Loading | Each chart shows "Loading the 5 min history…"; the top bar fills as soon as `account` arrives. |
| Live | Green dot, "Live · Deribit stream via our server". |
| Stream lost | Everything below the top bar at 45 % opacity. Amber banner: "Stream lost 38 s ago. Showing the data from 14:36:22 UTC, greyed. Reconnecting (attempt 3, next in 4 s). The bot takes no entries on stale data (C10)." The data-age chips turn amber, or red past their limit. |
| No walls yet | No walls, ranges or flip; the gamma card shows "Unknown". Banner: "No walls yet. The first walls are computed at the next full minute from today's 0DTE chain. Until then the bot does not trade (no wall range)." |
| Market closed | Blue banner: "BTC-PERPETUAL is not trading. Deribit maintenance from 08:00 to 08:30 UTC. The charts show the last prices; the stream resumes by itself." |
| Bad day | Day P&L in `warn` with "⚠ 75 % of the daily loss limit" from 75 %. At the limit it turns `down-text` with "Daily loss limit reached: flat until 00:00 UTC". Losses are never smaller or fainter than gains. |
| Negative gamma | The regime card is orange with ▼ NEGATIVE and its meaning. |
| No σ today | No σ lines; the range card reads "No day σ: the 0DTE chain had no IV at 00:00". |

## Accessibility

- Colour is never the only signal: sides carry ▲/▼ and "Buy"/"Sell", the regime carries ▲/▼ and its name, the data-age chips carry ✓ / ! / ×, and the P&L meters have a text state and an `aria-label`.
- Tables are real `<table>`s with `scope="col"`. The switches, the group-by buttons and the phone tabs are `<button>`s with `aria-pressed` or `aria-selected`; the phone tabs are 44 px tall.
- Focus ring: `info`, 2 px. The live dot's pulse stops under `prefers-reduced-motion`.
- Each chart has an `aria-label` that names what it draws.

## Acceptance criteria

```gherkin
Scenario: the day against its limits
  Given B = 200 USD and a day P&L of −150 USD
  Then the top bar shows "−150.00 USD", "−0.75 B" and "⚠ 75 % of the daily loss limit"

Scenario: the gamma regime
  Given the flip is 99,100 and the price 98,620
  Then the regime card shows "▼ NEGATIVE", "flip 99,100" and "spot 480 below the flip (−0.48 %)"

Scenario: candles in front of the bands
  Given a wall range and the σ lines cross the visible candles
  Then the candles are drawn over them

Scenario: a far wall does not squash the candles
  Given the call wall is at 60,000, the put wall at 40,000 and the price 44,600 with no σ today
  Then the price scale fits the candles, and the chart shows "▲ Call 1 · 60,000 · +34.5 %" at its top edge

Scenario: switching off the ranges keeps the walls
  When the owner turns off "Wall ranges"
  Then the gray bands and their edges disappear on every chart and the wall lines stay

Scenario: the big-player tape
  Given trades of 0.4, 2.0 and 7.5 BTC
  Then the ≥ 5 BTC tape shows only the 7.5 BTC trade and the ≥ 1 BTC tape shows 2.0 and 7.5

Scenario: the owner lowers the big-player filter (#102)
  Given the big-player tape at 5 BTC
  When the owner picks 2 BTC
  Then trades of 2 BTC or more show, the title reads "Big players ≥ 2 BTC", and the choice survives a reload

Scenario: the flow's direction at a glance (#102)
  Given 3 buys then 2 sells above the threshold
  Then the buy rows have green backgrounds, the sell rows red, and each keeps its ▲ Buy or ▼ Sell text

Scenario: no key (#102)
  Given no mainnet read-only key
  Then the tapes use the 100 ms feed and the data-age card says "flow: 100 ms"

Scenario: grouping the book
  Given bids of 3 BTC at 98,619.5 and 2 BTC at 98,611.0
  When the owner groups by 10
  Then one bid row shows 98,610 with 5 BTC

Scenario: phone layout
  Given a 390 px wide screen
  Then the charts are under the top bar and the two tapes, the DOM and the 15 m and 1 h charts are behind one switch
```

Out of scope: building the page (#27–#30); a journal view of past trades (E9 later).
