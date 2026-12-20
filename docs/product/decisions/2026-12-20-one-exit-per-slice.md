# One exit per slice, and a break-even stop that pays its fees

- Date: 2026-12-20
- Decided by: the owner, in the session of 2026-12-20
- Epic: E4 playbook (tier 2): §4 stops, §6 exit steps, §7 re-entries
- Replaces: "each step is a share of the position, whatever number of slices built it" (2026-12-17) and "after exit 1, 2 stops to break-even; after exit 2, all" (§4)

## Why

The real-playbook replay (`docs/research/playbook-replay.md`, 74 days) found no edge after fees: the entries make about +2 bp a trade before costs and the fees take about 9 bp. Many small partial exits (15 % of a 2-slice trade is less than a slice) and a break-even stop at the entry price both pay full fees for little or nothing: a "break-even" stop-out actually loses the round trip's fees.

The owner: "x entry slices = x exits", re-entries "1 = 1", so each exit is worth more and the break-even stop really pays the bill, fees included. The owner keeps the bot on testnet and does not size up (replay proposal 1).

## Decision

1. **x slices entered = x exits.** Each exit closes one whole slice (equal size). A re-entered slice adds one exit back (1 = 1).
2. **Which level each exit takes (a hybrid):**
   - **The first exit** is the first level of the existing ladder (X1 EMA 9, X2 SMA 20, X3 VWAP, X4 swing, X5 next wall; the merge rule still applies) that **pays at least the fees of the whole trade**: its gain on the slice it closes covers the round trip's taker fees of **every slice entered** (the owner, 2026-12-20). Example: 2 slices of 15,000 USD, taker 0.05 % a side → 30 USD of fees in all; the first exit's slice must gain ≥ 30 USD (≈ 0.20 % on 15,000).
   - **The middle exits** take the following ladder levels in order.
   - **The last exit is the final target: the next wall range (X5).**
   - **The runner exists only when all 5 slices were entered:** exits 1–4 as above (the 4th at X5), and the 5th slice is the runner beyond the wall (§6 step 5, trailed at the open of the last impulsive candle).
   - **One slice targets X4** (the previous swing), not X5 (the owner, 2026-12-20).
   - **The breakout add:** if a 1-slice trade's price leaves the wall range **in the trade's favour** (a long above the range, a short below it), the bot **adds a second slice** with a **tiny stop at the previous candle's low** (high for a short). The bet: the move is strong and runs away; if not, it is a short stop. The trade then has 2 slices: the first fee-paying level, then **X5 as the last target**. If the added slice is stopped, the trade is back to 1 slice targeting X4. This add is an exception to the DCA rule (E2–E5 only below the previous fill): it buys strength, not a pullback.
   - Examples: 1 slice → X4 (or, after a breakout add, 2 slices). 2 slices → the first fee-paying level, then X5. 3 slices → the first fee-paying level, the next level, then X5. 5 slices → three ladder exits, X5, then the runner.
3. **Break-even pays the fees and a small profit.** After the first exit, the remaining slices' stops move to the **average entry ± (the round trip's taker fees + a small profit)**, starting at 0.05 %, so a stop-out there nets a small win after fees. The same rule applies to a re-entered slice once the trade's first exit is taken.

## Open points (the owner confirms on the PR)

- Answered 2026-12-20: "pays at least the fees" means the fees of **the whole trade** (every slice entered); **1 slice targets X4**, with the breakout add above.
- **After the first exit, all remaining stops move** (today: 2 after exit 1, all after exit 2). Proposed; to confirm.
- **The small profit** starts at 0.05 %; E5 calibrates it. Proposed; to confirm.
- **The breakout add's "previous candle":** read as the previous **30-second** candle (the entry timing timeframe), and the add needs a 30-second close outside the range. The 5-minute candle could be chosen instead.

## Evidence still to collect

The replay harness (#198) replays this variant before it goes live on testnet, once, against today's rules on the same 74 days; the result is attached to the PR or the implementation story.
