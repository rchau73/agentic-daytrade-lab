# Entry triggers inside the range (study 4, the owner, 2026-12-30)

**Status:** research only (E5 evidence for E4 §3). Nothing here changes the bot. An entry change is tier 2: the owner decides.

## The owner's question

> "Can we do something about most of the slices entering immediately in the first 60–90 seconds after price enters the range? If we let the price enter deeper into the range and, when it returns, enter on the 30 seconds, that should give us a better entry level. We search for a rejection / reversion / support / resistance inside the range to trigger the slice. It should be simple rules like: a hammer candle; blended candles, two or three forming a hammer; an inner breakout of the 30-second candles on a swing high/low, on the 3:2 rule."

The background is study 2 (`entry-places.md`). On the live trades, the ones whose first slice filled deeper did better (beyond the border −14.1 bp, 0–25 % −6.3, 25–50 % −0.2, 50–75 % +5.4, each bucket under 30 trades), and the first slice fills at a median of 8 % into the range.

<!-- entry-triggers:verdict:start -->
## Verdict for the owner

_Written after the run._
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
<!-- entry-triggers:results:end -->
