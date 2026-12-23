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
3. **The re-entered slice's stop** is one tick beyond the **previous 5-minute candle's** high for a short (low for a long), chosen by the owner. It replaces "under the pullback's 30-second low, or break-even after exit 2".
4. **Unchanged:** a re-entry still needs the 5-minute decision, the §3 timing, the flow confirmation and C2 (at most 5 slices open). It is still one slice, and it adds one exit back (one exit per slice). Re-entries stop after C4. X4, X5, the runner, the stops of the other slices and #246 (no exit inside the entry range) are unchanged.
5. **Rollout:** all live after a quick replay, chosen by the owner. The code is in `trading/`, so the owner merges.

## Options considered

- **The stop's timeframe:** the previous 5-minute candle, chosen by the owner. Over the previous 30-second candle (tighter, more noise stops) and the touch candle (the #222 pullback-slice rule).
- **RSI:** the trend-following table above, chosen by the owner. Over keeping the 2026-12-18 filters (inverted) and the #222 trend filter only.
- **Rollout:** all live after a quick replay, chosen by the owner. Over live at once, and a live bug fix with the re-entry in shadow.

## Open point

- Before the first exit, a pullback touch in the trend adds a slice only through the pullback slices (#222), which are in shadow. §7 re-entries follow an intermediate exit. The replay reports both.
