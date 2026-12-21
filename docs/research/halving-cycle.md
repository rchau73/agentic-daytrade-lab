# The halving cycle and the ETF era (#232, E5)

**Question.** The owner: historically BTC goes about three years up and one year down around each halving (2016-07-09, 2020-05-11, 2024-04-20); by that clock 2026 should be a bull market, yet it is a bear market, and the institutions and the spot ETFs (from 2024-01-11) seem to be changing the cycle and tying BTC to traditional markets (#217).
So: label every day by its place in the cycle, measure what changes with the phase and with the ETF era on the 72 months of 5-minute candles, and answer whether 2024–2026 behaves like the past cycles' same years or more like a traditional risk asset.

**Verdict: the halving clock still kept time; the ETF era changed the size, not the timing.**
- **2026 being a bear market is what the halving clock predicts, not a break from it.** The cycle's top came **534 days after the 2024 halving** (2025-10-06, 124,659), against 525 days in the 2016 cycle and 546 in the 2020 cycle. In both past cycles the year after the top (cycle year 3: 2018, 2022) was the bear year; 2026 is cycle year 3. In calendar years the down years come every four: 2018 (−74 %), 2022 (−64 %) and **2026 (−47 % so far)**, each after three years that were up or, for 2025, up to the October top and −6 % on the year.
- **What changed is the amplitude.** Cycle year 1 rose **+33 %** (2016 cycle: +278 %, 2020: +547 %). The fall from the top is **−65 % so far** (lowest close 2026-12-05) against −83 % and −77 %, but it has lasted **425 days**, longer than the past 364 and 378 days, and the low is not known yet. BTC's yearly volatility in this cycle is 43–50 %, 1.7–2.6 times the Nasdaq-100's (2016 cycle: 2.4–6.3 times; 2020 cycle: 2.1–3.1 times).
- **Since the ETFs, BTC's days are smaller in every phase**, most of all in a bull market: the median daily high–low range is **0.77 times** what it was before the ETFs (95 % interval 0.67–0.88), and **0.55 times in bull markets** (3.35 % against 6.09 % in 2021; 0.43–0.65). In bear markets 0.79 times (0.64–0.93); recoveries are unchanged (0.91, 0.72–1.09). In the ETF era the phase hardly changes the day's size (bull 3.35 %, bear 3.19 %, recovery 2.89 %).
- **The link to US stocks is steadier, not new.** BTC's daily correlation with the Nasdaq-100 is **+0.43 in the ETF era and +0.38 before** (intervals overlap). The difference is in the bull markets: **+0.41 in the ETF-era bull against +0.23 in the 2021 bull**. The most stock-linked year was **2022 (+0.60), before the ETFs**; since then 2024 +0.33, 2025 +0.48, 2026 +0.49, with no decoupled year like 2021 (+0.21) or 2023 (+0.22).
- **The 5-minute texture did not change.** EMA 9 / SMA 20 cross a median 17 times a day in every phase, era and cycle year, and the owner's lateral test holds on 10–13 % of the candles everywhere. The open's 0 / ±1 / ±2 / ±3 % levels react no differently from their controls in any phase or era (as #231 found). Weekends are quieter than weekdays everywhere, and more so in the ETF era.
- **For the bot: no rule change.** Today's fixed widths and the half size on quiet days were calibrated on 2024-12 → 2026-12, all in the ETF era. The point for later work is the reverse: **do not calibrate on 2021–2023 without splitting by era**, because the pre-ETF bull days were nearly twice as wide.

## The label (for every study and the weekly report)

Code: `src/agentic_daytrade_lab/research/cycle_label.py` (pure label functions, the store, the fetch, the weekly line); the study is `research/cycle.py`.

| Part | Rule |
|---|---|
| Halving clock | The last halving on or before the day (2012-11-28, 2016-07-09, 2020-05-11, 2024-04-20; the next around 2028-04), the whole months since it, and the **cycle year** 1–4 (year k = the k-th 365.25 days after the halving). |
| ETF era | From 2024-01-11 (the US spot ETFs' first trading day). |
| Market phase | BTC's daily close at 00:00 UTC against its **200-day simple average** (S) and its **drawdown from the highest close so far** (D; "deep" = 20 % or more, the usual bear-market line). **Bull:** close ≥ S, not deep. **Bear:** close < S, deep. **Correction:** close < S, not deep (a dip near the highs), or close ≥ S but deep right after a bull (a fast fall from the top still above the average). **Recovery:** close ≥ S, deep, after a bear. |
| Confirmation | The phase changes only after the new raw phase has held **14 days in a row**, so a one-week dip does not flip it. |
| No look-ahead | A day's phase uses its own close and earlier ones. A study of day d reads the phase known at d's 00:00 UTC open: the label of d − 1 (`cycle_label.known_at`). |

**Use it:** `cycle_label.load_labels(research_root)` gives every day's `CycleLabel` (phase, since when, halving, months, cycle year, ETF era); `known_at(labels, day)` the one to use for a day. The analyst's weekly report now opens "BTC and markets" with the line, e.g. *"Cycle phase: bear since 2026-11-25 (BTC −63 % from its high of 124,659, below its 200-day average) · halving 2024-04-20 + 32 months, cycle year 3 of 4 · ETF era"*, also shown on the Research page. Between runs of this study the line extends itself with the markets job's daily closes (`cross_asset/BTC_UTC`).

**Against the owner's reading** (share of each year's days; section 1 below):

| year | the owner | the rule | agrees? |
|---|---|---|---|
| 2021 | bull | bull 62 %, bear 25 % (2021-06-03 → 09-01, the −53 % summer fall), recovery 13 % | yes, with the summer fall called a bear |
| 2022 | bear | bear 98 % | yes |
| 2023 | recovery | recovery 80 %, bear 20 % (January, and 2023-09-12 → 10-28) | yes |
| 2024 | bull | bull 77 %, recovery 19 % (to 2024-03-10), correction 4 % | yes |
| 2025 | half bull, then bear by December | bull 90 %, **bear from 2025-11-26** | bear by December, yes; "half bull" no: the rule waits for the close under the 200-day average and 20 % down, which came 7 weeks after the 2025-10-06 top |
| 2026 | bear | bear 76 %, recovery 24 % (2026-09-01 → 11-24) | yes |

*How the rule was set.* The first version had a second threshold (recovery only below −35 %); on the data it called the October 2026 rebound (−32 %) a bull. One threshold for both sides (20 %, the conventional line) gives the table above; the "after a bull / after a bear" split keeps the fall right after a top (January 2018) from being called a recovery. Both choices were made on the labels, before any of the measures below were run.

## What changes with the phase and the ETF era

(Sections 2–5 below. 2,182 complete UTC days of Binance spot 5-minute candles, 2020-12-22 → 2026-12-20; the 10 incomplete days are listed and left out.)

| measure | before the ETFs | ETF era | by phase |
|---|---|---|---|
| Daily range, median | 4.18 % | 3.22 % (× 0.77, 0.67–0.88) | bull 6.09 → 3.35 % (× 0.55); bear 4.05 → 3.19 % (× 0.79); recovery 3.19 → 2.89 % (× 0.91, no difference shown) |
| Realised volatility, median | 2.73 %/day | 2.11 %/day (× 0.77, 0.69–0.86) | bull × 0.52; bear × 0.77; recovery × 1.02 |
| Weekend / weekday range | 0.64 (0.47–0.83) | 0.55 (0.47–0.62) | bull: 0.79 (0.58–1.01) before, **0.54 (0.45–0.61)** in the ETF era; bear 0.67 → 0.57 |
| Holiday weekdays (NYSE holidays, 24 Dec–1 Jan) | 3.80 % vs 4.74 % on weekdays | 2.42 % vs 3.65 % | calmer than weekdays in every phase, least in a bull (4.21 vs 4.40 %); holiday weekends: 16 days in 6 years, too few |
| ±2 % / ±3 % from the open reached | 73 % / 51 % of days | 61 % / 36 % | 2021 bull: 93 % / 79 %; ETF-era bull 63 % / 39 % |
| EMA 9 / SMA 20 crossings, median | 17 a day | 17 a day | 16–17 in every phase and cycle year |
| Lateral share (2+ crossings in the last hour) | 12 % | 12 % | 10–13 % |
| Stop hunts / breakouts (proxy) | 66 % | 64 % | 60–67 % in every phase and day type but the holiday weekends (74 %, 16 days): the proxy does not separate them (see caveats) |
| Open's % levels vs controls | −0.1 pts (−0.6, +0.4) | −0.2 pts (−0.7, +0.3) | no phase shows a reaction; one cell (ETF-era bull, −0.7 pts) is below its controls, within what ~11 comparisons give by chance |
| Daily r with the Nasdaq-100 | +0.38 (+0.32, +0.44) | +0.43 (+0.37, +0.48) | bear +0.49, bull +0.33, recovery +0.30; bull +0.23 → **+0.41**; bear +0.52 → +0.43 |
| Daily r with the S&P 500 | +0.37 | +0.43 | follows the Nasdaq-100 within 0.05 everywhere |
| Beta to the Nasdaq-100 | 1.02 | 0.92 | bear 1.11, bull 0.89, recovery 0.75 |

## The cycle question

(Section 6 below; daily closes from 2016, so three cycles, two of them complete.)

| | 2016 cycle | 2020 cycle | 2024 cycle |
|---|---|---|---|
| Top: days after the halving | 525 (2017-12-16) | 546 (2021-11-08) | **534** (2025-10-06) |
| Fall from the top, low | −83 % in 364 days | −77 % in 378 days | **−65 % so far, 425 days** (low not known) |
| Year 1 return | +278 % | +547 % | **+33 %** |
| Year 2 return / deepest drawdown | +168 % / −70 % | −49 % / −57 % | −11 % / −50 % |
| Year 3: share of bear days | 76 % | 71 % | 65 % so far (+35 % recovery) |
| BTC volatility, years 1–3 [%/yr] | 59 / 104 / 69 | 66 / 74 / 59 | **50 / 43 / 47** |
| BTC / Nasdaq-100 volatility, years 1–3 | 5.5 / 6.3 / 3.2 | 2.8 / 3.1 / 2.1 | **2.0 / 2.6 / 1.7** |
| Weekly r with the Nasdaq-100, years 1–3 | +0.01 / +0.06 / −0.01 | +0.25 / +0.33 / +0.38 | +0.19 / **+0.44** / +0.24 (34 weeks) |
| A higher close later in the cycle | none | **2024-03-13 (73,072), before the halving** | — |

**Reading it.**
1. **The timing repeated a third time.** Tops at 525, 546 and 534 days after the halving, and a bear in cycle year 3 each time. The 2026 bear market is on the clock.
2. **The size shrank, in steps.** Each cycle's run-up, volatility and volatility relative to stocks is smaller than the last; the ETF era continues a trend that was already visible from the 2016 to the 2020 cycle. The 2020 cycle is also the first to make a new high *before* its halving (2024-03-13, two months after the ETFs opened), which pulled demand forward and may explain the weak year 1 that followed. That is a reading, not a test.
3. **More like a risk asset, not like one.** The correlation with US stocks has been moderate and steady (+0.33 to +0.49 a year since 2024) and BTC's volatility is the lowest relative to stocks it has been; but it is still about twice the Nasdaq-100's, and a −65 % fall is not what an index does.
4. **The bear is longer than the past ones.** 425 days from the top with the lowest close 15 days ago, against 364 and 378 days to the past lows. If the low is still ahead, this bear is both shallower and longer; the next months decide it.

## What can and cannot be concluded

- **Can:** the label and its agreement with the owner's reading (five of six years agree on the majority; the rule lags tops by weeks by design); that the ETF era's days are smaller, by about a quarter overall and nearly half in bull markets (intervals clear of 1); that the halving-to-top timing repeated; that this cycle's moves are the smallest so far.
- **Cannot:** *why*. The ETF era starts three months before the 2024 halving, so "ETF era" and "this cycle" are the same days: the ETFs, the market's growth, and the rate cycle (2022's hikes, the most stock-linked year, came before the ETFs) cannot be separated. The cycle comparison has **three cycles, two complete**: three tops at ~530 days is a pattern in three points, not a law, and nothing here says when the 2028 halving's top comes. Pre/post-ETF correlations overlap; only the bull-market correlation (+0.23 → +0.41) and the sizes differ clearly. One ETF-era bull and one ETF-era bear: a second ETF-era cycle is needed before any of this is a rule.

## Caveats and data

- **FRED did not answer on 2026-12-21** (every request timed out; the markets job's run that day had the same problem). The Nasdaq-100, the S&P 500 and BTC's daily history before the candles came from **Yahoo Finance's public chart** (^NDX, ^GSPC, BTC-USD; unofficial, as #217's gold), one request each, a generic User-Agent. Yahoo's BTC-USD agrees with Binance's 00:00 UTC close on the 2,191 shared days to a median +0.01 % (95 % of days within 0.25 %; daily moves r = 0.998). `adl-research cycle --refresh` asks FRED again (FRED first, Yahoo only if FRED fails); the store keeps which source each series came from.
- **The 6-year cross-asset history is in its own folder** (`research-data/cycle/`): the markets job's `cross_asset/` series were not touched.
- **The 2016 cycle is on daily closes only** (no 5-minute candles before 2020-12-21), and its drawdowns start from the highest close since 2014-12; the 2013 high (about 1,150) is not in the data, so 2016's phase labels are bull where a longer history might say recovery.
- **Incomplete days:** 2020-12-21 (the export starts at 19:35 UTC), 2020-12-25, 2021-02-11, 2021-03-06, 2021-04-20, 2021-04-25, 2021-08-13, 2021-09-29, 2023-03-24 (Binance maintenance gaps) and 2026-12-21 (today, partial) are left out of the per-day measures. Their 00:00 UTC closes are used where the candles have them (one day lacks one; the history fills it), so every day is labelled.
- **The stop-hunt measure is a proxy**: a 5-minute close beyond the last two hours' high or low, followed within 30 minutes by a close back past it. About two thirds of breakouts do that in every phase, era and day type, so the proxy is too loose to separate them; the 2026-12-20 note's 17 % / 25 % used a different, unrecorded definition. A stricter definition (a sweep beyond a day's extreme, as #204) is the next step if the stop-hunt question matters.
- **Overlapping intervals:** the block bootstrap (20-day blocks) respects runs of calm and wild days; the correlation intervals (Fisher) assume independent days. Many comparisons: read single cells with care.
- **The run.** The study ran twice: the first run's "cycle high" table took each cycle's highest close, which for the 2020 cycle is the pre-halving ETF high of 2024-03-13; the table now takes the highest close of the cycle's first two years and shows the later high beside it. Every other number in the two runs is identical (the code is deterministic and seeded). Total run time 13 s, one process under `nice -n 19`.

## Method

Code: `src/agentic_daytrade_lab/research/cycle.py` (the study), `cycle_label.py` (the label). Tests: `tests/test_research_cycle.py` (the clock, the rule and its 14-day confirmation, causality, the fetch with fixtures and no network, Binance over the history, the day types, the crossings against the bot's indicators, the breakouts, complete-day handling, the bootstrap, the command writing only its own store, and the weekly report's line).
Run it: `adl-research --root research-data cycle --report docs/research/halving-cycle.md` (fetches only the series the cycle store lacks; `--no-fetch`, `--refresh`).

| Step | What |
|---|---|
| Daily close | Binance spot 5-minute candles' close at 00:00 UTC (from 2020-12-21); the fetched daily history before. |
| Per-day measures | Complete UTC days (288 candles): range = (high − low) / open; realised volatility = √Σ(5-minute log moves²); EMA 9 / SMA 20 crossings (a zero keeps the sign, as `trading.pullback.crossings`); lateral share = candles with 2+ crossings in the last 12; breakouts and the stop-hunt proxy (above). |
| Day types | The 2026-12-20 split: weekday, weekend, holiday weekday, holiday weekend; holiday = an NYSE holiday (a weekday without an index close) or 24 Dec – 1 Jan (the bot's year-end window). |
| % levels | #231's event study (`open_levels`): the open's 0 / ±1 / ±2 / ±3 %, a reversal = 0.30 % of the level back before a 5-minute close beyond it; 3 controls a level 0.10–0.50 points away, seed 232. |
| Correlation | US trading days; BTC's close at 16:00 New York to the next; log moves; Pearson r with a Fisher interval; beta = cov / var. Weekly: the last US trading day of each week. |
| Ratios | ETF era / before, median over median, 95 % interval from a 2,000-draw moving-block bootstrap (20-day blocks). |
| Cycle years | Year k = the k-th 365.25 days after the halving; drawdown from the highest close since the halving; volatility = daily log moves' sd × √365 (Nasdaq-100: × √252). |

## Results (generated)

<!-- results:start -->
Sources: NASDAQ100: Yahoo Finance ^NDX (unofficial); SP500: Yahoo Finance ^GSPC (unofficial); BTC_HISTORY: Yahoo Finance BTC-USD (unofficial).

Data check: BTC's history (Yahoo Finance BTC-USD (unofficial)) against Binance's 00:00 UTC close on 2,191 shared days: median gap +0.01 %, 95 % of days within 0.25 %, daily moves r = 0.998.

### 1. The phase rule against the owner's reading

Share of the year's days in each confirmed phase (labels from the daily closes; 2026 to the last close).

| year | bull | correction | bear | recovery | the rule's majority | the owner |
|---|---|---|---|---|---|---|
| 2016 | 82 % | 18 % | 0 % | 0 % | bull |  |
| 2017 | 93 % | 7 % | 0 % | 0 % | bull |  |
| 2018 | 5 % | 18 % | 77 % | 0 % | bear |  |
| 2019 | 0 % | 0 % | 52 % | 48 % | bear |  |
| 2020 | 10 % | 0 % | 25 % | 64 % | recovery |  |
| 2021 | 62 % | 0 % | 25 % | 13 % | bull | bull |
| 2022 | 2 % | 0 % | 98 % | 0 % | bear | bear |
| 2023 | 0 % | 0 % | 20 % | 80 % | recovery | recovery |
| 2024 | 77 % | 4 % | 0 % | 19 % | bull | bull |
| 2025 | 90 % | 0 % | 10 % | 0 % | bull | half bull, then bear by December |
| 2026 | 0 % | 0 % | 76 % | 24 % | bear | bear |

**The phase's changes since the 2016 halving** (the day it was confirmed; 14 days after the raw phase changed):

| from | phase | BTC close | drawdown from the high |
|---|---|---|---|
| 2016-08-14 | correction | 570 | -26 % |
| 2016-10-20 | bull | 631 | -18 % |
| 2017-01-19 | correction | 899 | -22 % |
| 2017-02-13 | bull | 991 | -14 % |
| 2018-01-21 | correction | 11,600 | -41 % |
| 2018-03-27 | bear | 7,833 | -60 % |
| 2019-04-15 | recovery | 5,067 | -74 % |
| 2019-10-09 | bear | 8,596 | -56 % |
| 2020-02-10 | recovery | 9,857 | -49 % |
| 2020-03-21 | bear | 6,185 | -68 % |
| 2020-05-12 | recovery | 8,804 | -55 % |
| 2020-11-24 | bull | 19,107 | -2 % |
| 2021-06-03 | bear | 39,247 | -38 % |
| 2021-09-01 | recovery | 48,811 | -23 % |
| 2021-10-18 | bull | 62,010 | -2 % |
| 2022-01-10 | bear | 41,822 | -38 % |
| 2023-01-26 | recovery | 23,010 | -66 % |
| 2023-09-12 | bear | 25,840 | -62 % |
| 2023-10-29 | recovery | 34,526 | -49 % |
| 2024-03-10 | bull | 68,956 | 0 % |
| 2024-10-13 | correction | 62,870 | -14 % |
| 2024-10-27 | bull | 68,022 | -7 % |
| 2025-11-26 | bear | 90,484 | -27 % |
| 2026-09-01 | recovery | 77,439 | -38 % |
| 2026-11-25 | bear | 60,458 | -52 % |

**2025-2026 month by month** (the phase at each month's last close): 2025-01 bull, 2025-02 bull, 2025-03 bull, 2025-04 bull, 2025-05 bull, 2025-06 bull, 2025-07 bull, 2025-08 bull, 2025-09 bull, 2025-10 bull, 2025-11 bear, 2025-12 bear, 2026-01 bear, 2026-02 bear, 2026-03 bear, 2026-04 bear, 2026-05 bear, 2026-06 bear, 2026-07 bear, 2026-08 bear, 2026-09 recovery, 2026-10 recovery, 2026-11 bear, 2026-12 bear.

### 2. What changes with the phase (5-minute Binance spot candles)

2,182 complete UTC days, 2020-12-22 → 2026-12-20; 10 incomplete days left out (2020-12-21, 2020-12-25, 2021-02-11, 2021-03-06, 2021-04-20, 2021-04-25, 2021-08-13, 2021-09-29, 2023-03-24, 2026-12-21). The phase is the one known at the day's 00:00 UTC open (the day before's close).

| group | days | range p50 [%] | realised vol p50 [%/day] | EMA 9 / SMA 20 crossings p50 [/day] | lateral share | stop hunts / breakouts |
|---|---|---|---|---|---|---|
| all | 2,182 | 3.62 | 2.40 | 17 | 12 % | 65 % (21,292) |
| before the ETFs | 1,107 | 4.18 | 2.73 | 17 | 12 % | 66 % (10,660) |
| ETF era | 1,075 | 3.22 | 2.11 | 17 | 12 % | 64 % (10,632) |
| bull | 855 | 3.92 | 2.53 | 17 | 12 % | 65 % (8,481) |
| bull, before the ETFs | 243 | 6.09 | 4.09 | 17 | 12 % | 67 % (2,416) |
| bull, ETF era | 612 | 3.35 | 2.15 | 17 | 12 % | 64 % (6,065) |
| correction | 14 | 2.59 | 1.94 | 16 | 10 % | 60 % (142) |
| correction, ETF era | 14 | 2.59 | 1.94 | 16 | 10 % | 60 % (142) |
| bear | 821 | 3.67 | 2.53 | 17 | 12 % | 64 % (7,895) |
| bear, before the ETFs | 517 | 4.05 | 2.73 | 17 | 12 % | 66 % (4,920) |
| bear, ETF era | 304 | 3.19 | 2.11 | 17 | 12 % | 62 % (2,975) |
| recovery | 492 | 3.08 | 2.04 | 17 | 13 % | 65 % (4,774) |
| recovery, before the ETFs | 347 | 3.19 | 2.01 | 17 | 13 % | 65 % (3,324) |
| recovery, ETF era | 145 | 2.89 | 2.06 | 17 | 12 % | 64 % (1,450) |

**ETF era / before, same phase** (ratio of medians, 95 % interval from a 20-day block bootstrap):

| phase | range | realised vol | crossings |
|---|---|---|---|
| all | 0.77 (0.67, 0.88) | 0.77 (0.69, 0.86) | 1.00 (1.00, 1.00) |
| bull | 0.55 (0.43, 0.65) | 0.52 (0.42, 0.64) | 1.00 (0.94, 1.06) |
| correction | - | - | - |
| bear | 0.79 (0.64, 0.93) | 0.77 (0.63, 0.90) | 1.00 (0.94, 1.00) |
| recovery | 0.91 (0.72, 1.09) | 1.02 (0.83, 1.16) | 1.00 (0.94, 1.12) |

**By cycle year, 5-minute measures** (cycle 2020 from 2020-12-21; cycle 2024 to today):

| group | days | range p50 [%] | realised vol p50 [%/day] | EMA 9 / SMA 20 crossings p50 [/day] | lateral share | stop hunts / breakouts |
|---|---|---|---|---|---|---|
| cycle 2020, year 1 | 137 | 6.53 | 4.47 | 17 | 12 % | 66 % (1,372) |
| cycle 2020, year 2 | 363 | 4.92 | 3.24 | 17 | 12 % | 66 % (3,528) |
| cycle 2020, year 3 | 364 | 3.68 | 2.47 | 17 | 12 % | 64 % (3,392) |
| cycle 2020, year 4 | 344 | 2.84 | 1.84 | 17 | 12 % | 65 % (3,365) |
| cycle 2024, year 1 | 366 | 3.58 | 2.35 | 17 | 11 % | 64 % (3,593) |
| cycle 2024, year 2 | 365 | 2.93 | 1.93 | 17 | 12 % | 64 % (3,626) |
| cycle 2024, year 3 | 243 | 2.77 | 1.93 | 17 | 12 % | 63 % (2,416) |

### 3. Weekends and holidays (the 2026-12-20 split), by phase and era

Median high-low range [%] and stop hunts / breakouts (breakouts) per day type. Holiday = an NYSE holiday (a weekday without an index close) or 24 Dec - 1 Jan.

| group | weekday | weekend | holiday weekday | holiday weekend | weekend / weekday range |
|---|---|---|---|---|---|
| all | 4.10 · 65 % (14,370) · 1472 d | 2.45 · 65 % (5,915) · 608 d | 3.26 · 62 % (852) · 86 d | 2.10 · 74 % (155) · 16 d | 0.60 (0.48, 0.69) |
| before the ETFs | 4.74 · 66 % (7,174) · 744 d | 3.01 · 66 % (2,913) · 304 d | 3.80 · 62 % (459) · 47 d | 2.41 · 69 % (114) · 12 d | 0.64 (0.47, 0.83) |
| ETF era | 3.65 · 64 % (7,196) · 728 d | 2.00 · 63 % (3,002) · 304 d | 2.42 · 63 % (393) · 39 d | 1.27 · 85 % (41) · 4 d | 0.55 (0.47, 0.62) |
| bull | 4.40 · 65 % (5,710) · 575 d | 2.61 · 64 % (2,320) · 235 d | 4.21 · 65 % (381) · 38 d | 3.71 · 81 % (70) · 7 d | 0.59 (0.43, 0.84) |
| correction | 3.40 · 57 % (100) · 10 d | 1.71 · 67 % (42) · 4 d | - | - | - |
| bear | 4.13 · 65 % (5,337) · 554 d | 2.69 · 65 % (2,200) · 230 d | 2.20 · 59 % (304) · 31 d | 0.80 · 69 % (54) · 6 d | 0.65 (0.48, 0.83) |
| recovery | 3.69 · 64 % (3,223) · 333 d | 1.93 · 66 % (1,353) · 139 d | 3.29 · 62 % (167) · 17 d | 2.60 · 65 % (31) · 3 d | 0.52 (0.38, 0.65) |
| bull, before the ETFs | 6.50 · 67 % (1,589) · 158 d | 5.15 · 66 % (607) · 63 d | 5.02 · 64 % (171) · 17 d | 3.78 · 78 % (49) · 5 d | 0.79 (0.58, 1.01) |
| bull, ETF era | 3.77 · 64 % (4,121) · 417 d | 2.02 · 64 % (1,713) · 172 d | 2.69 · 66 % (210) · 21 d | 2.07 · 90 % (21) · 2 d | 0.54 (0.45, 0.61) |
| bear, before the ETFs | 4.57 · 66 % (3,360) · 353 d | 3.08 · 66 % (1,374) · 144 d | 2.51 · 59 % (152) · 16 d | 0.80 · 62 % (34) · 4 d | 0.67 (0.49, 0.85) |
| bear, ETF era | 3.56 · 63 % (1,977) · 201 d | 2.05 · 62 % (826) · 86 d | 2.14 · 59 % (152) · 15 d | 0.79 · 80 % (20) · 2 d | 0.57 (0.47, 0.84) |

### 4. The open's % levels (#231's 1 % grid), by phase and era

Reversal rate = reversals / (reversals + breaks) at the open's 0 / ±1 / ±2 / ±3 % (a reversal: 0.30 % of the level back from it before a 5-minute close beyond), against 3 controls per level 0.10-0.50 points away (seed 232). Reached = the day's high or low reached ±k % (either side).

| group | % levels (resolved) | controls (resolved) | difference, pts (95 % CI) | verdict | reached ±1 / ±2 / ±3 % |
|---|---|---|---|---|---|
| all | 25.0 % (79,733) | 25.2 % (233,611) | -0.2 (-0.5, +0.2) | no difference shown | 92 % / 68 % / 44 % |
| before the ETFs | 28.3 % (45,733) | 28.4 % (135,192) | -0.1 (-0.6, +0.4) | no difference shown | 93 % / 73 % / 51 % |
| ETF era | 20.5 % (34,000) | 20.8 % (98,419) | -0.2 (-0.7, +0.3) | no difference shown | 90 % / 61 % / 36 % |
| bull | 25.9 % (34,164) | 26.2 % (101,039) | -0.3 (-0.8, +0.3) | no difference shown | 93 % / 72 % / 50 % |
| correction | 15.8 % (423) | 18.0 % (1,082) | -2.2 (-6.3, +2.0) | no difference shown | 93 % / 57 % / 36 % |
| bear | 25.8 % (30,362) | 26.0 % (88,191) | -0.2 (-0.8, +0.4) | no difference shown | 92 % / 69 % / 42 % |
| recovery | 21.4 % (14,784) | 21.3 % (43,299) | +0.1 (-0.7, +0.9) | no difference shown | 88 % / 58 % / 35 % |
| bull, before the ETFs | 33.6 % (14,349) | 33.0 % (43,779) | +0.6 (-0.3, +1.5) | no difference shown | 100 % / 93 % / 79 % |
| bull, ETF era | 20.3 % (19,815) | 21.0 % (57,260) | -0.7 (-1.3, -0.0) | the % levels react less | 90 % / 63 % / 39 % |
| bear, before the ETFs | 27.8 % (20,858) | 28.1 % (60,904) | -0.3 (-1.0, +0.4) | no difference shown | 94 % / 74 % / 49 % |
| bear, ETF era | 21.3 % (9,504) | 21.2 % (27,287) | +0.1 (-0.8, +1.1) | no difference shown | 89 % / 61 % / 31 % |

### 5. BTC's daily correlation with the Nasdaq-100 and the S&P 500

Log moves on US trading days, BTC from US close (16:00 New York) to US close, so a Monday holds the weekend; Pearson r with a Fisher 95 % interval; beta to the Nasdaq-100 = cov / var. The phase is the one known at the day's open.

| group | days | r Nasdaq-100 (95 % CI) | r S&P 500 (95 % CI) | beta to the Nasdaq-100 |
|---|---|---|---|---|
| all | 1,505 | +0.40 (+0.35, +0.44) | +0.39 (+0.35, +0.44) | 0.97 |
| before the ETFs | 767 | +0.38 (+0.32, +0.44) | +0.37 (+0.31, +0.43) | 1.02 |
| ETF era | 738 | +0.43 (+0.37, +0.48) | +0.43 (+0.37, +0.49) | 0.92 |
| bull | 592 | +0.33 (+0.26, +0.40) | +0.33 (+0.26, +0.40) | 0.89 |
| correction | 10 | - | - | - |
| bear | 564 | +0.49 (+0.43, +0.55) | +0.48 (+0.41, +0.54) | 1.11 |
| recovery | 339 | +0.30 (+0.20, +0.40) | +0.31 (+0.21, +0.40) | 0.75 |
| bull, before the ETFs | 170 | +0.23 (+0.08, +0.36) | +0.25 (+0.10, +0.38) | 0.82 |
| bull, ETF era | 422 | +0.41 (+0.33, +0.49) | +0.41 (+0.32, +0.48) | 0.92 |
| bear, before the ETFs | 358 | +0.52 (+0.44, +0.59) | +0.49 (+0.41, +0.57) | 1.16 |
| bear, ETF era | 206 | +0.43 (+0.31, +0.53) | +0.46 (+0.34, +0.56) | 0.97 |
| 2020 | 7 | - | - | - |
| 2021 | 252 | +0.21 (+0.09, +0.33) | +0.22 (+0.10, +0.33) | 0.87 |
| 2022 | 251 | +0.60 (+0.52, +0.67) | +0.59 (+0.50, +0.66) | 1.17 |
| 2023 | 250 | +0.22 (+0.09, +0.33) | +0.20 (+0.07, +0.31) | 0.58 |
| 2024 | 252 | +0.33 (+0.22, +0.44) | +0.39 (+0.28, +0.49) | 1.02 |
| 2025 | 250 | +0.48 (+0.38, +0.57) | +0.43 (+0.33, +0.53) | 0.85 |
| 2026 | 243 | +0.49 (+0.38, +0.58) | +0.51 (+0.42, +0.60) | 0.93 |

### 6. The cycle question: each cycle year, 2016, 2020 and 2024 cycles (daily closes)

BTC's 00:00 UTC close (Binance from 2020-12-21, the fetched history before: see the data check). Drawdown = the deepest close below the highest close since the halving. Volatility = the daily log moves' standard deviation x sqrt(365) (the Nasdaq-100's x sqrt(252)). Weekly correlation: the last US trading day of each week, BTC's close that day against the Nasdaq-100's.

| cycle, year | days | BTC return | max drawdown from the cycle high | BTC vol [%/yr] | Nasdaq-100 vol [%/yr] | BTC / Nasdaq vol | weekly r with the Nasdaq-100 (weeks) | phases (bull / corr. / bear / rec.) |
|---|---|---|---|---|---|---|---|---|
| 2016, year 1 | 366 | +278 % | -33 % | 59 | 11 | 5.5 | +0.01 (-0.27, +0.28; 51) | 75 / 25 / 0 / 0 |
| 2016, year 2 | 365 | +168 % | -70 % | 104 | 16 | 6.3 | +0.06 (-0.22, +0.33; 52) | 53 / 18 / 29 / 0 |
| 2016, year 3 | 365 | +87 % | -83 % | 69 | 21 | 3.2 | -0.01 (-0.28, +0.27; 52) | 0 / 0 / 76 / 24 |
| 2016, year 4 | 306 | -30 % | -75 % | 85 | 36 | 2.4 | +0.29 (-0.01, +0.54; 43) | 0 / 0 / 57 / 43 |
| 2020, year 1 | 366 | +547 % | -25 % | 66 | 24 | 2.8 | +0.25 (-0.02, +0.49; 52) | 46 / 0 / 0 / 54 |
| 2020, year 2 | 365 | -49 % | -57 % | 74 | 24 | 3.1 | +0.33 (+0.06, +0.55; 52) | 29 / 0 / 58 / 13 |
| 2020, year 3 | 365 | -7 % | -77 % | 59 | 28 | 2.1 | +0.38 (+0.12, +0.59; 52) | 0 / 0 / 71 / 29 |
| 2020, year 4 | 344 | +137 % | -63 % | 47 | 16 | 2.8 | -0.11 (-0.38, +0.17; 49) | 12 / 0 / 14 / 74 |
| 2024, year 1 | 366 | +33 % | -28 % | 50 | 25 | 2.0 | +0.19 (-0.09, +0.44; 51) | 96 / 4 / 0 / 0 |
| 2024, year 2 | 365 | -11 % | -50 % | 43 | 17 | 2.6 | +0.44 (+0.19, +0.64; 52) | 60 / 0 / 40 / 0 |
| 2024, year 3 (to date) | 244 | -39 % | -65 % | 47 | 27 | 1.7 | +0.24 (-0.10, +0.54; 34) | 0 / 0 / 65 / 35 |

**The cycle's top and the low after it** (daily closes; the top = the highest close of the cycle's first two years):

| cycle | top (close) | days after the halving | lowest close after it | drawdown | days from the top | a higher close later in the cycle |
|---|---|---|---|---|---|---|
| 2016 | 2017-12-16 (19,497) | 525 | 2018-12-15 (3,237) | -83 % | 364 | none |
| 2020 | 2021-11-08 (67,526) | 546 | 2022-11-21 (15,781) | -77 % | 378 | 2024-03-13 (73,072) |
| 2024 | 2025-10-06 (124,659) | 534 | 2026-12-05 (43,079) (to 2026-12-20, the cycle is not over) | -65 % | 425 | none |
<!-- results:end -->
