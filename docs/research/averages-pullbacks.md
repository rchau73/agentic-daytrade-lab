# The averages as pullbacks (#262): the quick replay

PRD v3.30 E4 §5 and §7 (`docs/product/decisions/2026-12-23-averages-are-pullbacks-in-trend.md`):

- X1-X3 (EMA 9, SMA 20, VWAP) are exits only on the trade's favourable side of the 5-minute close;
  the others are skipped, journaled `on the trend side: a pullback, not an exit`;
- the guard: no resting exit is placed or moved on the wrong side of the market;
- the §7 re-entries: a trend-side pullback to EMA 9 (short RSI ≤ 35, long ≥ 65) or SMA 20
  (40-60), or a VWAP retest after a cross, re-enters one slice, before the first exit too, its
  stop one tick beyond the touch candle.

**How it was measured.** The #198 replay (`research/playbook_replay.py`) on the rebuilt walls,
repriced at each 5-minute close, twice in one process: the bot's rules
(`ReplayConfig.averages_pullbacks=True`, which calls `trading/exits.py`, `trading/reentry.py`
and the guard, the same code the bot runs) and the rules before them. C3-C5 are out of the way,
so this is the per-trade edge, not the account. bp and R are net of fees. In both runs a resting
exit placed on the wrong side of the market fills at once at the last close less a tick, as a
taker (what the exchange did on 2026-12-23); before this change the replay booked it at its limit,
as a maker, so earlier reports flattered the old rule slightly. The continuation's corrected RSI
table is in both runs.

**The sample (run 2026-12-23, evening).** The last two weeks of rebuilt walls on disk,
2026-12-06 → 2026-12-19, under `nice -n 19`, one process, started only with the load average
under 7 and watched to stop above 10 (a first attempt was stopped when the load reached 11.3; the
run that counted peaked at 6.9). The full history (2026-10-07 → 2026-12-19) runs at night with:

```sh
# from the repo's root, on this branch (or main once merged)
nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli --root research-data \
  playbook-replay --averages-pullbacks --first 2026-10-07 --last 2026-12-19 \
  --report docs/research/averages-pullbacks.md
```

**Reading the sample.** The two halves of the change pull in different directions.

- *The exits filter and the guard* cost nothing here and fix the bug. A third run, the same rules
  with the re-entries switched off (an ad-hoc run, not in the block below), gave 178 trades,
  −8.6 bp per trade, E[R] −0.28 (−0.42, −0.15), the same as the rules before. It skipped 837
  trend-side levels in 60 trades. The 11 taker exits of the old rules (exits resting on the wrong
  side, the 2026-12-23 bug) went to 0, and the guard kept 2 planned exits off the wrong side of
  the market.
- *The re-entries* cost money in these two weeks: 132 filled of 136 signals, in 46 trades; 106 of
  the 132 were stopped, and their own fills netted −6.4 bp each. With them the trade nets
  −11.7 bp (vs −8.6), E[R] −0.37 (vs −0.28; the confidence intervals overlap), the win rate falls
  from 37 % to 28 %, and the fee share rises from 58 % to 61 %. The run has fewer trades (153 vs
  180) because the re-entries keep trades open longer.

Two weeks are short. The full history is where
to judge the re-entries; until then the sample argues for the exits filter and the guard live,
and for the owner to decide whether the re-entries go live now or stay off
(`ReentrySettings.enabled`) until the full history is in.

<!-- averages-pullbacks:2026-12-06:2026-12-19:start -->
### The averages as pullbacks (#262), 2026-12-06 → 2026-12-19

The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the bot's rules of PRD v3.30 (X1-X3 only on the target side of the close, the guard, the §7 re-entries) and the rules before them. bp and R net of fees; fee share = Σ fees / Σ gross P&L of the trades that grossed a gain. Exits skipped: X1-X3 on the trend side, one per level per 5-minute close (the trades with one). Re-entries: filled / signalled. Taker exits: resting exits placed on the wrong side of the market, filled at once as takers.

| rules | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) | win | took an exit | exits skipped | guarded | re-entries | taker exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| with #262 (v3.30) | 153 | -11.7 | -2.5 | 9.3 | 61 % | -0.37 (-0.49, -0.24) | 28 % | 55 | 920 (53) | 2 | 132 / 136 | 0 |
| without it (v3.29) | 180 | -8.6 | +0.5 | 9.1 | 58 % | -0.28 (-0.41, -0.15) | 37 % | 71 | 0 (0) | 0 | 0 / 0 | 11 |

