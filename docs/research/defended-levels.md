# Defended levels: a short stop behind a price the market keeps defending (Study A, E2 / E5 M6, M8)

**Question.** The owner's mantra: *fail fast (small stops), but once in, aim far when a breakout runs.*
Can the bot catch **defended levels** (a price that buyers, or sellers, keep defending) anywhere, not only at the options walls, and trade them with an entry just past the rejection, a short stop just beyond the level, a time stop, break-even, half out at a target and a runner?

**Status: no edge after costs, in or out of sample.** Do not add this to the playbook as specified.
Every one of the 192 in-sample cells loses money after Deribit's taker fees; the chosen cell loses **−0.19 R (−7.5 bp) per trade out of sample (n = 469, 95 % CI −0.29 to −0.09 R)**.
Before costs the setup is only **+0.06 R (≈ +2 bp)**, and most of that gross edge comes from the stop-entry order itself, not from the level: random stop entries with the same stops earn more than half of it.

## Headline (30 s Binance spot, 2026-05-19 → 2026-12-19)

In sample = before 2026-10-20 (5 months), used to choose; out of sample = 2026-10-20 → 2026-12-19 (2 months), run **once**, for the chosen cell only.
Costs: Deribit taker 0.05 % per side on every fill, plus one tick (0.5 USD) on every stop and market fill.

| | n | win % | E [R] (95 % CI) | E [bp] | before costs [R] | PF | MFE p90 [R] |
|---|---|---|---|---|---|---|---|
| defended levels, in sample | 1,442 | 15 | −0.21 (−0.25, −0.18) | −8.6 | +0.04 | 0.31 | 0.89 |
| **defended levels, out of sample** | **469** | 15 | **−0.19 (−0.29, −0.09)** | **−7.5** | +0.06 | 0.55 | 1.85 |
| (a) same entries, fixed 2R, no runner, out of sample | 303 | 34 | −0.26 (−0.42, −0.10) | −10.4 | −0.01 | 0.69 | 2.29 |
| (b) random market entries, same stop, out of sample | 2,345 | 17 | −0.25 (−0.29, −0.21) | −10.0 | −0.00 | 0.41 | 1.99 |
| (c) random stop entries, same offset and stop, out of sample | 1,713 | 18 | −0.22 (−0.26, −0.17) | −8.8 | +0.03 | 0.47 | 2.25 |
| same entries **without the time stop**, out of sample | 280 | 28 | −0.07 (−0.27, +0.14) | −2.8 | +0.18 | 0.90 | 5.39 |
| same entries, **the structure's own stop** (~8 bp), out of sample | 485 | 16 | −0.85 (−1.14, −0.56) | −6.2 | +0.38 | 0.39 | 6.77 |

The chosen cell: a test within 6 bp of the level, a rejection wick ≥ 0.4 of the bar, volume ≥ 2.5× the 30-minute median, two tests within 60 minutes; **the stop at least 40 bp from the entry**; time stop after 20 bars (10 minutes) without +0.5R; break-even at +1R; half at +2R; the runner trailed under 5-minute swings after a breakout.
The whole region around it scores about the same (the 15 best cells are all within −0.19 to −0.23 R); what separates good from bad cells is only the **stop floor**.

## What the numbers say

1. **Costs decide everything, and they scale against small stops.** A round trip costs ≈ 10 bp (two taker fees) plus ticks. With the structure's own stop (median **7–8 bp**), that is **more than 1 R per trade before the trade has done anything**: the setup is +0.39 R before costs and −1.15 R after (in sample). Widening the stop to ≥ 20 bp gives −0.43 R, ≥ 40 bp −0.22 R: in **bp the loss is the same (≈ −8.5 bp a trade)**, only the R changes. The gross edge is about **2–3 bp a trade**; the costs are about **10 bp**.
2. **The level adds little beyond the order type.** With the structure stops (all 7 months), the real signals earn +0.39 R before costs; random *buy/sell-stop* entries with the same offset from the close and the same stop, at random times of the same day, earn **+0.24 R** (baseline c). A stop entry only fills when the price is already moving its way, and on 30 s bars that short-term momentum is worth ≈ 2 bp; the defended level adds ≈ 1 bp on top. With the 40 bp floor, out of sample: +0.06 R for the defended levels, +0.03 R for random stop entries, 0.00 R for random market entries, all within noise of each other.
3. **The time stop hurts.** As specified (10 minutes, +0.5R), it closes ~80 % of the trades (1,548 of 1,911) at a small loss each, and every one of them pays the full 10 bp. Without it, the same entries lose −0.07 R in and out of sample instead of −0.21 / −0.19 R, and the runner's MFE p90 rises from 1.9 R to 5.4 R. "Fail fast" is right for the *stop*, wrong as a *clock*: at these costs, cutting a trade that is not yet working costs almost as much as a stop.
4. **The runner does what it should, but rarely.** With the structure stop, 14–16 % of trades reach +5 R and the winners average +3 R; with the 40 bp floor only 1–4 % do. The runner beats the fixed 2 R target (baseline a) out of sample (−0.19 vs −0.26 R), but both lose.
5. **Splits.** Nothing positive survives costs with a 95 % interval above zero. Out of sample, round numbers (+0.02 R, n = 65), the open's % levels (−0.03 R, n = 54), December (+0.01 R, n = 128) and DVOL > 70 (−0.06 R, n = 52) are the least bad; with ~30 splits looked at, one or two such cells are expected by chance. US hours (13–21 UTC) are the worst out of sample (−0.31 R).

