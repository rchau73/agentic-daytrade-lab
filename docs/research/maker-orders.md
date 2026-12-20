# Maker (limit) entries and exits against taker (#189, E2 / E5)

**Question.** The defended-levels study found that taker fees (~10 bp a round trip) decide the result of tight-stop setups.
Do limit (maker) orders change that, once a limit fills only when the price trades **through** it (a touch is not a fill), with a queue penalty, and once the orders it misses are counted?

**Status: rejected as a fix. Maker orders cut the loss by 0 to 3 bp a trade, never to zero.**
- **Defended levels:** the in-sample pick (a resting bid at the level, maker target) loses **−7.7 bp a trade out of sample** (n = 262, queue 1 bp), the same as the taker baseline (−7.5 bp, n = 469). It fills on 31 % of the signals and **misses 84 % of the taker version's winners**.
- **Wall-range entries (proxy walls):** a maker entry and maker steps 1–3 lose **−7.4 bp** out of sample (n = 548, queue 1 bp) against **−10.5 bp** for taker/taker: the fee saving is real (about 3 bp), but the trades go from +0.02 R gross to −0.07 R gross: the limit fills on the bars that go against the trade.

## Headline (30 s Binance spot, 2026-05-19 → 2026-12-19)

Fees: Deribit BTC-PERPETUAL taker 0.05 %, maker 0.00 % (parameters); one tick on taker stop and market fills; a maker fill needs a trade-through of one tick plus the queue penalty.

