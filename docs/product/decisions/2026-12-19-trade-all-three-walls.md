# Trade all three walls on each side, not only rank 1

- Date: 2026-12-19
- Decided by: the owner, in the session of 2026-12-19 (option A)
- Epic: E4 playbook §1; E5 (#145 wall magnet) measures it

## What happened

- The walls recorder ranks three walls on each side by gamma exposure (#104).
- The playbook traded only the **rank 1** range (`playbook.py`: "rank 1: the range the rule uses").
- On 2026-12-19 at 01:56 UTC the price sat at 47,020.5, inside **Call 2**'s range (47,000: 46,953–47,047, GEX 324M, 71 % of Call 1). The bot did nothing, because Call 1 was 47,500 (GEX 456M).
- On 2026-12-18 the rank of a strike changed from one minute to the next, so the traded range changed with it.

## Decision

1. **Every ranked wall (ranks 1–3 on each side) is a range the playbook trades**, with the same rules:
   - the decision (§2: defence, rejection, trend continuation);
   - the entries (§3, DCA);
   - the stops (§4);
   - the exits (§5).
2. **Which range is used:**
   - the one the 5-minute close is inside, or at whose edge it rejects;
   - if two ranges overlap, the one whose wall is nearer the close.
   - The walls row known at the close decides, as before.
3. **The trade keeps the range it was decided on,** even if the ranks change while it is open (already true: the range is journaled with the decision).
4. **Between ranges,** no new 5-slice trade (as before, §1). The exits' "next wall" (X5) is the next ranked wall on that side.
5. **The deploy guard and the monitor treat every ranked range alike:**
   - the guard is busy near any of them;
   - the charts draw them all with the same weight;
   - the label still names the rank and the gamma.

## Reason

The owner, 2026-12-19: "Why are there a Call 2 and a Call 1? Only Call 1 has the dashed lines. It seems Call 2 is not used for trading. Why?" The owner then chose option A: all three walls on each side.
