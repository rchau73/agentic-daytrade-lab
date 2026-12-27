# Pullback slices live, validated by the RSI table and the flow

Date: 2026-12-27 (decided late on 2026-12-26 BRT) · Decided by: the owner · Recorded by: PM · PRD v3.36 (E4 §3; tier 2)

## Context

The re-entries at the averages have been live since 26/12 15:04 BRT. On their first night, all 14 candidates were blocked by their filters:
- 8 by the RSI at EMA 9;
- 3 by the strong-trend test;
- the rest by the VWAP's first UTC hour.

The pullback slices (20/12) add a slice at an EMA 9 touch while a trade is still building. They have run in shadow mode only.

The owner, in their words (translated from Portuguese):

> "I'd like to add the re-entries at the averages now. We know they work and add risk, but I accept it. I want to see the result."

The owner was offered four changes and chose **only "pullback slices live"**. The RSI table and the strong-trend test of the re-entries stay as they are.

> "Remember it must be validated by the RSI rule and by the flow in our favour."

## Decision

1. **Pullback slices go live on testnet** (E4 §3), with the 20/12 rule unchanged, **plus the RSI table**: the EMA 9 touch needs RSI ≥ 65 for a long and ≤ 35 for a short, the same table as the re-entries (§7, decided 2026-12-23).
2. **The flow gate must be go, in the trade's favour,** as today.
3. **Unchanged:**
   - its own stop, one tick beyond the touch candle, ≥ 25 bp;
   - the lateral-market test;
   - C2 (at most 5 slices), C3–C5;
   - half size on quiet days;
   - re-entries and their filters.

## Evidence and risk, accepted by the owner

- **Replay** (`docs/research/slice-building.md`, #307): pullback slices add 0.18 slices a trade at −0.7 bp a trade (−9.1 vs −8.4 out of sample). The RSI table was not part of that replay.
- **Re-entries on their own slice:** −12.2 bp, with 2 % wins.
- **The owner accepts the risk in order to see the live result.** The two-week review (§7, 2026-12-26) also covers these slices: if live does worse than without them, the PM proposes turning them off.
