# Where to enter inside the range (study 2, the owner, 2026-12-29)

**Status:** research only (E5 evidence for E4 §3). Nothing here changes the bot. An entry change is tier 2: the owner decides.

## The owner's question

> "Once inside the range with a good direction, what are the best places to enter."

"Fixing the direction" is study 1 (`research/direction.py`, a sibling study). This page is study 2: given the playbook's 5-minute decision, where should the entry sit?

## Verdict for the owner

**No place beats today's entry clearly out of sample, so there is no challenger. The best ones, F25, WALL and AVERAGE, win by about the entry fee they save, not by a better price. Verdict: ITERATE on a maker (limit) entry, REJECT the rest.** Backtest, 2026-10-07 → 2026-12-19, 5,687 decisions, 11 places tried, none tuned. Out of sample = 2026-12-02 → 2026-12-19 (1,023 decisions).

- **Today's entry (TODAY)** loses −10.1 bp a trade out of sample (95 % CI −17.3 to −1.8; in sample −7.3). Before fees it is about flat (−1.0 bp; +1.9 in sample). It fills 66 % of the decisions and catches 68 % of the moves that went our way.
- **The best three**, each a limit inside the range (a maker entry, no fee). Each is better than today in both samples by the same few bp. The in-sample intervals exclude 0; the out-of-sample ones include 0:

| place | net bp, out of sample (95 % CI) | Δ vs TODAY, out (95 % CI) | Δ vs TODAY, in sample (95 % CI) | gross bp out / in | fills out | right moves missed |
|---|---|---|---|---|---:|---:|
| **F25**: 25 % of the width into the range | −3.9 (−11.4, +3.9) | +6.2 (−0.6, +12.3) | +5.5 (+2.7, +8.1) | +0.2 / +2.4 | 29 % | 78 % |
| **WALL**: the wall, the range's middle | −5.0 (−13.8, +5.0) | +5.1 (−2.7, +12.5) | +4.8 (+2.0, +7.5) | −0.7 / +1.8 | 28 % | 84 % |
| **AVERAGE**: EMA 9, SMA 20 or VWAP, first met in the range | −6.5 (−17.3, +4.7) | +3.7 (−5.2, +14.2) | +4.4 (+2.3, +6.7) | −2.2 / +1.5 | 20 % | 84 % |
| TODAY (for comparison) | −10.1 (−17.3, −1.8) | — | — | −1.0 / +1.9 | 66 % | 32 % |

- **Why they win: the fee, not the price.** Their gross result before fees is the same as today's (within ±2 bp). The ~5 bp gain is the taker fee a limit entry does not pay (fees 4.2–4.3 bp a trade against 9.2). The stop is a little closer (30–39 bp against 41 out of sample) and the heat (MAE) a little smaller. But they miss about 80 % of the good moves, because the price often does not come back to them.
- **Nothing makes the expectancy positive on every decision.** The best interval out of sample still reaches −11 bp. The entry's place is not where the edge is lost: the direction is (right 26 %, wrong 27 %, neither 46 % of the decisions, study 1's label).
- **If the direction is right (the oracle, an upper bound, not tradable alone):** today's entry makes +15.1 bp out of sample (+17.4 in sample). F25 makes +25.0, WALL +27.9 and AVERAGE +28.1, about +10 to +13 bp better. They fill only 16–22 % of those right moves; today's fills 68 %. So a good direction makes a deeper entry pay much more per trade, at the cost of most of the moves.
- **The rest:**
  - **EDGE and PROFILE** look good out of sample (+8.5 bp) but are worse or flat in sample (−0.5, +1.9). Their sign is not stable. EDGE also fills only 3–10 %, because the swing stop often lies inside the range above the near edge.
  - **SWEEP** is rare (42 trades out of sample, 88 in sample). Its interval is wide, and it lost in sample (−4.5).
  - **MARKET** (−2.3) and **TURN** (−0.8) are no better than today: REJECT.
  - **TODAY-NG**, today without the gate, gives the same per-trade result (+0.9, CI −1.4 to +3.7). The gate filters trades but does not improve the entry's price.
