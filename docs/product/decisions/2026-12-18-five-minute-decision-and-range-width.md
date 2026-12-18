# The 5-minute decision's open cases, and the wall-range width by type of day

- Date: 2026-12-18
- Decided by: the owner, on PR #92 and in the session of 2026-12-18
- Epic: E4 playbook (the range width also touches E1 and E5 M2)

## Decision

1. **Neutral gamma follows the positive rules.** A close inside the put range → look to buy; inside the call range → look to sell.
2. **"Between the walls", not "between the ranges".** No new trade (5 slices) opens between the walls. That space is where an open trade travels to its exits. A pullback there may **re-enter slices already exited**, under the re-entry rules of 2026-12-17, but it is never a new complete trade.
3. **A close exactly on a range edge counts as inside.**
4. **Overlapping put and call ranges: do nothing.** Keep recording the volatility, so the rules that size the ranges can be checked against it.
5. **The wall-range width is set by the type of day** (UTC days), as ± a percentage of the wall's price. The fixed ±1.25 % was far too wide.

   | Day type | Half-width | 40,000 wall |
   |---|---|---|
   | Quiet: weekends and holidays | 0.10 % | 39,960 – 40,040 |
   | Normal | 0.25 % | 39,900 – 40,100 |
   | High volatility: Friday, the month's last business day, options expiry | 0.50 % | 39,800 – 40,200 |

   These are starting values. The volatility study (E5 M2) calibrates them: slow markets need tighter ranges (after Friday 16:00 New York time, through the weekend), unless a trend or an outside event (a war, a government announcement) raises volume and volatility. The bot then monitors and adjusts. Built in #99.

## Reason

The owner, on PR #92: "1: neutral, follow the positive rules. 2: … between walls … we don't trade to open brand new positions (5 slices) … in case we have a pullback and we have already realized profit (exit) on some slices, this is the place we can re-entry, but just re-entry not new complete Trade. 3: Yes. 4: Do nothing. But capture the volatility records … If the market is slow, our range should be also tight …"

And in the session: "option (a), but reduce it to 0.5%. This should come from a volatility study … 5% on a Friday, last business day of the month, with Options expiring … 0.5% … in normal days 0.25% is enough and on weekends and holidays is 0.1% … I just realized we made it to wide."
