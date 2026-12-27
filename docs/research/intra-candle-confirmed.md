# The touch inside the forming candle, confirmed by a 30 s close (#319)

Research only. The live bot is unchanged: the touch stays off (`ReentrySettings.intra_candle = False`, PRD v3.39, `decisions/2026-12-27-intra-candle-touch-off.md`). Turning on any variant is the owner's tier-2 call.

**Verdict: keep the touch off.** The confirmation does what it was meant to do: it halves the repaints (55 % → 26-28 %) and lifts the slices armed inside the candle from −8 bp to −2 to −5 bp. But it still does not beat the closed 5-minute candle (U1 at the close). The total is −6.0 / −6.2 bp a trade against −5.4. Out of sample it is −6.3 / −7.1 against −5.8. Re-entries come out no better (−4.5 / −5.5 bp against −4.4). Pullback slices come out worse (−2.2 / −2.3 bp against +3.3). The stricter `close_beyond_touch` is worse than `close_back` on every line. The confidence intervals of the slices overlap widely, so none of these gaps is significant. Still, nothing here argues for more armings than the close gives.

## The question

The owner: "Teste o toque com o candle de 30 s fechando a favor" (test the touch with the 30 s candle closing in favour). Unconfirmed, the touch (v3.37, #311/#312) ran re-entries from 121 to 348 at −8.3 bp, and 55 % of the touches repainted (the 5-minute candle closed back across the average).

## The variants (`ReplayConfig.intra_confirm`, `--intra-confirm`)

- `none`: the touch arms at once (v3.37, `--intra-candle`).
- `close_back`: after a touch, the arming waits for a **later** 30 s close inside the same 5-minute candle on the trade's side of the touched average. The average is its forming value at that close: above it for a long, below it for a short (`intra_candle.confirmed`, a pure helper).
- `close_beyond_touch`: the same, and the close is also beyond the touch bar's close in the trade's favour.

Once confirmed, the arming is the unconfirmed one. The rooms and the flow gate are read at the confirming close. The 30 s entry runs from that bar. The arming lapses at the 5-minute close, with U1's stop (25 bp floor) and no time stop. An unconfirmed touch lapses at the 5-minute close. There is no look-ahead: the touch comes from an earlier bar, the confirmation from a bar's close, and the entry from that close on. The last 30 s bar of the 5-minute candle never arms (as before), so it cannot confirm either. The RSI and the closed-candle tests are the touch's own (read at the touch, as in v3.37).

## Results

`playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live` (U1 defaults; net of fees; per trade; CI 95 %). Out of sample is 11-26 on.

| | 1. U1 at the close | 2. touch, unconfirmed | 3. `close_back` | 4. `close_beyond_touch` |
|---|---|---|---|---|
| Trades | 874 | 832 | 854 | 844 |
| Total per trade | −5.4 (−7.8, −3.0), 42 % | −5.7 (−8.1, −3.2), 41 % | −6.0 (−8.4, −3.6), 41 % | −6.2 (−8.6, −3.9), 40 % |
| Out of sample | −5.8 (−11.0, −0.6), n 282 | −5.1 (−10.4, +0.2), n 265 | −6.3 (−11.4, −1.2), n 277 | −7.1 (−12.3, −2.0), n 265 |
| Re-entries | 121, −4.4 (−12.2, +3.4), 39 % | 348, −8.3 (−13.3, −3.4), 32 % | 263, −4.5 (−10.5, +1.5), 37 % | 256, −5.5 (−11.7, +0.7), 35 % |
| … out of sample | 32, +12.4 (−6.9, +31.7), 47 % | 111, +2.1 (−9.9, +14.2), 33 % | 77, +9.9 (−6.3, +26.1), 36 % | 77, +7.1 (−9.5, +23.6), 34 % |
| Pullback slices | 29, +3.3 (−11.8, +18.4), 62 % | 68, −7.9 (−15.9, +0.1), 47 % | 56, −2.2 (−13.3, +8.8), 46 % | 53, −2.3 (−14.0, +9.3), 47 % |
| … out of sample | 11, +5.2 (−11.5, +22.0), 73 % | 25, −9.6 (−19.2, +0.1), 48 % | 23, +4.1 (−13.7, +21.9), 52 % | 21, +4.8 (−14.7, +24.2), 57 % |
| Touches waiting | – | – | 416 | 428 |
| Armed inside the candle (re-entry / pullback) | – | 275 / 52 | 176 / 32 | 165 / 30 |
| Filled (re-entry / pullback) | – | 252 / 45 | 162 / 30 | 151 / 28 |
| Repainted | – | 180 (55 %), 159 after the fill | 55 (26 %), 48 after the fill | 54 (28 %), 46 after the fill |

Slices are in net bp of their notional, with wins. The re-entry and pullback rows count every slice of that kind, the ones armed at the close included.

Other tallies: unconfirmed, a touch with the gate no-go 465. With `close_back`, a confirming close with the gate no-go 194, touches lapsed unconfirmed 195. With `close_beyond_touch`, 150 and 221.

## Reading

- **The repaint was the problem the confirmation fixes.** Half the touches never confirm (195 of 416 lapse). The ones that do repaint half as often.
- **The slices it adds are still worse than the close's.** Variant 3 has 142 more re-entries than U1 and the same −4.5 bp a slice. It has 27 more pullback slices, and these drag the kind from +3.3 to −2.2 bp. The extra slices dilute the trade: −6.0 against −5.4 bp a trade.
- **The stricter close does not help.** `close_beyond_touch` arms 13 fewer, and its total, out-of-sample and re-entry figures are all worse than `close_back`.
- **Out of sample** the slices look better for both confirmed variants (re-entries +9.9 / +7.1, pullback slices +4.1 / +4.8). This is still below U1's +12.4 / +5.2, on 21-77 slices with CIs ±15-25 bp, and the trade total is worse.

The trade counts differ (832-854 against 874) because the replay is path-dependent. The extra slices change when trades end and how the day's budget is used, which changes the later trades. The entry rules themselves are the same.

## Reproduce

```sh
nice -n 19 adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live
nice -n 19 adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live --intra-candle
nice -n 19 adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live --intra-confirm close_back
nice -n 19 adl-research playbook-replay --single --first 2026-10-07 --last 2026-12-19 --pullback-live --intra-confirm close_beyond_touch
```

`--intra-confirm` implies `--intra-candle`. Each run took about 80 s, run one at a time after `scripts/deploy.sh guard` reported quiet.
