# The flow gate needs a 1.2× margin; slices accept 10 points of slip

Date: 2026-12-27 · Decided by: the owner · Recorded by: PM · PRD v3.41 (E4 §3; tier 2)

## Context

With the DCA order removed (`2026-12-27-no-dca-order.md`), the flow gate alone confirms every slice. The owner: "Now without the DCA rule, the flow study is more important than ever to confirm the trade."

- **The gate counted a near-tie as go.** Trade 5994517 entered on a 0.2 % difference between the two sides.
- **The 2-point slip refused 83 slices** in 24–27/12 (live). Study #327 (variant B, 0.02 % ≈ 10 points) cut refusals from 622 to 100. Combined with no DCA order, it lowered the loss (−0.32 against −0.38 BTC, backtest 07/10–19/12).

The owner, when asked: "You can add 10 pts of slip." … "Yes, please set the gate to 1.2x + slip."

## Decision

1. **The gate:** go needs our side's decayed aggression to be at least **1.2×** the other side's (`gate_min_ratio` 1.0 → 1.2).
2. **The slip:** each slice's stop-limit sits **10 points** past its trigger (`limit_offset_ticks` 4 → 20 ticks of 0.5). Past that, the slice is not sent.
3. **The study:** the flow state (#325) as the gate and the exit is replayed next. It replaces this margin only with evidence and the owner's decision.
