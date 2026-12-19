# Higher-timeframe levels vs 5-minute signals (#17, E5 M11)

**Question.** Do the 15-minute and 1-hour swing highs and lows and SMA 20 make a 5-minute wall signal more or less likely to work?
And does a low-volume 15-minute pullback to them mean a test, after which price returns to the main trend?

**The hypothesis (PRD E4 §2, "Higher timeframes weigh the decision").**
- **Stronger:** a sell at the call range near a 15-minute or 1-hour swing high or SMA 20 (mirrored: a buy at the put range near a swing low or SMA 20).
- **Weaker:** price has been inside the call range for a while, and on 15 minutes it pulls back to the SMA 20 or the swing high on very low volume: a test. The 5-minute sell is less likely to work even though it is at a call wall (mirrored for buys).

**Status: too few cases to conclude.**
The study has not yet run on the recorded history (see "How to run it"): the data lives in the recorders' Docker volume, and this first version was built without touching Docker on the owner's machine, where the live testnet bot runs.
With a few recorded days, expect "too few cases to conclude" on most buckets.
Until the walk-forward test or the "stronger" test shows a 95 % interval away from zero with at least 30 signals on each side, nothing here changes the playbook: the bot only records these levels and the volume with every decision (decided 2026-12-17). A change is a proposal to the owner (tier 2), and the features go to M10 (confluence).

## Method