## What this suggests for the bot

- **No playbook change from this study:** defended levels as specified (stop entry, taker fills, small stops) lose after costs, in and out of sample. Keep the wall ranges as the only place new trades open (E4 §1) until a variant beats this baseline.
- **Put a floor under the stop in bp, not only in structure.** With taker fees at 10 bp a round trip, a stop under ~25 bp makes the fees ≥ 0.4 R. Any rule that sizes by R (C2) should treat **the fees as part of R** (risk = stop distance + 2 fees), or a "small stop" silently becomes a large loss. Proposed for the constitution's sizing check and the E5 M6 stop study.
- **Fail fast with the stop, not with the clock.** The time stop as specified (no +0.5R in 10 minutes) cost 0.14 R a trade here. If a time stop is kept, measure it in volatility time (see the volatility study: 10 minutes at 04 UTC is half the movement of 10 minutes at 14 UTC) and test it against "no time stop" in M6.
- **Reduce the cost per trade before adding trades.** The gross edge is ~2–3 bp; Deribit's maker fee on the perpetual is 0 %. A *limit* entry at the defended level (a resting bid, not a buy-stop) would remove one taker fee and the tick, but it fills on the bars that go against you (adverse selection): it needs its own test, with the queue modelled, before anyone believes it.
- **Use the Deribit aggressor data next.** On spot, "absorption" is only volume and a wick. The perpetual's buy/sell aggression (the 90-day download) is the proper test of "heavy selling into a support that does not break"; the first 5 days (17 trades; 1 with the absorption filter) are in the results block: far too few to conclude.

## Caveats

- **Spot, not the perpetual.** Binance spot is ≈ +30 USD over Deribit's perpetual, with a different book, volume and trade mix; the levels (round numbers, the open's %) sit at slightly different places. Fees and the tick are Deribit's.
- **No order book (DOM).** "Defended" is inferred from candles (wick, close, volume): no resting size, no pulled liquidity, no queue position. A real stop entry may slip more than one tick in a fast move; the cost table shows each extra bp of slippage costs ≈ 0.05 R at a 40 bp stop.
- **Fills are modelled on 30 s bars**, with the worse order assumed inside a bar (a bar that reaches the stop and the target is stopped; on the entry bar only the stop is checked). This is conservative for the strategy and the baselines alike.
- **One trade at a time**: a signal while a trade or an order is open is skipped, so the counts depend on the holding time (the no-time-stop variant takes fewer trades).
- **Survivorship and regime.** Seven months of one asset in one exchange; 2026-05 → 2026-10 was mostly DVOL ≤ 45, so the in-sample choice says little about high volatility. The out-of-sample months fell from ~82K to ~47K, with DVOL above 45 for about half the trades (a trending, higher-volatility period): a fair but different test.
- **The grid is small on purpose** (192 cells, 4 detection parameters × 2 values, 3 stop floors, 2 time stops, 2 trails). The choice is by neighbourhood (a cell and its one-step neighbours), so the chosen cell is not a lucky one; but with every cell negative, there was nothing positive to overfit.

## Method

