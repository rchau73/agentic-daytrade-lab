# The wall ranges' width: wider, narrower, or by sigma? (E5 M2, the owner, 2026-12-30)

Research only, no rule change (tier: none). The widths are tier 3 parameters (PRD §2, E4 §1), adjustable at runtime; this study proposes, the owner decides.

## Verdict for the owner

**Keep today's widths. No width beat them out of sample with an interval clear of zero, so there is no challenger.** Changing the width moves how many trades the bot takes. It does not change how often the direction is right, and the trades lose about the same after fees at every width. The width is not the lever for the edge.

Out of sample, 2026-11-26 → 2026-12-19, net bp per trade on the trades of that day type (backtest, replay on rebuilt walls). Trades in brackets; **bold** is today's width:

| half-width | 0.05 % | 0.10 % | 0.15 % | 0.20 % | 0.25 % | 0.30 % | 0.35 % | 0.40 % | 0.45 % | 0.50 % |
|---|---|---|---|---|---|---|---|---|---|---|
| quiet (weekend, holiday) | −16.1 (65) | **−14.0 (67)** | −17.8 (76) | −19.4 (69) | −17.1 (74) | | | | | |
| normal | | −11.2 (105) | −7.9 (127) | **−6.5 (134)** | −8.3 (132) | −7.9 (145) | −6.2 (143) | −7.5 (146) | | |
| high (Fri, month-end, expiry) | | | −6.8 (28, thin) | −2.0 (32) | −4.1 (43) | **−7.3 (52)** | −9.9 (58) | −10.8 (76) | −10.3 (66) | −11.1 (60) |

The global scale and the sigma widths, every day, out of sample:

| | × 0.5 | × 0.75 | **today** | × 1.25 | × 1.5 | ± 0.10 σ | ± 0.15 σ | ± 0.20 σ | ± 0.25 σ | ± 0.30 σ |
|---|---|---|---|---|---|---|---|---|---|---|
| net bp per trade (trades) | −12.7 (204) | −10.0 (227) | **−8.6 (253)** | −12.1 (267) | −11.0 (283) | −10.6 (296) | −8.5 (274) | −2.1 (227) | −16.3 (239) | −14.5 (206) |

**The best width per day type.** The pick is the best in-sample width, which the held-out days then judge. Δ is the variant minus today, paired by day, with a 95 % by-day bootstrap interval:

| day type | in-sample pick | in sample Δ bp | out of sample Δ bp | out of sample Δ weekly B | verdict |
|---|---|---|---|---|---|
| quiet | 0.20 % | +3.5 (−1.7, +10.7) | −5.5 (−11.7, +3.3) | −0.023 (−0.052, +0.002) | REJECT: keep 0.10 % |
| normal | 0.15 % | +0.9 (−1.1, +2.8) | −1.4 (−6.1, +3.7) | −0.013 (−0.048, +0.018) | REJECT: keep 0.20 % |
| high | 0.40 % | +3.7 (−4.9, +16.2) | −3.6 (−15.4, +5.7) | −0.030 (−0.108, +0.049) | REJECT: keep 0.30 % |
| all × k | × 0.75 | +0.7 (−1.1, +2.4) | −1.3 (−5.0, +2.8) | −0.003 (−0.021, +0.014) | REJECT |
| ± k σ | 0.10 σ | +0.4 (−1.6, +2.6) | −2.0 (−7.7, +4.0) | −0.028 (−0.068, +0.011) | REJECT |

Six variants were better than today out of sample, on the point estimate only, with intervals that include 0 (ITERATE):
- high days narrower, 0.15 / 0.20 / 0.25 %: +0.4 / +5.2 / +3.2 bp. These samples are small (28 to 43 trades), and in sample the same widths were no better (+1.0 / −0.3 / −3.6);
- normal 0.35 %: +0.3 bp (−6.1, +9.8);
- ± 0.15 σ: +0.2 bp. ± 0.20 σ: +6.5 bp (−4.5, +19.9). In sample ± 0.20 σ was −0.2 bp.

None of them is better in both halves. With 26 variants tried against today's widths, a few such wins are what chance alone would give.

**Widening and narrowing both fail, for two different reasons.**
- **The direction does not improve.** Take the hit rate with study 1's barrier, measured at today's width for every variant so that the widths compare. For the variants run on every day (the scale and the σ widths), it stays at 50-53 % in sample and 45-47 % out of sample at every width. Within each day type it also moves only a few points, with no trend. A different width picks more or fewer decisions, not better ones.
- **Narrower** ranges mean fewer trades and closer stops, since the stop is capped at the range's edge. The first exit fills less often, and more trades are stopped at full risk. Out of sample, × 0.5 had its first exit filled on 31 % of trades and 68 % stopped at full risk, against 46 % and 53 % today. Quiet 0.05 % was stopped at full risk on 78 % of trades, against 61 %.
- **Wider** ranges mean more decisions and somewhat more trades. Fewer of them break through the range: the break share falls from 20 % to 16 % in sample at × 1.5. Fewer leave it on the decided side as well (73 % → 61 %): with a wider range the price stays inside more often. The extra trades are no better. × 1.25 lost 3.4 bp more per trade than today out of sample (−7.1, −0.5) and 0.017 B more a week (−0.033, −0.002). That is the only interval in the study clear of zero, and it is against widening.
- **Fees are not what moves.** Fees per trade are about 9 bp at every width. Before fees, BASE makes +1.2 bp per trade in sample and +0.1 bp out of sample. The best ITERATE variant (± 0.20 σ) makes +1.1 and +6.9 bp. So no width creates an edge that the fees then eat: before fees the edge is about 0 everywhere.
- **The σ widths already follow the day type.** ± 0.10 σ gives a median half-width of 0.14 % on quiet days, 0.21 % on normal days and 0.26 % on high days, close to today's 0.10 / 0.20 / 0.30 %. The 0DTE IV already prices the quieter days, and it replays like today (−10.6 against −8.6 bp out of sample, REJECT).

