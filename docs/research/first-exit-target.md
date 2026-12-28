# The first exit's target: the entry range's edge or a VWAP band (E5, tier 2 evidence)

Research only. The bot is unchanged: the new options are off by default and the bot never sets them. Changing the first exit is the owner's tier-2 decision (PRD E4 §6).

## The question

The owner, 2026-12-28: when a trade enters on a pullback or a re-entry, EMA 9, SMA 20 and VWAP are often behind the entry or too close to it. Behind the entry, they sit on the trend side and #262 skips them as exits. Too close, they don't pay the fees. So the first exit goes to the next wall range (v3.42's wall ladder: X5-edge, …). That is too far for a first target while the stop is big. "For the first slice the goal is to reduce the risk and bring the stops to the financial break-even safety."

Trade 5994751 (27/12):
- a sell, average entry 48,639.4, stop 48,776.5 (about 137 points of risk);
- entry range 48,354.5–48,645.5;
- the exits rested at 48,144, 48,000 and 47,856;
- the price reached 48,414.5, and no exit filled.

**Claim:** a nearer first target fills more often. It moves the stops to the break-even that pays the fees sooner, and so it cuts the trades stopped at full risk. The claim holds only if it raises the expectancy per trade net of fees.

## The variants

| id | first exit |
|---|---|
| BASE | today's rule: the ladder (`ExitSettings` defaults) |
| EDGE | the entry range's far edge on the target side (a short's range bottom) |
| BAND | the nearest VWAP sigma band (±1, ±2, ±3 σ of the session VWAP, as `data/indicators.py` computes them) beyond the entry and the close |
| EDGE-F, BAND-F | the same, aimed 0.25 × the 5-minute ATR earlier, toward the entry (front-run) |

- **Two scopes.** The plain ids act only when the ladder would send the first exit past X1–X3: to X4, the wall ladder, X5, or nowhere. The `-all` ids act on every first exit. So there are 9 runs, BASE included, and the report counts them.
- **The alternative is taken only when:**
  - it pays the exiting slice's fees (`exits.pays_fees`: taker entry, maker exit, plus 0.05 %);
  - it lies strictly beyond the average entry and beyond the 5-minute close on the target side;
  - it is nearer than the ladder's own first exit.
  
  Otherwise the first exit is the ladder's. A front-run price that does not pay the fees falls back to the level itself.
- **Re-planned like the other levels.** The alternative is planned again whenever the exits are, so the band moves with the VWAP at each 5-minute close.
- **After the first exit, everything is the bot's:** the break-even stop that pays the fees, the wall ladder for the later exits, and the runner.

The options are `ExitSettings.first_exit_target` (`"ladder"` / `"edge"` / `"band"`), `first_exit_scope` (`"far"` / `"all"`) and `first_exit_front_atr`. They are implemented in `trading/exits.first_exit_alternative` and mirrored in `ReplayConfig`. The study is `research/first_exit_target.py`.

## The method

- **The replay.** It is the bot's own rules (`research/playbook_replay.py`) on the walls rebuilt from the recorded chains, from 2026-10-07 to 2026-12-19. C3–C5 are out of the way (`NO_LIMITS`), so the result is the per-trade edge.
- **The rules replayed (`LIVE`):**
  - pullback slices live;
  - DCA both ways (v3.40);
  - the wall ladder (v3.42);
  - the flow gate at 1.2 (v3.41);
  - the entries' 20-tick slip (`limit_offset_ticks`, v3.41).
