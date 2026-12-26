# Entry filter: do the owner's entry conditions pick the bot's good trades?

**Status (26/12, 07:05 BRT): only the baseline ran.** The code, the tests and the feature checks
are done. The six study runs did not run: from 23:41 BRT the testnet bot had trades open
(5994176, 5994182), the price sat in a wall range (Call 2 / Put 1, 49,401-49,599), and from about
01:55 BRT the 1-minute load stayed above 8 (it reached 18, 48, then 100+; the top processes were
Chrome and the Docker VM, not this study). The run rules say to wait at most 3 hours, so the
runner stopped at 07:01 BRT. **No result in this file says anything about the filter or the
setup yet.** The commands are below; each run takes about 80 s on a quiet machine.

## Why

Every exit and stop variant we tested left the bot's entries at about +1 bp gross and -8 bp net
per trade (`owner-variants.md`, `time-stop-all.md`, `weak-vs-strong-walls.md`). The owner's
manual trade of 24/12 (+246 USD net, payoff 4.85) won on its entries. The winners at 11:33-11:42
BRT had a 5 m close **+86 to +116 bp above the session VWAP** (the trend), **below the EMA 9**
(-14 to -42 bp, the pullback), a **30 s RSI 14 dip to 30-38**, a buy-stop above a 30 s candle's
high, and **+170 K to +250 K USD** of net aggressive buying. The morning's losers came from the
same place with no trend.

## What was built (each option off by default; the defaults reproduce today's output)

- `research/entry_features.py`, shared by both rules:
  - **trend** = (5 m close - session VWAP) / VWAP in bp, signed for the side;
  - **pullback** = the 5 m close beyond the EMA 9 against the trend (`--pullback-sma20`: the
    SMA 20 too);
  - **30 s RSI 14** (Wilder);
  - **the flow gate's net USD** in the bot's meter scale.

  Only closed candles are used. There is no trend for the 5 m candles that start 00:00-00:55 UTC
  (the VWAP-reset hour). A NaN never passes.
- **`--entry-filter`** (`--trend-min-bp`, `--filter-min-net-usd`): a bot decision opens its trade
  only when, at its 5 m close, three things hold: the trend is at least the minimum in its
  direction, the pullback holds, and the net flow is at least the minimum. Otherwise the decision
  is recorded as not opened.
- **`--trend-pullback-setup`** / **`--only-trend-pullback`** (`--rsi30-max 40`,
  `--setup-min-net-usd 150000`, `--min-stop-points 40`, `--arm-minutes 30`):
  - **Arm:** a 5 m close with the trend and the pullback arms that side.
  - **Entry:** after a 30 s RSI close at or below 40 (a sell: at or above 60), once the gate is go
    with at least the minimum net, a stop entry 1 tick above the last closed 30 s candle's high.
    It is moved at each close and cancelled when a condition fails.
  - **Stop:** 1 tick below that candle's low, at least 40 points away.
  - **Slices:** each fill spends the dip, so the next slice needs a new one. Up to 5 slices,
    with C2's cap counting every slice to its own stop.
  - **Exits:** the bot's exit ladder. The range of the first fill (if any) is the trade's own
    range. `--runner-to-next-range` works as before.
  - **End:** a stop or an exit ends the build. A failed 5 m trend, or 30 minutes, disarms it.
  - **Location:** it fires anywhere, and `location` records "in a range" or "between ranges".
- The report block adds:
  - an **n < 100** flag;
  - the trade payoff;
  - splits by **session** and **location** (and by rule and side);
  - the tallies (decisions filtered by reason, setups armed);
  - the in-sample and out-of-sample figures in the sidecar.

## Checks of the features against the journal (24/12, every manual event)

The live 30 s candles of 22-24/12 were copied read-only from the `adl-btc_data` volume and
replayed through the same `Series` and `Features5m` the replay uses. They were compared with the
`context` of every `"event":"manual"` line in the journal (79 distinct 5 m / 30 s minute pairs):

