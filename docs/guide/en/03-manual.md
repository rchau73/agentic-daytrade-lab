---
id: manual
title: Manual trades
covers:
  - frontend/src/components/Manual.tsx
  - frontend/src/components/ManualMenu.tsx
  - frontend/src/lib/manual.ts
  - frontend/src/lib/manualDesk.ts
  - frontend/src/chart/manualGestures.ts
  - src/agentic_daytrade_lab/bot/manual.py
checked: 2026-12-28
---

# 03 · Manual trades {#manual}

You place the order; the bot executes it, on the same testnet sub-account. The rules are C13 in the PRD.

## Before you start {#before}

- The Bot trade chip says "Flat". Manual orders are refused while the bot has a trade open.
- The Data chip is green.
- "Manual ▾" on the 30 s chart is not greyed out. If it is, the reason is written beside it.

## Place an order {#place}

- Shift + click on the 5-minute or the 30-second chart buys. Alt + click sells.
- Or open "Manual ▾", press Buy or Sell (this arms the next click), then click a price. Esc disarms.
- "Buy mkt" and "Sell mkt" trade at once, at market.
- A long above the last price is a buy stop-limit: it fills only if the price comes up to it (you buy "the move"). Below the last price it is a buy limit (you buy "a region"). At the last price it is a limit. A short mirrors this.
- One click is one manual slice: 3 × the bot's slice (3 × B ÷ 5, or 3 × B ÷ 10 on quiet days). The Manual position panel shows "1 slice = N USD · up to 5".

## The bracket {#bracket}

Every entry carries a stop 50 points against it, resting on the exchange (C7), and a target from the bot's exit rules (X1–X6).
The target is +50 points only when no exit level exists. When one fills, the bot cancels the other.

## Manage {#manage}

- Drag a line to move an entry, a stop or a target. Releasing the mouse confirms.
- The line says "pending" until the bot confirms. A refused move goes back, with the reason.
- A target you moved stays where you put it: it no longer follows the exit rules.
- "✕ Cancel" on a pending entry cancels it with its bracket.
- Every order, fill and refusal shows as a toast, bottom right.

## Flatten {#flatten}

Flatten closes the whole manual trade at market and cancels its orders.
**It asks no confirmation.** What it will do is written beside it, for example "Flatten: close 3 slices, cancel 4 orders".

## Limits {#limits}

- The bot takes no new entry while a manual trade or a manual entry is open.
- The manual book has its own limits on B: −0.5 % a day (the open manual trade is closed when it is reached) and −1.5 % a week.
- A goal of +1 % a day is shown, not enforced.
- At most 5 slices.
- A high-impact release (C9) and the kill switch close or cancel manual trades too.
- Manual trades placed while the mode is "Test · not counted" are still manual trades, in the manual book.

## Journal {#journal}

Every manual action is written in the bot's journal with the market as the bot read it: the OHLC, EMA 9, SMA 20, VWAP, RSI, the walls, the flow gate and the bot's last decision.
So your trades can be compared with the rules later.
