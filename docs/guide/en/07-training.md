---
id: training
title: Training
covers:
  - frontend/src/components/StatusStrip.tsx
  - frontend/src/components/TestMode.tsx
  - frontend/src/components/Manual.tsx
  - frontend/src/components/FlowCard.tsx
  - frontend/src/components/BookColumn.tsx
  - frontend/src/components/FlowLabels.tsx
checked: 2026-12-28
---

# 07 · Training {#training}

Do one lesson per session. Each lesson has a goal, steps, what you should see, and a check. The answer to each check is in brackets.
Every lesson runs on testnet: the orders are real testnet orders, never mainnet.

## Lesson 1 · Read the screen {#lesson-1}

- Goal: name every chip and say whether the bot can trade right now.
- Steps: open the Overview. Read the status strip from left to right. Open each popover. In the Data popover, find each feed's age.
- You should see: "Live", an Auto · mode value, a Day P&L with its progress, a balance, a gamma regime with its flip, "Flat" or a trade, and "✓ All fresh".
- Check: the Data chip says "× Walls 3 min" in red. Can the bot enter? (No: the walls are older than 2 min, C10.)

## Lesson 2 · Auto, Test and paused {#lesson-2}

- Goal: change the switches safely.
- Steps: open the "Auto · mode" chip. Press "Turn auto off" and read the chip. Press "Turn auto on". Then press "Switch to test (not counted)…", read the box, confirm, and find the banner. Switch back with "Switch to counted…".
- You should see: amber "Auto paused since …", then "Auto on"; the pink "TEST · NOT COUNTED" banner, then no banner.
- Check:
  - The bot is long 3/5 and you pause. What happens? (No new slices; its stops and exits stay.)
  - You switch to test with a counted trade open. Does that trade count? (Yes: a trade keeps the mode it opened with.)
  - Does a test trade send real orders? (Yes, on testnet.)

## Lesson 3 · A manual trade on testnet {#lesson-3}

- Goal: open, manage and close a manual trade.
- Steps: check that the bot is "Flat" and the Data chip is green. Shift + click 30 points below the price on the 30 s chart (a buy limit). Watch its toast. Drag the entry line 10 points lower and release. Cancel it with "✕ Cancel". Then press "Buy mkt", watch the fill and the bracket lines, and press Flatten.
- You should see: toasts for the order, the fill and the flatten; the MANUAL badge; the Manual position panel; the chip name "Bot trade · manual open".
- Check: you Shift + click above the last price. Which order is it? (A buy stop-limit: it fills only if the price comes up to it.)

## Lesson 4 · Reading flow on the T&T and the DOM {#lesson-4}

- Goal: follow the method of chapter 04 (DOM, then T&T, then decide) and say "for, against or nothing" within 10 seconds.
- Steps: set the flow tape's band for the session. (1) On the DOM, find where the book is heavier and any level created, pulled (⇣) or absorbing (⊠): say the direction it suggests. (2) On the tapes and the pulse, check whether the aggression pushes that way and grows; in the Flow card, find the side that leads and whether the gate is met. (3) Decide: enter, wait or stand aside.
- You should see: the ratio and the gate change as the pulse changes colour.
- Check:
  - Sellers hit the bid hard, the price does not fall, and the bid refills. What is it? (Absorption: for a long at that level, good.)
  - The DOM suggests up: the bids are heavier and an ask level is pulled. But the tapes show bigger red rows and the pulse turns red. What do you do? (Stand aside: the T&T does not confirm the DOM's suggestion. No confirmation, no trade.)
  - The big players turn green, the flow tape confirms, and the DOM's asks are pulled fast. What is likely? (A breakout up: both tapes agree and the DOM runs.)
  - The big players are green but the flow tape is red. What do you do? (Wait: it is not confirmed.)
  - You are long. The big players turn red fast, the flow tape confirms red, and the bids are pulled. What do you do? (Get out, or do what the playbook's exit says: do not wait for the stop. This is a reversal against your trade.)

## Lesson 5 · The DOM in depth {#lesson-5}

- Goal: use the level memory and the averages.
- Steps: change "Group by". Click a memory mark and read its line. Find EMA 9, SMA 20 and VWAP on the ladder, and compare them with the 5-minute chart. Then say what the DOM suggests (step 1 of the method) and wait for the T&T to confirm it or not (step 2).
- You should see: the marks' legend, and a line such as "Revisited once since: held."
- Check: what does ⇣ mean? (Liquidity pulled at that price.)

## Lesson 6 · Labelling {#lesson-6}

- Goal: tag 3 cases and 10 flow labels in one session.
- Steps: tag a ★ case on a candle you would have traded, with a note. Open a trade from Performance, play it, and press L at each change of flow.
- You should see: ★ on the chart and the case on the Research page; ⚑ flags on the playback and in the labels' list.
- Check: should you label a moment from what happened 2 minutes later? (No: only from what you could see then.)

## Lesson 7 · Reviewing what the bot did {#lesson-7}

- Goal: explain one trade from its journal.
- Steps: Performance, a losing trade, play it. Read each event's reason. Compare its exits (X1–X6) with the chart. Read the Detail page for that time.
- You should see: the entries, the exits and the stop, each with its reason.
- Check: "Exit 1 · X5-edge". Which level is that? (The near edge of the next wall range.)