| feature | max abs diff | median abs diff |
|---|---|---|
| 5 m close | 0.000 | 0.000 |
| 5 m EMA 9 | 0.005 | 0.002 |
| 5 m SMA 20 | 0.005 | 0.000 |
| session VWAP | 0.005 | 0.002 |
| trend (bp) | 0.001 | 0.000 |
| 30 s RSI 14 | 0.005 | 0.003 |

The features are the journal's to the journal's rounding. At the winners' minutes the code gives
trend +86.4 bp (5 m close 14:35 UTC) and +109.5 bp (14:40), as the owner reported.

**The flow.** The replay's gate reads each closed 30 s bar as one row at its close. The bot's
meter reads one row per second, so for the same volume the meter reads 0.553 of the replay
(`LIVE_FLOW_FACTOR` at a 15 s half-life). Both rules compare the meter-scale net with the
threshold, so 150 K means what it meant to the owner. To check this, the meter was rebuilt from
24/12's raw trades (the `flow/raw` messages):
- the rebuilt meter matches the journal's `net_volume` at its 224 readings (correlation 0.986,
  median ratio 1.01);
- at 2,640 30 s closes, the replay's net regressed on the meter gives a slope of 0.518 against
  the 0.553 assumed, but with a **correlation of only 0.57**: inside a bar the timing is lost.

So the threshold's scale is right, but a single reading is noisy. That makes the flow gate the
weakest of the four features in the replay.

## Runs still to do (in this order, each a block below with its JSON sidecar)

```
CLI=".venv/bin/python -m agentic_daytrade_lab.research.cli playbook-replay --single \
     --first 2026-10-07 --last 2026-12-19 --report docs/research/entry-filter.md"
$CLI                                                                    # baseline (done)
$CLI --entry-filter --trend-min-bp 50 --filter-min-net-usd 100000
$CLI --entry-filter --trend-min-bp 50 --filter-min-net-usd 150000
$CLI --entry-filter --trend-min-bp 80 --filter-min-net-usd 100000
$CLI --entry-filter --trend-min-bp 80 --filter-min-net-usd 150000
$CLI --only-trend-pullback --trend-min-bp 50 --setup-min-net-usd 150000
$CLI --only-trend-pullback --trend-min-bp 80 --setup-min-net-usd 150000
$CLI <the best of those, by in-sample E [bp] with n >= 100> --runner-to-next-range
```

Before each one: the 1-minute load must be below 8 and `scripts/deploy.sh guard` must exit 0;
run under `nice -n 19`, one at a time.

## Main table (in sample to 11-25, out of sample from 11-26)

| run | IS n | IS E [bp] (95 % CI) | IS gross bp | OOS n | OOS E [bp] (95 % CI) | OOS gross bp | payoff (all) | win % (all) |
|---|---|---|---|---|---|---|---|---|
| baseline | 573 | -7.7 (-10.1, -5.3) | +1.7 | 287 | -8.4 (-12.7, -4.2) | +0.6 | 0.95 | 35 |
| entry filter (4 runs) | not run | | | | | | | |
| trend pullback setup alone (2 runs) | not run | | | | | | | |
| best + runner to the next range | not run | | | | | | | |

The baseline reproduces the earlier one exactly (`owner-variants.md`: 573 / -7.7 bp / +1.7 bp
gross in sample). Its slices against the owner's:

| | stopped: median | winners: median | payoff (slices) |
|---|---|---|---|
| the owner, 24/12 | -53.5 points (-11 bp), 0.8 min | +149 points (+31 bp), 5.6 min | 4.85 |
| the bot | -60.5 points (-10.0 bp), 6.0 min | +231 points (+33.5 bp), 31.5 min | 1.39 |

The stops are the same size and the winners are no smaller. The bot's problem is how many slices
are stopped (1,350 of 1,978) and how slowly (6 minutes against 0.8). That is an entry problem,
which is the hypothesis this study tests.

