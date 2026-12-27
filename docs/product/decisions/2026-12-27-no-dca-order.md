# The DCA order is removed: slices add on either side of the previous fill

Date: 2026-12-27 · Decided by: the owner · Recorded by: PM · PRD v3.40 (E4 §3; tier 2)

## Context

The owner:

> "I still see most of the trades with a single slice. We need to make them get 5 slices the majority of the times. Even though this adds losses, it also adds wins."

> "I want to remove DCA from the rules today, despite the report study outcome. I need to see 5 slices running."

The live journal for 24–27/12 (PM tally):
- **Slices filled per trade:** 1 slice in 27 of 46 trades, all 5 in only 1.
- **The main blocker was the DCA order:** 210 times, the next slice was refused because the price was not better than the previous fill.
- **The DCA order selects losers:** a trade that goes our way stays at 1 slice, and one that goes against fills all 5. Trade 5994544 filled 5 slices in 3 minutes into its stop.

Study #327 was still running when this was decided. Its result is recorded when it lands, and the owner may revisit.

## Decision

1. **Remove the DCA order:** E2–E5 no longer need a price better than the previous fill. Every 30-second close with the flow gate go places or moves the next slice's stop entry, on either side of the previous fill.
2. **Unchanged:**
   - at most 5 slices (C2);
   - the range and its edge;
   - no slice at or beyond the trade's stop;
   - the flow gate;
   - the owner's 30-second entry;
   - half size on quiet days;
   - the loss limits C3–C5.
3. **Kept as an option** (`EntrySettings.dca_order`, default off), for the comparison replays.

It replaces the "E2 to E5 always fill below the previous fill" part of `2026-12-18-dca-entries-and-swing-stop.md`.
