---
id: auto-test-paused
title: Auto, Test and paused
covers:
  - frontend/src/components/TestMode.tsx
  - frontend/src/lib/tradingMode.ts
  - frontend/src/lib/manual.ts
  - frontend/src/components/Manual.tsx
  - src/agentic_daytrade_lab/bot/manual.py
  - src/agentic_daytrade_lab/bot/control.py
  - src/agentic_daytrade_lab/bot/trading_mode.py
  - scripts/deploy.sh
checked: 2026-12-28
---

# 02 · Auto, Test and paused {#auto-test-paused}

Three switches answer three questions: may the bot open new trades (Auto), do new trades count (the mode), and must everything stop (the kill switch).

## The Auto chip {#auto-chip}

The status strip's "Auto · mode" chip shows both switches, for example "Auto on · Counted" or "Auto paused since 14:05 BRT · Test · not counted".
Amber means paused. Red means the kill switch is set. A dashed pink border means "Test · not counted".
Click the chip: the popover holds the Auto switch and the trading-mode switch.

## Auto: may the bot open new trades? {#auto}

Click the "Auto · mode" chip, then "Turn auto off". It acts at once, with no confirmation.

- Paused means no new bot entries. The bot's resting entries are cancelled.
- A bot trade already open stops building (no new slices). It finishes with its stops and exits. Its stops stay on the exchange.
- The chip shows "Auto paused since 14:05 BRT", or "Auto paused, finishing trade 5990001…" while that trade runs.
- While Auto is paused you can take the open bot trade over: see "Take over a bot trade" in 03 · Manual trades. A taken-over trade stays yours when Auto is back on: the chip shows "Auto paused · trade 5990001 taken over".
- Your manual orders still work while Auto is paused.
- "Turn auto on" allows new bot entries again.
- The button is grey when the bot is not running ("its state is older than 5 s"). Auto does not start the bot.

## Mode: does a new trade count? {#test}

Click "Switch to test (not counted)…", read the box, then confirm (or Cancel).

- From then on, new bot trades are test trades. They are **real testnet orders**, not paper trades. They count in no book, tile, win rate, analyst result or C3–C5 limit.
- Test trades stop at their own limits: −0.5 % of B a day and −1.5 % of B a week.
- The bot reads the switch within a minute. A trade keeps the mode it opened with.
- A pink "TEST · NOT COUNTED" banner shows on every page. The Performance page has a Test panel with the test figures.
- "Switch to counted…" goes back.
- Manual trades are never test trades. They go to their own manual book, whatever the mode says.

## Kill switch: stop everything {#kill}

`deploy.sh stop-bot --flatten` cancels every order, closes the position at market and stays idle (C11).
The chip turns red: "Auto off · kill switch". The monitor cannot set it or clear it. Only `deploy.sh start-bot` clears it.

## What survives a restart {#restart}

- Auto paused: yes. It lives in the bot's control file.
- The mode: yes. It lives in `settings/trading_mode.json`. A missing or broken file reads as Counted, never as test.
- The kill switch: yes, until `start-bot`.
- An open manual trade: the bot takes it back from its journal.
- An open bot trade: yes, after a deploy, a crash, a power cut or an internet outage (#393). The bot reads the position, the orders and the fills from Deribit (the exchange is the truth) and the context from its journal. It journals what it found and how long it was down. A deploy no longer waits for a trade to close. It waits only for an order on its way to Deribit and for the price at a wall.
- Auto paused and no trade open: deploys and the night's heavy jobs (the coding benchmark, studies) no longer wait for the price at a wall. No trade can be raised there. They still wait for an order on its way to Deribit or for stale data. With Auto on (manual trading included, as you may trade by hand) or a trade open, the walls count again.
- A position or orders the journal does not know: the account is the bot's alone, so the position becomes a bot trade "found on the exchange". Its stop is kept, or placed at once. The orders that fit it are kept, the rest cancelled.

## Watch out {#watch-out}

- The monitor's Auto switch and `deploy.sh stop-bot` / `start-bot` are the same switch. So `deploy.sh start-bot`, which the PM runs after a deploy, turns Auto back on, even if you paused it.
- "Turn auto on" also clears a pause someone set with `stop-bot`.
- "Test · not counted" is not paper trading: the orders are real testnet orders.

> Coming with #373 (not live yet): a pause you set from the monitor will survive the PM's `deploy.sh start-bot`. Only "Turn auto on" or your own `start-bot --owner` will lift it.
