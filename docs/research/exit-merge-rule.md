# The exit merge rule: EMA 9 / SMA 20 / VWAP close together, or separate steps? (#193, E5)

**Question.** On trade 5992470 (2026-12-20), EMA 9 and SMA 20 merged into one target ("X1+X2"), step 1 filled there, and step 2 moved to the swing low (X4), about 300 USD away; touching SMA 20 again did nothing.
PRD E4 §5: levels within 0.25 × the 5-minute ATR count as one target, and "close" is to be calibrated in E5.
Which rule for close levels gives the better trade?

- **A (today):** merge within k × ATR (k = 0.25); the next step moves to the following target.
- **B:** no merge: each average is its own step, even when close.
- **C:** merge, but if the next target is more than m × ATR beyond the merged one (or there is none), step 2 rests at the merged level too (the size is split).
- A grid of k (0.1, 0.25, 0.5) and m (1, 2, 4).

**Status: no change. The merge rule does not move the result.**
All 13 variants land within 0.3 bp of each other in sample (−9.2 to −9.5 bp a trade), and each has a 95 % interval of about ±1.9 bp.
The in-sample pick (B, no merge) loses −9.6 bp out of sample (n = 546), against −9.5 bp for today's A (n = 523).
What decides these trades is the entry and the costs, not how the first two exits are split.

## Headline (30 s Binance spot, 2026-05-19 → 2026-12-19, proxy wall-range entries)

| | n | E [bp] | E [R] (fees in R) | step 2 never fills | first exit at a merged target |
|---|---|---|---|---|---|
| A today (k = 0.25), in sample | 1,022 | −9.4 (−11.3, −7.5) | −0.37 | 57 % | 11 % |
| B no merge, in sample (the pick) | 1,099 | −9.2 (−11.0, −7.4) | −0.37 | 54 % | 0 % |
| C k = 0.25, m = 2, in sample | 1,030 | −9.4 (−11.3, −7.5) | −0.37 | 56 % | 11 % |
| **B, out of sample (once)** | **546** | **−9.6** | −0.31 (−0.41, −0.21) | 60 % | 0 % |
| **A today, out of sample** | **523** | **−9.5** | −0.30 (−0.41, −0.19) | 63 % | 11 % |
| B, Deribit perpetual (Nov 26 → Dec 19) | 268 | −12.1 | −0.35 | | |
| A, Deribit perpetual | 253 | −11.7 | −0.34 | | |

In sample = trades entered before 2026-10-20; out of sample = from 2026-10-20 to 2026-12-19, run once.

## What the numbers say

1. **Merges are rarer than the trade suggests.** With k = 0.25 only 11 % of first exits take a merged target (5 % at k = 0.1, 19 % at k = 0.5). Whatever the rule does on those trades, it touches about one trade in nine.
2. **The ladder rarely gets past step 2.** Step 1 fills on 55 % of trades, step 2 on 37–46 %, step 3 on about 23 %, X5 and the runner on 4–5 %. A rule that changes where step 2 rests changes a 20 % slice on trades that mostly end at a stop or at break-even soon after.
3. **B fills step 2 a little more often** (46 % vs 43 % in sample), as expected: a separate SMA 20 step sits close to the price. It earns +0.2 bp a trade in sample and −0.1 bp out of sample: noise.
4. **C behaves as specified** (a merged target takes steps 1 and 2 when X4 is far) and gives the same result as A or B within 0.2 bp. With m = 1 it is almost B; with m = 4 it is almost A.
5. **Splits.** Weekday −8.5 vs weekend −11.7 bp, DVOL > 70 the worst (−13.4 bp): the same for every rule. The merge rule never changes a split's sign.

## Proposal for the owner (tier 2: your decision)

- **Keep A with k = 0.25.** No variant beats it by more than the noise, in or out of sample. If you prefer B for the reason of trade 5992470 (a second touch of SMA 20 should take something), it costs nothing measurable either: B is a matter of taste, not of edge.
- **Do not spend more research on the merge rule** until the entries have a positive gross edge; at −9.5 bp a trade, the exits' split moves less than 0.5 bp.

