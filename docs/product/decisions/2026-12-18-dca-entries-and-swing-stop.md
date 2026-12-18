# Entries like a DCA, one stop at the 5-minute swing, swings of 5 candles

- Date: 2026-12-18
- Decided by: the owner, in the session of 2026-12-18, after the long of 17:15:30 BRT (trade 5992083)
- Epic: E4 playbook §3 (slices) and §4 (initial stop); E5 M5 (swing definition) and M6 (stops) calibrate it

## What happened

The long at the put range (45,363.5–45,636.5) filled:
- **E1:** 45,626.5;
- **E2:** 45,646.5;
- **E3:** 45,641.5;
- **E4:** 45,648.5;
- **E5:** 45,619.0.

Three of the four later slices were **above** E1. Each slice was a buy-stop at the last 30-second close (§3), and a buy-stop fills when the price rises to it, so every small bounce became an entry. The stop sat at the range bottom, 45,363.5, far from the average.

## Decision (a buy at the put range; a sell at the call range mirrors it)

1. **E1 does not change:** the buy-stop at the last 30-second close after the 5-minute decision, with the flow gate go.
2. **E2 to E5 always enter below the previous fill, like a DCA.**
   - Each next slice is still a buy-stop at a 30-second close (the 30-second "breath").
   - It is placed or moved only to a 30-second close **below the previous slice's fill price**.
   - There is no fixed step.
   - The average entry keeps falling toward the stop while the bot waits for the reversal.
   - The other §3 rules stand: the flow gate, and never beyond the edge.
3. **One stop for the whole trade: the previous 5-minute swing low.**
   - It is the last **confirmed** swing low when the trade is decided.
   - Every slice shares it, and it does not move while the trade is built.
   - The break-even moves after exits 1 and 2 (§4) stand.
4. **The stop is limited by the edge:** if the swing low is beyond the range's edge (the bottom minus one half-width), the stop goes at the edge.
5. **The 5-minute swing is a fractal of 5 candles on each side.** A low below the 5 candles before it and not above the 5 after it. It is confirmed only after those 5 candles close, 25 minutes later. This replaces the 2-candle fractal used so far, wherever the 5-minute swing is used:
   - the markers;
   - this stop;
   - X4;
   - the trend-continuation breakout (#143).
6. **If the trade is stopped, that is fine:** the cycle starts again from a new 5-minute decision.
7. **A sell at the call range mirrors it:** each slice above the previous one, and the stop at the previous 5-minute swing high, limited by the top edge.

## Replay of trade 5992083

- At the 17:15 BRT decision, the last confirmed swing low (5/5) was **45,462** (16:50 BRT), inside the range and its edge, so the stop is 45,462.
- E1 stays at 45,626.5.
- E2–E4 at 45,646.5, 45,641.5 and 45,648.5 would not be taken. Only 30-second closes below the previous fill qualify.
- The price fell to 45,442.5 at 17:40 BRT. The remaining slices would have been stopped at 45,462 unless the exits had come first.

## Reason

The owner, 2026-12-18:
- The other entries should always be lower, as in a DCA, to form a lower average close to the stop while waiting for the reversal.
- The stop should be the 5-minute swing low, and all entries share it. If we are stopped, fine: we start again.
- E2 to E5 always enter below the previous entry price, with a 30-second breath, and no fixed step.
- Use the previous swing low, but the swing rule should be 5 candles to the left and to the right.
- The limit is the edge of the range.
- The call is the mirror of the put.
