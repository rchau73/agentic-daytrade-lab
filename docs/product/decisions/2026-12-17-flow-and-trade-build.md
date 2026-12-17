# Flow at most 1 second old; a trade being built finishes after the target

- **Date:** 2026-12-17
- **Decided by:** the product owner, reviewing PR #15 (#13)
- **Epics:** E3 (C4, C10), E1 (flow data), E4 §3 (entries), E5 M3 (flow model)

## 1. Data age (C10)
30-second candles at most 45 s old, walls at most 2 min, **flow at most 1 s**.

The owner: flow confirmation is very fast. It is Times & Trades (the aggressions: are they increasing on the long or the short side?) analysed together with the DOM (where the book is really stopping the move, where liquidity has been created, when a player gives up their orders and gives space to the other side). "Losing a single second means a lot."

Consequences: the flow is built from Deribit's trade and order-book WebSocket streams, not polled; its age is the time since the features were last computed, so a quiet book is still fresh.

## 2. The daily target while a trade is being built (C4)
Options: (A) refuse the remaining slices after +2 B; **(B) let the trade finish its 5 slices (chosen)**.

The owner: the trade is a composition of 5 slices; a re-entry is a second moment after the trade was built. So after the target, the slices of the trade being built may still go in; new trades and re-entries may not.

## 3. A trade that stays smaller (E4 §3)
If the market moves in our favour before all 5 slices fill, the trade goes on with the open slices and follows the exit rules.

First the owner said such a trade has no surprise runner; corrected the same day (PRD Q10): on crypto the position is a USD amount, not a count of contracts, so **every trade exits in the 5 steps, runner included**, each step a share (15/20/20/20/25 %) of the position held, whatever number of slices built it.