Two things in the baseline's splits matter for reading the runs:
- The **US session** (13-21 UTC) is the least bad (-7.6 bp, +1.7 gross). The owner's winners
  were in it.
- **Continuation pullbacks** are the worst rule (-12.9 bp, 82 % at -1 R). These are trades
  taken against a trend, which is exactly what a trend filter should remove.

## Verdict

**ITERATE (no verdict on the edge yet).** Only the baseline ran, so nothing here shows whether
the owner's conditions pick the bot's good trades or make a setup of their own. Neither the
filter nor the setup can be REJECTED or promoted. The tools are ready and checked: the features
are the journal's to 0.005 and the threshold's scale is set. The next step is the six runs (about
10 minutes on a quiet night).

Expect the filter's n to fall far below 100. The owner's three conditions together held on a few
minutes of one day, and the baseline has 860 trades in 74 days. A filter run with fewer than 100
trades in sample is a hypothesis, not a result.

What would make the hypothesis wrong:
- the filtered trades' E [bp] CI still includes the baseline's -8 bp;
- the setup's gross bp is not clearly above the ~+1 bp that every variant so far has given
  (anything under the ~9 bp of round-trip costs is a REJECT);
- the in-sample gain disappears out of sample;
- the gain comes only from fewer trades in the US session, not from the trend and pullback.

A further risk: the replay's flow reading correlates only 0.57 with the meter. A flow threshold
that "works" in the replay may be selecting noise.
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

<!-- playbook-replay-single:entry-filter-trend-50-bp-pullback-beyond-ema-9-net-100-000-usd:2026-10-07:2026-12-19:start -->
### entry filter (trend ≥ 50 bp, pullback beyond EMA 9, net ≥ 100,000 USD), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **entry filter (trend ≥ 50 bp, pullback beyond EMA 9, net ≥ 100,000 USD)**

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
| entry_filter | **`True`** |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 10 | 50 | -0.27 (-0.70, +0.16) | -10.6 (-34.7, +13.5) | -0.9 | -2.7 | 0.38 | 40 % | 40 % | 2.4 |
| out of sample (11-26 on) | 13 | 54 | +0.01 (-0.59, +0.61) | +20.4 (-15.9, +56.7) | +28.8 | +0.1 | 1.03 | 31 % | 54 % | 2.8 |
| all | 23 | 52 | -0.11 (-0.50, +0.27) | +6.9 (-16.5, +30.4) | +15.9 | -2.6 | 0.75 | 35 % | 48 % | 2.7 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 61 | 29 | 39 | -23.5 (-3.9), 5.5 | +239.0 (+36.9), 35.0 | 2.27 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 1, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 0.46, out of sample 2.42, all 1.35.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 3 | 33 | -0.48 (-1.50, +0.53) | -4.5 (-29.9, +20.9) | +5.0 | -1.4 | 0.28 | 67 % | 33 % | 2.7 |
| Europe 08-13 | 4 | 50 | -0.38 (-1.08, +0.32) | -33.5 (-85.7, +18.8) | -24.3 | -1.5 | 0.24 | 50 % | 50 % | 3.2 |
| US 13-21 | 10 | 50 | -0.19 (-0.82, +0.45) | +11.1 (-31.4, +53.5) | +20.2 | -1.9 | 0.61 | 30 % | 30 % | 2.6 |
| late US 21-24 | 6 | 67 | +0.38 (-0.40, +1.15) | +32.6 (-2.6, +67.8) | +41.0 | +2.3 | 2.66 | 17 % | 83 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 9 | 44 | -0.01 (-0.76, +0.75) | +13.0 (-40.8, +66.9) | +21.6 | -0.1 | 0.99 | 22 % | 56 % | 1.9 |
| in a range | 14 | 57 | -0.18 (-0.60, +0.25) | +3.0 (-16.3, +22.2) | +12.2 | -2.5 | 0.59 | 43 % | 43 % | 3.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 12 | 67 | -0.04 (-0.49, +0.41) | +6.3 (-15.6, +28.3) | +15.5 | -0.5 | 0.87 | 33 % | 50 % | 3.2 |
| continuation pullback | 4 | 25 | -0.20 (-1.77, +1.37) | +28.0 (-82.3, +138.3) | +36.8 | -0.8 | 0.74 | 75 % | 25 % | 2.0 |
| rejection | 7 | 43 | -0.18 (-0.83, +0.47) | -4.2 (-41.5, +33.2) | +4.8 | -1.3 | 0.59 | 14 % | 57 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 5 | 60 | -0.22 (-0.88, +0.44) | +4.3 (-17.0, +25.7) | +13.2 | -1.1 | 0.45 | 40 % | 60 % | 3.0 |
| sell | 18 | 50 | -0.08 (-0.54, +0.38) | +7.6 (-22.0, +37.3) | +16.6 | -1.5 | 0.82 | 33 % | 44 % | 2.6 |

