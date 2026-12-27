# Why trades build only 1–2 slices, and variants toward about 3 (#304)

The owner, 2026-12-26:

> "All the trades since yesterday have only one or two slices. Why? We have to evaluate the entry
> strategy. We should have 3 on average."

**Live, 25–26/12** (the journal, 25 trades, from the issue):

| Slices | Trades |
|---|---|
| 0 | 3 |
| 1 | 7 |
| 2 | 14 |
| 3 | 1 |

That is 1.52 slices a trade (1.73 over the 22 trades that filled). How the builds ended: 13 "breakout add: the build ends", 6 at the 5-minute decision, 4 stopped, 1 at exit 1.

## What was replayed

The bot's playbook replayed from 2026-10-07 to 2026-12-19 (`playbook-replay --single`, C3-C5 out of the way). In sample is up to 11-25, out of sample is 11-26 on, and a trade belongs to the day its first slice filled. Every figure is net of fees (taker 0.05 %, resting exits 0 %). Each option is off by default: the baseline below reproduces the existing replay's sidecar figure for figure, and `tests/test_research_slice_building.py` checks the defaults fill for fill.

| Run | Options (`ReplayConfig`) | The rule it tests |
|---|---|---|
| baseline | none | today's rules: DCA E2-E5 (§3), the breakout add ends the build (§6), the re-entries (§7), pullback slices off (shadow) |
| A | `breakout_ends_build=False`, `favour_adds`, `slice_cap=3` | the breakout add keeps the build open. A 5-minute candle that touches EMA 9 or SMA 20 on the trend side, with EMA 9 beyond SMA 20 in the trade's favour and the gate go, arms one more slice. It is entered on 30 s like a v3.31 re-entry (a stop at each 30 s close, its own stop one tick beyond that candle), without the RSI table, the strong-trend test or the time stop. At most 3 slices of any kind |
| B | `pullback=True` | the pullback slices of 2026-12-20 live (#222's rules) |
| C | A + B | both. **It replays identically to A:** A's touch test contains B's (a touch of EMA 9 closed back, in a trend), and the favour add takes the slot first, so no pullback slice is left to fire |
| D | `gate_window="close30"` | the entries' flow gate read on the closing 30 s bar alone, equal weights, instead of the 15 s half-life decay |
| E (cap 3) | `dca="both"`, `slice_cap=3` | E2-E5 may enter on either side of the previous fill (DCA plus adds in favour; the zone, the edge, the stop, the gate and C2 stand), at most 3 slices |
| E (no cap) | `dca="both"` | the same, up to C2's 5 (an extra run: the only way to an average near 3) |

## Results, 2026-10-07 → 2026-12-19 (backtest, run 2026-12-26)

Slices are counted over the trades that filled (and, in brackets, over every trade the decisions opened, a trade with 0 slices included, as the live table counts them).

| Run | n | slices / trade | E [bp] all (95 % CI) | E [bp] out of sample (95 % CI), n | buy: n, bp | sell: n, bp | gross bp | max drawdown, B (out of sample) |
|---|---|---|---|---|---|---|---|---|
| baseline | 860 | 2.30 (1.66) | −8.0 (−10.1, −5.8) | −8.4 (−12.7, −4.2), 287 | 206, −11.3 | 654, −6.9 | +1.3 | 0.23 (0.08) |
| A | 859 | 2.34 (1.70) | −8.8 (−10.8, −6.8) | −9.3 (−13.6, −5.0), 284 | 200, −11.7 | 659, −7.9 | +0.6 | 0.29 (0.10) |
| B | 831 | 2.48 (1.79) | −8.4 (−10.5, −6.3) | −9.1 (−13.2, −5.0), 278 | 204, −11.6 | 627, −7.3 | +1.0 | 0.25 (0.08) |
| C (= A) | 859 | 2.34 (1.70) | −8.8 (−10.8, −6.8) | −9.3 (−13.6, −5.0), 284 | 200, −11.7 | 659, −7.9 | +0.6 | 0.29 (0.10) |
| D | 876 | 2.28 (1.66) | −7.9 (−10.0, −5.7) | −8.5 (−12.8, −4.2), 299 | 205, −10.9 | 671, −6.9 | +1.4 | 0.27 (0.11) |
| E, cap 3 | 846 | 2.34 (1.69) | −8.0 (−10.5, −5.5) | −7.9 (−13.2, −2.6), 278 | 197, −12.6 | 649, −6.5 | +1.4 | 0.25 (0.08) |
| E, no cap | 764 | **3.13** (2.25) | −8.6 (−11.3, −5.8) | −9.0 (−14.8, −3.2), 254 | 185, −12.2 | 579, −7.4 | +0.9 | 0.29 (0.09) |

The fees are about 9 bp a trade, about five times the gross edge (+0.6 to +1.4 bp) in every run. Each block below gives the fee share and the rest.

**The slice distribution** (over every trade opened):

| Run | 0 | 1 | 2 | 3 | 4 | 5+ |
|---|---|---|---|---|---|---|
| baseline | 329 | 169 | 468 | 97 | 57 | 69 |
| A / C | 325 | 125 | 315 | 419 | | |
| B | 319 | 154 | 408 | 108 | 58 | 103 |
| D | 326 | 177 | 478 | 100 | 53 | 68 |
| E, cap 3 | 324 | 125 | 311 | 410 | | |
| E, no cap | 300 | 112 | 282 | 52 | 41 | 277 |

**P&L by slice number** (net bp of the slice's own notional, all days; the out-of-sample tables are in each block):

| Run | E1 | E2 | E3 | E4 | E5 |
|---|---|---|---|---|---|
| baseline | −6.4 (860) | −8.9 (691) | −5.5 (223) | −3.9 (126) | −4.0 (69) |
| A / C | −7.6 (859) | −9.5 (734) | −7.7 (419) | | |
| B | −7.3 (831) | −8.5 (677) | −5.4 (269) | −3.7 (161) | −3.6 (103) |
| D | −7.0 (876) | −9.0 (699) | −7.1 (221) | −7.4 (121) | −7.9 (68) |
| E, cap 3 | −6.6 (846) | −8.3 (721) | −7.3 (410) | | |
| E, no cap | −5.5 (764) | −8.5 (652) | −7.9 (370) | −7.3 (318) | −8.9 (277) |

By kind in the baseline: the build's slices −5.8 bp (1,538, 37 % win), **the breakout add −10.7 bp (353, 15 % win)**, the re-entries −12.2 bp (87, 2 % win). The favour adds of A: −10.0 bp (172). The pullback slices of B: −6.3 bp (150).

**Size on winners and losers** (baseline): winning trades average 2.41 slices and losing trades 2.24. Losing trades carry 62 % of the USD entered only because 65 % of trades lose. **The DCA does not concentrate size on losers here.** A trade's later slices E3-E5 lose less a slice (−4 to −5.5 bp) than E2, and E2 is mostly the breakout add. Uncapped, E puts 3.13 slices on winners and losers alike, and the losers' share of USD rises to 66 %.

## Why the trades build 1–2 slices

1. **The breakout add ends the build** (E4 §6). It ends 390 of 860 builds in the replay (45 %), and 13 of 25 live. A trade that works becomes exactly 2 slices (E1 + the add): the 468 two-slice trades of the baseline.
2. **The DCA** (§3) adds E3-E5 only on trades going against us. 223 trades reach E3, and 52 builds reach 5 slices.
3. **A third of the decisions never fill** (329 of 860 opened: the zone, the stop, the gate). That pulls the count over every opened trade to 1.66, close to the live 1.52.
4. **The flow gate's flips** cannot be replayed. The replay reads the gate only at the 30 s closes, from the 30 s bars' aggression: that is already a gate smoothed over the close, which is variant D. The live bot reads it every second and cancels a working stop at each no-go second. The 1 s bars have no aggressor side, so the replay cannot reproduce those flips. D therefore replays like the baseline (2.28 slices, −8.5 bp out of sample), and its live effect is measured only live. It is the likely part of the gap between the replay's 2.30 slices a filled trade and the live 1.73.
5. **Pullback slices** are in shadow: live (B) they add 0.18 slices a trade.

## Verdict

**The decision rule** (about 3 slices on average, without worse net bp out of sample) **is met by no variant.**

- **E without the cap is the only run at about 3 slices (3.13).**
  - Out of sample it is −9.0 bp a trade, against −8.4 for the baseline (inside the intervals, n 254).
  - The win rate falls from 35 % to 32 %, the drawdown grows from 0.23 to 0.29 B, and the losers carry 66 % of the size.
  - **Not proposed.**
- **E with a cap of 3: neutral, iterate.** It does as well as the baseline (−8.0 bp; out of sample −7.9 against −8.4, inside the intervals). But it reaches only 2.34 slices, because a trade capped at 3 averages below 3 whenever some trades stay at 1-2.
- **A / C: reject.** Every out-of-sample figure is worse (−9.3 bp) and the favour adds lose (−10.0 bp a slice).
- **B: no gain.** It adds 0.18 slices at −0.7 bp out of sample; it stays in shadow.
- **D: no evidence in the replay.** The replay already reads the gate over the 30 s close. To test D, smooth the live gate's per-second reading for two weeks on testnet, or record the 1 s aggression so the replay can read it.
- **The root cause is not the slice count.** Every kind of slice has a negative expectancy net of fees (E1 −6.4, E2 −8.9, the breakout add −10.7, the re-entries −12.2 bp). More slices put more notional at a negative edge. Reaching 3 slices on average makes the BTC result worse, not better, until the entries themselves pay their fees. **The breakout add is the weakest slice** (15 % wins): replaying the breakout add *off* is the natural next study (a tier 2 question for the owner, E4 §6).

The live bot is unchanged; these are research options only (`research/playbook_replay.py`).

## Reproduce

```sh
adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --report docs/research/slice-building.md
# A: --breakout-keeps-build --favour-adds --slice-cap 3   B: --pullback-live
# C: A + B   D: --gate-window close30   E: --dca both [--slice-cap 3]
```

The baseline's sidecar is `slice-building-baseline-2026-10-07-2026-12-19.json` (the shared `playbook-replay-single-baseline-…json` belongs to the live-candle report). Each run writes its own block below, with its config, its splits and the #304 figures.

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
| slice_cap | `None` |
| breakout_ends_build | `True` |
| favour_adds | `False` |
| dca | `against` |
| gate_window | `decayed` |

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

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 329, 1: 169, 2: 468, 3: 97, 4: 57, 5: 63, 6: 3, 7: 3. Mean 1.66 over every trade opened, 2.30 over the trades with a slice (2.29 out of sample).

How the builds ended: breakout add: 390; 5-minute decision: 199; stopped out: 168; 5 slices filled: 52; exit step taken: 33; trend continuation: 10; exit step taken (X5): 8.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 353. Pullback slices filled: 0. Re-entries filled: 87.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 860 | 38 | -6.4 (-9.6, -3.1) | -0.08577 | 10,379 |
| E2 | 691 | 25 | -8.9 (-11.1, -6.6) | -0.12979 | 10,686 |
| E3 | 223 | 29 | -5.5 (-10.8, -0.2) | -0.02373 | 9,765 |
| E4 | 126 | 31 | -3.9 (-10.8, +3.1) | -0.01059 | 9,525 |
| E5 | 69 | 26 | -4.0 (-13.2, +5.2) | -0.00011 | 8,885 |
| E6 | 6 | 0 | -12.3 (-14.1, -10.5) | -0.00149 | 10,528 |
| E7 | 3 | 0 | -18.5 (-33.1, -3.9) | -0.00212 | 14,867 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 287 | 40 | -5.7 (-12.7, +1.3) | -0.04668 | 15,230 |
| E2 | 252 | 26 | -9.5 (-13.6, -5.3) | -0.08075 | 15,295 |
| E3 | 67 | 22 | -8.1 (-19.3, +3.1) | -0.01606 | 15,145 |
| E4 | 34 | 24 | -8.8 (-23.6, +5.9) | -0.00886 | 15,196 |
| E5 | 14 | 36 | +2.3 (-25.8, +30.4) | +0.00162 | 14,868 |
| E6 | 2 | 0 | -13.1 (-18.4, -7.8) | -0.00109 | 18,585 |
| E7 | 2 | 0 | -22.0 (-44.3, +0.3) | -0.00202 | 18,585 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 353 | 15 | -10.7 (-12.5, -8.9) | -0.08608 | 11,170 |
| build | 1,538 | 37 | -5.8 (-8.0, -3.5) | -0.14967 | 10,153 |
| re-entry | 87 | 2 | -12.2 (-13.6, -10.7) | -0.01786 | 9,781 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 304 | 2.41 | 25,781 | 38 % |
| all, losers | 556 | 2.24 | 22,610 | 62 % |
| out of sample, winners | 109 | 2.36 | 37,272 | 40 % |
| out of sample, losers | 178 | 2.25 | 33,576 | 60 % |

Fees: 498 % of the gross P&L (633 % out of sample). Net -0.23 B, max drawdown 0.23 B (out of sample: net -0.08 B, max drawdown 0.08 B).
<!-- playbook-replay-single:baseline:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:slice-cap-3-the-breakout-add-keeps-the-build-open-favour-adds-ema-9-sma-20-pullbacks-30-s-entry:2026-10-07:2026-12-19:start -->
### slice cap 3 + the breakout add keeps the build open + favour adds (EMA 9 / SMA 20 pullbacks, 30 s entry), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **slice cap 3 + the breakout add keeps the build open + favour adds (EMA 9 / SMA 20 pullbacks, 30 s entry)**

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
| slice_cap | **`3`** |
| breakout_ends_build | **`False`** |
| favour_adds | **`True`** |
| dca | `against` |
| gate_window | `decayed` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 33 | -0.36 (-0.42, -0.30) | -8.6 (-10.7, -6.4) | +1.0 | -207.8 | 0.32 | 42 % | 27 % | 2.3 |
| out of sample (11-26 on) | 284 | 37 | -0.29 (-0.39, -0.19) | -9.3 (-13.6, -5.0) | -0.2 | -81.7 | 0.44 | 33 % | 38 % | 2.4 |
| all | 859 | 34 | -0.34 (-0.39, -0.28) | -8.8 (-10.8, -6.8) | +0.6 | -289.4 | 0.36 | 39 % | 31 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,012 | 614 | 1,396 | -53.5 (-8.3), 5.0 | +218.5 (+32.1), 29.0 | 1.29 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 26, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 0.87, out of sample 0.91, all 0.90.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 189 | 28 | -0.44 (-0.54, -0.33) | -11.6 (-15.7, -7.5) | -2.0 | -82.7 | 0.25 | 42 % | 25 % | 2.4 |
| Europe 08-13 | 141 | 33 | -0.37 (-0.48, -0.25) | -11.1 (-15.3, -7.0) | -1.7 | -51.5 | 0.29 | 39 % | 30 % | 2.3 |
| US 13-21 | 382 | 38 | -0.30 (-0.39, -0.22) | -8.2 (-11.4, -5.0) | +1.1 | -116.3 | 0.40 | 38 % | 32 % | 2.3 |
| late US 21-24 | 147 | 35 | -0.27 (-0.42, -0.11) | -4.6 (-9.7, +0.6) | +4.7 | -39.0 | 0.49 | 39 % | 33 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 329 | 36 | -0.33 (-0.41, -0.25) | -9.2 (-12.4, -6.1) | +0.1 | -109.1 | 0.32 | 30 % | 35 % | 2.3 |
| in a range | 530 | 34 | -0.34 (-0.41, -0.27) | -8.5 (-11.2, -5.9) | +0.9 | -180.3 | 0.38 | 45 % | 28 % | 2.3 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 447 | 38 | -0.27 (-0.34, -0.19) | -7.7 (-10.7, -4.6) | +1.6 | -120.0 | 0.46 | 38 % | 31 % | 2.4 |
| continuation pullback | 147 | 12 | -0.75 (-0.87, -0.64) | -13.2 (-15.9, -10.5) | -3.4 | -110.8 | 0.12 | 82 % | 11 % | 2.0 |
| rejection | 265 | 41 | -0.22 (-0.31, -0.13) | -8.2 (-12.0, -4.4) | +1.1 | -58.6 | 0.45 | 18 % | 41 % | 2.4 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 200 | 26 | -0.50 (-0.61, -0.40) | -11.7 (-14.9, -8.5) | -2.2 | -100.7 | 0.21 | 54 % | 23 % | 2.3 |
| sell | 659 | 37 | -0.29 (-0.35, -0.22) | -7.9 (-10.4, -5.5) | +1.4 | -188.8 | 0.42 | 35 % | 33 % | 2.4 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 325, 1: 125, 2: 315, 3: 419. Mean 1.70 over every trade opened, 2.34 over the trades with a slice (2.35 out of sample).

How the builds ended: stopped out: 368; 3 slices entered (slice cap): 230; 5-minute decision: 186; exit step taken: 53; exit step taken (X5): 14; trend continuation: 8.

Favour adds (#304 A): 189 signals, 172 filled, 5 refused, 3 unfilled. Breakout adds filled: 350. Pullback slices filled: 0. Re-entries filled: 26.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 859 | 38 | -7.6 (-10.6, -4.5) | -0.10465 | 10,395 |
| E2 | 734 | 25 | -9.5 (-11.6, -7.4) | -0.14127 | 10,536 |
| E3 | 419 | 26 | -7.7 (-10.7, -4.6) | -0.06714 | 10,039 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 284 | 39 | -6.4 (-13.5, +0.7) | -0.05481 | 15,339 |
| E2 | 255 | 26 | -9.6 (-13.7, -5.5) | -0.08339 | 15,348 |
| E3 | 129 | 22 | -11.8 (-18.3, -5.3) | -0.04956 | 15,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 350 | 15 | -11.1 (-12.8, -9.4) | -0.08618 | 11,191 |
| build | 1,464 | 38 | -7.3 (-9.6, -5.1) | -0.18923 | 10,237 |
| favour add | 172 | 7 | -10.0 (-12.3, -7.8) | -0.03105 | 9,808 |
| re-entry | 26 | 0 | -12.8 (-14.4, -11.3) | -0.00660 | 10,719 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 296 | 2.52 | 26,980 | 38 % |
| all, losers | 563 | 2.25 | 22,883 | 62 % |
| out of sample, winners | 104 | 2.44 | 38,599 | 39 % |
| out of sample, losers | 180 | 2.30 | 34,607 | 61 % |

Fees: 2557 % of the gross P&L (- out of sample). Net -0.29 B, max drawdown 0.29 B (out of sample: net -0.10 B, max drawdown 0.10 B).
<!-- playbook-replay-single:slice-cap-3-the-breakout-add-keeps-the-build-open-favour-adds-ema-9-sma-20-pullbacks-30-s-entry:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live:2026-10-07:2026-12-19:start -->
### pullback slices live, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live**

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
| pullback | **`True`** |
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
| slice_cap | `None` |
| breakout_ends_build | `True` |
| favour_adds | `False` |
| dca | `against` |
| gate_window | `decayed` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 553 | 33 | -0.35 (-0.41, -0.28) | -8.0 (-10.4, -5.6) | +1.5 | -191.0 | 0.35 | 41 % | 28 % | 2.5 |
| out of sample (11-26 on) | 278 | 37 | -0.29 (-0.39, -0.19) | -9.1 (-13.2, -5.0) | -0.0 | -80.5 | 0.42 | 32 % | 38 % | 2.5 |
| all | 831 | 35 | -0.33 (-0.38, -0.27) | -8.4 (-10.5, -6.3) | +1.0 | -271.4 | 0.37 | 38 % | 31 % | 2.5 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,058 | 657 | 1,418 | -63.5 (-10.4), 8.5 | +227.5 (+33.1), 31.0 | 1.36 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 83, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 0.98, out of sample 0.89, all 0.95.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 182 | 29 | -0.41 (-0.52, -0.30) | -11.6 (-15.9, -7.2) | -2.1 | -74.8 | 0.28 | 40 % | 27 % | 2.4 |
| Europe 08-13 | 135 | 33 | -0.36 (-0.48, -0.25) | -10.6 (-15.1, -6.1) | -1.3 | -49.2 | 0.29 | 39 % | 30 % | 2.5 |
| US 13-21 | 372 | 38 | -0.30 (-0.38, -0.22) | -8.1 (-11.3, -4.8) | +1.2 | -112.8 | 0.40 | 37 % | 32 % | 2.5 |
| late US 21-24 | 142 | 35 | -0.24 (-0.40, -0.09) | -2.9 (-8.5, +2.8) | +6.3 | -34.7 | 0.52 | 38 % | 35 % | 2.4 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 315 | 36 | -0.33 (-0.40, -0.25) | -9.3 (-12.4, -6.2) | -0.1 | -103.8 | 0.31 | 28 % | 39 % | 2.3 |
| in a range | 516 | 34 | -0.32 (-0.40, -0.25) | -7.8 (-10.7, -4.9) | +1.6 | -167.6 | 0.41 | 44 % | 27 % | 2.6 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 434 | 38 | -0.25 (-0.33, -0.17) | -7.0 (-10.3, -3.6) | +2.4 | -107.2 | 0.50 | 37 % | 30 % | 2.7 |
| continuation pullback | 142 | 13 | -0.75 (-0.85, -0.65) | -12.7 (-15.6, -9.8) | -2.9 | -106.4 | 0.11 | 80 % | 9 % | 2.3 |
| rejection | 255 | 41 | -0.23 (-0.31, -0.14) | -8.4 (-12.0, -4.7) | +0.7 | -57.8 | 0.42 | 16 % | 46 % | 2.3 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 204 | 26 | -0.52 (-0.61, -0.43) | -11.6 (-14.8, -8.4) | -2.1 | -105.9 | 0.18 | 52 % | 23 % | 2.4 |
| sell | 627 | 37 | -0.26 (-0.33, -0.20) | -7.3 (-9.9, -4.7) | +2.0 | -165.5 | 0.46 | 34 % | 34 % | 2.5 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 319, 1: 154, 2: 408, 3: 108, 4: 58, 5: 93, 6: 6, 7: 2, 8: 1, 9: 1. Mean 1.79 over every trade opened, 2.48 over the trades with a slice (2.46 out of sample).

How the builds ended: breakout add: 377; 5-minute decision: 191; stopped out: 163; 5 slices filled: 49; exit step taken: 34; trend continuation: 10; exit step taken (X5): 7.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 343. Pullback slices filled: 150. Re-entries filled: 83.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 831 | 38 | -7.3 (-10.5, -4.1) | -0.10137 | 10,500 |
| E2 | 677 | 25 | -8.5 (-10.9, -6.2) | -0.11998 | 10,764 |
| E3 | 269 | 33 | -5.4 (-10.2, -0.7) | -0.02615 | 10,015 |
| E4 | 161 | 33 | -3.7 (-10.4, +3.0) | -0.01637 | 9,786 |
| E5 | 103 | 25 | -3.6 (-12.8, +5.5) | -0.00025 | 9,307 |
| E6 | 10 | 0 | -11.8 (-13.0, -10.7) | -0.00165 | 7,429 |
| E7 | 4 | 0 | -17.6 (-27.9, -7.3) | -0.00203 | 10,218 |
| E8 | 2 | 0 | -10.8 (-12.1, -9.6) | -0.00020 | 7,430 |
| E9 | 1 | 0 | -13.5 (-, -) | -0.00013 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 278 | 40 | -7.0 (-13.8, -0.2) | -0.05800 | 15,429 |
| E2 | 246 | 27 | -8.7 (-13.0, -4.4) | -0.07240 | 15,457 |
| E3 | 82 | 30 | -5.1 (-15.4, +5.3) | -0.01391 | 15,366 |
| E4 | 47 | 26 | -8.7 (-21.0, +3.5) | -0.01438 | 14,947 |
| E5 | 29 | 28 | -0.8 (-24.4, +22.8) | +0.00103 | 13,970 |
| E6 | 2 | 0 | -14.4 (-17.2, -11.5) | -0.00102 | 14,865 |
| E7 | 1 | 0 | -33.4 (-, -) | -0.00174 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 343 | 16 | -10.2 (-12.2, -8.3) | -0.07788 | 11,236 |
| build | 1,482 | 37 | -6.1 (-8.4, -3.8) | -0.15600 | 10,308 |
| pullback slice | 150 | 37 | -6.3 (-13.7, +1.0) | -0.01745 | 9,686 |
| re-entry | 83 | 2 | -12.2 (-13.8, -10.7) | -0.01679 | 9,580 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 287 | 2.67 | 28,759 | 39 % |
| all, losers | 544 | 2.38 | 24,127 | 61 % |
| out of sample, winners | 103 | 2.63 | 41,789 | 41 % |
| out of sample, losers | 175 | 2.37 | 35,469 | 59 % |

Fees: 503 % of the gross P&L (606 % out of sample). Net -0.25 B, max drawdown 0.25 B (out of sample: net -0.08 B, max drawdown 0.08 B).
<!-- playbook-replay-single:pullback-slices-live:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-slice-cap-3-the-breakout-add-keeps-the-build-open-favour-adds-ema-9-sma-20-pullbacks-30-s-entry:2026-10-07:2026-12-19:start -->
### pullback slices live + slice cap 3 + the breakout add keeps the build open + favour adds (EMA 9 / SMA 20 pullbacks, 30 s entry), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + slice cap 3 + the breakout add keeps the build open + favour adds (EMA 9 / SMA 20 pullbacks, 30 s entry)**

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
| pullback | **`True`** |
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
| slice_cap | **`3`** |
| breakout_ends_build | **`False`** |
| favour_adds | **`True`** |
| dca | `against` |
| gate_window | `decayed` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 575 | 33 | -0.36 (-0.42, -0.30) | -8.6 (-10.7, -6.4) | +1.0 | -207.8 | 0.32 | 42 % | 27 % | 2.3 |
| out of sample (11-26 on) | 284 | 37 | -0.29 (-0.39, -0.19) | -9.3 (-13.6, -5.0) | -0.2 | -81.7 | 0.44 | 33 % | 38 % | 2.4 |
| all | 859 | 34 | -0.34 (-0.39, -0.28) | -8.8 (-10.8, -6.8) | +0.6 | -289.4 | 0.36 | 39 % | 31 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,012 | 614 | 1,396 | -53.5 (-8.3), 5.0 | +218.5 (+32.1), 29.0 | 1.29 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 26, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 0.87, out of sample 0.91, all 0.90.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 189 | 28 | -0.44 (-0.54, -0.33) | -11.6 (-15.7, -7.5) | -2.0 | -82.7 | 0.25 | 42 % | 25 % | 2.4 |
| Europe 08-13 | 141 | 33 | -0.37 (-0.48, -0.25) | -11.1 (-15.3, -7.0) | -1.7 | -51.5 | 0.29 | 39 % | 30 % | 2.3 |
| US 13-21 | 382 | 38 | -0.30 (-0.39, -0.22) | -8.2 (-11.4, -5.0) | +1.1 | -116.3 | 0.40 | 38 % | 32 % | 2.3 |
| late US 21-24 | 147 | 35 | -0.27 (-0.42, -0.11) | -4.6 (-9.7, +0.6) | +4.7 | -39.0 | 0.49 | 39 % | 33 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 329 | 36 | -0.33 (-0.41, -0.25) | -9.2 (-12.4, -6.1) | +0.1 | -109.1 | 0.32 | 30 % | 35 % | 2.3 |
| in a range | 530 | 34 | -0.34 (-0.41, -0.27) | -8.5 (-11.2, -5.9) | +0.9 | -180.3 | 0.38 | 45 % | 28 % | 2.3 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 447 | 38 | -0.27 (-0.34, -0.19) | -7.7 (-10.7, -4.6) | +1.6 | -120.0 | 0.46 | 38 % | 31 % | 2.4 |
| continuation pullback | 147 | 12 | -0.75 (-0.87, -0.64) | -13.2 (-15.9, -10.5) | -3.4 | -110.8 | 0.12 | 82 % | 11 % | 2.0 |
| rejection | 265 | 41 | -0.22 (-0.31, -0.13) | -8.2 (-12.0, -4.4) | +1.1 | -58.6 | 0.45 | 18 % | 41 % | 2.4 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 200 | 26 | -0.50 (-0.61, -0.40) | -11.7 (-14.9, -8.5) | -2.2 | -100.7 | 0.21 | 54 % | 23 % | 2.3 |
| sell | 659 | 37 | -0.29 (-0.35, -0.22) | -7.9 (-10.4, -5.5) | +1.4 | -188.8 | 0.42 | 35 % | 33 % | 2.4 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 325, 1: 125, 2: 315, 3: 419. Mean 1.70 over every trade opened, 2.34 over the trades with a slice (2.35 out of sample).

How the builds ended: stopped out: 368; 3 slices entered (slice cap): 230; 5-minute decision: 186; exit step taken: 53; exit step taken (X5): 14; trend continuation: 8.

Favour adds (#304 A): 189 signals, 172 filled, 5 refused, 3 unfilled. Breakout adds filled: 350. Pullback slices filled: 0. Re-entries filled: 26.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 859 | 38 | -7.6 (-10.6, -4.5) | -0.10465 | 10,395 |
| E2 | 734 | 25 | -9.5 (-11.6, -7.4) | -0.14127 | 10,536 |
| E3 | 419 | 26 | -7.7 (-10.7, -4.6) | -0.06714 | 10,039 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 284 | 39 | -6.4 (-13.5, +0.7) | -0.05481 | 15,339 |
| E2 | 255 | 26 | -9.6 (-13.7, -5.5) | -0.08339 | 15,348 |
| E3 | 129 | 22 | -11.8 (-18.3, -5.3) | -0.04956 | 15,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 350 | 15 | -11.1 (-12.8, -9.4) | -0.08618 | 11,191 |
| build | 1,464 | 38 | -7.3 (-9.6, -5.1) | -0.18923 | 10,237 |
| favour add | 172 | 7 | -10.0 (-12.3, -7.8) | -0.03105 | 9,808 |
| re-entry | 26 | 0 | -12.8 (-14.4, -11.3) | -0.00660 | 10,719 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 296 | 2.52 | 26,980 | 38 % |
| all, losers | 563 | 2.25 | 22,883 | 62 % |
| out of sample, winners | 104 | 2.44 | 38,599 | 39 % |
| out of sample, losers | 180 | 2.30 | 34,607 | 61 % |

Fees: 2557 % of the gross P&L (- out of sample). Net -0.29 B, max drawdown 0.29 B (out of sample: net -0.10 B, max drawdown 0.10 B).
<!-- playbook-replay-single:pullback-slices-live-slice-cap-3-the-breakout-add-keeps-the-build-open-favour-adds-ema-9-sma-20-pullbacks-30-s-entry:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:flow-gate-over-the-30-s-close:2026-10-07:2026-12-19:start -->
### flow gate over the 30 s close, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **flow gate over the 30 s close**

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
| slice_cap | `None` |
| breakout_ends_build | `True` |
| favour_adds | `False` |
| dca | `against` |
| gate_window | **`close30`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 577 | 34 | -0.34 (-0.41, -0.28) | -7.5 (-9.9, -5.1) | +1.9 | -196.8 | 0.36 | 42 % | 30 % | 2.3 |
| out of sample (11-26 on) | 299 | 36 | -0.29 (-0.39, -0.19) | -8.5 (-12.8, -4.2) | +0.6 | -87.0 | 0.42 | 31 % | 38 % | 2.2 |
| all | 876 | 35 | -0.32 (-0.38, -0.27) | -7.9 (-10.0, -5.7) | +1.4 | -283.8 | 0.38 | 39 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,993 | 617 | 1,376 | -61.5 (-10.2), 6.5 | +226.5 (+32.4), 30.5 | 1.26 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 80, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 0.99, out of sample 0.97, all 0.99.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 195 | 31 | -0.40 (-0.51, -0.30) | -11.0 (-15.1, -6.9) | -1.7 | -78.8 | 0.27 | 37 % | 29 % | 2.3 |
| Europe 08-13 | 143 | 37 | -0.32 (-0.44, -0.20) | -8.5 (-13.6, -3.4) | +0.7 | -45.7 | 0.36 | 40 % | 36 % | 2.3 |
| US 13-21 | 384 | 36 | -0.31 (-0.39, -0.22) | -7.6 (-11.0, -4.1) | +1.7 | -117.5 | 0.41 | 38 % | 32 % | 2.3 |
| late US 21-24 | 154 | 34 | -0.27 (-0.42, -0.13) | -3.9 (-9.0, +1.1) | +5.3 | -41.9 | 0.48 | 40 % | 36 % | 2.3 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 343 | 35 | -0.32 (-0.40, -0.24) | -7.8 (-11.2, -4.4) | +1.4 | -110.4 | 0.34 | 29 % | 40 % | 2.0 |
| in a range | 533 | 35 | -0.33 (-0.40, -0.25) | -7.9 (-10.7, -5.2) | +1.4 | -173.5 | 0.41 | 45 % | 29 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 451 | 39 | -0.25 (-0.33, -0.17) | -6.9 (-10.1, -3.7) | +2.4 | -111.7 | 0.50 | 38 % | 32 % | 2.5 |
| continuation pullback | 149 | 13 | -0.77 (-0.87, -0.67) | -13.0 (-15.8, -10.2) | -3.2 | -114.4 | 0.10 | 82 % | 11 % | 2.0 |
| rejection | 276 | 41 | -0.21 (-0.30, -0.11) | -6.6 (-10.8, -2.5) | +2.4 | -57.7 | 0.47 | 16 % | 46 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 205 | 28 | -0.48 (-0.58, -0.38) | -10.9 (-14.3, -7.6) | -1.5 | -99.4 | 0.22 | 52 % | 27 % | 2.2 |
| sell | 671 | 37 | -0.27 (-0.34, -0.21) | -6.9 (-9.5, -4.3) | +2.3 | -184.5 | 0.44 | 34 % | 35 % | 2.3 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 326, 1: 177, 2: 478, 3: 100, 4: 53, 5: 63, 6: 2, 7: 3. Mean 1.66 over every trade opened, 2.28 over the trades with a slice (2.22 out of sample).

How the builds ended: breakout add: 409; 5-minute decision: 197; stopped out: 168; 5 slices filled: 50; exit step taken: 34; trend continuation: 10; exit step taken (X5): 8.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 366. Pullback slices filled: 0. Re-entries filled: 80.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 876 | 37 | -7.0 (-10.1, -3.9) | -0.10913 | 10,470 |
| E2 | 699 | 25 | -9.0 (-11.4, -6.6) | -0.14033 | 10,739 |
| E3 | 221 | 30 | -7.1 (-12.0, -2.2) | -0.03703 | 9,836 |
| E4 | 121 | 27 | -7.4 (-14.3, -0.5) | -0.01900 | 9,213 |
| E5 | 68 | 22 | -7.9 (-16.4, +0.7) | -0.01000 | 8,578 |
| E6 | 5 | 0 | -11.2 (-11.8, -10.5) | -0.00119 | 11,892 |
| E7 | 3 | 0 | -12.4 (-14.0, -10.9) | -0.00108 | 14,867 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 299 | 39 | -7.1 (-13.4, -0.8) | -0.06536 | 15,253 |
| E2 | 259 | 24 | -9.8 (-14.3, -5.2) | -0.09025 | 15,312 |
| E3 | 62 | 18 | -14.6 (-23.3, -6.0) | -0.02890 | 15,707 |
| E4 | 27 | 19 | -16.5 (-30.8, -2.2) | -0.01493 | 15,143 |
| E5 | 12 | 17 | -20.3 (-39.3, -1.4) | -0.00847 | 14,868 |
| E6 | 3 | 0 | -11.3 (-12.3, -10.3) | -0.00098 | 14,867 |
| E7 | 2 | 0 | -12.7 (-15.2, -10.2) | -0.00096 | 18,585 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 366 | 17 | -9.0 (-11.8, -6.2) | -0.07487 | 11,393 |
| build | 1,547 | 36 | -7.3 (-9.5, -5.1) | -0.22728 | 10,137 |
| re-entry | 80 | 2 | -11.7 (-13.2, -10.2) | -0.01561 | 10,033 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 305 | 2.36 | 24,916 | 37 % |
| all, losers | 571 | 2.23 | 22,862 | 63 % |
| out of sample, winners | 108 | 2.25 | 35,105 | 37 % |
| out of sample, losers | 191 | 2.20 | 33,393 | 63 % |

Fees: 6982 % of the gross P&L (- out of sample). Net -0.27 B, max drawdown 0.27 B (out of sample: net -0.11 B, max drawdown 0.11 B).
<!-- playbook-replay-single:flow-gate-over-the-30-s-close:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:slice-cap-3-dca-both-ways:2026-10-07:2026-12-19:start -->
### slice cap 3 + DCA both ways, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **slice cap 3 + DCA both ways**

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
| slice_cap | **`3`** |
| breakout_ends_build | `True` |
| favour_adds | `False` |
| dca | **`both`** |
| gate_window | `decayed` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 568 | 34 | -0.33 (-0.40, -0.26) | -8.0 (-10.7, -5.3) | +1.4 | -188.7 | 0.40 | 45 % | 27 % | 2.3 |
| out of sample (11-26 on) | 278 | 37 | -0.27 (-0.38, -0.15) | -7.9 (-13.2, -2.6) | +1.2 | -73.7 | 0.49 | 38 % | 37 % | 2.4 |
| all | 846 | 35 | -0.31 (-0.37, -0.25) | -8.0 (-10.5, -5.5) | +1.4 | -262.4 | 0.43 | 43 % | 30 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,977 | 661 | 1,308 | -80.0 (-12.9), 10.0 | +228.0 (+33.1), 36.5 | 1.33 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 22, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 1.04, out of sample 1.08, all 1.06.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 185 | 28 | -0.42 (-0.54, -0.30) | -12.1 (-17.1, -7.1) | -2.7 | -78.3 | 0.29 | 47 % | 26 % | 2.4 |
| Europe 08-13 | 137 | 34 | -0.30 (-0.45, -0.15) | -9.2 (-14.9, -3.6) | +0.1 | -40.9 | 0.44 | 43 % | 28 % | 2.4 |
| US 13-21 | 376 | 37 | -0.30 (-0.38, -0.21) | -7.9 (-11.7, -4.1) | +1.4 | -111.2 | 0.43 | 41 % | 31 % | 2.3 |
| late US 21-24 | 148 | 37 | -0.22 (-0.38, -0.05) | -1.8 (-8.4, +4.8) | +7.5 | -31.9 | 0.59 | 42 % | 32 % | 2.4 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 317 | 36 | -0.32 (-0.40, -0.24) | -9.2 (-12.8, -5.5) | +0.0 | -101.2 | 0.34 | 31 % | 39 % | 2.1 |
| in a range | 529 | 34 | -0.30 (-0.39, -0.22) | -7.2 (-10.6, -3.9) | +2.2 | -161.2 | 0.47 | 50 % | 24 % | 2.5 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 446 | 38 | -0.24 (-0.33, -0.15) | -6.3 (-10.2, -2.5) | +3.0 | -105.4 | 0.54 | 43 % | 27 % | 2.5 |
| continuation pullback | 147 | 13 | -0.71 (-0.85, -0.58) | -12.1 (-16.7, -7.5) | -2.3 | -105.0 | 0.17 | 85 % | 9 % | 2.3 |
| rejection | 253 | 41 | -0.21 (-0.30, -0.11) | -8.5 (-12.6, -4.4) | +0.6 | -52.1 | 0.48 | 17 % | 47 % | 2.0 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 197 | 27 | -0.51 (-0.61, -0.40) | -12.6 (-16.3, -8.9) | -3.1 | -99.9 | 0.22 | 57 % | 24 % | 2.3 |
| sell | 649 | 37 | -0.25 (-0.32, -0.18) | -6.5 (-9.6, -3.5) | +2.7 | -162.6 | 0.51 | 39 % | 32 % | 2.4 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 324, 1: 125, 2: 311, 3: 410. Mean 1.69 over every trade opened, 2.34 over the trades with a slice (2.37 out of sample).

How the builds ended: 3 slices entered (slice cap): 383; breakout add: 315; stopped out: 114; 5-minute decision: 28; exit step taken: 5; trend continuation: 1.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 275. Pullback slices filled: 0. Re-entries filled: 22.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 846 | 38 | -6.6 (-9.8, -3.4) | -0.08740 | 10,353 |
| E2 | 721 | 27 | -8.3 (-11.1, -5.5) | -0.10964 | 10,545 |
| E3 | 410 | 35 | -7.3 (-11.4, -3.2) | -0.05734 | 10,251 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 278 | 40 | -5.8 (-13.1, +1.5) | -0.04865 | 15,268 |
| E2 | 252 | 27 | -8.0 (-13.8, -2.2) | -0.06147 | 15,354 |
| E3 | 130 | 34 | -9.6 (-17.8, -1.4) | -0.03768 | 15,840 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 275 | 15 | -10.9 (-13.0, -8.9) | -0.07022 | 11,325 |
| build | 1,680 | 37 | -6.7 (-8.9, -4.5) | -0.17897 | 10,265 |
| re-entry | 22 | 0 | -13.6 (-15.4, -11.7) | -0.00520 | 9,289 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 293 | 2.45 | 26,280 | 37 % |
| all, losers | 553 | 2.28 | 23,264 | 63 % |
| out of sample, winners | 102 | 2.43 | 38,919 | 39 % |
| out of sample, losers | 176 | 2.34 | 35,246 | 61 % |

Fees: 494 % of the gross P&L (501 % out of sample). Net -0.24 B, max drawdown 0.25 B (out of sample: net -0.08 B, max drawdown 0.08 B).
<!-- playbook-replay-single:slice-cap-3-dca-both-ways:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:dca-both-ways:2026-10-07:2026-12-19:start -->
### DCA both ways, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **DCA both ways**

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
| slice_cap | `None` |
| breakout_ends_build | `True` |
| favour_adds | `False` |
| dca | **`both`** |
| gate_window | `decayed` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 510 | 32 | -0.35 (-0.42, -0.28) | -8.4 (-11.2, -5.5) | +1.2 | -178.5 | 0.38 | 47 % | 23 % | 3.1 |
| out of sample (11-26 on) | 254 | 32 | -0.30 (-0.42, -0.17) | -9.0 (-14.8, -3.2) | +0.3 | -75.9 | 0.47 | 41 % | 31 % | 3.1 |
| all | 764 | 32 | -0.33 (-0.40, -0.27) | -8.6 (-11.3, -5.8) | +0.9 | -254.4 | 0.41 | 45 % | 26 % | 3.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,393 | 737 | 1,649 | -98.0 (-15.6), 15.5 | +273.0 (+38.6), 53.0 | 1.59 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 44, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.

Trade payoff (mean win / mean loss, bp): in sample 1.09, out of sample 1.26, all 1.16.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 176 | 23 | -0.49 (-0.61, -0.36) | -14.4 (-19.7, -9.0) | -4.8 | -85.5 | 0.25 | 52 % | 20 % | 3.2 |
| Europe 08-13 | 124 | 34 | -0.29 (-0.46, -0.13) | -8.4 (-14.8, -1.9) | +1.1 | -36.5 | 0.45 | 43 % | 24 % | 3.3 |
| US 13-21 | 336 | 35 | -0.31 (-0.41, -0.22) | -8.1 (-12.2, -4.0) | +1.3 | -105.4 | 0.42 | 43 % | 27 % | 3.0 |
| late US 21-24 | 128 | 35 | -0.21 (-0.40, -0.03) | -1.9 (-9.3, +5.5) | +7.4 | -27.1 | 0.61 | 43 % | 32 % | 3.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 287 | 35 | -0.31 (-0.40, -0.23) | -8.4 (-12.2, -4.6) | +0.8 | -90.1 | 0.35 | 31 % | 40 % | 2.4 |
| in a range | 477 | 31 | -0.34 (-0.43, -0.25) | -8.7 (-12.4, -4.9) | +1.0 | -164.3 | 0.44 | 54 % | 17 % | 3.6 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 399 | 35 | -0.27 (-0.37, -0.17) | -7.6 (-11.9, -3.3) | +2.0 | -106.4 | 0.52 | 47 % | 20 % | 3.7 |
| continuation pullback | 135 | 12 | -0.75 (-0.87, -0.63) | -13.2 (-18.0, -8.4) | -3.3 | -101.6 | 0.14 | 86 % | 7 % | 3.1 |
| rejection | 230 | 40 | -0.20 (-0.30, -0.11) | -7.5 (-11.7, -3.3) | +1.6 | -46.4 | 0.49 | 18 % | 47 % | 2.2 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 185 | 26 | -0.51 (-0.62, -0.40) | -12.2 (-16.1, -8.2) | -2.6 | -94.2 | 0.21 | 57 % | 23 % | 3.1 |
| sell | 579 | 34 | -0.28 (-0.35, -0.20) | -7.4 (-10.8, -4.1) | +2.0 | -160.2 | 0.49 | 41 % | 27 % | 3.1 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 300, 1: 112, 2: 282, 3: 52, 4: 41, 5: 269, 6: 7, 10: 1. Mean 2.25 over every trade opened, 3.13 over the trades with a slice (3.13 out of sample).

How the builds ended: breakout add: 285; 5 slices filled: 271; stopped out: 120; 5-minute decision: 75; exit step taken: 7; exit step taken (X5): 4; trend continuation: 2.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 251. Pullback slices filled: 0. Re-entries filled: 44.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 764 | 36 | -5.5 (-9.5, -1.4) | -0.05593 | 10,419 |
| E2 | 652 | 24 | -8.5 (-11.9, -5.2) | -0.09686 | 10,635 |
| E3 | 370 | 30 | -7.9 (-13.2, -2.7) | -0.04906 | 10,294 |
| E4 | 318 | 32 | -7.3 (-13.0, -1.7) | -0.04119 | 10,120 |
| E5 | 277 | 33 | -8.9 (-14.4, -3.5) | -0.05463 | 10,008 |
| E6 | 8 | 12 | -0.8 (-24.1, +22.5) | +0.00212 | 13,938 |
| E7 | 1 | 0 | -19.6 (-, -) | -0.00101 | 22,300 |
| E8 | 1 | 0 | -14.1 (-, -) | -0.00073 | 22,300 |
| E9 | 1 | 0 | -15.8 (-, -) | -0.00082 | 22,300 |
| E10 | 1 | 0 | -33.4 (-, -) | -0.00174 | 22,300 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 254 | 35 | -3.6 (-12.8, +5.6) | -0.02495 | 15,218 |
| E2 | 232 | 22 | -7.2 (-14.5, +0.1) | -0.04944 | 15,332 |
| E3 | 119 | 25 | -8.6 (-20.9, +3.6) | -0.02862 | 15,804 |
| E4 | 99 | 26 | -8.4 (-21.6, +4.8) | -0.02526 | 15,468 |
| E5 | 82 | 28 | -14.8 (-26.4, -3.3) | -0.04249 | 15,457 |
| E6 | 5 | 20 | +6.8 (-30.3, +43.9) | +0.00252 | 17,842 |
| E7 | 1 | 0 | -19.6 (-, -) | -0.00101 | 22,300 |
| E8 | 1 | 0 | -14.1 (-, -) | -0.00073 | 22,300 |
| E9 | 1 | 0 | -15.8 (-, -) | -0.00082 | 22,300 |
| E10 | 1 | 0 | -33.4 (-, -) | -0.00174 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| breakout add | 251 | 14 | -10.8 (-13.0, -8.6) | -0.06534 | 11,490 |
| build | 2,098 | 33 | -6.8 (-9.1, -4.5) | -0.22452 | 10,250 |
| re-entry | 44 | 2 | -12.0 (-16.5, -7.5) | -0.00998 | 11,486 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 246 | 3.29 | 34,759 | 34 % |
| all, losers | 518 | 3.06 | 31,550 | 66 % |
| out of sample, winners | 82 | 3.13 | 50,496 | 34 % |
| out of sample, losers | 172 | 3.13 | 47,323 | 66 % |

Fees: 407 % of the gross P&L (398 % out of sample). Net -0.29 B, max drawdown 0.29 B (out of sample: net -0.09 B, max drawdown 0.09 B).
<!-- playbook-replay-single:dca-both-ways:2026-10-07:2026-12-19:end -->
