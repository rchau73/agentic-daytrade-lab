---
id: known
title: Known gaps
covers:
  - src/agentic_daytrade_lab/bot/control.py
  - src/agentic_daytrade_lab/bot/manual.py
  - frontend/src/lib/flowLabels.ts
  - frontend/src/lib/cockpitTape.ts
checked: 2026-12-28
---

# 10 · Known gaps {#known}

What can surprise you today, until it is fixed:

- Manual trades placed while the mode is "Test · not counted" are manual trades, not test trades.
- Tape settings are per device: a phone and a desktop can show different tapes for the same moment.
- Flatten asks no confirmation.
- A mode change reaches the bot within a minute, but the chip shows the new mode at once.
