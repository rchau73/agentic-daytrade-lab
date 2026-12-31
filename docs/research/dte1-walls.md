# The walls from the 1DTE chain instead of 0DTE (the owner, 2026-12-31)

Research only, no rule change (tier: none). Which expiry the walls come from is the core of the playbook (PRD E4), so a change would be the owner's decision.

## Verdict for the owner

**Keep the 0DTE walls. 1DTE is no better: ITERATE, not a challenger.** Both versions lose about the same after fees. 1DTE takes a quarter fewer trades because its walls sit farther from the price, and its result per trade is worse in sample and better out of sample, with both intervals including zero.

DTE1 − BASE, paired by day, 95 % by-day bootstrap (backtest, replay on rebuilt walls, 2026-10-07 → 2026-12-19, held out from 2026-11-26):

| | Δ bp per trade | Δ weekly B | trades, 0DTE → 1DTE |
|---|---|---|---|
| in sample | −1.4 (−4.1, +1.1) | +0.002 (−0.011, +0.015) | 504 → 376 |
| out of sample | +2.0 (−3.3, +7.7) | +0.017 (−0.008, +0.041) | 253 → 193 |

Net bp per trade: 0DTE −8.1, 1DTE −8.4 over all days. Before fees both are about zero (+0.9 and +0.6 bp), so the expiry does not create an edge either.

**What changes with 1DTE (08:00–24:00 UTC):**
- **The walls are different walls.** At the same hourly snapshot, the top call wall and the top put wall are the same strike only 27 % of the time, and the gamma regime agrees 72 % of the time.
- **They sit farther from the price:** median 1.76 % for the call wall and 1.71 % for the put wall, against 1.12 % and 1.04 % with 0DTE. The 1DTE chain has 40 hours to expiry instead of 16, so its gamma is flatter and the open interest further out counts for more.
- **Fewer decisions and fewer trades** (4,120 decisions against 5,979; 569 trades against 757), since the price reaches the farther ranges less often.
- **The direction is a little better and the results are not.** The hit rate at today's width is 52 % against 49 % over all days, and 49 % against 46 % out of sample, with overlapping intervals. The first exit, the break-even stops and the full-risk stops barely move. Net per trade it is −1.4 bp worse in sample and +2.0 bp better out of sample.
- **By session** (thin cells), out of sample the 1DTE trades did better in Europe 08–13 (+0.4 against −5.6 bp, 31 and 34 trades) and in the US 13–21 (−3.5 against −7.5 bp). In sample the US session was worse with 1DTE (−10.8 against −9.0), and late US much worse (−10.3 against −1.9). No session is better in both halves.

**What would make this wrong:**
- **Before 08:00 UTC the comparison is blind.** The copied hourly chains never hold the expiry of their own day, so before 08:00 UTC the replay's 0DTE walls already come from the next day's expiry, which is what the live bot calls 1DTE. Both runs are identical there (the walls table: 100 % the same), and the study measures 08:00–24:00 UTC only. The live bot, before 08:00, trades the walls of an expiry only hours away, which this history cannot replay.
- **One short period in one regime:** 74 days of a 2026 bear market, 24 of them held out.
- **Today's playbook loses money in this replay** (−8 bp per trade). The expiry might matter more once the direction and entry problems are fixed. Rerun this then.
- **The replay is a model:** walls rebuilt from hourly chains and repriced at each 5-minute close, modelled fills, no flow gate on Binance spot days.
- **No live check.** The live recorder stores only the 0DTE walls, so there is nothing to relabel.

**A possible next step, if the owner wants one:** record the 1DTE walls live next to the 0DTE ones (a shadow, never traded) for a few weeks. That would cover the hours before 08:00 UTC that this history cannot, and test the Europe/US difference on new days.

## Method (pre-registered)

The two runs, the metrics, the paired by-day bootstrap and the decision rule are in the docstring of `src/agentic_daytrade_lab/research/dte1_walls.py`. They were committed in d579bc8, before any replay was run.

