# The flow state as the gate and the exit (#341)

The owner, 2026-12-27, after the DCA order went (PRD v3.40) and the flow gate became the only thing confirming each slice:

> "the flow study is more important than ever to confirm the trade … absorption, aggression, strength turning … crucial for success, as stops matter less when the data flow is in sync."

**Hypothesis.** Two changes beat today's live rules net of fees:

- gate each slice on the shadow flow state (`trading/flow_state.py`, #325/#331) reading "for";
- close the whole trade on a confirmed "against", and hold through spikes.

**Verdict: REJECT** G, X and GX as specified, with today's flow-state thresholds. In every sample, in and out, each one is worse than the baseline L12. The flow state needs calibrating first (E5 M3, against the owner's labels once there are some). Only then is it worth testing again as a gate or an exit. The results do *support* PRD v3.41's gate ratio of 1.2 over 1.0 in sample: less money lost and a smaller drawdown. Out of sample the order flips, so this is not proof.

## What was replayed

The research replay (`research/playbook_replay.py`) runs the live rules of PRD v3.40–3.41: `--single --pullback-live`, `dca="both"`, which is the no-DCA rule with the pullback slices live. C3–C5 are out of the way. The new module `research/flow_state_gate.py` (`adl-research flow-state-gate`) changes only the gate and the exit:

| Variant | The gate | The exit |
|---|---|---|
| L | the live flow gate, `gate_min_ratio` 1.0 | the bot's |
| **L12** (the baseline) | the gate at 1.2 (PRD v3.41) | the bot's |
| G | go only while the trade side's confirmed flow state is "for". This replaces the gate everywhere it is read: the build's slices, the pullback slices and the re-entries. No reading means no-go | the bot's |
| X | as L12 | as L12, plus: a confirmed "against" that is not a spike, at any second of a 30 s bar with a slice open, closes every open slice at that bar's close less a tick (taker) and ends the trade |
| GX | as G | as X |
| G, X, GX (tape only) | the same, with the DOM left out of the flow state | the same, with the DOM left out of the flow state |

These eight are every variant that was tried. No threshold of the flow state was tuned: it runs with its #325 defaults. Tuning the thresholds on 8 days would only fit noise.

**Data.** The data is a read-only copy of the live recorder's `data/`, taken 26/12 10:39 BRT. It holds:

- its 30 s candles;
- its per-minute walls rows, counted fresh for 5 minutes. These are the walls the bot read, not walls rebuilt from option chains;
- its per-second flow rows with the DOM. These feed the same `FlowStateTracker` the bot's shadow runs, once over the whole window. The result is a per-second "tape" of each direction's confirmed state.

The research store's 30 s bars warm up the indicators for the 3 days before. The DVOL for B is Deribit's public 1 h history.

- **Window:** 18/12 08:00 BRT → 26/12 10:39 BRT (18/12 11:00 → 26/12 13:39 UTC). That is about 8.1 days. The recorder starts on 18/12 at 07:52 BRT.
- **Out of sample:** the trades whose first fill is on 24/12 UTC or later, held out (2.6 days, the Christmas holiday, half-size slices).
- **The owner's flow labels (#326):** there are none yet. All 124 trades from 18/12 to 27/12 were checked through the monitor's read-only `GET /api/flow-labels`, and none has a label. So the flow state's agreement with the owner cannot be measured yet.
- **27/12 is not in the replay:** the copy was taken before it, and agents do not copy container volumes. The two live trades are handled separately below.

**The sample is small.** About 100 trades in 8 days, of one market regime (a 2026 bear market around Christmas). Out of sample there are 26–71 trades a variant over 2.6 holiday days. Differences of a few bp are noise. Only the large, consistent ones are read here.

## Results (backtest, run 2026-12-27)

Net of fees (taker 0.05 %, resting exits 0 %). "Max DD (B)" is the deepest fall of the cumulative P&L, counting each trade as a share of its day's B. Sessions are by the entry's UTC hour.

### All

