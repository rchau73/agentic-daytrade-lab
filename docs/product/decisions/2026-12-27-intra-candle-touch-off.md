# The touch inside the forming candle stays off

Date: 2026-12-27 · Decided by: the owner · Recorded by: PM · PRD v3.39 (E4 §7; tier 2)

## Context

The 2026-12-27 decision put the touch inside the forming candle live after its replay (#311, built in #312). The replay with U1 (PRD v3.38) came out against it. Replay 07/10–19/12, net of fees:

| | U1, at the 5-minute close | U1 + touch inside the candle |
|---|---|---|
| Total per trade | −5.4 bp | −5.7 bp |
| Out of sample | −5.8 bp | −5.1 bp |
| Re-entries | 121, −4.4 bp, 39 % wins | 348, −8.3 bp, 32 % |
| Pullback slices | 29, +3.3 bp, 62 % | 68, −7.9 bp, 47 % |
| Touches that repainted | – | 55 % |

> "Sim, suba a U1 com o toque desligado." (Yes, ship U1 with the touch off.)

## Decision

1. The touch inside the forming candle is **off** (`ReentrySettings.intra_candle = False`).
2. Only the closed 5-minute candle arms re-entries and pullback slices.
3. The code stays in place for a later test, for example accepting the touch only if the 30-second candle closes back on the trade's side.

It replaces "live after its replay" in `2026-12-27-touch-inside-the-forming-candle.md`.
