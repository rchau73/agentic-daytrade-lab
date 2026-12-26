# The owner's 30 s entry on the running candle (live_candle)

The replay used to enter a 30 s signal with a stop order one tick beyond the **closed** candle,
read on 30 s bars with the worse order inside the whole bar. The owner, 2026-12-26:

> "When we enter on a closed 30 s candle, in truth we enter on the next candle: I wait for it to go
> against my trade, then I open a stop-buy or stop-sell, with this candle running. You can only see
> the candle already closed. That could make a lot of difference on the stops."

`ReplayConfig.entry_model="live_candle"` (`research/live_candle.py`) models it on 1 s bars built
from the same Deribit trades (`research-data/candles/source=deribit-perp-1s`):

| the owner | the model |
|---|---|
| "no tick counting, by feeling, big enough not to be picked up by the volatility; usually about 1/4 of the previous candle, but if the previous candle is too small it can be even bigger than the previous candle" | the move against, from the next candle's open: `max(adverse_frac x the previous candle's range, adverse_vol_frac x the median range of the last 20 closed 30 s candles)`, 0.25 and 0.25 by default |
| "Regardless of long or short, the stop order always goes on the close of the entry candle, but it does wait for the pullback on the next 30 s candle" | the stop entry at the signal candle's close, no tick added, placed only once the move against has happened and a second has closed on the far side of it; fixed. The fill: that price + one tick (the replay's stop-limit slippage), at most 4 ticks |
| "one tick beyond the high of the entry's 30 s candle (for a short) [...] the stop we know is its high" | the protective stop one tick beyond the running entry candle's high (a short) or low (a long), as of the fill |
| "The good ones take at least 2-3 seconds to trigger after the order is placed." | reported: the seconds from the arming to each fill, and the share within 2 s |
| the next candle does not go against the trade: no entry | the signal lapses (`arm_candles` 1) |
| "a true breakout near the edge with really strong flow → a market order" | `live_candle_breakout_market` (off): a market entry at that candle's close when the flow gate's net is at least 250 K USD in the direction and the close is just beyond a ranked wall range's edge (by at most the range's width) |
| "otherwise, out of the range, wait for a pullback to the averages; inside the range, repeat the 5 m process" | the existing rules |

It applies to the v3.31 re-entries and the trend-pullback setup; the bot's first slices keep
their entry unless `live_candle_all`. With live_candle an open position's stops and resting
exits are read second by second in a 30 s bar that reaches a stop (the worse order inside one
second only). A candle without 1 s bars (spot days, gaps) enters as before. The default
(`closed_bar`) replays exactly as before.

Slice figures to compare with the owner's manual trades of 2026-12-24: stopped median -53.5
points, 0.8 min; winners +149 points; payoff 4.85. Each run writes its own block below.
