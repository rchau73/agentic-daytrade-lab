# Higher timeframes weigh the 5-minute decision (M11)

- **Date:** 2026-12-17
- **Decided by:** the product owner, in session
- **Epics:** E1 (data), E4 §2 (decision), E5 (M11, a new study)

## Decision
The agents monitor the swing highs and lows and the SMA 20 on 15 minutes and 1 hour. Hypothesis: they are strong resistance and support for the 5-minute trade, so they add to or take from the probability of a 5-minute decision. The weight is found from history and backtests (M11), not guessed.

## The owner's examples
- **Stronger:** reaching a call wall, the bot looks for a sell. If that is close to a 15-minute or 1-hour swing high or SMA 20, the sell is stronger. The opposite holds for buys.
- **Weaker:** price has been inside the call wall range for a while on 5 minutes, and on 15 minutes it pulls back to the SMA or the swing high on very low volume. That is a test, and price tends to move back to the main trend. It lowers the probability of the 5-minute sell, even at a call wall, and needs more volume and flow to confirm any move.

## Until there is evidence
The levels, their distance and the volume are recorded with every decision (the journal snapshot). Nothing changes in the playbook until M11 shows the effect out of sample and the owner approves the change (tier 2).
