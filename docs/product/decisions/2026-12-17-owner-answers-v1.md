# 2026-12-17 · The owner's answers to PRD v1

Decided by: the product owner, in session (2026-12-17).

| Topic | Decision | Epic |
|---|---|---|
| Assets | Any Deribit asset (the strategy needs options expiring that day) | E1 |
| Day boundary | 00:00 UTC; flat before it | E3 |
| Timeframes | Strategy decisions on 5 minutes; entries on 30 seconds, always with a flow confirmation | E4 |
| Strategy | Trade inside today's 0DTE put/call walls; wall to wall in positive gamma; conservative on buys in negative gamma | E4 |
| Exits | Five levels on 5 minutes (EMA 9 / SMA 20 with RSI, VWAP, swing, next wall) and five exit steps, the last a runner with a trailing stop | E4 |
| Metrics | Win rate is not a goal: more stops than wins is expected; payoff and expectancy decide | §7 |
| Margin | optionsBot's policy: 20 % normally, up to 50 % with high DVOL; balance 1,000 USD | E3 |
| Macro releases | Close positions before a high-impact release | E3 |
| Repository | A new repository: `agentic-daytrade-lab` | — |
| Superseded | PRD v1 in `agentic-options-lab` (branch `pm/prd-v1`, never merged) | — |

Open: Q2, Q3, Q5–Q10 in the PRD §11.
