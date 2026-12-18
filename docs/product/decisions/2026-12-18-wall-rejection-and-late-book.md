# A rejection at a wall range is a signal, and a late book when the bot misses 00:00 UTC

- Date: 2026-12-18
- Decided by: the owner, in the session of 2026-12-18, after the bot missed a sell at the call range
- Epics: E4 playbook (§1–§2), E3 constitution (C8)

## What happened

On 2026-12-18 the price entered the call range (45,272.5–45,727.5) at 14:46:30 UTC, made the day's high of 45,496.5 at 14:47 UTC, and left the range at 14:49 UTC. All of this happened inside one 5-minute candle (14:45–14:50 UTC), which closed at 45,136.5, below the range. The price then fell to 44,730 by 14:55 UTC.

The bot decided "nothing": the rule was a 5-minute **close** inside the range, and this close was outside. It also had no B that day: the books service started after 00:00 UTC, so no entry could have been sized anyway.

## Decision

1. **A rejection at a wall range counts (option 1).**
   - A 5-minute candle whose **high reached the call range** (high ≥ the range's bottom) and that **closed below the range** → **look to sell**.
   - Mirrored: a candle whose **low reached the put range** and that closed above it → **look to buy**.
   - The gamma rules are unchanged: in negative gamma there are still no buys at the put range. Neutral gamma follows the positive rules.
   - A close inside the range still counts, as before.
   - From the decision on, the entries (§3) work as for a close inside the range. "No chasing" is measured from the range: a 30-second close beyond the range on the far side ends the build.
   - The journal records which rule fired: a close inside the range, or a rejection.
   - **Option 2 is not adopted for now.** Option 2 means watching 30-second candles as soon as the price enters a range, before the 5-minute close. Touch statistics (#104) and the rejection results decide whether it comes later.
2. **A late book (C8).**
   - When the books service misses the 00:00 UTC window, it records the day's book at its first run that day. This happens after a restart, for example.
   - The balance comes from the reading at that moment, open P&L included. The DVOL band comes from the last daily close, as at 00:00. B is computed as at 00:00.
   - The book is marked **late**, with the time it was taken. The top bar shows it ("B · late, 11:53 BRT").
   - The day's P&L counts from the late book. What happened between 00:00 and the late book is not in that day's P&L. It is recorded as the gap in the journal.
   - A book taken on time is never replaced. The week starts from Monday's book, which may itself be late.

## Reason

The owner, 2026-12-18: "Go with option 1 and fix the late book too."

The price touched the wall range and was rejected within the same 5-minute candle. Rejections are the walls' purpose: dealers' hedging pushes the price back. A rule that only sees the close missed it. Without a book, a restart anywhere in the day stops the bot from trading until the next 00:00 UTC.

## Operations (same session, not a PRD change)

- **A deploy must not happen while the price is at a wall range.** `scripts/deploy.sh up` refuses to restart the stack in two cases:
  - the last price is inside or near a main wall range;
  - the bot has an open trade.

  An override exists for emergencies.
- **The coding benchmark (ADR 0005) runs only at night**, at low priority, and pauses under the same conditions. It overloaded the Mac and stalled the stack during the call-range touch.