- **Live (testnet, 75 closed trades, 2026-12-20 → 2026-12-28, today's entry only):** the first slice fills at a median of 8 % of the width into the range. Trades whose first slice filled deeper did better: beyond the border −14.1 bp, 0–25 % −6.3, 25–50 % −0.2, 50–75 % +5.4. Every bucket has under 30 trades, and the depth also follows how the price moved after the decision, so this is a description, not evidence.
- **Proposal (tier 2, your decision):** do not change the entry. If you want to pursue it, the next step is a **paper shadow of a maker entry at F25 or the wall, alongside today's entry**. It would measure the real maker fills (queue position, the limit filled only on a trade through) and the moves it misses, live. Its value depends on study 1: a deeper limit pays when the direction is good, and costs most of the moves when it is not.

## What was tested

`adl-research entry-places` (`src/agentic_daytrade_lab/research/entry_places.py`).

- **The decisions.** Every look-to decision of the playbook replay (the live rules: pullback slices, DCA both ways, the wall ladder, the 1.2× gate, the 10-point slip), 2026-10-07 → 2026-12-19, walls rebuilt at each 5-minute close from the copied chains, 30 s candles read only once closed. Each comes with the replay's build: the range, its edge and the PRD's initial stop (the last 5-minute swing, capped at the edge). The replay's `admit` hook records each decision and declines it, so every decision is seen, not only those that found the bot flat.
- **Every place on every decision, alone.** One order per decision, working until the next 5-minute close (the decision's lifetime). Once it fills, the whole trade (5 slices of B ÷ 5, B ÷ 10 on a quiet day) enters at that one price. The bot's own exits (`trading/exits`) then run it with the replay's settings: the first exit at EMA 9 or SMA 20 paying the slice's fees, one exit per slice, the break-even that pays its fees, the wall ladder, X5's 30 s signal and the runner. The stop is the same for every place.
- **The places** (11, fixed before the run, none tuned):

| id | the place | order | gated |
|---|---|---|---|
| TODAY | today's rule (E4 §3): a stop at the last 30 s close, moved by each new 30 s close inside the range and its edge, short of the stop | stop, taker, 10-point slip cap | yes |
| TODAY-NG | the same without the flow gate: a reference that separates the gate's effect | stop, taker | no |
| MARKET | at the decision's close | market, taker | at the close |
| WALL | the wall, the range's middle (the grid's 50 %) | limit, maker | no |
| EDGE | the range's near edge: the low for a buy, the high for a sell | limit, maker | no |
| PROFILE | the anchored VPVR's POC, VAL (VAH for a sell) or the node's middle, whichever the price meets first inside the range (the bot's `volume_profile`) | limit, maker | no |
| AVERAGE | the 5-minute EMA 9, SMA 20 or VWAP, whichever the price meets first inside the range | limit, maker | no |
| SWEEP | a 30 s bar trades beyond the range's stop-side border, then a 30 s close back inside the range: a stop at that close | stop, taker | yes |
| TURN | the first 30 s close our way after a 30 s candle against us, inside the range: a stop at that close | stop, taker | yes |
| F25, F75 | 25 % and 75 % of the range's width into it, from the border the price enters through (for a buy, the range's high minus 25 % of its width). 50 % is WALL | limit, maker | no |

  A limit that the decision's close has already passed (it would be a market order) is not placed. Neither is one at or beyond the stop. Both count as not filled. The limits are not gated: a buy limit fills while the price falls, and the gate (our side's aggression at least 1.2× the other's) is no-go by construction at that moment. The stop entries are gated, as today's is.
- **Two conditions.** (a) Every decision: what the bot faces. (b) Only decisions whose direction proved right, by study 1's definition: one range width our way before one against, from the decision's close, within 60 minutes. A bar that reaches both counts as against. **(b) is an oracle, an upper bound. Nobody knows at the decision which ones they are, so it cannot be traded alone.**
- **Walk-forward.** In sample 2026-10-07 → 2026-12-01; out of sample 2026-12-02 → 2026-12-19, the last 18 of 74 days (~25 %). Nothing was chosen on either.
- **Costs.**
  - Taker 0.05 % a side: stop and market entries, stops, X5, the runner, the close at the 24 h horizon.
  - Maker 0 %: limit entries, resting exits.
  - A stop entry fills at its trigger plus a tick (the open plus a tick on a gap), never past its 10-point limit. A limit fills when the price trades a tick through it. Stops fill at their trigger (the open on a gap) less a tick.
  - Inside a 30 s bar the worse order applies: a bar that fills the entry and reaches the stop stops it.
- **Intervals.** The decisions of one day overlap: one move is counted by several 5-minute decisions in a row. Every interval therefore resamples whole days (2,000 bootstrap draws). The difference to TODAY resamples the same days for both.
- **Weekly B and drawdown** are for the trades one account could hold, one at a time, in decision order. A decision while the previous trade is open is skipped.
- **Flow.** The T&T aggression of the fill's 30 s bar (ours ahead or theirs) on the Deribit perpetual's days. On the Binance spot days the bars have no aggressor side: the flow is **missing**, never invented, and the gate counts as go there, as in the replay.
- **Live.** The bot's testnet trades from its journal (the monitor's read-only API), labelled live and never mixed with the backtest. They all used today's entry, so they show where today's entry fills in the range, and with what result.

## Decision rule (set before the run)

- **CHALLENGER IN PAPER:** beats TODAY out of sample (every decision) with the difference's 95 % interval above 0, at least 30 trades, and better in at least two of the three sessions (Asia 00–08, Europe 08–13, US 13–24 UTC).
- **ITERATE:** a better point estimate, but the interval includes 0 (or the sessions disagree).
- **REJECT:** otherwise.

## What would make this wrong

