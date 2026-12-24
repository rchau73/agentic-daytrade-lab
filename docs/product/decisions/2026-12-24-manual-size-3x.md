# Manual trades at 3 × the slice; the limits and the goal stay fixed in BTC

Date: 2026-12-24 · Decided by: the owner · Recorded by: PM · PRD v3.33 (E3 C13 and C7; tier 1)

## Context

On 24/12 the owner traded manually on testnet for the first time (E9, C13), at the quiet-day size of B ÷ 10 (C2): 7,170 USD a slice, B ≈ 71.7K USD = 1.5266 BTC.

| | |
|---|---|
| The day | +0.0049 BTC ≈ +242 USD = **0.32 % of B** |
| The daily goal (C4's +1 % of B) | 0.0153 BTC ≈ 750 USD |
| The morning's range trades (4 trades, 07:53–08:23 BRT) | −59 USD ≈ −0.08 % of B |
| The trend trade (m1798122703, 11:31–12:38 BRT, 14 slices) | +276 USD net (≈ +344 gross, ≈ −68 fees) ≈ +0.37 % of B |

The owner's view, in their words (translated from Portuguese):

> "This kind of trade should be able to pay 2× or 3× the day target, and we reached only 0.45 %, so we probably need at least to triple the B size. I know it is risk, but we need to be able to achieve our target with a much smaller trade on a daily basis."

> "When I say 2×, it is twice the order's size, not exit X2."

The PM pointed out that tripling B alone changes nothing in % of B, because the goal and the limits are % of B and would triple with it. What the owner wants is a larger size *relative to* the goal and the limits. The same day, with every order multiplied:

| Slice size | The day | The bad morning |
|---|---|---|
| 2× (B ÷ 5, the normal size) | +0.64 % of B | −0.16 % |
| **3×** | **+0.97 % of B** | −0.24 % |
| 6× | +1.93 % of B | −0.47 % (close to the −0.5 % daily limit) |

## Decision

> "3× in the manual trades, goals fixed in BTC."

1. **Manual size:** each click is **3 × the C2 slice**: 3 × B ÷ 5 on a normal day, 3 × B ÷ 10 on a quiet day (on 24/12: 21,510 USD).
2. **Limits and goal not scaled:** the manual book keeps −0.5 % of B a day and −1.5 % of B a week, in BTC (B ÷ the index at 00:00 UTC), and a daily goal of +1 % of B.
3. **The C2 drawdown cap applies:** a slice is made smaller, or not placed, if all slices stopped would pass the day's or week's manual drawdown left.
4. **Still ≤ 5 slices open; testnet only.**
5. **The automatic bot is unchanged.**

## PM interpretations, approved with this merge

- **"3×" multiplies the C2 slice,** so quiet days stay half size: 21.5K on a quiet day, 43K on a normal day. Going by the owner's first words ("triple B"), the normal-day size triples too.
- **The daily goal is shown on the manual panel, not a lock.** C13 had no target lock, and the owner can keep trading after it.

## Options considered

- **Triple B:** no effect in % of B, since the limits triple with it.
- **2× (only lift the quiet-day half size):** about +0.64 % of B on 24/12, below the goal.
- **6× (triple B at full size):** a morning like 24/12's would nearly reach the daily limit, and the drawdown cap would cut the 5th slice of a 100-point stop.

## Why not the automatic bot (PM's recommendation, the owner's call)

The bot's replay over 07/10–19/12 is −7.4 bp a trade net, over 864 trades (`docs/research/averages-pullbacks.md`). Tripling a negative expectancy triples the losses and reaches the daily limit three times as fast. The PRD's bar to scale is the expectancy's lower bound > 0 after ≥ 100 trades (§7).

## A refused stop no longer halts entries until a restart (C7)

Before this decision, a stop the exchange refused halted every new entry, the owner's manual ones too, until a restart, even after the stop had been placed again (#276). The owner, in their words (translated from Portuguese):

> "Release the entries. Let's try to keep the bot as free as possible."

**Decision:** when the re-placed stop is resting on the exchange and the position matches the fills, the halt ends and entries resume. It applies to the bot and to the manual book. If the stop cannot be placed, the slice is closed at market (#276). A halt for any other reason (a position mismatch, a reconnect) is unchanged: it still needs a review and a restart.

## Review

After two weeks of manual trades (by 2027-01-07): P&L in % of B, the days the limit was reached, and the fee share.