Code: `src/agentic_daytrade_lab/research/higher_tf.py`. Tests on fixtures: `tests/test_research_higher_tf.py`.
Same package, store readers, walls rule (`known_walls`), 30-case threshold and results markers as the open % levels (#157) and wall magnet (#145) studies; the days and their warm-up come from #145's `load_days`.

| Step | What |
|---|---|
| Signals | Every recorded 5-minute close is replayed through the **real playbook**, `trading.playbook.decide` (imported, never changed), with the walls row known at the close and the 15 m / 1 h levels from `trading.playbook.higher_timeframe_levels`, the function whose output the bot journals. A look-to-sell (at the call range) or look-to-buy (at the put range) is a signal, by either rule (close inside, rejection). One simulated trade at a time: a look-to decision while a trade is open is counted ("skipped") but not taken. |
| Not replayed | Trend continuation (#143) needs the flow, which the candles do not carry; the 30-second entries and the flow gate are not simulated either. |
| Entry and stop | Entry at the signal's 5-minute close. Stop: the playbook's §4 stop, `trading.entries.initial_stop` (the last 5/5 swing on 5 minutes confirmed by the close and beyond it, never beyond the range's edge = the far border ± one half-width). **R** = \|entry − stop\|. |
| Targets | Fixed at the signal: **X1** = 5-minute EMA 9, **X2** = 5-minute SMA 20, **the wall** = the opposite wall range's near border (the put range's top for a sell). Only those beyond the entry, nearest first. |
| Exit model (simplified) | The position leaves in **equal parts** at each target. After the first target, the stop of the rest moves to **break-even**. A candle that reaches both the stop and a target counts as **stopped** (the worse order). The end of the UTC day closes the rest at the last close. Not the bot's 5 steps and runner: a simple, documented yardstick to compare buckets with. |
| Outcome | The furthest target reached (X1, X2, wall), **stopped** before any, or **day end**; the result in R. **Expectancy** = the mean R. |
| Higher-timeframe levels | 15 m and 1 h candles rolled up from the 5-minute ones (complete buckets only). The latest **confirmed** swing high and swing low, a fractal of **5 candles each side** (`--fractal`, 5): a swing is known only once its 5th right-side candle has closed. SMA 20 of the last closed candle. These are the levels `higher_timeframe_levels` returns: the bot journals the same function with its 2-candle fractal (`indicators.HIGHER_SWING_FRACTAL`); `--fractal 2` reproduces the journal. |
| Distances | (close − level) ÷ the **5-minute ATR 14** at the close, signed in the case table, absolute in the buckets (< 0.5, 0.5–1, 1–2, ≥ 2 ATR). "Nearest" is the latest confirmed swing of each kind, as journaled; the 15 m and 1 h tables are separate, so the timeframe is a split. |
| Time inside the range | Consecutive 5-minute candles up to the signal whose high–low reached the signal's range (1, 2–3, 4–6, ≥ 7 bars). |
| Pullback volume | The last 15 m candle closed by the signal: its volume ÷ the mean of the 20 before it (< 0.7, 0.7–1, ≥ 1). |
| Pullback | That 15 m candle's high–low contains the 15 m SMA 20 or the latest 15 m swing on the signal's side (the high for a sell, the low for a buy). |
| Low-volume test | ≥ **3 bars** inside the range (15 minutes, "for a while"), the pullback, and the volume ratio **< 0.7** ("very low"; the < 1 reading of "below its average" is the 0.7–1 bucket). |
| Buckets | Expectancy per bucket with a **95 % interval** (normal approximation of the mean) and n; below **30 signals**, "too few cases to conclude". All signals; side; rule; regime; time inside; volume ratio; low-volume test; and per side, the distance to the 15 m and 1 h swing of its side and SMA 20. |
| "Stronger" test (pre-registered) | Signals with a level of their side (15 m / 1 h swing on the side, 15 m / 1 h SMA 20) within **1 ATR** of the close, against those with none within it: the difference of expectancies with its 95 % interval (Welch, normal). |
| "Weaker" test, fixed | The low-volume test's signals against the rest, the same way. |
| "Weaker" test, **out of sample** | **Walk-forward by day:** for each day, the volume threshold (0.5, 0.7 or 1.0) whose flagged signals did worst against the rest **on the earlier days only** (at least 10 signals on each side) is applied to that day. The flagged and unflagged results of all predicted days are then compared, with the 95 % interval of the difference. Below zero supports "weaker". Run on all signals (buys mirrored) and on sells at the call range alone, as the issue's scenario says. |

**No look-ahead.**
- The walls row is the newest one stamped **before the 5-minute close** the decision is taken at (the playbook raises on a later one); the tests move the positive-gamma row to the close itself and the 12:15 signal moves to 12:20.
- The 15 m / 1 h swings count only once confirmed (`known_at`), the averages and the volume only from candles closed by the signal, the 5-minute swing of the stop only once confirmed. The tests cut every day right after each signal and get the same features, and check that pivots before a signal but not yet confirmed exist in the fixture (so the test bites).
- Only the outcome looks forward; the tests change what comes after a signal and only its outcome moves.

## Pipeline check on a synthetic random walk (not a result)

A random walk has no higher-timeframe effect by construction, so the tests should say "no difference shown".
Sixty synthetic days (5-minute candles of a Gaussian random walk with lognormal volume, hourly walls rows 0.4 % above and below the price, a random regime a day; the first day only warms up), as in the tests' `walk_days`:

| | n | Expectancy [95 % CI] |
|---|---|---|
| all signals | 1,317 | +0.09 R [−0.01, +0.19] |
| sells at the call range | 725 | +0.14 R [+0.01, +0.28] |
| buys at the put range | 592 | +0.02 R [−0.12, +0.16] |

- "Stronger": within 1 ATR +0.10 R (n = 743) against +0.07 R (n = 574), difference +0.03 R [−0.16, +0.22]: **no difference shown**.
- "Weaker", out of sample: 53 days predicted, +0.47 R flagged (n = 117) against +0.04 R (n = 1,092), difference +0.43 R [−0.21, +1.07]: **no drop shown**; sells alone the same.
- The sells' interval just above zero is one of about 50 comparisons: one in twenty is expected to look different by chance.

These numbers are about the method only, not about BTC.

## Caveats

- **The sample is small.** A few recorded days give tens of signals; the low-volume test is rare (44 of 1,317 synthetic signals). Expect "too few cases" and "Not run" for the walk-forward for weeks.
- **The exit model is simplified.** Entry at the 5-minute close (no 30-second stop entries, no flow gate, no 5 slices), targets fixed at the signal, equal parts, break-even after the first. Compare buckets, not the absolute expectancy.
- **R is in units of the stop distance.** A stop close to the entry (a swing just above the close) gives large R values and wide intervals; a median or a trimmed mean is the next check.
- **Signals are not independent.** Signals of one day share its trend; the intervals are narrower than the truth. A day-clustered bootstrap is the next step once there are enough days.
- **Many buckets, many comparisons.** The pre-registered tests are "stronger" (within 1 ATR) and the walk-forward low-volume test.
- **"Nearest" is the latest confirmed swing**, the level the bot journals, not the closest of all past swings.
- **Volume is the aggressor volume** of the candles (buy + sell), not the whole tape: block trades (`off_book_volume`) are left out.
- **5-minute resolution.** Inside a candle the order of the high and low is unknown; a candle at the stop and a target counts as stopped.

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
   PYTHONPATH=src .venv/bin/python -m agentic_daytrade_lab.research.higher_tf \
       --root data-copy --report docs/research/higher-timeframe-levels.md
   ```

   Without `--report`, it prints the tables. Options: `--fractal` (5; 2 reproduces the journal's swings), `--rows` (200 signals in the table, the latest), `--asset` (BTC), `--instrument` (BTC-PERPETUAL).
3. Update the status line at the top from the two pre-registered tests, and delete `data-copy`.

The case table carries every feature per signal (distances, bars inside, volume ratio, test flag, outcome, R): the feature set M10 starts from.

## Results

<!-- results:start -->
Not run on the recorded history yet (see "How to run it").
With only a few recorded days, the expected answer is **too few cases to conclude**.
<!-- results:end -->