**A finding to check: the live bot does not run the PRD's widths.** The live decision rows (2026-12-19 → 12-30) used these half-widths:
- 0.20 % on quiet days (the PRD says 0.10 %);
- 0.30 % on normal days (the PRD says 0.20 %), with 0.25 % on part of 12-21.

These are the runtime settings (`settings/wall_ranges.json`), set on the monitor or with `deploy.sh ranges`. Relabelled at the PRD's widths, only 530 of the 747 live close-inside and rejection decisions would still have fired. This backtest finds the live choice no better than the PRD's: quiet 0.20 % is REJECT (−5.5 bp per trade out of sample) and normal 0.30 % is REJECT (−1.4 bp). This is a tier 3 setting and the owner's call. The PM session should check whether the wider runtime widths are intended.

**What would make this wrong:**
- **One short period in one regime.** The data are 74 days of a 2026 bear market linked to TradFi. The held-out part is 24 days, with about 5 high days, so those cells are thin.
- **Today's playbook loses money in this replay** (−8.6 bp per trade out of sample). A width tuned on a losing system may differ once the direction or entry problem (studies 1-3) is fixed. The grid should be rerun then.
- **The replay is a model, not the exchange.** The walls are rebuilt from the copied chains and repriced at each 5-minute close. The fills are modelled: taker entries, maker exits, the 20-tick slip. On Binance spot days the replay has no flow gate.
- **The definitions are crude in places.** The reversal/break share is crude for rejections: their close is already outside the range on the decided side. The decisions are correlated, so every interval is by day, and some are still wide.
- **The σ data have gaps.** 7 replayed days had no 0DTE σ and kept today's widths. One quiet day's σ looks extreme (a half-width up to 0.99 % at 0.10 σ).

## Method (pre-registered)

The grid, the metrics, the paired by-day bootstrap and the decision rule are in the docstring of `src/agentic_daytrade_lab/research/range_width.py`. They were committed in ed29ec4, before any replay was run.

The variants:
- quiet 0.05-0.25 %, normal 0.10-0.40 % and high 0.15-0.50 %, in steps of 0.05 %, one day type at a time, the other two at today's widths;
- all three widths × 0.5, 0.75, 1.25 and 1.5;
- ± k × the day's 0DTE σ, with k from 0.10 to 0.30.

That is 27 runs, BASE included, and every one is reported.

Each run is a full replay with the live rules (`first_exit_target.LIVE`): the pullback slices, DCA both ways, the wall ladder and the first exit at the averages. C3-C5 are out of the way. The period is 2026-10-07 → 2026-12-19, and the walls are repriced at each 5-minute close with the variant's rule for that day (`RepricedWalls(rules=...)`). The days from 2026-11-26 are held out and were never used to choose. The per-type families are judged on their own day type's trades and days, the scale and σ families on every day. BASE replays exactly as `first_exit_target`'s BASE: 757 trades.

```sh
adl-research --root research-data range-width --variant BASE   # one replay, cached (resumable)
adl-research --root research-data range-width --report-only     # the report from the cache
```

Every run took about 60-95 s and was run one at a time under `nice -n 19` and the shared heavy lock, with the 5-minute load under 9.

<!-- range-width:2026-10-07:2026-12-19:start -->
### Results, 2026-10-07 → 2026-12-19 (backtest: replay on rebuilt walls, C3-C5 out of the way)

Variants pre-registered: **27** (BASE included); run: 27. Out of sample from 2026-11-26. Net of fees: taker entries, maker exits, the entries' 20-tick slip. Intervals: 95 %, the days resampled (2,000 draws).

#### Today's widths, every day, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| BASE today | 504 | 4533 | 51% (48%-54%) n 1962 | 51% (48%-54%) | 73% / 20% | 47% | 32% | 48% | -7.8 (-10.0, -5.2) | +1.2 | -0.028 (-0.043, -0.012) | 0.21 | +9.0 |

#### Today's widths, every day, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| BASE today | 253 | 1446 | 46% (41%-51%) n 1216 | 46% (41%-51%) | 77% / 22% | 46% | 30% | 53% | -8.6 (-12.4, -3.9) | +0.1 | -0.027 (-0.055, +0.004) | 0.09 | +8.8 |

#### Quiet days (weekends, holidays): their trades and days only, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| Q05 quiet 0.05 % | 64 | 746 | 46% (39%-52%) n 272 | 48% (43%-53%) | 77% / 23% | 28% | 20% | 67% | -10.5 (-15.5, -6.2) | -1.3 | -0.010 (-0.017, -0.003) | 0.02 | +9.3 |
| BASE today | 73 | 1104 | 44% (39%-50%) n 411 | 44% (39%-50%) | 72% / 18% | 37% | 33% | 59% | -11.0 (-15.7, -7.3) | -1.8 | -0.015 (-0.022, -0.007) | 0.03 | +9.2 |
| Q15 quiet 0.15 % | 91 | 1386 | 42% (37%-47%) n 537 | 44% (37%-52%) | 56% / 16% | 32% | 24% | 64% | -11.1 (-16.4, -3.0) | -1.8 | -0.017 (-0.028, -0.005) | 0.03 | +9.3 |
| Q20 quiet 0.20 % **(in-sample pick)** | 103 | 1646 | 44% (40%-48%) n 682 | 50% (40%-60%) | 54% / 13% | 35% | 23% | 60% | -7.5 (-13.3, -1.2) | +1.5 | -0.014 (-0.026, -0.001) | 0.03 | +9.1 |
| Q25 quiet 0.25 % | 110 | 1859 | 47% (43%-52%) n 797 | 53% (43%-67%) | 48% / 11% | 40% | 27% | 53% | -8.8 (-14.2, -1.6) | +0.5 | -0.014 (-0.029, +0.002) | 0.04 | +9.2 |