| Variant | Trades | Slices/trade | At 5 slices | bp/trade (net) | Net BTC | Win | Payoff | Max DD (B) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L | 110 | 4.13 | 65% | -6.4 | -0.07703 | 51% | 0.70 | 0.066 |
| L12 | 103 | 2.86 | 28% | -8.0 | -0.04452 | 50% | 0.67 | 0.048 |
| G | 106 | 2.57 | 20% | -14.1 | -0.08468 | 44% | 0.62 | 0.064 |
| X | 266 | 2.39 | 16% | -11.9 | -0.16671 | 21% | 0.90 | 0.106 |
| GX | 281 | 1.74 | 5% | -13.1 | -0.13479 | 20% | 0.91 | 0.087 |
| G (tape only) | 100 | 2.29 | 14% | -13.4 | -0.06621 | 44% | 0.67 | 0.059 |
| X (tape only) | 242 | 2.43 | 18% | -11.8 | -0.15312 | 25% | 0.83 | 0.097 |
| GX (tape only) | 231 | 1.80 | 6% | -13.1 | -0.12261 | 24% | 0.85 | 0.079 |

### In sample

| Variant | Trades | Slices/trade | At 5 slices | bp/trade (net) | Net BTC | Win | Payoff | Max DD (B) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L | 84 | 4.07 | 64% | -10.6 | -0.08749 | 46% | 0.69 | 0.066 |
| L12 | 74 | 2.91 | 32% | -12.5 | -0.04922 | 45% | 0.68 | 0.048 |
| G | 77 | 2.47 | 19% | -15.9 | -0.07952 | 42% | 0.64 | 0.064 |
| X | 201 | 2.44 | 17% | -12.0 | -0.14058 | 21% | 0.94 | 0.089 |
| GX | 210 | 1.73 | 6% | -13.7 | -0.12075 | 20% | 0.83 | 0.075 |
| G (tape only) | 73 | 2.26 | 14% | -18.3 | -0.07089 | 38% | 0.68 | 0.059 |
| X (tape only) | 184 | 2.46 | 19% | -12.6 | -0.13549 | 24% | 0.85 | 0.086 |
| GX (tape only) | 172 | 1.78 | 7% | -14.9 | -0.11341 | 23% | 0.74 | 0.071 |

### Out of sample

| Variant | Trades | Slices/trade | At 5 slices | bp/trade (net) | Net BTC | Win | Payoff | Max DD (B) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L | 26 | 4.31 | 65% | +7.2 | +0.01046 | 65% | 0.80 | 0.008 |
| L12 | 29 | 2.76 | 17% | +3.4 | +0.00471 | 62% | 0.76 | 0.006 |
| G | 29 | 2.83 | 21% | -9.3 | -0.00516 | 52% | 0.57 | 0.011 |
| X | 65 | 2.22 | 11% | -11.5 | -0.02613 | 18% | 0.66 | 0.017 |
| GX | 71 | 1.76 | 3% | -11.2 | -0.01404 | 17% | 1.19 | 0.011 |
| G (tape only) | 27 | 2.37 | 15% | -0.4 | +0.00468 | 59% | 0.67 | 0.007 |
| X (tape only) | 58 | 2.36 | 16% | -9.1 | -0.01763 | 28% | 0.79 | 0.011 |
| GX (tape only) | 59 | 1.86 | 3% | -8.0 | -0.00920 | 27% | 1.20 | 0.008 |

### By session (all days; UTC hours, the entry's)

| Variant (n / bp per trade / net BTC) | Asia 00-08 | Europe 08-13 | US 13-21 | late US 21-24 |
|---|---|---|---|---|
| L | 27 / -0.3 / -0.00886 | 15 / -5.5 / +0.00108 | 45 / -4.8 / -0.02943 | 23 / -17.2 / -0.03981 |
| L12 | 35 / -6.7 / -0.01862 | 12 / -0.2 / +0.00490 | 33 / -9.7 / +0.00039 | 23 / -11.7 / -0.03118 |
| G | 31 / -7.2 / -0.01410 | 13 / -6.4 / +0.00112 | 42 / -13.2 / -0.03248 | 20 / -31.8 / -0.03922 |
| X | 105 / -12.9 / -0.06106 | 36 / -8.3 / -0.00980 | 78 / -13.0 / -0.05988 | 47 / -10.5 / -0.03597 |
| GX | 113 / -11.3 / -0.04358 | 33 / -9.2 / -0.01109 | 100 / -15.7 / -0.05870 | 35 / -14.9 / -0.02142 |
| G (tape only) | 30 / -9.7 / -0.02259 | 13 / -6.2 / -0.00012 | 39 / -11.7 / -0.01705 | 18 / -28.6 / -0.02646 |
| X (tape only) | 92 / -12.6 / -0.04993 | 29 / -7.8 / -0.00567 | 77 / -13.1 / -0.06032 | 44 / -10.4 / -0.03720 |
| GX (tape only) | 87 / -11.1 / -0.04147 | 29 / -8.4 / -0.01347 | 85 / -15.2 / -0.04564 | 30 / -18.0 / -0.02203 |

