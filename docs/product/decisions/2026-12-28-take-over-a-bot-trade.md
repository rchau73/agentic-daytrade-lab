# Taking over a bot trade from the monitor

Date: 2026-12-28 · Decided by: the owner · Recorded by: PM · PRD v3.45 (E9, C13; tier 2: who manages a live trade)

## The owner's words

"If there is a trade open by the bot and I switch off the auto-trade, activating the manual trade, I should be able to move the stop, target as I wish. Even close the trade if I want, just like any manual trade I open." On the book: "keep it in the bot's book." And: "those take overs, when the bot strategy is changed, should be logged and studied by the AI ML, so this change has a meaning, something was wrong or could be better as per my point of view."

## Decision

1. **Take over, only with Auto off.** The open bot trade shows Take over; the confirmation states that the bot stops managing the trade. The takeover is journaled (time, price, the trade's orders, the market as the bot reads it).
2. **After the takeover, the bot no longer manages that trade:** no stop moves, no exits placed or moved, no new slice or re-entry.
3. **The owner manages it as a manual trade:** drag the stop and the targets, cancel a target, Flatten. The stop moves but is never removed (C7: every open position has its stop on the exchange). C9–C11 and the kill switch apply.
4. **Auto back on does not return the trade.** It stays the owner's until it closes; the bot takes no new entry meanwhile.
5. **It stays in the bot's book**, marked "taken over at HH:MM". Its P&L counts in the bot's book and in C3–C5. The manual limits (C13) don't apply to it, since it isn't a manual trade. The studies, the analyst and the shadows split "finished by the bot" from "taken over" and say which they use.
6. **Every takeover is studied:**
   - **The reason is asked:** at the takeover (a pick list plus free text) and, optionally, at each later change. All of it is journaled with the market.
   - **A shadow follows the bot's own path** from the takeover to its end, placing no order, so the journal holds both outcomes.
   - **The nightly analyst compares them** per takeover (P&L in B, the risk carried, the time). Over takeovers that share a reason and a setup, it proposes a hypothesis to test.
   - **A hypothesis becomes a rule only through a study and the owner's decision.**
7. **Nothing else changes.** Pausing Auto without a takeover lets the bot finish its trade as today.

## Options considered

- **Move the trade to the manual book at the takeover.** This was rejected by the owner. It would move the bot's trades out of its statistics silently.
- **Keep it in the bot's book, marked.** Chosen: the bot's record stays complete and honest, and the takeover is visible.