Entry options: filter: flow too weak (or unknown): 330; filter: kept: 23; filter: no pullback: 895; filter: trend too weak (or the VWAP-reset hour): 4,322.
<!-- playbook-replay-single:entry-filter-trend-50-bp-pullback-beyond-ema-9-net-100-000-usd:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:entry-filter-trend-50-bp-pullback-beyond-ema-9-net-150-000-usd:2026-10-07:2026-12-19:start -->
### entry filter (trend ≥ 50 bp, pullback beyond EMA 9, net ≥ 150,000 USD), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **entry filter (trend ≥ 50 bp, pullback beyond EMA 9, net ≥ 150,000 USD)**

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
| entry_filter | **`True`** |
| trend_min_bp | `50.0` |
| pullback_sma20 | `False` |
| filter_min_net_usd | **`150000.0`** |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 6 | 50 | -0.23 (-0.77, +0.31) | -16.6 (-53.5, +20.4) | -6.9 | -1.4 | 0.39 | 33 % | 50 % | 2.0 |
| out of sample (11-26 on) | 6 | 33 | -0.07 (-1.23, +1.09) | +28.8 (-47.9, +105.5) | +37.5 | -0.4 | 0.90 | 50 % | 33 % | 2.7 |
| all | 12 | 42 | -0.15 (-0.76, +0.46) | +6.1 (-36.6, +48.9) | +15.3 | -1.8 | 0.71 | 42 % | 42 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 28 | 8 | 18 | -41.2 (-7.6), 4.8 | +439.0 (+82.4), 36.5 | 4.64 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 1, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 0.32, out of sample 5.14, all 1.80.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 1 | 0 | -1.00 (-, -) | -12.8 (-, -) | -2.8 | -1.0 | 0.00 | 100 % | 0 % | 1.0 |
| Europe 08-13 | 2 | 0 | -1.00 (-1.00, -1.00) | -78.8 (-101.9, -55.7) | -68.9 | -2.0 | 0.00 | 100 % | 0 % | 3.0 |
| US 13-21 | 5 | 40 | -0.14 (-1.35, +1.07) | +23.6 (-62.0, +109.2) | +32.6 | -0.7 | 0.76 | 40 % | 20 % | 2.4 |
| late US 21-24 | 4 | 75 | +0.47 (-0.21, +1.16) | +31.5 (-10.1, +73.1) | +40.4 | +1.9 | 7.26 | 0 % | 100 % | 2.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 6 | 33 | -0.14 (-1.14, +0.86) | +6.7 (-72.3, +85.7) | +15.8 | -0.8 | 0.74 | 33 % | 50 % | 1.7 |
| in a range | 6 | 50 | -0.16 (-0.97, +0.65) | +5.6 (-36.8, +47.9) | +14.8 | -1.0 | 0.68 | 50 % | 33 % | 3.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 5 | 60 | +0.01 (-0.89, +0.91) | +9.2 (-41.9, +60.4) | +18.3 | +0.0 | 1.02 | 40 % | 40 % | 3.4 |
| continuation pullback | 3 | 33 | +0.07 (-2.03, +2.16) | +44.6 (-104.5, +193.6) | +52.9 | +0.2 | 1.10 | 67 % | 33 % | 1.3 |
| rejection | 4 | 25 | -0.51 (-1.06, +0.04) | -26.6 (-69.2, +16.0) | -16.6 | -2.1 | 0.08 | 25 % | 50 % | 1.8 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 2 | 50 | -0.15 (-1.81, +1.51) | +13.8 (-38.3, +65.9) | +22.8 | -0.3 | 0.69 | 50 % | 50 % | 2.0 |
| sell | 10 | 40 | -0.15 (-0.85, +0.55) | +4.6 (-46.5, +55.7) | +13.8 | -1.5 | 0.71 | 40 % | 40 % | 2.4 |

