# The last target follows the flow; exit on reversal (#248, E4 §6, PRD v3.28)

**Question.** Would two exits the owner described on 2026-12-23 have paid, net of fees?

1. **The flow-trailed last target.** While the trade's side leads the aggression and no 5-minute candle has come back to EMA 9, the last target steps outward each time the price comes within k × the 5-minute ATR of it: range low → the wall → range top → the next wall's range low → and on. This is not the runner.
2. **The exit on reversal.** At a 5-minute close, three conditions together close the **whole trade**, every open slice and the runner (the owner, 2026-12-23): (a) an aggression balance against the trade, or a run of opposing-balance candles while the price still extends; (b) the price stretched from EMA 9 and SMA 20 by m × ATR; (c) the price near a daily sigma level from the 00:00 UTC open.

**Status: shadow only, and these are SAMPLE results.** The bot journals both exits next to the live trade (`shadow exit`, `setup` "flow exit"); no order comes from them. The tables below come from a **sample**: the last two weeks of rebuilt walls (2026-12-06 → 12-19, split at 12-13) and **one year** of Binance candles (2025-12 → 2026-11, calibrated on 2025-12 → 2026-07, held out 2026-08 → 11). The full run (72 months, all the rebuilt walls) is a command for the night (below). Nothing here is enough to promote either rule.

## What the sample says

- **The trail almost never comes into play in the replay.** In two weeks of the bot's playbook (69 trades) the price reached the next wall range on very few trades: the trail stepped 1-3 times in all. The playbook's trades end at the stop, the first fee-paying exit or X4 long before X5. The variants differ by less than 0.5 bp a trade, inside a 95 % CI of about ±10 bp. This replay cannot tell whether the trail pays; the full run (2026-10-07 → 12-19) will have about five times the trades, still few at X5.
- **The trail starts nearer than today's exit.** Today the last exit rests at X5's **far** edge (its top, for a long); the owner's ladder starts at the **near** edge (range low). Without strong flow the trailed target is hit at the range low, which pays less than today when the move would have reached the top. The replay therefore also shows "trail from the top" (the same ladder from today's resting price). In the sample it equals today (no step).
- **The reversal rarely fires and adds little on the impulses.** On the Binance impulses the calibrated rule fired on 11 of 407 runs (calibration) and 7 of 189 (held out), for **+0.7 bp and +1.0 bp a run** over the base exit (the close back through EMA 9). After a fired reversal the run still went on by about 2 ATR on average: the rule exits early. With the issue's thresholds (balance 0.5, run 3, stretch 2 ATR, band 0.35) it fired once in the held-out months. In the wall replay it fired once in two weeks.
- **Strong flow carries the move on, but only a little.** At the closes of the impulse runs, P(price goes 0.5 ATR further within 30 min) is about 72 % when the flow is strong and about 70-71 % otherwise (+2.4 pp held out with the chosen half-life 300 s and share ≥ 0.52). The flow signal is real but weak; it is not a reason to hold a target out on its own.
- **Where impulses end.** The median impulse run is 0.2 sigma (1.5-1.7 ATR) and ends about +0.65 sigma from the open, +3.5 ATR above SMA 20. Runs past +2 sigma are rare (about 12 %); 2026-12-22's +3.3 sigma was an outlier, so a sigma band around whole levels catches few reversals.

## 2026-12-22, 20:00-22:45 UTC (17:00-19:45 BRT)

