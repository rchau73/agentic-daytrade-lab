# No exit inside the entry range; anchored volume profile; flow-trailed target and reversal exit

Date: 2026-12-23 · Decided by: the owner · Recorded by: PM · PRD v3.28 (E4 §5–§6, tier 2)

## Context

The owner, in their words (translated from Portuguese):

> "It is rarer but it happens: at the entry, short or long, the first targets SMA9 or SMA20 are inside the entry range. They must not fire, because the breakout has not happened yet. [...] A volume node normally forms inside the range (approximately), and when price leaves the node it moves fast, taking the stops. That is what I want to catch, so targets inside the range make no sense: they limit our gains and make us pay more fees with a bad risk/reward."

> "Although a target is always at the next call/put wall, always judge the flow of the move. If it is strongly with the trend and the aggression balance confirms it, move the target further. [...] This is not the runner; the runner would go even further. [...] Only a bot is fast enough to readjust."

Their examples are from 2026-12-22 (BRT). The bot was offline from 15:23 UTC that day (#242), so it took none of them. These figures come from the recorded data: Deribit 5-minute candles and buy-minus-sell volume, and the daily σ from the 00:00 UTC open of 44,997, where σ = 1,286.

| BRT | close | aggression balance (USD) | close − EMA 9 | σ from open |
|---|---|---|---|---|
| 17:25 | 46,550 (+1,013 in the candle) | +3.79 M | +905 | +1.2 |
| 17:50 → 19:15 | 47,024 → 48,958 | mixed: −3.0 M at 18:15, +2.9 M at 19:05 | +189 at its least: the price never went back to EMA 9 | +1.6 → +3.1 |
| 19:20 | 49,276 (high 49,559) | −0.61 M (a third candle in a row with sellers, while the price rose) | +826 | +3.3 |
| 19:25 | 48,617 | −2.51 M | +133 | +2.8 |

## Decision

1. **No exit inside the entry range** (live; it goes through a quick replay first). An exit level (X1–X4, EMA 9, SMA 20, VWAP or the swing) that lies inside the wall range the trade was entered in, or that has not yet passed that range's far edge on the target side, does not fire. The first exit is the first ladder level beyond the range's edge that also pays the fees of the whole trade (§6, unchanged otherwise). If there is no such level, the first exit is the next wall range (X5).
2. **The anchored volume profile (VPVR)** is recorded, and is a hypothesis for now. The owner's words on the window: *"from the top or bottom where the big move started, i.e. outside the current range (potentially 1–3 ranges back, depending on the strength of the flow). The VPVR tends to centre the node inside the range, but that is not a rule; sometimes the node is a little outside the range. It is the node that rules the breakout."*
   - The bot computes the profile anchored at the swing where the move started: its point of control (POC), its value area, and the high-volume node around the entry range.
   - The profile is recorded with every decision and exit, and drawn on the monitor.
   - A study (E5) measures whether the edge of the node marks the breakout better than the edge of the range. If it does, the node replaces the range edge in rule 1, as a later owner decision.
3. **The last target follows the flow** (shadow). This is not the runner, which keeps its own rule and goes further. While the move is strong (aggression on the trade's side, and the price not returning to EMA 9), the resting exit of the last target steps outward as the price approaches it. For a long:
   - range low → the wall → range top → the next wall's range low → and so on.
   - The short mirrors it.
4. **Exit on reversal** (shadow; exit only, with no reversal trade). A strong aggression balance against the trade at a 5-minute close, while the price is stretched from EMA 9 and SMA 20 and near a daily σ level from the 00:00 UTC open, closes the trade. Each signal alone is not enough: on 22/12, candles with strong selling (18:15, −3.0 M; 18:30, −2.2 M) came in the middle of the rally, and the rally went on. The replay calibrates the combination and its thresholds.
5. **Rollout:** rule 1 goes live after a quick replay. The VPVR is recorded and drawn. Rules 3 and 4 are journaled as hypothetical exits in shadow, next to the live ones, until the replay and some weeks of shadow show they pay. Going live is a later owner decision.

## Options considered

- **The σ for the reversal:** the owner chose the daily σ from the 00:00 UTC open, the one the bot already records. Over another anchor, a weekly σ or a chart band.
- **The VPVR window:** anchored where the move started, chosen by the owner. Over the time since the price entered the range, the UTC day, the last N hours, or the session.
- **At the reversal:** exit only, chosen by the owner. Over a reversal short in shadow, or a live reversal short (that would be an exception to "new trades only inside a wall range", E4 §1).
- **Rollout:** rule 1 live and the trailing in shadow, chosen by the owner. Over everything in replay and shadow first, or everything in test mode.

## Open points (for the studies)

- On 22/12 the reversal came at +3.3σ, not near +1σ: where reversals sit in σ is part of the study.
- "Strong flow" and "stretched" need measured thresholds: the decayed aggression (E5 M3), and the distance from EMA 9 and SMA 20 in 5-minute ATR.

## Clarification (2026-12-23, the owner, PRD v3.29)

> "In #248, when we say it is not the runner, it means the runner will go even further. However, as in #245, it may be necessary to end the trade, with every open slice, if there are any."

- The **flow-trailed last target** is not the runner: the runner keeps its own rule and can go further.
- The **exit on reversal** closes the **whole trade**: every open slice, the runner included.
