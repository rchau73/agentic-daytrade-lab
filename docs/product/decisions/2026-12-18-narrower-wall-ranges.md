# Narrower wall ranges, adjustable at runtime while they are tested

- Date: 2026-12-18
- Decided by: the owner, in the session of 2026-12-18
- Epic: E4 playbook §1 (replaces the widths of the morning's decision `2026-12-18-five-minute-decision-and-range-width.md`); E5 M2 calibrates them

## Decision

1. **New half-widths, as an experiment:**

   | Day type | Before | Now | 45,500 wall |
   |---|---|---|---|
   | Quiet: weekends and holidays | 0.10 % | **0.10 %** | 45,454.5 – 45,545.5 |
   | Normal | 0.25 % | **0.20 %** | 45,409 – 45,591 |
   | High volatility: Friday, the month's last business day, options expiry | 0.50 % | **0.30 %** | 45,363.5 – 45,636.5 |

2. **They can be changed at runtime while they are tested, without a deploy.**
   - The walls recorder rereads them every minute.
   - The owner changes them with one command.
   - Each wall row records the half-width it used, so the history shows which width applied when.
3. **Everything follows the range:**
   - the entry edge (one half-width beyond the border, 2026-12-18);
   - the initial stop (the range's far border);
   - the deploy guard.

## Reason

The owner, 2026-12-18, after reviewing Friday's ranges (about 455 USD wide):
- "The wall ranges are too wide."
- "Let's experiment: quiet 0.1 %, normal 0.2 %, high 0.3 %."
- "Could this be a parameter while we test, so it doesn't depend on a deploy?"
