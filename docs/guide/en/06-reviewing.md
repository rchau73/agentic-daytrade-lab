---
id: reviewing
title: Reviewing what the bot did
covers:
  - frontend/src/components/PerformancePage.tsx
  - frontend/src/components/ReviewPlayback.tsx
  - frontend/src/lib/reviewPlayer.ts
  - frontend/src/components/DetailPage.tsx
  - frontend/src/lib/tradingMode.ts
checked: 2026-12-28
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

## Test panel {#test-panel}

On the Performance page: the figures of the test trades ("Test · not counted") and their own limits. They are in no other figure on that page.
