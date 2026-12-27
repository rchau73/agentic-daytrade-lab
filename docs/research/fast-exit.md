# The fast exit for slices that don't move (#309)

**Question (the owner, 26/12):** the owner's stopped slices last 0.8 min, the bot's 6 min. Does
an exit that cuts a slice with **no progress** or **opposing flow** in its first seconds, read on
the 1 s bars and the flow, lose less than waiting for the structural stop?

**Verdict: no.** The event study finds a real gap: slices that have not moved their way are lost
more often. But none of the 19 variants improves net bp a trade. The variant chosen in sample
(B, opposing flow ≥ 250 K USD) was run once out of sample. There it is **-0.3 bp a trade against
the baseline** (Welch 95 % CI -6.0 to +5.4; paired over the same decisions -1.6, -3.9 to +0.6).
Nothing is proposed to the owner as a tier-2 exit. The closest bucket is B at 250 K USD: it
costs the least and stays inside the noise in both halves. The bot and `trading/` are unchanged.

## The owner's comparison

| | stopped: median points, minutes | winners: median points, minutes | payoff |
|---|---|---|---|
| Owner, 24/12 | -53.5, 0.8 | +149, 5.6 | 4.85 |
| Bot, baseline (replay, per slice, 07/10-19/12) | -60.5, 6.0 | +231.0, 31.5 | 1.39 |
| Bot, B-250000 (both halves) | -44.5, 2.5 | +211.5, 28.5 | 1.52 |

The fast exit makes the bot's stopped slices look more like the owner's: smaller and sooner, and
the payoff goes up. But the win rate falls by as much (in sample 34 % → 30 % of trades), so the
net bp does not move. **Payoff alone is not the edge:** the owner's 4.85 comes with entries that
move at once. The bot's entries do not, and an exit cannot fix that.

## Why it does not pay

Step 1 answers the issue's question. **After 60 s with MFE < 5 bp, 75 % (73-77 %) of slices are
lost and 74 % end at a stop, net -9.8 bp. The others: 57 % lost, -2.0 bp.** The gap is clear at
every N and x (the A table below), and for C (MAE 8 bp before MFE 5 bp: -14.1 bp against -4.5).
Opposing flow (B) separates much less: ≥ 250 K USD against is -7.8 bp, < 150 K is -6.0.

A gap is not enough. Of the slices a rule cuts, a quarter would have won, and a winner is large.
The bot's median winning slice is +33.5 bp, and it waits 31 min for it. A cut loser saves only
the rest of its way to the stop, about 10 bp at the median, minus the taker exit and a tick. In
the replay this shows on the same slices (the "winners cut / losers cut" columns). A-60-5, for
example, cuts 165 future winners that give up 6,592 bp, and 314 losers that save 5,201 bp: about
40 bp lost per winner, 17 bp saved per loser. To break even it would need 2.4 losers per winner;
it finds 1.9. Every variant of A, B, C and D falls short the same way.

A second effect: a fast exit ends the build, as a stop does (the issue: no special re-entry).
The next 5-minute decision can then open a new trade. So the cuts multiply trades (A-60-5: 1,599
trades in sample against the baseline's 573), and those new trades have the baseline's negative
edge. The paired column takes this out, because it compares the same decisions in both runs.
It is negative too: A loses 1.3-2.5 bp a trade, with most CIs below 0.

## How it was run

- **Data:** the replay's fills (the bot's rules as of `main`, `ReplayConfig()` defaults, the
  rebuilt walls repriced at each 5-minute close, C3-C5 out of the way), 07/10-19/12. The flow is
  the 1 s bars' aggressor volumes (`source=deribit-perp-1s`, from Deribit's public trades). The
  live flow store starts on 18/12, but these come from the same trades the recorder reads, so the
  net is the same figure. Decayed as the gate's meter reads it: a 15 s half-life, 1 s rows, up to
  150 s back (`second_flow.net_flow`, checked against `entries.flow_gate` in the tests).
- **A slice's path** starts at the end of its fill's second: the first second of the fill's 30 s
  bar that reaches the stop entry's trigger. Nothing before the fill is read, and nothing of the
  fill's own second.
