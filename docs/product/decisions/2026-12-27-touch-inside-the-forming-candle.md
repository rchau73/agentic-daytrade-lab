# The touch of EMA 9 / SMA 20 inside the forming 5-minute candle

Date: 2026-12-27 (decided late on 2026-12-26 BRT) · Decided by: the owner · Recorded by: PM · PRD v3.37 (E4 §3 and §7; tier 2)

## Context

The re-entries and the pullback slices look for a touch of the averages only at the 5-minute close. A candle that touches EMA 9 at minute 2 and moves away is seen only after it closes, or never.

The owner, in their words:

> "Is the EMA9 and SMA20 being calculated meanwhile the candle is not closed yet? It could happen a candle has reached them but not closed yet. That should trigger the order too. Don't need to wait until the 5 min candle stick is closed."

## Decision

1. **The touch is read inside the forming 5-minute candle.** A re-entry or a pullback slice at EMA 9 or SMA 20 is armed when the last price touches the average **as of that moment**: the forming candle's EMA 9 and SMA 20, computed with the last price as its close.
2. **The other checks:**
   - the RSI uses the forming candle too, against the same table (EMA 9: ≥ 65 long, ≤ 35 short; SMA 20: 40–60);
   - the strong-trend test and the lateral test use the last closed candles;
   - the flow gate must be go, in the trade's favour.
3. **The order** follows the 30-second entry (E4 §7, 2026-12-26): wait for the next 30 s candle to move against the trade, then the stop order at the entry candle's close.
4. **The lapse:** the arming lapses at that 5-minute close. A 5-minute close across the average against the trade cancels an unfilled order and ends the arming.

## PM interpretation, approved with this merge

- It applies to **both** the re-entries (§7) and the pullback slices (§3), because the owner's question covered "the EMA9 and SMA20" in general.
- VWAP retests are left as they are (at the close).
- **It goes live only after a replay on the 1 s bars (#310).** The risk is touches that "repaint": the price touches the average and then the candle closes across it.