#### Quiet days (weekends, holidays): their trades and days only, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| Q05 quiet 0.05 % | 65 | 315 | 42% (33%-50%) n 303 | 46% (40%-52%) | 85% / 15% | 20% | 15% | 78% | -16.1 (-20.5, -9.3) | -6.6 | -0.024 (-0.041, -0.011) | 0.03 | +9.5 |
| BASE today | 67 | 417 | 42% (33%-50%) n 400 | 42% (33%-50%) | 74% / 26% | 37% | 30% | 61% | -14.0 (-20.5, -8.5) | -4.8 | -0.022 (-0.037, -0.007) | 0.03 | +9.1 |
| Q15 quiet 0.15 % | 76 | 535 | 42% (34%-47%) n 510 | 45% (35%-53%) | 75% / 24% | 34% | 28% | 64% | -17.8 (-21.6, -15.3) | -8.6 | -0.033 (-0.046, -0.022) | 0.04 | +9.2 |
| Q20 quiet 0.20 % **(in-sample pick)** | 69 | 645 | 42% (36%-46%) n 614 | 49% (41%-60%) | 72% / 26% | 38% | 25% | 62% | -19.4 (-23.6, -14.5) | -10.3 | -0.045 (-0.069, -0.024) | 0.05 | +9.1 |
| Q25 quiet 0.25 % | 74 | 718 | 44% (40%-47%) n 683 | 52% (41%-64%) | 69% / 23% | 35% | 24% | 64% | -17.1 (-23.9, -7.7) | -7.9 | -0.045 (-0.072, -0.020) | 0.05 | +9.2 |

Against BASE, out of sample, paired by day (Δ = variant - BASE):

| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp | verdict |
|---|---:|---|---|---|---|
| Q05 quiet 0.05 % | 65 | -2.1 (-7.4, +4.7) | -0.002 (-0.017, +0.012) | +0.5 (-3.7, +5.4) | REJECT |
| Q15 quiet 0.15 % | 76 | -3.8 (-9.4, +1.3) | -0.011 (-0.024, +0.001) | -0.1 (-5.0, +7.8) | REJECT |
| Q20 quiet 0.20 % | 69 | -5.5 (-11.7, +3.3) | -0.023 (-0.052, +0.002) | +3.5 (-1.7, +10.7) | REJECT |
| Q25 quiet 0.25 % | 74 | -3.1 (-10.6, +7.9) | -0.023 (-0.048, +0.002) | +2.3 (-3.9, +11.7) | REJECT |

#### Normal days: their trades and days only, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| N10 normal 0.10 % | 292 | 1764 | 52% (48%-56%) n 912 | 51% (46%-55%) | 79% / 21% | 38% | 23% | 57% | -8.1 (-10.9, -4.8) | +1.0 | -0.032 (-0.048, -0.015) | 0.13 | +9.0 |
| N15 normal 0.15 % **(in-sample pick)** | 346 | 2356 | 52% (48%-56%) n 1160 | 52% (48%-56%) | 77% / 22% | 47% | 30% | 49% | -6.8 (-9.9, -3.5) | +2.1 | -0.030 (-0.050, -0.008) | 0.14 | +8.9 |
| BASE today | 355 | 2876 | 51% (47%-54%) n 1397 | 51% (47%-54%) | 74% / 22% | 47% | 32% | 48% | -7.7 (-10.5, -4.9) | +1.2 | -0.040 (-0.063, -0.015) | 0.18 | +8.9 |
| N25 normal 0.25 % | 360 | 3262 | 50% (47%-53%) n 1572 | 53% (48%-57%) | 69% / 19% | 47% | 31% | 49% | -9.4 (-12.4, -6.1) | -0.3 | -0.052 (-0.079, -0.025) | 0.23 | +9.0 |
| N30 normal 0.30 % | 348 | 3523 | 51% (47%-54%) n 1695 | 53% (49%-58%) | 63% / 17% | 48% | 30% | 47% | -9.2 (-12.1, -6.2) | -0.0 | -0.051 (-0.076, -0.026) | 0.22 | +9.1 |
| N35 normal 0.35 % | 305 | 3556 | 53% (49%-56%) n 1725 | 54% (47%-60%) | 58% / 13% | 47% | 35% | 48% | -9.0 (-13.2, -5.2) | -0.0 | -0.032 (-0.059, -0.005) | 0.15 | +9.0 |
| N40 normal 0.40 % | 286 | 3501 | 53% (49%-57%) n 1732 | 54% (46%-62%) | 52% / 12% | 47% | 36% | 48% | -9.8 (-13.9, -5.8) | -0.8 | -0.038 (-0.063, -0.014) | 0.18 | +9.0 |