Code: `src/agentic_daytrade_lab/research/defended_levels.py` (detector and study), `src/agentic_daytrade_lab/research/harness.py` (the replay, E2), `src/agentic_daytrade_lab/research/store.py` (the research store).
Tests on hand-made bars: `tests/test_research_harness.py` (fills, stops on gaps, the worse order inside a bar, fees, break-even, time stop, partial and runner, no fill on the signal's bar), `tests/test_research_defended_levels.py` (the detector, the absorption filter and **no look-ahead**: cutting the bars after any signal never changes the signals before it).
Run it: `adl-research --root research-data defended-levels --report docs/research/defended-levels.md` (rewrites the block below; ≈ 5 minutes).

| Step | What |
|---|---|
| Levels (closed data only) | 5-minute swing highs/lows (5/5 fractal, known when the 5th bar after the pivot closes, kept 24 h); the prior UTC day's high/low; the day's open and its ±0.5/1/1.5/2 % levels; round numbers every 500 USD. |
| Test | a 30 s bar whose low (high) comes within `near` bp of a level and closes back above (below) it, with a wick toward the level ≥ `wick` × the bar's range and volume ≥ `vol` × the median of the 60 bars before it. |
| Defended | ≥ 2 tests within `window` minutes; between two tests a close ≥ 10 bp away from the level (a re-test, not the same touch); a close beyond the level by more than `near` forgets the tests. One signal per bar (the level with the most tests). |
| Entry | a buy-stop one tick above the defended test bar's high (a sell-stop below its low at a resistance), working 6 bars (3 minutes), cancelled if the stop trades first. |
| Stop | the tests' extreme − 2 bp (+ for shorts), or at least the stop floor (0, 20 or 40 bp) from the entry. R = planned entry − stop. |
| Exits | time stop: out at the close of bar M (10 or 20) if the trade has not reached +0.5 R; break-even at +1 R; half at +2 R (a resting limit); the runner's stop trailed under the last confirmed 5-minute swing, or at the open of the last impulsive 5-minute candle, once a breakout is confirmed (a 5-minute candle in the trade's direction, range ≥ 1.5 × ATR 14, volume ≥ 1.5 × the 20-bar median); 24 h maximum. |
| Costs | 0.05 % taker fee on every fill; one tick on entries, stops, time and market exits; targets fill at their price. Sensitivity: +1 / +2 bp slippage, maker (0 %) targets, no costs. |
| Walk-forward | the grid on the in-sample months; the chosen cell (best neighbourhood mean, ≥ 100 trades) then once on the last two months. |
| Baselines | (a) the same entries, the whole position at a fixed 2 R or the stop; (b) 5 random market entries per trade at random bars of the same UTC day, same side and stop distance, same exits; (c) the same with a stop entry at the real signal's offset from the close. |
| Splits | level kind, side, month, session (UTC: Asia 00–08, Europe 08–13, US 13–21, late US 21–24), weekday/weekend, DVOL at entry (≤ 45, 45–70, > 70). |

<!-- results:start -->
Data: 616,320 bars of 30 s (Binance spot), 2026-05-19 22:29 → 2026-12-19 22:28 UTC. In sample: before 2026-10-20; out of sample: from 2026-10-20, run once for the chosen cell only.

### In sample: the grid

192 cells (16 detection x 3 stop floors x 4 exits). Score = the mean in-sample expectancy of the cell and its one-step neighbours (a stable region, not a lucky cell); cells with fewer than 100 in-sample trades are not chosen. The 15 best and the 5 worst:

