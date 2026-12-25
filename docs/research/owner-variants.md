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
<!-- playbook-replay-single:baseline:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:negative-gamma-buys-on-flow-150-000-usd:2026-10-07:2026-12-19:start -->
### negative-gamma buys on flow ≥ 150,000 USD, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **negative-gamma buys on flow ≥ 150,000 USD**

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
| negative_gamma_buys | **`flow`** |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | `None` |
| runner_to_next_range | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 648 | 35 | -0.34 (-0.40, -0.28) | -8.5 (-10.8, -6.2) | +0.9 | -219.7 | 0.36 | 42 % | 30 % | 2.3 |
| out of sample (11-26 on) | 342 | 36 | -0.31 (-0.40, -0.22) | -11.6 (-15.6, -7.6) | -2.6 | -106.5 | 0.40 | 32 % | 37 % | 2.2 |
| all | 990 | 35 | -0.33 (-0.38, -0.28) | -9.6 (-11.6, -7.5) | -0.3 | -326.2 | 0.37 | 39 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,266 | 698 | 1,571 | -67.0 (-10.7), 5.5 | +229.0 (+33.3), 31.0 | 1.31 |

Negative-gamma buys opened on the flow: 151 trades (-0.11235 BTC). Re-entries filled: 97, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 0.
<!-- playbook-replay-single:negative-gamma-buys-on-flow-150-000-usd:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:re-entry-stop-50-points:2026-10-07:2026-12-19:start -->
### re-entry stop ≥ 50 points, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **re-entry stop ≥ 50 points**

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
| reentry_min_stop_points | **`50.0`** |
| runner_to_next_range | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 573 | 35 | -0.34 (-0.40, -0.27) | -7.7 (-10.1, -5.3) | +1.7 | -192.7 | 0.37 | 42 % | 30 % | 2.3 |
| out of sample (11-26 on) | 287 | 38 | -0.27 (-0.37, -0.17) | -8.3 (-12.6, -4.1) | +0.7 | -77.9 | 0.45 | 31 % | 39 % | 2.3 |
| all | 860 | 36 | -0.31 (-0.37, -0.26) | -7.9 (-10.1, -5.8) | +1.4 | -270.5 | 0.39 | 38 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,981 | 630 | 1,345 | -61.0 (-10.3), 6.5 | +232.0 (+33.5), 31.5 | 1.38 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 86, their stop moved by the floor: 79. Trades whose last exit aimed at the next range: 0.
<!-- playbook-replay-single:re-entry-stop-50-points:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:last-exit-to-the-next-range:2026-10-07:2026-12-19:start -->
### last exit to the next range, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **last exit to the next range**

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

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 477 | 34 | -0.34 (-0.42, -0.27) | -7.3 (-10.1, -4.5) | +2.0 | -163.7 | 0.37 | 42 % | 30 % | 2.3 |
| out of sample (11-26 on) | 247 | 35 | -0.28 (-0.39, -0.18) | -8.8 (-13.3, -4.3) | +0.3 | -69.9 | 0.44 | 32 % | 38 % | 2.4 |
| all | 724 | 34 | -0.32 (-0.38, -0.26) | -7.8 (-10.2, -5.4) | +1.4 | -233.6 | 0.40 | 38 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,685 | 497 | 1,235 | -53.0 (-8.2), 6.0 | +217.5 (+32.4), 38.5 | 1.61 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 105, their stop moved by the floor: 0. Trades whose last exit aimed at the next range: 8.
<!-- playbook-replay-single:last-exit-to-the-next-range:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:negative-gamma-buys-on-flow-150-000-usd-re-entry-stop-50-points-last-exit-to-the-next-range:2026-10-07:2026-12-19:start -->
### negative-gamma buys on flow ≥ 150,000 USD + re-entry stop ≥ 50 points + last exit to the next range, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **negative-gamma buys on flow ≥ 150,000 USD + re-entry stop ≥ 50 points + last exit to the next range**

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
| negative_gamma_buys | **`flow`** |
| negative_gamma_min_net_usd | `150000.0` |
| reentry_min_stop_points | **`50.0`** |
| runner_to_next_range | **`True`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 541 | 34 | -0.34 (-0.41, -0.28) | -8.2 (-10.8, -5.6) | +1.1 | -186.5 | 0.36 | 41 % | 31 % | 2.3 |
| out of sample (11-26 on) | 249 | 35 | -0.30 (-0.41, -0.20) | -12.8 (-17.7, -7.9) | -3.8 | -75.9 | 0.41 | 31 % | 37 % | 2.3 |
| all | 790 | 34 | -0.33 (-0.39, -0.27) | -9.6 (-12.0, -7.3) | -0.4 | -262.3 | 0.38 | 38 % | 33 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,829 | 548 | 1,329 | -56.5 (-9.3), 6.5 | +217.0 (+31.9), 37.8 | 1.44 |

Negative-gamma buys opened on the flow: 128 trades (-0.10023 BTC). Re-entries filled: 104, their stop moved by the floor: 95. Trades whose last exit aimed at the next range: 7.
<!-- playbook-replay-single:negative-gamma-buys-on-flow-150-000-usd-re-entry-stop-50-points-last-exit-to-the-next-range:2026-10-07:2026-12-19:end -->
