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
_Run: `adl-research --root ~/dev/python/agentic-daytrade-lab/research-data stable-walls --live-walls ~/.claude/jobs/25b4f5d4/tmp/adl249/walls --live-candles ~/.claude/jobs/25b4f5d4/tmp/adl249/candles30 --first 2026-10-07 --report docs/research/stable-walls.md`, 2026-12-24 02:20 UTC._

Switches count every change of the rank-1 strike within one expiry (a roll is not a switch); per day = per 1,440 minutes observed. A → B → A: a switch whose next switch goes back. Life: minutes from one switch to the next (or to a gap or the roll). Lag: after today's leader changes to a strike that then leads for ≥ 30 min, the minutes until the candidate holds it; missed = not within that run. The replay is the playbook (C3-C5 out of the way) with the candidate's wall as rank 1; net bp a trade after fees; decisions = look-to decisions.

### Recorded walls, 2026-12-18 → 2026-12-24

- 7,402 minute rows, 2026-12-18 → 2026-12-24 (the last day to 01:33 UTC).
- DVOL on file to 2026-12-20 03:00; carried forward for B (sizes only).
- Not replayed (no whole perpetual day of 30 s candles): 2026-12-24.
- Why today's rank 1 switched: calls: price crossed the wall 128, GEX swap 205, fell out of the candidates 6; puts: price crossed the wall 86, GEX swap 116, fell out of the candidates 8.

| candidate | switches / day (call, put) | fewer | A → B → A | median life (min) | lag median / p90 (min) | missed | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | 65.9, 40.9 | 0 % | 92 % | 3 | 0 / 0 | 0 % | 94 | -11.2 | 724 |
| hysteresis 10 % | 43.6, 35.0 | 26 % | 91 % | 4 | 0 / 1 | 4 % | 94 | -11.2 | 724 |
| hysteresis 20 % | 39.3, 34.0 | 31 % | 91 % | 4 | 0 / 0 | 9 % | 94 | -11.2 | 724 |
| hysteresis 30 % | 31.5, 33.3 | 39 % | 90 % | 4 | 0 / 4 | 11 % | 94 | -11.2 | 724 |
| held 3 min | 37.5, 26.7 | 40 % | 88 % | 7 | 2 / 2 | 0 % | 94 | -11.2 | 724 |
| held 5 min | 29.8, 22.2 | 51 % | 85 % | 9 | 4 / 4 | 0 % | 94 | -11.2 | 724 |
| held 10 min | 20.4, 17.7 | 64 % | 79 % | 12 | 0 / 9 | 0 % | 94 | -11.2 | 724 |
| EMA 5 min | 48.4, 35.8 | 21 % | 90 % | 5 | 0 / 2 | 0 % | 94 | -11.2 | 724 |
| EMA 15 min | 42.2, 34.6 | 28 % | 90 % | 5 | 0 / 5 | 0 % | 94 | -11.2 | 724 |
| EMA 30 min | 45.3, 34.2 | 26 % | 90 % | 4 | 0 / 9 | 0 % | 94 | -11.2 | 724 |
| OI floor 3 % | 65.9, 41.0 | -0 % | 92 % | 3 | 0 / 0 | 0 % | 94 | -11.2 | 724 |
| OI floor 5 % | 65.9, 41.0 | -0 % | 92 % | 3 | 0 / 0 | 0 % | 94 | -11.2 | 724 |
| OI floor 10 % | 65.9, 40.3 | 1 % | 92 % | 3 | 0 / 0 | 2 % | 94 | -11.2 | 724 |
| OI ranking | 38.5, 41.8 | 25 % | 86 % | 3 | 0 / 132 | 51 % | 94 | -11.2 | 724 |
| hyst 10 % + held 3 | 29.4, 24.3 | 50 % | 87 % | 8 | 0 / 3 | 4 % | 94 | -11.2 | 724 |
| hyst 20 % + held 5 | 22.2, 20.0 | 60 % | 84 % | 9 | 0 / 4 | 11 % | 94 | -11.2 | 724 |
| EMA 5 + hyst 10 % | 35.6, 32.7 | 36 % | 90 % | 6 | 0 / 4 | 4 % | 94 | -11.2 | 724 |
| EMA 15 + held 3 | 30.3, 24.1 | 49 % | 85 % | 8 | 2 / 7 | 0 % | 94 | -11.2 | 724 |
| hyst 20 % + held 5 + OI 5 % | 22.2, 20.0 | 60 % | 84 % | 9 | 0 / 5 | 11 % | 94 | -11.2 | 724 |
| buffer 0.1 % | 38.3, 24.9 | 41 % | 87 % | 6 | 0 / 4 | 0 % | 94 | -11.6 | 692 |
| buffer 0.25 % | 32.9, 17.1 | 53 % | 85 % | 6 | 0 / 8 | 2 % | 94 | -11.4 | 638 |
| buffer 0.25 % + hyst 20 % | 12.6, 10.5 | 78 % | 74 % | 17 | 0 / 9 | 11 % | 95 | -11.0 | 634 |
| buffer 0.25 % + held 3 | 16.5, 13.4 | 72 % | 76 % | 16 | 2 / 7 | 1 % | 94 | -11.0 | 661 |
| buffer 0.25 % + hyst 10 % + held 3 | 11.9, 11.1 | 79 % | 74 % | 24 | 1 / 10 | 5 % | 94 | -11.0 | 660 |
| buffer 0.25 % + hyst 20 % + held 5 | 9.7, 9.9 | 82 % | 70 % | 28 | 1 / 10 | 9 % | 95 | -11.0 | 671 |