- **Not modelled:**
  - the touch inside the forming candle (#311);
  - the order client's slip refusal (#327). It needs the 1 s bars and adds about 1 s a replayed day.
- **Costs.** Taker entries at 0.05 %, resting exits as maker at 0 %. Stops and market closes are filled the way the replay fills them, at the taker fee.
- **Out of sample** is from 2026-11-26. Nothing was tuned on it: the 0.25 ATR, the bands and the edge are the owner's, fixed before the run.
- **Figures per variant:**
  - trades;
  - first-exit fill rate (Wilson 95 % interval);
  - the share whose first exit filled at the alternative;
  - the share stopped at the break-even stop after the first exit;
  - the share stopped at full risk with no exit taken;
  - expectancy in bp a trade net of fees (95 % CI) and out of sample;
  - net BTC, win rate and payoff;
  - weekly P&L in B (95 % CI over weeks);
  - max drawdown in B;
  - fees in bp a trade;
  - fees over the winning trades' gross P&L.
- **Against BASE, day by day.** For each replayed day, the variant's P&L in B minus BASE's, with a 95 % CI. This is a paired comparison: the trades differ between variants, the days don't.
- **Splits.** By entry type (the rule that fired), session (UTC: Asia 00–08, Europe 08–13, US 13–21, late US 21–24) and gamma regime. Each cell gives n, net bp and the first-exit fill rate.
- **The verdict, per variant** (mechanical and conservative; the owner decides):
  - **ITERATE** under 100 trades;
  - **REJECT** when the mean daily difference to BASE is not above 0, or its interval is below 0;
  - **ITERATE** when the interval includes 0, or out of sample disagrees;
  - **CHALLENGER IN PAPER** when it beats BASE clearly, but its own expectancy is not shown above 0;
  - **PROPOSE TO THE OWNER** only when it beats BASE in and out of sample, its expectancy interval is above 0, and its drawdown stays inside −1 B.
- **What would make it wrong:**
  - the replay's fills: a resting limit fills when the price trades one tick through it;
  - walls rebuilt from the recorded chains, not the bot's live per-minute rows;
  - 9 variants tried on the same history, with no correction for multiple comparisons;
  - a bear-market sample (2026's cycle; see the cycle notes).

## How to run it

At night, with the bot flat (`scripts/deploy.sh guard` quiet). Each variant's run is cached under `research-data/first-exit-target/`, so an interrupted study resumes from the next variant:

```sh
nice -n 19 adl-research first-exit-target --first 2026-10-07 --last 2026-12-19 \
    --report docs/research/first-exit-target.md
# from the cache only, no replay:
nice -n 19 adl-research first-exit-target --report-only
```

- **Expected cost:** about 7 minutes (10 s to load, 9 runs × 74 days × about 0.6 s), at most about 15 minutes at 1.1 s a day. About 0.3 GB resident.
- **The sanity check:** 2 days (2026-12-18 → 19), 9 runs, took 22 s of wall time with 0.24 GB resident.
- It writes the results block below and its sidecar, `first-exit-target-<first>-<last>.json`.

## Results

<!-- first-exit-target:2026-10-07:2026-12-19:start -->
### Results, 2026-10-07 → 2026-12-19 (backtest / replay, rebuilt walls, C3-C5 out of the way)

Variants tried: **9** (BASE included). Out of sample: from 2026-11-26. Net of fees: taker entries, maker exits, the entries' 20-tick slip.

| variant | trades | first exit filled (95 % CI) | at the alternative | stopped at BE | stopped at full risk | bp/trade net (95 % CI) | OOS bp (n) | net BTC | win | payoff | weekly B (95 % CI) | max DD (B) | fees bp/trade | fees / gross wins |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---:|---:|
| BASE | 757 | 47% (43%-50%) | 0% | 31% | 49% | -8.1 (-10.8, -5.4) | -8.6 (253) | -0.3208 | 43% | 0.76 | -0.027 (-0.034, -0.019) | 0.303 | 8.9 | 53% |
| EDGE | 794 | 51% (48%-54%) | 14% | 35% | 45% | -8.2 (-10.5, -5.8) | -8.6 (266) | -0.3247 | 46% | 0.62 | -0.030 (-0.037, -0.023) | 0.336 | 8.8 | 57% |
| BAND | 801 | 50% (47%-54%) | 15% | 34% | 46% | -7.9 (-10.3, -5.5) | -8.4 (268) | -0.3153 | 46% | 0.65 | -0.028 (-0.034, -0.021) | 0.311 | 8.8 | 56% |
| EDGE-F | 805 | 52% (49%-56%) | 16% | 35% | 44% | -8.2 (-10.6, -5.8) | -8.6 (274) | -0.3258 | 48% | 0.58 | -0.030 (-0.038, -0.022) | 0.337 | 8.7 | 57% |
| BAND-F | 814 | 52% (49%-55%) | 20% | 36% | 45% | -8.0 (-10.3, -5.7) | -8.6 (271) | -0.3169 | 47% | 0.60 | -0.029 (-0.035, -0.022) | 0.322 | 8.7 | 58% |
| EDGE-all | 802 | 52% (49%-55%) | 18% | 36% | 44% | -7.9 (-10.3, -5.6) | -8.4 (266) | -0.3220 | 47% | 0.62 | -0.030 (-0.036, -0.023) | 0.332 | 8.7 | 57% |
| BAND-all | 812 | 51% (47%-54%) | 18% | 35% | 46% | -7.9 (-10.2, -5.5) | -8.5 (270) | -0.3074 | 46% | 0.64 | -0.028 (-0.035, -0.021) | 0.314 | 8.8 | 56% |
| EDGE-F-all | 818 | 54% (50%-57%) | 20% | 36% | 43% | -7.9 (-10.2, -5.6) | -8.3 (277) | -0.3221 | 48% | 0.57 | -0.030 (-0.037, -0.022) | 0.334 | 8.7 | 57% |
| BAND-F-all | 826 | 53% (49%-56%) | 23% | 37% | 44% | -7.9 (-10.2, -5.7) | -8.5 (273) | -0.3157 | 47% | 0.59 | -0.029 (-0.036, -0.022) | 0.327 | 8.7 | 59% |

Against BASE, day by day (paired: the same replayed days; P&L in B):

| variant | days | mean daily Δ B (95 % CI) | weekly Δ B | verdict |
|---|---:|---|---:|---|
| EDGE | 74 | -0.0005 (-0.0015, +0.0006) | -0.003 | REJECT: no better than BASE, day by day |
| BAND | 74 | -0.0001 (-0.0007, +0.0004) | -0.001 | REJECT: no better than BASE, day by day |
| EDGE-F | 74 | -0.0005 (-0.0015, +0.0005) | -0.003 | REJECT: no better than BASE, day by day |
| BAND-F | 74 | -0.0003 (-0.0011, +0.0006) | -0.002 | REJECT: no better than BASE, day by day |
| EDGE-all | 74 | -0.0004 (-0.0014, +0.0006) | -0.003 | REJECT: no better than BASE, day by day |
| BAND-all | 74 | -0.0001 (-0.0008, +0.0005) | -0.001 | REJECT: no better than BASE, day by day |
| EDGE-F-all | 74 | -0.0004 (-0.0014, +0.0006) | -0.003 | REJECT: no better than BASE, day by day |
| BAND-F-all | 74 | -0.0003 (-0.0011, +0.0006) | -0.002 | REJECT: no better than BASE, day by day |

| Entry type (the rule that fired) (n / bp / first exit) | BASE | EDGE | BAND | EDGE-F | BAND-F | EDGE-all | BAND-all | EDGE-F-all | BAND-F-all |
|---|---|---|---|---|---|---|---|---|---|
| close inside | 422 / -7.7 / 48% | 441 / -7.7 / 54% | 451 / -7.4 / 53% | 450 / -7.6 / 56% | 451 / -7.5 / 54% | 447 / -7.7 / 54% | 459 / -7.5 / 53% | 461 / -7.4 / 57% | 460 / -7.3 / 55% |
| continuation pullback | 97 / -14.2 / 15% | 99 / -12.3 / 25% | 99 / -13.9 / 19% | 99 / -12.6 / 25% | 102 / -13.1 / 23% | 98 / -12.2 / 26% | 99 / -13.9 / 19% | 98 / -12.5 / 26% | 102 / -13.1 / 23% |
| rejection | 238 / -6.3 / 56% | 254 / -7.3 / 57% | 251 / -6.5 / 59% | 256 / -7.5 / 57% | 261 / -6.9 / 60% | 257 / -6.8 / 58% | 254 / -6.2 / 59% | 259 / -7.1 / 59% | 264 / -7.0 / 60% |

| Session (UTC) (n / bp / first exit) | BASE | EDGE | BAND | EDGE-F | BAND-F | EDGE-all | BAND-all | EDGE-F-all | BAND-F-all |
|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 183 / -11.1 / 37% | 194 / -10.6 / 43% | 210 / -10.0 / 46% | 193 / -10.5 / 45% | 215 / -9.4 / 50% | 193 / -10.8 / 43% | 213 / -9.7 / 47% | 195 / -10.4 / 46% | 218 / -9.2 / 50% |
| Europe 08-13 | 131 / -8.7 / 46% | 135 / -9.9 / 49% | 137 / -8.1 / 50% | 141 / -10.1 / 51% | 139 / -8.1 / 52% | 135 / -9.9 / 49% | 139 / -8.3 / 50% | 141 / -10.0 / 52% | 141 / -8.3 / 52% |
| US 13-21 | 307 / -8.5 / 51% | 322 / -8.0 / 56% | 317 / -8.6 / 54% | 327 / -7.9 / 57% | 324 / -8.6 / 55% | 330 / -7.4 / 58% | 322 / -8.5 / 55% | 336 / -7.4 / 60% | 330 / -8.2 / 56% |
| late US 21-24 | 136 / -2.6 / 49% | 143 / -3.6 / 52% | 137 / -3.1 / 50% | 144 / -4.0 / 53% | 136 / -4.5 / 49% | 144 / -3.5 / 53% | 138 / -3.3 / 49% | 146 / -3.9 / 54% | 137 / -4.7 / 49% |

| Gamma regime at the decision (n / bp / first exit) | BASE | EDGE | BAND | EDGE-F | BAND-F | EDGE-all | BAND-all | EDGE-F-all | BAND-F-all |
|---|---|---|---|---|---|---|---|---|---|
| negative | 345 / -6.7 / 48% | 370 / -7.1 / 54% | 362 / -6.0 / 52% | 380 / -7.7 / 54% | 370 / -6.3 / 54% | 374 / -7.1 / 55% | 367 / -6.6 / 52% | 384 / -7.7 / 56% | 375 / -6.5 / 54% |
| positive | 412 / -9.3 / 45% | 424 / -9.1 / 48% | 439 / -9.5 / 49% | 425 / -8.6 / 50% | 444 / -9.5 / 50% | 428 / -8.6 / 50% | 445 / -8.9 / 50% | 434 / -8.2 / 52% | 451 / -9.1 / 51% |

Replay time: 587 s over 9 runs.
<!-- first-exit-target:2026-10-07:2026-12-19:end -->
