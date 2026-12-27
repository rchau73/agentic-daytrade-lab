# The exits after X4 climb the next wall ranges: near edge, wall, far edge

Date: 2026-12-27 · Decided by: the owner · Recorded by: PM · PRD v3.42 (E4 §6; tier 2)

## Context

Trade 5994675 (27/12, a long from about 50,125, 5 slices) rested exits 2, 3 and 4 at one price, 51,102: the far edge of the next call range (50,898–51,000–51,102). Slice 1 took X4 at 50,299.5. The averages X1–X3 lay on the trend side, so they were pullbacks, not exits (2026-12-23). Every other slice fell to "the last exit: X5", which was a single price.

The owner: "The current trade has X2 and X3 and X4 at the same target, why? That is wrong. It should have set for the next walls. Top and bottom ranges." Asked about the ladder: "Yes, record the exit ladder as v3.42 and code it."

## Decision

1. **After the ladder (X1–X4), the exits take the levels of the next wall ranges in order.** For a long:
   - the next range's bottom;
   - its wall (the range's middle);
   - its top (X5);
   - then the same three levels of the range after it.

   A short mirrors it: top, wall, bottom.
2. **Each exit is one slice at one level.** A level the 5-minute close has passed, or that doesn't pay the fees, is skipped. With more exits than levels, the extra exits rest at the last level.
3. **Unchanged:**
   - the first exit (EMA 9 or SMA 20, 2026-12-27);
   - one slice targets X4;
   - X5's 30-second signal inside the next range;
   - the runner (5 slices) and its target, the range after X5's;
   - the break-even after the first exit.
4. **The levels are re-read at each 5-minute close**, as today, and the resting orders move with them.