| cell | n | E [R] | E [bp] | PF | neighbourhood E [R] |
|---|---|---|---|---|---|
| near 6 bp, wick 0.4, vol 2.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail swing | 1,442 | -0.214 | -8.6 | 0.31 | -0.338 |
| near 6 bp, wick 0.4, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail swing | 2,484 | -0.206 | -8.3 | 0.35 | -0.338 |
| near 6 bp, wick 0.4, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 2,623 | -0.205 | -8.2 | 0.36 | -0.342 |
| near 6 bp, wick 0.4, vol 2.5x, 240 min, stop ≥ 40 bp, time stop 20 bars, trail swing | 1,887 | -0.219 | -8.8 | 0.29 | -0.342 |
| near 6 bp, wick 0.4, vol 1.5x, 240 min, stop ≥ 40 bp, time stop 20 bars, trail swing | 3,023 | -0.217 | -8.7 | 0.32 | -0.345 |
| near 6 bp, wick 0.4, vol 1.5x, 240 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 3,162 | -0.215 | -8.6 | 0.33 | -0.346 |
| near 6 bp, wick 0.4, vol 2.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 1,480 | -0.221 | -8.8 | 0.30 | -0.347 |
| near 6 bp, wick 0.6, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail swing | 1,372 | -0.201 | -8.1 | 0.36 | -0.349 |
| near 6 bp, wick 0.6, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 1,418 | -0.195 | -7.8 | 0.38 | -0.350 |
| near 6 bp, wick 0.4, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 10 bars, trail swing | 3,308 | -0.222 | -8.9 | 0.19 | -0.351 |
| near 6 bp, wick 0.4, vol 2.5x, 240 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 1,928 | -0.225 | -9.0 | 0.28 | -0.352 |
| near 6 bp, wick 0.4, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 10 bars, trail impulse | 3,378 | -0.218 | -8.7 | 0.20 | -0.352 |
| near 6 bp, wick 0.4, vol 2.5x, 60 min, stop ≥ 40 bp, time stop 10 bars, trail swing | 1,703 | -0.226 | -9.0 | 0.16 | -0.353 |
| near 3 bp, wick 0.6, vol 1.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail impulse | 543 | -0.190 | -7.6 | 0.41 | -0.353 |
| near 6 bp, wick 0.4, vol 2.5x, 240 min, stop ≥ 40 bp, time stop 10 bars, trail swing | 2,327 | -0.218 | -8.7 | 0.17 | -0.354 |
| … | | | | | |
| near 3 bp, wick 0.6, vol 1.5x, 240 min, stop structure, time stop 10 bars, trail impulse | 794 | -1.539 | -8.4 | 0.15 | -1.210 |
| near 3 bp, wick 0.6, vol 1.5x, 240 min, stop structure, time stop 10 bars, trail swing | 765 | -1.546 | -8.6 | 0.17 | -1.210 |
| near 3 bp, wick 0.6, vol 2.5x, 240 min, stop structure, time stop 20 bars, trail impulse | 339 | -1.526 | -8.8 | 0.15 | -1.211 |
| near 3 bp, wick 0.6, vol 2.5x, 240 min, stop structure, time stop 10 bars, trail impulse | 344 | -1.518 | -8.9 | 0.14 | -1.223 |
| near 3 bp, wick 0.6, vol 2.5x, 240 min, stop structure, time stop 10 bars, trail swing | 339 | -1.497 | -9.1 | 0.17 | -1.224 |

In-sample expectancy [R] by stop floor (mean over the other cells):

| stop | cells | mean E [R] | mean E [bp] | best E [R] |
|---|---|---|---|---|
| structure | 64 | -1.347 | -8.4 | -1.153 |
| ≥ 20 bp | 64 | -0.426 | -8.6 | -0.371 |
| ≥ 40 bp | 64 | -0.219 | -8.8 | -0.190 |

**Chosen (in sample):** near 6 bp, wick 0.4, vol 2.5x, 60 min, stop ≥ 40 bp, time stop 20 bars, trail swing. Fixed: 2 tests, away 10 bp, stop buffer 2 bp, entry works 6 bars; break-even at +1R, half at +2R, the time stop needs +0.5R, breakout = range ≥ 1.5 ATR and volume ≥ 1.5x median, max hold 24 h.