Entry options: filter: flow too weak (or unknown): 357; filter: kept: 12; filter: no pullback: 913; filter: trend too weak (or the VWAP-reset hour): 4,331.
<!-- playbook-replay-single:entry-filter-trend-50-bp-pullback-beyond-ema-9-net-150-000-usd:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:entry-filter-trend-80-bp-pullback-beyond-ema-9-net-100-000-usd:2026-10-07:2026-12-19:start -->
### entry filter (trend ≥ 80 bp, pullback beyond EMA 9, net ≥ 100,000 USD), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **entry filter (trend ≥ 80 bp, pullback beyond EMA 9, net ≥ 100,000 USD)**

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
| entry_filter | **`True`** |
| trend_min_bp | **`80.0`** |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 5 | 20 | -0.53 (-1.19, +0.13) | -21.1 (-63.0, +20.8) | -11.5 | -2.7 | 0.21 | 60 % | 40 % | 1.8 |
| out of sample (11-26 on) | 6 | 67 | -0.02 (-0.75, +0.70) | +3.9 (-34.5, +42.4) | +12.1 | -0.1 | 0.93 | 33 % | 67 % | 3.5 |
| all | 11 | 45 | -0.26 (-0.75, +0.24) | -7.4 (-35.4, +20.5) | +1.4 | -2.8 | 0.48 | 45 % | 55 % | 2.7 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 30 | 10 | 22 | -26.8 (-4.4), 6.5 | +207.2 (+43.9), 55.0 | 2.23 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 1, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 1.11, out of sample 0.64, all 0.77.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Europe 08-13 | 3 | 33 | -0.59 (-1.39, +0.21) | -49.2 (-108.8, +10.5) | -40.0 | -1.8 | 0.11 | 67 % | 33 % | 2.7 |
| US 13-21 | 4 | 50 | -0.45 (-1.08, +0.18) | -9.3 (-30.9, +12.4) | -0.1 | -1.8 | 0.11 | 50 % | 50 % | 3.0 |
| late US 21-24 | 4 | 50 | +0.19 (-0.88, +1.26) | +25.6 (-17.2, +68.5) | +33.9 | +0.8 | 1.55 | 25 % | 75 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 4 | 50 | +0.09 (-0.92, +1.09) | -1.7 (-70.9, +67.4) | +6.4 | +0.3 | 1.27 | 25 % | 75 % | 2.0 |
| in a range | 7 | 43 | -0.45 (-0.99, +0.09) | -10.7 (-36.5, +15.0) | -1.5 | -3.2 | 0.22 | 57 % | 43 % | 3.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 7 | 43 | -0.45 (-0.99, +0.09) | -10.7 (-36.5, +15.0) | -1.5 | -3.2 | 0.22 | 57 % | 43 % | 3.1 |
| rejection | 4 | 50 | +0.09 (-0.92, +1.09) | -1.7 (-70.9, +67.4) | +6.4 | +0.3 | 1.27 | 25 % | 75 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 3 | 100 | +0.30 (-0.09, +0.69) | +18.7 (-3.8, +41.2) | +26.9 | +0.9 | ∞ | 0 % | 100 % | 3.3 |
| sell | 8 | 25 | -0.46 (-1.08, +0.15) | -17.3 (-53.1, +18.6) | -8.2 | -3.7 | 0.31 | 62 % | 38 % | 2.5 |

