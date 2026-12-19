# The day's and the week's P&L, targets and drawdowns are measured in BTC; USD is only a reference

- Date: 2026-12-19
- Decided by: the owner, in the session of 2026-12-19
- Epic: E3 constitution (tier 1): C1, C3, C4, C5, C8; PRD §4 metrics

## What happened

On 2026-12-19 at about 02:10 UTC:
- The BTC balance was unchanged since the 00:00 book: 0.49868 BTC.
- The USD balance had risen from 22,790 to 23,465 (+675 USD), because BTC rose from about 45.7K to 47.05K.
- The daily target in USD (+737.55) was almost reached with **no trade open and no BTC earned**.

Measured in USD, the limits track the BTC price, not the bot:
- a rally can reach the target;
- a fall can trigger the drawdown with the bot flat.

## Decision

1. **The goal is to accumulate BTC, so the books count in BTC.** The day's P&L is the equity in BTC (realized and open) minus the day's start in BTC, less transfers. The same holds for the week, from Monday's book.
2. **B is still sized in USD (C1, unchanged), then fixed in BTC at the book.** B_btc = B_usd ÷ the index at the 00:00 book. On 2026-12-19: 73,755 ÷ 45,700 ≈ 1.614 BTC.
3. **The four limits are in BTC, as % of B_btc:**

   | | % of B | BTC (2026-12-19) |
   |---|---|---|
   | Daily target | +1 % | +0.01614 |
   | Daily drawdown | −0.5 % | −0.00807 |
   | Weekly goal | +3 % | +0.0484 |
   | Weekly drawdown | −1.5 % | −0.0242 |

4. **The drawdown cap (C2) is computed in BTC.** A slice's loss at the stop is the inverse contract's: amount_usd × |1/entry − 1/stop| BTC, plus fees. This is exact for both sides.
5. **USD is shown only as a reference,** at the current index, next to every BTC figure.

## Reason

The owner, 2026-12-19: "Since the goal is to accumulate BTC, the daily and weekly targets have to consider the coin, not USD. USD is only a reference. Right now we have almost hit the target, and we don't even have a trade open."

This amends `2026-12-19-budget-from-margin-bands.md` (C3–C5 measured in USD).