### The chosen cell: in sample, then out of sample (once)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| defended levels, in sample | 1,442 | 15 | -0.21 (-0.25, -0.18) | -8.6 | +0.04 | +0.63 / -0.37 | 0.31 | 310.2 | 0.19 / 0.89 | 5 / 3 / 1 % | 10.0 | 40.0 |
| (a) same entries, fixed 2R, in sample | 578 | 37 | -0.14 (-0.26, -0.02) | -5.5 | +0.11 | +1.74 / -1.24 | 0.82 | 87.4 | 1.21 / 2.17 | 37 / 1 / 0 % | 109.8 | 40.0 |
| (b) random entries, same stop, in sample | 7,210 | 11 | -0.27 (-0.28, -0.26) | -10.8 | -0.02 | +0.68 / -0.39 | 0.22 | 1945.4 | 0.15 / 0.78 | 4 / 2 / 1 % | 10.0 | 40.0 |
| (c) random stop entries, same stop, in sample | 4,922 | 14 | -0.23 (-0.25, -0.22) | -9.3 | +0.02 | +0.74 / -0.39 | 0.30 | 1147.7 | 0.19 / 1.14 | 6 / 3 / 1 % | 10.0 | 40.0 |
| same, no time stop, in sample | 573 | 31 | -0.07 (-0.20, +0.05) | -3.0 | +0.18 | +1.81 / -0.90 | 0.88 | 55.6 | 1.19 / 3.99 | 30 / 16 / 5 % | 157.5 | 40.0 |
| same, structure stop, in sample | 1,368 | 14 | -1.15 (-1.31, -1.00) | -7.9 | +0.39 | +3.04 / -1.84 | 0.27 | 1578.2 | 1.16 / 7.39 | 33 / 24 / 15 % | 10.0 | 7.4 |
| **defended levels, OUT OF SAMPLE** | 469 | 15 | -0.19 (-0.29, -0.09) | -7.5 | +0.06 | +1.54 / -0.48 | 0.55 | 91.7 | 0.25 / 1.85 | 9 / 6 / 4 % | 10.0 | 40.0 |
| (a) fixed 2R, out of sample | 303 | 34 | -0.26 (-0.42, -0.10) | -10.4 | -0.01 | +1.70 / -1.25 | 0.69 | 86.4 | 0.93 / 2.29 | 32 / 1 / 0 % | 51.5 | 40.0 |
| (b) random, out of sample | 2,345 | 17 | -0.25 (-0.29, -0.21) | -10.0 | -0.00 | +1.06 / -0.51 | 0.41 | 589.1 | 0.24 / 1.99 | 10 / 6 / 2 % | 10.0 | 40.0 |
| (c) random stop entries, out of sample | 1,713 | 18 | -0.22 (-0.26, -0.17) | -8.8 | +0.03 | +1.09 / -0.51 | 0.47 | 374.8 | 0.28 / 2.25 | 12 / 7 / 3 % | 10.0 | 40.1 |
| same, no time stop, out of sample | 280 | 28 | -0.07 (-0.27, +0.14) | -2.8 | +0.18 | +2.17 / -0.94 | 0.90 | 41.5 | 1.01 / 5.39 | 28 / 18 / 11 % | 72.2 | 40.0 |
| same, structure stop, out of sample | 485 | 16 | -0.85 (-1.14, -0.56) | -6.2 | +0.38 | +3.30 / -1.66 | 0.39 | 413.0 | 1.07 / 6.77 | 29 / 21 / 14 % | 7.0 | 9.5 |

Random entries (b): 5 per trade, at random 30 s bars of the same UTC day, same side, same stop distance, market entry, same exits. (c): the same, but a stop entry as far from the random bar's close as the real entry was from its signal bar's close.

**With the structure's own stop** (median ~8 bp), against random stop entries with the same stops, all 7 months:

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| defended levels, structure stop | 1,853 | 15 | -1.07 (-1.21, -0.94) | -7.4 | +0.39 | +3.12 / -1.79 | 0.30 | 1990.3 | 1.13 / 7.13 | 32 / 23 / 15 % | 10.0 | 7.8 |
| (c) random stop entries, same stops | 6,216 | 13 | -1.24 (-1.30, -1.18) | -8.1 | +0.24 | +2.53 / -1.79 | 0.21 | 7713.4 | 1.09 / 6.30 | 31 / 22 / 13 % | 9.0 | 7.7 |

Exit reasons (chosen cell, all 7 months): time 1548, stop 361, max-hold 2

### Costs (chosen cell, all 7 months)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| no fees, no slippage | 1,897 | 47 | +0.05 (+0.01, +0.08) | +1.8 | +0.05 | +0.44 / -0.30 | 1.28 | 17.5 | 0.21 / 1.20 | 6 / 4 / 2 % | 10.0 | 40.0 |
| taker 0.05 % per side + 1 tick (the default) | 1,911 | 15 | -0.21 (-0.24, -0.17) | -8.3 | +0.04 | +0.84 / -0.40 | 0.38 | 398.9 | 0.21 / 1.18 | 6 / 3 / 2 % | 10.0 | 40.0 |
| same + 1 bp slippage | 1,930 | 12 | -0.26 (-0.29, -0.22) | -10.3 | -0.01 | +0.95 / -0.43 | 0.31 | 496.2 | 0.18 / 1.11 | 6 / 3 / 2 % | 10.0 | 40.0 |
| same + 2 bp slippage | 1,961 | 10 | -0.31 (-0.34, -0.27) | -12.3 | -0.06 | +1.07 / -0.46 | 0.26 | 602.5 | 0.16 / 1.00 | 5 / 3 / 1 % | 10.0 | 40.0 |
| taker entry and stops, maker (0 %) targets | 1,911 | 15 | -0.20 (-0.24, -0.17) | -8.2 | +0.04 | +0.87 / -0.40 | 0.39 | 392.9 | 0.21 / 1.18 | 6 / 3 / 2 % | 10.0 | 40.0 |

### Splits, in sample