| | order | sample | n | fill rate | E [bp] | E [R] (95 % CI) | gross E [R] |
|---|---|---|---|---|---|---|---|
| defended levels | taker / taker (the study's) | in | 1,442 | – | −8.6 | −0.21 (−0.25, −0.18) | +0.04 |
| defended levels | maker at the level / maker target, queue 1 bp (pick) | in | 694 | 31 % | −6.1 | −0.15 (−0.21, −0.10) | |
| defended levels | taker / taker | **out** | **469** | – | **−7.5** | −0.19 (−0.29, −0.09) | +0.06 |
| defended levels | **maker at the level / maker, queue 0 / 1 / 3 bp** | **out** | **303 / 262 / 202** | | **−6.0 / −7.7 / −8.8** | −0.15 / −0.19 / −0.22 | −0.03 / −0.07 / −0.10 |
| wall ranges | taker / taker | in | 1,023 | 97 % | −10.5 | −0.40 (−0.46, −0.35) | |
| wall ranges | taker / maker steps 1–3 (today) | in | 998 | 97 % | −9.5 | −0.37 (−0.44, −0.31) | |
| wall ranges | maker / maker steps 1–3, queue 1 bp (pick) | in | 1,060 | 94 % | −7.1 | −0.25 (−0.30, −0.19) | |
| wall ranges | taker / taker | **out** | **523** | | **−10.5** | −0.33 (−0.44, −0.23) | +0.02 |
| wall ranges | **maker / maker, queue 0 / 1 / 3 bp** | **out** | **531 / 548 / 533** | | **−6.5 / −7.4 / −9.7** | −0.18 / −0.21 / −0.27 | −0.04 / −0.07 / −0.13 |

In sample = trades entered before 2026-10-20 (5 months), used to choose at queue 1 bp; out of sample = 2026-10-20 → 2026-12-19, the pick run once at three queue assumptions.

## What the numbers say

1. **Adverse selection eats most of the fee saving.** Each signal simulated on its own (in sample): a resting bid at the defended level fills 31 % of the time (queue 1 bp); the taker trades on the signals it *did* fill average −13.1 bp, on those it missed −7.4 bp. Of the 316 taker winners, the maker order missed 265 (84 %). A bid at the rejection bar's close fills 67 % and misses 48 % of the winners. A limit fills when the price comes back through it, which is when the setup is failing.
2. **The fee saving is smaller than it looks.** Removing one taker fee is 5 bp; on the wall ranges the maker version saves about 3 bp out of sample (−10.5 → −7.4 bp) because the gross result falls from +0.02 R to −0.07 R.
3. **The queue decides the rest.** With no queue beyond one tick the pick is the best line out of sample (−6.0 bp defended, −6.5 bp wall ranges); with 3 bp it is as bad as taker (−8.8 / −9.7 bp). Real queue position on Deribit's book is unknown here (no DOM history).
4. **Maker targets alone add little:** a resting 2R target needs a trade-through, which costs about as many targets as the fee saves (−8.6 → −8.4 bp on the defended levels).
5. **Splits.** No split of the picks is positive with its interval above zero. Out of sample, Asia (00–08 UTC) is the least bad for the defended pick (−2.3 bp, n = 94); DVOL 45–70 for the wall pick (−4.7 bp, n = 220). With about 20 splits looked at, these are expected by chance.

## Proposal for the owner (tier 2: your decision)

- **Do not switch entries to limits to "save the fee".** It does not turn either setup positive, and on the defended levels it gives up most of the winners.
- **Keep steps 1–3 as resting reduce-only limits** (as today). They are makers already and cost nothing; the replay with taker exits is about 1 bp worse.
- **If the wall-range entry is ever tested live with a limit,** use a post-only bid at the last 30 s close (the variant here), measure the real queue (fills vs trade-throughs) in shadow first: the result swings by 3 bp between a 0 and a 3 bp queue.
- **Fees in R stay the right default** (the defended-levels proposal): the maker route does not make small stops cheap.

## Caveats and data

- **Proxy walls** for the wall-range part: the 1,000-USD strikes nearest the day's open (≥ 0.5 % away, three a side, fixed per day); the recorded walls are in the stack's docker volume, which the research code cannot read. Positive-gamma rules, one fill per trade, no flow gate.
- **No order book.** A trade-through of one tick plus `queue_bp` stands in for the queue ahead; partial fills are not modelled; a limit placed at the last price rests (post-only), one placed through the market is a taker at the next open.
- **Inside a bar the worse order is assumed:** a limit that fills on a bar that also reaches the stop is stopped on that bar.
- **Spot bars, Deribit fees.** Binance spot trades differently from the perpetual; the Deribit perpetual set (24 days at the time of the run, 2026-11-26 → 2026-12-19, still downloading) is reported below as a second look: wall-range maker/maker −9.4 bp (n = 274, gross −0.12 R) against −12.6 bp taker/taker (n = 253).
- **Maker fee 0.00 %** is a parameter (`Costs.maker_fee`); check Deribit's current schedule before relying on it.

## Method

Code: `src/agentic_daytrade_lab/research/maker_orders.py`; the maker fills in `research/harness.py` (`Costs.maker_filled`, `Signal.order = "limit"`, `Costs.maker_targets`) and `research/playbook.py` (`Config.maker_entry`, `maker_exits`).
Tests: `tests/test_research_playbook.py`: a limit touched but not traded through does not fill; one tick through fills at its own price as a maker; the queue penalty needs a deeper trade-through; a sell limit mirrors it; a limit through the market is a taker at the next open; the fees follow the configured maker and taker rates; a maker target touched but not traded through does not fill.
Run it: `adl-research --root research-data maker-orders --report docs/research/maker-orders.md` (≈ 30 s).

| Step | What |
|---|---|
| Defended levels | The defended-levels study's chosen cell (near 6 bp, wick 0.4, volume 2.5×, 2 tests in 60 min, stop ≥ 40 bp, time stop 20 bars, half at 2R, the runner). Orders: the buy-stop past the rejection bar (taker); a buy limit at the rejection bar's close or at the level, working 6 bars; the stop ≥ 40 bp from the order's price; the 2R target taker (touch) or maker (trade-through). |
| Wall ranges | `playbook.py` with proxy walls and today's widths and exits; a buy-stop or a buy limit at the last 30 s close, moved to each new close in the zone until the next 5-minute close; steps 1–3 taker on a touch or maker on a trade-through. |
| Fill rate, missed winners | Each signal or decision simulated on its own with the taker and the maker order; a missed winner = a taker trade with R > 0 whose maker order never filled. |
| Choice | The best in-sample E [bp] at queue 1 bp (≥ 100 trades); the pick and the taker baseline once out of sample at queue 0, 1 and 3 bp. |

<!-- results:start -->
Data: 616,320 bars of 30 s (binance-spot), 2026-05-19 22:29 → 2026-12-19 22:29 UTC. In sample: before 2026-10-20; out of sample: from it, run once for the chosen order types. Fees: taker 0.05 %, maker 0.00 %; one tick on taker stop and market fills; a maker fill needs a trade-through of one tick plus the queue penalty.

## 1. Defended levels (the chosen cell of the defended-levels study)

3,658 signals, all 7 months. Expectancy, one trade at a time:

### In sample: every order type and queue

| order | queue [bp] | n | E [R] (95 % CI) | E [bp] | win % |
|---|---|---|---|---|---|
| taker entry / taker target | 0 | 1,442 | -0.21 (-0.25, -0.18) | -8.6 | 15 |
| taker entry / maker target | 0 | 1,442 | -0.21 (-0.24, -0.18) | -8.4 | 15 |
| taker entry / maker target | 1 | 1,441 | -0.21 (-0.24, -0.18) | -8.4 | 15 |
| taker entry / maker target | 3 | 1,439 | -0.21 (-0.24, -0.18) | -8.5 | 15 |
| maker entry at the close / taker target | 0 | 1,531 | -0.16 (-0.19, -0.13) | -6.3 | 24 |
| maker entry at the close / taker target | 1 | 1,372 | -0.18 (-0.21, -0.14) | -7.0 | 22 |
| maker entry at the close / taker target | 3 | 1,034 | -0.25 (-0.28, -0.21) | -9.9 | 17 |
| maker entry at the close / maker target | 0 | 1,531 | -0.16 (-0.19, -0.12) | -6.2 | 24 |
| maker entry at the close / maker target | 1 | 1,368 | -0.17 (-0.21, -0.14) | -6.9 | 22 |
| maker entry at the close / maker target | 3 | 1,034 | -0.25 (-0.28, -0.21) | -9.8 | 16 |
| maker entry at the level / taker target | 0 | 782 | -0.13 (-0.18, -0.08) | -5.1 | 27 |
| maker entry at the level / taker target | 1 | 695 | -0.16 (-0.21, -0.10) | -6.3 | 25 |
| maker entry at the level / taker target | 3 | 508 | -0.17 (-0.24, -0.10) | -7.0 | 25 |
| maker entry at the level / maker target | 0 | 781 | -0.12 (-0.18, -0.07) | -5.0 | 27 |
| maker entry at the level / maker target | 1 | 694 | -0.15 (-0.21, -0.10) | -6.1 | 25 |
| maker entry at the level / maker target | 3 | 507 | -0.17 (-0.24, -0.10) | -6.9 | 24 |

### Fill rate and adverse selection (each signal on its own, in sample)

| order | signals | maker fills | fill rate | taker winners | missed by the maker | taker E [bp] when the maker filled / did not |
|---|---|---|---|---|---|---|
| maker at the close, queue 0 bp | 2,761 | 2,135 | 77 % | 316 | 106 (34 %) | -10.2 / -5.1 |
| maker at the close, queue 1 bp | 2,761 | 1,862 | 67 % | 316 | 151 (48 %) | -10.9 / -5.6 |
| maker at the close, queue 3 bp | 2,761 | 1,326 | 48 % | 316 | 221 (70 %) | -13.1 / -6.0 |
| maker at the level, queue 0 bp | 2,761 | 990 | 36 % | 316 | 243 (77 %) | -11.6 / -7.6 |
| maker at the level, queue 1 bp | 2,761 | 847 | 31 % | 316 | 265 (84 %) | -13.1 / -7.4 |
| maker at the level, queue 3 bp | 2,761 | 602 | 22 % | 316 | 284 (90 %) | -14.4 / -7.7 |

**Chosen in sample (best E [bp], queue 1 bp):** maker entry at the level / maker target.

### Out of sample (once): the chosen order type and the taker baseline

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| taker / taker (the study's), out of sample | 469 | 15 | -0.19 (-0.29, -0.09) | -7.5 | +0.06 | +1.54 / -0.48 | 0.55 | 91.7 | 0.25 / 1.85 | 9 / 6 / 4 % | 10.0 | 40.0 |
| **maker entry at the level / maker target, queue 0 bp, OUT OF SAMPLE** | 303 | 26 | -0.15 (-0.25, -0.05) | -6.0 | -0.03 | +0.83 / -0.50 | 0.59 | 47.8 | 0.28 / 2.05 | 11 / 6 / 4 % | 10.0 | 40.0 |
| **maker entry at the level / maker target, queue 1 bp, OUT OF SAMPLE** | 262 | 25 | -0.19 (-0.30, -0.09) | -7.7 | -0.07 | +0.79 / -0.52 | 0.51 | 52.6 | 0.27 / 1.94 | 10 / 5 / 3 % | 10.0 | 40.0 |
| **maker entry at the level / maker target, queue 3 bp, OUT OF SAMPLE** | 202 | 22 | -0.22 (-0.35, -0.09) | -8.8 | -0.10 | +0.97 / -0.56 | 0.50 | 46.6 | 0.28 / 2.05 | 11 / 6 / 4 % | 10.0 | 40.0 |

**Session (UTC), chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| Asia 00-08 | 94 | -0.06 | -2.3 |
| Europe 08-13 | 57 | -0.25 | -10.2 |
| US 13-21 | 78 | -0.27 | -10.9 |
| late US 21-24 | 33 | -0.29 | -11.4 |

**Weekday / weekend, chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| weekday | 202 | -0.20 | -8.0 |
| weekend | 60 | -0.17 | -6.9 |

**Volatility (DVOL at entry), chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| DVOL 45-70 | 107 | -0.29 | -11.5 |
| DVOL >70 | 45 | -0.14 | -5.4 |
| DVOL ≤45 | 110 | -0.13 | -5.0 |

## 2. Wall-range entries (proxy walls, today's widths and exits)

### In sample: every order type and queue

| order | queue [bp] | decisions | fill rate | n | E [R] (95 % CI) | E [bp] | win % |
|---|---|---|---|---|---|---|---|
| taker entry / taker steps 1-3 | 0 | 1,055 | 97 % | 1,023 | -0.40 (-0.46, -0.35) | -10.5 | 17 |
| taker entry / maker steps 1-3 (today) | 0 | 1,054 | 97 % | 1,022 | -0.37 (-0.43, -0.31) | -9.4 | 21 |
| taker entry / maker steps 1-3 (today) | 1 | 1,029 | 97 % | 998 | -0.37 (-0.44, -0.31) | -9.5 | 21 |
| taker entry / maker steps 1-3 (today) | 3 | 1,024 | 97 % | 993 | -0.39 (-0.45, -0.32) | -9.5 | 21 |
| maker entry / taker steps 1-3 | 0 | 1,098 | 96 % | 1,057 | -0.25 (-0.31, -0.20) | -7.2 | 25 |
| maker entry / taker steps 1-3 | 1 | 1,137 | 94 % | 1,072 | -0.27 (-0.32, -0.22) | -7.7 | 25 |
| maker entry / taker steps 1-3 | 3 | 1,383 | 75 % | 1,032 | -0.33 (-0.37, -0.28) | -10.2 | 23 |
| maker entry / maker steps 1-3 | 0 | 1,099 | 96 % | 1,058 | -0.22 (-0.27, -0.16) | -6.2 | 31 |
| maker entry / maker steps 1-3 | 1 | 1,125 | 94 % | 1,060 | -0.25 (-0.30, -0.19) | -7.1 | 30 |
| maker entry / maker steps 1-3 | 3 | 1,309 | 76 % | 996 | -0.31 (-0.37, -0.26) | -9.7 | 27 |

### Fill rate and adverse selection (each decision on its own, in sample)

| order | signals | maker fills | fill rate | taker winners | missed by the maker | taker E [bp] when the maker filled / did not |
|---|---|---|---|---|---|---|
| maker entry, queue 0 bp | 1,054 | 1,020 | 97 % | 218 | 3 (1 %) | -9.6 / +16.8 |
| maker entry, queue 1 bp | 1,054 | 997 | 95 % | 218 | 9 (4 %) | -9.8 / +2.3 |
| maker entry, queue 3 bp | 1,054 | 856 | 81 % | 218 | 34 (16 %) | -10.3 / -4.9 |

**Chosen in sample (best E [bp], queue 1 bp):** maker entry / maker steps 1-3.

### Out of sample (once)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| taker / taker, out of sample | 523 | 21 | -0.33 (-0.44, -0.23) | -10.5 | +0.02 | +1.25 / -0.74 | 0.44 | 173.7 | 0.57 / 3.67 | 20 / 13 / 7 % | 17.5 | 33.1 |
| **maker entry / maker steps 1-3, queue 0 bp, OUT OF SAMPLE** | 531 | 30 | -0.18 (-0.28, -0.08) | -6.5 | -0.04 | +0.91 / -0.64 | 0.60 | 96.4 | 0.48 / 3.48 | 18 / 11 / 7 % | 16.0 | 33.7 |
| **maker entry / maker steps 1-3, queue 1 bp, OUT OF SAMPLE** | 548 | 29 | -0.21 (-0.30, -0.11) | -7.4 | -0.07 | +0.88 / -0.66 | 0.55 | 114.3 | 0.45 / 3.19 | 17 / 11 / 6 % | 15.5 | 33.9 |
| **maker entry / maker steps 1-3, queue 3 bp, OUT OF SAMPLE** | 533 | 27 | -0.27 (-0.36, -0.18) | -9.7 | -0.13 | +0.85 / -0.68 | 0.46 | 145.1 | 0.35 / 3.23 | 16 / 11 / 6 % | 14.0 | 34.8 |

**Session (UTC), chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| Asia 00-08 | 150 | -0.16 | -7.2 |
| Europe 08-13 | 105 | -0.23 | -6.6 |
| US 13-21 | 235 | -0.22 | -7.8 |
| late US 21-24 | 58 | -0.22 | -7.5 |

**Weekday / weekend, chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| weekday | 386 | -0.18 | -6.9 |
| weekend | 162 | -0.27 | -8.5 |

**Volatility (DVOL at entry), chosen, out of sample**

| | n | E [R] | E [bp] |
|---|---|---|---|
| DVOL 45-70 | 220 | -0.13 | -4.7 |
| DVOL >70 | 126 | -0.24 | -10.1 |
| DVOL ≤45 | 202 | -0.27 | -8.6 |

### Deribit BTC-PERPETUAL (69,120 bars of 30 s (deribit-perp), 2026-11-26 00:00 → 2026-12-20 00:00 UTC; inside the out-of-sample months)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| wall ranges, taker entry / taker steps 1-3, queue 1 bp | 253 | 20 | -0.37 (-0.51, -0.24) | -12.6 | -0.05 | +1.13 / -0.74 | 0.37 | 94.2 | 0.60 / 4.76 | 20 / 14 / 10 % | 15.0 | 36.6 |
| wall ranges, taker entry / maker steps 1-3 (today), queue 1 bp | 253 | 23 | -0.35 (-0.48, -0.21) | -11.8 | -0.05 | +1.06 / -0.76 | 0.41 | 87.8 | 0.60 / 4.76 | 20 / 14 / 10 % | 15.0 | 36.6 |
| wall ranges, maker entry / maker steps 1-3, queue 1 bp | 274 | 30 | -0.25 (-0.37, -0.13) | -9.4 | -0.12 | +0.75 / -0.68 | 0.48 | 69.0 | 0.51 / 3.85 | 17 / 12 / 8 % | 13.8 | 37.6 |
<!-- results:end -->
