# 00:00 UTC closes the books, not the positions

- **Date:** 2026-12-17
- **Decided by:** the product owner, in the session that built #13 (PR #15)
- **Epic:** E3 (constitution, rule C8)
- **Replaces:** "Day boundary: 00:00 UTC; flat before it" in `2026-12-17-owner-answers-v1.md`

## Decision
Crypto trades 24/7, so 00:00 UTC is an accounting boundary, not an exit.
At 00:00 UTC the bot records the day (metrics), resets the day's P&L and limits (C3, C4) and recomputes B from the margin balance, open P&L included.
An open trade carries over with its exchange stops; its P&L from 00:00 counts in the new day.
Monday 00:00 UTC does the same for the week (C5).
The 23:30 entry cut-off and the 23:55 close-all are removed.

## Options
| Option | For | Against |
|---|---|---|
| Flat before 00:00 (was C8) | Clean daily metrics | Closes good trades for a date, not a market reason; pays fees and spread twice for nothing |
| **Books close, positions carry (chosen)** | Exits stay market-driven; the 24/7 market as it is | A carried trade's P&L is split across two days |

## Reason
The owner: "this is a 24x7 market, so the closing day at 0:00 UTC is for metrics and reset margin, accounts, etc… but it should not be a trigger to close down positions."
Marking open positions to market at 00:00 keeps the daily limits honest: the new day starts from the balance as it is.