### X: the exits on a confirmed "against"

- X: 214 trades closed by it (37 with a net gain); lag from the reading to the 30 s close: -0.3 bp in the trade favour
- GX: 236 trades closed by it (39 with a net gain); lag from the reading to the 30 s close: -0.5 bp in the trade favour
- X (tape only): 175 trades closed by it (35 with a net gain); lag from the reading to the 30 s close: -0.2 bp in the trade favour
- GX (tape only): 184 trades closed by it (37 with a net gain); lag from the reading to the 30 s close: -0.2 bp in the trade favour

### The flow state's seconds (share of the seconds with a reading)

| Tape | Direction | for | neutral | turning | against | missing |
|---|---|---:|---:|---:|---:|---:|
| dom | buy | 9.8% | 64.7% | 23.6% | 1.9% | 1.3% |
| dom | sell | 9.7% | 64.6% | 23.7% | 2.0% | 1.3% |
| tape | buy | 8.1% | 69.6% | 20.9% | 1.4% | 1.3% |
| tape | sell | 7.9% | 69.6% | 20.9% | 1.6% | 1.3% |


## Reading the results

- **G is worse than L12 in both samples** (−15.9 vs −12.5 bp in sample, −9.3 vs +3.4 out of sample). It enters a similar number of trades (106 vs 103) with fewer slices (2.57 vs 2.86). The wins fall from 50 % to 44 %, and the payoff from 0.67 to 0.62.

  A confirmed "for" is rare: about 10 % of seconds. It also usually comes *after* the price has moved our way, because it reads aggression × the price's response. So G enters later, and it enters into moves that are then more likely to revert. Being "in sync" with the flow at the moment of entry did not select better slices.
- **X destroys the edge.** It closes 214 of the 266 trades it makes (37 of them with a gain). Wins fall to 21 %, and it loses the most of any variant (−0.167 BTC, against −0.045 BTC for L12).

  Each early close frees the slot for a new decision, so X trades 2.6× as often and pays the round-trip fees each time. A confirmed "against" lasts only about 2 % of seconds, but it comes up in most 5-minute trades. Most of those readings are noise that the bot's structural stop would have sat through.

  The exit's lag (acting at the 30 s close, not at the second of the reading) cost only 0.3 bp on average. The loss is the rule itself, not the replay's timing.
- **GX** is a little better than X and still far below L12.
- **The DOM changes little.** The tape-only states are a little less often "for" or "against" (8 % and 1.5 %, against 10 % and 2 % with the DOM). Their results move by a few bp in both directions, which is inside the noise. On these days the DOM parts (absorption at the touch, liquidity pulled or added) do not rescue the rule.
- **L vs L12:** in sample, 1.2 loses less money (−0.049 vs −0.087 BTC) with a smaller drawdown (0.048 vs 0.066 B), even though bp per trade is a little lower (−12.5 vs −10.6). It does this by cutting the trades built to 5 slices from 64 % to 32 %. Out of sample (holiday days, small slices) L does better (+7.2 vs +3.4 bp). With 26–29 trades that difference is noise.
- **By session**, no variant fixes the weak sessions. The late US session (21–24 UTC, 18–21 BRT) is the worst for every rule, and for G above all (−31.8 bp).

## The live trades of 27/12 (5994517, 5994544)

For each trade the inputs are:

- its journaled fills, from the monitor's read-only trade review;
- the flow state read on Deribit's public trades for its window (1 s, **no DOM**). The copy has no flow rows for 27/12.

Each variant keeps or drops the live fills. The path after a dropped slice is taken as the live one, so these are approximations. Times are BRT.

**Trade 5994517** (short): exit 49,505.0 at 04:12:43 BRT; first confirmed "against" after the first fill: none

| Slice | Fill (BRT) | Price | Gate ours/theirs (1 s rows) | Flow state then |
|---|---|---:|---:|---|
| E1 | 04:06:32 | 49,392.0 | 1.06 | neutral |
| E2 | 04:07:49 | 49,402.5 | 1.28 | neutral |
| E3 | 04:11:18 | 49,404.0 | 1.01 | neutral |
| E4 | 04:11:32 | 49,405.5 | 1.05 | neutral |

