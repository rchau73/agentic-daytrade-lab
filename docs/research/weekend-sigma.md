# A weekend sigma factor (~0.55) for wall-range widths and stops (#190, E5 M1 / M2)

**Question.** The volatility study (`volatility-and-sigma.md`) found the realised day is a median 0.88 of the DVOL sigma, 0.55 on weekends and 0.47 on Saturdays.
Should the wall ranges' widths, and so their edges and the initial stop's clamp, scale with sigma and a day-type factor (weekday 1.0, weekend ~0.55) instead of today's fixed 0.10 / 0.20 / 0.30 %?
And is sigma from realised volatility (the last same weekdays) better than DVOL?

**Status: no change.** Today's fixed rule already halves the weekend range (0.10 % against 0.20 %), which *is* a weekend factor of 0.5.
No sigma rule beats it out of sample: the in-sample pick from DVOL (0.06 sigma, weekend × 0.45) loses **−10.9 bp a trade** out of sample (n = 558) against **−9.5 bp** for today's widths (n = 523); the realised-sigma pick loses −9.1 bp (n = 514). All three intervals overlap by most of their width.

## Headline (30 s Binance spot, 2026-05-19 → 2026-12-19, proxy wall-range entries)

| widths | sample | n | E [bp] (95 % CI) | weekday n / E [bp] | weekend n / E [bp] |
|---|---|---|---|---|---|
| fixed 0.10 / 0.20 / 0.30 % (today) | in | 1,022 | −9.4 (−11.3, −7.5) | 911 / −9.5 | 111 / −8.6 |
| 0.06 sigma (DVOL), weekend × 0.45 (pick) | in | 918 | −8.6 (−10.5, −6.7) | 812 / −9.0 | 106 / −6.0 |
| 0.085 sigma (DVOL), weekend × 0.55 (the issue's factor) | in | 945 | −9.6 (−11.5, −7.8) | 834 / −9.8 | 111 / −8.3 |
| 0.06 sigma (realised, same weekday) (pick) | in | 911 | −8.9 (−10.6, −7.1) | 807 / −9.0 | 104 / −7.6 |
| **fixed (today)** | **out** | **523** | **−9.5 (−13.3, −5.6)** | 366 / −8.5 | 157 / −11.7 |
| **0.06 sigma (DVOL), weekend × 0.45** | **out** | **558** | **−10.9 (−14.2, −7.6)** | 379 / −9.0 | 179 / −14.9 |
| **0.06 sigma (realised)** | **out** | **514** | **−9.1 (−13.2, −5.1)** | 363 / −8.1 | 151 / −11.7 |

In sample = trades entered before 2026-10-20; out of sample = 2026-10-20 → 2026-12-19, run once for each family's pick.

## What the numbers say

1. **The weekend factor is already in today's rule.** 0.10 % on weekends against 0.20 % on weekdays is a factor of 0.5; the study's 0.55 would widen weekends by 10 %. In sigma terms, today's 0.20 % is about 0.085 sigma at DVOL 45, and 0.085 sigma × 0.55 gives a median weekend half-width of 9.8 bp, against today's 10.0 bp.
2. **Within the weekend grid, nothing is separable from noise.** Weekend trades number 100–130 per cell in sample; factors 0.45 to 1.0 give −6.0 to −8.1 bp with intervals of about ±6 bp. The pick (0.45) sits at the edge of the grid, and out of sample its weekends lose −14.9 bp (n = 179).
3. **The narrowest widths win in sample, for a reason that does not travel.** c = 0.06 sigma means ranges of ~12 bp on weekdays in the calm in-sample months (DVOL ≤ 45); in November DVOL rose above 70 and the same c gave 17 bp ranges: the DVOL-scaled ranges grew exactly when the trades got worse (DVOL > 70: −14.3 bp out of sample).
4. **Realised sigma from the same weekdays** behaves like today's rule out of sample (−9.1 vs −9.5 bp), because it too keeps weekends narrower; it adds a 4-week lag (in November its weekend widths were *wider* than its weekday ones, 22 vs 18 bp, after the October weekends' moves).
5. **On the Deribit perpetual (24 days, 2026-11-26 → 2026-12-19, inside the out-of-sample months)** every rule loses 12–13 bp a trade; weekends are the worst (−15 to −19 bp).

