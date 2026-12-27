# The first exit with a maker fee or one slice's fees (the owner, 2026-12-26)

> "Run the replay with the maker exit. These fees are killing the trades." (26/12)
>
> "Too risky to leave the first exit for the target range. The exits at EMA 9 and SMA 20 are
> there to lock a gain and pull the stop to break-even. We must keep the intermediate exits, at
> least one between the ranges." (26/12, 20:15 BRT)
>
> "On low-volatility days the walls are 500 USD apart; too short, maybe better not to trade on
> such days." (26/12)

**The bot is unchanged.** All of this is replay options. The defaults are §6 as written, and a
test checks that they replay exactly as before. The baseline below matches the earlier
baseline sidecar to the last digit.

## The rule and the variants

§6 (`trading/exits.py`, `pays_fees`): the first exit closes one slice, and that slice must gain
the **whole trade's** taker fees on both sides, counting the exit as taker. With n slices one
slice needs about n × 0.1 %. Trade 5994416 (26/12): 2 slices at 49,127.5 needed ≥ 49,226, so
the SMA 20 at 49,216.8 was dropped; the price then reached 49,232.5. Each variant below takes
that SMA 20 (`tests/test_research_maker_exit_fees.py`).

| | `--single` options | what the first exit must gain | 2 slices at 40,000 need |
|---|---|---|---|
| baseline | (none) | every slice entered, taker in and out | 40,080.1 (~0.20 %) |
| A | `--exit-fee maker` | every slice's taker entry; the exit at the maker fee (0 %) | 40,040.0 (~0.10 %) |
| B | `--fee-scope slice` | its own slice's round trip, taker | 40,040.0 (~0.10 %) |
| C | A + B | its own slice's taker entry | 40,020.0 (~0.05 %) |
| D | C + `--first-exit-averages --first-exit-min-profit 0.0005` | its own slice's taker entry + 0.05 %, and the first exit is the nearest fee-paying EMA 9 or SMA 20 (a nearer VWAP or swing is skipped; with none, the ladder as in C) | 40,040.0 (~0.10 %), for any n |

