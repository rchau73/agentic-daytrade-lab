# Re-entries: decided on 5 minutes, entered on 30 seconds, with a 30-second stop, a time stop and a strong-trend filter

Date: 2026-12-24 · Decided by: the owner · Recorded by: PM · PRD v3.31 (E4 §7; tier 2)

## Context

The full replay of PRD v3.30's re-entries (`docs/research/averages-pullbacks.md`, 2026-10-07 to 12-19) lost money: 578 filled, 115 won, −7.0 bp each, and −9.5 against −7.5 bp a trade without them. They are off live (`ReentrySettings.enabled = False`).

The owner reads ~100 % hits in their own re-entries. Comparing the replay's worst and best cases with how the owner trades showed the differences:

- the bot's stop was one tick beyond the **5-minute** touch candle: up to 77 bp, and 12.6 bp at the median of the losers;
- the bot had no early exit. 202 of the 451 stopped re-entries had gone ≥ 1 R in their favour first;
- there was no trend filter. Two of the three best re-entries were not in a strong trend; one was 1,300 points above the VWAP in a short;
- there were also re-entries after the trade had reached X5, re-entries beyond X5, and VWAP "crosses" right after the 00:00 UTC reset.

The owner, in their words (translated from Portuguese):

> "I look at the 5 minutes to decide. The candle hit the average, I check the RSI, a strong trend, the flow and the volume confirm; I go to the 30 seconds and that is where I buy or sell, so not at the 5-minute close: at the 30-second close. That is why my stops are always small and my hits high."

> "I re-entered a short now: the price has to move in my favour within 2 to 3 30-second candles, otherwise I close the entry manually before it hits my stop."

On the open points:

1. "One tick beyond the high of the 30-second entry candle. I enter with a sell-stop, so my order only triggers on the 30 seconds if the price comes back my way; the stop, we know, is that same candle's high."
2. "In favour is from the entry price, and the exit is at market."
3. Strong trend as proposed: "Yes."
4. Stretched moves: "If we already hit X5, do not re-enter."
5. "OK with the rule of no VWAP re-entry in the first hour of the day."

## Decision

1. **The 5-minute close decides; a 30-second close enters.**
   - The re-entry signal (the touch of EMA 9 or SMA 20, or the VWAP retest, with the §7 RSI table) is read at a 5-minute close, as today. It **arms** the re-entry until the next 5-minute close.
   - The entry is the §3 mechanics on the 30-second candles: a sell-stop at the close of the last 30-second candle (a buy-stop for a long), with the flow gate go.
   - It fills only if the price comes back in the trade's favour through that close.
   - While unfilled, each new 30-second close moves the order to that close. The stop moves with it.
2. **The stop is one tick beyond the high (short) or low (long) of the 30-second candle whose close set the entry.** It replaces "one tick beyond the 5-minute touch candle" (2026-12-23).
3. **The time stop.** At the third 30-second close after the fill, if that close is not beyond the entry price in the trade's favour (below it for a short), the re-entered slice closes **at market**.
   - Three candles is a tier 3 value, within the owner's "2 to 3".
   - It applies to the re-entered slice only.
4. **A strong trend is required.** At the deciding 5-minute close, for a short:
   - the close is below EMA 9, EMA 9 is below SMA 20, and the close is below the VWAP;
   - EMA 9 is below SMA 20 by at least the average body of the last 5 candles (the #222 measure).

   A long mirrors it.
5. **No re-entry once the trade has reached X5,** and none beyond the trade's X5 (a re-entry whose last exit would be a loss).
6. **No VWAP cross or retest in the first hour of the UTC day** (00:00–01:00 UTC, 21:00–22:00 BRT). A cross must come after 01:00 UTC.
7. **Unchanged:**
   - the §7 RSI table;
   - the flow gate;
   - C2 (≤ 5 slices) and C4;
   - one exit per slice;
   - before the first exit too;
   - one slice when a #222 pullback slice fires on the same candle.
8. **Rollout:** a replay of the new rule against v3.30 and against no re-entries. The re-entries stay off live until the owner approves turning them on with that result.

## Not yet a rule (recorded)

- **The flow exit.** The owner closes the whole trade on exhaustion or a strong reversal of the flow, or, in doubt and still in gain, the re-entered slice. This is a reading, not yet a rule. #248's objective reversal rule showed no gain held out, so it is a target for the flow models (E5) and stays in shadow.
- **The volume.** The owner checks that the volume confirms at the 5-minute decision. It is recorded with every decision, and it is not a filter until a study defines it.

## Options considered

- **Stop:** the 30-second entry candle, chosen by the owner, over the 5-minute touch candle (2026-12-23) and the previous 30-second candle.
- **Time stop:** "in favour" from the entry price, at market, chosen by the owner, over a minimum move such as the fees.
- **Stretched moves:** no limit beyond "no re-entry after X5", chosen by the owner, over a distance from SMA 20 or an RSI limit.
