# The first exit at the averages, and no breakout add

Date: 2026-12-27 (decided late on 2026-12-26 BRT) · Decided by: the owner · Recorded by: PM · PRD v3.35 (E4 §6; tier 2)

## Context

Two trades on 26/12 showed two problems.

- **The exit rule.** Trade 5994416 (a long, 2 slices, entry 49,127.5) dropped its SMA 20 target at 49,216.8, because the first exit had to pay the whole trade's taker fees, so it needed ≥ 49,226. The price then reached 49,232.5, and the trade went 30 minutes without any exit before the target range.
- **The slice count.** The trades since 25/12 built only 1–2 slices. In 13 of 25, the breakout add ended the build.

The owner, in their words (translated from Portuguese):

> "Too risky to leave the first exit for the target range. The exits at EMA 9 and SMA 20 are there to lock a gain and pull the stop to break-even. With the flow reversing to sell, we were in a trade that could have been positive or out at zero. We cannot take this risk. We must keep the intermediate exits, at least one between the ranges."

> "I agree with 1 and 3." (1: the first exit at the averages, variant D; 3: switch the breakout add off.)

## Decision

1. **The first exit is at the averages.** It is the nearest of EMA 9 or SMA 20 beyond the entry range's edge that pays its own slice's round-trip fees, with the resting exit limit counted as maker, plus 0.05 %. If neither average pays, it is the first ladder level that does. The other rules stay as they are:
   - the break-even after the first exit;
   - "no exit inside the entry range";
   - the later steps.
2. **No breakout add.** A price leaving the wall range in the trade's favour adds no slice and does not end the build. DCA (§3) is unchanged.

## Evidence (replay 07/10–19/12, net of fees, out of sample from 26/11)

**The first exit** (`docs/research/maker-exit-fees.md`, PR #306):
- Variant D gives the same result as today's rule: −8.0 vs −8.0 bp a trade, and −8.2 vs −8.4 out of sample.
- More trades take an exit before the target range: 34 % vs 26 %.
- Fewer +1R trades end at zero or below: 14 % vs 17 %.

It is a risk choice, not a gain.

**The breakout add** (`docs/research/slice-building.md`, PR #307): it is the weakest slice, at −10.7 bp of its own notional and 15 % wins, against −5.8 bp for the build's own slices.

- **Switching it off has not been replayed on its own.** The PM replays it before the code is merged, as a check, and reports the result.
- **It also lowers the average slice count,** which works against the owner's wish for about 3 slices. Study #304 found that more slices do not help while every slice loses after fees.

## Not decided

- **Limit (maker) entries:** the owner asked for an explanation with examples first. Study #189 (`docs/research/maker-orders.md`) found they cut the loss by 0–3 bp a trade and never turn it positive.
