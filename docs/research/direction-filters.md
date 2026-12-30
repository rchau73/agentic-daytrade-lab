# What tells the direction? (study 3, the owner and the PM, 2026-12-30)

**Research only, no rule change (tier: none).** Every change this page suggests is tier 2: the owner decides it. Nothing in `trading/` changed.

Study 1 (`direction.md`) found look to buy and look to sell right about as often as a coin (buys 42 %, sells 51 %, random 50 %), with the direction following the month's trend. This study tests what could tell the direction better. It uses **study 1's rows and study 1's outcome**: one range width our way before one against, within 60 minutes of the decision's close, on 30 s bars. The held-out days start at 2026-11-26, and the intervals are bootstrapped by day.

**Pre-registered.** Every filter, threshold method, variant and the candidate rule were committed before any held-out figure was read. They are in the module docstring of `src/agentic_daytrade_lab/research/direction_filters.py`: commits b081cb7, e69b3a5 (the Wyckoff D/E box, revised on a synthetic day before the first run) and e284a39 (insight 7, added later the same day).

## The verdict for the owner

**No filter is a candidate to change.** For each insight below, a filter would need to beat the plain rule in the held-out days, with the by-day interval of the difference above 0, and beat it in sample too, with n ≥ 30. None did. **235 comparisons** were made, so about 11 would look "significant" by chance alone. The plain rule's hit rate: 51 % in sample, 46 % held out (by day 41-51 %), 46 % live (n 400).

| insight | does it hold? | the numbers (hit rate; Δ = minus the plain rule, held out, by-day 95 %) | confidence |
|---|---|---|---|
| **A. Trade with the 1 h / 4 h trend** (the PM) | **No.** It helped in sample, then failed or reversed in December | 1 h SMA 200 side, only with it: 54 % in sample (+3.4 pp), 47 % held out (Δ +0.8, −3.1 to +4.8). 4 h strict, only with it: 53 % in sample, **37 %** held out (Δ **−9.5**, −16.5 to −2.5). In this bear market the 1 h SMA 200 rose at only 7 % of the decisions, so a "1 h uptrend" almost never existed: the trend filter just drops buys. | high that it does not hold out as a fixed filter |
| **B1. Trend unclear → the wall's defence** | **No** on 1 h, **watch** on 4 h | 1 h unclear, defence: 49 % in sample, 45 % held out (Δ −1.4). 4 h unclear, defence: 55 % in sample, 48 % held out (Δ +1.4, −2.8 to +6.8) | medium |
| **B2. Buy the put wall in negative gamma** | **No: the block stays right** | the blocked buys alone: 49 % in sample (n 1,146), **44 %** held out (n 640). Merged with the decisions: Δ −0.9 pp (−3.9 to +2.2), playbook −12.5 bp a slice held out | medium-high |
| **B3. A wall near a σ level reverses** | **The strongest lead; watch** | wall range within 1 width of a ±1/±2 σ level, the defence: **60 %** in sample (n 418), **54 %** held out (n 138, by day 40-69 %), Δ **+8.1 pp** (−7.1 to +23.1), playbook +16.6 bp held out (in sample −7.5). Within 0.5 width of ±1 σ: 55 % / **61 %** (n 92). Far from σ (≥ 2 widths): 49 % / 44 %. Only 9-18 % of the wall rows are near σ. Live (DVOL σ): 53 %, n 36 | low-medium: right direction in both halves, interval too wide |
| **B4. A strong candle (> 50 % of the range) tells the direction** | **No in sample, yes held out: watch** | big body → its colour: 49 % in sample (n 299), **54 %** held out (n 274; Δ +7.8, +0.4 to +16.4); small candles 49 % / 52 %, so big is not better than small in sample. With an earlier rejection the same way: 49 % / 51 % (n 110 / 104). With a DOM refill (live only): 40 %, n 25, thin. **No iceberg mark has been recorded** (the level memory holds 0 "iceberg?" marks since 2026-12-26); the backtest has no book at all | low |
| **B5. Wyckoff: beware phase A, the spring is best** | **The opposite of the warning**, thin | decisions in phase A: **58 %** in sample (n 103), **57 %** held out (n 40); phase B: 50 % / 48 %. Standing aside in A: Δ −0.4 pp. False breakouts: phase A 51 % (n 340), phase B 52 % (n 1,490), no difference. Springs and upthrusts (C): 55 % / 38 %, n 33 / 21, thin | low (n 40 held out) |
| **B6.1 DXY up → BTC down** | **Not testable yet in the backtest** (TradingView history pending) | live only, 2026-12-27 → 12-30, EURUSD inverted as a DXY proxy: 50 %, n 94 | none |
| **B6.2 Nasdaq trend + aggression → long** | **Not testable yet** (TradingView history pending) | live only, Binance tokenized QQQ in the US cash session: Nasdaq alone 40 %, n 10; with aggression n 0 | none |
| **B6.3 Low volatility: wait** | **No** | chop score ≥ 3 ("wait"): 44 % in sample (n 228) against 52 % for the rest, but **55 %** held out (n 96) against 45 %. In sample "wait" did give more "neither" (66 % against 51 %), held out not (14 % / 16 %). Skipping "wait": Δ −0.8 pp (−2.3 to +0.7) | medium |
| **7. The VIX leads BTC at its major turns** | **Not testable yet** (TradingView VIX pending); the live proxy shows no lead | live only, 3 sessions of UVXY (a VIX-futures ETF proxy): the strongest correlation is at lag 0 (−0.28), not at +5 to +15 min. After a VIX pivot is confirmed, BTC turned the opposite way within 15 min 37 % of the time, against 55 % at random times. BTC turned first 51 % of the time (46 % at random). Major pivots: n 14, thin | none |

