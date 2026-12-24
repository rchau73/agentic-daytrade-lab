# Manual trading from the monitor: the owner's trades on the 5-minute and 30-second charts, OCO orders, a manual book

Date: 2026-12-24 · Decided by: the owner · Recorded by: PM · PRD v3.32 (E3 C13, E9; tier 1 for the limits, the rest E9)

## Context

The owner's re-entries hit far more often than the bot's (`docs/research/averages-pullbacks.md`). To learn from the owner's own entries and exits, the owner wants to trade from the monitor, mostly on the 30-second chart, and have the PM analyse every action against the market as the bot reads it.

The owner, in their words (translated from Portuguese):

> "Buttons to buy, sell, buy at market, sell at market and flatten, so I can trade and you analyse my entries and exits. On both charts, 5 minutes and 30 seconds; most of the time I trade on the 30 s. I need to see the open orders and the open position. Each buy or sell follows the size already set, up to 5 slices. A stop or a target are horizontal lines on the chart: I click and drag them closer or farther, simulating our rules, mainly the stops. Flatten closes the whole trade; a click is one slice."

> "Shift + click opens a long, Alt + click opens a short. In a long, if the price is below the entry point it is a stop-buy (I only buy if the price comes back my way); the mirror for the short. If the price is above the buy order, I am buying a region, not the move: a limit order that waits for the price to reach it."

> "Every position opens a stop 50 points away, because I will place it with click, hold and drag; releasing the click confirms the position."

> "I can cancel an open order not yet filled with an X on the order's line: it deletes both the order and its stop. They must be OCO orders: opening the order also opens one 50 points in favour, because I will move it to the targets. When the trade ends, cancelled or stopped, all three close: the position, the stop and the target."

The owner's answers:

- **The account:** the bot's own sub-account, chosen by the owner over a separate sub-account.
- **The limits:** a manual book with its own limits, like test mode (C12).
- **The target:** "automatic, by the bot's rules". The owner then confirmed: "I just answered to create the targets automatically, so the 50 points no longer apply, unless there are no clear targets."

## Decision

1. **Manual trading on testnet from the monitor**, on the 5-minute and the 30-second charts.
2. **Gestures and buttons:**
   - Shift + click: a long of one slice at the clicked price. Alt + click: a short.
   - **Buy** and **Sell** buttons arm the next click on the chart, as Shift or Alt + click.
   - **Buy at market** and **Sell at market**: one slice at market.
   - **Flatten** closes the whole manual trade at market and cancels every order of it.
3. **The order type comes from the clicked price.**
   - **Long:** a click above the last price is a **buy-stop**: it fills only if the price comes back up to it, "the move". A click below the last price is a **buy limit**: it waits for the price to reach it, "a region".
   - **Short:** a click below the last price is a sell-stop, and a click above it is a sell limit.
4. **Every entry is an OCO bracket.** The entry carries:
   - a **stop 50 points against it** (USD 50 on BTC);
   - a **target from the bot's exit rules** (§5–§6: X1–X5 on the target side, the merge rule, the first exit paying the fees, one exit per slice), a reduce-only limit re-read at each 5-minute close as the bot's are. Only when no such level exists does the target go **50 points in its favour**. A target the owner has dragged stays where they put it.

   When the entry fills, both rest on the exchange: C7, a stop from the moment of the fill. When one of them fills, the other is cancelled. When the trade ends (flattened, stopped or cancelled), every order of it is cancelled.
5. **Lines on both charts** for each pending entry, stop and target:
   - click, hold and drag to move a line; releasing the click confirms the move on the exchange;
   - an **X** on a pending entry's line cancels it together with its stop and target.

   Panels show the open orders and the open position: side, size in slices and USD, average entry and unrealised P&L.
6. **Size:** B ÷ 5 a click (one slice), at most 5 slices open (C2), the same B as the bot.
7. **The same sub-account as the bot, never at the same time.**
   - While a manual trade is open or a manual entry is pending, the bot takes no new entries.
   - While the bot has a trade open, the manual buttons and gestures are disabled, with the reason shown.
   - One process writes to the exchange: the bot executes the manual commands. This keeps its position check consistent.
8. **C13, the manual book** (tier 1, like C12):
   - manual trades count in no bot metric, book, tile, analyst result or C3–C5;
   - they have their own limits on the same B: −0.5 % a day and −1.5 % a week, manual trades only. At a limit, the manual controls are disabled until the next day or week;
   - the monitor shows them in a Manual panel.
9. **Every manual action is journaled with the market as the bot reads it**:
   - the order, the move, the cancel and the fill;
   - the 5-minute and 30-second indicators, the walls, the flow gate's reading, the RSI and the bot's own decision at that moment.

   This is so the PM can compare the owner's trades with the rules (E5).
10. **Safety:** testnet only. The monitor is reachable from this machine only. Every order request carries a per-session token and is checked for the page's origin, so another web page cannot send orders. C9 (no entries around high-impact releases), C10 (no entry on stale data) and C11 (the kill switch) apply to manual trades.

## Options considered

- **The account:** the bot's sub-account, chosen by the owner, over a separate sub-account with its own key.
- **The limits:** a manual book with C12-like limits, chosen by the owner, over a manual book without loss limits, and over counting manual trades with the bot.
- **The target:** the bot's rule targets, chosen by the owner, with 50 points in favour as the fallback, over a fixed 50 points and no target.

## Interpretations by the PM (to confirm)

- Each click is one slice with its **own** OCO bracket, so five slices draw five stop lines and five target lines. Slice n targets the n-th exit of the ladder.
- A target the owner drags no longer follows the rule's re-reads.
- The Buy and Sell buttons arm the next click on the chart.
