# In the trend, EMA 9, SMA 20 and VWAP are pullbacks (re-entries), not exits; re-entry RSI follows the trend

Date: 2026-12-23 · Decided by: the owner · Recorded by: PM · PRD v3.30 (E4 §5, §7, §2 continuation; tier 2)

## Context

Trade 5993443 (2026-12-23, a short at the 47,000 call range, average 46,984):

- At the 11:30 BRT close, the price was 46,694.5 and EMA 9 was 46,834, above the price.
- The bot moved exit 2 to "X1 46,834.2": a reduce-only **buy limit above the market**. It filled at once as a taker, at 46,691.5. There was no touch: it was a market exit with a fee. PRD §5 says the levels are "in the trade's favour", and the code did not check it.

The owner, in their words (translated from Portuguese):

> "We were short, with the price always below the EMA, the SMA and the VWAP, which means in the short trend. We have no exits at them, only pullbacks, which are re-entries, not exits. So exit X2 was wrong: it should have been a re-entry of one more slice, with the stop at the previous candle's high."

> "The rule has a flaw. It depends on the trend. In a sell trend, in a short, the re-entry at EMA 9 is also a short, so RSI ≤ 35; a short at SMA 20, the RSI must be between 40 and 60. VWAP has no RSI filter. For a long, RSI ≥ 65 for a re-entry at EMA 9 and RSI between 40 and 60 at SMA 20, always on the pullback. Note that the RSI rule for re-entry is different from the exit's, because the price touches it from the opposite side."

## Decision

1. **The averages are exits only on the trade's favourable side.** At each 5-minute close, X1 (EMA 9), X2 (SMA 20) and X3 (VWAP) are exit targets only if they lie on the target side of the price: below it for a short, above it for a long.
   - When the price is on the trend side of a level (a short below it, a long above it), that level is not an exit. A touch of it is a **pullback**, and the bot looks for a re-entry (§7).
   - An exit order is **never** placed on the wrong side of the market. A reduce-only limit that would fill at once is a market exit in disguise; it is a bug, and it is guarded in the code.
2. **The re-entry RSI follows the trend** (corrects 2026-12-18, `decisions/2026-12-18-entries-at-the-range.md`, whose re-entry RSI had been copied, inverted, from the old X1 exit rule):

   | Re-entry at | Short (in a sell trend) | Long (in a buy trend) |
   |---|---|---|
   | EMA 9 | RSI ≤ 35 | RSI ≥ 65 |
   | SMA 20 | 40 ≤ RSI ≤ 60 | 40 ≤ RSI ≤ 60 |
   | VWAP | no RSI filter | no RSI filter |

   The same table applies to the trend-continuation entry (§2), which uses the re-entry mechanics.
3. **The re-entered slice's stop** is one tick beyond the high (for a short; the low for a long) of the **5-minute candle that touched the average**. That candle is the one whose close decides the re-entry, so it is the previous candle when the entry is timed. This was chosen by the owner, and it replaces "under the pullback's 30-second low, or break-even after exit 2".
   - Example: a short, with the 12:00 BRT candle reaching SMA 20 (46,753) with a high of 46,887.5. The re-entry is decided at its close (12:05), and the stop goes at 46,888.
4. **Unchanged:** a re-entry still needs the 5-minute decision, the §3 timing, the flow confirmation and C2 (at most 5 slices open). It is still one slice, and it adds one exit back (one exit per slice). Re-entries stop after C4. X4, X5, the runner, the stops of the other slices and #246 (no exit inside the entry range) are unchanged.
5. **Rollout:** all live after a quick replay, chosen by the owner. The code is in `trading/`, so the owner merges.

## Options considered

- **The stop's timeframe:** the previous 5-minute candle, chosen by the owner. Over the previous 30-second candle (tighter, more noise stops) and the touch candle (the #222 pullback-slice rule).
- **RSI:** the trend-following table above, chosen by the owner. Over keeping the 2026-12-18 filters (inverted) and the #222 trend filter only.
- **Rollout:** all live after a quick replay, chosen by the owner. Over live at once, and a live bug fix with the re-entry in shadow.

## Clarification (2026-12-23, the owner)

> "Yes to both: it applies before the first exit, remembering that we are talking about the re-entry and not the exit."

- **The pullback re-entry applies before the first exit too.** A trade still building, with no exit yet, adds one slice on a pullback to EMA 9, SMA 20 or VWAP on the trend side, with the RSI table above. Example: trade 5993455, a short at 46,308.5, at the 12:00 BRT candle, if its stop had not filled first.
- It is an exception to the DCA order (§3, "E2 to E5 below the previous fill"), as the pullback slices are. It still counts toward C2 (at most 5 slices open), and each slice adds one exit.
- When the pullback slices (#222, shadow) would fire on the same candle, one slice is added, not two. #222 keeps being journaled in shadow.
- This is about the **re-entry** only. The exits are rule 1: an average on the trend side is never an exit.

### Checked on 2026-12-23 (5-minute candles, the bot's indicators, BRT)

- **11:25:** the high 46,762 was below EMA 9 (46,834), so there was no touch. Exit 2 of 5993443 at 11:30 was only the wrong-side order (rule 1). With the rule, there is no exit and no re-entry there.
- **11:45:** the high 46,666 touched EMA 9 (46,646), but the RSI was 40.5, above 35: no re-entry.
- **12:00:** the high 46,887.5 passed SMA 20 (46,753), the close of 46,685 was back below it, and the RSI was 45.1, inside 40–60: a re-entry at SMA 20, with its stop at 46,888. 5993455's stop (46,779) filled first, at 12:00:44.

## Clarification: the VWAP re-entry is a retest (2026-12-23, the owner)

> "On the VWAP: no RSI, but it must be a retest. The price passes through the VWAP and comes back to test it, then rejects it and continues the move in the trend's favour. That would be the re-entry at the VWAP. It does not always happen. The stop goes at the high of the retest candle for a short, the low for a long."

- **A VWAP re-entry needs a retest, not just a touch.** For a short:
  1. **The cross:** a 5-minute close below the VWAP, after closes above it. The price has passed through it in the trend's direction.
  2. **The retest:** a later 5-minute candle whose high reaches the VWAP (high ≥ VWAP) and that **closes back below it**: the rejection. There is no close above the VWAP between the cross and the retest. A close back across it voids the cross.
  3. **The re-entry** is decided at the retest candle's close, with the §3 timing and the flow gate. There is no RSI filter.

  A long mirrors it: a close above the VWAP, then a candle whose low reaches it and closes back above.
- **The stop** is one tick beyond the **retest candle's** high (short) or low (long). That is the same rule as EMA 9 and SMA 20: the candle that touched the level.
- There is no cross-to-retest time limit for now (a tier 3 parameter the replay may calibrate). A touch with no earlier cross is not a VWAP re-entry.