**By type of day**

| candidate | day type | minutes | switches / day (call, put) | A → B → A | median life | lag median | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | quiet | 2,801 | 88.9, 25.2 | 94 % | 3 | 0 | 21 | -8.7 | 251 |
| today (GEX leader) | normal | 3,816 | 48.7, 53.6 | 91 % | 3 | 0 | 51 | -16.1 | 400 |
| today (GEX leader) | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 22 | -2.3 | 73 |
| hysteresis 10 % | quiet | 2,801 | 50.9, 23.1 | 93 % | 4 | 0 | 21 | -8.7 | 251 |
| hysteresis 10 % | normal | 3,816 | 37.7, 43.8 | 90 % | 3 | 0 | 51 | -16.1 | 400 |
| hysteresis 10 % | high | 785 | 45.9, 34.9 | 93 % | 6 | 0 | 22 | -2.3 | 73 |
| hysteresis 20 % | quiet | 2,801 | 48.8, 23.1 | 92 % | 4 | 0 | 21 | -8.7 | 251 |
| hysteresis 20 % | normal | 3,816 | 31.7, 41.9 | 89 % | 3 | 0 | 51 | -16.1 | 400 |
| hysteresis 20 % | high | 785 | 42.2, 34.9 | 93 % | 6 | 0 | 22 | -2.3 | 73 |
| hysteresis 30 % | quiet | 2,801 | 39.6, 23.1 | 91 % | 8 | 0 | 21 | -8.7 | 251 |
| hysteresis 30 % | normal | 3,816 | 23.4, 41.9 | 88 % | 3 | 0 | 51 | -16.1 | 400 |
| hysteresis 30 % | high | 785 | 42.2, 27.5 | 92 % | 6 | 0 | 22 | -2.3 | 73 |
| held 3 min | quiet | 2,801 | 47.8, 15.9 | 89 % | 10 | 2 | 21 | -8.7 | 251 |
| held 3 min | normal | 3,816 | 29.8, 35.1 | 87 % | 6 | 0 | 51 | -16.1 | 400 |
| held 3 min | high | 785 | 38.5, 23.8 | 85 % | 8 | 2 | 22 | -2.3 | 73 |
| held 5 min | quiet | 2,801 | 37.5, 14.9 | 86 % | 15 | 4 | 21 | -8.7 | 251 |
| held 5 min | normal | 3,816 | 26.0, 27.2 | 84 % | 6 | 0 | 51 | -16.1 | 400 |
| held 5 min | high | 785 | 20.2, 23.8 | 88 % | 14 | 4 | 22 | -2.3 | 73 |
| held 10 min | quiet | 2,801 | 25.2, 11.8 | 80 % | 32 | 0 | 21 | -8.7 | 251 |
| held 10 min | normal | 3,816 | 18.5, 23.0 | 78 % | 8 | 0 | 51 | -16.1 | 400 |
| held 10 min | high | 785 | 12.8, 12.8 | 79 % | 42 | 9 | 22 | -2.3 | 73 |
| EMA 5 min | quiet | 2,801 | 65.8, 23.1 | 92 % | 7 | 0 | 21 | -8.7 | 251 |
| EMA 5 min | normal | 3,816 | 37.0, 46.8 | 89 % | 4 | 0 | 51 | -16.1 | 400 |
| EMA 5 min | high | 785 | 42.2, 27.5 | 82 % | 10 | 0 | 22 | -2.3 | 73 |
| EMA 15 min | quiet | 2,801 | 51.4, 23.1 | 91 % | 8 | 0 | 21 | -8.7 | 251 |
| EMA 15 min | normal | 3,816 | 35.5, 44.5 | 88 % | 4 | 0 | 51 | -16.1 | 400 |
| EMA 15 min | high | 785 | 42.2, 27.5 | 92 % | 8 | 0 | 22 | -2.3 | 73 |
| EMA 30 min | quiet | 2,801 | 56.0, 23.1 | 90 % | 6 | 0 | 21 | -8.7 | 251 |
| EMA 30 min | normal | 3,816 | 36.6, 43.0 | 89 % | 3 | 0 | 51 | -16.1 | 400 |
| EMA 30 min | high | 785 | 49.5, 31.2 | 93 % | 6 | 0 | 22 | -2.3 | 73 |
| OI floor 3 % | quiet | 2,801 | 88.9, 25.7 | 93 % | 3 | 0 | 21 | -8.7 | 251 |
| OI floor 3 % | normal | 3,816 | 48.7, 53.6 | 91 % | 3 | 0 | 51 | -16.1 | 400 |
| OI floor 3 % | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 22 | -2.3 | 73 |
| OI floor 5 % | quiet | 2,801 | 88.9, 25.7 | 93 % | 3 | 0 | 21 | -8.7 | 251 |
| OI floor 5 % | normal | 3,816 | 48.7, 53.6 | 91 % | 3 | 0 | 51 | -16.1 | 400 |
| OI floor 5 % | high | 785 | 67.9, 34.9 | 88 % | 3 | 0 | 22 | -2.3 | 73 |
| OI floor 10 % | quiet | 2,801 | 88.9, 29.8 | 94 % | 3 | 0 | 21 | -8.7 | 251 |
| OI floor 10 % | normal | 3,816 | 48.7, 53.6 | 91 % | 3 | 0 | 51 | -16.1 | 400 |
| OI floor 10 % | high | 785 | 67.9, 12.8 | 86 % | 3 | 0 | 22 | -2.3 | 73 |
| OI ranking | quiet | 2,801 | 34.4, 35.5 | 88 % | 5 | 0 | 21 | -8.7 | 251 |
| OI ranking | normal | 3,816 | 41.1, 54.0 | 83 % | 3 | 0 | 51 | -16.1 | 400 |
| OI ranking | high | 785 | 40.4, 5.5 | 96 % | 6 | - | 22 | -2.3 | 73 |
| hyst 10 % + held 3 | quiet | 2,801 | 33.4, 15.9 | 89 % | 14 | 0 | 21 | -8.7 | 251 |
| hyst 10 % + held 3 | normal | 3,816 | 26.0, 30.6 | 86 % | 6 | 0 | 51 | -16.1 | 400 |
| hyst 10 % + held 3 | high | 785 | 31.2, 23.8 | 90 % | 12 | 2 | 22 | -2.3 | 73 |
| hyst 20 % + held 5 | quiet | 2,801 | 26.2, 14.9 | 86 % | 16 | 0 | 21 | -8.7 | 251 |
| hyst 20 % + held 5 | normal | 3,816 | 20.4, 23.8 | 82 % | 6 | 0 | 51 | -16.1 | 400 |
| hyst 20 % + held 5 | high | 785 | 16.5, 20.2 | 85 % | 26 | 4 | 22 | -2.3 | 73 |
| EMA 5 + hyst 10 % | quiet | 2,801 | 44.2, 22.1 | 92 % | 8 | 0 | 21 | -8.7 | 251 |
| EMA 5 + hyst 10 % | normal | 3,816 | 30.2, 41.5 | 89 % | 4 | 0 | 51 | -16.1 | 400 |
| EMA 5 + hyst 10 % | high | 785 | 31.2, 27.5 | 91 % | 12 | 1 | 22 | -2.3 | 73 |
| EMA 15 + held 3 | quiet | 2,801 | 33.9, 15.9 | 86 % | 15 | 2 | 21 | -8.7 | 251 |
| EMA 15 + held 3 | normal | 3,816 | 26.8, 30.9 | 84 % | 6 | 1 | 51 | -16.1 | 400 |
| EMA 15 + held 3 | high | 785 | 34.9, 20.2 | 90 % | 14 | 2 | 22 | -2.3 | 73 |
| hyst 20 % + held 5 + OI 5 % | quiet | 2,801 | 26.2, 14.9 | 86 % | 16 | 0 | 21 | -8.7 | 251 |
| hyst 20 % + held 5 + OI 5 % | normal | 3,816 | 20.4, 23.8 | 82 % | 6 | 0 | 51 | -16.1 | 400 |
| hyst 20 % + held 5 + OI 5 % | high | 785 | 16.5, 20.2 | 85 % | 26 | 4 | 22 | -2.3 | 73 |
| buffer 0.1 % | quiet | 2,801 | 48.8, 15.9 | 89 % | 8 | 0 | 22 | -9.6 | 244 |
| buffer 0.1 % | normal | 3,816 | 26.8, 34.0 | 87 % | 5 | 0 | 50 | -16.5 | 382 |
| buffer 0.1 % | high | 785 | 56.9, 12.8 | 82 % | 6 | 0 | 22 | -2.3 | 66 |
| buffer 0.25 % | quiet | 2,801 | 43.2, 11.8 | 87 % | 8 | 0 | 22 | -9.9 | 219 |
| buffer 0.25 % | normal | 3,816 | 21.9, 22.6 | 85 % | 4 | 0 | 50 | -16.5 | 357 |
| buffer 0.25 % | high | 785 | 49.5, 9.2 | 81 % | 6 | 0 | 22 | -1.4 | 62 |
| buffer 0.25 % + hyst 20 % | quiet | 2,801 | 11.3, 9.8 | 70 % | 55 | 0 | 22 | -9.6 | 217 |
| buffer 0.25 % + hyst 20 % | normal | 3,816 | 11.3, 11.3 | 72 % | 7 | 0 | 51 | -16.2 | 356 |
| buffer 0.25 % + hyst 20 % | high | 785 | 23.8, 9.2 | 89 % | 21 | 0 | 22 | -0.2 | 61 |
| buffer 0.25 % + held 3 | quiet | 2,801 | 21.6, 9.8 | 76 % | 35 | 2 | 22 | -9.6 | 238 |
| buffer 0.25 % + held 3 | normal | 3,816 | 10.6, 17.7 | 76 % | 9 | 2 | 50 | -16.4 | 362 |
| buffer 0.25 % + held 3 | high | 785 | 27.5, 5.5 | 78 % | 16 | 0 | 22 | -0.2 | 61 |
| buffer 0.25 % + hyst 10 % + held 3 | quiet | 2,801 | 11.3, 9.8 | 71 % | 55 | 0 | 22 | -9.6 | 238 |
| buffer 0.25 % + hyst 10 % + held 3 | normal | 3,816 | 9.8, 13.2 | 71 % | 11 | 2 | 50 | -16.4 | 361 |
| buffer 0.25 % + hyst 10 % + held 3 | high | 785 | 23.8, 5.5 | 88 % | 30 | 0 | 22 | -0.2 | 61 |
| buffer 0.25 % + hyst 20 % + held 5 | quiet | 2,801 | 9.3, 9.8 | 67 % | 63 | 0 | 22 | -9.6 | 240 |
| buffer 0.25 % + hyst 20 % + held 5 | normal | 3,816 | 9.4, 10.9 | 71 % | 10 | 2 | 51 | -16.1 | 364 |
| buffer 0.25 % + hyst 20 % + held 5 | high | 785 | 12.8, 5.5 | 80 % | 94 | 0 | 22 | -0.2 | 67 |