**Level kind**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| open | 38 | 5 | -0.29 (-0.38, -0.19) | -11.5 | -0.04 | +0.10 / -0.31 | 0.02 | 10.9 | 0.20 / 0.47 | 0 / 0 / 0 % | 10.0 | 40.0 |
| open % | 122 | 18 | -0.27 (-0.36, -0.17) | -10.6 | -0.02 | +0.42 / -0.42 | 0.22 | 32.5 | 0.23 / 1.01 | 5 / 2 / 0 % | 10.0 | 40.0 |
| prior day high | 11 | 18 | -0.24 (-0.63, +0.15) | -9.7 | +0.01 | +0.79 / -0.47 | 0.37 | 2.8 | 0.16 / 0.43 | 9 / 0 / 0 % | 10.0 | 40.0 |
| prior day low | 18 | 22 | -0.07 (-0.57, +0.44) | -2.7 | +0.18 | +1.56 / -0.53 | 0.84 | 4.4 | 0.11 / 2.96 | 17 / 11 / 11 % | 10.0 | 40.0 |
| round 500 | 152 | 14 | -0.26 (-0.33, -0.20) | -10.6 | -0.01 | +0.42 / -0.37 | 0.18 | 40.2 | 0.18 / 0.73 | 5 / 2 / 0 % | 10.0 | 40.0 |
| swing | 1,101 | 16 | -0.20 (-0.24, -0.16) | -8.1 | +0.05 | +0.66 / -0.36 | 0.34 | 222.0 | 0.20 / 0.98 | 5 / 3 / 1 % | 10.0 | 40.0 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long | 740 | 15 | -0.21 (-0.26, -0.16) | -8.4 | +0.04 | +0.65 / -0.36 | 0.32 | 157.6 | 0.19 / 0.66 | 5 / 2 / 1 % | 10.0 | 40.0 |
| short | 702 | 16 | -0.22 (-0.26, -0.18) | -8.8 | +0.03 | +0.61 / -0.38 | 0.31 | 154.3 | 0.20 / 1.12 | 6 / 3 / 1 % | 10.0 | 40.0 |

**Month**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-05 | 150 | 11 | -0.28 (-0.34, -0.21) | -11.0 | -0.03 | +0.43 / -0.36 | 0.14 | 41.3 | 0.15 / 0.41 | 3 / 1 / 0 % | 10.0 | 40.0 |
| 2026-06 | 284 | 15 | -0.26 (-0.34, -0.19) | -10.6 | -0.02 | +0.66 / -0.43 | 0.27 | 77.3 | 0.20 / 1.19 | 6 / 3 / 1 % | 10.0 | 40.0 |
| 2026-07 | 303 | 17 | -0.22 (-0.28, -0.16) | -8.8 | +0.03 | +0.50 / -0.37 | 0.28 | 66.4 | 0.21 / 0.80 | 4 / 2 / 1 % | 10.0 | 40.0 |
| 2026-08 | 283 | 15 | -0.17 (-0.26, -0.08) | -6.7 | +0.08 | +0.82 / -0.34 | 0.42 | 48.0 | 0.19 / 0.98 | 6 / 3 / 1 % | 10.0 | 40.0 |
| 2026-09 | 267 | 17 | -0.20 (-0.27, -0.14) | -8.2 | +0.05 | +0.56 / -0.36 | 0.32 | 55.8 | 0.21 / 1.08 | 6 / 2 / 0 % | 10.0 | 40.0 |
| 2026-10 | 155 | 16 | -0.16 (-0.26, -0.06) | -6.2 | +0.09 | +0.74 / -0.33 | 0.44 | 25.6 | 0.18 / 0.68 | 6 / 5 / 2 % | 10.0 | 40.0 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 495 | 14 | -0.20 (-0.26, -0.15) | -8.1 | +0.05 | +0.76 / -0.35 | 0.34 | 100.4 | 0.18 / 0.68 | 5 / 3 / 1 % | 10.0 | 40.0 |
| Europe 08-13 | 305 | 19 | -0.20 (-0.26, -0.14) | -8.1 | +0.05 | +0.45 / -0.36 | 0.30 | 64.2 | 0.19 / 0.49 | 6 / 2 / 1 % | 10.0 | 40.0 |
| US 13-21 | 431 | 15 | -0.22 (-0.29, -0.14) | -8.6 | +0.03 | +0.80 / -0.40 | 0.36 | 95.5 | 0.24 / 1.21 | 6 / 3 / 1 % | 10.0 | 40.0 |
| late US 21-24 | 211 | 15 | -0.26 (-0.31, -0.21) | -10.3 | -0.01 | +0.29 / -0.35 | 0.14 | 54.3 | 0.17 / 0.61 | 3 / 1 / 0 % | 10.0 | 40.0 |

