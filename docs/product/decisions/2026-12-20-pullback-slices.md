# Pullback slices: in a clear trend, a touch of EMA 9 or SMA 20 with a rejection adds a slice, even above the previous fill

Date: 2026-12-20 · Decided by: the owner · Recorded by: PM · PRD v3.25 (E4 §3)

## Context

The DCA rule (2026-12-18) fills E2–E5 only below the previous fill (above it for a sell), to improve the average and shorten the stop. The owner: that holds, but once a trade has taken a clear direction, still inside the range, the reversion shows as EMA 9 pulling away from SMA 20, and **every touch of EMA 9 or SMA 20 with a rejection is an entry opportunity**. The owner's cases (2026-12-20, "I'd take this", 5 min, long):

| Case (UTC) | Low | EMA 9 | SMA 20 | Close | Then |
|---|---|---|---|---|---|
| 16:15 | 46,409.5 | 46,413.6 | 46,322.0 | 46,433.0 | high 46,576.5 |
| 16:30 | 46,391.0 | 46,436.0 | 46,357.1 | 46,444.5 | high 46,565.0 |
| 16:50 | 46,525.0 | 46,530.8 | 46,434.0 | 46,711.0 | high 46,860.0 (17:00) |

EMA 9 was 79–97 USD above SMA 20 (≈ 0.2 %). The day's rules would have refused the 2nd and 3rd slices for being above the previous fill.

## Decision

1. **The pullback slice** (long; a sell mirrors it). With a trade **already open** (at least one slice filled, fewer than 5), on a 5-minute close:
   - **Trend:** EMA 9 is above SMA 20 by at least the **average body of the last 5 candles** (the test the trend-continuation rule already uses);
   - **Touch:** the candle's low reached EMA 9 (low ≤ EMA 9), and the candle did not close below SMA 20;
   - **Rejection:** the candle closed above EMA 9;
   - **Flow:** the gate is go (as for every entry).
   - **No close across the average** (the owner, 2026-12-20): the touch candle must not close across EMA 9 (for a long, it opens and closes above it). A 5-minute **close across SMA 20** against the trade (below it for a long) is read as the trend ending: **no more pullback slices in that trade**.
   - **No lateral market** (the owner, 2026-12-20): small, even 5-minute candles with EMA 9 and SMA 20 crossing back and forth mean no clear direction. **Between the wall ranges**, if EMA 9 and SMA 20 crossed **2 or more times in the last 12 five-minute candles** (one hour), there is no pullback slice. **Inside a wall range the standard rule applies** and this test is not used (the owner, 2026-12-20). E5 calibrates the count and the window.
   Then the next slice is placed with the usual entry (a buy-stop at the last 30-second close, moved by 30-second closes), and it **may fill above the previous fill**: an exception to "E2–E5 below the previous fill". The edge rule does not apply: it may add **inside the range or between the walls**.
2. **Adds only.** A pullback never opens a new trade; a flat bot opens only by the existing rules.
3. **Its own stop.** A pullback slice has **its own stop one tick beyond the touch candle's low** (high for a sell), at least the 25 bp minimum stop away from its fill. Earlier slices keep their stops. The C2 cap counts every slice to its own stop.
4. **Exits:** one more slice, one more exit (1 = 1, `decisions/2026-12-20-one-exit-per-slice.md`): it takes the next unused ladder level. After the first exit, every remaining stop moves to break-even that pays its fees, as today.
5. **Rollout:** first a **replay** of the 74 days against today's DCA rule (run once), and the rule runs **in shadow** on the live market (a hypothetical slice journalled with `shadow: true` against the open trade, never sent). It goes live on testnet only after the owner has seen the numbers.

## Evidence still owed

The replay: per-trade R and bp net of fees in and out of sample, how often a pullback slice fires and its own result, the account under C3–C5. The owner's three cases are the acceptance examples.