The other exit rules hold in every variant: no exit inside the entry range (#246), X1-X3 only
on the target side of the close (#262), one exit per slice, a single slice aims at X4, the last
exit at X5. The break-even after the first exit is unchanged; it covers the taker fee on both
sides plus 0.05 %.

**The replay's fill and fee accounting, checked: it already charged each fill as it fills.**
Nothing was changed there. A resting exit (a reduce-only limit at X1-X5) fills one tick through
its level at its limit, as maker (0 %). Entries are stop orders (taker, 0.05 %). Stops, the
X5 30-second exit, the runner's exit, close-alls, time stops and a limit placed on the wrong
side of the market (before #262's guard) are taker at the bar's close or trigger less a tick.
A test now checks this fill by fill. So the switches change *which* exits rest and where; the
fees charged are the same per fill as before.

## Results, 2026-10-07 → 2026-12-19 (backtest, net of costs; run 26/12 22:00-22:30 BRT)

One trade at a time, C3-C5 out of the way, the default entry model (`closed_bar`). In sample
is up to 11-25; out of sample is from 11-26. Net bp a trade, 95 % CI:

| run | n | all: net bp (95 % CI) | in sample | out of sample | buy: n, net bp (CI) | sell: n, net bp (CI) | win % | payoff (trade) | first exit filled, median distance | ≥ 1 exit before the target range | giveback (≥ +1 R, ended ≤ 0) | fees / gross P&L |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 860 | −8.0 (−10.1, −5.8) | −7.7 | −8.4 (−12.7, −4.2) | 206, −11.3 (−14.6, −8.0) | 654, −6.9 (−9.5, −4.3) | 35 | 0.95 | 33 %, +34.0 bp | 26 % | 18 of 109 (17 %) | 9.3 bp vs +1.3 gross (498 %) |
| A maker exit | 954 | −8.0 (−9.8, −6.1) | −8.0 | −7.9 (−11.5, −4.3) | 218, −11.6 (−14.6, −8.6) | 736, −6.9 (−9.0, −4.7) | 36 | 0.83 | 40 %, +27.1 bp | 34 % | 15 of 100 (15 %) | 9.1 vs +1.2 (641 %) |
| B slice scope | 962 | −8.1 (−9.9, −6.3) | −8.0 | −8.2 (−11.8, −4.5) | 220, −11.7 (−14.7, −8.8) | 742, −7.0 (−9.1, −4.8) | 36 | 0.82 | 41 %, +26.2 bp | 35 % | 13 of 94 (14 %) | 9.1 vs +1.1 (676 %) |
| C both | 999 | −7.8 (−9.6, −6.1) | −7.9 | −7.7 (−11.2, −4.1) | 228, −11.4 (−14.1, −8.6) | 771, −6.8 (−8.9, −4.7) | 36 | 0.83 | 44 %, +22.0 bp | 38 % | 13 of 89 (15 %) | 9.0 vs +1.2 (674 %) |
| D average + 0.05 % | 961 | −8.0 (−9.8, −6.2) | −7.9 | −8.2 (−11.8, −4.5) | 220, −11.7 (−14.7, −8.8) | 741, −6.9 (−9.0, −4.7) | 36 | 0.83 | 41 %, +26.4 bp | 34 % | 13 of 95 (14 %) | 9.1 vs +1.1 (655 %) |
| baseline, gap ≥ 84 bp | 334 | −7.6 (−11.5, −3.8) | −5.6 | −9.4 (−15.3, −3.6) | 58, −11.4 (−17.1, −5.6) | 276, −6.8 (−11.4, −2.3) | 35 | 1.07 | 37 %, +38.2 bp | 34 % | 8 of 48 (17 %) | 9.1 vs +1.5 (517 %) |
| D, gap ≥ 84 bp | 360 | −7.3 (−10.7, −3.9) | −5.5 | −9.0 (−14.3, −3.6) | 61, −12.2 (−17.4, −7.1) | 299, −6.3 (−10.3, −2.3) | 38 | 0.93 | 42 %, +29.9 bp | 39 % | 6 of 44 (14 %) | 9.0 vs +1.7 (390 %) |

Notes on the measures:
- The first exit's distance is from the entry of the slice it closed.
- "Before the target range" counts a filled exit at X1-X4 (not X5, not the runner).
- The giveback compares the trade's best P&L while open (realized + the open slices at each
  30 s bar's favourable extreme, in R) with how it ended.
- Fees and gross are a trade's mean, in bp of its entry notional.
- Each run's own block below has the win rate by sample, R, PF and the slice figures.

### What the variants do

- **They do what they should at the first exit.** The first exit fills more often (33 % → 40-44 %)
  and nearer (median +34 → +22-27 bp). More trades keep an exit before the target range
  (26 % → 34-38 %), and slightly fewer give back a +1 R trade (17 % → 14-15 %).
- **The net does not move.** Every variant's mean is within 0.3 bp of the baseline's −8.0, and
  its CI overlaps it almost entirely. Out of sample: baseline −8.4, A −7.9, B −8.2, C −7.7,
  D −8.2. That is noise, not an edge.
- **Why the net does not move.** An earlier first exit takes a smaller gain (the trade payoff
  falls from 0.95 to 0.82-0.83). It also ends the build sooner, so the replay opens more trades
  (860 → 954-999). Each new trade pays a taker entry, and most end on a taker stop (the win rate is about 36 %).
- **D ≈ B.** The nearest fee-paying target is usually EMA 9 or SMA 20 anyway, so D's
  restriction rarely binds. Its extra 0.05 % puts it back at about B's threshold.

### "These fees are killing the trades": which fees

- They are, but **not the first exit's fee test**. A trade grosses about +1.1-1.7 bp and pays
  about 9 bp in fees, every run alike.
- The resting exits were already free (maker). The fees are the **taker entries** (5 bp of the
  notional, every slice) and the **taker stops**. Stops are about 1,350-1,550 fills per run
  against 260-430 maker exits.
- Making the exit test cheaper cannot recover them. Only a maker entry, fewer stop-outs, or a
  larger gain per trade can. See `docs/research/maker-orders.md` (#189) for the entry side.

### The gap between the wall ranges, and DVOL (every run's block has both splits)

- **A short gap is not worse.** Gap = the entry range's far edge to the next wall range's near
  edge, at the decision. In-sample quartile edges: 22 / 41 / 84 bp. The smallest quartile
  (< 22 bp, about 100 USD at 49 K) is the *least bad*: baseline −4.2 bp (−8.6, +0.1), D −4.7.
  Q2-Q4 sit at −8 to −10 bp.
- The owner's "500 USD apart" (about 100 bp at 49 K) is likely strike to strike; the gap
  here is edge to edge, so it is shorter than the strike spacing.
- **By fixed bands:** < 50 bp −7.4, 50-100 bp −9.3, > 100 bp −7.7 (baseline).
- **The out-of-sample half had no gap under 22 bp at all:** the walls were further apart from
  11-26.
- **The gap filter fails out of sample.** X came from the in-sample half: of the quartile edges,
  "keep gap ≥ 84 bp" had the best in-sample net (−6.4 bp against −7.7 for all in-sample
  trades). Replayed with that filter:
  - in sample, −5.6 (baseline filtered) and −5.5 (D filtered);
  - out of sample, −9.4 and −9.0, *worse* than the unfiltered −8.4 and −8.2, on about 40 % of
    the trades.
- **DVOL (C1's bands at 00:00):** low (≤ 45) −7.1 bp, n 474; mid −8.1, n 293; high (> 70)
  −11.8, n 93 (baseline; D alike). Low-volatility days are not the problem; high-volatility
  days are the worst, on few trades.

## Verdict

- **Do not change §6's first-exit fee test on this evidence.** Neither the maker exit (A), the
  slice's own fees (B), both (C), nor the owner's D moves the net per trade: −8.0 bp baseline,
  −7.8 to −8.1 for the variants. Out of sample the range is −7.7 to −8.4. Every CI overlaps.
- **D does what the owner wants it to do:** more trades lock an intermediate exit (26 % → 34 %)
  and fewer give back a +1 R trade (17 % → 14 %). It is not worse.
  - If the owner wants it for risk reasons, D is a defensible tier-2 change.
  - C is the cheapest form of it: the same effect, no extra parameter.
  - Either is the owner's decision (`docs/product/`), not an edge the replay shows.
- **The gap filter (< 84 bp, no trade) is rejected.** It improved the in-sample half and made
  the out-of-sample half worse. Short gaps and low DVOL are not where the losses are.
- **The fees that matter are the taker entries and stops** (about 9 bp a trade against a gross
  of about +1 bp). The useful next study is on the entry and stop side, not the exit test.

All of it is one 74-day sample, with one trade at a time and C3-C5 out of the way. The
backtest's fills inside a 30 s bar assume the worse order (see `playbook-replay.md`).

Reproduce (one at a time, `nice -n 19`, the guard quiet):

```sh
adl-research playbook-replay --single [--exit-fee maker] [--fee-scope slice] \
    [--first-exit-averages --first-exit-min-profit 0.0005] [--min-gap-bp 84] \
    --first 2026-10-07 --last 2026-12-19 --report docs/research/maker-exit-fees.md
```

## The runs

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
| exit_fee | `taker` |
| fee_scope | `trade` |
| first_exit_min_profit | `0.0` |
| first_exit_averages | `False` |
| min_gap_bp | `None` |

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

First exit filled in 286 of 860 trades (33%), median +34.0 bp from its slice's entry. Fees 0.31735 BTC on a gross +0.06375 BTC (498% of the gross P&L; 9.3 bp a trade). Exit fills: 263 maker (resting limits, no fee), 268 taker (at market); stops 1350, close-alls 97. At least one exit before the target range: 222 trades (26%). Giveback: 18 of the 109 trades that were +1 R or more ended <= 0 (17%).

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 140 | 34 | -0.28 (-0.40, -0.16) | -4.2 (-8.6, +0.1) | +5.5 | -39.4 | 0.41 | 38 % | 24 % | 2.3 |
| Q2: 22-41 bp | 156 | 36 | -0.37 (-0.48, -0.26) | -10.2 (-14.5, -5.9) | -0.8 | -57.3 | 0.30 | 42 % | 31 % | 2.4 |
| Q3: 41-84 bp | 233 | 39 | -0.32 (-0.42, -0.22) | -8.4 (-12.2, -4.6) | +0.8 | -74.5 | 0.38 | 38 % | 39 % | 2.3 |
| Q4: >= 84 bp | 324 | 33 | -0.30 (-0.40, -0.20) | -8.2 (-12.3, -4.2) | +0.9 | -98.2 | 0.44 | 37 % | 35 % | 2.3 |

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-41 bp | 13 | 54 | -0.19 (-0.61, +0.23) | -3.7 (-23.1, +15.8) | +5.7 | -2.5 | 0.56 | 38 % | 31 % | 2.8 |
| Q3: 41-84 bp | 94 | 48 | -0.21 (-0.36, -0.06) | -6.5 (-12.8, -0.2) | +2.5 | -19.7 | 0.49 | 23 % | 47 % | 2.3 |
| Q4: >= 84 bp | 179 | 32 | -0.31 (-0.45, -0.17) | -9.8 (-15.5, -4.0) | -0.7 | -55.1 | 0.43 | 36 % | 36 % | 2.3 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 427 | 34 | -0.36 (-0.43, -0.28) | -8.9 (-11.8, -6.1) | +0.4 | -152.7 | 0.34 | 43 % | 33 % | 2.3 |
| gap >= 41 bp | 284 | 34 | -0.34 (-0.44, -0.25) | -8.0 (-11.6, -4.3) | +1.3 | -97.9 | 0.38 | 43 % | 34 % | 2.3 |
| gap >= 84 bp | 145 | 35 | -0.30 (-0.44, -0.15) | -6.4 (-11.9, -0.8) | +2.9 | -43.1 | 0.44 | 39 % | 34 % | 2.3 |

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

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 206 | 35 | -0.37 (-0.47, -0.26) | -9.3 (-13.7, -5.0) | -0.1 | -75.7 | 0.33 | 39 % | 34 % | 2.4 |
| < 50 bp | 410 | 36 | -0.32 (-0.39, -0.25) | -7.4 (-10.1, -4.7) | +2.0 | -130.5 | 0.37 | 40 % | 30 % | 2.3 |
| > 100 bp | 237 | 34 | -0.27 (-0.39, -0.14) | -7.7 (-12.6, -2.9) | +1.3 | -63.2 | 0.48 | 35 % | 38 % | 2.2 |
| no next range | 7 | 14 | -0.34 (-1.63, +0.95) | -6.5 (-24.5, +11.6) | +3.2 | -2.4 | 0.60 | 86 % | 14 % | 1.6 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 93 | 33 | -0.26 (-0.47, -0.05) | -11.8 (-20.2, -3.4) | -2.7 | -23.9 | 0.51 | 37 % | 38 % | 2.3 |
| low (<= 45) | 474 | 34 | -0.33 (-0.41, -0.26) | -7.1 (-9.8, -4.5) | +2.3 | -157.9 | 0.38 | 43 % | 28 % | 2.3 |
| mid (45-70) | 293 | 38 | -0.31 (-0.39, -0.22) | -8.1 (-11.8, -4.5) | +1.0 | -90.0 | 0.38 | 32 % | 40 % | 2.3 |
<!-- playbook-replay-single:baseline:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit:2026-10-07:2026-12-19:start -->
### first exit pays fees with a maker exit, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **first exit pays fees with a maker exit**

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
| exit_fee | **`maker`** |
| fee_scope | `trade` |
| first_exit_min_profit | `0.0` |
| first_exit_averages | `False` |
| min_gap_bp | `None` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 633 | 35 | -0.34 (-0.40, -0.29) | -8.0 (-10.0, -5.9) | +1.2 | -217.7 | 0.32 | 41 % | 38 % | 2.3 |
| out of sample (11-26 on) | 321 | 40 | -0.27 (-0.36, -0.19) | -7.9 (-11.5, -4.3) | +1.0 | -87.1 | 0.41 | 31 % | 45 % | 2.2 |
| all | 954 | 36 | -0.32 (-0.37, -0.27) | -8.0 (-9.8, -6.1) | +1.2 | -304.8 | 0.35 | 37 % | 40 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,164 | 763 | 1,500 | -52.5 (-7.8), 6.2 | +169.5 (+24.8), 23.5 | 1.08 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 81, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 386 of 954 trades (40%), median +27.1 bp from its slice's entry. Fees 0.34079 BTC on a gross +0.05319 BTC (641% of the gross P&L; 9.1 bp a trade). Exit fills: 365 maker (resting limits, no fee), 218 taker (at market); stops 1500, close-alls 81. At least one exit before the target range: 325 trades (34%). Giveback: 15 of the 100 trades that were +1 R or more ended <= 0 (15%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 151 | 34 | -0.30 (-0.41, -0.19) | -4.6 (-8.6, -0.6) | +4.9 | -45.2 | 0.37 | 39 % | 34 % | 2.3 |
| Q2: 22-42 bp | 174 | 36 | -0.35 (-0.45, -0.26) | -9.7 (-13.5, -6.0) | -0.6 | -61.6 | 0.28 | 40 % | 39 % | 2.4 |
| Q3: 42-84 bp | 264 | 40 | -0.34 (-0.42, -0.26) | -8.8 (-11.8, -5.9) | +0.1 | -90.3 | 0.28 | 36 % | 46 % | 2.3 |
| Q4: >= 84 bp | 358 | 36 | -0.29 (-0.38, -0.21) | -7.9 (-11.4, -4.3) | +1.1 | -105.3 | 0.41 | 35 % | 40 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 13 | 54 | -0.20 (-0.61, +0.22) | -4.0 (-23.2, +15.2) | +5.2 | -2.6 | 0.54 | 38 % | 38 % | 2.8 |
| Q3: 42-84 bp | 114 | 47 | -0.24 (-0.35, -0.12) | -6.7 (-11.6, -1.9) | +2.1 | -27.0 | 0.38 | 24 % | 53 % | 2.2 |
| Q4: >= 84 bp | 193 | 35 | -0.29 (-0.42, -0.17) | -8.8 (-13.9, -3.7) | +0.1 | -56.5 | 0.42 | 34 % | 41 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 476 | 35 | -0.36 (-0.42, -0.30) | -9.1 (-11.5, -6.7) | +0.0 | -171.2 | 0.30 | 41 % | 39 % | 2.3 |
| gap >= 42 bp | 315 | 36 | -0.36 (-0.44, -0.27) | -8.5 (-11.6, -5.5) | +0.6 | -112.1 | 0.31 | 41 % | 40 % | 2.3 |
| gap >= 84 bp | 165 | 38 | -0.30 (-0.42, -0.17) | -6.8 (-11.5, -2.1) | +2.3 | -48.8 | 0.40 | 37 % | 39 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.84, out of sample 0.80, all 0.83.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 225 | 33 | -0.39 (-0.48, -0.30) | -10.0 (-13.4, -6.6) | -0.8 | -88.1 | 0.25 | 38 % | 37 % | 2.2 |
| Europe 08-13 | 154 | 34 | -0.36 (-0.46, -0.26) | -10.3 (-14.3, -6.2) | -1.2 | -55.5 | 0.26 | 39 % | 40 % | 2.3 |
| US 13-21 | 410 | 38 | -0.30 (-0.37, -0.23) | -8.0 (-10.8, -5.1) | +1.1 | -122.5 | 0.38 | 36 % | 41 % | 2.3 |
| late US 21-24 | 165 | 39 | -0.23 (-0.37, -0.10) | -2.9 (-7.8, +2.0) | +6.1 | -38.7 | 0.51 | 38 % | 44 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 369 | 37 | -0.29 (-0.36, -0.22) | -8.4 (-11.2, -5.7) | +0.6 | -108.2 | 0.33 | 27 % | 47 % | 2.1 |
| in a range | 585 | 36 | -0.34 (-0.40, -0.27) | -7.7 (-10.1, -5.3) | +1.5 | -196.6 | 0.36 | 44 % | 36 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 502 | 40 | -0.27 (-0.34, -0.20) | -6.8 (-9.5, -4.0) | +2.3 | -135.1 | 0.43 | 38 % | 40 % | 2.5 |
| continuation pullback | 148 | 12 | -0.76 (-0.86, -0.66) | -13.0 (-15.6, -10.4) | -3.2 | -112.7 | 0.10 | 82 % | 12 % | 2.1 |
| rejection | 304 | 42 | -0.19 (-0.26, -0.11) | -7.4 (-10.7, -4.2) | +1.4 | -57.0 | 0.46 | 15 % | 54 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 218 | 28 | -0.49 (-0.58, -0.40) | -11.6 (-14.6, -8.6) | -2.3 | -106.9 | 0.19 | 51 % | 31 % | 2.2 |
| sell | 736 | 39 | -0.27 (-0.32, -0.21) | -6.9 (-9.0, -4.7) | +2.2 | -197.9 | 0.41 | 33 % | 43 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 233 | 37 | -0.36 (-0.44, -0.27) | -9.9 (-13.4, -6.3) | -0.9 | -83.4 | 0.28 | 35 % | 42 % | 2.3 |
| < 50 bp | 458 | 36 | -0.33 (-0.40, -0.27) | -7.6 (-9.8, -5.3) | +1.7 | -152.3 | 0.31 | 39 % | 40 % | 2.3 |
| > 100 bp | 256 | 37 | -0.26 (-0.37, -0.15) | -7.0 (-11.2, -2.7) | +2.0 | -66.7 | 0.47 | 35 % | 42 % | 2.2 |
| no next range | 7 | 14 | -0.34 (-1.63, +0.95) | -6.5 (-24.5, +11.6) | +3.2 | -2.4 | 0.60 | 86 % | 14 % | 1.6 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 99 | 33 | -0.30 (-0.47, -0.13) | -11.8 (-19.0, -4.5) | -2.8 | -29.6 | 0.41 | 37 % | 40 % | 2.2 |
| low (<= 45) | 521 | 35 | -0.34 (-0.40, -0.28) | -7.4 (-9.7, -5.2) | +1.8 | -177.2 | 0.33 | 42 % | 36 % | 2.3 |
| mid (45-70) | 334 | 40 | -0.29 (-0.37, -0.22) | -7.6 (-10.7, -4.5) | +1.3 | -98.0 | 0.36 | 31 % | 47 % | 2.2 |
<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:first-exit-pays-its-slice-s-fees:2026-10-07:2026-12-19:start -->
### first exit pays its slice's fees, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **first exit pays its slice's fees**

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
| exit_fee | `taker` |
| fee_scope | **`slice`** |
| first_exit_min_profit | `0.0` |
| first_exit_averages | `False` |
| min_gap_bp | `None` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 643 | 35 | -0.34 (-0.40, -0.29) | -8.0 (-10.0, -6.0) | +1.2 | -220.5 | 0.31 | 39 % | 40 % | 2.3 |
| out of sample (11-26 on) | 319 | 39 | -0.28 (-0.36, -0.19) | -8.2 (-11.8, -4.5) | +0.8 | -88.1 | 0.41 | 31 % | 45 % | 2.2 |
| all | 962 | 36 | -0.32 (-0.37, -0.27) | -8.1 (-9.9, -6.3) | +1.1 | -308.6 | 0.34 | 36 % | 41 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,177 | 781 | 1,516 | -48.5 (-7.2), 6.5 | +155.5 (+22.5), 24.5 | 1.05 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 80, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 397 of 962 trades (41%), median +26.2 bp from its slice's entry. Fees 0.34079 BTC on a gross +0.05038 BTC (676% of the gross P&L; 9.1 bp a trade). Exit fills: 375 maker (resting limits, no fee), 205 taker (at market); stops 1516, close-alls 81. At least one exit before the target range: 332 trades (35%). Giveback: 13 of the 94 trades that were +1 R or more ended <= 0 (14%).

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 159 | 34 | -0.31 (-0.41, -0.20) | -4.7 (-8.5, -1.0) | +4.7 | -48.6 | 0.34 | 37 % | 38 % | 2.2 |
| Q2: 22-41 bp | 170 | 35 | -0.35 (-0.45, -0.25) | -9.9 (-13.7, -6.1) | -0.7 | -59.9 | 0.29 | 39 % | 39 % | 2.3 |
| Q3: 41-84 bp | 269 | 40 | -0.34 (-0.42, -0.26) | -9.1 (-12.0, -6.1) | -0.1 | -91.9 | 0.28 | 36 % | 46 % | 2.3 |
| Q4: >= 84 bp | 357 | 36 | -0.30 (-0.38, -0.21) | -7.9 (-11.4, -4.4) | +1.1 | -105.8 | 0.41 | 35 % | 40 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-41 bp | 13 | 54 | -0.20 (-0.61, +0.22) | -4.0 (-23.2, +15.2) | +5.2 | -2.6 | 0.54 | 38 % | 38 % | 2.8 |
| Q3: 41-84 bp | 114 | 47 | -0.24 (-0.35, -0.13) | -6.8 (-11.6, -2.0) | +2.0 | -27.2 | 0.38 | 24 % | 53 % | 2.2 |
| Q4: >= 84 bp | 191 | 34 | -0.30 (-0.42, -0.18) | -9.2 (-14.4, -4.0) | -0.3 | -57.3 | 0.42 | 34 % | 41 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 478 | 35 | -0.36 (-0.42, -0.29) | -9.1 (-11.5, -6.8) | +0.0 | -170.5 | 0.29 | 40 % | 40 % | 2.3 |
| gap >= 41 bp | 321 | 36 | -0.35 (-0.43, -0.27) | -8.5 (-11.5, -5.5) | +0.6 | -113.1 | 0.31 | 40 % | 41 % | 2.3 |
| gap >= 84 bp | 166 | 39 | -0.29 (-0.41, -0.17) | -6.5 (-11.1, -1.9) | +2.6 | -48.4 | 0.40 | 36 % | 40 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.82, out of sample 0.81, all 0.82.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 228 | 33 | -0.40 (-0.49, -0.31) | -9.9 (-13.2, -6.7) | -0.7 | -90.7 | 0.23 | 37 % | 38 % | 2.2 |
| Europe 08-13 | 154 | 36 | -0.34 (-0.44, -0.23) | -9.5 (-13.6, -5.4) | -0.4 | -51.6 | 0.30 | 37 % | 43 % | 2.2 |
| US 13-21 | 413 | 38 | -0.31 (-0.38, -0.24) | -8.5 (-11.3, -5.7) | +0.6 | -126.5 | 0.37 | 36 % | 41 % | 2.3 |
| late US 21-24 | 167 | 38 | -0.24 (-0.37, -0.11) | -3.2 (-8.0, +1.7) | +5.9 | -39.8 | 0.49 | 37 % | 44 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 371 | 36 | -0.30 (-0.37, -0.23) | -8.9 (-11.6, -6.2) | +0.2 | -112.1 | 0.31 | 26 % | 47 % | 2.1 |
| in a range | 591 | 37 | -0.33 (-0.40, -0.27) | -7.6 (-9.9, -5.2) | +1.6 | -196.5 | 0.36 | 43 % | 38 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 508 | 41 | -0.27 (-0.33, -0.20) | -6.7 (-9.4, -4.0) | +2.4 | -135.1 | 0.43 | 37 % | 42 % | 2.4 |
| continuation pullback | 147 | 12 | -0.76 (-0.86, -0.66) | -13.0 (-15.6, -10.4) | -3.2 | -111.7 | 0.10 | 82 % | 12 % | 2.0 |
| rejection | 307 | 41 | -0.20 (-0.28, -0.13) | -8.0 (-11.2, -4.8) | +0.9 | -61.8 | 0.43 | 15 % | 54 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 220 | 28 | -0.49 (-0.58, -0.40) | -11.7 (-14.7, -8.8) | -2.4 | -107.4 | 0.18 | 49 % | 34 % | 2.2 |
| sell | 742 | 39 | -0.27 (-0.33, -0.22) | -7.0 (-9.1, -4.8) | +2.1 | -201.2 | 0.40 | 33 % | 44 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 233 | 36 | -0.36 (-0.44, -0.28) | -9.9 (-13.5, -6.4) | -0.9 | -83.7 | 0.27 | 35 % | 42 % | 2.3 |
| < 50 bp | 467 | 36 | -0.33 (-0.39, -0.27) | -7.6 (-9.8, -5.4) | +1.7 | -155.3 | 0.31 | 38 % | 41 % | 2.3 |
| > 100 bp | 255 | 37 | -0.26 (-0.37, -0.16) | -7.3 (-11.5, -3.0) | +1.7 | -67.2 | 0.46 | 34 % | 42 % | 2.2 |
| no next range | 7 | 14 | -0.34 (-1.63, +0.95) | -6.5 (-24.5, +11.6) | +3.2 | -2.4 | 0.60 | 86 % | 14 % | 1.6 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 99 | 33 | -0.30 (-0.47, -0.13) | -11.8 (-19.0, -4.5) | -2.8 | -29.6 | 0.41 | 37 % | 40 % | 2.2 |
| low (<= 45) | 530 | 35 | -0.34 (-0.40, -0.28) | -7.5 (-9.7, -5.3) | +1.8 | -180.5 | 0.32 | 40 % | 38 % | 2.3 |
| mid (45-70) | 333 | 39 | -0.30 (-0.37, -0.22) | -7.8 (-10.9, -4.7) | +1.1 | -98.5 | 0.35 | 30 % | 47 % | 2.2 |
<!-- playbook-replay-single:first-exit-pays-its-slice-s-fees:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees:2026-10-07:2026-12-19:start -->
### first exit pays fees with a maker exit + first exit pays its slice's fees, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **first exit pays fees with a maker exit + first exit pays its slice's fees**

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
| exit_fee | **`maker`** |
| fee_scope | **`slice`** |
| first_exit_min_profit | `0.0` |
| first_exit_averages | `False` |
| min_gap_bp | `None` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 674 | 34 | -0.34 (-0.39, -0.29) | -7.9 (-9.8, -6.0) | +1.2 | -228.9 | 0.30 | 38 % | 43 % | 2.3 |
| out of sample (11-26 on) | 325 | 40 | -0.27 (-0.35, -0.18) | -7.7 (-11.2, -4.1) | +1.2 | -86.4 | 0.41 | 30 % | 47 % | 2.2 |
| all | 999 | 36 | -0.32 (-0.36, -0.27) | -7.8 (-9.6, -6.1) | +1.2 | -315.3 | 0.33 | 36 % | 44 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,255 | 843 | 1,549 | -48.0 (-7.0), 6.5 | +137.5 (+19.8), 20.5 | 0.97 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 78, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 441 of 999 trades (44%), median +22.0 bp from its slice's entry. Fees 0.34741 BTC on a gross +0.05157 BTC (674% of the gross P&L; 9.0 bp a trade). Exit fills: 429 maker (resting limits, no fee), 198 taker (at market); stops 1549, close-alls 79. At least one exit before the target range: 383 trades (38%). Giveback: 13 of the 89 trades that were +1 R or more ended <= 0 (15%).

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 163 | 33 | -0.30 (-0.40, -0.20) | -4.6 (-8.3, -1.0) | +4.7 | -49.1 | 0.34 | 36 % | 41 % | 2.3 |
| Q2: 22-41 bp | 182 | 34 | -0.35 (-0.44, -0.26) | -9.6 (-13.0, -6.1) | -0.5 | -64.1 | 0.25 | 38 % | 43 % | 2.3 |
| Q3: 41-84 bp | 277 | 39 | -0.33 (-0.41, -0.26) | -8.8 (-11.6, -6.0) | +0.1 | -92.4 | 0.27 | 34 % | 49 % | 2.3 |
| Q4: >= 84 bp | 370 | 35 | -0.29 (-0.37, -0.21) | -7.7 (-11.1, -4.4) | +1.2 | -107.3 | 0.40 | 34 % | 43 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-41 bp | 13 | 54 | -0.20 (-0.61, +0.22) | -4.0 (-23.2, +15.2) | +5.2 | -2.6 | 0.54 | 38 % | 38 % | 2.8 |
| Q3: 41-84 bp | 117 | 48 | -0.22 (-0.33, -0.11) | -6.1 (-10.7, -1.5) | +2.6 | -26.0 | 0.38 | 23 % | 56 % | 2.3 |
| Q4: >= 84 bp | 194 | 35 | -0.29 (-0.41, -0.17) | -8.8 (-13.9, -3.7) | +0.1 | -56.8 | 0.42 | 34 % | 43 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 505 | 34 | -0.35 (-0.41, -0.29) | -9.0 (-11.2, -6.8) | -0.0 | -178.4 | 0.28 | 38 % | 43 % | 2.3 |
| gap >= 41 bp | 336 | 35 | -0.35 (-0.42, -0.27) | -8.5 (-11.4, -5.7) | +0.5 | -116.8 | 0.30 | 38 % | 43 % | 2.3 |
| gap >= 84 bp | 176 | 36 | -0.29 (-0.40, -0.17) | -6.5 (-10.9, -2.2) | +2.4 | -50.5 | 0.39 | 35 % | 43 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.84, out of sample 0.80, all 0.83.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 236 | 32 | -0.40 (-0.48, -0.31) | -10.1 (-13.2, -6.9) | -0.9 | -93.4 | 0.22 | 36 % | 40 % | 2.3 |
| Europe 08-13 | 160 | 34 | -0.34 (-0.44, -0.25) | -9.9 (-13.7, -6.1) | -0.9 | -54.9 | 0.26 | 36 % | 46 % | 2.2 |
| US 13-21 | 426 | 38 | -0.29 (-0.36, -0.22) | -7.7 (-10.4, -5.0) | +1.3 | -123.2 | 0.37 | 35 % | 45 % | 2.3 |
| late US 21-24 | 177 | 36 | -0.25 (-0.37, -0.12) | -3.3 (-7.9, +1.3) | +5.6 | -43.8 | 0.47 | 36 % | 47 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 386 | 36 | -0.28 (-0.34, -0.21) | -7.9 (-10.5, -5.3) | +1.0 | -107.6 | 0.32 | 25 % | 52 % | 2.0 |
| in a range | 613 | 35 | -0.34 (-0.40, -0.28) | -7.8 (-10.1, -5.5) | +1.3 | -207.7 | 0.34 | 42 % | 39 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 530 | 39 | -0.28 (-0.34, -0.21) | -7.0 (-9.6, -4.4) | +2.0 | -146.1 | 0.40 | 36 % | 44 % | 2.4 |
| continuation pullback | 147 | 12 | -0.76 (-0.87, -0.66) | -13.2 (-15.7, -10.6) | -3.4 | -112.2 | 0.10 | 82 % | 12 % | 2.0 |
| rejection | 322 | 41 | -0.18 (-0.25, -0.11) | -6.8 (-9.8, -3.8) | +1.9 | -57.0 | 0.46 | 14 % | 59 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 228 | 28 | -0.48 (-0.57, -0.40) | -11.4 (-14.1, -8.6) | -2.1 | -110.5 | 0.17 | 49 % | 36 % | 2.2 |
| sell | 771 | 38 | -0.27 (-0.32, -0.21) | -6.8 (-8.9, -4.7) | +2.2 | -204.8 | 0.40 | 32 % | 47 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 248 | 36 | -0.33 (-0.41, -0.26) | -9.1 (-12.5, -5.8) | -0.3 | -83.0 | 0.28 | 33 % | 46 % | 2.3 |
| < 50 bp | 485 | 35 | -0.33 (-0.39, -0.27) | -7.5 (-9.6, -5.4) | +1.7 | -160.8 | 0.29 | 37 % | 44 % | 2.3 |
| > 100 bp | 259 | 36 | -0.27 (-0.37, -0.16) | -7.3 (-11.5, -3.1) | +1.6 | -69.1 | 0.45 | 34 % | 43 % | 2.2 |
| no next range | 7 | 14 | -0.34 (-1.63, +0.95) | -6.5 (-24.5, +11.6) | +3.2 | -2.4 | 0.60 | 86 % | 14 % | 1.6 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 100 | 33 | -0.30 (-0.46, -0.14) | -11.6 (-18.7, -4.5) | -2.7 | -30.0 | 0.40 | 37 % | 41 % | 2.2 |
| low (<= 45) | 561 | 34 | -0.34 (-0.40, -0.28) | -7.4 (-9.5, -5.3) | +1.8 | -188.7 | 0.31 | 39 % | 42 % | 2.3 |
| mid (45-70) | 338 | 40 | -0.29 (-0.36, -0.21) | -7.5 (-10.5, -4.5) | +1.3 | -96.5 | 0.36 | 30 % | 49 % | 2.2 |
<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees-first-exit-gains-0-05-beyond-its-fees-first-exit-at-ema-9-or-sma-20:2026-10-07:2026-12-19:start -->
### first exit pays fees with a maker exit + first exit pays its slice's fees + first exit gains 0.05% beyond its fees + first exit at EMA 9 or SMA 20, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **first exit pays fees with a maker exit + first exit pays its slice's fees + first exit gains 0.05% beyond its fees + first exit at EMA 9 or SMA 20**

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
| exit_fee | **`maker`** |
| fee_scope | **`slice`** |
| first_exit_min_profit | **`0.0005`** |
| first_exit_averages | **`True`** |
| min_gap_bp | `None` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 643 | 35 | -0.34 (-0.40, -0.28) | -7.9 (-9.9, -5.9) | +1.3 | -218.5 | 0.32 | 39 % | 40 % | 2.3 |
| out of sample (11-26 on) | 318 | 39 | -0.28 (-0.36, -0.19) | -8.2 (-11.8, -4.5) | +0.8 | -87.8 | 0.41 | 31 % | 45 % | 2.2 |
| all | 961 | 36 | -0.32 (-0.37, -0.27) | -8.0 (-9.8, -6.2) | +1.1 | -306.3 | 0.35 | 37 % | 41 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,175 | 781 | 1,513 | -49.5 (-7.2), 6.5 | +156.5 (+22.5), 24.5 | 1.05 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 80, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 396 of 961 trades (41%), median +26.4 bp from its slice's entry. Fees 0.34037 BTC on a gross +0.05198 BTC (655% of the gross P&L; 9.1 bp a trade). Exit fills: 376 maker (resting limits, no fee), 205 taker (at market); stops 1513, close-alls 81. At least one exit before the target range: 331 trades (34%). Giveback: 13 of the 95 trades that were +1 R or more ended <= 0 (14%).

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 159 | 34 | -0.31 (-0.41, -0.20) | -4.7 (-8.5, -1.0) | +4.7 | -48.6 | 0.34 | 37 % | 38 % | 2.2 |
| Q2: 22-41 bp | 169 | 34 | -0.35 (-0.46, -0.25) | -10.0 (-13.8, -6.2) | -0.7 | -59.9 | 0.29 | 39 % | 38 % | 2.3 |
| Q3: 41-84 bp | 269 | 40 | -0.33 (-0.41, -0.26) | -8.8 (-11.8, -5.8) | +0.2 | -89.9 | 0.29 | 36 % | 46 % | 2.3 |
| Q4: >= 84 bp | 357 | 36 | -0.30 (-0.38, -0.21) | -7.9 (-11.4, -4.4) | +1.1 | -105.5 | 0.41 | 35 % | 40 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 41, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-41 bp | 12 | 50 | -0.21 (-0.67, +0.24) | -4.3 (-25.1, +16.6) | +5.1 | -2.6 | 0.54 | 42 % | 33 % | 2.8 |
| Q3: 41-84 bp | 114 | 47 | -0.24 (-0.35, -0.13) | -6.8 (-11.6, -2.0) | +2.0 | -27.2 | 0.38 | 24 % | 53 % | 2.2 |
| Q4: >= 84 bp | 191 | 34 | -0.30 (-0.42, -0.18) | -9.2 (-14.4, -4.0) | -0.2 | -57.1 | 0.42 | 34 % | 41 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 478 | 35 | -0.35 (-0.42, -0.29) | -9.0 (-11.4, -6.6) | +0.1 | -168.5 | 0.30 | 40 % | 40 % | 2.3 |
| gap >= 41 bp | 321 | 36 | -0.35 (-0.43, -0.26) | -8.3 (-11.3, -5.3) | +0.8 | -111.1 | 0.32 | 40 % | 41 % | 2.3 |
| gap >= 84 bp | 166 | 39 | -0.29 (-0.41, -0.17) | -6.5 (-11.1, -1.9) | +2.6 | -48.4 | 0.40 | 36 % | 40 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.83, out of sample 0.82, all 0.83.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 228 | 33 | -0.40 (-0.49, -0.31) | -9.9 (-13.2, -6.7) | -0.7 | -90.7 | 0.23 | 37 % | 38 % | 2.2 |
| Europe 08-13 | 154 | 36 | -0.34 (-0.44, -0.23) | -9.5 (-13.6, -5.4) | -0.4 | -51.6 | 0.30 | 37 % | 43 % | 2.2 |
| US 13-21 | 412 | 37 | -0.31 (-0.38, -0.24) | -8.5 (-11.3, -5.6) | +0.6 | -126.2 | 0.37 | 36 % | 41 % | 2.3 |
| late US 21-24 | 167 | 38 | -0.23 (-0.36, -0.09) | -2.8 (-7.7, +2.1) | +6.2 | -37.9 | 0.52 | 37 % | 44 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 371 | 36 | -0.30 (-0.37, -0.23) | -8.9 (-11.6, -6.2) | +0.2 | -112.1 | 0.31 | 26 % | 47 % | 2.1 |
| in a range | 590 | 36 | -0.33 (-0.39, -0.27) | -7.4 (-9.8, -5.1) | +1.7 | -194.3 | 0.37 | 43 % | 37 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 507 | 40 | -0.26 (-0.33, -0.19) | -6.5 (-9.2, -3.8) | +2.5 | -132.8 | 0.44 | 37 % | 42 % | 2.4 |
| continuation pullback | 147 | 12 | -0.76 (-0.86, -0.66) | -13.0 (-15.6, -10.4) | -3.2 | -111.7 | 0.10 | 82 % | 12 % | 2.0 |
| rejection | 307 | 41 | -0.20 (-0.28, -0.13) | -8.0 (-11.2, -4.8) | +0.9 | -61.8 | 0.43 | 15 % | 54 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 220 | 28 | -0.49 (-0.58, -0.40) | -11.7 (-14.7, -8.8) | -2.4 | -107.4 | 0.18 | 49 % | 34 % | 2.2 |
| sell | 741 | 39 | -0.27 (-0.32, -0.21) | -6.9 (-9.0, -4.7) | +2.2 | -198.9 | 0.41 | 33 % | 43 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 233 | 36 | -0.36 (-0.44, -0.28) | -9.9 (-13.5, -6.4) | -0.9 | -83.7 | 0.27 | 35 % | 42 % | 2.3 |
| < 50 bp | 466 | 36 | -0.33 (-0.39, -0.27) | -7.5 (-9.7, -5.2) | +1.8 | -153.3 | 0.31 | 38 % | 41 % | 2.3 |
| > 100 bp | 255 | 37 | -0.26 (-0.37, -0.15) | -7.2 (-11.5, -2.9) | +1.8 | -67.0 | 0.46 | 34 % | 42 % | 2.2 |
| no next range | 7 | 14 | -0.34 (-1.63, +0.95) | -6.5 (-24.5, +11.6) | +3.2 | -2.4 | 0.60 | 86 % | 14 % | 1.6 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 99 | 33 | -0.30 (-0.47, -0.13) | -11.8 (-19.0, -4.5) | -2.8 | -29.6 | 0.41 | 37 % | 40 % | 2.2 |
| low (<= 45) | 530 | 35 | -0.34 (-0.40, -0.27) | -7.4 (-9.6, -5.2) | +1.9 | -178.5 | 0.33 | 40 % | 38 % | 2.3 |
| mid (45-70) | 332 | 39 | -0.30 (-0.37, -0.22) | -7.8 (-10.9, -4.7) | +1.1 | -98.3 | 0.36 | 30 % | 46 % | 2.2 |
<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees-first-exit-gains-0-05-beyond-its-fees-first-exit-at-ema-9-or-sma-20:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:no-trade-when-the-gap-to-the-next-range-84-bp:2026-10-07:2026-12-19:start -->
### no trade when the gap to the next range < 84 bp, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **no trade when the gap to the next range < 84 bp**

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
| exit_fee | `taker` |
| fee_scope | `trade` |
| first_exit_min_profit | `0.0` |
| first_exit_averages | `False` |
| min_gap_bp | **`84.0`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 158 | 37 | -0.30 (-0.43, -0.16) | -5.6 (-10.5, -0.7) | +3.6 | -46.6 | 0.43 | 39 % | 37 % | 2.3 |
| out of sample (11-26 on) | 176 | 33 | -0.29 (-0.44, -0.15) | -9.4 (-15.3, -3.6) | -0.4 | -51.8 | 0.45 | 36 % | 37 % | 2.2 |
| all | 334 | 35 | -0.29 (-0.39, -0.20) | -7.6 (-11.5, -3.8) | +1.5 | -98.4 | 0.44 | 37 % | 37 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 761 | 230 | 556 | -60.0 (-10.3), 5.5 | +201.8 (+32.5), 28.5 | 1.53 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 29, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 123 of 334 trades (37%), median +38.2 bp from its slice's entry. Fees 0.15865 BTC on a gross +0.03070 BTC (517% of the gross P&L; 9.1 bp a trade). Exit fills: 134 maker (resting limits, no fee), 27 taker (at market); stops 556, close-alls 44. At least one exit before the target range: 113 trades (34%). Giveback: 8 of the 48 trades that were +1 R or more ended <= 0 (17%).

**Gap quartiles** (edges from the in-sample half: 92, 123, 139 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 92 bp | 62 | 32 | -0.36 (-0.56, -0.16) | -6.9 (-15.8, +2.1) | +2.4 | -22.4 | 0.37 | 40 % | 29 % | 2.5 |
| Q2: 92-123 bp | 46 | 48 | -0.23 (-0.50, +0.04) | -3.5 (-12.5, +5.6) | +5.4 | -10.6 | 0.51 | 37 % | 46 % | 2.4 |
| Q3: 123-139 bp | 51 | 43 | -0.26 (-0.46, -0.06) | -4.4 (-11.5, +2.7) | +4.5 | -13.5 | 0.43 | 39 % | 47 % | 2.3 |
| Q4: >= 139 bp | 175 | 30 | -0.30 (-0.44, -0.15) | -9.9 (-15.8, -4.1) | -0.8 | -51.9 | 0.45 | 36 % | 34 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 92, 123, 139 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 92 bp | 26 | 31 | -0.47 (-0.73, -0.21) | -8.8 (-17.5, -0.0) | +0.4 | -12.2 | 0.24 | 42 % | 31 % | 2.2 |
| Q2: 92-123 bp | 6 | 0 | -0.94 (-1.01, -0.87) | -25.9 (-31.6, -20.2) | -15.9 | -5.6 | 0.00 | 67 % | 0 % | 2.8 |
| Q3: 123-139 bp | 11 | 45 | -0.27 (-0.71, +0.18) | -12.7 (-35.2, +9.8) | -4.3 | -2.9 | 0.42 | 45 % | 55 % | 2.3 |
| Q4: >= 139 bp | 133 | 34 | -0.23 (-0.41, -0.06) | -8.6 (-15.9, -1.2) | +0.4 | -31.0 | 0.54 | 33 % | 38 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 92 bp | 122 | 39 | -0.30 (-0.45, -0.15) | -5.6 (-10.5, -0.8) | +3.5 | -36.4 | 0.42 | 39 % | 39 % | 2.2 |
| gap >= 123 bp | 82 | 30 | -0.38 (-0.55, -0.22) | -8.3 (-13.6, -3.1) | +1.0 | -31.4 | 0.32 | 41 % | 33 % | 2.1 |
| gap >= 139 bp | 42 | 19 | -0.50 (-0.74, -0.25) | -14.2 (-21.9, -6.5) | -4.7 | -20.9 | 0.24 | 45 % | 21 % | 1.9 |

Trade payoff (mean win / mean loss, bp): in sample 1.06, out of sample 1.11, all 1.07.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 113 | 34 | -0.37 (-0.52, -0.23) | -10.8 (-16.5, -5.2) | -1.6 | -42.1 | 0.31 | 37 % | 34 % | 2.4 |
| Europe 08-13 | 60 | 32 | -0.41 (-0.58, -0.24) | -11.9 (-18.8, -5.0) | -2.8 | -24.4 | 0.27 | 43 % | 35 % | 2.2 |
| US 13-21 | 117 | 42 | -0.16 (-0.34, +0.03) | -3.1 (-10.4, +4.2) | +5.8 | -18.4 | 0.65 | 30 % | 44 % | 2.2 |
| late US 21-24 | 44 | 25 | -0.31 (-0.64, +0.03) | -5.5 (-19.3, +8.3) | +3.6 | -13.5 | 0.52 | 50 % | 27 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 127 | 38 | -0.20 (-0.36, -0.04) | -6.8 (-13.4, -0.2) | +2.1 | -25.6 | 0.54 | 20 % | 43 % | 2.1 |
| in a range | 207 | 33 | -0.35 (-0.47, -0.23) | -8.1 (-12.9, -3.4) | +1.1 | -72.8 | 0.40 | 48 % | 33 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 177 | 37 | -0.28 (-0.41, -0.14) | -7.0 (-12.5, -1.5) | +2.1 | -49.0 | 0.48 | 41 % | 37 % | 2.4 |
| continuation pullback | 41 | 15 | -0.75 (-0.94, -0.56) | -12.2 (-17.7, -6.6) | -2.5 | -30.8 | 0.11 | 83 % | 15 % | 2.2 |
| rejection | 116 | 39 | -0.16 (-0.33, +0.01) | -7.0 (-14.1, +0.2) | +1.9 | -18.7 | 0.61 | 16 % | 45 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 58 | 22 | -0.57 (-0.75, -0.39) | -11.4 (-17.1, -5.6) | -1.9 | -33.0 | 0.20 | 64 % | 24 % | 2.1 |
| sell | 276 | 38 | -0.24 (-0.35, -0.13) | -6.8 (-11.4, -2.3) | +2.2 | -65.4 | 0.52 | 32 % | 39 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 78 | 35 | -0.38 (-0.55, -0.21) | -8.2 (-15.6, -0.8) | +0.9 | -29.8 | 0.32 | 40 % | 32 % | 2.4 |
| > 100 bp | 256 | 35 | -0.27 (-0.38, -0.15) | -7.4 (-12.0, -2.9) | +1.6 | -68.6 | 0.48 | 37 % | 38 % | 2.2 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 79 | 32 | -0.28 (-0.51, -0.06) | -12.3 (-21.5, -3.1) | -3.3 | -22.4 | 0.46 | 37 % | 37 % | 2.2 |
| low (<= 45) | 116 | 40 | -0.25 (-0.41, -0.09) | -4.4 (-10.4, +1.7) | +4.8 | -29.0 | 0.50 | 37 % | 36 % | 2.3 |
| mid (45-70) | 139 | 33 | -0.34 (-0.48, -0.20) | -7.7 (-13.4, -1.9) | +1.4 | -47.0 | 0.38 | 38 % | 37 % | 2.3 |

Entry options: decisions skipped: the gap to the next range < 84 bp: 3,893.
<!-- playbook-replay-single:no-trade-when-the-gap-to-the-next-range-84-bp:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees-first-exit-gains-0-05-beyond-its-fees-first-exit-at-ema-9-or-sma-20-no-trade-when-the-gap-to-the-next-range-84-bp:2026-10-07:2026-12-19:start -->
### first exit pays fees with a maker exit + first exit pays its slice's fees + first exit gains 0.05% beyond its fees + first exit at EMA 9 or SMA 20 + no trade when the gap to the next range < 84 bp, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **first exit pays fees with a maker exit + first exit pays its slice's fees + first exit gains 0.05% beyond its fees + first exit at EMA 9 or SMA 20 + no trade when the gap to the next range < 84 bp**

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
| exit_fee | **`maker`** |
| fee_scope | **`slice`** |
| first_exit_min_profit | **`0.0005`** |
| first_exit_averages | **`True`** |
| min_gap_bp | **`84.0`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 173 | 40 | -0.29 (-0.40, -0.17) | -5.5 (-9.7, -1.3) | +3.5 | -49.4 | 0.40 | 36 % | 42 % | 2.3 |
| out of sample (11-26 on) | 187 | 35 | -0.29 (-0.41, -0.16) | -9.0 (-14.3, -3.6) | -0.0 | -54.0 | 0.43 | 35 % | 41 % | 2.2 |
| all | 360 | 38 | -0.29 (-0.37, -0.20) | -7.3 (-10.7, -3.9) | +1.7 | -103.4 | 0.42 | 36 % | 42 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 813 | 284 | 587 | -51.0 (-8.3), 5.5 | +140.2 (+22.7), 19.0 | 1.25 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 27, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

First exit filled in 150 of 360 trades (42%), median +29.9 bp from its slice's entry. Fees 0.16525 BTC on a gross +0.04233 BTC (390% of the gross P&L; 9.0 bp a trade). Exit fills: 162 maker (resting limits, no fee), 25 taker (at market); stops 587, close-alls 39. At least one exit before the target range: 142 trades (39%). Giveback: 6 of the 44 trades that were +1 R or more ended <= 0 (14%).

**Gap quartiles** (edges from the in-sample half: 93, 123, 139 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 93 bp | 74 | 35 | -0.34 (-0.50, -0.18) | -7.4 (-14.3, -0.6) | +1.5 | -25.5 | 0.31 | 35 % | 41 % | 2.3 |
| Q2: 93-123 bp | 45 | 49 | -0.20 (-0.46, +0.07) | -2.5 (-11.2, +6.1) | +6.3 | -8.9 | 0.54 | 31 % | 49 % | 2.5 |
| Q3: 123-139 bp | 58 | 45 | -0.30 (-0.46, -0.13) | -4.8 (-10.7, +1.2) | +4.1 | -17.2 | 0.34 | 40 % | 48 % | 2.3 |
| Q4: >= 139 bp | 183 | 33 | -0.28 (-0.42, -0.15) | -9.2 (-14.6, -3.8) | -0.2 | -52.0 | 0.45 | 36 % | 38 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 93, 123, 139 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 93 bp | 31 | 32 | -0.40 (-0.62, -0.19) | -7.9 (-15.0, -0.9) | +0.9 | -12.5 | 0.22 | 32 % | 45 % | 2.0 |
| Q2: 93-123 bp | 6 | 0 | -0.94 (-1.01, -0.87) | -25.9 (-31.6, -20.2) | -15.9 | -5.6 | 0.00 | 67 % | 0 % | 2.8 |
| Q3: 123-139 bp | 11 | 45 | -0.27 (-0.71, +0.18) | -12.7 (-35.2, +9.8) | -4.3 | -2.9 | 0.42 | 45 % | 55 % | 2.3 |
| Q4: >= 139 bp | 139 | 36 | -0.24 (-0.39, -0.08) | -8.1 (-14.9, -1.4) | +0.8 | -32.9 | 0.52 | 33 % | 41 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 93 bp | 130 | 42 | -0.28 (-0.42, -0.14) | -5.0 (-9.3, -0.7) | +4.0 | -36.5 | 0.40 | 36 % | 44 % | 2.2 |
| gap >= 123 bp | 91 | 35 | -0.37 (-0.51, -0.22) | -7.6 (-12.2, -3.0) | +1.6 | -33.3 | 0.29 | 41 % | 38 % | 2.1 |
| gap >= 139 bp | 44 | 25 | -0.43 (-0.67, -0.20) | -12.6 (-20.0, -5.1) | -3.2 | -19.1 | 0.27 | 43 % | 30 % | 2.0 |

Trade payoff (mean win / mean loss, bp): in sample 0.87, out of sample 1.01, all 0.93.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 124 | 37 | -0.35 (-0.48, -0.22) | -9.8 (-14.6, -4.9) | -0.7 | -43.0 | 0.29 | 33 % | 42 % | 2.3 |
| Europe 08-13 | 70 | 36 | -0.40 (-0.55, -0.25) | -11.3 (-17.6, -5.1) | -2.3 | -28.1 | 0.24 | 43 % | 40 % | 2.2 |
| US 13-21 | 122 | 43 | -0.16 (-0.32, -0.00) | -3.6 (-10.0, +2.7) | +5.2 | -19.7 | 0.63 | 29 % | 47 % | 2.2 |
| late US 21-24 | 44 | 27 | -0.29 (-0.62, +0.04) | -4.1 (-17.7, +9.5) | +5.0 | -12.7 | 0.54 | 50 % | 30 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 138 | 39 | -0.20 (-0.33, -0.07) | -7.3 (-13.0, -1.5) | +1.5 | -27.5 | 0.50 | 18 % | 49 % | 2.1 |
| in a range | 222 | 36 | -0.34 (-0.46, -0.23) | -7.3 (-11.6, -3.1) | +1.8 | -75.9 | 0.38 | 46 % | 37 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 192 | 41 | -0.27 (-0.39, -0.15) | -6.1 (-11.0, -1.3) | +2.8 | -52.1 | 0.46 | 40 % | 42 % | 2.4 |
| continuation pullback | 41 | 15 | -0.75 (-0.94, -0.56) | -12.2 (-17.7, -6.6) | -2.5 | -30.8 | 0.11 | 83 % | 15 % | 2.2 |
| rejection | 127 | 40 | -0.16 (-0.30, -0.03) | -7.5 (-13.6, -1.3) | +1.2 | -20.6 | 0.56 | 13 % | 50 % | 2.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 61 | 23 | -0.59 (-0.75, -0.42) | -12.2 (-17.4, -7.1) | -2.8 | -35.8 | 0.15 | 62 % | 26 % | 2.1 |
| sell | 299 | 40 | -0.23 (-0.32, -0.13) | -6.3 (-10.3, -2.3) | +2.6 | -67.7 | 0.50 | 30 % | 45 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 86 | 36 | -0.36 (-0.51, -0.22) | -8.5 (-14.7, -2.3) | +0.4 | -31.4 | 0.28 | 36 % | 41 % | 2.3 |
| > 100 bp | 274 | 38 | -0.26 (-0.37, -0.16) | -6.9 (-11.0, -2.9) | +2.1 | -72.0 | 0.46 | 35 % | 42 % | 2.2 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 82 | 33 | -0.30 (-0.49, -0.11) | -11.9 (-20.0, -3.7) | -2.9 | -24.6 | 0.42 | 38 % | 39 % | 2.2 |
| low (<= 45) | 124 | 43 | -0.24 (-0.39, -0.10) | -4.6 (-9.8, +0.7) | +4.4 | -30.3 | 0.46 | 35 % | 42 % | 2.4 |
| mid (45-70) | 154 | 36 | -0.32 (-0.44, -0.19) | -7.0 (-12.2, -1.9) | +1.9 | -48.5 | 0.38 | 35 % | 43 % | 2.2 |

Entry options: decisions skipped: the gap to the next range < 84 bp: 3,866.
<!-- playbook-replay-single:first-exit-pays-fees-with-a-maker-exit-first-exit-pays-its-slice-s-fees-first-exit-gains-0-05-beyond-its-fees-first-exit-at-ema-9-or-sma-20-no-trade-when-the-gap-to-the-next-range-84-bp:2026-10-07:2026-12-19:end -->
