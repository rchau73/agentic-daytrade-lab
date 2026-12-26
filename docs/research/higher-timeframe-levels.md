# Higher-timeframe levels vs 5-minute signals (#17, E5 M11)

**Question.** Do the 15-minute and 1-hour swing highs and lows and SMA 20 make a 5-minute wall signal more or less likely to work?
And does a low-volume 15-minute pullback to them mean a test, after which price returns to the main trend?

**The hypothesis (PRD E4 §2, "Higher timeframes weigh the decision").**
- **Stronger:** a sell at the call range near a 15-minute or 1-hour swing high or SMA 20 (mirrored: a buy at the put range near a swing low or SMA 20).
- **Weaker:** price has been inside the call range for a while, and on 15 minutes it pulls back to the SMA 20 or the swing high on very low volume: a test. The 5-minute sell is less likely to work even though it is at a call wall (mirrored for buys).

**Status (26/12): run on history for #296 (07/10 → 19/12, the research store), see "M11 on history" at the end.**
On 1,169 resolved wall touches and 677 replayed playbook signals, the 15 m / 1 h confluence **does not raise the reversal rate** in a way that survives the in / out of sample split or the walk-forward; M11's own "stronger" and low-volume ("weaker") tests show no difference either.
Strong flow in the move's direction (net ≥ 250K) lowers the reversal rate whatever the confluence, but the flow is the replay's, which correlates only 0.57 with the live meter.
Nothing here changes the playbook: the bot keeps only recording these levels (decided 2026-12-17). The "Results" block just below is M11's recorder-data run, which still needs the recorder's Docker volume and has not been run.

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

## M11 on history: 15 m / 1 h confluence at the wall, with the flow as the override (#296)

**The owner, 26/12:** near a 15-minute or 1-hour swing on the trade's side, a reversal is more likely; so too when the move is about to touch the 15 m or 1 h SMA 20 with that timeframe's RSI on the 5-minute rules; "but remember the flow is the king here: it can break any other rule if it is strong enough to pass through."

### Verdict (the specialist's reading, 26/12)

