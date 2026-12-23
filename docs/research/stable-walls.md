# Stable walls: stop the rank-1 walls flapping (#249, E1)

**The problem.** Today's rank-1 call and put walls (`gexlevels.walls`, #104: the strike with the most gamma exposure on each side of the price) change minute by minute: on the 6 recorded days (2026-12-18 → 12-23, 6,679 minutes) the rank-1 call wall switched **71 times a day** and the put wall **37 times**, and **91 %** of the switches went straight back to the previous wall (A → B → A). Most walls lived **3 minutes** (median).

**Status: a sample result, not a decision.** The study ran on the 6 recorded days and one week of rebuilt walls (2026-12-13 → 12-19) only, to keep the load off the machine the live bot runs on. The full history (2026-10-07 →) is left for a quiet night (the command is below). Nothing the bot trades changes; the shadow columns are recorded since the follow-up PR (see "The shadow record" below), both finalists side by side, so the owner can compare them on the chart.

## What the sample says

1. **Two causes, not one.** The issue blamed the GEX ties (gamma near the money moves with every tick). They are most of it, but not all: on the recorded days, of today's 329 call switches, **200 were GEX swaps and 123 (37 %) were the price crossing the wall** (a call wall at 47,500 stops being a call wall when the price trades at 47,510, the next strike up takes over, and the price falls back). The puts: 95 swaps, 67 crossings. The rebuilt week says the same (crossings: 111 of 367 call switches, 69 of 200 put switches). Hysteresis, a time held, smoothing and an OI floor can only remove the swaps, so **none of the issue's candidates alone gets near 80 % fewer switches** (best alone: held 10 min, 65-72 %, with a 90th-percentile lag of 9 minutes).
2. **A sixth candidate, the crossing buffer,** added by this study: the holder stays the wall while the price is at most 0.25 % past it (about the range half-width: the price is still inside the wall's range). Alone it removes 43-52 %; with hysteresis and a time held it removes the rest.
3. **Best on the sample: buffer 0.25 % + hysteresis 20 % + held 5 min.** It removes **82 % of the switches on both samples** (recorded 71 → 10 a day for calls, 37 → 10 for puts; rebuilt 56 → 10 and 30 → 6). The A → B → A share falls from 88-91 % to 68-73 %, and the median wall lives 27-58 minutes instead of 3-4. Its lag behind a real, lasting change is 0-2 minutes at the median but **10-24 minutes at the 90th percentile**, and it **misses 10-14 %** of the lasting changes (today's leader changes for ≥ 30 minutes and the candidate never follows within them, mostly because a 20 % margin is not reached).
4. **The safer runner-up: buffer 0.25 % + held 3 min.** 68-72 % fewer switches, a lag of 1-2 minutes (p90 4-8), and it misses ≤ 1 % of the lasting changes. It does not reach the 80 % bar.
5. **The replay cannot tell them apart.** The bot trades all three wall ranks (#164), so reordering ranks 1-3 does not change which levels are traded: every candidate that only picks among today's top three has the **same trades** as today on the recorded days (94 trades, −10.0 bp). Only the candidates that keep a wall outside today's top three (the buffer, and on rebuilt walls the holds) change anything: within ±2 bp a trade with 94-102 trades per run, far inside the noise (the playbook's own 95 % CI is tens of bp wide, #198). "No worse" holds on the recorded days (+1.1 bp) and not on the rebuilt week (−1.1 bp); neither is a signal.
6. **The OI floor and OI ranking are not the fix.** On the recorded rows (top three only) the floor does nothing; on the whole chain it removes switches by dropping walls (OI ranking misses 51-74 % of the lasting GEX changes and costs ~2.5 bp a trade on the rebuilt week).
7. **By type of day:** the flapping is worst on quiet days (weekends, 89 calls a day on the recorded weekend, 74 on the rebuilt one), and the buffer combinations calm those the most (6-9 a day, walls living 1-3 hours). On normal and high days they still keep 9-13 switches a day.

**The issue's bar** (≥ 80 % fewer switches, lag ≤ 5 min, the replay no worse): the best candidate meets it on the recorded days (on the median lag) and misses it on the rebuilt week by the replay's −1.1 bp, which is noise. On the 90th-percentile lag it misses on both.

## Proposal to the owner (after the full run)

Run the full history (below). If it repeats the sample, record **buffer 0.25 % + hysteresis 20 % + held 5 min** as the shadow walls beside today's, with **buffer 0.25 % + held 3 min** as the fallback if the misses (10-14 % of lasting changes) or the slow tail (p90 10-24 min) look too high on the chart. The walls the bot trades stay as they are until the owner decides (E4 §1).

## The shadow record: where the stable walls are, and how to compare them

Both finalists are now recorded **in shadow, beside today's walls** (nothing the bot trades changes; the bot reads `call_walls`/`put_walls` exactly as before, and a test guards that nothing under `trading/` or `bot/` reads the stable columns).

- **Where.** The walls recorder (`adl-walls record`, `data/cli.py: record_walls`) keeps a `StableShadow` (`data/stable_walls.py`): one `StableRanker` per side for each rule, fed **every strike of the live 0DTE chain** each minute (not only today's top three, unlike the study's recorded sample). Each minute's row in `walls/<ASSET>/<day>.parquet` gets four columns with the same shape as `call_walls`/`put_walls` (rank, strike, low, high, gex, oi; ranges as wide as today's rule for that side): the rule's holder is rank 1, then today's other walls in their order.
  - `stable_strong_call_walls`, `stable_strong_put_walls`: **strong** = crossing buffer 0.25 % + hysteresis 20 % + held 5 min;
  - `stable_safe_call_walls`, `stable_safe_put_walls`: **safe** = crossing buffer 0.25 % + held 3 min.
- **The expiry roll** (08:00 UTC) resets the rankers: the new chain's leader is the wall at once. A minute with no chain does not move them.
- **A restart** of the recorder starts the rankers fresh (their state is in memory only): the first minute takes each side's leader at once, so the minutes just after a restart can differ from what an uninterrupted recorder would have written.
- **Old files.** Day files written before #249 have no stable columns; every reader (the bot's stores, the monitor, the research loaders, health, retention) reads them as empty lists. The first minute recorded after the deploy rewrites the day with the new columns (the earlier rows keep empty ones). Retention's 5 / 15 / 60 min roll-ups keep them.
- **On the monitor.** The 5 min chart has a selector **"Walls: today · stable (strong) · stable (safe)"** (default *today*, remembered on the device with the other switches). A stable set is drawn with the same drawing as today's walls, every label says "stable (…), not traded", and the header shows "Shadow · not traded" (with "none recorded in this window" before the recorder has written any). The other charts always draw today's walls. `GET /api/walls` and the `walls` message carry them as `stable_strong` / `stable_safe` (`{put, call}`, null when the row has none).
- **How to compare.** Flip the selector on the 5 min chart over a few sessions and watch how often rank 1 moves and whether the stable wall sits where the price actually turned. For numbers, read the day files (a read-only copy, as for the study) and count the rank-1 switches per column, e.g. `WallStore(root).read("BTC", day)` and compare `row.call_walls[0].strike` with `row.stable("strong").call[0].strike` minute by minute. After a few weeks the study can be rerun on these columns, which see the whole chain, instead of the top-three sample.

## How it is measured

- **Code:** `src/agentic_daytrade_lab/data/stable_walls.py` (the ranker, pure: `StableRule`, `StableRanker`, the expiry roll) and `src/agentic_daytrade_lab/research/stable_walls_study.py` (the samples, the counts, the replay). Tests: `tests/test_stable_walls.py` (the issue's three Gherkin scenarios and each rule), `tests/test_stable_walls_study.py`.
- **The expiry roll:** a new expiry resets the side; the new chain's leader is the wall at once, with no hysteresis, hold, smoothing or buffer carried across. A roll is not counted as a switch.
- **Recorded walls:** the live recorder's minute rows, copied read-only out of the container. Only the top three walls a side are on file, so a candidate picks among those three; the OI floor's share is of the three's OI; a crossed holder kept by the buffer keeps its last recorded GEX. The replay trades the rows (fresh up to 2 minutes, the live limit) on the live perpetual's 30 s candles, with the flow gate. 2026-12-23 is not replayed (not a whole day); the DVOL on file ends 2026-12-20 03:00 and is carried forward for B (it sizes the trades; bp a trade does not depend on it).
- **Rebuilt walls:** each minute, the last hourly snapshot's 0DTE chain (#198) at the minute's price (the 30 s close + the basis at the snapshot): every strike competes, the OI floor is of the side's whole 0DTE OI. The rebuilt chains never hold the expiry of their own day, so their roll is at 00:00 UTC, and each new hourly snapshot moves the open interest at once.
- **The replay:** `playbook_replay` with C3-C5 out of the way (the per-trade edge), the candidate's wall as rank 1 and today's others after it.

## The full run (later, on a quiet night)

Copy the recorder's files read-only, then run in one process under `nice` (the study stops itself with exit 3 if the load average passes 10, and a second run goes on where the first stopped):

```bash
mkdir -p /tmp/adl249
docker cp adl-btc-monitor-1:/app/data/walls/BTC /tmp/adl249/walls
docker cp adl-btc-monitor-1:/app/data/candles/interval=30s /tmp/adl249/candles30
nice -n 19 adl-research stable-walls --live-walls /tmp/adl249/walls \
    --live-candles /tmp/adl249/candles30 --first 2026-10-07 \
    --report docs/research/stable-walls.md
```

## Results

<!-- stable-walls:start -->
_Run: `adl-research --root ~/dev/python/agentic-daytrade-lab/research-data stable-walls --live-walls /tmp/adl249/walls --live-candles /tmp/adl249/candles30 --first 2026-12-13 --last 2026-12-19 --report docs/research/stable-walls.md`, 2026-12-23 14:03 UTC._

Switches count every change of the rank-1 strike within one expiry (a roll is not a switch); per day = per 1,440 minutes observed. A → B → A: a switch whose next switch goes back. Life: minutes from one switch to the next (or to a gap or the roll). Lag: after today's leader changes to a strike that then leads for ≥ 30 min, the minutes until the candidate holds it; missed = not within that run. The replay is the playbook (C3-C5 out of the way) with the candidate's wall as rank 1; net bp a trade after fees; decisions = look-to decisions.

### Recorded walls, 2026-12-18 → 2026-12-23

- 6,679 minute rows, 2026-12-18 → 2026-12-23 (the last day to 13:30 UTC).
- DVOL on file to 2026-12-20 03:00; carried forward for B (sizes only).
- Not replayed (no whole perpetual day of 30 s candles): 2026-12-23.
- Why today's rank 1 switched: calls: price crossed the wall 123, GEX swap 200, fell out of the candidates 6; puts: price crossed the wall 67, GEX swap 95, fell out of the candidates 8.

| candidate | switches / day (call, put) | fewer | A → B → A | median life (min) | lag median / p90 (min) | missed | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | 70.9, 36.7 | 0 % | 91 % | 3 | 0 / 0 | 0 % | 94 | -10.0 | 635 |
| hysteresis 10 % | 46.1, 31.0 | 28 % | 91 % | 4 | 0 / 1 | 4 % | 94 | -10.0 | 635 |
| hysteresis 20 % | 41.4, 30.4 | 33 % | 90 % | 4 | 0 / 0 | 10 % | 94 | -10.0 | 635 |
| hysteresis 30 % | 33.6, 29.5 | 41 % | 89 % | 4 | 0 / 5 | 12 % | 94 | -10.0 | 635 |
| held 3 min | 40.7, 25.0 | 39 % | 87 % | 6 | 2 / 2 | 0 % | 94 | -10.0 | 635 |
| held 5 min | 32.1, 20.9 | 51 % | 84 % | 9 | 4 / 4 | 0 % | 94 | -10.0 | 635 |
| held 10 min | 22.2, 16.0 | 65 % | 77 % | 12 | 0 / 9 | 0 % | 94 | -10.0 | 635 |
| EMA 5 min | 51.5, 32.3 | 22 % | 89 % | 5 | 0 / 2 | 0 % | 94 | -10.0 | 635 |
| EMA 15 min | 44.6, 31.0 | 30 % | 88 % | 5 | 0 / 5 | 0 % | 94 | -10.0 | 635 |
| EMA 30 min | 48.1, 30.6 | 27 % | 89 % | 4 | 0 / 9 | 0 % | 94 | -10.0 | 635 |
| OI floor 3 % | 70.9, 36.9 | -0 % | 91 % | 3 | 0 / 0 | 0 % | 94 | -10.0 | 635 |
| OI floor 5 % | 70.9, 36.9 | -0 % | 91 % | 3 | 0 / 0 | 0 % | 94 | -10.0 | 635 |
| OI floor 10 % | 70.9, 36.0 | 1 % | 91 % | 3 | 0 / 0 | 3 % | 94 | -10.0 | 635 |
| OI ranking | 42.5, 36.7 | 26 % | 86 % | 3 | 0 / 139 | 51 % | 94 | -10.0 | 635 |
| hyst 10 % + held 3 | 31.7, 22.9 | 49 % | 87 % | 6 | 0 / 4 | 4 % | 94 | -10.0 | 635 |
| hyst 20 % + held 5 | 23.7, 19.0 | 60 % | 83 % | 8 | 0 / 4 | 12 % | 94 | -10.0 | 635 |
| EMA 5 + hyst 10 % | 38.2, 29.8 | 37 % | 89 % | 6 | 0 / 5 | 4 % | 94 | -10.0 | 635 |
| EMA 15 + held 3 | 32.8, 23.1 | 48 % | 84 % | 8 | 2 / 7 | 0 % | 94 | -10.0 | 635 |
| hyst 20 % + held 5 + OI 5 % | 23.7, 19.0 | 60 % | 83 % | 8 | 0 / 5 | 12 % | 94 | -10.0 | 635 |
| buffer 0.1 % | 41.2, 23.3 | 40 % | 86 % | 5 | 0 / 3 | 0 % | 96 | -9.8 | 608 |
| buffer 0.25 % | 35.1, 16.8 | 52 % | 85 % | 5 | 0 / 8 | 3 % | 96 | -8.9 | 566 |
| buffer 0.25 % + hyst 20 % | 12.7, 10.3 | 79 % | 73 % | 16 | 0 / 10 | 12 % | 95 | -8.9 | 562 |
| buffer 0.25 % + held 3 | 17.5, 12.7 | 72 % | 75 % | 14 | 1 / 8 | 1 % | 96 | -8.7 | 587 |
| buffer 0.25 % + hyst 10 % + held 3 | 12.3, 10.6 | 79 % | 72 % | 21 | 1 / 10 | 5 % | 96 | -8.7 | 586 |
| buffer 0.25 % + hyst 20 % + held 5 | 9.9, 9.7 | 82 % | 68 % | 27 | 0 / 10 | 10 % | 95 | -8.9 | 596 |

**By type of day**

| candidate | day type | minutes | switches / day (call, put) | A → B → A | median life | lag median | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | quiet | 2,801 | 88.9, 25.2 | 94 % | 3 | 0 | 25 | -9.7 | 251 |
| today (GEX leader) | normal | 3,093 | 55.4, 47.5 | 90 % | 3 | 0 | 49 | -13.7 | 311 |
| today (GEX leader) | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 20 | -1.3 | 73 |
| hysteresis 10 % | quiet | 2,801 | 50.9, 23.1 | 93 % | 4 | 0 | 25 | -9.7 | 251 |
| hysteresis 10 % | normal | 3,093 | 41.9, 37.2 | 88 % | 3 | 0 | 49 | -13.7 | 311 |
| hysteresis 10 % | high | 785 | 45.9, 34.9 | 93 % | 6 | 0 | 20 | -1.3 | 73 |
| hysteresis 20 % | quiet | 2,801 | 48.8, 23.1 | 92 % | 4 | 0 | 25 | -9.7 | 251 |
| hysteresis 20 % | normal | 3,093 | 34.5, 35.8 | 86 % | 3 | 0 | 49 | -13.7 | 311 |
| hysteresis 20 % | high | 785 | 42.2, 34.9 | 93 % | 6 | 0 | 20 | -1.3 | 73 |
| hysteresis 30 % | quiet | 2,801 | 39.6, 23.1 | 91 % | 8 | 0 | 25 | -9.7 | 251 |
| hysteresis 30 % | normal | 3,093 | 26.1, 35.8 | 85 % | 3 | 0 | 49 | -13.7 | 311 |
| hysteresis 30 % | high | 785 | 42.2, 27.5 | 92 % | 6 | 0 | 20 | -1.3 | 73 |
| held 3 min | quiet | 2,801 | 47.8, 15.9 | 89 % | 10 | 2 | 25 | -9.7 | 251 |
| held 3 min | normal | 3,093 | 34.9, 33.5 | 86 % | 5 | 0 | 49 | -13.7 | 311 |
| held 3 min | high | 785 | 38.5, 23.8 | 85 % | 8 | 2 | 20 | -1.3 | 73 |
| held 5 min | quiet | 2,801 | 37.5, 14.9 | 86 % | 15 | 4 | 25 | -9.7 | 251 |
| held 5 min | normal | 3,093 | 30.3, 25.6 | 82 % | 5 | 0 | 49 | -13.7 | 311 |
| held 5 min | high | 785 | 20.2, 23.8 | 88 % | 14 | 4 | 20 | -1.3 | 73 |
| held 10 min | quiet | 2,801 | 25.2, 11.8 | 80 % | 32 | 0 | 25 | -9.7 | 251 |
| held 10 min | normal | 3,093 | 21.9, 20.5 | 74 % | 6 | 0 | 49 | -13.7 | 311 |
| held 10 min | high | 785 | 12.8, 12.8 | 79 % | 42 | 9 | 20 | -1.3 | 73 |
| EMA 5 min | quiet | 2,801 | 65.8, 23.1 | 92 % | 7 | 0 | 25 | -9.7 | 251 |
| EMA 5 min | normal | 3,093 | 41.0, 41.9 | 87 % | 4 | 0 | 49 | -13.7 | 311 |
| EMA 5 min | high | 785 | 42.2, 27.5 | 82 % | 10 | 0 | 20 | -1.3 | 73 |
| EMA 15 min | quiet | 2,801 | 51.4, 23.1 | 91 % | 8 | 0 | 25 | -9.7 | 251 |
| EMA 15 min | normal | 3,093 | 39.1, 39.1 | 86 % | 4 | 0 | 49 | -13.7 | 311 |
| EMA 15 min | high | 785 | 42.2, 27.5 | 92 % | 8 | 0 | 20 | -1.3 | 73 |
| EMA 30 min | quiet | 2,801 | 56.0, 23.1 | 90 % | 6 | 0 | 25 | -9.7 | 251 |
| EMA 30 min | normal | 3,093 | 40.5, 37.2 | 86 % | 3 | 0 | 49 | -13.7 | 311 |
| EMA 30 min | high | 785 | 49.5, 31.2 | 93 % | 6 | 0 | 20 | -1.3 | 73 |
| OI floor 3 % | quiet | 2,801 | 88.9, 25.7 | 93 % | 3 | 0 | 25 | -9.7 | 251 |
| OI floor 3 % | normal | 3,093 | 55.4, 47.5 | 90 % | 3 | 0 | 49 | -13.7 | 311 |
| OI floor 3 % | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 20 | -1.3 | 73 |
| OI floor 5 % | quiet | 2,801 | 88.9, 25.7 | 93 % | 3 | 0 | 25 | -9.7 | 251 |
| OI floor 5 % | normal | 3,093 | 55.4, 47.5 | 90 % | 3 | 0 | 49 | -13.7 | 311 |
| OI floor 5 % | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 20 | -1.3 | 73 |
| OI floor 10 % | quiet | 2,801 | 88.9, 29.8 | 94 % | 3 | 0 | 25 | -9.7 | 251 |
| OI floor 10 % | normal | 3,093 | 55.4, 47.5 | 90 % | 3 | 0 | 49 | -13.7 | 311 |
| OI floor 10 % | high | 785 | 67.9, 12.8 | 86 % | 3 | 0 | 20 | -1.3 | 73 |
| OI ranking | quiet | 2,801 | 34.4, 35.5 | 88 % | 5 | 0 | 25 | -9.7 | 251 |
| OI ranking | normal | 3,093 | 50.3, 45.6 | 83 % | 3 | 0 | 49 | -13.7 | 311 |
| OI ranking | high | 785 | 40.4, 5.5 | 96 % | 6 | - | 20 | -1.3 | 73 |
| hyst 10 % + held 3 | quiet | 2,801 | 33.4, 15.9 | 89 % | 14 | 0 | 25 | -9.7 | 251 |
| hyst 10 % + held 3 | normal | 3,093 | 30.3, 28.9 | 84 % | 4 | 0 | 49 | -13.7 | 311 |
| hyst 10 % + held 3 | high | 785 | 31.2, 23.8 | 90 % | 12 | 2 | 20 | -1.3 | 73 |
| hyst 20 % + held 5 | quiet | 2,801 | 26.2, 14.9 | 86 % | 16 | 0 | 25 | -9.7 | 251 |
| hyst 20 % + held 5 | normal | 3,093 | 23.3, 22.3 | 80 % | 5 | 0 | 49 | -13.7 | 311 |
| hyst 20 % + held 5 | high | 785 | 16.5, 20.2 | 85 % | 26 | 4 | 20 | -1.3 | 73 |
| EMA 5 + hyst 10 % | quiet | 2,801 | 44.2, 22.1 | 92 % | 8 | 0 | 25 | -9.7 | 251 |
| EMA 5 + hyst 10 % | normal | 3,093 | 34.5, 37.2 | 87 % | 4 | 0 | 49 | -13.7 | 311 |
| EMA 5 + hyst 10 % | high | 785 | 31.2, 27.5 | 91 % | 12 | 1 | 20 | -1.3 | 73 |
| EMA 15 + held 3 | quiet | 2,801 | 33.9, 15.9 | 86 % | 15 | 2 | 25 | -9.7 | 251 |
| EMA 15 + held 3 | normal | 3,093 | 31.2, 30.3 | 82 % | 4 | 1 | 49 | -13.7 | 311 |
| EMA 15 + held 3 | high | 785 | 34.9, 20.2 | 90 % | 14 | 2 | 20 | -1.3 | 73 |
| hyst 20 % + held 5 + OI 5 % | quiet | 2,801 | 26.2, 14.9 | 86 % | 16 | 0 | 25 | -9.7 | 251 |
| hyst 20 % + held 5 + OI 5 % | normal | 3,093 | 23.3, 22.3 | 80 % | 5 | 0 | 49 | -13.7 | 311 |
| hyst 20 % + held 5 + OI 5 % | high | 785 | 16.5, 20.2 | 85 % | 26 | 4 | 20 | -1.3 | 73 |
| buffer 0.1 % | quiet | 2,801 | 48.8, 15.9 | 89 % | 8 | 0 | 26 | -9.2 | 244 |
| buffer 0.1 % | normal | 3,093 | 30.3, 32.6 | 85 % | 4 | 0 | 50 | -13.6 | 298 |
| buffer 0.1 % | high | 785 | 56.9, 12.8 | 82 % | 6 | 0 | 20 | -1.3 | 66 |
| buffer 0.25 % | quiet | 2,801 | 43.2, 11.8 | 87 % | 8 | 0 | 26 | -9.0 | 219 |
| buffer 0.25 % | normal | 3,093 | 24.2, 23.3 | 83 % | 4 | 0 | 49 | -12.0 | 285 |
| buffer 0.25 % | high | 785 | 49.5, 9.2 | 81 % | 6 | 0 | 21 | -1.3 | 62 |
| buffer 0.25 % + hyst 20 % | quiet | 2,801 | 11.3, 9.8 | 70 % | 55 | 0 | 26 | -9.2 | 217 |
| buffer 0.25 % + hyst 20 % | normal | 3,093 | 11.2, 11.2 | 68 % | 4 | 0 | 48 | -12.5 | 284 |
| buffer 0.25 % + hyst 20 % | high | 785 | 23.8, 9.2 | 89 % | 21 | 0 | 21 | -0.4 | 61 |
| buffer 0.25 % + held 3 | quiet | 2,801 | 21.6, 9.8 | 76 % | 35 | 2 | 26 | -9.2 | 238 |
| buffer 0.25 % + held 3 | normal | 3,093 | 11.2, 17.2 | 72 % | 6 | 1 | 49 | -12.1 | 288 |
| buffer 0.25 % + held 3 | high | 785 | 27.5, 5.5 | 78 % | 16 | 0 | 21 | -0.4 | 61 |
| buffer 0.25 % + hyst 10 % + held 3 | quiet | 2,801 | 11.3, 9.8 | 71 % | 55 | 0 | 26 | -9.2 | 238 |
| buffer 0.25 % + hyst 10 % + held 3 | normal | 3,093 | 10.2, 12.6 | 66 % | 4 | 2 | 49 | -12.1 | 287 |
| buffer 0.25 % + hyst 10 % + held 3 | high | 785 | 23.8, 5.5 | 88 % | 30 | 0 | 21 | -0.4 | 61 |
| buffer 0.25 % + hyst 20 % + held 5 | quiet | 2,801 | 9.3, 9.8 | 67 % | 63 | 0 | 26 | -9.2 | 240 |
| buffer 0.25 % + hyst 20 % + held 5 | normal | 3,093 | 9.8, 10.7 | 67 % | 5 | 1 | 48 | -12.5 | 289 |
| buffer 0.25 % + hyst 20 % + held 5 | high | 785 | 12.8, 5.5 | 80 % | 94 | 0 | 21 | -0.4 | 67 |

**Best on this sample: buffer 0.25 % + hyst 20 % + held 5** (82 % fewer switches, lag median 0 / p90 10 min, 10 % of lasting changes missed, replay +1.1 bp a trade vs today); it meets the issue's bar (on the median lag).

### Rebuilt walls, 2026-12-13 → 2026-12-19

- 9,504 minutes repriced from the hourly chains, 2026-12-13 → 2026-12-19.
- Why today's rank 1 switched: calls: price crossed the wall 111, GEX swap 256, fell out of the candidates 0; puts: price crossed the wall 69, GEX swap 131, fell out of the candidates 0.

| candidate | switches / day (call, put) | fewer | A → B → A | median life (min) | lag median / p90 (min) | missed | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | 55.6, 30.3 | 0 % | 88 % | 4 | 0 / 0 | 0 % | 102 | -8.4 | 420 |
| hysteresis 10 % | 34.2, 22.1 | 34 % | 90 % | 6 | 0 / 9 | 9 % | 102 | -8.4 | 420 |
| hysteresis 20 % | 32.7, 20.8 | 38 % | 90 % | 6 | 0 / 17 | 12 % | 102 | -8.4 | 420 |
| hysteresis 30 % | 29.8, 20.0 | 42 % | 89 % | 7 | 0 / 32 | 14 % | 101 | -8.0 | 419 |
| held 3 min | 30.0, 17.3 | 45 % | 84 % | 13 | 2 / 2 | 0 % | 101 | -8.0 | 415 |
| held 5 min | 23.0, 13.6 | 57 % | 80 % | 24 | 4 / 4 | 0 % | 101 | -8.2 | 413 |
| held 10 min | 15.0, 9.2 | 72 % | 74 % | 41 | 9 / 9 | 0 % | 101 | -8.2 | 412 |
| EMA 5 min | 38.5, 23.8 | 28 % | 86 % | 8 | 0 / 3 | 0 % | 102 | -8.4 | 420 |
| EMA 15 min | 36.2, 22.7 | 31 % | 85 % | 7 | 0 / 7 | 0 % | 102 | -8.4 | 420 |
| EMA 30 min | 35.8, 22.3 | 32 % | 86 % | 7 | 0 / 12 | 0 % | 102 | -8.4 | 420 |
| OI floor 3 % | 42.3, 27.1 | 19 % | 90 % | 4 | 0 / 0 | 23 % | 100 | -8.8 | 410 |
| OI floor 5 % | 37.3, 25.8 | 27 % | 90 % | 4 | 0 / 0 | 30 % | 98 | -10.6 | 395 |
| OI floor 10 % | 22.6, 10.8 | 61 % | 91 % | 5 | 0 / 0 | 50 % | 97 | -10.8 | 394 |
| OI ranking | 12.4, 9.1 | 75 % | 94 % | 6 | 0 / 0 | 74 % | 94 | -10.9 | 385 |
| hyst 10 % + held 3 | 22.9, 15.2 | 56 % | 85 % | 14 | 2 / 17 | 8 % | 101 | -8.0 | 415 |
| hyst 20 % + held 5 | 17.3, 11.5 | 66 % | 83 % | 25 | 4 / 22 | 15 % | 100 | -7.8 | 412 |
| EMA 5 + hyst 10 % | 29.4, 20.2 | 42 % | 89 % | 9 | 0 / 17 | 9 % | 102 | -8.4 | 420 |
| EMA 15 + held 3 | 25.3, 16.2 | 52 % | 81 % | 16 | 2 / 9 | 0 % | 101 | -8.0 | 415 |
| hyst 20 % + held 5 + OI 5 % | 10.0, 10.2 | 77 % | 84 % | 25 | 0 / 4 | 41 % | 97 | -10.3 | 388 |
| buffer 0.1 % | 40.8, 22.0 | 27 % | 84 % | 8 | 0 / 1 | 0 % | 97 | -7.7 | 413 |
| buffer 0.25 % | 32.1, 16.5 | 43 % | 82 % | 10 | 0 / 5 | 0 % | 94 | -9.6 | 389 |
| buffer 0.25 % + hyst 20 % | 11.8, 7.9 | 77 % | 77 % | 46 | 0 / 21 | 12 % | 94 | -9.6 | 388 |
| buffer 0.25 % + held 3 | 17.7, 9.4 | 68 % | 75 % | 32 | 2 / 4 | 0 % | 95 | -9.9 | 390 |
| buffer 0.25 % + hyst 10 % + held 3 | 11.5, 6.8 | 79 % | 75 % | 53 | 2 / 20 | 8 % | 95 | -9.9 | 390 |
| buffer 0.25 % + hyst 20 % + held 5 | 9.8, 5.9 | 82 % | 73 % | 58 | 2 / 24 | 14 % | 95 | -9.5 | 385 |

**By type of day**

| candidate | day type | minutes | switches / day (call, put) | A → B → A | median life | lag median | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | quiet | 2,322 | 73.8, 9.9 | 87 % | 3 | 0 | 27 | -15.0 | 136 |
| today (GEX leader) | normal | 5,742 | 52.2, 38.9 | 90 % | 5 | 0 | 57 | -5.3 | 210 |
| today (GEX leader) | high | 1,440 | 40.0, 29.0 | 78 % | 4 | 0 | 18 | -8.3 | 74 |
| hysteresis 10 % | quiet | 2,322 | 47.8, 1.2 | 91 % | 3 | 0 | 27 | -15.0 | 136 |
| hysteresis 10 % | normal | 5,742 | 30.6, 31.6 | 92 % | 7 | 0 | 57 | -5.3 | 210 |
| hysteresis 10 % | high | 1,440 | 27.0, 18.0 | 79 % | 6 | 0 | 18 | -8.3 | 74 |
| hysteresis 20 % | quiet | 2,322 | 47.1, 1.2 | 91 % | 3 | 0 | 27 | -15.0 | 136 |
| hysteresis 20 % | normal | 5,742 | 28.3, 29.8 | 91 % | 7 | 0 | 57 | -5.3 | 210 |
| hysteresis 20 % | high | 1,440 | 27.0, 16.0 | 78 % | 7 | 0 | 18 | -8.3 | 74 |
| hysteresis 30 % | quiet | 2,322 | 38.4, 1.2 | 89 % | 4 | 0 | 27 | -15.0 | 136 |
| hysteresis 30 % | normal | 5,742 | 27.6, 29.6 | 91 % | 7 | 0 | 56 | -4.5 | 209 |
| hysteresis 30 % | high | 1,440 | 25.0, 12.0 | 74 % | 10 | 0 | 18 | -8.3 | 74 |
| held 3 min | quiet | 2,322 | 34.7, 4.3 | 83 % | 12 | 2 | 26 | -13.7 | 131 |
| held 3 min | normal | 5,742 | 29.8, 23.3 | 86 % | 14 | 2 | 57 | -5.3 | 210 |
| held 3 min | high | 1,440 | 23.0, 14.0 | 74 % | 8 | 2 | 18 | -8.3 | 74 |
| held 5 min | quiet | 2,322 | 22.9, 3.1 | 73 % | 34 | 4 | 26 | -14.3 | 129 |
| held 5 min | normal | 5,742 | 23.3, 18.8 | 84 % | 24 | 4 | 57 | -5.3 | 210 |
| held 5 min | high | 1,440 | 22.0, 10.0 | 73 % | 9 | 4 | 18 | -8.3 | 74 |
| held 10 min | quiet | 2,322 | 15.5, 1.9 | 62 % | 61 | 9 | 26 | -14.3 | 128 |
| held 10 min | normal | 5,742 | 16.8, 12.0 | 76 % | 40 | 9 | 57 | -5.3 | 210 |
| held 10 min | high | 1,440 | 7.0, 10.0 | 73 % | 44 | 0 | 18 | -8.3 | 74 |
| EMA 5 min | quiet | 2,322 | 52.7, 5.0 | 84 % | 6 | 0 | 27 | -15.0 | 136 |
| EMA 5 min | normal | 5,742 | 33.9, 33.4 | 88 % | 9 | 0 | 57 | -5.3 | 210 |
| EMA 5 min | high | 1,440 | 34.0, 16.0 | 75 % | 7 | 0 | 18 | -8.3 | 74 |
| EMA 15 min | quiet | 2,322 | 49.6, 1.9 | 84 % | 6 | 0 | 27 | -15.0 | 136 |
| EMA 15 min | normal | 5,742 | 31.8, 32.1 | 87 % | 8 | 0 | 57 | -5.3 | 210 |
| EMA 15 min | high | 1,440 | 32.0, 19.0 | 78 % | 6 | 1 | 18 | -8.3 | 74 |
| EMA 30 min | quiet | 2,322 | 51.5, 1.9 | 85 % | 6 | 0 | 27 | -15.0 | 136 |
| EMA 30 min | normal | 5,742 | 31.6, 31.6 | 87 % | 8 | 0 | 57 | -5.3 | 210 |
| EMA 30 min | high | 1,440 | 27.0, 18.0 | 86 % | 6 | 0 | 18 | -8.3 | 74 |
| OI floor 3 % | quiet | 2,322 | 73.8, 9.9 | 87 % | 3 | 0 | 27 | -15.0 | 136 |
| OI floor 3 % | normal | 5,742 | 30.1, 38.9 | 92 % | 6 | 0 | 55 | -5.9 | 200 |
| OI floor 3 % | high | 1,440 | 40.0, 8.0 | 80 % | 6 | 0 | 18 | -8.3 | 74 |
| OI floor 5 % | quiet | 2,322 | 73.8, 7.4 | 89 % | 3 | 0 | 27 | -15.0 | 136 |
| OI floor 5 % | normal | 5,742 | 21.8, 37.6 | 93 % | 6 | 0 | 53 | -9.1 | 185 |
| OI floor 5 % | high | 1,440 | 40.0, 8.0 | 80 % | 6 | 0 | 18 | -8.3 | 74 |
| OI floor 10 % | quiet | 2,322 | 52.7, 5.0 | 91 % | 3 | 0 | 27 | -15.0 | 136 |
| OI floor 10 % | normal | 5,742 | 13.5, 15.3 | 92 % | 8 | 0 | 52 | -9.5 | 184 |
| OI floor 10 % | high | 1,440 | 10.0, 2.0 | 80 % | 60 | 0 | 18 | -8.3 | 74 |
| OI ranking | quiet | 2,322 | 32.9, 1.9 | 94 % | 4 | 0 | 27 | -15.0 | 136 |
| OI ranking | normal | 5,742 | 6.8, 14.3 | 95 % | 7 | 0 | 51 | -10.0 | 183 |
| OI ranking | high | 1,440 | 2.0, 0.0 | 0 % | 690 | - | 16 | -7.0 | 66 |
| hyst 10 % + held 3 | quiet | 2,322 | 26.0, 1.2 | 80 % | 14 | 2 | 26 | -13.7 | 131 |
| hyst 10 % + held 3 | normal | 5,742 | 22.6, 21.1 | 88 % | 15 | 2 | 57 | -5.3 | 210 |
| hyst 10 % + held 3 | high | 1,440 | 19.0, 14.0 | 74 % | 9 | 0 | 18 | -8.3 | 74 |
| hyst 20 % + held 5 | quiet | 2,322 | 15.5, 1.2 | 68 % | 48 | 2 | 26 | -14.3 | 129 |
| hyst 20 % + held 5 | normal | 5,742 | 18.1, 16.1 | 86 % | 24 | 4 | 56 | -4.5 | 209 |
| hyst 20 % + held 5 | high | 1,440 | 17.0, 10.0 | 84 % | 17 | 0 | 18 | -8.3 | 74 |
| EMA 5 + hyst 10 % | quiet | 2,322 | 40.3, 1.2 | 89 % | 6 | 0 | 27 | -15.0 | 136 |
| EMA 5 + hyst 10 % | normal | 5,742 | 25.6, 28.8 | 90 % | 9 | 0 | 57 | -5.3 | 210 |
| EMA 5 + hyst 10 % | high | 1,440 | 27.0, 16.0 | 85 % | 8 | 0 | 18 | -8.3 | 74 |
| EMA 15 + held 3 | quiet | 2,322 | 29.8, 2.5 | 79 % | 18 | 2 | 26 | -13.7 | 131 |
| EMA 15 + held 3 | normal | 5,742 | 24.3, 22.1 | 83 % | 17 | 2 | 57 | -5.3 | 210 |
| EMA 15 + held 3 | high | 1,440 | 22.0, 15.0 | 71 % | 9 | 3 | 18 | -8.3 | 74 |
| hyst 20 % + held 5 + OI 5 % | quiet | 2,322 | 15.5, 1.2 | 72 % | 48 | 2 | 26 | -14.3 | 129 |
| hyst 20 % + held 5 + OI 5 % | normal | 5,742 | 6.0, 15.8 | 87 % | 23 | 0 | 53 | -9.1 | 185 |
| hyst 20 % + held 5 + OI 5 % | high | 1,440 | 17.0, 2.0 | 88 % | 17 | 0 | 18 | -8.3 | 74 |
| buffer 0.1 % | quiet | 2,322 | 40.3, 9.9 | 78 % | 8 | 0 | 25 | -14.7 | 149 |
| buffer 0.1 % | normal | 5,742 | 43.6, 26.1 | 87 % | 8 | 0 | 54 | -4.2 | 197 |
| buffer 0.1 % | high | 1,440 | 30.0, 25.0 | 75 % | 5 | 0 | 18 | -8.3 | 67 |
| buffer 0.25 % | quiet | 2,322 | 28.5, 9.9 | 74 % | 8 | 0 | 25 | -14.5 | 156 |
| buffer 0.25 % | normal | 5,742 | 35.1, 19.3 | 86 % | 12 | 0 | 52 | -7.5 | 178 |
| buffer 0.25 % | high | 1,440 | 26.0, 16.0 | 75 % | 8 | 0 | 17 | -8.8 | 55 |
| buffer 0.25 % + hyst 20 % | quiet | 2,322 | 8.7, 1.2 | 57 % | 149 | 0 | 25 | -14.5 | 155 |
| buffer 0.25 % + hyst 20 % | normal | 5,742 | 12.8, 11.5 | 80 % | 35 | 0 | 52 | -7.5 | 178 |
| buffer 0.25 % + hyst 20 % | high | 1,440 | 13.0, 4.0 | 80 % | 43 | 0 | 17 | -8.8 | 55 |
| buffer 0.25 % + held 3 | quiet | 2,322 | 14.3, 4.3 | 64 % | 52 | 1 | 25 | -13.7 | 151 |
| buffer 0.25 % + held 3 | normal | 5,742 | 20.3, 12.3 | 78 % | 31 | 2 | 53 | -8.7 | 182 |
| buffer 0.25 % + held 3 | high | 1,440 | 13.0, 6.0 | 71 % | 16 | 2 | 17 | -8.2 | 57 |
| buffer 0.25 % + hyst 10 % + held 3 | quiet | 2,322 | 8.1, 1.2 | 50 % | 172 | 0 | 25 | -13.7 | 151 |
| buffer 0.25 % + hyst 10 % + held 3 | normal | 5,742 | 13.5, 9.8 | 78 % | 47 | 2 | 53 | -8.7 | 182 |
| buffer 0.25 % + hyst 10 % + held 3 | high | 1,440 | 9.0, 4.0 | 73 % | 39 | 0 | 17 | -8.2 | 57 |
| buffer 0.25 % + hyst 20 % + held 5 | quiet | 2,322 | 6.2, 1.2 | 40 % | 173 | 1 | 24 | -14.0 | 144 |
| buffer 0.25 % + hyst 20 % + held 5 | normal | 5,742 | 11.5, 8.8 | 77 % | 47 | 4 | 53 | -8.4 | 182 |
| buffer 0.25 % + hyst 20 % + held 5 | high | 1,440 | 9.0, 2.0 | 78 % | 37 | 0 | 18 | -6.9 | 59 |

**Best on this sample: buffer 0.25 % + hyst 20 % + held 5** (82 % fewer switches, lag median 2 / p90 24 min, 14 % of lasting changes missed, replay -1.1 bp a trade vs today); it does **not** meet the bar.

<!-- stable-walls:end -->