#### Normal days: their trades and days only, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| N10 normal 0.10 % | 105 | 543 | 49% (41%-57%) n 476 | 51% (46%-58%) | 81% / 19% | 33% | 21% | 66% | -11.2 (-17.4, -3.2) | -2.3 | -0.035 (-0.076, +0.002) | 0.06 | +8.9 |
| N15 normal 0.15 % **(in-sample pick)** | 127 | 644 | 48% (40%-55%) n 559 | 51% (44%-57%) | 79% / 21% | 44% | 28% | 55% | -7.9 (-15.2, +1.8) | +0.9 | -0.037 (-0.107, +0.027) | 0.07 | +8.8 |
| BASE today | 134 | 744 | 49% (43%-57%) n 647 | 49% (43%-57%) | 81% / 19% | 49% | 31% | 51% | -6.5 (-12.5, +1.6) | +2.2 | -0.023 (-0.083, +0.037) | 0.05 | +8.7 |
| N25 normal 0.25 % | 132 | 846 | 49% (43%-56%) n 737 | 46% (40%-55%) | 79% / 20% | 53% | 38% | 45% | -8.3 (-15.6, +0.3) | +0.4 | -0.029 (-0.085, +0.032) | 0.06 | +8.8 |
| N30 normal 0.30 % | 145 | 951 | 49% (43%-55%) n 841 | 46% (40%-54%) | 78% / 20% | 51% | 32% | 46% | -7.9 (-15.2, +1.9) | +0.9 | -0.027 (-0.106, +0.052) | 0.08 | +8.8 |
| N35 normal 0.35 % | 143 | 1057 | 48% (44%-54%) n 941 | 48% (42%-55%) | 74% / 19% | 54% | 35% | 41% | -6.2 (-12.6, +4.0) | +2.7 | -0.020 (-0.097, +0.048) | 0.07 | +8.9 |
| N40 normal 0.40 % | 146 | 1109 | 48% (44%-53%) n 984 | 50% (45%-57%) | 69% / 21% | 51% | 34% | 42% | -7.5 (-15.9, +3.1) | +1.3 | -0.040 (-0.099, +0.022) | 0.09 | +8.9 |

Against BASE, out of sample, paired by day (Δ = variant - BASE):

| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp | verdict |
|---|---:|---|---|---|---|
| N10 normal 0.10 % | 105 | -4.7 (-11.1, +1.6) | -0.011 (-0.056, +0.026) | -0.3 (-3.1, +2.2) | REJECT |
| N15 normal 0.15 % | 127 | -1.4 (-6.1, +3.7) | -0.013 (-0.048, +0.018) | +0.9 (-1.1, +2.8) | REJECT |
| N25 normal 0.25 % | 132 | -1.8 (-7.6, +1.7) | -0.005 (-0.027, +0.015) | -1.6 (-3.4, +0.4) | REJECT |
| N30 normal 0.30 % | 145 | -1.4 (-8.2, +4.6) | -0.004 (-0.040, +0.032) | -1.4 (-3.4, +0.6) | REJECT |
| N35 normal 0.35 % | 143 | +0.3 (-6.1, +9.8) | +0.003 (-0.049, +0.073) | -1.3 (-4.5, +1.9) | ITERATE: better, but the interval includes 0 |
| N40 normal 0.40 % | 146 | -1.0 (-11.0, +9.5) | -0.016 (-0.064, +0.042) | -2.1 (-6.4, +2.3) | REJECT |

#### High-volatility days (Friday, month-end, expiry): their trades and days only, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| H15 high 0.15 % | 48 | 334 | 69% (58%-83%) n 101 | 64% (55%-74%) | 72% / 24% | 56% | 46% | 35% | -3.9 (-15.5, +5.2) | +4.8 | +0.006 (-0.024, +0.036) | 0.02 | +8.8 |
| H20 high 0.20 % | 64 | 414 | 72% (65%-83%) n 119 | 67% (58%-74%) | 72% / 22% | 56% | 39% | 36% | -5.1 (-12.9, +3.4) | +3.8 | -0.005 (-0.040, +0.033) | 0.03 | +8.9 |
| H25 high 0.25 % | 69 | 501 | 74% (67%-84%) n 140 | 68% (61%-78%) | 73% / 14% | 49% | 38% | 39% | -8.5 (-16.8, -1.9) | +0.6 | -0.016 (-0.042, +0.008) | 0.03 | +9.1 |
| BASE today | 76 | 553 | 73% (66%-82%) n 154 | 73% (66%-82%) | 67% / 15% | 55% | 36% | 34% | -4.9 (-11.7, +3.5) | +4.2 | -0.008 (-0.052, +0.035) | 0.03 | +9.0 |
| H35 high 0.35 % | 60 | 526 | 72% (58%-86%) n 152 | 75% (56%-90%) | 63% / 10% | 50% | 37% | 40% | -5.5 (-14.7, +0.7) | +3.5 | -0.018 (-0.048, +0.006) | 0.03 | +8.9 |
| H40 high 0.40 % **(in-sample pick)** | 62 | 508 | 73% (58%-87%) n 153 | 76% (52%-90%) | 59% / 10% | 44% | 29% | 47% | -1.2 (-9.2, +13.3) | +7.8 | +0.009 (-0.040, +0.068) | 0.03 | +9.0 |
| H45 high 0.45 % | 48 | 486 | 69% (56%-84%) n 147 | 69% (39%-85%) | 57% / 11% | 44% | 29% | 44% | -1.7 (-14.3, +15.0) | +7.5 | +0.010 (-0.038, +0.070) | 0.03 | +9.1 |
| H50 high 0.50 % | 64 | 497 | 68% (56%-83%) n 151 | 63% (26%-89%) | 57% / 12% | 39% | 19% | 50% | -3.1 (-15.2, +10.9) | +6.0 | +0.000 (-0.050, +0.066) | 0.04 | +9.2 |

