# Five slices a trade: what blocks the next slice, and variants toward 5 (#327)

Research only. The live bot is unchanged. Turning on any variant is the owner's tier-2 call (E4 §3, `decisions/2026-12-18-dca-entries-and-swing-stop.md`).

**Verdict: the variants do reach 5 slices, but they cost money. More slices add size, not P&L.**
- **A+B+C+D fills 5 slices in 67 % of the trades that fill** (16.6 % today). Over the 74 days it nets **−0.438 BTC, against −0.194 BTC** for today's rules with the slip modelled (R). That is **0.24 BTC more lost (2.3×)**. The drawdown doubles, from 0.22 B to 0.44 B. Out of sample it is −0.280 against −0.074 BTC.
- **A+B is the cheapest variant past 50 %.** It fills 5 slices in 55 % of the trades, at −0.323 BTC (**0.13 BTC more lost**) and a drawdown of 0.37 B.
- Every slice number, E1 to E5, loses 6-9 bp net of fees in every run. A sixth or a fifth slice does not change the edge. It multiplies the notional at the same negative edge. The win rate stays near 40-42 %, the payoff falls from 0.92 to 0.75-0.81, and the total P&L falls in proportion to the size.
- **The extra wins do not pay for the extra losses.** The owner's premise ("this adds losses, it also adds wins") holds in count, but not in BTC.

## Why the live trades fill 1 slice

**The DCA order is what blocks the next slice, live and in the replay.** On today's rules with the slip modelled (R), after E1 has filled:

| blocker (one per 30 s close that placed nothing) | live 24-27/12 (all closes) | replay R, before E1 | replay R, after E1 | R: builds it blocked at least once | R: builds where it blocked most |
|---|---|---|---|---|---|
| the DCA order (a close not beyond the previous fill) | 210 | – | 10,996 | 701 | **544** (64 % of the builds with E1) |
| the flow gate no-go | 110 (+110 stops cancelled) | 941 | 2,172 | 568 | 154 |
| outside the range and its edge | 58 | 195 | 1,367 | 225 | 80 |
| at or beyond the trade's stop | 59 | 691 | 0 | – | – |
| price passed the trigger beyond the 2 USD slip | 83 refusals | 333 | 289 | 194 | 4 |
| refused by C2 / C10 | – | 66 (C10) | 32 | 9 | 0 |
| nothing (the build ended before any close blocked) | | | | | 64 |

- **The replay ranks the blockers as live does:** first the DCA order, then the gate, then the edge.
- **The key observation in the issue holds.**
  - A trade going our way never sees a close beyond its previous fill, so it stays at 1 slice.
  - A trade going against us fills down to its stop. Losers carry the size.
  - Before E1, the blockers are the gate and the stop: a decision whose close is at or beyond the stop never fills.
- **How the builds end** (R, 846 trades that filled):
  - a 5-minute decision "close between the wall ranges": 272 (live 11);
  - stopped out: 185 (live 7);
  - exit step taken: 114 + 23 (X5);
  - "negative gamma, no buys": 98 (live 5);
  - 5 slices filled: 82;
  - the other side's signal: 34.
- **The slip refusal was not modelled before:** the replay placed every slice at its close. The new option `slip_refusal` reads the price `slip_latency_s` (1 s) into the next bar, from the 1 s bars. A slice passed beyond its 4-tick limit is refused. One passed within the limit is sent late and fills, and a move to a passed trigger is skipped.
  - **It explains a small part.** Trades at 1 slice go from 302 to 342 (35 % → 40 % of the filled ones), 5+ slices from 16.6 % to 13.4 %, and the mean from 2.51 to 2.33. Net BTC barely moves (−0.220 → −0.194).
  - With 3 s of latency (R3), 1 slice stays at 40 %, the slip refusals rise from 622 to 957, and E [bp] falls to −6.5.
