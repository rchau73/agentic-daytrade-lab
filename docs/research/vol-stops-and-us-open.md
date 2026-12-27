# Volatility-scaled stops for the unified pullback rule, and the US-open window (#313)

> "I don't like absolute values like 25 bp. They came from an average, but at market opens the
> volatility rises and it may no longer be enough. At the US open, the most volatile and most
> important, it is normal for the candles to double or triple in size compared with the
> previous hours." (27/12)
>
> "My best trades happen in the first 5–10 minutes of the US open, because of the checkout that
> usually seeks one of the walls and reverses with volume and flow. Almost certain, with a large
> range. I usually hit my daily goal in these first minutes and am free for the rest of the
> day." (27/12)

**The bot is unchanged.** Everything here is a replay option or a research module, off by
default; `docs/product/` and `trading/` are untouched.

## Verdicts

- **A. The ATR stop: REJECT, keep 25 bp for now.** On the issue's grid (k × ATR 14 on 5 m, k
  0.5 / 0.75 / 1; on 30 s, k 2 / 3), every variant set the stop *nearer* than 25 bp (median
  8–19 bp against 25 bp), and every one did worse than U1 on the slices it changes, in sample.
  The in-sample pick (0.5 × ATR 14 5 m, the least bad) then lost out of sample too: the
  re-entries and pullback slices pooled went from +10.7 bp a slice (55 % wins) under U1 to
  −5.1 bp (26 %), and the trades from −5.9 to −6.2 bp. The owner's worry is about the US open,
  and **no re-entry or pullback slice filled in the US open's first 15 minutes** in 07/10–19/12
  (the session table below), so this data cannot test the stop *at* the open. Three exploratory
  variants after the grid (wider k, and 25 bp kept with the ATR beyond it) did not beat U1 in
  sample either, so none was run out of sample. **The fixed 25 bp is already about 1.3–1.8 × the
  5-minute ATR 14 at these fills**: the issue's k values made the stop tighter, not
  volatility-aware-and-safer. A scaled stop for the open needs fills at the open to test.
