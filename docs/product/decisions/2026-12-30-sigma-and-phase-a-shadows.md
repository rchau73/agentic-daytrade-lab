# The σ distance on every decision, and two direction shadows: walls near σ, Wyckoff phase A

Date: 2026-12-30 · Decided by: the owner · Recorded by: PM · PRD v3.48 (E4 §2; tier 2, **record and shadow**: no live rule changes)

## Context

The owner asked to fix the direction first: "We are taking wrong decisions with the look to buy and look to sell."

- **Study 1, the direction** (`docs/research/direction.md`, PR #424; backtest over 07/10–19/12, live 19/12–29/12): look-to-buy and look-to-sell are right about as often as a coin flip (buys 42 %, sells 51 %, a random side 50 %). No rule is reliably wrong; the direction follows the month's trend.
- **Study 3, the filters** (`docs/research/direction-filters.md`, PR #428): the owner's insights, simulated. None passes the bar for a change. Two are the strongest leads:
  - **Insight 3**, the owner: "Watch out for the Sigma levels, so a Call/Put wall very close to it tend to reverse." Defending a wall within one range width of a daily σ level was right **60 %** in sample (n 418) and **54 %** held out (n 138); within half a width of ±1σ, 55 % / **61 %** (n 92); live 53 % (n 36). The one-slice playbook outcome was +16.6 bp a trade held out. The held-out gain, +8.1 pp, has an interval of −7.1 to +23.1 pp, so it isn't proven.
  - **Insight 5**, Wyckoff: the owner warned that phase A is near the shake-out. In the study, **phase A was the best phase**: 58 % in sample, 57 % held out (n 103 / 40). Phase B was 50 % / 48 %. The sample is thin.

The owner, 2026-12-30: "let's add the sigma distance on decisions, and I want to implement the rule 3 and 5 for phase A. I want to see the outcome."

## Decision

1. **Record the σ distance with every 5-minute decision** (record only). Each decision records the distance from its wall range to the nearest daily σ level (±1σ, ±2σ from the 00:00 UTC open, as the monitor and the exit-on-reversal rule use them):
   - in range widths and in bp;
   - which level it is (+1σ, −1σ, +2σ, −2σ).
   
   Blocked decisions and range closes where no rule fired record it too, so the studies can compare.
2. **Shadow "σ defence" (insight 3).** When the wall range is **within one range width of a ±1σ or ±2σ level**, the shadow takes the **wall's defence**: look to buy at a put range, look to sell at a call range. That holds in either gamma regime, and when the live rules would choose otherwise (trend continuation, the negative-gamma block). Its trade uses today's entries, stops, targets and exits. It places **no order**. Results are split by gamma regime and by the σ level's distance (under half a width / half to one width).
3. **Shadow "phase A" (insight 5).** A Wyckoff phase labeller, the same causal definition as study 3, labels each range episode A, B, C (spring or upthrust), D or E. The shadow takes the live decision **only when the range is in phase A**, and stands aside otherwise; its trade follows today's rules. It places **no order**.
   - **The labeller moves out of `research/`.** The bot never imports research code (AGENTS.md rule 6), so the labeller moves to a module the bot and the study both use, under one definition.
   - The phase is also recorded with every decision (record only), like the σ distance.
4. **Shown on the monitor** next to each live decision, labelled shadow: what each shadow decided, and its trade's result net of fees.
5. **The review:** after **40 trades in each shadow**, or 4 weeks, whichever comes first, the PM reports each shadow against live:
   - the direction hit rate, with study 1's definition (one range width our way before one against, within 60 min);
   - the result per trade net of fees, the weekly result in B and the drawdown;
   - the split by gamma regime and session.
   
   A shadow becomes a live rule only by the owner's decision on that evidence.

## Options considered

- **Live at once:** rejected for now. Neither lead passes the study's bar, and the backtest covers one bear market only.
- **Shadow** (chosen): the bot keeps trading today's rules; the two ideas are measured on live data without risk.
- **Record only, no shadow:** too slow to see an outcome. The owner asked to see it.

## Tier

Tier 2 (the playbook's direction rules), recorded and shadowed. The live rules, the constitution (C1–C13) and the budget don't change.
