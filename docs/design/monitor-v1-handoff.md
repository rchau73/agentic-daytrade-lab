# Design handoff: monitor v1 (prototype https://claude.ai/artifact/PkieM9wbXfvmELqhcYJV2q, approved 2026-12-18)

Issue #26. Stack and messages: ADR 0008. The build stories are #27 (charts), #28 (walls, flip and σ on the charts), #29 (Times & Trades and DOM) and #30 (top bar).

**Task and goal.** The owner opens one page, on a phone or a desktop, and within 5 seconds knows where the money stands today and this week against the limits, the gamma regime, and the market the way the playbook reads it: the 5-minute and 30-second charts with the walls and the day's probable range, and the flow of the big players beside them.
Measured by: from the first screen of a desktop, without scrolling, the owner can answer four questions:
- How close am I to the day's loss limit?
- Are we in positive or negative gamma, and where is the flip?
- Is the bot in a trade, and where is its stop?
- Are the big players buying or selling?

## Layout

> **Since #347 (design "Cockpit", approved by the owner 2026-12-28)** the Overview's top bar, Show
> switches, defended-levels row and manual toolbar are one status strip of chips with popovers and a
> "Layers ▾" menu, and the movable panels below have a new default layout (5 min chart with
> 15 min / 1 h tabs · 30 s chart and the Flow card · DOM · Times & Trades); they still move and
> resize, and "Reset layout" puts the Cockpit back. See [frontend/README.md](../../frontend/README.md) and
> [cockpit-overview.png](cockpit-overview.png) (mock data). The rest of this handoff still holds.