**The best combination** (chosen in sample, as pre-registered): the trend filters whose in-sample interval was above 0. That is the 1 h SMA 200 side, the 4 h SMA 200 side and "drop the decisions against the 4 h strict trend", combined with AND. It kept 58 % of the decisions in sample and raised the hit rate from 51 % to **55 %** there (+4.1 pp). In the held-out days it kept 60 % and **lost**: **46 %**, Δ −0.5 pp (−4.6 to +3.5). Live: 25 %, n 87. Adding the best in-sample flip changes nothing. So the leads that look best held out (σ, the big candle, the 1 h EMA 9/SMA 20 flip: +6.3 pp, +0.6 to +12.3, but −0.2 in sample) were not chosen. Each one won in one half only.

**What it means.** Fixed filters chosen on October-November fail in December, the same flip study 1 found. The direction is not hidden in the higher-timeframe trend, the candle or the chop score. The one lead to follow is **walls near a σ level** (the owner's "search strongly"). It points the same way in both halves but has few cases. **Proposal (tier 2, the owner decides; nothing changes):** record "wall within one width of ±1/±2 σ" with every decision (record-only), and re-test it on the next live weeks and on the TradingView history.

**Pending:** 6.1, 6.2 and 7 need the TradingView history (`research-data/xmarkets-tv/`: `TVC_DXY-15m.json`, `CME_MINI_NQ1-5m.json`, `TVC_VIX-5m.json`; the PM fetches them from 2026-12-31). The decoders are built and tested. Once the files are there, `adl-research direction-filters` reruns those sections on the backtest window.

## Data and its gaps

- **Prices:** the decisions' 30 s series, as in study 1: the Deribit perpetual, and Binance spot on the 1 day without its trades, which has no aggressor side. **1 h and 4 h:** the Binance spot 30 s candles, from 50 days before 2026-10-07. Live days after the store ends (2026-12-19) use the monitor's perpetual 30 s candles, so the basis, a few bp, enters there.
- **σ:** backtest: the live recorder's method, the 0DTE at-the-money mark IV at 00:00 UTC from the copied chains (4,087 of 4,533 in-sample decisions, 1,383 of 1,446 held out). Live days have no copied chains, so they use the DVOL at 00:00 (`open_grid`'s precedent), labelled.
- **Icebergs:** none. The level memory has held 0 "iceberg?" marks since 2026-12-26 (it keeps 5 days). The only iceberg-like record with history is the shadow's journaled "DOM refill" sign: 216 signals, live days only. `data/wall_touches` is a summary written at the end of each day, so reading it at a decision would be look-ahead; it is not used.
- **DXY / Nasdaq / VIX intraday:** on the owner's choice, TradingView only, not fetched yet. The live proxies (the cross-asset recorder, from 2026-12-27: EURUSD's index inverted, the tokenized QQQ in the US cash session, UVXY) cover 3-4 days: 184, 26 and 14 decisions. The tvbars store has no bars yet (the macro pane still waits for its alerts).
- **Live candles:** the monitor no longer serves full 30 s candles before 2026-12-21. Study 1's cached copies were used for 12-20 and 12-21. 833 of 996 live decisions have their 5-minute candle.

## What would make this wrong

- **One market regime.** 2026-10 → 12 is one steep bear market (BTC about 84k → 45k). A trend filter can't be judged where one side of the trend almost never happens. A filter that fails here might work in a range market, and the reverse.
- **Many comparisons.** 235. The held-out "wins" (σ, the big candle, the 1 h fast flip) are the kind that chance produces about 11 times. None passed the pre-registered rule. That is why they are "watch".
- **Clustered decisions.** A close inside a range repeats every 5 minutes. Wilson is too narrow; the by-day interval is the honest one, and it is wide for every small bucket.
- **The barrier is not the trade.** Study 1's outcome measures direction only. The playbook column (one slice, net of fees) is still negative for nearly every variant.
- **Definitions are simple on purpose.** The Wyckoff labeller is mechanical (the day's value area as the box), not the owner's reading of the chart. The σ for live days is DVOL-based, not the ATM IV. "Big candle" uses the range's width, which is fixed per day type, so December's larger candles are "big" 3 times as often as October's.

## How to run it

```sh
adl-research direction-filters [--first 2026-10-07 --last 2026-12-19] [--no-live] [--report-only]
```

It reads study 1's cached rows (`<root>/direction/`, run `adl-research direction` first). It writes the per-decision rows with every new feature to `<root>/direction-filters/rows-backtest-<first>-<last>.parquet` and `rows-live.parquet` (study 1's columns, then `f_*`), for the entry study. The springs and upthrusts are `f_wy_event`. The live inputs are read-only GETs on the monitor (journal, candles, shadow, level memory, xmarkets) plus Deribit's public DVOL. Run it under the load guard: it stops above a load of 6.

<!-- direction-filters:start -->
## Study 3: what tells the direction? (2026-10-07 → 2026-12-19, and live)

### The plain rule (study 1's decisions, their own direction)

| sample | hit (Wilson; by day) | n resolved | neither | playbook bp/slice |
|---|---|---:|---:|---:|
| in sample | 51 % (49-53 %; 48-54 %) | 1962 | 2272 | -7.7 |
| held out | 46 % (43-49 %; 41-51 %) | 1216 | 227 | -10.9 |
| live | 46 % (41-50 %; 37-56 %) | 400 | 318 | -6.7 |

**235 comparisons** were made (each variant and bucket in sample and held out). At 95 % about 11 would look significant by chance alone.

Thresholds read on the in-sample decisions only: flat 1 h slope < 9.2 bp / 10 h, flat 4 h slope < 17.2 bp / 24 h; chop: |close - 5 min SMA 200| < 26.3 bp, |close - 30 s SMA 200| < 7.7 bp, volume ratio < 0.72, ATR ratio < 0.84.

### Every variant

Δ is the variant's hit rate minus the plain rule's on the same sample (percentage points), the interval a by-day paired bootstrap. Kept: the share of its universe the variant trades. Coin: a seeded coin on the same kept rows.

