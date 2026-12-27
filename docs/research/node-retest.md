# The retest of the VPVR node with the SMA 20, the flow decides (#303)

**Status:** research only (E5). Nothing here changes the bot: no rule reads the node (PRD v3.28 E4 §5). A candidate becomes a rule only by the owner's decision (tier 2, E4).

## The owner's words

26/12, 18:57–19:05 BRT, practising on the 5-minute chart:

> "A pullback, possibly up to the SMA 20 at the exit of the volume node. It would be a retest of the node confirming the fall."
>
> "An important point is the flow. It is the king. If a lot of buying comes in out of nowhere, it will break upward."

On the live case, 19:00–19:10 BRT:

> "It broke up with volume and continued buying flow. On the second 5 m candle a rejection is forming. But the price went deep into the volume node. I would have been stopped, but I would sell again."

At 19:15 BRT:

> "On flow reading, it is important to always assess the volume. The last two sell candles grow in result but shrink in volume, which makes me doubt the move is strong. We must watch the averages: they have to act as resistance; if not, I would exit the trade, keeping a balance, even a small one. I just confirmed the retest at the SMA 20 and the price is collapsing."

## What was tested

`adl-research node-retest` (`src/agentic_daytrade_lab/research/node_retest.py`), an event study on the research store, 07/10–19/12, in sample to 25/11, out of sample from 26/11. All parameters were fixed before the run:

- **The node** is the bot's own (`data/volume_profile.py`, #247), rebuilt as of every 5-minute close: the anchor from the 5/5 swings known by then and the walls repriced at that close, the profile of the closed 30 s candles from the anchor, the node nearest the wall range. Each 5-minute candle's profile is built once and the running sum moves on with the closes (a test checks it is the bot's profile bin for bin). The POC is the node's own peak bin; it is the profile's POC when that lies in the node.
- **The exit:** a 5-minute close outside the node after a close inside it. Below is a fall (a sell on the retest); above is a rise (a buy).
- **The retest:** the price first goes at least 0.10 % beyond the edge. The retest is then the first 30 s bar back within 0.04 % of the edge, within 2 hours. The decision is that bar's close.
- **SMA 20 at the edge:** the 5-minute SMA 20 (as of the close before) within 10 bp of the edge.
- **The flow:** the flow gate's net against the trade at the decision, in the meter's scale. "No opposing flow" means under 150K against.
- **R:** from the edge to one bin beyond the POC. **Continued** means 1R (or 2R) is reached before a 5-minute close back past the POC. **Broke** means that close comes first.
- **Baselines:** every retest, and the move without a retest (the same outcome from each exit's own close).
- **Costs:** the bracket enters taker at the decision close plus a tick. Stops are taker with a tick of slippage; the target exit is maker. These are `playbook_replay`'s fees.
- **The owner's additions on 26/12:**
  1. three stop placements (beyond the POC, the node's far edge, the value area's far edge);
  2. a re-entry on the rejection candle after the POC stop;
  3. the opposing flow's persistence over two 5-minute candles;
  4. the averages (EMA 9 and SMA 20) as the exit;
  5. bodies growing on falling vs rising volume.
- **Missing data:** filler 5-minute candles (no volume or a flat OHLC, #294) are dropped, never filled, and counted. 30 s bars with no volume are in no profile.
- **Walls:** the history has hourly chain snapshots, not the recorder's per-minute rows. The walls are those snapshots repriced at each 5-minute close (for the anchor) and at the decision's 30 s close (for the next wall and the regime), as in #280 and #296.

## The worked example: 26/12, 19:00–19:20 BRT

This day is after the research store ends (19/12), and the copy of the live store on this machine stops at 08:28 BRT on 26/12. The example is therefore read from the owner's monitor numbers (the node, the POC and the deltas) and from Deribit's public 5-minute candles (prices, the EMA 9 and the SMA 20). It is not a replay.

| 5 m candle (BRT) | Open | High | Low | Close | EMA 9 | SMA 20 | Delta (owner) |
|---|---|---|---|---|---|---|---|
| 18:55 | 49,211.5 | 49,238.5 | 49,194.0 | 49,197.5 | 49,226 | 49,317 | |
| 19:00 | 49,197.0 | 49,362.5 | 49,187.5 | 49,327.0 | 49,246 | 49,315 | +243K |
| 19:05 | 49,326.5 | 49,414.0 | 49,307.0 | 49,317.5 | 49,261 | 49,311 | −122K |
| 19:10 | 49,317.5 | 49,323.0 | 49,229.0 | 49,260.0 | 49,261 | 49,303 | |
| 19:15 | 49,260.0 | 49,307.0 | 49,125.5 | 49,153.0 | 49,239 | 49,288 | |
| 19:20 | 49,152.5 | 49,204.0 | 49,139.0 | 49,158.0 | 49,223 | 49,275 | |

Node 49,290–49,440, POC 49,395, a bin of 10 USD at this price.

How the study's rules read it:

- **The retest.** The fall left the node (low 49,101 at 18:30). The 19:00 candle came back to the lower edge, 49,290, so the sell's decision falls inside it. The SMA 20 at the 18:55 close was 49,317: +5.5 bp on the node's side, so it counts as **at the edge**.
- **R.** The POC stop sits at 49,405, so R = 115. 1R is 49,175 and 2R is 49,060.
- **The stop's place.**
  - The POC stop (49,405) is hit by the 19:05 high, 49,414.
  - The node's far-edge stop (49,450) survives.
  - The value-area stop cannot be read here (the value area is not in the owner's numbers).
- **The outcome as the event study counts it: continued.** The 19:15 low of 49,125.5 reached 1R. No 5-minute close came back above the POC, so the retest held even though the POC stop was touched. The study measures that gap between "touched" and "closed past" in the stop table.
- **The flow's persistence: a fade.** The retest candle had +243K against the sell (strong, ≥ 150K). The next candle had −122K, for the sell: the owner's "trap rather than a break".
- **The re-entry.** The 19:05 candle is the stop's own candle. It closed at 49,317.5: back below the POC, and within 10 bp of the edge (5.6 bp), though not below its SMA 20 (49,311). Its delta, −122K, was for the sell. So it is a re-entry:
  - the entry is 49,317, the stop 49,414.5 above the wick (a risk of 97.5), the 2R target 49,122;
  - the 19:15 low, 49,125.5, missed that target by 3.5 USD, so by 19:20 the re-entry is open at about +1.6R.
- **The averages as the exit.** After the re-entry, the 19:10 close (49,260) stayed just under the EMA 9 (49,260.5) and under the SMA 20. The 19:15 and 19:20 closes stayed under both. The exit holds.
- **Bodies and volume.** The 19:05 body was −9 and the 19:10 body −58, while the volume fell from 1.9× to 1.5× the median. That is "bodies growing for the trade on falling volume", the case the owner doubted, and the price still fell at 19:15.

## Verdict: REJECT

The SMA 20 at the node edge does not make the retest hold better, so no tier-2 entry is proposed. The flow override is not proposed either.

| Check (1R in 60 min unless stated) | All days | Out of sample (26/11–19/12) | The issue's bar |
|---|---|---|---|
| Owner's case (SMA 20 at the edge, flow < 150K against) | 58 % [52, 65] (n = 209) | 68 % [55, 78] (n = 59) | |
| Every retest | 60 % [56, 64] (n = 714) | 64 % [59, 70] (n = 288) | |
| Owner's case minus every retest (by day 95 % CI) | −1.7 pp [−8.4, +4.3] | +3.6 pp [−10.4, +15.0] | ≥ +10 pp, CI above 0: **not met** |
| Flow ≥ 150K against: broke in 60 min | 29 % [20, 39] (n = 77) | 31 % [17, 49] (n = 29) | > 60 %: **not met** |
| Bracket after costs, owner's case | −0.78 R [−1.20, −0.35] (n = 208) | −1.25 R [−2.67, +0.16] (n = 59) | net positive out of sample: **not met** |

How to read it:

1. **The retest itself holds more often than not, but no better with the SMA 20.** 60 % of retests reached 1R before a 5-minute close back past the POC, and 26 % broke. With the SMA 20 within 10 bp of the edge it was 59 % and 22 %: the difference is not separated from zero in either half. The out-of-sample half points the owner's way (0–5 bp: 76 % [61, 87], n = 38), but it does not survive the in-sample half (58 %) and its interval is wide. The baselines from the exit's own close (72 %) are not comparable: they start beyond the edge, so 1R is nearer.
2. **The flow at the retest did not separate either.** At ≥ 250K against, 33 % broke [21, 49] vs 26 % for neutral flow (n = 39). That leans the owner's way, but it is far from the 60 % bar. The persistence split did not show the "trap" either: when strong flow faded on the next candle, 36 % broke, vs 41 % when it persisted (−5.0 pp, by day [−14.9, +6.0]). In sample, persisting flow was worse for the trade (45 % broke); out of sample, the two were alike.
3. **The costs decide it.**
   - The node-sized stop is narrow: a median of 22 bp from the entry to one bin beyond the POC.
   - Half of the brackets were stopped (51 %) and 35 % reached 2R. That is about flat before costs. With taker fees on both sides (about 8 bp a trade at this mix of exits) the result is −8.6 bp [−11.5, −5.7] a trade, −0.73 R.
4. **The stop's place (the owner's live case) is real, but it does not pay.**
   - Moving the stop beyond the node's far edge cuts the stops from 51 % to 32 %, and beyond the value area's far edge to 13 %. The 2R target is then reached more often (45 % and 54 %).
   - The result in bp is the same: −8.6 (POC), −8.2 (node edge), −9.1 (value area). The wider stop trades fewer, larger losses for the same edge.
   - Touching the POC stop is not the same as breaking the node: 51 % touched it, while only 26 % closed past the POC in 60 minutes.
5. **The re-entry after the stop loses too.** 196 of the 357 POC stops gave a rejection candle as the owner described it. It reached its 2R target first in 28 % of cases and was stopped again in 64 %: −0.78 R [−1.02, −0.54], −8.8 bp. Out of sample it was less bad (−0.49 R [−0.87, −0.12]) but still below zero.
6. **The averages as the exit did worse than the 2R bracket:**
   - out at the first close beyond the EMA 9 or the SMA 20: −11.8 bp [−13.9, −9.6];
   - out at the first close beyond both: −12.5 bp;
   - the bracket: −8.6 bp.

   A close back above a fast average comes early, often before the move resumes.
7. **Bodies growing on falling vs rising volume: too few cases to conclude, and biased.** After two candles whose bodies grew for the trade, the price had already moved the trade's way. That is why both groups beat the rest: 75 % (falling volume, n = 16) and 89 % (rising volume, n = 36), against 50 %. The owner's doubt about falling volume points the right way (rising volume: 0 % broke), but the difference is −13.9 pp [−37.5, +9.7] on 16 cases.

**The replay variant was not run.** The issue asks for it only if the event study shows an edge, and it does not. Its gross result is about flat at these stops, so the 30 s live-candle entry and the playbook's 5-step exits would have to recover more than the fees.

**What could be iterated (owner's call, not proposed):**
- the SMA 20 within 0–5 bp out of sample;
- the strength bucket on rising volume, as a hold-or-exit signal once a trade is open (not as an entry).

Each needs a fresh out-of-sample period (the live recorder's data from 20/12 on) before it means anything.

**Caveats:**
- The walls are the hourly chains repriced at each 5-minute close and at the decision, not the recorder's per-minute rows. The history has no per-minute walls.
- The flow is the gate's net from the 30 s bars (correlation 0.57 with the live meter, `entry-filter.md`).
- In 289 of the 714 retests the profile's POC lay outside the nearest node, so the node's own peak stood in for it.
- 2,334 closes had no fresh walls row, so no node. 63 filler 5-minute candles were dropped.

## Results

<!-- node-retest:start -->
Generated by `adl-research node-retest` (2026-10-07 → 2026-12-19; 74 days, 73 with the flow, Deribit's perpetual). In sample to 2026-11-25, out of sample from 2026-11-26.

- **Data:** 21,249 clean 5-minute closes; 63 filler 5-minute candles dropped (no volume or a flat OHLC, #294); 2,727 30 s bars with no volume left out of the profiles; 2,005 flat 30 s bars with volume (one price traded) kept as trades; 2,334 closes with no fresh walls row (no node).
- **Exits from the node:** 1391; their legs ended: 714 retest, 629 node moved, 47 no retest, 1 gap.
- **Retests:** 714 (387 sells after a fall, 327 buys after a rise); in 289 the profile's POC lay outside the node, so the node's own peak stood in.
- Cells: the share with its Wilson 95 % interval and n; below 30, *too few cases to conclude*. *1R*: the edge ∓ R reached before a 5-minute close past the POC; *broke*: that close first.

**The outcomes, all**

| group | 1R in 30 min | 1R in 60 min | 1R in 120 min | 2R in 120 min | broke in 60 min | broke in 120 min |
|---|---|---|---|---|---|---|
| every retest | 56 % [52, 59] (n = 714) | 60 % [56, 64] (n = 714) | 63 % [60, 67] (n = 714) | 42 % [39, 46] (n = 714) | 26 % [23, 30] (n = 714) | 29 % [26, 32] (n = 714) |
| SMA 20 within 10 bp of the edge | 52 % [46, 58] (n = 232) | 59 % [52, 65] (n = 232) | 64 % [57, 70] (n = 232) | 36 % [30, 43] (n = 232) | 22 % [17, 27] (n = 232) | 24 % [19, 30] (n = 232) |
| SMA 20 farther | 57 % [53, 62] (n = 482) | 61 % [56, 65] (n = 482) | 63 % [59, 67] (n = 482) | 45 % [41, 49] (n = 482) | 28 % [25, 33] (n = 482) | 31 % [27, 35] (n = 482) |
| **SMA 20 at the edge, no opposing flow (< 150K)** | 52 % [45, 58] (n = 209) | 58 % [52, 65] (n = 209) | 63 % [56, 69] (n = 209) | 35 % [29, 42] (n = 209) | 22 % [16, 28] (n = 209) | 24 % [19, 31] (n = 209) |
| SMA 20 at the edge, low-volume pullback, no opposing flow | 42 % [27, 59] (n = 33) | 45 % [30, 62] (n = 33) | 58 % [41, 73] (n = 33) | 30 % [17, 47] (n = 33) | 18 % [9, 34] (n = 33) | 24 % [13, 41] (n = 33) |
| flow ≥ 150K against (any SMA) | 58 % [47, 69] (n = 77) | 61 % [50, 71] (n = 77) | 65 % [54, 75] (n = 77) | 45 % [35, 57] (n = 77) | 29 % [20, 39] (n = 77) | 30 % [21, 41] (n = 77) |
| flow ≥ 250K against (any SMA) | 54 % [39, 68] (n = 39) | 56 % [41, 71] (n = 39) | 59 % [43, 73] (n = 39) | 46 % [32, 61] (n = 39) | 33 % [21, 49] (n = 39) | 36 % [23, 52] (n = 39) |
| baseline: every exit, from its close | 69 % [66, 71] (n = 1391) | 72 % [70, 74] (n = 1391) | 75 % [73, 77] (n = 1391) | 57 % [55, 60] (n = 1391) | 16 % [14, 18] (n = 1391) | 18 % [16, 20] (n = 1391) |
| baseline: exits never retested | 64 % [60, 67] (n = 677) | 68 % [64, 71] (n = 677) | 71 % [67, 74] (n = 677) | 59 % [55, 63] (n = 677) | 21 % [18, 24] (n = 677) | 22 % [19, 25] (n = 677) |

**The outcomes, in sample (to 25/11)**

| group | 1R in 30 min | 1R in 60 min | 1R in 120 min | 2R in 120 min | broke in 60 min | broke in 120 min |
|---|---|---|---|---|---|---|
| every retest | 53 % [48, 58] (n = 426) | 57 % [53, 62] (n = 426) | 61 % [56, 65] (n = 426) | 38 % [33, 42] (n = 426) | 26 % [22, 31] (n = 426) | 30 % [26, 34] (n = 426) |
| SMA 20 within 10 bp of the edge | 48 % [40, 55] (n = 165) | 55 % [48, 63] (n = 165) | 60 % [52, 67] (n = 165) | 33 % [26, 40] (n = 165) | 23 % [17, 30] (n = 165) | 26 % [20, 33] (n = 165) |
| SMA 20 farther | 56 % [50, 62] (n = 261) | 59 % [53, 64] (n = 261) | 61 % [55, 67] (n = 261) | 41 % [35, 47] (n = 261) | 28 % [23, 34] (n = 261) | 32 % [27, 38] (n = 261) |
| **SMA 20 at the edge, no opposing flow (< 150K)** | 47 % [40, 55] (n = 150) | 55 % [47, 62] (n = 150) | 59 % [51, 67] (n = 150) | 33 % [26, 41] (n = 150) | 23 % [17, 30] (n = 150) | 26 % [20, 34] (n = 150) |
| SMA 20 at the edge, low-volume pullback, no opposing flow | 35 % [18, 57] (n = 20, too few cases to conclude) | 40 % [22, 61] (n = 20, too few cases to conclude) | 50 % [30, 70] (n = 20, too few cases to conclude) | 20 % [8, 42] (n = 20, too few cases to conclude) | 15 % [5, 36] (n = 20, too few cases to conclude) | 20 % [8, 42] (n = 20, too few cases to conclude) |
| flow ≥ 150K against (any SMA) | 56 % [42, 69] (n = 48) | 60 % [46, 73] (n = 48) | 65 % [50, 77] (n = 48) | 42 % [29, 56] (n = 48) | 27 % [17, 41] (n = 48) | 29 % [18, 43] (n = 48) |
| flow ≥ 250K against (any SMA) | 54 % [35, 71] (n = 26, too few cases to conclude) | 58 % [39, 74] (n = 26, too few cases to conclude) | 62 % [43, 78] (n = 26, too few cases to conclude) | 46 % [29, 65] (n = 26, too few cases to conclude) | 31 % [17, 50] (n = 26, too few cases to conclude) | 35 % [19, 54] (n = 26, too few cases to conclude) |
| baseline: every exit, from its close | 65 % [62, 68] (n = 920) | 69 % [66, 72] (n = 920) | 72 % [69, 75] (n = 920) | 55 % [51, 58] (n = 920) | 17 % [15, 20] (n = 920) | 19 % [17, 22] (n = 920) |
| baseline: exits never retested | 60 % [55, 64] (n = 493) | 65 % [60, 69] (n = 493) | 68 % [64, 72] (n = 493) | 57 % [53, 61] (n = 493) | 22 % [18, 26] (n = 493) | 23 % [20, 27] (n = 493) |

**The outcomes, out of sample (from 26/11)**

| group | 1R in 30 min | 1R in 60 min | 1R in 120 min | 2R in 120 min | broke in 60 min | broke in 120 min |
|---|---|---|---|---|---|---|
| every retest | 60 % [54, 66] (n = 288) | 64 % [59, 70] (n = 288) | 68 % [62, 73] (n = 288) | 49 % [43, 54] (n = 288) | 26 % [21, 31] (n = 288) | 27 % [23, 33] (n = 288) |
| SMA 20 within 10 bp of the edge | 63 % [51, 73] (n = 67) | 67 % [55, 77] (n = 67) | 73 % [61, 82] (n = 67) | 45 % [33, 57] (n = 67) | 18 % [11, 29] (n = 67) | 19 % [12, 30] (n = 67) |
| SMA 20 farther | 59 % [53, 66] (n = 221) | 63 % [57, 69] (n = 221) | 66 % [60, 72] (n = 221) | 50 % [43, 56] (n = 221) | 29 % [23, 35] (n = 221) | 30 % [24, 36] (n = 221) |
| **SMA 20 at the edge, no opposing flow (< 150K)** | 63 % [50, 74] (n = 59) | 68 % [55, 78] (n = 59) | 73 % [60, 83] (n = 59) | 42 % [31, 55] (n = 59) | 19 % [11, 30] (n = 59) | 20 % [12, 32] (n = 59) |
| SMA 20 at the edge, low-volume pullback, no opposing flow | 54 % [29, 77] (n = 13, too few cases to conclude) | 54 % [29, 77] (n = 13, too few cases to conclude) | 69 % [42, 87] (n = 13, too few cases to conclude) | 46 % [23, 71] (n = 13, too few cases to conclude) | 23 % [8, 50] (n = 13, too few cases to conclude) | 31 % [13, 58] (n = 13, too few cases to conclude) |
| flow ≥ 150K against (any SMA) | 62 % [44, 77] (n = 29, too few cases to conclude) | 62 % [44, 77] (n = 29, too few cases to conclude) | 66 % [47, 80] (n = 29, too few cases to conclude) | 52 % [34, 69] (n = 29, too few cases to conclude) | 31 % [17, 49] (n = 29, too few cases to conclude) | 31 % [17, 49] (n = 29, too few cases to conclude) |
| flow ≥ 250K against (any SMA) | 54 % [29, 77] (n = 13, too few cases to conclude) | 54 % [29, 77] (n = 13, too few cases to conclude) | 54 % [29, 77] (n = 13, too few cases to conclude) | 46 % [23, 71] (n = 13, too few cases to conclude) | 38 % [18, 64] (n = 13, too few cases to conclude) | 38 % [18, 64] (n = 13, too few cases to conclude) |
| baseline: every exit, from its close | 76 % [72, 79] (n = 471) | 78 % [74, 82] (n = 471) | 81 % [77, 84] (n = 471) | 63 % [59, 67] (n = 471) | 14 % [11, 17] (n = 471) | 15 % [12, 19] (n = 471) |
| baseline: exits never retested | 73 % [67, 79] (n = 184) | 76 % [69, 81] (n = 184) | 78 % [71, 83] (n = 184) | 65 % [58, 72] (n = 184) | 17 % [13, 24] (n = 184) | 19 % [14, 25] (n = 184) |

**The tests, 1R in 60 min** (difference in pp, normal 95 % CI; by day: a day-clustered bootstrap; the owner's case against every retest is nested, so its interval is the bootstrap's)

| sample | owner's case minus every retest (by day) | owner's case minus the other retests | SMA at the edge minus farther |
|---|---|---|---|
| all | -1.7 pp [-8.4, +4.3; by day -8.4, +4.3] (n = 209 vs 714) | -2.4 pp [-10.3, +5.5; by day -11.6, +6.0] (n = 209 vs 505) | -2.2 pp [-9.9, +5.5; by day -11.0, +5.9] (n = 232 vs 482) |
| in sample (to 25/11) | -2.6 pp [-9.8, +4.3; by day -9.8, +4.3] (n = 150 vs 426) | -4.0 pp [-13.9, +5.8; by day -14.9, +6.6] (n = 150 vs 276) | -3.5 pp [-13.1, +6.2; by day -14.3, +7.5] (n = 165 vs 261) |
| out of sample (from 26/11) | +3.6 pp [-10.4, +15.0; by day -10.4, +15.0] (n = 59 vs 288) | +4.5 pp [-9.0, +17.9; by day -12.8, +18.5] (n = 59 vs 229) | +3.8 pp [-9.1, +16.7; by day -11.2, +16.1] (n = 67 vs 221) |

**The decision rule, read mechanically.** The owner's case (SMA 20 at the edge, flow known and < 150K against) continues ≥ 10 pp more often than every retest with the flow known (1R in 60 min, the by-day interval above 0): all days: -1.7 pp [-8.4, +4.3; by day -8.4, +4.3] (n = 209 vs 714) → does not meet the rule; out of sample: +3.6 pp [-10.4, +15.0; by day -10.4, +15.0] (n = 59 vs 288) → does not meet the rule. The flow ≥ 150K against breaks the node in 60 min: 29 % [20, 39] (n = 77) → not shown above 60 %.

**The flow at the retest (the gate's net against the trade)**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| with the trade (≥ 100K for it) | 59 % [46, 70] (n = 58) | 22 % [14, 35] (n = 58) | 57 % [39, 73] (n = 30) | 30 % [17, 48] (n = 30) |
| neutral | 60 % [56, 64] (n = 579) | 26 % [23, 30] (n = 579) | 66 % [59, 71] (n = 229) | 25 % [20, 31] (n = 229) |
| 150-250K against | 66 % [50, 79] (n = 38) | 24 % [13, 39] (n = 38) | 69 % [44, 86] (n = 16, too few cases to conclude) | 25 % [10, 49] (n = 16, too few cases to conclude) |
| ≥ 250K against | 56 % [41, 71] (n = 39) | 33 % [21, 49] (n = 39) | 54 % [29, 77] (n = 13, too few cases to conclude) | 38 % [18, 64] (n = 13, too few cases to conclude) |

**The side**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| buy (after a rise) | 58 % [53, 64] (n = 327) | 26 % [21, 31] (n = 327) | 66 % [58, 74] (n = 128) | 24 % [18, 32] (n = 128) |
| sell (after a fall) | 61 % [57, 66] (n = 387) | 27 % [22, 31] (n = 387) | 62 % [55, 70] (n = 160) | 28 % [21, 35] (n = 160) |

**The SMA 20's distance from the edge**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| 0-5 bp | 58 % [49, 66] (n = 119) | 21 % [15, 29] (n = 119) | 76 % [61, 87] (n = 38) | 13 % [6, 27] (n = 38) |
| 5-10 bp (node side) | 62 % [52, 71] (n = 92) | 20 % [13, 29] (n = 92) | 62 % [43, 79] (n = 24, too few cases to conclude) | 12 % [4, 31] (n = 24, too few cases to conclude) |
| 5-10 bp (away side) | 48 % [28, 68] (n = 21, too few cases to conclude) | 33 % [17, 55] (n = 21, too few cases to conclude) | 20 % [4, 62] (n = 5, too few cases to conclude) | 80 % [38, 96] (n = 5, too few cases to conclude) |
| 10-20 bp (node side) | 55 % [47, 64] (n = 132) | 33 % [26, 42] (n = 132) | 59 % [46, 71] (n = 54) | 33 % [22, 47] (n = 54) |
| 10-20 bp (away side) | 63 % [48, 76] (n = 41) | 24 % [14, 39] (n = 41) | 67 % [44, 84] (n = 18, too few cases to conclude) | 28 % [12, 51] (n = 18, too few cases to conclude) |
| 20-40 bp (node side) | 56 % [48, 64] (n = 146) | 27 % [21, 35] (n = 146) | 59 % [47, 71] (n = 59) | 27 % [17, 40] (n = 59) |
| 20-40 bp (away side) | 62 % [46, 76] (n = 37) | 27 % [15, 43] (n = 37) | 40 % [20, 64] (n = 15, too few cases to conclude) | 40 % [20, 64] (n = 15, too few cases to conclude) |
| > 40 bp (node side) | 71 % [61, 80] (n = 83) | 28 % [19, 38] (n = 83) | 77 % [63, 86] (n = 47) | 23 % [14, 37] (n = 47) |
| > 40 bp (away side) | 70 % [55, 81] (n = 43) | 23 % [13, 38] (n = 43) | 68 % [49, 82] (n = 28, too few cases to conclude) | 25 % [13, 43] (n = 28, too few cases to conclude) |

**The pullback's volume vs the day's median**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| < 0.75 x median | 51 % [37, 65] (n = 45) | 22 % [13, 36] (n = 45) | 55 % [34, 74] (n = 20, too few cases to conclude) | 35 % [18, 57] (n = 20, too few cases to conclude) |
| 0.75-1 x | 50 % [33, 67] (n = 30) | 27 % [14, 44] (n = 30) | 50 % [28, 72] (n = 16, too few cases to conclude) | 25 % [10, 49] (n = 16, too few cases to conclude) |
| 1-1.5 x | 67 % [54, 78] (n = 55) | 18 % [10, 30] (n = 55) | 82 % [61, 93] (n = 22, too few cases to conclude) | 14 % [5, 33] (n = 22, too few cases to conclude) |
| ≥ 1.5 x | 63 % [51, 74] (n = 60) | 22 % [13, 34] (n = 60) | 62 % [39, 82] (n = 16, too few cases to conclude) | 31 % [14, 56] (n = 16, too few cases to conclude) |
| no pullback candle (the retest came at once) | 60 % [56, 64] (n = 524) | 28 % [24, 32] (n = 524) | 64 % [58, 71] (n = 214) | 26 % [21, 32] (n = 214) |

**The pullback's volume vs the leg's**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| pullback < 0.5 x the leg | 37 % [22, 54] (n = 30) | 40 % [25, 58] (n = 30) | 40 % [17, 69] (n = 10, too few cases to conclude) | 40 % [17, 69] (n = 10, too few cases to conclude) |
| 0.5-1 x the leg | 66 % [57, 74] (n = 113) | 18 % [12, 26] (n = 113) | 68 % [54, 79] (n = 50) | 22 % [13, 35] (n = 50) |
| ≥ the leg | 57 % [43, 70] (n = 47) | 19 % [10, 33] (n = 47) | 64 % [39, 84] (n = 14, too few cases to conclude) | 29 % [12, 55] (n = 14, too few cases to conclude) |

**The next ranked wall range in the trade's direction**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| no ranked range beyond | 82 % [52, 95] (n = 11, too few cases to conclude) | 18 % [5, 48] (n = 11, too few cases to conclude) | 100 % [34, 100] (n = 2, too few cases to conclude) | 0 % [0, 66] (n = 2, too few cases to conclude) |
| rank 1 (strong), beyond 2R | 66 % [60, 72] (n = 250) | 26 % [21, 32] (n = 250) | 69 % [58, 78] (n = 81) | 25 % [17, 35] (n = 81) |
| rank 1 (strong), within 2R | 50 % [41, 59] (n = 104) | 24 % [17, 33] (n = 104) | 56 % [41, 70] (n = 41) | 22 % [12, 37] (n = 41) |
| rank 2-3, beyond 2R | 67 % [60, 73] (n = 222) | 27 % [22, 34] (n = 222) | 67 % [58, 75] (n = 121) | 30 % [22, 38] (n = 121) |
| rank 2-3, within 2R | 43 % [35, 52] (n = 127) | 26 % [19, 34] (n = 127) | 53 % [39, 67] (n = 43) | 23 % [13, 38] (n = 43) |

**The gamma regime**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| NEGATIVE/ACCELERATION | 60 % [55, 64] (n = 442) | 28 % [24, 32] (n = 442) | 64 % [57, 71] (n = 169) | 28 % [22, 35] (n = 169) |
| POSITIVE/PINNING | 61 % [55, 66] (n = 268) | 24 % [19, 29] (n = 268) | 64 % [55, 72] (n = 118) | 24 % [17, 32] (n = 118) |
| unknown | 50 % [15, 85] (n = 4, too few cases to conclude) | 50 % [15, 85] (n = 4, too few cases to conclude) | 100 % [21, 100] (n = 1, too few cases to conclude) | 0 % [0, 79] (n = 1, too few cases to conclude) |

**The RSI 14 (5 min)**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| < 30 | 52 % [33, 70] (n = 25, too few cases to conclude) | 20 % [9, 39] (n = 25, too few cases to conclude) | 50 % [24, 76] (n = 10, too few cases to conclude) | 10 % [2, 40] (n = 10, too few cases to conclude) |
| 30-45 | 60 % [54, 66] (n = 263) | 29 % [24, 35] (n = 263) | 65 % [55, 74] (n = 89) | 30 % [22, 41] (n = 89) |
| 45-55 | 61 % [53, 68] (n = 156) | 29 % [22, 36] (n = 156) | 58 % [47, 69] (n = 74) | 32 % [23, 44] (n = 74) |
| 55-70 | 60 % [54, 66] (n = 249) | 22 % [18, 28] (n = 249) | 68 % [59, 76] (n = 107) | 20 % [13, 28] (n = 107) |
| > 70 | 62 % [41, 79] (n = 21, too few cases to conclude) | 24 % [11, 45] (n = 21, too few cases to conclude) | 75 % [41, 93] (n = 8, too few cases to conclude) | 25 % [7, 59] (n = 8, too few cases to conclude) |

**The leg beyond the edge before the retest**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| 10-20 bp | 59 % [54, 64] (n = 357) | 27 % [23, 32] (n = 357) | 65 % [56, 73] (n = 121) | 25 % [18, 33] (n = 121) |
| 20-40 bp | 60 % [53, 66] (n = 210) | 24 % [19, 31] (n = 210) | 66 % [56, 76] (n = 83) | 23 % [15, 33] (n = 83) |
| 40-80 bp | 61 % [52, 70] (n = 110) | 29 % [21, 38] (n = 110) | 59 % [47, 71] (n = 59) | 34 % [23, 47] (n = 59) |
| ≥ 80 bp | 70 % [54, 83] (n = 37) | 19 % [9, 34] (n = 37) | 64 % [45, 80] (n = 25, too few cases to conclude) | 24 % [11, 43] (n = 25, too few cases to conclude) |

**The flow, among the retests with the SMA 20 at the edge**

| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | out of sample: broke in 60 |
|---|---|---|---|---|
| with the trade (≥ 100K for it) | 46 % [23, 71] (n = 13, too few cases to conclude) | 15 % [4, 42] (n = 13, too few cases to conclude) | 50 % [15, 85] (n = 4, too few cases to conclude) | 25 % [5, 70] (n = 4, too few cases to conclude) |
| neutral | 59 % [52, 66] (n = 196) | 22 % [17, 28] (n = 196) | 69 % [56, 80] (n = 55) | 18 % [10, 30] (n = 55) |
| 150-250K against | 75 % [47, 91] (n = 12, too few cases to conclude) | 8 % [1, 35] (n = 12, too few cases to conclude) | 80 % [38, 96] (n = 5, too few cases to conclude) | 0 % [0, 43] (n = 5, too few cases to conclude) |
| ≥ 250K against | 45 % [21, 72] (n = 11, too few cases to conclude) | 36 % [15, 65] (n = 11, too few cases to conclude) | 33 % [6, 79] (n = 3, too few cases to conclude) | 33 % [6, 79] (n = 3, too few cases to conclude) |

**The opposing flow's persistence** (the raw delta against the trade of the retest's 5-minute candle, strong at ≥ 150K, then the next candle's; the outcome from the next candle's close)

| the retest candle's delta against, then the next one's | sample | 1R in 60 min (from the next close) | broke in 60 min |
|---|---|---|---|
| strong against, persists on the next candle | all | 47 % [39, 56] (n = 133) | 41 % [33, 49] (n = 133) |
| strong against, persists on the next candle | in sample (to 25/11) | 35 % [25, 46] (n = 77) | 45 % [35, 57] (n = 77) |
| strong against, persists on the next candle | out of sample (from 26/11) | 64 % [51, 76] (n = 56) | 34 % [23, 47] (n = 56) |
| strong against, fades on the next candle (a trap?) | all | 54 % [45, 63] (n = 118) | 36 % [28, 45] (n = 118) |
| strong against, fades on the next candle (a trap?) | in sample (to 25/11) | 53 % [41, 64] (n = 74) | 36 % [26, 48] (n = 74) |
| strong against, fades on the next candle (a trap?) | out of sample (from 26/11) | 57 % [42, 70] (n = 44) | 34 % [22, 49] (n = 44) |
| not strong against | all | 53 % [49, 58] (n = 463) | 34 % [30, 38] (n = 463) |
| not strong against | in sample (to 25/11) | 52 % [46, 57] (n = 275) | 34 % [28, 40] (n = 275) |
| not strong against | out of sample (from 26/11) | 55 % [48, 62] (n = 188) | 34 % [27, 41] (n = 188) |

Broke in 60 min, fades minus persists: -5.0 pp [-17.0, +7.0; by day -14.9, +6.0] (n = 118 vs 133).

**The bracket after costs, in R, the POC stop** (taker entry at the decision close + a tick, the stop one bin beyond the POC, the target 2R from the edge, else out at 120 min; mean with its normal 95 % CI)

| group | all | in sample | out of sample |
|---|---|---|---|
| every retest | -0.73 R [-0.93, -0.52] (n = 693) | -0.73 R [-0.92, -0.54] (n = 416) | -0.72 R [-1.15, -0.28] (n = 277) |
| SMA 20 within 10 bp of the edge | -0.82 R [-1.25, -0.39] (n = 230) | -0.73 R [-1.05, -0.41] (n = 163) | -1.03 R [-2.30, +0.23] (n = 67) |
| SMA 20 farther | -0.68 R [-0.91, -0.45] (n = 463) | -0.73 R [-0.97, -0.50] (n = 253) | -0.61 R [-1.02, -0.21] (n = 210) |
| **SMA 20 at the edge, no opposing flow (< 150K)** | -0.78 R [-1.20, -0.35] (n = 208) | -0.59 R [-0.80, -0.38] (n = 149) | -1.25 R [-2.67, +0.16] (n = 59) |
| SMA 20 at the edge, low-volume pullback, no opposing flow | -0.62 R [-1.06, -0.18] (n = 33) | -0.60 R [-1.10, -0.10] (n = 20, too few cases to conclude) | -0.65 R [-1.48, +0.18] (n = 13, too few cases to conclude) |
| flow ≥ 150K against (any SMA) | -1.10 R [-2.11, -0.08] (n = 70) | -1.26 R [-2.37, -0.16] (n = 42) | -0.85 R [-2.79, +1.10] (n = 28, too few cases to conclude) |
| flow ≥ 250K against (any SMA) | -1.01 R [-2.57, +0.55] (n = 34) | -0.49 R [-1.00, +0.02] (n = 22, too few cases to conclude) | -1.98 R [-6.37, +2.41] (n = 12, too few cases to conclude) |

**The stop's place** (the same entry and target; the 657 retests where the three stops exist)

| stop one bin beyond | sample | risk (bp, median) | stopped | target 2R | result (bp) | result (R of the POC stop) |
|---|---|---|---|---|---|---|
| POC | all | 22 | 51 % [47, 55] (n = 657) | 35 % [32, 39] (n = 657) | -8.6 bp [-11.5, -5.7] (n = 657) | -0.69 R [-0.89, -0.49] (n = 657) |
| POC | in sample (to 25/11) | 20 | 51 % [46, 56] (n = 402) | 32 % [28, 37] (n = 402) | -11.1 bp [-14.1, -8.1] (n = 402) | -0.73 R [-0.93, -0.53] (n = 402) |
| POC | out of sample (from 26/11) | 24 | 51 % [45, 57] (n = 255) | 40 % [34, 46] (n = 255) | -4.7 bp [-10.5, +1.1] (n = 255) | -0.63 R [-1.04, -0.21] (n = 255) |
| node far edge | all | 46 | 32 % [28, 35] (n = 657) | 45 % [42, 49] (n = 657) | -8.2 bp [-11.7, -4.7] (n = 657) | -0.44 R [-1.10, +0.23] (n = 657) |
| node far edge | in sample (to 25/11) | 40 | 33 % [29, 38] (n = 402) | 41 % [36, 46] (n = 402) | -11.6 bp [-15.2, -8.1] (n = 402) | -0.33 R [-0.83, +0.16] (n = 402) |
| node far edge | out of sample (from 26/11) | 51 | 30 % [25, 36] (n = 255) | 52 % [46, 58] (n = 255) | -2.8 bp [-10.0, +4.4] (n = 255) | -0.60 R [-2.13, +0.92] (n = 255) |
| value area far edge | all | 120 | 13 % [11, 16] (n = 657) | 54 % [50, 58] (n = 657) | -9.1 bp [-13.4, -4.7] (n = 657) | -0.50 R [-1.20, +0.20] (n = 657) |
| value area far edge | in sample (to 25/11) | 96 | 14 % [11, 18] (n = 402) | 49 % [44, 54] (n = 402) | -11.1 bp [-15.3, -6.9] (n = 402) | -0.55 R [-1.44, +0.35] (n = 402) |
| value area far edge | out of sample (from 26/11) | 180 | 12 % [9, 17] (n = 255) | 62 % [55, 67] (n = 255) | -5.9 bp [-14.9, +3.2] (n = 255) | -0.43 R [-1.55, +0.69] (n = 255) |

**The re-entry after the POC stop** (the rejection candle: its close back past the POC and beyond the SMA 20 or within 10 bp of the edge, its delta for the trade; entry at its close, stop beyond its extreme, target 2R; Deribit's days)

| sample | POC stops | re-entries | target 2R first | stopped again | result (R) | result (bp) | with the averages' exit (R) |
|---|---|---|---|---|---|---|---|
| all | 357 | 196 | 28 % [22, 35] (n = 196) | 64 % [57, 71] (n = 196) | -0.78 R [-1.02, -0.54] (n = 196) | -8.8 bp [-14.6, -3.0] (n = 196) | -0.98 R [-1.22, -0.75] (n = 196) |
| in sample (to 25/11) | 214 | 117 | 25 % [18, 33] (n = 117) | 67 % [58, 75] (n = 117) | -0.97 R [-1.27, -0.67] (n = 117) | -12.3 bp [-17.5, -7.2] (n = 117) | -1.21 R [-1.45, -0.97] (n = 117) |
| out of sample (from 26/11) | 143 | 79 | 33 % [24, 44] (n = 79) | 61 % [50, 71] (n = 79) | -0.49 R [-0.87, -0.12] (n = 79) | -3.5 bp [-15.6, +8.6] (n = 79) | -0.64 R [-1.11, -0.18] (n = 79) |

**The averages as the exit** (the same entry and POC stop; hold while the 5-minute closes stay on the trade's side of the EMA 9 and the SMA 20, out at the first close back beyond them, at most 240 min; vs the 2R bracket; the 693 retests where all exist)

| exit | sample | stopped | result (R) | result (bp) |
|---|---|---|---|---|
| 2R target (the bracket) | all | 52 % [48, 55] (n = 693) | -0.73 R [-0.93, -0.52] (n = 693) | -8.6 bp [-11.4, -5.8] (n = 693) |
| 2R target (the bracket) | in sample (to 25/11) | 51 % [47, 56] (n = 416) | -0.73 R [-0.92, -0.54] (n = 416) | -11.0 bp [-13.9, -8.2] (n = 416) |
| 2R target (the bracket) | out of sample (from 26/11) | 52 % [46, 57] (n = 277) | -0.72 R [-1.15, -0.28] (n = 277) | -4.9 bp [-10.4, +0.5] (n = 277) |
| averages: the first close beyond the EMA 9 or the SMA 20 | all | 29 % [26, 33] (n = 693) | -0.84 R [-1.07, -0.61] (n = 693) | -11.8 bp [-13.9, -9.6] (n = 693) |
| averages: the first close beyond the EMA 9 or the SMA 20 | in sample (to 25/11) | 27 % [23, 31] (n = 416) | -0.80 R [-1.03, -0.58] (n = 416) | -12.7 bp [-15.2, -10.2] (n = 416) |
| averages: the first close beyond the EMA 9 or the SMA 20 | out of sample (from 26/11) | 33 % [28, 39] (n = 277) | -0.89 R [-1.36, -0.42] (n = 277) | -10.4 bp [-14.2, -6.5] (n = 277) |
| averages: the first close beyond both | all | 41 % [37, 45] (n = 693) | -0.82 R [-1.08, -0.56] (n = 693) | -12.5 bp [-15.3, -9.7] (n = 693) |
| averages: the first close beyond both | in sample (to 25/11) | 38 % [34, 43] (n = 416) | -0.67 R [-0.97, -0.37] (n = 416) | -12.0 bp [-15.8, -8.1] (n = 416) |
| averages: the first close beyond both | out of sample (from 26/11) | 45 % [39, 51] (n = 277) | -1.04 R [-1.50, -0.59] (n = 277) | -13.3 bp [-17.3, -9.3] (n = 277) |

**Strength: bodies growing on falling vs rising volume** (the retest candle and the next one, both bodies for the trade and the second larger; the outcome from the next candle's close)

| the retest candle and the next one | sample | 1R in 60 min (from the next close) | broke in 60 min |
|---|---|---|---|
| bodies growing for the trade on falling volume | all | 75 % [51, 90] (n = 16, too few cases to conclude) | 12 % [3, 36] (n = 16, too few cases to conclude) |
| bodies growing for the trade on falling volume | in sample (to 25/11) | 71 % [36, 92] (n = 7, too few cases to conclude) | 14 % [3, 51] (n = 7, too few cases to conclude) |
| bodies growing for the trade on falling volume | out of sample (from 26/11) | 78 % [45, 94] (n = 9, too few cases to conclude) | 11 % [2, 43] (n = 9, too few cases to conclude) |
| bodies growing for the trade on rising volume | all | 89 % [75, 96] (n = 36) | 0 % [0, 10] (n = 36) |
| bodies growing for the trade on rising volume | in sample (to 25/11) | 84 % [62, 94] (n = 19, too few cases to conclude) | 0 % [0, 17] (n = 19, too few cases to conclude) |
| bodies growing for the trade on rising volume | out of sample (from 26/11) | 94 % [73, 99] (n = 17, too few cases to conclude) | 0 % [0, 18] (n = 17, too few cases to conclude) |
| bodies not growing for the trade | all | 50 % [46, 53] (n = 662) | 38 % [34, 42] (n = 662) |
| bodies not growing for the trade | in sample (to 25/11) | 47 % [42, 52] (n = 400) | 38 % [34, 43] (n = 400) |
| bodies not growing for the trade | out of sample (from 26/11) | 54 % [48, 60] (n = 262) | 37 % [31, 43] (n = 262) |

1R in 60 min, falling minus rising volume: -13.9 pp [-37.5, +9.7; by day -37.4, +8.3] (n = 16 vs 36, too few cases to conclude).
<!-- node-retest:end -->