## Proposal for the owner (tier 2: your decision)

- **Keep the fixed widths (0.10 / 0.20 / 0.30 %).** They already carry a weekend factor of 0.5, and no sigma-scaled rule beats them out of sample.
- **Do not scale the widths with DVOL for now.** The reason to revisit it is a positive gross edge at the walls; until then a width rule only moves which losing trades are taken.
- **If you want one change:** none is supported. A weekend factor between 0.45 and 0.65 is indistinguishable from today's 0.5 on this sample.

## Caveats and data

- **Proxy walls**, not the recorded ones: the live walls are in the stack's docker volume, which the research code cannot read. Entries use the 1,000-USD strikes nearest the day's open (≥ 0.5 % away, three a side, fixed for the day), the positive-gamma rules, one fill per trade, no flow gate. The optionsBot hourly copy is not in the research store either.
- **The stop scales with the width only through its clamp** (one half-width beyond the range); the stop itself is the last 5-minute swing.
- Execution as today (taker entry, maker steps 1–3 with a one-tick trade-through, taker stops); R includes the round trip's taker fees (see `exit-merge-rule.md`).
- **Data:** 616,320 bars of 30 s Binance spot (2026-05-19 → 2026-12-19); the realised sigma uses the two-year 5-minute export; DVOL hourly (the candle closed by 00:00 UTC). Deribit perpetual: 24 days at the time of the run (2026-11-26 → 2026-12-19), still downloading.
- Seven months, one asset; the in-sample months were mostly DVOL ≤ 45, the out-of-sample months had DVOL > 70 for a quarter of the trades.

## Method

Code: `src/agentic_daytrade_lab/research/weekend_sigma.py`; the replay `research/playbook.py` (`Widths`, `make_days`, `half_width`).
Tests: `tests/test_research_playbook.py` (the realised sigma uses only earlier same weekdays; DVOL is the candle closed by 00:00; no look-ahead in the decisions).
Run it: `adl-research --root research-data weekend-sigma --report docs/research/weekend-sigma.md` (≈ 20 s).

| Step | What |
|---|---|
| fixed | 0.10 % on weekends and NYSE holidays, 0.30 % on Fridays, the month's last business day and the monthly expiry, 0.20 % otherwise (`data.wall_range.day_type`). |
| sigma (DVOL) | half-width = c × open × DVOL / 100 / √365 × f on Saturday and Sunday (weekday 1.0); c ∈ {0.06, 0.085, 0.12}, f ∈ {0.45, 0.55, 0.65, 0.8, 1.0}. |
| sigma (realised) | half-width = c × the mean of the last 4 same weekdays' open × √(Σ squared 5-minute log returns); complete days only, all before the day. |
| Choice | Per family, the best in-sample E [bp] (≥ 100 trades); each pick and today's rule once out of sample. |

<!-- results:start -->
Data: 616,320 bars of 30 s (binance-spot), 2026-05-19 22:29 → 2026-12-19 22:29 UTC; DVOL hourly; realised sigma from the 5-minute export (2 years). Entries at strike-grid **proxy walls**; exits A (merge k = 0.25), maker steps 1-3. In sample: before 2026-10-20; out of sample: from it, once.

### In sample: every width rule

