# Is sigma calibrated by day type? (the owner, 2026-12-30)

**Research only, no rule change (tier: none).** Changing how σ is computed would be tier 2 or 3, and the owner decides. Nothing in `trading/` changed.

## The answer to the owner's question

**How σ is computed today.** `data/sigma.py`: σ = open × IV / √365, fixed at 00:00 UTC, with levels at ±1σ and ±2σ. The IV is the 0DTE at-the-money mark IV, from the option that expires at 08:00 UTC that day, so it has 8 hours left. The formula takes no account of the weekday, holidays or Christmas. Only the IV can.

**Does the IV already adjust by day type? Yes, mostly.** The 0DTE IV at midnight is lower on weekends. In the in-sample days, Saturday's IV was **0.48× the business days' IV** (95 % 0.38-0.59; 19 % against 39 % a year) and Sunday's 0.84× (0.57-1.28). Over all 0DTE days, the quiet days' IV was 0.88× and their realised volatility 0.74×. The option market already draws a tighter curve on the quiet days, which is what the owner asked for. **DVOL, a 30-day IV, does not adjust at all**: its weekend and Christmas IV is 0.98-1.00× the business days', while BTC realises 0.55× on Saturdays, 0.70× on Sundays and 0.63× over Christmas–New Year.

**How far off it is, by day type.** Measured as the day's high − low against the range that σ implies (1.00 = calibrated):

