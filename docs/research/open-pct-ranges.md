# The open's ±0.5…2 % levels as tradable ranges (#194, E5)

*#231 redid it on a 1 % grid with the open itself (0, ±1, ±2, ±3 %, zones of ± 0.30 % of the level's price): [its section below](#231-the-same-question-on-a-1--grid-the-open-included-0-1-2-3-), same verdict.*

**The owner's case, 2026-12-20.** The day's open (00:00 UTC) was 47,056.5, so −2 % = 46,115.4.
At **03:08:30 UTC** a 30 s candle reached 46,129.5 (0.03 % above −2 %) and closed at 46,261.0 near its high, with buy volume 1.86M against sell 1.49M USD; the price then rose to the 46,420s (the bot later shorted at 46,426).
The owner: this should have been a long, with the −2 % level treated like a wall range.

**Questions.** (1) Are the open's % levels real reversal points, against matched control levels? (2) Traded as ranges like the walls (E4 §1), which **shape** works (symmetric ±w, the inner side only, the outer side only), and which **entry** (the playbook's, or the defended-level one with a 25 bp minimum stop, fees in R, no time stop)?

**Status: rejected. The % levels are not better reversal points than levels next to them, and as ranges they lose after costs, in and out of sample, whatever the shape or entry.**
- Two years of 5-minute touches: the % levels reverse **0.1 points more often than their controls** (39.9 % vs 39.8 % at w = 0.05 %, n = 33,575 vs 101,755 resolved touches, 95 % CI −0.5 to +0.7 points); no difference at w = 0.10 or 0.20 % either.
- As trades: the in-sample pick of each entry style loses out of sample, by the same as its controls: **playbook entry, inner side ±0.2 %: −8.1 bp a trade (n = 1,221), controls −8.4 bp (n = 3,716)**; **defended entry (2 tests): −7.9 bp (n = 194), controls −7.0 bp (n = 627)**.
- **The named case would have been a long**: the playbook entry on the −2 % inner range buys at 03:10:30 at 46,249.0 (stop 46,069.3) and makes **+11.1 bp (+0.23 R)**. It is one trade of 1,221 like it out of sample, and those average −8.1 bp.

## Headline

