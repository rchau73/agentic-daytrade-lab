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

## Results, 2026-10-07 → 2026-12-19 (backtest, net of costs; run 2026-12-26)

| Run | buy: n, net bp a trade | sell: n, net bp a trade | live-candle fills, median s to fill, ≤ 2 s |
|---|---|---|---|
| baseline (closed-bar entry) | 206, −11.3 | 654, −6.9 | |
| **re-entries on the live candle (the rule now live)** | 206, −11.0 | 657, −6.5 | 17 of 87 armed, 8 s, 12 % |
| the same, the move against ≥ ½ (either threshold) | 207, −11.0 | 657, −6.4 | 7–9, 5–11 s, 0–25 % |
| breakout at market (net ≥ 250 K USD) | 206, −11.1 | 657, −6.5 | +1 market entry |
| trend-pullback setup alone, closed bar | 143, −5.7 | 269, −12.6 | |
| trend-pullback setup alone, live candle | 49, −13.2 | 126, −10.9 | 195, 6 s, 22 % |

Slices of the setup on the live candle: stopped median −41.5 points (−8.1 bp) after 1.1 min,
winners +191 points after 8.7 min, payoff 2.14 (the owner on 2026-12-24: −53.5 points, 0.8 min,
+149 points, payoff 4.85; the bot's baseline: −60.5 points, 6 min, payoff 1.39).

**Verdict.**
- **The re-entries on the live candle: ITERATE, keep live on testnet (PRD v3.34).**
  - Most armed re-entries never fill: 70 of 87 lapse, 34 of them on a candle without the move against.
  - The 17 that fill change the total by +0.3 to +0.4 bp a trade, inside the intervals.
  - 12 % fill within 2 s, the owner's "bad ones".
  - The thresholds (¼ vs ½) barely matter. The two-week live comparison decides.
- **The live candle for first entries (the setup alone): REJECT for now.**
  - The stop gets close to the owner's: −41.5 points after 1.1 min, against their −53.5 after 0.8 min.
  - But the win rate falls to 10–16 %, and 84–86 % of trades reach −1 R. Expectancy is worse on buys (−13.2 vs −5.7) and about the same on sells (−10.9 vs −12.6).
  - The entry timing alone does not give the owner's payoff. Their winners run further, +149 points in 5.6 min, and their selection is better.
- **The breakout at market: no evidence** (1 trade).

Slice figures to compare with the owner's manual trades of 2026-12-24: stopped median -53.5
points, 0.8 min; winners +149 points; payoff 4.85. Each run writes its own block below.

<!-- playbook-replay-single:baseline:2026-10-07:2026-12-19:start -->
### baseline, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **baseline**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | `closed_bar` |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 573 | 34 | -0.34 (-0.40, -0.27) | -7.7 (-10.1, -5.3) | +1.7 | -193.5 | 0.36 | 42 % | 30 % | 2.3 |
| out of sample (11-26 on) | 287 | 38 | -0.27 (-0.37, -0.17) | -8.4 (-12.7, -4.2) | +0.6 | -78.3 | 0.45 | 32 % | 39 % | 2.3 |
| all | 860 | 35 | -0.32 (-0.37, -0.26) | -8.0 (-10.1, -5.8) | +1.3 | -271.8 | 0.39 | 39 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,978 | 623 | 1,350 | -60.5 (-10.0), 6.0 | +231.0 (+33.5), 31.5 | 1.39 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 87, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 0.97, out of sample 0.91, all 0.95.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.41 (-0.51, -0.30) | -11.0 (-15.1, -6.8) | -1.6 | -78.9 | 0.28 | 41 % | 29 % | 2.3 |
| Europe 08-13 | 141 | 35 | -0.35 (-0.46, -0.23) | -10.0 (-14.4, -5.5) | -0.7 | -49.1 | 0.31 | 39 % | 35 % | 2.3 |
| US 13-21 | 377 | 38 | -0.28 (-0.37, -0.20) | -7.6 (-10.9, -4.2) | +1.7 | -107.1 | 0.44 | 37 % | 33 % | 2.3 |
| late US 21-24 | 148 | 36 | -0.25 (-0.40, -0.10) | -3.1 (-8.7, +2.5) | +6.1 | -36.8 | 0.52 | 40 % | 37 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 327 | 37 | -0.31 (-0.39, -0.22) | -8.4 (-11.7, -5.2) | +0.8 | -100.7 | 0.35 | 29 % | 41 % | 2.1 |
| in a range | 533 | 35 | -0.32 (-0.39, -0.25) | -7.7 (-10.5, -4.9) | +1.7 | -171.1 | 0.42 | 45 % | 28 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 450 | 39 | -0.24 (-0.32, -0.16) | -6.7 (-9.9, -3.5) | +2.6 | -109.6 | 0.51 | 38 % | 32 % | 2.5 |
| continuation pullback | 146 | 13 | -0.76 (-0.86, -0.65) | -12.9 (-15.6, -10.2) | -3.1 | -110.4 | 0.11 | 82 % | 11 % | 2.1 |
| rejection | 264 | 42 | -0.20 (-0.29, -0.10) | -7.4 (-11.2, -3.5) | +1.7 | -51.8 | 0.49 | 17 % | 48 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 206 | 27 | -0.49 (-0.59, -0.39) | -11.3 (-14.6, -8.0) | -1.9 | -101.1 | 0.21 | 53 % | 27 % | 2.2 |
| sell | 654 | 38 | -0.26 (-0.33, -0.20) | -6.9 (-9.5, -4.3) | +2.3 | -170.7 | 0.46 | 34 % | 35 % | 2.3 |
<!-- playbook-replay-single:baseline:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | `closed_bar` |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 194 | 17 | -0.49 (-0.66, -0.33) | -9.5 (-12.8, -6.1) | -0.1 | -95.6 | 0.37 | 76 % | 23 % | 1.1 |
| out of sample (11-26 on) | 218 | 22 | -0.35 (-0.54, -0.17) | -10.9 (-16.2, -5.7) | -1.8 | -77.4 | 0.53 | 74 % | 26 % | 1.2 |
| all | 412 | 20 | -0.42 (-0.55, -0.29) | -10.2 (-13.4, -7.1) | -1.0 | -173.0 | 0.45 | 75 % | 25 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 468 | 96 | 357 | -61.5 (-10.5), 2.0 | +222.0 (+37.0), 8.8 | 2.08 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 15, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 1.84, out of sample 1.71, all 1.81.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 58 | 21 | -0.46 (-0.78, -0.13) | -9.6 (-16.2, -3.1) | -0.4 | -26.6 | 0.40 | 76 % | 24 % | 1.1 |
| Europe 08-13 | 67 | 24 | -0.34 (-0.69, +0.02) | -5.2 (-14.3, +3.9) | +3.9 | -22.8 | 0.54 | 72 % | 28 % | 1.2 |
| US 13-21 | 222 | 18 | -0.48 (-0.63, -0.33) | -13.7 (-17.8, -9.6) | -4.4 | -106.5 | 0.39 | 77 % | 23 % | 1.1 |
| late US 21-24 | 65 | 20 | -0.26 (-0.65, +0.12) | -4.1 (-13.4, +5.2) | +5.1 | -17.2 | 0.64 | 72 % | 26 % | 1.1 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 312 | 22 | -0.41 (-0.54, -0.28) | -10.6 (-14.3, -6.9) | -1.4 | -127.9 | 0.45 | 72 % | 28 % | 1.1 |
| in a range | 100 | 14 | -0.45 (-0.76, -0.14) | -9.3 (-15.5, -3.0) | +0.2 | -45.1 | 0.47 | 84 % | 15 % | 1.2 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 412 | 20 | -0.42 (-0.55, -0.29) | -10.2 (-13.4, -7.1) | -1.0 | -173.0 | 0.45 | 75 % | 25 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 143 | 22 | -0.31 (-0.53, -0.08) | -5.7 (-11.6, +0.1) | +3.3 | -43.7 | 0.58 | 71 % | 27 % | 1.1 |
| sell | 269 | 19 | -0.48 (-0.63, -0.33) | -12.6 (-16.4, -8.9) | -3.2 | -129.3 | 0.38 | 77 % | 23 % | 1.2 |

Entry options: bot decisions not opened (the setup alone): 5,454; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 35 | -0.33 (-0.40, -0.26) | -7.6 (-10.0, -5.2) | +1.8 | -189.2 | 0.38 | 42 % | 31 % | 2.2 |
| out of sample (11-26 on) | 288 | 38 | -0.26 (-0.36, -0.15) | -7.6 (-12.1, -3.0) | +1.4 | -73.8 | 0.49 | 33 % | 39 % | 2.2 |
| all | 863 | 36 | -0.30 (-0.36, -0.25) | -7.6 (-9.8, -5.4) | +1.7 | -263.0 | 0.41 | 39 % | 34 % | 2.2 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,921 | 626 | 1,292 | -66.0 (-10.8), 6.8 | +230.2 (+33.3), 31.9 | 1.34 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 17, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 17; seconds from the arming to the fill: median 8; within 2 s (the owner's bad ones): 2 (12%). By seconds: 1 s: 2, 4 s: 2, 5 s: 1, 6 s: 1, 7 s: 1, 8 s: 3, 10 s: 1, 11 s: 1, 14 s: 1, 15 s: 1, 16 s: 1, 19 s: 1, 20 s: 1.

Trade payoff (mean win / mean loss, bp): in sample 0.97, out of sample 0.98, all 0.98.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.40 (-0.51, -0.28) | -10.2 (-14.9, -5.5) | -0.9 | -76.8 | 0.30 | 41 % | 29 % | 2.2 |
| Europe 08-13 | 141 | 36 | -0.34 (-0.46, -0.22) | -9.9 (-14.3, -5.4) | -0.6 | -48.1 | 0.33 | 39 % | 35 % | 2.2 |
| US 13-21 | 379 | 38 | -0.27 (-0.36, -0.18) | -7.3 (-10.7, -3.9) | +1.9 | -102.8 | 0.46 | 37 % | 34 % | 2.2 |
| late US 21-24 | 149 | 37 | -0.24 (-0.39, -0.08) | -2.6 (-8.4, +3.2) | +6.5 | -35.3 | 0.54 | 40 % | 38 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 329 | 38 | -0.30 (-0.38, -0.22) | -8.2 (-11.5, -5.0) | +0.9 | -98.5 | 0.36 | 29 % | 42 % | 2.0 |
| in a range | 534 | 35 | -0.31 (-0.38, -0.23) | -7.2 (-10.1, -4.2) | +2.1 | -164.5 | 0.44 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.23 (-0.31, -0.15) | -6.2 (-9.6, -2.7) | +3.1 | -104.9 | 0.53 | 38 % | 32 % | 2.4 |
| continuation pullback | 146 | 13 | -0.74 (-0.85, -0.63) | -12.7 (-15.7, -9.7) | -3.0 | -108.0 | 0.13 | 81 % | 11 % | 2.0 |
| rejection | 266 | 43 | -0.19 (-0.28, -0.10) | -7.2 (-11.0, -3.3) | +1.9 | -50.1 | 0.51 | 17 % | 49 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 206 | 28 | -0.48 (-0.58, -0.38) | -11.0 (-14.5, -7.6) | -1.6 | -99.3 | 0.23 | 53 % | 27 % | 2.1 |
| sell | 657 | 39 | -0.25 (-0.32, -0.18) | -6.5 (-9.2, -3.8) | +2.7 | -163.7 | 0.49 | 34 % | 36 % | 2.3 |

Entry options: live candle: a candle without the move against: 34; live candle: armed, not filled by the close: 36; live candle: filled: 17; live candle: lapsed unfilled: 70; live candle: re-entries armed: 87; live candle: stopped in the fill's candle: 4.
<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 75 | 19 | -0.54 (-0.77, -0.30) | -8.9 (-12.8, -5.0) | +0.6 | -40.2 | 0.34 | 80 % | 20 % | 1.0 |
| out of sample (11-26 on) | 100 | 11 | -0.67 (-0.88, -0.47) | -13.6 (-19.1, -8.0) | -3.8 | -67.2 | 0.25 | 88 % | 12 % | 1.2 |
| all | 175 | 14 | -0.61 (-0.77, -0.46) | -11.6 (-15.1, -8.0) | -1.9 | -107.5 | 0.28 | 85 % | 15 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 195 | 27 | 166 | -41.5 (-8.1), 1.1 | +191.0 (+32.8), 8.7 | 2.14 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 0, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 195; seconds from the arming to the fill: median 6; within 2 s (the owner's bad ones): 43 (22%). By seconds: 1 s: 18, 2 s: 25, 3 s: 22, 4 s: 19, 5 s: 12, 6 s: 13, 7 s: 12, 8 s: 7, 9 s: 6, 10 s: 9, 11 s: 7, 12 s: 5, 13 s: 4, 14 s: 4, 15 s: 3, 16 s: 3, 17 s: 5, 18 s: 4, 19 s: 3, 20 s: 5, 22 s: 3, 24 s: 5, 28 s: 1.

**n < 100** (in sample): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 1.45, out of sample 2.46, all 1.88.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 28 | 11 | -0.82 (-1.02, -0.62) | -14.9 (-18.6, -11.2) | -5.1 | -22.9 | 0.09 | 89 % | 11 % | 1.2 |
| Europe 08-13 | 26 | 8 | -0.86 (-1.07, -0.66) | -16.5 (-21.2, -11.9) | -6.9 | -22.5 | 0.08 | 92 % | 8 % | 1.0 |
| US 13-21 | 97 | 14 | -0.61 (-0.82, -0.41) | -10.7 (-15.9, -5.4) | -1.0 | -59.6 | 0.28 | 85 % | 15 % | 1.1 |
| late US 21-24 | 24 | 25 | -0.10 (-0.77, +0.56) | -5.9 (-19.7, +8.0) | +3.5 | -2.5 | 0.85 | 71 % | 29 % | 1.0 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 146 | 14 | -0.62 (-0.78, -0.45) | -11.8 (-15.9, -7.7) | -2.2 | -89.8 | 0.28 | 84 % | 16 % | 1.1 |
| in a range | 29 | 14 | -0.61 (-0.99, -0.23) | -10.5 (-17.3, -3.6) | -0.6 | -17.7 | 0.30 | 86 % | 14 % | 1.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 175 | 14 | -0.61 (-0.77, -0.46) | -11.6 (-15.1, -8.0) | -1.9 | -107.5 | 0.28 | 85 % | 15 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 49 | 10 | -0.75 (-0.95, -0.54) | -13.2 (-17.5, -8.8) | -3.4 | -36.7 | 0.15 | 86 % | 14 % | 1.1 |
| sell | 126 | 16 | -0.56 (-0.76, -0.36) | -10.9 (-15.6, -6.2) | -1.3 | -70.8 | 0.34 | 84 % | 16 % | 1.1 |

Entry options: bot decisions not opened (the setup alone): 5,594; live candle: a candle without the move against: 382; live candle: armed, not filled by the close: 285; live candle: filled: 195; live candle: lapsed unfilled: 667; live candle: re-entries armed: 1; live candle: setup entries armed: 861; live candle: stopped in the fill's candle: 30; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### live-candle entry (against ≥ max(0.25 x last range, 0.5 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **live-candle entry (against ≥ max(0.25 x last range, 0.5 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | **`0.5`** |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 35 | -0.33 (-0.39, -0.26) | -7.6 (-10.0, -5.1) | +1.8 | -188.9 | 0.38 | 42 % | 31 % | 2.2 |
| out of sample (11-26 on) | 288 | 38 | -0.25 (-0.36, -0.14) | -7.3 (-12.0, -2.6) | +1.7 | -72.2 | 0.50 | 33 % | 39 % | 2.2 |
| all | 863 | 36 | -0.30 (-0.36, -0.25) | -7.5 (-9.7, -5.2) | +1.8 | -261.1 | 0.42 | 39 % | 34 % | 2.2 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,912 | 626 | 1,284 | -66.8 (-11.0), 6.9 | +230.2 (+33.3), 31.9 | 1.33 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 8, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 8; seconds from the arming to the fill: median 5.5; within 2 s (the owner's bad ones): 2 (25%). By seconds: 1 s: 1, 2 s: 1, 4 s: 1, 5 s: 1, 6 s: 1, 11 s: 1, 15 s: 1, 19 s: 1.

Trade payoff (mean win / mean loss, bp): in sample 0.97, out of sample 1.00, all 0.99.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.40 (-0.51, -0.28) | -10.3 (-15.0, -5.6) | -1.0 | -76.7 | 0.30 | 41 % | 29 % | 2.2 |
| Europe 08-13 | 141 | 36 | -0.34 (-0.46, -0.22) | -9.8 (-14.3, -5.3) | -0.5 | -47.8 | 0.33 | 39 % | 35 % | 2.2 |
| US 13-21 | 379 | 38 | -0.27 (-0.36, -0.18) | -7.1 (-10.6, -3.5) | +2.2 | -101.2 | 0.47 | 37 % | 34 % | 2.2 |
| late US 21-24 | 149 | 37 | -0.24 (-0.39, -0.08) | -2.6 (-8.4, +3.2) | +6.5 | -35.3 | 0.54 | 40 % | 38 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 329 | 38 | -0.30 (-0.38, -0.22) | -8.3 (-11.5, -5.0) | +0.9 | -98.5 | 0.36 | 29 % | 42 % | 2.0 |
| in a range | 534 | 35 | -0.30 (-0.38, -0.23) | -7.0 (-10.0, -3.9) | +2.3 | -162.7 | 0.45 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.23 (-0.31, -0.15) | -5.9 (-9.4, -2.4) | +3.3 | -103.2 | 0.53 | 38 % | 32 % | 2.4 |
| continuation pullback | 146 | 13 | -0.74 (-0.85, -0.63) | -12.7 (-15.7, -9.7) | -2.9 | -107.8 | 0.13 | 81 % | 11 % | 1.9 |
| rejection | 266 | 43 | -0.19 (-0.28, -0.09) | -7.2 (-11.1, -3.3) | +1.8 | -50.0 | 0.51 | 17 % | 49 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 206 | 28 | -0.48 (-0.58, -0.38) | -11.0 (-14.5, -7.6) | -1.6 | -99.3 | 0.23 | 53 % | 27 % | 2.1 |
| sell | 657 | 39 | -0.25 (-0.31, -0.18) | -6.4 (-9.1, -3.6) | +2.8 | -161.8 | 0.49 | 34 % | 36 % | 2.2 |

Entry options: live candle: a candle without the move against: 45; live candle: armed, not filled by the close: 34; live candle: filled: 8; live candle: lapsed unfilled: 79; live candle: re-entries armed: 87; live candle: stopped in the fill's candle: 1.
<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.5 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.5 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | **`0.5`** |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 38 | 16 | -0.56 (-0.89, -0.23) | -9.8 (-15.4, -4.2) | -0.3 | -21.2 | 0.32 | 82 % | 18 % | 1.0 |
| out of sample (11-26 on) | 55 | 13 | -0.61 (-0.92, -0.31) | -13.4 (-23.6, -3.2) | -3.7 | -33.7 | 0.30 | 87 % | 13 % | 1.1 |
| all | 93 | 14 | -0.59 (-0.81, -0.37) | -11.9 (-18.3, -5.5) | -2.3 | -54.9 | 0.31 | 85 % | 15 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 98 | 14 | 83 | -42.5 (-8.9), 1.2 | +283.0 (+39.6), 10.8 | 2.29 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 0, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 98; seconds from the arming to the fill: median 8; within 2 s (the owner's bad ones): 10 (10%). By seconds: 1 s: 4, 2 s: 6, 3 s: 8, 4 s: 11, 5 s: 8, 6 s: 8, 7 s: 3, 8 s: 4, 9 s: 5, 10 s: 7, 11 s: 2, 12 s: 2, 13 s: 2, 14 s: 4, 15 s: 3, 16 s: 2, 17 s: 5, 18 s: 2, 19 s: 4, 20 s: 3, 21 s: 2, 22 s: 1, 24 s: 1, 28 s: 1.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 1.61, out of sample 2.76, all 2.29.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 17 | 6 | -0.89 (-1.11, -0.67) | -17.0 (-21.5, -12.5) | -7.0 | -15.1 | 0.06 | 94 % | 6 % | 1.1 |
| Europe 08-13 | 12 | 8 | -0.85 (-1.20, -0.50) | -17.1 (-25.6, -8.6) | -7.6 | -10.2 | 0.10 | 92 % | 8 % | 1.1 |
| US 13-21 | 48 | 15 | -0.52 (-0.88, -0.17) | -8.8 (-20.1, +2.4) | +0.8 | -25.2 | 0.39 | 85 % | 15 % | 1.0 |
| late US 21-24 | 16 | 25 | -0.28 (-0.91, +0.35) | -11.9 (-25.9, +2.1) | -2.9 | -4.4 | 0.60 | 69 % | 31 % | 1.0 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 78 | 13 | -0.64 (-0.87, -0.40) | -12.9 (-20.2, -5.6) | -3.4 | -49.7 | 0.27 | 86 % | 14 % | 1.1 |
| in a range | 15 | 20 | -0.35 (-1.05, +0.35) | -6.8 (-19.1, +5.5) | +3.2 | -5.3 | 0.57 | 80 % | 20 % | 1.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 93 | 14 | -0.59 (-0.81, -0.37) | -11.9 (-18.3, -5.5) | -2.3 | -54.9 | 0.31 | 85 % | 15 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 27 | 7 | -0.67 (-1.10, -0.23) | -10.5 (-22.6, +1.5) | -0.7 | -18.1 | 0.26 | 89 % | 11 % | 1.1 |
| sell | 66 | 17 | -0.56 (-0.82, -0.30) | -12.5 (-20.1, -4.9) | -3.0 | -36.8 | 0.34 | 83 % | 17 % | 1.0 |

Entry options: bot decisions not opened (the setup alone): 5,611; live candle: a candle without the move against: 502; live candle: armed, not filled by the close: 285; live candle: filled: 98; live candle: lapsed unfilled: 787; live candle: re-entries armed: 1; live candle: setup entries armed: 884; live candle: stopped in the fill's candle: 12; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:live-candle-entry-against-max-0-5-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### live-candle entry (against ≥ max(0.5 x last range, 0.25 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **live-candle entry (against ≥ max(0.5 x last range, 0.25 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | **`0.5`** |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 35 | -0.33 (-0.39, -0.26) | -7.6 (-10.0, -5.1) | +1.8 | -188.9 | 0.38 | 42 % | 31 % | 2.2 |
| out of sample (11-26 on) | 289 | 38 | -0.25 (-0.36, -0.14) | -7.3 (-11.9, -2.6) | +1.7 | -72.2 | 0.50 | 33 % | 39 % | 2.2 |
| all | 864 | 36 | -0.30 (-0.36, -0.25) | -7.5 (-9.7, -5.2) | +1.8 | -261.1 | 0.42 | 39 % | 34 % | 2.2 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,915 | 627 | 1,286 | -66.5 (-11.0), 6.9 | +229.5 (+33.3), 32.0 | 1.33 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 9, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 9; seconds from the arming to the fill: median 11; within 2 s (the owner's bad ones): 0 (0%). By seconds: 4 s: 1, 5 s: 2, 7 s: 1, 11 s: 1, 14 s: 1, 15 s: 1, 16 s: 1, 20 s: 1.

Trade payoff (mean win / mean loss, bp): in sample 0.97, out of sample 0.99, all 0.99.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.40 (-0.51, -0.28) | -10.3 (-15.0, -5.6) | -0.9 | -76.8 | 0.30 | 41 % | 29 % | 2.2 |
| Europe 08-13 | 141 | 36 | -0.34 (-0.46, -0.22) | -9.8 (-14.3, -5.3) | -0.5 | -47.9 | 0.33 | 39 % | 35 % | 2.2 |
| US 13-21 | 380 | 38 | -0.27 (-0.36, -0.18) | -7.0 (-10.6, -3.5) | +2.2 | -101.1 | 0.47 | 37 % | 34 % | 2.2 |
| late US 21-24 | 149 | 37 | -0.24 (-0.39, -0.08) | -2.6 (-8.4, +3.2) | +6.5 | -35.3 | 0.54 | 40 % | 38 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 330 | 38 | -0.30 (-0.38, -0.21) | -8.2 (-11.5, -5.0) | +0.9 | -98.3 | 0.36 | 28 % | 42 % | 2.0 |
| in a range | 534 | 35 | -0.30 (-0.38, -0.23) | -7.0 (-10.0, -3.9) | +2.3 | -162.8 | 0.45 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.23 (-0.31, -0.15) | -5.9 (-9.4, -2.4) | +3.3 | -103.4 | 0.53 | 38 % | 32 % | 2.4 |
| continuation pullback | 146 | 13 | -0.74 (-0.85, -0.63) | -12.7 (-15.7, -9.7) | -2.9 | -107.8 | 0.13 | 81 % | 11 % | 1.9 |
| rejection | 267 | 43 | -0.19 (-0.28, -0.09) | -7.2 (-11.1, -3.3) | +1.8 | -49.9 | 0.51 | 16 % | 49 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 207 | 28 | -0.48 (-0.58, -0.38) | -11.0 (-14.4, -7.5) | -1.6 | -99.2 | 0.23 | 53 % | 28 % | 2.1 |
| sell | 657 | 39 | -0.25 (-0.31, -0.18) | -6.4 (-9.1, -3.6) | +2.8 | -161.9 | 0.49 | 34 % | 36 % | 2.2 |

Entry options: live candle: a candle without the move against: 49; live candle: armed, not filled by the close: 29; live candle: filled: 9; live candle: lapsed unfilled: 78; live candle: re-entries armed: 87; live candle: stopped in the fill's candle: 1.
<!-- playbook-replay-single:live-candle-entry-against-max-0-5-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-5-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.5 x last range, 0.25 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.5 x last range, 0.25 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | **`0.5`** |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 27 | 19 | -0.62 (-0.94, -0.29) | -11.0 (-16.7, -5.3) | -1.8 | -16.7 | 0.24 | 81 % | 19 % | 1.1 |
| out of sample (11-26 on) | 45 | 13 | -0.64 (-0.95, -0.33) | -13.6 (-24.1, -3.2) | -3.9 | -28.9 | 0.26 | 87 % | 13 % | 1.1 |
| all | 72 | 15 | -0.63 (-0.86, -0.41) | -12.7 (-19.5, -5.8) | -3.1 | -45.6 | 0.25 | 85 % | 15 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 78 | 13 | 66 | -42.5 (-8.6), 1.4 | +174.0 (+32.8), 11.3 | 1.48 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 0, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 78; seconds from the arming to the fill: median 8; within 2 s (the owner's bad ones): 13 (17%). By seconds: 1 s: 5, 2 s: 8, 3 s: 5, 4 s: 8, 5 s: 2, 6 s: 7, 7 s: 3, 8 s: 5, 9 s: 5, 10 s: 6, 11 s: 2, 12 s: 2, 13 s: 2, 14 s: 2, 15 s: 1, 16 s: 3, 17 s: 4, 18 s: 2, 20 s: 1, 21 s: 3, 24 s: 1, 28 s: 1.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 0.98, out of sample 2.43, all 1.84.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 13 | 8 | -0.86 (-1.13, -0.58) | -16.4 (-21.5, -11.3) | -6.8 | -11.2 | 0.07 | 92 % | 8 % | 1.2 |
| Europe 08-13 | 10 | 10 | -0.89 (-1.11, -0.67) | -17.9 (-24.6, -11.1) | -8.0 | -8.9 | 0.01 | 90 % | 10 % | 1.2 |
| US 13-21 | 40 | 18 | -0.50 (-0.88, -0.13) | -8.1 (-19.5, +3.3) | +1.5 | -20.2 | 0.39 | 82 % | 18 % | 1.1 |
| late US 21-24 | 9 | 22 | -0.60 (-1.14, -0.06) | -21.7 (-38.6, -4.7) | -12.8 | -5.4 | 0.23 | 78 % | 22 % | 1.0 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 61 | 15 | -0.65 (-0.89, -0.40) | -13.4 (-21.3, -5.6) | -3.9 | -39.5 | 0.24 | 85 % | 15 % | 1.1 |
| in a range | 11 | 18 | -0.55 (-1.17, +0.07) | -8.3 (-19.3, +2.7) | +1.2 | -6.1 | 0.33 | 82 % | 18 % | 1.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 72 | 15 | -0.63 (-0.86, -0.41) | -12.7 (-19.5, -5.8) | -3.1 | -45.6 | 0.25 | 85 % | 15 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 16 | 12 | -0.54 (-1.23, +0.14) | -7.4 (-27.4, +12.6) | +2.0 | -8.7 | 0.38 | 88 % | 12 % | 1.1 |
| sell | 56 | 16 | -0.66 (-0.88, -0.44) | -14.2 (-20.9, -7.4) | -4.6 | -36.9 | 0.22 | 84 % | 16 % | 1.1 |

Entry options: bot decisions not opened (the setup alone): 5,613; live candle: a candle without the move against: 567; live candle: armed, not filled by the close: 235; live candle: filled: 78; live candle: lapsed unfilled: 802; live candle: re-entries armed: 1; live candle: setup entries armed: 879; live candle: stopped in the fill's candle: 6; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-5-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:live-candle-entry-against-max-0-5-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### live-candle entry (against ≥ max(0.5 x last range, 0.5 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **live-candle entry (against ≥ max(0.5 x last range, 0.5 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | **`0.5`** |
| adverse_vol_frac | **`0.5`** |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 35 | -0.33 (-0.39, -0.26) | -7.6 (-10.0, -5.1) | +1.8 | -188.9 | 0.38 | 42 % | 31 % | 2.2 |
| out of sample (11-26 on) | 289 | 38 | -0.25 (-0.36, -0.14) | -7.3 (-12.0, -2.6) | +1.7 | -72.1 | 0.50 | 33 % | 39 % | 2.2 |
| all | 864 | 36 | -0.30 (-0.36, -0.24) | -7.5 (-9.7, -5.2) | +1.8 | -261.0 | 0.42 | 39 % | 34 % | 2.2 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,913 | 627 | 1,284 | -66.8 (-11.0), 6.9 | +229.5 (+33.3), 32.0 | 1.33 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 7, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 7; seconds from the arming to the fill: median 5; within 2 s (the owner's bad ones): 1 (14%). By seconds: 2 s: 1, 4 s: 1, 5 s: 2, 11 s: 2, 15 s: 1.

Trade payoff (mean win / mean loss, bp): in sample 0.97, out of sample 0.99, all 0.99.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.40 (-0.51, -0.28) | -10.3 (-15.0, -5.6) | -1.0 | -76.7 | 0.30 | 41 % | 29 % | 2.2 |
| Europe 08-13 | 141 | 36 | -0.34 (-0.46, -0.22) | -9.8 (-14.3, -5.3) | -0.5 | -47.8 | 0.33 | 39 % | 35 % | 2.2 |
| US 13-21 | 380 | 38 | -0.27 (-0.36, -0.18) | -7.0 (-10.6, -3.5) | +2.2 | -101.1 | 0.47 | 37 % | 34 % | 2.2 |
| late US 21-24 | 149 | 37 | -0.24 (-0.39, -0.08) | -2.6 (-8.4, +3.2) | +6.5 | -35.3 | 0.54 | 40 % | 38 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 330 | 38 | -0.30 (-0.38, -0.21) | -8.2 (-11.5, -5.0) | +0.9 | -98.3 | 0.36 | 28 % | 42 % | 2.0 |
| in a range | 534 | 35 | -0.30 (-0.38, -0.23) | -7.0 (-10.0, -3.9) | +2.3 | -162.7 | 0.45 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.23 (-0.31, -0.15) | -5.9 (-9.4, -2.4) | +3.3 | -103.2 | 0.53 | 38 % | 32 % | 2.4 |
| continuation pullback | 146 | 13 | -0.74 (-0.85, -0.63) | -12.7 (-15.7, -9.7) | -2.9 | -107.8 | 0.13 | 81 % | 11 % | 1.9 |
| rejection | 267 | 43 | -0.19 (-0.28, -0.09) | -7.2 (-11.1, -3.3) | +1.8 | -49.9 | 0.51 | 16 % | 49 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 207 | 28 | -0.48 (-0.58, -0.38) | -11.0 (-14.4, -7.5) | -1.6 | -99.2 | 0.23 | 53 % | 28 % | 2.1 |
| sell | 657 | 39 | -0.25 (-0.31, -0.18) | -6.4 (-9.1, -3.6) | +2.8 | -161.8 | 0.49 | 34 % | 36 % | 2.2 |

Entry options: live candle: a candle without the move against: 52; live candle: armed, not filled by the close: 28; live candle: filled: 7; live candle: lapsed unfilled: 80; live candle: re-entries armed: 87; live candle: stopped in the fill's candle: 1.
<!-- playbook-replay-single:live-candle-entry-against-max-0-5-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-5-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.5 x last range, 0.5 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min) + live-candle entry (against ≥ max(0.5 x last range, 0.5 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | **`0.5`** |
| adverse_vol_frac | **`0.5`** |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 18 | 11 | -0.80 (-1.08, -0.52) | -14.5 (-20.0, -9.0) | -5.1 | -14.4 | 0.10 | 89 % | 11 % | 1.1 |
| out of sample (11-26 on) | 32 | 16 | -0.53 (-0.96, -0.10) | -12.3 (-27.0, +2.4) | -2.6 | -17.0 | 0.37 | 84 % | 16 % | 1.1 |
| all | 50 | 14 | -0.63 (-0.92, -0.34) | -13.1 (-22.7, -3.5) | -3.5 | -31.4 | 0.27 | 86 % | 14 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 53 | 7 | 46 | -42.5 (-8.9), 1.6 | +284.0 (+51.1), 11.6 | 2.09 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 0, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 53; seconds from the arming to the fill: median 9; within 2 s (the owner's bad ones): 6 (11%). By seconds: 1 s: 2, 2 s: 4, 3 s: 1, 4 s: 6, 5 s: 3, 6 s: 4, 7 s: 2, 8 s: 3, 9 s: 3, 10 s: 6, 11 s: 2, 12 s: 1, 13 s: 1, 14 s: 2, 16 s: 3, 17 s: 4, 18 s: 1, 20 s: 1, 21 s: 2, 24 s: 1, 28 s: 1.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 0.71, out of sample 2.59, all 2.28.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 9 | 0 | -1.00 (-1.00, -1.00) | -19.3 (-22.2, -16.5) | -9.3 | -9.0 | 0.00 | 100 % | 0 % | 1.2 |
| Europe 08-13 | 6 | 0 | -1.00 (-1.00, -1.00) | -20.9 (-29.1, -12.7) | -10.9 | -6.0 | 0.00 | 100 % | 0 % | 1.0 |
| US 13-21 | 26 | 19 | -0.43 (-0.94, +0.09) | -6.2 (-23.3, +10.9) | +3.4 | -11.1 | 0.48 | 81 % | 19 % | 1.0 |
| late US 21-24 | 9 | 22 | -0.60 (-1.14, -0.06) | -21.7 (-38.6, -4.7) | -12.8 | -5.4 | 0.23 | 78 % | 22 % | 1.0 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 44 | 14 | -0.65 (-0.95, -0.34) | -14.0 (-24.6, -3.4) | -4.5 | -28.5 | 0.25 | 86 % | 14 % | 1.0 |
| in a range | 6 | 17 | -0.48 (-1.51, +0.55) | -6.3 (-25.0, +12.3) | +3.7 | -2.9 | 0.43 | 83 % | 17 % | 1.2 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 50 | 14 | -0.63 (-0.92, -0.34) | -13.1 (-22.7, -3.5) | -3.5 | -31.4 | 0.27 | 86 % | 14 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 14 | 7 | -0.62 (-1.37, +0.14) | -8.3 (-31.0, +14.4) | +1.3 | -8.6 | 0.34 | 93 % | 7 % | 1.1 |
| sell | 36 | 17 | -0.63 (-0.92, -0.35) | -15.0 (-25.1, -4.9) | -5.4 | -22.8 | 0.24 | 83 % | 17 % | 1.0 |

Entry options: bot decisions not opened (the setup alone): 5,624; live candle: a candle without the move against: 606; live candle: armed, not filled by the close: 232; live candle: filled: 53; live candle: lapsed unfilled: 838; live candle: re-entries armed: 1; live candle: setup entries armed: 890; live candle: stopped in the fill's candle: 3; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min-live-candle-entry-against-max-0-5-x-last-range-0-5-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-0-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 0 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 50 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 0 points, 30 min) + live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | **`0.0`** |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | `False` |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 75 | 13 | -0.61 (-0.85, -0.37) | -8.4 (-11.9, -4.8) | +1.3 | -45.6 | 0.29 | 85 % | 15 % | 1.0 |
| out of sample (11-26 on) | 101 | 9 | -0.71 (-0.91, -0.51) | -12.4 (-17.8, -7.0) | -2.5 | -71.9 | 0.22 | 91 % | 9 % | 1.1 |
| all | 176 | 11 | -0.67 (-0.82, -0.51) | -10.7 (-14.1, -7.2) | -0.9 | -117.6 | 0.25 | 89 % | 11 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 193 | 21 | 171 | -28.0 (-4.8), 0.6 | +282.0 (+43.0), 8.4 | 2.92 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 0, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 193; seconds from the arming to the fill: median 6; within 2 s (the owner's bad ones): 41 (21%). By seconds: 1 s: 18, 2 s: 23, 3 s: 22, 4 s: 19, 5 s: 13, 6 s: 13, 7 s: 12, 8 s: 7, 9 s: 6, 10 s: 9, 11 s: 7, 12 s: 5, 13 s: 3, 14 s: 4, 15 s: 3, 16 s: 3, 17 s: 5, 18 s: 4, 19 s: 3, 20 s: 5, 22 s: 3, 24 s: 5, 28 s: 1.

**n < 100** (in sample): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 1.97, out of sample 3.17, all 2.54.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 29 | 3 | -0.95 (-1.06, -0.85) | -14.5 (-16.4, -12.6) | -4.5 | -27.6 | 0.02 | 97 % | 3 % | 1.2 |
| Europe 08-13 | 26 | 4 | -0.94 (-1.10, -0.78) | -15.4 (-19.4, -11.3) | -5.5 | -24.3 | 0.04 | 96 % | 4 % | 1.0 |
| US 13-21 | 97 | 12 | -0.64 (-0.85, -0.44) | -9.7 (-14.8, -4.6) | +0.0 | -62.5 | 0.27 | 88 % | 12 % | 1.1 |
| late US 21-24 | 24 | 21 | -0.13 (-0.83, +0.56) | -4.8 (-18.4, +8.8) | +4.8 | -3.2 | 0.83 | 75 % | 25 % | 1.0 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 146 | 11 | -0.67 (-0.84, -0.50) | -11.1 (-15.0, -7.1) | -1.3 | -97.5 | 0.25 | 88 % | 12 % | 1.1 |
| in a range | 30 | 10 | -0.67 (-1.04, -0.30) | -8.8 (-15.0, -2.6) | +1.2 | -20.1 | 0.26 | 90 % | 10 % | 1.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 176 | 11 | -0.67 (-0.82, -0.51) | -10.7 (-14.1, -7.2) | -0.9 | -117.6 | 0.25 | 89 % | 11 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 51 | 6 | -0.84 (-1.02, -0.65) | -11.7 (-15.5, -7.9) | -1.7 | -42.6 | 0.10 | 92 % | 8 % | 1.1 |
| sell | 125 | 13 | -0.60 (-0.80, -0.40) | -10.3 (-14.9, -5.6) | -0.5 | -75.0 | 0.32 | 87 % | 13 % | 1.1 |

Entry options: bot decisions not opened (the setup alone): 5,603; live candle: a candle without the move against: 384; live candle: armed, not filled by the close: 288; live candle: filled: 193; live candle: lapsed unfilled: 672; live candle: re-entries armed: 1; live candle: setup entries armed: 864; live candle: stopped in the fill's candle: 52; setup: armed: 850; setup: slice refused (C2 or the constitution): 231.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-50-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-0-points-30-min-live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle-breakout-at-market-250-000-usd:2026-10-07:2026-12-19:start -->
### live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle, breakout at market ≥ 250,000 USD), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **live-candle entry (against ≥ max(0.25 x last range, 0.25 x median range), 1 candle, breakout at market ≥ 250,000 USD)**

| option | value |
|---|---|
| gate | `True` |
| continuation | `True` |
| ranks | `(1, 2, 3)` |
| rules | `(<Rule.CLOSE_INSIDE: 'close inside'>, <Rule.REJECTION: 'rejection'>, <Rule.PULLBACK: 'continuation pullback'>)` |
| sides | `('buy', 'sell')` |
| collateral_usd | `22979.0` |
| im_rate | `0.0309` |
| walls_max_age | `1:30:00` |
| maker_fee | `0.0` |
| taker_fee | `0.0005` |
| tick | `0.5` |
| optimistic | `False` |
| exits | `per_slice` |
| quiet_size | `True` |
| pullback | `False` |
| beyond_range | `True` |
| averages_pullbacks | `True` |
| reentries | `v3.31` |
| min_stop_bp | `None` |
| negative_gamma_buys | `off` |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |
| time_stop_all | `None` |
| entry_filter | `False` |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |
| entry_model | **`live_candle`** |
| adverse_frac | `0.25` |
| adverse_vol_frac | `0.25` |
| arm_candles | `1` |
| live_candle_breakout_market | **`True`** |
| breakout_min_net_usd | `250000.0` |
| live_candle_all | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 35 | -0.33 (-0.40, -0.26) | -7.6 (-10.0, -5.2) | +1.8 | -189.7 | 0.38 | 42 % | 31 % | 2.2 |
| out of sample (11-26 on) | 288 | 38 | -0.26 (-0.36, -0.15) | -7.6 (-12.1, -3.0) | +1.4 | -73.8 | 0.49 | 33 % | 39 % | 2.2 |
| all | 863 | 36 | -0.31 (-0.36, -0.25) | -7.6 (-9.8, -5.4) | +1.7 | -263.5 | 0.41 | 39 % | 34 % | 2.2 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,922 | 626 | 1,293 | -66.0 (-10.8), 6.7 | +230.2 (+33.3), 31.9 | 1.34 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 18, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Live-candle fills: 17; seconds from the arming to the fill: median 8; within 2 s (the owner's bad ones): 2 (12%). By seconds: 1 s: 2, 4 s: 2, 5 s: 1, 6 s: 1, 7 s: 1, 8 s: 3, 10 s: 1, 11 s: 1, 14 s: 1, 15 s: 1, 16 s: 1, 19 s: 1, 20 s: 1.

Trade payoff (mean win / mean loss, bp): in sample 0.96, out of sample 0.98, all 0.98.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 194 | 30 | -0.40 (-0.51, -0.28) | -10.2 (-14.9, -5.5) | -0.9 | -76.8 | 0.30 | 41 % | 29 % | 2.2 |
| Europe 08-13 | 141 | 36 | -0.34 (-0.46, -0.22) | -9.9 (-14.3, -5.4) | -0.6 | -48.1 | 0.33 | 39 % | 35 % | 2.2 |
| US 13-21 | 379 | 38 | -0.27 (-0.36, -0.18) | -7.3 (-10.7, -3.9) | +1.9 | -102.8 | 0.46 | 37 % | 34 % | 2.2 |
| late US 21-24 | 149 | 37 | -0.24 (-0.39, -0.09) | -2.7 (-8.5, +3.0) | +6.4 | -35.8 | 0.53 | 40 % | 38 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 329 | 38 | -0.30 (-0.38, -0.22) | -8.2 (-11.5, -5.0) | +0.9 | -98.5 | 0.36 | 29 % | 42 % | 2.0 |
| in a range | 534 | 35 | -0.31 (-0.38, -0.23) | -7.2 (-10.2, -4.2) | +2.1 | -165.0 | 0.44 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.23 (-0.31, -0.15) | -6.2 (-9.6, -2.7) | +3.1 | -104.9 | 0.53 | 38 % | 32 % | 2.4 |
| continuation pullback | 146 | 13 | -0.74 (-0.85, -0.63) | -12.8 (-15.8, -9.9) | -3.1 | -108.5 | 0.12 | 81 % | 11 % | 2.0 |
| rejection | 266 | 43 | -0.19 (-0.28, -0.10) | -7.2 (-11.0, -3.3) | +1.9 | -50.1 | 0.51 | 17 % | 49 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 206 | 28 | -0.48 (-0.59, -0.38) | -11.1 (-14.5, -7.7) | -1.7 | -99.8 | 0.23 | 53 % | 27 % | 2.2 |
| sell | 657 | 39 | -0.25 (-0.32, -0.18) | -6.5 (-9.2, -3.8) | +2.7 | -163.7 | 0.49 | 34 % | 36 % | 2.3 |

Entry options: live candle: a candle without the move against: 34; live candle: armed, not filled by the close: 36; live candle: breakout entered at market: 1; live candle: filled: 18; live candle: lapsed unfilled: 69; live candle: re-entries armed: 87; live candle: stopped in the fill's candle: 4.
<!-- playbook-replay-single:live-candle-entry-against-max-0-25-x-last-range-0-25-x-median-range-1-candle-breakout-at-market-250-000-usd:2026-10-07:2026-12-19:end -->
