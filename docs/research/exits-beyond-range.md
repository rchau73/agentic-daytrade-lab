# No exit inside the entry range (#246): the quick replay

PRD v3.28 E4 §5 (`docs/product/decisions/2026-12-23-exits-beyond-the-range.md`): an exit level
X1-X4 (EMA 9, SMA 20, VWAP, the swing) inside the wall range the trade was entered in, or not yet
past that range's far edge on the target side, does not fire. The first exit is the first level
past the edge that pays the whole trade's fees; with none, X5.

**How it was measured.** The #198 replay (`research/playbook_replay.py`) on the rebuilt walls,
repriced at each 5-minute close, twice in one process: the bot's exits with the filter
(`ReplayConfig.beyond_range=True`, which calls `trading/exits.py` with
`ExitSettings.beyond_entry_range`, the same code the bot runs) and without it. C3-C5 are out of
the way, so this is the per-trade edge, not the account. bp and R are net of fees.

**The sample (run 2026-12-23, during the day).** At most the last two weeks of data on disk,
2026-12-06 → 2026-12-19, under `nice -n 19`, one process, stopped if the load average went over
10 (it didn't). The full history (2026-10-07 → 2026-12-19) runs at night, with the command
below, and adds its own block under this one.

```sh
# from the repo's root, on this branch (or main once merged)
nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli --root research-data \
  playbook-replay --exits-beyond-range --first 2026-10-07 --last 2026-12-19 \
  --report docs/research/exits-beyond-range.md
```

**Reading the sample.** The rule hardly changes the result in these two weeks. Net bp per trade
is −8.5 with the filter and −8.6 without; E[R] is −0.28 and −0.27, and the confidence intervals
overlap almost completely. The fee share goes from 59 % to 58 %. Only 4 of the 182 trades that
both runs opened have a different first exit. 33 trades had a level inside the range before
their first exit, but most were stopped before any exit filled: 169 of 182 trades had a slice
stopped. The rule removes a bad risk/reward exit that is rare by the owner's own account. Two
weeks are too short to measure its edge. The full history is where to judge it.

<!-- exits-beyond-range:2026-12-06:2026-12-19:start -->
### No exit inside the entry range (#246), 2026-12-06 → 2026-12-19

The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the bot's exits with the filter of PRD v3.28 E4 §5 and without it. bp and R net of fees; fee share = Σ fees / Σ gross P&L of the trades that grossed a gain.

| exits | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) | win | took an exit | a slice stopped |
|---|---|---|---|---|---|---|---|---|---|
| with the filter (v3.28) | 182 | -8.5 | +0.5 | 9.0 | 58 % | -0.28 (-0.40, -0.15) | 37 % | 73 | 169 |
| without it (v3.27) | 185 | -8.6 | +0.4 | 9.0 | 59 % | -0.27 (-0.40, -0.15) | 38 % | 76 | 172 |

**First exits moved:** 4 of the 182 trades both runs opened at the same decision have a different first exit (its level or its price). 33 trades of the filtered run had a level skipped (`inside the entry range`) before their first exit.
<!-- exits-beyond-range:2026-12-06:2026-12-19:end -->

<!-- exits-beyond-range:2026-10-07:2026-12-19:start -->
### No exit inside the entry range (#246), 2026-10-07 → 2026-12-19

The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the bot's exits with the filter of PRD v3.28 E4 §5 and without it. bp and R net of fees; fee share = Σ fees / Σ gross P&L of the trades that grossed a gain.

| exits | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) | win | took an exit | a slice stopped |
|---|---|---|---|---|---|---|---|---|---|
| with the filter (v3.28) | 806 | -9.5 | -0.0 | 9.4 | 66 % | -0.38 (-0.43, -0.33) | 30 % | 307 | 703 |
| without it (v3.27) | 818 | -9.1 | +0.3 | 9.3 | 66 % | -0.36 (-0.41, -0.31) | 32 % | 324 | 704 |

**First exits moved:** 17 of the 805 trades both runs opened at the same decision have a different first exit (its level or its price). 268 trades of the filtered run had a level skipped (`inside the entry range`) before their first exit.
<!-- exits-beyond-range:2026-10-07:2026-12-19:end -->

> **Note (2026-12-23):** the full run above used the replay's defaults after #262, so both rows include the #262 rules with re-entries on (the replay's `averages_pullbacks=True`). The filter's effect on top of them is −0.4 bp a trade, inside the noise. See `averages-pullbacks.md` for the rules live now.
