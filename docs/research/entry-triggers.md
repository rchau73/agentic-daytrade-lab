# Entry triggers inside the range (study 4, the owner, 2026-12-30)

**Status:** research only (E5 evidence for E4 §3). Nothing here changes the bot. An entry change is tier 2: the owner decides.

## The owner's question

> "Can we do something about most of the slices entering immediately in the first 60–90 seconds after price enters the range? If we let the price enter deeper into the range and, when it returns, enter on the 30 seconds, that should give us a better entry level. We search for a rejection / reversion / support / resistance inside the range to trigger the slice. It should be simple rules like: a hammer candle; blended candles, two or three forming a hammer; an inner breakout of the 30-second candles on a swing high/low, on the 3:2 rule."

The background is study 2 (`entry-places.md`). On the live trades, the ones whose first slice filled deeper did better (beyond the border −14.1 bp, 0–25 % −6.3, 25–50 % −0.2, 50–75 % +5.4, each bucket under 30 trades), and the first slice fills at a median of 8 % into the range.

<!-- entry-triggers:verdict:start -->
## Verdict for the owner

**No trigger beats today's entry. Verdict: REJECT the triggers with the PRD's stop (12 of 12), and ITERATE, by the rule's letter, on 11 of the 12 with the trigger candle's stop. I would not pursue those 11: they lose clearly in sample. There is no challenger, so nothing changes (tier 2, your decision).** Backtest, 2026-10-07 → 2026-12-19, 5,687 decisions. The held-out days are 2026-11-26 → 2026-12-19 (1,383 decisions). 24 variants judged, none tuned, all pre-registered before the run.

**Part 1: your observation is right about the decision, not about the range.**
- **From the 5-minute decision, the first slice is fast.** Live (testnet, 214 slices of 92 trades, 2026-12-19 → 2026-12-30), E1 fills a median of **62 s** after the decision: **47 %** within 60 s and **61 %** within 90 s. The replay is the same (62 s; 41 % and 53 %). The later slices follow at about 2-minute steps (E2 129 s, E3 232 s, live).
- **From the price's first entry into the range, it is not fast.** E1 fills a median of **about 6 minutes** after the price entered the range (live 344–374 s, n 51; replay 358 s). Only **6 %** of the first slices fill within 60 s, and 6–8 % within 90 s. For all slices: 5–7 % and 7–8 % (live, n 122; the other 92 slices have no 30 s candle, or the price had stayed in the range over 6 h). By the 5-minute close, the price has usually been in the range for minutes already. The decision comes at that close, and the entry follows it at once.
- **The slices fill shallow.** The median depth is **9 %** of the width (live; replay 11 %). **39 %** fill beyond the entry border, on the edge's half-width, 27 % at 0–25 %, 21 % at 25–50 % and 13 % past the wall.

**Part 2: waiting deeper buys a better price, but not a better trade.**
- **The depth improves as intended.** Armed at 25 %, the first slice fills a median of 28–31 % into the range (T1, T2, ANYa); armed at 50 %, 42–49 %. Today's entry fills at 10 %. T3a's breakout enters high, at 3–26 %, because it buys above a swing high.
- **But the trades are worse, and most moves are missed.** Out of sample, every trigger with the PRD's stop loses more than today's entry. The difference is −1.9 to −7.5 bp a trade (today: −12.3 bp). The triggers fill only 2–25 % of the decisions (today 70 %) and miss 77–98 % of the moves that went our way (today 29 %). Their first target fills before the stop less often: 25–47 %, against 46 %. In sample, they were within ±2.5 bp of today, with every interval including 0. So the edge never appeared, in either half.
- **Even when the direction is right (the oracle, an upper bound you cannot trade alone),** the triggers make −12.6 to +10.4 bp out of sample against today's +12.0. The maker limits of study 2 make +26 to +29 bp. A buy-stop one tick above a hammer's high gives back much of the depth the wait gained: the price has already bounced. A limit buys at the level.
- **The tighter stop (one tick beyond the trigger candle)** turns most trades into small stop-outs. In sample the stop was 3–6 bp and the first target came first only 7–16 % of the time. Every tight variant lost 3.0–6.3 bp a trade against today, each interval below 0. Out of sample 11 of 12 show a better point estimate (+0.5 to +7.5 bp, every interval including 0). That is the rule's ITERATE, but the sign flipped between the halves, and December's wider candles widened that stop (6–11 bp). I read it as noise, not a lead.
- **The flow gate is not what hides an edge** (a diagnostic added after the first run, not pre-registered). The gate blocks a hammer often, because a buying hammer forms right after selling aggression. Without it, ANYa fills 25–60 % of the decisions and comes out at −1.3, −1.9 and +1.6 bp against today out of sample (each interval including 0), and about 0 to +1.5 in sample.
- **The sigma-defence decisions** (study 3, which may go live): 706 decisions, but only 90 out of sample. Every trigger has under 30 fills there out of sample, so nothing is readable. In sample, the best was D25-ANYa, +4.8 bp against today (−0.2 to +12.7).
- **T3b and ANYb** (the 1.5× reward-to-risk reading, not your rule) are in the tables as diagnostics. They were no better.
- **The one positive in this run is not a trigger.** Under this study's split, study 2's **F25 limit** (a maker limit 25 % into the range, the whole trade at one price) beats today by **+6.5 bp out of sample (+1.0 to +11.7)** and +5.5 in sample (+2.6 to +8.1). It is a reference here, not a pre-registered test, and study 2's caveat stands: the gain is mostly the taker fee it saves, and a real limit waits in the queue with adverse selection.

**Proposal (tier 2, your decision): do not change the entry.** If you want depth, the evidence points to study 2's next step: a **paper shadow of a maker limit at F25**, next to today's entry. A deeper 30 s trigger is not it.