- `BASE`: today's walls from the nearest expiry, the range-width study's BASE run (757 trades), read from its cache.
- `DTE1`: the same full replay (the live rules `first_exit_target.LIVE`, today's widths, the walls repriced at each 5-minute close) with every chain snapshot cut to the live bot's 0DTE expiry + 1 day. Gamma uses the real time to that expiry.

```sh
adl-research --root research-data dte1-walls                 # the 1DTE replay (BASE from range-width's cache), then the report
adl-research --root research-data dte1-walls --report-only   # the report from the cache
```

The DTE1 replay took 68 s under `nice -n 19`, with the guard quiet and the 5-minute load at 6.5.

<!-- dte1-walls:2026-10-07:2026-12-19:start -->
### 2026-10-07 → 2026-12-19: 1DTE against 0DTE walls (held out from 2026-11-26)

**Verdict: ITERATE: better, but the interval includes 0.**

DTE1 - BASE, paired by day (95 % by-day bootstrap):

| sample | Δ bp per trade | Δ weekly B | DTE1 trades |
|---|---|---|---:|
| in sample | -1.4  (-4.1, +1.1) | 0.002  (-0.011, +0.015) | 376 |
| out of sample | 2.0  (-3.3, +7.7) | 0.017  (-0.008, +0.041) | 193 |

**In sample:**

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| BASE | 504 | 4533 | 51% (48%-54%) n 1962 | 51% (48%-54%) | 73% / 20% | 47% | 32% | 48% | -7.8 (-10.0, -5.2) | +1.2 | -0.028 (-0.043, -0.012) | 0.21 | +9.0 |
| DTE1 | 376 | 3075 | 54% (50%-58%) n 1258 | 54% (50%-58%) | 74% / 18% | 44% | 31% | 49% | -9.2 (-11.9, -6.1) | -0.1 | -0.026 (-0.040, -0.012) | 0.19 | +9.1 |

**Out of sample:**

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| BASE | 253 | 1446 | 46% (41%-51%) n 1216 | 46% (41%-51%) | 77% / 22% | 46% | 30% | 53% | -8.6 (-12.4, -3.9) | +0.1 | -0.027 (-0.055, +0.004) | 0.09 | +8.8 |
| DTE1 | 193 | 1045 | 49% (43%-56%) n 848 | 49% (43%-56%) | 75% / 24% | 47% | 35% | 50% | -6.7 (-13.4, +0.4) | +2.1 | -0.010 (-0.038, +0.016) | 0.06 | +8.8 |

**All days:**

| variant | trades | decisions | hit, today's width (by day) | hit, own width | reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | bp before fees | weekly B (by day) | max DD B | fees bp |
|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|
| BASE | 757 | 5979 | 49% (46%-52%) n 3178 | 49% (46%-52%) | 74% / 21% | 47% | 31% | 49% | -8.1 (-10.3, -5.9) | +0.9 | -0.028 (-0.042, -0.014) | 0.30 | +8.9 |
| DTE1 | 569 | 4120 | 52% (48%-56%) n 2106 | 52% (48%-56%) | 74% / 19% | 45% | 32% | 49% | -8.4 (-11.2, -5.2) | +0.6 | -0.021 (-0.034, -0.009) | 0.25 | +9.0 |

**The walls**, at the hourly snapshots both chains have, each read at its own price:

| hours (UTC) | snapshots | same top call wall | same top put wall | same regime | median gap, call walls | median gap, put walls | call wall from price 0DTE / 1DTE | put wall from price 0DTE / 1DTE | hours to expiry 0DTE / 1DTE |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| before 08:00 UTC | 522 | 100 % | 100 % | 100 % | 0.00 % | 0.00 % | 1.63 / 1.63 % | 1.33 / 1.33 % | 29 / 29 |
| 08:00-24:00 UTC | 1040 | 27 % | 27 % | 72 % | 1.05 % | 1.20 % | 1.12 / 1.76 % | 1.04 / 1.71 % | 16 / 40 |
| all | 1562 | 52 % | 52 % | 81 % | 0.00 % | 0.00 % | 1.29 / 1.69 % | 1.11 / 1.57 % | 20 / 36 |

**Splits, In sample:**

*Session (UTC)*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | DTE1 |
|---|---|---|
| Asia 00-08 | 113 / -8.9 / 51% | 123 / -8.9 / 50% |
| Europe 08-13 | 97 / -9.8 / 48% | 59 / -5.3 / 59% |
| US 13-21 | 200 / -9.0 / 53% | 148 / -10.8 / 55% |
| late US 21-24 | 94 / -1.9 / 50% | 46 / -10.3 / 62% |

*Gamma regime*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | DTE1 |
|---|---|---|
| negative | 234 / -6.9 / 56% | 159 / -7.8 / 58% |
| positive | 270 / -8.6 / 47% | 217 / -10.3 / 50% |

**Splits, Out of sample:**

*Session (UTC)*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | DTE1 |
|---|---|---|
| Asia 00-08 | 70 / -14.5 / 39% | 68 / -14.9 / 41% |
| Europe 08-13 | 34 / -5.6 / 43% | 31 / +0.4 / 50% |
| US 13-21 | 107 / -7.5 / 49% | 67 / -3.5 / 54% |
| late US 21-24 | 42 / -4.2 / 55% | 27 / -1.9 / 56% thin |

*Gamma regime*, n / bp per trade net / hit at today's width (thin: n < 30):

| group | BASE | DTE1 |
|---|---|---|
| negative | 111 / -6.2 / 48% | 47 / -6.5 / 58% |
| positive | 142 / -10.6 / 45% | 146 / -6.7 / 46% |

Backtest: a replay on walls rebuilt from the copied hourly chains, repriced at each 5-minute close, net of fees (taker entries, maker exits, the entries' 20-tick slip). Before 08:00 UTC both runs read the same chain (no same-day expiry in the copied data).
<!-- dte1-walls:2026-10-07:2026-12-19:end -->
