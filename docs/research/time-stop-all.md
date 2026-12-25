<!-- playbook-replay-single:time-stop-on-every-slice-at-2-closes:2026-10-07:2026-12-19:start -->
### time stop on every slice at 2 closes, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **time stop on every slice at 2 closes**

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
| time_stop_all | **`2`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 744 | 25 | -0.35 (-0.40, -0.31) | -9.0 (-10.6, -7.5) | +0.5 | -263.8 | 0.25 | 23 % | 25 % | 1.8 |
| out of sample (11-26 on) | 335 | 27 | -0.31 (-0.38, -0.25) | -11.1 (-14.1, -8.2) | -1.8 | -104.6 | 0.29 | 15 % | 28 % | 1.9 |
| all | 1,079 | 25 | -0.34 (-0.38, -0.30) | -9.7 (-11.1, -8.3) | -0.2 | -368.5 | 0.26 | 20 % | 26 % | 1.9 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,010 | 470 | 1,530 | -32.5 (-4.9), 0.5 | +221.5 (+32.4), 29.5 | 1.73 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 81, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0. Slices closed by the time stop on every slice (2 closes): 517 (-0.10001 BTC).
<!-- playbook-replay-single:time-stop-on-every-slice-at-2-closes:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:time-stop-on-every-slice-at-3-closes:2026-10-07:2026-12-19:start -->
### time stop on every slice at 3 closes, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **time stop on every slice at 3 closes**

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
| time_stop_all | **`3`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 688 | 27 | -0.35 (-0.40, -0.30) | -9.1 (-10.8, -7.4) | +0.4 | -244.0 | 0.27 | 26 % | 28 % | 2.0 |
| out of sample (11-26 on) | 320 | 31 | -0.30 (-0.38, -0.22) | -10.2 (-13.7, -6.8) | -1.0 | -96.2 | 0.35 | 19 % | 32 % | 2.0 |
| all | 1,008 | 29 | -0.34 (-0.38, -0.29) | -9.5 (-11.1, -7.9) | -0.1 | -340.2 | 0.29 | 24 % | 29 % | 2.0 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,001 | 509 | 1,479 | -40.5 (-6.1), 1.0 | +215.5 (+31.3), 28.0 | 1.63 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 80, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0. Slices closed by the time stop on every slice (3 closes): 397 (-0.08476 BTC).
<!-- playbook-replay-single:time-stop-on-every-slice-at-3-closes:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:last-exit-to-the-next-range-time-stop-on-every-slice-at-3-closes:2026-10-07:2026-12-19:start -->
### last exit to the next range + time stop on every slice at 3 closes, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **last exit to the next range + time stop on every slice at 3 closes**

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
| runner_to_next_range | **`True`** |
| time_stop_all | **`3`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 563 | 26 | -0.36 (-0.42, -0.30) | -8.6 (-10.9, -6.4) | +0.8 | -202.6 | 0.29 | 27 % | 26 % | 2.0 |
| out of sample (11-26 on) | 301 | 30 | -0.31 (-0.39, -0.24) | -10.5 (-14.0, -7.1) | -1.3 | -94.7 | 0.33 | 19 % | 32 % | 2.1 |
| all | 864 | 28 | -0.34 (-0.39, -0.30) | -9.3 (-11.2, -7.4) | +0.0 | -297.3 | 0.31 | 24 % | 28 % | 2.0 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,741 | 423 | 1,353 | -36.5 (-5.7), 1.0 | +204.0 (+31.3), 39.5 | 1.76 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 101, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 5. Slices closed by the time stop on every slice (3 closes): 330 (-0.07537 BTC).
<!-- playbook-replay-single:last-exit-to-the-next-range-time-stop-on-every-slice-at-3-closes:2026-10-07:2026-12-19:end -->