**The re-entries:** 132 filled of 136 signalled (3 refused by the constitution, 0 not filled by the next 5-minute close), in 46 trades; 106 of the 132 filled were stopped, and their own fills net -6.4 bp each on average.
<!-- averages-pullbacks:2026-12-06:2026-12-19:end -->

<!-- averages-pullbacks:2026-10-07:2026-12-19:start -->
### The averages as pullbacks (#262), 2026-10-07 → 2026-12-19

The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the bot's rules of PRD v3.30 (X1-X3 only on the target side of the close, the guard, the §7 re-entries) and the rules before them. bp and R net of fees; fee share = Σ fees / Σ gross P&L of the trades that grossed a gain. Exits skipped: X1-X3 on the trend side, one per level per 5-minute close (the trades with one). Re-entries: filled / signalled. Taker exits: resting exits placed on the wrong side of the market, filled at once as takers.

| rules | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) | win | took an exit | exits skipped | guarded | re-entries | taker exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| with #262 (v3.30) | 806 | -9.5 | -0.0 | 9.4 | 66 % | -0.38 (-0.43, -0.33) | 30 % | 307 | 3798 (256) | 6 | 578 / 622 | 0 |
| without it (v3.29) | 869 | -7.5 | +1.8 | 9.3 | 61 % | -0.30 (-0.36, -0.25) | 36 % | 351 | 0 (0) | 0 | 0 / 0 | 37 |

**The re-entries:** 578 filled of 622 signalled (36 refused by the constitution, 0 not filled by the next 5-minute close), in 236 trades; 451 of the 578 filled were stopped, and their own fills net -7.0 bp each on average.
<!-- averages-pullbacks:2026-10-07:2026-12-19:end -->

## PM notes on the full run (2026-12-23)

- **The rules live now** (the trend-side exit filter and the guard on, re-entries off, `ReentrySettings.enabled = False`): 864 trades, −7.4 bp a trade, E[R] −0.30 (−0.36, −0.24), win 36 %. Before (v3.29): 869 trades, −7.5 bp, E[R] −0.30. The filter and guard are neutral and remove the 37 taker exits. This was a one-off run with the re-entries forced off.
- **Why the re-entries lose** (578 filled, 115 won). These patterns come from each re-entry's context in the same replay:
  - **The slice has no near target.** With X1–X3 on the trend side no longer exits and #246 skipping X4 inside the range, X5 is often the only target left. 202 of the 451 stopped re-entries first went ≥ 1 R in their favour.
  - **Stops are small against the fees.** The median stop of a losing re-entry is 12.6 bp, and the entry is a taker. Stops under 10 bp won 13 %.
  - **Impulse candles read as touches.** In the worst cases the "touch" candle opened at the average and closed at its far extreme. The entry came at the end of the move, with the stop across a wide candle (59–77 bp).
  - **The VWAP resets at 00:00 UTC.** A "cross" and a "retest" right after the reset are artefacts: 19 of the 42 VWAP re-entries came within 2 h of 00:00 UTC, at −17.6 bp each.
  - **Re-entries continue after the trade reached X5,** and some are placed beyond the trade's X5, so their last exit is a loss (2026-12-08, trade 5989109).
  - **What does not separate winners from losers:** the trend definitions (EMA 9 vs SMA 20, all three averages on the trend side, EMA/SMA crosses in 12 candles) and the RSI.
- Next step: calibrate with the owner's real re-entries (tier 2, the owner's decision).

## Re-entries v3.31 (#267): the full replay

PRD v3.31 E4 §7 (`docs/product/decisions/2026-12-24-reentry-on-30s-with-a-time-stop.md`): the
5-minute close arms the re-entry, and only with a strong trend (for a short, close < EMA 9 <
SMA 20, close < VWAP, SMA 20 − EMA 9 ≥ the mean body of the last 5 candles); none after an exit
filled at X5, none beyond the trade's X5, and no VWAP cross or retest in 00:00–01:00 UTC. The entry
is a stop at each 30-second close after it, its stop one tick beyond that 30-second candle; the
time stop closes the slice at market at the 3rd 30-second close after the fill unless that close
is beyond the entry in the trade's favour.

