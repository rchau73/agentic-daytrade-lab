# A second σ shadow: price near ±2σ, at a wall

Date: 2027-01-01 · Decided by: the owner · Recorded by: PM · PRD v3.52 (E4 §2; tier 2, **record and shadow**: no live rule changes)

## Context

On 1 January BTC fell from the 00:00 UTC open of 49,331 toward the day's −2σ level, then reverted. The owner: "Today we have reached the -2 sigma, this also counts for our studies of revert when the price get close to a put wall near by a sigma level. Specially on -2 sigma, that is a very strong revert signal. Our bot didn't enter buying."

What the recorded data shows (σ 1,016.3 from the 0DTE ATM IV of 39.4 %; BRT times):

| | Price | |
|---|---|---|
| −1σ | 48,314.7 | reached about 18:10 BRT |
| −2σ | 47,298.4 | not touched |
| the day's low | 47,382.0 | 18:40 BRT (21:40 UTC), 84 points above −2σ |
| Put 2's range | 47,451.5–47,548.5 | about 97 points wide |

- Price came within **0.87 range widths** of −2σ, then rose to about 47,800.
- **The live bot stood aside:** in negative gamma the playbook takes no buys at a put wall ("negative gamma: no buys at Put 2 (47,500)", at 18:45, 18:50 and 18:55 BRT).
- **The σ-defence shadow stood aside too** (decision 2026-12-30): it measures the **wall range's** distance to a σ level and needs it within one width. Put 2's range was **1.62 widths** from −2σ ("-2σ is 1.62 range widths away (not within 1)").

So the 30/12 shadow tests "a wall near σ". The owner's signal is **price reaching ±2σ, near a wall**, which is a different trigger, and today it was never tested.

The owner, 2027-01-01, asked to record this shadow, with price **within 1 range width** of ±2σ (the option of half a width would not have fired today).

## Decision

1. **Shadow "σ2 touch".** At a 5-minute close:
   - **Buy side:** the candle's **low** came within **1 range width** of the day's **−2σ** level (or went below it), and the put wall range the decision reads is within **2 range widths** of −2σ. The shadow **looks to buy** at that put range.
   - **Sell side, the mirror:** the candle's **high** came within 1 range width of **+2σ** (or went above it), and the call wall range is within 2 range widths of +2σ. The shadow **looks to sell** at that call range.
   - **In either gamma regime**, and whatever the live rules decided (the negative-gamma block of buys included).
   - The range width is the decision's wall range width. The σ levels are the day's, from the 00:00 UTC open, as the monitor and the σ-defence shadow read them. No σ for the day, or no wall range, means no decision (recorded as missing, never a zero).
2. **Its trade uses today's rules:** entries, the flow gate, stops, exits and budget, simulated like the other direction shadows. It places **no order**, and its journal lines are `shadow` lines (`setup` "σ2 touch"), never counted in the books.
3. **Parameters (tier 3):** the price's distance to ±2σ (**1 range width**) and the wall's distance to ±2σ (**2 range widths**) are settings with these defaults, so the review can change them.
4. **Recorded with every 5-minute decision** (record only): the distance from the candle's low and high to −2σ and +2σ, in range widths and bp. This is beside the wall-range distance already recorded since the 30/12 decision.
5. **Shown on the monitor** with the other shadows, labelled shadow: its decision and its trade's result net of fees.
6. **The review:** after **40 shadow trades or 4 weeks**, whichever comes first, the PM reports it against live and against the σ-defence shadow, with the 30/12 decision's measures (direction hit rate, net per trade, weekly B, drawdown; split by gamma regime and session). ±2σ days are rare, so 4 weeks may hold only a few trades: the review also replays the rule on the research history (E5, the σ calibration data) so the verdict does not rest on a handful of trades. Promotion to a live rule is the owner's decision.

## Options considered

- **Price within ½ width of ±2σ:** stricter, closer to a real touch, fewer trades. It would not have fired on 1 January (0.87 widths). Not chosen.
- **Price within 1 width** (chosen): catches days like 1 January, the same width the σ-defence shadow already uses.
- **Change the σ-defence shadow instead:** rejected. It is already collecting trades for its own review; changing its trigger would mix two tests.
- **Live at once:** rejected. The 30/12 study found the σ lead promising but not proven (held out 54 %, interval −7.1 to +23.1 pp), and ±2σ days are too few to judge from one.

## Tier

Tier 2 (the playbook's direction rules), recorded and shadowed. The live rules, the constitution (C1–C13) and the budget don't change.
