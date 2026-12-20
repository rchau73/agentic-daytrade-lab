# Sweep beyond an extreme and a fast reclaim (#204, E4 §8 shadow mode)

**The owner's case, 2026-12-20.** At **03:08:30 UTC** a 30 s candle of BTC-PERPETUAL swept the day's low (46,179.0, made 30 s earlier, −1.85 % from the open 47,049.5) down to **46,129.5** and closed at **46,261.0**, at the top of its range, with buyers ahead (**1.86M vs 1.49M USD**), on a day already about −2 %. The price then rose about +0.9 % from the low. #194 diluted this among every touch of the open's % levels and found one lead: beyond ±1 sigma, % levels reverse a little more than their controls.

**The hypothesis (shadow mode: no orders, hypothetical trades journaled, the owner promotes it later).** This page tests it with the shadow's own code on the research store, and the same definition now runs every 30 s in the bot's shadow runner (`shadow/sweep.py`, `shadow/ladder.py`).

**Status: rejected. No edge after Deribit taker fees, in or out of sample, on either source; the setup is barely better than random stop entries with the same stop and ladder, and only before costs.**
- **Out of sample (2026-10-20 → 2026-12-19, run once), the defaults:** −0.28 R a trade (95 % CI −0.35 to −0.22), −13.5 bp, n = 637 on Binance; the in-sample pick (day ≥ 2 %, sweep ≥ 8 bp, close in the top 20 %) −0.24 R (−0.35 to −0.14), n = 229.
- **Deribit, the full definition (aggression ≥ 1.1× in the reclaim candle):** −0.25 R (−0.34 to −0.16), −12.9 bp, n = 350; without the aggression filter −0.28 R (n = 560). The aggression filter keeps 63 % of the trades and adds +0.03 R: within noise.
- **Before costs the setup is flat** (gross −0.02 to −0.05 R); random stop entries on the same days with the same stop and ladder are −0.07 to −0.18 R gross. So the sweep timing is worth ~0.05–0.15 R over random, and the round trip's fees (~10 bp on a ~30 bp stop, ≈ 0.25 R) take it all.
- **Beyond ±1 sigma** (the #194 lead) does no better: −0.27 R out of sample (n = 186) and −0.25 R on Deribit (n = 102), the same as inside ±1 sigma.
- **The named case would have been a small win**: the shadow fires at 03:09:00, long, entry 46,295.5 at 03:09:30, stop 46,128.5 (under 46,129.5), and the ladder ends it at **+0.18 R** (MFE 1.03 R). One trade like 637 that average −0.28 R.

## Headline

| variant | sample | n | E [R] (95 % CI) | E [bp] | gross E [R] |
|---|---|---|---|---|---|
| defaults, Binance | in | 619 | −0.29 (−0.35, −0.24) | −11.7 | −0.05 |
| in-sample pick, Binance | in | 181 | −0.22 (−0.33, −0.11) | −9.1 | +0.00 |
| random stop entries (pick's trades), Binance | in | 289 | −0.39 (−0.45, −0.33) | −18.4 | −0.18 |
| **defaults, Binance** | **out** | **637** | **−0.28 (−0.35, −0.22)** | **−13.5** | −0.05 |
| **in-sample pick, Binance** | **out** | **229** | **−0.24 (−0.35, −0.14)** | **−13.4** | −0.03 |
| random stop entries, Binance | out | 360 | −0.31 (−0.37, −0.25) | −16.1 | −0.12 |
| **defaults, Deribit, aggression ≥ 1.1×** | out | **350** | **−0.25 (−0.34, −0.16)** | **−12.9** | −0.02 |
| defaults, Deribit, aggression not read | out | 560 | −0.28 (−0.35, −0.22) | −14.1 | −0.05 |
| random stop entries, Deribit | out | 524 | −0.29 (−0.35, −0.23) | −13.6 | −0.07 |

**Counts by extreme type** (signals, traded or not, the defaults; a signal that swept two kinds counts in both): Binance, 7 months, 3,876 signals: day extreme 1,091 (719 beyond ±1 sigma), open % 1,531 (105), sigma 424 (all beyond ±1 sigma by construction), wall edge 559 (155; walls from 2026-10-07 only), previous day 523 (76). Deribit, 39 days, with the aggression filter, 778: day extreme 170 (90), open % 307 (1), sigma 87, wall edge 186 (53), previous day 86 (8). About **20 a day** on Deribit: the definition is far from rare.

## What the numbers say

1. **It is not an edge, it is a coin flip that pays fees.** Win rate ~31 %, average win +0.6 R, average loss −0.7 R; median MFE 0.6 R. The ladder's first level (usually EMA 9 or a wall edge) is reached in ~60 % of trades, exit 2 in ~50 %, exit 4 in ~25 %, and a confirmed runner in 5 % (Deribit; never on Binance, which has no aggressor side). Half the trades end at the stop, a quarter at break-even.
2. **The reclaim's quality barely matters.** A deeper sweep (≥ 8 bp) and a close in the top 20 % of the range do best in sample (−0.22 R vs −0.29 R) and keep that small advantage out of sample (−0.24 vs −0.28), but both are negative with CIs well below zero.
3. **Buyers ahead in the reclaim candle (Deribit) add nothing measurable** (+0.03 R, n = 350 vs 560). The per-second absorption and delta-turn signs could not be tested: the research store has no per-second flow; the shadow records them live (score and reason), so the shadow run will tell.
4. **No extreme type stands out after costs.** Out of sample on Binance every type is between −0.22 and −0.38 R. On Deribit the **wall edges** are the least bad (−0.06 R, CI −0.27 to +0.15, gross +0.18 R, n = 86) and the late US session is positive (+0.17 R, n = 32): two of ~30 splits, small samples, the kind of result expected by chance. Worth watching in the shadow, not acting on.
5. **The day beyond ±1 sigma does not help** (the #194 lead was a 5-point reversal-rate difference at the smallest reversal; it does not survive as trades with a 25 bp stop and the ladder).
6. **The issue's −2 % reads as −1.5 %.** At 03:08:30 the day's low before the sweep was −1.85 % from the recorded open (47,049.5); the −2 % level (46,108.5) was never reached (the sweep stopped at −1.96 %). With a 2 % day-extreme threshold the case would not fire, so the default is 1.5 %; the 2 % cells are within 0.03 R of their 1.5 % twins in sample (−0.22 to −0.30 R against −0.24 to −0.31 R).

## The named case: 2026-12-20 03:08:30 UTC (the shadow runner's replay)

From the monitor's recording of that morning (30 s and 5 min candles with their aggression, the walls rows, the day's sigma; the research store ends on 2026-12-19), replayed by `shadow/runner.py` with the default settings (`tests/test_shadow_sweep.py` pins it):
- **Signal at 03:09:00 UTC, long**: the 03:08:30 candle swept the day's low 46,179.0 (−1.85 %, made 30 s earlier) by 10.7 bp to **46,129.5** (−1.96 %, −0.75 sigma) and closed at **46,261.0**, 100 % of its range, buys **1.86M** vs sells **1.49M** USD (the candle's: no per-second flow was kept). Extreme type: day extreme; outside the wall ranges; regime positive.
- **Entry 03:09:30 at 46,295.5** (the first 30 s close above the buy-stop 46,262.0), **stop 46,128.5** (2 ticks under the sweep; 36 bp from the entry, above the 25 bp minimum), R 213 USD with the round trip's fees.
- **Exits**: exit 1 (15 %) at 46,407.0, 03:30:30 (the call wall 46,500's range edge, merged with EMA 9); exit 2 (20 %) at 46,439.3 (SMA 20), 04:25:00, all stops to break-even; exit 3 (20 %) at 46,494.5 (the 5 min swing high), 04:25:30; the rest (45 %) at break-even, 05:17:00. **Result +0.18 R** (MFE 1.03 R, MAE 0.50 R).
- The owner's "+0.9 % ≈ 3.6 R" measures from the sweep's low to the morning's high with a 25 bp stop and no exits on the way; the playbook's ladder takes 55 % off at the first three levels and the price came back to the entry before going on.

## Proposal for the owner (tier 2: your decision)

- **Do not promote it.** On 7 months of spot and 39 days of Deribit with aggression, the sweep reclaim loses ~0.25–0.3 R a trade after fees, in and out of sample, like random stop entries with the same stop.
- **Let the shadow run it anyway, as the decision of 2026-12-20 asks of every shadow setup** (1–2 weeks, no orders): it reads what this study could not, the per-second absorption and delta turn at the reclaim, and the analyst will compare its live trades with these numbers. If it is to be narrowed first, the least bad corners here are the **wall edges** and sweeps of ≥ 8 bp with a close in the top 20 %; neither is significant.
- **Re-entries (E4 §7) are not simulated** (one position per signal); they would add trades at EMA 9/SMA 20 pullbacks, each paying the same fees, so they are unlikely to turn a negative expectancy positive.

## The definition (the shadow's, `DefendedSettings` sweep fields, adjustable at runtime)

| | long (a short mirrors it) | default |
|---|---|---|
| Extreme | the **day's low** once the day is ≥ `sweep_extreme_sigma` sigma or ≥ `sweep_extreme_pct` % below the open; the open's **% levels** at least `sweep_level_min_pct` % away; the **sigma** levels −1/−2; each ranked **put wall's lower edge**; the **previous day's low** | 1.5 sigma, **1.5 %** (the issue said 2 %: the owner's case was at −1.85/−1.96 %, see below), ±1 % |
| Sweep | a 30 s candle trades below the level by ≥ `sweep_min_bp`, the candle before it closed above it | 3 bp |
| Not a breakdown | the sweep's extreme at most `sweep_max_bp` beyond the level | 60 bp |
| Reclaim | a 30 s close back above the level, on the sweep candle or within the next `sweep_reclaim_candles` (none of those in between closed above) | 2 candles |
| … near its high | (close − low) / (high − low) ≥ `sweep_close_fraction` | 0.6 |
| … buyers ahead | buys ≥ `sweep_aggression_ratio` × sells in its seconds (the per-second flow), else in the candle | 1.1 × |
| … flow signs | absorption at the low, delta turning (the defended level's), when the per-second flow is there: score and reason only | — |
| Entry | a buy-stop one tick above the reclaim candle, filled on the first 30 s close above it, at that close, within 4 candles | — |
| Stop | 2 ticks below the sweep's extreme, at least `sweep_min_stop_bp` below the trigger; **no clock time stop** | 25 bp |
| R | includes the round trip's taker fees (0.05 % a side) | on |
| Exits (E4 §5–§6) | the ladder: X1 EMA 9, X2 SMA 20, X3 VWAP (5 min), X4 the 5 min swing high, X5 the next ranked wall range; close levels (≤ 0.25 × ATR 14) merge; steps 1–4 on touch, in order: **15 / 20 / 20 / 20 %** | — |
| Break-even (E4 §4) | after exit 1, 40 % (2 slices) at the entry; after exit 2, all | — |
| Runner (step 5, 25 %) | stays only if step 4's candle confirms a breakout (range and volume ≥ 1.5 × the 10 before, flow on our side), targets the next level, trails at the open of the last impulsive 5 min candle | — |
| Safety | a trade still open after 24 h exits at the close | 1,440 min |
| **Re-entries (E4 §7)** | **not simulated**: one position per signal. The pullback re-entries need the §7 RSI and flow gates per slice; they are left to a later story (the journal's ladder exits show where they would start). | — |

## Method

| | |
|---|---|
| Data | Binance spot 30 s, 2026-05-19 → 2026-12-19 (**no aggressor side**: the reclaim's aggression is not read and the runner's breakout never confirms there); Deribit BTC-PERPETUAL 30 s rebuilt from trades, 2026-11-11 → 2026-12-19 (buys and sells per bar: the full definition); DVOL hourly; the ranked walls' hourly rows from 2026-10-07. |
| As known at each bar | the open (the day's 00:00 bar), sigma = open × DVOL / 100 / √365 (the DVOL closed by 00:00, as `volatility-and-sigma.md`), the previous day's high/low, the walls row stamped before the bar, the 5 min indicators once their candle closed. |
| Same code | each bar goes through `sweep.detect`, `simulator.on_close_pending` and `ladder.on_close` (`research/sweep_reclaim.py`), one trade at a time. |
| Walk-forward | an 8-cell grid (day extreme 1.5/2 %, sweep ≥ 3/8 bp, close ≥ 0.6/0.8) chosen on Binance before 2026-10-20 (≥ 30 trades); the chosen cell and the defaults run once from 2026-10-20; Deribit (inside those months) a second look, never used to choose. |
| Baseline | for each trade, 3 random bars of the same UTC day: same side, a stop entry one tick beyond the bar, the same stop distance, the same ladder. |
| Costs | taker 0.05 % on every fill (in R and in bp); sensitivity: no fees, maker steps 1–4. Stops fill at their price (no slippage, no gap): slightly optimistic. |
| Splits | the extreme types swept, the day beyond ±1 sigma at the sweep's extreme, side, session (UTC). |

Run it: `adl-research --root research-data sweep-reclaim --report docs/research/sweep-reclaim.md` (rewrites the block below; the named case replays `tests/fixtures`, the monitor's recording of that morning).

<!-- results:start -->
Data: Binance spot 616,320 bars of 30 s (2026-05-19 → 2026-12-19 22:29 UTC, no aggressor side), 214 days with a 00:00 bar; Deribit BTC-PERPETUAL 118,080 bars (2026-11-09 → 2026-12-20 00:00 UTC, buys and sells per bar); walls 1,562 hourly rows from 2026-10-07. In sample: before 2026-10-20; out of sample: from it, run once.

### In sample (Binance spot): the grid

The defaults (day ≥1.5 %, sweep ≥3 bp, close ≥0.6) are one of the cells. The aggression condition is off on Binance (no aggressor side). Score = in-sample expectancy in R; cells with fewer than 30 in-sample trades are not chosen.

| cell | signals | trades | E [R] | E [bp] |
|---|---|---|---|---|
| day ≥1.5 %, sweep ≥3 bp, close ≥0.6 | 1366 | 619 | -0.293 | -11.7 |
| day ≥1.5 %, sweep ≥3 bp, close ≥0.8 | 1053 | 540 | -0.308 | -12.2 |
| day ≥1.5 %, sweep ≥8 bp, close ≥0.6 | 424 | 236 | -0.277 | -11.6 |
| day ≥1.5 %, sweep ≥8 bp, close ≥0.8 | 321 | 199 | -0.240 | -9.9 |
| day ≥2 %, sweep ≥3 bp, close ≥0.6 | 1265 | 573 | -0.295 | -11.8 |
| day ≥2 %, sweep ≥3 bp, close ≥0.8 | 971 | 497 | -0.301 | -11.9 |
| day ≥2 %, sweep ≥8 bp, close ≥0.6 | 385 | 218 | -0.266 | -11.2 |
| day ≥2 %, sweep ≥8 bp, close ≥0.8 | 289 | 181 | -0.223 | -9.1 |

**Chosen (in sample):** day ≥2 %, sweep ≥8 bp, close ≥0.8.

### The chosen cell and the defaults: in sample, then out of sample (once)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| chosen cell, in sample | 181 | 34 | -0.22 (-0.33, -0.11) | -9.1 | +0.00 | +0.63 / -0.67 | 0.49 | 41.8 | 0.66 / 1.97 | 10 / 3 / 1 % | 25.5 | 32.0 |
| random stop entries (same stop, same ladder), in sample | 289 | 16 | -0.39 (-0.45, -0.33) | -18.4 | -0.18 | +0.30 / -0.52 | 0.11 | 112.2 | 0.33 / 1.14 | 2 / 1 / 0 % | 31.0 | 35.3 |
| defaults, in sample | 619 | 31 | -0.29 (-0.35, -0.24) | -11.7 | -0.05 | +0.49 / -0.64 | 0.34 | 181.9 | 0.56 / 1.76 | 7 / 2 / 0 % | 22.5 | 29.0 |
| **chosen cell, OUT OF SAMPLE** | 229 | 35 | -0.24 (-0.35, -0.14) | -13.4 | -0.03 | +0.66 / -0.74 | 0.49 | 56.1 | 0.61 / 2.19 | 12 / 6 / 1 % | 17.5 | 33.9 |
| random stop entries, out of sample | 360 | 29 | -0.31 (-0.37, -0.25) | -16.1 | -0.12 | +0.38 / -0.59 | 0.26 | 111.9 | 0.50 / 1.78 | 8 / 3 / 1 % | 23.0 | 39.5 |
| **defaults, OUT OF SAMPLE** | 637 | 31 | -0.28 (-0.35, -0.22) | -13.5 | -0.05 | +0.63 / -0.70 | 0.41 | 181.5 | 0.59 / 2.05 | 10 / 5 / 1 % | 17.0 | 30.2 |

### Deribit BTC-PERPETUAL (all inside the out-of-sample months)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Deribit, chosen cell, aggression ≥1.1x (the full definition) | 123 | 32 | -0.31 (-0.45, -0.16) | -16.2 | -0.10 | +0.62 / -0.74 | 0.39 | 37.9 | 0.59 / 2.21 | 11 / 6 / 1 % | 14.0 | 35.4 |
| Deribit, chosen cell, aggression not read | 224 | 34 | -0.31 (-0.41, -0.21) | -16.4 | -0.09 | +0.56 / -0.75 | 0.38 | 69.2 | 0.70 / 2.03 | 11 / 4 / 0 % | 16.5 | 34.3 |
| Deribit, defaults, aggression ≥1.1x (the full definition) | 350 | 32 | -0.25 (-0.34, -0.16) | -12.9 | -0.02 | +0.72 / -0.70 | 0.48 | 92.6 | 0.62 / 2.24 | 13 / 7 / 1 % | 16.0 | 30.5 |
| Deribit, defaults, aggression not read | 560 | 32 | -0.28 (-0.35, -0.22) | -14.1 | -0.05 | +0.59 / -0.69 | 0.40 | 158.3 | 0.68 / 2.04 | 11 / 4 / 1 % | 16.0 | 30.4 |
| Deribit, random stop entries vs the defaults | 524 | 27 | -0.29 (-0.35, -0.23) | -13.6 | -0.07 | +0.57 / -0.60 | 0.34 | 150.7 | 0.48 / 2.12 | 12 / 4 / 0 % | 22.0 | 34.9 |

Exits (chosen cell, Binance, all months): last exit stop 207, break-even 98, no breakout 80, exit 4 24, max time 1; reached exit 1 62 %, exit 2 50 %, exit 3 33 %, exit 4 25 %, runner 0 %.
Exits (defaults, Deribit): last exit stop 180, break-even 91, no breakout 42, exit 4 20, target 13, trail 4; reached exit 1 61 %, exit 2 49 %, exit 3 31 %, exit 4 23 %, runner 5 %.

### Costs (chosen cell, Binance, all months)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| no fees | 410 | 50 | -0.02 (-0.09, +0.06) | -1.5 | -0.02 | +0.63 / -0.66 | 0.95 | 14.3 | 0.63 / 2.19 | 11 / 5 / 1 % | 20.5 | 33.0 |
| taker 0.05 % on every fill (the default) | 410 | 35 | -0.23 (-0.31, -0.16) | -11.5 | -0.02 | +0.65 / -0.71 | 0.49 | 96.3 | 0.63 / 2.19 | 11 / 5 / 1 % | 20.5 | 33.0 |
| maker (0 %) steps 1-4, taker entry and stops | 410 | 38 | -0.20 (-0.28, -0.12) | -10.0 | -0.02 | +0.65 / -0.73 | 0.55 | 83.1 | 0.63 / 2.19 | 11 / 5 / 1 % | 20.5 | 33.0 |

### Counts by extreme type and by ±1 sigma (signals, traded or not)

**Binance, the defaults' detection (all months, before the close filter)**

| extreme type | signals | of them beyond ±1 sigma | no sigma |
|---|---|---|---|
| day extreme | 1091 | 719 | 0 |
| open % | 1531 | 105 | 0 |
| sigma | 424 | 424 | 0 |
| wall edge | 559 | 155 | 0 |
| previous day | 523 | 76 | 0 |
| **all** | 3876 | 1355 | 0 |

**Deribit, the defaults (with the aggression filter)**

| extreme type | signals | of them beyond ±1 sigma | no sigma |
|---|---|---|---|
| day extreme | 170 | 90 | 0 |
| open % | 307 | 1 | 0 |
| sigma | 87 | 87 | 0 |
| wall edge | 186 | 53 | 0 |
| previous day | 86 | 8 | 0 |
| **all** | 778 | 221 | 0 |

### Splits, the defaults, Binance in sample

**Extreme type (a trade counts in each type its signal swept)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| day extreme | 245 | 33 | -0.29 (-0.39, -0.20) | -11.7 | -0.05 | +0.59 / -0.73 | 0.40 | 72.5 | 0.58 / 1.96 | 10 / 4 / 0 % | 22.5 | 30.7 |
| open % | 253 | 30 | -0.30 (-0.37, -0.23) | -12.4 | -0.05 | +0.41 / -0.60 | 0.29 | 76.6 | 0.54 / 1.50 | 4 / 2 / 0 % | 21.5 | 28.2 |
| sigma | 66 | 23 | -0.33 (-0.49, -0.17) | -12.1 | -0.10 | +0.64 / -0.62 | 0.30 | 22.0 | 0.54 / 2.24 | 12 / 6 / 0 % | 22.0 | 29.9 |
| wall edge | 17 | 29 | -0.25 (-0.55, +0.05) | -8.8 | -0.01 | +0.50 / -0.56 | 0.37 | 5.1 | 0.29 / 1.29 | 0 / 0 / 0 % | 21.0 | 31.1 |
| previous day | 89 | 29 | -0.32 (-0.44, -0.20) | -12.5 | -0.06 | +0.38 / -0.61 | 0.26 | 28.4 | 0.57 / 1.87 | 7 / 2 / 0 % | 27.5 | 27.9 |
| (of them: more than one type) | 44 | 23 | -0.43 (-0.64, -0.23) | -17.5 | -0.20 | +0.61 / -0.74 | 0.24 | 19.8 | 0.35 / 1.20 | 9 / 7 / 0 % | 20.5 | 30.3 |

**Day beyond ±1 sigma at the sweep's extreme**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| beyond ±1 sigma | 259 | 30 | -0.32 (-0.41, -0.23) | -12.3 | -0.08 | +0.59 / -0.70 | 0.35 | 83.4 | 0.54 / 1.92 | 9 / 3 / 0 % | 21.0 | 30.5 |
| inside ±1 sigma | 360 | 31 | -0.27 (-0.34, -0.21) | -11.3 | -0.02 | +0.41 / -0.59 | 0.32 | 99.2 | 0.59 / 1.61 | 5 / 2 / 0 % | 24.0 | 28.0 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long | 346 | 30 | -0.28 (-0.35, -0.21) | -10.9 | -0.04 | +0.52 / -0.63 | 0.36 | 97.5 | 0.58 / 1.83 | 8 / 3 / 0 % | 22.5 | 29.4 |
| short | 273 | 32 | -0.31 (-0.39, -0.23) | -12.6 | -0.06 | +0.44 / -0.65 | 0.31 | 85.5 | 0.54 / 1.66 | 6 / 2 / 0 % | 23.0 | 28.4 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 126 | 29 | -0.30 (-0.41, -0.19) | -11.6 | -0.06 | +0.48 / -0.62 | 0.31 | 38.7 | 0.52 / 1.47 | 6 / 2 / 0 % | 30.5 | 28.6 |
| Europe 08-13 | 112 | 29 | -0.33 (-0.45, -0.20) | -13.6 | -0.08 | +0.46 / -0.64 | 0.29 | 37.6 | 0.51 / 1.57 | 5 / 3 / 0 % | 20.5 | 28.0 |
| US 13-21 | 320 | 32 | -0.28 (-0.36, -0.21) | -11.5 | -0.04 | +0.52 / -0.66 | 0.37 | 91.7 | 0.62 / 1.96 | 9 / 3 / 0 % | 21.0 | 29.5 |
| late US 21-24 | 61 | 34 | -0.26 (-0.40, -0.12) | -9.4 | -0.01 | +0.35 / -0.58 | 0.31 | 16.8 | 0.62 / 1.31 | 2 / 0 / 0 % | 29.5 | 28.0 |

### Splits, the defaults, Binance out of sample

**Extreme type (a trade counts in each type its signal swept)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| day extreme | 206 | 33 | -0.28 (-0.41, -0.16) | -15.5 | -0.07 | +0.78 / -0.81 | 0.48 | 60.7 | 0.59 / 2.32 | 12 / 7 / 1 % | 17.5 | 33.5 |
| open % | 227 | 28 | -0.32 (-0.41, -0.23) | -14.6 | -0.08 | +0.56 / -0.66 | 0.33 | 72.7 | 0.57 / 1.97 | 10 / 4 / 0 % | 16.5 | 29.7 |
| sigma | 45 | 33 | -0.22 (-0.48, +0.04) | -7.7 | -0.01 | +0.81 / -0.74 | 0.55 | 11.0 | 0.44 / 2.00 | 11 / 4 / 0 % | 24.0 | 32.4 |
| wall edge | 143 | 38 | -0.22 (-0.34, -0.11) | -13.1 | +0.01 | +0.47 / -0.64 | 0.44 | 33.7 | 0.68 / 1.75 | 8 / 3 / 1 % | 20.0 | 29.0 |
| previous day | 73 | 25 | -0.38 (-0.54, -0.22) | -15.9 | -0.14 | +0.51 / -0.67 | 0.25 | 27.7 | 0.54 / 2.03 | 11 / 4 / 1 % | 17.0 | 29.0 |
| (of them: more than one type) | 48 | 33 | -0.33 (-0.54, -0.12) | -22.7 | -0.14 | +0.53 / -0.76 | 0.35 | 16.0 | 0.54 / 1.90 | 10 / 4 / 0 % | 21.5 | 39.6 |

**Day beyond ±1 sigma at the sweep's extreme**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| beyond ±1 sigma | 186 | 32 | -0.27 (-0.41, -0.14) | -15.5 | -0.07 | +0.85 / -0.81 | 0.50 | 54.0 | 0.56 / 2.45 | 13 / 8 / 2 % | 17.0 | 34.5 |
| inside ±1 sigma | 451 | 31 | -0.29 (-0.36, -0.22) | -12.7 | -0.05 | +0.53 / -0.66 | 0.37 | 130.3 | 0.62 / 1.92 | 9 / 3 / 0 % | 17.5 | 29.1 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long | 382 | 31 | -0.29 (-0.37, -0.20) | -14.6 | -0.06 | +0.68 / -0.72 | 0.42 | 112.4 | 0.58 / 2.12 | 11 / 5 / 1 % | 15.5 | 30.7 |
| short | 255 | 32 | -0.28 (-0.37, -0.19) | -12.0 | -0.04 | +0.56 / -0.68 | 0.39 | 71.0 | 0.66 / 1.86 | 9 / 3 / 0 % | 22.0 | 29.0 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 215 | 27 | -0.37 (-0.46, -0.28) | -15.8 | -0.13 | +0.51 / -0.69 | 0.27 | 79.6 | 0.58 / 1.70 | 7 / 3 / 0 % | 17.5 | 29.4 |
| Europe 08-13 | 111 | 31 | -0.28 (-0.43, -0.12) | -12.0 | -0.04 | +0.71 / -0.71 | 0.44 | 30.6 | 0.54 / 2.16 | 13 / 6 / 0 % | 21.5 | 29.7 |
| US 13-21 | 257 | 32 | -0.25 (-0.36, -0.14) | -12.5 | -0.02 | +0.75 / -0.72 | 0.49 | 65.5 | 0.60 / 2.21 | 12 / 5 / 2 % | 14.5 | 30.3 |
| late US 21-24 | 54 | 48 | -0.12 (-0.30, +0.05) | -12.6 | +0.09 | +0.41 / -0.62 | 0.62 | 8.6 | 0.90 / 1.85 | 7 / 4 / 0 % | 19.8 | 32.6 |

### Splits, the defaults, Deribit

**Extreme type (a trade counts in each type its signal swept)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| day extreme | 95 | 35 | -0.29 (-0.47, -0.11) | -18.1 | -0.08 | +0.68 / -0.81 | 0.45 | 28.6 | 0.69 / 2.44 | 12 / 6 / 0 % | 18.0 | 34.2 |
| open % | 134 | 33 | -0.31 (-0.46, -0.16) | -13.9 | -0.07 | +0.58 / -0.74 | 0.38 | 46.9 | 0.57 / 2.00 | 10 / 4 / 1 % | 16.5 | 29.9 |
| sigma | 34 | 29 | -0.21 (-0.51, +0.10) | -12.6 | +0.02 | +0.89 / -0.66 | 0.56 | 7.2 | 0.51 / 3.02 | 15 / 12 / 0 % | 15.8 | 32.2 |
| wall edge | 86 | 36 | -0.06 (-0.27, +0.15) | -4.2 | +0.18 | +0.89 / -0.59 | 0.85 | 13.2 | 0.80 / 2.66 | 19 / 8 / 3 % | 15.2 | 28.9 |
| previous day | 32 | 16 | -0.47 (-0.64, -0.30) | -18.3 | -0.22 | +0.34 / -0.61 | 0.10 | 14.9 | 0.58 / 1.43 | 6 / 0 / 0 % | 15.8 | 27.6 |
| (of them: more than one type) | 29 | 38 | -0.30 (-0.55, -0.05) | -16.0 | -0.09 | +0.42 / -0.75 | 0.34 | 8.9 | 0.82 / 1.83 | 7 / 0 / 0 % | 18.0 | 33.4 |

**Day beyond ±1 sigma at the sweep's extreme**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| beyond ±1 sigma | 102 | 29 | -0.25 (-0.45, -0.06) | -16.6 | -0.04 | +0.95 / -0.75 | 0.53 | 29.6 | 0.52 / 2.83 | 16 / 10 / 1 % | 14.8 | 33.9 |
| inside ±1 sigma | 248 | 33 | -0.25 (-0.36, -0.14) | -11.3 | -0.01 | +0.64 / -0.68 | 0.45 | 65.7 | 0.64 / 2.07 | 12 / 5 / 1 % | 16.8 | 29.5 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long | 226 | 31 | -0.25 (-0.37, -0.12) | -13.3 | -0.02 | +0.77 / -0.71 | 0.50 | 62.3 | 0.62 / 2.54 | 14 / 8 / 2 % | 15.0 | 31.3 |
| short | 124 | 32 | -0.26 (-0.40, -0.12) | -12.1 | -0.02 | +0.64 / -0.69 | 0.44 | 32.8 | 0.62 / 1.97 | 10 / 4 / 0 % | 18.2 | 29.9 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 116 | 33 | -0.30 (-0.43, -0.17) | -14.4 | -0.07 | +0.50 / -0.69 | 0.35 | 35.0 | 0.64 / 1.98 | 10 / 5 / 0 % | 15.8 | 32.1 |
| Europe 08-13 | 70 | 27 | -0.38 (-0.56, -0.21) | -21.4 | -0.15 | +0.62 / -0.76 | 0.30 | 28.4 | 0.49 / 1.66 | 7 / 6 / 0 % | 15.2 | 29.1 |
| US 13-21 | 132 | 27 | -0.24 (-0.42, -0.06) | -11.6 | -0.00 | +1.02 / -0.71 | 0.54 | 40.7 | 0.65 / 2.54 | 15 / 7 / 2 % | 15.0 | 29.9 |
| late US 21-24 | 32 | 56 | +0.17 (-0.17, +0.51) | +6.3 | +0.40 | +0.72 / -0.54 | 1.72 | 2.9 | 0.99 / 2.98 | 25 / 12 / 6 % | 22.2 | 29.7 |

### The named case: 2026-12-20 03:08:30 UTC

Replayed by the shadow runner itself (`shadow/runner.py`, the default settings) on the monitor's recording of that morning (the research store ends on 2026-12-19); no per-second flow was kept, so the reclaim's aggression is the candle's.

- **Signal** 03:09:00 UTC, buy: sweep below 46,179.0 (day low -1.85 %) by 10.7 bp at 03:08:30, extreme 46,129.5 (-1.96 % from the open, -0.75 sigma); reclaimed by the same candle, close 46,261.0 at 100 % of its range; buys 1.86M vs sells 1.49M USD (the candle); outside the wall ranges; regime positive; score 50.
- **Entry** 03:09:30: 46,295.5, stop 46,128.5, R 213.3 USD incl. fees. a 30 s close at 46,295.5 beyond the entry stop 46,262.0: entry; stop 46,128.5 beyond the sweep's extreme 46,129.5, R 213.3 USD (fees in R: True); ladder X5 call wall 46,500 range 46,407.0, X1 EMA 9 46,635.5, X2 SMA 20 46,792.9, X3 VWAP 46,825.6, X5 call wall 47,000 range 46,906.0, X4 5 m swing high 47,055.0.
- exit 1 15 % at 46,407.0, 03:30:30: +0.046 R (exit 1 at X5 call wall 46,500 range + X1 EMA 9 46,407.0).
- Stop 46,128.5 → 46,295.5 at 04:25:00 (break-even after exit 2 (E4 §4)).
- exit 2 20 % at 46,439.3, 04:25:00: +0.091 R (exit 2 at X2 SMA 20 46,439.3).
- exit 3 20 % at 46,494.5, 04:25:30: +0.143 R (exit 3 at X4 5 m swing high 46,494.5).
- break-even stop 45 % at 46,295.5, 05:17:00: -0.098 R; **result +0.18 R**, MFE 1.03 R, MAE 0.50 R.
- Later that morning: 1 other sweep signal(s) (W-1797743820-463438).
<!-- results:end -->