**1. Confluence does not raise the reversal rate. Not shown, and not robust.**
- **Touches.** Confluence ≥ 1 reverses 66 % against 63 % with none: **+2.3 pp [−3.4, +8.1]** (by day −3.6, +8.6; n = 403 vs 766). In sample it is +3.7 pp, out of sample −1.0 pp, both intervals across zero. **2+** is *lower*, not higher: 57 % vs 63 %, and 32 % out of sample (n = 19, too few cases to conclude).
- **Walk-forward** (each day's k and RSI rule chosen on the earlier days only): +4.4 pp [−1.7, +10.4]. No difference shown.
- **Playbook signals.** Confluence ≥ 1 scores +0.22 R against −0.08 R: **+0.30 R [−0.01, +0.61]**. The edge sits in the out-of-sample half: +0.62 R [+0.14, +1.10] out of sample, but only +0.10 R [−0.31, +0.50] in sample. The walk-forward gives +0.25 R [−0.06, +0.57]: no difference shown. This is a lead to watch on live samples, not a filter.
- **15 m vs 1 h.** The 15 m pieces lean positive: the swing within 1 ATR gives +4.1 pp; the 15 m SMA 20 ahead within 0.5 ATR gives 77 % vs 64 %, +13 pp [+2, +24], n = 60. The 1 h pieces lean *negative*: the swing gives −3.5 pp, the SMA within 1 ATR −7.6 pp. The 0.5 ATR reading is one of about 30 comparisons, so it is a candidate for the live journal, not a result.

**2. Which RSI reading separates best: none of the E4 §7 bands, as a confluence rule.**
- When a 15 m or 1 h SMA 20 is within 1 ATR ahead, the price is near that timeframe's mean, so its RSI is almost always 40–60. The E4 §7 band at the SMA 20 is met in 94 of 102 such touches in sample. The **≥ 65 / ≥ 70** "with the move" readings **never co-occur** with an SMA about to be touched (0 cases), so they cannot add to a confluence there.
- The "met vs not met" tests lean on 4 to 12 touches on the "not" side: too few cases to conclude.
- **On every touch**, whatever the SMA: an RSI **≥ 70 with the move** (overbought into a call, oversold into a put) reverses **less**: 51 % on 15 m and 54 % on 1 h, against 64–66 % at 40–60 and about 70 % at 60–70. So ≥ 70 means momentum, not exhaustion. ≤ 35 (the move already tired) also reverses less, 52–53 %.
- That is the reading that separates best, and it says **"don't fade ≥ 70"**, not "fade it". On the signals the same buckets give no clear pattern.

**3. Strong flow does override, from about net ≥ 250K. It overrides the walls themselves more than the confluence.**
- **Every touch.** Net ≥ 250K in the move's direction: 54 % reversal against 65 %, **−11.0 pp [−20.1, −1.9]** (by day −21.8, −0.6; n = 129 vs 1,034). At 100K (−3.2 pp) and 150K (−5.1 pp) the drop is not shown.
- **With confluence ≥ 1.** Net ≥ 250K gives 56 % against 67 % below it: −11.0 pp [−26.8, +4.8], n = 43 vs 359. That is the same size as on every touch, but too few cases to separate. The confluence buys nothing back against strong flow: confluence ≥ 1 with net ≥ 250K reverses no more than no confluence below 250K (56 % vs 64 %, −8.6 pp).
- **Walk-forward** (each day's threshold chosen on the earlier days only; it picked 250K on 40 of 60 days): −6.5 pp [−20.3, +7.2]. Same direction, not shown.
- **Signals with strong flow** are rare: only 17 at net ≥ 250K. Too few cases to conclude.
- **The owner's "flow is the king" holds in direction.** The level where the data starts to agree is about **250K**, not 100–150K. Below 250K the flow buckets reverse alike (63–68 %).

**Caveat: the flow is the replay's.** The flow is the replay's gate on 30 s bars (one row per bar), in the meter's scale. That number **correlates only 0.57 with the live meter** (`entry-filter.md`, 24/12). A single reading is noisy, and the 250K line may sit elsewhere on the live meter. The bot's journaled flow at each touch is the measure to settle it.

**Other caveats.**
- The touches overlap in time, and signals share days. The day bootstrap widens the intervals only a little.
- M11's exit model is a yardstick, not the bot's exits.
- The out-of-sample half (26/11 → 19/12) reverses less overall (58 % vs 68 %): the walls held less in December.

**Decision it feeds:**
- No confluence filter and no size factor. The bot keeps recording the 15 m / 1 h levels.
- **A proposal for the owner (tier 2):** a flow override near **net ≥ 250K** in the move's direction, to stand aside from a fade. Confirm it first on the live meter's readings at touches, not on the replay's.
- Two candidates for the journal:
  - the 15 m SMA 20 ahead within 0.5 ATR;
  - "don't fade a 15 m / 1 h RSI ≥ 70 with the move".


### Method

Code: `src/agentic_daytrade_lab/research/htf_confluence.py` (`adl-research htf-confluence`); tests on synthetic data: `tests/test_research_htf_confluence.py`.
It reads the research store (`research-data/`: the 30 s candles, the rebuilt hourly chains), 07/10 → 19/12, and writes nothing there.

| Step | What |
|---|---|
| Touches | #280's: a 5-minute candle reaches a ranked range's near border from outside, the walls repriced at each 5-minute close (`weak_walls.touches`, unchanged). Outcome in 4 h: a **reversal** to X1 before a close beyond the far border, a **pass-through**, or unresolved. **Reversal share** = reversals ÷ (reversals + pass-throughs). |
| Playbook signals | M11's replay (`higher_tf`): the real `playbook.decide` at each 5-minute close on the row repriced at the previous close (a row older than 5 minutes counts as none: `walls_age`), simulated by M11's exit model (equal parts at X1 / X2 / the wall, break-even after the first, the stop first inside a candle). Result in **R**; expectancy = mean R. |
| The trade's side, the move | A call-range touch is a sell's case (the move is up); a put-range touch a buy's. A signal has its own side; the move is the other way. |
| Reference price | A touch: the range's near border (the price it reached). A signal: its 5-minute close (the entry). |
| ATR | The 5-minute ATR 14 of the last closed 5-minute candle (a touch: the candle before it). |
| 15 m / 1 h levels | Rolled up from the 5-minute candles, **complete buckets only**, read at the last candle closed by the event: the latest confirmed swing on the trade's side (fractal 5/5, known once its 5th right-side candle closed), the SMA 20, the **RSI 14** (Wilder). |
| Swing near | \|swing − reference\| ≤ 1 ATR. |
| SMA 20 about to be touched | The SMA lies **ahead** of the reference in the move's direction within **k ATR** (k = 0.5, 1): 0 ≤ (SMA − reference) × move sign ÷ ATR ≤ k. |
| RSI with the move | RSI when the move is up, 100 − RSI when down. Rules: **40–60** (E4 §7 at the SMA 20), **≥ 65** (E4 §7 at the EMA 9) and its mirror **≤ 35**, the buckets **≥ 70** / **≤ 30**, and "any RSI". |
| Confluence count | Per timeframe: +1 for the swing near, +1 for the SMA 20 about to be touched with the RSI meeting the rule; 0–4, bucketed 0 / 1 / 2+. **Main definition (pre-registered):** k = 1, RSI 40–60, both timeframes. |
| Flow | The flow gate's decayed net **in the move's direction** (`entries.flow_gate` on the 30 s bars as rows, the replay's reading) in the bot's meter scale (`live_net`): at a touch, at the close of the first 30 s bar that reached the border; at a signal, at its 5-minute close. Known only on the Deribit-perpetual days (the bars with the aggressor side). Buckets: net < 0, 0–100K, 100–150K, 150–250K, ≥ 250K USD. **The replay's net correlates only 0.57 with the live meter** (`entry-filter.md`). |
| Statistics | Reversal shares with Wilson 95 % intervals; expectancies with normal 95 % intervals; differences with normal (Welch) 95 % intervals, and for the touches also a **day-clustered bootstrap** (2,000 resamples of the days). Below **30** cases on a side: *too few cases to conclude*. In sample to 25/11, out of sample from 26/11. |
| Walk-forward (as M11's) | By day, each day's choice made on the earlier days only (≥ 10 cases on each side): (a) the confluence definition (k × RSI rule) whose confluence ≥ 1 did best, applied to the day; (b) the flow threshold (100K / 150K / 250K) whose strong-flow touches with confluence reversed least; (c) M11's low-volume test on the signals, unchanged. |

**No look-ahead.** The higher-timeframe candles are complete buckets closed by the event; swings count once confirmed; the RSI, SMA and ATR read closed candles only; the walls row is the one known at the candle's open (touches) or repriced at the previous close (signals); the flow at a touch is read at the close of the 30 s bar that reached the border. Only the outcome looks forward. The tests check the RSI is the rolled-up candles' RSI 14, that an incomplete hour never closes, that cutting the candles after the event changes nothing, and that a swing counts only once confirmed.

**Run:** `nice -n 19`, one process, after the 1-minute load was below 8 and `scripts/deploy.sh guard` exited 0; the study stops (exit 3) if the load passes 8 (checked each day).

```sh
PYTHONPATH=src .venv/bin/python -m agentic_daytrade_lab.research.cli htf-confluence \
    --report docs/research/higher-timeframe-levels.md      # sidecar: higher-timeframe-levels-m11.json
```

### Results (generated)

<!-- m11-confluence:start -->
Generated by `adl-research htf-confluence` (2026-10-07 → 2026-12-19; 74 days, 73 with the flow, Deribit's perpetual). In sample to 2026-11-25, out of sample from 2026-11-26.

- **Touches:** 1183 (1169 resolved: a reversal to X1 or a pass-through; 14 unresolved in 4 h, left out of the shares).
- **Playbook signals:** 677 taken (4351 more came while a simulated trade was open); expectancy of all +0.03 R [-0.13, +0.19] (n = 677).
- **The main confluence** (pre-registered): per timeframe (15 m, 1 h), the swing on the trade's side within 1 ATR, and the SMA 20 ahead in the move's direction within 1 ATR with that timeframe's RSI 14 at 40-60 (E4 §7 at the SMA 20); 0 to 4, bucketed 0 / 1 / 2+.
- Cells: the reversal share (touches) with its Wilson 95 % interval, or the expectancy in R (signals) with its normal 95 % interval; n; below 30, *too few cases to conclude*.

**Main table, Touches: the reversal share, all**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | 63 % [57, 68] (n = 288) | 67 % [59, 75] (n = 125) | 52 % [34, 69] (n = 27, too few cases to conclude) | 63 % [59, 68] (n = 440) |
| 0-100K | 66 % [60, 71] (n = 260) | 69 % [60, 77] (n = 113) | 65 % [45, 81] (n = 23, too few cases to conclude) | 67 % [62, 71] (n = 396) |
| 100-150K | 67 % [55, 76] (n = 72) | 69 % [51, 83] (n = 29, too few cases to conclude) | 25 % [5, 70] (n = 4, too few cases to conclude) | 66 % [56, 74] (n = 105) |
| 150-250K | 64 % [50, 75] (n = 55) | 71 % [53, 85] (n = 28, too few cases to conclude) | 80 % [49, 94] (n = 10, too few cases to conclude) | 68 % [58, 76] (n = 93) |
| ≥ 250K | 53 % [43, 64] (n = 86) | 61 % [45, 74] (n = 38) | 20 % [4, 62] (n = 5, too few cases to conclude) | 54 % [46, 63] (n = 129) |
| flow unknown | 100 % [57, 100] (n = 5, too few cases to conclude) | 100 % [21, 100] (n = 1, too few cases to conclude) | - | 100 % [61, 100] (n = 6, too few cases to conclude) |
| all | 63 % [60, 67] (n = 766) | 68 % [62, 72] (n = 334) | 57 % [45, 68] (n = 69) | 64 % [61, 67] (n = 1169) |

**Main table, Touches: the reversal share, in sample (to 11-25)**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | 67 % [60, 74] (n = 174) | 73 % [62, 82] (n = 71) | 67 % [44, 84] (n = 18, too few cases to conclude) | 69 % [63, 74] (n = 263) |
| 0-100K | 70 % [62, 77] (n = 151) | 71 % [60, 80] (n = 75) | 70 % [48, 85] (n = 20, too few cases to conclude) | 70 % [64, 76] (n = 246) |
| 100-150K | 65 % [50, 77] (n = 48) | 73 % [48, 89] (n = 15, too few cases to conclude) | 0 % [0, 66] (n = 2, too few cases to conclude) | 65 % [52, 75] (n = 65) |
| 150-250K | 64 % [47, 78] (n = 33) | 71 % [50, 86] (n = 21, too few cases to conclude) | 86 % [49, 97] (n = 7, too few cases to conclude) | 69 % [56, 79] (n = 61) |
| ≥ 250K | 56 % [43, 68] (n = 57) | 67 % [48, 81] (n = 27, too few cases to conclude) | 33 % [6, 79] (n = 3, too few cases to conclude) | 59 % [48, 68] (n = 87) |
| flow unknown | 100 % [57, 100] (n = 5, too few cases to conclude) | 100 % [21, 100] (n = 1, too few cases to conclude) | - | 100 % [61, 100] (n = 6, too few cases to conclude) |
| all | 67 % [62, 71] (n = 468) | 71 % [65, 77] (n = 210) | 66 % [52, 78] (n = 50) | 68 % [65, 71] (n = 728) |

**Main table, Touches: the reversal share, out of sample (from 11-26)**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | 56 % [47, 65] (n = 114) | 59 % [46, 71] (n = 54) | 22 % [6, 55] (n = 9, too few cases to conclude) | 55 % [48, 62] (n = 177) |
| 0-100K | 60 % [50, 68] (n = 109) | 66 % [50, 79] (n = 38) | 33 % [6, 79] (n = 3, too few cases to conclude) | 61 % [53, 68] (n = 150) |
| 100-150K | 71 % [51, 85] (n = 24, too few cases to conclude) | 64 % [39, 84] (n = 14, too few cases to conclude) | 50 % [9, 91] (n = 2, too few cases to conclude) | 68 % [52, 80] (n = 40) |
| 150-250K | 64 % [43, 80] (n = 22, too few cases to conclude) | 71 % [36, 92] (n = 7, too few cases to conclude) | 67 % [21, 94] (n = 3, too few cases to conclude) | 66 % [48, 80] (n = 32) |
| ≥ 250K | 48 % [31, 66] (n = 29, too few cases to conclude) | 45 % [21, 72] (n = 11, too few cases to conclude) | 0 % [0, 66] (n = 2, too few cases to conclude) | 45 % [31, 60] (n = 42) |
| flow unknown | - | - | - | - |
| all | 58 % [53, 64] (n = 298) | 61 % [53, 69] (n = 124) | 32 % [15, 54] (n = 19, too few cases to conclude) | 58 % [53, 63] (n = 441) |

**Main table, Playbook signals: the expectancy in R, all**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | +0.14 R [-0.27, +0.55] (n = 218) | +0.22 R [-0.13, +0.58] (n = 117) | -0.00 R [-0.76, +0.76] (n = 11, too few cases to conclude) | +0.16 R [-0.12, +0.45] (n = 346) |
| 0-100K | -0.28 R [-0.45, -0.12] (n = 159) | +0.25 R [-0.09, +0.59] (n = 78) | +0.00 R [-0.58, +0.58] (n = 17, too few cases to conclude) | -0.10 R [-0.26, +0.05] (n = 254) |
| 100-150K | -0.16 R [-0.53, +0.21] (n = 22, too few cases to conclude) | -0.04 R [-0.84, +0.76] (n = 5, too few cases to conclude) | - | -0.14 R [-0.47, +0.19] (n = 27, too few cases to conclude) |
| 150-250K | -0.45 R [-0.84, -0.06] (n = 25, too few cases to conclude) | -0.10 R [-0.96, +0.75] (n = 6, too few cases to conclude) | - | -0.38 R [-0.74, -0.03] (n = 31) |
| ≥ 250K | -0.28 R [-0.78, +0.22] (n = 14, too few cases to conclude) | +1.74 R [-0.05, +3.53] (n = 3, too few cases to conclude) | - | +0.08 R [-0.54, +0.69] (n = 17, too few cases to conclude) |
| flow unknown | +0.25 R (n = 1, too few cases to conclude) | +2.89 R (n = 1, too few cases to conclude) | - | +1.57 R [-1.02, +4.16] (n = 2, too few cases to conclude) |
| all | -0.08 R [-0.29, +0.14] (n = 439) | +0.25 R [+0.01, +0.49] (n = 210) | +0.00 R [-0.45, +0.45] (n = 28, too few cases to conclude) | +0.03 R [-0.13, +0.19] (n = 677) |

**Main table, Playbook signals: the expectancy in R, in sample (to 11-25)**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | +0.39 R [-0.26, +1.04] (n = 132) | +0.03 R [-0.33, +0.39] (n = 72) | +0.06 R [-1.00, +1.12] (n = 7, too few cases to conclude) | +0.25 R [-0.17, +0.68] (n = 211) |
| 0-100K | -0.23 R [-0.41, -0.04] (n = 93) | +0.35 R [-0.00, +0.70] (n = 52) | -0.08 R [-0.83, +0.66] (n = 11, too few cases to conclude) | -0.02 R [-0.20, +0.15] (n = 156) |
| 100-150K | -0.07 R [-0.54, +0.41] (n = 15, too few cases to conclude) | +0.12 R [-1.03, +1.28] (n = 3, too few cases to conclude) | - | -0.03 R [-0.46, +0.39] (n = 18, too few cases to conclude) |
| 150-250K | -0.37 R [-0.84, +0.10] (n = 20, too few cases to conclude) | +0.35 R [-0.68, +1.37] (n = 4, too few cases to conclude) | - | -0.25 R [-0.68, +0.19] (n = 24, too few cases to conclude) |
| ≥ 250K | -0.33 R [-0.94, +0.28] (n = 6, too few cases to conclude) | +1.69 R (n = 1, too few cases to conclude) | - | -0.04 R [-0.81, +0.72] (n = 7, too few cases to conclude) |
| flow unknown | +0.25 R (n = 1, too few cases to conclude) | +2.89 R (n = 1, too few cases to conclude) | - | +1.57 R [-1.02, +4.16] (n = 2, too few cases to conclude) |
| all | +0.08 R [-0.26, +0.41] (n = 267) | +0.20 R [-0.05, +0.45] (n = 133) | -0.03 R [-0.62, +0.57] (n = 18, too few cases to conclude) | +0.11 R [-0.12, +0.34] (n = 418) |

**Main table, Playbook signals: the expectancy in R, out of sample (from 11-26)**

| flow in the move's direction | confluence 0 | confluence 1 | confluence 2+ | confluence all |
|---|---|---|---|---|
| net < 0 | -0.25 R [-0.51, +0.01] (n = 86) | +0.53 R [-0.18, +1.24] (n = 45) | -0.11 R [-1.25, +1.03] (n = 4, too few cases to conclude) | +0.01 R [-0.28, +0.31] (n = 135) |
| 0-100K | -0.37 R [-0.67, -0.07] (n = 66) | +0.06 R [-0.71, +0.82] (n = 26, too few cases to conclude) | +0.15 R [-0.84, +1.15] (n = 6, too few cases to conclude) | -0.22 R [-0.51, +0.07] (n = 98) |
| 100-150K | -0.36 R [-0.98, +0.26] (n = 7, too few cases to conclude) | -0.29 R [-1.68, +1.10] (n = 2, too few cases to conclude) | - | -0.34 R [-0.87, +0.18] (n = 9, too few cases to conclude) |
| 150-250K | -0.78 R [-1.21, -0.34] (n = 5, too few cases to conclude) | -1.00 R [-1.00, -1.00] (n = 2, too few cases to conclude) | - | -0.84 R [-1.15, -0.53] (n = 7, too few cases to conclude) |
| ≥ 250K | -0.24 R [-1.02, +0.53] (n = 8, too few cases to conclude) | +1.76 R [-1.34, +4.86] (n = 2, too few cases to conclude) | - | +0.16 R [-0.77, +1.09] (n = 10, too few cases to conclude) |
| flow unknown | - | - | - | - |
| all | -0.31 R [-0.49, -0.14] (n = 172) | +0.34 R [-0.16, +0.84] (n = 77) | +0.05 R [-0.67, +0.76] (n = 10, too few cases to conclude) | -0.11 R [-0.30, +0.09] (n = 259) |

**H1 + H2, touches: confluence vs none** (difference in pp of reversal share, 95 % CI; by day: a day-clustered bootstrap)

| sample | confluence ≥ 1 vs 0 | 2+ vs 0 | verdict (≥ 1 vs 0) |
|---|---|---|---|
| all | +2.3 pp [-3.4, +8.1; by day -3.6, +8.6] (n = 403 vs 766) | -6.9 pp [-19.2, +5.3; by day -23.1, +7.9] (n = 69 vs 766) | no difference shown |
| in sample (to 11-25) | +3.7 pp [-3.3, +10.7; by day -4.3, +11.6] (n = 260 vs 468) | -0.7 pp [-14.6, +13.3; by day -21.3, +15.0] (n = 50 vs 468) | no difference shown |
| out of sample (from 11-26) | -1.0 pp [-10.9, +8.8; by day -10.9, +7.6] (n = 143 vs 298) | -26.8 pp [-49.0, -4.6; by day -46.4, -5.7] (n = 19 vs 298, too few cases to conclude) | no difference shown |

**H1 + H2, signals: confluence vs none** (difference in R, 95 % CI)

| sample | confluence ≥ 1 vs 0 | 2+ vs 0 | verdict (≥ 1 vs 0) |
|---|---|---|---|
| all | +0.30 R [-0.01, +0.61] (n = 238 vs 439) | +0.08 R [-0.42, +0.58] (n = 28 vs 439, too few cases to conclude) | no difference shown |
| in sample (to 11-25) | +0.10 R [-0.31, +0.50] (n = 151 vs 267) | -0.10 R [-0.78, +0.58] (n = 18 vs 267, too few cases to conclude) | no difference shown |
| out of sample (from 11-26) | +0.62 R [+0.14, +1.10] (n = 87 vs 172) | +0.36 R [-0.37, +1.10] (n = 10 vs 172, too few cases to conclude) | confluence does better |

**H3, the flow override, touches**

| threshold | confluence ≥ 1: net ≥ T vs net < T | verdict | confluence ≥ 1 with net ≥ T vs confluence 0 with net < T | every event (the flow alone): net ≥ T vs net < T |
|---|---|---|---|---|
| 100K | -2.3 pp [-12.7, +8.1; by day -13.1, +8.0] (n = 114 vs 288) | no difference shown | -0.2 pp [-9.9, +9.5] (n = 114 vs 548) | -3.2 pp [-9.4, +3.0; by day -9.8, +3.3] (n = 327 vs 836) |
| 150K | -1.8 pp [-13.6, +9.9; by day -14.3, +10.3] (n = 81 vs 321) | no difference shown | -0.3 pp [-11.5, +10.8] (n = 81 vs 620) | -5.1 pp [-12.3, +2.0; by day -13.2, +2.6] (n = 222 vs 941) |
| 250K | -11.0 pp [-26.8, +4.8; by day -29.2, +6.8] (n = 43 vs 359) | no difference shown | -8.6 pp [-24.1, +6.8] (n = 43 vs 675) | -11.0 pp [-20.1, -1.9; by day -21.8, -0.6] (n = 129 vs 1034) |

**H3, the flow override, signals**

| threshold | confluence ≥ 1: net ≥ T vs net < T | verdict | confluence ≥ 1 with net ≥ T vs confluence 0 with net < T | every event (the flow alone): net ≥ T vs net < T |
|---|---|---|---|---|
| 100K | +0.11 R [-0.60, +0.83] (n = 14 vs 223, too few cases to conclude) | too few cases to conclude | +0.36 R [-0.37, +1.08] (n = 14 vs 377, too few cases to conclude) | -0.24 R [-0.53, +0.05] (n = 75 vs 600) |
| 150K | +0.31 R [-0.68, +1.30] (n = 9 vs 228, too few cases to conclude) | too few cases to conclude | +0.56 R [-0.43, +1.55] (n = 9 vs 399, too few cases to conclude) | -0.26 R [-0.62, +0.10] (n = 48 vs 627) |
| 250K | +1.55 R [-0.26, +3.35] (n = 3 vs 234, too few cases to conclude) | too few cases to conclude | +1.81 R [+0.00, +3.61] (n = 3 vs 424, too few cases to conclude) | +0.05 R [-0.58, +0.69] (n = 17 vs 658, too few cases to conclude) |

**The components and 15 m vs 1 h, touches** (all days)

| component | with: reversal share | without: reversal share | difference [95 % CI] |
|---|---|---|---|
| 15 m swing within 1 ATR | 68 % [61, 74] (n = 201) | 64 % [60, 67] (n = 968) | +4.1 pp [-3.0, +11.3] (n = 201 vs 968) |
| 1 h swing within 1 ATR | 61 % [52, 70] (n = 113) | 65 % [62, 67] (n = 1056) | -3.5 pp [-13.0, +6.0] (n = 113 vs 1056) |
| 15 m SMA 20 ahead within 0.5 ATR (any RSI) | 77 % [65, 86] (n = 60) | 64 % [61, 66] (n = 1109) | +13.1 pp [+1.9, +24.3] (n = 60 vs 1109) |
| 15 m SMA 20 ahead within 0.5 ATR, RSI 40-60 | 76 % [64, 86] (n = 55) | 64 % [61, 66] (n = 1114) | +12.7 pp [+1.0, +24.4] (n = 55 vs 1114) |
| 15 m SMA 20 ahead within 1 ATR (any RSI) | 68 % [58, 76] (n = 105) | 64 % [61, 67] (n = 1064) | +3.7 pp [-5.7, +13.2] (n = 105 vs 1064) |
| 15 m SMA 20 ahead within 1 ATR, RSI 40-60 | 67 % [57, 76] (n = 92) | 64 % [61, 67] (n = 1077) | +3.4 pp [-6.6, +13.5] (n = 92 vs 1077) |
| 1 h SMA 20 ahead within 0.5 ATR (any RSI) | 60 % [44, 73] (n = 42) | 64 % [62, 67] (n = 1127) | -4.9 pp [-20.2, +10.4] (n = 42 vs 1127) |
| 1 h SMA 20 ahead within 0.5 ATR, RSI 40-60 | 60 % [44, 74] (n = 35) | 64 % [62, 67] (n = 1134) | -4.4 pp [-21.1, +12.3] (n = 35 vs 1134) |
| 1 h SMA 20 ahead within 1 ATR (any RSI) | 57 % [46, 68] (n = 77) | 65 % [62, 68] (n = 1092) | -7.6 pp [-19.1, +3.9] (n = 77 vs 1092) |
| 1 h SMA 20 ahead within 1 ATR, RSI 40-60 | 56 % [44, 67] (n = 66) | 65 % [62, 67] (n = 1103) | -8.7 pp [-21.1, +3.7] (n = 66 vs 1103) |
| confluence ≥ 1 on the 15 m only | 68 % [63, 73] (n = 290) | 63 % [60, 66] (n = 879) | +5.4 pp [-0.9, +11.6] (n = 290 vs 879) |
| confluence ≥ 1 on the 1 h only | 59 % [52, 66] (n = 178) | 65 % [62, 68] (n = 991) | -6.2 pp [-14.0, +1.6] (n = 178 vs 991) |

**The components and 15 m vs 1 h, signals** (all days)

| component | with: expectancy | without: expectancy | difference [95 % CI] |
|---|---|---|---|
| 15 m swing within 1 ATR | +0.23 R [-0.12, +0.58] (n = 120) | -0.02 R [-0.19, +0.16] (n = 557) | +0.25 R [-0.15, +0.64] (n = 120 vs 557) |
| 1 h swing within 1 ATR | -0.14 R [-0.62, +0.35] (n = 30) | +0.04 R [-0.13, +0.20] (n = 647) | -0.17 R [-0.69, +0.34] (n = 30 vs 647) |
| 15 m SMA 20 ahead within 0.5 ATR (any RSI) | +0.08 R [-0.54, +0.70] (n = 33) | +0.03 R [-0.14, +0.19] (n = 644) | +0.06 R [-0.59, +0.70] (n = 33 vs 644) |
| 15 m SMA 20 ahead within 0.5 ATR, RSI 40-60 | +0.19 R [-0.50, +0.89] (n = 29, too few cases to conclude) | +0.02 R [-0.14, +0.18] (n = 648) | +0.17 R [-0.54, +0.89] (n = 29 vs 648, too few cases to conclude) |
| 15 m SMA 20 ahead within 1 ATR (any RSI) | +0.20 R [-0.14, +0.54] (n = 75) | +0.01 R [-0.17, +0.18] (n = 602) | +0.19 R [-0.19, +0.58] (n = 75 vs 602) |
| 15 m SMA 20 ahead within 1 ATR, RSI 40-60 | +0.32 R [-0.08, +0.72] (n = 62) | -0.00 R [-0.17, +0.17] (n = 615) | +0.32 R [-0.12, +0.76] (n = 62 vs 615) |
| 1 h SMA 20 ahead within 0.5 ATR (any RSI) | +0.24 R [-0.15, +0.64] (n = 37) | +0.02 R [-0.15, +0.18] (n = 640) | +0.23 R [-0.20, +0.65] (n = 37 vs 640) |
| 1 h SMA 20 ahead within 0.5 ATR, RSI 40-60 | +0.24 R [-0.16, +0.65] (n = 35) | +0.02 R [-0.15, +0.18] (n = 642) | +0.23 R [-0.21, +0.67] (n = 35 vs 642) |
| 1 h SMA 20 ahead within 1 ATR (any RSI) | +0.21 R [-0.10, +0.51] (n = 58) | +0.01 R [-0.16, +0.18] (n = 619) | +0.19 R [-0.16, +0.55] (n = 58 vs 619) |
| 1 h SMA 20 ahead within 1 ATR, RSI 40-60 | +0.17 R [-0.13, +0.48] (n = 54) | +0.02 R [-0.16, +0.19] (n = 623) | +0.16 R [-0.19, +0.51] (n = 54 vs 623) |
| confluence ≥ 1 on the 15 m only | +0.26 R [-0.01, +0.53] (n = 182) | -0.06 R [-0.25, +0.14] (n = 495) | +0.32 R [-0.01, +0.65] (n = 182 vs 495) |
| confluence ≥ 1 on the 1 h only | +0.06 R [-0.20, +0.32] (n = 84) | +0.02 R [-0.16, +0.20] (n = 593) | +0.04 R [-0.28, +0.36] (n = 84 vs 593) |

**Which RSI reading separates best, touches** (the events with a 15 m or 1 h SMA 20 ahead within k ATR: the rule met on such a timeframe vs not)

| k | RSI rule (with the move) | in sample: met vs not | out of sample: met vs not |
|---|---|---|---|
| 0.5 | 40-60 (E4 §7 at the SMA 20) | -25.4 pp [-36.6, -14.2] (n = 59 vs 4, too few cases to conclude) | +14.3 pp [-33.1, +61.7] (n = 28 vs 6, too few cases to conclude) |
| 0.5 | ≥ 65 with the move (E4 §7 at the EMA 9) | n = 0 vs 63: - | n = 0 vs 34: - |
| 0.5 | ≤ 35 with the move (its mirror) | n = 1 vs 62: - | n = 0 vs 34: - |
| 0.5 | ≥ 70 with the move (overbought into the level) | n = 0 vs 63: - | n = 0 vs 34: - |
| 0.5 | ≤ 30 with the move | n = 1 vs 62: - | n = 0 vs 34: - |
| 1 | 40-60 (E4 §7 at the SMA 20) | -34.0 pp [-43.7, -24.4] (n = 94 vs 8, too few cases to conclude) | +7.7 pp [-24.8, +40.2] (n = 52 vs 12, too few cases to conclude) |
| 1 | ≥ 65 with the move (E4 §7 at the EMA 9) | n = 1 vs 101: - | n = 0 vs 64: - |
| 1 | ≤ 35 with the move (its mirror) | +32.3 pp [+23.1, +41.6] (n = 3 vs 99, too few cases to conclude) | n = 0 vs 64: - |
| 1 | ≥ 70 with the move (overbought into the level) | n = 0 vs 102: - | n = 0 vs 64: - |
| 1 | ≤ 30 with the move | +32.0 pp [+22.8, +41.2] (n = 2 vs 100, too few cases to conclude) | n = 0 vs 64: - |

**The RSI with the move by bucket, touches** (SMA 20 ahead within 1 ATR on that timeframe; all days)

| RSI with the move | 15 m: reversal share | 1 h: reversal share |
|---|---|---|
| ≤ 30 | 100 % [21, 100] (n = 1, too few cases to conclude) | 100 % [21, 100] (n = 1, too few cases to conclude) |
| 30-35 | - | 100 % [21, 100] (n = 1, too few cases to conclude) |
| 35-40 | 80 % [49, 94] (n = 10, too few cases to conclude) | 67 % [30, 90] (n = 6, too few cases to conclude) |
| 40-60 | 67 % [57, 76] (n = 92) | 56 % [44, 67] (n = 66) |
| 60-65 | 0 % [0, 79] (n = 1, too few cases to conclude) | 33 % [6, 79] (n = 3, too few cases to conclude) |
| 65-70 | 0 % [0, 79] (n = 1, too few cases to conclude) | - |
| ≥ 70 | - | - |

**The RSI with the move by bucket, every touch** (whatever the SMA; all days)

| RSI with the move | 15 m: reversal share | 1 h: reversal share |
|---|---|---|
| ≤ 30 | 53 % [37, 69] (n = 34) | 64 % [43, 80] (n = 22, too few cases to conclude) |
| 30-35 | 52 % [37, 67] (n = 40) | 53 % [39, 67] (n = 43) |
| 35-40 | 62 % [51, 71] (n = 91) | 71 % [60, 79] (n = 85) |
| 40-60 | 66 % [62, 69] (n = 661) | 64 % [60, 67] (n = 660) |
| 60-65 | 71 % [64, 78] (n = 156) | 69 % [62, 76] (n = 157) |
| 65-70 | 69 % [59, 77] (n = 93) | 68 % [58, 76] (n = 108) |
| ≥ 70 | 51 % [41, 61] (n = 94) | 54 % [44, 64] (n = 94) |

**Which RSI reading separates best, signals** (the events with a 15 m or 1 h SMA 20 ahead within k ATR: the rule met on such a timeframe vs not)

| k | RSI rule (with the move) | in sample: met vs not | out of sample: met vs not |
|---|---|---|---|
| 0.5 | 40-60 (E4 §7 at the SMA 20) | +0.38 R [-0.87, +1.63] (n = 39 vs 4, too few cases to conclude) | +1.06 R [+0.60, +1.51] (n = 23 vs 2, too few cases to conclude) |
| 0.5 | ≥ 65 with the move (E4 §7 at the EMA 9) | n = 0 vs 43: - | n = 0 vs 25: - |
| 0.5 | ≤ 35 with the move (its mirror) | n = 1 vs 42: - | n = 0 vs 25: - |
| 0.5 | ≥ 70 with the move (overbought into the level) | n = 0 vs 43: - | n = 0 vs 25: - |
| 0.5 | ≤ 30 with the move | n = 0 vs 43: - | n = 0 vs 25: - |
| 1 | 40-60 (E4 §7 at the SMA 20) | +0.08 R [-0.84, +0.99] (n = 68 vs 10, too few cases to conclude) | +0.71 R [+0.14, +1.29] (n = 38 vs 7, too few cases to conclude) |
| 1 | ≥ 65 with the move (E4 §7 at the EMA 9) | n = 0 vs 78: - | n = 0 vs 45: - |
| 1 | ≤ 35 with the move (its mirror) | +0.91 R [-1.45, +3.28] (n = 3 vs 75, too few cases to conclude) | n = 0 vs 45: - |
| 1 | ≥ 70 with the move (overbought into the level) | n = 0 vs 78: - | n = 0 vs 45: - |
| 1 | ≤ 30 with the move | n = 1 vs 77: - | n = 0 vs 45: - |

**The RSI with the move by bucket, signals** (SMA 20 ahead within 1 ATR on that timeframe; all days)

| RSI with the move | 15 m: expectancy | 1 h: expectancy |
|---|---|---|
| ≤ 30 | - | +3.12 R (n = 1, too few cases to conclude) |
| 30-35 | -1.00 R (n = 1, too few cases to conclude) | +1.42 R (n = 1, too few cases to conclude) |
| 35-40 | -0.18 R [-0.65, +0.29] (n = 10, too few cases to conclude) | - |
| 40-60 | +0.32 R [-0.08, +0.72] (n = 62) | +0.17 R [-0.13, +0.48] (n = 54) |
| 60-65 | -1.00 R [-1.00, -1.00] (n = 2, too few cases to conclude) | -1.00 R [-1.00, -1.00] (n = 2, too few cases to conclude) |
| 65-70 | - | - |
| ≥ 70 | - | - |

**The RSI with the move by bucket, every signal** (whatever the SMA; all days)

| RSI with the move | 15 m: expectancy | 1 h: expectancy |
|---|---|---|
| ≤ 30 | -0.36 R [-0.69, -0.04] (n = 35) | -0.07 R [-0.49, +0.35] (n = 30) |
| 30-35 | -0.08 R [-0.67, +0.50] (n = 28, too few cases to conclude) | -0.16 R [-0.63, +0.32] (n = 43) |
| 35-40 | -0.16 R [-0.39, +0.08] (n = 62) | -0.11 R [-0.35, +0.13] (n = 71) |
| 40-60 | +0.16 R [-0.10, +0.43] (n = 377) | +0.07 R [-0.17, +0.31] (n = 408) |
| 60-65 | -0.10 R [-0.34, +0.14] (n = 82) | -0.26 R [-0.53, +0.01] (n = 69) |
| 65-70 | -0.25 R [-0.63, +0.12] (n = 54) | +0.20 R [-0.34, +0.75] (n = 38) |
| ≥ 70 | +0.09 R [-0.34, +0.52] (n = 39) | +0.86 R [-0.25, +1.96] (n = 18, too few cases to conclude) |

**Distance to the 15 m swing on the trade's side, touches**

| bucket | reversal share [95 % CI] (n) |
|---|---|
| < 0.5 ATR | 68 % [59, 76] (n = 109) |
| 0.5-1 ATR | 67 % [57, 76] (n = 92) |
| 1-2 ATR | 75 % [68, 81] (n = 170) |
| ≥ 2 ATR | 61 % [58, 64] (n = 798) |

**The 15 m SMA 20 relative to the move, touches**

| bucket | reversal share [95 % CI] (n) |
|---|---|
| behind (already crossed) | 67 % [64, 70] (n = 778) |
| ahead 0-0.5 ATR | 77 % [65, 86] (n = 60) |
| ahead 0.5-1 ATR | 56 % [41, 69] (n = 45) |
| ahead 1-2 ATR | 61 % [52, 70] (n = 101) |
| ahead ≥ 2 ATR | 52 % [45, 59] (n = 185) |

**Distance to the 1 h swing on the trade's side, touches**

| bucket | reversal share [95 % CI] (n) |
|---|---|
| < 0.5 ATR | 59 % [46, 71] (n = 56) |
| 0.5-1 ATR | 63 % [50, 74] (n = 57) |
| 1-2 ATR | 70 % [60, 79] (n = 94) |
| ≥ 2 ATR | 64 % [61, 67] (n = 962) |

**The 1 h SMA 20 relative to the move, touches**

| bucket | reversal share [95 % CI] (n) |
|---|---|
| behind (already crossed) | 65 % [62, 68] (n = 777) |
| ahead 0-0.5 ATR | 60 % [44, 73] (n = 42) |
| ahead 0.5-1 ATR | 54 % [38, 70] (n = 35) |
| ahead 1-2 ATR | 62 % [48, 75] (n = 45) |
| ahead ≥ 2 ATR | 64 % [58, 70] (n = 270) |

**Distance to the 15 m swing on the trade's side, signals**

| bucket | expectancy [95 % CI] (n) |
|---|---|
| < 0.5 ATR | +0.14 R [-0.26, +0.55] (n = 63) |
| 0.5-1 ATR | +0.33 R [-0.26, +0.91] (n = 57) |
| 1-2 ATR | +0.05 R [-0.22, +0.33] (n = 109) |
| ≥ 2 ATR | -0.03 R [-0.24, +0.18] (n = 448) |

**The 15 m SMA 20 relative to the move, signals**

| bucket | expectancy [95 % CI] (n) |
|---|---|
| behind (already crossed) | +0.08 R [-0.16, +0.32] (n = 409) |
| ahead 0-0.5 ATR | +0.08 R [-0.54, +0.70] (n = 33) |
| ahead 0.5-1 ATR | +0.29 R [-0.08, +0.67] (n = 42) |
| ahead 1-2 ATR | -0.10 R [-0.36, +0.16] (n = 57) |
| ahead ≥ 2 ATR | -0.17 R [-0.38, +0.03] (n = 136) |

**Distance to the 1 h swing on the trade's side, signals**

| bucket | expectancy [95 % CI] (n) |
|---|---|
| < 0.5 ATR | -0.26 R [-0.99, +0.46] (n = 8, too few cases to conclude) |
| 0.5-1 ATR | -0.09 R [-0.71, +0.53] (n = 22, too few cases to conclude) |
| 1-2 ATR | -0.10 R [-0.42, +0.22] (n = 51) |
| ≥ 2 ATR | +0.05 R [-0.13, +0.22] (n = 596) |

**The 1 h SMA 20 relative to the move, signals**

| bucket | expectancy [95 % CI] (n) |
|---|---|
| behind (already crossed) | +0.01 R [-0.15, +0.18] (n = 349) |
| ahead 0-0.5 ATR | +0.24 R [-0.15, +0.64] (n = 37) |
| ahead 0.5-1 ATR | +0.14 R [-0.35, +0.64] (n = 21, too few cases to conclude) |
| ahead 1-2 ATR | -0.07 R [-0.45, +0.31] (n = 41) |
| ahead ≥ 2 ATR | +0.02 R [-0.36, +0.41] (n = 229) |

**Walk-forward by day, the confluence definition (touches):** each day, the k and RSI rule whose confluence ≥ 1 did best on the earlier days only.

71 days predicted; chosen: k 0.5, RSI any RSI (no rule) (61 days), k 1, RSI any RSI (no rule) (5 days), k 0.5, RSI ≤ 35 with the move (its mirror) (4 days), k 0.5, RSI 40-60 (E4 §7 at the SMA 20) (1 days). Flagged out of sample 67 % [62, 72] (n = 340) vs the rest 63 % [59, 66] (n = 807); difference +4.4 pp [-1.7, +10.4] (n = 340 vs 807). **No difference shown.**

**Walk-forward by day, the confluence definition (signals):**

69 days predicted; chosen: k 1, RSI 40-60 (E4 §7 at the SMA 20) (59 days), k 1, RSI any RSI (no rule) (5 days), k 0.5, RSI 40-60 (E4 §7 at the SMA 20) (4 days), k 1, RSI ≤ 30 with the move (1 days). Flagged out of sample +0.19 R [-0.03, +0.42] (n = 226) vs the rest -0.06 R [-0.28, +0.16] (n = 421); difference +0.25 R [-0.06, +0.57] (n = 226 vs 421). **No difference shown.**

**Walk-forward by day, the flow threshold (touches with confluence ≥ 1):** each day, the net threshold whose strong-flow touches reversed least on the earlier days only.

60 days predicted; chosen: net ≥ 250K (40 days), net ≥ 100K (20 days). Flagged out of sample 60 % [47, 72] (n = 58) vs the rest 67 % [61, 72] (n = 305); difference -6.5 pp [-20.3, +7.2] (n = 58 vs 305). **No difference shown.**

**M11's own tests on these signals** (`higher_tf`, unchanged):

- 'Stronger' (a level of its side within 1 ATR): a level of its side within 1 ATR: +0.12 R (n = 336); none within it: -0.06 R (n = 341); difference +0.18 R [-0.14, +0.50]. **No difference shown.**
- 'Weaker', out of sample (the low-volume test, walk-forward by day): 65 day(s) predicted; thresholds chosen: 0.5 on 1 day(s), 0.7 on 23 day(s), 1 on 41 day(s). flagged out of sample: +0.10 R (n = 46); not flagged: -0.01 R (n = 562); difference +0.11 R [-0.32, +0.54]. **No drop shown out of sample.**
<!-- m11-confluence:end -->
