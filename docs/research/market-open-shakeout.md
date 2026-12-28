# Shake-outs around the Tokyo, Europe and US opens (E5, tier 2 evidence)

Research only (#374). The bot is unchanged. The replay's new option (`ReplayConfig.open_blackout_minutes`) is off by default, and the bot never reads it. An entry blackout, or a stop or size change around the opens, is the owner's tier-2 decision (a PRD decision the owner merges). Until then nothing in `trading/` changes.

**Status: a template.** The full run has not been made yet. The results block at the end is written by `adl-research market-open`, with its JSON beside this file (`market-open-shakeout.json`). Fill in the summary and the verdict from it.

## The question

The owner, 2026-12-28: "every US market has a shake out moment on the first 5–10 minutes. Be careful on the stops. Best practice: do not open trades close to a market start due to shake out. This happens on USA open market, Japan, Europe. Also usually 10 minutes before the market opens, bots start and might create traps to catch liquidity."

**Claim:** in [open − 10 min, open + 10 min), BTC-PERPETUAL's 30 s candles show three things more often than the same clock minutes on days the exchange is closed:
- a larger range;
- more wicks against the prior move;
- more stop-and-return events at the playbook's stop distance.

**Decision it feeds:** a tier-2 playbook rule. That is either an entry blackout around the opens or a stop or size change there. The window's minutes come from the data, not from the rule of thumb.

## The opens

Each open is read in its exchange's local time (`zoneinfo`), so daylight time moves it by itself (`research/market_hours.py`, `EXCHANGES`):

| exchange | local open | UTC, winter / summer | BRT, winter / summer |
|---|---|---|---|
| Tokyo (TSE) | 09:00 Asia/Tokyo | 00:00 (no daylight time) | 21:00 the day before |
| Europe (LSE; Frankfurt's 09:00 Europe/Berlin is the same instant) | 08:00 Europe/London | 08:00 / 07:00 | 05:00 / 04:00 |
| US (NYSE) | 09:30 America/New_York | 14:30 / 13:30 | 11:30 / 10:30 |

Brazil has no daylight time. London's summer time ended on 25 Oct 2026 and New York's on 1 Nov 2026. In the week between them, the Europe open is at 08:00 UTC and the US open is still at 13:30 UTC.

**Trading days.** An exchange trades on a weekday that is not in its holiday table:
- NYSE: `config.NYSE_HOLIDAYS`;
- TSE: `market_hours.JPX_HOLIDAYS` (Japan's national holidays and the 31 Dec – 3 Jan close);
- LSE: `market_hours.LSE_HOLIDAYS` (England's bank holidays).

The tables cover 2026 to January 2027. Extend them before a run reads later days. 24 and 31 December are half days in London. The market opens at 08:00 on them, so they count as open days.

## The method

**An event** is one exchange's open minute A on one local date. Minute m (m = −30 … +29) is the minute [A + m, A + m + 1). Each minute has two 30 s bars. Everything is read from the 30 s bars.

The measures, a minute each:

| measure | definition |
|---|---|
| range (ATR) | the minute's high − low over the event's ATR. The ATR is the mean 1-minute true range of the 120 minutes [A − 150, A − 30), with at least 100 complete minutes. It is known before the window opens. |
| wick against the trend (ATR) | the trend is the sign of the minute's first price (the previous minute's close) minus the close 30 minutes earlier. The wick against it is the lower wick in an up trend (min(open, close) − low) and the upper wick in a down trend. |
| stop-and-return | a long and a short are entered at the minute's open, each with a stop at the playbook's **median entry stop distance**. An event is a stop hit, then the price back to the entry in a later 30 s bar, all within 15 minutes. Reported for either side, for the prior trend's side, and as the stop-hit rate alone. |
| flow reversal | the perpetual's bars only (they carry the aggressor side). The minute's net aggression (buy − sell) has the opposite sign to the 5 minutes before it. |

**The stop distance** is the median of the base replay's trades: from the first entry's price to the trade's stop, in bp. It is read from the backtest of the live rules over 07/10–19/12, not guessed. `--stop-bp` overrides it. The 1,172 trades cached by `first-exit-target`'s BASE run give 30.3 bp. The full run recomputes it from its own BASE run.

**No look-ahead.** The ATR, the trend and the flow's prior come from closed bars before the minute. Only the outcomes (the range, the wick, the 15 minutes after an entry) look forward.

**Missing data is missing.** A 30 s bar with no volume is a flat filler from an outage (#294). It is dropped, never read as a quiet bar. The perpetual's store held 4,937 of them over 21/09–19/12; Binance spot's held none.
- A minute without both of its bars has no value.
- A stop-and-return without all 30 of its bars has no value.
- An event without its ATR is dropped, and the report counts the dropped events.

**The controls:**
- **Closed days.** The same local clock minute on the local dates the exchange is closed: weekends and its holidays. The report counts the weekday holidays apart (Thanksgiving, Japan's and England's holidays), because they are the cleanest control: a crypto weekday with the exchange shut.
- **Random minutes.** 3 a UTC day, seeded (374), each at least 90 minutes from every open's clock minute.
- **What the controls cancel.** Both controls see the daily events that do not depend on an exchange: the 00:00 UTC candle and funding (the Tokyo open's instant) and Deribit's 08:00 UTC expiry (the Europe open's instant in winter). Only the open itself differs. In British summer time the Europe open (07:00 UTC) is an hour before the expiry, so the daylight-time split separates the two.

**Intervals and sample sizes.** The event (one day) is the unit. Each event's measure is its mean over the window's minutes. Each mean's 95 % interval, and each open − control difference's, is a bootstrap over the events: 2,000 resamples, seeded. For the per-minute profile it is 500 resamples a minute. Every cell gives its n.

**Splits** (window [−10, +10)):
- weekday (the open days, against every closed day);
- the DVOL band at 00:00 UTC (C1's bands: ≤ 45, 45–70, > 70);
- the gamma regime of the hourly walls row known at A − 30 (fresh within 90 minutes; "unknown" otherwise);
- the exchange's daylight time (summer / winter).

**Two bar sources:**
- **perp** (Deribit BTC-PERPETUAL, 21/09–19/12, with flow): the instrument the bot trades. Its readings decide the verdict.
- **spot** (Binance BTCUSDT, 20/05–19/12, no flow): a longer check with more closed days. That includes the spring and summer bank holidays and Japan's Golden Week and Silver Week.

**The window's minutes** are the minutes whose open − closed-day difference has a 95 % interval above 0, listed for the range and for the stop-and-return. Sixty minutes are tested, so about one or two of them pass by chance (2.5 % a side). Read only contiguous runs as a window.

**A reading per open** (core window [−10, +10), the perp's bars):

| reading | condition |
|---|---|
| SHOWN | both the range and the stop-and-return are above the closed days (interval > 0) |
| RANGE ONLY / STOPS ONLY | one of the two is above |
| NOT SHOWN | neither is above |
| TOO FEW | under 30 open or 15 closed days |

## The replay variant

The live rules (`first_exit_target.LIVE`: pullback slices, DCA both ways, the wall ladder, the gate at 1.2, the 20-tick slip) run in two forms:
- **BASE**: the rules as they are;
- **BLACKOUT-10**: no new trade whose 5-minute decision closes in [open − 10, open + 10) of any of the three opens, on that exchange's trading days. An open trade, its build's slices and its re-entries go on as usual.

**Run settings:**
- the rebuilt walls, 07/10–19/12;
- C3–C5 out of the way, so the result is the per-trade edge;
- net of fees: taker entries at 0.05 %, maker exits at 0 %.

**Compared day by day** (paired: the same replayed days, P&L in B), as `first-exit-target` does. Out of sample from 26/11. One variant tried; `--blackout` changes the minutes, and each changed value is a further variant tried that the report must count.

**Also reported:** BASE's own trades decided inside the window. These are what the blackout removes: their n, their bp a trade net and its interval.

**Fillers.** The replay reads its 30 s series as every other replay study does. The perpetual's flat fillers on the replayed days are counted, and they are the same bars in both runs, so they cancel in the paired comparison. The event study drops them.

**The verdict** combines the readings and the replay, mechanically:

| verdict | condition |
|---|---|
| PROPOSE TO THE OWNER | an open SHOWN and the blackout's replay verdict PROPOSE (it beats BASE day by day and out of sample, its own expectancy's interval is above 0, drawdown under 1 B) |
| ITERATE | a shake-out measured but the blackout does not pay (next: a wider stop or a smaller size near the open), or no shake-out but the replay is not a clear no |
| REJECT | no shake-out above the closed days, and the replay no better than BASE |

## How to run it

The full run (the PM runs it off-peak, under `nice`):

```sh
nice -n 19 adl-research market-open \
    --replay-first 2026-10-07 --replay-last 2026-12-19 \
    --report docs/research/market-open-shakeout.md
```

- It reads `research-data/`:
  - the 30 s candles of `deribit-perp` and `binance-spot`;
  - `dvol`;
  - the hourly walls;
  - and, for the replay, `options_chain` and the 30 s bars of 04/10–19/12.
- It writes:
  - the two cached replays under `research-data/market-open-shakeout/`;
  - this file's results block;
  - `docs/research/market-open-shakeout.json`.
- About 3 minutes on one core and about 300 MB: the chains' load (~7 s), 2 replays of 74 days (~0.6–0.8 s a day each) and 2 event studies (a few seconds each). It stops with "load average … > 8" when the machine is busy. Run it again then: the replays are cached, so it resumes.
- `--report-only` rewrites the report from the cache.
- `--no-replay --stop-bp 30.3` runs the event study alone, in seconds.

## Summary

*(to fill from the full run: one paragraph a source, then the verdict)*

- Tokyo: …
- Europe: …
- US: …
- Replay: …
- The window's minutes: …
- What would make this wrong: few closed weekdays (holidays) against many weekends; weekend crypto is quieter for reasons of its own, which inflates open − closed. Compare the weekday-holiday rows and the random minutes before proposing.

## Results

<!-- market-open-shakeout:start -->
*(written by `adl-research market-open`)*
<!-- market-open-shakeout:end -->