| variant | universe | in sample: hit (by day), n | held out: hit (by day), n | kept in/out | Δ vs plain, held out (by day 95 %) | Δ in | coin out | playbook bp in / out | live: hit, n | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| **A-1h-strict-with-only**: 1h strict trend: only decisions with it | dec | 56 % (47-65 %) n 598 | 44 % (33-55 %) n 370 | 21 % / 31 % | -1.9 pp (-9.9, +6.5) | +4.6 pp | 51 % | -1.2 / -10.9 | 41 % (10-70 %) n 51 | **watch** |
| **A-1h-strict-no-against**: 1h strict trend: drop decisions against it | dec | 51 % (48-55 %) n 1846 | 46 % (41-52 %) n 1125 | 95 % / 93 % | +0.1 pp (-1.1, +1.4) | +0.0 pp | 50 % | -7.2 / -11.3 | 45 % (35-58 %) n 317 | **watch** |
| **A-1h-strict-flip**: 1h strict trend: against it, take the trend's side | dec | 51 % (47-55 %) n 1962 | 47 % (42-53 %) n 1216 | 100 % / 100 % | +0.7 pp (-1.2, +3.1) | -0.1 pp | 50 % | -6.9 / -12.1 | 47 % (39-57 %) n 400 | **watch** |
| **A-1h-strict-alone**: 1h strict trend alone, every close in a range | range | 53 % (45-61 %) n 901 | 47 % (37-56 %) n 399 | 33 % / 40 % | +0.4 pp (-8.3, +8.6) | +2.1 pp | 49 % | -3.8 / -16.2 | 49 % (35-59 %) n 134 | **watch** |
| **A-1h-fast-with-only**: 1h fast trend: only decisions with it | dec | 52 % (46-58 %) n 1018 | 49 % (40-57 %) n 664 | 48 % / 56 % | +2.6 pp (-2.3, +7.4) | +0.8 pp | 48 % | -5.1 / -8.3 | 48 % (33-61 %) n 174 | **watch** |
| **A-1h-fast-no-against**: 1h fast trend: drop decisions against it | dec | 52 % (46-58 %) n 1018 | 49 % (40-57 %) n 664 | 48 % / 56 % | +2.6 pp (-2.3, +7.4) | +0.8 pp | 48 % | -5.1 / -8.3 | 48 % (33-61 %) n 174 | **watch** |
| **A-1h-fast-flip**: 1h fast trend: against it, take the trend's side | dec | 51 % (46-56 %) n 1962 | 52 % (47-58 %) n 1216 | 100 % / 100 % | +6.3 pp (+0.6, +12.3) | -0.2 pp | 50 % | -8.4 / -8.0 | 52 % (44-61 %) n 400 | **watch** |
| **A-1h-slow-with-only**: 1h slow trend: only decisions with it | dec | 54 % (50-59 %) n 1429 | 47 % (40-53 %) n 808 | 70 % / 66 % | +0.8 pp (-3.1, +4.8) | +3.4 pp | 51 % | -5.7 / -10.9 | 35 % (20-55 %) n 155 | **watch** |
| **A-1h-slow-no-against**: 1h slow trend: drop decisions against it | dec | 54 % (50-59 %) n 1429 | 47 % (40-53 %) n 808 | 70 % / 66 % | +0.8 pp (-3.1, +4.8) | +3.4 pp | 51 % | -5.7 / -10.9 | 35 % (20-55 %) n 155 | **watch** |
| **A-1h-slow-flip**: 1h slow trend: against it, take the trend's side | dec | 55 % (52-59 %) n 1962 | 50 % (44-55 %) n 1216 | 100 % / 100 % | +3.6 pp (-2.0, +9.4) | +4.3 pp | 49 % | -6.8 / -11.0 | 43 % (36-52 %) n 400 | **watch** |
| **A-4h-strict-with-only**: 4h strict trend: only decisions with it | dec | 53 % (47-58 %) n 787 | 37 % (29-46 %) n 439 | 30 % / 35 % | -9.5 pp (-16.5, -2.5) | +1.7 pp | 49 % | -5.8 / -14.6 | 38 % (19-55 %) n 168 | **watch** |
| **A-4h-strict-no-against**: 4h strict trend: drop decisions against it | dec | 54 % (50-57 %) n 1672 | 46 % (40-52 %) n 1125 | 86 % / 94 % | -0.4 pp (-2.4, +0.8) | +2.6 pp | 51 % | -6.5 / -11.0 | 47 % (38-58 %) n 376 | **watch** |
| **A-4h-strict-flip**: 4h strict trend: against it, take the trend's side | dec | 55 % (52-58 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | -0.2 pp (-2.7, +1.8) | +4.1 pp | 50 % | -6.8 / -11.3 | 48 % (40-59 %) n 400 | **watch** |
| **A-4h-strict-alone**: 4h strict trend alone, every close in a range | range | 58 % (52-63 %) n 1047 | 41 % (30-51 %) n 516 | 44 % / 50 % | -5.7 pp (-16.1, +4.2) | +6.7 pp | 51 % | -5.6 / -14.4 | 42 % (30-58 %) n 192 | **watch** |
| **A-4h-fast-with-only**: 4h fast trend: only decisions with it | dec | 52 % (47-57 %) n 1150 | 39 % (31-47 %) n 562 | 55 % / 45 % | -7.2 pp (-13.7, -1.6) | +1.3 pp | 52 % | -7.0 / -12.0 | 40 % (29-55 %) n 230 | **watch** |
| **A-4h-fast-no-against**: 4h fast trend: drop decisions against it | dec | 52 % (47-57 %) n 1150 | 39 % (31-47 %) n 562 | 55 % / 45 % | -7.2 pp (-13.7, -1.6) | +1.3 pp | 52 % | -7.0 / -12.0 | 40 % (29-55 %) n 230 | **watch** |
| **A-4h-fast-flip**: 4h fast trend: against it, take the trend's side | dec | 52 % (47-56 %) n 1962 | 44 % (37-49 %) n 1216 | 100 % / 100 % | -2.6 pp (-10.1, +4.5) | +0.6 pp | 47 % | -9.7 / -12.9 | 44 % (35-53 %) n 400 | **watch** |
| **A-4h-slow-with-only**: 4h slow trend: only decisions with it | dec | 54 % (50-58 %) n 1410 | 46 % (40-52 %) n 1002 | 67 % / 83 % | -0.6 pp (-3.5, +1.7) | +3.3 pp | 48 % | -6.2 / -12.0 | 46 % (37-57 %) n 314 | **watch** |
| **A-4h-slow-no-against**: 4h slow trend: drop decisions against it | dec | 54 % (50-58 %) n 1410 | 46 % (40-52 %) n 1002 | 67 % / 83 % | -0.6 pp (-3.5, +1.7) | +3.3 pp | 48 % | -6.2 / -12.0 | 46 % (37-57 %) n 314 | **watch** |
| **A-4h-slow-flip**: 4h slow trend: against it, take the trend's side | dec | 55 % (51-59 %) n 1962 | 47 % (41-52 %) n 1216 | 100 % / 100 % | +0.3 pp (-3.2, +3.9) | +4.2 pp | 51 % | -7.8 / -13.1 | 49 % (40-59 %) n 400 | **watch** |
| **B1-1h-trend-else-defence**: 1h strict trend when clear, else the wall's defence | wall | 50 % (46-53 %) n 3063 | 46 % (42-50 %) n 1838 | 98 % / 99 % | +0.2 pp (-3.6, +4.3) | -1.3 pp | 51 % | -8.1 / -13.0 | 47 % (39-57 %) n 400 | **watch** |
| **B1-1h-unclear-defence**: only the 1h unclear rows: the wall's defence | wall | 49 % (44-54 %) n 1600 | 45 % (41-49 %) n 1066 | 62 % / 56 % | -1.4 pp (-6.0, +3.7) | -2.3 pp | 50 % | -9.7 / -12.2 | 46 % (37-59 %) n 266 | **no** |
| **B1-4h-trend-else-defence**: 4h strict trend when clear, else the wall's defence | wall | 55 % (51-59 %) n 3077 | 46 % (42-51 %) n 1841 | 99 % / 99 % | +0.2 pp (-3.6, +3.9) | +3.8 pp | 51 % | -7.2 / -12.1 | 48 % (40-59 %) n 400 | **watch** |
| **B1-4h-unclear-defence**: only the 4h unclear rows: the wall's defence | wall | 55 % (50-60 %) n 1353 | 48 % (43-52 %) n 829 | 53 % / 47 % | +1.4 pp (-2.8, +6.8) | +4.0 pp | 51 % | -7.5 / -12.1 | 53 % (42-70 %) n 208 | **watch** |
| **B2-blocked-alone**: the blocked buys (negative gamma) alone | blocked | 49 % (42-57 %) n 1146 | 44 % (39-49 %) n 640 | 100 % / 100 % | -2.5 pp (-10.5, +6.5) | -2.0 pp | 49 % | -10.6 / -15.4 | - | **no** |
| **B2-merged**: the decisions and the blocked buys together | wall | 50 % (47-53 %) n 3108 | 45 % (42-49 %) n 1856 | 100 % / 100 % | -0.9 pp (-3.9, +2.2) | -0.7 pp | 50 % | -8.7 / -12.5 | 46 % (37-56 %) n 400 | **no** |
| **B2-blocked-1h-up**: the blocked buys when the 1 h trend is up | blocked | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | - | **no** |
| **B3-near-sigma-defence**: near a sigma level (within 1 width): the wall's defence | wall | 60 % (53-68 %) n 418 | 54 % (40-69 %) n 138 | 18 % / 9 % | +8.1 pp (-7.1, +23.1) | +9.2 pp | 49 % | -7.5 / +16.6 | 53 % (9-85 %) n 36 | **watch** |
| **B3-near-sigma-keep-defence**: keep only the defence decisions near a sigma level | dec | 55 % (45-69 %) n 186 | 49 % (15-70 %) n 63 | 14 % / 6 % | +3.0 pp (-32.3, +23.9) | +4.3 pp | 59 % | -8.4 / +0.9 | 53 % (9-85 %) n 36 | **watch** |
| **B4-big-body**: a big body (> 0.5 width): the candle's direction | range | 49 % (43-55 %) n 299 | 54 % (48-61 %) n 274 | 8 % / 23 % | +7.8 pp (+0.4, +16.4) | -1.9 pp | 50 % | -11.8 / -9.3 | 42 % (29-51 %) n 60 | **watch** |
| **B4-big-hl**: a big high-low (> 0.5 width): the candle's direction | range | 48 % (45-51 %) n 812 | 51 % (48-55 %) n 694 | 24 % / 61 % | +4.9 pp (-0.9, +11.0) | -2.9 pp | 52 % | -11.1 / -14.3 | 45 % (38-51 %) n 156 | **watch** |
| **B4-small**: a small candle (high-low <= 0.5 width): its direction | range | 49 % (46-52 %) n 1151 | 52 % (47-57 %) n 326 | 76 % / 39 % | +5.3 pp (-2.1, +14.0) | -2.0 pp | 47 % | -11.0 / -11.3 | 52 % (49-56 %) n 240 | **watch** |
| **B4-big-body-prior-rejection**: a big body with an earlier rejection the same way near it today | range | 49 % (39-58 %) n 110 | 51 % (43-61 %) n 104 | 3 % / 9 % | +4.7 pp (-4.3, +14.1) | -2.0 pp | 56 % | -16.9 / -11.4 | 43 % (26-58 %) n 30 | **watch** |
| **B4-big-body-refill**: a big body with an earlier DOM refill on its side near it today (live only) | range | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | 40 % (24-60 %) n 25 thin | **no** |
| **B4-dec-big-against-aside**: a big body against the decision: stand aside | dec | 51 % (47-54 %) n 1852 | 46 % (40-52 %) n 1092 | 97 % / 91 % | -0.2 pp (-1.4, +1.1) | -0.3 pp | 48 % | -7.8 / -10.7 | 46 % (37-56 %) n 380 | **no** |
| **B4-dec-big-follow**: a big body against the decision: follow it | dec | 50 % (47-54 %) n 1962 | 47 % (42-52 %) n 1216 | 100 % / 100 % | +0.5 pp (-1.6, +2.8) | -0.6 pp | 51 % | -8.1 / -11.0 | 46 % (38-56 %) n 400 | **watch** |
| **B5-aside-in-A**: stand aside in Wyckoff phase A | dec | 51 % (47-54 %) n 1859 | 46 % (41-51 %) n 1176 | 95 % / 97 % | -0.4 pp (-1.2, +0.3) | -0.4 pp | 52 % | -7.7 / -10.8 | 44 % (36-56 %) n 366 | **no** |
| **B5-C-events**: a spring: buy; an upthrust: sell | range | 55 % (27-73 %) n 33 | 38 % (25-56 %) n 21 thin | 2 % / 2 % | -8.1 pp (-22.4, +9.4) | +3.5 pp | 76 % | -15.2 / -15.7 | 40 % (0-100 %) n 5 thin | **watch** |
| **B6.1-dxy-alone**: DXY 15 min EMA 9 vs SMA 20, BTC the other way | range | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | 50 % (33-58 %) n 94 | **no** |
| **B6.1-dec-drop-against**: drop the decisions against the DXY | dec | 51 % (48-54 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | +0.0 pp (+0.0, +0.0) | +0.0 pp | 51 % | -7.7 / -10.9 | 46 % (37-58 %) n 364 | **no** |
| **B6.1-dec-flip**: against the DXY, take the DXY's side | dec | 51 % (48-54 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | +0.0 pp (+0.0, +0.0) | +0.0 pp | 51 % | -7.7 / -10.9 | 47 % (39-57 %) n 400 | **no** |
| **B6.2-nq-alone**: Nasdaq 5 min stacked trend alone | range | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | 40 % (38-50 %) n 10 thin | **no** |
| **B6.2-nq-aggression**: Nasdaq stacked trend with BTC's aggression the same way | range | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | - (-) n 0 thin | **no** |
| **B6.2-dec-drop-against**: drop the decisions against the Nasdaq trend with aggression | dec | 51 % (48-54 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | +0.0 pp (+0.0, +0.0) | +0.0 pp | 51 % | -7.7 / -10.9 | 46 % (37-56 %) n 400 | **no** |
| **B6.3-skip-wait**: skip the decisions when the chop score says wait | dec | 52 % (49-56 %) n 1734 | 45 % (41-50 %) n 1120 | 82 % / 92 % | -0.8 pp (-2.3, +0.7) | +0.9 pp | 53 % | -7.3 / -11.0 | 46 % (38-57 %) n 392 | **watch** |
| **B7-vix-alone**: a major VIX pivot confirmed in the last 15 min: a peak buys, a trough sells | range | - (-) n 0 thin | - (-) n 0 thin | 0 % / 0 % | - (-) | - | - | - / - | - (-) n 0 thin | **no** |
| **B7-dec-drop-against**: drop the decisions against a major VIX pivot | dec | 51 % (48-54 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | +0.0 pp (+0.0, +0.0) | +0.0 pp | 51 % | -7.7 / -10.9 | 46 % (37-56 %) n 400 | **no** |
| **B7-dec-flip**: against a major VIX pivot, take the VIX's side | dec | 51 % (48-54 %) n 1962 | 46 % (41-51 %) n 1216 | 100 % / 100 % | +0.0 pp (+0.0, +0.0) | +0.0 pp | 51 % | -7.7 / -10.9 | 46 % (37-56 %) n 400 | **no** |

### The combinations (chosen on the in-sample days)

| variant | universe | in sample: hit (by day), n | held out: hit (by day), n | kept in/out | Δ vs plain, held out (by day 95 %) | Δ in | coin out | playbook bp in / out | live: hit, n | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| **COMBO-filters**: AND of A-1h-slow-with-only, A-1h-slow-no-against, A-4h-strict-no-against, A-4h-slow-with-only, A-4h-slow-no-against (the in-sample by-day interval of the difference above 0) | dec | 55 % (51-60 %) n 1281 | 46 % (38-52 %) n 720 | 58 % / 60 % | -0.5 pp (-4.6, +3.5) | +4.1 pp | 51 % | -5.1 / -11.5 | 25 % (0-32 %) n 87 | **watch** |
| **COMBO-filters+flip**: the same, the direction from A-1h-slow-flip | dec | 55 % (51-60 %) n 1281 | 46 % (38-52 %) n 720 | 58 % / 60 % | -0.5 pp (-4.6, +3.5) | +4.1 pp | 51 % | -5.1 / -11.5 | 25 % (0-32 %) n 87 | **watch** |

### A. The 1 h strict trend: the decisions by trend

With or against the 1 h strict trend, the decisions' own direction.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| buy: against | 51 % (42-60 %; 39-66 %), n 116 | 44 % (34-55 %; 18-57 %), n 86 | 53 % / 7 % | -15.5 / -7.3 | 0 %, n 3 |
| buy: unclear | 35 % (30-40 %; 24-44 %), n 317 | 52 % (44-61 %; 31-60 %), n 128 | 56 % / 14 % | -13.4 / -4.5 | 38 %, n 39 |
| buy: with | - (-; -), n 0 **thin** | - (-; -), n 0 **thin** | - / - | - / - | 48 %, n 44 |
| sell: against | - (-; -), n 0 **thin** | 60 % (23-88 %; 60-60 %), n 5 **thin** | - / 0 % | - / +27.8 | 49 %, n 80 |
| sell: unclear | 54 % (50-57 %; 48-59 %), n 931 | 46 % (42-50 %; 39-53 %), n 627 | 60 % / 16 % | -7.6 / -12.9 | 47 %, n 227 |
| sell: with | 56 % (52-60 %; 47-65 %), n 598 | 44 % (39-49 %; 33-55 %), n 370 | 36 % / 18 % | -1.2 / -10.9 | 0 %, n 7 |

### A. The 4 h strict trend

The same on 4 h.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| buy: against | 39 % (32-45 %; 29-46 %), n 220 | 52 % (42-62 %; 20-60 %), n 91 | 49 % / 1 % | -13.3 / -9.8 | 29 %, n 24 |
| buy: unclear | 41 % (35-48 %; 25-55 %), n 198 | 47 % (39-56 %; 28-59 %), n 123 | 60 % / 17 % | -13.7 / -3.0 | 47 %, n 62 |
| buy: with | 13 % (4-38 %; 0-25 %), n 15 **thin** | - (-; -), n 0 **thin** | 62 % / - | -23.8 / - | - |
| sell: against | 29 % (19-40 %; 22-46 %), n 70 | - (-; -), n 0 **thin** | 60 % / - | -19.1 / - | - |
| sell: unclear | 58 % (55-62 %; 52-64 %), n 687 | 53 % (48-57 %; 46-62 %), n 563 | 62 % / 19 % | -5.0 / -10.1 | 56 %, n 146 |
| sell: with | 53 % (50-57 %; 48-59 %), n 772 | 37 % (32-41 %; 29-46 %), n 439 | 39 % / 13 % | -5.2 / -14.6 | 38 %, n 168 |

### B1. The wall's defence when the 1 h trend is unclear

The defence direction's hit, decisions and blocked buys, by the 1 h strict label.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| down | 55 % (53-58 %; 50-60 %), n 1417 | 46 % (42-49 %; 40-53 %), n 757 | 40 % / 19 % | -4.9 / -12.0 | 0 %, n 10 |
| unclear | 49 % (46-51 %; 44-54 %), n 1600 | 45 % (42-48 %; 41-49 %), n 1066 | 59 % / 15 % | -9.7 / -12.2 | 46 %, n 266 |
| up | - (-; -), n 0 **thin** | 60 % (23-88 %; 60-60 %), n 5 **thin** | - / 0 % | - / +27.8 | 48 %, n 124 |

### B3. The defence direction near the sigma levels (range widths)

The distance from the wall range to the nearest ±1 / ±2 sigma level, in range widths.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| 1 sigma, 0.5-1 w | 72 % (63-79 %; 56-91 %), n 116 | 36 % (20-57 %; 35-40 %), n 22 **thin** | 75 % / 61 % | -7.1 / -23.0 | 40 %, n 10 |
| 1 sigma, 1-2 w | 57 % (52-61 %; 45-66 %), n 472 | 45 % (38-52 %; 36-56 %), n 196 | 57 % / 14 % | -5.8 / -10.6 | 27 %, n 60 |
| 1 sigma, < 0.5 w | 55 % (48-61 %; 45-65 %), n 244 | 61 % (51-70 %; 38-73 %), n 92 | 60 % / 16 % | -9.2 / +42.3 | 40 %, n 10 |
| 1 sigma, >= 2 w | 49 % (47-52 %; 45-54 %), n 1507 | 44 % (42-47 %; 40-49 %), n 1359 | 50 % / 17 % | -8.4 / -13.9 | 45 %, n 249 |
| 2 sigma, 0.5-1 w | 53 % (30-75 %; 53-53 %), n 15 **thin** | 45 % (27-65 %; 45-45 %), n 22 **thin** | 67 % / 0 % | -2.7 / -0.1 | 33 %, n 3 |
| 2 sigma, 1-2 w | 52 % (43-61 %; 32-65 %), n 109 | - (-; -), n 0 **thin** | 37 % / - | -9.7 / - | 33 %, n 3 |
| 2 sigma, < 0.5 w | 65 % (50-78 %; 43-80 %), n 43 | 50 % (9-91 %; 0-100 %), n 2 **thin** | 25 % / 0 % | +3.0 / -39.0 | 77 %, n 13 |
| 2 sigma, >= 2 w | 43 % (33-54 %; 33-55 %), n 79 | 49 % (38-60 %; 36-80 %), n 77 | 29 % / 0 % | -14.9 / -31.1 | 0 %, n 2 |

### B3. ... in bp (the range's middle to the level)

The same, in bp.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| 10-25 bp | 55 % (46-64 %; 37-72 %), n 113 | 58 % (44-71 %; 20-70 %), n 48 | 53 % / 13 % | -6.4 / +10.9 | 50 %, n 6 |
| 25-50 bp | 58 % (51-64 %; 45-71 %), n 210 | 48 % (38-58 %; 37-69 %), n 93 | 61 % / 0 % | -5.3 / +4.5 | 89 %, n 9 |
| < 10 bp | 51 % (42-61 %; 41-67 %), n 107 | 100 % (21-100 %; 100-100 %), n 1 **thin** | 60 % / 0 % | -16.2 / +53.9 | 38 %, n 8 |
| >= 50 bp | 52 % (50-54 %; 47-56 %), n 2155 | 45 % (42-47 %; 41-48 %), n 1628 | 53 % / 18 % | -7.8 / -12.9 | 41 %, n 327 |

### B4. Candle direction by size (every close in a range)

The decision candle's colour as the direction.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| big body | 49 % (44-55 %; 43-55 %), n 299 | 54 % (48-60 %; 48-61 %), n 274 | 22 % / 5 % | -11.8 / -9.3 | 42 %, n 60 |
| big high-low, small body | 48 % (43-52 %; 43-52 %), n 513 | 49 % (45-54 %; 45-54 %), n 420 | 31 % / 11 % | -10.7 / -17.3 | 47 %, n 96 |
| small | 49 % (46-52 %; 46-52 %), n 1151 | 52 % (46-57 %; 47-57 %), n 326 | 66 % / 33 % | -11.0 / -11.3 | 52 %, n 240 |

### B5. The decisions by Wyckoff phase

The decisions' own direction.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| A | 58 % (49-67 %; 40-74 %), n 103 | 57 % (42-71 %; 29-81 %), n 40 | 53 % / 15 % | -7.8 / -15.2 | 62 %, n 34 |
| B | 50 % (47-53 %; 44-56 %), n 909 | 48 % (44-52 %; 39-57 %), n 650 | 53 % / 13 % | -7.5 / -11.3 | 42 %, n 194 |
| C | 51 % (36-66 %; 32-76 %), n 39 | 45 % (28-62 %; 32-64 %), n 29 **thin** | 38 % / 19 % | -0.6 / -4.6 | 80 %, n 5 |
| D/E down | 55 % (49-61 %; 44-66 %), n 300 | 42 % (35-50 %; 33-56 %), n 175 | 48 % / 27 % | -6.5 / -14.0 | 35 %, n 51 |
| D/E up | 46 % (41-51 %; 37-55 %), n 417 | 45 % (38-52 %; 32-56 %), n 183 | 60 % / 14 % | -11.3 / -12.9 | 57 %, n 56 |
| none | 61 % (47-73 %; 39-84 %), n 51 | 44 % (30-59 %; 24-75 %), n 41 | 64 % / 27 % | -0.4 / -3.7 | 50 %, n 20 |
| outside | 56 % (48-64 %; 46-66 %), n 143 | 42 % (33-52 %; 30-53 %), n 98 | 47 % / 8 % | -3.0 / -1.8 | 38 %, n 39 |

### B5. The defence direction by Wyckoff phase

Decisions and blocked buys.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| A | 60 % (53-68 %; 48-70 %), n 159 | 51 % (39-63 %; 37-71 %), n 65 | 52 % / 24 % | -7.6 / +6.9 | 62 %, n 34 |
| B | 51 % (48-53 %; 44-56 %), n 1302 | 46 % (43-49 %; 40-52 %), n 926 | 55 % / 15 % | -7.8 / -13.4 | 42 %, n 194 |
| C | 45 % (33-58 %; 31-64 %), n 55 | 41 % (26-58 %; 30-56 %), n 34 | 47 % / 23 % | -8.3 / -3.3 | 80 %, n 5 |
| D/E down | 51 % (48-55 %; 45-58 %), n 693 | 45 % (40-51 %; 38-54 %), n 354 | 40 % / 22 % | -9.1 / -13.7 | 35 %, n 51 |
| D/E up | 52 % (48-57 %; 42-63 %), n 478 | 44 % (38-50 %; 36-53 %), n 258 | 58 % / 13 % | -8.8 / -14.4 | 57 %, n 56 |
| none | 41 % (33-51 %; 27-58 %), n 111 | 48 % (35-61 %; 31-70 %), n 50 | 49 % / 29 % | -9.2 / -17.4 | 50 %, n 20 |
| outside | 60 % (53-66 %; 52-67 %), n 219 | 40 % (32-48 %; 32-47 %), n 141 | 46 % / 10 % | -2.6 / -4.2 | 38 %, n 39 |

### B5. The phases with the wall range inside the value area

Decisions whose wall range overlaps the day's value area (the VPVR confirms the range).

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| A | 59 % (49-68 %; 39-74 %), n 95 | 61 % (45-74 %; 35-91 %), n 38 | 55 % / 16 % | -8.0 / -13.4 | 62 %, n 34 |
| B | 50 % (47-53 %; 44-56 %), n 879 | 48 % (44-52 %; 39-57 %), n 628 | 53 % / 13 % | -7.5 / -11.8 | 41 %, n 192 |
| C | 51 % (36-66 %; 32-76 %), n 39 | 42 % (24-61 %; 26-67 %), n 24 **thin** | 36 % / 17 % | -0.7 / -1.1 | 80 %, n 5 |
| D/E down | 60 % (51-68 %; 39-81 %), n 128 | 42 % (31-54 %; 26-69 %), n 71 | 57 % / 34 % | -2.3 / -11.9 | 42 %, n 36 |
| D/E up | 39 % (29-50 %; 25-56 %), n 79 | 33 % (20-50 %; 0-53 %), n 33 | 62 % / 35 % | -11.4 / -10.4 | 73 %, n 15 |
| outside | 59 % (50-68 %; 48-72 %), n 101 | 40 % (28-53 %; 28-54 %), n 58 | 50 % / 8 % | -0.1 / +5.4 | 30 %, n 27 |

### B6.3. The decisions by chop score

0 = no quiet flag, 5 = all five.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| 0 | 48 % (44-52 %; 43-53 %), n 566 | 49 % (44-54 %; 43-53 %), n 374 | 45 % / 17 % | -9.5 / -10.6 | 41 %, n 143 |
| 1 | 54 % (50-57 %; 49-59 %), n 747 | 43 % (39-47 %; 37-49 %), n 504 | 50 % / 14 % | -6.4 / -12.2 | 48 %, n 143 |
| 2 | 54 % (49-59 %; 48-61 %), n 421 | 45 % (39-52 %; 36-57 %), n 242 | 59 % / 18 % | -6.2 / -9.4 | 52 %, n 64 |
| 3 | 46 % (39-53 %; 36-58 %), n 189 | 57 % (46-67 %; 37-75 %), n 81 | 63 % / 11 % | -8.3 / -8.6 | 38 %, n 8 |
| 4 | 36 % (23-52 %; 17-59 %), n 39 | 50 % (27-73 %; 20-86 %), n 14 **thin** | 75 % / 22 % | -14.8 / -15.0 | -, n 0 |
| 5 | - (-; -), n 0 **thin** | 0 % (0-79 %; 0-0 %), n 1 **thin** | 100 % / 50 % | -10.8 / -36.5 | - |

### B6.3. Wait (score ≥ 3) vs the rest

The share of neither is the point.

| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | neither in / out | playbook bp in / out | live: hit, n |
|---|---|---|---|---|---|
| trade (< 3) | 52 % (50-54 %; 49-56 %), n 1734 | 45 % (43-48 %; 41-50 %), n 1120 | 51 % / 16 % | -7.3 / -11.0 | 45 %, n 350 |
| wait (>= 3) | 44 % (38-51 %; 35-57 %), n 228 | 55 % (45-65 %; 34-75 %), n 96 | 66 % / 14 % | -9.8 / -10.1 | 38 %, n 8 |

### B5. False breakouts in phase A and B

A candle in phase A or B that trades beyond the day's value area; false when the close 3 candles later is not beyond the broken edge.

| sample | phase A: false / breaks | phase B: false / breaks |
|---|---|---|
| backtest (all days) | 51 % (46-56 %), 174 / 340 | 52 % (49-55 %), 775 / 1490 |
| live | 52 % (35-67 %), 17 / 33 | 54 % (47-61 %), 100 / 184 |

### B7. The VIX: lead-lag (7a)

Correlation of the VIX's 5-minute return with BTC's L minutes later (L > 0: the VIX leads). The peak is the most negative; its interval a by-day bootstrap.

| source, sample | closes | n | days | peak lag (95 %) | corr at peak (95 %) | corr at -10 / -5 / 0 / +5 / +10 / +15 min |
|---|---|---:|---:|---|---|---|
| live (live: UVXY index (Binance, recorder), a VIX-futures proxy), live | all | 173 | 3 | 0 min (-15, 10) | -0.28 (-0.32, -0.26) | +0.04 / -0.03 / -0.28 / +0.22 / -0.25 / -0.00 |
| live (live: UVXY index (Binance, recorder), a VIX-futures proxy), live | calm | 61 | 2 | 0 min (0, 0) | -0.27 (-0.29, -0.27) | -0.12 / -0.03 / -0.27 / +0.13 / -0.01 / +0.05 |
| live (live: UVXY index (Binance, recorder), a VIX-futures proxy), live | volatile | 101 | 3 | 10 min (-15, 10) | -0.31 (-0.38, -0.27) | +0.05 / -0.03 / -0.28 / +0.24 / -0.31 / -0.02 |

### B7. The VIX's turns and BTC's (7b)

A VIX peak is matched with a BTC 5-minute swing low, a trough with a swing high. After confirmation: the BTC turn within 15 min after the VIX pivot is confirmed (tradable). After the pivot: within 15 min after the pivot bar (descriptive). Before: BTC turned in the 15 min before the VIX's pivot bar (the VIX late). Base: the same shares at random in-hours times. Lag: the nearest opposite BTC turn within ±15 min, BTC - VIX in minutes (> 0: the VIX led).

| source, sample | bucket | pivots | after confirmation (base) | after the pivot (base) | before: VIX late (base) | median lag min |
|---|---|---:|---|---|---|---:|
| live, live | all | 43 | 37 % (55 %) | 42 % (55 %) | 51 % (46 %) | -5.0 |
| live, live | major | 14 **thin** | 43 % (55 %) | 36 % (58 %) | 57 % (45 %) | -5.0 |
| live, live | mid | 13 **thin** | 38 % (54 %) | 54 % (55 %) | 38 % (46 %) | +0.0 |
| live, live | secondary | 14 **thin** | 36 % (54 %) | 43 % (56 %) | 57 % (46 %) | -5.0 |
| live, live | 15 min swing too | 11 **thin** | 45 % (57 %) | 36 % (56 %) | 55 % (47 %) | -5.0 |
| live, live | 5 min only | 32 | 34 % (53 %) | 44 % (55 %) | 50 % (45 %) | -5.0 |

live: 43 pivots; major >= 1.10 %, mid >= 0.67 % (the terciles of the live pivots).

### Coverage (decisions with the input)

- 1 h trend: in sample 4533/4533, held out 1446/1446, live 996/996
- 4 h trend: in sample 4533/4533, held out 1446/1446, live 996/996
- sigma: in sample 4087/4533, held out 1383/1446, live 760/996 (backtest: the 0DTE ATM IV; live: DVOL)
- 5-minute candle: in sample 4533/4533, held out 1446/1446, live 833/996
- BTC aggression (taker side): in sample 4417/4533, held out 1446/1446, live 833/996; Binance spot days without it: 1
- DOM refills / icebergs: in sample 0/4533, held out 0/1446, live 996/996 (the backtest has no book; live: 216 refill/iceberg records, 0 of them level memory 'iceberg?' marks, the memory kept since 2026-12-26T00:00:00.000Z)
- Wyckoff phase: in sample 4533/4533, held out 1446/1446, live 833/996
- DXY state: in sample 0/4533, held out 0/1446, live 184/996
- Nasdaq state: in sample 0/4533, held out 0/1446, live 26/996
- VIX pivot (confirmed in the 15 min before): in sample 0/4533, held out 0/1446, live 14/996; source: live: live: UVXY index (Binance, recorder), a VIX-futures proxy
- chop score: in sample 4533, held out 1446, live 752

### The rows (for the entry study)

Parquet, schema 1, in the study's cache (`rows-<source>....parquet`): study 1's columns, then: `h1_sma200_bp`, `h1_slope_bp`, `h1_ema_sma_bp`, `h4_sma200_bp`, `h4_slope_bp`, `h4_ema_sma_bp`, `c5_open`, `c5_high`, `c5_low`, `c5_close`, `c5_buy`, `c5_sell`, `sigma_open`, `sigma_sd`, `sigma_source`, `sigma_k`, `sigma_widths`, `sigma_mid_bp`, `prior_rej_buy`, `prior_rej_sell`, `refill_support`, `refill_resistance`, `wy_phase`, `wy_event`, `wy_val`, `wy_vah`, `wy_poc`, `wy_age`, `wy_wall_in_va`, `dxy_ema_up`, `dxy_source`, `nq_stacked`, `nq_source`, `d200_5m_bp`, `d200_30s_bp`, `x_ema_sma_12`, `gap_ema_sma_bp`, `vol_ratio`, `atr_ratio`, `vix_kind`, `vix_size_pct`, `vix_major`, `vix_source`.
<!-- direction-filters:end -->
