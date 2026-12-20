# The real playbook on rebuilt walls: does it have an edge? (#198, E4)

**Question.** Every earlier study (#189, #190, #193, #194) replayed the playbook on *proxy* walls (round strikes near the open) with simplified entries. Here the bot's own code (`trading.playbook`, `entries`, `exits`, `continuation`, `constitution`) runs on the walls rebuilt hour by hour from the copied Deribit option chains with the live recorder's GEX code: three ranked walls a side, the gamma regime and the flip, the day-type widths (0.10 / 0.20 / 0.30 %).
Does today's playbook make money, net of fees, and where?

**Status: no edge. Today's playbook loses about 7 bp (≈ −0.25 R) a trade, in sample and out of sample.**

- **Per trade (C3-C5 out of the way):** in sample (2026-10-07 → 11-25) **634 trades, −0.29 R (95 % CI −0.34 to −0.23), −6.6 bp**; out of sample (11-26 → 12-19, run once) **321 trades, −0.23 R (−0.33 to −0.14), −6.8 bp**. Win rate 20-22 %, profit factor 0.32-0.42.
- **Before fees the entries earn about +2 bp a trade** (gross +2.3 in sample, +2.2 out of sample); the fees of a taker entry and a taker stop are about 9 bp. The walls are found where the bot thinks; the reaction there is too small to pay the round trip.
- **The account with its limits (C1-C5): 74 days, 3 up, 32 at the C3 stop (≤ −0.45 % of B), C4 reached once (2026-12-10, +0.92 %).** Mean −0.24 % of B a day, total −0.184 BTC on B ≈ 37-112 k USD a day. C5's weekly lock stops trading on 10 days.
- **No split is positive out of sample with a CI above 0.** The least bad in both halves: negative gamma (−4.6 bp in, −3.8 bp out), high-volatility days (−2.7 / −5.1 bp, n = 73 / 61), sells (−5.4 / −6.5 bp). The worst in both: buys (−11.7 / −8.6 bp), quiet days with ± 0.10 % ranges (−8.4 / −9.9 bp; win rate 9-10 %), positive gamma (−7.8 / −9.1 bp), rank 1 (−7.1 / −9.0 bp; ranks 2 and 3 do no worse than rank 1).
- **The in-sample pick (sells only, −4.7 bp) loses −7.2 bp out of sample (n = 297)**, no better than today's playbook (−6.8 bp): the side split does not hold.
- **The flow gate changes almost nothing** on the 32 perpetual days (−6.6 bp with it, −6.7 bp without, 424 vs 413 trades). The trend continuation (pullback entries) loses on its few trades (10 in, 23 out of sample).
- **The replay's own choices do not move the verdict:** hourly rows without repricing −5.9 / −7.4 bp; Binance spot bars everywhere −6.9 / −7.0 bp; optimistic fills (exits first and on a touch, no same-bar stop) −6.8 / −7.0 bp.

## What the numbers say

1. **The problem is the size of the move, not the direction.** Gross of fees the playbook is slightly positive (+2 bp), in both halves. Exit step 1 is reached on two trades in three, but the ladder's first steps are 15 % and 20 % of the size and the stop (5/5 swing, limited by the edge) is reached on about 30 % of trades at a full −1 R. With taker entries (stop orders) and taker stops the round trip costs ≈ 9 bp a trade (#189).
2. **Quiet days are the worst** (win rate 9-10 %): ± 0.10 % ranges sit inside the noise of a 5-minute bar; entries and stops are a few bp apart and the fees dominate. The owner already widened them to ± 0.20 % live on 12-19 (see below).
3. **Negative gamma does less badly than positive gamma, in both halves** (in: −4.6 vs −7.8 bp; out: −3.8 vs −9.1 bp). In negative gamma the playbook only trades with the move (§3), which suits a trending market; in positive gamma it fades both walls.
4. **Rank 1 is not the best wall** (in: rank 1 −7.1, rank 2 −6.9, rank 3 −5.3 bp; out: −9.0, −3.0, −7.3). The CIs overlap; #164's "all three ranks" costs nothing measurable.
5. **Rejections and close-inside are alike** (in −5.4 vs −7.0 bp; out −10.2 vs −4.6): the order flips, so neither is better.
6. **The day limits make it worse, not better:** the bot with C3-C5 trades less (527 trades) but at −9.2 bp a trade (gross −0.1 bp): C3's close-all and C2's shrinking slices cut the trades that would recover.

## Sanity check against the bot's real trades (testnet, 2026-12-18 and 12-19)

- **The walls match.** 2026-12-18 16:00:49 rebuilt: Call 1 45,500, flip 45,018.6, positive gamma; the bot's journal at 16:00: call range around 45,500 (wall 45,500), flip 45,019.25, positive. 18:00 Call 1 46,000 and 19:00 Put 1 45,500 match the journal's ranges too.
- **The decisions mostly match:** of the bot's 112 look-to decisions, the replay made 87 at the same 5-minute close (78 %), 78 on the same side (70 %); the replay made 134 in all.
- **The trades do not match, and the reasons are known:**
  1. *The bot's rules changed during 12-18*: ranges were ± 0.5 % until about 20:00 (then ± 0.3 %; ranks 1-3; rejection, DCA and the continuation were switched on that day). The replay applies today's rules all day: at 16:20 the bot sold the call range 45,272-45,727 (± 0.5 %), the replay's call range was 45,363-45,636 (± 0.3 %) and its decision that close was a buy at the put range.
  2. *Quiet-day widths*: on 12-19 afternoon the owner widened quiet ranges to ± 0.20 % at runtime (17:10 range 46,906-47,094); the replay uses the configured ± 0.10 % (46,953-47,047).
  3. *One trade at a time*: once the replay's trade differs, the next decisions fall on "a trade was already open" (6 of 15 rows).
  4. *00:00-08:00*: the copied chains never contain the same-day expiry, so before 08:00 the replay's walls are the next day's expiry; the bot uses the expiring one (the 00:40 decision on 12-19 has no counterpart).
  
  Where both agree on the range they agree on the trade: 12-19 05:25 sell rejection at Call 1 47,000 (46,953-47,047): the bot 3 slices at 46,959.7, −22 USD; the replay 1 slice at 46,950.0, −0.21 R, −13 USD.
- **The totals differ:** the bot 9 filled trades, +28 USD; the replay 21 trades, −758 USD, both days at C3. Two days and rules that changed mid-run are not a test of either; they show that the replay reads the same walls and makes mostly the same calls.

## Proposals for the owner (tier 2: your decision)

1. **Do not size up.** 955 trades over 74 days say today's playbook loses ≈ 7 bp a trade after fees, in sample and out of sample, and the bot with its limits is up on 3 days of 74. Keep testnet only.
2. **The fees are the first lever, the entries the second.** A gross edge of +2 bp cannot pay ≈ 9 bp of taker fees. Before anything else, test (a research story, not a rule change): maker entries (resting limits inside the range instead of stop orders, #189's harness: a fill needs a trade-through) and fewer, larger exits; then wider stops with fewer slices. A change of the decision rules alone (ranks, rules, sides) moved nothing out of sample here.
3. **Quiet days (± 0.10 %): stop trading them, or keep the ± 0.20 % you set on 12-19.** They are the worst split in both halves (−8.4 / −9.9 bp, win rate 9-10 %). A replay of ± 0.20 % on quiet days is a one-line config change (`RangeRule`) for a next run; it was not run here to keep the out-of-sample read to one.
4. **Negative gamma deserves a closer look** (the least bad in both halves, still negative, n = 236 / 135): a candidate for a later study, not a rule.
5. **Keep all three ranks (#164) and both rules:** no evidence for dropping any.

## Simplifications (what the replay does not do)

- **Walls hourly, not per minute.** The copied chains are hourly snapshots (≈ hh:00:48; 1,562 rows over 74 days, some hours missing). Each 5-minute decision reprices the last snapshot's 0DTE chain (open interest and IV frozen since the snapshot) at the current price; a row is used only after its snapshot (tested). The live recorder refreshes every minute. A row older than 90 minutes counts as stale (C10 in the live bot: 2 minutes).
- **No same-day expiry** in the copied data: before 08:00 UTC the nearest expiry is the next day's.
- **IV is the copied `iv` column as Deribit's mark IV.** The open interest is the snapshot's.
- **Bars.** Deribit BTC-PERPETUAL 30 s with aggression where on disk (32 days, 2026-11-18 → 12-19; the download was still adding older days during the work), Binance BTCUSDT spot 30 s elsewhere. On spot days the walls are moved by the basis measured at each snapshot (chain underlying − spot close: median −68 USD, p10 −128, p90 −28 over 610 snapshots; perpetual − spot ≈ −59 USD). **The flow gate and the continuation's flow need aggression: only on perpetual days.** On spot days entries are not gated.
- **No DOM**: the order book is not in the data; nothing in the replay reads it (the bot's live gate reads Times & Trades only).
- **No re-entries (§7)**: the bot does not implement them, so neither does the replay.
- **Fills.** Entries are stop orders (taker, 0.05 %) filled at the trigger (or the open on a gap) plus a tick, capped by their limit; stops are taker at the stop (or the open) less a tick; steps 1-3 are resting maker limits (0 %) that need a one-tick trade-through; X5 and the runner are market (taker) at the 30 s close less a tick. Inside a 30 s bar: stops before exits (the worse order); a slice filled and stopped in the same bar is stopped. The "optimistic fills" row is the bound the other way.
- **Budget.** C1's band from DVOL at 00:00, on a fixed collateral of 22,979 USD and an IM rate of 3.09 % (B ≈ 37 / 74 / 112 k USD); the testnet account's B on 12-19 was 73,755 USD.
- **Walk-forward.** The first 50 days are in sample (all tables and variants read there, one variant chosen), the last 24 out of sample, read once. Seven variants were tried in sample; none was positive.

## Method

Code: `src/agentic_daytrade_lab/research/walls_history.py` (walls from the chains, the research walls store in the live `WallRow` schema under `research-data/walls/BTC/60m/`, repricing), `research/playbook_replay.py` (the replay: the bot's 30 s / 5 min loop around the pure `trading/` functions, fills, fees, the constitution), `research/playbook_study.py` (this report).
Tests: `tests/test_research_walls_history.py` (an hour rebuilt from a hand-made chain matches the GEX worked out by hand with an independent Black-Scholes gamma; the recorded fixture rebuilds; no row is read before its snapshot; repricing refuses a time before its chain), `tests/test_research_playbook_replay.py` (a buy at the put range with the bot's entry, stop and exits, P&L on the inverse contract fee by fee; no decision before the walls row exists; negative gamma takes no buy at the put; the flow gate blocks a buy against selling; repriced walls read no chain after now).
Run it: `adl-research walls-rebuild` then `adl-research playbook-replay --report docs/research/playbook-replay.md` (≈ 11 minutes under `nice`; reads the monitor's journal with one GET a day for the sanity check, `--no-journal` to skip).

<!-- results:start -->
### Data

- Option chains: 74 days, 1,562 hourly snapshots (2026-10-07 → 2026-12-19; 2026-11-04 has 15 hours).
- Bars: Deribit BTC-PERPETUAL 30 s with buy/sell aggression on 32 days (2026-11-18 → 2026-12-19; the download was still adding older days), Binance BTCUSDT spot 30 s on the other 42.
- DVOL hourly (C1's band at 00:00).

### Headline: the rules, trade by trade (C3-C5 out of the way)

R = the loss if every slice were stopped at the trade's initial stop (one tick and the taker fees of both sides included); bp on the BTC notional filled. Net of fees.

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| in sample (2026-10-07 → 11-25) | 634 | 22 | -0.29 (-0.34, -0.23) | -6.6 (-8.6, -4.7) | +2.3 | -182.6 | 0.32 | 31 % | 67 % | 3.0 |
| **out of sample (11-26 → 12-19, once)** | 321 | 20 | -0.23 (-0.33, -0.14) | -6.8 (-10.5, -3.2) | +2.2 | -75.4 | 0.42 | 31 % | 68 % | 2.0 |
| all 74 days | 955 | 21 | -0.27 (-0.32, -0.22) | -6.7 (-8.5, -4.9) | +2.3 | -258.0 | 0.35 | 31 % | 67 % | 2.7 |

### The account: the bot with its limits (C1-C5)

74 days (32 on the perpetual), 63 with a trade. Day P&L in % of that day's B (C3: -0.5 %, C4: +1 %, C5: -1.5 % a week):

| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 74 | -0.243 | -0.313 | +0.918 | -0.501 | 3 | 32 | 1 | 10 | -0.18381 |
| in sample | 50 | -0.258 | -0.313 | +0.251 | -0.500 | 2 | 22 | 0 | 6 | -0.08295 |
| out of sample | 24 | -0.213 | -0.225 | +0.918 | -0.501 | 1 | 10 | 1 | 4 | -0.10086 |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| trades, all days | 527 | 18 | -0.32 (-0.38, -0.26) | -9.2 (-11.6, -6.9) | -0.1 | -169.3 | 0.26 | 33 % | 62 % | 1.8 |

### In sample: by regime, rank, rule, side, type of day, session, bars


**Gamma regime at the decision**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| negative | 236 | 27 | -0.21 (-0.30, -0.12) | -4.6 (-8.0, -1.3) | +4.2 | -48.8 | 0.41 | 24 % | 73 % | 3.0 |
| positive | 398 | 19 | -0.34 (-0.41, -0.26) | -7.8 (-10.2, -5.4) | +1.2 | -133.8 | 0.27 | 35 % | 63 % | 3.0 |

**Wall rank (#164)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| rank 1 | 288 | 20 | -0.34 (-0.43, -0.26) | -7.1 (-9.9, -4.2) | +1.9 | -98.8 | 0.28 | 36 % | 62 % | 3.1 |
| rank 2 | 204 | 21 | -0.26 (-0.36, -0.16) | -6.9 (-10.2, -3.5) | +2.0 | -53.3 | 0.33 | 28 % | 70 % | 3.0 |
| rank 3 | 142 | 27 | -0.22 (-0.33, -0.10) | -5.3 (-9.9, -0.8) | +3.5 | -30.5 | 0.39 | 26 % | 71 % | 2.9 |

**Rule that fired**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 459 | 22 | -0.29 (-0.36, -0.23) | -7.0 (-9.1, -4.8) | +2.0 | -135.2 | 0.32 | 32 % | 66 % | 3.1 |
| continuation pullback | 10 | 0 | -0.60 (-0.79, -0.41) | -10.8 (-13.3, -8.2) | -1.5 | -6.0 | 0.00 | 30 % | 70 % | 2.4 |
| rejection | 165 | 24 | -0.25 (-0.35, -0.15) | -5.4 (-10.1, -0.7) | +3.5 | -41.3 | 0.34 | 28 % | 68 % | 2.7 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 125 | 18 | -0.39 (-0.49, -0.29) | -11.7 (-15.3, -8.2) | -2.7 | -48.5 | 0.16 | 34 % | 63 % | 3.2 |
| sell | 509 | 23 | -0.26 (-0.33, -0.20) | -5.4 (-7.6, -3.1) | +3.5 | -134.1 | 0.36 | 30 % | 68 % | 2.9 |

**Type of day (range width)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high | 73 | 32 | -0.14 (-0.29, +0.02) | -2.7 (-8.1, +2.8) | +6.1 | -9.9 | 0.56 | 19 % | 73 % | 3.0 |
| normal | 435 | 24 | -0.27 (-0.34, -0.20) | -6.8 (-9.3, -4.2) | +2.2 | -118.5 | 0.35 | 32 % | 66 % | 2.9 |
| quiet | 126 | 10 | -0.43 (-0.54, -0.32) | -8.4 (-11.8, -5.1) | +0.5 | -54.1 | 0.16 | 34 % | 66 % | 3.4 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 144 | 20 | -0.31 (-0.42, -0.20) | -7.4 (-10.9, -4.0) | +1.4 | -44.6 | 0.27 | 31 % | 67 % | 3.0 |
| Europe 08-13 | 121 | 20 | -0.32 (-0.44, -0.20) | -7.6 (-10.7, -4.5) | +1.4 | -39.0 | 0.24 | 30 % | 69 % | 3.0 |
| US 13-21 | 260 | 23 | -0.27 (-0.36, -0.18) | -5.5 (-9.4, -1.7) | +3.4 | -70.3 | 0.36 | 32 % | 65 % | 3.0 |
| late US 21-24 | 109 | 23 | -0.26 (-0.41, -0.11) | -7.0 (-10.6, -3.4) | +1.9 | -28.7 | 0.37 | 30 % | 69 % | 3.1 |

**Bars (flow)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Binance spot, no gate | 531 | 22 | -0.29 (-0.35, -0.23) | -6.7 (-8.7, -4.7) | +2.2 | -153.4 | 0.32 | 31 % | 67 % | 3.2 |
| Deribit perp, flow gate | 103 | 21 | -0.28 (-0.42, -0.15) | -6.0 (-12.4, +0.3) | +3.0 | -29.1 | 0.32 | 31 % | 68 % | 2.0 |

### Out of sample: the same splits (read, not chosen on)


**Gamma regime at the decision**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| negative | 135 | 24 | -0.14 (-0.29, +0.00) | -3.8 (-9.9, +2.4) | +5.2 | -19.2 | 0.59 | 27 % | 72 % | 2.3 |
| positive | 186 | 17 | -0.30 (-0.43, -0.17) | -9.1 (-13.6, -4.6) | +0.1 | -56.3 | 0.32 | 33 % | 66 % | 1.8 |

**Wall rank (#164)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| continuation | 3 | 0 | -0.71 (-1.07, -0.34) | -12.5 (-22.0, -3.0) | -3.3 | -2.1 | 0.00 | 33 % | 67 % | 1.7 |
| rank 1 | 156 | 19 | -0.29 (-0.44, -0.13) | -9.0 (-14.3, -3.7) | +0.1 | -44.5 | 0.37 | 36 % | 63 % | 2.0 |
| rank 2 | 102 | 21 | -0.18 (-0.32, -0.04) | -3.0 (-8.5, +2.4) | +5.9 | -18.2 | 0.49 | 24 % | 74 % | 2.0 |
| rank 3 | 60 | 23 | -0.18 (-0.42, +0.07) | -7.3 (-17.8, +3.1) | +1.6 | -10.5 | 0.53 | 28 % | 72 % | 2.1 |

**Rule that fired**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| close inside | 178 | 22 | -0.20 (-0.34, -0.06) | -4.6 (-9.5, +0.3) | +4.4 | -36.2 | 0.49 | 30 % | 69 % | 2.1 |
| continuation pullback | 23 | 13 | -0.50 (-0.78, -0.21) | -6.3 (-17.0, +4.3) | +2.8 | -11.4 | 0.20 | 43 % | 57 % | 1.5 |
| rejection | 120 | 19 | -0.23 (-0.38, -0.08) | -10.2 (-16.5, -3.9) | -1.2 | -27.8 | 0.38 | 28 % | 69 % | 2.0 |

**Side**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| buy | 51 | 22 | -0.36 (-0.52, -0.19) | -8.6 (-16.3, -0.8) | +0.5 | -18.3 | 0.22 | 31 % | 69 % | 1.8 |
| sell | 270 | 20 | -0.21 (-0.32, -0.10) | -6.5 (-10.6, -2.4) | +2.5 | -57.2 | 0.47 | 30 % | 68 % | 2.0 |

**Type of day (range width)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| high | 61 | 36 | -0.06 (-0.36, +0.23) | -5.1 (-15.3, +5.1) | +3.8 | -3.9 | 0.80 | 25 % | 74 % | 2.1 |
| normal | 161 | 21 | -0.21 (-0.33, -0.08) | -5.6 (-11.1, -0.1) | +3.4 | -33.2 | 0.48 | 32 % | 67 % | 2.1 |
| quiet | 99 | 9 | -0.39 (-0.54, -0.24) | -9.9 (-14.5, -5.3) | -0.8 | -38.4 | 0.20 | 32 % | 67 % | 1.9 |

**Session (UTC)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Asia 00-08 | 100 | 16 | -0.36 (-0.50, -0.22) | -9.1 (-14.8, -3.3) | +0.0 | -36.2 | 0.21 | 33 % | 66 % | 1.8 |
| Europe 08-13 | 55 | 15 | -0.18 (-0.52, +0.16) | -9.6 (-19.9, +0.7) | -0.6 | -10.0 | 0.56 | 35 % | 65 % | 1.8 |
| US 13-21 | 125 | 26 | -0.14 (-0.29, +0.01) | -5.2 (-11.1, +0.8) | +3.8 | -17.4 | 0.59 | 23 % | 75 % | 2.2 |
| late US 21-24 | 41 | 22 | -0.29 (-0.52, -0.06) | -2.7 (-13.5, +8.1) | +6.4 | -11.8 | 0.38 | 41 % | 56 % | 2.3 |

**Bars (flow)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| Deribit perp, flow gate | 321 | 20 | -0.23 (-0.33, -0.14) | -6.8 (-10.5, -3.2) | +2.2 | -75.4 | 0.42 | 31 % | 68 % | 2.0 |

### Checks: how much the replay's own choices move the result

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today's run, in sample | 634 | 22 | -0.29 (-0.34, -0.23) | -6.6 (-8.6, -4.7) | +2.3 | -182.6 | 0.32 | 31 % | 67 % | 3.0 |
| hourly rows as stored (no repricing), in sample | 623 | 19 | -0.29 (-0.36, -0.21) | -5.9 (-7.7, -4.1) | +3.1 | -178.4 | 0.39 | 35 % | 63 % | 2.8 |
| Binance spot bars everywhere, in sample | 620 | 22 | -0.28 (-0.34, -0.23) | -6.9 (-8.9, -4.9) | +2.0 | -176.6 | 0.33 | 32 % | 66 % | 3.1 |
| today's run, out of sample | 321 | 20 | -0.23 (-0.33, -0.14) | -6.8 (-10.5, -3.2) | +2.2 | -75.4 | 0.42 | 31 % | 68 % | 2.0 |
| hourly rows as stored, out of sample | 297 | 19 | -0.32 (-0.41, -0.22) | -7.4 (-10.9, -3.9) | +1.8 | -94.7 | 0.35 | 40 % | 56 % | 2.0 |
| Binance spot everywhere, out of sample | 301 | 25 | -0.23 (-0.35, -0.10) | -7.0 (-10.8, -3.3) | +2.0 | -67.9 | 0.46 | 33 % | 66 % | 2.5 |
| optimistic fills (a bound), in sample | 639 | 22 | -0.30 (-0.35, -0.25) | -6.8 (-8.7, -4.8) | +2.2 | -191.7 | 0.30 | 30 % | 68 % | 3.0 |
| optimistic fills (a bound), out of sample | 326 | 20 | -0.25 (-0.34, -0.15) | -7.0 (-10.5, -3.5) | +2.1 | -80.4 | 0.40 | 29 % | 69 % | 2.0 |

The flow gate, on the perpetual's days only (its trades and the same days without it):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| gate on (the bot) | 424 | 21 | -0.25 (-0.33, -0.17) | -6.6 (-9.8, -3.5) | +2.4 | -104.6 | 0.40 | 31 % | 68 % | 2.0 |
| gate off | 413 | 22 | -0.25 (-0.33, -0.17) | -6.7 (-9.8, -3.6) | +2.3 | -103.4 | 0.41 | 31 % | 67 % | 2.5 |

### Variants (tier 2), chosen in sample

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today's playbook | 634 | 22 | -0.29 (-0.34, -0.23) | -6.6 (-8.6, -4.7) | +2.3 | -182.6 | 0.32 | 31 % | 67 % | 3.0 |
| rank 1 only | 368 | 20 | -0.32 (-0.39, -0.25) | -6.7 (-9.1, -4.3) | +2.3 | -117.8 | 0.29 | 33 % | 65 % | 3.0 |
| ranks 1-2 | 529 | 21 | -0.30 (-0.36, -0.24) | -6.8 (-8.8, -4.7) | +2.2 | -158.2 | 0.31 | 32 % | 66 % | 3.0 |
| close inside only (no rejections) | 535 | 22 | -0.29 (-0.35, -0.23) | -6.8 (-8.8, -4.8) | +2.1 | -155.8 | 0.32 | 31 % | 67 % | 3.0 |
| rejections only | 411 | 23 | -0.24 (-0.29, -0.18) | -6.5 (-9.2, -3.7) | +2.4 | -96.6 | 0.33 | 24 % | 72 % | 2.8 |
| buys only | 189 | 15 | -0.38 (-0.46, -0.29) | -9.7 (-12.4, -7.0) | -0.7 | -70.9 | 0.19 | 32 % | 67 % | 3.0 |
| sells only | 555 | 23 | -0.25 (-0.31, -0.18) | -4.7 (-6.9, -2.6) | +4.2 | -137.9 | 0.40 | 30 % | 68 % | 2.9 |
| no trend continuation | 626 | 22 | -0.29 (-0.35, -0.23) | -6.7 (-8.7, -4.7) | +2.2 | -180.7 | 0.32 | 32 % | 66 % | 3.0 |

In-sample pick (best E [bp], ≥ 100 trades): **sells only**. Out of sample, once:

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| sells only, in sample | 555 | 23 | -0.25 (-0.31, -0.18) | -4.7 (-6.9, -2.6) | +4.2 | -137.9 | 0.40 | 30 % | 68 % | 2.9 |
| **sells only, out of sample** | 297 | 20 | -0.24 (-0.34, -0.14) | -7.2 (-11.0, -3.4) | +1.9 | -71.2 | 0.42 | 32 % | 67 % | 2.1 |
| **today's playbook, out of sample** | 321 | 20 | -0.23 (-0.33, -0.14) | -6.8 (-10.5, -3.2) | +2.2 | -75.4 | 0.42 | 31 % | 68 % | 2.0 |

### Sanity check: the bot's testnet journal, 2026-12-18 and 12-19

The replay run on these two days alone, its account fresh on 12-18 00:00 (as the testnet account's week was), the walls repriced, the perpetual's bars.

Look-to decisions (5-minute closes): the bot journaled **112**, the replay made **134**; **87** at the same close (78 % of the bot's), **78** of them on the same side.

| decided (UTC) | bot: side, rule, range | bot: slices, avg entry, P&L USD | replay at that close | replay: slices, avg entry, R, P&L USD |
|---|---|---|---|---|
| 12-18 16:00 | sell close inside, 45,272.5-45,727.5 | 0, -, - | no decision | - |
| 12-18 16:20 | sell rejection, 45,272.5-45,727.5 | 1, 45,715.5, -15.3 | buy rejection, 44,865.0-45,135.0 | 1, 45,260.5, +0.18 R, +30.5 |
| 12-18 17:00 | sell close inside, 45,272.5-45,727.5 | 3, 45,499.2, +48.3 | sell | a trade was already open |
| 12-18 17:35 | sell close inside, 45,272.5-45,727.5 | 3, 45,662.8, -35.2 | buy | a trade was already open |
| 12-18 18:05 | sell rejection, 45,770.0-46,230.0 | 5, 45,806.3, +47.9 | buy rejection, 45,363.5-45,636.5 | 1, 45,739.0, +0.08 R, +0.7 |
| 12-18 19:05 | sell close inside, 45,770.0-46,230.0 | 0, -, - | no decision | - |
| 12-18 19:25 | buy close inside, 45,272.5-45,727.5 | 1, 45,714.0, +0.7 | no decision | - |
| 12-18 20:05 | buy rejection, 45,363.5-45,636.5 | 0, -, - | buy | a trade was already open |
| 12-18 20:15 | buy close inside, 45,363.5-45,636.5 | 5, 45,636.4, +3.7 | buy | a trade was already open |
| 12-18 21:05 | buy close inside, 45,363.5-45,636.5 | 0, -, - | sell | a trade was already open |
| 12-18 23:05 | buy rejection, 45,363.5-45,636.5 | 2, 45,664.2, -0.1 | buy rejection, 45,363.5-45,636.5 | no fill |
| 12-18 23:35 | buy rejection, 45,363.5-45,636.5 | 0, -, - | buy | a trade was already open |
| 12-19 00:40 | buy rejection, 45,954.0-46,046.0 | 0, -, - | no decision | - |
| 12-19 05:25 | sell rejection, 46,953.0-47,047.0 | 3, 46,959.7, -22.2 | sell rejection, 46,953.0-47,047.0 | 1, 46,950.0, -0.21 R, -12.7 |
| 12-19 17:10 | sell close inside, 46,906.0-47,094.0 | 2, 46,976.8, +0.5 | sell close inside, 46,953.0-47,047.0 | no fill |

Trades with a fill: the bot **9** (+28 USD), the replay **21** (-758 USD).
<!-- results:end -->

## One exit per slice (#210, PRD v3.24)

`adl-research playbook-replay --exits-per-slice --report docs/research/playbook-replay.md` replays the same 74 days four times in one process (≈ 5 minutes under `nice -n 19`): today's exits (v3.23, frozen in `research/exits_v3_23.py` for this comparison only) and one exit per slice with the break-even that pays its fees and the breakout add (v3.24, `trading/exits.py`), each without and with C3-C5. Sidecar: `playbook-replay-exits-per-slice.json`. Run once, 2026-12-20.

**The data moved under #198's tables.** Between #198's run and this one the perpetual's 30 s bars were downloaded back to 2026-09-21 (90 days on disk, 32 before), so the in-sample half now runs on perp bars and the flow gate is on there too. Out of sample is unchanged and reproduces #198 exactly (321 trades, −0.23 R, −6.8 bp); in sample today's exits now give 727 trades, −0.35 R, −7.5 bp (#198: 634, −0.29 R, −6.6 bp). Both arms below use the same data.

**Reading** (no rule chosen here; the owner decides):

- **Per trade, no change in expectancy.** Out of sample −0.23 R in both (−6.7 vs −6.8 bp, n 302 vs 321); in sample −0.32 vs −0.35 R (−7.8 vs −7.5 bp). The CIs overlap fully. What changes is the shape: the win rate doubles (38 % vs 18 %), the profit factor rises (0.42 vs 0.28), and more trades lose the full 1 R (37 % vs 30 %), because the first exit now waits for a level that pays the fees (exit 1 fills on 37 % of trades vs 67 %).
- **The account with C3-C5 is a little less bad:** −0.216 vs −0.242 % of B a day, 8 days up vs 5, 27 days at C3 vs 34, C4 never reached (1 today). Still negative on both halves.
- **The break-even that pays its fees does what it says:** of 116 trades stopped after an exit, 99 netted ≥ 0 on every stop fill (today: 75 of 684, the break-even at the average entry loses the fees).
- **The breakout add, as written, is mostly a fee:** it fires on 47 % of trades, fills on 353 and is stopped on 323 of them (91 %): the stop at the breakout 30 s candle's low is inside the next bar's noise. The trades with the add average −0.13 R, −5.3 bp; it does not pay. A wider stop (the 5-minute candle, or the range's edge) is the next question, not decided here.

<!-- exits-per-slice:start -->
### One exit per slice vs today's exits (#210, PRD v3.24), the same 74 days, once

The replay of #198 four times in one process: today's exits (v3.23, frozen in `research/exits_v3_23.py`) and one exit per slice with the break-even that pays its fees and the breakout add (v3.24, `trading/exits.py`), each without and with C3-C5. R and bp as above, net of fees.

**Per trade (C3-C5 out of the way)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today, in sample | 727 | 17 | -0.35 (-0.39, -0.30) | -7.5 (-9.1, -5.8) | +1.6 | -251.3 | 0.23 | 30 % | 66 % | 2.2 |
| **per slice, in sample** | 566 | 36 | -0.32 (-0.38, -0.25) | -7.8 (-10.2, -5.4) | +1.5 | -179.4 | 0.38 | 41 % | 34 % | 2.2 |
| today, out of sample | 321 | 20 | -0.23 (-0.33, -0.14) | -6.8 (-10.5, -3.2) | +2.2 | -75.4 | 0.42 | 31 % | 68 % | 2.0 |
| **per slice, out of sample** | 302 | 42 | -0.23 (-0.33, -0.14) | -6.7 (-10.9, -2.4) | +2.2 | -70.0 | 0.50 | 30 % | 43 % | 2.2 |
| today, all 74 days | 1,048 | 18 | -0.31 (-0.36, -0.27) | -7.3 (-8.9, -5.7) | +1.8 | -326.7 | 0.28 | 30 % | 67 % | 2.2 |
| **per slice, all 74 days** | 868 | 38 | -0.29 (-0.34, -0.23) | -7.4 (-9.5, -5.3) | +1.7 | -249.4 | 0.42 | 37 % | 37 % | 2.2 |

**The account with C3-C5: today's exits**

| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 74 | -0.242 | -0.299 | +0.918 | -0.501 | 5 | 34 | 1 | 9 | -0.18349 |
| in sample | 50 | -0.257 | -0.334 | +0.159 | -0.500 | 4 | 24 | 0 | 5 | -0.08263 |
| out of sample | 24 | -0.213 | -0.225 | +0.918 | -0.501 | 1 | 10 | 1 | 4 | -0.10086 |

**The account with C3-C5: one exit per slice**

| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 74 | -0.216 | -0.247 | +0.745 | -0.513 | 8 | 27 | 0 | 8 | -0.16748 |
| in sample | 50 | -0.227 | -0.252 | +0.745 | -0.510 | 7 | 20 | 0 | 2 | -0.07592 |
| out of sample | 24 | -0.194 | -0.209 | +0.616 | -0.513 | 1 | 7 | 0 | 6 | -0.09156 |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today, trades with C3-C5 | 573 | 17 | -0.33 (-0.38, -0.27) | -9.2 (-11.3, -7.0) | -0.1 | -187.4 | 0.25 | 31 % | 64 % | 1.7 |
| per slice, trades with C3-C5 | 516 | 39 | -0.32 (-0.38, -0.26) | -8.7 (-11.3, -6.2) | +0.2 | -164.7 | 0.35 | 38 % | 39 % | 1.9 |

**How often each exit fills** (share of filled trades, C3-C5 out of the way)

- **today** (1048 trades): exit 1 697 (67 %), exit 2 360 (34 %), exit 3 147 (14 %), exit 4 140 (13 %), exit 5 10 (1 %).
  By level: X1 414 (40 %), X1+X2 94 (9 %), X1+X2+X3 11 (1 %), X1+X3 14 (1 %), X2 244 (23 %), X2+X3 12 (1 %), X3 111 (11 %), X4 304 (29 %), X5 (30 s signal) 140 (13 %), closed (C3, the data's end, a continuation) 44 (4 %), runner 10 (1 %), stopped (any slice) 1000 (95 %).
  Stopped after an exit: 684 trades, every stop fill net ≥ 0 in 75.
- **per slice** (868 trades): exit 1 320 (37 %), exit 2 72 (8 %), exit 3 20 (2 %), exit 4 32 (4 %), exit 5 1 (0 %).
  By level: X1 53 (6 %), X1+X2 2 (0 %), X1+X2+X3 1 (0 %), X2 22 (3 %), X3 18 (2 %), X4 186 (21 %), X5 (30 s signal) 139 (16 %), X5 (resting limit) 15 (2 %), closed (C3, the data's end, a continuation) 46 (5 %), runner 1 (0 %), stopped (any slice) 712 (82 %).
  Stopped after an exit: 116 trades, every stop fill net ≥ 0 in 99.

**The breakout add** (per slice, C3-C5 out of the way): fired on 404 trades of 868: filled on 353 (stopped on 323 of them, kept on 30), unfilled in its bar 51, refused by C2-C5 0. The 353 trades with the add filled: -0.13 R, -5.3 bp a trade. With C3-C5: fired 245, filled 198, stopped 175.
<!-- exits-per-slice:end -->

## Pullback slices (#222, PRD v3.25)

`adl-research playbook-replay --pullback-slices --report docs/research/playbook-replay.md` replays the same 74 days four times in one process (≈ 9 minutes under `nice -n 19`): today's rules (v3.24, with #214's half size on quiet days) and the same with pullback slices placed as the bot's live mode would (`trading/pullback.py`, the owner's refinement included: the open and the close beyond EMA 9, a close across SMA 20 ending the setup, the lateral test between the walls only), each without and with C3-C5. Sidecar: `playbook-replay-pullback-slices.json`. Run once, 2026-12-20.

**How the replay places them.** At each 5-minute close of an open trade (at least one slice open, fewer than 5 entered) the detector reads the close and the flow gate at that bar. A signal places a stop entry at the close with its own stop (one tick below the touch candle's low or 25 bp below the trigger, whichever is farther), sized by `check_order` and C2 with every open slice to its own stop; it fills in a later bar like a slice, moves to each next 30 s close while the gate is go, and is cancelled unfilled at the next 5-minute close. A filled one is one more slice for the exits (1 = 1). The trade's R counts each pullback slice to its own stop.

**Reading** (no rule chosen here; the owner decides):

- **Per trade, slightly worse, within the noise.** Out of sample −0.28 R, −8.4 bp (n 292) vs −0.23 R, −6.7 bp (n 302); in sample −0.33 vs −0.32 R. The CIs overlap.
- **It fires often enough to matter:** 181 signals in 119 of 828 trades, 169 pullback slices filled in 114 trades; 7 refused by C2-C5. The close across SMA 20 ended the setup in 149 trades.
- **The pullback slice's own result is negative:** −0.25 R of its own stop, −9.7 bp a slice (n 169, CI −0.42 to −0.07), 37 % winners, 76 % end at their stop. Both halves agree (−0.25 R in and out of sample).
- **It hurts the trades it joins:** those 113 trades made +0.06 R, +0.5 bp without it; with their pullback slices −0.12 R, −7.1 bp. The slice buys late in a move that the exits then close at the next ladder level or at its own stop.
- **The account with C3-C5: no real change:** −0.201 vs −0.196 % of B a day, 29 days at C3 vs 26, one C4 day (none today).
- The owner's three cases (2026-12-20) are after the replay's last day; they are the unit tests' examples.


<!-- pullback-slices:start -->
### Pullback slices vs today's rules (#222, PRD v3.25), the same 74 days, once

The replay of #198 four times in one process: today's rules (v3.24: one exit per slice, the breakout add) and the same with pullback slices placed as the bot's live mode would (`trading/pullback.py`: the trend test, the touch of EMA 9 with an open and a close above it, the lateral test between the walls, the close across SMA 20 ending the setup, the flow gate; its own stop; C2 with every slice to its own stop), each without and with C3-C5. R and bp as above, net of fees; a trade's R counts each pullback slice to its own stop.

**Per trade (C3-C5 out of the way)**

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today, in sample | 566 | 36 | -0.32 (-0.38, -0.25) | -7.8 (-10.2, -5.4) | +1.5 | -179.4 | 0.38 | 41 % | 34 % | 2.2 |
| **with pullbacks, in sample** | 536 | 35 | -0.33 (-0.39, -0.26) | -8.2 (-10.6, -5.9) | +1.1 | -175.2 | 0.37 | 39 % | 32 % | 2.4 |
| today, out of sample | 302 | 42 | -0.23 (-0.33, -0.14) | -6.7 (-10.9, -2.4) | +2.2 | -70.0 | 0.50 | 30 % | 43 % | 2.2 |
| **with pullbacks, out of sample** | 292 | 39 | -0.28 (-0.36, -0.19) | -8.4 (-12.4, -4.4) | +0.5 | -80.3 | 0.43 | 31 % | 42 % | 2.4 |
| today, all 74 days | 868 | 38 | -0.29 (-0.34, -0.23) | -7.4 (-9.5, -5.3) | +1.7 | -249.4 | 0.42 | 37 % | 37 % | 2.2 |
| **with pullbacks, all 74 days** | 828 | 37 | -0.31 (-0.36, -0.26) | -8.3 (-10.4, -6.2) | +0.9 | -255.6 | 0.39 | 36 % | 35 % | 2.4 |

**How often a pullback slice fires** (C3-C5 out of the way): 181 signals in 119 of 828 trades; 169 pullback slices filled, in 114 trades; 1 entries unfilled by the next 5-minute close, 7 refused by C2-C5; the setup ended by a close across SMA 20 in 149 trades. With C3-C5: 117 signals, 99 filled.

**Each pullback slice's own result** (its fills net of fees; R of its own stop)

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | stopped |
|---|---|---|---|---|---|
| in sample | 107 | 37 | -0.25 (-0.47, -0.02) | -9.3 (-17.3, -1.2) | 71 % |
| out of sample | 62 | 35 | -0.25 (-0.53, +0.03) | -10.5 (-21.0, -0.1) | 84 % |
| all 74 days | 169 | 37 | -0.25 (-0.42, -0.07) | -9.7 (-16.1, -3.4) | 76 % |
| with C3-C5, all | 99 | 39 | -0.17 (-0.42, +0.08) | -7.3 (-16.2, +1.6) | 69 % |

**The trades a pullback slice joined**, against the same trades without it (today):

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today, those trades | 113 | 58 | +0.06 (-0.12, +0.25) | +0.5 (-7.3, +8.3) | +9.3 | +7.1 | 1.19 | 22 % | 55 % | 2.4 |
| with their pullback slices | 114 | 44 | -0.12 (-0.27, +0.03) | -7.1 (-13.2, -0.9) | +2.2 | -13.7 | 0.69 | 20 % | 43 % | 3.8 |

**The account with C3-C5: today's rules**

| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 74 | -0.196 | -0.233 | +0.745 | -0.513 | 10 | 26 | 0 | 7 | -0.14491 |
| in sample | 50 | -0.210 | -0.252 | +0.745 | -0.510 | 8 | 19 | 0 | 1 | -0.06982 |
| out of sample | 24 | -0.166 | -0.149 | +0.616 | -0.513 | 2 | 7 | 0 | 6 | -0.07509 |

**The account with C3-C5: with pullback slices**

| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 reached | days under C5's lock | total BTC |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 74 | -0.201 | -0.165 | +1.003 | -0.573 | 11 | 29 | 1 | 10 | -0.14907 |
| in sample | 50 | -0.219 | -0.217 | +1.003 | -0.573 | 8 | 23 | 1 | 3 | -0.07365 |
| out of sample | 24 | -0.162 | -0.077 | +0.616 | -0.513 | 3 | 6 | 0 | 7 | -0.07542 |

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| today, trades with C3-C5 | 521 | 39 | -0.30 (-0.37, -0.24) | -8.2 (-10.9, -5.6) | +0.7 | -158.4 | 0.38 | 38 % | 39 % | 2.0 |
| with pullbacks, trades with C3-C5 | 468 | 37 | -0.34 (-0.40, -0.28) | -9.5 (-12.1, -7.0) | -0.5 | -159.3 | 0.32 | 36 % | 37 % | 2.2 |

**Exits filled** (share of filled trades, C3-C5 out of the way)

- **today** (868 trades): exit 1 320 (37 %), exit 2 72 (8 %), exit 3 20 (2 %), exit 4 32 (4 %), exit 5 1 (0 %).
  By level: X1 53 (6 %), X1+X2 2 (0 %), X1+X2+X3 1 (0 %), X2 22 (3 %), X3 18 (2 %), X4 186 (21 %), X5 (30 s signal) 139 (16 %), X5 (resting limit) 15 (2 %), closed (C3, the data's end, a continuation) 46 (5 %), runner 1 (0 %), stopped (any slice) 712 (82 %).
- **with pullbacks** (828 trades): exit 1 293 (35 %), exit 2 74 (9 %), exit 3 27 (3 %), exit 4 31 (4 %), exit 5 1 (0 %).
  By level: X1 55 (7 %), X1+X2 2 (0 %), X1+X2+X3 1 (0 %), X2 24 (3 %), X3 22 (3 %), X4 159 (19 %), X5 (30 s signal) 133 (16 %), X5 (resting limit) 15 (2 %), closed (C3, the data's end, a continuation) 46 (6 %), runner 1 (0 %), stopped (any slice) 693 (84 %).
<!-- pullback-slices:end -->