**How it was measured.** The same #198 replay, three times in one process
(`ReplayConfig.reentries`: `"v3.31"`, `"v3.30"`, `"off"`), all with the trend-side exit filter and
the guard, C3–C5 out of the way. The v3.30 and no-re-entry rows reproduce the numbers above
(806 trades at −9.5 bp; 864 at −7.4 bp), so the three rows compare like with like. Run on
2026-12-24 from 01:07 to 01:10 BRT under `nice -n 19`, one process, one thread per library,
watched to stop above a load average of 10. Three earlier attempts were stopped by that watch
(the 1-minute load reached 14.6–24.5 while the machine was swapping); the run that counted peaked
at 8.6.

```sh
nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli --root research-data \
  playbook-replay --reentry-v331 --first 2026-10-07 --last 2026-12-19 \
  --report docs/research/averages-pullbacks.md
```

**Reading it.**

- *v3.31 cuts the damage, but the re-entries still lose.* The filters leave 92 signals out of
  v3.30's 622: the strong-trend test removes most of them. The trade nets −8.0 bp, against −9.5 bp
  with v3.30 and −7.4 bp with no re-entries (E[R] −0.32, −0.38, −0.30; the v3.31 and no-re-entry
  intervals overlap). The 87 filled re-entries net −12.2 bp each on their own fills and 2 % win:
  74 were stopped, 10 time-stopped, 3 ended at an exit.
- *The 30-second stop is smaller than the fees.* The median stop is 2.7 bp (quartiles 0.9, 2.7
  and 5.6 bp), and a taker entry and a taker stop cost about 10 bp. Before fees the re-entries'
  own fills net −2.2 bp. A stop at the 30-second candle's high is often one or two ticks away when
  the close is at the high.
- *The replay is pessimistic about these tight stops.* 39 of the 87 fills were stopped in the
  30-second bar they filled in. With no tick data, the replay assumes the worse order inside a bar
  (the stop after the fill). With stops of one or two ticks, that assumption weighs more than it
  did for v3.30's 13.6 bp stops. Tick or 1-second data would settle it. Fees alone still put the
  median re-entry about 7 bp under water before any adverse move.
- *For the owner (tier 2):* re-entries stay off live (`ReentrySettings.enabled = False`). Open
  points: a minimum stop distance (e.g. at least the round-trip fees), a maker entry, or reading
  the stop from the 5-minute touch while entering on 30 s. These would change the rule, so the
  owner decides.

<!-- reentry-v331:2026-10-07:2026-12-19:start -->
### Re-entries v3.31 (#267) against v3.30 and none, 2026-10-07 → 2026-12-19

The #198 replay three times in one process, C3-C5 out of the way (the per-trade edge), all with the trend-side exit filter and the guard of v3.30: the v3.31 re-entries (armed at the 5-minute close with a strong trend, none after or beyond X5, no VWAP in the first UTC hour; a stop at each 30 s close with its stop one tick beyond that bar; the time stop at the 3rd 30 s close), the v3.30 ones (the entry at the 5-minute close, the stop beyond the touch candle) and none (the live config). bp and R net of fees. Re-entries: filled / signalled; ended by: their own stop / the time stop / an exit (a close-all or the end of the data counts as an exit); stop bp: the median distance from the fill to the slice's stop; own bp and win: the re-entered slices' own fills.

| rules | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) | win | took an exit | guarded | re-entries | ended by stop / time stop / exit | stop bp (median) | re-entry own bp | re-entry win | taker exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v3.31 re-entries (#267) | 860 | -8.0 | +1.3 | 9.3 | 62 % | -0.32 (-0.37, -0.26) | 35 % | 343 | 5 | 87 / 92 | 74 / 10 / 3 | 2.7 | -12.2 | 2 % | 0 |
| v3.30 re-entries (#262) | 806 | -9.5 | -0.0 | 9.4 | 66 % | -0.38 (-0.43, -0.33) | 30 % | 307 | 6 | 578 / 622 | 451 / 0 / 127 | 13.6 | -7.0 | 20 % | 0 |
| no re-entries (live) | 864 | -7.4 | +1.9 | 9.2 | 59 % | -0.30 (-0.36, -0.24) | 36 % | 347 | 4 | 0 / 0 | 0 / 0 / 0 | - | - | - | 0 |
<!-- reentry-v331:2026-10-07:2026-12-19:end -->