- **The rest of the live gap** is 66 % of live trades at 1 slice (27 of 41 that filled) against the replay's 40 %. Three things live has that the replay does not model:
  - **The gate is read every second live.** The live gate cancelled 110 working stops. A stop placed when the gate turns go mid-bar sits at a stale 30 s close, which is where most of the 83 live slip refusals come from. The replay reads the gate only at the 30 s closes (#304 D).
  - **60 stale-candle refusals and 28 connection refusals.**
  - **Only 4 days live**, against 74 replayed.
- **Since v3.35 the breakout add is gone.** The live tally's 17 builds ended by the add do not recur; the replay runs v3.35's rules.

## The variants

All runs: `playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live` (U1, the bot's rules), C3-C5 out of the way, net of fees. Out of sample is 11-26 on. Every variant below includes the slip refusal (R) so the slip matters, and is compared with R. **The runs are counted as variants: 10** (the baseline, R, R3, A, B, C, D, A+B, A+B+C, A+B+C+D).

| Run | Options | What it tests |
|---|---|---|
| baseline | – | today's rules, the slip not modelled (the replay as before) |
| R | `slip_refusal` | today's rules with the order client's 2-point slip refusal (#216) |
| R3 | `slip_refusal`, `slip_latency_s=3` | the same, the order 3 s after the close |
| A | R + `dca="both"` (#304's E) | no DCA order: any 30 s close in the zone with the gate go, either direction |
| B | R + `slip_pct=0.0002` | a 0.02 % slip (about 10 USD at 50,000) instead of 4 ticks (2 USD) |
| C | R + `between_keeps_build` | a 5-minute "close between the wall ranges" does not end the build |
| D | R + `favour_until_x1` | the zone's favour side reaches the first resting exit (X1) once E1 is in |
| A+B, A+B+C, A+B+C+D | the combinations | |

### Results, 2026-10-07 → 2026-12-19 (backtest, run 2026-12-27)

The shares are over the trades that filled.

| Run | trades | 1 slice | **≥ 5 slices** | slices / trade | E [bp] a trade (95 % CI) | bp a slice | **net BTC** | out of sample: bp (n), BTC | win % | payoff | max DD (B) | buys: n, bp | sells: n, bp |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 874 | 35 % | 16.6 % | 2.51 | −5.4 (−7.8, −3.0) | −6.4 | −0.220 | −5.8 (282), −0.097 | 42 | 0.92 | 0.24 | 206, −10.6 | 668, −3.8 |
| **R** | 846 | 40 % | 13.4 % | 2.33 | −5.4 (−7.9, −2.9) | −6.6 | **−0.194** | −4.8 (277), −0.074 | 42 | 0.92 | 0.22 | 200, −9.9 | 646, −3.9 |
| R3 | 829 | 40 % | 12.9 % | 2.31 | −6.5 (−9.0, −4.0) | −7.4 | −0.254 | −7.4 (268), −0.139 | 41 | 0.89 | 0.24 | 190, −11.7 | 639, −4.9 |
| A | 823 | 18 % | 48.1 % | 3.59 | −8.6 (−11.0, −6.1) | −7.7 | −0.382 | −7.6 (278), −0.182 | 42 | 0.75 | 0.38 | 195, −11.7 | 628, −7.6 |
| B | 875 | 35 % | 16.8 % | 2.49 | −5.7 (−8.1, −3.3) | −6.4 | −0.218 | −5.9 (285), −0.096 | 42 | 0.92 | 0.24 | 205, −10.7 | 670, −4.2 |
| C | 849 | 33 % | 21.8 % | 2.70 | −5.8 (−8.3, −3.4) | −8.1 | −0.349 | −5.9 (281), −0.224 | 42 | 0.91 | 0.31 | 210, −10.9 | 639, −4.2 |
| D | 846 | 40 % | 13.4 % | 2.33 | identical to R | | −0.194 | | | | | | |
| A+B | 844 | 16 % | **55.3 %** | 3.81 | −8.2 (−10.7, −5.7) | −6.9 | −0.323 | −7.7 (288), −0.147 | 40 | 0.81 | 0.37 | 196, −12.5 | 648, −6.9 |
| A+B+C | 821 | 15 % | 62.4 % | 3.99 | −9.1 (−11.6, −6.5) | −8.1 | −0.460 | −9.5 (272), −0.283 | 40 | 0.77 | 0.46 | 208, −13.6 | 613, −7.5 |
| A+B+C+D | 808 | 13 % | **66.7 %** | 4.10 | −9.3 (−11.9, −6.6) | −7.3 | −0.438 | −9.8 (267), −0.280 | 39 | 0.79 | 0.44 | 204, −14.5 | 604, −7.5 |

- "bp a slice" is the mean of each slice's net bp of its own notional.
- "E [bp] a trade" is each trade's net over its notional, averaged over trades.
- **Payoff** is the mean win over the mean loss, in bp.
- **Max DD** is in B, each trade over its day's B, in the order the trades closed. Every run stays well inside the −1 B day and −3 B week limits, but the variants double it.

**The slice distribution** (every trade the decisions opened, 0 = no slice filled):

| Run | 0 | 1 | 2 | 3 | 4 | 5 | 6+ |
|---|---|---|---|---|---|---|---|
| baseline | 320 | 302 | 214 | 144 | 69 | 135 | 10 |
| R | 342 | 342 | 205 | 114 | 72 | 103 | 10 |
| A | 336 | 151 | 106 | 94 | 76 | 383 | 13 |
| B | 326 | 307 | 221 | 135 | 65 | 137 | 10 |
| C | 212 | 277 | 185 | 114 | 88 | 175 | 10 |
| A+B | 310 | 136 | 79 | 88 | 74 | 452 | 15 |
| A+B+C | 206 | 122 | 58 | 64 | 65 | 500 | 12 |
| A+B+C+D | 205 | 108 | 50 | 56 | 55 | 526 | 13 |

(6+ are re-entries and pullback slices after the build ended.)

**P&L by slice number** (net bp of the slice's notional, n; all days):

| Run | E1 | E2 | E3 | E4 | E5 |
|---|---|---|---|---|---|
| R | −6.4 (846) | −7.6 (504) | −7.6 (299) | −4.6 (185) | −4.7 (113) |
| A | −7.4 (823) | −6.9 (672) | −9.0 (566) | −8.3 (472) | −7.5 (396) |
| A+B | −8.0 (844) | −5.9 (708) | −5.9 (629) | −6.8 (541) | −7.2 (467) |
| A+B+C+D | −8.1 (808) | −6.6 (700) | −6.7 (650) | −7.5 (594) | −7.5 (539) |

### Reading

- **A, no DCA order, is the lever: 13 % → 48 % at 5 slices.** It removes the blocker that stopped 64 % of the builds. The added slices are on the winning side too, so losers no longer carry the size. But they still lose 7-9 bp each. The DCA's later slices lost less (E4-E5 −4.6/−4.7 bp in R) (the replay does not say why: they are few and fill near the stop). Net: −0.382 BTC against −0.194, and the payoff falls from 0.92 to 0.75.
- **B, the 0.02 % slip, removes most refusals** (622 → 100, R → B), and it barely changes the result: +0.024 BTC against R, the counts back near the unmodelled baseline. With A it adds 7 points of 5-slice share (48 → 55 %) and is the only addition that does not cost: A+B is −0.323 against A's −0.382. **The slip is cheap. Widening it costs a few points of fill price, and it is the one change worth a look alone.**
- **C, the build surviving "between the ranges"**: 272 builds no longer end there. 5+ slices rise to 22 %, at −0.349 BTC, of which −0.224 out of sample, the worst in that split. The slices it adds come after the price has left the range, where the trade is often already beyond its thesis: E2 −9.4 bp. A side effect: 400 decisions see the walls go stale (C10) while the build waits.
- **D alone changes nothing:** with the DCA order, a slice in the trade's favour is never placed. With A+B+C it adds 4 points (62 → 67 %) and is the only addition that improves BTC (−0.460 → −0.438): the in-favour slices near X1 lose less.
- **Buys** lose in every run, and lose more with more slices (−9.9 → −14.5 bp). **Sells** fall from −3.9 to −7.5 bp.
- **Out of sample** every combination is worse than R (−4.8 bp, −0.074 BTC): −7.7 to −9.8 bp, −0.147 to −0.283 BTC. The CIs of a trade's bp overlap, but the BTC totals do not reverse anywhere.

**Against #307** (`slice-building.md`): there, E without the cap (the DCA both ways, v3.34's rules with the breakout add) reached 3.13 slices at −9.0 bp out of sample. The conclusion is the same here, on v3.35 / U1: the entries' edge is negative net of fees (−6 to −9 bp a slice), so every rule that fills more slices loses more BTC. The way to more slices that pays is a better entry, not a looser build.

## What would change it

- **The fees.** Gross of fees R makes +3.6 bp a trade and A+B+C+D +0.1 bp. The fees are 3.0× R's gross P&L and 5.4× A+B+C+D's. The taker entry (0.05 %) is the loss. A maker entry at 5 slices (`maker-orders.md`) is the test that could turn more slices into more P&L.
- **A per-second gate in the replay.** The 1 s flow (`Series.flow1s`, #309) now exists. Replaying the gate every second would model the live cancels and the stale-close placements, the rest of the live 1-slice gap.

## Reproduce

```sh
nice -n 19 adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live \
  [--slip-refusal [--slip-latency-s 3]] [--dca both] [--slip-pct 0.0002] [--between-keeps-build] \
  [--favour-until-x1] --report docs/research/five-slices.md
```

Each run took about 75-80 s, one at a time. Runs went after `scripts/deploy.sh guard` reported quiet, or, from D on, with the bot paused and flat (`adl-bot status`), as the PM allowed. The baseline's sidecar is `five-slices-baseline-2026-10-07-2026-12-19.json`, because the shared `playbook-replay-single-pullback-slices-live-…json` belongs to #304. The new options live in `research/playbook_replay.py` and are tested in `tests/test_research_five_slices.py`. Every per-run block below adds "What blocked the next slice (#327)".

## The runs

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | `False` |
| slip_latency_s | `1` |
| slip_pct | `None` |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 592 | 42 | -0.26 (-0.34, -0.18) | -5.2 (-7.7, -2.7) | +3.9 | -153.4 | 0.50 | 48 % | 41 % | 2.6 |
| out of sample (11-26 on) | 282 | 44 | -0.23 (-0.34, -0.11) | -5.8 (-11.0, -0.6) | +2.9 | -63.8 | 0.58 | 52 % | 45 % | 2.4 |
| all | 874 | 42 | -0.25 (-0.31, -0.18) | -5.4 (-7.8, -3.0) | +3.6 | -217.3 | 0.53 | 49 % | 42 % | 2.5 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,190 | 965 | 1,411 | -90.5 (-13.6), 17.0 | +152.5 (+21.5), 27.5 | 0.89 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 121, their stop moved by the floor: 120. Trades whose last exit aimed at the next range: 0.

First exit filled in 367 of 874 trades (42%), median +24.2 bp from its slice's entry. Fees 0.32428 BTC on a gross +0.10446 BTC (310% of the gross P&L; 9.0 bp a trade). Exit fills: 401 maker (resting limits, no fee), 269 taker (at market); stops 1411, close-alls 109. At least one exit before the target range: 318 trades (36%). Giveback: 20 of the 137 trades that were +1 R or more ended <= 0 (15%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 145 | 46 | -0.21 (-0.34, -0.08) | -2.6 (-6.8, +1.6) | +6.8 | -30.5 | 0.54 | 41 % | 39 % | 2.5 |
| Q2: 22-42 bp | 160 | 43 | -0.30 (-0.42, -0.18) | -7.4 (-12.0, -2.9) | +1.8 | -47.7 | 0.42 | 48 % | 39 % | 2.5 |
| Q3: 42-84 bp | 241 | 47 | -0.24 (-0.35, -0.13) | -4.4 (-8.4, -0.4) | +4.3 | -56.9 | 0.52 | 47 % | 50 % | 2.6 |
| Q4: >= 84 bp | 321 | 37 | -0.25 (-0.37, -0.12) | -6.4 (-11.4, -1.4) | +2.5 | -78.7 | 0.57 | 55 % | 40 % | 2.4 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 13 | 54 | -0.05 (-0.60, +0.51) | -0.2 (-22.2, +21.7) | +8.9 | -0.6 | 0.90 | 46 % | 38 % | 2.7 |
| Q3: 42-84 bp | 107 | 55 | -0.18 (-0.32, -0.03) | -2.4 (-8.9, +4.0) | +6.0 | -18.9 | 0.59 | 42 % | 56 % | 2.5 |
| Q4: >= 84 bp | 161 | 35 | -0.27 (-0.44, -0.09) | -8.5 (-16.3, -0.6) | +0.4 | -43.3 | 0.56 | 59 % | 38 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 441 | 41 | -0.27 (-0.37, -0.18) | -6.1 (-9.2, -3.0) | +2.9 | -120.5 | 0.49 | 50 % | 41 % | 2.6 |
| gap >= 42 bp | 294 | 40 | -0.25 (-0.37, -0.13) | -5.1 (-9.1, -1.0) | +3.8 | -73.4 | 0.54 | 51 % | 43 % | 2.6 |
| gap >= 84 bp | 160 | 39 | -0.22 (-0.40, -0.04) | -4.3 (-10.5, +1.9) | +4.6 | -35.4 | 0.59 | 50 % | 41 % | 2.6 |

Trade payoff (mean win / mean loss, bp): in sample 0.91, out of sample 0.92, all 0.92.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 198 | 36 | -0.36 (-0.48, -0.23) | -9.3 (-13.7, -4.9) | -0.2 | -70.7 | 0.38 | 54 % | 37 % | 2.4 |
| Europe 08-13 | 136 | 40 | -0.30 (-0.45, -0.15) | -8.1 (-13.8, -2.4) | +0.9 | -40.9 | 0.45 | 51 % | 39 % | 2.6 |
| US 13-21 | 391 | 44 | -0.21 (-0.31, -0.11) | -4.6 (-8.5, -0.8) | +4.3 | -83.5 | 0.58 | 49 % | 44 % | 2.5 |
| late US 21-24 | 149 | 48 | -0.15 (-0.31, +0.01) | +0.2 (-5.4, +5.9) | +9.1 | -22.1 | 0.68 | 44 % | 46 % | 2.6 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 345 | 45 | -0.26 (-0.35, -0.16) | -7.0 (-10.8, -3.2) | +1.9 | -88.4 | 0.48 | 46 % | 47 % | 2.4 |
| in a range | 529 | 40 | -0.24 (-0.33, -0.16) | -4.4 (-7.5, -1.3) | +4.7 | -128.9 | 0.55 | 51 % | 39 % | 2.6 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 455 | 45 | -0.18 (-0.27, -0.09) | -3.2 (-6.7, +0.3) | +5.7 | -81.0 | 0.64 | 45 % | 43 % | 2.6 |
| continuation pullback | 137 | 15 | -0.65 (-0.81, -0.50) | -10.8 (-14.7, -6.9) | -1.2 | -89.6 | 0.22 | 84 % | 15 % | 2.1 |
| rejection | 282 | 51 | -0.17 (-0.27, -0.06) | -6.3 (-10.8, -1.9) | +2.4 | -46.7 | 0.61 | 39 % | 53 % | 2.5 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 206 | 33 | -0.50 (-0.60, -0.40) | -10.6 (-14.3, -6.9) | -1.3 | -102.6 | 0.22 | 62 % | 34 % | 2.5 |
| sell | 668 | 45 | -0.17 (-0.25, -0.09) | -3.8 (-6.7, -0.9) | +5.1 | -114.7 | 0.65 | 46 % | 44 % | 2.5 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 223 | 43 | -0.27 (-0.39, -0.16) | -6.7 (-11.3, -2.2) | +2.0 | -61.3 | 0.48 | 51 % | 45 % | 2.6 |
| < 50 bp | 420 | 45 | -0.25 (-0.33, -0.18) | -4.6 (-7.3, -1.9) | +4.6 | -106.7 | 0.48 | 45 % | 42 % | 2.6 |
| > 100 bp | 224 | 37 | -0.20 (-0.37, -0.04) | -5.5 (-11.9, +0.8) | +3.3 | -45.8 | 0.64 | 54 % | 40 % | 2.3 |
| no next range | 7 | 14 | -0.49 (-1.49, +0.50) | -5.8 (-25.1, +13.5) | +3.9 | -3.4 | 0.43 | 86 % | 14 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 78 | 38 | -0.18 (-0.45, +0.09) | -7.9 (-20.6, +4.9) | +0.8 | -14.1 | 0.69 | 58 % | 40 % | 2.1 |
| low (<= 45) | 485 | 42 | -0.24 (-0.33, -0.16) | -4.6 (-7.4, -1.8) | +4.6 | -117.8 | 0.53 | 47 % | 40 % | 2.6 |
| mid (45-70) | 311 | 44 | -0.27 (-0.37, -0.18) | -6.0 (-10.1, -2.0) | +2.7 | -85.4 | 0.48 | 51 % | 46 % | 2.5 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 320, 1: 302, 2: 214, 3: 144, 4: 69, 5: 135, 6: 4, 7: 1, 8: 2, 9: 1, 10: 1, 11: 1. Mean 1.83 over every trade opened, 2.51 over the trades with a slice (2.36 out of sample).

How the builds ended: 5-minute decision: 414; stopped out: 203; exit step taken: 119; 5 slices filled: 103; exit step taken (X5): 18; trend continuation: 17.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 29. Re-entries filled: 121.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 874 | 41 | -7.4 (-10.7, -4.2) | -0.09450 | 10,221 |
| E2 | 572 | 47 | -5.9 (-9.1, -2.7) | -0.05894 | 10,200 |
| E3 | 358 | 46 | -5.9 (-9.5, -2.3) | -0.03794 | 9,778 |
| E4 | 214 | 47 | -5.5 (-10.3, -0.7) | -0.01994 | 9,411 |
| E5 | 145 | 45 | -4.0 (-10.3, +2.2) | -0.00871 | 9,072 |
| E6 | 10 | 40 | -7.8 (-32.1, +16.4) | -0.00104 | 10,405 |
| E7 | 6 | 33 | -2.6 (-43.1, +37.8) | -0.00212 | 8,668 |
| E8 | 5 | 60 | +34.2 (-30.6, +99.0) | +0.00530 | 8,916 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.3 (-35.7, -34.9) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 282 | 43 | -5.1 (-13.4, +3.2) | -0.03766 | 14,841 |
| E2 | 193 | 48 | -4.6 (-11.4, +2.2) | -0.02950 | 14,579 |
| E3 | 103 | 47 | -6.0 (-13.6, +1.7) | -0.02066 | 14,507 |
| E4 | 51 | 47 | -5.3 (-18.3, +7.6) | -0.01045 | 14,139 |
| E5 | 31 | 45 | -1.3 (-19.6, +17.0) | -0.00166 | 14,868 |
| E6 | 3 | 33 | -0.1 (-69.4, +69.2) | -0.00065 | 17,347 |
| E7 | 1 | 0 | -35.4 (-, -) | -0.00153 | 22,300 |
| E8 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 2,040 | 44 | -6.6 (-8.4, -4.8) | -0.21968 | 10,000 |
| pullback slice | 29 | 62 | +3.3 (-11.8, +18.4) | +0.00272 | 10,379 |
| re-entry | 121 | 39 | -4.4 (-12.2, +3.4) | -0.00286 | 9,366 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 622 | 45 | -5.8 (-10.4, -1.2) | -0.10889 | 14,718 |
| pullback slice | 11 | 73 | +5.2 (-11.5, +22.0) | +0.00313 | 14,191 |
| re-entry | 32 | 47 | +12.4 (-6.9, +31.7) | +0.00918 | 14,403 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 370 | 2.58 | 26,113 | 44 % |
| all, losers | 504 | 2.45 | 24,154 | 56 % |
| out of sample, winners | 123 | 2.50 | 37,140 | 47 % |
| out of sample, losers | 159 | 2.25 | 32,727 | 53 % |

Fees: 310 % of the gross P&L (230 % out of sample). Net -0.24 B, max drawdown 0.24 B (out of sample: net -0.04 B, max drawdown 0.05 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 145 of 874 (17 %); 5 of the build's own: 108.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 11,472 | 737 | 581 |
| the flow gate no-go | 650 | 1,996 | 561 | 147 |
| outside the range and its edge | 164 | 1,354 | 234 | 78 |
| refused by C2 | 0 | 28 | 7 | 0 |
| refused by C10 | 66 | 1 | 1 | 0 |
| at or beyond the stop | 616 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 68 |

How the builds ended, in detail: 5-minute decision: close between the wall ranges: 264; stopped out: 203; exit step taken: 119; 5 slices filled: 103; 5-minute decision: negative gamma, no buys: 96; 5-minute decision: the other side's signal: 34; exit step taken (X5): 18; trend continuation: 17; 5-minute decision: other: 15; 5-minute decision: inside or rejected at both sides: 5.

Slip (#216): slices sent late within the slip 0, moves skipped 0 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327:2026-10-07:2026-12-19:start -->
### pullback slices live + the slip refusal modelled (#327), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + the slip refusal modelled (#327)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | `None` |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 569 | 42 | -0.27 (-0.34, -0.20) | -5.7 (-8.3, -3.0) | +3.4 | -152.9 | 0.48 | 48 % | 41 % | 2.4 |
| out of sample (11-26 on) | 277 | 43 | -0.20 (-0.34, -0.07) | -4.8 (-10.2, +0.6) | +4.0 | -56.3 | 0.63 | 53 % | 44 % | 2.2 |
| all | 846 | 42 | -0.25 (-0.31, -0.18) | -5.4 (-7.9, -2.9) | +3.6 | -209.3 | 0.53 | 50 % | 42 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,973 | 843 | 1,268 | -93.0 (-14.0), 17.5 | +156.0 (+21.8), 27.5 | 0.95 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 122, their stop moved by the floor: 121. Trades whose last exit aimed at the next range: 0.

First exit filled in 352 of 846 trades (42%), median +24.0 bp from its slice's entry. Fees 0.29122 BTC on a gross +0.09683 BTC (301% of the gross P&L; 8.9 bp a trade). Exit fills: 365 maker (resting limits, no fee), 243 taker (at market); stops 1268, close-alls 97. At least one exit before the target range: 297 trades (35%). Giveback: 21 of the 122 trades that were +1 R or more ended <= 0 (17%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 139 | 44 | -0.21 (-0.35, -0.08) | -3.2 (-8.1, +1.6) | +6.2 | -29.8 | 0.52 | 40 % | 40 % | 2.4 |
| Q2: 22-42 bp | 157 | 44 | -0.32 (-0.44, -0.20) | -7.7 (-12.1, -3.3) | +1.5 | -50.1 | 0.38 | 48 % | 40 % | 2.3 |
| Q3: 42-84 bp | 237 | 49 | -0.22 (-0.33, -0.11) | -4.3 (-8.4, -0.1) | +4.4 | -52.9 | 0.55 | 48 % | 49 % | 2.5 |
| Q4: >= 84 bp | 306 | 37 | -0.24 (-0.37, -0.10) | -6.0 (-11.2, -0.7) | +2.8 | -73.0 | 0.59 | 56 % | 38 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 44 | -0.28 (-0.70, +0.14) | -3.7 (-20.2, +12.9) | +5.4 | -5.1 | 0.49 | 56 % | 39 % | 2.2 |
| Q3: 42-84 bp | 100 | 55 | -0.16 (-0.32, -0.00) | -1.6 (-8.8, +5.6) | +6.9 | -16.2 | 0.63 | 43 % | 54 % | 2.3 |
| Q4: >= 84 bp | 158 | 36 | -0.22 (-0.43, -0.00) | -6.8 (-14.9, +1.3) | +2.0 | -34.1 | 0.65 | 59 % | 38 % | 2.1 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 424 | 42 | -0.28 (-0.37, -0.20) | -6.5 (-9.6, -3.3) | +2.5 | -120.7 | 0.47 | 50 % | 41 % | 2.4 |
| gap >= 42 bp | 285 | 41 | -0.27 (-0.38, -0.15) | -5.6 (-9.7, -1.5) | +3.2 | -75.6 | 0.52 | 52 % | 42 % | 2.5 |
| gap >= 84 bp | 148 | 38 | -0.26 (-0.43, -0.10) | -5.0 (-11.5, +1.4) | +3.7 | -38.9 | 0.53 | 52 % | 38 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.87, out of sample 0.99, all 0.92.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 192 | 35 | -0.38 (-0.51, -0.26) | -10.4 (-14.9, -6.0) | -1.3 | -73.5 | 0.35 | 55 % | 36 % | 2.1 |
| Europe 08-13 | 135 | 41 | -0.26 (-0.42, -0.11) | -7.7 (-13.4, -2.1) | +1.2 | -35.5 | 0.51 | 50 % | 41 % | 2.4 |
| US 13-21 | 373 | 45 | -0.21 (-0.32, -0.11) | -4.2 (-8.2, -0.1) | +4.8 | -78.7 | 0.58 | 49 % | 43 % | 2.4 |
| late US 21-24 | 146 | 47 | -0.15 (-0.31, +0.02) | +0.4 (-5.9, +6.7) | +9.2 | -21.6 | 0.69 | 45 % | 45 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 330 | 46 | -0.27 (-0.37, -0.18) | -6.7 (-10.7, -2.8) | +2.1 | -90.0 | 0.45 | 47 % | 45 % | 2.2 |
| in a range | 516 | 40 | -0.23 (-0.32, -0.14) | -4.5 (-7.7, -1.2) | +4.6 | -119.3 | 0.58 | 51 % | 39 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 444 | 44 | -0.16 (-0.26, -0.07) | -3.2 (-6.9, +0.4) | +5.7 | -72.7 | 0.67 | 46 % | 43 % | 2.4 |
| continuation pullback | 133 | 16 | -0.66 (-0.81, -0.50) | -11.2 (-15.1, -7.3) | -1.6 | -87.1 | 0.22 | 83 % | 16 % | 2.1 |
| rejection | 269 | 53 | -0.18 (-0.29, -0.08) | -6.0 (-10.6, -1.4) | +2.7 | -49.5 | 0.57 | 39 % | 52 % | 2.3 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 200 | 36 | -0.47 (-0.57, -0.37) | -9.9 (-13.8, -6.1) | -0.8 | -94.8 | 0.24 | 60 % | 36 % | 2.4 |
| sell | 646 | 45 | -0.18 (-0.26, -0.10) | -3.9 (-7.0, -0.9) | +4.9 | -114.5 | 0.64 | 46 % | 43 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 210 | 41 | -0.30 (-0.42, -0.18) | -7.2 (-12.1, -2.2) | +1.6 | -63.2 | 0.46 | 54 % | 41 % | 2.4 |
| < 50 bp | 415 | 46 | -0.24 (-0.32, -0.16) | -4.6 (-7.5, -1.8) | +4.5 | -100.0 | 0.49 | 44 % | 44 % | 2.4 |
| > 100 bp | 214 | 37 | -0.20 (-0.37, -0.02) | -5.0 (-11.6, +1.6) | +3.8 | -42.6 | 0.66 | 55 % | 38 % | 2.1 |
| no next range | 7 | 14 | -0.49 (-1.49, +0.50) | -6.0 (-25.3, +13.3) | +3.8 | -3.4 | 0.43 | 86 % | 14 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 78 | 38 | -0.09 (-0.45, +0.26) | -6.2 (-19.5, +7.2) | +2.7 | -7.2 | 0.85 | 58 % | 40 % | 1.9 |
| low (<= 45) | 466 | 41 | -0.27 (-0.35, -0.19) | -5.4 (-8.3, -2.5) | +3.7 | -124.8 | 0.48 | 47 % | 39 % | 2.4 |
| mid (45-70) | 302 | 45 | -0.26 (-0.36, -0.15) | -5.1 (-9.2, -0.9) | +3.6 | -77.3 | 0.51 | 51 % | 46 % | 2.3 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 342, 1: 342, 2: 205, 3: 114, 4: 72, 5: 103, 6: 4, 7: 2, 8: 1, 9: 1, 10: 1, 11: 1. Mean 1.66 over every trade opened, 2.33 over the trades with a slice (2.15 out of sample).

How the builds ended: 5-minute decision: 425; stopped out: 185; exit step taken: 114; 5 slices filled: 82; exit step taken (X5): 23; trend continuation: 17.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 35. Re-entries filled: 122.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 846 | 41 | -6.4 (-9.7, -3.0) | -0.06379 | 10,261 |
| E2 | 504 | 45 | -7.6 (-10.8, -4.5) | -0.05907 | 10,013 |
| E3 | 299 | 44 | -7.6 (-11.6, -3.6) | -0.04434 | 9,644 |
| E4 | 185 | 46 | -4.6 (-11.2, +2.0) | -0.02099 | 9,380 |
| E5 | 113 | 42 | -4.7 (-11.1, +1.7) | -0.00600 | 9,306 |
| E6 | 10 | 40 | -2.2 (-29.5, +25.0) | -0.00072 | 10,405 |
| E7 | 6 | 33 | +2.3 (-44.9, +49.5) | -0.00244 | 9,908 |
| E8 | 4 | 50 | +19.7 (-55.5, +94.9) | +0.00489 | 10,218 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.3 (-35.7, -34.9) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 277 | 42 | -2.6 (-11.0, +5.8) | -0.01291 | 14,814 |
| E2 | 161 | 48 | -6.1 (-12.8, +0.6) | -0.02704 | 14,383 |
| E3 | 85 | 45 | -8.4 (-17.5, +0.6) | -0.02610 | 14,649 |
| E4 | 42 | 48 | -5.9 (-20.8, +9.1) | -0.01195 | 14,779 |
| E5 | 25 | 48 | +0.2 (-20.5, +20.9) | +0.00126 | 15,166 |
| E6 | 3 | 33 | -0.0 (-69.3, +69.2) | -0.00065 | 17,347 |
| E7 | 2 | 0 | -35.4 (-35.5, -35.3) | -0.00239 | 18,585 |
| E8 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,816 | 42 | -7.0 (-9.0, -5.0) | -0.19428 | 10,008 |
| pullback slice | 35 | 63 | +6.1 (-17.0, +29.2) | +0.00314 | 10,299 |
| re-entry | 122 | 41 | -4.7 (-12.0, +2.5) | -0.00325 | 9,045 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 551 | 44 | -5.6 (-10.6, -0.6) | -0.08617 | 14,753 |
| pullback slice | 13 | 85 | +3.5 (-10.1, +17.0) | +0.00241 | 14,295 |
| re-entry | 32 | 47 | +13.1 (-6.2, +32.4) | +0.00952 | 14,403 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 359 | 2.40 | 24,377 | 45 % |
| all, losers | 487 | 2.29 | 22,357 | 55 % |
| out of sample, winners | 120 | 2.34 | 35,002 | 48 % |
| out of sample, losers | 157 | 2.01 | 29,142 | 52 % |

Fees: 301 % of the gross P&L (194 % out of sample). Net -0.22 B, max drawdown 0.22 B (out of sample: net -0.03 B, max drawdown 0.04 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 113 of 846 (13 %); 5 of the build's own: 85.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 10,996 | 701 | 544 |
| the flow gate no-go | 941 | 2,172 | 568 | 154 |
| outside the range and its edge | 195 | 1,367 | 225 | 80 |
| price passed the trigger beyond the slip | 333 | 289 | 194 | 4 |
| refused by C2 | 0 | 31 | 8 | 0 |
| refused by C10 | 66 | 1 | 1 | 0 |
| at or beyond the stop | 691 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 64 |

How the builds ended, in detail: 5-minute decision: close between the wall ranges: 272; stopped out: 185; exit step taken: 114; 5-minute decision: negative gamma, no buys: 98; 5 slices filled: 82; 5-minute decision: the other side's signal: 34; exit step taken (X5): 23; trend continuation: 17; 5-minute decision: other: 17; 5-minute decision: inside or rejected at both sides: 4.

Slip (#216): slices sent late within the slip 1,182, moves skipped 118 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327:2026-10-07:2026-12-19:start -->
### pullback slices live + DCA both ways + the slip refusal modelled (#327), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + DCA both ways + the slip refusal modelled (#327)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | `None` |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 545 | 40 | -0.35 (-0.41, -0.28) | -9.1 (-11.7, -6.5) | +0.3 | -189.9 | 0.36 | 51 % | 33 % | 3.7 |
| out of sample (11-26 on) | 278 | 45 | -0.27 (-0.39, -0.15) | -7.6 (-12.9, -2.3) | +1.4 | -75.2 | 0.50 | 52 % | 45 % | 3.4 |
| all | 823 | 42 | -0.32 (-0.38, -0.26) | -8.6 (-11.0, -6.1) | +0.7 | -265.2 | 0.40 | 51 % | 37 % | 3.6 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,955 | 1,284 | 2,017 | -87.0 (-13.4), 21.5 | +137.2 (+19.6), 29.0 | 0.82 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 64, their stop moved by the floor: 63. Trades whose last exit aimed at the next range: 0.

First exit filled in 304 of 823 trades (37%), median +19.5 bp from its slice's entry. Fees 0.46121 BTC on a gross +0.07903 BTC (584% of the gross P&L; 9.3 bp a trade). Exit fills: 398 maker (resting limits, no fee), 393 taker (at market); stops 2017, close-alls 147. At least one exit before the target range: 289 trades (35%). Giveback: 14 of the 111 trades that were +1 R or more ended <= 0 (13%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 134 | 42 | -0.33 (-0.45, -0.21) | -6.4 (-10.6, -2.2) | +3.3 | -44.5 | 0.34 | 46 % | 23 % | 3.5 |
| Q2: 22-42 bp | 153 | 42 | -0.33 (-0.45, -0.20) | -10.1 (-14.9, -5.3) | -0.6 | -50.0 | 0.37 | 48 % | 32 % | 3.8 |
| Q3: 42-84 bp | 221 | 47 | -0.31 (-0.41, -0.21) | -7.7 (-12.0, -3.3) | +1.4 | -68.8 | 0.39 | 50 % | 46 % | 3.8 |
| Q4: >= 84 bp | 308 | 38 | -0.32 (-0.44, -0.20) | -9.4 (-14.4, -4.4) | -0.3 | -98.7 | 0.45 | 55 % | 40 % | 3.4 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 39 | -0.40 (-0.77, -0.03) | -5.1 (-21.0, +10.8) | +4.5 | -7.2 | 0.33 | 56 % | 33 % | 3.4 |
| Q3: 42-84 bp | 99 | 57 | -0.20 (-0.36, -0.05) | -3.4 (-10.8, +4.0) | +5.5 | -20.1 | 0.53 | 42 % | 55 % | 3.7 |
| Q4: >= 84 bp | 160 | 38 | -0.29 (-0.48, -0.11) | -10.4 (-18.1, -2.7) | -1.3 | -47.0 | 0.50 | 57 % | 41 % | 3.3 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 405 | 40 | -0.35 (-0.43, -0.28) | -10.0 (-13.2, -6.8) | -0.7 | -143.2 | 0.36 | 52 % | 36 % | 3.7 |
| gap >= 42 bp | 270 | 39 | -0.37 (-0.47, -0.28) | -9.6 (-13.7, -5.5) | -0.4 | -100.4 | 0.35 | 54 % | 39 % | 3.7 |
| gap >= 84 bp | 148 | 38 | -0.35 (-0.49, -0.21) | -8.3 (-14.5, -2.1) | +0.8 | -51.7 | 0.39 | 53 % | 39 % | 3.6 |

Trade payoff (mean win / mean loss, bp): in sample 0.70, out of sample 0.78, all 0.75.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 192 | 32 | -0.47 (-0.58, -0.36) | -13.2 (-17.7, -8.6) | -3.7 | -90.1 | 0.24 | 59 % | 33 % | 3.5 |
| Europe 08-13 | 129 | 41 | -0.32 (-0.46, -0.18) | -9.2 (-15.2, -3.3) | +0.0 | -40.7 | 0.39 | 48 % | 36 % | 3.9 |
| US 13-21 | 369 | 45 | -0.29 (-0.39, -0.20) | -8.3 (-12.2, -4.5) | +0.9 | -108.4 | 0.43 | 50 % | 38 % | 3.5 |
| late US 21-24 | 133 | 46 | -0.19 (-0.36, -0.03) | -1.9 (-8.4, +4.6) | +7.2 | -25.9 | 0.61 | 48 % | 39 % | 3.7 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 327 | 45 | -0.33 (-0.41, -0.25) | -8.9 (-12.5, -5.3) | +0.2 | -107.8 | 0.34 | 47 % | 44 % | 3.3 |
| in a range | 496 | 40 | -0.32 (-0.40, -0.23) | -8.4 (-11.7, -5.0) | +1.0 | -157.4 | 0.44 | 54 % | 32 % | 3.8 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 419 | 44 | -0.24 (-0.33, -0.14) | -7.1 (-11.0, -3.2) | +2.2 | -99.0 | 0.54 | 48 % | 37 % | 3.9 |
| continuation pullback | 131 | 15 | -0.75 (-0.87, -0.64) | -14.5 (-17.8, -11.2) | -4.7 | -98.9 | 0.11 | 85 % | 13 % | 3.0 |
| rejection | 273 | 50 | -0.25 (-0.33, -0.16) | -7.9 (-12.1, -3.8) | +1.0 | -67.3 | 0.44 | 40 % | 49 % | 3.4 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 195 | 35 | -0.49 (-0.59, -0.38) | -11.7 (-15.5, -7.9) | -2.3 | -94.6 | 0.22 | 60 % | 30 % | 3.5 |
| sell | 628 | 44 | -0.27 (-0.34, -0.20) | -7.6 (-10.6, -4.6) | +1.6 | -170.6 | 0.47 | 49 % | 39 % | 3.6 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 208 | 43 | -0.34 (-0.45, -0.23) | -9.1 (-14.1, -4.1) | -0.1 | -70.8 | 0.37 | 52 % | 44 % | 3.7 |
| < 50 bp | 392 | 43 | -0.33 (-0.40, -0.26) | -8.3 (-11.1, -5.5) | +1.2 | -129.2 | 0.36 | 48 % | 32 % | 3.7 |
| > 100 bp | 216 | 39 | -0.29 (-0.44, -0.14) | -8.6 (-14.9, -2.3) | +0.5 | -62.0 | 0.50 | 55 % | 40 % | 3.3 |
| no next range | 7 | 14 | -0.46 (-1.52, +0.60) | -8.1 (-27.5, +11.4) | +1.8 | -3.2 | 0.46 | 86 % | 14 % | 3.3 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 77 | 39 | -0.22 (-0.52, +0.09) | -13.2 (-25.2, -1.2) | -4.1 | -16.7 | 0.63 | 57 % | 39 % | 3.2 |
| low (<= 45) | 446 | 39 | -0.34 (-0.42, -0.27) | -8.5 (-11.4, -5.6) | +1.0 | -152.3 | 0.37 | 51 % | 30 % | 3.7 |
| mid (45-70) | 300 | 46 | -0.32 (-0.41, -0.23) | -7.5 (-11.7, -3.3) | +1.6 | -96.2 | 0.39 | 51 % | 46 % | 3.5 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 336, 1: 151, 2: 106, 3: 94, 4: 76, 5: 383, 6: 8, 7: 2, 9: 2, 11: 1. Mean 2.55 over every trade opened, 3.59 over the trades with a slice (3.45 out of sample).

How the builds ended: 5 slices filled: 366; 5-minute decision: 225; stopped out: 150; exit step taken: 63; exit step taken (X5): 11; trend continuation: 8.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 14. Re-entries filled: 64.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 823 | 41 | -7.4 (-11.0, -3.9) | -0.08943 | 10,327 |
| E2 | 672 | 44 | -6.9 (-10.2, -3.6) | -0.06496 | 10,236 |
| E3 | 566 | 42 | -9.0 (-12.2, -5.8) | -0.09285 | 10,091 |
| E4 | 472 | 44 | -8.3 (-11.8, -4.8) | -0.07609 | 9,951 |
| E5 | 396 | 49 | -7.5 (-11.0, -3.9) | -0.06171 | 9,844 |
| E6 | 13 | 38 | -1.6 (-27.6, +24.4) | +0.00231 | 12,008 |
| E7 | 5 | 20 | -18.0 (-51.9, +15.9) | -0.00271 | 11,892 |
| E8 | 3 | 33 | -15.3 (-54.6, +24.0) | -0.00171 | 12,387 |
| E9 | 3 | 67 | +55.0 (-38.9, +149.0) | +0.00584 | 12,387 |
| E10 | 1 | 0 | -35.5 (-, -) | -0.00043 | 7,430 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 278 | 44 | -3.4 (-12.3, +5.5) | -0.02867 | 14,787 |
| E2 | 226 | 46 | -4.5 (-12.1, +3.1) | -0.02429 | 14,670 |
| E3 | 182 | 43 | -9.7 (-16.3, -3.1) | -0.05481 | 14,806 |
| E4 | 145 | 48 | -7.5 (-14.9, -0.1) | -0.04225 | 14,790 |
| E5 | 115 | 53 | -8.2 (-16.0, -0.4) | -0.03685 | 14,835 |
| E6 | 8 | 38 | +5.2 (-33.7, +44.2) | +0.00307 | 14,869 |
| E7 | 2 | 0 | -35.4 (-35.5, -35.3) | -0.00239 | 18,585 |
| E8 | 1 | 0 | -35.4 (-, -) | -0.00153 | 22,300 |
| E9 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 2,877 | 44 | -7.7 (-9.3, -6.1) | -0.37515 | 10,159 |
| pullback slice | 14 | 36 | -10.5 (-23.2, +2.3) | -0.00048 | 10,086 |
| re-entry | 64 | 34 | -8.9 (-19.2, +1.3) | -0.00655 | 9,696 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 934 | 46 | -6.1 (-9.8, -2.3) | -0.18358 | 14,776 |
| pullback slice | 6 | 67 | +3.9 (-8.1, +15.9) | +0.00125 | 13,628 |
| re-entry | 18 | 33 | -2.5 (-27.0, +22.1) | +0.00013 | 16,107 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 342 | 3.94 | 41,150 | 47 % |
| all, losers | 481 | 3.35 | 33,088 | 53 % |
| out of sample, winners | 124 | 3.77 | 56,804 | 50 % |
| out of sample, losers | 154 | 3.18 | 46,290 | 50 % |

Fees: 584 % of the gross P&L (348 % out of sample). Net -0.38 B, max drawdown 0.38 B (out of sample: net -0.07 B, max drawdown 0.08 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 396 of 823 (48 %); 5 of the build's own: 376.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the flow gate no-go | 877 | 3,123 | 669 | 572 |
| outside the range and its edge | 184 | 758 | 158 | 85 |
| price passed the trigger beyond the slip | 305 | 655 | 376 | 77 |
| refused by C2 | 0 | 45 | 3 | 0 |
| refused by C10 | 66 | 0 | 0 | 0 |
| at or beyond the stop | 697 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 89 |

How the builds ended, in detail: 5 slices filled: 366; stopped out: 150; 5-minute decision: close between the wall ranges: 137; exit step taken: 63; 5-minute decision: negative gamma, no buys: 57; 5-minute decision: the other side's signal: 17; 5-minute decision: other: 12; exit step taken (X5): 11; trend continuation: 8; 5-minute decision: inside or rejected at both sides: 2.

Slip (#216): slices sent late within the slip 1,904, moves skipped 190 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-slip-0-02-327-b:2026-10-07:2026-12-19:start -->
### pullback slices live + the slip refusal modelled (#327) + slip 0.02% (#327 B), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + the slip refusal modelled (#327) + slip 0.02% (#327 B)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | **`0.0002`** |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 590 | 41 | -0.26 (-0.33, -0.18) | -5.6 (-8.1, -3.0) | +3.5 | -151.7 | 0.50 | 48 % | 40 % | 2.6 |
| out of sample (11-26 on) | 285 | 44 | -0.24 (-0.35, -0.12) | -5.9 (-11.0, -0.9) | +2.8 | -67.3 | 0.56 | 53 % | 45 % | 2.3 |
| all | 875 | 42 | -0.25 (-0.31, -0.19) | -5.7 (-8.1, -3.3) | +3.3 | -218.9 | 0.52 | 49 % | 42 % | 2.5 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,175 | 951 | 1,408 | -87.5 (-13.2), 17.2 | +147.5 (+20.8), 27.0 | 0.90 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 127, their stop moved by the floor: 126. Trades whose last exit aimed at the next range: 0.

First exit filled in 364 of 875 trades (42%), median +23.8 bp from its slice's entry. Fees 0.31922 BTC on a gross +0.10158 BTC (314% of the gross P&L; 9.0 bp a trade). Exit fills: 395 maker (resting limits, no fee), 263 taker (at market); stops 1408, close-alls 109. At least one exit before the target range: 318 trades (36%). Giveback: 21 of the 139 trades that were +1 R or more ended <= 0 (15%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 144 | 42 | -0.23 (-0.36, -0.11) | -4.1 (-8.3, +0.1) | +5.4 | -33.6 | 0.49 | 40 % | 36 % | 2.5 |
| Q2: 22-42 bp | 165 | 44 | -0.29 (-0.41, -0.17) | -7.0 (-11.3, -2.6) | +2.3 | -48.4 | 0.43 | 47 % | 41 % | 2.5 |
| Q3: 42-84 bp | 238 | 47 | -0.23 (-0.34, -0.11) | -4.6 (-8.6, -0.6) | +4.1 | -53.9 | 0.54 | 47 % | 50 % | 2.6 |
| Q4: >= 84 bp | 321 | 37 | -0.25 (-0.37, -0.12) | -6.6 (-11.5, -1.6) | +2.3 | -79.7 | 0.57 | 55 % | 39 % | 2.4 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 44 | -0.28 (-0.70, +0.15) | -2.9 (-19.0, +13.2) | +6.4 | -5.0 | 0.50 | 56 % | 39 % | 2.4 |
| Q3: 42-84 bp | 103 | 56 | -0.16 (-0.31, -0.00) | -1.9 (-8.4, +4.5) | +6.6 | -16.1 | 0.63 | 42 % | 56 % | 2.4 |
| Q4: >= 84 bp | 163 | 36 | -0.28 (-0.45, -0.11) | -8.8 (-16.4, -1.1) | +0.1 | -45.3 | 0.54 | 59 % | 38 % | 2.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 440 | 41 | -0.26 (-0.36, -0.17) | -6.1 (-9.2, -3.0) | +2.9 | -115.7 | 0.51 | 50 % | 42 % | 2.6 |
| gap >= 42 bp | 293 | 39 | -0.25 (-0.37, -0.12) | -5.4 (-9.5, -1.3) | +3.5 | -72.2 | 0.55 | 51 % | 42 % | 2.7 |
| gap >= 84 bp | 158 | 39 | -0.22 (-0.40, -0.03) | -4.3 (-10.6, +2.0) | +4.6 | -34.4 | 0.60 | 51 % | 40 % | 2.6 |

Trade payoff (mean win / mean loss, bp): in sample 0.92, out of sample 0.91, all 0.92.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 198 | 36 | -0.35 (-0.48, -0.22) | -9.2 (-13.6, -4.8) | -0.0 | -69.2 | 0.39 | 54 % | 37 % | 2.4 |
| Europe 08-13 | 137 | 39 | -0.30 (-0.45, -0.15) | -8.8 (-14.4, -3.1) | +0.3 | -40.8 | 0.45 | 50 % | 39 % | 2.5 |
| US 13-21 | 393 | 43 | -0.22 (-0.32, -0.12) | -4.9 (-8.7, -1.1) | +4.1 | -86.6 | 0.57 | 48 % | 44 % | 2.5 |
| late US 21-24 | 147 | 47 | -0.15 (-0.31, +0.01) | -0.3 (-6.0, +5.5) | +8.6 | -22.3 | 0.68 | 45 % | 44 % | 2.6 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 341 | 46 | -0.25 (-0.35, -0.15) | -6.7 (-10.5, -3.0) | +2.1 | -84.6 | 0.49 | 46 % | 47 % | 2.4 |
| in a range | 534 | 39 | -0.25 (-0.34, -0.17) | -5.0 (-8.1, -2.0) | +4.0 | -134.4 | 0.54 | 51 % | 38 % | 2.6 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 459 | 43 | -0.19 (-0.28, -0.10) | -3.9 (-7.4, -0.4) | +5.1 | -86.2 | 0.62 | 46 % | 42 % | 2.6 |
| continuation pullback | 137 | 15 | -0.65 (-0.81, -0.49) | -10.9 (-14.8, -6.9) | -1.2 | -88.6 | 0.23 | 84 % | 15 % | 2.1 |
| rejection | 279 | 52 | -0.16 (-0.26, -0.05) | -6.1 (-10.4, -1.7) | +2.6 | -44.1 | 0.62 | 38 % | 53 % | 2.4 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 205 | 32 | -0.50 (-0.59, -0.40) | -10.7 (-14.4, -7.1) | -1.5 | -101.5 | 0.22 | 61 % | 35 % | 2.5 |
| sell | 670 | 44 | -0.18 (-0.25, -0.10) | -4.2 (-7.1, -1.3) | +4.8 | -117.5 | 0.64 | 46 % | 44 % | 2.5 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 217 | 42 | -0.28 (-0.41, -0.16) | -7.1 (-11.8, -2.4) | +1.7 | -61.6 | 0.48 | 52 % | 43 % | 2.6 |
| < 50 bp | 427 | 44 | -0.25 (-0.33, -0.18) | -5.0 (-7.6, -2.3) | +4.2 | -107.7 | 0.48 | 44 % | 42 % | 2.6 |
| > 100 bp | 224 | 37 | -0.21 (-0.37, -0.04) | -5.8 (-12.1, +0.6) | +3.0 | -46.3 | 0.64 | 54 % | 39 % | 2.2 |
| no next range | 7 | 14 | -0.48 (-1.50, +0.54) | -5.8 (-25.2, +13.6) | +4.0 | -3.3 | 0.44 | 86 % | 14 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 80 | 38 | -0.21 (-0.46, +0.05) | -9.1 (-21.5, +3.3) | -0.4 | -16.6 | 0.66 | 59 % | 39 % | 2.0 |
| low (<= 45) | 486 | 41 | -0.25 (-0.33, -0.16) | -5.1 (-7.9, -2.3) | +4.1 | -119.3 | 0.52 | 47 % | 39 % | 2.6 |
| mid (45-70) | 309 | 44 | -0.27 (-0.37, -0.17) | -5.8 (-9.8, -1.8) | +3.0 | -83.0 | 0.49 | 50 % | 47 % | 2.5 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 326, 1: 307, 2: 221, 3: 135, 4: 65, 5: 137, 6: 4, 7: 2, 8: 1, 9: 1, 10: 1, 11: 1. Mean 1.81 over every trade opened, 2.49 over the trades with a slice (2.29 out of sample).

How the builds ended: 5-minute decision: 417; stopped out: 198; exit step taken: 115; 5 slices filled: 106; exit step taken (X5): 21; trend continuation: 18.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 31. Re-entries filled: 127.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 875 | 40 | -7.4 (-10.6, -4.1) | -0.09402 | 10,244 |
| E2 | 568 | 47 | -5.7 (-8.7, -2.6) | -0.05286 | 10,095 |
| E3 | 347 | 46 | -6.7 (-10.3, -3.1) | -0.04744 | 9,649 |
| E4 | 212 | 47 | -4.5 (-9.4, +0.3) | -0.01412 | 9,377 |
| E5 | 147 | 44 | -6.0 (-11.7, -0.2) | -0.00919 | 8,821 |
| E6 | 10 | 40 | -3.4 (-31.2, +24.4) | -0.00089 | 10,405 |
| E7 | 6 | 33 | +2.2 (-45.0, +49.4) | -0.00200 | 8,668 |
| E8 | 4 | 50 | +19.3 (-55.1, +93.7) | +0.00481 | 10,218 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.4 (-35.9, -34.8) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 285 | 42 | -4.8 (-13.0, +3.4) | -0.03676 | 14,894 |
| E2 | 184 | 49 | -4.3 (-10.8, +2.1) | -0.02610 | 14,564 |
| E3 | 98 | 44 | -8.8 (-16.6, -1.0) | -0.03107 | 14,337 |
| E4 | 50 | 50 | -1.3 (-14.1, +11.4) | -0.00416 | 14,199 |
| E5 | 30 | 47 | -1.6 (-19.5, +16.2) | -0.00068 | 14,372 |
| E6 | 3 | 33 | -0.5 (-70.2, +69.2) | -0.00070 | 17,347 |
| E7 | 1 | 0 | -35.9 (-, -) | -0.00155 | 22,300 |
| E8 | 1 | 100 | +125.9 (-, -) | +0.00546 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 2,017 | 44 | -6.6 (-8.4, -4.7) | -0.21246 | 9,965 |
| pullback slice | 31 | 58 | +0.5 (-14.4, +15.4) | +0.00136 | 9,709 |
| re-entry | 127 | 39 | -6.2 (-13.4, +1.0) | -0.00655 | 9,158 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 609 | 45 | -5.7 (-10.3, -1.1) | -0.10588 | 14,709 |
| pullback slice | 10 | 80 | +3.8 (-14.0, +21.6) | +0.00221 | 13,380 |
| re-entry | 33 | 45 | +10.8 (-8.1, +29.7) | +0.00810 | 14,417 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 364 | 2.59 | 25,992 | 44 % |
| all, losers | 511 | 2.41 | 23,685 | 56 % |
| out of sample, winners | 124 | 2.46 | 36,031 | 47 % |
| out of sample, losers | 161 | 2.16 | 31,674 | 53 % |

Fees: 314 % of the gross P&L (234 % out of sample). Net -0.24 B, max drawdown 0.24 B (out of sample: net -0.04 B, max drawdown 0.05 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 147 of 875 (17 %); 5 of the build's own: 109.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 11,490 | 736 | 574 |
| the flow gate no-go | 695 | 2,072 | 575 | 154 |
| outside the range and its edge | 170 | 1,397 | 230 | 80 |
| price passed the trigger beyond the slip | 51 | 49 | 44 | 0 |
| refused by C2 | 0 | 24 | 8 | 0 |
| refused by C10 | 66 | 1 | 1 | 0 |
| nothing | 0 | 0 | 0 | 67 |
| at or beyond the stop | 617 | 0 | 0 | 0 |

How the builds ended, in detail: 5-minute decision: close between the wall ranges: 269; stopped out: 198; exit step taken: 115; 5 slices filled: 106; 5-minute decision: negative gamma, no buys: 91; 5-minute decision: the other side's signal: 36; exit step taken (X5): 21; trend continuation: 18; 5-minute decision: other: 16; 5-minute decision: inside or rejected at both sides: 5.

Slip (#216): slices sent late within the slip 1,481, moves skipped 87 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-slip-0-02-327-b:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-the-build-survives-a-close-between-the-ranges-327-c:2026-10-07:2026-12-19:start -->
### pullback slices live + the slip refusal modelled (#327) + the build survives a close between the ranges (#327 C), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + the slip refusal modelled (#327) + the build survives a close between the ranges (#327 C)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | `None` |
| between_keeps_build | **`True`** |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 568 | 41 | -0.28 (-0.35, -0.20) | -5.8 (-8.4, -3.2) | +3.3 | -158.0 | 0.47 | 49 % | 41 % | 2.7 |
| out of sample (11-26 on) | 281 | 44 | -0.22 (-0.35, -0.09) | -5.9 (-11.1, -0.7) | +2.9 | -61.4 | 0.59 | 50 % | 47 % | 2.7 |
| all | 849 | 42 | -0.26 (-0.32, -0.19) | -5.8 (-8.3, -3.4) | +3.2 | -219.4 | 0.51 | 49 % | 43 % | 2.7 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 2,292 | 964 | 1,533 | -92.0 (-13.7), 20.0 | +141.2 (+20.2), 27.0 | 0.81 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 110, their stop moved by the floor: 109. Trades whose last exit aimed at the next range: 0.

First exit filled in 365 of 849 trades (43%), median +22.8 bp from its slice's entry. Fees 0.35095 BTC on a gross +0.00223 BTC (15733% of the gross P&L; 9.0 bp a trade). Exit fills: 394 maker (resting limits, no fee), 245 taker (at market); stops 1533, close-alls 120. At least one exit before the target range: 317 trades (37%). Giveback: 15 of the 112 trades that were +1 R or more ended <= 0 (13%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 138 | 42 | -0.23 (-0.36, -0.10) | -2.7 (-7.6, +2.1) | +6.7 | -31.7 | 0.50 | 41 % | 38 % | 2.6 |
| Q2: 22-42 bp | 159 | 43 | -0.32 (-0.44, -0.20) | -7.5 (-12.0, -3.0) | +1.7 | -51.2 | 0.39 | 49 % | 41 % | 2.7 |
| Q3: 42-84 bp | 259 | 46 | -0.25 (-0.35, -0.14) | -5.4 (-9.3, -1.5) | +3.5 | -63.9 | 0.52 | 49 % | 48 % | 2.7 |
| Q4: >= 84 bp | 286 | 38 | -0.24 (-0.38, -0.10) | -6.7 (-12.0, -1.4) | +2.1 | -69.2 | 0.57 | 52 % | 43 % | 2.7 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 19 | 47 | -0.27 (-0.66, +0.13) | -3.3 (-18.9, +12.3) | +5.7 | -5.1 | 0.49 | 53 % | 42 % | 2.3 |
| Q3: 42-84 bp | 115 | 50 | -0.25 (-0.39, -0.10) | -5.5 (-11.7, +0.8) | +3.4 | -28.5 | 0.48 | 47 % | 50 % | 2.7 |
| Q4: >= 84 bp | 146 | 39 | -0.18 (-0.40, +0.04) | -6.5 (-15.0, +2.0) | +2.3 | -26.8 | 0.68 | 52 % | 45 % | 2.7 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 424 | 41 | -0.29 (-0.38, -0.20) | -6.8 (-9.9, -3.7) | +2.2 | -123.9 | 0.46 | 50 % | 42 % | 2.8 |
| gap >= 42 bp | 284 | 40 | -0.27 (-0.39, -0.16) | -6.2 (-10.2, -2.2) | +2.8 | -77.8 | 0.50 | 51 % | 43 % | 2.8 |
| gap >= 84 bp | 140 | 36 | -0.30 (-0.47, -0.13) | -7.0 (-13.3, -0.7) | +2.0 | -42.4 | 0.47 | 52 % | 40 % | 2.8 |

Trade payoff (mean win / mean loss, bp): in sample 0.90, out of sample 0.90, all 0.91.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 203 | 33 | -0.43 (-0.54, -0.31) | -9.7 (-13.8, -5.6) | -0.5 | -86.5 | 0.31 | 57 % | 36 % | 2.7 |
| Europe 08-13 | 132 | 42 | -0.23 (-0.39, -0.08) | -6.7 (-12.3, -1.1) | +2.2 | -30.9 | 0.53 | 45 % | 48 % | 2.8 |
| US 13-21 | 375 | 44 | -0.22 (-0.33, -0.11) | -5.7 (-9.8, -1.7) | +3.3 | -82.6 | 0.57 | 49 % | 43 % | 2.6 |
| late US 21-24 | 139 | 49 | -0.14 (-0.31, +0.03) | +0.4 (-5.6, +6.5) | +9.4 | -19.4 | 0.70 | 43 % | 47 % | 2.8 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 360 | 46 | -0.28 (-0.37, -0.19) | -7.4 (-11.0, -3.8) | +1.5 | -102.2 | 0.43 | 46 % | 48 % | 2.8 |
| in a range | 489 | 39 | -0.24 (-0.33, -0.15) | -4.6 (-8.0, -1.3) | +4.5 | -117.2 | 0.56 | 52 % | 39 % | 2.6 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 417 | 43 | -0.17 (-0.27, -0.07) | -3.5 (-7.2, +0.3) | +5.6 | -71.0 | 0.66 | 46 % | 43 % | 2.7 |
| continuation pullback | 141 | 16 | -0.65 (-0.80, -0.50) | -10.5 (-14.3, -6.6) | -0.8 | -92.2 | 0.22 | 84 % | 16 % | 2.3 |
| rejection | 291 | 52 | -0.19 (-0.29, -0.09) | -6.9 (-11.1, -2.7) | +1.8 | -56.1 | 0.55 | 37 % | 56 % | 2.9 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 210 | 33 | -0.49 (-0.59, -0.38) | -10.9 (-14.8, -6.9) | -1.6 | -102.0 | 0.24 | 62 % | 35 % | 2.6 |
| sell | 639 | 44 | -0.18 (-0.26, -0.10) | -4.2 (-7.1, -1.2) | +4.8 | -117.4 | 0.63 | 45 % | 46 % | 2.7 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 203 | 41 | -0.31 (-0.44, -0.19) | -8.3 (-13.0, -3.6) | +0.6 | -63.8 | 0.43 | 52 % | 42 % | 2.8 |
| < 50 bp | 421 | 45 | -0.25 (-0.33, -0.18) | -4.5 (-7.3, -1.7) | +4.6 | -106.3 | 0.48 | 45 % | 44 % | 2.7 |
| > 100 bp | 218 | 37 | -0.21 (-0.38, -0.04) | -6.1 (-12.5, +0.4) | +2.8 | -45.8 | 0.63 | 53 % | 43 % | 2.6 |
| no next range | 7 | 14 | -0.49 (-1.49, +0.50) | -6.0 (-25.3, +13.3) | +3.8 | -3.4 | 0.43 | 86 % | 14 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 77 | 38 | -0.13 (-0.48, +0.23) | -8.3 (-21.8, +5.3) | +0.7 | -9.8 | 0.78 | 55 % | 42 % | 2.6 |
| low (<= 45) | 475 | 40 | -0.28 (-0.36, -0.20) | -5.3 (-8.1, -2.6) | +3.9 | -131.5 | 0.47 | 48 % | 40 % | 2.7 |
| mid (45-70) | 297 | 45 | -0.26 (-0.37, -0.16) | -6.0 (-10.1, -1.8) | +2.8 | -78.1 | 0.49 | 49 % | 48 % | 2.7 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 212, 1: 277, 2: 185, 3: 114, 4: 88, 5: 175, 6: 4, 7: 2, 8: 1, 9: 1, 10: 1, 11: 1. Mean 2.16 over every trade opened, 2.70 over the trades with a slice (2.65 out of sample).

How the builds ended: stopped out: 239; exit step taken: 221; 5-minute decision: 185; 5 slices filled: 152; exit step taken (X5): 31; trend continuation: 21.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 31. Re-entries filled: 110.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 849 | 39 | -7.8 (-11.2, -4.4) | -0.10908 | 10,308 |
| E2 | 572 | 44 | -9.4 (-12.4, -6.5) | -0.10724 | 10,206 |
| E3 | 387 | 45 | -8.6 (-12.1, -5.1) | -0.07553 | 9,890 |
| E4 | 273 | 46 | -5.9 (-11.3, -0.5) | -0.03641 | 9,787 |
| E5 | 185 | 42 | -6.5 (-11.7, -1.4) | -0.01881 | 9,762 |
| E6 | 10 | 30 | -12.0 (-35.9, +11.8) | -0.00134 | 10,777 |
| E7 | 6 | 17 | -19.0 (-50.9, +13.0) | -0.00325 | 10,528 |
| E8 | 4 | 50 | +19.7 (-55.5, +94.9) | +0.00489 | 10,218 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.3 (-35.7, -34.9) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 281 | 40 | -6.3 (-14.5, +1.9) | -0.05452 | 14,987 |
| E2 | 194 | 46 | -11.4 (-17.3, -5.4) | -0.07242 | 14,695 |
| E3 | 123 | 45 | -12.4 (-19.4, -5.4) | -0.05515 | 14,777 |
| E4 | 84 | 44 | -11.6 (-20.6, -2.7) | -0.03269 | 14,779 |
| E5 | 57 | 42 | -8.0 (-19.6, +3.5) | -0.01216 | 15,128 |
| E6 | 3 | 33 | -0.0 (-69.3, +69.2) | -0.00065 | 17,347 |
| E7 | 2 | 0 | -35.4 (-35.5, -35.3) | -0.00239 | 18,585 |
| E8 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 2,151 | 42 | -8.5 (-10.3, -6.8) | -0.35707 | 10,120 |
| pullback slice | 31 | 71 | +24.2 (-7.2, +55.6) | +0.01402 | 11,389 |
| re-entry | 110 | 36 | -8.2 (-15.5, -0.8) | -0.00567 | 9,290 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 705 | 42 | -10.4 (-14.4, -6.3) | -0.23648 | 14,915 |
| pullback slice | 11 | 82 | +3.3 (-12.8, +19.4) | +0.00236 | 16,219 |
| re-entry | 29 | 48 | +13.6 (-6.4, +33.7) | +0.00967 | 13,842 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 354 | 2.76 | 28,312 | 43 % |
| all, losers | 495 | 2.66 | 26,507 | 57 % |
| out of sample, winners | 123 | 2.71 | 40,615 | 45 % |
| out of sample, losers | 158 | 2.61 | 38,603 | 55 % |

Fees: 15733 % of the gross P&L (- out of sample). Net -0.31 B, max drawdown 0.31 B (out of sample: net -0.11 B, max drawdown 0.11 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 185 of 849 (22 %); 5 of the build's own: 155.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 16,171 | 710 | 535 |
| outside the range and its edge | 3,755 | 4,404 | 272 | 95 |
| the flow gate no-go | 1,344 | 2,918 | 628 | 146 |
| price passed the trigger beyond the slip | 349 | 395 | 250 | 3 |
| refused by C2 | 0 | 48 | 13 | 0 |
| refused by C10 | 400 | 3 | 3 | 0 |
| nothing | 0 | 0 | 0 | 70 |
| at or beyond the stop | 1,227 | 0 | 0 | 0 |

How the builds ended, in detail: stopped out: 239; exit step taken: 221; 5 slices filled: 152; 5-minute decision: negative gamma, no buys: 120; 5-minute decision: the other side's signal: 42; exit step taken (X5): 31; trend continuation: 21; 5-minute decision: other: 19; 5-minute decision: inside or rejected at both sides: 4.

Slip (#216): slices sent late within the slip 1,376, moves skipped 129 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-the-build-survives-a-close-between-the-ranges-327-c:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-adds-in-favour-until-x1-327-d:2026-10-07:2026-12-19:start -->
### pullback slices live + the slip refusal modelled (#327) + adds in favour until X1 (#327 D), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + the slip refusal modelled (#327) + adds in favour until X1 (#327 D)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | `None` |
| between_keeps_build | `False` |
| favour_until_x1 | **`True`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 569 | 42 | -0.27 (-0.34, -0.20) | -5.7 (-8.3, -3.0) | +3.4 | -152.9 | 0.48 | 48 % | 41 % | 2.4 |
| out of sample (11-26 on) | 277 | 43 | -0.20 (-0.34, -0.07) | -4.8 (-10.2, +0.6) | +4.0 | -56.3 | 0.63 | 53 % | 44 % | 2.2 |
| all | 846 | 42 | -0.25 (-0.31, -0.18) | -5.4 (-7.9, -2.9) | +3.6 | -209.3 | 0.53 | 50 % | 42 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,973 | 843 | 1,268 | -93.0 (-14.0), 17.5 | +156.0 (+21.8), 27.5 | 0.95 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 122, their stop moved by the floor: 121. Trades whose last exit aimed at the next range: 0.

First exit filled in 352 of 846 trades (42%), median +24.0 bp from its slice's entry. Fees 0.29122 BTC on a gross +0.09683 BTC (301% of the gross P&L; 8.9 bp a trade). Exit fills: 365 maker (resting limits, no fee), 243 taker (at market); stops 1268, close-alls 97. At least one exit before the target range: 297 trades (35%). Giveback: 21 of the 122 trades that were +1 R or more ended <= 0 (17%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 139 | 44 | -0.21 (-0.35, -0.08) | -3.2 (-8.1, +1.6) | +6.2 | -29.8 | 0.52 | 40 % | 40 % | 2.4 |
| Q2: 22-42 bp | 157 | 44 | -0.32 (-0.44, -0.20) | -7.7 (-12.1, -3.3) | +1.5 | -50.1 | 0.38 | 48 % | 40 % | 2.3 |
| Q3: 42-84 bp | 237 | 49 | -0.22 (-0.33, -0.11) | -4.3 (-8.4, -0.1) | +4.4 | -52.9 | 0.55 | 48 % | 49 % | 2.5 |
| Q4: >= 84 bp | 306 | 37 | -0.24 (-0.37, -0.10) | -6.0 (-11.2, -0.7) | +2.8 | -73.0 | 0.59 | 56 % | 38 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 44 | -0.28 (-0.70, +0.14) | -3.7 (-20.2, +12.9) | +5.4 | -5.1 | 0.49 | 56 % | 39 % | 2.2 |
| Q3: 42-84 bp | 100 | 55 | -0.16 (-0.32, -0.00) | -1.6 (-8.8, +5.6) | +6.9 | -16.2 | 0.63 | 43 % | 54 % | 2.3 |
| Q4: >= 84 bp | 158 | 36 | -0.22 (-0.43, -0.00) | -6.8 (-14.9, +1.3) | +2.0 | -34.1 | 0.65 | 59 % | 38 % | 2.1 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 424 | 42 | -0.28 (-0.37, -0.20) | -6.5 (-9.6, -3.3) | +2.5 | -120.7 | 0.47 | 50 % | 41 % | 2.4 |
| gap >= 42 bp | 285 | 41 | -0.27 (-0.38, -0.15) | -5.6 (-9.7, -1.5) | +3.2 | -75.6 | 0.52 | 52 % | 42 % | 2.5 |
| gap >= 84 bp | 148 | 38 | -0.26 (-0.43, -0.10) | -5.0 (-11.5, +1.4) | +3.7 | -38.9 | 0.53 | 52 % | 38 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.87, out of sample 0.99, all 0.92.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 192 | 35 | -0.38 (-0.51, -0.26) | -10.4 (-14.9, -6.0) | -1.3 | -73.5 | 0.35 | 55 % | 36 % | 2.1 |
| Europe 08-13 | 135 | 41 | -0.26 (-0.42, -0.11) | -7.7 (-13.4, -2.1) | +1.2 | -35.5 | 0.51 | 50 % | 41 % | 2.4 |
| US 13-21 | 373 | 45 | -0.21 (-0.32, -0.11) | -4.2 (-8.2, -0.1) | +4.8 | -78.7 | 0.58 | 49 % | 43 % | 2.4 |
| late US 21-24 | 146 | 47 | -0.15 (-0.31, +0.02) | +0.4 (-5.9, +6.7) | +9.2 | -21.6 | 0.69 | 45 % | 45 % | 2.5 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 330 | 46 | -0.27 (-0.37, -0.18) | -6.7 (-10.7, -2.8) | +2.1 | -90.0 | 0.45 | 47 % | 45 % | 2.2 |
| in a range | 516 | 40 | -0.23 (-0.32, -0.14) | -4.5 (-7.7, -1.2) | +4.6 | -119.3 | 0.58 | 51 % | 39 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 444 | 44 | -0.16 (-0.26, -0.07) | -3.2 (-6.9, +0.4) | +5.7 | -72.7 | 0.67 | 46 % | 43 % | 2.4 |
| continuation pullback | 133 | 16 | -0.66 (-0.81, -0.50) | -11.2 (-15.1, -7.3) | -1.6 | -87.1 | 0.22 | 83 % | 16 % | 2.1 |
| rejection | 269 | 53 | -0.18 (-0.29, -0.08) | -6.0 (-10.6, -1.4) | +2.7 | -49.5 | 0.57 | 39 % | 52 % | 2.3 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 200 | 36 | -0.47 (-0.57, -0.37) | -9.9 (-13.8, -6.1) | -0.8 | -94.8 | 0.24 | 60 % | 36 % | 2.4 |
| sell | 646 | 45 | -0.18 (-0.26, -0.10) | -3.9 (-7.0, -0.9) | +4.9 | -114.5 | 0.64 | 46 % | 43 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 210 | 41 | -0.30 (-0.42, -0.18) | -7.2 (-12.1, -2.2) | +1.6 | -63.2 | 0.46 | 54 % | 41 % | 2.4 |
| < 50 bp | 415 | 46 | -0.24 (-0.32, -0.16) | -4.6 (-7.5, -1.8) | +4.5 | -100.0 | 0.49 | 44 % | 44 % | 2.4 |
| > 100 bp | 214 | 37 | -0.20 (-0.37, -0.02) | -5.0 (-11.6, +1.6) | +3.8 | -42.6 | 0.66 | 55 % | 38 % | 2.1 |
| no next range | 7 | 14 | -0.49 (-1.49, +0.50) | -6.0 (-25.3, +13.3) | +3.8 | -3.4 | 0.43 | 86 % | 14 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 78 | 38 | -0.09 (-0.45, +0.26) | -6.2 (-19.5, +7.2) | +2.7 | -7.2 | 0.85 | 58 % | 40 % | 1.9 |
| low (<= 45) | 466 | 41 | -0.27 (-0.35, -0.19) | -5.4 (-8.3, -2.5) | +3.7 | -124.8 | 0.48 | 47 % | 39 % | 2.4 |
| mid (45-70) | 302 | 45 | -0.26 (-0.36, -0.15) | -5.1 (-9.2, -0.9) | +3.6 | -77.3 | 0.51 | 51 % | 46 % | 2.3 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 342, 1: 342, 2: 205, 3: 114, 4: 72, 5: 103, 6: 4, 7: 2, 8: 1, 9: 1, 10: 1, 11: 1. Mean 1.66 over every trade opened, 2.33 over the trades with a slice (2.15 out of sample).

How the builds ended: 5-minute decision: 425; stopped out: 185; exit step taken: 114; 5 slices filled: 82; exit step taken (X5): 23; trend continuation: 17.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 35. Re-entries filled: 122.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 846 | 41 | -6.4 (-9.7, -3.0) | -0.06379 | 10,261 |
| E2 | 504 | 45 | -7.6 (-10.8, -4.5) | -0.05907 | 10,013 |
| E3 | 299 | 44 | -7.6 (-11.6, -3.6) | -0.04434 | 9,644 |
| E4 | 185 | 46 | -4.6 (-11.2, +2.0) | -0.02099 | 9,380 |
| E5 | 113 | 42 | -4.7 (-11.1, +1.7) | -0.00600 | 9,306 |
| E6 | 10 | 40 | -2.2 (-29.5, +25.0) | -0.00072 | 10,405 |
| E7 | 6 | 33 | +2.3 (-44.9, +49.5) | -0.00244 | 9,908 |
| E8 | 4 | 50 | +19.7 (-55.5, +94.9) | +0.00489 | 10,218 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.3 (-35.7, -34.9) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 277 | 42 | -2.6 (-11.0, +5.8) | -0.01291 | 14,814 |
| E2 | 161 | 48 | -6.1 (-12.8, +0.6) | -0.02704 | 14,383 |
| E3 | 85 | 45 | -8.4 (-17.5, +0.6) | -0.02610 | 14,649 |
| E4 | 42 | 48 | -5.9 (-20.8, +9.1) | -0.01195 | 14,779 |
| E5 | 25 | 48 | +0.2 (-20.5, +20.9) | +0.00126 | 15,166 |
| E6 | 3 | 33 | -0.0 (-69.3, +69.2) | -0.00065 | 17,347 |
| E7 | 2 | 0 | -35.4 (-35.5, -35.3) | -0.00239 | 18,585 |
| E8 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,816 | 42 | -7.0 (-9.0, -5.0) | -0.19428 | 10,008 |
| pullback slice | 35 | 63 | +6.1 (-17.0, +29.2) | +0.00314 | 10,299 |
| re-entry | 122 | 41 | -4.7 (-12.0, +2.5) | -0.00325 | 9,045 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 551 | 44 | -5.6 (-10.6, -0.6) | -0.08617 | 14,753 |
| pullback slice | 13 | 85 | +3.5 (-10.1, +17.0) | +0.00241 | 14,295 |
| re-entry | 32 | 47 | +13.1 (-6.2, +32.4) | +0.00952 | 14,403 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 359 | 2.40 | 24,377 | 45 % |
| all, losers | 487 | 2.29 | 22,357 | 55 % |
| out of sample, winners | 120 | 2.34 | 35,002 | 48 % |
| out of sample, losers | 157 | 2.01 | 29,142 | 52 % |

Fees: 301 % of the gross P&L (194 % out of sample). Net -0.22 B, max drawdown 0.22 B (out of sample: net -0.03 B, max drawdown 0.04 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 113 of 846 (13 %); 5 of the build's own: 85.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 12,195 | 725 | 623 |
| the flow gate no-go | 941 | 2,172 | 568 | 147 |
| price passed the trigger beyond the slip | 333 | 289 | 194 | 4 |
| outside the range and its edge | 195 | 168 | 52 | 8 |
| refused by C2 | 0 | 31 | 8 | 0 |
| refused by C10 | 66 | 1 | 1 | 0 |
| at or beyond the stop | 691 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 64 |

How the builds ended, in detail: 5-minute decision: close between the wall ranges: 272; stopped out: 185; exit step taken: 114; 5-minute decision: negative gamma, no buys: 98; 5 slices filled: 82; 5-minute decision: the other side's signal: 34; exit step taken (X5): 23; trend continuation: 17; 5-minute decision: other: 17; 5-minute decision: inside or rejected at both sides: 4.

Slip (#216): slices sent late within the slip 1,182, moves skipped 118 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-adds-in-favour-until-x1-327-d:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b:2026-10-07:2026-12-19:start -->
### pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | **`0.0002`** |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 556 | 38 | -0.34 (-0.41, -0.27) | -8.4 (-11.2, -5.7) | +1.0 | -188.1 | 0.38 | 51 % | 33 % | 3.9 |
| out of sample (11-26 on) | 288 | 44 | -0.27 (-0.39, -0.15) | -7.7 (-12.8, -2.6) | +1.4 | -77.5 | 0.50 | 51 % | 45 % | 3.7 |
| all | 844 | 40 | -0.31 (-0.38, -0.25) | -8.2 (-10.7, -5.7) | +1.1 | -265.7 | 0.42 | 51 % | 37 % | 3.8 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 3,216 | 1,433 | 2,188 | -77.5 (-11.9), 20.0 | +133.0 (+19.1), 29.0 | 0.88 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 54, their stop moved by the floor: 53. Trades whose last exit aimed at the next range: 0.

First exit filled in 313 of 844 trades (37%), median +19.1 bp from its slice's entry. Fees 0.50765 BTC on a gross +0.18425 BTC (276% of the gross P&L; 9.3 bp a trade). Exit fills: 429 maker (resting limits, no fee), 421 taker (at market); stops 2188, close-alls 178. At least one exit before the target range: 301 trades (36%). Giveback: 15 of the 118 trades that were +1 R or more ended <= 0 (13%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 85 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 137 | 37 | -0.36 (-0.48, -0.24) | -7.2 (-11.3, -3.0) | +2.6 | -49.5 | 0.32 | 48 % | 21 % | 3.7 |
| Q2: 22-42 bp | 156 | 42 | -0.32 (-0.44, -0.19) | -9.5 (-14.4, -4.7) | +0.0 | -49.6 | 0.39 | 49 % | 32 % | 4.0 |
| Q3: 42-85 bp | 259 | 44 | -0.35 (-0.44, -0.26) | -9.3 (-13.2, -5.4) | -0.1 | -89.5 | 0.34 | 51 % | 45 % | 4.0 |
| Q4: >= 85 bp | 285 | 38 | -0.26 (-0.40, -0.12) | -7.0 (-12.7, -1.3) | +2.2 | -74.0 | 0.54 | 53 % | 41 % | 3.6 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 85 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 39 | -0.41 (-0.78, -0.04) | -5.7 (-21.8, +10.5) | +4.0 | -7.4 | 0.33 | 61 % | 28 % | 3.5 |
| Q3: 42-85 bp | 122 | 51 | -0.27 (-0.41, -0.14) | -6.2 (-12.2, -0.2) | +2.9 | -33.3 | 0.42 | 45 % | 52 % | 3.9 |
| Q4: >= 85 bp | 147 | 39 | -0.24 (-0.45, -0.04) | -9.2 (-17.7, -0.6) | -0.1 | -35.9 | 0.58 | 55 % | 42 % | 3.5 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 413 | 39 | -0.33 (-0.42, -0.24) | -8.9 (-12.3, -5.5) | +0.5 | -136.5 | 0.40 | 52 % | 37 % | 4.0 |
| gap >= 42 bp | 275 | 38 | -0.34 (-0.46, -0.23) | -8.3 (-12.8, -3.8) | +0.9 | -94.3 | 0.39 | 53 % | 39 % | 3.9 |
| gap >= 85 bp | 138 | 37 | -0.28 (-0.47, -0.09) | -4.7 (-12.1, +2.8) | +4.6 | -38.1 | 0.50 | 51 % | 39 % | 3.8 |

Trade payoff (mean win / mean loss, bp): in sample 0.80, out of sample 0.80, all 0.81.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 202 | 34 | -0.46 (-0.57, -0.35) | -12.6 (-17.3, -7.8) | -3.1 | -92.9 | 0.24 | 58 % | 32 % | 3.8 |
| Europe 08-13 | 131 | 42 | -0.32 (-0.46, -0.18) | -9.4 (-15.4, -3.5) | -0.0 | -41.7 | 0.38 | 48 % | 36 % | 4.1 |
| US 13-21 | 373 | 42 | -0.28 (-0.38, -0.18) | -8.2 (-12.2, -4.2) | +1.1 | -104.9 | 0.47 | 51 % | 39 % | 3.7 |
| late US 21-24 | 138 | 44 | -0.19 (-0.35, -0.03) | -0.6 (-6.9, +5.7) | +8.5 | -26.2 | 0.61 | 46 % | 40 % | 3.9 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 343 | 43 | -0.31 (-0.41, -0.22) | -8.9 (-12.6, -5.3) | +0.2 | -107.9 | 0.38 | 48 % | 42 % | 3.5 |
| in a range | 501 | 38 | -0.31 (-0.40, -0.23) | -7.7 (-11.1, -4.2) | +1.8 | -157.8 | 0.44 | 54 % | 34 % | 4.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 422 | 43 | -0.23 (-0.33, -0.13) | -6.3 (-10.3, -2.3) | +3.1 | -97.1 | 0.54 | 47 % | 38 % | 4.2 |
| continuation pullback | 137 | 13 | -0.77 (-0.88, -0.66) | -14.8 (-18.1, -11.5) | -5.0 | -105.6 | 0.11 | 86 % | 12 % | 3.1 |
| rejection | 285 | 49 | -0.22 (-0.32, -0.12) | -7.8 (-12.1, -3.5) | +1.3 | -63.0 | 0.50 | 40 % | 48 % | 3.6 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 196 | 31 | -0.52 (-0.62, -0.42) | -12.5 (-16.1, -8.9) | -3.0 | -101.7 | 0.20 | 62 % | 31 % | 3.6 |
| sell | 648 | 43 | -0.25 (-0.33, -0.18) | -6.9 (-10.0, -3.8) | +2.4 | -163.9 | 0.50 | 48 % | 39 % | 3.9 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 209 | 42 | -0.36 (-0.46, -0.26) | -9.7 (-14.6, -4.7) | -0.5 | -75.0 | 0.33 | 51 % | 44 % | 3.9 |
| < 50 bp | 397 | 40 | -0.34 (-0.42, -0.27) | -8.5 (-11.3, -5.7) | +1.0 | -136.0 | 0.36 | 50 % | 31 % | 3.9 |
| > 100 bp | 231 | 40 | -0.22 (-0.39, -0.06) | -6.3 (-12.7, +0.2) | +2.8 | -51.5 | 0.60 | 52 % | 42 % | 3.6 |
| no next range | 7 | 14 | -0.44 (-1.54, +0.65) | -7.5 (-26.9, +12.0) | +2.4 | -3.1 | 0.48 | 86 % | 14 % | 3.1 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 80 | 39 | -0.19 (-0.49, +0.10) | -10.9 (-22.9, +1.1) | -1.8 | -15.6 | 0.66 | 55 % | 41 % | 3.6 |
| low (<= 45) | 453 | 38 | -0.34 (-0.42, -0.26) | -8.3 (-11.2, -5.3) | +1.2 | -153.5 | 0.38 | 51 % | 30 % | 3.9 |
| mid (45-70) | 311 | 44 | -0.31 (-0.41, -0.21) | -7.4 (-11.7, -3.0) | +1.8 | -96.6 | 0.41 | 50 % | 46 % | 3.7 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 310, 1: 136, 2: 79, 3: 88, 4: 74, 5: 452, 6: 9, 7: 3, 8: 2, 11: 1. Mean 2.79 over every trade opened, 3.81 over the trades with a slice (3.66 out of sample).

How the builds ended: 5 slices filled: 439; 5-minute decision: 185; stopped out: 157; exit step taken: 52; trend continuation: 6; exit step taken (X5): 5.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 14. Re-entries filled: 54.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 844 | 41 | -8.0 (-11.1, -5.0) | -0.10898 | 10,391 |
| E2 | 708 | 46 | -5.9 (-9.2, -2.6) | -0.05069 | 10,324 |
| E3 | 629 | 45 | -5.9 (-9.4, -2.3) | -0.04030 | 10,233 |
| E4 | 541 | 44 | -6.8 (-10.2, -3.3) | -0.05596 | 10,118 |
| E5 | 467 | 50 | -7.2 (-10.4, -4.0) | -0.05948 | 10,002 |
| E6 | 15 | 27 | -10.3 (-33.3, +12.6) | -0.00218 | 13,628 |
| E7 | 6 | 0 | -32.6 (-38.1, -27.1) | -0.00363 | 10,530 |
| E8 | 3 | 0 | -26.6 (-43.4, -9.8) | -0.00088 | 6,190 |
| E9 | 1 | 0 | -35.5 (-, -) | -0.00043 | 7,430 |
| E10 | 1 | 0 | -35.7 (-, -) | -0.00044 | 7,430 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 288 | 44 | -7.2 (-13.7, -0.6) | -0.06090 | 14,842 |
| E2 | 239 | 49 | -3.0 (-10.4, +4.4) | -0.01507 | 14,821 |
| E3 | 203 | 45 | -3.0 (-11.4, +5.3) | -0.00763 | 14,923 |
| E4 | 172 | 45 | -6.0 (-13.4, +1.4) | -0.02700 | 14,911 |
| E5 | 141 | 57 | -7.5 (-14.1, -0.8) | -0.03411 | 14,920 |
| E6 | 10 | 30 | -3.2 (-35.8, +29.4) | -0.00024 | 16,355 |
| E7 | 2 | 0 | -35.2 (-35.4, -35.1) | -0.00184 | 14,870 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 3,148 | 45 | -6.8 (-8.3, -5.3) | -0.31296 | 10,256 |
| pullback slice | 14 | 43 | -7.1 (-19.7, +5.5) | -0.00028 | 11,149 |
| re-entry | 54 | 30 | -13.8 (-23.3, -4.4) | -0.01016 | 9,771 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,033 | 47 | -5.4 (-8.8, -2.1) | -0.14801 | 14,882 |
| pullback slice | 7 | 71 | +5.1 (-5.3, +15.4) | +0.00163 | 13,806 |
| re-entry | 15 | 33 | -2.2 (-28.5, +24.1) | -0.00041 | 15,859 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 340 | 4.30 | 45,742 | 47 % |
| all, losers | 504 | 3.48 | 34,557 | 53 % |
| out of sample, winners | 126 | 4.13 | 62,717 | 50 % |
| out of sample, losers | 162 | 3.30 | 48,181 | 50 % |

Fees: 276 % of the gross P&L (208 % out of sample). Net -0.37 B, max drawdown 0.37 B (out of sample: net -0.08 B, max drawdown 0.08 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 467 of 844 (55 %); 5 of the build's own: 449.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the flow gate no-go | 663 | 2,775 | 666 | 614 |
| outside the range and its edge | 164 | 658 | 145 | 79 |
| price passed the trigger beyond the slip | 40 | 105 | 87 | 13 |
| refused by C2 | 0 | 57 | 3 | 1 |
| nothing | 0 | 0 | 0 | 137 |
| at or beyond the stop | 644 | 0 | 0 | 0 |
| refused by C10 | 66 | 0 | 0 | 0 |

How the builds ended, in detail: 5 slices filled: 439; stopped out: 157; 5-minute decision: close between the wall ranges: 111; exit step taken: 52; 5-minute decision: negative gamma, no buys: 47; 5-minute decision: the other side's signal: 14; 5-minute decision: other: 11; trend continuation: 6; exit step taken (X5): 5; 5-minute decision: inside or rejected at both sides: 2.

Slip (#216): slices sent late within the slip 2,331, moves skipped 125 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b-the-build-survives-a-close-between-the-ranges-327-c:2026-10-07:2026-12-19:start -->
### pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B) + the build survives a close between the ranges (#327 C), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B) + the build survives a close between the ranges (#327 C)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | **`0.0002`** |
| between_keeps_build | **`True`** |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 549 | 38 | -0.35 (-0.42, -0.28) | -8.8 (-11.5, -6.1) | +0.6 | -193.8 | 0.36 | 52 % | 33 % | 3.9 |
| out of sample (11-26 on) | 272 | 43 | -0.28 (-0.40, -0.15) | -9.5 (-15.0, -4.1) | -0.3 | -75.4 | 0.48 | 51 % | 45 % | 4.1 |
| all | 821 | 40 | -0.33 (-0.39, -0.27) | -9.1 (-11.6, -6.5) | +0.3 | -269.2 | 0.40 | 52 % | 37 % | 4.0 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 3,272 | 1,435 | 2,259 | -83.5 (-12.6), 21.0 | +132.5 (+19.1), 29.0 | 0.80 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 40, their stop moved by the floor: 39. Trades whose last exit aimed at the next range: 0.

First exit filled in 303 of 821 trades (37%), median +19.1 bp from its slice's entry. Fees 0.52860 BTC on a gross +0.06878 BTC (769% of the gross P&L; 9.4 bp a trade). Exit fills: 418 maker (resting limits, no fee), 427 taker (at market); stops 2259, close-alls 168. At least one exit before the target range: 296 trades (36%). Giveback: 13 of the 111 trades that were +1 R or more ended <= 0 (12%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 85 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 132 | 36 | -0.37 (-0.49, -0.25) | -7.1 (-11.3, -2.9) | +2.7 | -48.9 | 0.31 | 50 % | 20 % | 3.7 |
| Q2: 22-42 bp | 158 | 41 | -0.34 (-0.46, -0.22) | -9.8 (-14.5, -5.0) | -0.2 | -53.6 | 0.37 | 52 % | 32 % | 4.1 |
| Q3: 42-85 bp | 255 | 45 | -0.32 (-0.42, -0.22) | -8.7 (-12.8, -4.6) | +0.5 | -82.2 | 0.38 | 49 % | 47 % | 4.1 |
| Q4: >= 85 bp | 269 | 37 | -0.30 (-0.44, -0.17) | -10.0 (-15.8, -4.2) | -0.8 | -81.4 | 0.48 | 54 % | 39 % | 4.0 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 85 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 19 | 37 | -0.39 (-0.74, -0.04) | -5.7 (-21.0, +9.6) | +4.0 | -7.4 | 0.33 | 58 % | 26 % | 3.5 |
| Q3: 42-85 bp | 119 | 50 | -0.29 (-0.42, -0.15) | -7.5 (-13.7, -1.3) | +1.7 | -33.9 | 0.40 | 45 % | 52 % | 4.2 |
| Q4: >= 85 bp | 133 | 39 | -0.25 (-0.47, -0.03) | -11.9 (-21.3, -2.4) | -2.7 | -33.0 | 0.57 | 54 % | 42 % | 4.0 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 411 | 39 | -0.35 (-0.43, -0.26) | -9.4 (-12.7, -6.1) | -0.1 | -142.8 | 0.37 | 53 % | 37 % | 4.0 |
| gap >= 42 bp | 272 | 38 | -0.36 (-0.46, -0.25) | -9.0 (-13.3, -4.7) | +0.3 | -96.6 | 0.37 | 54 % | 39 % | 4.0 |
| gap >= 85 bp | 136 | 35 | -0.36 (-0.51, -0.20) | -8.2 (-14.9, -1.5) | +1.1 | -48.4 | 0.39 | 54 % | 37 % | 3.9 |

Trade payoff (mean win / mean loss, bp): in sample 0.78, out of sample 0.73, all 0.77.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 205 | 31 | -0.50 (-0.60, -0.39) | -12.9 (-17.7, -8.2) | -3.4 | -101.5 | 0.23 | 62 % | 31 % | 3.9 |
| Europe 08-13 | 129 | 43 | -0.30 (-0.44, -0.15) | -8.7 (-15.0, -2.5) | +0.6 | -38.2 | 0.41 | 47 % | 36 % | 4.3 |
| US 13-21 | 360 | 42 | -0.30 (-0.40, -0.20) | -9.9 (-13.9, -6.0) | -0.6 | -106.9 | 0.44 | 50 % | 39 % | 3.9 |
| late US 21-24 | 127 | 46 | -0.18 (-0.35, -0.01) | -0.7 (-7.2, +5.9) | +8.6 | -22.6 | 0.63 | 45 % | 41 % | 4.1 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 354 | 44 | -0.34 (-0.42, -0.25) | -10.4 (-14.0, -6.8) | -1.1 | -118.8 | 0.35 | 49 % | 42 % | 3.9 |
| in a range | 467 | 37 | -0.32 (-0.41, -0.23) | -8.1 (-11.6, -4.5) | +1.4 | -150.4 | 0.43 | 54 % | 33 % | 4.0 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 385 | 43 | -0.23 (-0.33, -0.12) | -6.5 (-10.7, -2.3) | +2.9 | -86.7 | 0.55 | 47 % | 38 % | 4.2 |
| continuation pullback | 146 | 13 | -0.79 (-0.89, -0.68) | -14.9 (-18.0, -11.8) | -5.1 | -114.7 | 0.10 | 87 % | 12 % | 3.2 |
| rejection | 290 | 50 | -0.23 (-0.33, -0.14) | -9.5 (-13.8, -5.2) | -0.3 | -67.8 | 0.48 | 41 % | 49 % | 4.1 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 208 | 30 | -0.53 (-0.62, -0.43) | -13.6 (-17.4, -9.8) | -4.1 | -109.5 | 0.19 | 63 % | 31 % | 3.7 |
| sell | 613 | 43 | -0.26 (-0.34, -0.18) | -7.5 (-10.7, -4.4) | +1.8 | -159.7 | 0.49 | 48 % | 39 % | 4.1 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 196 | 43 | -0.33 (-0.44, -0.21) | -9.6 (-14.7, -4.5) | -0.4 | -64.2 | 0.37 | 50 % | 45 % | 4.1 |
| < 50 bp | 398 | 40 | -0.36 (-0.43, -0.28) | -8.7 (-11.5, -5.9) | +0.8 | -141.8 | 0.34 | 51 % | 31 % | 4.0 |
| > 100 bp | 220 | 38 | -0.27 (-0.43, -0.12) | -9.3 (-16.0, -2.7) | -0.1 | -60.1 | 0.52 | 54 % | 40 % | 3.9 |
| no next range | 7 | 14 | -0.44 (-1.54, +0.65) | -7.5 (-26.9, +12.0) | +2.4 | -3.1 | 0.48 | 86 % | 14 % | 3.1 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 75 | 39 | -0.20 (-0.51, +0.12) | -14.5 (-27.6, -1.3) | -5.2 | -14.8 | 0.65 | 53 % | 41 % | 4.2 |
| low (<= 45) | 454 | 37 | -0.37 (-0.44, -0.29) | -9.0 (-11.8, -6.2) | +0.6 | -166.6 | 0.35 | 53 % | 30 % | 4.0 |
| mid (45-70) | 292 | 45 | -0.30 (-0.40, -0.20) | -7.8 (-12.4, -3.3) | +1.4 | -87.7 | 0.42 | 49 % | 47 % | 3.9 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 206, 1: 122, 2: 58, 3: 64, 4: 65, 5: 500, 6: 7, 7: 3, 8: 1, 11: 1. Mean 3.19 over every trade opened, 3.99 over the trades with a slice (4.06 out of sample).

How the builds ended: 5 slices filled: 489; stopped out: 163; 5-minute decision: 81; exit step taken: 74; exit step taken (X5): 8; trend continuation: 6.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 6. Re-entries filled: 40.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 821 | 40 | -8.6 (-12.0, -5.3) | -0.12585 | 10,393 |
| E2 | 699 | 45 | -7.6 (-10.9, -4.3) | -0.08445 | 10,452 |
| E3 | 641 | 44 | -7.7 (-11.1, -4.2) | -0.08058 | 10,389 |
| E4 | 577 | 45 | -7.6 (-11.0, -4.3) | -0.08213 | 10,356 |
| E5 | 512 | 50 | -8.3 (-11.4, -5.2) | -0.08022 | 10,292 |
| E6 | 12 | 25 | -12.8 (-37.4, +11.7) | -0.00158 | 13,318 |
| E7 | 5 | 0 | -31.9 (-38.4, -25.4) | -0.00322 | 11,150 |
| E8 | 2 | 0 | -22.4 (-47.7, +2.9) | -0.00048 | 5,570 |
| E9 | 1 | 0 | -35.5 (-, -) | -0.00043 | 7,430 |
| E10 | 1 | 0 | -35.7 (-, -) | -0.00044 | 7,430 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 272 | 43 | -9.0 (-16.3, -1.7) | -0.07725 | 15,045 |
| E2 | 240 | 45 | -7.0 (-14.5, +0.5) | -0.04758 | 15,100 |
| E3 | 217 | 43 | -7.4 (-15.4, +0.5) | -0.04824 | 15,159 |
| E4 | 197 | 45 | -8.5 (-15.5, -1.4) | -0.05467 | 15,113 |
| E5 | 169 | 54 | -9.3 (-15.7, -2.9) | -0.05343 | 15,153 |
| E6 | 7 | 29 | -4.4 (-44.2, +35.4) | +0.00028 | 16,993 |
| E7 | 2 | 0 | -35.2 (-35.4, -35.1) | -0.00184 | 14,870 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 3,226 | 44 | -7.9 (-9.4, -6.4) | -0.44645 | 10,392 |
| pullback slice | 6 | 33 | -16.8 (-41.4, +7.8) | -0.00153 | 9,910 |
| re-entry | 40 | 20 | -20.0 (-29.8, -10.2) | -0.01184 | 10,220 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,095 | 45 | -8.2 (-11.5, -4.9) | -0.28118 | 15,109 |
| re-entry | 9 | 22 | -11.3 (-42.9, +20.4) | -0.00156 | 16,521 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 328 | 4.52 | 48,402 | 47 % |
| all, losers | 493 | 3.63 | 36,745 | 53 % |
| out of sample, winners | 118 | 4.51 | 68,859 | 49 % |
| out of sample, losers | 154 | 3.71 | 55,631 | 51 % |

Fees: 769 % of the gross P&L (1440 % out of sample). Net -0.46 B, max drawdown 0.46 B (out of sample: net -0.14 B, max drawdown 0.14 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 512 of 821 (62 %); 5 of the build's own: 500.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the flow gate no-go | 1,005 | 3,016 | 657 | 585 |
| outside the range and its edge | 3,442 | 1,679 | 153 | 92 |
| price passed the trigger beyond the slip | 40 | 107 | 85 | 10 |
| refused by C2 | 0 | 76 | 4 | 0 |
| refused by C10 | 400 | 3 | 2 | 0 |
| at or beyond the stop | 1,206 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 134 |

How the builds ended, in detail: 5 slices filled: 489; stopped out: 163; exit step taken: 74; 5-minute decision: negative gamma, no buys: 51; 5-minute decision: the other side's signal: 17; 5-minute decision: other: 11; exit step taken (X5): 8; trend continuation: 6; 5-minute decision: inside or rejected at both sides: 2.

Slip (#216): slices sent late within the slip 2,339, moves skipped 115 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b-the-build-survives-a-close-between-the-ranges-327-c:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b-the-build-survives-a-close-between-the-ranges-327-c-adds-in-favour-until-x1-327-d:2026-10-07:2026-12-19:start -->
### pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B) + the build survives a close between the ranges (#327 C) + adds in favour until X1 (#327 D), 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% (#327 B) + the build survives a close between the ranges (#327 C) + adds in favour until X1 (#327 D)**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | `1` |
| slip_pct | **`0.0002`** |
| between_keeps_build | **`True`** |
| favour_until_x1 | **`True`** |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 541 | 37 | -0.37 (-0.44, -0.30) | -9.0 (-11.9, -6.2) | +0.5 | -198.3 | 0.34 | 52 % | 31 % | 4.1 |
| out of sample (11-26 on) | 267 | 42 | -0.29 (-0.41, -0.16) | -9.8 (-15.4, -4.2) | -0.6 | -76.1 | 0.47 | 50 % | 45 % | 4.2 |
| all | 808 | 39 | -0.34 (-0.40, -0.28) | -9.3 (-11.9, -6.6) | +0.1 | -274.4 | 0.38 | 52 % | 36 % | 4.1 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 3,314 | 1,462 | 2,251 | -80.0 (-12.0), 22.0 | +135.0 (+19.5), 30.0 | 0.82 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 44, their stop moved by the floor: 43. Trades whose last exit aimed at the next range: 0.

First exit filled in 290 of 808 trades (36%), median +18.5 bp from its slice's entry. Fees 0.53800 BTC on a gross +0.09982 BTC (539% of the gross P&L; 9.4 bp a trade). Exit fills: 434 maker (resting limits, no fee), 443 taker (at market); stops 2251, close-alls 186. At least one exit before the target range: 288 trades (36%). Giveback: 12 of the 109 trades that were +1 R or more ended <= 0 (11%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 132 | 36 | -0.37 (-0.49, -0.25) | -7.4 (-11.6, -3.1) | +2.4 | -48.9 | 0.31 | 49 % | 19 % | 3.8 |
| Q2: 22-42 bp | 153 | 41 | -0.35 (-0.48, -0.23) | -10.3 (-15.2, -5.5) | -0.8 | -53.7 | 0.36 | 52 % | 30 % | 4.2 |
| Q3: 42-84 bp | 223 | 43 | -0.38 (-0.47, -0.28) | -9.5 (-13.7, -5.4) | -0.2 | -83.9 | 0.29 | 50 % | 44 % | 4.2 |
| Q4: >= 84 bp | 293 | 38 | -0.29 (-0.42, -0.16) | -9.5 (-15.2, -3.7) | -0.2 | -84.8 | 0.49 | 53 % | 41 % | 4.1 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 18 | 39 | -0.41 (-0.78, -0.04) | -7.2 (-25.0, +10.6) | +2.5 | -7.4 | 0.33 | 61 % | 28 % | 3.5 |
| Q3: 42-84 bp | 101 | 47 | -0.32 (-0.46, -0.18) | -8.5 (-15.5, -1.4) | +0.7 | -32.5 | 0.34 | 47 % | 48 % | 4.3 |
| Q4: >= 84 bp | 147 | 40 | -0.24 (-0.44, -0.04) | -11.0 (-19.6, -2.4) | -1.8 | -35.3 | 0.56 | 50 % | 46 % | 4.2 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 403 | 38 | -0.37 (-0.45, -0.28) | -9.6 (-13.2, -6.1) | -0.2 | -147.3 | 0.35 | 53 % | 36 % | 4.2 |
| gap >= 42 bp | 268 | 37 | -0.38 (-0.48, -0.27) | -9.1 (-13.8, -4.3) | +0.3 | -101.0 | 0.35 | 54 % | 38 % | 4.1 |
| gap >= 84 bp | 146 | 35 | -0.34 (-0.50, -0.18) | -7.9 (-15.6, -0.2) | +1.4 | -49.5 | 0.42 | 55 % | 36 % | 4.1 |

Trade payoff (mean win / mean loss, bp): in sample 0.80, out of sample 0.76, all 0.79.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 204 | 31 | -0.49 (-0.60, -0.38) | -13.3 (-18.1, -8.6) | -3.8 | -100.7 | 0.23 | 61 % | 30 % | 4.0 |
| Europe 08-13 | 124 | 42 | -0.32 (-0.46, -0.18) | -10.0 (-16.3, -3.8) | -0.5 | -39.9 | 0.37 | 48 % | 36 % | 4.5 |
| US 13-21 | 358 | 41 | -0.30 (-0.40, -0.20) | -9.3 (-13.6, -5.1) | +0.0 | -107.4 | 0.44 | 49 % | 38 % | 4.0 |
| late US 21-24 | 122 | 43 | -0.22 (-0.38, -0.05) | -1.7 (-8.2, +4.9) | +7.7 | -26.4 | 0.56 | 46 % | 39 % | 4.2 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 349 | 41 | -0.37 (-0.45, -0.29) | -11.5 (-15.3, -7.7) | -2.1 | -129.0 | 0.30 | 48 % | 40 % | 4.2 |
| in a range | 459 | 37 | -0.32 (-0.41, -0.23) | -7.6 (-11.3, -4.0) | +1.8 | -145.4 | 0.44 | 54 % | 33 % | 4.1 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 378 | 43 | -0.22 (-0.32, -0.12) | -6.0 (-10.3, -1.7) | +3.4 | -82.7 | 0.56 | 47 % | 38 % | 4.2 |
| continuation pullback | 145 | 13 | -0.78 (-0.89, -0.68) | -14.7 (-17.8, -11.6) | -4.9 | -113.7 | 0.10 | 87 % | 12 % | 3.2 |
| rejection | 285 | 47 | -0.27 (-0.36, -0.18) | -10.9 (-15.4, -6.3) | -1.6 | -78.0 | 0.40 | 40 % | 46 % | 4.4 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 204 | 28 | -0.54 (-0.64, -0.45) | -14.5 (-18.2, -10.7) | -4.9 | -110.9 | 0.18 | 64 % | 28 % | 3.8 |
| sell | 604 | 43 | -0.27 (-0.35, -0.20) | -7.5 (-10.8, -4.3) | +1.8 | -163.5 | 0.47 | 48 % | 38 % | 4.2 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 191 | 41 | -0.34 (-0.46, -0.23) | -10.1 (-15.4, -4.8) | -0.8 | -65.6 | 0.35 | 50 % | 44 % | 4.2 |
| < 50 bp | 395 | 39 | -0.38 (-0.45, -0.30) | -9.4 (-12.1, -6.6) | +0.2 | -148.7 | 0.31 | 51 % | 29 % | 4.1 |
| > 100 bp | 215 | 38 | -0.27 (-0.42, -0.11) | -8.5 (-15.6, -1.4) | +0.7 | -57.0 | 0.53 | 52 % | 41 % | 4.1 |
| no next range | 7 | 14 | -0.44 (-1.54, +0.65) | -7.5 (-26.9, +12.0) | +2.4 | -3.1 | 0.48 | 86 % | 14 % | 3.1 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 81 | 40 | -0.22 (-0.50, +0.07) | -14.4 (-26.3, -2.4) | -5.1 | -17.5 | 0.60 | 49 % | 44 % | 4.2 |
| low (<= 45) | 451 | 37 | -0.37 (-0.45, -0.29) | -9.0 (-11.8, -6.1) | +0.6 | -166.6 | 0.34 | 53 % | 29 % | 4.1 |
| mid (45-70) | 276 | 43 | -0.33 (-0.43, -0.23) | -8.3 (-13.4, -3.3) | +0.9 | -90.3 | 0.39 | 50 % | 45 % | 4.2 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 205, 1: 108, 2: 50, 3: 56, 4: 55, 5: 526, 6: 8, 7: 3, 8: 1, 11: 1. Mean 3.27 over every trade opened, 4.10 over the trades with a slice (4.18 out of sample).

How the builds ended: 5 slices filled: 514; stopped out: 160; 5-minute decision: 72; exit step taken: 49; trend continuation: 7; exit step taken (X5): 6.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 3. Re-entries filled: 44.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 808 | 39 | -8.1 (-11.6, -4.5) | -0.11829 | 10,472 |
| E2 | 700 | 44 | -6.6 (-10.2, -3.1) | -0.07528 | 10,511 |
| E3 | 650 | 44 | -6.7 (-10.3, -3.0) | -0.07619 | 10,502 |
| E4 | 594 | 44 | -7.5 (-10.9, -4.0) | -0.08628 | 10,423 |
| E5 | 539 | 52 | -7.5 (-10.6, -4.4) | -0.07731 | 10,328 |
| E6 | 13 | 31 | -6.4 (-32.3, +19.5) | +0.00016 | 13,438 |
| E7 | 5 | 0 | -31.9 (-38.4, -25.4) | -0.00322 | 11,150 |
| E8 | 2 | 0 | -22.4 (-47.7, +2.9) | -0.00048 | 5,570 |
| E9 | 1 | 0 | -35.5 (-, -) | -0.00043 | 7,430 |
| E10 | 1 | 0 | -35.7 (-, -) | -0.00044 | 7,430 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 267 | 43 | -8.6 (-15.9, -1.3) | -0.07414 | 15,369 |
| E2 | 238 | 45 | -6.2 (-13.9, +1.6) | -0.04636 | 15,352 |
| E3 | 221 | 44 | -6.9 (-15.0, +1.3) | -0.04947 | 15,389 |
| E4 | 202 | 45 | -9.3 (-16.3, -2.2) | -0.05986 | 15,235 |
| E5 | 179 | 57 | -8.2 (-14.6, -1.7) | -0.05071 | 15,221 |
| E6 | 8 | 38 | +5.0 (-34.1, +44.0) | +0.00202 | 16,728 |
| E7 | 2 | 0 | -35.2 (-35.4, -35.1) | -0.00184 | 14,870 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 3,267 | 44 | -7.2 (-8.8, -5.7) | -0.43096 | 10,464 |
| pullback slice | 3 | 33 | -11.8 (-59.2, +35.6) | -0.00038 | 7,430 |
| re-entry | 44 | 23 | -14.7 (-27.2, -2.2) | -0.00684 | 10,473 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,105 | 46 | -7.9 (-11.2, -4.6) | -0.28419 | 15,322 |
| re-entry | 12 | 33 | +7.2 (-30.8, +45.3) | +0.00384 | 16,108 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 315 | 4.79 | 51,709 | 47 % |
| all, losers | 493 | 3.66 | 37,281 | 53 % |
| out of sample, winners | 113 | 4.79 | 74,373 | 49 % |
| out of sample, losers | 154 | 3.74 | 56,621 | 51 % |

Fees: 539 % of the gross P&L (1053 % out of sample). Net -0.43 B, max drawdown 0.44 B (out of sample: net -0.14 B, max drawdown 0.14 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 539 of 808 (67 %); 5 of the build's own: 527.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the flow gate no-go | 1,004 | 2,977 | 650 | 638 |
| outside the range and its edge | 3,387 | 114 | 35 | 11 |
| price passed the trigger beyond the slip | 42 | 105 | 82 | 12 |
| refused by C2 | 0 | 75 | 3 | 1 |
| at or beyond the stop | 1,207 | 0 | 0 | 0 |
| refused by C10 | 400 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 146 |

How the builds ended, in detail: 5 slices filled: 514; stopped out: 160; exit step taken: 49; 5-minute decision: negative gamma, no buys: 46; 5-minute decision: the other side's signal: 15; 5-minute decision: other: 11; trend continuation: 7; exit step taken (X5): 6.

Slip (#216): slices sent late within the slip 2,355, moves skipped 118 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-dca-both-ways-the-slip-refusal-modelled-327-slip-0-02-327-b-the-build-survives-a-close-between-the-ranges-327-c-adds-in-favour-until-x1-327-d:2026-10-07:2026-12-19:end -->

<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-the-last-price-3-s-after-the-close:2026-10-07:2026-12-19:start -->
### pullback slices live + the slip refusal modelled (#327) + the last price 3 s after the close, 2026-10-07 → 2026-12-19 (C3-C5 out of the way)

Config: **pullback slices live + the slip refusal modelled (#327) + the last price 3 s after the close**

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
| pullback_rsi | `True` |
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
| exit_fee | `maker` |
| fee_scope | `slice` |
| first_exit_min_profit | `0.0005` |
| first_exit_averages | `True` |
| breakout_add | `False` |
| min_gap_bp | `None` |
| fast_no_progress_s | `None` |
| fast_no_progress_bp | `5.0` |
| fast_flow_usd | `None` |
| fast_flow_window_s | `120` |
| fast_tight_bp | `None` |
| fast_release_bp | `10.0` |
| fast_horizon_s | `1800` |
| ema9_rsi_band | `None` |
| reentry_time_stop | `False` |
| reentry_min_stop_bp | `25.0` |
| pullback_min_stop_bp | `25.0` |
| stop_atr | `off` |
| stop_atr_k | `1.0` |
| us_open | `all` |
| us_open_minutes | `15` |
| intra_candle | `False` |
| intra_confirm | `none` |
| slip_refusal | **`True`** |
| slip_latency_s | **`3`** |
| slip_pct | `None` |
| between_keeps_build | `False` |
| favour_until_x1 | `False` |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (to 11-25) | 561 | 42 | -0.28 (-0.35, -0.21) | -6.0 (-8.7, -3.4) | +3.1 | -154.9 | 0.46 | 48 % | 41 % | 2.4 |
| out of sample (11-26 on) | 268 | 40 | -0.28 (-0.40, -0.16) | -7.4 (-12.9, -2.0) | +1.3 | -74.7 | 0.51 | 56 % | 41 % | 2.2 |
| all | 829 | 41 | -0.28 (-0.34, -0.22) | -6.5 (-9.0, -4.0) | +2.5 | -229.6 | 0.48 | 50 % | 41 % | 2.3 |

Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners +149 points, +31 bp, 5.6 min; payoff 4.85):

| slices | winners | stopped | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff |
|---|---|---|---|---|---|
| 1,915 | 812 | 1,254 | -94.8 (-14.4), 17.0 | +152.5 (+20.9), 27.5 | 0.85 |

Negative-gamma buys opened on the flow: 0 trades (+0.00000 BTC). Re-entries filled: 126, their stop moved by the floor: 125. Trades whose last exit aimed at the next range: 0.

First exit filled in 339 of 829 trades (41%), median +23.2 bp from its slice's entry. Fees 0.28649 BTC on a gross +0.03273 BTC (875% of the gross P&L; 9.0 bp a trade). Exit fills: 348 maker (resting limits, no fee), 218 taker (at market); stops 1254, close-alls 95. At least one exit before the target range: 287 trades (35%). Giveback: 19 of the 116 trades that were +1 R or more ended <= 0 (16%).

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 138 | 45 | -0.19 (-0.32, -0.06) | -2.8 (-7.5, +1.9) | +6.5 | -26.6 | 0.55 | 37 % | 43 % | 2.3 |
| Q2: 22-42 bp | 152 | 43 | -0.32 (-0.44, -0.20) | -9.3 (-14.1, -4.5) | -0.0 | -49.1 | 0.37 | 49 % | 38 % | 2.3 |
| Q3: 42-84 bp | 227 | 45 | -0.27 (-0.38, -0.16) | -6.0 (-10.3, -1.8) | +2.8 | -60.5 | 0.49 | 51 % | 45 % | 2.5 |
| Q4: >= 84 bp | 306 | 37 | -0.30 (-0.41, -0.18) | -7.1 (-12.2, -2.1) | +1.6 | -91.0 | 0.49 | 56 % | 39 % | 2.2 |

**Gap quartiles** (edges from the in-sample half: 22, 42, 84 bp), out of sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1: < 22 bp | 0 | | | | | | | | | |
| Q2: 22-42 bp | 12 | 42 | -0.25 (-0.83, +0.32) | -15.4 (-45.9, +15.1) | -6.3 | -3.0 | 0.57 | 58 % | 33 % | 2.6 |
| Q3: 42-84 bp | 95 | 53 | -0.19 (-0.35, -0.03) | -3.0 (-10.6, +4.5) | +5.5 | -18.0 | 0.59 | 45 % | 49 % | 2.3 |
| Q4: >= 84 bp | 160 | 33 | -0.33 (-0.50, -0.16) | -9.4 (-17.0, -1.8) | -0.6 | -52.6 | 0.48 | 61 % | 37 % | 2.1 |

In sample, the trades a gap filter at each edge would keep (the filter's X):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gap >= 22 bp | 418 | 41 | -0.30 (-0.38, -0.22) | -7.1 (-10.3, -4.0) | +1.8 | -126.9 | 0.43 | 51 % | 40 % | 2.4 |
| gap >= 42 bp | 278 | 40 | -0.29 (-0.40, -0.19) | -6.3 (-10.5, -2.2) | +2.5 | -80.9 | 0.47 | 52 % | 41 % | 2.5 |
| gap >= 84 bp | 146 | 40 | -0.26 (-0.41, -0.11) | -4.6 (-11.2, +2.0) | +4.1 | -38.4 | 0.51 | 50 % | 40 % | 2.3 |

Trade payoff (mean win / mean loss, bp): in sample 0.84, out of sample 0.97, all 0.89.

**Session (UTC; Asia 00-08, Europe 08-13, US 13-21)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 182 | 37 | -0.36 (-0.49, -0.24) | -9.7 (-14.2, -5.2) | -0.7 | -65.9 | 0.36 | 53 % | 39 % | 2.3 |
| Europe 08-13 | 141 | 40 | -0.30 (-0.44, -0.16) | -8.5 (-14.1, -3.0) | +0.3 | -42.7 | 0.43 | 50 % | 40 % | 2.3 |
| US 13-21 | 350 | 43 | -0.25 (-0.35, -0.15) | -6.2 (-10.5, -2.0) | +2.8 | -87.5 | 0.53 | 51 % | 42 % | 2.3 |
| late US 21-24 | 156 | 45 | -0.21 (-0.35, -0.07) | -1.4 (-7.2, +4.4) | +7.4 | -33.4 | 0.57 | 47 % | 42 % | 2.4 |

**Location (the decision's close; a setup trade: its first fill)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| between ranges | 322 | 44 | -0.31 (-0.39, -0.22) | -7.5 (-11.4, -3.6) | +1.3 | -98.3 | 0.40 | 48 % | 45 % | 2.2 |
| in a range | 507 | 40 | -0.26 (-0.34, -0.18) | -5.8 (-9.1, -2.6) | +3.2 | -131.3 | 0.53 | 52 % | 38 % | 2.4 |

**Rule**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 437 | 44 | -0.19 (-0.28, -0.10) | -4.7 (-8.4, -1.0) | +4.3 | -83.4 | 0.62 | 46 % | 42 % | 2.4 |
| continuation pullback | 130 | 15 | -0.68 (-0.82, -0.54) | -11.4 (-15.3, -7.4) | -1.8 | -88.5 | 0.18 | 83 % | 16 % | 2.0 |
| rejection | 262 | 50 | -0.22 (-0.31, -0.13) | -7.1 (-11.6, -2.5) | +1.6 | -57.7 | 0.50 | 40 % | 51 % | 2.3 |

**Side**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 190 | 33 | -0.51 (-0.61, -0.41) | -11.7 (-15.5, -8.0) | -2.5 | -96.7 | 0.21 | 63 % | 33 % | 2.3 |
| sell | 639 | 44 | -0.21 (-0.28, -0.14) | -4.9 (-8.0, -1.9) | +4.0 | -132.9 | 0.58 | 46 % | 43 % | 2.3 |

**Gap from the entry range to the next wall range, at the decision**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| 50-100 bp | 216 | 42 | -0.31 (-0.42, -0.19) | -7.9 (-12.7, -3.0) | +0.9 | -66.8 | 0.44 | 54 % | 40 % | 2.4 |
| < 50 bp | 394 | 45 | -0.26 (-0.34, -0.18) | -6.0 (-9.0, -3.0) | +3.2 | -102.1 | 0.46 | 44 % | 43 % | 2.4 |
| > 100 bp | 213 | 36 | -0.27 (-0.42, -0.13) | -6.0 (-12.4, +0.4) | +2.7 | -58.3 | 0.53 | 56 % | 39 % | 2.1 |
| no next range | 6 | 17 | -0.41 (-1.57, +0.76) | -4.1 (-26.5, +18.3) | +5.6 | -2.4 | 0.51 | 83 % | 17 % | 1.7 |

**The day's DVOL (C1's bands)**, all days

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high (> 70) | 82 | 37 | -0.27 (-0.52, -0.03) | -8.5 (-20.2, +3.3) | +0.3 | -22.5 | 0.56 | 61 % | 37 % | 1.9 |
| low (<= 45) | 463 | 42 | -0.28 (-0.35, -0.20) | -5.9 (-8.8, -3.0) | +3.2 | -128.4 | 0.45 | 47 % | 39 % | 2.4 |
| mid (45-70) | 284 | 43 | -0.28 (-0.38, -0.17) | -6.9 (-11.3, -2.4) | +1.9 | -78.7 | 0.49 | 52 % | 45 % | 2.4 |

**Slice building (#304)**

Trades by slices entered (0 = no slice filled): 0: 374, 1: 329, 2: 214, 3: 120, 4: 59, 5: 96, 6: 5, 7: 2, 8: 1, 9: 1, 10: 1, 11: 1. Mean 1.59 over every trade opened, 2.31 over the trades with a slice (2.18 out of sample).

How the builds ended: 5-minute decision: 427; stopped out: 187; exit step taken: 106; 5 slices filled: 74; exit step taken (X5): 18; trend continuation: 17.

Favour adds (#304 A): 0 signals, 0 filled, 0 refused, 0 unfilled. Breakout adds filled: 0. Pullback slices filled: 34. Re-entries filled: 126.

P&L by slice number, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 829 | 41 | -7.4 (-10.7, -4.0) | -0.08758 | 10,243 |
| E2 | 500 | 44 | -8.8 (-11.9, -5.8) | -0.08630 | 10,137 |
| E3 | 286 | 44 | -7.2 (-11.1, -3.2) | -0.05255 | 9,875 |
| E4 | 166 | 45 | -4.5 (-10.2, +1.1) | -0.01437 | 9,312 |
| E5 | 107 | 44 | -7.1 (-13.5, -0.6) | -0.01343 | 8,786 |
| E6 | 11 | 45 | +5.2 (-25.1, +35.4) | +0.00077 | 10,811 |
| E7 | 6 | 17 | -19.0 (-50.9, +13.0) | -0.00325 | 10,528 |
| E8 | 4 | 50 | +19.7 (-55.5, +94.9) | +0.00489 | 10,218 |
| E9 | 3 | 0 | -35.3 (-35.5, -35.0) | -0.00091 | 6,190 |
| E10 | 2 | 0 | -35.3 (-35.7, -34.9) | -0.00059 | 5,570 |
| E11 | 1 | 0 | -35.3 (-, -) | -0.00043 | 7,430 |

P&L by slice number, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| E1 | 268 | 41 | -5.0 (-13.7, +3.6) | -0.03568 | 14,951 |
| E2 | 164 | 43 | -9.6 (-15.8, -3.5) | -0.05349 | 14,754 |
| E3 | 83 | 39 | -12.5 (-21.1, -3.9) | -0.03948 | 14,733 |
| E4 | 40 | 42 | -3.3 (-18.4, +11.9) | -0.00698 | 13,938 |
| E5 | 21 | 38 | -9.3 (-31.6, +13.0) | -0.00725 | 13,806 |
| E6 | 4 | 50 | +16.3 (-42.3, +74.9) | +0.00098 | 16,728 |
| E7 | 2 | 0 | -35.4 (-35.5, -35.3) | -0.00239 | 18,585 |
| E8 | 1 | 100 | +127.6 (-, -) | +0.00553 | 22,300 |

P&L by slice kind, all days:

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 1,755 | 42 | -7.6 (-9.5, -5.6) | -0.24255 | 10,077 |
| pullback slice | 34 | 53 | -4.1 (-16.9, +8.7) | -0.00343 | 9,508 |
| re-entry | 126 | 40 | -6.8 (-13.6, +0.1) | -0.00778 | 8,906 |

P&L by slice kind, out of sample (11-26 on):

| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |
|---|---|---|---|---|---|
| build | 540 | 40 | -8.2 (-13.1, -3.2) | -0.14258 | 14,867 |
| pullback slice | 11 | 73 | -2.7 (-12.4, +7.0) | -0.00122 | 12,839 |
| re-entry | 32 | 44 | +8.2 (-10.4, +26.8) | +0.00505 | 14,171 |

Size on winning and losing trades:

| sample | trades | mean slices | mean USD entered | share of the USD entered |
|---|---|---|---|---|
| all, winners | 344 | 2.37 | 23,495 | 42 % |
| all, losers | 485 | 2.27 | 22,779 | 58 % |
| out of sample, winners | 108 | 2.25 | 33,143 | 42 % |
| out of sample, losers | 160 | 2.12 | 31,523 | 58 % |

Fees: 875 % of the gross P&L (1068 % out of sample). Net -0.24 B, max drawdown 0.24 B (out of sample: net -0.06 B, max drawdown 0.07 B).

**What blocked the next slice (#327)**

Trades reaching 5 slices: 107 of 829 (13 %); 5 of the build's own: 77.

Closes that placed no slice (one per 30 s close, as the journal's "no slice" lines):

| blocker | before E1 | after E1 | builds blocked at least once | builds where it blocked most |
|---|---|---|---|---|
| the DCA order | 0 | 10,912 | 673 | 501 |
| the flow gate no-go | 931 | 2,250 | 569 | 175 |
| outside the range and its edge | 209 | 1,315 | 221 | 80 |
| price passed the trigger beyond the slip | 426 | 531 | 305 | 10 |
| refused by C2 | 0 | 26 | 7 | 0 |
| refused by C10 | 66 | 0 | 0 | 0 |
| nothing | 0 | 0 | 0 | 63 |
| at or beyond the stop | 651 | 0 | 0 | 0 |

How the builds ended, in detail: 5-minute decision: close between the wall ranges: 263; stopped out: 187; exit step taken: 106; 5-minute decision: negative gamma, no buys: 100; 5 slices filled: 74; 5-minute decision: the other side's signal: 42; 5-minute decision: other: 19; exit step taken (X5): 18; trend continuation: 17; 5-minute decision: inside or rejected at both sides: 3.

Slip (#216): slices sent late within the slip 700, moves skipped 101 (only with the slip refusal modelled).
<!-- playbook-replay-single:pullback-slices-live-the-slip-refusal-modelled-327-the-last-price-3-s-after-the-close:2026-10-07:2026-12-19:end -->
