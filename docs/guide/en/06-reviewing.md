---
id: reviewing
title: Reviewing what the bot did
covers:
  - frontend/src/components/PerformancePage.tsx
  - frontend/src/components/ReviewPlayback.tsx
  - frontend/src/lib/reviewPlayer.ts
  - frontend/src/components/DetailPage.tsx
  - frontend/src/lib/tradingMode.ts
  - frontend/src/lib/shadow.ts
checked: 2026-12-30
---

# 06 · Reviewing what the bot did {#reviewing}

Where to see what the bot did, and why: the Performance page, a trade's playback and the Detail journal.

## Performance {#performance}

The books, the P&L chart and the list of trades. Click a trade, in the list or on the chart, to play it back.
A bot trade you took over reads "taken over at HH:MM BRT" in the list and in its playback banner. It stays in the bot's book.

## Playback {#playback}

The Overview replays the trade with its recorded tape and book.
Space plays or pauses. ← / → move one 30 s candle. Shift + ← / → jump to the previous or next bot event. L labels the moment.

## Event log {#event-log}

Under the playback: each signal, entry, exit, stop and flow-state change, with its reason.

## Detail {#journal}

The Detail page is the bot's journal of one UTC day: each decision and each order, with its reason.

## Direction shadows {#direction-shadows}

Two shadows that test, without any order, what the bot would do with two other direction rules. Both are on the Detail page, under "Shadow trades", in the table "Direction shadows · σ defence and phase A, beside the live decision". On the 5 min and 30 s charts their entries read "Shadow σD" and "Shadow PA".

- **σ defence**: when the wall range is within one range width of a ±1σ or ±2σ level of the day, it takes the wall's defence: it buys at a put range and sells at a call range. It does that in positive and in negative gamma, also where the live bot would follow a trend or stand aside.
- **phase A**: it takes the live decision only when the range is in Wyckoff phase A (the first stop after a move); otherwise it stands aside.

Each row is one 5-minute close at a wall range: the live decision, what each shadow decided (with its reason on hover), the nearest σ level in range widths and in bp, the Wyckoff phase and the gamma regime. "No sigma for the day" means the day's σ was not read: it is missing, not zero.

A shadow trade uses today's entries, stops, targets and exits, simulated on the 30 s candles. Its result is net of fees. It is never an order, and never in the P&L or on Performance. Its tooltip gives the split the owner reviews: the σ band (under 0.5 width, 0.5–1 width) and the gamma regime.

## Test panel {#test-panel}

On the Performance page: the figures of the test trades ("Test · not counted") and their own limits. They are in no other figure on that page.
