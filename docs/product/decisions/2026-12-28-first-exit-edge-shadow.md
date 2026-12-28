# The range edge as the first target for pullback entries: a shadow test

Date: 2026-12-28 · Decided by: the owner · Recorded by: PM · PRD v3.43 (E4 §6; tier 2, **shadow**: no rule changes)

## Context

Trade 5994751, on 27–28/12, was a sell that entered on a trend-continuation pullback (5 slices, average 48,639.4, stop 48,776.5, about 137 points of risk).
- **Why the averages were no exit:** EMA 9, SMA 20 and VWAP were all above the entry, on the trend side, so they were pullbacks, not exits (2026-12-23).
- **Where the exits went instead:** to the next wall range, 48,144 / 48,000 / 47,856, that is 3.6–5.7 × the risk.
- **What price did:** it reached 48,414.5 within 30 minutes, about 225 points in our favour, and no exit filled. The stop stayed at full risk for almost three hours.

The owner: "That is too risky as it is too far for a first target and stops are to big. … it could be the bottom edge of the current range, not the next range … Remember for the first slice the goal is to reduce the risk and bring the stops to the financial break-even safety."

## Evidence

The replay study `docs/research/first-exit-target.md` (PR #357; a backtest over 07/10–19/12, 74 days, about 760–830 trades per variant) compared 9 variants of the first exit's target.
- **Less risk:** every variant fills the first exit more often (47 % → 51–54 %) and stops fewer trades at full risk (49 % → 43–46 %).
- **No better result:** net per trade stays about −8 bp. Every variant is within noise of today's rule, day by day: **REJECT** as a P&L change for all entries.
- **Continuation pullbacks:** the range edge gains the most there, but on about 99 trades it is an ITERATE, not proof.
  - first-exit fill rate 15 % → 25 %;
  - net −14.2 → −12.2 bp per trade.

The owner, offered a shadow test of that case: "Yes, set up the range-edge shadow test."

## Decision

1. **A shadow, not a rule.** The live exits don't change; the bot places no shadow order.
2. **When it applies:** each live trade whose entry rule is a **continuation pullback**.
3. **What the shadow follows:** the same trade with one change. Its first exit rests at the **entry range's far edge on the target side** (a short's range bottom, a long's range top), when that edge pays the slice's fees and is nearer than the live first exit.
   - After that first exit, everything is today's rule: the break-even stop that pays the fees, the next exits, the runner.
   - It uses the replay's option `ExitSettings.first_exit_target="edge"` (PR #357), so the shadow and the study use one definition.
4. **What is recorded:** for each such trade, on its journal next to the live trade:
   - the shadow's first-exit price, and whether and when it filled;
   - when its stop reached break-even;
   - its exits and the result net of fees.

   The monitor shows them next to the live trade, labelled shadow.
5. **The review:** after **40 continuation-pullback trades**, or 4 weeks, whichever comes first, the PM reports shadow against live:
   - first-exit fill rate;
   - stops at full risk;
   - net per trade, with intervals.

   Promotion to a rule is the owner's decision.

## What doesn't change

The live exits and stops, the replay's defaults, and the other entry types.
