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