| widths | n | E [bp] (95 % CI) | E [R] | weekday n / E [bp] / half-width p50 [bp] | weekend n / E [bp] / half-width p50 [bp] | stop p50 [bp] |
|---|---|---|---|---|---|---|
| fixed 0.1/0.2/0.3 % | 1,022 | -9.4 (-11.3, -7.5) | -0.37 | 911 / -9.5 / 20.0 | 111 / -8.6 / 10.0 | 28.3 |
| 0.06 sigma(DVOL), weekend x0.45 | 918 | -8.6 (-10.5, -6.7) | -0.36 | 812 / -9.0 / 12.0 | 106 / -6.0 / 5.7 | 25.6 |
| 0.06 sigma(DVOL), weekend x0.55 | 910 | -8.7 (-10.6, -6.8) | -0.36 | 802 / -9.1 / 12.0 | 108 / -6.1 / 6.9 | 25.8 |
| 0.06 sigma(DVOL), weekend x0.65 | 914 | -8.9 (-10.8, -7.1) | -0.37 | 808 / -9.1 / 12.0 | 106 / -7.2 / 8.2 | 26.0 |
| 0.06 sigma(DVOL), weekend x0.8 | 930 | -9.0 (-10.8, -7.2) | -0.37 | 813 / -9.1 / 12.0 | 117 / -8.1 / 10.1 | 26.2 |
| 0.06 sigma(DVOL), weekend x1 | 925 | -8.8 (-10.6, -7.0) | -0.37 | 817 / -9.1 / 12.0 | 108 / -6.5 / 12.2 | 26.2 |
| 0.085 sigma(DVOL), weekend x0.45 | 932 | -9.6 (-11.5, -7.7) | -0.36 | 830 / -9.9 / 17.0 | 102 / -7.1 / 8.1 | 28.5 |
| 0.085 sigma(DVOL), weekend x0.55 | 945 | -9.6 (-11.5, -7.8) | -0.36 | 834 / -9.8 / 17.0 | 111 / -8.3 / 9.8 | 28.5 |
| 0.085 sigma(DVOL), weekend x0.65 | 947 | -9.6 (-11.4, -7.7) | -0.36 | 834 / -9.8 / 17.0 | 113 / -8.1 / 11.4 | 28.6 |
| 0.085 sigma(DVOL), weekend x0.8 | 950 | -9.5 (-11.4, -7.6) | -0.36 | 838 / -9.8 / 17.0 | 112 / -7.1 / 14.3 | 28.8 |
| 0.085 sigma(DVOL), weekend x1 | 964 | -9.5 (-11.4, -7.7) | -0.37 | 839 / -9.8 / 17.0 | 125 / -7.8 / 17.9 | 28.8 |
| 0.12 sigma(DVOL), weekend x0.45 | 1,013 | -9.2 (-11.2, -7.2) | -0.36 | 906 / -9.4 / 23.9 | 107 / -7.5 / 11.1 | 28.6 |
| 0.12 sigma(DVOL), weekend x0.55 | 1,015 | -9.1 (-11.1, -7.1) | -0.36 | 909 / -9.4 / 23.9 | 106 / -6.3 / 13.6 | 28.6 |
| 0.12 sigma(DVOL), weekend x0.65 | 1,019 | -9.0 (-11.1, -7.0) | -0.36 | 908 / -9.4 / 23.9 | 111 / -5.7 / 16.0 | 29.1 |
| 0.12 sigma(DVOL), weekend x0.8 | 1,034 | -9.2 (-11.3, -7.2) | -0.37 | 911 / -9.4 / 23.9 | 123 / -8.1 / 19.7 | 29.2 |
| 0.12 sigma(DVOL), weekend x1 | 1,027 | -9.2 (-11.3, -7.1) | -0.35 | 895 / -9.1 / 23.9 | 132 / -9.3 / 24.6 | 29.2 |
| 0.06 sigma(realised, same weekday) | 911 | -8.9 (-10.6, -7.1) | -0.38 | 807 / -9.0 / 12.2 | 104 / -7.6 / 7.1 | 25.7 |
| 0.085 sigma(realised, same weekday) | 977 | -9.3 (-11.2, -7.4) | -0.37 | 862 / -9.4 / 17.6 | 115 / -8.6 / 10.0 | 28.2 |
| 0.12 sigma(realised, same weekday) | 1,044 | -9.3 (-11.3, -7.3) | -0.37 | 924 / -9.4 / 25.1 | 120 / -8.9 / 14.1 | 28.4 |

**The weekend factor alone** (weekend trades, c = 0.06, in sample):

