# One pullback rule at the averages (U1): RSI 50–60 at EMA 9, a 25 bp minimum stop, no time stop

Date: 2026-12-27 · Decided by: the owner · Recorded by: PM · PRD v3.38 (E4 §3 and §7; tier 2)

## Context

The owner sees the pullback slices and the re-entries as one thing:

> "Difference between pullback and re-entry? To me it is the same thing."

In the bot they had different mechanics, and the replay showed that this, not the RSI, decided their results. Replay 07/10–19/12, net of fees, with the v3.35–3.36 rules:

| Kind (EMA 9 RSI 50–60 / 40–50) | n | net bp a slice | wins |
|---|---|---|---|
| Pullback slices (stop ≥ 25 bp, no time stop) | 29 | +3.3 | 62 % |
| Re-entries today (1-tick stop, 30 s time stop) | 125 | −8.6 | 6 % |
| **Re-entries under U1** (stop ≥ 25 bp, no time stop) | 121 | **−4.4** (−12.2, +3.4) | **39 %** |
| Re-entries, the 25 bp stop only | 126 | −5.9 | 24 % |
| Re-entries, no time stop only | 124 | −8.7 | 7 % |

- **No RSI band rescued the re-entries** under today's mechanics. Wins were 3–9 % for every band from 45–55 up to ≥ 65.
- **U1's total per trade is unchanged:** −5.4 bp (−5.8 out of sample), against −5.5 (−5.8).

On the RSI, the owner said:

> "So the current rule is right; only the RSI bands may be different."

The owner chose the band after seeing the table.

> "You may go ahead with the unified rule U1."

## Decision

1. **The EMA 9 RSI for re-entries and pullback slices:** **50–60 for a long, 40–50 for a short**, the mirror. It replaces ≥ 65 / ≤ 35. SMA 20 stays at 40–60. VWAP has no RSI filter.
2. **The re-entered slice's stop:** the farther of the current 30-second stop and **25 bp from the entry trigger**.
3. **No 30-second time stop** on re-entries.
4. **Unchanged:**
   - the alignment: price, EMA 9 and SMA 20 in order, with the gap and no crossings;
   - the flow gate in our favour;
   - the owner's 30-second entry;
   - no re-entry after or beyond X5;
   - the VWAP hour;
   - C2–C5, and half size on quiet days;
   - the pullback slices' own rule.

## Known limit

The owner does not like an absolute 25 bp:

> "At market opens the volatility rises and it may no longer be enough."

Study #313 tests a minimum scaled to volatility (ATR) and is expected to replace it.

The touch inside the forming candle (v3.37, PR #312) is held until it is replayed together with U1.
