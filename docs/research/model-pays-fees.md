# Will this trade pay its fees? (#237, E5)

## Verdict: no edge yet; do not use the model live

- **The models rank a little, not enough.** Out-of-sample AUC is 0.58 (LightGBM) and 0.55 (logistic) on the rebuilt walls, and 0.57 / 0.56 on the % walls. Coin-flip is 0.50; a useful filter would need ≈ 0.65 or more.
- **Every kept set still loses after fees.** The best filter (LightGBM on the % walls) keeps 376 of 2,549 trades at **−5.1 bp per trade**, against −7.3 bp for today's rule. The gain, kept minus all, is +2.2 bp with a 95 % CI of (−1.7, +6.3): it includes zero.
- **The filter loses less money, but it doesn't make any.** On the % walls with C1–C5, mean days go from −0.21 % to −0.10 % of B, and C3 days from 77 to 35–49. That comes from trading less, not from picking winners.
- **Calibration is poor.** Predicted shares run ahead of observed ones (68 % predicted vs 59 % observed in the top bin), so the probabilities can't be read at face value.
- **The one clear signal is `stop_bp`, the stop distance, which ranks top by SHAP in both setups.** Trades with tight stops rarely pay their ≈ 9 bp of fees. This points to a rule question (minimum stop vs fees), not to a model. It is worth a replay of its own.
- **Next:** more labelled data (the owner's "13:05-type" cases, the 90 days of raw DOM from #240), then retrain. Re-run monthly with `adl-research pays-fees`; consider a live shadow only if the out-of-sample kept-minus-all CI clears zero.

<!-- results:start -->
### rebuilt walls (#198)

2026-10-07 → 2026-12-19; 73 days on the Deribit perpetual (flow), Binance spot elsewhere. Today's rule: **868 filled trades**, 38 % paid their fees. Test months (≥ 150 closed trades behind each): 2026-11, 2026-12; 564 trades out of sample.

**Ranking and calibration, out of sample**

| model | AUC (95 % CI) | Brier | Brier of the base rate |
|---|---|---|---|
| logistic | 0.554 (0.505, 0.602) | 0.2886 | 0.2408 |
| lightgbm | 0.584 (0.536, 0.632) | 0.2519 | 0.2408 |

Base rate out of sample: 40.4 % of trades paid their fees.

**Reliability** (quintiles of p; predicted vs observed share that paid)

| model | bin (p) | n | predicted | observed |
|---|---|---|---|---|
| logistic | 0.00-0.07 | 113 | 3.7 % | 34.5 % |
| logistic | 0.07-0.16 | 113 | 11.5 % | 36.3 % |
| logistic | 0.16-0.25 | 112 | 20.6 % | 41.1 % |
| logistic | 0.25-0.42 | 113 | 32.4 % | 47.8 % |
| logistic | 0.42-0.93 | 113 | 56.1 % | 42.5 % |
| lightgbm | 0.03-0.21 | 113 | 12.9 % | 25.7 % |
| lightgbm | 0.21-0.33 | 113 | 27.4 % | 37.2 % |
| lightgbm | 0.33-0.44 | 112 | 39.2 % | 48.2 % |
| lightgbm | 0.44-0.57 | 113 | 50.9 % | 44.2 % |
| lightgbm | 0.57-0.86 | 113 | 67.6 % | 46.9 % |

**Net bp per trade by quintile of p** (lowest p first)

| model | Q1 | Q2 | Q3 | Q4 | Q5 |
|---|---|---|---|---|---|
| logistic | -6.3 (113) | -9.1 (113) | -5.8 (113) | -4.6 (113) | -10.6 (112) |
| lightgbm | -9.2 (113) | -2.7 (113) | -5.6 (113) | -8.3 (113) | -10.5 (112) |
| LightGBM on net R | -8.3 (113) | -3.5 (113) | -7.7 (113) | -8.1 (113) | -8.6 (112) |

**The money, C3-C5 out of the way** (the test months; net of every fee)

| | trades | win % | net bp per trade (95 % CI) | total bp | E [R] |
|---|---|---|---|---|---|
| today's rule (every decision) | 564 | 40 | -7.3 (-10.1, -4.4) | -4,091 | -0.26 |
| logistic: today's trades with p ≥ threshold | 510 | 40 | -7.8 (-10.8, -4.7) | -3,970 | -0.26 |
| lightgbm: today's trades with p ≥ threshold | 437 | 44 | -7.4 (-10.9, -3.9) | -3,242 | -0.20 |
| logistic: replayed with the filter | 525 | 40 | -7.4 (-10.4, -4.3) | -3,866 | -0.25 |
| lightgbm: replayed with the filter | 465 | 43 | -7.6 (-10.9, -4.3) | -3,525 | -0.22 |
| LightGBM on net R: predicted R > 0 | 89 | 43 | -9.5 (-17.0, -2.1) | -850 | -0.22 |

Kept minus all, net bp per trade (today's trades; 95 % bootstrap CI): logistic -0.5 (-1.3, +0.2); lightgbm -0.2 (-1.4, +1.0).

**The account with C1-C5** (the test months' days)

| | days | trades | mean % of B a day | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|
| today's rule | 49 | 314 | -0.170 | 8 | 17 | 0 | 7 | -0.11721 |
| logistic filter | 49 | 276 | -0.144 | 8 | 17 | 1 | 7 | -0.10950 |
| lightgbm filter | 49 | 274 | -0.167 | 9 | 16 | 1 | 6 | -0.11407 |

**By month** (threshold chosen on the training window: the keep fraction and its net bp there; then the month)

| model | month | trained on | test trades | AUC | keep (train bp) | kept | kept bp | all bp |
|---|---|---|---|---|---|---|---|---|
| logistic | 2026-11 | 296 | 306 | 0.503 | 80 % (-6.8) | 252 | -9.6 | -8.3 |
| logistic | 2026-12 | 603 | 258 | 0.620 | 100 % (-7.1) | 258 | -6.0 | -6.0 |
| lightgbm | 2026-11 | 296 | 306 | 0.592 | 30 % (-0.9) | 227 | -8.8 | -8.3 |
| lightgbm | 2026-12 | 603 | 258 | 0.589 | 80 % (-7.0) | 210 | -5.9 | -6.0 |

Regression on net R (LightGBM, Huber): Spearman rank correlation of predicted vs realised R out of sample +0.158.

**Feature importance** (LightGBM: share of the gain over the months' models; SHAP: mean |value| on the out-of-sample trades, log-odds), top 12 by SHAP

| feature | SHAP | gain share |
|---|---|---|
| stop_bp | 0.507 | 19.8 % |
| body5_bp | 0.225 | 6.5 % |
| target_wall_bp | 0.195 | 8.0 % |
| dvol | 0.169 | 3.0 % |
| rsi14 | 0.141 | 4.8 % |
| wall_dist_bp | 0.115 | 5.8 % |
| ema9_bp | 0.112 | 4.4 % |
| hour | 0.098 | 4.1 % |
| flow_share | 0.088 | 4.7 % |
| trend_gap_bodies | 0.086 | 3.5 % |
| vwap_bp | 0.086 | 3.4 % |
| range_half_bp | 0.085 | 4.2 % |

### % walls (#231: the open's 0 / ±1 / ±2 / ±3 %, ± 0.30 %)

2026-05-20 → 2026-12-19; 87 days on the Deribit perpetual (flow), Binance spot elsewhere. Today's rule: **3,228 filled trades**, 48 % paid their fees. Test months (≥ 150 closed trades behind each): 2026-07, 2026-08, 2026-09, 2026-10, 2026-11, 2026-12; 2,549 trades out of sample.

**Ranking and calibration, out of sample**

| model | AUC (95 % CI) | Brier | Brier of the base rate |
|---|---|---|---|
| logistic | 0.557 (0.535, 0.579) | 0.2596 | 0.2495 |
| lightgbm | 0.570 (0.548, 0.592) | 0.2514 | 0.2495 |

Base rate out of sample: 47.8 % of trades paid their fees.

**Reliability** (quintiles of p; predicted vs observed share that paid)

| model | bin (p) | n | predicted | observed |
|---|---|---|---|---|
| logistic | 0.10-0.41 | 510 | 33.5 % | 40.0 % |
| logistic | 0.41-0.49 | 510 | 45.1 % | 47.6 % |
| logistic | 0.49-0.57 | 509 | 53.3 % | 46.2 % |
| logistic | 0.57-0.66 | 510 | 61.4 % | 48.8 % |
| logistic | 0.66-0.99 | 510 | 74.5 % | 56.3 % |
| lightgbm | 0.13-0.36 | 510 | 30.1 % | 42.4 % |
| lightgbm | 0.36-0.44 | 510 | 39.9 % | 43.3 % |
| lightgbm | 0.44-0.52 | 509 | 48.1 % | 42.8 % |
| lightgbm | 0.52-0.61 | 510 | 56.5 % | 51.4 % |
| lightgbm | 0.61-0.86 | 510 | 68.1 % | 59.0 % |

**Net bp per trade by quintile of p** (lowest p first)

| model | Q1 | Q2 | Q3 | Q4 | Q5 |
|---|---|---|---|---|---|
| logistic | -8.6 (510) | -5.9 (510) | -9.0 (510) | -7.2 (510) | -6.0 (509) |
| lightgbm | -7.7 (510) | -7.8 (510) | -9.4 (510) | -6.4 (510) | -5.3 (509) |
| LightGBM on net R | -8.2 (510) | -8.2 (510) | -8.5 (510) | -6.8 (510) | -4.9 (509) |

**The money, C3-C5 out of the way** (the test months; net of every fee)

| | trades | win % | net bp per trade (95 % CI) | total bp | E [R] |
|---|---|---|---|---|---|
| today's rule (every decision) | 2,549 | 48 | -7.3 (-8.8, -5.9) | -18,686 | -0.18 |
| logistic: today's trades with p ≥ threshold | 570 | 56 | -5.3 (-8.7, -2.0) | -3,049 | -0.11 |
| lightgbm: today's trades with p ≥ threshold | 376 | 61 | -5.1 (-9.6, -0.6) | -1,922 | -0.07 |
| logistic: replayed with the filter | 756 | 56 | -6.2 (-9.2, -3.3) | -4,702 | -0.12 |
| lightgbm: replayed with the filter | 795 | 60 | -5.0 (-8.2, -1.9) | -4,010 | -0.08 |
| LightGBM on net R: predicted R > 0 | 327 | 57 | -5.9 (-10.5, -1.3) | -1,937 | -0.10 |

Kept minus all, net bp per trade (today's trades; 95 % bootstrap CI): logistic +2.0 (-0.8, +4.8); lightgbm +2.2 (-1.7, +6.3).

**The account with C1-C5** (the test months' days)

| | days | trades | mean % of B a day | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|
| today's rule | 172 | 1079 | -0.214 | 12 | 77 | 7 | 36 | -0.27936 |
| logistic filter | 172 | 461 | -0.097 | 39 | 35 | 4 | 15 | -0.16570 |
| lightgbm filter | 172 | 551 | -0.105 | 40 | 49 | 7 | 15 | -0.19285 |

**By month** (threshold chosen on the training window: the keep fraction and its net bp there; then the month)

| model | month | trained on | test trades | AUC | keep (train bp) | kept | kept bp | all bp |
|---|---|---|---|---|---|---|---|---|
| logistic | 2026-07 | 663 | 316 | 0.565 | 100 % (-8.6) | 316 | -5.1 | -5.1 |
| logistic | 2026-08 | 981 | 299 | 0.599 | 10 % (+1.8) | 111 | -1.8 | -5.4 |
| logistic | 2026-09 | 1278 | 374 | 0.596 | 10 % (+1.4) | 31 | +10.7 | -7.8 |
| logistic | 2026-10 | 1650 | 420 | 0.541 | 10 % (+3.7) | 2 | -3.7 | -6.3 |
| logistic | 2026-11 | 2078 | 607 | 0.541 | 10 % (-1.4) | 45 | -9.4 | -8.2 |
| logistic | 2026-12 | 2655 | 533 | 0.543 | 10 % (-0.6) | 65 | -17.8 | -9.3 |
| lightgbm | 2026-07 | 663 | 316 | 0.557 | 10 % (-5.0) | 22 | +10.8 | -5.1 |
| lightgbm | 2026-08 | 981 | 299 | 0.606 | 20 % (-2.5) | 82 | +3.9 | -5.4 |
| lightgbm | 2026-09 | 1278 | 374 | 0.553 | 10 % (+3.8) | 46 | -2.5 | -7.8 |
| lightgbm | 2026-10 | 1650 | 420 | 0.573 | 10 % (+2.8) | 7 | -2.1 | -6.3 |
| lightgbm | 2026-11 | 2078 | 607 | 0.567 | 20 % (-0.6) | 145 | -13.5 | -8.2 |
| lightgbm | 2026-12 | 2655 | 533 | 0.587 | 10 % (-0.2) | 74 | -5.3 | -9.3 |

Regression on net R (LightGBM, Huber): Spearman rank correlation of predicted vs realised R out of sample +0.086.

**Feature importance** (LightGBM: share of the gain over the months' models; SHAP: mean |value| on the out-of-sample trades, log-odds), top 12 by SHAP

| feature | SHAP | gain share |
|---|---|---|
| stop_bp | 0.350 | 14.8 % |
| rsi14 | 0.090 | 5.3 % |
| dvol | 0.086 | 5.3 % |
| volume_ratio | 0.078 | 5.8 % |
| range_half_bp | 0.070 | 5.1 % |
| body5_bp | 0.067 | 6.9 % |
| nasdaq_corr30 | 0.058 | 2.9 % |
| target_wall_bp | 0.056 | 5.3 % |
| sma20_bp | 0.056 | 3.3 % |
| ema9_bp | 0.052 | 4.9 % |
| cycle_drawdown_pct | 0.051 | 3.1 % |
| delta_btc | 0.050 | 1.1 % |

<!-- results:end -->
