# Weak wall vs a much larger wall beyond: no reversal, re-entries only? (#280, E4)

**Question (the owner, 24/12).** At a wall range whose next wall beyond (in the direction of a pass-through) is k× larger, does a reversal fail more often and does the price go to the big wall instead, most of all at the monthly expiry? The decision it feeds: at a range whose ratio is ≥ k, no reversal entry; re-entries in the trend still allowed (E4 §7).

**Verdict (updated 26/12 with the 25/12 monthly, #287): REJECT the ratio rule; ITERATE on the monthly day's candidate rule. Nothing changes live.**

- **The ratio rule (#280): REJECT.** Neither ratio separates pass-throughs from reversals (AUC 0.49–0.52, every interval straddles 0.5), no k works out of sample, and the rule skips more good reversals than bad ones. Details below, unchanged.
- **"The monthly day is a pass-through day": not replicated on 25/12.** On the per-minute walls, the 25/12 monthly's 24 h had **29 % pass-throughs (4 of 14 resolved touches)**, *fewer* than the ordinary days 20–23/12 (**41 %, 34 of 82**) and about the same as the day after (20 %, 3 of 15). Pooled with 29/10 and 26/11 the three monthly days give 53 % [39, 67] (24 of 45), and 29/10 alone carries most of it.
- **"The price seeks the big wall": held a third time.** The monthly's largest-GEX wall, the **50,000 call** (1.7–5.1 B GEX at its touches, ~2,500 BTC OI, against 0.1–0.6 B for the other ranges touched that day), was first reached at **12:10 BRT on Thursday 24/12** and again at **04:50 BRT on Friday 25/12, inside the settlement's averaging window** (high 50,243). Every touch of another range on the monthly day saw it reached by settlement (10 of 10; 52 % on 20–23/12). But it did not hold the price: it reversed three touches on Thursday (12:10, 14:15, 14:35 BRT, all to X1 and X2), and Deribit's delivery price was **49,697.15**, below the strike.
- **The candidate rule's own case** ("on the monthly day, no reversal at a range between the price and the monthly's big wall"): on 25/12, 3 touches (the 49,000 call range under the 50,000 call, Thursday): 2 pass-throughs, 1 reversal to X1 and X2 (15:25 BRT), which the rule would have skipped. **Pooled over the three monthly days: 5 pass-throughs of 6 (83 % [44, 97]), 1 X1 reversal skipped**, against 37 % [31, 43] (n 265) on the other days of the hourly path and 62 % [39, 82] (n 16) on 20–23/12 with the per-minute walls.

**How small n is.** Six touches on three days. Touches of one day share its trend, so the effective sample is closer to **3 than to 6**, and the Wilson interval above (which assumes independent touches) is too narrow. Against the per-minute ordinary days (62 %, n 16) the gap is 21 pp on 6 and 16 touches: nothing. Against the hourly path's other days (37 %) the gap is large, but those are different walls (hourly, repriced) from a different month. The rule's case also needs a ranked range between the price and the big wall: on 25/12 there was none in the last 8 hours (only the 50,000 call and the 49,000 put were ranked), so it can be absent on the very day.

**What 29/01/2027 must show** (the same command on the recorder's walls) to take the rule to the owner as a tier-2 proposal:
1. the monthly's largest-GEX wall reached by settlement (4 of 4 monthlies);
2. in the rule's case, pass-throughs in at least 3 of every 4 resolved touches, so that the four days pooled reach **≥ 10 resolved touches with a Wilson lower bound above 43 %** (the other days' upper bound); with 4 new touches that means at least 3 pass-throughs (8 of 10: [49, 94]), and the January ordinary days, on the same per-minute walls, below that;
3. at most one X1 reversal skipped per monthly day.

If 29/01 has no touch in the rule's case, it stays ITERATE (26/02 next). If half or fewer of its rule-case touches pass through, **REJECT** the monthly rule too.

**In the specialist's terms:** ratio rule **REJECT**; "no reversal on the monthly day" in general **REJECT as stated** (25/12 contradicts it: reversals worked, at the big wall too); the narrow candidate rule (no reversal at a range between the price and the monthly's big wall, re-entries in the trend allowed) **ITERATE**, not yet **PROPOSE TO THE OWNER**: it points the right way on all three days, on six touches.

## The 25/12 monthly on the per-minute walls (#287)

The live recorder's walls, every minute, and its 5-minute perpetual candles, 20/12 → 26/12, with the touches, outcomes and ratios defined as in #280 below. All times BRT; the monthly settled at 05:00 BRT on Friday 25/12 (08:00 UTC), and its walls were the 0DTE walls from 05:00 BRT on Thursday. The full generated tables are at the end (*Results, the 25/12 monthly*).

| | touches | pass-through (of resolved) | reversal to X1 | big wall by expiry (touches of another range) | rule's case: touches | rule's case: pass-through | X1 reversals the rule skips |
|---|---|---|---|---|---|---|---|
| ordinary days 20–23/12 (UTC) | 83 | 41 % [31, 52] (34 of 82) | 58 % | 52 % (27 of 52) | 16 | 62 % [39, 82] | 6 |
| Thursday 24/12, its own daily's walls (21:00 Wed → 05:00 Thu) | 4 | 25 % | 75 % | 2 of 2 | 0 | - | 0 |
| **25/12 monthly's walls, 05:00 → 21:00 Thu** | 13 | 23 % [8, 50] (3 of 13) | 77 % | 10 of 10 | 3 | 2 of 3 | 1 |
| **25/12 monthly's walls, 21:00 Thu → 05:00 Fri** (the hours the hourly chains miss) | 1 | 1 of 1 | 0 | - | 0 | - | 0 |
| **25/12 monthly, 24 h** | 14 | 29 % [12, 55] (4 of 14) | 71 % | 100 % [72, 100] (10 of 10) | 3 | 2 of 3 | 1 |
| after: 26/12's walls (05:00 Fri → 05:00 Sat) | 15 | 20 % [7, 45] (3 of 15) | 80 % | 67 % (6 of 9) | 4 | 0 of 4 | 4 |
| monthly of 30/10 (hourly walls, #280) | 22 | 68 % [47, 84] | 32 % | 70 % (7 of 10) | 2 | 2 of 2 | 0 |
| monthly of 27/11 (hourly walls, #280) | 9 | 56 % [27, 81] | 44 % | 50 % (4 of 8) | 1 | 1 of 1 | 0 |
| **three monthly days pooled** ⚠ 3 days | 45 | 53 % [39, 67] | 47 % | 75 % [57, 87] (21 of 28) | 6 | **83 % [44, 97]** | 1 |
| other days, hourly path 10-07 → 12-19 (#280) | 1,152 | 35 % [32, 38] | 64 % | 57 % (451 of 796) | 266 | 37 % [31, 43] | 168 |

*Big wall* = the row's ranked wall with the largest GEX, either side (on the monthly day, the monthly's). *Big wall by expiry* differs from #280's *next wall by expiry* (81–89 % on 29/10 and 26/11): it is the largest wall, not the nearest one beyond. *Rule's case* = the big wall lies beyond the touched range on its own side (a call range below a big call wall), so the range sits between the price and the big wall and a reversal there trades away from it; a reversal at the big wall itself, or at a put range under the price (a buy toward a big call wall), is not the rule's case.

**Every touch of the 25/12 monthly's walls** (the ratios read in the walls row of the minute before the touch candle):

| touch | range | GEX | OI (BTC) | next wall beyond | GEX ratio | OI ratio | rule's case | outcome |
|---|---|---|---|---|---|---|---|---|
| 24/12 06:20 | put 48,000 | 319M | 428 | 47,000 | 0.76 | 1.18 | | reversal (X1, X2) |
| 24/12 08:00 | put 48,000 | 316M | 428 | 45,000 | 1.18 | 9.53 | | reversal (X1, X2) |
| 24/12 08:20 | put 48,000 | 325M | 428 | 47,000 | 0.70 | 1.20 | | reversal (X1, X2) |
| 24/12 11:30 | put 48,000 | 397M | 500 | 45,000 | 0.98 | 7.98 | | reversal (X1, X2) |
| 24/12 11:50 | call 49,000 | 473M | 592 | 50,000 | 2.29 | 4.24 | yes | pass-through |
| 24/12 12:10 | call 50,000 (the big wall) | 1,721M | 2,512 | 52,000 | 0.32 | 1.11 | | reversal (X1, X2) |
| 24/12 12:15 | put 49,000 | 141M | 228 | 48,000 | 1.08 | 2.20 | | reversal (X1, X2) |
| 24/12 14:15 | call 50,000 (the big wall) | 2,184M | 2,516 | 52,000 | 0.26 | 1.10 | | reversal (X1, X2) |
| 24/12 14:35 | call 50,000 (the big wall) | 2,174M | 2,516 | none | - | - | | reversal (X1, X2) |
| 24/12 15:05 | put 49,000 | 193M | 228 | 48,000 | 1.14 | 2.35 | | pass-through |
| 24/12 15:25 | call 49,000 | 505M | 592 | 50,000 | 2.36 | 4.21 | yes | reversal (X1, X2) |
| 24/12 19:10 | call 49,000 | 576M | 552 | 50,000 | 1.84 | 4.60 | yes | pass-through |
| 24/12 19:35 | put 49,000 | 203M | 228 | 48,000 | 1.19 | 2.41 | | reversal (X1, X2) |
| 25/12 04:50 | call 50,000 (the big wall) | 5,084M | 2,563 | none | - | - | | pass-through |

**What it says.**
1. **The day was a pin under the big wall, not a run through the ranges.** Four reversals at the 48,000 put in the morning, the climb through the 49,000 call (a pass-through, the rule's case), three reversals at the 50,000 call in the afternoon, then a range between about 48,800 and 49,850 until the last half hour, when the perpetual spiked through 50,000 (04:50 BRT) and fell back to a 49,697 delivery price. Pass-throughs were rare (29 %), the big wall was always reached, and reversals at the big wall worked.
2. **The owner's two readings split.** "The price seeks the big wall" held (reached on Thursday and again inside the settlement window). "No reversal, only re-entries" held only where the range lay between the price and the big wall (2 of 3 pass-throughs), and failed everywhere else on the day: at the big wall itself and at the put ranges, the reversals reached X1 and X2.
3. **The GEX and OI ratios still say nothing on their own.** The three rule's-case touches had GEX ratios of 1.8–2.4 and OI ratios of 4.2–4.6 and split 2–1; the 48,000 put touches at OI ratios of 8–9.5 all reversed.
4. **The hours the hourly chains miss (21:00 Thu → 05:00 Fri) held one touch**, the 04:50 pass-through at the big wall: the price stayed between the 49,000 put range and the 50,000 call range all night (its 21:00 dip into the put range belonged to the 19:35 touch, whose reversal ran until 21:40). The settlement's own hours mattered for whether the big wall was reached (it was, at 04:50), not for the touch statistics.
5. **The after control (26/12's walls)** was a reversal day: 4 of 4 rule's-case touches reversed to X1, a reminder that the case does not imply a pass-through on an ordinary day.

**Data notes.** The recorder's walls rows are used as the bot sees them (no basis shift; its spot ran a median 10 points under the perpetual). A touch candle uses the last row of a minute before its open, up to 30 minutes old (1,823 of 1,901 candles had one), and never a row whose expiry has settled. The recorder's 5-minute candles had **216 no-trade filler candles** (flat at the last price: its outages, among them 02:40–03:30 and 04:35–05:00 BRT on 25/12, the last 25 minutes before settlement); they were replaced by Deribit's public 5-minute candles of the perpetual (`--patch-candles`; where both exist they agree to the tick in the median). Without the patch the study would have said the big wall was *not* reached by settlement (the filler sat at 49,601).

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

- **The rebuilt chains never hold their own day's expiry.** Before 08:00 UTC (05:00 BRT) the 0DTE chain here is the next day's, so the "monthly expiry day" is the UTC Thursday (21:00 BRT Wednesday → 21:00 BRT Thursday) and the last hours before the Friday settlement are missing, the very hours the owner's 25/12 case is about. The recorder's minute walls have them: #287's run on 25/12 covers them (one touch there).
- **Two kinds of walls in the pooled monthly table.** 29/10 and 26/11 come from the hourly chains repriced every 5 minutes, 25/12 from the recorder's minute walls. They rank walls with the same code, but the minute walls' GEX and OI are fresh each minute.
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

The 25/12 monthly on the recorder's per-minute walls (#287), from a read-only copy of the recorder's `data/` (`walls`, `candles`):

```sh
docker run --rm -v adl-btc_data:/d:ro alpine tar -C /d -cf - walls candles | tar -C /tmp/adl-data -xf -
PYTHONPATH=src nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli weak-walls \
    --walls minute --data-root /tmp/adl-data --first 2026-12-20 --last 2026-12-26 \
    --patch-candles --report docs/research/weak-vs-strong-walls.md
```

About 30 s (most of it the hourly path, run again to pool its monthly days; `--no-pool` skips it); the load limit is 8. `--patch-candles` makes one public request to Deribit for the perpetual's 5-minute candles, to replace the recorder's filler candles. It rewrites the second block below and `weak-vs-strong-walls-monthly.json`. For 29/01/2027: `--first 2027-01-24 --last 2027-01-30`.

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

## Results, the 25/12 monthly on the per-minute walls (generated, #287)

<!-- weak-walls-monthly:start -->
_Generated by `adl-research weak-walls --walls minute`, 2026-12-20 → 2026-12-26 (UTC days): 1,901 5-minute perpetual candles, 1,823 with a walls row at most 30 minutes old; 118 touches of ranked ranges. The recorder's no-trade filler candles (its outages) in the span read: 216, 216 slots patched from Deribit's own 5-minute candles. Monthly settlement 25/12 05:00 BRT._

#### The monthly day and its controls (per-minute walls)

Big wall = the row's largest-GEX ranked wall (either side); "big wall by expiry" is of the touches of another range. Rule's case = the big wall lies beyond the touched range on its side (a call range below a big call wall): the range is between the price and the big wall, and a reversal there trades away from it.

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | big wall by expiry | rule's case: touches | rule's case: pass-through | rule's case: X1 reversals |
|---|---|---|---|---|---|---|---|---|---|
| ordinary: Sun 20/12 (UTC day) ⚠ | 22 | 45 % [27, 65] | 55 % [35, 73] | 50 % [31, 69] | 0 | 40 % [17, 69] | 4 | 50 % [15, 85] | 2 |
| ordinary: Mon 21/12 (UTC day) ⚠ | 11 | 36 % [15, 65] | 64 % [35, 85] | 45 % [21, 72] | 0 | 12 % [2, 47] | 1 | 100 % [21, 100] | 0 |
| ordinary: Tue 22/12 (UTC day) ⚠ | 24 | 46 % [28, 65] | 54 % [35, 72] | 50 % [31, 69] | 0 | 35 % [17, 59] | 7 | 57 % [25, 84] | 3 |
| ordinary: Wed 23/12 (UTC day) ⚠ | 26 | 36 % [20, 55] | 62 % [43, 78] | 69 % [50, 83] | 1 | 94 % [73, 99] | 4 | 75 % [30, 95] | 1 |
| Thu, its own daily's walls (21:00 Wed → 05:00 Thu BRT) ⚠ | 4 | 25 % [5, 70] | 75 % [30, 95] | 50 % [15, 85] | 0 | 100 % [34, 100] | 0 | - | 0 |
| monthly walls, 05:00 → 21:00 Thu BRT ⚠ | 13 | 23 % [8, 50] | 77 % [50, 92] | 77 % [50, 92] | 0 | 100 % [72, 100] | 3 | 67 % [21, 94] | 1 |
| monthly walls, 21:00 Thu → 05:00 Fri BRT (missing from the hourly chains) ⚠ | 1 | 100 % [21, 100] | 0 % [0, 79] | 0 % [0, 79] | 0 | - | 0 | - | 0 |
| after: the next day's walls (05:00 Fri → 05:00 Sat BRT) ⚠ | 15 | 20 % [7, 45] | 80 % [55, 93] | 53 % [30, 75] | 0 | 67 % [35, 88] | 4 | 0 % [0, 49] | 4 |
| later (the day after's walls, partial) ⚠ | 2 | 0 % [0, 66] | 100 % [34, 100] | 50 % [9, 91] | 0 | - | 0 | - | 0 |
| **ordinary days, pooled** | 83 | 41 % [31, 52] | 58 % [47, 68] | 55 % [45, 66] | 1 | 52 % [39, 65] | 16 | 62 % [39, 82] | 6 |
| **monthly walls, 24 h (05:00 Thu → 05:00 Fri BRT)** ⚠ | 14 | 29 % [12, 55] | 71 % [45, 88] | 71 % [45, 88] | 0 | 100 % [72, 100] | 3 | 67 % [21, 94] | 1 |
| **monthly day, 32 h (with the Thursday's daily)** ⚠ | 18 | 28 % [12, 51] | 72 % [49, 88] | 67 % [44, 84] | 0 | 100 % [76, 100] | 3 | 67 % [21, 94] | 1 |

#### Every touch of the monthly day (32 h)

| touch (BRT) | walls' expiry | range | GEX | OI (BTC) | next wall beyond | GEX ratio | OI ratio | big wall | rule's case | outcome | X1 / X2 | big wall by settlement |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 23/12 23:05 | 24/12 05:00 | put 47,000 (46,859-47,141) | 107M | 71 | 46,500 | 0.41 | 0.80 | call 47,500 |  | reversal | X1 / - | yes |
| 24/12 02:20 | 24/12 05:00 | call 47,500 (47,358-47,642) | 488M | 240 | none | - | - | call 47,500 |  | pass-through | - / - | (it) |
| 24/12 02:50 | 24/12 05:00 | call 48,000 (47,856-48,144) | 147M | 138 | none | - | - | call 48,000 |  | reversal | X1 / X2 | (it) |
| 24/12 03:00 | 24/12 05:00 | put 47,500 (47,358-47,642) | 24M | 12 | 47,000 | 1.11 | 4.80 | call 48,000 |  | reversal | X1 / X2 | yes |
| 24/12 06:20 | 25/12 05:00 | put 48,000 (47,856-48,144) | 319M | 428 | 47,000 | 0.76 | 1.18 | call 50,000 |  | reversal | X1 / X2 | yes |
| 24/12 08:00 | 25/12 05:00 | put 48,000 (47,856-48,144) | 316M | 428 | 45,000 | 1.18 | 9.53 | call 50,000 |  | reversal | X1 / X2 | yes |
| 24/12 08:20 | 25/12 05:00 | put 48,000 (47,856-48,144) | 325M | 428 | 47,000 | 0.70 | 1.20 | call 50,000 |  | reversal | X1 / X2 | yes |
| 24/12 11:30 | 25/12 05:00 | put 48,000 (47,856-48,144) | 397M | 500 | 45,000 | 0.98 | 7.98 | call 50,000 |  | reversal | X1 / X2 | yes |
| 24/12 11:50 | 25/12 05:00 | call 49,000 (48,853-49,147) | 473M | 592 | 50,000 | 2.29 | 4.24 | call 50,000 | yes | pass-through | - / - | yes |
| 24/12 12:10 | 25/12 05:00 | call 50,000 (49,850-50,150) | 1,721M | 2,512 | 52,000 | 0.32 | 1.11 | call 50,000 |  | reversal | X1 / X2 | (it) |
| 24/12 12:15 | 25/12 05:00 | put 49,000 (48,853-49,147) | 141M | 228 | 48,000 | 1.08 | 2.20 | call 50,000 |  | reversal | X1 / X2 | yes |
| 24/12 14:15 | 25/12 05:00 | call 50,000 (49,850-50,150) | 2,184M | 2,516 | 52,000 | 0.26 | 1.10 | call 50,000 |  | reversal | X1 / X2 | (it) |
| 24/12 14:35 | 25/12 05:00 | call 50,000 (49,850-50,150) | 2,174M | 2,516 | none | - | - | call 50,000 |  | reversal | X1 / X2 | (it) |
| 24/12 15:05 | 25/12 05:00 | put 49,000 (48,853-49,147) | 193M | 228 | 48,000 | 1.14 | 2.35 | call 50,000 |  | pass-through | - / - | yes |
| 24/12 15:25 | 25/12 05:00 | call 49,000 (48,853-49,147) | 505M | 592 | 50,000 | 2.36 | 4.21 | call 50,000 | yes | reversal | X1 / X2 | yes |
| 24/12 19:10 | 25/12 05:00 | call 49,000 (48,853-49,147) | 576M | 552 | 50,000 | 1.84 | 4.60 | call 50,000 | yes | pass-through | - / - | yes |
| 24/12 19:35 | 25/12 05:00 | put 49,000 (48,853-49,147) | 203M | 228 | 48,000 | 1.19 | 2.41 | call 50,000 |  | reversal | X1 / X2 | yes |
| 25/12 04:50 | 25/12 05:00 | call 50,000 (49,900-50,100) | 5,084M | 2,563 | none | - | - | call 50,000 |  | pass-through | - / - | (it) |

#### The big wall by the settlement

- **24 h before (05:00 BRT Thu)**: the big wall was the **call 48,000** (range 47,856-48,144, GEX 915M, OI 1,228 BTC; row of 24/12 05:00 BRT), the price 47,778. Its range was **reached at 24/12 05:00 BRT**; high 50,243, low 47,754, the last 5-minute close before 05:00 BRT 49,808.
- **8 h before (21:00 BRT Thu)**: the big wall was the **call 50,000** (range 49,900-50,100, GEX 1,790M, OI 2,506 BTC; row of 24/12 21:00 BRT), the price 49,192. Its range was **reached at 25/12 04:50 BRT**; high 50,243, low 49,066, the last 5-minute close before 05:00 BRT 49,808.
- The **call 48,000** was first the monthly's largest-GEX wall at 24/12 05:00 BRT (GEX 915M, OI 1,228 BTC); from then its range was first reached at 24/12 05:00 BRT.
- The **call 50,000** was first the monthly's largest-GEX wall at 24/12 05:25 BRT (GEX 649M, OI 2,506 BTC); from then its range was first reached at 24/12 12:10 BRT.

#### The three monthly days pooled

29/10 and 26/11 from the hourly path (their walls known 08:00 → 24:00 UTC only), 25/12 from the per-minute walls.

| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved | big wall by expiry | rule's case: touches | rule's case: pass-through | rule's case: X1 reversals |
|---|---|---|---|---|---|---|---|---|---|
| monthly of 30/10 (hourly walls) ⚠ | 22 | 68 % [47, 84] | 32 % [16, 53] | 27 % [13, 48] | 0 | 70 % [40, 89] | 2 | 100 % [34, 100] | 0 |
| monthly of 27/11 (hourly walls) ⚠ | 9 | 56 % [27, 81] | 44 % [19, 73] | 22 % [6, 55] | 0 | 50 % [22, 78] | 1 | 100 % [21, 100] | 0 |
| monthly of 25/12, the hours the hourly chains cover ⚠ | 13 | 23 % [8, 50] | 77 % [50, 92] | 77 % [50, 92] | 0 | 100 % [72, 100] | 3 | 67 % [21, 94] | 1 |
| monthly of 25/12, 24 h (per-minute walls) ⚠ | 14 | 29 % [12, 55] | 71 % [45, 88] | 71 % [45, 88] | 0 | 100 % [72, 100] | 3 | 67 % [21, 94] | 1 |
| **three monthly days pooled (25/12 at 24 h)** | 45 | 53 % [39, 67] | 47 % [33, 61] | 40 % [27, 55] | 0 | 75 % [57, 87] | 6 | 83 % [44, 97] | 1 |
| other days, hourly path (10-07 → 12-19) | 1152 | 35 % [32, 38] | 64 % [61, 67] | 56 % [53, 59] | 14 | 57 % [53, 60] | 266 | 37 % [31, 43] | 168 |
| ordinary days 20-23/12, per-minute walls | 83 | 41 % [31, 52] | 58 % [47, 68] | 55 % [45, 66] | 1 | 52 % [39, 65] | 16 | 62 % [39, 82] | 6 |

<!-- weak-walls-monthly:end -->