Entry options: filter: flow too weak (or unknown): 169; filter: kept: 11; filter: no pullback: 560; filter: trend too weak (or the VWAP-reset hour): 4,864.
<!-- playbook-replay-single:entry-filter-trend-80-bp-pullback-beyond-ema-9-net-100-000-usd:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:entry-filter-trend-80-bp-pullback-beyond-ema-9-net-150-000-usd:2026-10-07:2026-12-19:start -->
### entry filter (trend ≥ 80 bp, pullback beyond EMA 9, net ≥ 150,000 USD), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **entry filter (trend ≥ 80 bp, pullback beyond EMA 9, net ≥ 150,000 USD)**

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
| entry_filter | **`True`** |
| trend_min_bp | **`80.0`** |
| pullback_sma20 | `False` |
| filter_min_net_usd | **`150000.0`** |
| trend_pullback_setup | `False` |
| only_trend_pullback | `False` |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 3 | 33 | -0.20 (-1.17, +0.76) | -19.3 (-94.3, +55.7) | -10.0 | -0.6 | 0.53 | 33 % | 67 % | 2.0 |
| out of sample (11-26 on) | 2 | 0 | -1.00 (-1.00, -1.00) | -41.7 (-91.3, +8.0) | -31.7 | -2.0 | 0.00 | 100 % | 0 % | 4.5 |
| all | 5 | 20 | -0.52 (-1.17, +0.13) | -28.2 (-73.5, +17.0) | -18.7 | -2.6 | 0.21 | 60 % | 40 % | 3.0 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 15 | 1 | 13 | -76.5 (-12.8), 7.0 | +772.0 (+128.5), 229.0 | 3.62 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 1, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

**n < 100** (in sample, out of sample, all): too few trades to read an edge; the CI says how little is known.

Trade payoff (mean win / mean loss, bp): in sample 0.82, out of sample nan, all 0.89.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Europe 08-13 | 2 | 0 | -1.00 (-1.00, -1.00) | -78.8 (-101.9, -55.7) | -68.9 | -2.0 | 0.00 | 100 % | 0 % | 3.0 |
| US 13-21 | 1 | 0 | -1.00 (-, -) | -16.4 (-, -) | -6.4 | -1.0 | 0.00 | 100 % | 0 % | 4.0 |
| late US 21-24 | 2 | 50 | +0.19 (-0.78, +1.17) | +16.4 (-30.5, +63.3) | +25.4 | +0.4 | 2.28 | 0 % | 100 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 2 | 0 | -0.65 (-1.33, +0.03) | -49.1 (-130.5, +32.3) | -39.1 | -1.3 | 0.00 | 50 % | 50 % | 1.5 |
| in a range | 3 | 33 | -0.44 (-1.54, +0.67) | -14.3 (-75.1, +46.4) | -5.0 | -1.3 | 0.35 | 67 % | 33 % | 4.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 3 | 33 | -0.44 (-1.54, +0.67) | -14.3 (-75.1, +46.4) | -5.0 | -1.3 | 0.35 | 67 % | 33 % | 4.0 |
| rejection | 2 | 0 | -0.65 (-1.33, +0.03) | -49.1 (-130.5, +32.3) | -39.1 | -1.3 | 0.00 | 50 % | 50 % | 1.5 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 1 | 100 | +0.69 (-, -) | +40.4 (-, -) | +48.3 | +0.7 | ∞ | 0 % | 100 % | 3.0 |
| sell | 4 | 0 | -0.83 (-1.17, -0.48) | -45.4 (-84.5, -6.2) | -35.4 | -3.3 | 0.00 | 75 % | 25 % | 3.0 |