**Weekday / weekend**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| weekday | 1,016 | 17 | -0.22 (-0.26, -0.18) | -8.7 | +0.03 | +0.69 / -0.40 | 0.34 | 221.9 | 0.22 / 1.13 | 6 / 3 / 1 % | 10.0 | 40.0 |
| weekend | 426 | 13 | -0.21 (-0.24, -0.17) | -8.2 | +0.04 | +0.43 / -0.30 | 0.21 | 90.6 | 0.15 / 0.44 | 3 / 2 / 0 % | 10.0 | 40.0 |

**Volatility (DVOL at entry)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DVOL 45-70 | 91 | 19 | -0.27 (-0.39, -0.15) | -10.9 | -0.02 | +0.57 / -0.47 | 0.28 | 28.7 | 0.28 / 1.85 | 10 / 3 / 0 % | 10.0 | 40.0 |
| DVOL ≤45 | 1,351 | 15 | -0.21 (-0.24, -0.18) | -8.4 | +0.04 | +0.63 / -0.36 | 0.31 | 285.4 | 0.19 / 0.83 | 5 / 3 / 1 % | 10.0 | 40.0 |

### Splits, out of sample

**Level kind**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| open | 13 | 15 | -0.41 (-0.84, +0.01) | -16.5 | -0.16 | +1.02 / -0.67 | 0.28 | 6.6 | 0.61 / 2.27 | 15 / 8 / 0 % | 10.0 | 40.0 |
| open % | 54 | 20 | -0.03 (-0.51, +0.45) | -1.2 | +0.22 | +2.06 / -0.57 | 0.93 | 11.6 | 0.27 / 2.40 | 11 / 9 / 6 % | 10.0 | 40.0 |
| prior day high | 5 | 0 | -0.22 (-0.30, -0.15) | -8.8 | +0.03 | +0.00 / -0.22 | 0.00 | 1.1 | 0.18 / 0.20 | 0 / 0 / 0 % | 10.0 | 40.0 |
| prior day low | 10 | 30 | -0.25 (-0.94, +0.45) | -9.8 | +0.00 | +0.92 / -0.74 | 0.53 | 3.6 | 0.25 / 1.35 | 10 / 10 / 10 % | 10.0 | 40.0 |
| round 500 | 65 | 15 | +0.02 (-0.33, +0.38) | +0.2 | +0.27 | +2.48 / -0.42 | 1.06 | 7.5 | 0.33 / 2.62 | 12 / 9 / 9 % | 10.0 | 40.0 |
| swing | 322 | 13 | -0.24 (-0.34, -0.15) | -9.7 | +0.01 | +1.25 / -0.47 | 0.41 | 82.0 | 0.23 / 1.63 | 8 / 5 / 3 % | 10.0 | 40.0 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long | 247 | 12 | -0.22 (-0.35, -0.09) | -8.7 | +0.03 | +1.59 / -0.47 | 0.47 | 57.7 | 0.24 / 1.40 | 7 / 5 / 4 % | 10.0 | 40.0 |
| short | 222 | 18 | -0.15 (-0.30, +0.00) | -6.2 | +0.10 | +1.49 / -0.50 | 0.64 | 41.3 | 0.26 / 2.19 | 11 / 7 / 5 % | 10.0 | 40.0 |

**Month**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-10 | 76 | 14 | -0.13 (-0.33, +0.07) | -5.2 | +0.12 | +1.00 / -0.32 | 0.53 | 15.3 | 0.17 / 0.48 | 4 / 4 / 3 % | 10.0 | 40.0 |
| 2026-11 | 265 | 12 | -0.29 (-0.39, -0.20) | -11.8 | -0.04 | +1.11 / -0.49 | 0.32 | 78.1 | 0.24 / 1.43 | 7 / 4 / 3 % | 10.0 | 40.0 |
| 2026-12 | 128 | 20 | +0.01 (-0.28, +0.29) | -0.1 | +0.25 | +2.33 / -0.56 | 1.01 | 17.8 | 0.32 / 3.39 | 16 / 11 / 8 % | 10.0 | 40.0 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 155 | 21 | -0.09 (-0.28, +0.11) | -3.5 | +0.16 | +1.30 / -0.46 | 0.76 | 32.8 | 0.29 / 2.09 | 10 / 7 / 5 % | 10.0 | 40.0 |
| Europe 08-13 | 88 | 14 | -0.20 (-0.46, +0.06) | -8.1 | +0.05 | +1.73 / -0.51 | 0.54 | 27.0 | 0.21 / 2.04 | 10 / 5 / 2 % | 10.0 | 40.0 |
| US 13-21 | 160 | 8 | -0.31 (-0.45, -0.17) | -12.3 | -0.06 | +1.89 / -0.50 | 0.33 | 53.4 | 0.24 / 1.62 | 6 / 6 / 4 % | 10.0 | 40.0 |
| late US 21-24 | 66 | 17 | -0.10 (-0.37, +0.16) | -4.7 | +0.14 | +1.62 / -0.45 | 0.72 | 12.9 | 0.25 / 2.19 | 12 / 6 / 6 % | 10.0 | 40.0 |