| weekend factor | n | E [bp] (95 % CI) | E [R] | half-width p50 [bp] |
|---|---|---|---|---|
| 0.45 | 106 | -6.0 (-12.2, +0.1) | -0.32 | 5.7 |
| 0.55 | 108 | -6.1 (-11.8, -0.3) | -0.31 | 6.9 |
| 0.65 | 106 | -7.2 (-12.3, -2.1) | -0.35 | 8.2 |
| 0.8 | 117 | -8.1 (-12.6, -3.6) | -0.40 | 10.1 |
| 1 | 108 | -6.5 (-11.8, -1.2) | -0.34 | 12.2 |
| today (fixed 0.10 %) | 111 | -8.6 | -0.43 | 10.0 |

**Chosen in sample:** fixed: fixed 0.1/0.2/0.3 %; dvol: 0.06 sigma(DVOL), weekend x0.45; rv: 0.06 sigma(realised, same weekday).

### Out of sample (once)

| widths | n | E [bp] (95 % CI) | E [R] | weekday n / E [bp] / half-width p50 [bp] | weekend n / E [bp] / half-width p50 [bp] | stop p50 [bp] |
|---|---|---|---|---|---|---|
| fixed 0.1/0.2/0.3 %, out of sample | 523 | -9.5 (-13.3, -5.6) | -0.30 | 366 / -8.5 / 20.0 | 157 / -11.7 / 10.0 | 33.1 |
| 0.06 sigma(DVOL), weekend x0.45, out of sample | 558 | -10.9 (-14.2, -7.6) | -0.32 | 379 / -9.0 / 16.6 | 179 / -14.9 / 9.0 | 31.3 |
| 0.06 sigma(realised, same weekday), out of sample | 514 | -9.1 (-13.2, -5.1) | -0.29 | 363 / -8.1 / 17.6 | 151 / -11.7 / 22.0 | 34.6 |

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fixed 0.1/0.2/0.3 %, out of sample | 523 | 22 | -0.30 (-0.41, -0.19) | -9.5 | +0.02 | +1.25 / -0.73 | 0.48 | 157.3 | 0.57 / 3.67 | 20 / 13 / 7 % | 17.5 | 33.1 |
| 0.06 sigma(DVOL), weekend x0.45, out of sample | 558 | 21 | -0.32 (-0.44, -0.20) | -10.9 | +0.01 | +1.34 / -0.76 | 0.47 | 178.1 | 0.56 / 3.68 | 19 / 13 / 7 % | 14.0 | 31.3 |
| 0.06 sigma(realised, same weekday), out of sample | 514 | 22 | -0.29 (-0.40, -0.19) | -9.1 | +0.02 | +1.26 / -0.73 | 0.48 | 150.9 | 0.55 / 3.90 | 19 / 14 / 8 % | 17.8 | 34.6 |

**By DVOL at entry, out of sample (n / E [bp])**

| widths | DVOL 45-70 | DVOL >70 | DVOL ≤45 |
|---|---|---|---|
| fixed 0.1/0.2/0.3 % | 212 / -6.7 | 131 / -13.4 | 180 / -9.8 |
| 0.06 sigma(DVOL), weekend x0.45 | 239 / -8.4 | 143 / -14.3 | 176 / -11.5 |
| 0.06 sigma(realised, same weekday) | 224 / -6.9 | 132 / -12.6 | 158 / -9.4 |

### Deribit BTC-PERPETUAL (69,120 bars of 30 s (deribit-perp), 2026-11-26 00:00 → 2026-12-20 00:00 UTC; inside the out-of-sample months)

| widths | n | E [bp] (95 % CI) | E [R] | weekday n / E [bp] / half-width p50 [bp] | weekend n / E [bp] / half-width p50 [bp] | stop p50 [bp] |
|---|---|---|---|---|---|---|
| fixed 0.1/0.2/0.3 %, perp | 253 | -11.7 (-16.8, -6.6) | -0.34 | 161 / -9.6 / 20.0 | 92 / -15.4 / 10.0 | 36.6 |
| 0.06 sigma(DVOL), weekend x0.45, perp | 245 | -12.0 (-17.8, -6.1) | -0.33 | 145 / -7.0 / 22.2 | 100 / -19.1 / 9.6 | 37.6 |
| 0.06 sigma(realised, same weekday), perp | 248 | -13.0 (-18.9, -7.2) | -0.30 | 152 / -9.1 / 24.5 | 96 / -19.3 / 25.7 | 43.9 |
<!-- results:end -->
