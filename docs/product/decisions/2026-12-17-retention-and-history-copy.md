# Retention ladder, and a copy of optionsBot's history

- Date: 2026-12-17
- Decided by: the owner, in the session of 2026-12-17
- Epic: E1 data platform

## Decision

**Retention.** The finer data is rolled up into a coarser candle before it is deleted:
- DOM and Times & Trades (raw millisecond book snapshots and aggressions): the last 5 days.
- 30-second candles: 90 days, then rolled up into 5-minute candles.
- 5-minute candles: kept until 6 months old, then rolled up into 15-minute candles.
- 15-minute candles: kept until 1 year old, then rolled up into 1-hour candles.
- 1-hour candles: kept until 2 years old.
- Anything older than 2 years is stale and deleted.

**optionsBot's history.** Its recorded option chains (hourly snapshots) may be copied into the Day Trade system's own store for rules research and backtests. It is a duplicate the system owns, never a shared file or a run-time read (this refines the independence decision of the same day).

## Open

The 1-minute walls are not covered by the ladder. **Recommendation:** roll them up like the candles, keeping the walls at each candle's close. The owner decides.

## Reason

The owner: "We should hold 30 seconds only for 90 days, and DOM/TT … only the last 5 days … After 90 days … 5 minutes … 6 months … 15 minutes … 1 year … hour for 2 years. Anything older than 2 years is stale and should be deleted." And: "You can get optionsBot data if it helps … but then you duplicate it, not shared them."