## Caveats and data

- **Proxy walls.** The walls the live stack recorded are in its docker volume, which the research code cannot read, and the research store has no options chain. Entries use **strike-grid proxy walls**: the 1,000-USD strikes nearest the day's open, at least 0.5 % away, three a side, fixed for the day. The gamma regime is unknown, so the positive-gamma rules apply. This tests the exits on wall-range-like entries, not on the bot's real walls.
- **The bot's journaled trades** live in the same volume: not replayed. Trade 5992470 itself is not in the data either.
- **Simplified entries:** one fill is the whole position (no DCA slices E2–E5), no flow gate, no trend continuation, no re-entries (§7).
- **Execution:** taker entry (a stop at the last 30 s close); steps 1–3 resting maker limits that need a one-tick trade-through (#189's harness); stops, X5's signal and the runner's exit taker plus one tick. The in-sample sensitivity with touch-filled taker exits costs about 1 bp a trade for A and B alike.
- **Data:** 616,320 bars of 30 s Binance spot (spot ≈ +30 USD over the perpetual; fees and tick are Deribit's); DVOL hourly. Deribit BTC-PERPETUAL 30 s with aggression: 24 days on disk at the time of the run (2026-11-26 → 2026-12-19; the download is still adding older days), inside the out-of-sample months, never used to choose.
- **R includes the round trip's taker fees** (risk = |entry − stop| + 2 × 0.05 % × entry), the shadow's `fees_in_r`; without it the playbook's swing stops of a few bp make the mean R meaningless. bp is the primary column.

## Method

Code: `src/agentic_daytrade_lab/research/exit_merge.py` (the study), `research/playbook.py` (the replay, `exit_plan` = the ladder, `ExitRule` = A/B/C), `research/replay.py` (shared), `research/harness.py` (costs, maker fills).
Tests: `tests/test_research_playbook.py`: A on a fixture where EMA 9 and SMA 20 are within 0.25 × ATR gives one step at the merged price and the next at X4, and matches the bot's own `trading.exits.targets` on it; B gives three separate steps; C rests step 2 at the merged level when X4 is more than m × ATR away and not otherwise; the replay reads no bar after a decision.
Run it: `adl-research --root research-data exit-merge --report docs/research/exit-merge-rule.md` (rewrites the block below; ≈ 15 s).

| Step | What |
|---|---|
| Entries | At each 5-minute close, a close inside a proxy wall range (±0.10/0.20/0.30 % by day type) or a rejection at it: a buy at the put ranges, a sell at the call ranges; a stop order at the last 30 s close, moved to each new close in the zone until the next 5-minute close. |
| Initial stop | The last 5-minute swing (5/5 fractal) confirmed at the decision, beyond the close, clamped to one half-width beyond the range. |
| Exit levels | EMA 9, SMA 20, the session VWAP, the latest swing beyond the entry (X4), re-read at each 5-minute close; X5 the next wall range (its 30 s sell signal); the runner targets the range after it and trails to the open of the latest impulsive 5-minute candle. |
| Steps | 15 / 20 / 20 / 20 / 25 %; break-even for two of five slices after exit 1, all after exit 2; exits close the slices with the farthest stop first. |
| Choice | The variant with the best in-sample E [bp] (≥ 100 trades), then once out of sample beside today's A and B. |

<!-- results:start -->
Data: 616,320 bars of 30 s (binance-spot), 2026-05-19 22:29 → 2026-12-19 22:29 UTC. Entries: wall-range decisions at strike-grid **proxy walls** (1,000-USD strikes, 3 a side, ≥ 0.5 % from the day's open), today's fixed widths. In sample: before 2026-10-20; out of sample: from it, run once.

### In sample: every variant

| rule | n | E [bp] (95 % CI) | E [R] | win % | first exit merged | step 2 never | runner gross R per trade | MFE given away [R] |
|---|---|---|---|---|---|---|---|---|
| A: merge k=0.1 | 1,063 | -9.3 (-11.2, -7.5) | -0.37 | 21 | 5 % | 56 % | +0.04 | 1.29 |
| A: merge k=0.25 | 1,022 | -9.4 (-11.3, -7.5) | -0.37 | 21 | 11 % | 57 % | +0.04 | 1.32 |
| A: merge k=0.5 | 971 | -9.5 (-11.5, -7.4) | -0.37 | 23 | 19 % | 61 % | +0.05 | 1.36 |
| B: no merge | 1,099 | -9.2 (-11.0, -7.4) | -0.37 | 20 | 0 % | 54 % | +0.05 | 1.27 |
| C: merge k=0.1, split if next > 1 ATR | 1,091 | -9.2 (-11.0, -7.4) | -0.36 | 20 | 6 % | 54 % | +0.05 | 1.27 |
| C: merge k=0.1, split if next > 2 ATR | 1,065 | -9.3 (-11.2, -7.5) | -0.37 | 21 | 5 % | 55 % | +0.04 | 1.29 |
| C: merge k=0.1, split if next > 4 ATR | 1,063 | -9.4 (-11.2, -7.6) | -0.37 | 21 | 5 % | 56 % | +0.04 | 1.29 |
| C: merge k=0.25, split if next > 1 ATR | 1,075 | -9.4 (-11.2, -7.5) | -0.37 | 21 | 12 % | 55 % | +0.05 | 1.28 |
| C: merge k=0.25, split if next > 2 ATR | 1,030 | -9.4 (-11.3, -7.5) | -0.37 | 21 | 11 % | 56 % | +0.04 | 1.31 |
| C: merge k=0.25, split if next > 4 ATR | 1,024 | -9.5 (-11.3, -7.6) | -0.37 | 21 | 11 % | 57 % | +0.04 | 1.31 |
| C: merge k=0.5, split if next > 1 ATR | 1,064 | -9.3 (-11.2, -7.5) | -0.36 | 21 | 25 % | 55 % | +0.05 | 1.30 |
| C: merge k=0.5, split if next > 2 ATR | 998 | -9.5 (-11.4, -7.5) | -0.37 | 22 | 21 % | 59 % | +0.05 | 1.33 |
| C: merge k=0.5, split if next > 4 ATR | 973 | -9.5 (-11.6, -7.5) | -0.37 | 23 | 19 % | 61 % | +0.05 | 1.36 |

**Chosen in sample (best E [bp], n ≥ 100):** B: no merge.

### In sample: today's rule (A, k = 0.25) and the chosen one

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A today, in sample | 1,022 | 21 | -0.37 (-0.43, -0.31) | -9.4 | +0.01 | +0.89 / -0.71 | 0.34 | 383.1 | 0.52 / 3.34 | 18 / 11 / 7 % | 23.5 | 28.3 |
| chosen, in sample | 1,099 | 20 | -0.37 (-0.42, -0.31) | -9.2 | +0.02 | +0.92 / -0.68 | 0.33 | 408.8 | 0.49 / 3.19 | 17 / 10 / 6 % | 19.5 | 28.2 |

| | n | step 1 / 2 / 3 / 4 / 5 filled | step 2 never | gross R per trade: all / runner | MFE given away [R] | exits at a stop |
|---|---|---|---|---|---|---|
| A today, in sample | 1,022 | 55 / 43 / 23 / 5 / 5 % | 57 % | +0.01 / +0.04 | 1.32 | 1.42 per trade |
| chosen, in sample | 1,099 | 55 / 46 / 24 / 4 / 4 % | 54 % | +0.02 / +0.05 | 1.27 | 1.43 per trade |

Sensitivity (in sample): steps 1-3 filled on a touch as takers (the level minus a tick, 0.05 %) instead of resting makers:

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A: merge k=0.25, taker exits | 1,023 | 17 | -0.40 (-0.46, -0.35) | -10.5 | +0.01 | +1.00 / -0.70 | 0.30 | 419.3 | 0.52 / 3.34 | 18 / 11 / 7 % | 23.5 | 28.2 |
| B: no merge, taker exits | 1,099 | 16 | -0.40 (-0.46, -0.35) | -10.3 | +0.02 | +1.06 / -0.67 | 0.29 | 448.5 | 0.49 / 3.19 | 17 / 10 / 6 % | 19.5 | 28.2 |

### Out of sample (once)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **chosen, OUT OF SAMPLE** | 546 | 22 | -0.31 (-0.41, -0.21) | -9.6 | +0.01 | +1.14 / -0.72 | 0.45 | 170.6 | 0.54 / 3.54 | 20 / 12 / 7 % | 15.0 | 32.9 |
| A today, out of sample | 523 | 22 | -0.30 (-0.41, -0.19) | -9.5 | +0.02 | +1.25 / -0.73 | 0.48 | 157.3 | 0.57 / 3.67 | 20 / 13 / 7 % | 17.5 | 33.1 |
| B no merge, out of sample | 546 | 22 | -0.31 (-0.41, -0.21) | -9.6 | +0.01 | +1.14 / -0.72 | 0.45 | 170.6 | 0.54 / 3.54 | 20 / 12 / 7 % | 15.0 | 32.9 |

| | n | step 1 / 2 / 3 / 4 / 5 filled | step 2 never | gross R per trade: all / runner | MFE given away [R] | exits at a stop |
|---|---|---|---|---|---|---|
| chosen, out of sample | 546 | 54 / 40 / 23 / 4 / 4 % | 60 % | +0.01 / +0.07 | 1.50 | 1.44 per trade |
| A today, out of sample | 523 | 54 / 37 / 22 / 4 / 4 % | 63 % | +0.02 / +0.08 | 1.55 | 1.43 per trade |
| B no merge, out of sample | 546 | 54 / 40 / 23 / 4 / 4 % | 60 % | +0.01 / +0.07 | 1.50 | 1.44 per trade |

**Weekday / weekend, out of sample: chosen vs today**

| | chosen n | chosen E [bp] | today n | today E [bp] |
|---|---|---|---|---|
| weekday | 381 | -8.7 | 366 | -8.5 |
| weekend | 165 | -11.7 | 157 | -11.7 |

**Volatility (DVOL at entry), out of sample: chosen vs today**

| | chosen n | chosen E [bp] | today n | today E [bp] |
|---|---|---|---|---|
| DVOL 45-70 | 224 | -7.2 | 212 | -6.7 |
| DVOL >70 | 133 | -13.3 | 131 | -13.4 |
| DVOL ≤45 | 189 | -9.8 | 180 | -9.8 |

**Session (UTC), out of sample: chosen vs today**

| | chosen n | chosen E [bp] | today n | today E [bp] |
|---|---|---|---|---|
| Asia 00-08 | 156 | -9.7 | 150 | -9.7 |
| Europe 08-13 | 101 | -10.5 | 99 | -10.8 |
| US 13-21 | 234 | -9.6 | 222 | -9.4 |
| late US 21-24 | 55 | -7.2 | 52 | -6.3 |

### Deribit BTC-PERPETUAL (69,120 bars of 30 s (deribit-perp), 2026-11-26 00:00 → 2026-12-20 00:00 UTC; inside the out-of-sample months)

| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF | max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B: no merge, Deribit perp | 268 | 22 | -0.35 (-0.47, -0.23) | -12.1 | -0.06 | +0.91 / -0.70 | 0.37 | 93.0 | 0.55 / 4.37 | 18 / 12 / 9 % | 13.2 | 36.5 |
| A: merge k=0.25, Deribit perp | 253 | 23 | -0.34 (-0.48, -0.21) | -11.7 | -0.05 | +1.06 / -0.75 | 0.41 | 87.2 | 0.60 / 4.76 | 20 / 14 / 10 % | 15.0 | 36.6 |
<!-- results:end -->
