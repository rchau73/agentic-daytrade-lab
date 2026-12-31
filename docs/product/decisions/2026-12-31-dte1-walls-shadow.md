# The 1DTE walls in shadow: recorded live beside the 0DTE walls

Date: 2026-12-31 · Decided by: the owner · Recorded by: PM · PRD v3.50 (E1, E4 §2; tier 2, **shadow**: no rule changes)

## Context

The owner asked to compare the wall ranges and entries on the next day's expiry (1DTE) with today's 0DTE walls.

## Evidence

The study `docs/research/dte1-walls.md` (PR #439) replayed the playbook on the copied hourly chains (07/10–19/12):
- **The verdict: ITERATE, keep 0DTE.**
  - 1DTE − 0DTE, paired by day: −1.4 bp per trade in sample (−4.1, +1.1), +2.0 held out (−3.3, +7.7). Neither is distinguishable from zero.
  - 569 trades against 757: the 1DTE walls sit farther from the price, at about 1.7 % against 1.1 %, with 40 hours to expiry against 16.
  - After 08:00 UTC the 1DTE walls are mostly other walls: the same strike 27 % of the time, the same gamma regime 72 %.
- **The gap:** the copied history never holds the same day's expiry, so **before 08:00 UTC (21:00–05:00 BRT) the study cannot tell the two apart**. Only recording live can cover it.

The owner, 2026-12-31: "record the 1DTE walls live as a shadow."

## Decision

1. **Record:** every minute, beside the 0DTE walls, the **1DTE walls**: the expiry one day after the 0DTE one, computed the same way (the same chain fields, gamma, stable walls and wall ranges). This adds one public mainnet request a minute, for one currency. A missing chain is recorded as missing, never copied.
2. **A shadow, not a rule:** a shadow "1DTE walls" takes the 5-minute decision on the 1DTE wall ranges and simulates its own trade with today's entries, gate, stops, exits and budget. It places **no order**, and its journal lines are `shadow` lines (`setup` "1DTE walls"), never counted in the books.
3. **The monitor** may show the 1DTE wall ranges as a layer, off by default, labelled 1DTE.
4. **The review:** after **40 shadow trades or 4 weeks**, whichever comes first, the PM reports shadow against live:
   - net per trade and weekly B, paired by day, with intervals;
   - the same split as the study: **before 08:00 UTC** (the hours the history could not test), 08:00–24:00, and all;
   - how often the walls match.

   Promotion to a rule is the owner's decision.

## What doesn't change

The live walls stay 0DTE, as do the live entries, exits and stops, and the constitution.