**Best on this sample: buffer 0.25 % + hyst 20 % + held 5** (82 % fewer switches, lag median 1 / p90 10 min, 9 % of lasting changes missed, replay +0.3 bp a trade vs today); it meets the issue's bar (on the median lag).

### Rebuilt walls, 2026-10-07 → 2026-12-19

- 94,657 minutes repriced from the hourly chains, 2026-10-07 → 2026-12-19.
- Why today's rank 1 switched: calls: price crossed the wall 571, GEX swap 1593, fell out of the candidates 0; puts: price crossed the wall 847, GEX swap 1411, fell out of the candidates 0.

| candidate | switches / day (call, put) | fewer | A → B → A | median life (min) | lag median / p90 (min) | missed | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | 32.9, 34.4 | 0 % | 91 % | 4 | 0 / 0 | 0 % | 806 | -9.5 | 6089 |
| hysteresis 10 % | 18.8, 25.6 | 34 % | 90 % | 6 | 0 / 5 | 3 % | 806 | -9.5 | 6089 |
| hysteresis 20 % | 16.2, 23.5 | 41 % | 90 % | 6 | 0 / 10 | 8 % | 806 | -9.5 | 6090 |
| hysteresis 30 % | 14.1, 22.5 | 46 % | 90 % | 6 | 0 / 15 | 11 % | 805 | -9.4 | 6089 |
| held 3 min | 17.3, 18.9 | 46 % | 86 % | 15 | 2 / 2 | 0 % | 803 | -9.4 | 6072 |
| held 5 min | 13.5, 14.3 | 59 % | 83 % | 26 | 4 / 4 | 0 % | 800 | -9.4 | 6058 |
| held 10 min | 9.8, 10.5 | 70 % | 78 % | 44 | 9 / 9 | 0 % | 797 | -9.5 | 6032 |
| EMA 5 min | 21.9, 27.7 | 26 % | 89 % | 8 | 0 / 2 | 0 % | 806 | -9.5 | 6089 |
| EMA 15 min | 19.2, 26.3 | 32 % | 88 % | 8 | 0 / 6 | 0 % | 806 | -9.5 | 6089 |
| EMA 30 min | 18.9, 26.7 | 32 % | 89 % | 7 | 0 / 10 | 0 % | 805 | -9.4 | 6088 |
| OI floor 3 % | 26.5, 32.7 | 12 % | 92 % | 4 | 0 / 0 | 10 % | 797 | -9.4 | 6045 |
| OI floor 5 % | 21.8, 27.4 | 27 % | 93 % | 5 | 0 / 0 | 22 % | 788 | -9.4 | 5986 |
| OI floor 10 % | 10.0, 13.7 | 65 % | 93 % | 6 | 0 / 0 | 53 % | 749 | -9.6 | 5747 |
| OI ranking | 4.9, 8.4 | 80 % | 92 % | 14 | 0 / 0 | 73 % | 677 | -9.2 | 5302 |
| hyst 10 % + held 3 | 12.6, 15.3 | 59 % | 84 % | 20 | 2 / 10 | 3 % | 803 | -9.4 | 6071 |
| hyst 20 % + held 5 | 8.9, 11.2 | 70 % | 81 % | 33 | 4 / 18 | 10 % | 799 | -9.3 | 6056 |
| EMA 5 + hyst 10 % | 15.8, 23.4 | 42 % | 89 % | 8 | 0 / 10 | 3 % | 806 | -9.5 | 6089 |
| EMA 15 + held 3 | 14.1, 16.6 | 54 % | 83 % | 20 | 2 / 8 | 0 % | 802 | -9.3 | 6070 |
| hyst 20 % + held 5 + OI 5 % | 6.7, 9.8 | 75 % | 84 % | 34 | 0 / 13 | 28 % | 782 | -9.3 | 5953 |
| buffer 0.1 % | 23.3, 21.5 | 33 % | 88 % | 9 | 0 / 2 | 0 % | 821 | -9.7 | 5866 |
| buffer 0.25 % | 20.7, 17.0 | 44 % | 87 % | 11 | 0 / 9 | 2 % | 790 | -10.1 | 5610 |
| buffer 0.25 % + hyst 20 % | 5.9, 7.9 | 79 % | 73 % | 60 | 0 / 22 | 10 % | 785 | -10.3 | 5573 |
| buffer 0.25 % + held 3 | 10.3, 10.5 | 69 % | 78 % | 38 | 2 / 7 | 2 % | 805 | -10.2 | 5714 |
| buffer 0.25 % + hyst 10 % + held 3 | 6.1, 7.2 | 80 % | 70 % | 70 | 2 / 17 | 5 % | 800 | -10.1 | 5676 |
| buffer 0.25 % + hyst 20 % + held 5 | 4.5, 5.9 | 84 % | 66 % | 90 | 1 / 24 | 11 % | 810 | -10.1 | 5698 |

