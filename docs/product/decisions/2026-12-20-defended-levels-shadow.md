# Defended levels: a flow setup inside and outside the wall ranges, in shadow mode first

- Date: 2026-12-20
- Decided by: the owner, in the session of 2026-12-19/20
- Epics: E4 playbook (tier 2, new §8), E3 constitution (C2 sizing for this setup), E5 (study), E6 (analyst), E9 (monitor)

## Why

The owner's mantra: **fail fast (small stops), but once in, aim far when a breakout runs**. A human is too slow to see, in Times & Trades and the DOM, the moment a price is being defended. Those moments give entries with a stop just beyond the defended price. They also happen outside the options-wall ranges, where §1 does not let the bot open trades today.

## Decision

1. **A new setup, "defended level" (E4 §8).** Candidate levels: 5-minute swing highs and lows (5/5), the previous day's high and low, the day's open and its % levels, the σ levels and round numbers.
   - **Defended:** at least two tests rejected at the level, plus a flow sign: absorption (heavy aggressive volume into the level without a new extreme), the DOM refilling at the level, or delta turning against the move. Each signal has a score and a written reason.
   - **Entry:** a stop order beyond the rejection candle, on a 30-second close.
   - **Stop (fail fast):** a few ticks beyond the defended extreme. A **time stop** exits at a scratch if there is no follow-through within a few candles.
   - **Exits (run far):** break-even at +1R, a partial at about 2R, and a runner **only when a breakout confirms** (range expansion, volume, flow on our side), trailed by 5-minute swings toward the next wall, σ or % level.
   - The exact thresholds come from the study (defended levels, E5) and the shadow run. They are not fixed here.
2. **Shadow mode first.** The detector runs live and draws each signal on the monitor with its score and reason. It journals the hypothetical trade (entry, stop, exits, result in R) and places **no orders**. It runs at least 1–2 weeks. The owner promotes it to live on the evidence (shadow and study results), in a later decision.
3. **Risk when live outside the wall ranges:** at most **1 slice**, with a maximum risk per trade of **0.1 % of B** (in BTC, as C3–C5). Inside a wall range the setup follows the normal slice rules.
4. **Against the gamma regime:** a defended-level trade against the day's gamma rule (for example a buy in negative gamma) is allowed only with a **high score**, and at **half size**.
5. **The AI analyst (E6) reports on it.** Nightly and on weekends, it reads the journal (live and shadow trades) and the harness results, and writes what worked, what failed and what it proposes, citing numbers. A proposal runs as a shadow challenger; the owner approves any promotion.

## What does not change

- The constitution's loss limits and the kill switch (C3–C5, C9) apply to every setup.
- The wall-range playbook (§1–§7) and trend continuation are unchanged.
- Shadow trades never count in the books.