| Width | Behaviour |
|---|---|
| ≥ 1600 px | Three columns. **Left:** top bar, then the indicator switches, then the **5 min and 30 s charts side by side**, then the 15 min and 1 h charts side by side. **Middle:** the day's range and the open trade, aggression, Big players ≥ 1 BTC, Times & Trades ≥ 0.1 BTC (#113's defaults). **Right:** the **DOM, full height**, from the top of the page to the bottom. |
| 1200–1599 px | The DOM keeps its full-height column; the middle column drops under the charts. |
| < 1200 px | The DOM drops under everything, full width. |
| < 768 px (phone) | One column: the top bar with the gamma card, the switches, the 5 min chart, the 30 s chart, aggression, then one switch for **≥ 1 BTC · ≥ 0.1 BTC · Book · 15 m and 1 h** (the tabs show the tapes' thresholds). |

### Movable and resizable panels (#156)

From 768 px the owner arranges the Overview: the top bar, the banners and the Show switches stay across the page's top, and the nine panels under them sit on a grid the owner can change. The widths above are the **default** layouts; the phone keeps its stacked layout, with no handles.

- **The panels:** the 5 min, 30 s, 15 min and 1 h charts; the day's range with the open trade under it (one panel); aggression; Big players; Times & Trades; the DOM. The DOM's default is the full height of the panels (from the switches down), not of the page.
- **The grid:** 24 columns over the page's width, rows of 20 px, 8 px between them. One layout per width (768–1199, 1200–1599, from 1600 px), each changed on its own.
- **Move:** the handle **⠿** at the right end of each panel's header (`<button>` "Move the 5 min chart", 24 px, `muted`, `cursor: grab`). Drag it, or focus it and press an arrow key: one column or one row a press.
- **Resize:** the corner at each panel's bottom right (`<button>` "Resize the 5 min chart", 20 px, two diagonal strokes, `cursor: nwse-resize`). Drag it, or focus it: ← → change the width, ↑ ↓ the height, one cell a press. Each panel has a minimum (charts 4 columns × 8 rows, 6 for the 15 min and 1 h; the flow panels and the DOM 3 columns).
- **Placement is free:** a panel goes exactly where it is put, gaps allowed. A panel it lands on moves down under it, and so on down the page; nothing floats up by itself, so one key press is always one cell.
- **While dragging** the panel snaps cell by cell and the others make room; it has an `info` outline. Escape puts it back where the drag started.
- **Charts follow their panel** (the library's `ResizeObserver` → `resize`, `autoSize`): the same series, levels, markers, zoom and pan, redrawn at the new size. A panel whose content is taller than it scrolls inside.
- **Remembered on the device:** `localStorage` key `adl.monitor.layout.v1` (`{version: 1, layouts: {md, xl, 3xl}}`), saved 300 ms after a drag ends or the last key moves a panel (and at once when the page goes away), never sent to the server. A saved layout is migrated, never thrown away (#218, below); only an unreadable one gives that width its default.
- **Reset layout:** a button at the right of the menu bar, on the Overview from 768 px only. It removes the saved layout and puts every width back to its default, and resets every chart's zoom too (#218); no confirmation, its tooltip says so: "Puts the Overview's panels back where they start, at this width and every other, and every chart's zoom; saved on this device only."
- **Navigation:** the Overview stays mounted (#154), so the layout, like the charts, is as the owner left it on return.

### Remembered zoom and layout across reloads and deploys (#218)

- **Each chart's zoom** (5 min, 30 s, 15 min, 1 h) is kept on the device, `localStorage` key `adl.monitor.zoom.v1` (`{version: 1, charts: {"5m": view, …}}`), never sent to the server. A view is the **bar spacing** (the zoom), whether the chart **follows the live edge** (the last bar in sight, so a new bar moves it on, as the library does) with the bars of room on the right, or is **parked** on the past (then the first and last times in sight), and the **price scale**: automatic, or the range the owner dragged it to.
- **Saved** 300 ms after the owner stops zooming or scrolling (wheel, drag, pinch, a double click on a scale), and at once when the page goes away. A chart only moved by new bars, a reset or a restore saves nothing.
- **Put back** when the chart's history loads (a reload, a deploy) and when a reconnect reloads it: a following chart goes to the live edge at its zoom and keeps following; a parked chart goes to its times if they are still loaded, else to the live edge at the same zoom. A chart never zoomed opens on its span (6 h, 1 h, 1 day, 5 days).
- **The Performance chart** is not remembered: it fits the period picked.
- **Layout migration:** a saved layout keeps every panel that still exists, at its place and size; an unknown panel, a second copy or one not on whole cells is dropped; a panel under a new minimum grows to it (moving left if it would pass the grid's edge), and a panel it now covers goes down under it, as a move pushes; a panel the save does not have (new in a deploy) takes its default place, or, if one of the owner's panels is there, the first free rows under it in the same columns: the owner's panels never move for a new one. A version bump migrates, never wipes. The switches, tape filters, flow settings and "My cases" already keep a saved choice and give a new one its default.
- **Reset:** "Reset layout" resets the zoom too (one button; no separate "Reset zoom"). On a phone (no "Reset layout") a double tap on a chart's scale resets it the library's way, and that is what is kept.

## Charts (TradingView Lightweight Charts)

- **Zoom and pan:** wheel or pinch, drag; time axis and crosshair in BRT (see [Times](#times)), with seconds on the 30 s chart. They open on the last 6 h (5 min), 1 h (30 s), 1 day (15 min) and 5 days (1 h). Each **loads** more to pan back to (the owner, 2026-12-19): **30 s 2 days, 5 min 3 days, 15 min and 1 h 7 days**.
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
- **Day σ (implied, #85):** mint `#64ECBC` (lavender until 2026-12-28: no line but the SMA200 is purple), today only. ±1σ solid 2 px, ±2σ dashed 1 px. **The day's open (00:00 UTC) is yellow `#FFE14D`, dotted 2 px, at full opacity** (owner, 2026-12-18), brighter than the wall line and SMA 20 so the two never read the same. A σ recorded late (#119, the recorder missed 00:00 UTC) labels ±1σ and ±2σ with the time of its IV, "+1σ · IV at 11:04 BRT", and the chart's header shows "σ · IV at 11:04 BRT" with a tooltip saying the IV was not taken at the open.
- **VWAP σ bands (#85):** light gray, ±1σ dashed, ±2σ long dashes.
- **Markers** (swings on every chart; the bot's signal, entries, exits and stop only on the **5 min and 30 s** charts, #136: the 15 min and 1 h charts keep candles, indicators, swings and levels):
  - swings: small mint dots (the σ colour), the **5/5 swing on every chart** (#153: 5 candles on each side on the 30 s, 5 min, 15 min and 1 h charts, as the 5-minute rule of #149; only the monitor's map, the trading rules are unchanged);
  - signal: a blue square with its text ("Look to buy" or "Look to sell") at the decision's close price, under it for a buy, over it for a sell;
  - **every entry and exit points at its exact fill price** (#153), not at the candle's high or low: the marker sits at the price (`atPriceBottom` / `atPriceTop`), its tip on the price. A buy is a ▲ under its price, a sell a ▼ over it, so a long's entries are ▲ and its exits ▼, a short's the other way round;
  - entry slices: blue E1–E5;
  - exit steps: orange X1–X5 ("Close" for a close-all), red "Stop" when protective stops fire;
  - hovering an entry or exit names the order: "E2 · buy 14,870 USD (0.3260 BTC) at 45,610.0" (the USD amount, the same in BTC at the fill, the fill price); a signal's tooltip names the rule that fired (#122);
  - stop: a red dashed step line labeled "Stop", which moves to break-even after X1.
- **Show switches** (one row, every chart at once): VWAP σ bands, Day σ, Open % levels, Call/put walls, Wall ranges, Wall labels, Gamma flip, Swings, Look-to signals, Trades, Shadow (#179, below), My cases (#203, below). Turning off Wall ranges keeps the wall line. **Open % levels** (#157, **off by default**) draws the day's open ±0.5, 1, 1.5 and 2 % on every timeframe, thin dashed lines in the open's yellow labelled "+1.0 %", from the `sigma` message's `open_pct` (with Day σ off, the open is drawn with them); they never widen the price scale. **Look-to signals** shows or hides the "Look to buy/sell" squares (owner, 2026-12-18: they crowd the chart); **Trades** the entries, exits and stop lines. Both affect only the 5 min and 30 s charts, the ones that draw them (#136). **EMA 9, SMA 20 and VWAP have no switch:** they are always drawn, on every timeframe (owner, 2026-12-18). The choice is remembered on the device (`localStorage`), never sent to the server.

## Defended levels and shadow trades (#179)

**Task and goal.** The defended-level detector (E4 §8, decision 2026-12-20) runs in **shadow mode**: it places no order. The owner sees on the charts where it found a defended price, how strong it scored and why, and what its hypothetical trade did, without ever mistaking it for the bot's money.

- **Data:** `GET /api/shadow?date=YYYY-MM-DD` (`ShadowDay`, #178), read from the bot's journal. The stream does not carry it: the Overview reads today's (UTC) day on load, then **3 s after each 30 s close** (the detector's beat), so a level appears within one 30 s candle of its detection. A failed read keeps what is drawn and tries at the next close. Nothing is read while the switch is off.
- **A defended level** (every chart): a short line in `shadow` at the level's price, from its first test to 15 min after its signal (to the right edge while it is **new**, or while its shadow trade is open; to the trade's last exit once closed; at least 48 px wide on the 1 h chart). A badge at its right end: **"S 46,520 · 74 · new"** (S support, R resistance, the score, the status). The status is told by style **and** word: new and entered solid 2 px; skipped dashed 1 px; expired and invalidated dotted 1 px at 50 % ("× invalidated"). Hovering the line or badge shows the detector's reason ("Shadow · Support 46,520 defended · score 74 · new", the reason, and "Why skipped: …" when it ended).
- **Keyboard:** under the switches, "Defended levels · shadow" lists the day's last 6 levels as chips with the same badge text; each takes focus and shows the reason in a tooltip (`aria-describedby`). An open shadow trade is named there too ("Shadow ▲ long open at 98,575").
- **A shadow trade** (the 5 min and 30 s charts only, as the bot's, #136): drawn like the bot's markers, each entry and exit on its bar **at its exact price**, a buy ▲ under the price and a sell ▼ over it, the tip on the price; but **hollow**, outlined in `shadow`, labelled **"Shadow E"**, "Shadow partial", "Shadow trail", "Shadow stop"… Its stops are **dashed** `shadow` lines labelled "Shadow stop" (the moved stop "Shadow stop (moved)", from the first exit: the journal has no time for the move). Hovering a mark names the hypothetical order: "Shadow entry · buy 1,000 USD at 98,575.0 · stop 98,550.0 · score 74 · not an order"; an exit's R, and on the last one the result "+1.50 R · +0.000012 BTC". They never widen the price scale.
- **Switch "Shadow"** (on by default): hides the levels, the shadow trades and the chips on every chart.
- **Detail page:** a filter **All · Live · Shadow** (`aria-pressed`, `?source=live|shadow` in the URL). The shadow section has a dashed `shadow` border, "Shadow trades · defended levels", "Hypothetical: the bot placed no order. Never counted in the P&L or on Performance.", the day's levels by status ("3 defended levels: 1 new, 1 entered, 1 skipped"), and a table: **Entry BRT · Side ("Shadow ▲ Long") · Score · Entry · Stop · Exits · Result R · Result BTC · Status**, the results in `up-text` / `down-text` with their sign.
- **Never in the books:** the top bar's P&L tiles and the Performance page read the account stream and `/api/performance`, which skip the shadow lines (#178); the page adds nothing.
- **Later:** the DOM / tape overlay of the flow signs is #182, at the end of this file.

```gherkin
Scenario: a defended level on the charts
  Given the detector journals a defended support at 98,580 with score 61 at a 30 s close
  When the next 30 s candle closes
  Then every chart shows a short line at 98,580 with "S 98,580 · 61 · new"
  And hovering it, or focusing its chip, shows the detector's reason

Scenario: the Shadow switch
  Given a shadow trade entered at 98,575
  When the owner turns "Shadow" off
  Then the levels, the hollow "Shadow" marks and the dashed stops are gone
  And the day's P&L tiles are unchanged
```

## Flow column

Measured on the live feed (#113): about 54 trades a second, median 0.079 BTC; of 3,229 trades in 60 s, 1,332 were ≥ 0.1 BTC, 1 was ≥ 1 BTC. Deribit reports one aggressive order as many fills, one per price level it sweeps, all at the same millisecond.

- **Aggression ≥ N BTC (#113): a continuous meter**, not a 5-minute window.
  - N is the lower of the two tapes' thresholds (#102); 0.1 BTC by default.
  - Buy and sell aggression of the **aggregated prints** of N BTC or more (block trades excluded), updated on every message and **exponentially decayed**: a print of B BTC that is t seconds old counts B × 2^(−t/H). The half-life H is **5 s, 15 s (default) or 60 s**, picked in the card's header and kept on the device (`localStorage`, `adl.monitor.flow.v1`). "Now" is the server's time of the last message (the book's keep-alive moves it at least once a second), so the meter decays when nothing trades.
  - Shows the buy/sell bar, ▲ Buy, ▼ Sell, Net in BTC, and the net's direction (▲/▼) with its speed in BTC per second (net × ln 2 / H: the flow rate a steady stream would settle at).
  - **Since 21:00 BRT (00:00 UTC): net ±X BTC**: the cumulative net delta of the day's aggregated orders of N BTC or more. The server sends the day so far, by order size, when the page connects (`day_delta`, ADR 0008); the page adds what follows. When the server started counting after midnight the label reads "Since 11:02 BRT" (#114; the exact UTC time in its tooltip).
  - The card also holds the **Aggregate prints** switch (on by default, kept on the device).
- **Times & Trades, two tapes**, identical apart from the filter:
  - **Big players ≥ 1 BTC** on top, **Times & Trades ≥ 0.1 BTC** below it (#113's defaults; they were 5 and 1 BTC, which dropped 99.9 % of the prints).
  - **Aggregated prints (#113):** fills with the same millisecond and the same side (and both on the book, or both block trades) are one aggressive order: one row with the summed BTC and USD, the price as first→last by Deribit's trade sequence ("44,250.0→44,253.5"), and the number of fills after the side ("▲ Buy ×7"). With the switch off, each fill is its own row. **The filter applies to the row's size**: the order's when aggregated, the fill's when not; the summary line and the meter follow the same rule.
  - **Size filters (#102):** each tape has its own threshold, picked in its header: presets **0.05 · 0.1 · 0.2 · 0.5 · 1 · 2 · 5 · 10 · 20 BTC** (#113), or "Custom…" (0.01–1000 BTC, to the hundredth; anything else is refused with "0.01–1000"). The choice is kept on the device (`localStorage`, `adl.monitor.tapes.v1`), never sent to the server; a value the owner saved before #113 is kept, only an unsaved tape gets the new default. On a phone the tapes' tabs show the thresholds too.
  - **Fixed heights (#113):** the big-players tape is a box of **15 rows** and the other one of **30**, a row being 20 px, with the header row above; the box neither shrinks with few prints nor grows with many (the newest 60 rows scroll inside it). The empty state ("No prints of 1 BTC or more yet.") sits inside the box.
  - The title shows the threshold ("Big players ≥ 2 BTC"), and so does the summary line.
  - Columns: Time BRT (to the millisecond, "10:05:07.250"; the exact UTC time in the row's tooltip), Price (or first→last), **BTC** (USD amount ÷ price; 2 decimals), USD (thousands), Side (▲ Buy or ▼ Sell, then ×N for an aggregated order, then "· block").
  - **Row colours (#102):** buy rows get a green (`up`) background, sell rows a red (`down`) one. The alpha grows with size, linearly from 12 % at the tape's threshold to 40 % at 20 × the threshold (and stays at 40 % above). The text on a tinted row is `text` (≥ 4.5:1 on the 40 % tints of both colours), and the side keeps ▲ Buy / ▼ Sell, so colour is never the only signal.
  - **New rows flash (#113):** a row that arrives within 2 s of its trade (by the server's clock) brightens once for 600 ms; the welcome's older prints do not. No flash under `prefers-reduced-motion`.
  - Prints of 20 BTC or more are bold.
  - Each tape has a summary line: "Last 5 min ≥ 2 BTC: N prints · buy X · sell Y · net ±Z BTC".
  - **Live (#102):** with a mainnet read-only key the server reads Deribit's raw channels, so every trade is its own row within 250 ms; without one, the 100 ms channels (the same trades, grouped by the exchange). The data-age card says which: "flow: raw" or "flow: 100 ms".
  - **Speed (#113):** at about 50 trades a second the page redraws at most once per animation frame; a frame redraws only the rows that are new or changed (rows are memoised on their print), never the whole table per trade.
- **DOM (full height): a moving price ladder (#113)**
  - **Fixed rows:** 40 price rows (28 on a phone), one per group step, highest on top; the price levels stay put and the **last traded price's row** is highlighted (`info` at 20 % with an outline and "◀") as it moves up and down through them. The visible span is the grouping × the rows: the **Group by 0.01 · 0.1 · 1 · 10 · 100 · 1000 USD** buttons set the zoom (default 1). Below the tick size (0.5 on BTC-PERPETUAL) each tick is a row, with a note saying so.
  - **Columns:** Sold · Bid · Price · Ask · Bought. Bid and Ask are the resting BTC grouped into the row (bids round down and asks round up, so a bucket never crosses the mid), with a size bar on one scale for both sides; levels of 25 BTC or more are bold. Sold and Bought are the **BTC traded at that level since the last recenter**: sells hitting the bids and buys lifting the asks (block trades excluded).
  - **Auto-recenter:** when the last price comes within **20 % of the ladder's height from either edge** (with 40 rows: the top 8 or the bottom 8 rows, or off the ladder), the ladder recenters on it, which also starts the traded volume again. It never recenters while the price stays in the middle 60 %. The usual ladder behaviour (Sierra Chart, Jigsaw, ATAS): by distance from the edge, not by a σ rule. A new grouping recenters too.
  - **⟳ Center** forces a recenter on the last price (the mid before any trade). The **Auto-center** switch turns auto-recentering off (kept on the device, `adl.monitor.flow.v1`).
  - Above the ladder: "Last 98,618.0 · spread 0.5".
  - "⚑ pulled" and "⚑ added" flags in yellow on the row's price last 1 s.
  - **VP · Δ column (#390, #396):** the shown profile (Swing or Day, saved per DOM) as gray bars against its busiest price, and over them its aggression delta (buy − sell, `up` green / `down` red). The delta is scaled to the **largest |delta| of the whole shown profile** (every row of it, not only the rows on screen): that price fills the **Δ bar width** setting (20–100 %, 30 % by default, `adl.monitor.deltaWidth.v1`, per DOM) and every other row is in proportion, width = Δ bar width × |delta| / largest |delta|. A non-zero delta keeps 2 px; a row with no bin draws nothing; the hover text gives the exact USD. Two scales were dropped: #396's largest |delta| on screen (a breakout into a fresh, lightly traded region filled the column on every row) and #421's largest volume (net delta is about 1.5 % of gross volume: live on 2026-12-29 the largest |delta| was 1.4 % of the largest volume on Day, 1.6 % on Swing, so every bar sat at 2 px whatever the setting).

## Top bar

| Card | Content |
|---|---|
| Instrument | Name, stream state with a dot (live, connecting, lost, closed) |
| Margin balance | Balance, B short and its margin band, "B 74.4K · 10 % band" (#152; the tooltip gives B exact, the band and the initial-margin rate); a late book (#123) adds "B · late, 11:39 BRT" in amber, with why in its tooltip |
| **Gamma regime · 0DTE** | ▲ POSITIVE (cyan) or ▼ NEGATIVE (orange; the card border turns orange too); the flip level; "spot N above or below the flip (±x %)"; one line on what it means. Unknown when there are no walls yet. |
| Day P&L | USD, its % of B ("−0.38 % of B"), a meter from −0.5 % to +1 % of B (#152), text state ("21 % of the daily target" or "⚠ 75 % of the daily drawdown"), and the distances ("1,022.54 USD to the target · 92.95 USD to the drawdown"). Under the total, the split (#136): "Realized −12.40 USD · Open +33.10 USD", signed, same precision; "Open 0.00 USD" with no position. Open is the open position's floating P&L (Deribit's `floating_profit_loss`, BTC, at the index); Realized is Day P&L − Open, so it also carries the BTC price move on the balance. The tooltip gives both in % of B and says so in one line. Hidden while either part is unknown. |
| Week P&L | USD, its % of B, a meter from −1.5 % to +3 % of B (the goal reported only), and the distances to the goal and the drawdown |
| Data age | Candles, walls and flow against the C10 limits: ✓ / ! / ×; and which channels feed the tapes and the DOM, "flow: raw" or "flow: 100 ms" (#102); the server's clock at its last message, "11:00:00 BRT" (#114) |

The balance card adds "Books reset 21:00 BRT (00:00 UTC)" and the gamma card "0DTE expiry 05:00 BRT (08:00 UTC)" (#114).

The middle column also opens with **the day's range and the open trade**:
- 1σ in USD, the 68 % and 95 % ranges, and where the price is now in σ;
- **the open trade (#191): what is open now, apart from what was built.** Exits are a % of the trade (15/20/20/20/25), not whole slices, so "2 of 5" never stands for what is open. Rows, in this order (tabular figures; every % is of what was filled):
  - **Open** (first, 14 px semibold): "25,720 USD · 85 % of 30,260 (≈1.7 slices)": the USD still open, its % of the USD filled, and the slices it is worth to one decimal with "≈". With no exit taken it equals Built: "30,260 USD · 100 % of 30,260 (2 slices)". Before the first fill: "nothing filled yet".
  - **Built** ("Building" while the build is on): "2 of 5 slices · average 46,455.5".
  - **Exits:** one line per step, each step taken with ✓, its % and its average fill price ("X1 ✓ 15 % at 46,424.0"), then each resting reduce-only limit with its % and limit price ("X2 resting 20 % at 46,129.5"); once it fills it reads ✓. "none yet" before any. From `open_trade.exit_steps` (the bot's `exit order` and `fill` lines).
  - **Stop:** one line per resting stop price with the USD it covers, "· break-even" when it sits less than 1 USD from the average entry: "46,455.0 · break-even (25,720 USD)".
  - **Side** ("Long since 17:15", the exact UTC time in its tooltip) and the **Range** it was decided on.

## Times

The owner reads the screen in Brasília time; the bot's rules stay in UTC (#114, ADR 0008).

- **Shown in BRT, stored and sent in UTC.** Every time on the screen is in BRT (`America/Sao_Paulo`, UTC−3: no daylight saving since 2019; the IANA zone follows the law if that changes). The server, the stored files and the WebSocket messages keep UTC (ISO 8601 with Z). The device's own zone never matters.
- **One helper:** `frontend/src/lib/time.ts` (`Intl.DateTimeFormat`, one constant `DISPLAY_ZONE`, label "BRT"). Nothing else formats a time.
- **Every time names its zone:** "Time BRT" heads the tapes, each chart's header carries "BRT", the crosshair reads "17/12 21:00 BRT". The exact UTC time is in the tooltip ("2026-12-18 13:05:07.250 UTC").
- **Charts:** the data stay UTC seconds; only the labels change, through `localization.timeFormatter` (crosshair: "17/12 21:00 BRT", with seconds on the 30 s chart) and `timeScale.tickMarkFormatter` (axis: "21:05", "21:05:30"). The chart picks its day ticks on UTC days, so a day tick falls at 00:00 UTC and reads "17/12 21:00".
- **Day boundaries stay UTC:** the 30 s and 5 min candles keep their UTC boundaries; VWAP and the day σ start at 00:00 UTC, shown as 21:00 BRT (the σ open's label: "Open 21:00 BRT").
- **Rules give both zones:** "Books reset 21:00 BRT (00:00 UTC)", "0DTE expiry 05:00 BRT (08:00 UTC)", "flat until 21:00 BRT (00:00 UTC)", "no entries until Sunday 21:00 BRT (Monday 00:00 UTC)", the aggression card's "Since 21:00 BRT (00:00 UTC)".
- Text written by the server (the balance card's flags and "why unavailable" lines) keeps the UTC it names.

## Menu bar and the Detail page (#154)

**Task and goal.** After a trade, the owner opens Detail and, within a minute, can say why the bot took it: the decision, every slice and exit, and the evidence the bot had at each moment (the candle, the indicators, the swings, the range, the regime, the flow, the stop, the money). Read only: nothing on the page can send an order.

**Menu bar** (top of every page, above the top bar): **Overview · Detail · Performance**.
- Client-side routes `/`, `/detail` (`/detail?date=YYYY-MM-DD`) and `/performance`; the server answers each with `index.html`, so a reload or a shared link opens the same page. Back and Forward move between them.
- Real links (`<a href>`): Tab and Enter reach them, a middle click opens a new tab. The current page has `aria-current="page"`, an `info` underline and bold text (not colour alone).
- **The Overview stays mounted while another page shows** (hidden), so its charts keep their zoom, pan, switches and streams, and nothing reloads on return.
- Performance is the bot's results by period (#155, below).

**Layout of Detail** (one column, every width; the table scrolls sideways under 960 px):
1. **Header card:** "Detail · the bot's journal", the line "Every decision with the evidence the bot had at that moment. Read only: nothing here sends an order.", and the day: ◀ (the day before), a date picker "Day (UTC)", ▶ (the day after; off on today). Under it the day's window in BRT and when it was read: "17/12 21:00 to 18/12 21:00 BRT (00:00 to 24:00 UTC) · read at 18:00:05 BRT · last line 17:45:00 BRT" (exact UTC in the tooltip). The journal's files are UTC days (#114), so the picker is a UTC day.
2. **The table** (a real `<table>`, `scope="col"`): **Time BRT · Event · Side · Price · USD · BTC · Stop · Rule and reason**. Times to the second in BRT, the exact UTC time in the row's tooltip. BTC is the USD amount at the event's price, from the server.
   - **One trade is one group** (`<tbody>`), collapsed by default. Its header row is one button (`aria-expanded`): "▸ Trade 5992083 · ▲ Long · decided 17:15 BRT · range 45,363.5–45,636.5 · avg entry 45,595.8 · slices 2 · 14,670 USD · −43.06 USD (−0.000947 BTC · −0.11 % of B) · duration 24 min 40 s · closed". The P&L is `up-text` for a gain and `down-text` for a loss, the same size and weight (PRD §10); an open trade reads "–" and "open".
   - **One row per event:** the look-to decision ("Look to buy/sell"), E1–E5 (each slice's first fill, re-entries included), "Capped by the drawdown left" (a slice placed smaller or refused by C2) and other refusals, "Stop placed" (each slice's protective stop), "Stop moved" (break-even and other moves), "Stop" (protective stops filled, one row for the stops of one second and price, their USD summed), X1–X5 and "Close" (exits), "Build ended", "Close-all" / "Close" (C3, C9, C11 or a playbook close), "Continuation confirmed / pullback / ended", "Trade closed". Event colours follow the chart markers: signal `info`, entries `entry`, exits `exit`, stops and refusals `stop`, the rest `muted`; each row keeps its words, so colour is never the only signal.
   - Rows outside any trade (a signal that opened none, a continuation) sit in a last group, "Outside a trade".
3. **The evidence panel:** a signal, entry or exit row's event is a button ("Look to buy ▸ evidence", `aria-expanded`); it opens a panel under the row, a `<dl>` in columns of 260 px:
   - **5 min close** "45,621.5 · 17:15 BRT" (the 5-minute close before the event), **EMA 9**, **SMA 20**, **VWAP**, **RSI 14**;
   - **Swing high (5/5)** and **Swing low (5/5)** with their pivot candle's time, "45,462.0 · 16:50 BRT";
   - **Range** "Put 45,363.5–45,636.5 · zone 45,363.5–45,773.0 · stop edge 45,227.0";
   - **Regime** "▲ Positive gamma · flip 45,120.0";
   - **Flow gate** "✓ go · ours 412,300 vs theirs 198,700 USD · net +213,600 USD" (the decayed aggressor volume; the gate's reason with the half-life in the tooltip), "× no-go" otherwise;
   - **Stop** "45,462.0 · swing low 16:50 BRT", or "· the edge", or the rule's reason (the full reason in the tooltip);
   - **B · slice · drawdown left** "39,550 · 7,910 · 197.75 USD".
   - A value the journal did not hold then reads "not journaled" (lines from before #154 carry no indicators; the gate then comes from the trade's last slice line, B from the day's book).

**States**

| State | What the page shows |
|---|---|
| Loading | In place of the table: "Reading the bot's journal for 2026-12-18 (UTC)…" (`role="status"`). |
| Empty day | "No decisions on 2026-12-18 (UTC): no look-to signal, entry or exit. The bot watched; every 5-minute close was "nothing"." With no file that day: "No journal for 2026-12-18 (UTC): the bot wrote nothing that day. It was not running, or the day has not started." With no journal at all: "No journal found: the monitor reads the bot's journal volume read only, and it is empty or not mounted (--journal-root)." |
| Error | "Could not read the journal: GET /api/journal: 500." and "Retrying in 30 s. Retry now" (`role="alert"`). |
| Stale | Today's journal is read again every 30 s. When a read fails with rows shown, the rows stay at 45 % opacity under an amber banner: "Could not refresh the journal at 18:01:05 BRT (…). Showing it as read at 18:00:35 BRT, greyed; retrying in 30 s. Retry now". An earlier day is read once (again only after a failure). |

**Server** (ADR 0008: the browser does no trading arithmetic): `GET /api/journal?date=YYYY-MM-DD` (`JournalDay`, `monitor/journal_day.py`) reads the journal read only and returns the rows with their evidence, and per trade the average entry (harmonic, inverse), the P&L in USD, BTC and % of B (net of fees since #215: the exchange's fee per fill when journaled, else estimated at the taker rate; the gross and the fees ride along), the duration (first entry fill to the last fill) and the stop's basis. A bad date is a 422; a day with no file is an empty day. The bot adds the evidence to its signal, entry and exit `mark` lines (`bot/evidence.py`) and the zone and edge to its `trade` line.

```gherkin
Scenario: the decision's evidence
  Given trade 5992083 of 2026-12-18
  When the owner opens Detail for 2026-12-18 and expands it
  Then the "Look to buy" row shows close 45,621.5, the put range 45,363.5–45,636.5, positive gamma, the flow gate, EMA 9, SMA 20, RSI and the swing used
  And E1 shows buy 7,910 USD (BTC amount) at 45,626.5 with its stop

Scenario: navigation
  Given the Overview page
  When the owner clicks Detail
  Then the URL is /detail and Overview's charts keep their state on return
```

## The Performance page (#155)

**Task and goal.** The owner opens Performance and, within 10 seconds, can say how much the bot made or lost over the last hours, days, week or since it started, in BTC and in USD, how deep the worst fall was, and where today and this week stand against the target and the drawdown. Read only.

**Data (server, ADR 0008).** The books service (`adl-books`) already reads the account every minute with the monitor's read-only key; it stores that reading as the minute's **equity snapshot** (time, equity BTC, balance BTC, index USD, open P&L) under `<data>/account/<ASSET>/date=YYYY-MM-DD/part.parquet` (`data/store.py`, `AccountStore`). The monitor mounts the data read only, so it reads them and never writes; retention deletes a day past two years (`retention.clean_account`). Before the first snapshot, each day's book (00:00 UTC, or late) is one point. `GET /api/performance?period=1h|4h|8h|12h|1d|2d|3d|1w|1M|all&unit=btc|usd` (`PerformanceData`, `monitor/performance.py`) returns:
- **the points:** the P&L from the period's first point (0 there; for `all` the first book), thinned to the finest bucket that leaves at most 400 points (1 min for 1h, 2 min for 8h, 15 min for 3d, 2 h for a month), each the last reading of its bucket at its own time; each carries the BTC balance and its source (book or snapshot). Deposits the books keep out of the P&L are taken out. **USD** is the equity in USD, as the books measure the day (C3–C5): it carries the BTC price move on the balance; **BTC** does not;
- **the trades:** the journal's closed trades whose last fill is in the period, each on the chart point at or after its close;
- **the tiles:** the period's P&L in BTC, USD and % of today's B; the trades and the win rate; the largest drawdown (peak to trough on every point, not the buckets); today's and this week's P&L against the books' target and drawdown, as the top bar computes them;
- **the age:** the last snapshot, its age and `stale` past 3 minutes; what is not known, and why (`missing`).

**Layout** (one column, every width):
1. **Header card:** "Performance · the bot's accumulated P&L", one line on what it shows, the **period buttons** "1h 4h 8h 12h · 1d 2d 3d · Week · Month · All" (default 1d) and the **unit switch** "BTC | USD" (default BTC). The choice is in the URL (`/performance?period=8h&unit=usd`), so a reload or a shared link opens the same view; the defaults are left out.
2. **Tiles** (five, in a row from 1280 px, two a row below): **P&L · the last 8 hours** "+0.00001060 BTC" with "+0.82 USD · +0.18 % of B" under it (`up-text` / `down-text`, same size and weight; the tooltip says USD carries the BTC price move and which B); **Trades · win rate** "3 trades" with "67 % won · 2 won, 1 lost"; **Largest drawdown** "−0.00000476 BTC" with "−0.11 USD"; **Today · target +1 %, drawdown −0.5 % of B** "+1.71 USD · +0.38 % of B", "38 % of the daily target", "2.81 USD to the target · 3.97 USD to the drawdown"; **This week · goal +3 %, drawdown −1.5 % of B** the same for the week. From 75 % of a drawdown the state reads "⚠ 80 % of the daily drawdown" in `warn` with a `warn` border; at the limit "Daily loss limit reached".
3. **The chart** (Lightweight Charts, 420 px): header "Accumulated P&L in BTC · BRT · 22/12 10:00 to 22/12 18:00 BRT · Starts at 0 on 22/12 10:00 BRT, the period's first equity snapshot · one point per 2 min", and a legend "━/━ P&L above / below 0 · ┄ BTC balance (left scale)".
   - **P&L:** a baseline line at 0, `up` above and `down` below with a light fill, 2 px; the 0 is a dashed `muted` price line labelled "0". BTC to 8 decimals, USD to 2.
   - **Balance:** `info`, dotted 1 px, on the left scale (8 decimals), drawn under the P&L.
   - **Trades:** one marker per closed trade on the line: a gain ▲ above it, a loss ▼ below it, the signed USD as its text ("−43.06"), so colour is never the only signal. Hovering a marker's time shows a tooltip: "Trade 5992083 · ▲ Long · closed 18/12 17:40:10 BRT · −43.06 USD (−0.00094715 BTC · −0.11 % of B)".
   - Time axis and crosshair in BRT (time.ts), as the other charts.
4. **Closed trades** (a real `<table>`, `scope="col"`): Trade · Closed, side and P&L (net of fees, #215: the gross and the fees in the row's tooltip) · Detail, with the link "Open 2026-12-18 in Detail" (`/detail?date=…`). The table is the markers' keyboard and screen-reader way in.
5. **Not known** (when there is): the server's reasons, e.g. "No equity snapshots yet: the books service stores one a minute; until then the line is the daily books (00:00 UTC)".
6. A footer: "Read at 18:00:05 BRT · last snapshot 18:00:00 BRT · books since 2026-12-18 (UTC)".

**States**

| State | What the page shows |
|---|---|
| Loading | "Reading the equity snapshots and the books…" (`role="status"`). Switching the period or unit keeps the last view at 45 % opacity until the new one comes. |
| Empty history | In place of the chart: "No history yet: the books service writes the day's book at 21:00 BRT (00:00 UTC) and an equity snapshot every minute; nothing is recorded yet." |
| Empty period | "No equity reading in the last hour. The last snapshot is from 22/12 18:00 BRT. Pick a longer period." |
| Stale | The last snapshot is older than 3 minutes: an amber banner "The last equity snapshot is 10 min 12 s old (18:00:00 BRT): the books service stores one a minute, so it is not writing. Showing the data as it is; the line ends there.", the rest at 45 % opacity. |
| Error | "Could not read the performance: GET /api/performance: 500." and "Retrying in 60 s. Retry now" (`role="alert"`). A failed refresh with data shown keeps it greyed under an amber banner, as Detail. |

The page reads again every 60 s (a snapshot a minute).

**Accessibility.** The period and unit buttons are `<button>`s with `aria-pressed`, in groups named "Period" and "Unit", 32 px tall; Tab and Enter or Space work, the focus ring is `info`. The chart has an `aria-label` naming the unit, the period, the zero baseline, the balance and the number of trades; the trades are also in the table. Gains and losses carry their sign and ▲/▼, never colour alone.

```gherkin
Scenario: the period switch
  Given snapshots every minute for 3 days
  When the owner picks 8h
  Then the chart shows the last 8 hours and the tile shows that period's P&L in BTC and USD

Scenario: from the start
  When the owner picks All
  Then the line starts at the first book row (2026-12-18) at 0
```

## The Settings page (#166)

**Task and goal.** The owner changes the wall ranges' half-widths, separately for the call and the put ranges and per type of day, sees the ranges they would give today before saving, and saves with no deploy. Only these widths: the constitution's values (tier 1) are never on this page.

**Menu bar:** Overview · Detail · Performance · **Settings** (`/settings`, served `index.html` like the others).

**Layout** (one column):
1. **Header card:** "Settings · wall ranges", what a width is and that a change applies from the walls recorder's next minute, and "No login yet: this page works on this machine only (127.0.0.1)."
2. **Active now:** the source, "From the settings file, changed 19/12 11:00 BRT by Settings page." or "From the env widths (ADL_WALL_HALF_WIDTH_PCT_*, else the defaults): no settings file." An ignored file and a read-only settings folder each get an amber line saying what applies instead.
3. **The form:** a real `<table>`: rows ▲ Call ranges and ▼ Put ranges (`scope="row"`), columns Quiet · Normal · High (`scope="col"`) with the days each covers, today's column marked "today". Each cell is a text input with `inputmode="decimal"` and a hidden label ("▼ Put ranges, Quiet day, half-width in %"); a changed value has an `info` border and the word "changed".
4. **Save widths** with its consequence under it (`aria-describedby`): "Applies from the next minute to new wall rows; ranges already recorded and open trades keep theirs." **Reset to defaults** with its own: "Removes the settings file: the env widths apply again (quiet 0.10, normal 0.20, high 0.30 % on both sides) from the next minute. …" No confirmation dialog: the consequence is said before the click.
5. **Preview:** "Today 2026-12-19 (UTC) is a quiet day: call ± 0.10 %, put ± 0.15 %." and "For the walls of 10:59:00 BRT, the latest row.", then a table Wall · Strike · Range recorded now · With these widths, every ranked wall; a range that changes is `info`, bold, with "changed". It follows the typing (250 ms after the last key) and is computed by the server.
6. **Recent changes:** the last 10, newest first: "19/12 11:00 BRT · Settings page · put quiet 0.10 → 0.15 % (env → file)".

**States**

| State | What the page shows |
|---|---|
| Loading | "Reading the wall-range settings…" (`role="status"`). |
| Error | "Could not read the settings: GET /api/settings/ranges: 500." and "Retrying in 30 s. Retry now" (`role="alert"`). |
| Not a number | Under the cell: "× Enter a number, like 0.15."; the preview waits. |
| Refused | Under the cell, from the server: "× Call normal: above 0 and at most 2 %."; a side out of order under the table: "× Put: each day type must be at most the next (quiet ≤ normal ≤ high)." `aria-invalid` on the input; Save is off; nothing is written. A refusal at save: "Refused, nothing was written: …" (`role="alert"`). |
| Saved | "✓ Saved at 11:00:05 BRT. The walls recorder uses these widths from its next minute; ranges already recorded and open trades keep theirs." |
| Read only | The inputs and buttons are off; the amber line says the settings volume is not mounted writable and that `scripts/deploy.sh ranges set` still works. |
| No walls today | The preview says "No wall row today yet: …" and shows no table. |

**Server** (ADR 0008): `GET /api/settings/ranges` (`RangeSettingsView`: the active widths, source, defaults, `writable`, today's preview, history), `POST /api/settings/ranges/preview` (`RangesPreview`), `PUT /api/settings/ranges` (the six widths only, `SideRangeWidths`; 422 `RangeRefusal` and nothing written), `DELETE /api/settings/ranges` (reset). The monitor's only writable mount is the `settings` volume.

```gherkin
Scenario: change the put range width from the page
  Given a quiet day and put wall 46,000
  When the owner sets put quiet to 0.15 % and saves
  Then the next minute's put range is 45,931–46,069 and the call ranges keep 0.10 %

Scenario: a bad value is refused
  When the owner enters call normal 3 %
  Then the page says "at most 2 %" and nothing is written
```

## "I'd take this": the owner's cases (#203)

**Task and goal.** On any chart, the owner tags a candle he would have traded ("exactly the type of market condition I want to catch") in under 15 seconds, without leaving the Overview, and later sees what the analyst found about it: the features at that moment, the similar moments in history, and his plan replayed on them. His own eye is the source of hypotheses; a case never changes the bot.

**On the charts (every timeframe).**
- **Pick a candle:** a click on a chart picks the candle under the pointer; the header shows "Candle 20/12 00:08:30 BRT ×" in `case` (× clears it, a second click on the same candle too).
- **"★ I'd take this"**, a small pill at the right of each chart's header (before the move handle), always there so the keyboard reaches it: it opens the form on the picked candle, or on the last closed one when none is picked. Its accessible name says which ("I'd take this: the 30 s candle of 20/12 00:08:30 BRT").
- **The form** is a modal dialog (`role="dialog"`, `aria-modal`, focus on the side, Esc or Cancel closes, focus returns to the button): the candle in BRT with its OHLC and ◀ ▶ to step to the candle before or after (keyboard: no need to click the chart); **Side** ▲ Long / ▼ Short (`aria-pressed`); **Entry, Stop, Target**, all optional, prefilled with the candle's close, one tick beyond its extreme (under the low for a long) and the next wall in the trade's direction (any rank, either side, from the walls row known at the candle's close; empty when none); a line "Stop 26.2 bp from the entry, target 3.4 R." and, under 25 bp, "The analyst replays it with the 25 bp minimum stop."; **Note** (500 characters, a counter). A price the owner typed is never re-prefilled when he changes the side or steps the candle. Under the fields: "Saved on this machine only, in the cases journal: never sent anywhere else, and the bot never reads it." **Save case** / **Cancel**.
- **States:** a problem is under its field (`aria-invalid`, "× A long's stop is below its entry."); a refusal from the server: "Refused, nothing was written: …" (`role="alert"`); a read-only cases folder: an amber line and Save off.
- **The ★:** a small marker at the case's candle, in `case` (`#BEF264`), "★" over an ▲ under the bar for a long, ▼ over it for a short (shape and glyph, never colour alone). The case's moment is its candle's close, so a case tagged on the 30 s chart sits on the 5 min candle that holds it, and a 5 min case on the 30 s bar that closes with it. Hovering it: "My case · ▲ Long · the 30 s candle of 20/12 00:08:30 BRT · entry 46,250.0 · stop 46,129.0 · target 46,666.5 · “note”". Each chart's `aria-label` adds "your cases, a ★ at each tagged candle".
- **Switch "My cases"** (on by default) hides the ★ on every chart.

**Research page.** Above the reports, **★ My cases**: a real table, Candle BRT · Chart · Side · Entry · Stop · Target · Note, with **Edit** (the same form, no candle steps) and **Delete** (then "Delete it" / "Keep": the consequence before the click). Empty: "No case yet: on the Overview, click a candle on any chart, then ★ I'd take this." In a report, **My cases studied**: how the moments are matched (a `<details>`), and per case its features as a definition list (moment and source, price and open, from the open in % and σ, beyond ±1σ, the sweep, the aggression, the candle's delta, the volume, the trend with EMA 9 / SMA 20 / VWAP, the session, the gamma regime, the nearest walls, the DOM, what the bot did), the pattern, the plan replayed, "30 similar moments, of 1,204 that share the pattern", the results table (Sample · n · Wins · Win % · Exp. R · Gross R · Fees R · Total R: all, the older half, the newer half out of sample, per source) and the moments in a `<details>` table. **Shadow hypotheses**: a pattern ten cases share, in the proposal's amber box "proposal — needs the owner's approval".

**Server.** `GET/POST /api/cases`, `PUT/DELETE /api/cases/{id}` (`CaseList`, `CaseInput`, `CaseData`; 422 `CaseRefusal`, 409 read only, 404 unknown id). The journal is `cases.json` in its own `cases` volume (`ADL_CASES_DIR`), written by the monitor only, read by the analyst only, never mounted by the bot. The study is the analyst's (`analyst/case_study.py`), in each night's report (`AnalystReport.cases`).

```gherkin
Scenario: tag a candle
  Given the owner picks the 30 s candle of 2026-12-20 03:08:30 UTC
  When he chooses "★ I'd take this", keeps "▲ Long" and writes a note
  And saves
  Then the case is saved and listed on the Research page
  And a ★ is drawn under that candle on the 30 s chart and under 03:05 on the 5 min chart

Scenario: a case never changes the bot
  When the owner saves, edits or deletes a case
  Then only the cases journal changes: the bot's journal, the data and the settings are as they were
```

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
| `sigma` | `#64ECBC` (mint; lavender `#B48CFF` until 2026-12-28) at 50 % | day σ lines; swings at 100 % |
| `wall` | `#F2C94C` at 55 % (rank 1), 30 % (ranks 2–3) | walls |
| `wall-band` | `#8B95A3` at 12 % / 5 % | ranges; edges at 45 % / 25 % |
| `flip` | `#22D3EE` at 60 % | gamma flip; positive regime |
| `entry` / `exit` / `stop` | `#4DA3FF` / `#FF9F43` / `#FF5C5C` | trade markers and stop |
| `shadow` | `#F472B6` | defended levels and shadow trades (#179): never the bot's money |
| `case` | `#BEF264` | the owner's cases, ★ (#203): his own eye, never an order |
| `warn` | `#FF9F43` | 75 % of a limit; negative gamma |
| `info` | `#7AB8FF` | RSI, signals, notices, focus ring, the current page in the menu bar |

Type: Inter, tabular figures for every number; 11–14 px body, 20 px for the P&L and regime figures. Radius: 10 px cards, 6 px charts, 999 px switches.

## Components

`MenuBar` (#154; "Reset layout", #156), `PanelGrid` (#156: the grid, the move handles and the resize corners), `DetailPage` (`JournalTable`, `TradeGroup`, `EventRows`; #154), `PerformancePage` (#155: period and unit buttons, `TileCard`, `ProgressCard`, `TradesTable`), `PerformanceChart` (#155), `SettingsPage` (`WidthsForm`, `PreviewCard`; #166), `TopBar` (`InstrumentCard`, `Balance`, `GammaRegime`, `PnlMeter` ×2, `FreshnessChips`), `StreamBanner`, `IndicatorSwitches`, `PriceChart` (the series above, the `WallBand` primitive, markers, panes; the `ShadowPrimitive`, #179), `ShadowLevels` (#179), `HigherTimeframeChart`, `DayRangeCard`, `OpenTradeCard`, `AggressionMeter` (props `minBtc`: the lower threshold, `halfLife`, `aggregate`), `TapeTable` (props `minBtc`, `name`, `rows`: 15 or 30, `aggregate`, `onChange`: the threshold picker), `BookColumn` (props `depth`, `autoCenter`; the grouping inside), `PhoneSwitch`.

## States

| State | What the page does |
|---|---|
| Loading | Each chart shows "Loading the 5 min history…"; the top bar fills as soon as `account` arrives. |
| Live | Green dot, "Live · Deribit stream via our server". |
| Stream lost | Everything below the top bar at 45 % opacity. Amber banner: "Stream lost 38 s ago. Showing the data from 11:36:22 BRT, greyed. Reconnecting (attempt 3, next in 4 s). The bot takes no entries on stale data (C10)." The data-age chips turn amber, or red past their limit. |
| No walls yet | No walls, ranges or flip; the gamma card shows "Unknown". Banner: "No walls yet. The first walls are computed at the next full minute from today's 0DTE chain. Until then the bot does not trade (no wall range)." |
| Market closed | Blue banner: "BTC-PERPETUAL is not trading. Deribit maintenance from 05:00 to 05:30 BRT (08:00 to 08:30 UTC). The charts show the last prices; the stream resumes by itself." |
| Bad day | Day P&L in `warn` with "⚠ 75 % of the daily loss limit" from 75 %. At the limit it turns `down-text` with "Daily loss limit reached: flat until 21:00 BRT (00:00 UTC)"; the week's: "no entries until Sunday 21:00 BRT (Monday 00:00 UTC)". Losses are never smaller or fainter than gains. |
| Negative gamma | The regime card is orange with ▼ NEGATIVE and its meaning. |
| No σ today | No σ lines; the range card reads "No day σ: the 0DTE chain had no IV at 00:00". |

## Accessibility

- Colour is never the only signal: sides carry ▲/▼ and "Buy"/"Sell", the regime carries ▲/▼ and its name, the data-age chips carry ✓ / ! / ×, and the P&L meters have a text state and an `aria-label`.
- Tables are real `<table>`s with `scope="col"`. The switches, the group-by buttons and the phone tabs are `<button>`s with `aria-pressed` or `aria-selected`; the phone tabs are 44 px tall.
- Focus ring: `info`, 2 px. The live dot's pulse and the new rows' flash stop under `prefers-reduced-motion`.
- The half-life, Aggregate prints, ⟳ Center and Auto-center controls are `<button>`s, the switches with `aria-pressed`; the meter has an `aria-label` with buy, sell, net and speed; the ladder's last price carries "◀" besides its highlight.
- Each chart has an `aria-label` that names what it draws.
- The panels' move handles and resize corners (#156) are `<button>`s named for their panel ("Move the DOM", "Resize the 5 min chart"), described by one hidden line ("Drag, or press the arrow keys: one column or one row per press. Panels in the way move down."). After each move or resize a polite live region says where the panel is: "30 s chart moved: column 9, row 3, 6 columns by 20 rows." The panels keep one DOM order whatever their place (so a chart is never re-mounted); Tab follows that order, not the visual one.

## Acceptance criteria

```gherkin
Scenario: the day against its limits
  Given B = 200 USD and a day P&L of −150 USD
  Then the top bar shows "−150.00 USD", "−0.75 B" and "⚠ 75 % of the daily loss limit"

Scenario: the split (#136)
  Given Day P&L +20.70 USD and an open short with +33.10 USD unrealized
  Then the top bar shows Realized −12.40 USD · Open +33.10 USD

Scenario: flat (#136)
  Given no open position
  Then Open shows 0.00 USD and Realized equals Day P&L

Scenario: no signals on the higher timeframes (#136)
  Given a signal and two entries today
  Then they show on the 5 min and 30 s charts and not on the 15 min or 1 h charts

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

Scenario: the big-player tape (at the thresholds of #29)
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

Scenario: one sweep is one print (#113)
  Given 7 buy fills at the same millisecond, 0.3 BTC in total, from 44,250.0 to 44,253.5
  Then the tape shows one buy row of 0.3 BTC, 44,250.0→44,253.5, ×7

Scenario: the tapes fill their space (#113)
  Given 4 trades above the big filter
  Then the big tape shows 4 rows in a box sized for 15

Scenario: the meter decays (#113)
  Given 10 BTC of buys and then 15 s with no trades, half-life 15 s
  Then the meter shows 5 BTC of buys

Scenario: the ladder recenters near the edge (#113)
  Given a ladder of 40 rows and the price 6 rows from the top
  Then the ladder recenters on the price
  And it does not recenter while the price stays in the middle 60 %

Scenario: phone layout
  Given a 390 px wide screen
  Then the charts are under the top bar and the two tapes, the DOM and the 15 m and 1 h charts are behind one switch
  And there are no move handles, resize corners or "Reset layout"

Scenario: resize a chart (#156)
  When the owner drags the 5 min chart's corner
  Then the chart redraws at the new size and keeps its levels and markers

Scenario: the layout is remembered (#156)
  Given the DOM moved to the left
  When the page reloads
  Then the DOM is still on the left; "Reset layout" restores the default

Scenario: move and resize from the keyboard (#156)
  Given the focus on "Resize the 30 s chart"
  When the owner presses ← and ↓
  Then the chart is one column narrower and one row taller, the 1 h chart under it moves down a row
  And a screen reader hears "30 s chart resized: column 8, row 1, 6 columns by 20 rows."
```

Out of scope: building the page (#27–#30). The journal view of past trades is the Detail page (#154, above); the results by period are the Performance page (#155, above).

# Design handoff: what the shadow sees on the DOM and the tape (#182) (prototype https://claude.ai/artifact/Sht7ynPqcwsf9xi54TcTCZ, approved 2026-12-20, direction B; built in #182)

**Task and goal.** The owner watches the DOM and the tape, and the action is too fast to read. He wants to **see what the shadow detector sees** (a defended level, a refill, absorption, a delta turn, the shadow trade's prices, a breakout) in the place where it happened, with a legend, marks that stay long enough to read, a short history he can click, and a pause.
Measured by: with the DOM moving, the owner can answer within 5 s, without opening Detail:
- Which level is the shadow defending, how many tests, what score?
- What flow sign did it see there (absorbed, refill, delta turned), with its numbers?
- What were the last detections, and where are they on the 30 s chart?

Depends on #178 (the detector) and #179 (the charts). Nothing here changes the bot or the detector: it is a view.

## Directions (explored, B recommended)

| | Idea | Why not / why |
|---|---|---|
| A · marks inside the ladder | Glyphs in the price cell, the zone shading whole rows. | The price cell already holds ◀ and ⚑; row shading fights the last-price highlight and the size bars; no room for the evidence. |
| **B · a detector lane** | One **Shadow** column on the ladder's right, aligned with its price rows, and the same lane as the tape's first column. Every mark is a glyph and a few words. An event strip under the DOM keeps the last 20. | The bid/ask numbers are untouched; there is room for "2 tests · 80" and the USD absorbed; one language for the DOM and the tape; built from fields the detector already writes. |
| C · heat-strip (bold) | A time × price strip beside the ladder (last 60 s), marks drift left as they age. | The best picture of "too fast", but the detector reports once per 30 s close, so the strip would hold one or two dots. Worth it once the detector reports per second (below); B's lane can grow into it. |

## Layout

| Width | Behaviour |
|---|---|
| ≥ 768 px | The DOM panel gains a 6th column, **Shadow** (header in `shadow`), about 40 % of the ladder's width, after Bought: Sold 10 % · Bid 12 % · Price 16 % · Ask 12 % · Bought 10 % · Shadow 40 %. Under the ladder: the **legend** (open by default) and the **event strip** "Shadow saw · last 20" (a box of 6 entries, about 236 px, scrolling inside). The DOM header gains **❚❚ Pause** left of ⟳ Center. Both tapes gain a first column **S** (24 px). The panel's minimum width on the grid (#156) goes from 3 to 5 columns. |
| < 768 px (phone, the "Book" tab) | The lane is 17 % wide and shows **glyphs only** (the words are in the strip and the screen-reader label); the legend starts closed. Nothing else changes. |

## The marks

Every mark is a glyph **and** words; the glyph is the colour's back-up, never the reverse. Detector marks are in `shadow`; the book's own flags keep their yellow (`wall`). **One mark per lane row**: when a row is taken, a mark moves to the nearest free row at most 2 rows away (its tooltip and the strip keep its exact price); beyond that the row shows "+N". Order of precedence: the defended level's label, the trade's prices (trigger, stop, target), trade events, flow signs, proposed marks, book flags.

| Mark | Lane text (example) | Where | Stays |
|---|---|---|---|
| **Defended level** `┃ S` / `┃ R` | "S 46,344 · 2 tests · 80 · new" on the level's row; `┃` and a `shadow` 12 % tint on every row of its tolerance (level ± `touch_pct`, ±0.03 %: 46,330–46,350 at group 10) | DOM | While its status is **new** or **entered** (as the chart's line, #179); then fades over 5 s. Skipped, expired, invalidated: in the strip only. |
| **Absorbed** `▣` | "▣ 1.21M sold in · 540k absorbed" | DOM: the level's row. Tape: `▣` on each print of the rejection candle (its start to its end) within the tolerance, on the aggressor side into the level (sells for a support). | 10 s, then fades over 5 s. On the tape the `▣` stays with its print. |
| **DOM refill** `◆` | "◆ refill 182k→64k→171k" | DOM | 10 s + 5 s fade |
| **Delta turned** `↺` | "↺ delta turned · buyers +41k" | DOM: the level's row. Tape: a full-width line between prints at `rejection end − delta_turn_seconds`: "↺ Delta turned at 14:32:20: sellers 96k USD, then buyers 41k USD in the last 10 s" | 10 s + 5 s fade on the DOM; the tape line scrolls away with the prints. |
| **Entry trigger** `▲` / `▼` · **stop** `✕` · **target** `◎` | "▲ trigger 46,371.5", "✕ stop 46,333.0", "◎ target 46,500 · round" | DOM | While the signal waits for its entry or the shadow trade is open. |
| **Shadow trade events** | "▲ entered 46,371.5", "━ stop → break-even", "⇡ breakout confirmed" | DOM | 8 s + 4 s fade |
| **Pulled / added** `⚑` (the monitor's flags, ≥ 5 BTC in one update, ADR 0008) | "⚑ pulled", "⚑ added" | DOM: **moved from the price cell to the lane** | 3 s + 2 s fade (was 1 s). Not in the strip: there are too many. |

**Fading:** a mark goes from 100 % to 15 % opacity, linearly, then disappears. Under `prefers-reduced-motion` it drops to 50 % in one step and disappears at the end. While the DOM is paused nothing fades.

## The event strip ("Shadow saw · last 20")

- An `<ol>`, newest first, at most 20 entries. **One entry per mark**, so a signal with three flow signs is four entries (the defended level last, so it reads first). Each entry is one `<button>`: "┃ 14:32:33 · **Support defended** · 46,344" and, under it in `muted`, the evidence: "open −1.5 % · 2 rejected tests (14:21:30, 14:31:30) · score 80 · new · trigger 46,371.5 · stop 46,333.0".
- Kinds and titles: Support defended / Resistance defended · Absorbed · DOM refill · Delta turned · Resistance skipped (with its why) · Expired · Invalidated · Shadow entry · Shadow stop to break-even · Shadow partial +2 R · Breakout confirmed / No breakout · Shadow exit.
- The time is the detection's (the rejection candle's end, `signal.time`) in BRT; the exact UTC in the tooltip. The header's right side: "read 14:32:33 BRT" (`ShadowDay.as_of`).
- A new entry flashes `shadow` at 35 % once (1.2 s); none under reduced motion.
- **Click (or Enter/Space)** selects it (`aria-pressed`): the ladder row of its price gets a `shadow` outline; the 30 s chart gets a 10 px `shadow` band at 22 % at its price and a dotted vertical line at its time, with "Support defended · 46,344 · 14:32:33" over the band; the chart header reads "Selected: Support defended 46,344 · Esc clears". A price off the ladder shows a pill above it: "↑ 46,580 is above the ladder · Center on it" (recenters on it and turns Auto-center off). Clicking it again, or **Escape**, clears the selection. The selection survives new entries.
- Entries arrive from `/api/shadow` (#179: 3 s after each 30 s close); the strip is built from today's signals and trades, so a reload rebuilds it.

## Pause

- **❚❚ Pause** (`aria-pressed`) freezes the **ladder and both tapes** as they are: no row moves, no number changes, no mark fades. The stream keeps running underneath (nothing is lost).
- An amber (`warn`) banner over the panels: "**DOM and tape paused at 14:32:26 BRT** (7 s ago). Nothing moves or fades until you resume; new detections queue in the strip: **2 new**. ▶ Resume". The button reads "▶ Resume".
- New detections still enter the strip, with a 3 px `warn` left border and "new while paused".
- Resume jumps to the live state: marks that would have faded are gone (they stay in the strip), the "new while paused" tags go. The pause is not remembered on reload. No auto-resume.
- The charts are not paused (their own zoom and pan already stop them).

## States

| State | What shows |
|---|---|
| Quiet | An empty lane, and in the strip: "Nothing seen today. At each 30 s close the shadow looks for a level tested at least twice with a flow sign (absorption, a DOM refill or delta turning). Last read 14:32:03 BRT: nothing new." With earlier entries today the strip keeps them. |
| Live | Marks appear when `/api/shadow` brings them (up to ~33 s after their seconds; see the timing note under "Needs detector work"). |
| Fast burst | The lane keeps one mark per row ("+N" beyond), the strip keeps 20 and scrolls; the screen reader hears at most one announcement per 5 s. |
| Flow stream lost | As today (Stream lost banner, 45 % opacity), and: the lane's marks freeze with the ladder; the strip keeps working (the shadow is read on its own request) with its banner line "The shadow's detections keep coming in the strip: they are read separately." |
| Shadow read failed | The marks and the strip stay, the strip's header reads "read 14:32:03 BRT · could not refresh at 14:32:33, retrying at the next close" in `warn`. |
| Shadow switch off (#179) | No lane column, no tape S column, no strip, no legend: the DOM is as before #182 (the ⚑ flags go back to the price cell). |
| Detector off (`enabled: false`) or no journal | The lane stays, and the strip says "The shadow detector is off: nothing to show." / "No journal found: the monitor reads the bot's journal read only." |

## Copy

- Column: "Shadow" (DOM), "S" with the tooltip "Shadow marks" (tapes). Strip title: "Shadow saw · last 20". Legend summary line: "┃S defended · ▣ absorbed · ◆ refill · ↺ delta turned · ▲ entry trigger · ✕ stop · ◎ target · ⚑ pulled / added".
- Legend entries (one line each, with an example):
  - "**Defended level.** A level tested at least twice, rejected each time, with a flow sign. The bracket covers its tolerance (±0.03 %). E.g. "S 46,344 · 2 tests · 80 · new"."
  - "**Absorbed.** Sells hit the bids at the level hard (≥ 1.5× the 30 s average) and the bids held: no new low. E.g. "1.21M sold into it, 540k absorbed"." (A resistance: buys into the asks.)
  - "**DOM refill.** The resting size at the level was hit and came back before the candle closed. E.g. "bids 182k → 64k → 171k USD"."
  - "**Delta turned.** Sellers led the candle, then buyers took its last 10 s. On the tape it is a line between the prints."
  - "**The shadow trade's prices.** Entry trigger, stop and target of the hypothetical trade. Never an order."
  - "**Pulled / added.** 5 BTC or more left or came to a level in one update, not traded. The monitor's own flag, not the detector's."
- The numbers in the legend come from the active settings (`absorption_volume_ratio`, `touch_pct`, `delta_turn_seconds`), not hard-coded.

## Accessibility

- Glyph + words everywhere; the lane cell has an `aria-label` with the full text and the price ("Absorbed: 1.21M USD sold in, 540k absorbed, at 46,344.0"); a moved mark's label names its real price.
- The strip is an `<ol>` of `<button>`s with `aria-pressed`; Tab reaches them in order, Enter/Space selects, Escape clears. Focus stays on the selected entry while the strip updates (entries keyed by their id, not their position).
- A polite live region announces only defended levels and shadow entries ("Shadow: support defended at 46,344, score 80"), at most one per 5 s, and nothing while paused.
- ❚❚ Pause is a `<button>` with `aria-pressed`; the paused banner is `role="status"`.
- Contrast: `shadow` #F472B6 on `surface` is 6.8:1; on the 12 % zone tint 5.7:1; `muted` evidence text 7.4:1. Proposed marks (dashed) are never shipped without their detector work.
- Reduced motion: no flash, no fade animation (steps instead).

## Data (each mark's source)

Today the page reads `GET /api/shadow?date=` (`ShadowDay`, #179) and the flow stream; **no new endpoint is needed for the marks the detector supplies.** The browser does no detection.

| Mark | Source field(s) | Unit and precision |
|---|---|---|
| Defended level | `ShadowSignalData.kind` (S/R), `level`, `level_names` (e.g. "open -1.5 %" → "open −1.5 %"), `tests`, `test_times`, `score` (integer), `status`, `reason`; tolerance = `level × touch_pct / 100` from the settings (needs `touch_pct` in `ShadowDay`, or the tolerance per signal: a one-field addition to the response) | USD, 1 decimal for the price |
| Absorbed | `signs[name="absorption"].text`: the page shows the detector's numbers as it wrote them ("1.21M USD sold into 46,344.0 (2.1x the 30 s average), 540k absorbed, no new low"); the lane's short form takes the two USD amounts. Tape: prints from `rejection_start` to `time`, within the tolerance, on the side into the level. | USD k/M as written by the detector |
| DOM refill | `signs[name="dom refill"].text` ("bids at 46,344.0 182k -> 64k -> 171k USD"; shown with →) | USD |
| Delta turned | `signs[name="delta turning"].text`; tape line at `time − delta_turn_seconds` (needs the setting in `ShadowDay`, as `touch_pct`) | USD |
| Trigger, stop, target | `trigger`, `stop`, `target` (null: not traded) | USD, 1 decimal |
| Trade events | `ShadowTradeData.entry`, `exits[].label`, `exits[].note` ("breakout confirmed (…)", "no breakout (…)") | USD, R to 2 decimals |
| Pulled / added | the flow stream's `book.added` / `book.pulled` (unchanged) | BTC ≥ 5 |
| Strip "read" time | `ShadowDay.as_of` | BRT, seconds |

Stale rule: the marks follow the flow stream's state (greyed with it); the strip follows `/api/shadow`'s last good read.

## Needs detector work (not built until it exists; drawn dashed with "needs detector work" in the prototype)

- **Timing ("within one second").** The detector runs at each 30 s close and the page reads it 3 s later, so a mark arrives up to ~33 s after the seconds it describes. The issue's "within one second" holds only from the moment the monitor has the line. Real time needs (1) the shadow's lines pushed over the WebSocket instead of polled, and (2) flow signs evaluated per second, not per rejection candle.
- **Iceberg as its own mark** (`◇ iceberg? asks ×3`). Today "DOM refill" is one hit-and-refill at a defended level inside its rejection candle, with no count. Repeated refills at any level near the price, with a count, are not computed.
- **Absorption anywhere.** Absorption is reported only as a sign of a defended level. The recorder's per-second `bid_absorption` / `ask_absorption` (`data/flow.py`) exist but are neither streamed to the monitor nor judged against a threshold.
- **A breakout area before entry** (`⇡ breakout area 46,450–46,470`). The simulator checks the breakout only at the shadow trade's partial (+2 R), after the fact. A live zone "where a breakout would confirm" does not exist; today the page can show "Breakout confirmed / No breakout" as an event.
- **Levels being tested** (`S? 46,344 · 1 test`). The detector computes candidate levels and their tests at every close but journals only defended ones.
- **Liquidity pulled / created** is **not** detector work: the monitor already flags it (≥ 5 BTC, ADR 0008); #182 only lets it linger. If the owner wants it judged (e.g. pulled within N ticks of the price before a test), that is detector work.
- **A heartbeat.** Nothing is journaled when nothing is found, so the quiet state can only say "last read", not "last checked 14:32:30".

## Components

- `BookColumn`: new props `shadow: ShadowMarks | null` (null: the Shadow switch is off), `paused`, `selected: StripEntry | null`, `onCenter(price)`; the lane cell is `ShadowLaneCell` (memoised on its mark ids and opacity step, so a frame redraws only changed rows, #113). The ⚑ flags move into the lane when `shadow` is set.
- `TapeTable`: a first column `S` when `shadow` is set; `▣` per print id, the `↺` line by time.
- New `ShadowStrip` (`entries`, `selected`, `onSelect`, `paused`), `ShadowLegend` (reads the active settings' numbers), `PauseButton`.
- `lib/shadowMarks.ts` (pure, tested): `ShadowDay` + flow flags + server time → marks with price, row, kind, words, opacity; the lane's one-mark-per-row placement; the strip's entries. Opacity uses the server's clock (as the flags, `FLAG_MS`), frozen while paused.
- `PriceChart` (30 s only): a `selectedPrice`/`selectedTime` band and line on the existing `ShadowPrimitive`.

```gherkin
Scenario: a defended support on the DOM
  Given /api/shadow returns a new support at 46,344 with 2 tests, score 80 and an absorption sign
  When the monitor reads it
  Then within one second the DOM's Shadow lane shows "S 46,344 · 2 tests · 80 · new" on the 46,340 row at group 10
  And the rows 46,330 to 46,350 carry the ┃ bracket
  And the strip's newest entries are "Support defended · 46,344" and "Absorbed · 46,344"

Scenario: absorption on the tape
  Given that signal's rejection candle ran from 14:32:00 to 14:32:30 BRT
  Then each sell print in those seconds between 46,330.1 and 46,357.9 shows ▣ in the tape's S column

Scenario: marks fade and stay in the strip
  Given an absorption mark shown at 14:32:33 BRT
  When 15 s pass on the server's clock
  Then the mark is gone from the lane and "Absorbed · 46,344" is still in the strip

Scenario: pause
  Given the DOM is paused
  Then no ladder or tape row changes until Resume
  And a new detection enters the strip marked "new while paused" and the banner counts it

Scenario: find a detection
  When the owner clicks "Support defended · 46,344" in the strip
  Then the 46,340 row is outlined in pink and the 30 s chart shows a band at 46,344 and a line at 14:32:33
  And Escape clears both

Scenario: a selected price off the ladder
  Given the ladder shows 46,210 to 46,600
  When the owner selects "Resistance defended · 46,650"
  Then a pill "↑ 46,650 is above the ladder · Center on it" shows, and clicking it recenters the ladder on 46,650

Scenario: the Shadow switch
  When the owner turns "Shadow" off
  Then the Shadow lane, the tape's S column, the legend and the strip are gone and the ⚑ flags are back in the price cell

Scenario: quiet
  Given no shadow signal today
  Then the lane is empty and the strip says "Nothing seen today." with the last read time
```

**As built (#182):** only the marks the detector supplies today. `ShadowDay` carries `touch_pct` and `delta_turn_seconds` (the detector's active settings). The legend states absorption without its ratio (`absorption_volume_ratio` is not in `ShadowDay`), the strip has no "Shadow stop to break-even" entry (the journal has no time for the move), and the "detector off" state is not shown (`ShadowDay` has no `enabled`).

**As built (#201, the live marks):** the per-second detector (#197) sends a `shadow` message on `/ws/flow` about once a second (`ShadowLiveData`: the whole current set); `/api/shadow` is still polled for the journaled day (signals, trades). The page (`lib/shadowLive.ts`, pure and tested) draws, in the lane at rank "proposed marks" (after the journaled flow signs, before the ⚑ flags):
- **Iceberg** `◇` on its price's row: "◇ iceberg? asks ×3 · 182k→64k→171k" (the count and the sizes: before each hit, at it, after the refill); on the tapes, `◇` on the prints that hit it (from its first hit to its last refill, on the side into it).
- **Absorption anywhere** `▣` on its price's row: "▣ 1.21M sold in · 540k absorbed · 2.1×"; on the tapes, `▣` on the window's prints within its zone, as a defended level's.
- **Level being tested** `┆`: "┆ S? 46,344 · 1 test" on the level's row (no bracket: the ┃ tint stays the defended level's).
- **Breakout area** `⇡` / `⇣`: "⇡ breakout area 46,450–46,470 · needs 380k · 120k so far" on the partial's row, `┊` on every row of the area; the label gives the forming candle's ratio to the average.
- Each mark's `aria-label` is the detector's sentence with the exact price; on a phone, the glyph only.
- **Linger and fade:** an event (iceberg, absorption) lingers 10 s from the end of the second it last describes, then fades over 5 s (a flow sign's timing); a state (level being tested, breakout area) stays while it is in the set. A mark whose `id` leaves the set fades over 5 s from the first message without it (the fainter of the two when it was fading already), by the server's clock; reduced motion: 50 % in one step. While paused nothing changes (the ladder and the tapes' marks freeze).
- **Strip:** every live mark seen since the page opened, once per id, at its `since`, merged with the day's entries (newest first, 20): "Iceberg?", "Absorbed", "Support tested" / "Resistance tested", "Breakout area up/down", with the detector's sentence as evidence. They are not announced (only defended levels and shadow entries are). While paused they queue, "new while paused", and the banner counts them. A reload starts the live history again (nothing live is journaled).
- **Heartbeat** in the lane's header: "Shadow · live / quiet · last checked 2 s ago" (the age counts on the page's clock from the message plus how old `checked_at` was when sent); amber "stale · last checked 6 s ago" when the last check is older than 5 s, "stale · flow 12 s old" when `flow_age` is over 5 s, "stale · no flow read yet" when null; "detector off" when `enabled` is false, and the strip then says "The shadow detector is off: nothing to show." (or, with earlier entries, "these are earlier detections"). Before the first message: "waiting for the detector's first check".
- **Legend:** the four marks added; absorption states its ratio from the settings ("at least 1.5× the average": `ShadowDay.absorption_volume_ratio`, new in #201).
- Not built: "Shadow stop to break-even" in the strip (still no time in the journal).

**Out of scope / later:** everything under "Needs detector work" not built in #201; the heat-strip (direction C) once the detector reports per second; marks on the 5 min, 15 min and 1 h charts (they have #179's lines).
