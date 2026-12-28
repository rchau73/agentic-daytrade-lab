# Restarts and outages: the exchange is the truth

Date: 2026-12-28 · Decided by: the owner · Recorded by: PM · PRD v3.46 (E3 next to C7, E7; #393)

## The owner's words

"Having a trade open shouldn't be an issue to shutdown the application, deploy and restart. The software should be resilient, save its last state and resume when restarted. It could also use the position open and kept on the exchange side. Actually they are the source of truth. [...] We never know when the power goes down, or internet is not available, we should be able to resume without any issues."

On a position the journal does not know: "It should handle it as any other position as we work with the assumption the account is unique usage of the bot. meaning we lost track of it, but it is ours as nobody else is supposed to be using this account."

## Decision

1. **The exchange is the source of truth** for the position, the orders and the fills. At every start and every reconnect, the bot reads them, adopts them and journals the difference. The journal holds the context.
2. **The account is the bot's alone.** A position the journal does not name is the bot's, and the bot manages it as any other open trade:
   - its side and average entry come from the exchange;
   - its stop is kept if it rests on the exchange; otherwise one is placed at once by the playbook's stop rule (C7);
   - its exits are the live rules;
   - no new slice;
   - it is journaled "found on the exchange".

   This replaces the refusal to start (`StartupRefused`) for that case.
3. **Orders the journal does not name** are adopted when they fit the position, and cancelled otherwise. Each is journaled.
4. **Deploys may restart with a trade open** once #393's crash tests pass. They wait only while an order is in flight and while the price is at a wall.

## Options considered

- **Refuse to start (today).** Rejected: the position sits with no one watching it.
- **Protect it and hand it to the owner as a taken-over trade.** Proposed by the PM, rejected by the owner: the account is the bot's alone, so the position is the bot's.
- **Manage it as any bot trade.** Chosen.

## Note

A manual trade the owner opened from the monitor is journaled as manual, so it is not "unknown". An order placed directly on Deribit, outside the monitor, will now be adopted by the bot.