- **The maker fill is optimistic in a way the bars cannot show.** A limit fills here when the price trades a tick through it, at its price, for the whole 5-slice size. Live, a limit waits in the queue, and the fills that do come skew to the moves that keep going against it (adverse selection). The limits' whole advantage is ~5 bp of fee. A few bp of real adverse selection, or a maker fee above 0 %, erases it.
- **The whole trade enters at one price.** Every place puts all 5 slices at its first fill, so they compare places, not today's slice-by-slice build. The replay's own baseline, with slices at several prices and pullback slices, is a different number (`playbook-replay.md`).
- **Decisions overlap.** Many 5-minute decisions in a row see the same move. The intervals resample whole days for this. Even so, 18 out-of-sample days is short, and the in-sample/out-of-sample split is one cut, not a walk-forward of many.
- **Each place on every decision alone.** The bot holds one trade at a time and stops at the day's limits. Weekly B and the drawdown use one trade at a time in decision order, but C3–C5 are out of the way.
- **Bars, not seconds.** Inside a 30 s bar the worse order is assumed (a bar that fills and reaches the stop stops the trade). The gate is read at 30 s closes, not each second. A trade still open after 24 h closes at market.
- **Rebuilt walls.** The walls come from hourly chain snapshots repriced at each 5-minute close, not the recorder's per-minute rows. A different wall changes the range, its edge and every place.
- **The direction label is this study's copy of study 1's definition** (one range width our way before one against within 60 min, a bar that does both counts against). If study 1 defines it differently, condition (b) moves.
- **Variants.** 11 places, 2 conditions, 2 samples and 6 splits make many cells. A single positive cell (the late sessions, negative gamma) is what chance gives. Only the in-sample and out-of-sample agreement of F25, WALL and AVERAGE is worth reading.

<!-- entry-places:2026-10-07:2026-12-19:start -->
### Results, 2026-10-07 → 2026-12-19 (backtest: the replay's decisions on rebuilt walls; each place simulated on every decision alone)