| day type | 0DTE σ (the bot's): ratio (95 %), n | DVOL proxy (2021-2026): ratio (95 %), n |
|---|---|---|
| all days | 1.11 (0.98-1.26), 75 | 0.84 (0.82-0.86), 2,100 |
| business days | 1.14 (0.98-1.32), 50 | 0.96 (0.93-0.99), 1,392 |
| Saturday | 1.15 (0.77-1.68), 11 **thin** | **0.50** (0.46-0.55), 301 |
| Sunday | 0.96 (0.79-1.14), 10 **thin** | **0.66** (0.62-0.71), 300 |
| US holiday | 0.69 (0.69-0.70), 2 **thin** | **0.65** (0.57-0.73), 56 |
| UK bank holiday | 0.70, 1 **thin** | **0.69** (0.61-0.77), 49 |
| Christmas–New Year (24 Dec-2 Jan) | 0.98 (0.76-1.35), 5 **thin** | **0.60** (0.53-0.66), 55 |
| expiry Friday | 0.96 (0.64-1.56), 3 **thin** | 0.89 (0.81-0.97), 70 |
| month-end | 0.87 (0.64-1.11), 2 **thin** | 0.91 (0.81-1.01), 69 |
| FOMC day | 0.59, 1 **thin** | 0.98 (0.90-1.08), 46 |
| repo quiet / normal / high | 1.03 / 1.16 / 1.10 (n 23 / 41 / 11) | **0.59** / 0.95 / 0.97 (n 657 / 1,115 / 328) |

- **The 0DTE σ shows no residual miscalibration by day type.** No day type's interval excludes 1, in sample or over all days. If anything it is a little *narrow* on a typical day: the range ratio is 1.11, and ±2σ is touched on 16 % of days against 9 % for a normal curve (fat tails). Part of the reason may be that its IV covers only 00:00-08:00 UTC (the Asian hours) and not the US session.
- **The owner's intuition holds for a σ built from DVOL.** That σ is 40-50 % too wide on weekends, holidays and over Christmas, and the long history shows it clearly. This matches `volatility-and-sigma.md` (weekend 0.55) and `weekend-sigma.md`.
- **Christmas is small in the 0DTE data.** There are 5 days: the 2026 window from 24 Dec, minus the days whose candles are incomplete. The recorder's history starts on 2026-12-18. The 2021-2025 Christmases exist only in the DVOL proxy.

**Does a calibrated σ improve the σ-defence lead? No.** Study 3's B3 (a wall within one range width of ±1/±2σ, defended) was rerun with the pre-registered calibrated σ in place of the raw one. Every calibration made it worse in sample and held out. The primary C1 (a multiplier per repo day type) went from 54 % to **50 %** held out: Δ −4.1 pp (−13.7 to +5.1), playbook +16.6 → +4.1 bp. Because the 0DTE multipliers are about 1.1, the levels move outwards, more decisions count as "near σ" (9 % → 13 %), and the extra ones are not defended. **Verdict: no** for C1, C2 and C3. The only positive number is C3 on the live rows, which use the DVOL σ: +4.4 pp (0.0 to +16.7), n 35, **thin**. That is one of 292 comparisons.

**Proposal (tier 2, the owner decides; nothing changes):** keep σ as it is. The 0DTE IV already does the day-type work. Do **not** use a DVOL-based σ anywhere without a day-type factor (about 0.5 on Saturdays, 0.65 on Sundays and holidays, 0.6 over Christmas). That applies to study 3's live rows, which use a DVOL σ today. Re-measure the 0DTE calibration when the recorder has a full Christmas and a few more months (Dec 2027, as `project-holiday-season-review` plans).

## The B3 result, raw σ against calibrated (held out from 2026-11-26)

| calibration | raw: hit, n, near σ, pb | calibrated: hit, n, near σ, pb | Δ hit (paired by day) | verdict |
|---|---|---|---|---|
| C1 per repo type | 54 %, 138, 9 %, +16.6 bp | 50 %, 229, 13 %, +4.1 bp | −4.1 pp (−13.7 to +5.1) | no |
| C2 weekday / Sat / Sun / holiday | 54 %, 138, 9 %, +16.6 bp | 47 %, 290, 16 %, −2.6 bp | −7.1 pp (−17.6 to +2.8) | no |
| C3 model (type + trailing range) | 54 %, 138, 9 %, +16.6 bp | 50 %, 229, 13 %, +4.1 bp | −4.1 pp (−13.7 to +5.1) | no |

In sample, C1 lost 7.0 pp (−13.6 to −2.0). C3 equals C1 on the backtest rows because its trailing-range coefficient was +0.008 (interval −0.57 to +0.74): the model reduced to the type multipliers. The touch-and-reverse rates at ±1σ (back inside 30 / 60 min after the touch) were 58 / 50 % raw and 65 / 57 % with C1 on the 0DTE days. These are 48 and 40 touches, so the counts are thin, and the comparison is not paired: the two sets touch on different days.

## Data and its gaps

- **0DTE σ, backtest:** 67 days (2026-10-09 → 2026-12-19), rebuilt as study 3 does it from the copied chains (the snapshot within 5 min after 00:00) and the 30 s series. The series is the perpetual on 80 days and Binance spot on 2.
- **0DTE σ, live:** the recorder's `data/sigma/BTC` (a read-only `docker cp`, 13 rows, 2026-12-18 → 12-30), with the monitor's cached 30 s candles. 8 days were used. 2026-12-18 is late beyond 1 h (its IV is from 16:16). 12-20 and 12-28 lack a complete day of candles, 12-30 is not over, and 12-18/19 are covered by the backtest.
- **The recorder against the rebuilt σ disagree on 2026-12-19:** IV 48.0 % recorded against 37.1 % rebuilt (the opens agree). This is one day and the cause is not known (the snapshot's timing or the strike). It should be checked before σ is studied finely.
- **DVOL proxy:** 2,100 complete days of Binance spot 5-minute candles (2021-03-25 → 2026-12-21, then 8 days of the monitor's perpetual candles), with DVOL at 00:00. DVOL after the store's last hour (2026-12-24) was fetched from Deribit's public API.
- **Macro days:** FOMC decision days only, hard-coded from the Fed's calendars. CPI and payrolls are not included: the repo has no macro calendar yet (E1).

## What would make this wrong

- **Small 0DTE sample.** 75 days, and 44 of them in sample. Every 0DTE type except business days and "repo normal" has n < 30. The 0DTE intervals are wide enough to hide a weekend effect of ±30 %. "No residual miscalibration" means none that can be seen at this n. It does not mean none exists.
- **One regime.** Oct-Dec 2026 is one steep bear market. The in-sample IV averaged 36 %, and the held-out days, a high-volatility December, averaged far more. A multiplier fitted on October-November may not carry over.
- **Many comparisons:** 292, so about 14 would look significant by chance.
- **The range ratio assumes Brownian motion.** Fat tails, the 8-hour expiry of the IV, and the open-to-close drift all move it. The coverage and touch columns show the same picture without that assumption.
- **The B3 outcome is study 1's barrier,** not a trade. The playbook column is the one-slice outcome net of fees.

## How to run it

```sh
docker cp adl-btc-monitor-1:/app/data/sigma /tmp/adl-sigma-cal/      # read-only copy of the recorder's σ
adl-research --root research-data sigma-calibration [--sigma-dir /tmp/adl-sigma-cal/sigma/BTC] [--no-dvol-fetch]
```

It needs study 3's cached rows (`adl-research direction-filters`). The pre-registered definitions are in the docstring of `src/agentic_daytrade_lab/research/sigma_calibration.py`, committed in b5119b6 before the first run. It stops at a load above 6.

<!-- sigma-calibration:start -->
## Sigma calibration by day type (2026-10-07 → 2026-12-19, the live days, and the DVOL proxy)

Held out from 2026-11-26. Bootstrap intervals: 2000 draws of the days. Counts under 30 are **thin**. Comparisons made: **292** (about 14 would look significant at 5 % by chance alone).

### 1. Calibration: the 0DTE ATM IV sigma (what the bot uses)

75 days, 2026-10-09 → 2026-12-29 (sources: atm-iv rebuilt (binance-spot), atm-iv rebuilt (deribit-perp), recorder). Range ratio: (high - low) / (1.596 x sigma), 1 when sigma is right. Close ratio: sqrt(mean(((close - open) / sigma)²)), 1 when sigma is right. IV and realised: annual %, realised = (high - low) / open / 1.596 x sqrt(365).

| day type | n | range ratio (95 %) | close ratio (95 %) | close in ±1 / ±2 sigma | touch ±1 / ±2 sigma | IV (annual) | realised | IV vs business days | realised vs business days |
|---|---|---|---|---|---|---|---|---|---|
| *normal / Brownian* | | 1.00 | 1.00 | 68 % / 95 % | 63 % / 9 % | | | 1.00 | 1.00 |
| all | 75 | **1.11** (0.98-1.26) | 1.22 (0.92-1.50) | 75 % / 89 % | 63 % / 16 % | 49 % | 52 % | 0.96 (0.80-1.15) | 0.92 (0.70-1.21) |
| business day | 50 | **1.14** (0.98-1.32) | 1.25 (0.94-1.56) | 70 % / 86 % | 62 % / 16 % | 51 % | 57 % | 1.00 (-) | 1.00 (-) |
| Saturday | 11 **thin** | **1.15** (0.77-1.68) | 1.46 (0.45-2.36) | 82 % / 91 % | 73 % / 18 % | 40 % | 41 % | 0.79 (0.41-1.44) | 0.71 (0.35-1.20) |
| Sunday | 10 **thin** | **0.96** (0.79-1.14) | 0.67 (0.50-0.81) | 90 % / 100 % | 50 % / 10 % | 48 % | 45 % | 0.94 (0.58-1.44) | 0.79 (0.47-1.23) |
| US holiday | 2 **thin** | **0.69** (0.69-0.70) | 0.34 (0.06-0.47) | 100 % / 100 % | 50 % / 0 % | 53 % | 37 % | 1.05 (0.89-1.22) | 0.65 (0.51-0.81) |
| UK bank holiday | 1 **thin** | **0.70** (-) | 0.47 (-) | 100 % / 100 % | 100 % / 0 % | 57 % | 40 % | 1.13 (-) | 0.70 (-) |
| Christmas-New Year | 5 **thin** | **0.98** (0.76-1.35) | 0.98 (0.38-1.53) | 80 % / 100 % | 100 % / 20 % | 47 % | 45 % | 0.91 (0.79-1.07) | 0.79 (0.55-1.15) |
| expiry Friday | 3 **thin** | **0.96** (0.64-1.56) | 0.41 (0.24-0.47) | 100 % / 100 % | 67 % / 0 % | 54 % | 49 % | 1.05 (0.85-1.26) | 0.85 (0.60-1.23) |
| month-end | 2 **thin** | **0.87** (0.64-1.11) | 0.25 (0.24-0.26) | 100 % / 100 % | 50 % / 0 % | 56 % | 47 % | 1.09 (0.94-1.28) | 0.83 (0.58-1.13) |
| FOMC day | 1 **thin** | **0.59** (-) | 0.29 (-) | 100 % / 100 % | 0 % / 0 % | 36 % | 21 % | 0.71 (-) | 0.37 (-) |
| repo: quiet | 23 **thin** | **1.03** (0.83-1.31) | 1.11 (0.54-1.73) | 87 % / 96 % | 61 % / 13 % | 45 % | 42 % | 0.88 (0.58-1.26) | 0.74 (0.49-1.09) |
| repo: normal | 41 | **1.16** (0.98-1.36) | 1.32 (0.96-1.64) | 66 % / 88 % | 66 % / 17 % | 50 % | 54 % | 0.98 (0.82-1.16) | 0.96 (0.73-1.25) |
| repo: high | 11 **thin** | **1.10** (0.79-1.51) | 1.02 (0.33-1.54) | 82 % / 82 % | 55 % / 18 % | 55 % | 67 % | 1.08 (0.81-1.38) | 1.17 (0.61-2.12) |

In sample only (the days the multipliers are fitted on):

| day type | n | range ratio (95 %) | close ratio (95 %) | close in ±1 / ±2 sigma | touch ±1 / ±2 sigma | IV (annual) | realised | IV vs business days | realised vs business days |
|---|---|---|---|---|---|---|---|---|---|
| *normal / Brownian* | | 1.00 | 1.00 | 68 % / 95 % | 63 % / 9 % | | | 1.00 | 1.00 |
| all | 44 | **1.10** (0.95-1.27) | 1.24 (0.84-1.61) | 75 % / 89 % | 55 % / 18 % | 36 % | 38 % | 0.91 (0.79-1.04) | 0.93 (0.75-1.15) |
| business day | 32 | **1.09** (0.93-1.25) | 1.18 (0.84-1.51) | 69 % / 88 % | 59 % / 16 % | 39 % | 41 % | 1.00 (-) | 1.00 (-) |
| Saturday | 6 **thin** | **1.32** (0.62-2.21) | 1.81 (0.23-3.10) | 83 % / 83 % | 50 % / 33 % | 19 % | 27 % | 0.48 (0.38-0.59) | 0.66 (0.25-1.31) |
| Sunday | 6 **thin** | **0.98** (0.72-1.23) | 0.73 (0.62-0.82) | 100 % / 100 % | 33 % / 17 % | 33 % | 33 % | 0.84 (0.57-1.28) | 0.80 (0.44-1.35) |
| US holiday | 0 | - | - | - | - | - | - | - | - |
| UK bank holiday | 0 | - | - | - | - | - | - | - | - |
| Christmas-New Year | 0 | - | - | - | - | - | - | - | - |
| expiry Friday | 1 **thin** | **0.64** (-) | 0.24 (-) | 100 % / 100 % | 0 % / 0 % | 60 % | 38 % | 1.52 (-) | 0.93 (-) |
| month-end | 1 **thin** | **0.64** (-) | 0.24 (-) | 100 % / 100 % | 0 % / 0 % | 60 % | 38 % | 1.52 (-) | 0.93 (-) |
| FOMC day | 1 **thin** | **0.59** (-) | 0.29 (-) | 100 % / 100 % | 0 % / 0 % | 36 % | 21 % | 0.92 (-) | 0.52 (-) |
| repo: quiet | 12 **thin** | **1.15** (0.77-1.65) | 1.38 (0.49-2.25) | 92 % / 92 % | 42 % / 25 % | 26 % | 30 % | 0.66 (0.49-0.93) | 0.73 (0.40-1.16) |
| repo: normal | 26 **thin** | **1.13** (0.96-1.33) | 1.24 (0.85-1.58) | 65 % / 88 % | 62 % / 15 % | 39 % | 43 % | 0.99 (0.87-1.13) | 1.03 (0.84-1.25) |
| repo: high | 6 **thin** | **0.89** (0.65-1.23) | 0.90 (0.25-1.49) | 83 % / 83 % | 50 % / 17 % | 41 % | 35 % | 1.04 (0.83-1.29) | 0.86 (0.61-1.20) |

**The fitted multipliers** (in sample):

- **C1** per repo type (quiet, normal, high): quiet **1.15** (n 12, 0.77-1.65); normal **1.13** (n 26, 0.96-1.33); high **0.89** (n 6, 0.65-1.23). Interval excludes 1: none.
- **C2** per business day, Saturday, Sunday, holiday weekday: business day **1.09** (n 32, 0.93-1.25); Saturday **1.32** (n 6, 0.62-2.21); Sunday **0.98** (n 6, 0.72-1.23); holiday weekday **1.10** (n 0, -) (fallback: all days). Interval excludes 1: none.
- **C3** r on the repo type and the trailing 7-day range, 44 in-sample days: a +1.123 (0.387-1.757), b_quiet +0.013 (-0.481-0.617), b_high -0.235 (-0.590-0.177), c_trailing +0.008 (-0.569-0.741).

### 1. Calibration: the DVOL proxy (open x DVOL / sqrt 365; a 30-day IV, labelled proxy)

2100 days, 2021-03-25 → 2026-12-29 (sources: dvol, dvol (perp live candles)). Range ratio: (high - low) / (1.596 x sigma), 1 when sigma is right. Close ratio: sqrt(mean(((close - open) / sigma)²)), 1 when sigma is right. IV and realised: annual %, realised = (high - low) / open / 1.596 x sqrt(365).

| day type | n | range ratio (95 %) | close ratio (95 %) | close in ±1 / ±2 sigma | touch ±1 / ±2 sigma | IV (annual) | realised | IV vs business days | realised vs business days |
|---|---|---|---|---|---|---|---|---|---|
| *normal / Brownian* | | 1.00 | 1.00 | 68 % / 95 % | 63 % / 9 % | | | 1.00 | 1.00 |
| all | 2100 | **0.84** (0.82-0.86) | 0.90 (0.86-0.94) | 80 % / 95 % | 41 % / 9 % | 59 % | 50 % | 1.00 (0.98-1.02) | 0.88 (0.84-0.92) |
| business day | 1392 | **0.96** (0.93-0.99) | 1.01 (0.96-1.07) | 75 % / 94 % | 51 % / 12 % | 60 % | 57 % | 1.00 (-) | 1.00 (-) |
| Saturday | 301 | **0.50** (0.46-0.55) | 0.48 (0.39-0.58) | 96 % / 99 % | 11 % / 2 % | 59 % | 31 % | 0.98 (0.94-1.02) | 0.55 (0.49-0.61) |
| Sunday | 300 | **0.66** (0.62-0.71) | 0.71 (0.62-0.79) | 86 % / 98 % | 23 % / 4 % | 59 % | 40 % | 0.98 (0.95-1.02) | 0.70 (0.64-0.76) |
| US holiday | 56 | **0.65** (0.57-0.73) | 0.64 (0.48-0.81) | 93 % / 98 % | 30 % / 5 % | 60 % | 40 % | 1.01 (0.93-1.10) | 0.70 (0.59-0.83) |
| UK bank holiday | 49 | **0.69** (0.61-0.77) | 0.69 (0.54-0.81) | 86 % / 100 % | 37 % / 2 % | 60 % | 42 % | 1.01 (0.93-1.10) | 0.74 (0.64-0.84) |
| Christmas-New Year | 55 | **0.60** (0.53-0.66) | 0.55 (0.43-0.66) | 91 % / 100 % | 24 % / 0 % | 60 % | 36 % | 1.00 (0.95-1.06) | 0.63 (0.55-0.72) |
| expiry Friday | 70 | **0.89** (0.81-0.97) | 0.81 (0.67-0.96) | 79 % / 100 % | 47 % / 7 % | 59 % | 53 % | 1.00 (0.92-1.07) | 0.93 (0.82-1.06) |
| month-end | 69 | **0.91** (0.81-1.01) | 0.87 (0.64-1.10) | 81 % / 97 % | 46 % / 7 % | 59 % | 53 % | 0.98 (0.91-1.06) | 0.93 (0.81-1.08) |
| FOMC day | 46 | **0.98** (0.90-1.08) | 0.93 (0.74-1.11) | 72 % / 98 % | 46 % / 9 % | 60 % | 60 % | 1.00 (0.91-1.09) | 1.07 (0.91-1.23) |
| repo: quiet | 657 | **0.59** (0.56-0.62) | 0.61 (0.55-0.67) | 91 % / 99 % | 18 % / 4 % | 59 % | 36 % | 0.99 (0.96-1.02) | 0.63 (0.59-0.67) |
| repo: normal | 1115 | **0.95** (0.92-0.98) | 1.00 (0.94-1.06) | 75 % / 94 % | 51 % / 11 % | 60 % | 56 % | 1.00 (0.98-1.03) | 0.99 (0.95-1.04) |
| repo: high | 328 | **0.97** (0.91-1.03) | 1.03 (0.92-1.13) | 74 % / 93 % | 51 % / 13 % | 59 % | 57 % | 0.99 (0.95-1.03) | 1.01 (0.93-1.08) |

In sample only (the days the multipliers are fitted on):

| day type | n | range ratio (95 %) | close ratio (95 %) | close in ±1 / ±2 sigma | touch ±1 / ±2 sigma | IV (annual) | realised | IV vs business days | realised vs business days |
|---|---|---|---|---|---|---|---|---|---|
| *normal / Brownian* | | 1.00 | 1.00 | 68 % / 95 % | 63 % / 9 % | | | 1.00 | 1.00 |
| all | 2067 | **0.84** (0.82-0.86) | 0.89 (0.85-0.94) | 80 % / 95 % | 40 % / 9 % | 59 % | 50 % | 1.00 (0.97-1.02) | 0.88 (0.84-0.92) |
| business day | 1373 | **0.96** (0.93-0.98) | 1.01 (0.95-1.06) | 75 % / 94 % | 51 % / 12 % | 60 % | 56 % | 1.00 (-) | 1.00 (-) |
| Saturday | 296 | **0.50** (0.46-0.55) | 0.48 (0.39-0.57) | 96 % / 99 % | 11 % / 2 % | 58 % | 31 % | 0.98 (0.94-1.02) | 0.54 (0.49-0.60) |
| Sunday | 295 | **0.66** (0.62-0.70) | 0.71 (0.62-0.79) | 86 % / 98 % | 23 % / 4 % | 58 % | 39 % | 0.98 (0.94-1.02) | 0.70 (0.64-0.76) |
| US holiday | 54 | **0.65** (0.56-0.74) | 0.65 (0.49-0.82) | 93 % / 98 % | 31 % / 6 % | 60 % | 40 % | 1.01 (0.93-1.11) | 0.71 (0.59-0.84) |
| UK bank holiday | 48 | **0.69** (0.61-0.78) | 0.69 (0.55-0.82) | 85 % / 100 % | 38 % / 2 % | 60 % | 42 % | 1.01 (0.93-1.09) | 0.74 (0.63-0.86) |
| Christmas-New Year | 50 | **0.58** (0.51-0.66) | 0.53 (0.41-0.64) | 92 % / 100 % | 24 % / 0 % | 59 % | 35 % | 1.00 (0.94-1.06) | 0.62 (0.54-0.71) |
| expiry Friday | 68 | **0.89** (0.80-0.97) | 0.82 (0.67-0.97) | 78 % / 100 % | 47 % / 7 % | 59 % | 53 % | 1.00 (0.93-1.07) | 0.94 (0.82-1.07) |
| month-end | 68 | **0.90** (0.81-1.01) | 0.88 (0.65-1.10) | 81 % / 97 % | 46 % / 7 % | 59 % | 53 % | 0.99 (0.92-1.06) | 0.94 (0.82-1.09) |
| FOMC day | 45 | **0.97** (0.88-1.07) | 0.90 (0.71-1.10) | 73 % / 98 % | 44 % / 7 % | 59 % | 59 % | 0.99 (0.90-1.08) | 1.05 (0.89-1.23) |
| repo: quiet | 645 | **0.59** (0.56-0.62) | 0.61 (0.55-0.67) | 91 % / 99 % | 18 % / 4 % | 59 % | 35 % | 0.98 (0.95-1.01) | 0.63 (0.58-0.67) |
| repo: normal | 1099 | **0.95** (0.92-0.98) | 0.99 (0.93-1.05) | 75 % / 94 % | 51 % / 11 % | 60 % | 56 % | 1.00 (0.98-1.03) | 0.99 (0.95-1.04) |
| repo: high | 323 | **0.96** (0.91-1.02) | 1.01 (0.91-1.12) | 74 % / 93 % | 51 % / 13 % | 59 % | 56 % | 0.99 (0.95-1.03) | 1.00 (0.93-1.08) |

**The fitted multipliers** (in sample):

- **C1** per repo type (quiet, normal, high): quiet **0.59** (n 645, 0.56-0.62); normal **0.95** (n 1099, 0.92-0.98); high **0.96** (n 323, 0.91-1.02). Interval excludes 1: quiet, normal.
- **C2** per business day, Saturday, Sunday, holiday weekday: business day **0.96** (n 1373, 0.93-0.98); Saturday **0.50** (n 296, 0.46-0.55); Sunday **0.66** (n 295, 0.62-0.70); holiday weekday **0.71** (n 103, 0.66-0.77). Interval excludes 1: business day, Saturday, Sunday, holiday weekday.
- **C3** r on the repo type and the trailing 7-day range, 2028 in-sample days: a +0.588 (0.500-0.675), b_quiet -0.364 (-0.404--0.324), b_high +0.012 (-0.050-0.069), c_trailing +0.434 (0.342-0.535).

### The recorder against the rebuilt 0DTE sigma (the days both exist)

| day | rebuilt open | rebuilt IV | recorder open | recorder IV |
|---|---|---|---|---|
| 2026-12-18 | 44,773.0 | 75.0 % | 44,773.0 | 56.6 % |
| 2026-12-19 | 45,703.0 | 37.1 % | 45,709.5 | 48.0 % |

### 3. The payoff: study 3's B3 (a wall within one width of ±1/±2 sigma, defended)

Backtest rows: the 0DTE ATM-IV sigma with the `0dte` multipliers. Live rows: the DVOL sigma with the `dvol` multipliers. hit = right / (right + wrong); near sigma = the share of the `wall` universe the variant keeps; pb = the one-slice playbook mean, net bp.

| calibration | sample | raw: hit (by day) n, near sigma, pb | calibrated: hit (by day) n, near sigma, pb | Δ hit (paired by day 95 %) | Δ pb bp (95 %) | verdict |
|---|---|---|---|---|---|---|
| C1 | in sample | 60 % (53-68 %) n 418, 18 %, -7.5 | 53 % (45-61 %) n 475, 18 %, -10.4 | -7.0 pp (-13.6 to -2.0) | -2.9 (-8.0-0.7) |  |
| C1 | held out | 54 % (40-69 %) n 138, 9 %, +16.6 | 50 % (40-61 %) n 229, 13 %, +4.1 | -4.1 pp (-13.7 to +5.1) | -12.6 (-39.4--1.0) | **no** |
| C1 | live | 53 % (9-85 %) n 36, 7 %, +2.5 | 48 % (31-74 %) n 62, 16 %, -4.5 | -4.4 pp (-29.6 to +32.5) | -7.0 (-33.5-13.2) |  |
| C2 | in sample | 60 % (53-68 %) n 418, 18 %, -7.5 | 55 % (45-65 %) n 381, 15 %, -8.8 | -5.7 pp (-12.3 to -0.1) | -1.3 (-5.0-1.9) |  |
| C2 | held out | 54 % (40-69 %) n 138, 9 %, +16.6 | 47 % (40-58 %) n 290, 16 %, -2.6 | -7.1 pp (-17.6 to +2.8) | -19.2 (-52.1--0.1) | **no** |
| C2 | live | 53 % (9-85 %) n 36, 7 %, +2.5 | 41 % (25-54 %) n 46, 12 %, -6.4 | -11.5 pp (-35.6 to +19.0) | -8.9 (-25.7-4.5) |  |
| C3 | in sample | 60 % (53-68 %) n 418, 18 %, -7.5 | 53 % (45-61 %) n 475, 18 %, -10.4 | -7.0 pp (-13.6 to -2.0) | -2.9 (-8.0-0.7) |  |
| C3 | held out | 54 % (40-69 %) n 138, 9 %, +16.6 | 50 % (40-61 %) n 229, 13 %, +4.1 | -4.1 pp (-13.7 to +5.1) | -12.6 (-39.4--1.0) | **no** |
| C3 | live | 53 % (9-85 %) n 36, 7 %, +2.5 | 57 % (20-86 %) n 35, 9 %, +4.8 | +4.4 pp (+0.0 to +16.7) | +2.3 (-3.5-7.1) |  |

### 3b. Touch and reverse at the sigma levels (raw against C1)

#### the 0DTE ATM IV sigma (what the bot uses)

| day type | level | raw: back in 30 / 60 min (touches) | calibrated (C1): back in 30 / 60 min (touches) |
|---|---|---|---|
| all | ±1 sigma | 58 % / 50 % (48/48) | 65 % / 57 % (40/40) |
| all | ±2 sigma | 50 % / 33 % (12/12 **thin**) | 40 % / 40 % (10/10 **thin**) |
| Saturday | ±1 sigma | 75 % / 75 % (8/8 **thin**) | 50 % / 50 % (6/6 **thin**) |
| Saturday | ±2 sigma | 50 % / 0 % (2/2 **thin**) | 0 % / 50 % (2/2 **thin**) |
| Sunday | ±1 sigma | 40 % / 40 % (5/5 **thin**) | 75 % / 75 % (4/4 **thin**) |
| Sunday | ±2 sigma | 100 % / 100 % (1/1 **thin**) | - / - (0/0 **thin**) |
| Christmas-New Year | ±1 sigma | 80 % / 60 % (5/5 **thin**) | 100 % / 0 % (1/1 **thin**) |
| Christmas-New Year | ±2 sigma | 0 % / 0 % (1/1 **thin**) | 100 % / 0 % (1/1 **thin**) |
| repo: quiet | ±1 sigma | 64 % / 64 % (14/14 **thin**) | 60 % / 60 % (10/10 **thin**) |
| repo: quiet | ±2 sigma | 67 % / 33 % (3/3 **thin**) | 0 % / 50 % (2/2 **thin**) |
| repo: normal | ±1 sigma | 56 % / 41 % (27/27 **thin**) | 65 % / 52 % (23/23 **thin**) |
| repo: normal | ±2 sigma | 43 % / 43 % (7/7 **thin**) | 50 % / 33 % (6/6 **thin**) |
| repo: high | ±1 sigma | 57 % / 57 % (7/7 **thin**) | 71 % / 71 % (7/7 **thin**) |
| repo: high | ±2 sigma | 50 % / 0 % (2/2 **thin**) | 50 % / 50 % (2/2 **thin**) |

#### the DVOL proxy (open x DVOL / sqrt 365; a 30-day IV, labelled proxy)

| day type | level | raw: back in 30 / 60 min (touches) | calibrated (C1): back in 30 / 60 min (touches) |
|---|---|---|---|
| all | ±1 sigma | 56 % / 57 % (873/858) | 57 % / 58 % (1158/1140) |
| all | ±2 sigma | 65 % / 58 % (188/182) | 62 % / 58 % (272/262) |
| Saturday | ±1 sigma | 51 % / 68 % (35/34) | 64 % / 57 % (118/115) |
| Saturday | ±2 sigma | 57 % / 43 % (7/7 **thin**) | 61 % / 55 % (23/22 **thin**) |
| Sunday | ±1 sigma | 52 % / 50 % (69/62) | 62 % / 63 % (188/179) |
| Sunday | ±2 sigma | 69 % / 54 % (13/13 **thin**) | 65 % / 41 % (51/46) |
| Christmas-New Year | ±1 sigma | 69 % / 62 % (13/13 **thin**) | 52 % / 52 % (21/21 **thin**) |
| Christmas-New Year | ±2 sigma | - / - (0/0 **thin**) | 0 % / - (1/0 **thin**) |
| repo: quiet | ±1 sigma | 51 % / 58 % (121/113) | 63 % / 61 % (342/330) |
| repo: quiet | ±2 sigma | 70 % / 57 % (23/23 **thin**) | 62 % / 48 % (82/75) |
| repo: normal | ±1 sigma | 59 % / 58 % (583/576) | 54 % / 56 % (635/630) |
| repo: normal | ±2 sigma | 62 % / 56 % (122/116) | 61 % / 62 % (144/141) |
| repo: high | ±1 sigma | 53 % / 53 % (169/169) | 54 % / 57 % (181/180) |
| repo: high | ±2 sigma | 70 % / 63 % (43/43) | 65 % / 63 % (46/46) |

### Data notes

- 0DTE backtest: 67 days with a rebuilt sigma, 67 of them complete; perpetual days 80, Binance spot 2 (of the 82 loaded).
- 0DTE live (the recorder): 13 rows, 8 used after the backtest; late beyond 1:00:00 left out: 2026-12-18; days without a complete 30 s day of candles: 2026-12-18, 2026-12-19, 2026-12-20, 2026-12-28, 2026-12-30.
- DVOL proxy: 2100 days (2021-03-25 → 2026-12-29), 8 of them from the monitor's candles.

<!-- sigma-calibration:end -->