**Weekday / weekend**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| weekday | 341 | 15 | -0.20 (-0.33, -0.07) | -8.0 | +0.05 | +1.67 / -0.53 | 0.56 | 83.0 | 0.29 / 1.94 | 10 / 6 / 5 % | 10.0 | 40.0 |
| weekend | 128 | 14 | -0.15 (-0.29, -0.02) | -6.2 | +0.10 | +1.16 / -0.37 | 0.51 | 20.9 | 0.19 / 1.20 | 7 / 5 / 4 % | 10.0 | 40.0 |

**Volatility (DVOL at entry)**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DVOL 45-70 | 187 | 16 | -0.16 (-0.33, +0.01) | -6.5 | +0.09 | +1.80 / -0.52 | 0.63 | 36.0 | 0.27 / 2.47 | 12 / 9 / 6 % | 10.0 | 40.0 |
| DVOL >70 | 52 | 19 | -0.06 (-0.58, +0.46) | -3.0 | +0.19 | +2.60 / -0.69 | 0.90 | 16.6 | 0.54 / 4.65 | 15 / 12 / 10 % | 10.0 | 40.0 |
| DVOL ≤45 | 230 | 13 | -0.23 (-0.33, -0.14) | -9.4 | +0.02 | +0.92 / -0.41 | 0.34 | 56.1 | 0.20 / 0.87 | 5 / 3 / 2 % | 10.0 | 40.0 |

### By stop distance (structure stops, all 7 months)

**Stop distance**

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| < 10 bp | 1,225 | 9 | -1.35 (-1.53, -1.17) | -7.5 | +0.49 | +4.97 / -1.99 | 0.25 | 1652.2 | 1.27 / 8.20 | 35 / 26 / 16 % | 9.0 | 6.2 |
| < 20 bp | 569 | 25 | -0.58 (-0.76, -0.39) | -7.4 | +0.20 | +1.73 / -1.35 | 0.43 | 349.4 | 0.94 / 5.44 | 26 / 19 / 12 % | 10.0 | 12.7 |
| < 40 bp | 52 | 25 | -0.12 (-0.94, +0.70) | -5.0 | +0.30 | +2.60 / -1.03 | 0.84 | 14.4 | 0.89 / 4.26 | 25 / 13 / 8 % | 8.2 | 22.8 |
| < 80 bp | 7 | 29 | -0.35 (-1.09, +0.39) | -23.5 | -0.15 | +0.83 / -0.82 | 0.40 | 2.5 | 0.28 / 2.67 | 14 / 14 / 0 % | 10.0 | 42.8 |

### Deribit BTC-PERPETUAL (30 s rebuilt from trades, buy/sell aggression)

14,400 bars, 2026-12-15 → 2026-12-19 (the days downloaded so far). The chosen cell as is, then with the absorption filter (at a support, sellers' share of the test bar's volume ≥ 60 %, mirrored at a resistance).

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| chosen cell | 17 | 24 | -0.27 (-0.71, +0.18) | -10.6 | -0.02 | +0.90 / -0.62 | 0.44 | 5.8 | 0.30 / 3.20 | 12 / 12 / 12 % | 10.0 | 40.0 |
| chosen cell + absorption ≥ 60 % | 1 | 0 | -0.26 (-, -) | -10.3 | -0.01 | +0.00 / -0.26 | 0.00 | 0.3 | 0.23 / 0.23 | 0 / 0 / 0 % | 10.0 | 40.0 |
| chosen cell + absorption ≥ 55 % | 1 | 0 | -0.26 (-, -) | -10.3 | -0.01 | +0.00 / -0.26 | 0.00 | 0.3 | 0.23 / 0.23 | 0 / 0 / 0 % | 10.0 | 40.0 |
<!-- results:end -->