Entry options: filter: flow too weak (or unknown): 180; filter: kept: 5; filter: no pullback: 567; filter: trend too weak (or the VWAP-reset hour): 4,873.
<!-- playbook-replay-single:entry-filter-trend-80-bp-pullback-beyond-ema-9-net-150-000-usd:2026-10-07:2026-12-19:end -->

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

<!-- playbook-replay-single:trend-pullback-setup-alone-trend-80-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min:2026-10-07:2026-12-19:start -->
### trend pullback setup alone (trend ≥ 80 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **trend pullback setup alone (trend ≥ 80 bp, pullback beyond EMA 9, RSI 30 s ≤ 40, net ≥ 150,000 USD, stop ≥ 40 points, 30 min)**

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
| trend_min_bp | **`80.0`** |
| pullback_sma20 | `False` |
| filter_min_net_usd | `100000.0` |
| trend_pullback_setup | **`True`** |
| only_trend_pullback | **`True`** |
| rsi30_max | `40.0` |
| setup_min_net_usd | `150000.0` |
| min_stop_points | `40.0` |
| arm_minutes | `30` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 118 | 20 | -0.40 (-0.63, -0.16) | -8.2 (-13.0, -3.5) | +1.0 | -46.6 | 0.48 | 74 % | 25 % | 1.1 |
| out of sample (11-26 on) | 166 | 21 | -0.36 (-0.58, -0.14) | -12.5 (-18.9, -6.1) | -3.2 | -59.7 | 0.53 | 76 % | 23 % | 1.2 |
| all | 284 | 21 | -0.37 (-0.54, -0.21) | -10.7 (-14.9, -6.5) | -1.5 | -106.4 | 0.51 | 75 % | 24 % | 1.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 322 | 68 | 245 | -72.0 (-12.3), 2.0 | +236.0 (+42.8), 10.0 | 1.96 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 8, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 1.81, out of sample 1.78, all 1.79.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 32 | 22 | -0.35 (-0.88, +0.18) | -8.0 (-18.3, +2.3) | +1.2 | -11.2 | 0.54 | 75 % | 25 % | 1.2 |
| Europe 08-13 | 35 | 29 | -0.09 (-0.72, +0.55) | +2.0 (-14.1, +18.1) | +11.0 | -3.0 | 0.88 | 69 % | 31 % | 1.2 |
| US 13-21 | 171 | 18 | -0.51 (-0.67, -0.35) | -16.6 (-21.2, -12.0) | -7.2 | -87.1 | 0.36 | 78 % | 22 % | 1.1 |
| late US 21-24 | 46 | 26 | -0.11 (-0.62, +0.40) | -0.4 (-13.0, +12.3) | +8.7 | -5.1 | 0.84 | 70 % | 28 % | 1.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 216 | 21 | -0.42 (-0.58, -0.26) | -12.1 (-16.9, -7.3) | -2.8 | -90.7 | 0.44 | 74 % | 25 % | 1.1 |
| in a range | 68 | 21 | -0.23 (-0.67, +0.21) | -6.4 (-15.2, +2.5) | +2.8 | -15.7 | 0.71 | 78 % | 21 % | 1.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trend pullback | 284 | 21 | -0.37 (-0.54, -0.21) | -10.7 (-14.9, -6.5) | -1.5 | -106.4 | 0.51 | 75 % | 24 % | 1.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 92 | 24 | -0.24 (-0.54, +0.06) | -5.2 (-13.2, +2.9) | +3.8 | -21.8 | 0.67 | 68 % | 29 % | 1.1 |
| sell | 192 | 19 | -0.44 (-0.63, -0.25) | -13.4 (-18.3, -8.5) | -4.0 | -84.6 | 0.44 | 78 % | 22 % | 1.1 |

Entry options: bot decisions not opened (the setup alone): 5,538; setup: armed: 572; setup: slice refused (C2 or the constitution): 192.
<!-- playbook-replay-single:trend-pullback-setup-alone-trend-80-bp-pullback-beyond-ema-9-rsi-30-s-40-net-150-000-usd-stop-40-points-30-min:2026-10-07:2026-12-19:end -->
