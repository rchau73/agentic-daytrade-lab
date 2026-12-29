# Was the direction right? Look to buy and look to sell, rule by rule

**The owner (2026-12-29):** "We need to focus on fixing the direction. We are taking wrong decisions with the look to buy and look to sell… Can you run a study about the rules to Look to sell and Look to buy, how many times they are right and wrong? What are the rules that are making us guess wrong?"

**Research only, no rule change (tier: none).** Any change it suggests is tier 2: the owner decides it.

**Hypothesis.** Some of the decision rules (which wall, which trigger, which gamma regime, against which higher-timeframe context) choose the wrong direction more often than chance. Measuring each rule's hit rate shows which ones to change.

**How it is measured** (details in `src/agentic_daytrade_lab/research/direction.py`):

- **Right or wrong:** from the decision candle's close, does the price move one range width our way before one range width against, within 60 minutes (30 and 120 minutes too)? A third outcome, "neither", is counted apart. This is the direction alone: a bad entry or stop cannot hide a good direction.
- **The playbook's own outcome:** one slice at the close, the playbook's initial stop (the previous 5-minute swing, capped at the range's edge) and the first exit the bot would rest. Was the first exit reached before the stop? The result is in bp, net of fees.
- **Baselines:** the opposite direction on the same decisions, a random direction at the same times, and the 5-minute closes where no rule fired.
- **Backtest and live apart:** the replay's decisions on the live rules (2026-10-07 → 2026-12-19, the last ~25 % of days held out from 2026-11-26), and the bot's journaled testnet signals. They are never added into one number.
- **Candidate to change:** wrong in sample (n ≥ 30, the 95 % interval under 50 %) and wrong again in the held-out days (n ≥ 30, the interval under 50 %); or the opposite trade beats it in both halves. Anything else is "watch".

## Reading of the 2026-12-29 run

**In one sentence:** no single rule makes us guess wrong in both halves of the data; what goes wrong is that the direction follows the market's trend of the month, and the rules do not see it.

- **Overall, about a coin.** Backtest: look to buy right 42 % (39-46 %), look to sell 51 % (49-53 %). Live testnet (12-19 → 12-29): buy 45 % (34-56 %, n 78), sell 48 % (42-54 %, n 295). A random side at the same times: 50-51 %.
- **The buys were wrong in October and November** (43 %, then 35 %: a falling market, the bear trend the owner describes), **and even in December** (51 %). The sells were slightly right before (52-53 %) and slightly wrong in December (48 %). The same flip shows in almost every bucket: sells on high-volatility days 79 % in sample, 38 % held out; buys after a continuation pullback lost 23-38 bp to the opposite trade in sample and won 25-84 bp in the held-out days.
- **Candidates to change: none.** No bucket is wrong (interval under 50 %, n ≥ 30) both in sample and in the held-out days. 170 buckets were looked at: about 8 would look "significant" by chance.
- **Leads to watch on the next live weeks** (wrong in the held-out days only, so not proven): sells at **Call 3** (33 % held out, n 173; 47 % in sample; live 30 %, n 20), and **rejection sells in the Asia session** (31 % held out, n 103). Sells at Call 1 were 40 % held out but 59 % live.
- **The negative-gamma block is right, barely:** a buy at a put range in negative gamma would have been right 47 % (45-49 %, n 1,786).
- **The playbook outcome loses either way.** One slice with the playbook's stop and first exit nets -7 to -19 bp a slice for every rule, and the opposite side loses too: the stop is reached before the first exit more often than not. Fixing the direction alone would not make these trades pay; the stop-to-target geometry matters as much. That is for the entry study.

**What it suggests (tier 2, the owner decides; nothing changes here):** the next test is a trend context that adapts, for example the day's or the week's trend (the 1-hour SMA 20 or SMA 200 slope over a longer window), as a filter on the side the walls give. The month-by-month flip says a fixed filter chosen on October-November would have failed in December; it must be tested walk-forward.

Run it again:

```sh
adl-research direction [--first 2026-10-07 --last 2026-12-19] [--no-live] [--report-only]
```

The per-decision rows (Parquet, `rows-backtest-<first>-<last>.parquet` and `rows-live.parquet` under `<research root>/direction/`) are kept for the next study: where to enter inside a range when the direction is good.

<!-- direction:start -->
## Was the direction right? (2026-10-07 → 2026-12-19, and live)

### The verdict, in plain words

The question: after a look-to decision, does the price move one range width our way before one range width against, within 60 minutes? A coin would be right half the time.

- **Backtest** (5979 decisions): look to buy was right **274** times and wrong **373** (**42 %** right, 39-46 %; 557 reached neither barrier in 60 min); look to sell was right **1290** times and wrong **1241** (**51 %** right, 49-53 %; 1942 reached neither barrier in 60 min).
- **Live testnet** (2026-12-19 → 2026-12-29, 942 signals): look to buy was right **35** times and wrong **43** (**45 %** right, 34-56 %; 112 reached neither barrier in 60 min); look to sell was right **142** times and wrong **153** (**48 %** right, 42-54 %; 188 reached neither barrier in 60 min).
- **Candidates to change** (wrong in sample *and* in the held-out days, n ≥ 30): **0**.
- 170 buckets were looked at: at a 95 % level about 8 would look "significant" by chance alone. Trust a bucket that holds in the held-out days and by day, not one that only clears the Wilson interval.

Decisions on consecutive closes are not independent (a close inside a range fires again 5 minutes later), so the by-day interval is the honest one; the episodes column keeps only the first decision of each run.

| set | decision | right | wrong | neither | hit rate | Wilson 95 % | by-day 95 % | episodes only | playbook bp | opposite's bp |
|---|---|---:|---:|---:|---:|---|---|---|---:|---:|
| backtest, in sample | look to buy | 169 | 264 | 531 | 39 % | 35-44 % | 31-46 % | 42 % (35-49 %, n 176) | -13.6 | -8.2 |
| backtest, in sample | look to sell | 833 | 696 | 1741 | 54 % | 52-57 % | 50-58 % | 54 % (50-59 %, n 501) | -6.1 | -14.7 |
| backtest, held out | look to buy | 105 | 109 | 26 | 49 % | 42-56 % | 35-57 % | 44 % (35-54 %, n 95) | -3.6 | -19.5 |
| backtest, held out | look to sell | 457 | 545 | 201 | 46 % | 43-49 % | 39-52 % | 47 % (43-52 %, n 394) | -14.0 | -10.2 |
| live | look to buy | 35 | 43 | 112 | 45 % | 34-56 % | 18-71 % | 53 % (39-67 %, n 47) | -23.0 | +4.0 |
| live | look to sell | 142 | 153 | 188 | 48 % | 42-54 % | 38-59 % | 46 % (36-56 %, n 89) | +5.2 | -19.2 |

### The rules that make us guess wrong

Buckets under 50 % in sample with n ≥ 30, candidates first, then by the interval's upper bound. On these same decisions the opposite direction's hit rate is 1 - the hit rate (symmetric barriers); the playbook column compares the two trades' net bp, where they differ.

| bucket | in sample: hit (Wilson), n | by-day 95 % | held out: hit (Wilson), n | playbook bp vs opposite (Δ 95 %) | live: hit, n | verdict |
|---|---|---|---|---|---|---|
| buy: 5m SMA 200 slope = with | 28 % (22-35 %), n 167 | 17-39 % | 53 % (45-61 %), n 134 | -10.7 vs -11.4 (-6.4, +5.1) | 47 % (30-64 %), n 30 | **watch** |
| buy: rule = continuation pullback, gamma = positive | 21 % (12-36 %), n 42 | 0-49 % | 65 % (46-81 %), n 26 (thin) | -27.2 vs -0.5 (+17.5, +36.0) | 0 % (0-66 %), n 2 (thin) | **watch** |
| buy: 15m swing (ours) = 1-3 widths | 30 % (25-36 %), n 241 | 21-40 % | 53 % (42-64 %), n 73 | -17.7 vs -6.2 (+6.7, +16.5) | 34 % (22-48 %), n 47 | **watch** |
| buy: rule = continuation pullback | 28 % (19-39 %), n 76 | 7-52 % | 54 % (39-68 %), n 41 | -27.5 vs +3.2 (+23.0, +38.3) | 44 % (19-73 %), n 9 (thin) | **watch** |
| buy: 30s SMA 200 slope = with | 34 % (29-40 %), n 302 | 25-44 % | 48 % (40-56 %), n 149 | -17.8 vs -5.8 (+7.6, +16.4) | 50 % (36-64 %), n 46 | **watch** |
| buy: 1h SMA 20 = with | 36 % (31-41 %), n 306 | 27-44 % | 54 % (46-61 %), n 162 | -12.3 vs -10.6 (-2.2, +5.5) | 54 % (41-66 %), n 56 | **watch** |
| buy: session = Europe 08-13 | 31 % (21-42 %), n 75 | 16-47 % | 46 % (29-65 %), n 26 (thin) | -19.8 vs -5.1 (+7.1, +22.2) | 71 % (36-92 %), n 7 (thin) | **watch** |
| buy: rule = close inside, 30s SMA 200 side = with | 33 % (25-42 %), n 113 | 19-49 % | 62 % (47-74 %), n 47 | -13.2 vs -9.6 (-2.8, +10.0) | 20 % (7-45 %), n 15 (thin) | **watch** |
| buy: 5m SMA 200 crossings (30 min) = 0 | 37 % (32-42 %), n 351 | 29-46 % | 51 % (44-58 %), n 185 | -13.5 vs -9.1 (+0.6, +8.1) | 50 % (37-63 %), n 52 | **watch** |
| buy: 5m SMA 200 side = with | 38 % (32-43 %), n 325 | 28-47 % | 54 % (46-62 %), n 159 | -12.2 vs -10.0 (-1.7, +6.2) | 57 % (43-69 %), n 53 | **watch** |
| buy: session = late US 21-24 | 33 % (23-43 %), n 83 | 17-48 % | 47 % (31-63 %), n 34 | -13.0 vs -0.3 (+3.5, +21.8) | 38 % (18-61 %), n 16 (thin) | **watch** |
| buy: EMA 9 vs SMA 20 = with | 38 % (33-43 %), n 322 | 29-48 % | 51 % (44-59 %), n 160 | -16.1 vs -6.5 (+5.6, +13.7) | 50 % (37-63 %), n 52 | **watch** |
| buy: gamma = positive | 39 % (34-44 %), n 383 | 29-47 % | 49 % (43-56 %), n 194 | -12.1 vs -10.2 (-1.8, +5.6) | 42 % (31-54 %), n 64 | **watch** |
| buy: flow gate = no-go | 38 % (32-44 %), n 273 | 28-47 % | 51 % (43-60 %), n 134 | -15.6 vs -7.5 (+3.4, +12.7) | 37 % (22-56 %), n 27 (thin) | **watch** |
| buy: 30s SMA 200 crossings (30 min) = 0 | 37 % (31-44 %), n 223 | 27-48 % | 42 % (33-51 %), n 108 | -17.4 vs -8.3 (+4.0, +14.3) | 55 % (40-70 %), n 38 | **watch** |
| buy: wall = put 1 | 36 % (29-44 %), n 145 | 22-51 % | 51 % (36-66 %), n 39 | -5.7 vs -8.2 (-8.8, +3.6) | 34 % (22-49 %), n 41 | **watch** |
| buy: rule = continuation pullback, 30s SMA 200 side = with | 32 % (22-44 %), n 63 | 11-61 % | 47 % (30-64 %), n 30 | -28.4 vs +5.6 (+25.0, +43.0) | 43 % (16-75 %), n 7 (thin) | **watch** |
| buy: entered = not | 39 % (35-44 %), n 387 | 31-47 % | 48 % (41-56 %), n 178 | -13.3 vs -8.4 (+1.1, +8.7) | 45 % (34-56 %), n 78 | **watch** |
| buy: 30s SMA 200 side = with | 39 % (34-44 %), n 322 | 29-49 % | 52 % (44-59 %), n 157 | -15.8 vs -6.1 (+5.6, +13.9) | 46 % (34-59 %), n 56 | **watch** |
| buy: rule = close inside | 38 % (31-45 %), n 173 | 26-49 % | 52 % (41-63 %), n 73 | -10.6 vs -11.3 (-5.9, +4.4) | 31 % (17-50 %), n 26 (thin) | **watch** |
| buy: rule = close inside, gamma = positive | 38 % (31-45 %), n 173 | 26-49 % | 52 % (41-63 %), n 73 | -10.6 vs -11.3 (-5.9, +4.4) | 31 % (17-50 %), n 26 (thin) | **watch** |
| buy: 15m SMA 20 = with | 40 % (35-45 %), n 346 | 30-49 % | 51 % (44-59 %), n 167 | -13.9 vs -7.9 (+2.0, +10.0) | 54 % (41-66 %), n 54 | **watch** |
| buy: 1h swing (ours) = > 3 widths | 39 % (33-45 %), n 234 | 29-48 % | 49 % (42-57 %), n 163 | -12.9 vs -9.7 (-2.2, +8.6) | 40 % (23-59 %), n 25 (thin) | **watch** |
| buy: RSI 14 (5m) = 50-70 | 40 % (35-46 %), n 311 | 30-50 % | 54 % (47-62 %), n 156 | -14.1 vs -6.3 (+3.6, +12.1) | 46 % (34-59 %), n 54 | **watch** |
| buy: day type = quiet | 38 % (30-46 %), n 141 | 24-48 % | 52 % (41-62 %), n 89 | -10.5 vs -10.7 (-4.1, +3.7) | - | **watch** |

### Wrong lately: held out only, not confirmed

Buckets wrong in the held-out days (n ≥ 30, interval under 50 %) that were not wrong in sample. They were found by looking at the held-out days, so they are leads to test on the next live weeks, never candidates.

| bucket | in sample: hit (Wilson), n | by-day 95 % | held out: hit (Wilson), n | playbook bp vs opposite (Δ 95 %) | live: hit, n | verdict |
|---|---|---|---|---|---|---|
| sell: wall = call 3 | 47 % (41-52 %), n 300 | 38-57 % | 33 % (26-40 %), n 173 | -9.5 vs -14.9 (-10.7, -0.2) | 30 % (15-52 %), n 20 (thin) | **watch** |
| sell: rule = rejection, session = Asia 00-08 | 45 % (37-53 %), n 144 | 32-58 % | 31 % (23-41 %), n 103 | -12.9 vs -7.7 (-2.2, +12.8) | 49 % (34-64 %), n 41 | **watch** |
| buy: 5m SMA 200 slope = against | 44 % (34-55 %), n 82 | 28-65 % | 27 % (16-42 %), n 41 | -17.8 vs +3.9 (+9.1, +34.3) | 20 % (4-62 %), n 5 (thin) | **watch** |
| sell: session = Asia 00-08 | 53 % (48-58 %), n 452 | 42-65 % | 37 % (31-43 %), n 260 | -4.8 vs -14.4 (-13.5, -5.7) | 58 % (50-66 %), n 129 | **-** |
| sell: 1h swing (ours) = 1-3 widths | 60 % (56-64 %), n 604 | 52-67 % | 38 % (33-44 %), n 286 | -5.3 vs -16.2 (-13.6, -8.3) | 46 % (37-54 %), n 127 | **-** |
| sell: 30s SMA 200 crossings (30 min) = 3+ | 52 % (48-56 %), n 570 | 46-58 % | 39 % (34-45 %), n 334 | -6.4 vs -13.4 (-10.3, -3.8) | 39 % (29-49 %), n 93 | **-** |
| sell: day type = quiet | 47 % (42-53 %), n 270 | 41-55 % | 39 % (34-45 %), n 311 | -8.3 vs -9.1 (-4.4, +2.8) | - (-), n 0 (thin) | **watch** |
| sell: wall = call 1 | 54 % (50-58 %), n 553 | 45-64 % | 40 % (36-45 %), n 447 | -7.7 vs -12.9 (-8.1, -2.3) | 59 % (52-67 %), n 162 | **-** |
| sell: 30s SMA 200 slope = with | 58 % (54-61 %), n 752 | 52-64 % | 41 % (37-45 %), n 491 | -5.2 vs -15.9 (-13.6, -7.6) | 57 % (49-65 %), n 147 | **-** |
| sell: 1h SMA 20 = against | 49 % (46-53 %), n 758 | 42-56 % | 42 % (38-47 %), n 502 | -8.3 vs -14.4 (-8.7, -3.5) | 50 % (43-57 %), n 182 | **watch** |
| sell: day type = high | 79 % (72-85 %), n 136 | 73-88 % | 38 % (31-47 %), n 130 | -1.2 vs -20.5 (-25.3, -13.2) | 48 % (41-54 %), n 214 | **-** |
| sell: 5m SMA 200 crossings (30 min) = 0 | 54 % (52-57 %), n 1265 | 50-59 % | 44 % (40-47 %), n 809 | -5.8 vs -14.8 (-11.1, -6.8) | 50 % (43-57 %), n 222 | **-** |
| sell: 5m SMA 200 slope = against | 57 % (53-62 %), n 456 | 49-67 % | 42 % (37-47 %), n 378 | -4.7 vs -17.5 (-16.2, -9.6) | 48 % (40-56 %), n 149 | **-** |
| sell: flow gate = no-go | 54 % (51-57 %), n 1074 | 49-59 % | 44 % (40-47 %), n 732 | -6.3 vs -15.1 (-11.2, -6.3) | 49 % (42-56 %), n 175 | **-** |
| sell: entered = not | 55 % (52-57 %), n 1306 | 50-59 % | 44 % (41-47 %), n 826 | -6.2 vs -14.8 (-10.7, -6.5) | 48 % (42-54 %), n 295 | **-** |

### Month by month

The barrier is the range's width (20, 40 and 60 bp on quiet, normal and high days; the median is in the last column), while the market's 60-minute move grew from October to December: the share of "neither" falls as the volatility rises.

| month | decision | right | wrong | neither | hit rate (Wilson) | by-day 95 % | median 60-min move bp | barrier bp |
|---|---|---:|---:|---:|---|---|---:|---:|
| 2026-10 | look to buy | 87 | 114 | 378 | 43 % (37-50 %) | 28-56 % | 29 | 40 |
| 2026-10 | look to sell | 326 | 285 | 1257 | 53 % (49-57 %) | 47-60 % | 30 | 40 |
| 2026-11 | look to buy | 85 | 160 | 155 | 35 % (29-41 %) | 26-42 % | 40 | 40 |
| 2026-11 | look to sell | 563 | 519 | 563 | 52 % (49-55 %) | 46-57 % | 48 | 40 |
| 2026-12 | look to buy | 102 | 99 | 24 | 51 % (44-58 %) | 35-58 % | 63 | 40 |
| 2026-12 | look to sell | 401 | 437 | 122 | 48 % (44-51 %) | 41-54 % | 66 | 40 |

### Baselines

Random direction at the same times: buy 51 %, sell 50 % right (seeded coin). The closes with no decision, the base rate of an up move first:

| closes with no decision | n resolved | up first (Wilson 95 %) |
|---|---:|---|
| between ranges | 8174 | 49 % (48-50 %) |
| in a range | 68 | 43 % (32-54 %) |
| all | 8242 | 49 % (48-50 %) |

**The negative-gamma block** (closes at a put range in negative gamma, where the playbook refuses to buy): a buy there would have been right **47 %** (45-49 %, by day 42-52 %, n 1786); the block is right when this is under 50 %. Playbook outcome of that buy: -12.3 bp a slice, the sell -8.1 bp.

### The three horizons and the excursions

| decision | horizon | right | wrong | neither | hit rate (Wilson) | MFE bp (median) | MAE bp (median) |
|---|---:|---:|---:|---:|---|---:|---:|
| look to buy | 30 min | 181 | 229 | 800 | 44 % (39-49 %) | 12.9 | 15.8 |
| look to buy | 60 min | 274 | 373 | 557 | 42 % (39-46 %) | 18.7 | 23.3 |
| look to buy | 120 min | 395 | 514 | 315 | 43 % (40-47 %) | 26.6 | 33.7 |
| look to sell | 30 min | 863 | 822 | 2809 | 51 % (49-54 %) | 17.3 | 15.9 |
| look to sell | 60 min | 1290 | 1241 | 1942 | 51 % (49-53 %) | 24.7 | 22.7 |
| look to sell | 120 min | 1730 | 1622 | 1092 | 52 % (50-53 %) | 35.6 | 33.5 |

### The playbook outcome (one slice, the playbook's stop and first exit, net of fees)

Entered at the decision close (the bot enters later, on a 30 s stop), the levels fixed at the decision, 120 min at most; the taker fee on the entry, the stop and the time exit, X1 a resting limit (maker 0 %).

| decision, rule | n | X1 first | stop first | neither | net bp/slice (95 %) | opposite net bp | opposite - decided (95 %) |
|---|---:|---:|---:|---:|---|---:|---|
| buy, close inside | 511 | 170 | 246 | 95 | -9.2 (-12.3, -6.2) | -12.5 | -8.2, +1.8 |
| buy, continuation pullback | 239 | 36 | 147 | 56 | -17.5 (-22.1, -12.8) | -5.6 | +5.2, +24.5 |
| buy, rejection | 323 | 104 | 119 | 100 | -10.6 (-15.5, -5.7) | -12.2 | -11.2, +1.7 |
| buy, trend continuation | 129 | 22 | 71 | 36 | -18.8 (-25.6, -11.9) | -2.1 | +7.3, +31.1 |
| sell, close inside | 2781 | 800 | 1326 | 655 | -6.8 (-8.2, -5.4) | -15.4 | -10.8, -6.2 |
| sell, continuation pullback | 218 | 42 | 113 | 63 | -10.4 (-15.7, -5.1) | -7.0 | -5.1, +13.9 |
| sell, rejection | 1290 | 415 | 573 | 302 | -8.3 (-11.2, -5.5) | -11.0 | -4.6, +2.8 |
| sell, trend continuation | 151 | 41 | 78 | 32 | -9.0 (-15.8, -2.1) | -1.3 | -2.1, +30.7 |

### Every split, in sample and held out

One field at a time, each by direction, then rule x gamma, rule x 30 s SMA 200 side and rule x session. "with" means the level is on the decided side's trend side (a buy above it). The full list, with the live column, is in the JSON.

| bucket | in sample: hit (Wilson), n | by-day 95 % | held out: hit (Wilson), n | playbook bp vs opposite (Δ 95 %) | live: hit, n | verdict |
|---|---|---|---|---|---|---|
| buy: rule = close inside | 38 % (31-45 %), n 173 | 26-49 % | 52 % (41-63 %), n 73 | -10.6 vs -11.3 (-5.9, +4.4) | 31 % (17-50 %), n 26 (thin) | **watch** |
| buy: rule = continuation pullback | 28 % (19-39 %), n 76 | 7-52 % | 54 % (39-68 %), n 41 | -27.5 vs +3.2 (+23.0, +38.3) | 44 % (19-73 %), n 9 (thin) | **watch** |
| buy: rule = rejection | 47 % (39-55 %), n 140 | 35-58 % | 43 % (33-53 %), n 82 | -8.9 vs -12.6 (-10.0, +2.6) | 48 % (31-66 %), n 27 (thin) | **watch** |
| buy: rule = trend continuation | 39 % (26-53 %), n 44 | 22-55 % | 56 % (34-75 %), n 18 (thin) | -17.4 vs +0.2 (+5.2, +30.0) | 62 % (39-82 %), n 16 (thin) | **watch** |
| sell: rule = close inside | 56 % (53-59 %), n 917 | 51-61 % | 46 % (42-50 %), n 546 | -4.7 vs -16.3 (-14.0, -9.3) | 49 % (42-56 %), n 174 | **-** |
| sell: rule = continuation pullback | 54 % (43-65 %), n 70 | 39-72 % | 12 % (3-36 %), n 16 (thin) | -9.0 vs -10.9 (-11.3, +7.5) | 62 % (31-86 %), n 8 (thin) | **-** |
| sell: rule = rejection | 52 % (47-56 %), n 475 | 46-57 % | 46 % (41-50 %), n 412 | -8.8 vs -10.9 (-6.4, +2.1) | 46 % (37-55 %), n 105 | **-** |
| sell: rule = trend continuation | 51 % (39-62 %), n 67 | 37-64 % | 61 % (42-76 %), n 28 (thin) | -13.0 vs -14.2 (-14.0, +11.6) | 50 % (22-78 %), n 8 (thin) | **-** |
| buy: wall = put 1 | 36 % (29-44 %), n 145 | 22-51 % | 51 % (36-66 %), n 39 | -5.7 vs -8.2 (-8.8, +3.6) | 34 % (22-49 %), n 41 | **watch** |
| buy: wall = put 2 | 46 % (36-56 %), n 96 | 28-64 % | 53 % (41-64 %), n 68 | -14.6 vs -14.1 (-5.8, +6.7) | 43 % (16-75 %), n 7 (thin) | **watch** |
| buy: wall = put 3 | 48 % (38-59 %), n 83 | 23-66 % | 36 % (24-49 %), n 53 | -14.1 vs -11.3 (-4.9, +10.6) | 80 % (38-96 %), n 5 (thin) | **watch** |
| sell: wall = call 1 | 54 % (50-58 %), n 553 | 45-64 % | 40 % (36-45 %), n 447 | -7.7 vs -12.9 (-8.1, -2.3) | 59 % (52-67 %), n 162 | **-** |
| sell: wall = call 2 | 60 % (56-64 %), n 544 | 53-68 % | 59 % (54-64 %), n 339 | -0.7 vs -17.8 (-20.6, -13.7) | 32 % (24-42 %), n 97 | **-** |
| sell: wall = call 3 | 47 % (41-52 %), n 300 | 38-57 % | 33 % (26-40 %), n 173 | -9.5 vs -14.9 (-10.7, -0.2) | 30 % (15-52 %), n 20 (thin) | **watch** |
| sell: wall = put 1 | 41 % (26-57 %), n 37 | 18-63 % | 27 % (11-52 %), n 15 (thin) | -14.9 vs -7.7 (-5.2, +19.5) | - | **watch** |
| buy: gamma = negative | 42 % (29-56 %), n 50 | 20-72 % | 45 % (26-66 %), n 20 (thin) | -25.2 vs +7.8 (+21.7, +44.4) | 57 % (33-79 %), n 14 (thin) | **watch** |
| buy: gamma = positive | 39 % (34-44 %), n 383 | 29-47 % | 49 % (43-56 %), n 194 | -12.1 vs -10.2 (-1.8, +5.6) | 42 % (31-54 %), n 64 | **watch** |
| sell: gamma = negative | 57 % (54-60 %), n 843 | 52-62 % | 48 % (43-52 %), n 469 | -3.9 vs -16.1 (-15.1, -9.3) | 40 % (30-51 %), n 78 | **-** |
| sell: gamma = positive | 51 % (48-55 %), n 686 | 43-60 % | 44 % (40-48 %), n 533 | -8.5 vs -13.1 (-7.4, -1.8) | 51 % (45-58 %), n 217 | **-** |
| buy: day type = high | 22 % (9-45 %), n 18 (thin) | 0-46 % | 62 % (46-75 %), n 39 | -24.2 vs -3.2 (+4.1, +37.9) | 51 % (36-66 %), n 41 | **watch** |
| buy: day type = normal | 41 % (35-47 %), n 274 | 29-51 % | 41 % (31-51 %), n 86 | -14.0 vs -7.6 (+1.4, +11.2) | 38 % (24-54 %), n 37 | **watch** |
| buy: day type = quiet | 38 % (30-46 %), n 141 | 24-48 % | 52 % (41-62 %), n 89 | -10.5 vs -10.7 (-4.1, +3.7) | - | **watch** |
| sell: day type = high | 79 % (72-85 %), n 136 | 73-88 % | 38 % (31-47 %), n 130 | -1.2 vs -20.5 (-25.3, -13.2) | 48 % (41-54 %), n 214 | **-** |
| sell: day type = normal | 53 % (50-56 %), n 1123 | 48-57 % | 51 % (47-55 %), n 561 | -6.5 vs -14.8 (-10.7, -5.8) | 49 % (39-60 %), n 81 | **-** |
| sell: day type = quiet | 47 % (42-53 %), n 270 | 41-55 % | 39 % (34-45 %), n 311 | -8.3 vs -9.1 (-4.4, +2.8) | - (-), n 0 (thin) | **watch** |
| buy: session = Asia 00-08 | 38 % (27-50 %), n 66 | 17-65 % | 47 % (36-59 %), n 74 | -19.7 vs -4.6 (+5.7, +24.5) | 44 % (28-61 %), n 32 | **watch** |
| buy: session = Europe 08-13 | 31 % (21-42 %), n 75 | 16-47 % | 46 % (29-65 %), n 26 (thin) | -19.8 vs -5.1 (+7.1, +22.2) | 71 % (36-92 %), n 7 (thin) | **watch** |
| buy: session = US 13-21 | 45 % (38-52 %), n 209 | 29-57 % | 52 % (42-63 %), n 80 | -10.0 vs -13.4 (-8.2, +1.4) | 43 % (26-63 %), n 23 (thin) | **watch** |
| buy: session = late US 21-24 | 33 % (23-43 %), n 83 | 17-48 % | 47 % (31-63 %), n 34 | -13.0 vs -0.3 (+3.5, +21.8) | 38 % (18-61 %), n 16 (thin) | **watch** |
| sell: session = Asia 00-08 | 53 % (48-58 %), n 452 | 42-65 % | 37 % (31-43 %), n 260 | -4.8 vs -14.4 (-13.5, -5.7) | 58 % (50-66 %), n 129 | **-** |
| sell: session = Europe 08-13 | 53 % (47-59 %), n 240 | 43-63 % | 43 % (35-51 %), n 148 | -2.1 vs -18.0 (-20.7, -11.2) | 38 % (23-56 %), n 29 (thin) | **-** |
| sell: session = US 13-21 | 55 % (51-59 %), n 625 | 47-62 % | 48 % (43-53 %), n 412 | -11.2 vs -14.1 (-6.1, +0.2) | 37 % (27-48 %), n 79 | **-** |
| sell: session = late US 21-24 | 58 % (52-65 %), n 212 | 44-70 % | 55 % (48-62 %), n 182 | +1.1 vs -13.0 (-19.2, -9.0) | 47 % (34-59 %), n 58 | **-** |
| buy: 15m swing (ours) = 1-3 widths | 30 % (25-36 %), n 241 | 21-40 % | 53 % (42-64 %), n 73 | -17.7 vs -6.2 (+6.7, +16.5) | 34 % (22-48 %), n 47 | **watch** |
| buy: 15m swing (ours) = > 3 widths | 53 % (42-63 %), n 87 | 40-70 % | 46 % (37-55 %), n 112 | -16.3 vs -11.2 (-7.7, +17.9) | 57 % (25-84 %), n 7 (thin) | **-** |
| buy: 15m swing (ours) = within 1 width | 48 % (38-57 %), n 105 | 30-64 % | 52 % (34-69 %), n 29 (thin) | -6.2 vs -10.6 (-9.6, +0.9) | 59 % (39-77 %), n 22 (thin) | **watch** |
| sell: 15m swing (ours) = 1-3 widths | 58 % (54-61 %), n 640 | 51-64 % | 45 % (40-49 %), n 481 | -2.1 vs -17.2 (-18.4, -11.8) | 45 % (36-54 %), n 120 | **-** |
| sell: 15m swing (ours) = > 3 widths | 52 % (46-58 %), n 277 | 45-61 % | 44 % (39-50 %), n 306 | -11.8 vs -12.7 (-9.1, +7.3) | 58 % (46-70 %), n 60 | **-** |
| sell: 15m swing (ours) = within 1 width | 52 % (48-56 %), n 612 | 45-60 % | 50 % (43-56 %), n 215 | -8.4 vs -13.0 (-7.2, -2.1) | 46 % (37-55 %), n 115 | **-** |
| buy: 15m SMA 20 = against | 36 % (26-46 %), n 87 | 17-55 % | 40 % (28-55 %), n 47 | -12.0 vs -9.6 (-5.2, +10.0) | 18 % (7-39 %), n 22 (thin) | **watch** |
| buy: 15m SMA 20 = with | 40 % (35-45 %), n 346 | 30-49 % | 51 % (44-59 %), n 167 | -13.9 vs -7.9 (+2.0, +10.0) | 54 % (41-66 %), n 54 | **watch** |
| sell: 15m SMA 20 = against | 54 % (50-57 %), n 718 | 47-60 % | 46 % (41-51 %), n 424 | -6.7 vs -14.7 (-10.8, -5.0) | 45 % (37-53 %), n 136 | **-** |
| sell: 15m SMA 20 = with | 55 % (52-59 %), n 811 | 50-61 % | 45 % (41-49 %), n 578 | -5.5 vs -14.7 (-12.0, -6.4) | 51 % (43-59 %), n 159 | **-** |
| buy: 1h swing (ours) = 1-3 widths | 40 % (32-48 %), n 156 | 22-58 % | 47 % (30-64 %), n 30 | -14.8 vs -6.3 (+3.2, +13.9) | 49 % (33-64 %), n 37 | **watch** |
| buy: 1h swing (ours) = > 3 widths | 39 % (33-45 %), n 234 | 29-48 % | 49 % (42-57 %), n 163 | -12.9 vs -9.7 (-2.2, +8.6) | 40 % (23-59 %), n 25 (thin) | **watch** |
| buy: 1h swing (ours) = within 1 width | 37 % (24-52 %), n 43 | 20-56 % | 52 % (32-72 %), n 21 (thin) | -12.1 vs -9.0 (-6.1, +12.3) | 50 % (22-78 %), n 8 (thin) | **watch** |
| sell: 1h swing (ours) = 1-3 widths | 60 % (56-64 %), n 604 | 52-67 % | 38 % (33-44 %), n 286 | -5.3 vs -16.2 (-13.6, -8.3) | 46 % (37-54 %), n 127 | **-** |
| sell: 1h swing (ours) = > 3 widths | 50 % (46-53 %), n 649 | 43-56 % | 48 % (44-52 %), n 650 | -8.6 vs -11.4 (-7.3, +1.7) | 56 % (47-64 %), n 138 | **watch** |
| sell: 1h swing (ours) = within 1 width | 54 % (48-60 %), n 276 | 44-66 % | 56 % (44-67 %), n 66 | -4.5 vs -15.8 (-15.0, -7.4) | 23 % (12-41 %), n 30 | **-** |
| buy: 1h SMA 20 = against | 46 % (38-55 %), n 127 | 33-65 % | 35 % (23-48 %), n 52 | -17.4 vs -1.6 (+7.8, +23.7) | 29 % (8-64 %), n 7 (thin) | **watch** |
| buy: 1h SMA 20 = with | 36 % (31-41 %), n 306 | 27-44 % | 54 % (46-61 %), n 162 | -12.3 vs -10.6 (-2.2, +5.5) | 54 % (41-66 %), n 56 | **watch** |
| sell: 1h SMA 20 = against | 49 % (46-53 %), n 758 | 42-56 % | 42 % (38-47 %), n 502 | -8.3 vs -14.4 (-8.7, -3.5) | 50 % (43-57 %), n 182 | **watch** |
| sell: 1h SMA 20 = with | 59 % (56-63 %), n 771 | 54-66 % | 49 % (44-53 %), n 500 | -3.8 vs -15.0 (-14.4, -8.2) | 40 % (30-50 %), n 86 | **-** |
| buy: 30s SMA 200 side = against | 40 % (31-49 %), n 111 | 24-54 % | 42 % (30-55 %), n 57 | -7.6 vs -14.0 (-12.8, +0.0) | 38 % (21-59 %), n 21 (thin) | **watch** |
| buy: 30s SMA 200 side = with | 39 % (34-44 %), n 322 | 29-49 % | 52 % (44-59 %), n 157 | -15.8 vs -6.1 (+5.6, +13.9) | 46 % (34-59 %), n 56 | **watch** |
| sell: 30s SMA 200 side = against | 52 % (48-56 %), n 640 | 45-60 % | 45 % (41-50 %), n 421 | -7.4 vs -14.5 (-10.2, -4.1) | 47 % (39-56 %), n 116 | **-** |
| sell: 30s SMA 200 side = with | 56 % (53-59 %), n 889 | 52-61 % | 46 % (42-50 %), n 581 | -5.1 vs -14.9 (-12.5, -7.1) | 49 % (41-56 %), n 179 | **-** |
| buy: 30s SMA 200 slope = against | 48 % (37-59 %), n 79 | 29-68 % | 46 % (33-59 %), n 52 | -7.7 vs -13.9 (-14.0, +1.5) | 17 % (7-37 %), n 23 (thin) | **watch** |
| buy: 30s SMA 200 slope = flat (< 2 bp) | 52 % (39-65 %), n 52 | 29-66 % | 77 % (50-92 %), n 13 (thin) | -0.9 vs -12.2 (-19.2, -3.3) | 86 % (49-97 %), n 7 (thin) | **-** |
| buy: 30s SMA 200 slope = with | 34 % (29-40 %), n 302 | 25-44 % | 48 % (40-56 %), n 149 | -17.8 vs -5.8 (+7.6, +16.4) | 50 % (36-64 %), n 46 | **watch** |
| sell: 30s SMA 200 slope = against | 52 % (48-56 %), n 574 | 43-61 % | 51 % (46-56 %), n 397 | -7.1 vs -14.2 (-10.5, -3.8) | 39 % (30-48 %), n 108 | **-** |
| sell: 30s SMA 200 slope = flat (< 2 bp) | 49 % (42-56 %), n 203 | 40-58 % | 46 % (38-56 %), n 114 | -6.5 vs -12.3 (-10.3, -1.4) | 40 % (26-55 %), n 40 | **watch** |
| sell: 30s SMA 200 slope = with | 58 % (54-61 %), n 752 | 52-64 % | 41 % (37-45 %), n 491 | -5.2 vs -15.9 (-13.6, -7.6) | 57 % (49-65 %), n 147 | **-** |
| buy: 30s SMA 200 crossings (30 min) = 0 | 37 % (31-44 %), n 223 | 27-48 % | 42 % (33-51 %), n 108 | -17.4 vs -8.3 (+4.0, +14.3) | 55 % (40-70 %), n 38 | **watch** |
| buy: 30s SMA 200 crossings (30 min) = 1-2 | 42 % (33-52 %), n 104 | 26-59 % | 48 % (33-65 %), n 33 | -10.6 vs -10.2 (-6.2, +7.0) | 44 % (19-73 %), n 9 (thin) | **watch** |
| buy: 30s SMA 200 crossings (30 min) = 3+ | 40 % (31-49 %), n 106 | 24-51 % | 60 % (49-71 %), n 73 | -9.3 vs -6.6 (-4.3, +9.7) | 28 % (15-46 %), n 29 (thin) | **watch** |
| sell: 30s SMA 200 crossings (30 min) = 0 | 58 % (54-61 %), n 651 | 51-65 % | 49 % (45-54 %), n 415 | -5.0 vs -15.2 (-13.5, -6.9) | 50 % (42-58 %), n 147 | **-** |
| sell: 30s SMA 200 crossings (30 min) = 1-2 | 53 % (47-58 %), n 308 | 44-61 % | 48 % (42-54 %), n 253 | -7.6 vs -15.9 (-12.3, -4.2) | 58 % (45-70 %), n 55 | **-** |
| sell: 30s SMA 200 crossings (30 min) = 3+ | 52 % (48-56 %), n 570 | 46-58 % | 39 % (34-45 %), n 334 | -6.4 vs -13.4 (-10.3, -3.8) | 39 % (29-49 %), n 93 | **-** |
| buy: 5m SMA 200 side = against | 44 % (35-53 %), n 108 | 30-58 % | 35 % (23-48 %), n 55 | -17.8 vs -2.9 (+7.2, +22.6) | 20 % (6-51 %), n 10 (thin) | **watch** |
| buy: 5m SMA 200 side = with | 38 % (32-43 %), n 325 | 28-47 % | 54 % (46-62 %), n 159 | -12.2 vs -10.0 (-1.7, +6.2) | 57 % (43-69 %), n 53 | **watch** |
| sell: 5m SMA 200 side = against | 50 % (46-53 %), n 765 | 42-57 % | 43 % (39-48 %), n 492 | -8.0 vs -14.2 (-8.9, -3.6) | 51 % (44-58 %), n 182 | **watch** |
| sell: 5m SMA 200 side = with | 59 % (56-63 %), n 764 | 53-66 % | 48 % (44-52 %), n 510 | -4.1 vs -15.2 (-14.2, -8.0) | 37 % (28-48 %), n 86 | **-** |
| buy: 5m SMA 200 slope = against | 44 % (34-55 %), n 82 | 28-65 % | 27 % (16-42 %), n 41 | -17.8 vs +3.9 (+9.1, +34.3) | 20 % (4-62 %), n 5 (thin) | **watch** |
| buy: 5m SMA 200 slope = flat (< 2 bp) | 47 % (40-54 %), n 184 | 32-58 % | 59 % (43-73 %), n 39 | -14.6 vs -9.3 (+0.9, +9.8) | 61 % (42-76 %), n 28 (thin) | **watch** |
| buy: 5m SMA 200 slope = with | 28 % (22-35 %), n 167 | 17-39 % | 53 % (45-61 %), n 134 | -10.7 vs -11.4 (-6.4, +5.1) | 47 % (30-64 %), n 30 | **watch** |
| sell: 5m SMA 200 slope = against | 57 % (53-62 %), n 456 | 49-67 % | 42 % (37-47 %), n 378 | -4.7 vs -17.5 (-16.2, -9.6) | 48 % (40-56 %), n 149 | **-** |
| sell: 5m SMA 200 slope = flat (< 2 bp) | 49 % (45-53 %), n 576 | 41-58 % | 42 % (36-49 %), n 236 | -8.9 vs -12.5 (-6.4, -0.7) | 42 % (31-54 %), n 71 | **watch** |
| sell: 5m SMA 200 slope = with | 58 % (53-62 %), n 497 | 51-67 % | 51 % (46-56 %), n 388 | -3.3 vs -15.0 (-16.1, -7.1) | 50 % (36-64 %), n 48 | **-** |
| buy: 5m SMA 200 crossings (30 min) = 0 | 37 % (32-42 %), n 351 | 29-46 % | 51 % (44-58 %), n 185 | -13.5 vs -9.1 (+0.6, +8.1) | 50 % (37-63 %), n 52 | **watch** |
| buy: 5m SMA 200 crossings (30 min) = 1-2 | 44 % (33-55 %), n 73 | 24-65 % | 40 % (23-59 %), n 25 (thin) | -13.3 vs -4.8 (-2.2, +19.1) | 55 % (28-79 %), n 11 (thin) | **watch** |
| sell: 5m SMA 200 crossings (30 min) = 0 | 54 % (52-57 %), n 1265 | 50-59 % | 44 % (40-47 %), n 809 | -5.8 vs -14.8 (-11.1, -6.8) | 50 % (43-57 %), n 222 | **-** |
| sell: 5m SMA 200 crossings (30 min) = 1-2 | 55 % (49-62 %), n 224 | 44-68 % | 56 % (49-64 %), n 165 | -8.0 vs -13.6 (-11.7, +0.6) | 32 % (20-48 %), n 40 | **-** |
| sell: 5m SMA 200 crossings (30 min) = 3+ | 50 % (35-65 %), n 40 | 30-83 % | 39 % (24-58 %), n 28 (thin) | -4.1 vs -17.1 (-28.9, +2.8) | 17 % (3-56 %), n 6 (thin) | **-** |
| buy: EMA 9 vs SMA 20 = against | 42 % (34-52 %), n 111 | 25-57 % | 43 % (30-56 %), n 54 | -6.0 vs -13.5 (-14.5, -0.5) | 35 % (19-54 %), n 26 (thin) | **watch** |
| buy: EMA 9 vs SMA 20 = with | 38 % (33-43 %), n 322 | 29-48 % | 51 % (44-59 %), n 160 | -16.1 vs -6.5 (+5.6, +13.7) | 50 % (37-63 %), n 52 | **watch** |
| sell: EMA 9 vs SMA 20 = against | 50 % (46-54 %), n 625 | 42-59 % | 48 % (44-53 %), n 440 | -7.7 vs -14.7 (-10.1, -3.9) | 49 % (40-58 %), n 118 | **-** |
| sell: EMA 9 vs SMA 20 = with | 57 % (54-60 %), n 904 | 53-62 % | 44 % (40-48 %), n 562 | -4.9 vs -14.7 (-12.4, -7.1) | 47 % (40-55 %), n 177 | **-** |
| buy: RSI 14 (5m) = 30-50 | 44 % (34-55 %), n 84 | 26-61 % | 39 % (25-55 %), n 36 | -5.6 vs -12.5 (-14.6, +0.8) | 44 % (23-67 %), n 16 (thin) | **watch** |
| buy: RSI 14 (5m) = 50-70 | 40 % (35-46 %), n 311 | 30-50 % | 54 % (47-62 %), n 156 | -14.1 vs -6.3 (+3.6, +12.1) | 46 % (34-59 %), n 54 | **watch** |
| sell: RSI 14 (5m) = 30-50 | 57 % (54-61 %), n 764 | 52-62 % | 45 % (41-49 %), n 531 | -5.1 vs -14.5 (-12.2, -6.5) | 49 % (41-57 %), n 149 | **-** |
| sell: RSI 14 (5m) = 50-70 | 51 % (47-55 %), n 633 | 44-59 % | 46 % (41-51 %), n 381 | -8.0 vs -14.7 (-9.8, -3.8) | 52 % (43-61 %), n 117 | **-** |
| sell: RSI 14 (5m) = < 30 | 52 % (42-62 %), n 88 | 33-67 % | 45 % (33-58 %), n 55 | -0.0 vs -18.2 (-30.7, -5.6) | 36 % (16-61 %), n 14 (thin) | **-** |
| sell: RSI 14 (5m) = ≥ 70 | 61 % (47-74 %), n 44 | 39-81 % | 51 % (36-67 %), n 35 | -2.4 vs -14.0 (-26.5, +3.3) | 20 % (7-45 %), n 15 (thin) | **-** |
| buy: flow gate = go | 41 % (34-49 %), n 160 | 31-50 % | 45 % (35-56 %), n 80 | -10.4 vs -9.3 (-4.7, +6.9) | 49 % (36-62 %), n 51 | **watch** |
| buy: flow gate = no-go | 38 % (32-44 %), n 273 | 28-47 % | 51 % (43-60 %), n 134 | -15.6 vs -7.5 (+3.4, +12.7) | 37 % (22-56 %), n 27 (thin) | **watch** |
| sell: flow gate = go | 56 % (51-60 %), n 455 | 50-61 % | 50 % (44-56 %), n 270 | -5.5 vs -14.0 (-12.1, -4.9) | 47 % (38-56 %), n 120 | **-** |
| sell: flow gate = no-go | 54 % (51-57 %), n 1074 | 49-59 % | 44 % (40-47 %), n 732 | -6.3 vs -15.1 (-11.2, -6.3) | 49 % (42-56 %), n 175 | **-** |
| buy: entered = entered | 37 % (25-51 %), n 46 | 25-48 % | 53 % (37-68 %), n 36 | -15.4 vs -6.8 (-1.9, +18.9) | - | **watch** |
| buy: entered = not | 39 % (35-44 %), n 387 | 31-47 % | 48 % (41-56 %), n 178 | -13.3 vs -8.4 (+1.1, +8.7) | 45 % (34-56 %), n 78 | **watch** |
| sell: entered = entered | 54 % (47-60 %), n 223 | 47-61 % | 53 % (45-60 %), n 176 | -5.3 vs -14.1 (-15.6, -2.2) | - | **-** |
| sell: entered = not | 55 % (52-57 %), n 1306 | 50-59 % | 44 % (41-47 %), n 826 | -6.2 vs -14.8 (-10.7, -6.5) | 48 % (42-54 %), n 295 | **-** |
| buy: rule = close inside, gamma = positive | 38 % (31-45 %), n 173 | 26-49 % | 52 % (41-63 %), n 73 | -10.6 vs -11.3 (-5.9, +4.4) | 31 % (17-50 %), n 26 (thin) | **watch** |
| buy: rule = continuation pullback, gamma = negative | 35 % (21-52 %), n 34 | 9-74 % | 33 % (15-58 %), n 15 (thin) | -27.8 vs +6.7 (+22.4, +46.5) | 57 % (25-84 %), n 7 (thin) | **watch** |
| buy: rule = continuation pullback, gamma = positive | 21 % (12-36 %), n 42 | 0-49 % | 65 % (46-81 %), n 26 (thin) | -27.2 vs -0.5 (+17.5, +36.0) | 0 % (0-66 %), n 2 (thin) | **watch** |
| buy: rule = rejection, gamma = positive | 47 % (39-55 %), n 140 | 35-58 % | 43 % (33-53 %), n 82 | -8.9 vs -12.6 (-10.0, +2.6) | 48 % (31-66 %), n 27 (thin) | **watch** |
| sell: rule = close inside, gamma = negative | 61 % (57-66 %), n 470 | 55-68 % | 50 % (44-57 %), n 250 | -0.6 vs -18.6 (-21.5, -14.5) | 44 % (31-58 %), n 48 | **-** |
| sell: rule = close inside, gamma = positive | 51 % (46-55 %), n 447 | 42-60 % | 42 % (36-48 %), n 296 | -8.6 vs -14.0 (-8.6, -2.2) | 51 % (42-59 %), n 126 | **-** |
| sell: rule = continuation pullback, gamma = negative | 61 % (47-74 %), n 49 | 41-78 % | 13 % (4-38 %), n 15 (thin) | -8.6 vs -11.8 (-14.2, +7.7) | 60 % (23-88 %), n 5 (thin) | **-** |
| sell: rule = rejection, gamma = negative | 49 % (43-55 %), n 263 | 42-56 % | 46 % (39-53 %), n 179 | -9.5 vs -11.0 (-7.6, +4.5) | 27 % (13-48 %), n 22 (thin) | **watch** |
| sell: rule = rejection, gamma = positive | 55 % (48-61 %), n 212 | 43-66 % | 45 % (39-52 %), n 233 | -8.0 vs -10.8 (-8.8, +3.2) | 51 % (40-61 %), n 83 | **-** |
| sell: rule = trend continuation, gamma = negative | 52 % (40-64 %), n 61 | 38-67 % | 56 % (37-73 %), n 25 (thin) | -12.5 vs -14.2 (-15.4, +12.0) | 33 % (6-79 %), n 3 (thin) | **-** |
| buy: rule = close inside, 30s SMA 200 side = against | 47 % (35-59 %), n 60 | 25-67 % | 35 % (19-54 %), n 26 (thin) | -5.9 vs -14.5 (-17.3, +0.0) | 45 % (21-72 %), n 11 (thin) | **watch** |
| buy: rule = close inside, 30s SMA 200 side = with | 33 % (25-42 %), n 113 | 19-49 % | 62 % (47-74 %), n 47 | -13.2 vs -9.6 (-2.8, +10.0) | 20 % (7-45 %), n 15 (thin) | **watch** |
| buy: rule = continuation pullback, 30s SMA 200 side = with | 32 % (22-44 %), n 63 | 11-61 % | 47 % (30-64 %), n 30 | -28.4 vs +5.6 (+25.0, +43.0) | 43 % (16-75 %), n 7 (thin) | **watch** |
| buy: rule = rejection, 30s SMA 200 side = against | 39 % (26-55 %), n 38 | 18-60 % | 35 % (18-57 %), n 20 (thin) | -4.6 vs -15.5 (-21.5, -0.3) | 25 % (7-59 %), n 8 (thin) | **watch** |
| buy: rule = rejection, 30s SMA 200 side = with | 50 % (40-60 %), n 102 | 34-64 % | 45 % (33-57 %), n 62 | -10.4 vs -11.7 (-8.8, +6.3) | 56 % (34-75 %), n 18 (thin) | **-** |
| buy: rule = trend continuation, 30s SMA 200 side = with | 39 % (26-53 %), n 44 | 22-55 % | 56 % (34-75 %), n 18 (thin) | -17.4 vs +0.2 (+5.2, +30.0) | 62 % (39-82 %), n 16 (thin) | **watch** |
| sell: rule = close inside, 30s SMA 200 side = against | 51 % (46-56 %), n 434 | 42-60 % | 42 % (36-48 %), n 258 | -7.0 vs -15.6 (-12.0, -5.1) | 46 % (35-57 %), n 79 | **-** |
| sell: rule = close inside, 30s SMA 200 side = with | 61 % (57-65 %), n 483 | 55-67 % | 49 % (44-55 %), n 288 | -2.5 vs -16.9 (-17.7, -11.2) | 52 % (42-61 %), n 95 | **-** |
| sell: rule = continuation pullback, 30s SMA 200 side = with | 49 % (36-62 %), n 53 | 31-68 % | 8 % (1-33 %), n 13 (thin) | -8.2 vs -11.7 (-14.8, +7.7) | 62 % (31-86 %), n 8 (thin) | **watch** |
| sell: rule = rejection, 30s SMA 200 side = against | 54 % (47-61 %), n 189 | 41-65 % | 51 % (44-59 %), n 160 | -8.0 vs -11.4 (-10.2, +3.4) | 51 % (36-67 %), n 37 | **-** |
| sell: rule = rejection, 30s SMA 200 side = with | 50 % (44-56 %), n 286 | 44-57 % | 42 % (36-48 %), n 252 | -9.3 vs -10.6 (-6.8, +4.2) | 43 % (32-54 %), n 68 | **-** |
| sell: rule = trend continuation, 30s SMA 200 side = with | 51 % (39-62 %), n 67 | 37-64 % | 61 % (42-76 %), n 28 (thin) | -13.0 vs -14.2 (-14.0, +11.6) | 50 % (22-78 %), n 8 (thin) | **-** |
| buy: rule = close inside, session = US 13-21 | 47 % (38-57 %), n 102 | 31-64 % | 52 % (34-69 %), n 27 (thin) | -5.9 vs -15.8 (-16.4, -3.5) | 38 % (14-69 %), n 8 (thin) | **watch** |
| buy: rule = rejection, session = US 13-21 | 53 % (41-65 %), n 66 | 35-66 % | 43 % (29-59 %), n 37 | -7.4 vs -14.5 (-16.5, +2.4) | 36 % (15-65 %), n 11 (thin) | **-** |
| sell: rule = close inside, session = Asia 00-08 | 57 % (51-62 %), n 277 | 42-71 % | 40 % (33-48 %), n 147 | -1.2 vs -17.2 (-20.7, -11.3) | 62 % (52-72 %), n 87 | **-** |
| sell: rule = close inside, session = Europe 08-13 | 51 % (43-59 %), n 147 | 37-67 % | 37 % (27-48 %), n 84 | -3.2 vs -19.7 (-22.3, -10.6) | 47 % (25-70 %), n 15 (thin) | **-** |
| sell: rule = close inside, session = US 13-21 | 57 % (52-62 %), n 360 | 47-67 % | 49 % (42-56 %), n 200 | -10.7 vs -15.5 (-8.5, -1.3) | 28 % (17-44 %), n 39 | **-** |
| sell: rule = close inside, session = late US 21-24 | 59 % (51-67 %), n 133 | 44-73 % | 54 % (45-63 %), n 115 | +4.0 vs -13.0 (-23.1, -10.8) | 39 % (25-56 %), n 33 | **-** |
| sell: rule = continuation pullback, session = US 13-21 | 50 % (34-66 %), n 32 | 29-75 % | 9 % (2-38 %), n 11 (thin) | -13.0 vs -9.1 (-11.7, +19.5) | 60 % (23-88 %), n 5 (thin) | **-** |
| sell: rule = rejection, session = Asia 00-08 | 45 % (37-53 %), n 144 | 32-58 % | 31 % (23-41 %), n 103 | -12.9 vs -7.7 (-2.2, +12.8) | 49 % (34-64 %), n 41 | **watch** |
| sell: rule = rejection, session = Europe 08-13 | 58 % (46-69 %), n 66 | 42-72 % | 51 % (38-64 %), n 55 | +3.1 vs -16.5 (-28.9, -10.3) | 33 % (14-61 %), n 12 (thin) | **-** |
| sell: rule = rejection, session = US 13-21 | 50 % (44-57 %), n 206 | 40-62 % | 48 % (41-55 %), n 188 | -11.7 vs -10.7 (-6.2, +8.3) | 43 % (27-61 %), n 30 | **-** |
| sell: rule = rejection, session = late US 21-24 | 64 % (52-75 %), n 59 | 46-82 % | 58 % (46-69 %), n 66 | -5.4 vs -12.4 (-16.9, +3.1) | 50 % (31-69 %), n 22 (thin) | **-** |

### What would make this wrong

- **The barrier is not the trade.** One range width either way, from the close, is a pure direction test; the bot enters later on a 30 s stop and exits on its ladder. A rule can be right on direction and still lose on its stop (see the playbook outcome).
- **Clustered decisions.** A close inside a range repeats every 5 minutes; Wilson assumes independence and is too narrow. The by-day interval and the episodes are the check.
- **The walls are rebuilt**, repriced at each 5-minute close from hourly chains; the live walls are per minute. The live rows are the check, but they are few days, one market regime (a bear market, the owner's view of 2026).
- **Many buckets.** See the count above; a candidate must hold in the held-out days.
- **One-slice playbook model:** the stop and the first exit are fixed at the decision, the bot re-reads them every 5 minutes.

### The rows (for the entry study)

Parquet, schema version 1, one row per 5-minute close studied, in the study's cache (`rows-backtest-2026-10-07-2026-12-19.parquet`, `rows-live.parquet`). Join on `time` and `direction`. Key columns:

- `source`: backtest or live
- `kind`: decision, blocked (no buy, negative gamma), none (no decision)
- `time`: the 5-minute close, ISO UTC (join key with `direction`)
- `direction`: buy / sell (None for kind none)
- `rule`: close inside, rejection, trend continuation, continuation pullback
- `hit_60`: the primary outcome in the decided direction: right, wrong, neither, both
- `first_60`: the raw barrier: up, down, both, neither (None: missing data)
- `width`: the barrier, USD (the range's high - low)
- `stop / x1`: the playbook's initial stop and first exit at the decision
- `pb / pb_bp`: the playbook outcome (x1, stop, neither) and its net bp
- every column: `source`, `kind`, `time`, `day`, `oos`, `direction`, `rule`, `reason`, `episode_start`, `wall_side`, `rank`, `regime`, `day_type`, `session`, `where`, `close`, `range_low`, `range_high`, `width`, `opened`, `entered`, `flow_go`, `ema9`, `sma20`, `rsi14`, `d15_swing_high_bp`, `d15_swing_low_bp`, `d15_sma20_bp`, `d1h_swing_high_bp`, `d1h_swing_low_bp`, `d1h_sma20_bp`, `sma200_30s`, `sma200_30s_slope_bp`, `sma200_30s_cross`, `sma200_5m`, `sma200_5m_slope_bp`, `sma200_5m_cross`, `first_30`, `first_60`, `first_120`, `up_30_bp`, `down_30_bp`, `up_60_bp`, `down_60_bp`, `up_120_bp`, `down_120_bp`, `hit_30`, `hit_60`, `hit_120`, `stop`, `x1`, `pb`, `pb_bp`, `stop_opp`, `x1_opp`, `pb_opp`, `pb_opp_bp`, `schema`
<!-- direction:end -->
