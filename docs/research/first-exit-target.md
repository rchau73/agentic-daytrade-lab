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
Not run yet over the whole history: the product manager runs it at night, with the bot flat.
<!-- first-exit-target:2026-10-07:2026-12-19:end -->