**1. Reversal points?** (#157's event study on the two-year 5-minute Binance export, 729 days; a touch reverses if the price comes back w from the level before a 5-minute close beyond it)

| reversal w | % levels: reversal rate (resolved) | controls (resolved) | difference, 95 % CI | verdict |
|---|---|---|---|---|
| 0.05 % | 39.9 % (33,575) | 39.8 % (101,755) | +0.1 (−0.5, +0.7) pts | no difference shown |
| 0.10 % | 34.2 % (32,568) | 34.1 % (98,743) | +0.1 (−0.5, +0.7) pts | no difference shown |
| 0.20 % | 25.8 % (30,369) | 25.7 % (91,941) | +0.2 (−0.4, +0.8) pts | no difference shown |

**2. As trades** (30 s Binance spot, 2026-05-19 → 2026-12-19; R includes the round trip's taker fees)

| variant | sample | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|---|
| playbook entry, symmetric ±0.10 % | in | 2,555 | −8.2 (−9.1, −7.3) | −0.35 | 7,761 | −8.8 |
| playbook entry, **inner** ±0.20 % (pick) | in | 2,897 | −8.0 (−8.8, −7.1) | −0.35 | 8,767 | −8.8 |
| playbook entry, **outer** ±0.10 % | in | 2,359 | −9.5 (−10.2, −8.8) | −0.46 | 6,596 | −9.0 |
| defended entry (1 test, stop ≥ 25 bp) | in | 1,291 | −7.5 (−9.0, −6.0) | −0.21 | 3,831 | −7.4 |
| defended entry (2 tests, stop ≥ 25 bp) (pick) | in | 410 | −6.0 (−9.4, −2.5) | −0.17 | 1,350 | −6.8 |
| **playbook entry, inner ±0.20 %** | **out** | **1,221** | **−8.1 (−9.8, −6.4)** | −0.33 | 3,716 | −8.4 |
| **defended entry (2 tests)** | **out** | **194** | **−7.9 (−11.8, −4.0)** | −0.22 | 627 | −7.0 |

In sample = before 2026-10-20 (choose per entry style, best E [bp], ≥ 100 trades); out of sample = 2026-10-20 → 2026-12-19, run once. Controls: the same rules at levels 0.10–0.25 points from each % level (three seeds pooled).

## What the numbers say

1. **The % levels are not reversal points of their own.** Over 33,000 resolved touches, they reverse as often as levels a quarter-point away. Per level (±0.5 to ±2 %), only one of 24 level × width cells shows a difference (+1.5 %, w = 0.05 %: the % level reacts *less*, −2.2 points); about one is expected by chance.
2. **Shape: inner ≥ symmetric > outer, by about 1 bp, and the controls show the same order.** The inner side (the range between the open and the level) does best because it trades the approach before the level; the outer side waits for a move beyond it. Since the controls rank the same way, this is a property of the range mechanics, not of the % levels. The sigma-unit widths (0.02 and 0.04 sigma) do no better than the % widths.
3. **Entry: the defended style loses less per trade (−6 to −8 bp vs −8 to −9.5 bp) because its stops are wider (≥ 25 bp, so the fees are a smaller share)**; its trades are rarer (194 out of sample). Neither beats its controls.
4. **First vs later touch.** In the event study, the first touch of a % level in a day reverses *less* often than its controls at w = 0.05 % (43.4 % vs 45.9 %, −2.6 points, CI −4.6 to −0.5) and the same at 0.10 and 0.20 %. As trades, the first touch is −6.3 bp out of sample (n = 186) against −8.4 bp for later touches, with controls at −6.5 / −8.8: no edge of the level.
5. **Trend days (beyond ±1 sigma).** Levels lying beyond ±1 sigma from the open (rare: 563 resolved touches in two years) reverse +5.5 points more than their controls at w = 0.05 % (CI +0.8 to +10.3), +4.5 at 0.10 % (CI −0.1 to +9.2) and +0.3 at 0.20 %: a lead at the smallest reversal only, one of ~40 comparisons. As trades, decisions already beyond ±1 sigma are too few to say anything (58 in sample, 4 out of sample).
6. **Aggression on the touch (Deribit perpetual, 24 days, all out of sample).** Playbook entry: aggression with us (≥ 55 % of the 5 minutes' volume on our side) −6.6 bp (n = 77), against us −5.6 bp (n = 80), balanced −8.8 bp (n = 367); the controls do better with us (+2.3 bp, n = 212) than the % levels. Defended entry: 8 to 64 trades per bucket, too few. The owner's case was a buy share of 56 % on the touch candle; nothing here says that helps.

## The named case: 2026-12-20 03:08:30 UTC

The research store ends on 2026-12-19, so the report fetches that morning's BTC-PERPETUAL trades from Deribit's **public** API (not stored) and replays 2026-12-19 18:00 → 2026-12-20 04:30. The rebuilt bars match the owner's numbers exactly (open 47,056.5; the 03:08:30 candle: low 46,129.5, close 46,261.0, buy 1.86M / sell 1.49M USD).
- **Playbook entry, inner ±0.2 % (the pick):** the 03:05–03:10 candle reached the −2 % inner range [46,115.4, 46,207.6] from above (a support) and closed above it, a rejection: look to buy; the buy-stop fills at 03:10:30 at 46,249.0, stop 46,069.3 (the edge); **+11.1 bp, +0.23 R**. The owner's reading is what this rule does.
- **Defended entry (2 tests):** no signal at −2 % (one test only); it had bought the −1 % level at 03:01:30 (46,603.0) and was stopped.
- **Defended entry (1 test):** bought the −1 % and −1.5 % levels first (02:57, 03:05, both stopped, −35 bp each), then the −2 % level at 03:09:00 (46,264.5, stop 46,120.3): +0.4 bp.
One good case does not change the averages above: out of sample, the same rule took 124 trades at the −2 % level for −4.8 bp a trade (CI −16.2 to +6.5) and 1,221 at all % levels for −8.1 bp.

## Proposal for the owner (tier 2: your decision)

- **Do not add the open's % levels to the playbook as ranges.** They are not reversal points beyond what any nearby level is, and traded with today's mechanics they lose about 8 bp a trade, like their controls.
- **Keep them on the chart as context** (as #157 decided): they mark how far the day has gone, which is how the volatility study uses sigma.
- **If you want to keep testing the idea,** the one lead is the far levels on trend days (beyond ±1 sigma, a small reversal): about 560 touches in two years and only at the smallest reversal. Shadow-journal it before any trading.
- **The inner side is the better shape for any range** (walls included): a 1 bp effect seen on the controls too. Worth a check in the wall-range width study (M2), not a change on its own.

## Caveats and data

- **Spot for the history, the perpetual for aggression.** Event study: 729 days of 5-minute Binance spot (2024-12-20 → 2026-12-18). Trades: 616,320 bars of 30 s Binance spot (2026-05-19 → 2026-12-19). Deribit BTC-PERPETUAL 30 s with buy/sell volume: 24 days on disk at the time of the run (2026-11-26 → 2026-12-19; the 90-day download is still adding older days), all out of sample, used for the aggression split only.
- **The side is set by the approach** (a level met from above is a support), not by the level's sign: −2 % approached from below is traded as a resistance.
- **No walls**: the % ranges are traded on their own (the issue's "walls not required"); the range width is w (% of the level) or c × sigma; X5 and the runner target the next % levels toward the open and the open itself.
- One fill per trade, no flow gate, no re-entries; execution as today (taker entry, maker steps 1–3 with a one-tick trade-through, taker stops).
- About 60 trade variants and 40 event-study splits were looked at; isolated "significant" cells are expected by chance.

## Method

Code: `src/agentic_daytrade_lab/research/open_ranges.py` (the study and the case), `research/open_levels.py` (#157's event study; `days_from_bars` adapts the research store's 5-minute bars), `research/playbook.py` (`levels="open_pct"`, `shape`, `range_pct`, `control_seed`; `run_signals` for the defended entries), `research/defended_levels.py` (the detector).
Tests: `tests/test_research_playbook.py` (the shapes of a % range, seeded controls 0.10–0.25 points away, the 5-minute adapter, no look-ahead in the replay); `tests/test_research_open_levels.py` (#157's touches and outcomes).
Run it: `adl-research --root research-data open-ranges --report docs/research/open-pct-ranges.md` (≈ 3–4 minutes; `--no-case-fetch` skips the public trades of the named case).

| Step | What |
|---|---|
| Levels | Each UTC day, the open of the 00:00 bar × (1 ± 0.5 / 1 / 1.5 / 2 %); controls 0.10–0.25 points away on a random side (#157), three seeds. |
| Event study | A 5-minute candle reaches the level from the close before it; reversal = w back from the level before a 5-minute close beyond it; break = such a close; the day's end = unresolved (left out of the rates). A normal-approximation 95 % CI on the difference, as #157. |
| Ranges | symmetric [L − w, L + w]; inner [L, L + w] below the open, [L − w, L] above; outer the other side. w = 0.05 / 0.10 / 0.20 % of the level, or 0.02 / 0.04 × sigma_day (DVOL). |
| Playbook entry | A 5-minute close in the range or a rejection at it, the side by the approach; a stop at the last 30 s close moved with each close in the zone; the stop at the last swing, clamped one half-width beyond the range. |
| Defended entry | `defended_levels.detect` with only the % levels: a 30 s test within 6 bp, wick ≥ 0.4, volume ≥ 1.5× the 30-minute median, 1 or 2 tests in 60 min; a stop one tick past the rejection bar, 6 bars; the stop 2 bp past the tests' extreme and ≥ 25 bp; no time stop. |
| Exits | E4 §5–§6 (`playbook.py`): EMA 9 / SMA 20 / VWAP / swing (merge 0.25 ATR), X5 = the next % range toward the open (30 s signal), the runner to the one after; break-even after exits 1 and 2. |
| Choice | Per entry style, the best in-sample E [bp] (≥ 100 trades); once out of sample with its controls. |

<!-- results:start -->
### 1. Reversal points? (event study, #157's method)

729 complete UTC days of 5-minute Binance spot candles (2024-12-20 → 2026-12-18); 3 controls per % level, seeded.

**Reversal = 0.05 % back from the level** (the range half-width w)

| split | % levels: reversals / resolved (rate) | controls: reversals / resolved (rate) | difference (95 % CI) | verdict |
|---|---|---|---|---|
| all | 13382 / 33575 (39.9 %) | 40457 / 101755 (39.8 %) | +0.1 (-0.5, +0.7) pts | no difference shown |
| +0.5 % | 2559 / 6777 (37.8 %) | 7786 / 20937 (37.2 %) | +0.6 (-0.8, +1.9) pts | no difference shown |
| +1 % | 1726 / 4294 (40.2 %) | 5211 / 13075 (39.9 %) | +0.3 (-1.3, +2.0) pts | no difference shown |
| +1.5 % | 1151 / 2940 (39.1 %) | 3735 / 9022 (41.4 %) | -2.2 (-4.3, -0.2) pts | the % levels react less |
| +2 % | 863 / 2031 (42.5 %) | 2553 / 6200 (41.2 %) | +1.3 (-1.2, +3.8) pts | no difference shown |
| -0.5 % | 2843 / 7389 (38.5 %) | 8284 / 21758 (38.1 %) | +0.4 (-0.9, +1.7) pts | no difference shown |
| -1 % | 1761 / 4273 (41.2 %) | 5466 / 13239 (41.3 %) | -0.1 (-1.8, +1.6) pts | no difference shown |
| -1.5 % | 1386 / 3368 (41.2 %) | 4191 / 9959 (42.1 %) | -0.9 (-2.9, +1.0) pts | no difference shown |
| -2 % | 1093 / 2503 (43.7 %) | 3231 / 7565 (42.7 %) | +1.0 (-1.3, +3.2) pts | no difference shown |
| first touch | 1299 / 2995 (43.4 %) | 4136 / 9002 (45.9 %) | -2.6 (-4.6, -0.5) pts | the % levels react less |
| later touch | 12083 / 30580 (39.5 %) | 36321 / 92753 (39.2 %) | +0.4 (-0.3, +1.0) pts | no difference shown |
| level beyond ±1 sigma | 239 / 563 (42.5 %) | 571 / 1547 (36.9 %) | +5.5 (+0.8, +10.3) pts | the % levels react more |
| level inside ±1 sigma | 13143 / 33012 (39.8 %) | 39886 / 100208 (39.8 %) | +0.0 (-0.6, +0.6) pts | no difference shown |

**Reversal = 0.1 % back from the level** (the range half-width w)

| split | % levels: reversals / resolved (rate) | controls: reversals / resolved (rate) | difference (95 % CI) | verdict |
|---|---|---|---|---|
| all | 11127 / 32568 (34.2 %) | 33653 / 98743 (34.1 %) | +0.1 (-0.5, +0.7) pts | no difference shown |
| +0.5 % | 2049 / 6519 (31.4 %) | 6206 / 20129 (30.8 %) | +0.6 (-0.7, +1.9) pts | no difference shown |
| +1 % | 1440 / 4152 (34.7 %) | 4289 / 12679 (33.8 %) | +0.9 (-0.8, +2.5) pts | no difference shown |
| +1.5 % | 976 / 2869 (34.0 %) | 3157 / 8765 (36.0 %) | -2.0 (-4.0, +0.0) pts | no difference shown |
| +2 % | 741 / 1980 (37.4 %) | 2198 / 6066 (36.2 %) | +1.2 (-1.3, +3.6) pts | no difference shown |
| -0.5 % | 2270 / 7147 (31.8 %) | 6717 / 21005 (32.0 %) | -0.2 (-1.5, +1.0) pts | no difference shown |
| -1 % | 1507 / 4159 (36.2 %) | 4654 / 12924 (36.0 %) | +0.2 (-1.5, +1.9) pts | no difference shown |
| -1.5 % | 1176 / 3284 (35.8 %) | 3615 / 9740 (37.1 %) | -1.3 (-3.2, +0.6) pts | no difference shown |
| -2 % | 968 / 2458 (39.4 %) | 2817 / 7435 (37.9 %) | +1.5 (-0.7, +3.7) pts | no difference shown |
| first touch | 1186 / 2995 (39.6 %) | 3714 / 9002 (41.3 %) | -1.7 (-3.7, +0.4) pts | no difference shown |
| later touch | 9941 / 29573 (33.6 %) | 29939 / 89741 (33.4 %) | +0.3 (-0.4, +0.9) pts | no difference shown |
| level beyond ±1 sigma | 185 / 533 (34.7 %) | 452 / 1498 (30.2 %) | +4.5 (-0.1, +9.2) pts | no difference shown |
| level inside ±1 sigma | 10942 / 32035 (34.2 %) | 33201 / 97245 (34.1 %) | +0.0 (-0.6, +0.6) pts | no difference shown |

**Reversal = 0.2 % back from the level** (the range half-width w)

| split | % levels: reversals / resolved (rate) | controls: reversals / resolved (rate) | difference (95 % CI) | verdict |
|---|---|---|---|---|
| all | 7848 / 30369 (25.8 %) | 23591 / 91941 (25.7 %) | +0.2 (-0.4, +0.8) pts | no difference shown |
| +0.5 % | 1374 / 6016 (22.8 %) | 4110 / 18605 (22.1 %) | +0.7 (-0.5, +2.0) pts | no difference shown |
| +1 % | 993 / 3829 (25.9 %) | 2994 / 11761 (25.5 %) | +0.5 (-1.1, +2.1) pts | no difference shown |
| +1.5 % | 694 / 2688 (25.8 %) | 2243 / 8153 (27.5 %) | -1.7 (-3.6, +0.2) pts | no difference shown |
| +2 % | 546 / 1859 (29.4 %) | 1549 / 5671 (27.3 %) | +2.1 (-0.3, +4.4) pts | no difference shown |
| -0.5 % | 1555 / 6657 (23.4 %) | 4606 / 19483 (23.6 %) | -0.3 (-1.5, +0.9) pts | no difference shown |
| -1 % | 1086 / 3881 (28.0 %) | 3254 / 12037 (27.0 %) | +0.9 (-0.7, +2.6) pts | no difference shown |
| -1.5 % | 869 / 3095 (28.1 %) | 2697 / 9144 (29.5 %) | -1.4 (-3.3, +0.4) pts | no difference shown |
| -2 % | 731 / 2344 (31.2 %) | 2138 / 7087 (30.2 %) | +1.0 (-1.1, +3.2) pts | no difference shown |
| first touch | 958 / 2993 (32.0 %) | 2938 / 8999 (32.6 %) | -0.6 (-2.6, +1.3) pts | no difference shown |
| later touch | 6890 / 27376 (25.2 %) | 20653 / 82942 (24.9 %) | +0.3 (-0.3, +0.9) pts | no difference shown |
| level beyond ±1 sigma | 111 / 485 (22.9 %) | 317 / 1402 (22.6 %) | +0.3 (-4.1, +4.6) pts | no difference shown |
| level inside ±1 sigma | 7737 / 29884 (25.9 %) | 23274 / 90539 (25.7 %) | +0.2 (-0.4, +0.8) pts | no difference shown |

### 2. As trades (30 s, the playbook's exits)

Data: 616,320 bars of 30 s (binance-spot), 2026-05-19 22:29 → 2026-12-19 22:29 UTC. In sample: before 2026-10-20; out of sample: from it, once. Controls: 3 seeds pooled (about 3x the trades).

**In sample, every variant:**

| variant | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] | % minus controls [bp] |
|---|---|---|---|---|---|---|
| playbook entry, sym ±0.05 % | 2,499 | -9.3 (-9.9, -8.6) | -0.45 | 7,124 | -8.8 | -0.5 |
| playbook entry, sym ±0.1 % | 2,555 | -8.2 (-9.1, -7.3) | -0.35 | 7,761 | -8.8 | +0.6 |
| playbook entry, sym ±0.2 % | 3,408 | -8.4 (-9.1, -7.6) | -0.33 | 8,237 | -8.8 | +0.4 |
| playbook entry, inner ±0.05 % | 2,369 | -9.5 (-10.1, -8.8) | -0.59 | 7,030 | -8.9 | -0.5 |
| playbook entry, inner ±0.1 % | 2,529 | -8.9 (-9.7, -8.1) | -0.46 | 7,411 | -8.9 | +0.0 |
| playbook entry, inner ±0.2 % | 2,897 | -8.0 (-8.8, -7.1) | -0.35 | 8,767 | -8.8 | +0.8 |
| playbook entry, outer ±0.05 % | 2,322 | -9.1 (-9.7, -8.5) | -0.58 | 6,598 | -8.8 | -0.4 |
| playbook entry, outer ±0.1 % | 2,359 | -9.5 (-10.2, -8.8) | -0.46 | 6,596 | -9.0 | -0.5 |
| playbook entry, outer ±0.2 % | 2,188 | -9.1 (-10.1, -8.1) | -0.35 | 6,486 | -8.9 | -0.2 |
| playbook entry, sym ±0.02 sigma | 2,488 | -9.2 (-9.9, -8.6) | -0.49 | 6,909 | -8.6 | -0.6 |
| playbook entry, sym ±0.04 sigma | 2,469 | -8.8 (-9.7, -7.9) | -0.37 | 7,624 | -9.0 | +0.2 |
| playbook entry, inner ±0.02 sigma | 2,307 | -9.5 (-10.2, -8.9) | -0.64 | 6,833 | -9.2 | -0.4 |
| playbook entry, inner ±0.04 sigma | 2,589 | -9.3 (-10.1, -8.6) | -0.51 | 7,195 | -8.9 | -0.5 |
| playbook entry, outer ±0.02 sigma | 2,267 | -9.2 (-9.8, -8.7) | -0.62 | 6,420 | -8.9 | -0.4 |
| playbook entry, outer ±0.04 sigma | 2,348 | -9.4 (-10.1, -8.7) | -0.49 | 6,738 | -8.9 | -0.5 |
| defended entry (1 test), 0.1 % targets | 1,291 | -7.5 (-9.0, -6.0) | -0.21 | 3,831 | -7.4 | -0.1 |
| defended entry (2 tests), 0.1 % targets | 410 | -6.0 (-9.4, -2.5) | -0.17 | 1,350 | -6.8 | +0.9 |

**Chosen in sample (best E [bp], n ≥ 100), per entry style:** playbook entry, inner ±0.2 %; defended entry (2 tests), 0.1 % targets.

**Out of sample (once):**

| variant | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] | % minus controls [bp] |
|---|---|---|---|---|---|---|
| **playbook entry, inner ±0.2 %, OUT OF SAMPLE** | 1,221 | -8.1 (-9.8, -6.4) | -0.33 | 3,716 | -8.4 | +0.3 |
| **defended entry (2 tests), 0.1 % targets, OUT OF SAMPLE** | 194 | -7.9 (-11.8, -4.0) | -0.22 | 627 | -7.0 | -0.8 |

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| playbook entry, inner ±0.2 %, out of sample | 1,221 | 29 | -0.33 (-0.38, -0.28) | -8.1 | +0.03 | +0.70 / -0.75 | 0.38 | 407.7 | 0.52 / 2.56 | 14 / 8 / 3 % | 15.0 | 30.6 |
| defended entry (2 tests), 0.1 % targets, out of sample | 194 | 35 | -0.22 (-0.33, -0.11) | -7.9 | +0.03 | +0.60 / -0.67 | 0.48 | 44.2 | 0.66 / 2.57 | 18 / 9 / 3 % | 23.5 | 35.0 |

#### Splits, out of sample: playbook entry, inner ±0.2 % (controls beside it)

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 249 | -7.7 (-10.4, -4.9) | -0.32 | 876 | -9.1 |
| +1 % | 90 | -7.6 (-12.1, -3.1) | -0.28 | 310 | -4.4 |
| +1.5 % | 90 | -8.9 (-15.6, -2.2) | -0.41 | 185 | -8.5 |
| +2 % | 77 | -11.9 (-16.8, -7.1) | -0.47 | 200 | -10.7 |
| -0.5 % | 307 | -8.8 (-11.2, -6.4) | -0.35 | 1,025 | -8.5 |
| -1 % | 157 | -6.7 (-10.9, -2.5) | -0.32 | 437 | -9.2 |
| -1.5 % | 127 | -9.8 (-14.0, -5.7) | -0.34 | 344 | -10.8 |
| -2 % | 124 | -4.8 (-16.2, +6.5) | -0.22 | 339 | -5.4 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 186 | -6.3 (-12.5, -0.2) | -0.30 | 576 | -6.5 |
| later | 1,035 | -8.4 (-10.1, -6.8) | -0.34 | 3,140 | -8.8 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| beyond ±1 sigma | 4 | -36.9 (-47.1, -26.7) | -0.90 | 21 | -1.7 |
| inside ±1 sigma | 1,217 | -8.0 (-9.7, -6.3) | -0.33 | 3,695 | -8.4 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 463 | -8.0 (-10.9, -5.0) | -0.33 | 1,380 | -8.8 |
| Europe 08-13 | 264 | -7.8 (-10.7, -5.0) | -0.33 | 784 | -8.6 |
| US 13-21 | 388 | -8.3 (-11.6, -5.0) | -0.35 | 1,247 | -8.0 |
| late US 21-24 | 106 | -8.9 (-13.7, -4.0) | -0.30 | 305 | -8.0 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 946 | -7.7 (-9.7, -5.6) | -0.31 | 2,949 | -8.5 |
| weekend | 275 | -9.7 (-12.4, -7.0) | -0.41 | 767 | -8.0 |

#### Splits, in sample: playbook entry, inner ±0.2 %

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 832 | -7.8 (-9.1, -6.5) | -0.35 | 2,443 | -8.6 |
| +1 % | 349 | -8.8 (-11.7, -5.9) | -0.36 | 967 | -7.6 |
| +1.5 % | 168 | -9.9 (-13.5, -6.2) | -0.33 | 467 | -9.8 |
| +2 % | 140 | -9.8 (-13.3, -6.2) | -0.36 | 363 | -8.0 |
| -0.5 % | 664 | -7.3 (-9.5, -5.2) | -0.35 | 2,327 | -8.7 |
| -1 % | 381 | -6.1 (-8.4, -3.8) | -0.30 | 1,078 | -8.4 |
| -1.5 % | 211 | -8.2 (-11.1, -5.4) | -0.35 | 626 | -10.3 |
| -2 % | 152 | -10.7 (-14.7, -6.8) | -0.41 | 496 | -11.0 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 483 | -8.0 (-10.0, -6.1) | -0.35 | 1,431 | -8.4 |
| later | 2,414 | -8.0 (-8.9, -7.0) | -0.35 | 7,336 | -8.9 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| beyond ±1 sigma | 58 | -7.6 (-15.3, +0.1) | -0.39 | 201 | -10.3 |
| inside ±1 sigma | 2,839 | -8.0 (-8.9, -7.1) | -0.35 | 8,566 | -8.7 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 893 | -7.8 (-9.2, -6.4) | -0.35 | 2,838 | -8.8 |
| Europe 08-13 | 609 | -7.8 (-10.3, -5.4) | -0.35 | 1,824 | -7.9 |
| US 13-21 | 1,074 | -7.9 (-9.2, -6.6) | -0.33 | 3,209 | -9.2 |
| late US 21-24 | 321 | -9.1 (-11.3, -6.8) | -0.39 | 896 | -8.8 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 2,320 | -8.2 (-9.2, -7.2) | -0.34 | 6,782 | -8.7 |
| weekend | 577 | -7.3 (-9.0, -5.6) | -0.37 | 1,985 | -9.0 |

#### Splits, out of sample: defended entry (2 tests), 0.1 % targets (controls beside it)

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 36 | -3.8 (-11.7, +4.2) | -0.11 | 124 | -7.7 |
| +1 % | 19 | -4.5 (-16.0, +7.1) | -0.12 | 68 | -6.5 |
| +1.5 % | 20 | -3.2 (-13.1, +6.8) | -0.09 | 49 | -4.4 |
| +2 % | 17 | -19.4 (-28.0, -10.7) | -0.55 | 46 | -10.4 |
| -0.5 % | 43 | -11.4 (-18.2, -4.6) | -0.32 | 130 | -6.4 |
| -1 % | 20 | -14.3 (-25.8, -2.7) | -0.41 | 91 | -7.3 |
| -1.5 % | 27 | -11.6 (-19.7, -3.5) | -0.33 | 81 | -4.7 |
| -2 % | 12 | +14.4 (-21.1, +49.8) | +0.41 | 38 | -11.6 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 129 | -7.3 (-12.3, -2.2) | -0.20 | 374 | -8.7 |
| later | 65 | -9.1 (-15.3, -3.0) | -0.26 | 253 | -4.6 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| beyond ±1 sigma | 4 | +17.7 (-76.4, +111.8) | +0.50 | 6 | +17.9 |
| inside ±1 sigma | 190 | -8.4 (-12.0, -4.8) | -0.24 | 621 | -7.3 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 61 | -8.7 (-14.7, -2.8) | -0.25 | 230 | -9.7 |
| Europe 08-13 | 46 | -10.8 (-18.2, -3.4) | -0.31 | 147 | -8.0 |
| US 13-21 | 69 | -4.5 (-12.3, +3.4) | -0.12 | 185 | -4.0 |
| late US 21-24 | 18 | -10.6 (-21.2, +0.1) | -0.30 | 65 | -4.2 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 140 | -8.5 (-13.3, -3.6) | -0.24 | 467 | -5.7 |
| weekend | 54 | -6.4 (-12.6, -0.2) | -0.18 | 160 | -11.0 |

#### Splits, in sample: defended entry (2 tests), 0.1 % targets

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 91 | -3.7 (-7.9, +0.5) | -0.11 | 287 | -8.1 |
| +1 % | 56 | -6.9 (-12.5, -1.4) | -0.20 | 194 | -6.8 |
| +1.5 % | 28 | -13.6 (-20.0, -7.2) | -0.39 | 106 | -4.9 |
| +2 % | 23 | -7.0 (-27.5, +13.5) | -0.20 | 49 | +23.6 |
| -0.5 % | 91 | -1.9 (-14.1, +10.3) | -0.06 | 328 | -8.2 |
| -1 % | 63 | -10.2 (-15.8, -4.7) | -0.29 | 190 | -7.8 |
| -1.5 % | 39 | -4.8 (-12.0, +2.5) | -0.14 | 113 | -9.8 |
| -2 % | 19 | -8.6 (-21.0, +3.8) | -0.25 | 83 | -11.3 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 275 | -7.7 (-10.4, -5.0) | -0.22 | 831 | -6.5 |
| later | 135 | -2.4 (-11.3, +6.4) | -0.07 | 519 | -7.4 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| beyond ±1 sigma | 17 | +9.3 (-16.3, +34.8) | +0.27 | 35 | +24.2 |
| inside ±1 sigma | 393 | -6.6 (-10.0, -3.2) | -0.19 | 1,315 | -7.7 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 102 | -8.3 (-12.7, -3.8) | -0.24 | 367 | -7.0 |
| Europe 08-13 | 97 | -1.8 (-13.3, +9.8) | -0.05 | 285 | -7.4 |
| US 13-21 | 154 | -5.1 (-9.6, -0.7) | -0.15 | 545 | -6.5 |
| late US 21-24 | 57 | -11.2 (-15.4, -7.0) | -0.32 | 153 | -6.5 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 336 | -5.3 (-9.3, -1.3) | -0.15 | 1,083 | -7.0 |
| weekend | 74 | -8.9 (-13.9, -3.9) | -0.25 | 267 | -6.0 |

### Deribit BTC-PERPETUAL (69,120 bars of 30 s (deribit-perp), 2026-11-26 00:00 → 2026-12-20 00:00 UTC; inside the out-of-sample months), with aggression

#### playbook entry, inner ±0.2 %

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 113 | -11.9 (-15.8, -8.0) | -0.38 | 409 | -9.0 |
| +1 % | 52 | -12.9 (-18.6, -7.3) | -0.45 | 198 | -6.8 |
| +1.5 % | 43 | -5.2 (-15.0, +4.6) | -0.19 | 131 | -1.3 |
| +2 % | 75 | -12.5 (-17.0, -8.0) | -0.40 | 161 | -8.7 |
| -0.5 % | 82 | -8.6 (-15.7, -1.6) | -0.20 | 273 | -4.0 |
| -1 % | 63 | -8.2 (-13.5, -2.8) | -0.34 | 169 | -5.8 |
| -1.5 % | 44 | -5.5 (-19.3, +8.3) | -0.17 | 175 | -8.2 |
| -2 % | 52 | +9.0 (-18.2, +36.2) | +0.12 | 128 | -2.3 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 76 | -2.2 (-18.2, +13.8) | -0.05 | 248 | -2.2 |
| later | 448 | -8.9 (-12.0, -5.8) | -0.31 | 1,396 | -7.1 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| inside ±1 sigma | 524 | -8.0 (-11.5, -4.4) | -0.27 | 1,644 | -6.3 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 213 | -5.1 (-11.6, +1.4) | -0.18 | 688 | -7.4 |
| Europe 08-13 | 91 | -9.7 (-15.5, -4.0) | -0.28 | 329 | -3.7 |
| US 13-21 | 177 | -10.4 (-16.4, -4.3) | -0.37 | 488 | -5.6 |
| late US 21-24 | 43 | -8.6 (-15.4, -1.8) | -0.31 | 139 | -10.0 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 399 | -7.7 (-12.2, -3.2) | -0.26 | 1,244 | -5.9 |
| weekend | 125 | -8.8 (-12.5, -5.1) | -0.33 | 400 | -7.6 |

**Aggression on the touch**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| against us (≤ 45 %) | 80 | -5.6 (-20.0, +8.8) | -0.18 | 228 | -2.6 |
| aggression with us (≥ 55 %) | 77 | -6.6 (-14.9, +1.8) | -0.26 | 212 | +2.3 |
| balanced | 367 | -8.8 (-12.3, -5.2) | -0.30 | 1,204 | -8.5 |

#### defended entry (2 tests), 0.1 % targets

**Level**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| +0.5 % | 22 | -11.0 (-20.5, -1.5) | -0.31 | 54 | -9.8 |
| +1 % | 8 | +12.3 (-8.4, +33.0) | +0.35 | 27 | -17.3 |
| +1.5 % | 11 | -4.2 (-14.0, +5.5) | -0.12 | 23 | -11.2 |
| +2 % | 8 | -27.6 (-35.6, -19.6) | -0.79 | 54 | -9.4 |
| -0.5 % | 17 | -14.6 (-23.8, -5.4) | -0.41 | 37 | +1.4 |
| -1 % | 9 | +9.2 (-48.4, +66.7) | +0.27 | 51 | -6.6 |
| -1.5 % | 10 | +2.1 (-14.0, +18.2) | +0.06 | 22 | -14.6 |
| -2 % | 3 | -7.4 (-32.9, +18.1) | -0.21 | 12 | -13.9 |

**First vs later touch of the day**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| first | 55 | -4.0 (-14.8, +6.7) | -0.11 | 155 | -9.5 |
| later | 33 | -10.8 (-18.6, -3.1) | -0.31 | 125 | -8.5 |

**Already beyond ±1 sigma at the decision**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| inside ±1 sigma | 88 | -6.6 (-13.9, +0.8) | -0.18 | 280 | -9.1 |

**Session (UTC)**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| Asia 00-08 | 29 | -3.5 (-22.0, +15.0) | -0.10 | 109 | -7.6 |
| Europe 08-13 | 15 | -19.5 (-30.2, -8.7) | -0.56 | 68 | -9.9 |
| US 13-21 | 32 | -0.5 (-8.5, +7.5) | -0.01 | 79 | -9.5 |
| late US 21-24 | 12 | -14.0 (-28.3, +0.3) | -0.39 | 24 | -12.2 |

**Weekday / weekend**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| weekday | 59 | -7.5 (-17.8, +2.8) | -0.21 | 197 | -7.1 |
| weekend | 29 | -4.7 (-12.4, +3.0) | -0.13 | 83 | -13.8 |

**Aggression on the touch**

| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |
|---|---|---|---|---|---|
| against us (≤ 45 %) | 16 | -8.6 (-20.3, +3.2) | -0.24 | 44 | -18.4 |
| aggression with us (≥ 55 %) | 8 | -25.1 (-31.0, -19.3) | -0.72 | 30 | -10.4 |
| balanced | 64 | -3.7 (-13.2, +5.7) | -0.10 | 206 | -6.9 |

### The owner's case: 2026-12-20 03:08:30 UTC, the -2 % level

Bars: Deribit public trades (fetched for the report, not stored).
Open 47,056.5 (the owner: 47,056.5); -2 % = 46,115.4. The 30 s candle of 03:08:30: low 46,129.5, close 46,261.0, buy 1.86M / sell 1.49M USD.

| variant | what the replay does | entry (UTC) | side | fill | stop | result [bp] / [R] |
|---|---|---|---|---|---|---|
| playbook entry, inner ±0.2 % | -2 % range | 03:10:30 | long | 46,249.0 | 46,069.3 | +11.1 / +0.23 |
| defended entry (2 tests), 0.1 % targets | -1 % range | 03:01:30 | long | 46,603.0 | 46,486.0 | -35.2 / -1.01 |
| defended entry (1 test), 0.1 % targets | -1 % range | 02:57:00 | long | 46,645.5 | 46,528.4 | -35.2 / -1.01 |
| defended entry (1 test), 0.1 % targets | -1.5 % range | 03:05:00 | long | 46,419.0 | 46,302.5 | -35.2 / -1.01 |
| defended entry (1 test), 0.1 % targets | -2 % range | 03:09:00 | long | 46,264.5 | 46,120.3 | +0.4 / +0.01 |
<!-- results:end -->

## #231: the same question on a 1 % grid, the open included (0, ±1, ±2, ±3 %)

**The owner (2026-12-21):** redo the study with 1 % steps and the open itself as a level: **0 (the 00:00 UTC open), ±1, ±2, ±3 %**. Each level has a **trade zone of ± 0.30 % of the level's price** (the wall ranges' convention: the +1 % level at 47,000 gives about 46,859–47,141). **± 0.15 %** is the one secondary sensitivity, declared before the run in case "0.3 %" meant the total width. Nothing else was varied and nothing was chosen; both were run once, in the same process.

**Status: rejected, as for #194. The open and its ±1 / ±2 / ±3 % levels are not better reversal points than levels next to them, and traded as zones they lose about 8 bp a trade after fees, in and out of sample, the same as their controls.**

**Reversal points?** (two years of 5-minute touches; a reversal is the price coming back 0.30 % of the level before a 5-minute close beyond it)

| | #194 (±0.5…2 %, reversal 0.05–0.20 %) | #231 in sample, ± 0.30 % (main) | #231 out of sample, ± 0.30 % (main) | #231, ± 0.15 % (secondary), in / out |
|---|---|---|---|---|
| all levels vs controls | +0.1 to +0.2 pts, no difference shown | 19.4 % vs 20.1 %: **−0.6 pts (−1.3, −0.0)**, the levels react *less* | 26.1 % vs 25.2 %: +0.9 pts (−1.2, +3.0), no difference | −0.9 (−1.6, −0.2) / +0.9 (−1.3, +3.0) |
| the open (0 %) | – | 14.8 % vs 16.8 %: **−2.0 pts (−2.9, −1.0)**, less | 19.1 % vs 20.0 %: −0.9 (−4.2, +2.5) | −2.5 (−3.6, −1.5) / −0.6 (−4.3, +3.0) |
| ±1 % | – | +1: +0.1 (−1.5, +1.6); −1: +1.7 (+0.1, +3.3) | +1: **+9.5 (+3.5, +15.4)**; −1: +3.3 (−1.6, +8.3) | +1: +0.1 / +7.6 (+1.6, +13.6); −1: +1.2 / +2.9 |
| ±2 % | – | +2: +1.9 (−0.5, +4.4); −2: +1.0 (−1.2, +3.2) | +2: **−6.8 (−13.3, −0.3)**; −2: −1.1 (−7.3, +5.0) | +2: +1.5 / −6.6; −2: +2.0 / +0.5 |
| ±3 % | – | +3: +1.4 (−2.6, +5.4); −3: −3.0 (−6.1, −0.0) | +3: +12.3 (−0.8, +25.4), n = 69; −3: +0.4 (−7.3, +8.1) | +3: +1.0 / +10.4; −3: −2.9 / +1.5 |

**As trades** (the bot's own playbook on the % levels as walls, 30 s bars 2026-05-20 → 2026-12-19, one exit per slice, a 25 bp minimum stop, net of every fill's fee; controls three seeds pooled)

| zone | sample | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | controls n | controls E [bp] | account: mean day, % of B (days up / days) |
|---|---|---|---|---|---|---|---|---|
| #194's best, playbook entry, inner ±0.20 % | out | 1,221 | – | −0.33 | −8.1 (−9.8, −6.4) | 3,716 | −8.4 | – |
| **± 0.30 % (main)** | in | 1,907 | 49 | −0.18 (−0.21, −0.14) | −7.3 (−9.0, −5.6) | 5,004 | −7.1 | −0.18 % (18 / 153) |
| **± 0.30 % (main)** | **out** | **1,321** | 47 | −0.18 (−0.22, −0.14) | **−8.2 (−10.3, −6.1)** | 3,324 | −8.3 | −0.24 % (4 / 61) |
| ± 0.15 % (secondary) | in | 1,774 | 44 | −0.22 (−0.25, −0.18) | −8.6 (−10.0, −7.1) | 5,153 | −8.0 | −0.21 % (15 / 153) |
| ± 0.15 % (secondary) | out | 1,111 | 42 | −0.21 (−0.26, −0.17) | −8.3 (−10.2, −6.3) | 3,198 | −8.0 | −0.24 % (6 / 61) |

### What the numbers say

1. **The open is not a reversal point; if anything it is a weaker one.** It is reached on 96 % of days (the price comes back to it after the first 5 minutes) and has the most touches, but in sample it reverses 2.0 points *less* often than levels 0.10–0.50 points from it (CI −2.9 to −1.0), at both zone widths. Out of sample: no difference. As trades it is the most traded level and loses like its controls (−9.9 bp vs −9.8 bp out of sample).
2. **No level holds up across both halves.** The in-sample leads (−1 %: +1.7 points) do not repeat out of sample; the out-of-sample ones (+1 %: +9.5 points, n = 293; +3 %: +12.3, n = 69) were not there in sample, and +2 % goes the other way (−6.8). With 7 levels × 2 halves × 2 widths and the splits, a few "significant" cells are expected by chance; the out-of-sample half has only 60 days.
3. **First touch, ±1 sigma, session: nothing.** The first touch of the day reverses as often as its controls (−1.1 points in sample, +5.8 out of sample, CIs across 0); levels beyond ±1 sigma reverse *less* in sample (−2.5) and the same out of sample; no session differs out of sample.
4. **The trades lose the same as the controls, after fees.** Gross of fees the ± 0.30 % zones make +1.8 bp in sample and +0.7 bp out of sample; the fees take ≈ 9 bp. The % levels and their controls are within 0.2 bp of each other in both halves; no level is positive out of sample (−4.7 to −21.3 bp). That is the same picture as #194 (−8.1 bp vs −8.4 bp) and #198 (the walls: ≈ −7 bp): the mechanics lose the fees, wherever the range is.
5. **The account under C3–C5 loses.** Main zone: −0.18 % of B a day in sample (18 up days of 153, the C3 drawdown reached on 68), −0.24 % out of sample (4 up of 61, C3 on 33); −0.164 BTC out of sample. The ± 0.15 % zone is no better.
6. **How often the levels are reached** (share of 729 days): +1 % 55 %, −1 % 58 %, +2 % 28 %, −2 % 34 %, +3 % 14 %, −3 % 19 %, the open 96 %. The ±3 % levels are rare (32–76 trades per level and half): their cells are the noisiest and should not be read as an edge.

### Proposal for the owner (tier 2: your decision)

- **Do not trade the open's levels as zones, on either grid.** The 1 % grid with the open changes nothing from #194: no reversal edge over nearby levels and the same ≈ 8 bp loss a trade after fees.
- **Keep them on the chart as context** (as #157 and #194 decided).
- The one thing both studies agree on is that the result does not depend on *where* the range is: the loss is the playbook's fee drag (#189, #198). Work on the fees and the exits, not on new levels.

### Caveats and data (#231)

- **Event study:** the 5-minute Binance spot export, 729 days (2024-12-20 → 2026-12-18); in sample 669 days before 2026-10-20, out of sample 60 days. The reversal is the zone's half-width (0.30 % or 0.15 % of the level), much larger than #194's 0.05–0.20 %, so the rates are lower (≈ 20 % vs ≈ 35 %); the comparison with the controls is what counts.
- **Controls** 0.10–0.50 points from each level on a random side (never closer than half the grid to the next level); the open's fall on both sides. Three per level in the event study (seed 231); three seeds in the trades. Two controls of neighbouring levels can land close to each other.
- **Trades are the bot's own playbook, not #194's proxy** (the issue asked for one exit per slice and the account under C3–C5, which only `playbook_replay` has): E4's decision at a 5-minute close, the slices' stop entries with the DCA rule, the flow gate and the trend continuation on the 87 perpetual days (Binance spot without the gate elsewhere), one exit per slice with the break-even that pays its fees and the breakout add, B from DVOL, C2–C5. The levels below the previous 5-minute close are the put walls (supports: buys) and those above the call walls (resistances: sells), the nearest three on each side, regime positive (both sides traded, as #194). X5 is the next level in the trade's direction (toward the open for a level beyond it), the runner the one after. Beyond ±3 % there are no levels on one side, so no trades.
- **The 25 bp minimum stop is a research floor** (`ReplayConfig.min_stop_bp`), not the bot's rule: the swing stop limited by the edge, moved to 25 bp from the decision's close when nearer.
- "continuation" rows are the bot's trend-continuation trades (perpetual days), which do not belong to a level.
- In sample / out of sample: before / from 2026-10-20 (#194's split); a trade belongs to the day its first slice filled.

### Method (#231)

Code: `src/agentic_daytrade_lab/research/open_grid.py` (the study, `PctWalls`), `research/open_levels.py` (`grid_pcts`, `pct_prices`, `day_levels(levels=…, control_range=…)`), `research/playbook.py` (`Config.pct_levels` with 0 once, `Config.control_range`), `research/playbook_replay.py` (`min_stop_bp`, a `WallsSource` protocol). The level set is a parameter; the default is #194's and its levels reproduce exactly (`tests/test_research_open_grid.py` freezes them).
Run it: `adl-research --root research-data open-ranges --levels 0,1,2,3 --report docs/research/open-pct-ranges.md` (≈ 30 minutes of CPU under `nice -n 19`, one process; reads nothing from Deribit). Sidecar: `open-pct-ranges-1pct-grid.json`. Run once, 2026-12-21.

<!-- open-1pct-grid:start -->
### #231 results: the 1 % grid (+3 %, +2 %, +1 %, 0 % (the open), -1 %, -2 %, -3 %)

Convention: each level's zone is **± 0.30 % of the level's price** (main); ± 0.15 % is the one secondary sensitivity, declared before the run. Run once.

#### 1. Reversal points? (event study)

729 complete UTC days of 5-minute Binance spot candles (2024-12-20 → 2026-12-18; in sample 669 days before 2026-10-20, out of sample 60). 3 controls per level, 0.10-0.50 points from it on a random side, seed 231.

**How often each level is reached** (share of days: the day's high or low reached it; the open, the price came back to it after 00:05):

| level | days reached | share |
|---|---|---|
| +3 % | 100 of 729 | 14 % |
| +2 % | 202 of 729 | 28 % |
| +1 % | 399 of 729 | 55 % |
| 0 % (the open) | 698 of 729 | 96 % |
| -1 % | 421 of 729 | 58 % |
| -2 % | 248 of 729 | 34 % |
| -3 % | 141 of 729 | 19 % |

**Reversal = 0.30 % of the level back from it (main: the zone ± 0.30 % of the level's price)**

| split | in: % levels (resolved) | in: controls (resolved) | in: difference, pts (95 % CI) | in: verdict | out: % levels (resolved) | out: controls (resolved) | out: difference, pts (95 % CI) | out: verdict |
|---|---|---|---|---|---|---|---|---|
| all | 19.4 % (19,725) | 20.1 % (57,159) | -0.6 (-1.3, -0.0) | the % levels react less | 26.1 % (2,229) | 25.2 % (6,517) | +0.9 (-1.2, +3.0) | no difference shown |
| +3 % | 26.5 % (608) | 25.1 % (1,943) | +1.4 (-2.6, +5.4) | no difference shown | 43.5 % (69) | 31.2 % (231) | +12.3 (-0.8, +25.4) | no difference shown |
| +2 % | 23.6 % (1,520) | 21.7 % (4,713) | +1.9 (-0.5, +4.4) | no difference shown | 21.4 % (224) | 28.2 % (592) | -6.8 (-13.3, -0.3) | the % levels react less |
| +1 % | 19.8 % (3,334) | 19.7 % (10,546) | +0.1 (-1.5, +1.6) | no difference shown | 31.4 % (293) | 21.9 % (980) | +9.5 (+3.5, +15.4) | the % levels react more |
| 0 % (the open) | 14.8 % (7,989) | 16.8 % (19,740) | -2.0 (-2.9, -1.0) | the % levels react less | 19.1 % (758) | 20.0 % (1,856) | -0.9 (-4.2, +2.5) | no difference shown |
| -1 % | 22.0 % (3,258) | 20.3 % (10,991) | +1.7 (+0.1, +3.3) | the % levels react more | 28.3 % (410) | 24.9 % (1,399) | +3.3 (-1.6, +8.3) | no difference shown |
| -2 % | 24.8 % (1,945) | 23.8 % (5,892) | +1.0 (-1.2, +3.2) | no difference shown | 30.7 % (283) | 31.9 % (910) | -1.1 (-7.3, +5.0) | no difference shown |
| -3 % | 25.1 % (1,071) | 28.2 % (3,334) | -3.0 (-6.1, -0.0) | the % levels react less | 32.8 % (192) | 32.4 % (549) | +0.4 (-7.3, +8.1) | no difference shown |
| first touch of the day | 23.5 % (2,009) | 24.6 % (5,889) | -1.1 (-3.2, +1.1) | no difference shown | 38.2 % (220) | 32.4 % (648) | +5.8 (-1.6, +13.1) | no difference shown |
| later touch | 18.9 % (17,716) | 19.5 % (51,270) | -0.6 (-1.3, +0.1) | no difference shown | 24.7 % (2,009) | 24.4 % (5,869) | +0.3 (-1.8, +2.5) | no difference shown |
| level beyond ±1 sigma | 22.3 % (1,735) | 24.8 % (5,371) | -2.5 (-4.8, -0.2) | the % levels react less | 28.4 % (148) | 29.1 % (364) | -0.7 (-9.4, +7.9) | no difference shown |
| level inside ±1 sigma | 19.1 % (17,990) | 19.6 % (51,788) | -0.4 (-1.1, +0.2) | no difference shown | 25.9 % (2,081) | 25.0 % (6,153) | +0.9 (-1.2, +3.1) | no difference shown |
| Asia 00-08 | 17.2 % (6,749) | 18.1 % (17,046) | -1.0 (-2.0, +0.1) | no difference shown | 24.4 % (856) | 25.8 % (2,368) | -1.3 (-4.7, +2.0) | no difference shown |
| Europe 08-13 | 16.2 % (3,302) | 16.4 % (10,190) | -0.3 (-1.7, +1.2) | no difference shown | 24.2 % (372) | 20.4 % (1,219) | +3.8 (-1.1, +8.7) | no difference shown |
| US 13-21 | 23.6 % (7,772) | 23.8 % (24,221) | -0.1 (-1.2, +0.9) | no difference shown | 30.2 % (786) | 28.6 % (2,384) | +1.5 (-2.1, +5.2) | no difference shown |
| late US 21-24 | 15.9 % (1,902) | 16.6 % (5,702) | -0.7 (-2.6, +1.2) | no difference shown | 20.9 % (215) | 18.5 % (546) | +2.4 (-3.9, +8.8) | no difference shown |

**Reversal = 0.15 % of the level back from it (secondary sensitivity: ± 0.15 %)**

| split | in: % levels (resolved) | in: controls (resolved) | in: difference, pts (95 % CI) | in: verdict | out: % levels (resolved) | out: controls (resolved) | out: difference, pts (95 % CI) | out: verdict |
|---|---|---|---|---|---|---|---|---|
| all | 28.3 % (21,504) | 29.2 % (62,600) | -0.9 (-1.6, -0.2) | the % levels react less | 34.8 % (2,440) | 33.9 % (7,091) | +0.9 (-1.3, +3.0) | no difference shown |
| +3 % | 35.6 % (658) | 34.6 % (2,110) | +1.0 (-3.2, +5.1) | no difference shown | 49.3 % (71) | 38.9 % (244) | +10.4 (-2.8, +23.5) | no difference shown |
| +2 % | 33.0 % (1,673) | 31.5 % (5,179) | +1.5 (-1.1, +4.1) | no difference shown | 31.3 % (246) | 37.9 % (662) | -6.6 (-13.5, +0.3) | no difference shown |
| +1 % | 29.1 % (3,660) | 29.0 % (11,599) | +0.1 (-1.6, +1.8) | no difference shown | 38.4 % (318) | 30.8 % (1,073) | +7.6 (+1.6, +13.6) | the % levels react more |
| 0 % (the open) | 23.3 % (8,702) | 25.8 % (21,699) | -2.5 (-3.6, -1.5) | the % levels react less | 28.5 % (841) | 29.2 % (2,032) | -0.6 (-4.3, +3.0) | no difference shown |
| -1 % | 30.9 % (3,556) | 29.7 % (12,058) | +1.2 (-0.5, +3.0) | no difference shown | 36.9 % (452) | 34.1 % (1,520) | +2.9 (-2.2, +7.9) | no difference shown |
| -2 % | 34.6 % (2,111) | 32.6 % (6,389) | +2.0 (-0.4, +4.3) | no difference shown | 40.5 % (304) | 39.9 % (979) | +0.5 (-5.8, +6.8) | no difference shown |
| -3 % | 33.8 % (1,144) | 36.7 % (3,566) | -2.9 (-6.1, +0.3) | no difference shown | 40.9 % (208) | 39.4 % (581) | +1.5 (-6.3, +9.2) | no difference shown |
| first touch of the day | 33.2 % (2,009) | 34.8 % (5,893) | -1.6 (-4.0, +0.8) | no difference shown | 44.5 % (220) | 41.2 % (650) | +3.3 (-4.3, +10.9) | no difference shown |
| later touch | 27.9 % (19,495) | 28.7 % (56,707) | -0.8 (-1.5, -0.1) | the % levels react less | 33.8 % (2,220) | 33.2 % (6,441) | +0.6 (-1.7, +2.9) | no difference shown |
| level beyond ±1 sigma | 32.0 % (1,888) | 33.7 % (5,833) | -1.7 (-4.1, +0.7) | no difference shown | 38.8 % (160) | 38.8 % (392) | -0.0 (-9.0, +8.9) | no difference shown |
| level inside ±1 sigma | 28.0 % (19,616) | 28.8 % (56,767) | -0.8 (-1.5, -0.0) | the % levels react less | 34.5 % (2,280) | 33.7 % (6,699) | +0.9 (-1.4, +3.1) | no difference shown |
| Asia 00-08 | 25.5 % (7,320) | 27.4 % (18,651) | -1.9 (-3.1, -0.7) | the % levels react less | 32.6 % (925) | 34.3 % (2,565) | -1.6 (-5.2, +1.9) | no difference shown |
| Europe 08-13 | 25.3 % (3,634) | 25.7 % (11,239) | -0.4 (-2.1, +1.2) | no difference shown | 32.2 % (413) | 29.7 % (1,338) | +2.5 (-2.6, +7.7) | no difference shown |
| US 13-21 | 32.8 % (8,409) | 32.9 % (26,355) | -0.2 (-1.3, +1.0) | no difference shown | 40.1 % (863) | 37.1 % (2,581) | +3.0 (-0.8, +6.7) | no difference shown |
| late US 21-24 | 26.0 % (2,141) | 25.5 % (6,355) | +0.4 (-1.7, +2.6) | no difference shown | 28.5 % (239) | 28.5 % (607) | -0.0 (-6.8, +6.7) | no difference shown |

#### 2. As trades (the bot's playbook on % walls)

30 s bars 2026-05-20 → 2026-12-19 (214 days, 87 on the Deribit perpetual with its flow gate, Binance spot elsewhere). In sample before 2026-10-20, out of sample from it. Stop at least 25 bp from the decision's close. A trade belongs to the day its first slice filled.

#### Zone ± 0.30 % of the level's price (main)

**Per trade, C3-C5 out of the way** (R and bp net of every fill's fee; controls: 3 seeds pooled)

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| % levels, in sample | 1,907 | 49 | -0.18 (-0.21, -0.14) | -7.3 (-9.0, -5.6) | +1.8 | -334.7 | 0.58 | 32 % | 45 % | 3.1 |
| controls, in sample | 5,004 | 48 | -0.17 (-0.19, -0.15) | -7.1 (-8.2, -6.1) | +1.9 | -863.6 | 0.59 | 33 % | 44 % | 3.1 |
| **% levels, out of sample** | 1,321 | 47 | -0.18 (-0.22, -0.14) | -8.2 (-10.3, -6.1) | +0.7 | -242.6 | 0.54 | 29 % | 46 % | 2.5 |
| controls, out of sample | 3,324 | 46 | -0.19 (-0.22, -0.17) | -8.3 (-9.7, -7.0) | +0.6 | -639.6 | 0.53 | 31 % | 44 % | 2.5 |

**By level** (E [bp] per trade, n in brackets)

| level | in: % levels | in: controls | out: % levels | out: controls |
|---|---|---|---|---|
| +3 % | -5.6 (32) | -11.2 (98) | -7.7 (50) | -11.6 (133) |
| +2 % | -5.2 (121) | -2.5 (312) | -7.2 (110) | -8.0 (313) |
| +1 % | -4.8 (357) | -6.5 (947) | -4.7 (197) | -3.3 (513) |
| 0 % (the open) | -7.5 (699) | -7.2 (1,827) | -9.9 (385) | -9.8 (959) |
| -1 % | -9.4 (418) | -6.1 (1,102) | -4.9 (299) | -7.5 (678) |
| -2 % | -7.4 (185) | -12.2 (482) | -10.3 (178) | -10.2 (446) |
| -3 % | -8.6 (76) | -8.2 (167) | -21.3 (57) | -13.2 (180) |
| continuation | -10.6 (19) | -8.1 (69) | -9.5 (45) | -6.0 (102) |

**By session** (E [bp], n)

| session | in: % levels | in: controls | out: % levels | out: controls |
|---|---|---|---|---|
| Asia 00-08 | -8.6 (570) | -7.4 (1,628) | -7.1 (498) | -9.9 (1,261) |
| Europe 08-13 | -7.1 (352) | -7.0 (951) | -10.2 (244) | -10.4 (593) |
| US 13-21 | -6.2 (795) | -6.8 (1,978) | -9.8 (456) | -6.8 (1,145) |
| late US 21-24 | -8.1 (190) | -8.1 (447) | -3.0 (123) | -4.3 (325) |

**The account with C3-C5** (the % levels; day P&L in % of that day's B; C3 -0.5 %, C4 +1 %, C5 -1.5 % a week)

| | days | with a trade | mean % of B | median | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|
| in sample | 153 | 120 | -0.178 | -0.239 | 18 | 68 | 9 | 33 | -0.15780 |
| out of sample | 61 | 56 | -0.235 | -0.498 | 4 | 33 | 4 | 5 | -0.16418 |

#### Zone ± 0.15 % of the level's price (secondary sensitivity)

**Per trade, C3-C5 out of the way** (R and bp net of every fill's fee; controls: 3 seeds pooled)

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| % levels, in sample | 1,774 | 44 | -0.22 (-0.25, -0.18) | -8.6 (-10.0, -7.1) | +0.3 | -388.4 | 0.51 | 29 % | 44 % | 2.7 |
| controls, in sample | 5,153 | 44 | -0.21 (-0.23, -0.19) | -8.0 (-8.9, -7.1) | +1.0 | -1067.4 | 0.53 | 30 % | 41 % | 2.8 |
| **% levels, out of sample** | 1,111 | 42 | -0.21 (-0.26, -0.17) | -8.3 (-10.2, -6.3) | +0.6 | -236.4 | 0.52 | 28 % | 42 % | 2.2 |
| controls, out of sample | 3,198 | 42 | -0.22 (-0.24, -0.19) | -8.0 (-9.2, -6.9) | +0.9 | -695.2 | 0.51 | 29 % | 42 % | 2.3 |

**By level** (E [bp] per trade, n in brackets)

| level | in: % levels | in: controls | out: % levels | out: controls |
|---|---|---|---|---|
| +3 % | -3.2 (32) | -8.4 (97) | -10.2 (47) | -5.7 (133) |
| +2 % | -11.4 (103) | -5.9 (338) | -8.8 (108) | -7.0 (276) |
| +1 % | -6.7 (291) | -8.9 (957) | -8.4 (151) | -3.9 (487) |
| 0 % (the open) | -10.0 (724) | -8.0 (1,942) | -10.0 (360) | -9.0 (978) |
| -1 % | -7.0 (370) | -6.9 (1,109) | -4.8 (238) | -8.8 (691) |
| -2 % | -10.3 (169) | -9.2 (518) | -7.2 (136) | -9.3 (419) |
| -3 % | -7.5 (72) | -8.8 (155) | -13.3 (55) | -11.2 (174) |
| continuation | +10.4 (13) | -14.5 (37) | -2.5 (16) | -9.3 (40) |

**By session** (E [bp], n)

| session | in: % levels | in: controls | out: % levels | out: controls |
|---|---|---|---|---|
| Asia 00-08 | -9.2 (579) | -8.3 (1,650) | -7.5 (425) | -8.6 (1,242) |
| Europe 08-13 | -8.5 (323) | -8.1 (965) | -9.8 (191) | -9.0 (604) |
| US 13-21 | -8.1 (724) | -7.9 (2,047) | -9.5 (392) | -7.6 (1,096) |
| late US 21-24 | -8.6 (148) | -7.5 (491) | -3.8 (103) | -4.7 (256) |

**The account with C3-C5** (the % levels; day P&L in % of that day's B; C3 -0.5 %, C4 +1 %, C5 -1.5 % a week)

| | days | with a trade | mean % of B | median | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|
| in sample | 153 | 117 | -0.211 | -0.205 | 15 | 66 | 5 | 36 | -0.19552 |
| out of sample | 61 | 53 | -0.237 | -0.354 | 6 | 28 | 0 | 8 | -0.16869 |

<!-- open-1pct-grid:end -->