#### High-volatility days (Friday, month-end, expiry): their trades and days only, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| H15 high 0.15 % | 28 (thin) | 181 | 36% (24%-49%) n 115 | 55% (50%-67%) | 75% / 25% | 50% | 36% | 50% | -6.8 (-20.4, +20.9) | +2.0 | -0.018 (-0.074, +0.035) | 0.02 | +8.8 |
| H20 high 0.20 % | 32 | 213 | 38% (26%-48%) n 125 | 51% (43%-64%) | 80% / 20% | 56% | 38% | 44% | -2.0 (-12.9, +17.2) | +6.3 | -0.014 (-0.065, +0.033) | 0.02 | +8.3 |
| H25 high 0.25 % | 43 | 250 | 41% (29%-50%) n 143 | 46% (37%-54%) | 81% / 18% | 53% | 33% | 44% | -4.1 (-15.5, +17.6) | +4.3 | -0.024 (-0.073, +0.028) | 0.02 | +8.4 |
| BASE today | 52 | 285 | 44% (32%-55%) n 169 | 44% (32%-55%) | 72% / 25% | 50% | 25% | 48% | -7.3 (-11.2, -2.1) | +1.4 | -0.044 (-0.076, -0.012) | 0.04 | +8.6 |
| H35 high 0.35 % | 58 | 346 | 42% (30%-53%) n 195 | 40% (28%-49%) | 70% / 26% | 52% | 26% | 48% | -9.9 (-14.3, -3.6) | -1.1 | -0.071 (-0.125, -0.011) | 0.06 | +8.8 |
| H40 high 0.40 % **(in-sample pick)** | 76 | 386 | 44% (34%-54%) n 221 | 40% (30%-45%) | 62% / 26% | 51% | 32% | 47% | -10.8 (-20.9, -5.3) | -1.9 | -0.074 (-0.145, -0.003) | 0.06 | +8.9 |
| H45 high 0.45 % | 66 | 385 | 47% (39%-54%) n 214 | 44% (42%-46%) | 65% / 22% | 53% | 32% | 45% | -10.3 (-18.6, -1.5) | -1.5 | -0.065 (-0.148, +0.012) | 0.06 | +8.7 |
| H50 high 0.50 % | 60 | 387 | 48% (39%-56%) n 221 | 47% (40%-56%) | 65% / 21% | 57% | 35% | 43% | -11.1 (-22.8, +0.9) | -2.3 | -0.079 (-0.167, +0.006) | 0.06 | +8.7 |

Against BASE, out of sample, paired by day (Δ = variant - BASE):

| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp | verdict |
|---|---:|---|---|---|---|
| H15 high 0.15 % | 28 | +0.4 (-10.8, +25.5) | +0.026 (-0.018, +0.087) | +1.0 (-6.8, +5.9) | ITERATE: better, but the interval includes 0 |
| H20 high 0.20 % | 32 | +5.2 (-2.5, +22.1) | +0.030 (-0.013, +0.075) | -0.3 (-6.6, +5.0) | ITERATE: better, but the interval includes 0 |
| H25 high 0.25 % | 43 | +3.2 (-10.7, +23.7) | +0.020 (-0.034, +0.078) | -3.6 (-11.0, +0.8) | ITERATE: better, but the interval includes 0 |
| H35 high 0.35 % | 58 | -2.6 (-7.3, +0.5) | -0.027 (-0.057, +0.006) | -0.6 (-10.8, +5.8) | REJECT |
| H40 high 0.40 % | 76 | -3.6 (-15.4, +5.7) | -0.030 (-0.108, +0.049) | +3.7 (-4.9, +16.2) | REJECT |
| H45 high 0.45 % | 66 | -3.0 (-15.4, +8.3) | -0.021 (-0.111, +0.082) | +3.2 (-9.7, +19.8) | REJECT |
| H50 high 0.50 % | 60 | -3.8 (-17.8, +7.1) | -0.036 (-0.125, +0.041) | +1.7 (-9.8, +15.0) | REJECT |

#### All three scaled, every day, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| S050 all x 0.5 | 408 | 2837 | 52% (48%-56%) n 1282 | 51% (48%-55%) | 78% / 22% | 39% | 25% | 56% | -7.9 (-10.7, -4.7) | +1.2 | -0.020 (-0.032, -0.007) | 0.15 | +9.0 |
| S075 all x 0.75 **(in-sample pick)** | 481 | 3755 | 52% (48%-56%) n 1613 | 52% (49%-55%) | 76% / 21% | 46% | 32% | 49% | -7.1 (-9.8, -4.3) | +1.9 | -0.021 (-0.034, -0.007) | 0.16 | +9.0 |
| BASE today | 504 | 4533 | 51% (48%-54%) n 1962 | 51% (48%-54%) | 73% / 20% | 47% | 32% | 48% | -7.8 (-10.0, -5.2) | +1.2 | -0.028 (-0.043, -0.012) | 0.21 | +9.0 |
| S125 all x 1.25 | 509 | 5040 | 50% (47%-53%) n 2203 | 52% (48%-56%) | 68% / 18% | 44% | 30% | 51% | -8.6 (-11.2, -5.8) | +0.4 | -0.034 (-0.052, -0.016) | 0.25 | +9.1 |
| S150 all x 1.5 | 485 | 5392 | 50% (47%-53%) n 2376 | 52% (48%-56%) | 61% / 16% | 45% | 29% | 50% | -8.8 (-11.6, -6.1) | +0.4 | -0.033 (-0.051, -0.016) | 0.25 | +9.2 |

