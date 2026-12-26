# Re-entries live on testnet, with the owner's 30-second pullback entry

Date: 2026-12-26 · Decided by: the owner · Recorded by: PM · PRD v3.34 (E4 §7; tier 2)

## Context

The v3.31 re-entries (decided on 5 minutes, entered on 30 seconds, a time stop) were built off live, waiting for the owner's approval with a replay (#267, PR #272). The replay showed a median stop of 2.7 bp, below the fees. On 26/12 the owner explained that the replay models their 30-second entry wrongly: it enters on the closed candle, while they wait for the next candle to move against the trade.

The owner, in their words (translated from Portuguese where needed):

> "When we enter on a closed 30 s candle, in truth we enter on the next candle: I wait for it to go against my trade, then I open a stop-buy or stop-sell, with this candle running. You can only see the candle already closed. That could make a lot of difference on the stops."

> "There is no tick calculation; as a human I can't monitor that. Just by feeling, big enough not to be picked up by the volatility. Usually about 1/4 of the previous candle, but this is subjective. If the previous candle is too small, it can be even bigger than the previous candle. The good ones take at least 2–3 seconds to be triggered."

> "Regardless of long or short, the stop order always goes on the close of the entry candle, but it does wait for the pullback on the next 30 s candle."

> "If it does not go against me: a true breakout near the edge with really strong flow, I place a market order; if not a strong breakout, out of the range I wait for a pullback at the averages; inside the range I repeat the process on the 5 min and try to catch the entry on the 30 s."

> "I don't see any reason not to put the 30 s rules into live. It is still an MVP. So I switch on the auto trade and you can compare at the end our backtest with the last trades already made using 30 s."

## Decision

1. **Re-entries on, live on testnet** (E4 §7, the v3.31 rules), from the deploy after this merge.
2. **The 30-second entry:** after the entry candle closes, wait for the next candle to move against the trade by at least max(¼ of the entry candle's range, ¼ of the median range of the last 20 closed 30-second candles). Then place the stop order at the entry candle's close, no tick added.
3. **The stop:** one tick beyond the running fill candle's high for a short (low for a long), as of the fill.
4. **No pullback, no order;** the next 30-second close starts again, until the arming ends.
5. **Unchanged:** the time stop, no re-entry after or beyond X5, no VWAP in the first UTC hour, C2–C5, half size on quiet days.

## PM interpretations, approved with this merge

- The ¼ thresholds model "by feeling, big enough not to be picked up by the volatility".
- **The market-order breakout is not part of this decision.** It stays a replay variant, `--live-candle-breakout-market`, until it shows an edge.
- **The review:** after two weeks, the live re-entries are compared with the replay of the same days. If they do worse than the rules without re-entries, the PM proposes turning them off.

## Evidence so far

- **The replay with the closed-candle entry:** −8.0 bp a trade (87 re-entries, median stop 2.7 bp) vs −7.4 bp without re-entries (`docs/research/averages-pullbacks.md`).
- **The replay with this entry:** it runs on 1-second bars on 26/12 (`docs/research/live-candle-entry.md`), and its results are added when ready.