**By type of day**

| candidate | day type | minutes | switches / day (call, put) | A → B → A | median life | lag median | trades | net bp / trade | decisions |
|---|---|---|---|---|---|---|---|---|---|
| today (GEX leader) | quiet | 27,061 | 36.5, 27.7 | 92 % | 4 | 0 | 157 | -12.7 | 1523 |
| today (GEX leader) | normal | 51,863 | 33.9, 34.8 | 92 % | 4 | 0 | 496 | -9.2 | 3673 |
| today (GEX leader) | high | 15,733 | 23.6, 44.3 | 89 % | 4 | 0 | 153 | -7.1 | 893 |
| hysteresis 10 % | quiet | 27,061 | 20.9, 17.6 | 92 % | 6 | 0 | 157 | -12.7 | 1523 |
| hysteresis 10 % | normal | 51,863 | 18.7, 25.9 | 90 % | 7 | 0 | 496 | -9.2 | 3673 |
| hysteresis 10 % | high | 15,733 | 15.3, 38.6 | 88 % | 6 | 0 | 153 | -7.1 | 893 |
| hysteresis 20 % | quiet | 27,061 | 18.7, 14.6 | 91 % | 6 | 0 | 157 | -12.7 | 1523 |
| hysteresis 20 % | normal | 51,863 | 15.4, 24.0 | 90 % | 6 | 0 | 496 | -9.2 | 3674 |
| hysteresis 20 % | high | 15,733 | 14.2, 37.2 | 89 % | 6 | 0 | 153 | -7.1 | 893 |
| hysteresis 30 % | quiet | 27,061 | 16.5, 13.7 | 91 % | 6 | 0 | 157 | -12.7 | 1523 |
| hysteresis 30 % | normal | 51,863 | 13.4, 23.1 | 90 % | 7 | 0 | 495 | -9.1 | 3673 |
| hysteresis 30 % | high | 15,733 | 12.3, 35.4 | 89 % | 6 | 0 | 153 | -7.1 | 893 |
| held 3 min | quiet | 27,061 | 18.8, 14.4 | 87 % | 15 | 2 | 156 | -12.6 | 1514 |
| held 3 min | normal | 51,863 | 18.0, 19.8 | 86 % | 15 | 2 | 495 | -9.1 | 3669 |
| held 3 min | high | 15,733 | 12.2, 23.8 | 82 % | 19 | 2 | 152 | -7.0 | 889 |
| held 5 min | quiet | 27,061 | 14.0, 10.7 | 84 % | 25 | 4 | 154 | -12.6 | 1506 |
| held 5 min | normal | 51,863 | 14.1, 14.9 | 83 % | 26 | 4 | 494 | -9.1 | 3665 |
| held 5 min | high | 15,733 | 10.8, 18.2 | 79 % | 27 | 4 | 152 | -7.0 | 887 |
| held 10 min | quiet | 27,061 | 10.1, 7.3 | 79 % | 49 | 0 | 153 | -13.4 | 1492 |
| held 10 min | normal | 51,863 | 10.2, 10.7 | 79 % | 44 | 9 | 494 | -9.2 | 3663 |
| held 10 min | high | 15,733 | 7.9, 15.0 | 75 % | 42 | 9 | 150 | -6.6 | 877 |
| EMA 5 min | quiet | 27,061 | 25.3, 20.3 | 90 % | 8 | 0 | 157 | -12.7 | 1523 |
| EMA 5 min | normal | 51,863 | 22.0, 28.4 | 89 % | 8 | 0 | 496 | -9.2 | 3673 |
| EMA 5 min | high | 15,733 | 15.6, 38.3 | 88 % | 7 | 0 | 153 | -7.1 | 893 |
| EMA 15 min | quiet | 27,061 | 22.4, 18.1 | 89 % | 8 | 0 | 157 | -12.7 | 1523 |
| EMA 15 min | normal | 51,863 | 18.9, 26.9 | 88 % | 8 | 0 | 496 | -9.2 | 3673 |
| EMA 15 min | high | 15,733 | 14.5, 38.3 | 87 % | 6 | 0 | 153 | -7.1 | 893 |
| EMA 30 min | quiet | 27,061 | 22.3, 18.4 | 89 % | 7 | 0 | 157 | -12.7 | 1523 |
| EMA 30 min | normal | 51,863 | 18.5, 27.3 | 89 % | 7 | 0 | 496 | -9.2 | 3673 |
| EMA 30 min | high | 15,733 | 14.5, 38.8 | 89 % | 5 | 0 | 152 | -6.5 | 892 |
| OI floor 3 % | quiet | 27,061 | 31.9, 27.1 | 92 % | 4 | 0 | 153 | -12.3 | 1506 |
| OI floor 3 % | normal | 51,863 | 26.0, 32.8 | 93 % | 4 | 0 | 492 | -9.3 | 3647 |
| OI floor 3 % | high | 15,733 | 18.9, 41.7 | 89 % | 5 | 0 | 152 | -6.5 | 892 |
| OI floor 5 % | quiet | 27,061 | 25.1, 20.4 | 93 % | 5 | 0 | 148 | -12.6 | 1482 |
| OI floor 5 % | normal | 51,863 | 21.7, 27.3 | 94 % | 5 | 0 | 489 | -9.3 | 3615 |
| OI floor 5 % | high | 15,733 | 16.3, 39.8 | 90 % | 5 | 0 | 151 | -6.6 | 889 |
| OI floor 10 % | quiet | 27,061 | 16.8, 8.2 | 93 % | 5 | 0 | 157 | -12.7 | 1523 |
| OI floor 10 % | normal | 51,863 | 7.9, 12.7 | 92 % | 7 | 0 | 465 | -9.4 | 3469 |
| OI floor 10 % | high | 15,733 | 5.5, 26.4 | 94 % | 6 | 0 | 127 | -6.6 | 755 |
| OI ranking | quiet | 27,061 | 11.0, 6.7 | 94 % | 8 | 0 | 131 | -13.5 | 1386 |
| OI ranking | normal | 51,863 | 2.6, 7.9 | 90 % | 25 | 0 | 427 | -8.7 | 3180 |
| OI ranking | high | 15,733 | 1.6, 13.2 | 91 % | 12 | 0 | 119 | -6.2 | 736 |
| hyst 10 % + held 3 | quiet | 27,061 | 13.1, 9.9 | 86 % | 19 | 0 | 156 | -12.6 | 1514 |
| hyst 10 % + held 3 | normal | 51,863 | 13.1, 16.2 | 85 % | 20 | 2 | 495 | -9.1 | 3668 |
| hyst 10 % + held 3 | high | 15,733 | 10.1, 21.7 | 82 % | 22 | 2 | 152 | -7.0 | 889 |
| hyst 20 % + held 5 | quiet | 27,061 | 9.0, 7.2 | 80 % | 38 | 0 | 154 | -12.6 | 1506 |
| hyst 20 % + held 5 | normal | 51,863 | 9.1, 11.6 | 82 % | 32 | 4 | 493 | -9.0 | 3663 |
| hyst 20 % + held 5 | high | 15,733 | 8.1, 17.2 | 80 % | 28 | 4 | 152 | -7.0 | 887 |
| EMA 5 + hyst 10 % | quiet | 27,061 | 18.3, 15.2 | 90 % | 8 | 0 | 157 | -12.7 | 1523 |
| EMA 5 + hyst 10 % | normal | 51,863 | 15.4, 24.0 | 89 % | 9 | 0 | 496 | -9.2 | 3673 |
| EMA 5 + hyst 10 % | high | 15,733 | 12.7, 35.2 | 88 % | 8 | 0 | 153 | -7.1 | 893 |
| EMA 15 + held 3 | quiet | 27,061 | 15.3, 11.0 | 85 % | 20 | 2 | 156 | -12.6 | 1514 |
| EMA 15 + held 3 | normal | 51,863 | 14.4, 17.8 | 84 % | 20 | 2 | 495 | -9.1 | 3668 |
| EMA 15 + held 3 | high | 15,733 | 10.9, 22.5 | 80 % | 21 | 2 | 151 | -6.5 | 888 |
| hyst 20 % + held 5 + OI 5 % | quiet | 27,061 | 7.3, 6.3 | 83 % | 41 | 0 | 145 | -12.5 | 1465 |
| hyst 20 % + held 5 + OI 5 % | normal | 51,863 | 6.4, 9.8 | 84 % | 34 | 0 | 487 | -9.1 | 3607 |
| hyst 20 % + held 5 + OI 5 % | high | 15,733 | 6.8, 15.7 | 82 % | 28 | 4 | 150 | -6.6 | 881 |
| buffer 0.1 % | quiet | 27,061 | 22.6, 17.9 | 88 % | 9 | 0 | 160 | -12.7 | 1408 |
| buffer 0.1 % | normal | 51,863 | 25.3, 21.9 | 88 % | 8 | 0 | 505 | -9.5 | 3602 |
| buffer 0.1 % | high | 15,733 | 17.8, 26.4 | 85 % | 10 | 0 | 156 | -7.1 | 856 |
| buffer 0.25 % | quiet | 27,061 | 20.2, 14.7 | 89 % | 9 | 0 | 143 | -13.2 | 1309 |
| buffer 0.25 % | normal | 51,863 | 22.5, 17.6 | 87 % | 10 | 0 | 499 | -10.0 | 3520 |
| buffer 0.25 % | high | 15,733 | 15.4, 18.8 | 82 % | 14 | 0 | 148 | -7.5 | 781 |
| buffer 0.25 % + hyst 20 % | quiet | 27,061 | 5.1, 5.0 | 75 % | 90 | 0 | 143 | -13.3 | 1294 |
| buffer 0.25 % + hyst 20 % | normal | 51,863 | 6.1, 8.1 | 72 % | 60 | 0 | 495 | -10.1 | 3501 |
| buffer 0.25 % + hyst 20 % | high | 15,733 | 6.8, 12.4 | 77 % | 39 | 0 | 147 | -7.7 | 778 |
| buffer 0.25 % + held 3 | quiet | 27,061 | 9.5, 8.6 | 81 % | 45 | 2 | 153 | -13.2 | 1342 |
| buffer 0.25 % + held 3 | normal | 51,863 | 11.4, 10.9 | 77 % | 37 | 2 | 501 | -10.2 | 3552 |
| buffer 0.25 % + held 3 | high | 15,733 | 8.1, 12.5 | 73 % | 37 | 2 | 151 | -7.5 | 820 |
| buffer 0.25 % + hyst 10 % + held 3 | quiet | 27,061 | 4.7, 4.8 | 69 % | 106 | 0 | 153 | -13.0 | 1317 |
| buffer 0.25 % + hyst 10 % + held 3 | normal | 51,863 | 6.7, 7.6 | 69 % | 64 | 2 | 497 | -10.0 | 3540 |
| buffer 0.25 % + hyst 10 % + held 3 | high | 15,733 | 6.0, 10.1 | 72 % | 54 | 2 | 150 | -7.7 | 819 |
| buffer 0.25 % + hyst 20 % + held 5 | quiet | 27,061 | 3.4, 3.9 | 60 % | 122 | 0 | 154 | -13.2 | 1327 |
| buffer 0.25 % + hyst 20 % + held 5 | normal | 51,863 | 5.1, 5.9 | 67 % | 83 | 3 | 498 | -9.9 | 3537 |
| buffer 0.25 % + hyst 20 % + held 5 | high | 15,733 | 4.7, 9.2 | 70 % | 62 | 4 | 158 | -7.7 | 834 |

**Best on this sample: OI ranking** (80 % fewer switches, lag median 0 / p90 0 min, 73 % of lasting changes missed, replay +0.3 bp a trade vs today); it meets the issue's bar (on the median lag).

<!-- stable-walls:end -->

> **Note (2026-12-23):** the full run's replay columns used the replay's defaults after #262 (re-entries on), the same for every candidate, so the comparison between candidates holds.