#### All three scaled, every day, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| S050 all x 0.5 | 204 | 1036 | 45% (39%-50%) n 891 | 50% (47%-55%) | 81% / 19% | 31% | 21% | 68% | -12.7 (-17.1, -7.2) | -3.6 | -0.030 (-0.052, -0.009) | 0.10 | +9.1 |
| S075 all x 0.75 **(in-sample pick)** | 227 | 1239 | 45% (40%-50%) n 1040 | 48% (44%-53%) | 79% / 21% | 38% | 25% | 61% | -10.0 (-14.8, -3.6) | -1.1 | -0.030 (-0.064, +0.004) | 0.10 | +8.9 |
| BASE today | 253 | 1446 | 46% (41%-51%) n 1216 | 46% (41%-51%) | 77% / 22% | 46% | 30% | 53% | -8.6 (-12.4, -3.9) | +0.1 | -0.027 (-0.055, +0.004) | 0.09 | +8.8 |
| S125 all x 1.25 | 267 | 1694 | 45% (41%-50%) n 1402 | 43% (39%-48%) | 75% / 23% | 47% | 32% | 52% | -12.1 (-16.2, -7.2) | -3.2 | -0.044 (-0.076, -0.010) | 0.16 | +8.9 |
| S150 all x 1.5 | 283 | 1869 | 47% (43%-51%) n 1564 | 44% (40%-49%) | 75% / 21% | 47% | 31% | 51% | -11.0 (-15.8, -5.7) | -2.1 | -0.036 (-0.077, +0.006) | 0.14 | +8.9 |

Against BASE, out of sample, paired by day (Δ = variant - BASE):

| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp | verdict |
|---|---:|---|---|---|---|
| S050 all x 0.5 | 204 | -4.1 (-8.1, +0.4) | -0.002 (-0.028, +0.019) | -0.1 (-2.1, +2.0) | REJECT |
| S075 all x 0.75 | 227 | -1.3 (-5.0, +2.8) | -0.003 (-0.021, +0.014) | +0.7 (-1.1, +2.4) | REJECT |
| S125 all x 1.25 | 267 | -3.4 (-7.1, -0.5) | -0.017 (-0.033, -0.002) | -0.8 (-2.7, +1.3) | REJECT |
| S150 all x 1.5 | 283 | -2.4 (-7.2, +2.2) | -0.009 (-0.036, +0.019) | -1.0 (-3.2, +1.3) | REJECT |

#### ± k x the day's 0DTE sigma, every day, in sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| K10 ± 0.10 sigma **(in-sample pick)** | 498 | 4414 | 51% (47%-54%) n 2037 | 52% (49%-55%) | 73% / 21% | 48% | 33% | 48% | -7.4 (-10.4, -4.1) | +1.6 | -0.025 (-0.043, -0.007) | 0.19 | +8.9 |
| K15 ± 0.15 sigma | 501 | 5324 | 51% (48%-55%) n 2385 | 55% (50%-60%) | 65% / 16% | 43% | 31% | 52% | -9.6 (-12.8, -6.0) | -0.4 | -0.032 (-0.051, -0.012) | 0.24 | +9.2 |
| K20 ± 0.20 sigma | 473 | 5501 | 52% (49%-56%) n 2462 | 56% (50%-62%) | 54% / 13% | 44% | 30% | 52% | -8.0 (-11.3, -5.0) | +1.1 | -0.025 (-0.043, -0.010) | 0.19 | +9.1 |
| K25 ± 0.25 sigma | 413 | 5344 | 53% (50%-57%) n 2409 | 60% (52%-69%) | 47% / 11% | 41% | 29% | 52% | -8.4 (-11.6, -5.3) | +0.8 | -0.020 (-0.034, -0.008) | 0.16 | +9.1 |
| K30 ± 0.30 sigma | 365 | 4953 | 53% (50%-57%) n 2192 | 60% (51%-72%) | 42% / 9% | 40% | 31% | 54% | -9.0 (-12.8, -5.0) | +0.3 | -0.025 (-0.042, -0.010) | 0.18 | +9.3 |

#### ± k x the day's 0DTE sigma, every day, out of sample

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| K10 ± 0.10 sigma **(in-sample pick)** | 296 | 2091 | 47% (44%-51%) n 1818 | 49% (45%-54%) | 71% / 23% | 47% | 29% | 51% | -10.6 (-15.8, -4.7) | -1.7 | -0.055 (-0.097, -0.014) | 0.20 | +8.9 |
| K15 ± 0.15 sigma | 274 | 2484 | 46% (43%-50%) n 2158 | 50% (42%-59%) | 60% / 18% | 46% | 31% | 50% | -8.5 (-16.8, +1.7) | +0.6 | -0.050 (-0.106, +0.001) | 0.20 | +9.1 |
| K20 ± 0.20 sigma | 227 | 2455 | 47% (44%-51%) n 2153 | 54% (45%-65%) | 50% / 13% | 44% | 31% | 51% | -2.1 (-12.3, +10.8) | +6.9 | -0.006 (-0.053, +0.047) | 0.14 | +9.0 |
| K25 ± 0.25 sigma | 239 | 2436 | 45% (42%-49%) n 2150 | 53% (43%-65%) | 45% / 10% | 39% | 24% | 55% | -16.3 (-27.8, -4.9) | -7.1 | -0.065 (-0.117, -0.015) | 0.25 | +9.2 |
| K30 ± 0.30 sigma | 206 | 2348 | 46% (43%-50%) n 2061 | 48% (35%-62%) | 40% / 7% | 41% | 27% | 53% | -14.5 (-30.5, -1.4) | -5.4 | -0.048 (-0.094, -0.005) | 0.18 | +9.1 |

