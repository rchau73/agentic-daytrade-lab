# Trend continuation at a wall range: buy instead of sell (and the mirror)

- Date: 2026-12-18
- Decided by: the owner, in the session of 2026-12-18, while the bot was short at the second call wall in a rising market
- Epic: E4 playbook §2 (decision) and §7 (re-entry mechanics); E5 M3 and M11 calibrate it

## The idea

Inside a wall range the default is that the market maker defends it: sell at the call range, buy at the put range. When the market is trending through the wall, this is a **continuation, not a reversal**, and the bot trades with the trend: **it buys at the call range instead of selling**, and sells at the put range instead of buying.

## Decision (the call range; the put range mirrors it)

1. **Continuation is confirmed on a 5-minute close when all of these hold:**
   - **Trend:** EMA 9 is above SMA 20, and the gap is at least the **average body of the last 5 five-minute candles**, |close − open|, not their high − low.
   - **RSI:** the 5-minute RSI moves within **50–70**, which is an uptrend. A downtrend would be 30–50, or a turn down.
   - **Breakout:** the 5-minute candle **closes** above the last 5-minute swing high. A wick through it is not enough.
   - **Flow:** the flow confirms the breakout. Buying dominates in the aggression accumulated since the price entered the range, over 5 to 15 minutes. The continuous flow gate (§3) must be go for a buy.
2. **Then the bot does not sell at that call range.** It looks to buy.
3. **The entry uses the re-entry mechanics, not a chase.**
   - Wait for the price to pull back and **touch or close below one of the averages (EMA 9, SMA 20) or VWAP** (point 8).
   - Then place a **buy-stop at that candle's close**, to catch the pullback's turn in the entry candle.
   - The stop moves as in §3.
4. **The initial stop is the low of the buying candle**, the candle that confirmed the breakout.

## Replay of 2026-12-18 (the second call range, 45,770–46,230)

- From 14:50 BRT the 5-minute RSI stayed between 60.4 and 66.7, and EMA 9 − SMA 20 rose from +66 to +173 USD.
- At 15:00 BRT a candle closed at 45,740, above the 14:35 swing high of 45,720. The lows kept rising: 45,611, 45,655, 45,713, 45,807, 45,814, 45,825.
- The bot instead sold 5 slices between 45,676.5 and 45,914 (average 45,806.3) on a rejection at the call range.
- The earlier case, at 13:25 BRT at the first call range, had the same pattern: the price ran to 45,908.

## Answers (the owner, 2026-12-18)

5. **Gamma:** continuation applies in **positive gamma too**.
6. **Targets and exits do not change:** the next wall range (X5) and the other exits, all on touch.
7. **An open trade on the other side closes at once** when continuation is confirmed. The bot then looks for a re-entry in the new trend.
8. **The re-entry RSI filter (§7) applies** to continuation entries.
   - **A touch counts:** a 5-minute candle that **touches** EMA 9, SMA 20 or VWAP, with its low at or below the average for a buy, qualifies as the pullback. A close below it is not needed.
   - What the bot looks for is the averages being **defended**.
   - In a strong trend with no pullback, the bot stays out. On 2026-12-18 after 15:00 BRT, no 5-minute low reached EMA 9: at 15:05 the low was 45,655 with EMA 9 at 45,623, at 15:10 it was 45,658 with EMA 9 at 45,642, and the later lows stayed higher still. So the bot would only have avoided the sell, which is the intended behaviour.

## Reason

The owner, 2026-12-18:
- Once inside the range, accumulate buys and sells to see whether, over 5 to 15 minutes, what was selling has turned to buying.
- EMA 9 above SMA 20 by some distance shows a trend, and so does a breakout of the last 5-minute swing. This is trend continuation, not the market maker defending the region.
- The 5-minute RSI moving within 50–70 also shows an uptrend.
- The minimum distance is the average of the last 5 candles' bodies (open/close).
- The breakout is on the candle's close and needs the flow's confirmation.
- The stop goes at the buying candle's low.
- The entry waits for a close below an average or VWAP and buys the pullback with a buy-stop at that candle's close: the re-entry strategy.