- **B. The US open: the volatility and the walls are real; the "almost certain" reversal is not,
  by the issue's measure; no schedule change.**
  - The candles **are** 2–3 times larger: the first three 5-minute candles after the open
    average **2.65×** the median 5-minute range of the 2 hours before [2.41, 2.90], 73 % of the
    52 days at least 2×; the Asia and Europe opens 1.3×, mid-session 0.9×.
  - The price **does** seek a wall: from outside a range at the open, 67 % [50, 80] of the days
    reached a ranked range within 15 minutes (put 1 most often: 10 of 22), against 36–60 % at
    the other anchors.
  - It reverses from it less often than at the other anchors: a close back and a move of 1×
    the touch candle's range within 30 minutes in **36 % [20, 57]** of the 22 touches (2×: 5 %),
    against 60 % at the Asia open and 67 % at mid-session. The touch candle is larger at the
    open, so 1 R is a larger move there; without that yardstick (the move after the close back
    in bp): the touch candle there is **68 bp** (median; 22–35 bp at the other anchors), 64 %
    [43, 80] of the touches closed back within 30 minutes (67–92 % elsewhere), and after the close
    back the price went a median **65 bp** away from the border, 41 % [23, 61] of the touches
    50 bp or more (15–40 % elsewhere). So **when the open reverses, it reverses big, as the owner
    says; but it reverses less often than the quieter hours do**: about 2 touches in 3 close back,
    1 in 3 makes 1 R.
  - The flow at the touch does not separate the reversals from the rest (median net in the
    reversal's direction −103 K vs −83 K USD, persistence 56 % vs 57 %): at the US open the
    aggression at the touch is still pushing into the wall, whether the price then reverses or
    not. (The 30 s bars' flow is a proxy: its correlation with the live meter was 0.57,
    `entry-filter.md`.)
  - The bot barely trades the window: **16 of 878** U1 trades had their first fill 0–15 minutes
    after the open, at +5.9 bp [−22.8, +34.5] against −5.6 bp [−8.0, −3.3] for the rest; out of
    sample 5 trades, −4.0 bp. Trading **only** the window: 26 trades, −1.7 bp [−21.4, +17.9];
    **skipping** it: −5.5 bp, the same as U1's −5.4. Too few trades to conclude; nothing to
    change in the schedule.
  - What the owner trades at the open (a checkout to a wall and back with the flow) is not one
    of the bot's rules: the playbook decides at 5-minute closes inside or at a range and its
    builds take minutes. A dedicated US-open setup is a new rule for the owner to decide (tier
    2), and this study's event table is the measure a design would be tested on.

## The base: the unified rule U1 as options

The PM ran U1 (27/12) as a monkeypatch; it is now `ReplayConfig` options, `playbook_replay.U1`:

| option | U1 | default (today) |
|---|---|---|
| `ema9_rsi_band` | (50, 60): a buy 50 ≤ RSI ≤ 60, a sell 40 ≤ RSI ≤ 50, for re-entries **and** pullback slices (the hook both read, `reentry.settings_filter`) | None: the table, ≥ 65 / ≤ 35 |
| `reentry_time_stop` | False: no time stop | True (3rd 30 s close) |
| `reentry_min_stop_bp` | 25: a re-entry's stop at least 25 bp from its trigger | None |
| `pullback` | True (`--pullback-live`) | False in the replay |
| `pullback_min_stop_bp` | 25 (the bot's) | 25 |

The SMA 20 band stays 40–60. `adl-research playbook-replay --single --u1` reproduces the PM's
result to the decimal: **−5.4 bp a trade (−5.8 out of sample); re-entries 121 at −4.4 bp a
slice, 39 % wins; pullback slices 29 at +3.3 bp, 62 %** (the check run, 07/10–19/12 in one
replay). The tables below run each half on its own (07/10–25/11, 26/11–19/12), so their U1 rows
differ by a few trades at the split (878 trades, not 874).

How the band is applied without touching `trading/`: at each 5-minute close the replay reads the
RSI first and passes `reentry.assess` / `pullback.assess` the settings with the EMA 9 threshold
at the band's low end when the RSI is inside the band, else at a threshold no RSI meets; the
SMA 20 and VWAP tests then run as the bot's.

## A. The variants

`stop_atr="5m" | "30s"`, `stop_atr_k` (`playbook_replay.atr_stops`): each re-entry's and
pullback slice's own stop is the farthest of the stop it already has (the 30 s candle's for a
re-entry, the touch candle's for a pullback slice), **one tick beyond the 5 m touch candle**, and
**k × ATR 14** from the trigger, with the 25 bp minimum removed. The ATR is Wilder's, of the 5 m
candles (or 30 s bars) closed when the stop is set (the order is placed or moved at a 30 s close),
so nothing after the fill is read (`tests/test_research_vol_stops.py` checks it).

**The selection was pre-registered:** the in-sample mean net bp per slice of the re-entries and
pullback slices pooled (the slices the stop changes), over the issue's five variants; the
winner runs once out of sample beside U1. Variants tried: **5 on the issue's grid** and
**3 exploratory** (below), so 8 stop rules besides U1; with B's 2 window variants and the
bot's rules, **11 replay configs** in all (17 replays, as halves; the U1 check run aside).

**Exploratory, after the grid** (added because every k on the grid gave a stop nearer than 25 bp,
so it never asked "a stop as wide as 25 bp, but scaled"): 1.5 and 2 × ATR 14 5 m alone, and the
25 bp kept with 1 × ATR 14 5 m beyond it when wider. The rule fixed before running them: in
sample first; out of sample only if the best beats U1 in sample, and then labelled a second look.
**None did:** the pooled re-entries and pullback slices in sample were −13.4 bp (1.5 × ATR),
−11.4 bp (2 × ATR) and −7.4 bp (25 bp or 1 × ATR, the farther) against U1's −6.7 bp. The wider
stops cut the share stopped within 2 minutes to 0–1 % and lifted the win rate to 37–45 %, but
the losers lost more, so the net did not improve.

What the variants do to the stops: the median distance falls from 25 bp to 8–12 bp at 0.5 ×
ATR 5 m or 2 × ATR 30 s and 12–19 bp at 1 × ATR 5 m; the share of re-entries and pullback slices
stopped within 2 minutes of the fill rises from 3 % to 8–10 %, and their win rate falls from 39–42 %
to 26–31 %. At 2 × ATR 5 m the median stop is 28–39 bp (18 bp in the late US hours), so the
5-minute ATR 14 at these fills was about 14–19 bp (9 bp late US): **25 bp ≈ 1.3–1.8 × ATR 14 5 m**
(about 2.7× late US). The fixed floor was already a volatility multiple of that size, and the
issue's k values were tighter, not looser.

## B. The event study and the window

Module `research/us_open.py`. Every US trading day 07/10–19/12 (52 days; weekends and NYSE
holidays out, Thanksgiving 26/11 among them), four anchors from each exchange's own clock
(`zoneinfo`; `research/market_hours.py`), never a fixed UTC hour:

| anchor | local | BRT |
|---|---|---|
| US open | 09:30 New York | 10:30 until 30/10, 11:30 from 02/11 (US daylight time ended 01/11) |
| Asia open | 09:00 Tokyo | 21:00 the day before |
| Europe open | 08:00 London | 04:00 until 23/10, 05:00 from 26/10 |
| mid-session | 12:00 New York | 13:00 until 30/10, 14:00 from 02/11 |

**The walls: the hourly option chains repriced at the anchor's 5-minute close** (as #280 and #296
did), not the recorder's minute walls: those live in the bot's data volume, which this study may
not open (no container access beyond the bot's read-only status), so their coverage of
07/10–19/12 was not checked; the repriced chains also keep all 52 days on one kind of walls.
A row counts only when its chain is at most 90 minutes old.

Definitions (in the module's docstring): the range is the mean of the three 5-minute candles of
the 15 minutes over the median 5-minute range of the 2 hours before; the reach is the first 30 s
bar of the 15 minutes reaching a ranked range from outside; the reversal is a 5-minute close
back on the side the price came from, then a move of 1× (2×) the touch candle's range away from
the border, both within 30 minutes of the touch candle's start; the flow is the gate's decayed
net in the reversal's direction at the touching bar (the meter's scale) and the share of the
next ten 30 s bars with net aggression that way (the perpetual's days only).

The replay split takes each trade by its first fill (0–15 minutes after the open, US trading
days); `us_open="only"` opens a trade only on a decision at a 5-minute close within the 15
minutes (an open trade is managed as usual, its re-entries and slices included), `"skip"` never
there.

## Caveats

- **Small n everywhere in B:** 52 days, 22 US-open touches, 16 trades in the window. The CIs
  are Wilson (shares) and normal (means); "too few to conclude" is the honest reading of the
  replay split.
- **A changes about 145 slices of ~2,200** (the re-entries and pullback slices); the per-trade
  totals barely move, so the per-kind rows are where the effect shows, with wide CIs.
- The out-of-sample half is 24 days, a falling market (BTC from ~60 K to ~45 K).
- The event study's reversal threshold scales with the touch candle; at the open the candles
  are larger, so the 1 R / 2 R shares understate the open's moves in USD. The bp table is there
  for that reason.
- Fills, fees and the walls' freshness are the replay's (`playbook_replay` docstring).

## How to run

```sh
# one heavy job at a time, under nice, load ≤ 8 (it stops itself above 8)
PYTHONPATH=src nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli \
    vol-stops-us-open --report docs/research/vol-stops-and-us-open.md
# a single run, e.g. U1 or U1 with the chosen ATR stop
PYTHONPATH=src nice -n 19 .venv/bin/python -m agentic_daytrade_lab.research.cli \
    playbook-replay --single --u1 [--stop-atr 5m --stop-atr-k 0.5] [--us-open only]
```

About 15 minutes (17 replays of ~45 s and the event study). It rewrites the block below and
`vol-stops-and-us-open.json` beside this file.

## Results (generated)

<!-- vol-stops-us-open:start -->
### A. The stop variants (generated, 2026-10-07 → 2026-12-19, split at 2026-11-26)

Variants tried: 5 (in sample only). Chosen on the in-sample half by the re-entries' and pullback slices' pooled net bp: **U1, stop ≥ 0.5 x ATR 14 5m** (-9.7 bp over 100 slices).

In sample (07/10-25/11):

| run | build: net bp per slice [95 % CI], win % (n) | re-entry | pullback slice | re-entry + pullback (the selection) | per trade: net bp [95 % CI], win % (n) |
|---|---|---|---|---|---|
| U1 (25 bp), in sample | -7.0 [-8.7, -5.3], 44 % (n 1418) | -8.6 [-16.7, -0.5], 39 % (n 83) | +2.1 [-20.3, +24.6], 56 % (n 18) | -6.7 [-14.5, +1.1], 42 % (n 101) | -5.2 [-7.7, -2.6], 42 % (n 592) |
| U1, stop ≥ 0.5 x ATR 14 5m, in sample | -6.7 [-8.4, -5.1], 44 % (n 1467) | -10.0 [-16.2, -3.9], 27 % (n 82) | -8.3 [-17.6, +1.1], 39 % (n 18) | -9.7 [-15.0, -4.4], 29 % (n 100) | -5.4 [-7.8, -3.0], 41 % (n 614) |
| U1, stop ≥ 0.75 x ATR 14 5m, in sample | -6.7 [-8.4, -5.1], 44 % (n 1463) | -12.3 [-18.7, -5.9], 26 % (n 81) | -8.7 [-18.6, +1.1], 39 % (n 18) | -11.7 [-17.2, -6.2], 28 % (n 99) | -5.4 [-7.9, -3.0], 41 % (n 612) |
| U1, stop ≥ 1 x ATR 14 5m, in sample | -6.7 [-8.4, -5.0], 44 % (n 1460) | -13.5 [-20.2, -6.8], 28 % (n 82) | -8.8 [-19.3, +1.7], 44 % (n 18) | -12.7 [-18.5, -6.9], 31 % (n 100) | -5.5 [-7.9, -3.0], 41 % (n 608) |
| U1, stop ≥ 2 x ATR 14 30s, in sample | -6.7 [-8.3, -5.0], 44 % (n 1478) | -10.6 [-16.7, -4.5], 27 % (n 82) | -8.6 [-18.1, +0.8], 39 % (n 18) | -10.2 [-15.5, -4.9], 29 % (n 100) | -5.5 [-7.9, -3.0], 41 % (n 617) |
| U1, stop ≥ 3 x ATR 14 30s, in sample | -6.7 [-8.3, -5.0], 44 % (n 1467) | -13.4 [-19.9, -7.0], 27 % (n 83) | -9.1 [-18.9, +0.7], 39 % (n 18) | -12.6 [-18.2, -7.1], 29 % (n 101) | -5.5 [-7.9, -3.0], 41 % (n 612) |

Out of sample (26/11-19/12), run once:

| run | build: net bp per slice [95 % CI], win % (n) | re-entry | pullback slice | re-entry + pullback (the selection) | per trade: net bp [95 % CI], win % (n) |
|---|---|---|---|---|---|
| U1 (25 bp), out of sample | -6.0 [-10.5, -1.4], 45 % (n 629) | +12.6 [-6.1, +31.3], 48 % (n 33) | +5.2 [-11.5, +22.0], 73 % (n 11) | +10.7 [-3.8, +25.3], 55 % (n 44) | -5.9 [-11.0, -0.8], 44 % (n 286) |
| U1, stop ≥ 0.5 x ATR 14 5m, out of sample | -5.9 [-10.4, -1.4], 45 % (n 634) | -2.0 [-19.0, +15.1], 25 % (n 32) | -14.3 [-25.2, -3.4], 27 % (n 11) | -5.1 [-18.1, +7.9], 26 % (n 43) | -6.2 [-11.2, -1.2], 43 % (n 291) |

Both halves:

| run | build: net bp per slice [95 % CI], win % (n) | re-entry | pullback slice | re-entry + pullback (the selection) | per trade: net bp [95 % CI], win % (n) |
|---|---|---|---|---|---|
| U1 (25 bp), all | -6.7 [-8.5, -4.9], 44 % (n 2047) | -2.6 [-10.6, +5.5], 41 % (n 116) | +3.3 [-11.8, +18.4], 62 % (n 29) | -1.4 [-8.5, +5.7], 46 % (n 145) | -5.4 [-7.8, -3.0], 42 % (n 878) |
| U1, stop ≥ 0.5 x ATR 14 5m, all | -6.5 [-8.2, -4.7], 44 % (n 2101) | -7.8 [-14.3, -1.3], 26 % (n 114) | -10.6 [-17.6, -3.5], 34 % (n 29) | -8.3 [-13.7, -3.0], 28 % (n 143) | -5.7 [-8.0, -3.4], 42 % (n 905) |

Exploratory, beyond the issue's grid (3 more variants, in sample; out of sample only when the best beats U1 in sample):

| run | build: net bp per slice [95 % CI], win % (n) | re-entry | pullback slice | re-entry + pullback (the selection) | per trade: net bp [95 % CI], win % (n) |
|---|---|---|---|---|---|
| U1, stop ≥ 1.5 x ATR 14 5m (exploratory), in sample | -6.7 [-8.4, -5.0], 44 % (n 1424) | -16.6 [-24.9, -8.4], 32 % (n 81) | +1.4 [-21.9, +24.7], 61 % (n 18) | -13.4 [-21.4, -5.3], 37 % (n 99) | -5.2 [-7.7, -2.6], 42 % (n 593) |
| U1, stop ≥ 2 x ATR 14 5m (exploratory), in sample | -6.8 [-8.5, -5.1], 44 % (n 1382) | -13.4 [-22.5, -4.4], 41 % (n 85) | -1.8 [-26.7, +23.1], 61 % (n 18) | -11.4 [-20.0, -2.7], 45 % (n 103) | -5.3 [-7.9, -2.7], 42 % (n 576) |
| U1, stop ≥ 25 bp and ≥ 1 x ATR 14 5m (exploratory), in sample | -7.0 [-8.7, -5.3], 44 % (n 1415) | -9.2 [-17.6, -0.8], 40 % (n 84) | +1.3 [-21.6, +24.1], 56 % (n 18) | -7.4 [-15.3, +0.6], 43 % (n 102) | -5.2 [-7.7, -2.6], 42 % (n 590) |

The re-entries' and pullback slices' own stops: median distance from the fill in bp by session (BRT; the US open's 15 minutes apart), and the share stopped within 2 minutes of the fill:

| run | US open, its first 15 min (10:30 or 11:30 BRT): median stop bp (n) | Asia, 21:00-05:00 BRT: median stop bp (n) | Europe, 05:00-10:00 BRT: median stop bp (n) | US, 10:00-18:00 BRT: median stop bp (n) | late US, 18:00-21:00 BRT: median stop bp (n) | stopped within 2 min, of all | of the stopped |
|---|---|---|---|---|---|---|---|
| U1 (25 bp), all | - | 25.2 (n 33) | 25.1 (n 27) | 25.1 (n 64) | 25.2 (n 21) | 3 % (5/145) | 6 % (5/89) |
| U1, stop ≥ 0.5 x ATR 14 5m, in sample | - | 11.4 (n 22) | 9.4 (n 14) | 11.4 (n 48) | 8.5 (n 16) | 8 % (8/100) | 11 % (8/75) |
| U1, stop ≥ 0.75 x ATR 14 5m, in sample | - | 12.8 (n 22) | 12.3 (n 13) | 14.6 (n 48) | 10.2 (n 16) | 7 % (7/99) | 9 % (7/75) |
| U1, stop ≥ 1 x ATR 14 5m, in sample | - | 14.3 (n 23) | 16.4 (n 13) | 19.4 (n 49) | 11.8 (n 15) | 3 % (3/100) | 4 % (3/73) |
| U1, stop ≥ 2 x ATR 14 30s, in sample | - | 10.3 (n 22) | 10.4 (n 13) | 11.4 (n 49) | 8.9 (n 16) | 8 % (8/100) | 11 % (8/75) |
| U1, stop ≥ 3 x ATR 14 30s, in sample | - | 13.7 (n 22) | 15.5 (n 13) | 14.4 (n 50) | 9.5 (n 16) | 5 % (5/101) | 7 % (5/76) |
| U1, stop ≥ 1.5 x ATR 14 5m (exploratory), in sample | - | 21.2 (n 23) | 24.5 (n 12) | 29.1 (n 49) | 13.5 (n 15) | 1 % (1/99) | 1 % (1/67) |
| U1, stop ≥ 2 x ATR 14 5m (exploratory), in sample | - | 28.3 (n 23) | 32.3 (n 12) | 38.7 (n 49) | 18.1 (n 19) | 0 % (0/103) | 0 % (0/57) |
| U1, stop ≥ 25 bp and ≥ 1 x ATR 14 5m (exploratory), in sample | - | 25.3 (n 23) | 25.1 (n 15) | 25.2 (n 49) | 25.2 (n 15) | 0 % (0/102) | 0 % (0/61) |
| U1, stop ≥ 0.5 x ATR 14 5m, all | - | 11.5 (n 32) | 9.9 (n 26) | 11.6 (n 63) | 10.3 (n 22) | 10 % (15/143) | 14 % (15/111) |

### B. The US open (generated)

The event study, every US trading day (walls: the hourly chains repriced at the anchor's 5-minute close):

| anchor | days | 5 m range vs 2 h median: mean [95 % CI] | median | ≥ 2x | 15 min high-low vs median | walls known | inside at A | reached a range | reversal ≥ 1 R | reversal ≥ 2 R |
|---|---|---|---|---|---|---|---|---|---|---|
| US open (09:30 New York: 10:30 BRT to 01/11, 11:30 BRT after) | 52 | 2.65 [2.41, 2.90] | 2.49 | 73 % [60, 83] (38/52) | 4.22 | 48 | 31 % [20, 45] (15/48) | 67 % [50, 80] (22/33) | 36 % [20, 57] (8/22) | 5 % [1, 22] (1/22) |
| Asia open (09:00 Tokyo: 21:00 BRT the day before) | 52 | 1.34 [1.22, 1.46] | 1.22 | 10 % [4, 21] (5/52) | 2.06 | 45 | 44 % [31, 59] (20/45) | 60 % [41, 77] (15/25) | 60 % [36, 80] (9/15) | 47 % [25, 70] (7/15) |
| Europe open (08:00 London: 04:00 BRT to 25/10, 05:00 BRT after) | 52 | 1.29 [1.17, 1.40] | 1.23 | 4 % [1, 13] (2/52) | 1.88 | 45 | 20 % [11, 34] (9/45) | 36 % [22, 52] (13/36) | 38 % [18, 64] (5/13) | 8 % [1, 33] (1/13) |
| mid-session (12:00 New York: 13:00 BRT to 01/11, 14:00 BRT after) | 52 | 0.88 [0.81, 0.96] | 0.80 | 0 % [0, 7] (0/52) | 1.34 | 46 | 35 % [23, 49] (16/46) | 50 % [33, 67] (15/30) | 67 % [42, 85] (10/15) | 40 % [20, 64] (6/15) |

The reversal without the touch candle's yardstick (the US open's candles are larger, so 1 R there is a larger move):

| anchor | touches | touch candle R: median bp | closed back within 30 min | move away after it: median bp | ≥ 25 bp | ≥ 50 bp |
|---|---|---|---|---|---|---|
| US open (09:30 New York: 10:30 BRT to 01/11, 11:30 BRT after) | 22 | 67.69 | 64 % [43, 80] (14/22) | 64.84 | 55 % [35, 73] (12/22) | 41 % [23, 61] (9/22) |
| Asia open (09:00 Tokyo: 21:00 BRT the day before) | 15 | 26.50 | 67 % [42, 85] (10/15) | 50.76 | 53 % [30, 75] (8/15) | 33 % [15, 58] (5/15) |
| Europe open (08:00 London: 04:00 BRT to 25/10, 05:00 BRT after) | 13 | 21.71 | 92 % [67, 99] (12/13) | 25.22 | 46 % [23, 71] (6/13) | 15 % [4, 42] (2/13) |
| mid-session (12:00 New York: 13:00 BRT to 01/11, 14:00 BRT after) | 15 | 34.97 | 80 % [55, 93] (12/15) | 54.35 | 73 % [48, 89] (11/15) | 40 % [20, 64] (6/15) |

The ranges reached, by side and rank:

| anchor | call 1 | call 2 | call 3 | put 1 | put 2 | put 3 |
|---|---|---|---|---|---|---|
| US open (09:30 New York: 10:30 BRT to 01/11, 11:30 BRT after) | 5 | 3 | 0 | 10 | 2 | 2 |
| Asia open (09:00 Tokyo: 21:00 BRT the day before) | 6 | 0 | 0 | 4 | 5 | 0 |
| Europe open (08:00 London: 04:00 BRT to 25/10, 05:00 BRT after) | 4 | 1 | 2 | 3 | 0 | 3 |
| mid-session (12:00 New York: 13:00 BRT to 01/11, 14:00 BRT after) | 4 | 1 | 2 | 5 | 2 | 1 |

The flow at the touch (the perpetual's days only):

| anchor | touches with flow | net at the touch, reversals: median USD | the rest: median USD | persistence, reversals: mean | the rest: mean | touch volume vs 2 h median: median |
|---|---|---|---|---|---|---|
| US open (09:30 New York: 10:30 BRT to 01/11, 11:30 BRT after) | 22 | -103,392 (n 8) | -82,585 (n 14) | 56 % (n 8) | 57 % (n 14) | 2.61 |
| Asia open (09:00 Tokyo: 21:00 BRT the day before) | 15 | -40,098 (n 9) | 8,402 (n 6) | 41 % (n 9) | 45 % (n 6) | 2.15 |
| Europe open (08:00 London: 04:00 BRT to 25/10, 05:00 BRT after) | 13 | 6,661 (n 5) | -58,119 (n 8) | 48 % (n 5) | 44 % (n 8) | 1.70 |
| mid-session (12:00 New York: 13:00 BRT to 01/11, 14:00 BRT after) | 15 | 16,490 (n 10) | 26,922 (n 5) | 46 % (n 10) | 42 % (n 5) | 0.99 |

Every US-open touch (times in BRT):

| day | open | touch | range | border | R (USD) | reversal 1 R / 2 R | net USD | persistence |
|---|---|---|---|---|---|---|---|---|
| 07/10 | 10:30 BRT | 10:38 BRT | put 1 | 83,166 | 361 | no / no | -503,044 | 80 % |
| 08/10 | 10:30 BRT | 10:37 BRT | put 1 | 82,164 | 237 | no / no | -311,753 | 60 % |
| 09/10 | 10:30 BRT | 10:33 BRT | put 1 | 82,748 | 348 | no / no | +25,044 | 70 % |
| 16/10 | 10:30 BRT | 10:32 BRT | put 3 | 81,744 | 312 | yes / no | -351,149 | 40 % |
| 22/10 | 10:30 BRT | 10:34 BRT | call 1 | 81,836 | 368 | yes / no | -57,534 | 90 % |
| 29/10 | 10:30 BRT | 10:30 BRT | put 1 | 80,160 | 274 | no / no | -5,861 | 50 % |
| 04/11 | 11:30 BRT | 11:30 BRT | call 1 | 78,343 | 353 | no / no | -68,354 | 30 % |
| 05/11 | 11:30 BRT | 11:37 BRT | put 2 | 79,158 | 538 | no / no | -424,112 | 90 % |
| 10/11 | 11:30 BRT | 11:31 BRT | put 1 | 73,647 | 496 | yes / no | -111,028 | 40 % |
| 16/11 | 11:30 BRT | 11:33 BRT | call 2 | 64,870 | 860 | no / no | +370,651 | 70 % |
| 18/11 | 11:30 BRT | 11:35 BRT | put 1 | 63,627 | 480 | no / no | -889,511 | 20 % |
| 19/11 | 11:30 BRT | 11:30 BRT | call 2 | 63,872 | 168 | yes / yes | -88,472 | 60 % |
| 24/11 | 11:30 BRT | 11:32 BRT | put 3 | 60,120 | 606 | no / no | -96,816 | 70 % |
| 27/11 | 11:30 BRT | 11:30 BRT | put 1 | 61,183 | 806 | no / no | -529,068 | 50 % |
| 30/11 | 11:30 BRT | 11:31 BRT | call 1 | 59,322 | 548 | yes / no | -619,047 | 60 % |
| 04/12 | 11:30 BRT | 11:32 BRT | call 1 | 51,844 | 560 | yes / no | +434,635 | 40 % |
| 07/12 | 11:30 BRT | 11:32 BRT | put 1 | 46,092 | 424 | yes / no | -461,752 | 60 % |
| 09/12 | 11:30 BRT | 11:36 BRT | call 2 | 49,900 | 556 | no / no | -49,306 | 30 % |
| 10/12 | 11:30 BRT | 11:35 BRT | put 2 | 48,096 | 224 | no / no | -61,055 | 40 % |
| 11/12 | 11:30 BRT | 11:37 BRT | put 1 | 46,138 | 434 | no / no | -51,933 | 90 % |
| 14/12 | 11:30 BRT | 11:31 BRT | call 1 | 46,906 | 215 | yes / no | -95,757 | 60 % |
| 15/12 | 11:30 BRT | 11:32 BRT | put 1 | 45,090 | 436 | no / no | -200,752 | 50 % |

The replay's trades by their first fill, the first 15 minutes after the NYSE open against the rest:

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| U1: entered 0-15 min after the open | 16 | 44 | +0.28 (-0.81, +1.38) | +5.9 (-22.8, +34.5) | +14.6 | +4.5 | 1.63 | 44 % | 56 % | 1.8 |
| U1: entered 0-15 min after the open, out of sample | 5 | 60 | -0.15 (-0.85, +0.56) | -4.0 (-36.5, +28.4) | +4.1 | -0.7 | 0.64 | 40 % | 60 % | 2.2 |
| U1: the rest | 862 | 42 | -0.26 (-0.32, -0.20) | -5.6 (-8.0, -3.3) | +3.4 | -223.3 | 0.51 | 49 % | 42 % | 2.5 |
| U1: the rest, out of sample | 281 | 43 | -0.23 (-0.35, -0.11) | -5.9 (-11.1, -0.8) | +2.8 | -64.7 | 0.57 | 52 % | 44 % | 2.4 |
| the bot: entered 0-15 min after the open | 16 | 50 | +0.30 (-0.80, +1.39) | +7.4 (-20.9, +35.8) | +16.1 | +4.7 | 1.67 | 44 % | 56 % | 1.8 |
| the bot: entered 0-15 min after the open, out of sample | 5 | 60 | -0.15 (-0.85, +0.56) | -4.0 (-36.5, +28.4) | +4.1 | -0.7 | 0.64 | 40 % | 60 % | 2.2 |
| the bot: the rest | 914 | 43 | -0.27 (-0.33, -0.22) | -5.7 (-7.9, -3.5) | +3.3 | -249.6 | 0.48 | 50 % | 41 % | 2.4 |
| the bot: the rest, out of sample | 295 | 46 | -0.23 (-0.34, -0.12) | -5.6 (-10.4, -0.7) | +3.1 | -67.8 | 0.56 | 52 % | 45 % | 2.3 |

U1 trading only the US open's 15 minutes (no new trade outside), or never in them:

| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R | exit 1 | slices |
|---|---|---|---|---|---|---|---|---|---|---|
| U1, all trades, in sample | 592 | 42 | -0.26 (-0.34, -0.18) | -5.2 (-7.7, -2.6) | +3.9 | -153.3 | 0.50 | 48 % | 41 % | 2.6 |
| U1, all trades, out of sample | 286 | 44 | -0.23 (-0.34, -0.11) | -5.9 (-11.0, -0.8) | +2.8 | -65.4 | 0.57 | 52 % | 44 % | 2.4 |
| U1, all trades | 878 | 42 | -0.25 (-0.31, -0.19) | -5.4 (-7.8, -3.0) | +3.6 | -218.7 | 0.52 | 49 % | 42 % | 2.5 |
| U1, only the US open's 15 min, in sample | 19 | 42 | +0.16 (-0.77, +1.10) | +0.3 (-25.2, +25.8) | +9.5 | +3.1 | 1.34 | 47 % | 47 % | 2.0 |
| U1, only the US open's 15 min, out of sample | 7 | 57 | -0.23 (-0.78, +0.33) | -7.4 (-33.1, +18.3) | +0.9 | -1.6 | 0.47 | 43 % | 57 % | 2.4 |
| U1, only the US open's 15 min | 26 | 46 | +0.06 (-0.64, +0.76) | -1.7 (-21.4, +17.9) | +7.2 | +1.5 | 1.13 | 46 % | 50 % | 2.1 |
| U1, never the US open's 15 min, in sample | 586 | 42 | -0.27 (-0.34, -0.20) | -5.3 (-7.8, -2.8) | +3.8 | -159.4 | 0.48 | 48 % | 40 % | 2.6 |
| U1, never the US open's 15 min, out of sample | 281 | 43 | -0.23 (-0.35, -0.11) | -5.9 (-11.1, -0.8) | +2.8 | -64.7 | 0.57 | 52 % | 44 % | 2.4 |
| U1, never the US open's 15 min | 867 | 42 | -0.26 (-0.32, -0.20) | -5.5 (-7.9, -3.2) | +3.5 | -224.1 | 0.51 | 49 % | 42 % | 2.5 |
<!-- vol-stops-us-open:end -->