Against BASE, out of sample, paired by day (Δ = variant - BASE):

| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp | verdict |
|---|---:|---|---|---|---|
| K10 ± 0.10 sigma | 296 | -2.0 (-7.7, +4.0) | -0.028 (-0.068, +0.011) | +0.4 (-1.6, +2.6) | REJECT |
| K15 ± 0.15 sigma | 274 | +0.2 (-8.2, +9.9) | -0.023 (-0.071, +0.026) | -1.8 (-4.0, +0.4) | ITERATE: better, but the interval includes 0 |
| K20 ± 0.20 sigma | 227 | +6.5 (-4.5, +19.9) | +0.021 (-0.039, +0.088) | -0.2 (-3.6, +3.0) | ITERATE: better, but the interval includes 0 |
| K25 ± 0.25 sigma | 239 | -7.7 (-20.4, +4.5) | -0.038 (-0.103, +0.026) | -0.6 (-3.9, +2.6) | REJECT |
| K30 ± 0.30 sigma | 206 | -5.8 (-22.6, +7.8) | -0.021 (-0.078, +0.032) | -1.2 (-5.4, +3.4) | REJECT |

#### Splits, every day, in sample: BASE, the in-sample picks and the variants not rejected

*Session (UTC)*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | Q20 | N15 | H40 | S075 | K10 | N35 | H15 | H20 | H25 | K15 | K20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 113 / -8.9 / 51% | 125 / -8.7 / 50% | 112 / -8.5 / 55% | 109 / -8.0 / 51% | 113 / -8.3 / 54% | 118 / -10.2 / 52% | 117 / -9.8 / 52% | 106 / -8.4 / 50% | 107 / -8.6 / 51% | 112 / -8.7 / 51% | 133 / -11.7 / 50% | 135 / -6.9 / 53% |
| Europe 08-13 | 97 / -9.8 / 48% | 97 / -8.8 / 46% | 98 / -7.0 / 46% | 92 / -9.4 / 47% | 89 / -5.9 / 46% | 98 / -9.5 / 47% | 90 / -14.4 / 48% | 90 / -9.7 / 48% | 93 / -9.8 / 48% | 94 / -9.8 / 48% | 93 / -13.0 / 49% | 97 / -11.3 / 50% |
| US 13-21 | 200 / -9.0 / 53% | 213 / -9.4 / 52% | 200 / -9.0 / 53% | 197 / -8.8 / 53% | 199 / -8.9 / 53% | 196 / -8.7 / 52% | 170 / -8.2 / 54% | 195 / -9.3 / 52% | 200 / -8.8 / 52% | 198 / -9.8 / 53% | 207 / -10.7 / 52% | 186 / -10.0 / 53% |
| late US 21-24 | 94 / -1.9 / 50% | 100 / +0.1 / 49% | 85 / -1.0 / 50% | 91 / -1.2 / 49% | 80 / -2.2 / 51% | 86 / +2.1 / 50% | 74 / -0.9 / 56% | 89 / -2.4 / 47% | 92 / -3.3 / 48% | 93 / -3.2 / 49% | 68 / +2.7 / 56% | 55 / +1.4 / 54% |

*Gamma regime*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | Q20 | N15 | H40 | S075 | K10 | N35 | H15 | H20 | H25 | K15 | K20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| negative | 234 / -6.9 / 56% | 254 / -6.1 / 54% | 218 / -5.8 / 58% | 227 / -5.7 / 56% | 208 / -4.7 / 58% | 233 / -6.4 / 55% | 208 / -7.2 / 57% | 214 / -5.9 / 55% | 225 / -6.7 / 55% | 231 / -7.3 / 56% | 249 / -7.4 / 55% | 218 / -6.7 / 56% |
| positive | 270 / -8.6 / 47% | 281 / -8.5 / 47% | 277 / -8.2 / 47% | 262 / -8.8 / 47% | 273 / -8.9 / 46% | 265 / -8.2 / 47% | 243 / -9.9 / 49% | 266 / -9.5 / 46% | 267 / -8.9 / 47% | 266 / -9.3 / 47% | 252 / -11.8 / 48% | 255 / -9.2 / 50% |

#### Splits, every day, out of sample: BASE, the in-sample picks and the variants not rejected

*Session (UTC)*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | Q20 | N15 | H40 | S075 | K10 | N35 | H15 | H20 | H25 | K15 | K20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 70 / -14.5 / 39% | 64 / -16.6 / 36% | 61 / -17.9 / 38% | 76 / -15.7 / 39% | 59 / -19.2 / 38% | 71 / -20.1 / 38% | 70 / -12.1 / 38% | 64 / -14.5 / 38% | 64 / -14.4 / 39% | 65 / -14.9 / 39% | 70 / -16.9 / 37% | 56 / -9.1 / 38% |
| Europe 08-13 | 34 / -5.6 / 43% | 37 / -12.5 / 48% | 34 / -10.6 / 40% | 39 / -5.9 / 42% | 29 / -10.3 / 39% thin | 41 / -0.6 / 46% | 37 / -16.7 / 40% | 31 / -4.9 / 44% | 33 / -4.7 / 44% | 33 / -4.7 / 43% | 52 / +0.3 / 43% | 47 / +0.3 / 44% |
| US 13-21 | 107 / -7.5 / 49% | 107 / -8.2 / 46% | 105 / -7.9 / 48% | 118 / -8.1 / 50% | 97 / -7.4 / 47% | 137 / -8.0 / 48% | 120 / -6.7 / 48% | 96 / -6.8 / 47% | 96 / -6.9 / 47% | 104 / -7.0 / 48% | 117 / -8.3 / 47% | 103 / +4.1 / 50% |
| late US 21-24 | 42 / -4.2 / 55% | 45 / -3.8 / 59% | 39 / -1.9 / 54% | 44 / -5.9 / 54% | 42 / -2.9 / 54% | 47 / -12.6 / 59% | 35 / +1.8 / 59% | 38 / -7.0 / 54% | 40 / -3.3 / 55% | 42 / -3.3 / 55% | 35 / -5.1 / 60% | 21 / -19.7 / 60% thin |

