# Weak wall vs a much larger wall beyond: no reversal, re-entries only? (#280, E4)

**Question (the owner, 24/12).** At a wall range whose next wall beyond (in the direction of a pass-through) is k× larger, does a reversal fail more often and does the price go to the big wall instead, most of all at the monthly expiry? The decision it feeds: at a range whose ratio is ≥ k, no reversal entry; re-entries in the trend still allowed (E4 §7).

**Verdict: REJECT the ratio rule; ITERATE on the monthly expiry day.**
Neither ratio separates pass-throughs from reversals: the AUC is **0.49 (GEX) and 0.49 (OI) in sample, 0.52 and 0.51 out of sample**, every 95 % interval straddles 0.5, and no k (1.5, 2, 3, 5) gives a pass-through difference whose by-day interval excludes zero in sample, let alone out of sample. The two in-sample hints (GEX ≥ 3: +13 pp, n 34; OI ≥ 5: +13 pp, n 20) reverse out of sample (−4 pp and −15 pp). The rule would cost real reversals: at OI ≥ 2 it skips 143 touches whose reversal reached X1 in sample (69 % of the touches it blocks), for no fewer pass-throughs. **No k; neither ratio** (OI is no better than GEX). The one place the owner's reading shows is **the monthly's expiry day**: pass-throughs were **68 % (n 22) on 29/10 and 56 % (n 9) on 26/11**, against 31 % and 42 % on the other days, and the next wall was reached by expiry 81–89 % of the time against 54–55 %. That is two days, one per sample, with every touch of a day sharing its trend: a hypothesis to test on the 25/12 and 29/01 monthlies with the live per-minute walls, not a rule. Nothing changes live.

**In the specialist's terms:** the ratio rule is **REJECT** (no separation in or out of sample, and it skips more good reversals than bad ones). "No reversal entry on the monthly's expiry day" is **ITERATE**: re-run this study on 25/12 and 29/01 (the recorder's minute walls, which also cover Thursday 21:00 → Friday 05:00 BRT, the last hours before settlement, missing here), and only then, if it holds, take it to the owner as a tier-2 proposal.

## Main table