The bot was offline (#242), so this replay is the only record. A long open at the 20:00 close (45,404) in the call range 45,364-45,636 has its last target X5 at 45,862-46,138; **today's exit would rest at 46,138**.

- **The trail.** On the 20:25 impulse candle (+3.79 M, +1,013 USD) the flow was strong (share 0.61, the previous candle above EMA 9) and the price ran through the ladder within three minutes: 45,862 → 46,000 → 46,138 → 46,360 → 46,500 → 46,640, then 46,859 (20:30), 47,000 (20:41) and 47,141 → 47,358 (20:52), each rung as the price came within half an ATR of it, with the new call walls read at each 5-minute close. At 21:06:30 the decayed share had slipped to 0.51, under the 0.52 threshold, and the price touched 47,358: **the trailed target exits at 47,358, +1,220 USD over today's 46,138**. The move went on to 49,559: the trail lost it on a short lull in buying, not on a return to EMA 9 (the lows stayed 200-500 above it).
- **One strong opposing candle is not a reversal** (the issue's scenario, the 21:15 candle, closed 21:20): -2.99 M, 0.36 × the average volume, +1.73 sigma, close − EMA 9 = +1.09 ATR. The stretch (b) fails and the single-candle balance (a) is under both thresholds: no exit.
- **The reversal at the stretch** (the 22:20 candle, closed 22:25): three candles against (-3.55, -2.03, -0.61 M) while the close rose 48,414 → 49,276, +3.33 sigma, close − EMA 9 = +2.49 ATR, − SMA 20 = +4.52 ATR. With the issue's thresholds **the reversal fires at the 22:25 close, 49,276** (a tick under it as a market exit), and it closes every slice still open, the runner included. **With the calibrated thresholds (run 2, stretch 1.5) it fires one candle earlier, at the 22:20 close, 48,958**: two candles against while the price rose are enough there. The calibration chose run 2 on 11 firings in a year of Binance data; that is too few to prefer it to the owner's three candles. The full run decides.

## Method

- **The rules** are `src/agentic_daytrade_lab/shadow/flow_exits.py` (pure): the ladder, the trail step, the strong-flow test, the reversal's inputs and decision. The live shadow (`shadow/flow_exits_live.py`), the replay and this walk-through all call them.
- **Strong flow:** the trade's side's share of the decayed buy + sell volume (30 s candles, half-life h) ≥ s, and the last closed 5-minute candle's low above EMA 9 **as it stood when that candle opened** (a short mirrors). With EMA 9 at the candle's close, the impulse candle itself (20:25 on 12-22: low 45,530, EMA 9 at its close 45,645) would count as a return to EMA 9 and stop the trail on the very candle it is meant for.
- **The balance** is a ratio of the 5-minute candle's buy − sell volume to the average volume of the 20 candles before, so one threshold reads Deribit's USD and Binance's USDT alike.
- **The wall replay** (`research/flow_exits.py`, `FlowExitReplay`) is the bot's playbook replay (#198) with the rules applied to the trade: the last exit rests at the trailed target; the trail steps before each 30 s bar's fills on the flow known at the close before (the bot reads every second, so it steps before a touch); X5's 30-second exception is skipped while the flow is strong; a fired reversal closes every slice and the runner at the close less a tick, taker fee. Fills, fees and limits are the replay's (#198): maker 0 % on resting exits, taker 0.05 % elsewhere. The daily sigma is open × DVOL / √365 (the live shadow reads the 0DTE ATM IV from the `sigma` store, which starts in December 2026).
- **The impulses** (Binance BTCUSDT 5-minute klines from data.binance.vision with the taker-buy volume; the imported `binance-spot` candles have no aggressor side, so the study downloads them to `binance-spot-taker`): a candle with a range ≥ sigma/4, a taker imbalance ≥ 0.15 and a close beyond the last 12 candles. Its run ends at the first close back through EMA 9 (at most a day). Each run is a trade from the impulse's close, its stop at the candle's far side, out at the close back through EMA 9 (base) or at the reversal (rule), 10 bp of fees.
- **Calibration:** the reversal's grid (balance 0.3/0.5/0.8 × run 2/3 × stretch 1.5/2/2.5/3 ATR × band 0.2/0.35/0.5 sigma) by the mean net gain over the base, among points that fire at least 10 times (or 2 % of the runs), on the earlier months; the trail's half-life (150/300/900 s) and share (0.52/0.55/0.6) by the continuation lift; k (0.25/0.5/1 ATR) on the replay's first half. Then once on the held-out part, split by session and cycle phase (`research/cycle_label.py`).
- **Limits of the sample:** two weeks of walls, a year of Binance in one regime (bear and recovery only), a calibration on 7-18 firings. The gamma-regime split needs the wall data and is left to the full run.

## Proposals for the owner (tier 2: your decision)

1. **Keep both rules in shadow.** The sample shows no measurable gain and no harm; the live journal will show how often the trail and the reversal would act on the bot's own trades.
2. **Run the full replay tonight** (commands below) before any decision; it brings 72 months of impulses and ten weeks of walls.
3. **Decide the trail's first rung**: the near edge (your words) or today's far edge. The near edge gives back up to a range width when the flow is weak at the touch.
4. **The reversal's run of candles**: keep three (your 2026-12-22 reading) unless the full run's calibration chooses two on enough firings.

## Full-run commands (night)

```bash
# Deribit DVOL back to 2021 (the sigma of the older Binance years; replaces the file with a superset)
nice -n 19 adl-research dvol --days 2200
# Binance 5-minute klines with the taker-buy volume, 72 months (public files, one request a month)
nice -n 19 adl-research binance-taker --from 2020-12 --to 2026-11
# the study: every rebuilt wall day, 72 months of impulses, the 2026-12-22 walk-through
mkdir -p /tmp/adl-case && for p in candles/interval=5m/instrument=BTC-PERPETUAL/date=2026-12-20 \
  candles/interval=5m/instrument=BTC-PERPETUAL/date=2026-12-21 candles/interval=5m/instrument=BTC-PERPETUAL/date=2026-12-22 \
  candles/interval=30s/instrument=BTC-PERPETUAL/date=2026-12-22 sigma/BTC/2026-12-22.parquet walls/BTC/2026-12-22.parquet; do
  mkdir -p "/tmp/adl-case/$(dirname $p)"; docker cp "adl-btc-monitor-1:/app/data/$p" "/tmp/adl-case/$p"; done
nice -n 19 adl-research flow-exits --replay-from 2026-10-07 --replay-split 2026-11-26 --replay-to 2026-12-19 \
  --binance-from 2020-12 --binance-split 2024-12 --binance-to 2026-11 --case-root /tmp/adl-case \
  --report docs/research/flow-trailed-exits.md
```

## Results

<!-- results:start -->
**Sample**: wall replay 2026-12-06 -> 2026-12-19; Binance 2025-12 -> 2026-11 (calibration before 2026-08, held out from it); generated 2026-12-23.

## Impulse moves (Binance 5-minute candles, taker-buy volume)

596 impulses in 365 days (1.63 a day): a 5-minute candle with a range >= sigma/4, a taker imbalance >= 0.15 and a close beyond the last 12 candles; 407 for calibration, 189 held out.

| | n | run sigma (median, p75, p90) | run ATR (median, p90) | bars to the extreme (median) | ends at sigma (median) | ends at SMA 20 + ATR (median) |
|---|---|---|---|---|---|---|
| all | 596 | 0.18, 0.42, 0.71 | 1.5, 6.8 | 3 | +0.68 | +3.5 |
| held out | 189 | 0.22, 0.46, 0.81 | 1.7, 6.9 | 3 | +0.65 | +3.5 |
| session: Asia 00-08 | 124 | 0.23, 0.46, 0.73 | 1.9, 6.8 | 4 | +0.70 | +3.9 |
| session: Europe 08-13 | 90 | 0.14, 0.42, 0.75 | 1.4, 7.8 | 2 | +0.69 | +3.8 |
| session: US 13-21 | 317 | 0.18, 0.41, 0.68 | 1.4, 5.7 | 3 | +0.65 | +3.4 |
| session: late US 21-24 | 65 | 0.19, 0.38, 0.70 | 1.7, 8.6 | 3 | +0.80 | +3.8 |
| phase: bear | 457 | 0.17, 0.40, 0.68 | 1.5, 6.6 | 3 | +0.69 | +3.5 |
| phase: recovery | 139 | 0.22, 0.47, 0.81 | 1.7, 6.9 | 3 | +0.65 | +3.4 |

Where the runs end, in sigma from the 00:00 UTC open (on the trade's side, all impulses): -1.0sigma 10, -0.5sigma 37, +0.0sigma 95, +0.5sigma 171, +1.0sigma 131, +1.5sigma 65, +2.0sigma 35, +2.5sigma 17, +3.0sigma 12, +3.5sigma 5, +4.0sigma 4

## The reversal exit on the impulses

Each impulse as a trade from its close, its stop at the candle's far side, out at the first close back through EMA 9 (the base) or at the reversal's close when it fires first; net of 10 bp of taker fees.

Calibration (earlier months), the 8 best grid points by gain:

| balance x vol | run | stretch ATR | sigma band | fired | base bp | with reversal bp | gain bp | capture base -> rule | run left after (ATR) |
|---|---|---|---|---|---|---|---|---|---|
| 0.8 | 2 | 1.5 | 0.35 | 11/407 | -12.5 | -11.9 | +0.68 | -0.04 -> -0.03 | +1.86 |
| 0.8 | 3 | 1.5 | 0.5 | 11/407 | -12.5 | -11.9 | +0.66 | -0.04 -> -0.03 | +1.69 |
| 0.3 | 2 | 1.5 | 0.2 | 13/407 | -12.5 | -11.9 | +0.61 | -0.04 -> -0.03 | +1.65 |
| 0.3 | 3 | 1.5 | 0.2 | 13/407 | -12.5 | -11.9 | +0.61 | -0.04 -> -0.03 | +1.65 |
| 0.5 | 2 | 1.5 | 0.35 | 15/407 | -12.5 | -12.0 | +0.54 | -0.04 -> -0.03 | +2.00 |
| 0.8 | 3 | 1.5 | 0.35 | 7/407 | -12.5 | -12.0 | +0.53 | -0.04 -> -0.03 | +1.74 |
| 0.8 | 2 | 1.5 | 0.5 | 18/407 | -12.5 | -12.0 | +0.53 | -0.04 -> -0.03 | +2.10 |
| 0.3 | 2 | 2 | 0.5 | 18/407 | -12.5 | -12.0 | +0.52 | -0.04 -> -0.03 | +1.93 |

Chosen: Grid(balance=0.8, run=2, stretch=1.5, band=0.35). Held out:

| balance x vol | run | stretch ATR | sigma band | fired | base bp | with reversal bp | gain bp | capture base -> rule | run left after (ATR) |
|---|---|---|---|---|---|---|---|---|---|
| 0.8 | 2 | 1.5 | 0.35 | 7/189 | -3.9 | -3.0 | +0.96 | 0.08 -> 0.10 | +2.16 |
| 0.5 | 3 | 2 | 0.35 | 1/189 | -3.9 | -3.6 | +0.37 | 0.08 -> 0.09 | +3.75 | ← the issue's scenarios' values

Held out, by session and cycle phase (the chosen reversal):

| | n | fired | base bp | with reversal bp | gain bp |
|---|---|---|---|---|---|
| session: Asia 00-08 | 33 | 0 | +5.5 | +5.5 | +0.00 |
| session: Europe 08-13 | 34 | 2 | +14.7 | +17.4 | +2.71 |
| session: US 13-21 | 103 | 4 | -12.3 | -11.6 | +0.72 |
| session: late US 21-24 | 19 | 1 | -8.4 | -7.6 | +0.80 |
| phase: bear | 50 | 2 | -4.7 | -2.0 | +2.71 |
| phase: recovery | 139 | 5 | -3.6 | -3.3 | +0.33 |

## The trail's flow: does strong flow carry the move on?

At each close of each run: P(the price goes k ATR further within 30 minutes) when the trade's side has the decayed share >= s and the candle did not come back to EMA 9 (strong), against the other closes.

| half-life | share >= | k ATR | strong n | P strong | other n | P other | lift |
|---|---|---|---|---|---|---|---|
| 150 s | 0.52 | 0.5 | 2,190 | 72.4 % | 1,698 | 70.4 % | +2.0 pp |
| 150 s | 0.55 | 0.5 | 1,782 | 71.9 % | 2,106 | 71.3 % | +0.6 pp |
| 150 s | 0.6 | 0.5 | 1,133 | 71.3 % | 2,755 | 71.7 % | -0.3 pp |
| 300 s | 0.52 | 0.5 | 2,462 | 72.4 % | 1,426 | 70.1 % | +2.4 pp |
| 300 s | 0.55 | 0.5 | 2,017 | 72.3 % | 1,871 | 70.8 % | +1.5 pp |
| 300 s | 0.6 | 0.5 | 1,155 | 71.4 % | 2,733 | 71.6 % | -0.2 pp |
| 900 s | 0.52 | 0.5 | 2,821 | 72.0 % | 1,067 | 70.4 % | +1.6 pp |
| 900 s | 0.55 | 0.5 | 2,243 | 72.4 % | 1,645 | 70.3 % | +2.1 pp |
| 900 s | 0.6 | 0.5 | 1,063 | 72.1 % | 2,825 | 71.4 % | +0.7 pp |

Chosen on the calibration months: half-life 300 s, share >= 0.52. Held out:

| half-life | share >= | k ATR | strong n | P strong | other n | P other | lift |
|---|---|---|---|---|---|---|---|
| 300 s | 0.52 | 0.5 | 1,145 | 73.2 % | 688 | 70.8 % | +2.4 pp |


## The playbook replay on the rebuilt walls (#198)

The trail's k on 2026-12-06 -> 2026-12-12: k 0.25: -35.918 mBTC (34 trades), k 0.5: -35.918 mBTC (34 trades), k 1: -35.918 mBTC (34 trades); chosen k = 0.5.

**all days** (net of fees: maker 0 % on the resting exits, taker 0.05 % elsewhere):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today | 69 | 39 | -0.30 (-0.48, -0.12) | -11.5 (-21.4, -1.6) | -2.6 | -20.6 | 0.39 | 32 % | 41 % | 1.9 |
| trail | 69 | 39 | -0.30 (-0.48, -0.12) | -11.5 (-21.4, -1.7) | -2.7 | -20.6 | 0.39 | 32 % | 41 % | 1.9 |
| reversal | 67 | 37 | -0.33 (-0.49, -0.17) | -13.4 (-22.0, -4.7) | -4.4 | -22.1 | 0.34 | 31 % | 39 % | 1.9 |
| both | 67 | 37 | -0.33 (-0.49, -0.17) | -13.4 (-22.1, -4.8) | -4.5 | -22.1 | 0.34 | 31 % | 39 % | 1.9 |
| trail from the top | 69 | 39 | -0.30 (-0.48, -0.12) | -11.5 (-21.4, -1.6) | -2.6 | -20.6 | 0.39 | 32 % | 41 % | 1.9 |

| variant | trades | P&L (mBTC) | trail steps | reversals (runner open) |
|---|---|---|---|---|
| today | 69 | -72.444 | 0 | 0 (0) |
| trail | 69 | -72.749 | 3 | 0 (0) |
| reversal | 67 | -72.435 | 0 | 1 (0) |
| both | 67 | -72.740 | 1 | 1 (0) |
| trail from the top | 69 | -72.444 | 0 | 0 (0) |

**held out (from the split)** (net of fees: maker 0 % on the resting exits, taker 0.05 % elsewhere):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today | 35 | 49 | -0.24 (-0.45, -0.04) | -8.9 (-19.1, +1.3) | -0.2 | -8.6 | 0.40 | 20 % | 49 % | 2.0 |
| trail | 35 | 49 | -0.25 (-0.45, -0.04) | -9.0 (-19.1, +1.1) | -0.4 | -8.6 | 0.40 | 20 % | 49 % | 2.0 |
| reversal | 35 | 49 | -0.24 (-0.45, -0.04) | -8.9 (-19.1, +1.3) | -0.2 | -8.6 | 0.40 | 20 % | 49 % | 2.0 |
| both | 35 | 49 | -0.25 (-0.45, -0.04) | -9.0 (-19.1, +1.1) | -0.4 | -8.6 | 0.40 | 20 % | 49 % | 2.0 |
| trail from the top | 35 | 49 | -0.24 (-0.45, -0.04) | -8.9 (-19.1, +1.3) | -0.2 | -8.6 | 0.40 | 20 % | 49 % | 2.0 |

| variant | trades | P&L (mBTC) | trail steps | reversals (runner open) |
|---|---|---|---|---|
| today | 35 | -36.525 | 0 | 0 (0) |
| trail | 35 | -36.831 | 1 | 0 (0) |
| reversal | 35 | -36.525 | 0 | 0 (0) |
| both | 35 | -36.831 | 1 | 0 (0) |
| trail from the top | 35 | -36.525 | 0 | 0 (0) |

Reversal exits in the replay (both):

| time | balance ratio | run | close-EMA 9 ATR | sigma | runner |
|---|---|---|---|---|---|
| 2026-12-10 01:45 | 0.05 | 2 | 1.914 | 0.697 | False |

## 2026-12-22 20:00-22:45 UTC, step by step

### With the issue's thresholds (balance 0.5, run 3, stretch 2 ATR, band 0.35)

sigma from the 00:00 UTC open 44,997, sd 1,285.7. The walls at 20:00: call ranges 45,364-45,636, 45,862-46,138, 46,360-46,640. A long open at 45,404.0 (the 20:00 close) in the range 45,364-45,636: its last target X5 is 45,862-46,138 (today's exit rests at its top, 46,138).

| close (UTC) | close | balance (M) | ratio | run | close-EMA 9 (ATR) | close-SMA 20 (ATR) | sigma | low-EMA 9 before | share | trail target | steps in the 5 minutes | reversal (a b c) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20:05 | 45,400 | -0.30 | +0.05 | 2 | +0.67 | +1.46 | +0.31 | +78 | +0.47 | range low 45,862 | - | · · · |
| 20:10 | 45,472 | +0.33 | -0.06 | 0 | +1.09 | +1.97 | +0.37 | +51 | +0.51 | range low 45,862 | - | · · · |
| 20:15 | 45,413 | +0.43 | -0.08 | 0 | +0.41 | +1.28 | +0.32 | +46 | +0.53 | range low 45,862 | - | · · · |
| 20:20 | 45,472 | +0.77 | -0.15 | 0 | +0.80 | +1.76 | +0.37 | +26 | +0.57 | range low 45,862 | - | · · · |
| 20:25 | 45,529 | +1.61 | -0.33 | 0 | +1.08 | +2.17 | +0.41 | +64 | +0.61 | range low 45,862 | - | · · · |
| 20:30 | 46,550 | +3.79 | -0.79 | 0 | +5.26 | +6.83 | +1.21 | +112 | +0.61 | range top 46,640 | 20:26:00 45,862->46,000; 20:26:30 46,000->46,138; 20:27:30 46,138->46,360; 20:28:30 46,360->46,500; 20:29:00 46,500->46,640 | · b c |
| 20:35 | 46,378 | +0.42 | -0.08 | 0 | +3.22 | +5.20 | +1.07 | +621 | +0.55 | range low 46,859 | 20:30:30 46,640->46,859 | · b c |
| 20:40 | 46,462 | +2.02 | -0.35 | 0 | +2.93 | +5.29 | +1.14 | +481 | +0.57 | range low 46,859 | - | · b c |
| 20:45 | 46,724 | +3.83 | -0.64 | 0 | +3.17 | +5.73 | +1.34 | +502 | +0.62 | wall 47,000 | 20:41:30 46,859->47,000 | · b c |
| 20:50 | 46,694 | +1.13 | -0.18 | 0 | +2.38 | +5.13 | +1.32 | +423 | +0.61 | wall 47,000 | - | · b c |
| 20:55 | 47,024 | -0.40 | +0.06 | 1 | +3.03 | +5.95 | +1.58 | +476 | +0.53 | range low 47,358 | 20:51:30 47,000->47,141; 20:52:00 47,141->47,358 | · b · |
| 21:00 | 47,027 | +1.19 | -0.17 | 0 | +2.42 | +5.51 | +1.58 | +466 | +0.55 | range low 47,358 | - | · b · |
| 21:05 | 47,152 | -0.34 | +0.05 | 1 | +2.30 | +5.42 | +1.68 | +327 | +0.51 | range low 47,358 | - | · b c |
| 21:10 | 47,225 | +0.91 | -0.12 | 0 | +2.08 | +5.26 | +1.73 | +491 | +0.52 | range low 47,358 (hit) | 21:06:30 **hit 47,358** | · b c |
| 21:15 | 47,430 | +0.13 | -0.02 | 0 | +2.31 | +5.51 | +1.89 | +463 | +0.51 | range low 47,358 (hit) | - | · b c |
| 21:20 | 47,220 | -2.99 | +0.36 | 1 | +1.09 | +4.04 | +1.73 | +215 | +0.45 | range low 47,358 (hit) | - | · · c |
| 21:25 | 47,604 | +1.87 | -0.22 | 0 | +2.00 | +4.82 | +2.03 | +264 | +0.52 | range low 47,358 (hit) | - | · · c |
| 21:30 | 47,764 | +2.72 | -0.31 | 0 | +2.04 | +4.83 | +2.15 | +471 | +0.55 | range low 47,358 (hit) | - | · b c |
| 21:35 | 47,756 | -2.20 | +0.24 | 1 | +1.61 | +4.40 | +2.15 | +516 | +0.48 | range low 47,358 (hit) | - | · · c |
| 21:40 | 47,650 | -0.53 | +0.05 | 2 | +0.99 | +3.66 | +2.06 | +288 | +0.47 | range low 47,358 (hit) | - | · · c |
| 21:45 | 47,709 | -0.18 | +0.02 | 3 | +1.01 | +3.56 | +2.11 | +212 | +0.47 | range low 47,358 (hit) | - | · · c |
| 21:50 | 47,691 | +0.62 | -0.06 | 0 | +0.77 | +3.12 | +2.10 | +211 | +0.52 | range low 47,358 (hit) | - | · · c |
| 21:55 | 48,043 | +2.62 | -0.27 | 0 | +1.66 | +3.79 | +2.37 | +183 | +0.58 | range low 47,358 (hit) | - | · · · |
| 22:00 | 47,995 | -0.39 | +0.04 | 1 | +1.17 | +3.10 | +2.33 | +303 | +0.53 | range low 47,358 (hit) | - | · · c |
| 22:05 | 48,287 | -0.66 | +0.06 | 2 | +1.75 | +3.53 | +2.56 | +234 | +0.49 | range low 47,358 (hit) | - | · · · |
| 22:10 | 48,414 | +2.95 | -0.28 | 0 | +1.80 | +3.72 | +2.66 | +410 | +0.58 | range low 47,358 (hit) | - | · · c |
| 22:15 | 48,616 | -3.55 | +0.35 | 1 | +1.92 | +3.80 | +2.81 | +360 | +0.46 | range low 47,358 (hit) | - | · · c |
| 22:20 | 48,958 | -2.03 | +0.20 | 2 | +2.39 | +4.39 | +3.08 | +454 | +0.45 | range low 47,358 (hit) | - | · b c |
| 22:25 | 49,276 | -0.61 | +0.06 | 3 | +2.49 | +4.52 | +3.33 | +548 | +0.47 | range low 47,358 (hit) | - | **FIRES** a b c |

The reversal fires at the 22:25 close, 49,276.5: reversal: exit the whole trade: balance -0.61 M against the trade (0.06x the average volume), 3 candles against while the price extended; close-EMA 9 +2.49 ATR, close-SMA 20 +4.52 ATR; sigma +3.33 (level 3).


### With the calibrated thresholds

sigma from the 00:00 UTC open 44,997, sd 1,285.7. The walls at 20:00: call ranges 45,364-45,636, 45,862-46,138, 46,360-46,640. A long open at 45,404.0 (the 20:00 close) in the range 45,364-45,636: its last target X5 is 45,862-46,138 (today's exit rests at its top, 46,138).

| close (UTC) | close | balance (M) | ratio | run | close-EMA 9 (ATR) | close-SMA 20 (ATR) | sigma | low-EMA 9 before | share | trail target | steps in the 5 minutes | reversal (a b c) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20:05 | 45,400 | -0.30 | +0.05 | 2 | +0.67 | +1.46 | +0.31 | +78 | +0.47 | range low 45,862 | - | · · · |
| 20:10 | 45,472 | +0.33 | -0.06 | 0 | +1.09 | +1.97 | +0.37 | +51 | +0.51 | range low 45,862 | - | · · · |
| 20:15 | 45,413 | +0.43 | -0.08 | 0 | +0.41 | +1.28 | +0.32 | +46 | +0.53 | range low 45,862 | - | · · · |
| 20:20 | 45,472 | +0.77 | -0.15 | 0 | +0.80 | +1.76 | +0.37 | +26 | +0.57 | range low 45,862 | - | · · · |
| 20:25 | 45,529 | +1.61 | -0.33 | 0 | +1.08 | +2.17 | +0.41 | +64 | +0.61 | range low 45,862 | - | · · · |
| 20:30 | 46,550 | +3.79 | -0.79 | 0 | +5.26 | +6.83 | +1.21 | +112 | +0.61 | range top 46,640 | 20:26:00 45,862->46,000; 20:26:30 46,000->46,138; 20:27:30 46,138->46,360; 20:28:30 46,360->46,500; 20:29:00 46,500->46,640 | · b c |
| 20:35 | 46,378 | +0.42 | -0.08 | 0 | +3.22 | +5.20 | +1.07 | +621 | +0.55 | range low 46,859 | 20:30:30 46,640->46,859 | · b c |
| 20:40 | 46,462 | +2.02 | -0.35 | 0 | +2.93 | +5.29 | +1.14 | +481 | +0.57 | range low 46,859 | - | · b c |
| 20:45 | 46,724 | +3.83 | -0.64 | 0 | +3.17 | +5.73 | +1.34 | +502 | +0.62 | wall 47,000 | 20:41:30 46,859->47,000 | · b c |
| 20:50 | 46,694 | +1.13 | -0.18 | 0 | +2.38 | +5.13 | +1.32 | +423 | +0.61 | wall 47,000 | - | · b c |
| 20:55 | 47,024 | -0.40 | +0.06 | 1 | +3.03 | +5.95 | +1.58 | +476 | +0.53 | range low 47,358 | 20:51:30 47,000->47,141; 20:52:00 47,141->47,358 | · b · |
| 21:00 | 47,027 | +1.19 | -0.17 | 0 | +2.42 | +5.51 | +1.58 | +466 | +0.55 | range low 47,358 | - | · b · |
| 21:05 | 47,152 | -0.34 | +0.05 | 1 | +2.30 | +5.42 | +1.68 | +327 | +0.51 | range low 47,358 | - | · b c |
| 21:10 | 47,225 | +0.91 | -0.12 | 0 | +2.08 | +5.26 | +1.73 | +491 | +0.52 | range low 47,358 (hit) | 21:06:30 **hit 47,358** | · b c |
| 21:15 | 47,430 | +0.13 | -0.02 | 0 | +2.31 | +5.51 | +1.89 | +463 | +0.51 | range low 47,358 (hit) | - | · b c |
| 21:20 | 47,220 | -2.99 | +0.36 | 1 | +1.09 | +4.04 | +1.73 | +215 | +0.45 | range low 47,358 (hit) | - | · · c |
| 21:25 | 47,604 | +1.87 | -0.22 | 0 | +2.00 | +4.82 | +2.03 | +264 | +0.52 | range low 47,358 (hit) | - | · b c |
| 21:30 | 47,764 | +2.72 | -0.31 | 0 | +2.04 | +4.83 | +2.15 | +471 | +0.55 | range low 47,358 (hit) | - | · b c |
| 21:35 | 47,756 | -2.20 | +0.24 | 1 | +1.61 | +4.40 | +2.15 | +516 | +0.48 | range low 47,358 (hit) | - | · b c |
| 21:40 | 47,650 | -0.53 | +0.05 | 2 | +0.99 | +3.66 | +2.06 | +288 | +0.47 | range low 47,358 (hit) | - | · · c |
| 21:45 | 47,709 | -0.18 | +0.02 | 3 | +1.01 | +3.56 | +2.11 | +212 | +0.47 | range low 47,358 (hit) | - | · · c |
| 21:50 | 47,691 | +0.62 | -0.06 | 0 | +0.77 | +3.12 | +2.10 | +211 | +0.52 | range low 47,358 (hit) | - | · · c |
| 21:55 | 48,043 | +2.62 | -0.27 | 0 | +1.66 | +3.79 | +2.37 | +183 | +0.58 | range low 47,358 (hit) | - | · b · |
| 22:00 | 47,995 | -0.39 | +0.04 | 1 | +1.17 | +3.10 | +2.33 | +303 | +0.53 | range low 47,358 (hit) | - | · · c |
| 22:05 | 48,287 | -0.66 | +0.06 | 2 | +1.75 | +3.53 | +2.56 | +234 | +0.49 | range low 47,358 (hit) | - | a b · |
| 22:10 | 48,414 | +2.95 | -0.28 | 0 | +1.80 | +3.72 | +2.66 | +410 | +0.58 | range low 47,358 (hit) | - | · b c |
| 22:15 | 48,616 | -3.55 | +0.35 | 1 | +1.92 | +3.80 | +2.81 | +360 | +0.46 | range low 47,358 (hit) | - | · b c |
| 22:20 | 48,958 | -2.03 | +0.20 | 2 | +2.39 | +4.39 | +3.08 | +454 | +0.45 | range low 47,358 (hit) | - | **FIRES** a b c |

The reversal fires at the 22:20 close, 48,957.5: reversal: exit the whole trade: balance -2.03 M against the trade (0.20x the average volume), 2 candles against while the price extended; close-EMA 9 +2.39 ATR, close-SMA 20 +4.39 ATR; sigma +3.08 (level 3).


Settings used for the replay and the case: trail half-life 300 s, share >= 0.52, k = 0.5 ATR; reversal balance >= 0.8x the average volume or 2 candles against while extending, stretch >= 1.5 ATR from EMA 9 and SMA 20, within 0.35 sigma of a level >= 1
<!-- results:end -->