*Gamma regime*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | Q20 | N15 | H40 | S075 | K10 | N35 | H15 | H20 | H25 | K15 | K20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| negative | 111 / -6.2 / 48% | 113 / -10.1 / 45% | 99 / -5.8 / 45% | 120 / -7.8 / 47% | 94 / -3.1 / 46% | 122 / -5.1 / 49% | 110 / -2.9 / 49% | 100 / -5.4 / 48% | 99 / -3.6 / 48% | 107 / -3.2 / 47% | 117 / -0.2 / 47% | 82 / -2.0 / 50% |
| positive | 142 / -10.6 / 45% | 140 / -10.1 / 46% | 140 / -12.8 / 45% | 157 / -10.9 / 46% | 133 / -14.8 / 44% | 174 / -14.5 / 46% | 152 / -12.4 / 44% | 129 / -11.3 / 44% | 134 / -11.3 / 44% | 137 / -12.0 / 45% | 157 / -14.6 / 46% | 145 / -2.2 / 46% |

sigma variants: 7 replayed day(s) without a 0DTE sigma kept today's widths (2026-10-07, 2026-10-08, 2026-11-20, 2026-11-21, 2026-11-22, 2026-11-23, 2026-12-09).

#### Live testnet, relabelled only (2026-12-20 → 2026-12-30, live, thin; never mixed with the backtest)

747 close-inside and rejection decisions the bot journaled. Kept: the same 5-minute candle still decides at the variant's width around the same wall. The hit is study 1's at the live width. A wider range would also add decisions these rows cannot show.

The half-widths the live rows used (decisions): normal: 0.25 % (57), 0.30 % (503); quiet: 0.20 % (187). The bot's runtime widths (`settings/wall_ranges.json`) were not the PRD's 0.10 / 0.20 / 0.30 % on these days. The K rows use study 3's live sigma, the DVOL proxy (wider than the backtest's 0DTE sigma; a day without it keeps today's widths): not comparable with the backtest's K.

| variant | live decisions kept | of | kept: hit at 60 min (right / resolved) | thin |
|---|---:|---:|---|---|
| BASE today (0.10 / 0.20 / 0.30 %) | 530 | 747 | 43% (107 / 247) |  |
| Q05 quiet 0.05 % | 483 | 747 | 42% (100 / 236) |  |
| Q15 quiet 0.15 % | 587 | 747 | 42% (114 / 273) |  |
| Q20 quiet 0.20 % | 617 | 747 | 43% (121 / 284) |  |
| Q25 quiet 0.25 % | 617 | 747 | 43% (121 / 284) |  |
| N10 normal 0.10 % | 388 | 747 | 42% (74 / 178) |  |
| N15 normal 0.15 % | 468 | 747 | 42% (93 / 219) |  |
| N25 normal 0.25 % | 587 | 747 | 44% (123 / 281) |  |
| N30 normal 0.30 % | 660 | 747 | 45% (143 / 318) |  |
| N35 normal 0.35 % | 660 | 747 | 45% (143 / 318) |  |
| N40 normal 0.40 % | 660 | 747 | 45% (143 / 318) |  |
| H15 high 0.15 % | 530 | 747 | 43% (107 / 247) |  |
| H20 high 0.20 % | 530 | 747 | 43% (107 / 247) |  |
| H25 high 0.25 % | 530 | 747 | 43% (107 / 247) |  |
| H35 high 0.35 % | 530 | 747 | 43% (107 / 247) |  |
| H40 high 0.40 % | 530 | 747 | 43% (107 / 247) |  |
| H45 high 0.45 % | 530 | 747 | 43% (107 / 247) |  |
| H50 high 0.50 % | 530 | 747 | 43% (107 / 247) |  |
| S050 all x 0.5 | 341 | 747 | 40% (67 / 167) |  |
| S075 all x 0.75 | 448 | 747 | 42% (90 / 214) |  |
| S125 all x 1.25 | 616 | 747 | 43% (125 / 289) |  |
| S150 all x 1.5 | 717 | 747 | 44% (150 / 344) |  |
| K10 ± 0.10 sigma | 721 | 747 | 43% (147 / 340) |  |
| K15 ± 0.15 sigma | 721 | 747 | 43% (147 / 340) |  |
| K20 ± 0.20 sigma | 721 | 747 | 43% (147 / 340) |  |
| K25 ± 0.25 sigma | 721 | 747 | 43% (147 / 340) |  |
| K30 ± 0.30 sigma | 721 | 747 | 43% (147 / 340) |  |

Replay time: 33 min over 27 runs.
<!-- range-width:2026-10-07:2026-12-19:end -->