Pass-through share of the resolved touches (a 5-minute close past the range's far border before the reversal reaches X1, within 4 h), by the ratio of the next ranked wall beyond to the touched range, each read at the touch. 95 % Wilson intervals; ⚠ = fewer than 30 resolved touches.

| next wall / range | GEX, in sample | GEX, out of sample | OI, in sample | OI, out of sample |
|---|---|---|---|---|
| none | 29 % [18, 43] (n 45) | 42 % [26, 61] (n 26) ⚠ | 29 % [18, 43] (n 45) | 42 % [26, 61] (n 26) ⚠ |
| < 1 | 32 % [28, 38] (n 357) | 40 % [34, 46] (n 254) | 33 % [27, 39] (n 209) | 42 % [34, 50] (n 156) |
| 1-2 | 32 % [26, 38] (n 210) | 46 % [37, 55] (n 113) | 33 % [28, 39] (n 268) | 40 % [33, 48] (n 163) |
| 2-5 | 32 % [24, 41] (n 116) | 44 % [31, 58] (n 48) | 29 % [23, 36] (n 186) | 48 % [38, 59] (n 85) |
| > 5 | - | - | 45 % [26, 66] (n 20) ⚠ | 27 % [10, 57] (n 11) ⚠ |
| **all (today's ranking)** | 32 % [29, 35] (n 728) | 42 % [37, 47] (n 441) | 32 % [29, 35] (n 728) | 42 % [37, 47] (n 441) |

The monthly's expiry day, flagged as small (2 days, 31 touches):

| | in sample | out of sample |
|---|---|---|
| monthly expiry day (the 0DTE walls are the monthly's) ⚠ | 68 % [47, 84] (n 22, 29/10) | 56 % [27, 81] (n 9, 26/11) |
| other days | 31 % [28, 34] (n 706) | 42 % [37, 46] (n 432) |

The monthly's open interest is **62–151× the median daily expiry's** (30/10: 123×, 27/11: 62×, 25/12: 151×, median over the hourly snapshots), so the sample of monthly days is as far from the dailies as the owner said, and as small.

## What the numbers say

1. **The ratio carries no information about the outcome.** Pass-through rates are flat across the buckets (29–33 % in sample, 40–48 % out of sample), for GEX and OI alike, and the AUCs sit at 0.5. The out-of-sample period simply has more pass-throughs everywhere (42 % vs 32 %): a trendier month, not a ratio effect.
2. **The big wall is not reached more often when it is bigger.** The next wall's range is reached within 4 h in 28–33 % of the touches in sample, 23–27 % out of sample, whatever the bucket; by expiry it is reached *less* often at a ratio of 2–5 (GEX: 51 % and 31 %) than below 1 (55 % and 56 %), because a larger next wall is usually a farther one.
3. **The bot's ranking caps the GEX ratio at 4.** Ranks 2 and 3 need at least 25 % of the rank-1 gamma (`MIN_NEXT_WALL_SHARE`), so a ranked wall can never hold more than 4× another's GEX: the GEX "> 5" bucket is empty by construction, and a rule at k ≥ 5 on GEX would never fire. The owner's 181M vs 1,849M (10×) cannot be two ranked call walls of the same row; if the monitor showed them together, one of them was not a ranked wall of that row (worth checking on the monitor's labels); at 05:00 BRT on 24/12 the bot's own row had 915M vs 519M (GEX ratio 0.57) and 1,228 vs 2,506 BTC (OI ratio 2.04).
4. **The touched range is almost always the nearest wall**, so the next wall beyond is usually rank 2 or 3 further out, and its GEX is lower simply because it is farther from the price (most touches are in the GEX "< 1" bucket). OI does not have that bias, and still does not separate.
5. **The monthly expiry day is the only split that moves**: pass-throughs about double (68 % / 56 %), X2 is reached half as often (27 % / 22 % against 61 % / 48 %), and the next wall is reached by expiry more often. Weekly Fridays sit in between out of sample (53 %, n 68) but not in sample (37 %, 85 touches). The gamma regime makes no difference (positive 33 % / 41 %, negative 31 % / 43 %), nor does it interact with the GEX ratio.
6. **The monthly's own walls as targets, the days before it:** the monthly's nearest ranked wall beyond the range is reached by the monthly's expiry in 81 % of the touches, but its OI is > 5× the range's in 1,027 of 1,152 touches, so the ratio cannot tell anything apart; the pass-through rate does not rise with it (34 % at > 5×, 41 % at 2–5×).

## Method

Code: `src/agentic_daytrade_lab/research/weak_walls.py` (`adl-research weak-walls`). Tests on synthetic data: `tests/test_research_weak_walls.py`. It reuses #198's walls, #145's touch and #246/#262's exit rules.

| Step | What |
|---|---|
| Period | 2026-10-07 → 2026-12-19; in sample to 11-25, out of sample from 11-26 (#198's split), read once. |
| Candles | The #198 series: the Deribit perpetual's 30 s bars where a whole day is on disk, Binance spot elsewhere, as 5-minute candles. |
| The walls | #198's walls **repriced at each 5-minute close** (`RepricedWalls`): the last hourly snapshot's 0DTE chain read at the close's price (+ the basis), in the bars' terms. So the GEX is the one the monitor showed at that minute (it moves with the price), the OI is the snapshot's. The row known at a touch candle's open is the previous close's; a snapshot older than 90 minutes is not used. |
| A touch | #145's: a 5-minute candle reaches the near border of a ranked range (ranks 1–3) from outside, the close before it outside the range. The next touch of the same strike after the outcome. |
| Next wall beyond | The nearest ranked wall of the same side further out in the pass-through's direction (above a call range, below a put range), in the same row. Ratio = its GEX / the range's GEX, and its OI / the range's OI. None: no ranked wall beyond. Buckets: none, < 1, 1–2, 2–5, > 5 (the issue's). |
| Pass-through | A 5-minute close beyond the range's far border (a call range's high); the touch candle's own close counts. |
| Reversal to X1 / X2 | The bot's X1 (EMA 9) / X2 (SMA 20) of the previous 5-minute close, reached by a candle, as a reversal trade's target by the bot's rules: beyond the range's other edge (#246) and on the target side of the close (#262), before any pass-through. A candle's high and low come before its close (#145's convention). |
| Resolved | Pass-through or X1 within 4 h. The pass-through share is of the resolved; X1 and X2 are of all touches. |
| The big wall reached | A candle from the touch on reaches the next wall's range (its near border) within 4 h, and before the walls' expiry. Unknown (left out) when the candles end or have a gap before then. |
| The monthly | Deribit's last-Friday contract, 08:00 UTC (05:00 BRT): 30/10, 27/11, 25/12; the dailies listed after it (26–28/12) never count. Its **expiry day** = the touches whose 0DTE walls are the monthly's. |
| Days to the monthly | From the walls' expiry to the monthly's: 0, 1–2, 3–7, 8+. |
| The monthly's walls as targets | Days before the monthly: its chain as of the last hourly snapshot, ranked by the bot's code (`walls.snapshot`), moved into the bars' terms by the 0DTE chain's basis; its nearest ranked wall beyond the range. |
| OI multiple | Per hourly snapshot: the monthly's total OI / the median total OI of the daily (non-Friday) expiries listed then; the median over the snapshots. |
| Intervals | Shares: 95 % Wilson. The k split's difference and the AUC: a **day-clustered bootstrap** (2,000 and 500 draws of whole days, seeded), since a day's touches share its trend. |

## Caveats

- **The rebuilt chains never hold their own day's expiry.** Before 08:00 UTC (05:00 BRT) the 0DTE chain here is the next day's, so the "monthly expiry day" is the UTC Thursday (21:00 BRT Wednesday → 21:00 BRT Thursday) and the last hours before the Friday settlement are missing, the very hours the owner's 25/12 case is about. The recorder's minute walls have them.
- **Hourly OI.** The OI is the last snapshot's (up to 90 minutes old); the GEX is repriced every 5 minutes, not every minute.
- **Two monthly days.** 29/10 and 26/11, one per sample, 31 touches: one trending day can produce the whole effect. Do not read the monthly split as more than a lead.
- **Touches are not independent** and many buckets were looked at (about 60 cells): the bootstrap by day handles the first; the second means one or two cells will look different by chance.
- **Only ranked walls.** A big strike outside the top three by GEX is not a "next wall" here (the issue's subject is the walls the bot and the monitor show).
- **An event study, not a P&L.** The reversal's reach to X1/X2 is not a trade's result (stops, fees and the flow gate are the replay's job); the rule's cost is shown as the X1 reversals it would skip.

## How to run it

```sh
PYTHONPATH=src nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli \
    weak-walls --report docs/research/weak-vs-strong-walls.md   # [--first 2026-10-07 --last 2026-12-19]
```

One process, about 30 s; it stops (exit 3) if the 1-minute load passes 10. It rewrites the block below and `weak-vs-strong-walls.json` beside this file.

## Results (generated)

<!-- weak-walls:start -->
_Generated by `adl-research weak-walls`, 2026-10-07 → 2026-12-19: 21,312 5-minute candles, 1,183 touches of ranked ranges._

Pass-through = a 5-minute close past the range's far border before X1, of the resolved touches (pass-through or X1 within 4 h). Reversal to X1 / X2 = the bot's EMA 9 / SMA 20, as a reversal's target (beyond the range's other edge, #246, on the target side, #262), reached before a pass-through, of all touches. Next wall = the next ranked wall beyond the range in the pass-through's direction (of the touches that have one). 95 % Wilson intervals; ⚠ small = fewer than 30 resolved touches.

#### Main table: pass-through share of the resolved touches, by the ratio of the next wall beyond

| next wall / range | GEX, in sample | GEX, out of sample | OI, in sample | OI, out of sample |
|---|---|---|---|---|
| none | 29 % [18, 43] (n 45) | 42 % [26, 61] (n 26) ⚠ | 29 % [18, 43] (n 45) | 42 % [26, 61] (n 26) ⚠ |
| < 1 | 32 % [28, 38] (n 357) | 40 % [34, 46] (n 254) | 33 % [27, 39] (n 209) | 42 % [34, 50] (n 156) |
| 1-2 | 32 % [26, 38] (n 210) | 46 % [37, 55] (n 113) | 33 % [28, 39] (n 268) | 40 % [33, 48] (n 163) |
| 2-5 | 32 % [24, 41] (n 116) | 44 % [31, 58] (n 48) | 29 % [23, 36] (n 186) | 48 % [38, 59] (n 85) |
| > 5 | - | - | 45 % [26, 66] (n 20) ⚠ | 27 % [10, 57] (n 11) ⚠ |
| **all** | 32 % [29, 35] (n 728) | 42 % [37, 47] (n 441) | 32 % [29, 35] (n 728) | 42 % [37, 47] (n 441) |

#### By the GEX ratio of the next wall beyond, in sample (10-07 → 11-25)

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| none | 48 | 29 % [18, 43] | 67 % [53, 78] | 62 % [48, 75] | 3 | - | - |
| < 1 | 364 | 32 % [28, 38] | 66 % [61, 71] | 58 % [53, 63] | 7 | 28 % [23, 33] | 55 % [50, 60] |
| 1-2 | 213 | 32 % [26, 38] | 67 % [61, 73] | 60 % [53, 66] | 3 | 33 % [27, 39] | 58 % [51, 64] |
| 2-5 | 116 | 32 % [24, 41] | 68 % [59, 76] | 63 % [54, 71] | 0 | 32 % [24, 41] | 51 % [42, 60] |
| **all (today's ranking)** | 741 | 32 % [29, 35] | 67 % [63, 70] | 60 % [56, 63] | 13 | 30 % [27, 34] | 55 % [51, 59] |

#### By the OI ratio of the next wall beyond, in sample (10-07 → 11-25)

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| none | 48 | 29 % [18, 43] | 67 % [53, 78] | 62 % [48, 75] | 3 | - | - |
| < 1 | 215 | 33 % [27, 39] | 66 % [59, 72] | 58 % [51, 64] | 6 | 29 % [23, 35] | 60 % [54, 67] |
| 1-2 | 272 | 33 % [28, 39] | 66 % [60, 71] | 60 % [54, 65] | 4 | 31 % [26, 37] | 57 % [51, 63] |
| 2-5 | 186 | 29 % [23, 36] | 71 % [64, 77] | 62 % [55, 69] | 0 | 31 % [24, 38] | 47 % [40, 54] |
| > 5 ⚠ small | 20 | 45 % [26, 66] | 55 % [34, 74] | 55 % [34, 74] | 0 | 20 % [8, 42] | 45 % [26, 66] |
| **all (today's ranking)** | 741 | 32 % [29, 35] | 67 % [63, 70] | 60 % [56, 63] | 13 | 30 % [27, 34] | 55 % [51, 59] |

#### By the GEX ratio of the next wall beyond, out of sample (11-26 → 12-19)

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| none ⚠ small | 26 | 42 % [26, 61] | 58 % [39, 74] | 50 % [32, 68] | 0 | - | - |
| < 1 | 255 | 40 % [34, 46] | 60 % [54, 66] | 50 % [44, 56] | 1 | 24 % [20, 30] | 56 % [50, 62] |
| 1-2 | 113 | 46 % [37, 55] | 54 % [45, 63] | 42 % [33, 51] | 0 | 26 % [19, 34] | 63 % [54, 72] |
| 2-5 | 48 | 44 % [31, 58] | 56 % [42, 69] | 48 % [34, 62] | 0 | 27 % [17, 41] | 31 % [20, 45] |
| **all (today's ranking)** | 442 | 42 % [37, 47] | 58 % [53, 62] | 48 % [43, 52] | 1 | 25 % [21, 29] | 55 % [51, 60] |

#### By the OI ratio of the next wall beyond, out of sample (11-26 → 12-19)

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| none ⚠ small | 26 | 42 % [26, 61] | 58 % [39, 74] | 50 % [32, 68] | 0 | - | - |
| < 1 | 157 | 42 % [34, 50] | 58 % [50, 65] | 46 % [38, 54] | 1 | 27 % [21, 35] | 59 % [51, 67] |
| 1-2 | 163 | 40 % [33, 48] | 60 % [52, 67] | 48 % [41, 56] | 0 | 23 % [18, 31] | 61 % [54, 69] |
| 2-5 | 85 | 48 % [38, 59] | 52 % [41, 62] | 47 % [37, 58] | 0 | 27 % [19, 37] | 44 % [33, 54] |
| > 5 ⚠ small | 11 | 27 % [10, 57] | 73 % [43, 90] | 64 % [35, 85] | 0 | 0 % [0, 26] | 0 % [0, 26] |
| **all (today's ranking)** | 442 | 42 % [37, 47] | 58 % [53, 62] | 48 % [43, 52] | 1 | 25 % [21, 29] | 55 % [51, 60] |

#### The rule's split: ratio ≥ k against < k (touches with a next wall)

**in sample (10-07 → 11-25)**

| ratio | k | touches ≥ k (resolved) | pass-through ≥ k | pass-through < k | difference [95 % CI, by day] | X1 reversals skipped |
|---|---|---|---|---|---|---|
| GEX | 1.5 | 184 | 30 % [24, 37] | 33 % [29, 37] | -2 pp [-12 pp, +8 pp] | 128 |
| GEX | 2 | 116 | 32 % [24, 41] | 32 % [29, 36] | -0 pp [-11 pp, +11 pp] | 79 |
| GEX | 3 | 34 | 44 % [29, 61] | 32 % [28, 35] | +13 pp [-6 pp, +32 pp] | 19 |
| GEX | 5 | 0 ⚠ | - | 32 % [29, 36] | - - | 0 |
| OI | 1.5 | 299 | 32 % [27, 37] | 33 % [28, 37] | -1 pp [-9 pp, +8 pp] | 204 |
| OI | 2 | 206 | 31 % [25, 37] | 33 % [29, 37] | -2 pp [-11 pp, +7 pp] | 143 |
| OI | 3 | 97 | 33 % [24, 43] | 32 % [28, 36] | +1 pp [-10 pp, +13 pp] | 65 |
| OI | 5 | 20 ⚠ | 45 % [26, 66] | 32 % [28, 35] | +13 pp [-11 pp, +33 pp] | 11 |

**out of sample (11-26 → 12-19)**

| ratio | k | touches ≥ k (resolved) | pass-through ≥ k | pass-through < k | difference [95 % CI, by day] | X1 reversals skipped |
|---|---|---|---|---|---|---|
| GEX | 1.5 | 81 | 46 % [35, 56] | 41 % [36, 46] | +5 pp [-11 pp, +21 pp] | 44 |
| GEX | 2 | 48 | 44 % [31, 58] | 42 % [37, 47] | +2 pp [-14 pp, +19 pp] | 27 |
| GEX | 3 | 13 ⚠ | 38 % [18, 64] | 42 % [37, 47] | -4 pp [-31 pp, +40 pp] | 8 |
| GEX | 5 | 0 ⚠ | - | 42 % [37, 47] | - - | 0 |
| OI | 1.5 | 140 | 45 % [37, 53] | 40 % [35, 46] | +5 pp [-8 pp, +18 pp] | 77 |
| OI | 2 | 96 | 46 % [36, 56] | 41 % [36, 46] | +5 pp [-7 pp, +18 pp] | 52 |
| OI | 3 | 54 | 41 % [29, 54] | 42 % [37, 47] | -1 pp [-15 pp, +13 pp] | 32 |
| OI | 5 | 11 ⚠ | 27 % [10, 57] | 42 % [38, 47] | -15 pp [-42 pp, +0 pp] | 8 |

#### Which ratio separates the pass-throughs better

| sample | ratio | resolved touches with a next wall | AUC (pass-through vs reversal) [95 % CI, by day] |
|---|---|---|---|
| in sample (10-07 → 11-25) | GEX | 683 | 0.49 [0.43, 0.56] |
| in sample (10-07 → 11-25) | OI | 683 | 0.49 [0.43, 0.55] |
| out of sample (11-26 → 12-19) | GEX | 415 | 0.52 [0.46, 0.59] |
| out of sample (11-26 → 12-19) | OI | 415 | 0.51 [0.45, 0.57] |

#### Splits, in sample (10-07 → 11-25)

The monthly's expiry day (the 0DTE walls are the monthly's) against the other days:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| monthly expiry day ⚠ small | 22 | 68 % [47, 84] | 32 % [16, 53] | 27 % [13, 48] | 0 | 38 % [21, 59] | 81 % [60, 92] |
| other days | 719 | 31 % [28, 34] | 68 % [64, 71] | 61 % [57, 64] | 13 | 30 % [26, 33] | 54 % [50, 58] |

The kind of the walls' expiry:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| monthly ⚠ small | 22 | 68 % [47, 84] | 32 % [16, 53] | 27 % [13, 48] | 0 | 38 % [21, 59] | 81 % [60, 92] |
| weekly | 85 | 37 % [27, 48] | 62 % [52, 72] | 60 % [49, 70] | 1 | 31 % [22, 41] | 53 % [42, 63] |
| daily | 634 | 30 % [27, 34] | 69 % [65, 72] | 61 % [57, 64] | 12 | 30 % [26, 33] | 54 % [50, 58] |

Days from the walls' expiry to the monthly's:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| 0 (expiry day) ⚠ small | 22 | 68 % [47, 84] | 32 % [16, 53] | 27 % [13, 48] | 0 | 38 % [21, 59] | 81 % [60, 92] |
| 1-2 | 82 | 22 % [15, 32] | 77 % [67, 85] | 67 % [56, 76] | 1 | 37 % [27, 47] | 61 % [50, 71] |
| 3-7 | 130 | 33 % [25, 41] | 67 % [58, 74] | 58 % [50, 67] | 1 | 22 % [16, 30] | 47 % [39, 56] |
| 8+ | 507 | 32 % [28, 36] | 67 % [62, 71] | 60 % [56, 64] | 11 | 31 % [27, 35] | 55 % [50, 59] |

The gamma regime:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| positive | 247 | 33 % [27, 39] | 65 % [59, 70] | 57 % [50, 63] | 8 | 30 % [25, 36] | 51 % [45, 57] |
| negative | 494 | 31 % [28, 36] | 68 % [64, 72] | 61 % [57, 65] | 5 | 30 % [26, 34] | 57 % [53, 62] |

The gamma regime x the GEX ratio ≥ 2:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| positive, GEX ratio ≥ 2 | 49 | 29 % [18, 42] | 71 % [58, 82] | 65 % [51, 77] | 0 | 20 % [11, 34] | 37 % [25, 51] |
| positive, GEX ratio < 2 | 198 | 34 % [28, 41] | 63 % [56, 70] | 55 % [48, 61] | 8 | 33 % [27, 40] | 54 % [47, 61] |
| negative, GEX ratio ≥ 2 | 67 | 34 % [24, 46] | 66 % [54, 76] | 61 % [49, 72] | 0 | 40 % [29, 52] | 61 % [49, 72] |
| negative, GEX ratio < 2 | 427 | 31 % [27, 36] | 68 % [64, 72] | 61 % [56, 66] | 5 | 28 % [24, 33] | 56 % [51, 61] |

#### Splits, out of sample (11-26 → 12-19)

The monthly's expiry day (the 0DTE walls are the monthly's) against the other days:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| monthly expiry day ⚠ small | 9 | 56 % [27, 81] | 44 % [19, 73] | 22 % [6, 55] | 0 | 22 % [6, 55] | 89 % [57, 98] |
| other days | 433 | 42 % [37, 46] | 58 % [54, 63] | 48 % [44, 53] | 1 | 25 % [21, 30] | 55 % [50, 59] |

The kind of the walls' expiry:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| monthly ⚠ small | 9 | 56 % [27, 81] | 44 % [19, 73] | 22 % [6, 55] | 0 | 22 % [6, 55] | 89 % [57, 98] |
| weekly | 68 | 53 % [41, 64] | 47 % [36, 59] | 46 % [34, 57] | 0 | 27 % [18, 39] | 64 % [52, 74] |
| daily | 365 | 40 % [35, 45] | 60 % [55, 65] | 49 % [44, 54] | 1 | 25 % [20, 30] | 53 % [47, 58] |

Days from the walls' expiry to the monthly's:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| 0 (expiry day) ⚠ small | 9 | 56 % [27, 81] | 44 % [19, 73] | 22 % [6, 55] | 0 | 22 % [6, 55] | 89 % [57, 98] |
| 3-7 | 54 | 46 % [34, 59] | 54 % [41, 66] | 56 % [42, 68] | 0 | 27 % [16, 41] | 64 % [49, 77] |
| 8+ | 379 | 41 % [36, 46] | 59 % [54, 64] | 47 % [42, 52] | 1 | 25 % [21, 30] | 53 % [48, 59] |

The gamma regime:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| positive | 145 | 41 % [33, 49] | 59 % [51, 67] | 48 % [40, 56] | 0 | 21 % [15, 29] | 47 % [39, 56] |
| negative | 297 | 43 % [37, 48] | 57 % [52, 63] | 47 % [42, 53] | 1 | 27 % [22, 32] | 59 % [53, 65] |

The gamma regime x the GEX ratio ≥ 2:

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | next wall in 4 h | next wall by expiry |
|---|---|---|---|---|---|---|---|
| positive, GEX ratio ≥ 2 ⚠ small | 14 | 43 % [21, 67] | 57 % [33, 79] | 50 % [27, 73] | 0 | 29 % [12, 55] | 29 % [12, 55] |
| positive, GEX ratio < 2 | 131 | 40 % [32, 49] | 60 % [51, 68] | 48 % [40, 57] | 0 | 20 % [14, 28] | 50 % [41, 59] |
| negative, GEX ratio ≥ 2 | 34 | 44 % [29, 61] | 56 % [39, 71] | 47 % [31, 63] | 0 | 26 % [15, 43] | 32 % [19, 49] |
| negative, GEX ratio < 2 | 263 | 42 % [37, 48] | 57 % [51, 63] | 48 % [42, 54] | 1 | 27 % [22, 33] | 63 % [56, 68] |

#### The monthly's own walls as targets, the days before its expiry

The monthly's nearest ranked wall beyond the touched range (its chain as of the last hourly snapshot), by its OI over the range's OI; both samples.

| monthly OI / range OI | touches | monthly wall in 4 h | monthly wall by its expiry | pass-through (of resolved) |
|---|---|---|---|---|
| none | 7 | - | - | 43 % [16, 75] |
| < 1 | 2 | 0 % [0, 66] | 100 % [34, 100] | 0 % [0, 66] |
| 1-2 | 9 | 22 % [6, 55] | 89 % [57, 98] | 22 % [6, 55] |
| 2-5 | 107 | 18 % [12, 26] | 81 % [72, 88] | 41 % [32, 51] |
| > 5 | 1027 | 12 % [10, 14] | 81 % [79, 84] | 34 % [32, 37] |

#### The monthly's open interest against the daily expiries'

Per snapshot: the monthly's OI over the median OI of the daily (non-Friday) expiries listed then; the median over the snapshots.

| monthly | snapshots | its OI (BTC, median) | median daily expiry's OI (BTC) | multiple | 8+ days before | 2-7 days | 0-1 day |
|---|---|---|---|---|---|---|---|
| 2026-10-30 | 499 | 139,321 | 1,177 | 123× | 152× | 80× | 64× |
| 2026-11-27 | 529 | 80,049 | 1,510 | 62× | 58× | 72× | 105× |
| 2026-12-25 | 518 | 203,299 | 1,371 | 151× | 156× | 136× | - |
<!-- weak-walls:end -->