**5,687 decisions** (4,664 in sample to 2026-12-01, 1,023 out of sample from 2026-12-02). Direction (study 1's label): right 1,496 (26%), wrong 1,563 (27%), neither 2,628. **Places tried: 11** (TODAY, TODAY-NG and MARKET included), none tuned.

Net of fees: taker 0.05 % (stop and market entries, stops, X5, the runner), maker 0 % (limit entries and resting exits). bp of the trade's notional (5 slices). The intervals resample whole days. Weekly B and the drawdown are the trades one account could hold, one at a time, in decision order. ⚠: under 30 trades.

#### (a) every decision: what the bot faces, in sample

| place | decisions | filled (95 % CI) | right moves missed | MAE bp | MFE bp | stop bp | first target before the stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | win | fees bp | weekly B (95 % CI) | max DD B (one at a time) |
|---|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|
| TODAY | 4,664 | 3,919 84% (83%-85%) | 20% | 18 | 31 | 30 | 53% | -7.3 (-9.7, -4.9) | — | +1.9 | 49% | 9.2 | -0.041 (-0.053, -0.028) | 0.38 |
| TODAY-NG | 4,664 | 4,446 95% (95%-96%) | 5% | 18 | 32 | 31 | 53% | -7.2 (-9.6, -4.6) | +0.0 (-0.6, +0.7) | +2.0 | 49% | 9.2 | -0.050 (-0.067, -0.032) | 0.46 |
| MARKET | 4,664 | 1,564 34% (32%-35%) | 72% | 17 | 27 | 29 | 51% | -8.6 (-10.6, -6.6) | -1.4 (-3.0, +0.1) | +0.6 | 47% | 9.2 | -0.034 (-0.042, -0.026) | 0.32 |
| WALL | 4,664 | 855 18% (17%-19%) | 85% | 18 | 36 | 26 | 44% | -2.5 (-6.4, +1.7) | +4.8 (+2.0, +7.5) | +1.8 | 43% | 4.3 | -0.011 (-0.028, +0.006) | 0.11 |
| EDGE | 4,664 | 159 3% (3%-4%) | 98% | 13 | 33 | 15 | 14% | -7.8 (-12.9, -2.0) | -0.5 (-5.5, +5.0) | -3.1 | 14% | 4.6 | -0.013 (-0.017, -0.008) | 0.11 |
| PROFILE | 4,664 | 548 12% (11%-13%) | 92% | 16 | 25 | 24 | 43% | -5.3 (-9.7, -1.1) | +1.9 (-2.0, +5.8) | -1.0 | 39% | 4.4 | -0.004 (-0.009, +0.001) | 0.04 |
| AVERAGE | 4,664 | 1,047 22% (21%-24%) | 84% | 17 | 31 | 27 | 48% | -2.8 (-6.3, +1.2) | +4.4 (+2.3, +6.7) | +1.5 | 47% | 4.3 | -0.009 (-0.020, +0.002) | 0.10 |
| SWEEP | 4,664 | 88 2% (2%-2%) | 98% | 13 | 28 | 16 | 23% | -11.8 (-18.5, -4.9) | -4.5 (-11.0, +2.1) | -2.2 | 22% | 9.6 | -0.008 (-0.011, -0.005) | 0.08 |
| TURN | 4,664 | 1,824 39% (38%-41%) | 68% | 17 | 30 | 27 | 50% | -7.3 (-10.0, -4.4) | -0.0 (-1.2, +1.3) | +1.9 | 47% | 9.2 | -0.025 (-0.035, -0.016) | 0.24 |
| F25 | 4,664 | 979 21% (20%-22%) | 80% | 18 | 33 | 31 | 55% | -1.8 (-5.0, +1.7) | +5.5 (+2.7, +8.1) | +2.4 | 53% | 4.2 | -0.007 (-0.016, +0.002) | 0.07 |
| F75 | 4,664 | 383 8% (7%-9%) | 94% | 17 | 38 | 21 | 30% | -5.6 (-9.5, -1.2) | +1.7 (-1.9, +5.6) | -1.2 | 30% | 4.4 | -0.009 (-0.026, +0.008) | 0.10 |

#### (a) every decision: what the bot faces, out of sample

| place | decisions | filled (95 % CI) | right moves missed | MAE bp | MFE bp | stop bp | first target before the stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | win | fees bp | weekly B (95 % CI) | max DD B (one at a time) |
|---|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|
| TODAY | 1,023 | 678 66% (63%-69%) | 32% | 26 | 46 | 41 | 51% | -10.1 (-17.3, -1.8) | — | -1.0 | 50% | 9.2 | -0.035 (-0.056, -0.014) | 0.12 |
| TODAY-NG | 1,023 | 963 94% (93%-95%) | 7% | 26 | 49 | 42 | 52% | -9.3 (-16.1, -1.6) | +0.9 (-1.4, +3.7) | -0.1 | 50% | 9.1 | -0.051 (-0.101, -0.001) | 0.17 |
| MARKET | 1,023 | 267 26% (24%-29%) | 72% | 27 | 46 | 44 | 53% | -12.4 (-21.1, -1.9) | -2.3 (-6.5, +2.9) | -3.2 | 51% | 9.2 | -0.058 (-0.083, -0.033) | 0.18 |
| WALL | 1,023 | 291 28% (26%-31%) | 84% | 22 | 47 | 30 | 42% | -5.0 (-13.8, +5.0) | +5.1 (-2.7, +12.5) | -0.7 | 40% | 4.3 | -0.013 (-0.045, +0.018) | 0.06 |
| EDGE | 1,023 | 106 10% (9%-12%) | 96% | 13 | 48 | 15 | 21% | -1.7 (-11.7, +10.2) | +8.5 (-1.1, +18.2) | +3.0 | 21% | 4.6 | -0.003 (-0.011, +0.005) | 0.04 |
| PROFILE | 1,023 | 116 11% (10%-13%) | 92% | 21 | 42 | 33 | 55% | -1.6 (-10.2, +10.2) | +8.5 (-0.6, +18.7) | +2.5 | 54% | 4.1 | -0.001 (-0.019, +0.017) | 0.03 |
| AVERAGE | 1,023 | 207 20% (18%-23%) | 84% | 27 | 48 | 39 | 49% | -6.5 (-17.3, +4.7) | +3.7 (-5.2, +14.2) | -2.2 | 48% | 4.2 | +0.005 (-0.043, +0.052) | 0.05 |
| SWEEP | 1,023 | 42 4% (3%-6%) | 97% | 18 | 62 | 24 | 31% | +1.8 (-16.5, +28.0) | +11.9 (-6.7, +35.1) | +11.1 | 31% | 9.3 | +0.008 (-0.013, +0.030) | 0.02 |
| TURN | 1,023 | 248 24% (22%-27%) | 79% | 23 | 41 | 36 | 46% | -10.9 (-18.9, -1.9) | -0.8 (-7.4, +5.3) | -1.7 | 45% | 9.3 | -0.037 (-0.073, -0.002) | 0.13 |
| F25 | 1,023 | 294 29% (26%-32%) | 78% | 24 | 45 | 37 | 56% | -3.9 (-11.4, +3.9) | +6.2 (-0.6, +12.3) | +0.2 | 53% | 4.2 | -0.019 (-0.051, +0.012) | 0.07 |
| F75 | 1,023 | 178 17% (15%-20%) | 92% | 19 | 46 | 22 | 26% | -5.6 (-13.4, +3.7) | +4.5 (-2.5, +12.2) | -1.1 | 26% | 4.5 | -0.011 (-0.029, +0.007) | 0.06 |

#### (b) only decisions whose direction proved right: an oracle, an upper bound, not tradable alone, in sample

| place | decisions | filled (95 % CI) | right moves missed | MAE bp | MFE bp | stop bp | first target before the stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | win | fees bp | weekly B (95 % CI) | max DD B (one at a time) |
|---|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|
| TODAY | 1,058 | 843 80% (77%-82%) | 20% | 10 | 62 | 36 | 91% | +17.4 (+14.0, +20.7) | — | +25.9 | 89% | 8.4 | +0.042 (+0.030, +0.055) | 0.01 |
| TODAY-NG | 1,058 | 1,000 95% (93%-96%) | 5% | 10 | 63 | 35 | 90% | +17.7 (+14.6, +20.9) | +0.3 (-1.1, +1.7) | +26.2 | 88% | 8.5 | +0.054 (+0.036, +0.071) | 0.01 |
| MARKET | 1,058 | 296 28% (25%-31%) | 72% | 10 | 59 | 36 | 88% | +16.3 (+12.1, +21.1) | -1.1 (-5.1, +3.1) | +24.7 | 85% | 8.4 | +0.028 (+0.019, +0.038) | 0.01 |
| WALL | 1,058 | 158 15% (13%-17%) | 85% | 10 | 76 | 30 | 89% | +28.3 (+22.6, +34.7) | +10.9 (+5.4, +15.7) | +31.6 | 89% | 3.3 | +0.028 (+0.017, +0.038) | 0.01 |
| EDGE ⚠ | 1,058 | 18 2% (1%-3%) | 98% | 9 | 95 | 17 | 50% | +19.2 (-5.2, +43.2) | +1.8 (-23.4, +25.9) | +23.0 | 50% | 3.8 | +0.002 (-0.002, +0.005) | 0.01 |
| PROFILE | 1,058 | 89 8% (7%-10%) | 92% | 10 | 61 | 35 | 94% | +24.3 (+18.6, +29.9) | +6.9 (+1.6, +11.5) | +27.9 | 93% | 3.5 | +0.016 (+0.008, +0.023) | 0.00 |
| AVERAGE | 1,058 | 166 16% (14%-18%) | 84% | 9 | 78 | 33 | 95% | +31.3 (+24.1, +39.2) | +13.9 (+8.3, +19.7) | +34.6 | 94% | 3.3 | +0.025 (+0.016, +0.034) | 0.00 |
| SWEEP ⚠ | 1,058 | 23 2% (1%-3%) | 98% | 11 | 60 | 19 | 61% | +8.9 (-6.3, +27.2) | -8.6 (-25.1, +8.2) | +17.7 | 61% | 8.9 | +0.002 (-0.001, +0.004) | 0.01 |
| TURN | 1,058 | 334 32% (29%-34%) | 68% | 9 | 67 | 34 | 92% | +20.1 (+15.4, +26.3) | +2.6 (-0.2, +6.1) | +28.4 | 91% | 8.4 | +0.029 (+0.021, +0.037) | 0.01 |
| F25 | 1,058 | 213 20% (18%-23%) | 80% | 10 | 73 | 38 | 97% | +27.6 (+22.5, +32.7) | +10.2 (+5.8, +14.1) | +30.9 | 93% | 3.3 | +0.031 (+0.018, +0.045) | 0.01 |
| F75 | 1,058 | 60 6% (4%-7%) | 94% | 10 | 106 | 25 | 83% | +32.8 (+21.1, +45.5) | +15.3 (+4.7, +27.9) | +36.1 | 83% | 3.3 | +0.015 (+0.006, +0.023) | 0.01 |

#### (b) only decisions whose direction proved right: an oracle, an upper bound, not tradable alone, out of sample

| place | decisions | filled (95 % CI) | right moves missed | MAE bp | MFE bp | stop bp | first target before the stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | win | fees bp | weekly B (95 % CI) | max DD B (one at a time) |
|---|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|
| TODAY | 438 | 297 68% (63%-72%) | 32% | 15 | 74 | 41 | 79% | +15.1 (+6.8, +25.9) | — | +23.8 | 78% | 8.7 | +0.068 (+0.048, +0.088) | 0.01 |
| TODAY-NG | 438 | 406 93% (90%-95%) | 7% | 14 | 81 | 42 | 81% | +19.4 (+10.7, +29.9) | +4.2 (+1.2, +7.4) | +28.0 | 80% | 8.6 | +0.081 (+0.065, +0.098) | 0.01 |
| MARKET | 438 | 123 28% (24%-32%) | 72% | 15 | 68 | 42 | 76% | +9.1 (+1.0, +20.4) | -6.0 (-12.5, -0.6) | +17.9 | 75% | 8.8 | +0.015 (+0.004, +0.026) | 0.02 |
| WALL | 438 | 69 16% (13%-19%) | 84% | 10 | 83 | 28 | 83% | +27.9 (+12.9, +49.9) | +12.8 (-0.6, +29.3) | +31.6 | 83% | 3.7 | +0.043 (+0.041, +0.044) | 0.00 |
| EDGE ⚠ | 438 | 18 4% (3%-6%) | 96% | 9 | 103 | 15 | 50% | +31.8 (-2.0, +84.5) | +16.7 (-17.0, +68.6) | +35.8 | 50% | 4.1 | +0.019 (-0.003, +0.042) | 0.01 |
| PROFILE | 438 | 37 8% (6%-11%) | 92% | 11 | 70 | 35 | 86% | +20.8 (+12.2, +36.9) | +5.7 (-5.7, +20.2) | +24.4 | 86% | 3.5 | +0.023 (+0.013, +0.033) | 0.00 |
| AVERAGE | 438 | 68 16% (12%-19%) | 84% | 15 | 90 | 38 | 87% | +28.1 (+11.5, +53.2) | +13.0 (-0.1, +33.8) | +31.6 | 85% | 3.5 | +0.039 (+0.014, +0.064) | 0.01 |
| SWEEP ⚠ | 438 | 14 3% (2%-5%) | 97% | 16 | 109 | 27 | 50% | +39.1 (-5.5, +97.9) | +24.0 (-21.8, +78.5) | +48.0 | 50% | 8.9 | +0.018 (-0.008, +0.044) | 0.01 |
| TURN | 438 | 91 21% (17%-25%) | 79% | 13 | 70 | 38 | 84% | +17.5 (+5.7, +33.8) | +2.4 (-6.7, +13.4) | +26.2 | 81% | 8.7 | +0.023 (+0.002, +0.044) | 0.03 |
| F25 | 438 | 95 22% (18%-26%) | 78% | 10 | 73 | 37 | 92% | +25.0 (+16.2, +35.2) | +9.8 (-1.0, +18.1) | +28.4 | 89% | 3.5 | +0.051 (+0.026, +0.076) | 0.01 |
| F75 | 438 | 33 8% (5%-10%) | 92% | 11 | 107 | 22 | 67% | +36.8 (+13.3, +75.1) | +21.7 (+1.2, +54.6) | +40.5 | 67% | 3.7 | +0.040 (+0.032, +0.049) | 0.01 |

#### Verdicts (out of sample, every decision, against TODAY)

| place | verdict |
|---|---|
| TODAY-NG | ITERATE: a better point estimate out of sample, the interval includes 0 |
| MARKET | REJECT: no better than today's entry out of sample |
| WALL | ITERATE: a better point estimate out of sample, the interval includes 0 |
| EDGE | ITERATE: a better point estimate out of sample, the interval includes 0 |
| PROFILE | ITERATE: a better point estimate out of sample, the interval includes 0 |
| AVERAGE | ITERATE: a better point estimate out of sample, the interval includes 0 |
| SWEEP | ITERATE: a better point estimate out of sample, the interval includes 0 |
| TURN | REJECT: no better than today's entry out of sample |
| F25 | ITERATE: a better point estimate out of sample, the interval includes 0 |
| F75 | ITERATE: a better point estimate out of sample, the interval includes 0 |

#### Splits, every decision, in sample

| Wall side (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| call | 3081 / -6.8 | 3503 / -6.6 | 1196 / -8.2 | 707 / -1.1 | 127 / -5.9 | 495 / -5.3 | 836 / -1.9 | 58 / -9.4 | 1438 / -6.4 | 796 / -0.7 | 323 / -4.3 |
| none | 84 / -8.0 | 93 / -9.3 | 53 / -11.9 | 12⚠ / -7.5 | 4⚠ / -19.8 | 3⚠ / -9.1 | 18⚠ / -17.0 | 10⚠ / -21.2 | 31 / -18.8 | 5⚠ / -1.7 | 9⚠ / -16.2 |
| put | 754 / -9.0 | 850 / -9.8 | 315 / -9.6 | 136 / -9.1 | 28⚠ / -14.4 | 50 / -6.0 | 193 / -5.6 | 20⚠ / -14.1 | 355 / -10.1 | 178 / -6.5 | 51 / -11.9 |

| Gamma regime (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| negative | 1561 / -4.9 | 1799 / -4.4 | 588 / -6.7 | 340 / +1.4 | 65 / -2.5 | 227 / -0.0 | 416 / +2.4 | 37 / -5.9 | 699 / -3.6 | 437 / +4.0 | 174 / -1.1 |
| positive | 2358 / -8.8 | 2647 / -9.2 | 976 / -9.8 | 515 / -5.1 | 94 / -11.4 | 321 / -9.1 | 631 / -6.3 | 51 / -16.1 | 1125 / -9.6 | 542 / -6.4 | 209 / -9.3 |

| Session (UTC) (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Asia 00-08 | 1056 / -11.7 | 1217 / -10.5 | 416 / -12.2 | 205 / -0.1 | 42 / +3.7 | 190 / -7.2 | 297 / -5.4 | 31 / -6.7 | 465 / -10.4 | 277 / -1.3 | 100 / -0.6 |
| Europe 08-13 | 670 / -8.2 | 738 / -8.5 | 243 / -8.9 | 138 / -3.7 | 18⚠ / -9.4 | 104 / -7.4 | 161 / -1.6 | 12⚠ / -10.9 | 311 / -9.1 | 135 / -3.9 | 46 / -8.2 |
| US 13-24 | 2193 / -4.8 | 2491 / -5.3 | 905 / -6.9 | 512 / -3.1 | 99 / -12.3 | 254 / -3.1 | 589 / -1.9 | 45 / -15.5 | 1048 / -5.4 | 567 / -1.5 | 237 / -7.2 |

| The rule that fired (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| close inside | 2712 / -6.4 | 3003 / -6.4 | 1021 / -7.9 | 749 / -1.8 | 117 / -5.1 | 411 / -3.8 | 799 / -1.1 | 45 / -6.4 | 1556 / -5.9 | 759 / -1.9 | 303 / -4.0 |
| continuation pullback | 268 / -13.8 | 313 / -14.5 | 133 / -15.2 | 27⚠ / -13.2 | 27⚠ / -17.4 | 23⚠ / -17.6 | 72 / -15.4 | 42 / -18.0 | 136 / -19.1 | 12⚠ / -11.9 | 46 / -15.5 |
| rejection | 939 / -7.8 | 1130 / -7.5 | 410 / -8.3 | 79 / -5.9 | 15⚠ / -10.9 | 114 / -8.3 | 176 / -5.5 | 1⚠ / +6.6 | 132 / -11.8 | 208 / -0.7 | 34 / -6.2 |

| Flow gate at the decision (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| go | 1344 / -8.2 | 1381 / -8.3 | 1448 / -8.6 | 227 / -2.2 | 36 / -9.7 | 165 / -5.2 | 310 / -3.8 | 18⚠ / -15.6 | 582 / -9.0 | 264 / -2.2 | 95 / -7.6 |
| no-go | 2459 / -6.6 | 2949 / -6.7 | 0 | 605 / -2.5 | 123 / -7.2 | 376 / -5.4 | 708 / -2.4 | 70 / -10.8 | 1168 / -6.3 | 703 / -1.5 | 287 / -4.9 |
| not recorded (spot) | 116 / -9.3 | 116 / -9.3 | 116 / -9.3 | 23⚠ / -5.0 | 0 | 7⚠ / -6.0 | 29⚠ / -3.9 | 0 | 74 / -8.9 | 12⚠ / -8.3 | 1⚠ / +11.4 |

| T&T at the fill's 30 s bar (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| missing | 115 / -9.4 | 115 / -9.4 | 116 / -9.3 | 23⚠ / -5.0 | 0 | 7⚠ / -6.0 | 29⚠ / -3.9 | 0 | 74 / -8.9 | 12⚠ / -8.3 | 1⚠ / +11.4 |
| ours ahead | 1580 / -6.3 | 2202 / -7.0 | 1333 / -8.7 | 323 / -2.0 | 53 / -3.3 | 202 / -7.3 | 404 / +0.5 | 37 / -13.6 | 716 / -6.8 | 370 / -1.8 | 138 / -2.7 |
| theirs ahead | 2224 / -7.8 | 2129 / -7.4 | 115 / -7.2 | 509 / -2.7 | 106 / -10.0 | 339 / -4.2 | 614 / -5.0 | 51 / -10.5 | 1034 / -7.5 | 597 / -1.7 | 244 / -7.3 |

#### Splits, every decision, out of sample

| Wall side (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| call | 563 / -7.4 | 796 / -7.2 | 209 / -9.7 | 243 / -2.8 | 89 / +1.3 | 93 / +1.4 | 173 / -4.6 | 33 / +10.3 | 197 / -8.3 | 232 / -2.0 | 148 / -2.5 |
| none | 5⚠ / -37.1 | 8⚠ / -42.2 | 1⚠ / -42.5 | 2⚠ / -30.4 | 0 | 0 | 1⚠ / -31.0 | 0 | 1⚠ / -51.9 | 4⚠ / -35.1 | 2⚠ / -25.4 |
| put | 110 / -23.0 | 159 / -17.8 | 57 / -21.8 | 46 / -15.7 | 17⚠ / -17.1 | 23⚠ / -14.0 | 33 / -15.5 | 9⚠ / -29.5 | 50 / -20.7 | 58 / -9.6 | 28⚠ / -20.7 |

| Gamma regime (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| negative | 261 / +0.7 | 377 / -0.5 | 102 / -7.1 | 110 / +4.8 | 30 / +14.2 | 39 / +9.1 | 94 / +0.1 | 10⚠ / +7.5 | 86 / +0.8 | 101 / +2.3 | 57 / +4.0 |
| positive | 417 / -16.9 | 586 / -14.9 | 165 / -15.6 | 181 / -11.0 | 76 / -7.9 | 77 / -7.0 | 113 / -11.9 | 32 / +0.0 | 162 / -17.2 | 193 / -7.2 | 121 / -10.1 |

| Session (UTC) (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Asia 00-08 | 187 / -20.2 | 248 / -18.6 | 81 / -19.5 | 79 / -8.9 | 29⚠ / -2.5 | 24⚠ / -12.5 | 58 / -16.5 | 10⚠ / +5.6 | 69 / -16.0 | 80 / -12.2 | 49 / -11.0 |
| Europe 08-13 | 96 / -0.7 | 141 / +3.5 | 42 / -8.7 | 55 / +16.0 | 16⚠ / +5.4 | 28⚠ / +8.9 | 26⚠ / +13.1 | 7⚠ / -16.1 | 44 / +7.2 | 43 / +3.3 | 34 / +10.7 |
| US 13-24 | 395 / -7.6 | 574 / -8.4 | 144 / -9.4 | 157 / -10.4 | 61 / -3.1 | 64 / -2.2 | 123 / -5.9 | 25⚠ / +5.3 | 135 / -14.3 | 171 / -1.9 | 95 / -8.6 |

| The rule that fired (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| close inside | 388 / -10.5 | 528 / -10.5 | 122 / -9.4 | 237 / -6.3 | 82 / -2.3 | 88 / -0.7 | 141 / -4.7 | 26⚠ / -0.0 | 201 / -9.5 | 171 / -5.0 | 145 / -7.9 |
| continuation pullback | 30 / -11.6 | 38 / -7.5 | 11⚠ / -25.6 | 3⚠ / -32.3 | 8⚠ / -25.0 | 2⚠ / -49.2 | 5⚠ / -23.7 | 11⚠ / -4.9 | 9⚠ / -5.2 | 8⚠ / -26.2 | 7⚠ / -17.5 |
| rejection | 260 / -9.4 | 397 / -7.8 | 134 / -14.0 | 51 / +2.7 | 16⚠ / +13.4 | 26⚠ / -1.2 | 61 / -9.2 | 5⚠ / +26.0 | 38 / -20.0 | 115 / -0.7 | 26⚠ / +10.7 |

| Flow gate at the decision (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| go | 238 / -11.8 | 250 / -12.4 | 267 / -12.4 | 64 / -4.9 | 22⚠ / +4.4 | 22⚠ / -7.8 | 56 / -6.6 | 10⚠ / +5.6 | 73 / -12.3 | 72 / -6.5 | 36 / -4.9 |
| no-go | 440 / -9.2 | 713 / -8.2 | 0 | 227 / -5.0 | 84 / -3.2 | 94 / -0.2 | 151 / -6.4 | 32 / +0.6 | 175 / -10.4 | 222 / -3.1 | 142 / -5.8 |

| T&T at the fill's 30 s bar (trades / net bp) | TODAY | TODAY-NG | MARKET | WALL | EDGE | PROFILE | AVERAGE | SWEEP | TURN | F25 | F75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ours ahead | 306 / -14.3 | 485 / -8.1 | 261 / -13.5 | 106 / -0.4 | 50 / +3.8 | 44 / +1.4 | 89 / -5.3 | 18⚠ / -9.4 | 109 / -14.3 | 135 / -4.1 | 84 / +2.5 |
| theirs ahead | 372 / -6.7 | 478 / -10.4 | 6⚠ / +35.8 | 185 / -7.6 | 56 / -6.5 | 72 / -3.5 | 118 / -7.4 | 24⚠ / +10.2 | 139 / -8.3 | 159 / -3.7 | 94 / -12.8 |

#### Why a place did not fill (every decision, the whole period)

| place | not filled: why (every decision) |
|---|---|
| TODAY | gate no-go 733; not reached 357 |
| TODAY-NG | not reached 278 |
| MARKET | gate no-go 3,856 |
| WALL | not reached 2,987; not placed: at or beyond the stop 846; not placed: the close is already past it 708 |
| EDGE | not reached 2,842; not placed: at or beyond the stop 2,388; not placed: the close is already past it 192 |
| PROFILE | not placed: no level inside the range on the near side 3,117; not reached 1,554; not placed: at or beyond the stop 351; not placed: the close is already past it 1 |
| AVERAGE | not placed: no level inside the range on the near side 2,404; not reached 1,874; not placed: at or beyond the stop 144; not placed: the close is already past it 11 |
| SWEEP | no signal in the decision's lifetime 5,426; gate no-go 111; not reached 20 |
| TURN | no signal in the decision's lifetime 1,990; gate no-go 1,362; not reached 263 |
| F25 | not placed: the close is already past it 2,237; not reached 1,883; not placed: at or beyond the stop 294 |
| F75 | not reached 3,219; not placed: at or beyond the stop 1,579; not placed: the close is already past it 328 |

#### Live

**Live (testnet, the bot's journal, 2026-12-20 → 2026-12-28): 75 closed trades.** Today's entry only, so this says where today's entry fills, not what another place would have done. Net bp of the filled notional, all slices.

| first slice's depth into the range | trades | mean net bp | median stop bp | win |
|---|---:|---:|---:|---:|
| beyond the entry border (the edge's half-width) | 28 ⚠ | -14.1 | 43 | 39% |
| 0-25 % (F25 at 25 %) | 19 ⚠ | -6.3 | 47 | 26% |
| 25-50 % (WALL at 50 %) | 19 ⚠ | -0.2 | 42 | 32% |
| 50-75 % (F75 at 75 %) | 6 ⚠ | +5.4 | 16 | 33% |
| 75-100 % (EDGE at 100 %) | 0 | | | |
| past the near edge | 3 ⚠ | +19.2 | 3 | 33% |

Median depth 8% of the width; mean net -5.7 bp a trade; median stop 42 bp. ⚠: under 30 trades.

Capture and simulation: 4 min.
<!-- entry-places:2026-10-07:2026-12-19:end -->
