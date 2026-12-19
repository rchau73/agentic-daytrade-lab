# Does a bigger wall nearby pull the price through the first wall? (#145, E5)

**Question.** At a wall's range, does defence fail more often when the next wall on the same side is much bigger (open interest, gamma) and close, so the price continues to it instead of reversing?

**Origin.** On 2026-12-18 BTC rose from the open to the 45,500 call wall (OI about $75M), where the playbook sells.
A much larger call wall sat close above, at 46,000 (OI about $257M, 3.4× the first).
The price ran through 45,500 (a 5-minute close above its range at 13:25 BRT) toward 46,000, with a high of 45,965 at 15:30 BRT.
The owner's reading: the bigger wall "pulled the price because it had more interest".
The mechanism to check is pinning: in positive gamma, dealers' hedging pulls the price toward the strike with the most gamma near expiry.

**Status: too few cases to conclude.**
The study has not yet run on the recorded history (see "How to run it").
This is a hypothesis to test, not a rule. Until the "next wall ≥ 2× the first" comparison shows a 95 % interval below zero with at least 30 resolved cases on each side, nothing here changes the playbook; it would complement the trend-continuation rule (#143) only through the owner (tier 2).

## Method

Code: `src/agentic_daytrade_lab/research/wall_magnet.py`. Tests on fixtures: `tests/test_research_wall_magnet.py`. Same package, readers, look-ahead rules and sample-size convention as the open % levels study (#157).

| Step | What |
|---|---|
| The walls | The walls row known at the touch: the newest one stamped **before the touch candle opened**. Every ranked wall of each side (ranks 1–3, #84/#104) is watched; a row written before #84 gives its main walls. The walls of a side are ordered outward from the price (calls up, puts down). |
| A touch | A 5-minute candle reaches the range's near border from outside: a call range's low from below (the close before it under the low, the candle's high at or above it); a put range's high from above. After the outcome, the next touch of the same strike is looked for. |
| First and next wall | The first wall is the touched one; the next wall is the next one out on the same side in the same row (none if it is the last ranked wall). |
| Recorded per case | Both walls' strike, rank, open interest (BTC, and USD at the row's spot), gamma exposure (USD); the OI ratio and gex ratio (next / first); the distance between the strikes in USD, % of the first strike and in the day's σ; the regime, the flip, the hours to expiry, the day type; the trend state at the touch; the outcome, and whether the next wall was reached. |
| Defended | The price comes back at least **one range width** (the range's high − low at the touch: 0.2 / 0.4 / 0.6 % of the strike by day type) from the furthest point it reached since the touch, before a break. |
| Broken | A 5-minute close beyond the **far border** (a call range's high, a put range's low). The touch candle's own close counts. |
| Unresolved | Neither by the end of the UTC day: counted, left out of the rates. |
| Next wall reached | A candle from the touch on, the same UTC day, reaches the next wall's range (its near border). 2026-12-18's high 45,965 is inside the 46,000 range, so it counts. |
| Trend at the touch (#143) | From the 5-minute candles closed before the touch candle opened (the day before warms the indicators up): EMA 9 − SMA 20 against the mean body of the last 5 candles, toward the wall (up for a call range, down for a put range); RSI 14 in #143's band (50–70 up, 30–50 down); the close before the touch past the last 5/5 swing known by then. **Flow**, #143's fourth condition, is not in the candles and is left out. |
| Defence rate | Defended / (defended + broken), per bucket, with a 95 % **Wilson** interval (honest at small n). Below **30 resolved cases** a bucket says "too few cases to conclude". |
| Buckets | Next/first OI ratio and gex ratio (< 1, 1–2, 2–4, > 4); distance (< 0.5, 0.5–1, 1–2, ≥ 2 % of the first strike; < 0.5, 0.5–1, ≥ 1 σ); side; regime; hours to expiry (< 4, 4–12, ≥ 12); day type; trend. |
| The hypothesis' test | The defence rate with the next wall ≥ 2× the first (OI) minus the rate with it < 2×, with a 95 % interval (normal approximation, as #157). Below zero supports the magnet. |
| Logistic model | P(broken) from four features: log2 OI ratio, distance %, hours to expiry, trend toward the wall (standardised, small L2 penalty). Fitted only with **≥ 100 usable resolved cases and ≥ 40 of each outcome** (10 per feature); otherwise the report says so with n. **Walk-forward by day**: each day is predicted by a model fitted on the earlier days only (at least 50 cases), and its log loss and Brier score are compared with the base rate of those earlier days. The full-sample weights are printed for reading only. |

**No look-ahead.**
- Both walls, the regime, the flip and the expiry come from the row stamped before the touch candle opened; a row stamped at its start was fetched after it opened. The tests change the 15:00 row on 2026-12-18 and the case does not move; change the 14:30 row and it does.
- The σ is used only when known before the touch candle opened: a late σ (#119) is unknown before its `iv_at`.
- The trend uses candles closed before the touch candle opened (the averages are causal) and swings known by then (`known_at`). The tests change the touch candle and the trend does not move.
- Only the outcome and "next wall reached" look forward, as they must; the tests check that changing what comes after a touch changes its outcome and nothing else.

**Intrabar order.**
- A candle's high and low come before its close: a candle that comes back one width and then closes beyond the far border counts as **defended**.
- The reversal is measured from the extreme of the candles before it, so one candle's own high and low (whose order is unknown) are never a reversal by themselves.

## The 2026-12-18 case (fixture)

Built from the owner's numbers (`test_scenario_the_2026_12_18_case_is_in_the_table`): a Friday, so a "high" day with ranges of ±0.30 %; call walls 45,500 (rank 1, OI 75M USD) and 46,000 (rank 2, OI 257M USD); positive gamma, flip 44,500; the price touches the 45,500 range (45,363.5–45,636.5) at 15:00 UTC, closes above it at 16:25 UTC (13:25 BRT) and makes the day's high 45,965 at 18:30 UTC (15:30 BRT).
The candles between those points and the gamma exposures are invented (the owner gave no gamma; the fixture's gex ratio of 0.5 is illustrative).

| Touch (UTC) | Side | First wall | First OI | Next wall | Next OI | OI ratio | Distance | Regime | To expiry | Day type | Outcome |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-18 15:00 | call | 45,500 (#1) | 75M | 46,000 (#2) | 257M | 3.4× | 500 USD / 1.10 % / 0.53 σ | POSITIVE/PINNING | 17.0 h | high | broken, next wall reached |

## Caveats

- **The sample is tiny.** A few recorded days and a handful of touches a day; the high-ratio buckets (> 4) are rare. Most buckets will stay under 30 for weeks, and the model will say "not fitted".
- **Touches are not independent.** Touches of one day share its trend, and the ranges of ranks 1–3 can be touched in one move, so the intervals are narrower than the truth. A day-clustered bootstrap is the next step once there are enough days.
- **Many buckets, many comparisons.** About 40 buckets at 95 % each: one may look different by chance. The single pre-registered test is the "≥ 2× vs < 2×" comparison.
- **OI and gamma come from the 0DTE chain only.** A bigger wall on a later expiry is not seen.
- **The next wall must be ranked.** A strike with a big OI but less than 25 % of the rank-1 gamma (`MIN_NEXT_WALL_SHARE`) is not in the row, so the case shows no next wall.
- **The defence needs a full range width back; the break only a close past the far border.** So the absolute rates lean to "broken" or "defended" depending on the day type's width; compare buckets, not absolute rates.
- **Flow is missing from the trend state**, so "trend + RSI + past the swing" is #143 without its flow gate.
- **5-minute resolution.** Wicks and reversals inside one candle are not seen.

## Pipeline check on a synthetic random walk (not a result)

A random walk with random wall sizes has no magnet by construction, so the ratio buckets should look alike and the model should not beat the base rate.
Sixty synthetic days (5-minute candles of a Gaussian random walk, hourly walls rows with three walls a side 500 USD apart and random OI and gamma, a σ row a day) give:

| | Defended / broken | Defence rate [95 % CI] |
|---|---|---|
| all | 184 / 117 | 61 % [56, 66] |
| OI ratio < 1 | 85 / 64 | 57 % [49, 65] |
| OI ratio 1–2 | 67 / 31 | 68 % [59, 77] |
| OI ratio 2–4 | 23 / 17 | 57 % [42, 71] |
| OI ratio > 4 | 9 / 5 | too few cases to conclude |

The hypothesis' test: −2.3 pts [−16.7, +12.2], **no difference shown**. The model (n = 300, 247 walk-forward predictions): log loss 0.683 against 0.671 for the base rate, so it **does not beat** the base rate, as it should not.
These numbers are about the method only, not about BTC.

## How to run it on the recorded history

The study only reads the data root; it writes nothing there.
Run it at night, not while the price is at a wall or a trade is open. It reads every recorded candle, so it is a heavy job.

1. Copy the data out of the volume (read-only mount):

   ```sh
   docker run --rm -v adl-btc_data:/data:ro -v "$PWD":/out alpine cp -r /data /out/data-copy
   ```

   Or, with `ADL_DATA_DIR` pointing at a host folder, use that folder directly.
2. Fill the results below:

   ```sh
   PYTHONPATH=src .venv/bin/python -m agentic_daytrade_lab.research.wall_magnet \
       --root data-copy --report docs/research/wall-magnet.md
   ```

   Without `--report`, it prints the tables. Options: `--rows` (200 cases in the table, the latest), `--asset` (BTC), `--instrument` (BTC-PERPETUAL).
3. Update the status line at the top from the hypothesis' test, and delete `data-copy`.

The report is updated the same way as cases accumulate.
If the research supports the magnet, a later story may show the next wall's OI ratio beside the range in the monitor's walls panel (optional in the issue).

## Results

<!-- results:start -->
Not run on the recorded history yet (see "How to run it").
With only a few recorded days, the expected answer is **too few cases to conclude**.
<!-- results:end -->
