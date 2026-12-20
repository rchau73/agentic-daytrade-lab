# The day's sigma from DVOL against what BTC did (Study B, E5 M1 / M9)

**Questions.**
1. σ_day = open × DVOL / √365: how does it compare with the volatility BTC then realises?
2. How often does the day's high or low touch ±1σ and ±2σ, and how often does it *close* beyond?
3. What does intraday volatility look like by hour (UTC) and weekday?
4. The owner's question of 2026-12-19: **when a day is already beyond +1σ by midday, how often does it end beyond +1σ?** (trend-day persistence)

**Data.** 729 complete UTC days of 5-minute Binance spot BTCUSDT candles (2024-12-20 → 2026-12-18, the owner's export, imported with `adl-research import`), and Deribit's hourly BTC DVOL for the same two years (`adl-research dvol`, public API).
σ_day uses the DVOL of the **last hourly candle closed by 00:00 UTC**, so it is known at the open (the tests check that the candle opening at 00:00 is not used).

## Headline

| | n | result | a random walk with that σ |
|---|---|---|---|
| realised vol ÷ σ_day (DVOL), median | 729 days | **0.88** (mean 0.91) | 1.00 |
| realised vol ÷ σ_day on **weekends**, median | 208 | **0.55** | 1.00 |
| high or low touches ±1σ | 729 | **47.6 %** | 62.9 % |
| closes beyond ±1σ | 729 | **22.2 %** | 31.7 % |
| touches ±2σ | 729 | **10.0 %** | 9.1 % |
| closes beyond ±2σ | 729 | **5.3 %** | 4.6 % |
| touches **both** +1σ and −1σ | 729 | **1.9 %** | - |
| beyond ±1σ at 12:00 UTC → ends beyond it | 52 | **65 %** [52–77] | 66 % |
| beyond +1σ at 12:00 UTC → ends beyond +1σ | 21 | **76 %** [55–89] | 66 % |
| beyond ±1σ at 16:00 UTC → ends beyond it | 129 | **78 %** [70–84] | 72 % |

**Answer to the owner's question.** Of the 21 days that were already above +1σ at 12:00 UTC, **16 (76 %, 95 % CI 55–89 %) ended above +1σ**, against a 10.6 % base rate for any day.
Below −1σ at noon it was 18 of 31 (58 %); both sides pooled, 34 of 52 (65 %).
That is **what a random walk does** (66 %): a day that is already 1σ away with half the day left usually stays there.
There is no extra "trend-day" persistence at noon that the sample can show. At 16:00 the upside case (86 %, n = 56, interval 74–93 %) sits just above the random walk's 72 %; it is one of nine such comparisons, so treat it as a lead to re-test, not a finding.
What *is* reliable: a day beyond ±1σ at noon **ended on the same side of the open in 94 %** of cases and **came back to the open only 13.5 %** of the time (a random walk would come back on 7.9 % of such days: slightly more days revert than chance alone, but still few).
So: do not fade a day that is beyond 1σ by midday back to the open.

## What this suggests for the bot

- **σ from DVOL is ~12 % too wide on a typical day, and ~45 % too wide on weekends.** Saturday realised ÷ σ is 0.47 (touch ±1σ on only 13.5 % of Saturdays). Anything sized in σ (wall-range width, the "close" threshold, stops) should use a **weekend factor ≈ 0.55** or a realised-vol σ. The 20-day realised σ is unbiased (median ratio 0.99) but has fatter tails; a blend is the M1 baseline to beat.
- **±1σ is an edge, ±2σ is a tail.** The day touches ±1σ less often than a random walk would (48 % vs 63 %) but ±2σ as often or more (10 % vs 9 %): fat tails. A fade at ±1σ is in the body of the distribution; a day that breaks through to 2σ is the 1-in-10 trend day the runner exists for.
- **A day almost never touches both ±1σ (1.9 %).** After one side is hit, the other side is not a realistic target that day.
- **Volatility clock:** the quiet hours are **03–11 UTC** (0.73–0.83 of the average hour), the peak is **13–16 UTC** (US open, 14 UTC at 1.47×), with a second bump at **21 UTC** (US close). Weekend hours are flatter (mostly 0.6–0.9× the average hour, no US-open peak). Time stops and "no +0.5R within M bars" should be measured in volatility time, not clock time: the same M is about twice as long in volatility at 04 UTC as at 14 UTC.
- **Midday persistence is arithmetic, not a signal.** Use "beyond 1σ at noon" to *forbid* fades toward the open (13.5 % come back), not to *add* trend trades.

## Caveats

- **Spot, not the perpetual.** The candles are Binance spot (≈ +30 USD over Deribit's perpetual); DVOL is Deribit's 30-day implied volatility, not a 0DTE IV. The playbook's live σ (#85) uses the 0DTE at-the-money IV, which can differ from DVOL, especially around events.
- **Two years, one regime mix.** 408 days at DVOL ≤ 45, 311 at 45–70 and only **10 days above 70**: nothing can be said about high-vol regimes.
- The ±1σ/±2σ "random walk" columns assume the σ is right; since DVOL overstates realised volatility, part of the shortfall at ±1σ is the bias, not mean reversion. With σ from realised volatility, ±1σ touches are 56.5 % (vs 63 %) and ±2σ touches 16 % (vs 9 %): fat tails remain.
- Persistence samples are small (21–73 days per side and checkpoint); the 95 % intervals are Wilson intervals.
- Day boundaries are 00:00 UTC (the book's day, C8).

## Method

Code: `src/agentic_daytrade_lab/research/volatility.py`; tests: `tests/test_research_store.py` (the pure parts on hand-made days).
Run it: `adl-research --root research-data volatility --report docs/research/volatility-and-sigma.md` (rewrites the block below).

| Step | What |
|---|---|
| Days | Complete UTC days only (288 five-minute bars). |
| σ_day | open × DVOL / 100 / √365, the DVOL of the last hourly candle closed by 00:00 UTC. |
| σ_rv | open × the standard deviation of the previous 20 days' close-to-close log returns. |
| Realised volatility | open × √(Σ squared 5-minute log returns), the first return from the open. |
| Touches | the day's high ≥ open + kσ, low ≤ open − kσ; "close beyond" uses the 23:55 bar's close. |
| Random walk | driftless Brownian motion with exactly σ: one-sided touch 2(1 − Φ(k)); either side 1 − P(staying inside ±k) (the series for a two-sided barrier); close beyond 2(1 − Φ(k)). |
| Hour profile | per hour, √(mean over days of the hour's summed squared 5-minute returns), and the median day. |
| Persistence | the close of the 5-minute bar ending at 08:00, 12:00 or 16:00 UTC beyond ±1σ, then where the day closed; "came back to the open" = the low (high) after the checkpoint reached the open. The random-walk column integrates over where the walk is at the checkpoint, given it is beyond 1σ. |

<!-- results:start -->
Data: 729 complete UTC days of 5-minute Binance spot candles, 2024-12-20 → 2026-12-18; 729 with a DVOL known at 00:00 UTC.

### Implied vs realised

| measure (in sigma_day) | median | mean | p10 | p90 | random walk |
|---|---|---|---|---|---|
| realised vol / sigma_day (DVOL) | 0.88 | 0.91 | 0.47 | 1.32 | 1.00 |
| realised vol / sigma_rv (20-day) | 0.99 | 1.06 | 0.53 | 1.62 | 1.00 |
| abs(close - open) / sigma_day | 0.50 | 0.68 | 0.07 | 1.46 | median 0.67, mean 0.80 |
| (high - low) / sigma_day | 1.29 | 1.44 | 0.63 | 2.38 | median ≈ 1.5, mean 1.60 |

### Touches and closes beyond ±1 sigma / ±2 sigma (sigma_day from DVOL)

n = 729 days

| event | observed | random walk with that sigma |
|---|---|---|
| high ≥ open + 1 sigma | 21.9 % | 31.7 % |
| low ≤ open - 1 sigma | 27.6 % | 31.7 % |
| either touched ±1 sigma | 47.6 % | 62.9 % |
| both touched ±1 sigma | 1.9 % | - |
| close beyond ±1 sigma | 22.2 % | 31.7 % |
| close ≥ open + 1 sigma | 10.6 % | 15.9 % |
| close ≤ open - 1 sigma | 11.7 % | 15.9 % |
| high ≥ open + 2 sigma | 4.3 % | 4.6 % |
| low ≤ open - 2 sigma | 5.8 % | 4.6 % |
| either touched ±2 sigma | 10.0 % | 9.1 % |
| both touched ±2 sigma | 0.0 % | - |
| close beyond ±2 sigma | 5.3 % | 4.6 % |
| close ≥ open + 2 sigma | 2.7 % | 2.3 % |
| close ≤ open - 2 sigma | 2.6 % | 2.3 % |

Same with sigma from the 20-day realised volatility (sigma_rv):

n = 708 days

| event | observed | random walk with that sigma |
|---|---|---|
| high ≥ open + 1 sigma | 27.1 % | 31.7 % |
| low ≤ open - 1 sigma | 31.9 % | 31.7 % |
| either touched ±1 sigma | 56.5 % | 62.9 % |
| both touched ±1 sigma | 2.5 % | - |
| close beyond ±1 sigma | 26.6 % | 31.7 % |
| close ≥ open + 1 sigma | 13.3 % | 15.9 % |
| close ≤ open - 1 sigma | 13.3 % | 15.9 % |
| high ≥ open + 2 sigma | 6.6 % | 4.6 % |
| low ≤ open - 2 sigma | 9.5 % | 4.6 % |
| either touched ±2 sigma | 16.0 % | 9.1 % |
| both touched ±2 sigma | 0.1 % | - |
| close beyond ±2 sigma | 8.2 % | 4.6 % |
| close ≥ open + 2 sigma | 4.0 % | 2.3 % |
| close ≤ open - 2 sigma | 4.2 % | 2.3 % |

### By volatility regime (DVOL at 00:00)

| group | days | realised / sigma (median) | touch ±1 sigma | close beyond ±1 sigma | touch ±2 sigma | close beyond ±2 sigma |
|---|---|---|---|---|---|---|
| DVOL 45-70 | 311 | 0.92 | 49.5 % | 23.2 % | 11.3 % | 4.8 % |
| DVOL >70 | 10 | 1.02 | 80.0 % | 40.0 % | 30.0 % | 20.0 % |
| DVOL ≤45 | 408 | 0.83 | 45.3 % | 21.1 % | 8.6 % | 5.4 % |

### Weekdays and weekends

| group | days | realised / sigma (median) | touch ±1 sigma | close beyond ±1 sigma | touch ±2 sigma | close beyond ±2 sigma |
|---|---|---|---|---|---|---|
| weekday | 521 | 0.94 | 57.4 % | 27.3 % | 12.5 % | 6.5 % |
| weekend | 208 | 0.55 | 23.1 % | 9.6 % | 3.8 % | 2.4 % |

| weekday | days | realised vol [bp] | high-low [bp] | realised / sigma_day | touch ±1 sigma | close beyond ±1 sigma |
|---|---|---|---|---|---|---|
| Mon | 104 | 251 | 395 | 0.95 | 61.5 % | 26.0 % |
| Tue | 104 | 234 | 375 | 0.94 | 55.8 % | 23.1 % |
| Wed | 104 | 235 | 370 | 0.92 | 49.0 % | 28.8 % |
| Thu | 104 | 241 | 384 | 0.92 | 60.6 % | 28.8 % |
| Fri | 105 | 259 | 420 | 0.95 | 60.0 % | 29.5 % |
| Sat | 104 | 142 | 202 | 0.47 | 13.5 % | 1.9 % |
| Sun | 104 | 178 | 290 | 0.67 | 32.7 % | 17.3 % |

### By year

| group | days | realised / sigma (median) | touch ±1 sigma | close beyond ±1 sigma | touch ±2 sigma | close beyond ±2 sigma |
|---|---|---|---|---|---|---|
| 2024 | 12 | 0.81 | 41.7 % | 16.7 % | 0.0 % | 0.0 % |
| 2025 | 365 | 0.82 | 45.8 % | 21.6 % | 9.3 % | 4.1 % |
| 2026 | 352 | 0.93 | 49.7 % | 23.0 % | 11.1 % | 6.8 % |

### Intraday realised volatility by hour (UTC)

Realised volatility of the hour, bp (root of the mean of the hour's summed squared 5-minute log returns); index = vs the average hour of all days.

| hour UTC | all days [bp] | index | median day [bp] | weekdays [bp] | weekends [bp] | bar |
|---|---|---|---|---|---|---|
| 00 | 51.3 | 1.01 | 33.5 | 55.9 | 37.5 | ██████████ |
| 01 | 52.9 | 1.04 | 35.3 | 58.0 | 37.3 | ██████████ |
| 02 | 47.2 | 0.93 | 32.7 | 49.9 | 40.0 | █████████ |
| 03 | 41.1 | 0.81 | 28.0 | 43.0 | 35.8 | ████████ |
| 04 | 38.0 | 0.75 | 26.2 | 39.6 | 33.6 | ███████ |
| 05 | 37.1 | 0.73 | 27.0 | 39.1 | 31.5 | ███████ |
| 06 | 39.5 | 0.78 | 25.5 | 42.1 | 32.2 | ████████ |
| 07 | 40.3 | 0.79 | 27.1 | 43.6 | 30.8 | ████████ |
| 08 | 42.5 | 0.83 | 29.3 | 45.8 | 32.6 | ████████ |
| 09 | 41.2 | 0.81 | 27.5 | 44.3 | 32.3 | ████████ |
| 10 | 42.3 | 0.83 | 26.1 | 39.5 | 48.7 | ████████ |
| 11 | 40.3 | 0.79 | 26.6 | 43.4 | 31.2 | ████████ |
| 12 | 49.5 | 0.97 | 31.3 | 52.0 | 42.7 | ██████████ |
| 13 | 62.8 | 1.23 | 45.5 | 68.9 | 43.6 | ████████████ |
| 14 | 74.6 | 1.47 | 56.3 | 84.2 | 41.5 | ███████████████ |
| 15 | 69.6 | 1.37 | 47.4 | 77.9 | 42.1 | ██████████████ |
| 16 | 58.0 | 1.14 | 42.9 | 62.3 | 45.3 | ███████████ |
| 17 | 58.4 | 1.15 | 39.3 | 63.3 | 43.8 | ███████████ |
| 18 | 52.4 | 1.03 | 35.2 | 57.8 | 35.2 | ██████████ |
| 19 | 47.8 | 0.94 | 33.8 | 52.1 | 34.7 | █████████ |
| 20 | 50.6 | 1.00 | 32.1 | 55.8 | 34.2 | ██████████ |
| 21 | 59.3 | 1.17 | 30.8 | 65.2 | 40.9 | ████████████ |
| 22 | 50.9 | 1.00 | 32.4 | 48.5 | 56.5 | ██████████ |
| 23 | 50.6 | 1.00 | 29.4 | 49.8 | 52.7 | ██████████ |

### Trend-day persistence: beyond 1 sigma by a checkpoint, where does the day end?

| condition | days | end beyond that 1 sigma [95 % CI] | random walk | end beyond the open (same side) | random walk | end beyond 2 sigma | came back to the open after | random walk |
|---|---|---|---|---|---|---|---|---|
| 08:00 at ≥ +1 sigma | 8 | 50.0 % [22-78] | 60.8 % | 87.5 % | 92.9 % | 25.0 % | 25.0 % | 14.2 % |
| 08:00 at ≤ -1 sigma | 22 | 50.0 % [31-69] | 60.8 % | 86.4 % | 92.9 % | 22.7 % | 18.2 % | 14.2 % |
| 08:00 beyond ±1 sigma (both, pooled) | 30 | 50.0 % [33-67] | 60.8 % | 86.7 % | 92.9 % | 23.3 % | 20.0 % | 14.2 % |
| touched ±1 sigma before 08:00 (pooled) | 90 | 38.9 % [29-49] | | 80.0 % | | 15.6 % | 34.4 % | |
| 12:00 at ≥ +1 sigma | 21 | 76.2 % [55-89] | 66.0 % | 95.2 % | 96.1 % | 38.1 % | 14.3 % | 7.9 % |
| 12:00 at ≤ -1 sigma | 31 | 58.1 % [41-74] | 66.0 % | 93.5 % | 96.1 % | 16.1 % | 12.9 % | 7.9 % |
| 12:00 beyond ±1 sigma (both, pooled) | 52 | 65.4 % [52-77] | 66.0 % | 94.2 % | 96.1 % | 25.0 % | 13.5 % | 7.9 % |
| touched ±1 sigma before 12:00 (pooled) | 133 | 43.6 % [35-52] | | 83.5 % | | 14.3 % | 30.1 % | |
| 16:00 at ≥ +1 sigma | 56 | 85.7 % [74-93] | 71.8 % | 96.4 % | 98.5 % | 28.6 % | 5.4 % | 3.0 % |
| 16:00 at ≤ -1 sigma | 73 | 71.2 % [60-80] | 71.8 % | 98.6 % | 98.5 % | 19.2 % | 1.4 % | 3.0 % |
| 16:00 beyond ±1 sigma (both, pooled) | 129 | 77.5 % [70-84] | 71.8 % | 97.7 % | 98.5 % | 23.3 % | 3.1 % | 3.0 % |
| touched ±1 sigma before 16:00 (pooled) | 249 | 46.6 % [40-53] | | 86.7 % | | 14.1 % | 20.9 % | |

Base rate: any day closes beyond ±1 sigma in 22.2 % of days.
<!-- results:end -->