- **The rules** (`ReplayConfig.fast_*`, research only, off by default; the defaults replay as
  before, with the 1 s bars loaded or not, tested):
  - A: N s after the fill, MFE < x bp → market (that second's close less a tick, taker);
  - B: in the first 120 s, decayed net flow against ≥ the threshold → market, the same way;
  - C: a provisional stop y bp from the fill (a stop order: at it, or at the open past it, less a
    tick) until the MFE reaches z bp, for at most 30 min. The issue gives y ∈ {8, 12}; z ∈ {5, 10}
    is this study's choice;
  - D: A and B together, each at its in-sample best (A-120-3 and B-250000).
  The bar a rule fires in is found causally at the fill and acted on when the replay reaches it,
  if the slice is still open then. That bar is read second by second: the stops first, then the
  fast exit, then the resting exits (the worse order inside one second).
- **Costs:** the fast exit pays the taker fee (0.05 %) and one tick, as a stop does.
- **No look-ahead:** the 19 variants (A 12, B 2, C 4, D 1) ran on the in-sample half (07/10-25/11)
  only. The best E [bp] with n ≥ 100 was B-250000. Only it and the baseline ran out of sample
  (26/11-19/12), once. With 19 tries, an in-sample winner by 0.3 bp is what chance alone gives.
- **Missing 1 s bars stay missing:** a slice with any second missing in its window, or on a spot
  day, is read on the 30 s bars and counted (A and B at a 30 s close, C as a stop in the bar).
  Step 1: 12 of 1,977 slices. B-250000: 9 of 1,259 in sample, 3 of 609 out. For every run, see the
  last line of the results.
- **Reproduce** (one heavy job at a time, under `nice -n 19`; each run about 50 s):

  ```sh
  adl-research fast-exit next                               # the next run the study needs
  adl-research fast-exit run --variant A-60-5 --sample in   # one replay, cached under research-data/fast-exit/
  adl-research fast-exit report --report docs/research/fast-exit.md
  adl-research playbook-replay --single --fast-flow-usd 250000 --first 2026-10-07 --last 2026-12-19
  ```

## Results

Generated by `adl-research fast-exit report` (the block between the markers).
"MFE"/"MAE" are the best move with and against the slice from its fill, in bp of the fill price.
"Lost" is net bp ≤ 0, both fees included. Proportions carry Wilson 95 % CIs, means normal 95 %
CIs. "Δ paired" compares the trades both runs opened from the same decision. "Winners cut" are
fast-exited slices that won in the baseline, with the bp they gave up; "losers cut" are the ones
that lost there, with the bp they saved. Max DD is in units of the day's B.

<!-- fast-exit-results:start -->
### Step 1: the event study (the baseline's slices, 07/10-19/12)

Slices: 1,977 filled and closed; on the 1 s bars 1,965, on the 30 s bars (a second missing, or a spot day) 12. All: 1,977, 68% (66%-70%), 27% (25%-29%), 68% (66%-70%), -7.0 (-8.8, -5.2) (n, at a stop, at a target, lost, net bp).

**A, no progress: the MFE by N s after the fill, below x bp or not**

| N | MFE | n | at a stop (95 % CI) | at a target | lost (net <= 0) | net bp (95 % CI) |
|---|---|---|---|---|---|---|
| 30 s | < 3 bp | 1,157 | 73% (70%-75%) | 22% (20%-24%) | 74% (72%-77%) | -9.4 (-11.5, -7.3) |
| 30 s | >= 3 bp | 820 | 62% (59%-65%) | 34% (31%-37%) | 60% (57%-63%) | -3.5 (-6.7, -0.4) |
| 30 s | < 5 bp | 1,485 | 72% (69%-74%) | 23% (21%-25%) | 73% (71%-75%) | -8.9 (-10.9, -7.0) |
| 30 s | >= 5 bp | 492 | 58% (54%-62%) | 38% (34%-43%) | 55% (51%-59%) | -1.0 (-5.1, +3.0) |
| 30 s | < 10 bp | 1,814 | 70% (67%-72%) | 25% (23%-27%) | 70% (68%-72%) | -7.8 (-9.7, -6.0) |
| 30 s | >= 10 bp | 163 | 53% (46%-61%) | 44% (37%-52%) | 52% (45%-60%) | +2.7 (-5.0, +10.4) |
| 60 s | < 3 bp | 927 | 75% (73%-78%) | 19% (16%-21%) | 78% (75%-80%) | -11.1 (-13.4, -8.8) |
| 60 s | >= 3 bp | 1,050 | 62% (59%-65%) | 34% (31%-37%) | 60% (57%-63%) | -3.3 (-6.0, -0.6) |
| 60 s | < 5 bp | 1,254 | 74% (71%-76%) | 21% (19%-23%) | 75% (73%-77%) | -9.8 (-12.0, -7.7) |
| 60 s | >= 5 bp | 723 | 59% (55%-63%) | 37% (33%-40%) | 57% (53%-61%) | -2.0 (-5.2, +1.2) |
| 60 s | < 10 bp | 1,668 | 71% (68%-73%) | 24% (22%-26%) | 72% (69%-74%) | -8.6 (-10.5, -6.7) |
| 60 s | >= 10 bp | 309 | 56% (50%-61%) | 42% (36%-47%) | 51% (46%-57%) | +1.9 (-3.2, +7.0) |
| 90 s | < 3 bp | 798 | 78% (75%-80%) | 17% (14%-20%) | 79% (77%-82%) | -12.6 (-15.1, -10.2) |
| 90 s | >= 3 bp | 1,179 | 62% (59%-65%) | 34% (31%-36%) | 61% (58%-64%) | -3.1 (-5.7, -0.6) |
| 90 s | < 5 bp | 1,091 | 76% (73%-78%) | 19% (16%-21%) | 77% (75%-80%) | -11.2 (-13.4, -8.9) |
| 90 s | >= 5 bp | 886 | 59% (56%-62%) | 37% (34%-40%) | 58% (54%-61%) | -1.8 (-4.7, +1.1) |
| 90 s | < 10 bp | 1,560 | 72% (70%-74%) | 23% (21%-25%) | 73% (71%-75%) | -9.2 (-11.2, -7.3) |
| 90 s | >= 10 bp | 417 | 55% (50%-60%) | 42% (38%-47%) | 51% (46%-56%) | +1.5 (-2.8, +5.9) |
| 120 s | < 3 bp | 714 | 78% (75%-81%) | 16% (14%-19%) | 80% (77%-83%) | -13.5 (-16.0, -10.9) |
| 120 s | >= 3 bp | 1,263 | 62% (60%-65%) | 33% (30%-35%) | 62% (59%-64%) | -3.3 (-5.7, -0.9) |
| 120 s | < 5 bp | 996 | 76% (74%-79%) | 18% (16%-21%) | 78% (75%-81%) | -11.4 (-13.8, -9.0) |
| 120 s | >= 5 bp | 981 | 60% (57%-63%) | 36% (33%-39%) | 59% (56%-62%) | -2.5 (-5.1, +0.2) |
| 120 s | < 10 bp | 1,480 | 73% (71%-75%) | 21% (19%-23%) | 75% (73%-77%) | -10.1 (-12.1, -8.1) |
| 120 s | >= 10 bp | 497 | 54% (49%-58%) | 43% (39%-48%) | 49% (45%-54%) | +2.4 (-1.5, +6.4) |

**The issue's question, after 60 s with MFE < 5 bp:** 1,254 slices, lost 75% (73%-77%), at a stop 74% (71%-76%), net -9.8 (-12.0, -7.7) bp; the others (723) lost 57% (53%-61%), at a stop 59% (55%-63%), net -2.0 (-5.2, +1.2) bp.

**B, opposing flow: the most decayed net flow against the slice in its first 120 s (the meter's scale)**

| flow against | n | at a stop (95 % CI) | at a target | lost (net <= 0) | net bp (95 % CI) |
|---|---|---|---|---|---|
| < 150 K USD | 1,299 | 68% (65%-70%) | 27% (25%-30%) | 67% (65%-70%) | -6.0 (-8.2, -3.7) |
| 150-250 K USD | 317 | 71% (66%-76%) | 24% (20%-29%) | 71% (65%-75%) | -10.2 (-14.6, -5.8) |
| >= 250 K USD | 356 | 69% (64%-74%) | 28% (23%-32%) | 71% (66%-75%) | -7.8 (-12.1, -3.6) |

Flow unknown (spot days): 5 slices.

**C, a tight stop until progress: MAE y bp reached before MFE z bp, in the first 120 s**

| y, z | reached | n | at a stop (95 % CI) | at a target | lost (net <= 0) | net bp (95 % CI) |
|---|---|---|---|---|---|---|
| 8, 5 | yes | 499 | 81% (78%-85%) | 16% (13%-20%) | 77% (73%-81%) | -14.1 (-18.1, -10.2) |
| 8, 5 | no | 1,478 | 64% (61%-66%) | 30% (28%-33%) | 65% (63%-68%) | -4.5 (-6.5, -2.6) |
| 8, 10 | yes | 584 | 80% (77%-83%) | 16% (13%-19%) | 77% (74%-81%) | -14.6 (-18.2, -10.9) |
| 8, 10 | no | 1,393 | 63% (61%-66%) | 31% (29%-34%) | 65% (62%-67%) | -3.8 (-5.8, -1.8) |
| 12, 5 | yes | 285 | 82% (78%-86%) | 15% (11%-19%) | 79% (74%-84%) | -15.6 (-21.5, -9.6) |
| 12, 5 | no | 1,692 | 66% (64%-68%) | 29% (27%-31%) | 67% (64%-69%) | -5.5 (-7.4, -3.7) |
| 12, 10 | yes | 341 | 82% (77%-85%) | 14% (11%-18%) | 80% (75%-84%) | -15.9 (-21.4, -10.5) |
| 12, 10 | no | 1,636 | 65% (63%-68%) | 29% (27%-32%) | 66% (64%-68%) | -5.1 (-6.9, -3.3) |

### Step 2: the variants in sample (2026-10-07 → 2026-11-25), 19 tried

| variant | n | win % | E [bp] (95 % CI) | Δ bp vs baseline (Welch 95 % CI) | Δ bp paired (95 % CI, n) | fast exits | winners cut (bp given up) | losers cut (bp saved) | payoff | max DD (B) |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 573 | 34 | -7.8 (-10.2, -5.4) | - | - | - | - | - | 0.96 | 0.15 |
| A-30-3: fast exit A: MFE < 3 bp at 30 s | 1,356 | 12 | -9.6 (-10.4, -8.8) | -1.8 (-4.4, +0.7) | -2.2 (-4.1, -0.4, 540) | 1,350 | 146 (+5,611) | 293 (+4,578) | 1.35 | 0.31 |
| A-30-5: fast exit A: MFE < 5 bp at 30 s | 2,136 | 6 | -9.8 (-10.3, -9.4) | -2.1 (-4.5, +0.3) | -2.1 (-4.2, -0.1, 543) | 2,448 | 174 (+6,782) | 341 (+5,435) | 1.53 | 0.49 |
| A-30-10: fast exit A: MFE < 10 bp at 30 s | 3,125 | 2 | -10.0 (-10.2, -9.7) | -2.2 (-4.6, +0.2) | -2.1 (-4.2, +0.1, 559) | 3,847 | 218 (+8,147) | 392 (+6,643) | 2.23 | 0.74 |
| A-60-3: fast exit A: MFE < 3 bp at 60 s | 956 | 18 | -9.4 (-10.7, -8.2) | -1.7 (-4.3, +1.0) | -1.8 (-3.3, -0.2, 542) | 790 | 121 (+4,920) | 234 (+3,891) | 1.20 | 0.24 |
| A-60-5: fast exit A: MFE < 5 bp at 60 s | 1,599 | 10 | -9.7 (-10.3, -9.0) | -1.9 (-4.4, +0.6) | -2.1 (-4.0, -0.2, 549) | 1,853 | 165 (+6,592) | 314 (+5,201) | 1.36 | 0.39 |
| A-60-10: fast exit A: MFE < 10 bp at 60 s | 2,593 | 4 | -9.8 (-10.1, -9.4) | -2.0 (-4.4, +0.4) | -2.5 (-4.6, -0.4, 553) | 3,381 | 220 (+8,211) | 371 (+6,417) | 1.87 | 0.66 |
| A-90-3: fast exit A: MFE < 3 bp at 90 s | 826 | 21 | -9.2 (-10.7, -7.8) | -1.4 (-4.2, +1.3) | -1.5 (-2.9, -0.1, 549) | 588 | 101 (+4,257) | 219 (+3,591) | 1.14 | 0.21 |
| A-90-5: fast exit A: MFE < 5 bp at 90 s | 1,283 | 13 | -9.8 (-10.7, -9.0) | -2.0 (-4.6, +0.5) | -2.3 (-4.1, -0.5, 547) | 1,470 | 147 (+6,406) | 285 (+4,682) | 1.24 | 0.35 |
| A-90-10: fast exit A: MFE < 10 bp at 90 s | 2,263 | 6 | -9.9 (-10.3, -9.4) | -2.1 (-4.5, +0.3) | -2.5 (-4.5, -0.4, 550) | 3,025 | 212 (+8,309) | 369 (+6,532) | 1.57 | 0.62 |
| A-120-3: fast exit A: MFE < 3 bp at 120 s | 763 | 24 | -9.1 (-10.6, -7.5) | -1.3 (-4.1, +1.6) | -1.3 (-2.6, -0.1, 551) | 504 | 94 (+4,078) | 207 (+3,427) | 1.05 | 0.19 |
| A-120-5: fast exit A: MFE < 5 bp at 120 s | 957 | 19 | -9.5 (-10.6, -8.3) | -1.7 (-4.4, +0.9) | -2.4 (-4.1, -0.8, 538) | 879 | 133 (+6,123) | 260 (+4,203) | 1.11 | 0.28 |
| A-120-10: fast exit A: MFE < 10 bp at 120 s | 1,772 | 9 | -9.6 (-10.2, -9.1) | -1.8 (-4.3, +0.6) | -2.0 (-4.1, -0.0, 543) | 2,223 | 196 (+8,104) | 364 (+6,626) | 1.39 | 0.50 |
| B-150000: fast exit B: flow against ≥ 150,000 USD in 120 s | 791 | 23 | -8.5 (-9.9, -7.1) | -0.7 (-3.5, +2.1) | -1.0 (-2.6, +0.6, 546) | 488 | 113 (+4,608) | 186 (+3,632) | 1.11 | 0.21 |
| B-250000: fast exit B: flow against ≥ 250,000 USD in 120 s | 657 | 30 | -8.1 (-9.9, -6.2) | -0.3 (-3.3, +2.7) | -0.7 (-1.9, +0.4, 552) | 197 | 55 (+2,656) | 102 (+1,900) | 0.99 | 0.19 |
| C-8-5: fast exit C: stop 8 bp until MFE ≥ 5 bp | 706 | 28 | -8.8 (-10.5, -7.1) | -1.0 (-3.9, +1.9) | -1.6 (-3.2, -0.1, 552) | 327 | 83 (+4,335) | 163 (+3,111) | 0.99 | 0.21 |
| C-8-10: fast exit C: stop 8 bp until MFE ≥ 10 bp | 791 | 25 | -8.8 (-10.3, -7.4) | -1.1 (-3.9, +1.7) | -1.6 (-3.3, +0.1, 544) | 503 | 105 (+5,469) | 206 (+3,876) | 1.04 | 0.23 |
| C-12-5: fast exit C: stop 12 bp until MFE ≥ 5 bp | 653 | 29 | -8.8 (-10.7, -6.9) | -1.0 (-4.1, +2.0) | -1.4 (-2.7, -0.2, 557) | 219 | 65 (+3,361) | 120 (+2,374) | 0.98 | 0.19 |
| C-12-10: fast exit C: stop 12 bp until MFE ≥ 10 bp | 690 | 28 | -8.9 (-10.6, -7.2) | -1.1 (-4.0, +1.8) | -1.4 (-2.8, +0.1, 535) | 320 | 78 (+4,195) | 159 (+3,160) | 0.97 | 0.21 |
| D-120-3-250000: fast exit A: MFE < 3 bp at 120 s + fast exit B: flow against ≥ 250,000 USD in 120 s | 841 | 22 | -9.0 (-10.3, -7.7) | -1.2 (-3.9, +1.5) | -1.0 (-2.6, +0.5, 540) | 680 | 120 (+5,099) | 263 (+4,527) | 1.05 | 0.22 |

Chosen in sample (the best E [bp], n >= 100): **B-250000**.

### The chosen variant out of sample (2026-11-26 → 2026-12-19), run once

| variant | n | win % | E [bp] (95 % CI) | Δ bp vs baseline (Welch 95 % CI) | Δ bp paired (95 % CI, n) | fast exits | winners cut (bp given up) | losers cut (bp saved) | payoff | max DD (B) |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 287 | 38 | -8.4 (-12.7, -4.2) | - | - | - | - | - | 0.91 | 0.08 |
| B-250000: fast exit B: flow against ≥ 250,000 USD in 120 s | 318 | 34 | -8.7 (-12.6, -4.9) | -0.3 (-6.0, +5.4) | -1.6 (-3.9, +0.6, 283) | 86 | 35 (+1,753) | 36 (+1,211) | 0.99 | 0.09 |

By side, out of sample:

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline, buys | 52 | 31 | -0.50 (-0.67, -0.33) | -11.7 (-18.6, -4.7) | -2.4 | -25.9 | 0.18 | 50 % | 33 % | 2.2 |
| baseline, sells | 235 | 40 | -0.22 (-0.34, -0.11) | -7.7 (-12.6, -2.8) | +1.3 | -52.5 | 0.53 | 29 % | 40 % | 2.3 |
| B-250000, buys | 53 | 28 | -0.52 (-0.68, -0.35) | -13.0 (-19.6, -6.3) | -3.5 | -27.3 | 0.16 | 49 % | 30 % | 2.2 |
| B-250000, sells | 265 | 35 | -0.22 (-0.32, -0.12) | -7.9 (-12.3, -3.5) | +1.3 | -59.4 | 0.49 | 23 % | 34 % | 2.2 |

### The owner's comparison (per slice, both halves)

| | stopped: median points (bp), minutes | winners: median points (bp), minutes | payoff | slices (stopped, winners) |
|---|---|---|---|---|
| Owner, 24/12 | -53.5, 0.8 | +149, 5.6 | 4.85 | |
| Bot, baseline (replay, per slice) | -60.5 (-10.1), 6.0 | +231.0 (+33.5), 31.5 | 1.39 | 1,977 (1,349, 623) |
| Bot, B-250000 | -44.5 (-6.6), 2.5 | +211.5 (+31.3), 28.5 | 1.52 | 2,114 (1,555, 591) |

By side, in sample:

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline, buys | 154 | 25 | -0.49 (-0.61, -0.37) | -11.3 (-15.1, -7.6) | -1.8 | -75.7 | 0.22 | 54 % | 24 % | 2.3 |
| baseline, sells | 419 | 37 | -0.28 (-0.36, -0.21) | -6.5 (-9.4, -3.5) | +2.9 | -118.3 | 0.43 | 38 % | 32 % | 2.3 |
| B-250000, buys | 178 | 22 | -0.47 (-0.57, -0.37) | -11.3 (-14.2, -8.3) | -1.7 | -83.9 | 0.19 | 43 % | 21 % | 2.1 |
| B-250000, sells | 479 | 33 | -0.28 (-0.35, -0.22) | -6.9 (-9.2, -4.6) | +2.6 | -136.1 | 0.36 | 29 % | 28 % | 2.2 |

Slices read on the 1 s / the 30 s bars, by run: A-120-10 2,822 / 24; A-120-3 1,357 / 10; A-120-5 1,609 / 18; A-30-10 3,771 / 213; A-30-3 1,806 / 82; A-30-5 2,616 / 186; A-60-10 3,466 / 276; A-60-3 1,502 / 14; A-60-5 2,203 / 248; A-90-10 3,230 / 336; A-90-3 1,380 / 10; A-90-5 1,902 / 275; B-150000 1,366 / 9; B-250000 1,250 / 9; C-12-10 1,273 / 33; C-12-5 1,209 / 31; C-8-10 1,371 / 41; C-8-5 1,249 / 34; D-120-3-250000 1,445 / 10; B-250000 (out) 606 / 3.
<!-- fast-exit-results:end -->