| variant | fills out of sample | depth 1st | net bp out (95 % CI) | Δ vs TODAY out (95 % CI) | Δ vs TODAY in sample (95 % CI) | oracle (b) out: net bp | verdict |
|---|---:|---:|---|---|---|---:|---|
| TODAY | 972 (70%) | 10% | -12.3 (-17.6, -5.9) | — | — | +12.0 | the base |
| F25 | 375 (27%) | 25% | -5.8 (-12.3, +1.6) | +6.5 (+1.0, +11.7) | +5.5 (+2.6, +8.1) | +25.6 | reference (study 2's place, one price) |
| WALL | 367 (27%) | 50% | -7.3 (-14.9, +0.9) | +5.0 (-0.8, +10.7) | +5.2 (+2.3, +8.1) | +26.1 | reference (study 2's place, one price) |
| AVERAGE | 282 (20%) | 33% | -8.8 (-17.1, +0.4) | +3.5 (-3.6, +10.8) | +4.4 (+2.2, +6.9) | +28.7 | reference (study 2's place, one price) |
| D00-T1 | 134 (10%) | 23% | -18.2 (-27.3, -7.7) | -5.9 (-13.6, +2.4) | +1.8 (-1.2, +4.6) | +1.1 | REJECT |
| D00-T2 | 220 (16%) | 14% | -16.1 (-23.0, -7.4) | -3.8 (-8.9, +1.4) | +1.1 (-0.8, +3.2) | +6.7 | REJECT |
| D00-T3a | 86 (6%) | 3% | -16.3 (-26.3, -6.1) | -4.0 (-12.2, +3.8) | +1.7 (-1.4, +4.8) | +9.5 | REJECT |
| D00-ANYa | 352 (25%) | 15% | -17.9 (-24.7, -10.3) | -5.6 (-9.4, -1.7) | +0.9 (-0.7, +2.6) | +7.0 | REJECT |
| D25-T1 | 95 (7%) | 31% | -19.3 (-28.3, -8.9) | -7.0 (-15.8, +1.9) | +1.5 (-1.9, +4.8) | -8.3 | REJECT |
| D25-T2 | 161 (12%) | 28% | -18.7 (-26.6, -10.9) | -6.4 (-13.7, -0.2) | +1.7 (-0.7, +4.6) | +1.9 | REJECT |
| D25-T3a | 61 (4%) | 8% | -16.8 (-28.2, -5.5) | -4.5 (-15.3, +4.6) | -0.0 (-3.9, +3.8) | +10.4 | REJECT |
| D25-ANYa | 251 (18%) | 28% | -19.8 (-27.2, -12.6) | -7.5 (-13.9, -2.2) | +0.8 (-1.2, +3.2) | +2.9 | REJECT |
| D50-T1 | 51 (4%) | 49% | -14.6 (-26.8, +1.1) | -2.3 (-14.2, +12.4) | +1.2 (-5.1, +7.7) | -12.6 | REJECT |
| D50-T2 | 83 (6%) | 43% | -14.2 (-24.4, -4.0) | -1.9 (-11.0, +7.7) | +0.3 (-4.6, +5.7) | +6.9 | REJECT |
| D50-T3a | 30 (2%) | 26% | -18.8 (-37.5, -3.1) | -6.5 (-24.3, +9.1) | -2.3 (-9.4, +4.9) | -3.4 | REJECT |
| D50-ANYa | 132 (10%) | 42% | -15.9 (-25.1, -6.7) | -3.6 (-11.3, +4.4) | +0.2 (-4.6, +5.4) | +4.6 | REJECT |
| D00-T1-tight | 134 (10%) | 23% | -7.2 (-11.9, -0.1) | +5.1 (-1.0, +12.2) | -3.6 (-5.9, -1.6) | not run | ITERATE |
| D00-T2-tight | 220 (16%) | 14% | -9.9 (-13.2, -6.3) | +2.4 (-2.1, +6.5) | -3.1 (-5.5, -0.8) | not run | ITERATE |
| D00-T3a-tight | 86 (6%) | 3% | -11.3 (-15.8, -7.1) | +1.0 (-6.3, +6.8) | -3.5 (-5.8, -1.3) | not run | ITERATE |
| D00-ANYa-tight | 352 (25%) | 15% | -11.2 (-13.6, -8.5) | +1.1 (-3.6, +5.3) | -3.3 (-5.6, -1.3) | not run | ITERATE |
| D25-T1-tight | 95 (7%) | 31% | -8.3 (-13.1, -0.9) | +4.0 (-3.4, +12.0) | -3.8 (-6.0, -1.8) | not run | ITERATE |
| D25-T2-tight | 161 (12%) | 28% | -11.0 (-15.1, -6.4) | +1.3 (-3.7, +5.8) | -3.0 (-5.5, -0.6) | not run | ITERATE |
| D25-T3a-tight | 61 (4%) | 8% | -11.8 (-16.4, -6.5) | +0.5 (-5.6, +6.6) | -4.8 (-7.3, -2.4) | not run | ITERATE |
| D25-ANYa-tight | 251 (18%) | 28% | -11.4 (-14.0, -8.4) | +0.9 (-4.1, +5.3) | -3.7 (-6.1, -1.5) | not run | ITERATE |
| D50-T1-tight | 51 (4%) | 49% | -4.8 (-14.4, +9.0) | +7.5 (-3.4, +21.2) | -3.4 (-6.1, -0.9) | not run | ITERATE |
| D50-T2-tight | 83 (6%) | 43% | -10.6 (-16.5, -3.5) | +1.7 (-4.9, +8.9) | -4.4 (-7.4, -1.4) | not run | ITERATE |
| D50-T3a-tight | 30 (2%) | 26% | -15.3 (-18.7, -8.9) | -3.0 (-8.5, +3.1) | -6.3 (-9.5, -3.1) | not run | REJECT |
| D50-ANYa-tight | 132 (10%) | 42% | -10.2 (-14.5, -4.6) | +2.1 (-3.5, +8.1) | -4.4 (-7.1, -1.9) | not run | ITERATE |
| D00-ANYa-NG | 835 (60%) | 17% | -13.6 (-19.3, -7.0) | -1.3 (-3.6, +1.1) | -0.0 (-1.2, +1.2) | +11.7 | post-hoc diagnostic (no gate) |
| D25-ANYa-NG | 614 (44%) | 29% | -14.2 (-20.1, -7.5) | -1.9 (-5.5, +1.3) | +1.0 (-1.1, +3.1) | +11.1 | post-hoc diagnostic (no gate) |
| D50-ANYa-NG | 344 (25%) | 45% | -10.7 (-17.0, -3.0) | +1.6 (-3.0, +6.9) | +1.5 (-1.9, +5.3) | +13.4 | post-hoc diagnostic (no gate) |

Backtest figures, net of fees (taker 0.05 % on the stop entries, stops, X5, the runner; maker 0 % on resting exits), bp of the filled notional. The intervals resample whole days. ⚠: under 30 trades. F25, WALL and AVERAGE are study 2's one-price places, for reference. The "-NG" rows are post-hoc diagnostics. **Multiple comparisons:** 24 variants judged (39 with the diagnostics and post-hoc rows), 3 conditions, 2 samples, 9 split buckets. A few good-looking cells are what chance gives.

## What would make this wrong

- **Bars, not seconds.** The triggers read closed 30 s candles, and inside a bar the worse order is assumed (a bar that fills a slice and reaches its stop stops it). That is harsher on the tight stop, whose stop often sits inside the fill bar's range.
- **The decision's lifetime is 5 minutes.** A trigger must form and fill before the next 5-minute close, and most first slices come 2.5–3.5 minutes after the decision. Live, a build continues across later decisions. A longer arming window, a new variant, would fill more, and it could change the result.
- **The definitions are mechanical.** The hammer (2× body, 60 % wick, upper third), the merge of 2–3 candles and the 3:2 swings over 20 minutes are simple readings. Your eye on the chart may pick other candles.
- **The swing lookback and the inside-the-range test** (the swing low between the range's low and high, from the decision's 5-minute candle) were fixed choices. T3a fired rarely (2–6 % of decisions).
- **Rebuilt walls and study 2's decisions.** A different wall changes the range, its depth and every trigger. The sigma match covers 5,195 of 5,687 decisions.
- **Live timing to the 30 s bar.** The monitor keeps 30 s candles, so the entry into the range is known only to its bar, and 92 of 214 live slices have no entry time. The replay reads it to the second on the 1 s bars and agrees.
- **One cut, 24 held-out days.** In December the losses are larger for every entry (today −12.3 bp against −6.3 in sample).
<!-- entry-triggers:verdict:end -->

## Pre-registration (written and committed before the run)

Everything in this section was fixed before any trigger was simulated on any day, in sample or held out. Nothing was tuned afterwards. One amendment, also before the run: the owner's clarification of the 3:2 rule (T3a below).

### Part 1: measure the claim

- **Live** (testnet, the bot's journal through the monitor's read-only API, 2026-12-19 onwards). For each entry slice (E1–E5) of each trade:
  - the seconds from the trade's 5-minute decision (`decided_at`), and from the 5-minute decision the slice was placed under (the slice's `candle_time`);
  - the seconds from the price's first entry into the trade's range. That is the first 30 s bar touching the range after the last bar entirely outside it, looking back from the fill at most 6 h. The monitor keeps 30 s candles only, so the entry is known to its 30 s bar: the report gives the delay from that bar's start (the longer reading) and from its end (the shorter);
  - the share of slices filled within 60 s and within 90 s;
  - the depth into the range at the fill (0 = the border the price enters through, 0.5 = the wall, 1 = the far border; below 0 = on the entry side's edge).
- **Backtest replay:** the same for the playbook replay's own trades with the live rules (`first_exit_target.LIVE`, C3–C5 out of the way), 2026-10-07 → 2026-12-19. There the fill second and the entry second are read from the perpetual's 1 s bars (on the spot days, the 30 s bar's end and start).

### Part 2: the triggers

**The decisions** are study 2's: every look-to decision of the playbook replay at a 5-minute close, with its range, edge, PRD stop and lifetime (to the next 5-minute close) (`entry_places.capture`).

**Arming.** A decision arms once price has gone at least **D** into the range from the entry side (a buy: the range's high minus D × width). Its 30 s close at the decision counts, and after it each later bar's adverse extreme (a buy: its low). **D ∈ {0 %, 25 %, 50 %}.** A trigger candle must close at or after the bar that armed it.

**Triggers,** on closed 30 s candles, mirrored for a short:
- **T1 hammer:** the lower wick (min(open, close) − low) is ≥ 2 × the body and ≥ 60 % of the high–low, and the close is in the upper third of the high–low.
- **T2 blended hammer:** the last 2, else the last 3, consecutive 30 s candles merged (first open, max high, min low, last close) pass T1's test. The merged candle is the trigger candle.
- **T3 inner breakout:** a confirmed 30 s swing low inside the range (its low between the range's low and high), from the decision's 5-minute candle onwards, then the first 30 s close above the last confirmed 30 s swing high (the close before it was not above it). Swings are looked for over the last 40 bars (20 min). The trigger candle is the breakout candle.
  - **T3a, the owner's 3:2 rule** (clarified 2026-12-30, before the run): a **swing high** is a 30 s candle with **3 candles on its left and 2 on its right that all have lower highs**; a **swing low** is the mirror (3 left and 2 right, all with higher lows). A swing is **known only once its 2nd right-hand candle has closed**, never at the swing candle itself.
  - **T3b (a diagnostic, not the owner's rule):** the other reading first pre-registered: swings of 2 and 2, and the trigger taken only when the reward to the first target (the bot's first resting exit, `exits.resting_exits`, for a one-slice position at the entry price) is at least 1.5 × the risk to the stop. The owner's clarification dropped it; it is reported, labelled, and left out of the verdict and the variant count.
- **ANYa:** the first of T1, T2 and T3a on each close: what the owner described. (**ANYb**, the same with T3b, is a diagnostic too.)

**The order.** At the trigger candle's close, with the flow gate go (the replay's: our side's decayed aggression ≥ 1.2 × the other's; go on the spot days with no aggressor side), a **buy-stop one tick above the trigger candle's high** (a sell-stop one tick below its low). It is placed only inside the range and its edge and short of the stop. It fills at its trigger plus a tick (the open plus a tick on a gap), never past the 10-point slip cap, taker. A later trigger replaces an unfilled order; a 30 s close with the gate no-go cancels it; it expires with the decision.

**Slices.** Each fill is one slice of B ÷ 5 (B ÷ 10 on a quiet day), at most 5. A later slice needs a new trigger, at a close at or after the previous fill's bar. The build ends at the decision's expiry, the first stop that fires, the first exit taken, or the fifth slice.

**Everything else is fixed:**
- **The stop:** the PRD's (the last 5-minute swing, capped at the edge), one stop shared by every slice. **A tighter variant ("-tight")** gives each slice its own stop one tick beyond its trigger candle's low (a short: its high), never farther than the PRD's.
- **The exits:** the replay's, through the bot's `trading/exits` (study 2's `follow`, extended to slices that fill at different bars): the first exit at EMA 9 or SMA 20 paying the slice's fees, one exit per slice, the break-even that pays its fees, the wall ladder, X5's 30 s signal, the runner, a 24 h horizon.
- **Fees:** taker 0.05 % on the stop entries, the stops, X5, the runner and the horizon close; maker 0 % on resting exits. Inside a 30 s bar the worse order: a bar that fills a slice and reaches its stop stops it.

**The variants judged: 24,** 3 depths × 4 triggers (T1, T2, T3a, ANYa) × 2 stops, named `D<depth>-<trigger>[-tight]` (`D25-T1`, `D50-ANYa-tight`). Plus 12 diagnostics (T3b, ANYb), not judged.

**The baselines:**
- **TODAY** (sliced): today's entry, D = 0, a stop at each 30 s close inside the range and its edge, moved by every new close, gated, one slice per fill. It is the base every variant is compared with.
- **TODAY-1P, F25, WALL, AVERAGE:** study 2's places, simulated as study 2 did (the whole trade at one price; F25, WALL and AVERAGE are maker limits). They are for reference: they are not sliced.

**Conditions:** (a) every decision; (b) only the decisions whose direction proved right (study 1's label: one range width our way before one against within 60 min): an **oracle, an upper bound that cannot be traded alone**; (c) the **σ-defence decisions** (study 3's rows, `direction-filters`: the wall range within one width of a ±1σ/±2σ level, and the decision in the wall's defence direction: a buy at a put wall, a sell at a call wall), matched on the decision's time and direction.

**Samples:** in sample 2026-10-07 → 2026-11-25; **out of sample 2026-11-26 → 2026-12-19** (`playbook_study.OOS_FROM`).

**Figures per variant:** the fill rate and the share of right moves missed; the entry depth (the first slice's and the average entry's); the slices a trade; MAE, MFE and the stop distance (bp from the average entry); the first target filled before the stop; the net bp a trade with a 95 % by-day bootstrap interval (2,000 draws); the difference to TODAY on the same days; the weekly result in B and the max drawdown in B (one trade at a time, in decision order). **Splits:** session (Asia 00–08, Europe 08–13, US 13–24 UTC), wall side, gamma. Buckets under 30 trades are flagged.

### Decision rule

- **CHALLENGER IN PAPER:** out of sample, every decision, it beats TODAY with the by-day 95 % interval of the difference above 0, it has at least 30 trades, and its mean beats TODAY's in at least two of the three sessions.
- **ITERATE:** a better point estimate out of sample, but the interval includes 0 or the sessions disagree.
- **REJECT:** no better than TODAY out of sample, or under 30 trades.

The rule is applied to the 24 judged variants. With 24 variants (36 with the diagnostics), 3 conditions, 2 samples and 9 split buckets, a handful of "good" cells is what chance alone gives; only a variant that passes the rule, or that agrees in sample and out of sample, is worth reading.

<!-- entry-triggers:results:start -->
### Results, 2026-10-07 → 2026-12-19 (backtest: study 2's decisions on rebuilt walls; each variant on every decision alone)

**5,687 decisions** (4,304 in sample to 2026-11-25, 1,383 out of sample from 2026-11-26); right direction 1,496 (26%); sigma-defence 706 (matched to study 3's rows: 5,195 of 5,687). **Variants judged: 24**; 12 diagnostics (T3b, ANYb: not the owner's rule), 3 post-hoc diagnostics (ANYa without the gate, added after the first run) and 5 baselines; none tuned.

Net of fees, bp of the filled notional. depth: 0 % the border the price enters through, 50 % the wall, 100 % the far border; the first slice's and the average entry's, medians. 1st fill s: median seconds from the decision's close to the close of the first slice's bar. The intervals resample whole days. Weekly B and the drawdown: one trade at a time, in decision order. ⚠: under 30 trades.

#### Part 1: when and where the slices fill

**Live (testnet, the journal, 2026-12-19 → 2026-12-30).** The entry into the range is read on the monitor's 30 s candles: where two values are given, the first counts from the end of the 30 s bar the price entered in, the second from its start. A slice with no candles around it has no entry time.

| slice | n | from the trade's decision: median s (IQR) | ≤ 60 s | ≤ 90 s | from the 5-min decision it was placed under: median s, ≤ 60 / ≤ 90 s | from the price's entry into the range: median s (n) | ≤ 60 s | ≤ 90 s | depth: median (IQR) | beyond / 0-25 / 25-50 / ≥ 50 % |
|---|---:|---|---:|---:|---|---|---|---|---|---|
| E1-E5 | 214 | 135 (57-251) | 26% | 36% | 96, 31% / 44% | 546-576 (n 122) | 5%-7% | 7%-8% | 9% (-11%-36%) | 39% / 27% / 21% / 13% |
| E1 | 92 | 62 (31-136) | 47% | 61% | 60, 50% / 65% | 344-374 (n 51) | 6% | 6%-8% | 8% (-8%-39%) | 36% / 28% / 24% / 12% |
| E2 | 61 | 129 (63-274) | 20% | 30% | 121, 21% / 33% | 542-572 (n 33) | 3%-6% | 6% | 1% (-11%-38%) | 48% / 21% / 18% / 13% |
| E3 | 30 | 232 (155-386) | 0% | 13% | 150, 13% / 37% | 667-697 (n 19) | 5%-11% | 11% | 17% (-14%-35%) | 33% / 30% / 20% / 17% |
| E4 | 18 | 263 (187-396) | 0% | 0% | 141, 17% / 22% | 949-979 (n 12) | 8%-17% | 17% | 13% (-13%-31%) | 39% / 28% / 22% / 11% |
| E5 | 13 | 246 (239-423) | 0% | 0% | 154, 0% / 0% | 1293-1323 (n 7) | 0% | 0% | 20% (-13%-30%) | 31% / 38% / 15% / 15% |

**Backtest replay (the live rules, 2026-10-07 → 2026-12-19).** Fill and entry read to the second on the perpetual's 1 s bars (the spot days: the 30 s bars). E1-E5 are the build's slices; the other rows are the replay's other entries.

| slice | n | from the trade's decision: median s (IQR) | ≤ 60 s | ≤ 90 s | from the 5-min decision it was placed under: median s, ≤ 60 / ≤ 90 s | from the price's entry into the range: median s (n) | ≤ 60 s | ≤ 90 s | depth: median (IQR) | beyond / 0-25 / 25-50 / ≥ 50 % |
|---|---:|---|---:|---:|---|---|---|---|---|---|
| E1-E5 | 2478 | 211 (91-365) | 15% | 22% | 121, 25% / 36% | 469 (n 1735) | 10% | 14% | 11% (-11%-38%) | 37% / 27% / 20% / 17% |
| E1 | 757 | 62 (7-181) | 41% | 53% | 61, 45% / 58% | 358 (n 532) | 10% | 15% | 14% (-10%-43%) | 36% / 25% / 18% / 22% |
| E2 | 583 | 157 (91-271) | 11% | 21% | 121, 19% / 32% | 436 (n 409) | 11% | 14% | 10% (-11%-38%) | 38% / 26% / 20% / 17% |
| E3 | 471 | 242 (152-391) | 0% | 5% | 151, 14% / 23% | 508 (n 328) | 12% | 14% | 9% (-13%-36%) | 39% / 26% / 20% / 15% |
| E4 | 367 | 361 (241-511) | 0% | 0% | 151, 16% / 23% | 593 (n 256) | 8% | 12% | 10% (-11%-36%) | 38% / 28% / 20% / 15% |
| E5 | 300 | 451 (301-631) | 0% | 0% | 160, 17% / 24% | 640 (n 210) | 10% | 11% | 9% (-8%-33%) | 34% / 31% / 23% / 12% |
| pullback | 8 | 2254 (542-3301) | 0% | 0% | 2, 100% / 100% | 854 (n 4) | 0% | 0% | -38% (-108%-11%) | 50% / 38% / 0% / 12% |
| re-entry | 50 | 2791 (1427-6490) | 0% | 0% | 91, 34% / 48% | 2245 (n 25) | 4% | 4% | 0% (-73%-50%) | 50% / 6% / 20% / 24% |

#### Part 2: the triggers

##### (a) every decision, in sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 4,304 | 3,625 84% | 21% | 2.8 | 17% / 16% | 60 | 18 | 26 | 30 | 52% | -6.3 (-8.5, -3.9) | — | +2.4 | 8.7 | -0.017 (-0.024, -0.010) | 0.15 |
| TODAY-1P | 4,304 | 3,625 84% | 21% | 5.0 | 17% / 17% | 60 | 17 | 31 | 30 | 54% | -6.5 (-8.7, -4.1) | -0.2 (-0.9, +0.5) | +2.7 | 9.2 | -0.036 (-0.050, -0.023) | 0.31 |
| F25 | 4,304 | 898 21% | 80% | 5.0 | 25% / 25% | 90 | 18 | 33 | 31 | 57% | -0.8 (-4.0, +2.6) | +5.5 (+2.6, +8.1) | +3.3 | 4.2 | -0.003 (-0.012, +0.005) | 0.05 |
| WALL | 4,304 | 779 18% | 85% | 5.0 | 50% / 50% | 90 | 18 | 37 | 26 | 46% | -1.1 (-4.7, +2.9) | +5.2 (+2.3, +8.1) | +3.1 | 4.3 | -0.006 (-0.021, +0.009) | 0.08 |
| AVERAGE | 4,304 | 972 23% | 84% | 5.0 | 32% / 32% | 90 | 16 | 31 | 27 | 49% | -1.9 (-5.6, +2.1) | +4.4 (+2.2, +6.9) | +2.4 | 4.3 | -0.007 (-0.020, +0.007) | 0.10 |
| D00-T1 | 4,304 | 536 12% | 89% | 1.1 | 23% / 22% | 180 | 18 | 22 | 30 | 51% | -4.5 (-8.6, -0.3) | +1.8 (-1.2, +4.6) | +3.7 | 8.2 | -0.003 (-0.006, -0.000) | 0.03 |
| D00-T2 | 4,304 | 943 22% | 80% | 1.1 | 19% / 19% | 150 | 17 | 22 | 28 | 49% | -5.2 (-8.3, -2.0) | +1.1 (-0.8, +3.2) | +3.0 | 8.3 | -0.002 (-0.005, +0.001) | 0.03 |
| D00-T3a | 4,304 | 443 10% | 89% | 1.1 | 8% / 8% | 150 | 20 | 24 | 34 | 53% | -4.6 (-9.2, +0.0) | +1.7 (-1.4, +4.8) | +3.6 | 8.1 | -0.002 (-0.006, +0.001) | 0.03 |
| D00-ANYa | 4,304 | 1,484 34% | 67% | 1.3 | 18% / 18% | 150 | 18 | 23 | 30 | 50% | -5.4 (-8.7, -2.0) | +0.9 (-0.7, +2.6) | +2.9 | 8.2 | -0.005 (-0.009, +0.000) | 0.05 |
| D00-T3b (diagnostic) | 4,304 | 261 6% | 94% | 1.1 | 14% / 14% | 150 | 16 | 22 | 23 | 34% | -8.9 (-13.8, -3.0) | -2.6 (-6.6, +2.3) | +0.1 | 9.0 | -0.002 (-0.004, +0.000) | 0.02 |
| D00-ANYb (diagnostic) | 4,304 | 1,390 32% | 70% | 1.3 | 20% / 19% | 150 | 17 | 23 | 28 | 48% | -5.6 (-8.6, -2.4) | +0.7 (-0.7, +2.4) | +2.7 | 8.3 | -0.005 (-0.010, -0.001) | 0.05 |
| D25-T1 | 4,304 | 341 8% | 93% | 1.1 | 34% / 34% | 180 | 17 | 23 | 27 | 45% | -4.8 (-9.5, -0.2) | +1.5 (-1.9, +4.8) | +3.6 | 8.4 | -0.002 (-0.005, +0.000) | 0.02 |
| D25-T2 | 4,304 | 600 14% | 87% | 1.1 | 32% / 32% | 180 | 16 | 23 | 26 | 46% | -4.6 (-7.8, -0.9) | +1.7 (-0.7, +4.6) | +3.7 | 8.3 | -0.000 (-0.004, +0.003) | 0.02 |
| D25-T3a | 4,304 | 246 6% | 94% | 1.0 | 25% / 25% | 150 | 19 | 22 | 33 | 50% | -6.3 (-11.4, -1.1) | -0.0 (-3.9, +3.8) | +1.9 | 8.2 | -0.001 (-0.004, +0.001) | 0.02 |
| D25-ANYa | 4,304 | 920 21% | 80% | 1.3 | 32% / 31% | 150 | 17 | 23 | 28 | 46% | -5.5 (-9.0, -1.9) | +0.8 (-1.2, +3.2) | +2.9 | 8.3 | -0.002 (-0.006, +0.001) | 0.03 |
| D25-T3b (diagnostic) | 4,304 | 160 4% | 97% | 1.1 | 29% / 29% | 150 | 15 | 20 | 22 | 32% | -9.1 (-14.7, -2.3) | -2.8 (-7.8, +3.2) | -0.0 | 9.1 | -0.001 (-0.003, +0.001) | 0.01 |
| D25-ANYb (diagnostic) | 4,304 | 876 20% | 82% | 1.2 | 32% / 32% | 150 | 16 | 23 | 26 | 45% | -5.4 (-8.6, -1.9) | +0.9 (-1.1, +3.3) | +3.0 | 8.4 | -0.003 (-0.007, +0.001) | 0.03 |
| D50-T1 | 4,304 | 134 3% | 98% | 1.0 | 56% / 55% | 210 | 17 | 24 | 24 | 37% | -5.1 (-11.5, +1.6) | +1.2 (-5.1, +7.7) | +3.6 | 8.7 | -0.001 (-0.003, +0.000) | 0.01 |
| D50-T2 | 4,304 | 234 5% | 95% | 1.1 | 51% / 51% | 180 | 15 | 24 | 22 | 35% | -6.1 (-10.7, -0.3) | +0.3 (-4.6, +5.7) | +2.7 | 8.7 | -0.002 (-0.003, -0.001) | 0.02 |
| D50-T3a | 4,304 | 90 2% | 98% | 1.1 | 37% / 37% | 195 | 21 | 22 | 30 | 41% | -8.6 (-16.1, -0.6) | -2.3 (-9.4, +4.9) | +0.1 | 8.7 | -0.001 (-0.003, +0.000) | 0.01 |
| D50-ANYa | 4,304 | 372 9% | 93% | 1.2 | 50% / 49% | 180 | 17 | 24 | 24 | 38% | -6.1 (-11.4, -0.5) | +0.2 (-4.6, +5.4) | +2.5 | 8.7 | -0.004 (-0.006, -0.002) | 0.03 |
| D50-T3b (diagnostic) | 4,304 | 65 2% | 99% | 1.1 | 40% / 40% | 180 | 17 | 16 | 22 | 26% | -14.8 (-22.1, -7.1) | -8.5 (-15.8, -1.0) | -5.5 | 9.3 | -0.002 (-0.002, -0.001) | 0.01 |
| D50-ANYb (diagnostic) | 4,304 | 356 8% | 93% | 1.2 | 51% / 50% | 180 | 16 | 23 | 23 | 36% | -6.9 (-11.6, -1.3) | -0.6 (-5.3, +4.8) | +1.8 | 8.8 | -0.004 (-0.005, -0.002) | 0.03 |
| D00-ANYa-NG (post hoc) | 4,304 | 2,685 62% | 35% | 1.8 | 19% / 17% | 120 | 19 | 25 | 32 | 51% | -6.3 (-9.2, -3.2) | -0.0 (-1.2, +1.2) | +2.1 | 8.4 | -0.012 (-0.019, -0.004) | 0.11 |
| D25-ANYa-NG (post hoc) | 4,304 | 1,730 40% | 57% | 1.8 | 32% / 31% | 120 | 19 | 26 | 30 | 48% | -5.3 (-8.5, -1.4) | +1.0 (-1.1, +3.1) | +3.2 | 8.5 | -0.008 (-0.013, -0.003) | 0.08 |
| D50-ANYa-NG (post hoc) | 4,304 | 740 17% | 83% | 1.6 | 50% / 48% | 150 | 18 | 27 | 26 | 41% | -4.8 (-9.0, -0.1) | +1.5 (-1.9, +5.3) | +3.9 | 8.6 | -0.005 (-0.010, -0.001) | 0.05 |

##### (a) every decision, out of sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 1,383 | 972 70% | 29% | 2.4 | 10% / 9% | 90 | 26 | 34 | 41 | 46% | -12.3 (-17.6, -5.9) | — | -3.7 | 8.6 | -0.030 (-0.047, -0.013) | 0.12 |
| TODAY-1P | 1,383 | 972 70% | 29% | 5.0 | 10% / 10% | 90 | 25 | 41 | 40 | 49% | -12.1 (-17.6, -5.3) | +0.2 (-1.4, +1.9) | -2.9 | 9.2 | -0.045 (-0.049, -0.041) | 0.18 |
| F25 | 1,383 | 375 27% | 78% | 5.0 | 25% / 25% | 60 | 24 | 42 | 36 | 52% | -5.8 (-12.3, +1.6) | +6.5 (+1.0, +11.7) | -1.6 | 4.2 | -0.024 (-0.043, -0.004) | 0.10 |
| WALL | 1,383 | 367 27% | 85% | 5.0 | 50% / 50% | 90 | 22 | 43 | 29 | 38% | -7.3 (-14.9, +0.9) | +5.0 (-0.8, +10.7) | -3.0 | 4.4 | -0.024 (-0.037, -0.010) | 0.09 |
| AVERAGE | 1,383 | 282 20% | 85% | 5.0 | 33% / 33% | 90 | 26 | 43 | 38 | 45% | -8.8 (-17.1, +0.4) | +3.5 (-3.6, +10.8) | -4.5 | 4.3 | -0.004 (-0.036, +0.028) | 0.05 |
| D00-T1 | 1,383 | 134 10% | 93% | 1.1 | 23% / 23% | 150 | 26 | 25 | 36 | 31% | -18.2 (-27.3, -7.7) | -5.9 (-13.6, +2.4) | -9.5 | 8.6 | -0.007 (-0.013, -0.002) | 0.03 |
| D00-T2 | 1,383 | 220 16% | 85% | 1.1 | 14% / 13% | 180 | 28 | 29 | 39 | 38% | -16.1 (-23.0, -7.4) | -3.8 (-8.9, +1.4) | -7.8 | 8.2 | -0.008 (-0.012, -0.003) | 0.04 |
| D00-T3a | 1,383 | 86 6% | 94% | 1.0 | 3% / 2% | 180 | 31 | 26 | 46 | 47% | -16.3 (-26.3, -6.1) | -4.0 (-12.2, +3.8) | -8.4 | 7.9 | -0.005 (-0.008, -0.001) | 0.02 |
| D00-ANYa | 1,383 | 352 25% | 77% | 1.3 | 15% / 13% | 150 | 28 | 28 | 40 | 36% | -17.9 (-24.7, -10.3) | -5.6 (-9.4, -1.7) | -9.4 | 8.5 | -0.015 (-0.024, -0.006) | 0.07 |
| D00-T3b (diagnostic) | 1,383 | 55 4% | 95% | 1.0 | 19% / 19% | 180 | 33 | 34 | 40 | 29% | -23.1 (-37.7, -6.5) | -10.8 (-24.4, +3.7) | -14.2 | 8.9 | -0.004 (-0.007, -0.000) | 0.01 |
| D00-ANYb (diagnostic) | 1,383 | 335 24% | 78% | 1.2 | 16% / 15% | 150 | 28 | 29 | 39 | 35% | -17.2 (-24.3, -8.9) | -4.9 (-9.0, -0.8) | -8.7 | 8.5 | -0.012 (-0.022, -0.002) | 0.05 |
| D25-T1 | 1,383 | 95 7% | 95% | 1.1 | 31% / 31% | 150 | 24 | 23 | 33 | 26% | -19.3 (-28.3, -8.9) | -7.0 (-15.8, +1.9) | -10.5 | 8.8 | -0.006 (-0.009, -0.003) | 0.02 |
| D25-T2 | 1,383 | 161 12% | 90% | 1.1 | 28% / 26% | 180 | 28 | 26 | 37 | 32% | -18.7 (-26.6, -10.9) | -6.4 (-13.7, -0.2) | -10.2 | 8.5 | -0.009 (-0.012, -0.006) | 0.04 |
| D25-T3a | 1,383 | 61 4% | 95% | 1.0 | 8% / 8% | 180 | 31 | 27 | 46 | 44% | -16.8 (-28.2, -5.5) | -4.5 (-15.3, +4.6) | -8.7 | 8.1 | -0.003 (-0.006, -0.001) | 0.02 |
| D25-ANYa | 1,383 | 251 18% | 84% | 1.2 | 28% / 26% | 150 | 28 | 26 | 38 | 31% | -19.8 (-27.2, -12.6) | -7.5 (-13.9, -2.2) | -11.1 | 8.7 | -0.014 (-0.022, -0.007) | 0.06 |
| D25-T3b (diagnostic) | 1,383 | 46 3% | 96% | 1.0 | 24% / 24% | 180 | 34 | 38 | 41 | 30% | -22.4 (-39.5, -4.5) | -10.1 (-26.7, +5.5) | -13.6 | 8.8 | -0.004 (-0.007, -0.001) | 0.02 |
| D25-ANYb (diagnostic) | 1,383 | 241 17% | 85% | 1.2 | 28% / 28% | 150 | 28 | 27 | 37 | 31% | -18.9 (-26.1, -11.5) | -6.6 (-12.7, -1.6) | -10.3 | 8.7 | -0.011 (-0.018, -0.005) | 0.05 |
| D50-T1 | 1,383 | 51 4% | 98% | 1.1 | 49% / 49% | 180 | 21 | 26 | 27 | 25% | -14.6 (-26.8, +1.1) | -2.3 (-14.2, +12.4) | -5.7 | 8.9 | -0.003 (-0.007, +0.000) | 0.01 |
| D50-T2 | 1,383 | 83 6% | 95% | 1.0 | 43% / 43% | 180 | 23 | 28 | 30 | 28% | -14.2 (-24.4, -4.0) | -1.9 (-11.0, +7.7) | -5.6 | 8.6 | -0.003 (-0.005, -0.001) | 0.01 |
| D50-T3a | 1,383 | 30 2% | 98% | 1.0 | 26% / 24% | 195 | 32 | 26 | 40 | 37% | -18.8 (-37.5, -3.1) | -6.5 (-24.3, +9.1) | -10.4 | 8.4 | -0.002 (-0.004, +0.001) | 0.01 |
| D50-ANYa | 1,383 | 132 10% | 92% | 1.2 | 42% / 41% | 180 | 24 | 28 | 32 | 28% | -15.9 (-25.1, -6.7) | -3.6 (-11.3, +4.4) | -7.1 | 8.8 | -0.005 (-0.010, -0.000) | 0.02 |
| D50-T3b (diagnostic) ⚠ | 1,383 | 26 2% | 97% | 1.0 | 31% / 31% | 195 | 29 | 42 | 38 | 35% | -11.7 (-32.6, +12.0) | +0.6 (-21.5, +25.8) | -3.0 | 8.6 | -0.001 (-0.004, +0.002) | 0.01 |
| D50-ANYb (diagnostic) | 1,383 | 128 9% | 92% | 1.2 | 43% / 43% | 180 | 23 | 30 | 31 | 29% | -13.4 (-20.7, -4.7) | -1.1 (-7.4, +6.0) | -4.6 | 8.8 | -0.004 (-0.009, +0.001) | 0.02 |
| D00-ANYa-NG (post hoc) | 1,383 | 835 60% | 40% | 1.8 | 17% / 14% | 120 | 27 | 33 | 40 | 43% | -13.6 (-19.3, -7.0) | -1.3 (-3.6, +1.1) | -5.1 | 8.5 | -0.024 (-0.038, -0.010) | 0.10 |
| D25-ANYa-NG (post hoc) | 1,383 | 614 44% | 57% | 1.7 | 29% / 27% | 150 | 27 | 32 | 38 | 39% | -14.2 (-20.1, -7.5) | -1.9 (-5.5, +1.3) | -5.6 | 8.6 | -0.024 (-0.038, -0.009) | 0.09 |
| D50-ANYa-NG (post hoc) | 1,383 | 344 25% | 78% | 1.6 | 45% / 42% | 180 | 24 | 34 | 31 | 35% | -10.7 (-17.0, -3.0) | +1.6 (-3.0, +6.9) | -2.0 | 8.6 | -0.015 (-0.022, -0.008) | 0.06 |

##### (b) only decisions whose direction proved right: an oracle, an upper bound that cannot be traded alone, in sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 963 | 764 79% | 21% | 2.6 | 9% / 5% | 90 | 12 | 46 | 37 | 90% | +18.0 (+14.9, +20.9) | — | +25.4 | 7.4 | +0.027 (+0.017, +0.036) | 0.01 |
| TODAY-1P | 963 | 764 79% | 21% | 5.0 | 9% / 9% | 90 | 10 | 62 | 36 | 92% | +18.2 (+14.9, +21.6) | +0.2 (-1.3, +1.8) | +26.6 | 8.4 | +0.044 (+0.032, +0.056) | 0.01 |
| F25 | 963 | 193 20% | 80% | 5.0 | 25% / 25% | 60 | 10 | 73 | 38 | 96% | +27.5 (+22.0, +32.7) | +9.4 (+4.7, +13.6) | +30.8 | 3.3 | +0.032 (+0.019, +0.045) | 0.01 |
| WALL | 963 | 146 15% | 85% | 5.0 | 50% / 50% | 90 | 10 | 76 | 30 | 91% | +29.3 (+23.4, +35.8) | +11.3 (+5.6, +17.0) | +32.6 | 3.3 | +0.031 (+0.021, +0.040) | 0.00 |
| AVERAGE | 963 | 154 16% | 84% | 5.0 | 31% / 31% | 60 | 9 | 77 | 33 | 95% | +31.2 (+24.0, +39.6) | +13.2 (+6.9, +19.9) | +34.6 | 3.3 | +0.026 (+0.016, +0.036) | 0.00 |
| D00-T1 | 963 | 103 11% | 89% | 1.1 | 14% / 14% | 180 | 13 | 41 | 38 | 90% | +20.6 (+14.7, +26.6) | +2.6 (-3.0, +8.2) | +27.6 | 7.0 | +0.004 (+0.003, +0.005) | 0.00 |
| D00-T2 | 963 | 196 20% | 80% | 1.1 | 13% / 13% | 150 | 11 | 41 | 36 | 88% | +20.7 (+16.0, +25.6) | +2.7 (-0.1, +5.8) | +27.9 | 7.1 | +0.007 (+0.004, +0.010) | 0.00 |
| D00-T3a | 963 | 108 11% | 89% | 1.1 | 0% / -0% | 180 | 12 | 37 | 38 | 86% | +17.0 (+10.3, +23.4) | -1.0 (-6.7, +4.5) | +24.2 | 7.2 | +0.004 (+0.001, +0.006) | 0.00 |
| D00-ANYa | 963 | 317 33% | 67% | 1.3 | 11% / 10% | 150 | 12 | 40 | 37 | 87% | +18.2 (+13.2, +22.4) | +0.2 (-2.8, +3.4) | +25.2 | 7.0 | +0.008 (+0.005, +0.012) | 0.00 |
| D00-T3b (diagnostic) | 963 | 61 6% | 94% | 1.0 | -2% / -4% | 180 | 12 | 42 | 29 | 77% | +17.0 (+8.1, +25.9) | -1.0 (-8.5, +7.1) | +25.3 | 8.4 | +0.002 (+0.001, +0.004) | 0.00 |
| D00-ANYb (diagnostic) | 963 | 290 30% | 70% | 1.3 | 12% / 11% | 150 | 12 | 40 | 35 | 86% | +18.8 (+14.7, +22.8) | +0.8 (-1.9, +3.5) | +25.9 | 7.1 | +0.009 (+0.005, +0.012) | 0.00 |
| D25-T1 | 963 | 67 7% | 93% | 1.0 | 27% / 26% | 180 | 14 | 43 | 39 | 87% | +21.3 (+12.5, +29.7) | +3.3 (-5.4, +11.8) | +28.5 | 7.2 | +0.002 (+0.001, +0.004) | 0.00 |
| D25-T2 | 963 | 126 13% | 87% | 1.2 | 25% / 25% | 150 | 12 | 43 | 36 | 85% | +21.9 (+14.6, +29.8) | +3.9 (-1.4, +9.5) | +29.1 | 7.2 | +0.006 (+0.003, +0.008) | 0.00 |
| D25-T3a | 963 | 58 6% | 94% | 1.1 | 12% / 11% | 180 | 15 | 35 | 42 | 84% | +13.2 (+2.6, +22.9) | -4.9 (-13.5, +3.6) | +20.2 | 7.0 | +0.002 (+0.000, +0.003) | 0.00 |
| D25-ANYa | 963 | 192 20% | 80% | 1.3 | 26% / 24% | 150 | 14 | 41 | 38 | 83% | +17.4 (+10.8, +23.8) | -0.6 (-5.5, +4.1) | +24.4 | 7.0 | +0.006 (+0.002, +0.010) | 0.00 |
| D25-T3b (diagnostic) | 963 | 30 3% | 97% | 1.0 | 21% / 21% | 180 | 12 | 44 | 33 | 83% | +24.8 (+11.5, +39.9) | +6.8 (-5.9, +21.7) | +32.7 | 7.9 | +0.002 (+0.001, +0.003) | 0.00 |
| D25-ANYb (diagnostic) | 963 | 178 18% | 82% | 1.3 | 26% / 26% | 150 | 12 | 42 | 36 | 84% | +20.2 (+14.1, +26.0) | +2.2 (-2.3, +6.7) | +27.3 | 7.1 | +0.007 (+0.004, +0.010) | 0.00 |
| D50-T1 ⚠ | 963 | 22 2% | 98% | 1.0 | 48% / 48% | 210 | 12 | 44 | 28 | 73% | +19.4 (+1.9, +32.8) | +1.4 (-16.2, +16.1) | +26.9 | 7.5 | +0.001 (+0.000, +0.002) | 0.00 |
| D50-T2 | 963 | 47 5% | 95% | 1.1 | 44% / 43% | 180 | 13 | 42 | 29 | 77% | +17.5 (+8.7, +26.6) | -0.5 (-8.8, +8.0) | +24.9 | 7.4 | +0.002 (+0.001, +0.002) | 0.00 |
| D50-T3a ⚠ | 963 | 19 2% | 98% | 1.0 | 27% / 27% | 240 | 21 | 34 | 39 | 68% | +2.5 (-16.0, +20.9) | -15.5 (-34.1, +3.6) | +10.4 | 7.9 | +0.000 (-0.000, +0.001) | 0.00 |
| D50-ANYa | 963 | 72 7% | 93% | 1.2 | 43% / 42% | 210 | 15 | 41 | 31 | 72% | +12.4 (+1.7, +22.8) | -5.6 (-15.3, +3.6) | +19.8 | 7.4 | +0.001 (+0.000, +0.003) | 0.00 |
| D50-T3b (diagnostic) ⚠ | 963 | 9 1% | 99% | 1.0 | 28% / 28% | 180 | 15 | 28 | 29 | 67% | +4.3 (-11.6, +20.6) | -13.7 (-32.1, +5.4) | +12.6 | 8.3 | +0.000 (-0.000, +0.001) | 0.00 |
| D50-ANYb (diagnostic) | 963 | 66 7% | 93% | 1.2 | 44% / 43% | 180 | 13 | 41 | 29 | 74% | +15.5 (+6.8, +23.6) | -2.5 (-10.8, +5.5) | +22.8 | 7.3 | +0.002 (+0.001, +0.003) | 0.00 |
| D00-ANYa-NG (post hoc) | 963 | 625 65% | 35% | 1.9 | 16% / 11% | 120 | 13 | 45 | 38 | 89% | +18.7 (+15.0, +22.4) | +0.7 (-1.8, +2.9) | +25.9 | 7.1 | +0.018 (+0.011, +0.024) | 0.00 |
| D25-ANYa-NG (post hoc) | 963 | 411 43% | 57% | 1.9 | 26% / 23% | 120 | 13 | 47 | 38 | 87% | +20.3 (+15.6, +24.6) | +2.2 (-1.4, +5.3) | +27.4 | 7.1 | +0.015 (+0.008, +0.021) | 0.01 |
| D50-ANYa-NG (post hoc) | 963 | 167 17% | 83% | 1.7 | 44% / 40% | 150 | 14 | 50 | 34 | 81% | +20.3 (+12.9, +27.1) | +2.3 (-3.9, +8.4) | +27.5 | 7.2 | +0.007 (+0.004, +0.011) | 0.01 |

##### (b) only decisions whose direction proved right: an oracle, an upper bound that cannot be traded alone, out of sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 533 | 376 71% | 29% | 2.4 | 9% / 4% | 60 | 17 | 53 | 43 | 75% | +12.0 (+5.9, +19.6) | — | +19.7 | 7.7 | +0.017 (+0.004, +0.031) | 0.02 |
| TODAY-1P | 533 | 376 71% | 29% | 5.0 | 9% / 9% | 60 | 14 | 71 | 41 | 78% | +14.1 (+6.7, +23.1) | +2.1 (-0.7, +5.5) | +22.7 | 8.6 | +0.058 (+0.020, +0.096) | 0.01 |
| F25 | 533 | 115 22% | 78% | 5.0 | 25% / 25% | 60 | 10 | 73 | 38 | 93% | +25.6 (+17.7, +34.4) | +13.7 (+5.6, +20.2) | +29.0 | 3.4 | +0.045 (+0.018, +0.072) | 0.01 |
| WALL | 533 | 81 15% | 85% | 5.0 | 50% / 50% | 60 | 11 | 81 | 29 | 80% | +26.1 (+13.3, +44.3) | +14.2 (+3.3, +27.7) | +29.8 | 3.6 | +0.033 (+0.012, +0.054) | 0.01 |
| AVERAGE | 533 | 80 15% | 85% | 5.0 | 23% / 23% | 45 | 14 | 91 | 38 | 88% | +28.7 (+13.1, +48.3) | +16.7 (+4.0, +33.2) | +32.1 | 3.4 | +0.034 (+0.007, +0.062) | 0.01 |
| D00-T1 | 533 | 38 7% | 93% | 1.1 | 15% / 15% | 105 | 19 | 41 | 37 | 53% | +1.1 (-14.8, +22.4) | -10.9 (-25.4, +8.3) | +8.9 | 7.8 | +0.001 (-0.003, +0.005) | 0.00 |
| D00-T2 | 533 | 79 15% | 85% | 1.1 | 7% / 6% | 150 | 20 | 47 | 42 | 67% | +6.7 (-5.8, +20.1) | -5.3 (-13.2, +3.9) | +13.5 | 6.8 | +0.002 (-0.003, +0.007) | 0.01 |
| D00-T3a | 533 | 34 6% | 94% | 1.0 | 2% / 2% | 180 | 21 | 41 | 47 | 76% | +9.5 (-2.9, +20.3) | -2.5 (-17.0, +7.4) | +16.2 | 6.7 | +0.001 (-0.001, +0.002) | 0.00 |
| D00-ANYa | 533 | 124 23% | 77% | 1.2 | 8% / 6% | 150 | 20 | 47 | 43 | 66% | +7.0 (-3.2, +20.3) | -5.0 (-12.1, +2.8) | +14.1 | 7.1 | +0.002 (-0.006, +0.010) | 0.01 |
| D00-T3b (diagnostic) ⚠ | 533 | 24 5% | 95% | 1.0 | 14% / 14% | 180 | 27 | 60 | 39 | 50% | -0.4 (-22.9, +31.0) | -12.4 (-33.4, +14.3) | +7.9 | 8.3 | +0.000 (-0.003, +0.004) | 0.01 |
| D00-ANYb (diagnostic) | 533 | 117 22% | 78% | 1.2 | 12% / 10% | 150 | 19 | 49 | 41 | 64% | +7.8 (-4.4, +23.3) | -4.2 (-12.3, +5.6) | +15.1 | 7.3 | +0.004 (-0.007, +0.014) | 0.01 |
| D25-T1 ⚠ | 533 | 26 5% | 95% | 1.1 | 28% / 28% | 150 | 16 | 33 | 33 | 46% | -8.3 (-20.9, +3.0) | -20.3 (-34.7, -9.4) | -0.2 | 8.1 | -0.001 (-0.003, +0.001) | 0.01 |
| D25-T2 | 533 | 54 10% | 90% | 1.1 | 21% / 20% | 180 | 21 | 40 | 39 | 63% | +1.9 (-9.2, +14.1) | -10.1 (-20.3, -1.2) | +9.0 | 7.0 | +0.000 (-0.003, +0.003) | 0.01 |
| D25-T3a ⚠ | 533 | 27 5% | 95% | 1.0 | 3% / 3% | 180 | 21 | 42 | 45 | 74% | +10.4 (-2.3, +22.3) | -1.6 (-15.5, +8.3) | +17.3 | 6.9 | +0.001 (-0.000, +0.002) | 0.00 |
| D25-ANYa | 533 | 86 16% | 84% | 1.2 | 17% / 15% | 180 | 20 | 40 | 40 | 63% | +2.9 (-7.7, +12.6) | -9.1 (-19.4, -1.6) | +10.3 | 7.4 | +0.000 (-0.006, +0.007) | 0.01 |
| D25-T3b (diagnostic) ⚠ | 533 | 23 4% | 96% | 1.0 | 14% / 14% | 180 | 28 | 60 | 38 | 48% | -1.8 (-25.0, +31.0) | -13.8 (-35.7, +14.4) | +6.4 | 8.3 | +0.000 (-0.003, +0.003) | 0.01 |
| D25-ANYb (diagnostic) | 533 | 82 15% | 85% | 1.2 | 22% / 20% | 165 | 20 | 43 | 38 | 60% | +3.3 (-7.8, +15.2) | -8.7 (-17.3, -1.3) | +10.8 | 7.5 | +0.001 (-0.007, +0.009) | 0.01 |
| D50-T1 ⚠ | 533 | 13 2% | 98% | 1.1 | 54% / 54% | 150 | 14 | 27 | 22 | 31% | -12.6 (-25.1, -0.1) | -24.6 (-41.1, -10.2) | -3.6 | 9.0 | -0.001 (-0.002, +0.000) | 0.00 |
| D50-T2 ⚠ | 533 | 24 5% | 95% | 1.0 | 39% / 39% | 195 | 19 | 42 | 34 | 58% | +6.9 (-12.7, +27.8) | -5.1 (-24.5, +14.9) | +14.1 | 7.2 | +0.001 (-0.001, +0.003) | 0.00 |
| D50-T3a ⚠ | 533 | 13 2% | 98% | 1.1 | 15% / 14% | 180 | 31 | 42 | 41 | 54% | -3.4 (-29.5, +16.9) | -15.4 (-43.5, +3.8) | +4.5 | 7.9 | -0.000 (-0.001, +0.000) | 0.00 |
| D50-ANYa | 533 | 41 8% | 92% | 1.1 | 34% / 31% | 180 | 19 | 39 | 33 | 56% | +4.6 (-11.2, +20.2) | -7.4 (-22.8, +7.6) | +12.3 | 7.7 | +0.001 (-0.000, +0.003) | 0.00 |
| D50-T3b (diagnostic) ⚠ | 533 | 14 3% | 97% | 1.0 | 21% / 21% | 195 | 26 | 62 | 36 | 43% | +1.8 (-30.6, +48.2) | -10.2 (-42.3, +29.7) | +10.4 | 8.6 | +0.000 (-0.002, +0.002) | 0.00 |
| D50-ANYb (diagnostic) | 533 | 41 8% | 92% | 1.1 | 34% / 31% | 180 | 18 | 45 | 32 | 54% | +6.9 (-5.5, +25.2) | -5.1 (-14.7, +9.0) | +14.9 | 8.0 | +0.002 (+0.000, +0.003) | 0.00 |
| D00-ANYa-NG (post hoc) | 533 | 319 60% | 40% | 1.8 | 11% / 4% | 120 | 19 | 55 | 44 | 73% | +11.7 (+3.1, +22.1) | -0.3 (-4.6, +3.8) | +19.2 | 7.5 | +0.008 (-0.005, +0.021) | 0.01 |
| D25-ANYa-NG (post hoc) | 533 | 228 43% | 57% | 1.8 | 23% / 17% | 135 | 19 | 54 | 40 | 71% | +11.1 (+1.8, +22.2) | -0.9 (-7.1, +5.1) | +18.7 | 7.6 | +0.004 (-0.008, +0.017) | 0.01 |
| D50-ANYa-NG (post hoc) | 533 | 118 22% | 78% | 1.6 | 41% / 36% | 150 | 18 | 55 | 33 | 63% | +13.4 (+1.6, +28.9) | +1.4 (-8.6, +13.5) | +21.1 | 7.6 | +0.005 (+0.001, +0.009) | 0.00 |

##### (c) the sigma-defence decisions (study 3: the wall within one width of ±1/±2 sigma, in the defence direction), in sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 616 | 562 91% | 13% | 3.1 | 18% / 16% | 60 | 19 | 24 | 30 | 54% | -6.0 (-14.9, +2.9) | — | +2.7 | 8.7 | -0.003 (-0.007, +0.002) | 0.03 |
| TODAY-1P | 616 | 562 91% | 13% | 5.0 | 18% / 18% | 60 | 18 | 29 | 30 | 55% | -6.4 (-15.1, +2.0) | -0.4 (-2.3, +1.4) | +2.8 | 9.2 | -0.006 (-0.016, +0.004) | 0.06 |
| F25 | 616 | 115 19% | 84% | 5.0 | 25% / 25% | 90 | 20 | 30 | 35 | 52% | -4.7 (-12.5, +5.2) | +1.3 (-5.7, +8.5) | -0.5 | 4.3 | -0.001 (-0.009, +0.006) | 0.05 |
| WALL | 616 | 127 21% | 88% | 5.0 | 50% / 50% | 90 | 20 | 41 | 26 | 40% | -1.8 (-13.2, +11.7) | +4.2 (-3.1, +11.1) | +2.6 | 4.4 | -0.001 (-0.011, +0.008) | 0.04 |
| AVERAGE | 616 | 127 21% | 91% | 5.0 | 36% / 36% | 90 | 17 | 31 | 28 | 53% | -1.8 (-12.0, +8.6) | +4.2 (-0.8, +9.0) | +2.4 | 4.3 | -0.003 (-0.010, +0.004) | 0.04 |
| D00-T1 | 616 | 102 17% | 92% | 1.1 | 25% / 25% | 180 | 17 | 17 | 26 | 46% | -8.1 (-24.2, +9.1) | -2.1 (-13.5, +8.3) | +0.1 | 8.2 | -0.001 (-0.002, +0.000) | 0.01 |
| D00-T2 | 616 | 146 24% | 78% | 1.1 | 20% / 19% | 180 | 16 | 21 | 28 | 53% | -3.9 (-12.9, +5.9) | +2.1 (-2.5, +8.3) | +4.2 | 8.1 | +0.000 (-0.001, +0.002) | 0.01 |
| D00-T3a | 616 | 68 11% | 84% | 1.1 | 13% / 13% | 150 | 21 | 25 | 37 | 56% | -4.0 (-21.0, +10.9) | +2.0 (-7.5, +11.3) | +3.8 | 7.9 | -0.000 (-0.001, +0.001) | 0.01 |
| D00-ANYa | 616 | 238 39% | 64% | 1.3 | 20% / 18% | 150 | 18 | 21 | 30 | 54% | -4.7 (-17.0, +8.3) | +1.3 (-3.0, +6.8) | +3.4 | 8.1 | -0.000 (-0.002, +0.002) | 0.01 |
| D00-T3b (diagnostic) | 616 | 32 5% | 89% | 1.1 | 20% / 20% | 180 | 12 | 25 | 22 | 47% | -2.2 (-12.8, +10.3) | +3.8 (-5.4, +17.8) | +6.4 | 8.6 | +0.000 (-0.000, +0.001) | 0.00 |
| D00-ANYb (diagnostic) | 616 | 216 35% | 66% | 1.2 | 21% / 20% | 150 | 16 | 21 | 28 | 53% | -4.1 (-14.8, +6.8) | +1.9 (-2.4, +6.8) | +4.0 | 8.1 | -0.000 (-0.002, +0.001) | 0.01 |
| D25-T1 | 616 | 62 10% | 92% | 1.1 | 34% / 33% | 180 | 13 | 18 | 21 | 37% | -6.9 (-21.6, +12.5) | -0.9 (-13.5, +14.0) | +1.7 | 8.6 | -0.001 (-0.002, +0.001) | 0.00 |
| D25-T2 | 616 | 85 14% | 87% | 1.1 | 38% / 37% | 180 | 15 | 23 | 25 | 49% | -1.7 (-10.1, +12.4) | +4.3 (-1.7, +14.4) | +6.5 | 8.1 | +0.000 (-0.001, +0.001) | 0.01 |
| D25-T3a | 616 | 39 6% | 90% | 1.1 | 28% / 28% | 150 | 20 | 27 | 33 | 56% | -0.6 (-17.7, +18.3) | +5.4 (-5.4, +18.5) | +7.1 | 7.7 | +0.000 (-0.001, +0.002) | 0.00 |
| D25-ANYa | 616 | 139 23% | 76% | 1.2 | 33% / 33% | 180 | 16 | 24 | 26 | 51% | -1.2 (-11.9, +12.9) | +4.8 (-0.2, +12.7) | +6.9 | 8.1 | +0.000 (-0.001, +0.001) | 0.01 |
| D25-T3b (diagnostic) ⚠ | 616 | 20 3% | 93% | 1.1 | 31% / 30% | 165 | 13 | 26 | 22 | 55% | +0.9 (-12.0, +18.8) | +7.0 (-4.1, +25.2) | +9.2 | 8.3 | +0.000 (-0.000, +0.001) | 0.00 |
| D25-ANYb (diagnostic) | 616 | 127 21% | 78% | 1.2 | 35% / 35% | 180 | 15 | 23 | 25 | 50% | -1.6 (-10.6, +12.2) | +4.4 (-1.4, +12.7) | +6.6 | 8.2 | -0.000 (-0.001, +0.000) | 0.01 |
| D50-T1 ⚠ | 616 | 15 2% | 99% | 1.0 | 49% / 49% | 240 | 14 | 27 | 15 | 27% | +0.9 (-26.8, +43.5) | +6.9 (-19.1, +47.1) | +9.9 | 9.0 | -0.000 (-0.001, +0.000) | 0.00 |
| D50-T2 ⚠ | 616 | 25 4% | 95% | 1.1 | 45% / 44% | 180 | 18 | 27 | 23 | 48% | -3.6 (-19.0, +10.8) | +2.4 (-7.2, +11.8) | +4.8 | 8.4 | -0.000 (-0.001, +0.001) | 0.00 |
| D50-T3a ⚠ | 616 | 13 2% | 96% | 1.1 | 37% / 37% | 210 | 24 | 35 | 33 | 54% | +6.1 (-19.5, +38.1) | +12.1 (-12.7, +39.7) | +13.9 | 7.9 | +0.000 (-0.000, +0.001) | 0.00 |
| D50-ANYa | 616 | 45 7% | 92% | 1.2 | 45% / 43% | 210 | 19 | 29 | 24 | 44% | +0.9 (-16.0, +24.0) | +6.9 (-3.1, +21.6) | +9.3 | 8.4 | -0.000 (-0.001, +0.001) | 0.01 |
| D50-T3b (diagnostic) ⚠ | 616 | 8 1% | 97% | 1.1 | 40% / 40% | 195 | 14 | 21 | 20 | 50% | -3.8 (-21.1, +26.5) | +2.2 (-21.2, +35.3) | +4.6 | 8.4 | +0.000 (-0.000, +0.001) | 0.00 |
| D50-ANYb (diagnostic) | 616 | 41 7% | 92% | 1.1 | 46% / 46% | 210 | 17 | 26 | 21 | 41% | -2.9 (-17.3, +15.3) | +3.1 (-7.5, +17.7) | +5.7 | 8.6 | -0.000 (-0.001, +0.001) | 0.00 |
| D00-ANYa-NG (post hoc) | 616 | 393 64% | 29% | 1.7 | 20% / 18% | 120 | 20 | 24 | 33 | 58% | -4.0 (-15.5, +7.1) | +2.0 (-1.2, +5.8) | +4.3 | 8.2 | -0.001 (-0.005, +0.003) | 0.03 |
| D25-ANYa-NG (post hoc) | 616 | 238 39% | 53% | 1.7 | 32% / 31% | 150 | 20 | 28 | 32 | 55% | -1.4 (-13.2, +10.7) | +4.6 (-0.8, +9.9) | +7.0 | 8.4 | -0.001 (-0.004, +0.003) | 0.02 |
| D50-ANYa-NG (post hoc) | 616 | 84 14% | 83% | 1.6 | 45% / 44% | 180 | 21 | 35 | 29 | 56% | +4.7 (-12.8, +22.1) | +10.7 (-0.8, +21.0) | +12.9 | 8.2 | -0.000 (-0.003, +0.003) | 0.02 |

##### (c) the sigma-defence decisions (study 3: the wall within one width of ±1/±2 sigma, in the defence direction), out of sample: the PRD's stop

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 90 | 64 71% | 29% | 2.5 | 13% / 10% | 90 | 33 | 41 | 50 | 45% | -14.8 (-36.6, +48.3) | — | -5.7 | 9.1 | +0.000 (-0.005, +0.006) | 0.01 |
| TODAY-1P | 90 | 64 71% | 29% | 5.0 | 13% / 13% | 90 | 30 | 59 | 49 | 47% | -13.1 (-37.5, +60.6) | +1.8 (-1.9, +12.3) | -3.7 | 9.4 | -0.001 (-0.017, +0.016) | 0.03 |
| F25 ⚠ | 90 | 17 19% | 94% | 5.0 | 25% / 25% | 60 | 37 | 22 | 42 | 29% | -28.3 (-38.2, -10.1) | -13.4 (-60.3, +4.5) | -23.7 | 4.6 | -0.004 (-0.007, -0.000) | 0.01 |
| WALL ⚠ | 90 | 25 28% | 87% | 5.0 | 50% / 50% | 60 | 31 | 78 | 36 | 24% | -4.0 (-40.0, +82.4) | +10.9 (-31.1, +67.4) | +0.8 | 4.8 | -0.000 (-0.015, +0.014) | 0.02 |
| AVERAGE ⚠ | 90 | 18 20% | 94% | 5.0 | 32% / 32% | 45 | 37 | 48 | 43 | 17% | -25.3 (-46.6, +68.3) | -10.5 (-37.9, +32.9) | -20.6 | 4.7 | +0.002 (-0.010, +0.014) | 0.01 |
| D00-T1 ⚠ | 90 | 7 8% | 94% | 1.3 | 21% / 21% | 120 | 24 | 30 | 41 | 43% | -15.1 (-41.4, +19.3) | -0.2 (-89.7, +18.2) | -6.2 | 8.9 | -0.000 (-0.001, +0.001) | 0.00 |
| D00-T2 ⚠ | 90 | 16 18% | 94% | 1.1 | 24% / 24% | 180 | 41 | 28 | 44 | 12% | -46.6 (-76.7, -41.8) | -31.7 (-104.4, -5.4) | -37.2 | 9.4 | -0.001 (-0.001, -0.000) | 0.00 |
| D00-T3a ⚠ | 90 | 10 11% | 97% | 1.0 | 4% / 4% | 210 | 40 | 20 | 47 | 30% | -30.7 (-53.7, +38.7) | -15.9 (-77.5, +21.7) | -21.7 | 9.0 | -0.001 (-0.003, +0.001) | 0.00 |
| D00-ANYa ⚠ | 90 | 25 28% | 84% | 1.4 | 16% / 14% | 180 | 40 | 28 | 47 | 20% | -39.6 (-46.6, -14.7) | -24.7 (-68.5, -6.6) | -29.9 | 9.7 | -0.002 (-0.004, +0.001) | 0.01 |
| D00-T3b (diagnostic) ⚠ | 90 | 7 8% | 90% | 1.0 | 8% / 8% | 180 | 35 | 65 | 48 | 43% | -0.3 (-43.6, +108.0) | +14.6 (-30.7, +72.6) | +9.0 | 9.3 | +0.000 (-0.001, +0.002) | 0.00 |
| D00-ANYb (diagnostic) ⚠ | 90 | 24 27% | 81% | 1.3 | 19% / 19% | 180 | 35 | 36 | 47 | 29% | -26.5 (-43.2, +58.8) | -11.6 (-13.9, +17.0) | -17.0 | 9.5 | +0.000 (-0.003, +0.004) | 0.00 |
| D25-T1 ⚠ | 90 | 5 6% | 97% | 1.2 | 30% / 30% | 150 | 30 | 27 | 41 | 20% | -30.5 (-47.1, +30.1) | -15.7 (-89.7, +18.1) | -20.6 | 10.0 | -0.000 (-0.001, +0.000) | 0.00 |
| D25-T2 ⚠ | 90 | 11 12% | 97% | 1.1 | 30% / 30% | 180 | 44 | 24 | 44 | 0% | -53.5 (-83.1, -49.1) | -38.7 (-110.9, -14.0) | -43.5 | 10.0 | -0.001 (-0.002, -0.000) | 0.00 |
| D25-T3a ⚠ | 90 | 5 6% | 97% | 1.0 | 14% / 14% | 240 | 45 | 28 | 51 | 20% | -33.0 (-65.6, +73.4) | -18.2 (-69.6, +60.4) | -23.1 | 10.0 | -0.001 (-0.003, +0.002) | 0.00 |
| D25-ANYa ⚠ | 90 | 17 19% | 90% | 1.2 | 30% / 30% | 180 | 40 | 28 | 45 | 12% | -41.0 (-52.3, -9.5) | -26.2 (-68.5, -10.6) | -31.0 | 10.0 | -0.001 (-0.004, +0.001) | 0.01 |
| D25-T3b (diagnostic) ⚠ | 90 | 5 6% | 90% | 1.0 | 14% / 14% | 180 | 38 | 82 | 53 | 40% | +5.0 (-63.7, +108.0) | +19.8 (-43.1, +72.6) | +15.0 | 10.0 | +0.000 (-0.002, +0.002) | 0.00 |
| D25-ANYb (diagnostic) ⚠ | 90 | 17 19% | 87% | 1.2 | 30% / 30% | 180 | 35 | 38 | 45 | 24% | -24.2 (-48.5, +68.5) | -9.3 (-13.1, +51.6) | -14.3 | 9.8 | +0.000 (-0.003, +0.003) | 0.00 |
| D50-T1 ⚠ | 90 | 2 2% | 97% | 1.0 | 35% / 35% | 300 | 20 | 47 | 46 | 50% | -5.7 (-41.4, +30.1) | +9.2 (-89.7, +61.0) | +4.3 | 10.0 | -0.000 (-0.001, +0.001) | 0.00 |
| D50-T2 ⚠ | 90 | 1 1% | 100% | 1.0 | 16% / 16% | 300 | 39 | 0 | 39 | 0% | -49.1 (n/a) | -34.3 (-97.4, -12.5) | -39.1 | 10.0 | -0.000 (-0.001, +0.000) | 0.00 |
| D50-T3a ⚠ | 90 | 4 4% | 97% | 1.0 | 20% / 20% | 255 | 46 | 31 | 54 | 25% | -29.1 (-74.0, +73.4) | -14.3 (-69.6, +60.4) | -19.1 | 10.0 | -0.000 (-0.002, +0.002) | 0.00 |
| D50-ANYa ⚠ | 90 | 7 8% | 94% | 1.0 | 16% / 16% | 300 | 38 | 31 | 49 | 29% | -25.3 (-63.3, +12.1) | -10.4 (-68.5, +5.5) | -15.3 | 10.0 | -0.001 (-0.002, +0.001) | 0.00 |
| D50-T3b (diagnostic) ⚠ | 90 | 3 3% | 94% | 1.0 | 29% / 29% | 240 | 31 | 88 | 56 | 67% | +46.8 (-75.6, +142.6) | +61.7 (-47.7, +125.2) | +56.8 | 10.0 | +0.001 (-0.001, +0.003) | 0.00 |
| D50-ANYb (diagnostic) ⚠ | 90 | 6 7% | 90% | 1.0 | 23% / 23% | 300 | 29 | 60 | 50 | 50% | +13.3 (-40.6, +88.1) | +28.2 (-11.2, +77.9) | +23.3 | 10.0 | +0.001 (-0.001, +0.003) | 0.00 |
| D00-ANYa-NG (post hoc) | 90 | 59 66% | 42% | 2.0 | 25% / 21% | 120 | 31 | 33 | 45 | 39% | -16.1 (-39.0, +33.4) | -1.3 (-20.9, +2.8) | -6.9 | 9.2 | -0.003 (-0.008, +0.002) | 0.01 |
| D25-ANYa-NG (post hoc) | 90 | 44 49% | 58% | 1.8 | 33% / 30% | 150 | 34 | 34 | 45 | 34% | -16.1 (-43.3, +44.2) | -1.2 (-24.1, +11.5) | -6.8 | 9.3 | -0.002 (-0.006, +0.002) | 0.01 |
| D50-ANYa-NG (post hoc) ⚠ | 90 | 22 24% | 74% | 1.5 | 42% / 39% | 180 | 27 | 41 | 38 | 41% | +0.8 (-29.9, +50.6) | +15.7 (-15.8, +36.0) | +10.1 | 9.3 | -0.001 (-0.004, +0.002) | 0.01 |

##### The tighter stop (the trigger candle's), every decision, in sample

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 4,304 | 3,625 84% | 21% | 2.8 | 17% / 16% | 60 | 18 | 26 | 30 | 52% | -6.3 (-8.5, -3.9) | — | +2.4 | 8.7 | -0.017 (-0.024, -0.010) | 0.15 |
| D00-T1-tight | 4,304 | 536 12% | 89% | 1.0 | 23% / 22% | 180 | 3 | 8 | 3 | 10% | -9.9 (-10.9, -8.9) | -3.6 (-5.9, -1.6) | -0.2 | 9.7 | -0.010 (-0.014, -0.006) | 0.08 |
| D00-T2-tight | 4,304 | 943 22% | 80% | 1.1 | 19% / 19% | 150 | 4 | 11 | 5 | 16% | -9.4 (-10.1, -8.6) | -3.1 (-5.5, -0.8) | +0.1 | 9.5 | -0.014 (-0.019, -0.010) | 0.11 |
| D00-T3a-tight | 4,304 | 443 10% | 89% | 1.0 | 8% / 8% | 150 | 5 | 10 | 5 | 15% | -9.8 (-11.1, -8.5) | -3.5 (-5.8, -1.3) | -0.2 | 9.6 | -0.009 (-0.013, -0.004) | 0.07 |
| D00-ANYa-tight | 4,304 | 1,484 34% | 67% | 1.2 | 18% / 18% | 150 | 4 | 10 | 4 | 15% | -9.6 (-10.2, -9.0) | -3.3 (-5.6, -1.3) | -0.1 | 9.5 | -0.023 (-0.031, -0.015) | 0.18 |
| D00-T3b-tight (diagnostic) | 4,304 | 502 12% | 87% | 1.0 | 8% / 8% | 150 | 5 | 10 | 5 | 15% | -10.1 (-11.3, -9.0) | -3.8 (-6.2, -1.6) | -0.6 | 9.6 | -0.010 (-0.014, -0.006) | 0.08 |
| D00-ANYb-tight (diagnostic) | 4,304 | 1,512 35% | 66% | 1.2 | 18% / 17% | 150 | 4 | 10 | 4 | 15% | -9.8 (-10.4, -9.1) | -3.5 (-5.7, -1.3) | -0.2 | 9.5 | -0.023 (-0.031, -0.016) | 0.19 |
| D25-T1-tight | 4,304 | 341 8% | 93% | 1.0 | 34% / 34% | 180 | 3 | 9 | 3 | 9% | -10.1 (-11.1, -8.9) | -3.8 (-6.0, -1.8) | -0.3 | 9.8 | -0.007 (-0.010, -0.004) | 0.06 |
| D25-T2-tight | 4,304 | 600 14% | 87% | 1.1 | 32% / 32% | 180 | 5 | 11 | 5 | 16% | -9.3 (-10.3, -8.1) | -3.0 (-5.5, -0.6) | +0.2 | 9.4 | -0.009 (-0.011, -0.006) | 0.07 |
| D25-T3a-tight | 4,304 | 246 6% | 94% | 1.0 | 25% / 25% | 150 | 5 | 10 | 5 | 13% | -11.1 (-12.4, -9.8) | -4.8 (-7.3, -2.4) | -1.5 | 9.6 | -0.006 (-0.008, -0.004) | 0.05 |
| D25-ANYa-tight | 4,304 | 920 21% | 80% | 1.2 | 32% / 31% | 150 | 5 | 10 | 5 | 14% | -10.0 (-10.7, -9.2) | -3.7 (-6.1, -1.5) | -0.5 | 9.5 | -0.016 (-0.020, -0.011) | 0.13 |
| D25-T3b-tight (diagnostic) | 4,304 | 284 7% | 93% | 1.0 | 25% / 25% | 150 | 5 | 10 | 5 | 14% | -10.5 (-11.9, -9.0) | -4.2 (-7.0, -1.7) | -0.9 | 9.6 | -0.006 (-0.007, -0.005) | 0.05 |
| D25-ANYb-tight (diagnostic) | 4,304 | 937 22% | 80% | 1.2 | 32% / 31% | 150 | 5 | 10 | 5 | 14% | -10.0 (-10.7, -9.2) | -3.7 (-6.1, -1.4) | -0.5 | 9.6 | -0.016 (-0.020, -0.012) | 0.13 |
| D50-T1-tight | 4,304 | 134 3% | 98% | 1.0 | 56% / 55% | 210 | 4 | 9 | 4 | 7% | -9.7 (-12.0, -7.5) | -3.4 (-6.1, -0.9) | +0.1 | 9.8 | -0.003 (-0.004, -0.001) | 0.02 |
| D50-T2-tight | 4,304 | 234 5% | 95% | 1.1 | 51% / 51% | 180 | 6 | 12 | 6 | 13% | -10.7 (-12.4, -8.7) | -4.4 (-7.4, -1.4) | -1.1 | 9.6 | -0.005 (-0.006, -0.003) | 0.04 |
| D50-T3a-tight | 4,304 | 90 2% | 98% | 1.1 | 37% / 37% | 195 | 5 | 9 | 5 | 9% | -12.6 (-14.8, -10.2) | -6.3 (-9.5, -3.1) | -2.8 | 9.7 | -0.002 (-0.003, -0.002) | 0.02 |
| D50-ANYa-tight | 4,304 | 372 9% | 93% | 1.2 | 50% / 49% | 180 | 5 | 11 | 5 | 12% | -10.7 (-12.0, -9.4) | -4.4 (-7.1, -1.9) | -1.1 | 9.6 | -0.008 (-0.010, -0.006) | 0.06 |
| D50-T3b-tight (diagnostic) | 4,304 | 102 2% | 98% | 1.0 | 37% / 37% | 180 | 5 | 9 | 5 | 9% | -12.5 (-14.4, -10.4) | -6.2 (-9.4, -3.2) | -2.8 | 9.7 | -0.003 (-0.003, -0.002) | 0.02 |
| D50-ANYb-tight (diagnostic) | 4,304 | 378 9% | 92% | 1.2 | 50% / 49% | 180 | 5 | 11 | 5 | 12% | -10.8 (-12.2, -9.5) | -4.5 (-7.2, -2.0) | -1.2 | 9.6 | -0.008 (-0.010, -0.006) | 0.06 |

##### The tighter stop (the trigger candle's), every decision, out of sample

| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |
|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|
| TODAY | 1,383 | 972 70% | 29% | 2.4 | 10% / 9% | 90 | 26 | 34 | 41 | 46% | -12.3 (-17.6, -5.9) | — | -3.7 | 8.6 | -0.030 (-0.047, -0.013) | 0.12 |
| D00-T1-tight | 1,383 | 134 10% | 93% | 1.1 | 23% / 23% | 150 | 6 | 17 | 6 | 12% | -7.2 (-11.9, -0.1) | +5.1 (-1.0, +12.2) | +2.2 | 9.4 | -0.004 (-0.006, -0.001) | 0.01 |
| D00-T2-tight | 1,383 | 220 16% | 85% | 1.1 | 14% / 13% | 180 | 9 | 18 | 10 | 18% | -9.9 (-13.2, -6.3) | +2.4 (-2.1, +6.5) | -0.8 | 9.2 | -0.008 (-0.012, -0.004) | 0.03 |
| D00-T3a-tight | 1,383 | 86 6% | 94% | 1.0 | 3% / 2% | 180 | 8 | 14 | 8 | 16% | -11.3 (-15.8, -7.1) | +1.0 (-6.3, +6.8) | -2.0 | 9.3 | -0.004 (-0.008, +0.000) | 0.02 |
| D00-ANYa-tight | 1,383 | 352 25% | 77% | 1.2 | 15% / 13% | 150 | 8 | 16 | 8 | 15% | -11.2 (-13.6, -8.5) | +1.1 (-3.6, +5.3) | -1.8 | 9.4 | -0.015 (-0.022, -0.008) | 0.06 |
| D00-T3b-tight (diagnostic) | 1,383 | 104 8% | 91% | 1.0 | 6% / 6% | 180 | 7 | 18 | 8 | 15% | -9.9 (-15.0, -4.9) | +2.4 (-5.0, +8.5) | -0.5 | 9.4 | -0.004 (-0.009, +0.001) | 0.02 |
| D00-ANYb-tight (diagnostic) | 1,383 | 363 26% | 75% | 1.2 | 15% / 14% | 150 | 8 | 17 | 8 | 15% | -10.7 (-13.3, -7.9) | +1.6 (-3.0, +5.9) | -1.3 | 9.4 | -0.014 (-0.022, -0.005) | 0.05 |
| D25-T1-tight | 1,383 | 95 7% | 95% | 1.1 | 31% / 31% | 150 | 6 | 16 | 6 | 13% | -8.3 (-13.1, -0.9) | +4.0 (-3.4, +12.0) | +1.1 | 9.4 | -0.003 (-0.004, -0.002) | 0.01 |
| D25-T2-tight | 1,383 | 161 12% | 90% | 1.1 | 28% / 26% | 180 | 9 | 18 | 10 | 15% | -11.0 (-15.1, -6.4) | +1.3 (-3.7, +5.8) | -1.7 | 9.3 | -0.006 (-0.008, -0.004) | 0.03 |
| D25-T3a-tight | 1,383 | 61 4% | 95% | 1.0 | 8% / 8% | 180 | 8 | 14 | 9 | 15% | -11.8 (-16.4, -6.5) | +0.5 (-5.6, +6.6) | -2.4 | 9.4 | -0.003 (-0.005, -0.000) | 0.01 |
| D25-ANYa-tight | 1,383 | 251 18% | 84% | 1.2 | 28% / 26% | 150 | 9 | 17 | 9 | 14% | -11.4 (-14.0, -8.4) | +0.9 (-4.1, +5.3) | -2.0 | 9.4 | -0.011 (-0.015, -0.007) | 0.04 |
| D25-T3b-tight (diagnostic) | 1,383 | 74 5% | 93% | 1.0 | 14% / 14% | 180 | 8 | 19 | 8 | 12% | -10.8 (-15.8, -4.0) | +1.5 (-5.4, +8.9) | -1.2 | 9.6 | -0.003 (-0.006, +0.001) | 0.01 |
| D25-ANYb-tight (diagnostic) | 1,383 | 258 19% | 83% | 1.2 | 28% / 26% | 150 | 9 | 17 | 9 | 14% | -11.0 (-13.6, -7.8) | +1.3 (-3.4, +5.7) | -1.6 | 9.4 | -0.010 (-0.015, -0.005) | 0.04 |
| D50-T1-tight | 1,383 | 51 4% | 98% | 1.1 | 49% / 49% | 180 | 6 | 20 | 7 | 16% | -4.8 (-14.4, +9.0) | +7.5 (-3.4, +21.2) | +4.5 | 9.3 | -0.001 (-0.002, -0.000) | 0.00 |
| D50-T2-tight | 1,383 | 83 6% | 95% | 1.0 | 43% / 43% | 180 | 10 | 21 | 11 | 13% | -10.6 (-16.5, -3.5) | +1.7 (-4.9, +8.9) | -1.3 | 9.3 | -0.003 (-0.004, -0.002) | 0.01 |
| D50-T3a-tight | 1,383 | 30 2% | 98% | 1.0 | 26% / 24% | 195 | 8 | 12 | 9 | 7% | -15.3 (-18.7, -8.9) | -3.0 (-8.5, +3.1) | -5.6 | 9.7 | -0.002 (-0.003, -0.001) | 0.01 |
| D50-ANYa-tight | 1,383 | 132 10% | 92% | 1.2 | 42% / 41% | 180 | 9 | 19 | 10 | 14% | -10.2 (-14.5, -4.6) | +2.1 (-3.5, +8.1) | -0.8 | 9.4 | -0.005 (-0.006, -0.003) | 0.02 |
| D50-T3b-tight (diagnostic) | 1,383 | 38 3% | 96% | 1.0 | 28% / 28% | 195 | 8 | 17 | 8 | 8% | -11.2 (-18.6, +0.7) | +1.1 (-7.6, +13.3) | -1.5 | 9.7 | -0.002 (-0.004, +0.000) | 0.01 |
| D50-ANYb-tight (diagnostic) | 1,383 | 136 10% | 92% | 1.2 | 42% / 40% | 180 | 9 | 20 | 9 | 14% | -9.3 (-13.4, -3.3) | +3.0 (-2.3, +8.9) | +0.1 | 9.4 | -0.004 (-0.007, -0.001) | 0.02 |

##### Verdicts (the pre-registered rule: out of sample, every decision, against TODAY)

| variant | verdict |
|---|---|
| TODAY-1P | reference (study 2's place, one price): Δ +0.2 bp, n 972 |
| F25 | reference (study 2's place, one price): Δ +6.5 bp, n 375 |
| WALL | reference (study 2's place, one price): Δ +5.0 bp, n 367 |
| AVERAGE | reference (study 2's place, one price): Δ +3.5 bp, n 282 |
| D00-T1 | REJECT: no better than today's entry out of sample (Δ -5.9 bp) |
| D00-T2 | REJECT: no better than today's entry out of sample (Δ -3.8 bp) |
| D00-T3a | REJECT: no better than today's entry out of sample (Δ -4.0 bp) |
| D00-ANYa | REJECT: no better than today's entry out of sample (Δ -5.6 bp) |
| D00-T3b | diagnostic, not the owner's rule: not judged (Δ -10.8 bp, n 55) |
| D00-ANYb | diagnostic, not the owner's rule: not judged (Δ -4.9 bp, n 335) |
| D25-T1 | REJECT: no better than today's entry out of sample (Δ -7.0 bp) |
| D25-T2 | REJECT: no better than today's entry out of sample (Δ -6.4 bp) |
| D25-T3a | REJECT: no better than today's entry out of sample (Δ -4.5 bp) |
| D25-ANYa | REJECT: no better than today's entry out of sample (Δ -7.5 bp) |
| D25-T3b | diagnostic, not the owner's rule: not judged (Δ -10.1 bp, n 46) |
| D25-ANYb | diagnostic, not the owner's rule: not judged (Δ -6.6 bp, n 241) |
| D50-T1 | REJECT: no better than today's entry out of sample (Δ -2.3 bp) |
| D50-T2 | REJECT: no better than today's entry out of sample (Δ -1.9 bp) |
| D50-T3a | REJECT: no better than today's entry out of sample (Δ -6.5 bp) |
| D50-ANYa | REJECT: no better than today's entry out of sample (Δ -3.6 bp) |
| D50-T3b | diagnostic, not the owner's rule: not judged (Δ +0.6 bp, n 26) |
| D50-ANYb | diagnostic, not the owner's rule: not judged (Δ -1.1 bp, n 128) |
| D00-T1-tight | ITERATE: a better point estimate out of sample (Δ +5.1 bp), the interval includes 0; better in 3 of 3 sessions |
| D00-T2-tight | ITERATE: a better point estimate out of sample (Δ +2.4 bp), the interval includes 0; better in 1 of 3 sessions |
| D00-T3a-tight | ITERATE: a better point estimate out of sample (Δ +1.0 bp), the interval includes 0; better in 2 of 3 sessions |
| D00-ANYa-tight | ITERATE: a better point estimate out of sample (Δ +1.1 bp), the interval includes 0; better in 1 of 3 sessions |
| D00-T3b-tight | diagnostic, not the owner's rule: not judged (Δ +2.4 bp, n 104) |
| D00-ANYb-tight | diagnostic, not the owner's rule: not judged (Δ +1.6 bp, n 363) |
| D25-T1-tight | ITERATE: a better point estimate out of sample (Δ +4.0 bp), the interval includes 0; better in 3 of 3 sessions |
| D25-T2-tight | ITERATE: a better point estimate out of sample (Δ +1.3 bp), the interval includes 0; better in 1 of 3 sessions |
| D25-T3a-tight | ITERATE: a better point estimate out of sample (Δ +0.5 bp), the interval includes 0; better in 1 of 3 sessions |
| D25-ANYa-tight | ITERATE: a better point estimate out of sample (Δ +0.9 bp), the interval includes 0; better in 1 of 3 sessions |
| D25-T3b-tight | diagnostic, not the owner's rule: not judged (Δ +1.5 bp, n 74) |
| D25-ANYb-tight | diagnostic, not the owner's rule: not judged (Δ +1.3 bp, n 258) |
| D50-T1-tight | ITERATE: a better point estimate out of sample (Δ +7.5 bp), the interval includes 0; better in 3 of 3 sessions |
| D50-T2-tight | ITERATE: a better point estimate out of sample (Δ +1.7 bp), the interval includes 0; better in 1 of 3 sessions |
| D50-T3a-tight | REJECT: no better than today's entry out of sample (Δ -3.0 bp) |
| D50-ANYa-tight | ITERATE: a better point estimate out of sample (Δ +2.1 bp), the interval includes 0; better in 1 of 3 sessions |
| D50-T3b-tight | diagnostic, not the owner's rule: not judged (Δ +1.1 bp, n 38) |
| D50-ANYb-tight | diagnostic, not the owner's rule: not judged (Δ +3.0 bp, n 136) |
| D00-ANYa-NG | post-hoc diagnostic (no gate): not judged (Δ -1.3 bp, n 835) |
| D25-ANYa-NG | post-hoc diagnostic (no gate): not judged (Δ -1.9 bp, n 614) |
| D50-ANYa-NG | post-hoc diagnostic (no gate): not judged (Δ +1.6 bp, n 344) |

##### Splits, every decision, the PRD's stop, in sample

| Session (UTC): trades / net bp (Δ vs TODAY) | Asia 00-08 | Europe 08-13 | US 13-24 |
|---|---:|---:|---:|
| TODAY | 938 / -10.0 | 636 / -6.9 | 2051 / -4.5 |
| TODAY-1P | 938 / -10.6 (-0.6) | 636 / -7.7 (-0.9) | 2051 / -4.2 (+0.2) |
| F25 | 252 / -0.1 (+9.8) | 125 / -1.5 (+5.3) | 521 / -1.0 (+3.5) |
| WALL | 179 / +3.9 (+13.9) | 129 / -4.0 (+2.9) | 471 / -2.3 (+2.2) |
| AVERAGE | 261 / -3.9 (+6.0) | 151 / -0.7 (+6.2) | 560 / -1.2 (+3.3) |
| D00-T1 | 147 / -3.3 (+6.7) | 80 / -1.1 (+5.7) | 309 / -5.9 (-1.5) |
| D00-T2 | 253 / -7.9 (+2.1) | 160 / -3.4 (+3.4) | 530 / -4.5 (-0.1) |
| D00-T3a | 110 / -9.7 (+0.2) | 81 / -1.1 (+5.7) | 252 / -3.4 (+1.0) |
| D00-ANYa | 396 / -8.6 (+1.4) | 253 / -2.5 (+4.3) | 835 / -4.7 (-0.2) |
| D00-T3b | 70 / -14.5 (-4.5) | 48 / -3.1 (+3.7) | 143 / -8.1 (-3.6) |
| D00-ANYb | 374 / -8.2 (+1.8) | 236 / -3.7 (+3.1) | 780 / -4.9 (-0.4) |
| D25-T1 | 85 / +2.5 (+12.5) | 48 / -0.6 (+6.2) | 208 / -8.8 (-4.4) |
| D25-T2 | 152 / -4.0 (+5.9) | 96 / -6.3 (+0.6) | 352 / -4.4 (+0.1) |
| D25-T3a | 46 / -7.1 (+2.9) | 43 / -6.6 (+0.3) | 157 / -6.1 (-1.6) |
| D25-ANYa | 226 / -5.0 (+4.9) | 148 / -5.4 (+1.4) | 546 / -5.7 (-1.2) |
| D25-T3b | 31 / -7.0 (+2.9) | 31 / -8.4 (-1.5) | 98 / -10.0 (-5.5) |
| D25-ANYb | 219 / -4.1 (+5.9) | 141 / -6.4 (+0.5) | 516 / -5.7 (-1.2) |
| D50-T1 | 36 / +4.4 (+14.4) | 18⚠ / +0.4 (+7.3) | 80 / -10.7 (-6.3) |
| D50-T2 | 59 / -1.4 (+8.6) | 40 / -10.0 (-3.1) | 135 / -6.9 (-2.5) |
| D50-T3a | 16⚠ / -11.7 (-1.7) | 17⚠ / -13.9 (-7.0) | 57 / -6.2 (-1.7) |
| D50-ANYa | 90 / -4.2 (+5.7) | 62 / -8.3 (-1.5) | 220 / -6.3 (-1.9) |
| D50-T3b | 9⚠ / -12.0 (-2.0) | 14⚠ / -22.1 (-15.3) | 42 / -13.0 (-8.5) |
| D50-ANYb | 86 / -3.0 (+7.0) | 61 / -11.0 (-4.2) | 209 / -7.3 (-2.9) |
| D00-ANYa-NG | 704 / -8.6 (+1.3) | 450 / -7.9 (-1.0) | 1531 / -4.8 (-0.3) |
| D25-ANYa-NG | 437 / -5.4 (+4.5) | 263 / -7.4 (-0.6) | 1030 / -4.7 (-0.3) |
| D50-ANYa-NG | 174 / -3.3 (+6.6) | 119 / -7.8 (-1.0) | 447 / -4.5 (-0.1) |

| Wall side: trades / net bp (Δ vs TODAY) | call | none | put |
|---|---:|---:|---:|
| TODAY | 2808 / -5.6 | 75 / -7.4 | 742 / -8.8 |
| TODAY-1P | 2808 / -5.9 (-0.3) | 75 / -5.8 (+1.6) | 742 / -8.9 (-0.0) |
| F25 | 720 / +0.5 (+6.1) | 4⚠ / +2.6 (+9.9) | 174 / -6.3 (+2.5) |
| WALL | 632 / +0.6 (+6.2) | 12⚠ / -7.5 (-0.1) | 135 / -8.9 (-0.0) |
| AVERAGE | 767 / -0.7 (+4.9) | 14⚠ / -17.4 (-10.0) | 191 / -5.5 (+3.3) |
| D00-T1 | 416 / -3.1 (+2.5) | 12⚠ / -29.1 (-21.7) | 108 / -7.2 (+1.6) |
| D00-T2 | 738 / -4.1 (+1.5) | 20⚠ / +6.6 (+13.9) | 185 / -10.8 (-2.0) |
| D00-T3a | 369 / -4.0 (+1.6) | 2⚠ / -45.0 (-37.6) | 72 / -6.5 (+2.3) |
| D00-ANYa | 1171 / -4.2 (+1.4) | 28⚠ / -6.7 (+0.7) | 285 / -9.8 (-1.0) |
| D00-T3b | 219 / -8.1 (-2.5) | 2⚠ / -37.4 (-30.0) | 40 / -11.7 (-2.9) |
| D00-ANYb | 1094 / -4.5 (+1.1) | 28⚠ / -6.7 (+0.7) | 268 / -9.9 (-1.1) |
| D25-T1 | 254 / -2.1 (+3.5) | 12⚠ / -29.1 (-21.7) | 75 / -10.2 (-1.4) |
| D25-T2 | 466 / -3.3 (+2.3) | 19⚠ / +6.5 (+13.9) | 115 / -11.6 (-2.8) |
| D25-T3a | 204 / -5.4 (+0.3) | 2⚠ / -45.0 (-37.6) | 40 / -9.4 (-0.6) |
| D25-ANYa | 719 / -4.0 (+1.7) | 27⚠ / -7.2 (+0.2) | 174 / -11.5 (-2.7) |
| D25-T3b | 130 / -7.3 (-1.7) | 2⚠ / -37.4 (-30.0) | 28⚠ / -15.4 (-6.6) |
| D25-ANYb | 680 / -3.6 (+2.0) | 27⚠ / -7.2 (+0.2) | 169 / -12.2 (-3.4) |
| D50-T1 | 93 / -0.7 (+5.0) | 10⚠ / -25.5 (-18.1) | 31 / -12.1 (-3.2) |
| D50-T2 | 175 / -4.7 (+0.9) | 15⚠ / +7.8 (+15.2) | 44 / -16.0 (-7.2) |
| D50-T3a | 76 / -5.6 (+0.1) | 1⚠ / -60.0 (-52.7) | 13⚠ / -22.5 (-13.7) |
| D50-ANYa | 281 / -3.9 (+1.7) | 22⚠ / -4.7 (+2.6) | 69 / -15.7 (-6.9) |
| D50-T3b | 51 / -9.8 (-4.2) | 2⚠ / -37.4 (-30.0) | 12⚠ / -32.1 (-23.3) |
| D50-ANYb | 264 / -4.4 (+1.2) | 22⚠ / -4.8 (+2.6) | 70 / -16.9 (-8.1) |
| D00-ANYa-NG | 2120 / -5.3 (+0.3) | 55 / -11.0 (-3.6) | 510 / -10.2 (-1.4) |
| D25-ANYa-NG | 1370 / -3.6 (+2.0) | 54 / -11.3 (-3.9) | 306 / -11.9 (-3.1) |
| D50-ANYa-NG | 564 / -2.9 (+2.7) | 44 / -8.3 (-0.9) | 132 / -11.6 (-2.8) |

| Gamma regime: trades / net bp (Δ vs TODAY) | negative | positive |
|---|---:|---:|
| TODAY | 1407 / -4.4 | 2218 / -7.5 |
| TODAY-1P | 1407 / -4.8 (-0.4) | 2218 / -7.6 (-0.0) |
| F25 | 397 / +4.2 (+8.5) | 501 / -4.8 (+2.8) |
| WALL | 306 / +2.0 (+6.3) | 473 / -3.2 (+4.4) |
| AVERAGE | 377 / +2.6 (+7.0) | 595 / -4.7 (+2.8) |
| D00-T1 | 223 / -5.3 (-0.9) | 313 / -3.9 (+3.6) |
| D00-T2 | 352 / -2.3 (+2.0) | 591 / -6.9 (+0.6) |
| D00-T3a | 184 / -1.1 (+3.2) | 259 / -7.0 (+0.5) |
| D00-ANYa | 584 / -4.0 (+0.4) | 900 / -6.3 (+1.3) |
| D00-T3b | 90 / -4.9 (-0.5) | 171 / -11.0 (-3.5) |
| D00-ANYb | 532 / -4.2 (+0.2) | 858 / -6.4 (+1.1) |
| D25-T1 | 130 / -5.2 (-0.9) | 211 / -4.6 (+2.9) |
| D25-T2 | 217 / -0.6 (+3.7) | 383 / -6.9 (+0.7) |
| D25-T3a | 112 / -2.0 (+2.3) | 134 / -9.9 (-2.4) |
| D25-ANYa | 356 / -3.5 (+0.8) | 564 / -6.7 (+0.8) |
| D25-T3b | 61 / -5.5 (-1.2) | 99 / -11.3 (-3.7) |
| D25-ANYb | 330 / -3.5 (+0.9) | 546 / -6.6 (+1.0) |
| D50-T1 | 59 / -6.9 (-2.5) | 75 / -3.8 (+3.8) |
| D50-T2 | 100 / -7.6 (-3.2) | 134 / -4.9 (+2.6) |
| D50-T3a | 43 / -2.3 (+2.0) | 47 / -14.4 (-6.8) |
| D50-ANYa | 162 / -6.5 (-2.1) | 210 / -5.9 (+1.6) |
| D50-T3b | 28⚠ / -11.6 (-7.2) | 37 / -17.2 (-9.7) |
| D50-ANYb | 154 / -7.7 (-3.3) | 202 / -6.3 (+1.2) |
| D00-ANYa-NG | 1113 / -4.4 (-0.1) | 1572 / -7.7 (-0.1) |
| D25-ANYa-NG | 721 / -3.0 (+1.4) | 1009 / -7.0 (+0.6) |
| D50-ANYa-NG | 327 / -5.0 (-0.6) | 413 / -4.6 (+2.9) |

##### Splits, every decision, the PRD's stop, out of sample

| Session (UTC): trades / net bp (Δ vs TODAY) | Asia 00-08 | Europe 08-13 | US 13-24 |
|---|---:|---:|---:|
| TODAY | 305 / -22.4 | 130 / -5.9 | 537 / -8.1 |
| TODAY-1P | 305 / -20.5 (+1.9) | 130 / -4.8 (+1.1) | 537 / -9.2 (-1.0) |
| F25 | 105 / -12.3 (+10.1) | 53 / -3.7 (+2.2) | 217 / -3.2 (+5.0) |
| WALL | 105 / -13.7 (+8.7) | 64 / +13.8 (+19.7) | 198 / -10.8 (-2.7) |
| AVERAGE | 94 / -16.2 (+6.2) | 36 / +5.3 (+11.2) | 152 / -7.6 (+0.6) |
| D00-T1 | 41 / -31.9 (-9.6) | 12⚠ / +0.3 (+6.2) | 81 / -13.9 (-5.8) |
| D00-T2 | 82 / -20.5 (+1.9) | 30 / -20.8 (-14.9) | 108 / -11.4 (-3.3) |
| D00-T3a | 26⚠ / -31.7 (-9.3) | 13⚠ / -5.5 (+0.5) | 47 / -10.8 (-2.7) |
| D00-ANYa | 116 / -26.3 (-3.9) | 43 / -15.1 (-9.2) | 193 / -13.5 (-5.4) |
| D00-T3b | 23⚠ / -35.0 (-12.6) | 12⚠ / +7.8 (+13.7) | 20⚠ / -28.1 (-20.0) |
| D00-ANYb | 115 / -27.0 (-4.6) | 42 / -8.1 (-2.1) | 178 / -13.0 (-4.9) |
| D25-T1 | 28⚠ / -34.2 (-11.8) | 10⚠ / -4.1 (+1.8) | 57 / -14.6 (-6.5) |
| D25-T2 | 59 / -23.9 (-1.5) | 24⚠ / -13.8 (-7.9) | 78 / -16.3 (-8.2) |
| D25-T3a | 19⚠ / -35.6 (-13.2) | 9⚠ / -3.1 (+2.8) | 33 / -9.7 (-1.6) |
| D25-ANYa | 81 / -29.4 (-7.0) | 33 / -8.1 (-2.2) | 137 / -17.0 (-8.9) |
| D25-T3b | 19⚠ / -33.2 (-10.8) | 11⚠ / +5.8 (+11.8) | 16⚠ / -28.9 (-20.8) |
| D25-ANYb | 80 / -29.8 (-7.4) | 35 / -0.9 (+5.0) | 126 / -17.1 (-9.0) |
| D50-T1 | 14⚠ / -21.7 (+0.7) | 4⚠ / +5.9 (+11.8) | 33 / -14.0 (-5.9) |
| D50-T2 | 33 / -13.2 (+9.2) | 16⚠ / -24.9 (-19.0) | 34 / -10.2 (-2.1) |
| D50-T3a | 11⚠ / -38.4 (-16.0) | 6⚠ / -24.6 (-18.7) | 13⚠ / +0.5 (+8.7) |
| D50-ANYa | 44 / -20.1 (+2.3) | 20⚠ / -17.0 (-11.0) | 68 / -12.9 (-4.8) |
| D50-T3b | 10⚠ / -29.6 (-7.2) | 10⚠ / +2.2 (+8.1) | 6⚠ / -4.8 (+3.3) |
| D50-ANYb | 42 / -19.0 (+3.4) | 23⚠ / -3.0 (+2.9) | 63 / -13.5 (-5.4) |
| D00-ANYa-NG | 242 / -23.1 (-0.7) | 118 / -3.8 (+2.1) | 475 / -11.2 (-3.1) |
| D25-ANYa-NG | 183 / -24.2 (-1.8) | 96 / +3.2 (+9.1) | 335 / -13.8 (-5.7) |
| D50-ANYa-NG | 106 / -19.7 (+2.6) | 58 / +1.9 (+7.8) | 180 / -9.4 (-1.2) |

| Wall side: trades / net bp (Δ vs TODAY) | call | none | put |
|---|---:|---:|---:|
| TODAY | 836 / -10.9 | 14⚠ / -29.1 | 122 / -19.8 |
| TODAY-1P | 836 / -10.3 (+0.6) | 14⚠ / -30.1 (-1.0) | 122 / -22.4 (-2.6) |
| F25 | 308 / -4.5 (+6.4) | 5⚠ / -31.9 (-2.8) | 62 / -10.0 (+9.8) |
| WALL | 318 / -5.9 (+5.0) | 2⚠ / -30.4 (-1.3) | 47 / -16.3 (+3.5) |
| AVERAGE | 242 / -7.6 (+3.3) | 5⚠ / -18.8 (+10.3) | 35 / -15.5 (+4.3) |
| D00-T1 | 113 / -16.4 (-5.4) | 3⚠ / -26.3 (+2.8) | 18⚠ / -28.1 (-8.3) |
| D00-T2 | 190 / -15.4 (-4.5) | 6⚠ / -31.1 (-2.0) | 24⚠ / -17.9 (+1.9) |
| D00-T3a | 73 / -18.9 (-8.0) | 3⚠ / -25.9 (+3.2) | 10⚠ / +5.8 (+25.7) |
| D00-ANYa | 307 / -17.6 (-6.6) | 7⚠ / -30.3 (-1.2) | 38 / -18.4 (+1.5) |
| D00-T3b | 45 / -27.1 (-16.2) | 3⚠ / -25.9 (+3.2) | 7⚠ / +3.5 (+23.4) |
| D00-ANYb | 288 / -16.8 (-5.9) | 7⚠ / -30.3 (-1.2) | 40 / -17.8 (+2.0) |
| D25-T1 | 81 / -16.6 (-5.6) | 3⚠ / -26.3 (+2.8) | 11⚠ / -37.3 (-17.5) |
| D25-T2 | 135 / -17.8 (-6.9) | 6⚠ / -31.1 (-2.0) | 20⚠ / -21.1 (-1.3) |
| D25-T3a | 50 / -20.3 (-9.4) | 3⚠ / -25.9 (+3.2) | 8⚠ / +8.8 (+28.6) |
| D25-ANYa | 217 / -19.2 (-8.3) | 7⚠ / -30.3 (-1.2) | 27⚠ / -22.0 (-2.2) |
| D25-T3b | 37 / -27.1 (-16.2) | 3⚠ / -25.9 (+3.2) | 6⚠ / +8.8 (+28.6) |
| D25-ANYb | 205 / -18.3 (-7.4) | 7⚠ / -30.3 (-1.2) | 29⚠ / -21.0 (-1.1) |
| D50-T1 | 40 / -8.5 (+2.4) | 3⚠ / -26.3 (+2.8) | 8⚠ / -40.4 (-20.6) |
| D50-T2 | 67 / -11.2 (-0.3) | 5⚠ / -26.9 (+2.2) | 11⚠ / -26.6 (-6.8) |
| D50-T3a | 21⚠ / -21.2 (-10.3) | 3⚠ / -25.9 (+3.2) | 6⚠ / -6.6 (+13.2) |
| D50-ANYa | 109 / -13.6 (-2.6) | 6⚠ / -26.7 (+2.4) | 17⚠ / -27.2 (-7.4) |
| D50-T3b | 20⚠ / -12.8 (-1.9) | 3⚠ / -25.9 (+3.2) | 3⚠ / +10.3 (+30.1) |
| D50-ANYb | 105 / -10.7 (+0.2) | 6⚠ / -26.7 (+2.4) | 17⚠ / -25.4 (-5.6) |
| D00-ANYa-NG | 730 / -12.8 (-1.9) | 14⚠ / -35.3 (-6.1) | 91 / -16.9 (+2.9) |
| D25-ANYa-NG | 538 / -13.5 (-2.5) | 13⚠ / -28.7 (+0.4) | 63 / -17.9 (+2.0) |
| D50-ANYa-NG | 298 / -8.9 (+2.0) | 11⚠ / -24.1 (+5.0) | 35 / -21.3 (-1.5) |

| Gamma regime: trades / net bp (Δ vs TODAY) | negative | positive |
|---|---:|---:|
| TODAY | 415 / -4.1 | 557 / -18.4 |
| TODAY-1P | 415 / -1.8 (+2.2) | 557 / -19.8 (-1.3) |
| F25 | 141 / +2.2 (+6.2) | 234 / -10.6 (+7.8) |
| WALL | 144 / +2.8 (+6.9) | 223 / -13.9 (+4.5) |
| AVERAGE | 133 / +0.1 (+4.1) | 149 / -16.7 (+1.7) |
| D00-T1 | 50 / -5.6 (-1.5) | 84 / -25.6 (-7.2) |
| D00-T2 | 101 / -9.6 (-5.5) | 119 / -21.6 (-3.1) |
| D00-T3a | 39 / -17.1 (-13.0) | 47 / -15.6 (+2.8) |
| D00-ANYa | 153 / -11.7 (-7.6) | 199 / -22.7 (-4.3) |
| D00-T3b | 24⚠ / -19.8 (-15.8) | 31 / -25.7 (-7.3) |
| D00-ANYb | 142 / -10.8 (-6.8) | 193 / -21.9 (-3.5) |
| D25-T1 | 36 / -8.7 (-4.6) | 59 / -25.7 (-7.3) |
| D25-T2 | 73 / -15.9 (-11.8) | 88 / -21.1 (-2.7) |
| D25-T3a | 27⚠ / -16.8 (-12.8) | 34 / -16.7 (+1.7) |
| D25-ANYa | 109 / -16.9 (-12.8) | 142 / -22.1 (-3.6) |
| D25-T3b | 20⚠ / -18.8 (-14.8) | 26⚠ / -25.1 (-6.7) |
| D25-ANYb | 103 / -16.7 (-12.6) | 138 / -20.6 (-2.2) |
| D50-T1 | 16⚠ / +1.5 (+5.6) | 35 / -21.9 (-3.5) |
| D50-T2 | 41 / -15.3 (-11.3) | 42 / -13.1 (+5.3) |
| D50-T3a | 11⚠ / -19.4 (-15.4) | 19⚠ / -18.4 (+0.0) |
| D50-ANYa | 54 / -14.3 (-10.2) | 78 / -17.1 (+1.4) |
| D50-T3b | 13⚠ / -10.4 (-6.3) | 13⚠ / -13.0 (+5.5) |
| D50-ANYb | 54 / -12.9 (-8.9) | 74 / -13.8 (+4.6) |
| D00-ANYa-NG | 362 / -6.7 (-2.6) | 473 / -18.9 (-0.5) |
| D25-ANYa-NG | 265 / -8.7 (-4.6) | 349 / -18.5 (-0.0) |
| D50-ANYa-NG | 136 / -7.4 (-3.4) | 208 / -12.8 (+5.7) |

##### Why a variant did not fill, and what triggered its first slice

| variant | not filled: why (every decision, the whole period) | the first slice's trigger |
|---|---|---|
| TODAY | not reached or gate no-go 1,090 | — |
| TODAY-1P | gate no-go 733; not reached 357 | — |
| F25 | not placed: the close is already past it 2,237; not reached 1,883; not placed: at or beyond the stop 294 | — |
| WALL | not reached 2,987; not placed: at or beyond the stop 846; not placed: the close is already past it 708 | — |
| AVERAGE | not placed: no level inside the range on the near side 2,404; not reached 1,874; not placed: at or beyond the stop 144; not placed: the close is already past it 11 | — |
| D00-T1 | no trigger in the decision's lifetime 2,269; gate no-go 1,708; never armed 729; not reached 311 | T1 670 |
| D00-T2 | gate no-go 1,951; no trigger in the decision's lifetime 1,320; never armed 729; not reached 524 | T2 1,163 |
| D00-T3a | no trigger in the decision's lifetime 3,374; gate no-go 801; never armed 729; not reached 254 | T3a 529 |
| D00-ANYa | gate no-go 2,094; never armed 729; no trigger in the decision's lifetime 546; not reached 482 | T1 553; T2 944; T3a 339 |
| D00-T3b | no trigger in the decision's lifetime 4,117; never armed 729; gate no-go 393; not reached 132 | T3b 316 |
| D00-ANYb | gate no-go 2,124; never armed 729; no trigger in the decision's lifetime 628; not reached 481 | T1 568; T2 956; T3b 201 |
| D25-T1 | never armed 2,094; no trigger in the decision's lifetime 1,756; gate no-go 1,191; not reached 210 | T1 436 |
| D25-T2 | never armed 2,094; gate no-go 1,401; no trigger in the decision's lifetime 1,062; not reached 369 | T2 761 |
| D25-T3a | no trigger in the decision's lifetime 2,648; never armed 2,094; gate no-go 488; not reached 150 | T3a 307 |
| D25-ANYa | never armed 2,094; gate no-go 1,542; no trigger in the decision's lifetime 537; not reached 343 | T1 356; T2 621; T3a 194 |
| D25-T3b | no trigger in the decision's lifetime 3,044; never armed 2,094; gate no-go 257; not reached 86 | T3b 206 |
| D25-ANYb | never armed 2,094; gate no-go 1,553; no trigger in the decision's lifetime 589; not reached 334 | T1 365; T2 624; T3b 128 |
| D50-T1 | never armed 3,686; no trigger in the decision's lifetime 1,082; gate no-go 618; not reached 116 | T1 185 |
| D50-T2 | never armed 3,686; gate no-go 784; no trigger in the decision's lifetime 691; not reached 209 | T2 317 |
| D50-T3a | never armed 3,686; no trigger in the decision's lifetime 1,672; gate no-go 152; not reached 57 | T3a 120 |
| D50-ANYa | never armed 3,686; gate no-go 894; no trigger in the decision's lifetime 412; not reached 191 | T1 156; T2 267; T3a 81 |
| D50-T3b | never armed 3,686; no trigger in the decision's lifetime 1,774; gate no-go 103; not reached 33 | T3b 91 |
| D50-ANYb | never armed 3,686; gate no-go 896; no trigger in the decision's lifetime 434; not reached 187 | T1 157; T2 268; T3b 59 |
| D00-ANYa-NG | not reached 892; never armed 729; no trigger in the decision's lifetime 546 | T1 1,354; T2 1,777; T3a 389 |
| D25-ANYa-NG | never armed 2,094; not reached 712; no trigger in the decision's lifetime 537 | T1 910; T2 1,206; T3a 228 |
| D50-ANYa-NG | never armed 3,686; not reached 505; no trigger in the decision's lifetime 412 | T1 440; T2 562; T3a 82 |

Capture and simulation: 4 min.
<!-- entry-triggers:results:end -->
