# One asset per bot

- Date: 2026-12-17
- Decided by: the owner, in the session of 2026-12-17
- Epics: all (E1 data, E4 playbook, E9 monitor, E3 budget); stories #11, #20, #27, #29, #35

## Decision

The bot handles a **single asset at a time**: it is set to one asset (BTC, for example, or ETH) and every task works on that asset only.
- E1: candles, flow and the 0DTE walls are built for the bot's asset; #11 extracts the walls of that asset's 0DTE chain, not of every asset.
- E4 and E3: orders, the day budget B and the limits belong to that asset's bot.
- E9: the monitor shows the bot's asset.
- Deploy (#35): one bot = one asset; a second asset is a second bot with its own setting, account and budget.
- Cross-asset data (VIX, DXY, yields, ETF flows) stays as **inputs** to the models: read, never traded.

## Options considered

| Option | Why not chosen |
|---|---|
| One bot trading several assets | The owner's call: one asset at a time, so data, risk and attention stay on one market |
| Scanning every asset with a 0DTE chain and picking one each day | Not asked for; a later study if the owner wants it |

## Reason

The owner's words: "The bot should be handling a single asset … It should handle a single asset at once for trading."