| Variant | Slices kept | Net BTC |
|---|---:|---:|
| L | 4 | -0.00196 |
| L12 | 1 | -0.00048 |
| G | 0 | +0.00000 |
| X | 1 | -0.00048 |
| GX | 0 | +0.00000 |

**Trade 5994544** (short): exit 49,872.5 at 06:25:38 BRT; first confirmed "against" after the first fill: 06:22:36 BRT at 49,833.5

| Slice | Fill (BRT) | Price | Gate ours/theirs (1 s rows) | Flow state then |
|---|---|---:|---:|---|
| E1 | 06:21:02 | 49,802.0 | 0.87 | neutral |
| E2 | 06:21:35 | 49,804.0 | 1.04 | neutral |
| E3 | 06:22:33 | 49,820.0 | 0.96 | neutral |
| E4 | 06:23:39 | 49,836.5 | 0.92 | neutral |
| E5 | 06:24:01 | 49,841.5 | 1.11 | neutral |

| Variant | Slices kept | Net BTC |
|---|---:|---:|
| L | 5 | -0.00159 |
| L12 | 0 | +0.00000 |
| G | 0 | +0.00000 |
| X | 0 | +0.00000 |
| GX | 0 | +0.00000 |


- **5994517** (the 0.2 % tie of #325): the flow state never read "for" at a fill, so G keeps none, and no "against" was confirmed before the stop, so X does nothing beyond L12. The 1.2 gate (rebuilt) keeps only E2. Here G would have saved the whole loss (−0.00196 BTC).
- **5994544** (sellers absorbed while the price rose): the state read "neutral" at all five fills, so G keeps none. It turned "against" at 06:22:36 BRT, 3 s after E3. X closes the trade there at 49,833.5 instead of the stop at 49,872.5. On these two trades G and X look right.
- **Caveat on the gate column:** the 1 s gate rebuilt from the public trades reads under 1.0 at E1, E3 and E4 of 5994544. Yet the live gate passed at 1.0 at all five fills. The rebuild does not match the bot's own gate rows (other prints, a different window edge). So the L12 column here is unreliable: 1.2 may not have dropped those fills live.
- Two trades picked *because they lost* cannot outweigh about 100 replayed trades. Over the replay, the same two rules lose more than the baseline. On a loser they look right; on the whole sample they cost money.

## Limits

- The replay is not the bot. It reads the gate and the state at 30 s closes only, while the bot reads every second. The forming-candle touch (PRD v3.37 `intra_candle`) is not replayed, because it needs 1 s bars the copy does not have as bars. Walls stale for more than 5 minutes block entries, as C10 would. On 26/12 the walls recorder has gaps (218 rows to 10:39 BRT).
- X closes at the 30 s close less a tick, not at the second of the reading. The measured cost of this is −0.3 bp a trade.
- The flow state's thresholds are #325's first guesses. A calibrated state might behave differently. That is the ITERATE path for E5 M3, not a reason to adopt these rules.
- About 8 days, one regime, holidays in the out-of-sample part. Nothing here is significant at the scale of a few bp.

## What next

1. Keep L12 (PRD v3.41) as the live rule. Nothing here supports replacing the gate with the flow state, or adding the "against" exit.
2. Collect the owner's flow labels (#326) on live trades. Then calibrate the flow state's thresholds against them (E5 M3), with this replay as the check.
3. If tried again, an "against" exit needs a stronger condition than one confirmed reading: for example, held for N seconds, or with the price beyond the last 30 s extreme. It also needs a re-entry cool-down, so a close does not open a fresh trade at once. Any such variant is a new study, held out on days after 27/12.

## Reproduce

```sh
# a read-only copy of the recorder's data/ (the owner's or the PM's step; agents do not copy volumes)
adl-research --root /tmp/dvol dvol --days 30          # Deribit's public DVOL, for B
adl-research flow-state-gate --data-root <copy of data/> --dvol-root /tmp/dvol \
    --cache /tmp/flow-tapes --report-json docs/research/flow-state-gate-exit.json \
    --trade 5994517 --trade 5994544 --trade-date 2026-12-27   # the monitor's review, public trades
```

The figures are in `docs/research/flow-state-gate-exit.json`. The tests are in `tests/test_research_flow_state_gate.py`: hand-made bars, tapes, recorder files and a review, no network.
