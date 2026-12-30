"""The bot's own wall-range playbook replayed on rebuilt walls (#198, E2).

**The bot's rules, not a copy of them.** Every rule is the trading code the bot runs, called the
way `bot/trader.py` calls it, bar by bar:

- each **30 s close**: `entries.on_close` (the working stop at the close, moved by the next
  closes, the zone and its edge, the DCA rule E2-E5, the flow gate, `check_order` and the
  drawdown cap C2), then X5's 30-second exception (`exits.on_close_30s`);
- each **5-minute close**: `exits.on_close_5m` (the runner's target and its trail), then
  `playbook.decide` on the walls row known at the close, the trend continuation
  (`continuation.on_close_5m` and `apply`), and a look-to decision opens a build
  (`entries.start_build`: the 5/5 swing stop limited by the edge; `continuation.start_build` for
  a pullback) followed at once by `entries.on_flow`, as the bot's `_on_flow(force=True)`;
- **between closes**, the exchange: the working stop-limit fills, each slice's stop fires, and
  the resting exits fill (`exits.on_touch`, which plans them with `exits.resting_exits` and takes
  each fill with `exits.on_exit_fill`: one exit per slice, the first one paying the fees, the
  last at X5, the merge rule, the break-even that pays its fees after the first exit, #210;
  no exit level inside the entry range, #246, `beyond_range`);
- **the first exit at the averages** (PRD v3.35, 2026-12-27, the bot's rule and the default):
  the first exit is the nearest EMA 9 or SMA 20 paying its own slice's fees with a maker exit,
  plus 0.05 %, else the ladder (`ExitSettings.first_exit_levels`); `V3_34` (or
  `ReplayConfig.v3_34()`) replays the rule before it, the whole trade's taker fees, for the
  comparison;
- **the breakout add** (#210; off since PRD v3.35, `breakout_add=True` and `V3_34` replay it):
  at a 30 s close, a 1-slice trade's close outside its range in its favour
  (`exits.breakout_add`) ends the build and places one more slice, a stop entry at that close
  with its stop at the candle's extreme; it fills in the next bar or is cancelled;
- **pullback slices** (#222, `pullback=True`, live mode's rules): at each 5-minute close of an
  open trade `pullback.assess` reads the close (the flow gate at that bar); a signal places a
  stop entry at the close with its own stop (`pullback.pullback_stop` from its trigger), sized by
  `pullback.slice_amount` (C2 with every open slice to its own stop); it fills in a later bar as
  a slice's does, is moved to each next 30 s close while the gate is go (cancelled while it is
  no-go), and an unfilled one is cancelled at the next 5-minute close. A filled one is one more
  slice for the exits (1 = 1) and the build's C2 cap counts it to its own stop;
- **the averages as pullbacks** (#262, `averages_pullbacks`, PRD v3.30, the bot's rules): X1-X3
  only on the target side of the 5-minute close (`ExitSettings.trend_side`), the guard (a resting
  exit on the wrong side of the last close is not placed: `exits.on_touch(last=...)`), and the
  §7 re-entries (`reentry.assess` at each 5-minute close, before the pullback slices; its entry
  is the pullback slice's, one working entry, so one slice on a candle where both fire; its stop
  `Signal.stop`, kept out of the break-even moves, `Position.own_stops`). False: the rules before
  it, for the comparison. The continuation's RSI table is the corrected one in both;
- **the re-entries of v3.31** (#267, `reentries="v3.31"`, the default): the 5-minute close arms
  the re-entry (with the strong trend, none after or beyond X5, no VWAP in the first UTC hour);
  from the next 30 s close a stop at that close, its stop one tick beyond that 30 s bar
  (`reentry.entry_stop`), moved at each 30 s close, cancelled at the next 5-minute close; the time
  stop at the 3rd 30 s close after the fill (`reentry.time_stop_at`: the close of the fill's bar
  is the first), at that close less a tick, taker. `"v3.30"`: #262's entry at the 5-minute close
  with the touch-candle stop; `"off"`: no re-entries (the live config);
- **the unified pullback rule U1** (PRD v3.38, 2026-12-27, the bot's and the defaults): the
  re-entries and the pullback slices read EMA 9's RSI in the bot's band, 50-60 for a long and
  40-50 for a short (`ema9_rsi_band` None); the re-entry's stop is the farther of the 30 s stop
  and `reentry_min_stop_bp` (25) from its trigger (`ReentrySettings.min_stop_bp`, applied by
  `reentry.entry_stop` and `reentry.floor_stop`, in both entry models); no time stop
  (`reentry_time_stop=False`). `V3_37_REENTRIES` (`--reentries-v3-37`) replays the rules before
  it (RSI >= 65 / <= 35, the 1-tick stop, the time stop above) for the comparison;
- **today's rules before #210** (`exits="steps_v3_23"`): the same loop with the exits frozen in
  `research/exits_v3_23.py` (steps of 15/20/20/20/25 %, break-even at the average entry, no
  breakout add), for the comparison;
- **the owner's variants of 2026-12-24** (research, off by default, never the bot's rules):
  `negative_gamma_buys="flow"` lifts the negative-gamma block on a buy at a put range when the
  flow gate is go with `negative_gamma_min_net_usd` of net buying; `reentry_min_stop_points`
  keeps each v3.31 re-entry's stop at least that far from its entry; `runner_to_next_range`
  rests the last exit of a trade without a runner at the near edge of the range after X5's
  (X5's 30-second exception keeps that slice, as it keeps the runner); `time_stop_all` puts the
  owner's time stop on every slice (the first slices of a trade too, the breakout add, the
  pullback slices and the re-entries): at the N-th 30 s close after its fill (the close of the
  fill's bar is the first) a close not beyond the fill price in the trade's favour
  (`reentry.time_stop_due`) closes the slice at that close less a tick, taker, and the build
  ends as at a stop; a slice that closed in its favour at any 30 s close before is free of it.
  The re-entries keep v3.31's own time stop besides;
- **the owner's entry context of 2026-12-24** (research, off by default, `entry_features`):
  `entry_filter` opens a bot decision's trade only when, at its 5-minute close, the trend
  (close vs the session VWAP, in bp, in its favour) is at least `trend_min_bp`, the close is
  beyond the EMA 9 against the trend (the pullback) and the flow gate's net in its favour is at
  least `filter_min_net_usd`; `trend_pullback_setup` is a new entry rule, alongside the bot's or
  alone (`only_trend_pullback`): a 5-minute close with the trend and the pullback arms it, and
  after a 30 s RSI dip a stop entry one tick beyond the last 30 s candle enters once the gate is
  go with `setup_min_net_usd` (`Replay._setup_30s`, the bot's exits after the fill);
- **the owner's 30 s entry on the running candle** (research, `entry_model="live_candle"`, off by
  default; `research/live_candle.py`): a signal at a closed 30 s candle (a v3.31 re-entry's 30 s
  close, the trend-pullback setup's) enters in the *next* candle, read on its 1 s bars: after a
  move against the trade from that candle's open of max(`adverse_frac` x the previous candle's
  range, `adverse_vol_frac` x the median range of the last 20 candles), a stop entry at the
  signal candle's close (either side), no tick added; its stop one tick beyond
  the running low as of the fill; no move against (or no fill) by the candle's close: the signal
  lapses (`arm_candles`, 1), or, with `live_candle_breakout_market`, a market entry at that close
  when the flow is strong and the price has just broken out of a range. The bot's first slices
  enter so too with `live_candle_all` (their stop stays the trade's). With live_candle, an open
  position's stops and resting exits are read second by second in a 30 s bar that reaches a
  stop: the worse order only inside one second. Where a candle has no 1 s bars (spot days, gaps),
  the entry is today's;
- **the touch inside the forming 5-minute candle** (PRD v3.37, #311, `intra_candle=True`; off
  by default here, so the baseline stays the at-the-close rule; the bot's default is on): at each
  30 s bar inside a forming 5-minute candle (not its last), with no arming standing and none yet
  in that candle, its 1 s bars second by second (the 30 s bar where a second is missing) against
  the forming EMA 9 and SMA 20 (`intra_candle.check`, seeded at the 5-minute close): a touch with
  the RSI table on the forming RSI, the strong-trend and lateral tests on the closed candles and
  the gate go (read at that bar's close) arms a re-entry or a pullback slice, entered as the
  re-entries are (from that bar's close, the 30 s entry); the arming lapses at the 5-minute
  close, which cancels an unfilled order. A close across the average against the trade is a
  *repaint* (`ReplayTrade.intra_repaint`, `intra_repaint_filled` when the slice had filled);
  with `intra_confirm` (#319, research, off by default) the touch waits instead: it arms only
  at a later 30 s close inside the same 5-minute candle on the trade's side of the touched
  average's forming value at that close ("close_back"), and beyond the touch bar's close too
  ("close_beyond_touch"; `intra_candle.confirmed`), the rooms and the gate read at that close,
  the 30 s entry from that bar; unconfirmed by the candle's last bar, it lapses;
- **the slice-building variants of #304** (research, off by default, never the bot's rules):
  `breakout_ends_build=False` keeps the build open after the breakout add (variant A);
  `favour_adds` adds a slice on a trend-side pullback to EMA 9 or SMA 20, entered on 30 s as a
  v3.31 re-entry without its RSI table, strong trend or time stop (A); `dca="both"` lets E2-E5
  enter on either side of the previous fill (E, `_BothWaysBuild`); `gate_window="close30"`
  reads the entries' flow gate on the closing 30 s bar alone (D); `slice_cap` caps the slices
  entered in a trade, of every kind. B is `pullback=True` (#222);
- **the five-slice variants of #327** (research, off by default, never the bot's rules):
  `slip_refusal` models the order client's refusal of a stop entry the price passed beyond its
  allowed slip (#216), read `slip_latency_s` after the close; `slip_pct` widens that slip to a
  share of the trigger (B); `between_keeps_build` lets the build survive a 5-minute "close
  between the wall ranges" (C); `favour_until_x1` stretches the zone's favour side to the first
  resting exit (D; with `dca="both"`, A). Every 30 s close that places no slice is tallied by
  what blocked it (`ReplayTrade.blocks_first` before E1, `blocks_next` after it, `blocker`);
- **the fast exit of #309** (research, off by default, never the bot's rules; `second_flow`): a
  slice that has not moved its way, or meets opposing flow, is cut before its structural stop,
  read on the 1 s bars (`Series.flow1s`) from the end of its fill's second. A (`fast_no_progress_s`
  N, `fast_no_progress_bp` x): N s after the fill, an MFE under x bp closes it at that second's
  close less a tick, taker; B (`fast_flow_usd`): in the first `fast_flow_window_s` the decayed net
  aggression against (the meter's scale) at or above it closes it so; C (`fast_tight_bp` y,
  `fast_release_bp` z): a provisional stop y bp from the fill until the MFE reaches z bp (a stop
  order: at it, or the open past it, less a tick); D is A and B together. A fast exit ends the
  build, as a stop does; what follows is the bot's rules. The rule's bar is found at the fill
  (`second_flow.due`, causal) and acted on when the replay reaches it, if the slice is still open:
  that bar is read second by second (stops first, then the fast exits, then the resting exits), a
  trigger inside the fill's own bar is booked at the start of the next. A slice with a second
  missing in its window is read on the 30 s bars (counted): A and B at a 30 s close, C as a stop
  in the bar (before the resting exits);
- **the unified pullback rule and its stops of #313** (research, off by default, never the bot's
  rules): `ema9_rsi_band` reads the EMA 9 RSI test of the re-entries and the pullback slices as a
  band (U1: 50-60, a sell 40-50); `reentry_time_stop=False` drops the re-entries' time stop;
  `reentry_min_stop_bp` floors a re-entry's stop in bp; `stop_atr` floors both kinds' stops at
  `stop_atr_k` x ATR 14 (5 m or 30 s, known when the stop is set) and one tick beyond the 5 m
  touch candle; `us_open` opens new trades only in, or never in, the first `us_open_minutes`
  after the NYSE cash open (`research/market_hours.py`). `U1` and `atr_stops` build the runs;
- **the open blackout of #374** (research, off by default): `open_blackout_minutes` opens no new
  trade within N minutes either side of the Tokyo, Europe and US opens (`research/market_open.py`);
- the constitution: B from the DVOL band at 00:00 (C1), slices of B / 5 (C2; B / 10 on a quiet
  day, #214: a weekend, an NYSE holiday, 24 Dec - 1 Jan, `trading/quiet_days.py`), the day's and the
  week's P&L in BTC on the inverse contract (C3-C5, C8: the books close at 00:00, the trade
  carries over), `close_all_due` at each 30 s close (C3).

The replay only plays the exchange and the clock. **Its assumptions** (each in the report):
- *Fills inside a 30 s bar.* The order of the high and the low is unknown, so the worse is
  assumed: a slice's stop is checked before any resting exit, and a bar that stops a slice fills
  no exit; a slice that fills in a bar that also reaches its stop is stopped in that bar.
- *Entry:* the stop-limit fills at its trigger + one tick (at the open + one tick on a gap), never
  past its limit (4 ticks); a gap past the limit does not fill in that bar. Taker fee.
- *Resting exits* (reduce-only limits) fill when the price trades one tick through them, at their
  limit, maker fee (0 %). One placed on the wrong side of the market (a buy limit above the last
  close for a short) fills at once, as the exchange does: at the last close less one tick, taker
  (`ReplayTrade.taker_exits`); with the guard (#262) it is not placed (`guarded`). Stops, X5,
  the runner's exit and close-alls are market: the bar's close (a stop: its trigger or the
  gapped open) minus one tick, taker fee 0.05 %.
- *The flow gate* is read at the 30 s closes only (the bot reads it every second), from the 30 s
  bar's buy and sell aggression as one flow row (the decay over 15 s half-lives then weighs the
  bars before at 1/4, 1/16...). Where the bars have no aggressor side (Binance spot) the gate and
  the continuation cannot be evaluated: the gate is taken as go and the continuation is off.
- *C10:* the 30 s candles and the flow are fresh by construction; the walls count as fresh up to
  `walls_max_age` (the live limit is 2 minutes, the rebuilt walls are hourly). No macro calendar
  (C9), no kill switch, and `check_order` sees a healthy connection.
- *Sizing:* B = the DVOL band x a fixed collateral / a fixed initial-margin rate (the PRD's
  example: 22,979 USD, 3.09 %): 37-112 K USD notional. P&L is measured in BTC; the collateral
  does not compound.
"""

import bisect
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, Protocol

import numpy as np

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.indicators import IndicatorSet, atr, indicator_set
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE, RangeSettings
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import exits_v3_23
from agentic_daytrade_lab.research.entry_features import (
    Features5m,
    live_net,
    rsi30,
    rsi_dipped,
)
from agentic_daytrade_lab.research.live_candle import (
    LiveFill,
    SecondBars,
    adverse_distance,
    first_stop,
    live_candle_entry,
)
from agentic_daytrade_lab.research.market_hours import in_open_window, near_an_open
from agentic_daytrade_lab.research.second_flow import (
    TIGHT_STOP,
    Due,
    FastRule,
    SecondFlow,
    bar_path,
    fill_second,
    second_path,
)
from agentic_daytrade_lab.research.second_flow import due as fast_due
from agentic_daytrade_lab.research.store import Bars, aggregate
from agentic_daytrade_lab.research.walls_history import Chain, WallsAt, reprice, shifted
from agentic_daytrade_lab.trading import (
    continuation,
    entries,
    exits,
    intra_candle,
    playbook,
    pullback,
    reentry,
)
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    b_in_btc,
    check_order,
    close_all_due,
    day_budget,
    day_limits,
    drawdown_room,
    margin_band,
    slice_amount,
    worst_case_loss,
)
from agentic_daytrade_lab.trading.entries import Build, Direction, SliceSize
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule
from agentic_daytrade_lab.trading.quiet_days import DaySize, QuietDays, SizeReason, day_size

DAY = 86400
WEEK_ANCHOR = 4  # 1970-01-01 was a Thursday: (day + 3) % 7 == 0 is a Monday
THIRTY = timedelta(seconds=30)
FIVE = timedelta(minutes=5)
HISTORY_5M = 576  # the bot's 2 days of 5-minute candles
EPS = 1e-9
SECOND = timedelta(seconds=1)
VOL_CANDLES = 20
"""live_candle: the closed 30 s candles whose median range scales the move against."""
QUIET_DAYS = QuietDays(NYSE_HOLIDAYS)
"""The live defaults (#214): the NYSE holidays and the year-end window 24 Dec - 1 Jan."""


def day_of(day: int) -> date:
    """The UTC date of a day index since 1970."""
    return datetime.fromtimestamp(day * DAY, tz=UTC).date()


# --------------------------------------------------------------------------- inputs


@dataclass(frozen=True)
class ReplayConfig:
    name: str = "the playbook as the bot runs it"
    gate: bool = True
    """The flow gate where the bars have aggression; False: always go (a variant)."""
    continuation: bool = True
    """The trend continuation where the bars have aggression (it needs the flow)."""
    ranks: tuple[int, ...] = (1, 2, 3)
    """The wall ranks traded (#164: all three). A variant may drop some."""
    rules: tuple[Rule, ...] = (Rule.CLOSE_INSIDE, Rule.REJECTION, Rule.PULLBACK)
    sides: tuple[Direction, ...] = ("buy", "sell")
    collateral_usd: float = 22_979.0
    im_rate: float = 0.0309
    walls_max_age: timedelta = timedelta(minutes=90)
    maker_fee: float = 0.0
    taker_fee: float = 0.0005
    tick: float = 0.5
    optimistic: bool = False
    """A bound, not the bot: inside a 30 s bar the resting exits fill first and on a touch, and
    a slice is never stopped in the bar it filled."""
    exits: Literal["per_slice", "steps_v3_23"] = "per_slice"
    """The exits: one per slice with the breakout add (PRD v3.24, #210), or today's rules
    before it, frozen in `exits_v3_23` (the steps of a share of the position)."""
    quiet_size: bool = True
    """Half size on quiet days (PRD v3.25 C2, #214): a slice is B / 10 on a weekend, an NYSE
    holiday and 24 Dec - 1 Jan; False: B / 5 every day (the rules before v3.25)."""
    pullback: bool = False
    """Pullback slices (#222) as live mode would place them (needs the per-slice exits). Live in
    the bot since PRD v3.36 (2026-12-27); off here by default, so the replay's baseline stays
    comparable with the earlier runs: `--pullback-live` turns them on."""
    pullback_rsi: bool = True
    """PRD v3.36: a pullback slice's EMA 9 touch needs the re-entries' RSI table (since U1, PRD
    v3.38: 50-60 for a long, 40-50 for a short; `ema9_rsi_band`), the bot's rule. False: the
    20/12 rule without it (#304 B's runs)."""
    beyond_range: bool = True
    """No exit inside the entry range (PRD v3.28 E4 §5, #246), the bot's rule; False: the exit
    levels as before it (`ExitSettings.beyond_entry_range`, for the comparison)."""
    averages_pullbacks: bool = True
    """PRD v3.30 (#262), the bot's rules: X1-X3 only on the target side of the close, the guard
    on wrong-side exits and the §7 re-entries; False: the rules before it (the comparison)."""
    reentries: Literal["v3.31", "v3.30", "off"] = "v3.31"
    """The §7 re-entries with `averages_pullbacks` (#267): v3.31's rules, v3.30's (#262, the
    comparison), or none (the live config: the exits filter and the guard only)."""
    min_stop_bp: float | None = None
    """A research floor (#231), not the bot's rule: the trade's stop at least this many bp from
    the decision's close (moved away from the price when the swing or the edge is nearer).
    None: the bot's stop as it is."""
    negative_gamma_buys: Literal["off", "flow"] = "off"
    """A research variant (the owner's manual buys of 2026-12-24), not the bot's rule: "flow"
    turns the playbook's "negative gamma: no buys at <put>" (close inside and rejection) into a
    look-to-buy when the flow gate at that 5-minute close is go with a decayed net aggressive
    volume of at least `negative_gamma_min_net_usd`. Needs the aggressor side (the perpetual's
    days): on spot days the block stands. No mirror for sells: the playbook has no block on
    sells at a call range in positive gamma (`playbook.SELL_POSITIVE` is a look-to-sell).
    "off": the bot's rule."""
    negative_gamma_min_net_usd: float = 150_000.0
    """The net aggressive volume (USD, our side less theirs, decayed as the gate reads it) a
    negative-gamma buy needs with `negative_gamma_buys="flow"`."""
    reentry_min_stop_points: float | None = None
    """A research floor for the v3.31 re-entries (`reentries="v3.31"`): each re-entry's own stop
    at least this many points (USD) from its entry trigger, moved away from the price when the
    30 s bar's stop is nearer (v3.31's median was 2.7 bp, under the fees). None: the bot's."""
    runner_to_next_range: bool = False
    """A research variant: the last exit of a trade without a runner (fewer than 5 slices)
    rests at the near edge of the wall range after X5's (the range after the first one beyond
    the trade's own range), not at X5's far edge, and X5's 30-second exception keeps that slice
    open (as it keeps the runner). With no range after X5's, or one the price has passed, the
    bot's X5. A trade with the runner is unchanged: its runner already rides to that range."""
    time_stop_all: int | None = None
    """A research variant (the owner's exits of 2026-12-24), not the bot's rule: every slice is
    closed at market (that close less a tick, taker) at the N-th 30 s close after its fill (the
    close of the fill's bar is the first) when that close is not beyond its fill price in the
    trade's favour (`reentry.time_stop_due`, the re-entries' rule); a 30 s close in its favour
    before then frees the slice of it. The first time stop ends the build, as a stop does.
    None: the bot's (only v3.31's re-entries have a time stop)."""
    entry_filter: bool = False
    """A research filter (the owner's entries of 2026-12-24, `entry_features`): a decision of the
    bot opens its trade only when, at its 5-minute close, the trend is at least `trend_min_bp` in
    its direction, the pullback holds (the close beyond the EMA 9 against the trend, the SMA 20
    too with `pullback_sma20`) and the flow gate's net in its direction (the meter's scale,
    `entry_features.live_net`) is at least `filter_min_net_usd`; otherwise it is skipped. Needs
    the aggressor side: on a bar without it the flow is unknown and the entry is skipped.
    False: the bot's entries."""
    trend_min_bp: float = 50.0
    """The trend the filter and the setup need: (5 m close - session VWAP) / VWAP, in bp, in the
    trade's favour (none in the first hour after the 00:00 UTC VWAP reset)."""
    pullback_sma20: bool = False
    """The pullback also needs the 5 m close beyond the SMA 20 against the trend."""
    filter_min_net_usd: float = 100_000.0
    """The flow gate's net USD in the trade's direction the filter needs (the meter's scale)."""
    trend_pullback_setup: bool = False
    """A research entry rule (the owner's entries of 2026-12-24), alongside the bot's: a closed
    5-minute candle with the trend at least `trend_min_bp` and the pullback arms that side; from
    then, once a 30 s RSI 14 close has dipped to `rsi30_max` (a sell: 100 - it) and the gate is
    go with at least `setup_min_net_usd` of net (the meter's scale), a stop entry one tick beyond
    the last closed 30 s candle's high (a sell: low), its own stop one tick beyond its other
    extreme, at least `min_stop_points` from the trigger, moved to each next 30 s candle while
    those hold and cancelled when they do not. A fill spends the dip: the next slice needs a new
    one. Up to 5 slices (C2's cap, every open slice to its own stop); the bot's exits (the range
    the first fill is in, if any, is the trade's own range; X5 the next one beyond the price).
    A stop or an exit ends the build, as the bot's; a 5-minute close with the trend failed, or
    `arm_minutes` after the arming, disarms it (the build ends). Anywhere, not only at a range:
    `ReplayTrade.location` records where the first slice filled. One trade at a time: while the
    bot's trade is open the setup waits, and the reverse."""
    only_trend_pullback: bool = False
    """With `trend_pullback_setup`: the bot's own decisions open no trade (the setup alone)."""
    rsi30_max: float = 40.0
    setup_min_net_usd: float = 150_000.0
    min_stop_points: float = 40.0
    arm_minutes: int = 30
    entry_model: Literal["closed_bar", "live_candle"] = "closed_bar"
    """The 30 s entry of the v3.31 re-entries and the trend-pullback setup. "closed_bar": a stop
    order placed at the closed candle (today's). "live_candle" (the owner's correction of
    2026-12-26, `research/live_candle.py`): in the next candle, read on 1 s bars, wait for a move
    against the trade, then a stop entry at the signal candle's close (either side, no tick
    added), its stop beyond the running candle's extreme as of the fill; unfilled by the candle's
    close, the signal lapses (`arm_candles`). Needs the 1 s bars (`Series.sec`); a candle without
    them enters as "closed_bar"."""
    adverse_frac: float = 0.25
    """live_candle: the move against is at least this share of the previous 30 s candle's range
    ("usually about 1/4 of the previous candle")..."""
    adverse_vol_frac: float = 0.25
    """...and at least this share of the median range of the last 20 closed 30 s candles ("if
    the previous candle is too small it can be even bigger than the previous candle")."""
    arm_candles: int = 1
    """live_candle: candles an arming works before the signal lapses (the owner: 1, the next
    candle only; more moves it to the following candles, each from its own open)."""
    live_candle_breakout_market: bool = False
    """live_candle, the owner's exception: when the next candle does not go against the trade,
    a market entry at its close if the flow gate is go with at least `breakout_min_net_usd` net
    in the trade's direction (the meter's scale) and the close has just broken out of a ranked
    wall range (beyond its edge by at most the range's width). Off: the signal lapses."""
    breakout_min_net_usd: float = 250_000.0
    live_candle_all: bool = False
    """live_candle: the bot's first slices enter on the running candle too (their stop stays the
    build's); False: they keep today's entry."""
    slice_cap: int | None = None
    """#304, research: at most this many slices entered in a trade, of every kind (the build's,
    the breakout add, pullback slices, re-entries, `favour_adds`). At the cap the build ends
    ("N slices entered (slice cap)") and no other entry is placed. None: the bot's (C2's 5 for
    the build and 5 open for the re-entries and pullback slices)."""
    breakout_ends_build: bool = True
    """#304: the breakout add (E4 §6) ends the build, the bot's rule. False (variant A): the add
    is placed and the build goes on (its DCA slices, and `favour_adds`)."""
    favour_adds: bool = False
    """#304, variant A, research: slices added in the trade's favour on a pullback to the
    averages. At a 5-minute close of a trade with a slice open, no exit at X5 and fewer slices
    entered than `slice_cap` (5 without one): the candle touched EMA 9 or SMA 20 on the trend
    side and closed back beyond it (a long: low <= the average < close), with EMA 9 beyond
    SMA 20 in the trade's favour and the flow gate go. That arms one slice until the next
    5-minute close, entered as a v3.31 re-entry is (a stop at each 30 s close, its own stop one
    tick beyond that 30 s candle, moved each close, cancelled while the gate is no-go), without
    the re-entries' RSI table, strong-trend test or time stop. A re-entry signal at the same
    close takes the slot (one slice a candle). Labelled "-fa<n>". Needs `entry_model` closed_bar
    and the per-slice exits."""
    dca: Literal["against", "both"] = "against"
    """#304: E2-E5's order. "against": the 2026-12-18 DCA rule (only beyond the previous fill
    against the trade). "both" (#304's variant E): a 30 s close in the zone on either side of the
    previous fill places the next slice (the zone, the edge, the stop, the gate and C2 stand).
    **The bot's since 2026-12-27 (PRD v3.40) is "both"**; the replay's default stays "against"
    until #327 lands, so pass `dca="both"` to replay the live rule."""
    gate_window: Literal["decayed", "close30"] = "decayed"
    """#304, variant D: the entries' flow gate (the build's slices, the pullback slices, the
    re-entries, `favour_adds`). "decayed": the last 6 bars decayed with the 15 s half-life (the
    bot's rule as the replay reads it at a 30 s close). "close30": the closing 30 s bar's buy
    and sell aggression alone, equal weights over its 30 s (a gate smoothed over the close)."""
    exit_fee: Literal["taker", "maker"] = "maker"
    """`ExitSettings.exit_fee`: which fee the first exit's "pays the fees" test charges the exit
    side. "maker" (the bot's since PRD v3.35, 2026-12-27): `maker_fee`, as the resting limit
    fills; "taker": v3.34's. Only the test: the P&L charges each fill as it filled."""
    fee_scope: Literal["trade", "slice"] = "slice"
    """`ExitSettings.fee_scope`: the first exit must gain only its own slice's round trip
    ("slice", the bot's since v3.35) or the whole trade's ("trade", v3.34)."""
    first_exit_min_profit: float = 0.0005
    """`ExitSettings.first_exit_min_profit`: what the first exit must gain beyond the fees, of
    the slice's entry price (0.05 %, the bot's since v3.35; 0 in v3.34)."""
    first_exit_averages: bool = True
    """`ExitSettings.first_exit_levels`: the first exit at the nearest fee-paying EMA 9 or
    SMA 20 ("keep the intermediate exits", the bot's since v3.35). False: v3.34's ladder."""
    breakout_add: bool = False
    """`ExitSettings.breakout_add`: the breakout add of #210 (E4 §6, v3.24-v3.34). False: the
    bot's since v3.35 (no add; the build goes on). `breakout_ends_build` matters only with it."""
    wall_ladder: bool = False
    """PRD v3.42 (2026-12-27): the exits after X1-X4 climb the next wall ranges (near edge, wall,
    far edge, then the range after it), the bot's since 2026-12-27. False (the replay's default
    until a study replays it, as `dca`): every one of them at X5, v3.24-v3.41."""
    first_exit_target: Literal["ladder", "edge", "band"] = "ladder"
    """`ExitSettings.first_exit_target` (research, the owner's question of 2026-12-28, never the
    bot's rule): the first exit at the entry range's far edge ("edge") or the nearest VWAP sigma
    band ("band") when it pays the slice's fees and is nearer than the ladder's; "ladder": the
    bot's. `research/first_exit_target.py` runs the variants."""
    first_exit_scope: Literal["far", "all"] = "far"
    """`ExitSettings.first_exit_scope`: "far" only when the ladder's first exit is past X1-X3
    (X4, the wall ladder, X5 or none); "all": every first exit."""
    first_exit_front_atr: float = 0.0
    """`ExitSettings.first_exit_front_atr`: the alternative aimed this many 5-minute ATRs earlier
    (toward the entry)."""
    min_gap_bp: float | None = None
    """A research filter (the owner, 2026-12-26: "the walls 500 USD apart, too short"): no new
    trade when the gap from the entry range's far edge to the next wall range's near edge, at
    the decision, is under this many bp (`ReplayTrade.gap_bp`). None: the bot's entries."""
    fast_no_progress_s: int | None = None
    """#309 A, research: this many seconds after a slice's fill, an MFE under
    `fast_no_progress_bp` closes it at market (that second's close less a tick, taker). None:
    off."""
    fast_no_progress_bp: float = 5.0
    fast_flow_usd: float | None = None
    """#309 B, research: in the first `fast_flow_window_s` after a slice's fill, the decayed net
    aggression against it (USD, the meter's scale, 15 s half-life) at or above this closes it at
    market. None: off."""
    fast_flow_window_s: int = 120
    fast_tight_bp: float | None = None
    """#309 C, research: a provisional stop this many bp from a slice's fill (a stop order) until
    its MFE reaches `fast_release_bp`, for at most `fast_horizon_s`; then the bot's stop alone.
    None: off."""
    fast_release_bp: float = 10.0
    fast_horizon_s: int = 1800

    ema9_rsi_band: tuple[float, float] | None = None
    """#313, the unified pullback rule (U1 of 2026-12-27), research: the EMA 9 RSI test of the
    re-entries and the pullback slices (`reentry.settings_filter`, both read it) as a band
    (lo, hi): a buy needs lo <= RSI <= hi, a sell 100 - hi <= RSI <= 100 - lo. None: the bot's
    band (`ReentrySettings.ema9_buy_rsi`, 50-60 since U1, PRD v3.38). `V3_37_REENTRIES`:
    (65, 100), v3.37's >= 65 / <= 35."""
    reentry_time_stop: bool = False
    """#313: the v3.31 re-entries' time stop at the 3rd 30 s close after the fill
    (`reentry.V3_37.time_stop_candles`). False: none, the bot's since U1 (PRD v3.38)."""
    reentry_min_stop_bp: float | None = 25.0
    """Each re-entry's own stop at least this many bp from its entry trigger
    (`ReentrySettings.min_stop_bp`; 25, the bot's since U1, PRD v3.38). None: no floor, v3.37's
    1-tick stop (and the ATR variants of #313, whose floor replaces it)."""
    pullback_min_stop_bp: float = 25.0
    """#313: `PullbackSettings.min_stop_bp`, the pullback slice's stop at least this many bp from
    its trigger (the bot's 25). The ATR variants set it to 0 (the ATR floor replaces it)."""
    stop_atr: Literal["off", "5m", "30s"] = "off"
    """#313 A, research: the volatility-scaled stop of the re-entries and the pullback slices.
    "5m" / "30s": each one's own stop at least `stop_atr_k` x ATR 14 (Wilder, of the closed 5 m
    candles / 30 s bars known when the stop is set, no look-ahead) from its trigger, and at least
    one tick beyond the 5 m touch candle (the farther of those and the stop it already has).
    "off": the bot's stops (and the bp or point floors above)."""
    stop_atr_k: float = 1.0
    """#313 A: the multiple of the ATR 14 in `stop_atr` (the issue: 0.5, 0.75, 1 on 5 m; 2, 3 on
    30 s)."""
    us_open: Literal["all", "only", "skip"] = "all"
    """#313 B, research: new trades and the NYSE cash open (09:30 New York, from `zoneinfo`, on
    the US trading days: no weekend, no NYSE holiday). "only": a decision opens a trade only when
    its 5-minute close is within `us_open_minutes` after the open (no new trade outside; an open
    trade is managed as usual); "skip": never within them. "all": the bot's."""
    us_open_minutes: int = 15
    """#313 B: the window after the NYSE open `us_open` reads, in minutes."""
    open_blackout_minutes: int = 0
    """#374, research (never the bot's rule): no new trade when the decision's 5-minute close is
    within [open - N, open + N) minutes of the Tokyo (09:00 Asia/Tokyo), Europe (08:00
    Europe/London) or US (09:30 America/New_York) open, each on its own trading days
    (`market_hours.EXCHANGES`). An open trade, its build's slices and its re-entries go on as
    usual. 0: off, the bot's."""
    intra_candle: bool = False
    """PRD v3.37 (#311): the re-entries and the pullback slices also armed by a touch of EMA 9 /
    SMA 20 inside the forming 5-minute candle, read on the 1 s bars (the 30 s bar without them).
    The bot's default since v3.37; off here so the baseline is the at-the-close rule (the
    comparison), `--intra-candle` turns it on. Needs the 1 s bars loaded (`Series.sec`)."""
    intra_confirm: Literal["none", "close_back", "close_beyond_touch"] = "none"
    """#319, research (needs `intra_candle`): a touch inside the forming candle arms only when a
    later 30 s close inside the same 5-minute candle confirms it (`intra_candle.confirmed`):
    "close_back" on the trade's side of the touched average's forming value, "close_beyond_touch"
    that and beyond the touch bar's close in the trade's favour. "none": it arms at the touch
    (v3.37). The entry, the lapse at the 5-minute close, U1's stop and no time stop are
    unchanged."""
    slip_refusal: bool = False
    """#327, research: the order client's rule for a stop entry the price has already passed
    (#216, `execution/client.py`), at the build's slices. The bot places a slice at a 30 s close
    and the order reaches Deribit a moment later: the last price then is read `slip_latency_s`
    into the next bar (the close of that 1 s bar; without 1 s bars, the next 30 s bar's open).
    A new slice whose trigger that price has passed beyond its limit (the allowed slip) is
    refused, journaled and the close used up (`entries.refused`); one passed within its limit
    stays, and fills as the stop-limit does. A move to a passed trigger is skipped: the working
    stop stays where it was. False: the replay places every slice at its close (the earlier
    runs). The re-entries, pullback slices and favour adds are not checked."""
    slip_latency_s: int = 1
    """#327: with `slip_refusal`, the seconds after the 30 s close at which the order meets the
    last price (1-29)."""
    slip_pct: float | None = None
    """#327 B, research: the allowed slip of an entry's stop-limit as a share of its trigger
    (0.0002: 0.02 %), its limit that far past the trigger (never under the bot's 4 ticks). Applies
    to the build's slices, the breakout add and the pullback entries (re-entries, pullback
    slices, favour adds). None: the bot's `EntrySettings.limit_offset_ticks` (4 ticks, 2 USD)."""
    between_keeps_build: bool = False
    """#327 C, research: a 5-minute decision "close between the wall ranges" does not end the
    build (the bot ends it at any 5-minute decision but a look the same way). It still ends on a
    stop, an exit step, the opposite signal, another "nothing" decision, 5 slices and close-all."""
    favour_until_x1: bool = False
    """#327 D, research: once the trade holds a slice, the zone's side in the trade's favour (the
    range's edge, one half-width beyond the border) reaches out to the first exit: the nearest
    resting exit's level (X1, the exits' plan at the last 5-minute close), when it lies beyond
    the edge. No exit resting: the edge. E1's zone, the stop side and every other rule are the
    bot's; the build still ends when the first exit fills. With the DCA order (`dca="against"`)
    a slice in the trade's favour is never placed, so D needs `dca="both"` to add anything."""

    @property
    def fast_rule(self) -> FastRule:
        """#309's rule from the `fast_*` options (`FastRule.on` False: the bot's exits)."""
        return FastRule(
            no_progress_s=self.fast_no_progress_s,
            no_progress_bp=self.fast_no_progress_bp,
            flow_usd=self.fast_flow_usd,
            flow_window_s=self.fast_flow_window_s,
            tight_bp=self.fast_tight_bp,
            release_bp=self.fast_release_bp,
            horizon_s=self.fast_horizon_s,
        )

    def __post_init__(self) -> None:
        if self.fast_no_progress_s is not None and self.fast_no_progress_s < 1:
            raise ValueError(f"fast_no_progress_s must be >= 1, not {self.fast_no_progress_s}")
        if self.fast_flow_usd is not None and self.fast_flow_usd <= 0:
            raise ValueError(f"fast_flow_usd must be > 0, not {self.fast_flow_usd}")
        if self.fast_tight_bp is not None and self.fast_tight_bp <= 0:
            raise ValueError(f"fast_tight_bp must be > 0, not {self.fast_tight_bp}")
        if self.fast_flow_window_s < 1 or self.fast_horizon_s < 1:
            raise ValueError("fast_flow_window_s and fast_horizon_s must be >= 1")
        if self.slice_cap is not None and self.slice_cap < 1:
            raise ValueError(f"slice_cap must be >= 1, not {self.slice_cap}")
        if self.favour_adds and (self.entry_model != "closed_bar" or self.exits != "per_slice"):
            raise ValueError("favour_adds needs entry_model='closed_bar' and exits='per_slice'")
        if self.live_candle_all and self.entry_model != "live_candle":
            raise ValueError("live_candle_all needs entry_model='live_candle'")
        if self.adverse_frac < 0 or self.adverse_vol_frac < 0 or self.arm_candles < 1:
            raise ValueError("adverse_frac and adverse_vol_frac must be >= 0, arm_candles >= 1")
        if self.live_candle_breakout_market and self.entry_model != "live_candle":
            raise ValueError("live_candle_breakout_market needs entry_model='live_candle'")
        if self.time_stop_all is not None and self.time_stop_all < 1:
            raise ValueError(f"time_stop_all must be >= 1, not {self.time_stop_all}")
        if self.only_trend_pullback and not self.trend_pullback_setup:
            raise ValueError("only_trend_pullback needs trend_pullback_setup")
        if self.arm_minutes < 5:
            raise ValueError(f"arm_minutes must be >= 5, not {self.arm_minutes}")
        if self.exits != "per_slice" and any(
            getattr(self, name) != getattr(ReplayConfig, name) for name in V3_35_FIELDS
        ):  # exits_v3_23 has neither switch: one set away from its default would do nothing
            raise ValueError("exit_fee, fee_scope and the first exit's switches need per_slice")
        first_exit = (self.first_exit_target, self.first_exit_scope, self.first_exit_front_atr)
        if self.exits != "per_slice" and first_exit != ("ladder", "far", 0.0):
            raise ValueError("first_exit_target and its options need exits='per_slice'")
        if self.first_exit_front_atr < 0:
            raise ValueError(f"first_exit_front_atr must be >= 0, not {self.first_exit_front_atr}")
        if self.min_stop_points < 0:
            raise ValueError(f"min_stop_points must be >= 0, not {self.min_stop_points}")
        band = self.ema9_rsi_band
        if band is not None and not 0 <= band[0] <= band[1] <= 100:
            raise ValueError(f"ema9_rsi_band must be 0 <= lo <= hi <= 100, not {band}")
        if self.stop_atr_k <= 0 or self.pullback_min_stop_bp < 0:
            raise ValueError("stop_atr_k must be > 0 and pullback_min_stop_bp >= 0")
        if self.us_open_minutes < 1:
            raise ValueError(f"us_open_minutes must be >= 1, not {self.us_open_minutes}")
        if self.us_open != "all" and self.trend_pullback_setup:
            raise ValueError("us_open reads the bot's decisions only, not trend_pullback_setup")
        if self.open_blackout_minutes < 0:
            raise ValueError(
                f"open_blackout_minutes must be >= 0, not {self.open_blackout_minutes}"
            )
        if self.open_blackout_minutes and self.trend_pullback_setup:
            raise ValueError("open_blackout_minutes reads the bot's decisions only, not "
                             "trend_pullback_setup")  # fmt: skip
        if self.intra_confirm != "none" and not self.intra_candle:
            raise ValueError("intra_confirm confirms the touch of intra_candle: it needs it")
        if not 1 <= self.slip_latency_s <= 29:
            raise ValueError(f"slip_latency_s must be 1-29, not {self.slip_latency_s}")
        if self.slip_pct is not None and not 0 < self.slip_pct < 0.01:
            raise ValueError(f"slip_pct must be > 0 and < 0.01 (1 %), not {self.slip_pct}")

    def v3_34(self) -> "ReplayConfig":
        """This config with v3.34's first exit and breakout add (`V3_34`): the old rule, for
        the comparisons with v3.35's."""
        return replace(self, **{name: getattr(V3_34, name) for name in V3_35_FIELDS})

    def changed(self) -> dict[str, Any]:
        """The options set away from their defaults (the name aside): the report's config."""
        base = ReplayConfig()
        return {
            f.name: getattr(self, f.name)
            for f in fields(self)
            if f.name != "name" and getattr(self, f.name) != getattr(base, f.name)
        }


V3_35_FIELDS = (
    "exit_fee",
    "fee_scope",
    "first_exit_min_profit",
    "first_exit_averages",
    "breakout_add",
)
"""The options PRD v3.35 (2026-12-27) changed: the first exit at the averages and no breakout
add. `ReplayConfig`'s defaults are v3.35's, the bot's."""

V3_34 = ReplayConfig(
    exit_fee="taker",
    fee_scope="trade",
    first_exit_min_profit=0.0,
    first_exit_averages=False,
    breakout_add=True,
)
"""The old rule, for the comparisons: the first exit at the first ladder level paying the whole
trade's taker fees, and the breakout add (v3.24-v3.34). The rest is the defaults;
`ReplayConfig.v3_34` applies it to any config."""


U1: dict[str, Any] = {
    "ema9_rsi_band": (50.0, 60.0),
    "reentry_time_stop": False,
    "reentry_min_stop_bp": 25.0,
    "pullback": True,
}
"""#313: the unified pullback rule U1 of 2026-12-27 (the PM's run), as options: the EMA 9 RSI
band 50-60 (a sell 40-50) for the re-entries and the pullback slices, the SMA 20 band 40-60 (the
bot's), no re-entry time stop, each re-entry's stop at least 25 bp from its trigger (the pullback
slices' is already), the pullback slices live. `replace(config, **U1)`. Since PRD v3.38 these
are the defaults but `pullback` (the bot's rules): applied to the defaults it equals
`--pullback-live`."""

V3_37_REENTRIES: dict[str, Any] = {
    "ema9_rsi_band": (65.0, 100.0),
    "reentry_time_stop": True,
    "reentry_min_stop_bp": None,
}
"""The re-entries before U1 (PRD v3.34-v3.37, `reentry.V3_37`), for the comparisons: EMA 9 RSI
>= 65 for a long (<= 35 for a short; also the pullback slices'), the 1-tick 30 s stop, the time
stop at the 3rd 30 s close. `replace(config, **V3_37_REENTRIES)`, `--reentries-v3-37`."""


def atr_stops(config: ReplayConfig, frame: Literal["5m", "30s"], k: float) -> ReplayConfig:
    """#313 A: `config` with the stop at least k x ATR 14 on `frame` and beyond the 5 m touch
    candle in place of the 25 bp minimum (of the re-entries and the pullback slices)."""
    return replace(
        config, stop_atr=frame, stop_atr_k=k, reentry_min_stop_bp=None, pullback_min_stop_bp=0.0
    )


TREND_PULLBACK = "trend pullback"
"""The rule of a trade the `trend_pullback_setup` opened."""
IN_A_RANGE, BETWEEN_RANGES, NO_WALLS = "in a range", "between ranges", "no walls row"

NEGATIVE_GAMMA_FLOW = "allowed by the flow"
"""Appended to a negative-gamma buy's reason when `negative_gamma_buys="flow"` opened it."""


@dataclass(frozen=True)
class Series:
    """30 s bars with their candles, the 5-minute candles and which bar closes each."""

    bars: Bars
    aggressor: np.ndarray
    """Per 30 s bar: the bar has the aggressor side (Deribit's trades), so the flow is known."""
    c30: list[Candle]
    c5: list[Candle]
    five_last: list[int]
    closing: dict[int, int]
    c5_start: list[int]  # epoch seconds
    sec: SecondBars | None = None
    """The perpetual's 1 s bars (`entry_model="live_candle"`); None: not loaded."""
    flow1s: SecondFlow | None = None
    """The 1 s bars with their aggression, read a day at a time (#309's fast exit); None: not
    loaded (every slice on the 30 s path)."""

    @staticmethod
    def of(
        bars: Bars,
        aggressor: np.ndarray,
        sec: SecondBars | None = None,
        flow1s: SecondFlow | None = None,
    ) -> "Series":
        c30 = candles(bars, THIRTY, aggressor)
        five, last = aggregate(bars, FIVE)
        agg5 = np.ones(len(five), dtype=bool)
        if len(five):
            # a 5-minute bar has aggression when its last 30 s bar has
            agg5 = aggressor[np.asarray(last, dtype=np.int64)]
        c5 = candles(five, FIVE, agg5)
        last_l = [int(x) for x in last]
        return Series(
            bars=bars,
            aggressor=aggressor,
            c30=c30,
            c5=c5,
            five_last=last_l,
            closing={k: j for j, k in enumerate(last_l)},
            c5_start=[int(x) for x in five.t],
            sec=sec,
            flow1s=flow1s,
        )


def candles(bars: Bars, interval: timedelta, aggressor: np.ndarray) -> list[Candle]:
    """`Candle`s for the bot's functions. With no aggressor side, the volume is split in half
    (the VWAP and the impulse rule read the total; the flow reads nothing from it)."""
    out: list[Candle] = []
    buy = np.where(aggressor, np.nan_to_num(bars.buy), bars.v / 2)
    sell = np.where(aggressor, np.nan_to_num(bars.sell), bars.v / 2)
    for i in range(len(bars)):
        out.append(
            Candle(
                start=datetime.fromtimestamp(int(bars.t[i]), tz=UTC),
                interval=interval,
                open=float(bars.o[i]),
                high=float(bars.h[i]),
                low=float(bars.low[i]),
                close=float(bars.c[i]),
                buy_volume=float(buy[i]),
                sell_volume=float(sell[i]),
                trades=1,
            )
        )
    return out


def flow_row(end: datetime, buy: float, sell: float) -> FlowRow:
    """One 30 s bar's aggression as a flow row ending at the bar's close (the gate reads only
    the volumes and the end)."""
    return FlowRow(
        time=end - SECOND,
        buy_volume=buy,
        sell_volume=sell,
        delta=buy - sell,
        cvd=0.0,
        trades=0,
        slope_5s=0.0,
        slope_15s=0.0,
        slope_30s=0.0,
        large_threshold=None,
        large_prints=0,
        large_volume=0.0,
        book_ok=False,
        best_bid=None,
        best_ask=None,
        bid_prices=(),
        bid_sizes=(),
        ask_prices=(),
        ask_sizes=(),
        bid_added=0.0,
        bid_pulled=0.0,
        ask_added=0.0,
        ask_pulled=0.0,
        bid_absorption=0.0,
        ask_absorption=0.0,
    )


def spot_walls(rows: Sequence[WallRow], spot: Bars) -> list[WallRow]:
    """The rows in Binance spot terms: each moved by the basis measured at its own snapshot
    (the spot 30 s close known by then - the chain's underlying), never a later price."""
    out = []
    ends = spot.t + spot.seconds
    for row in rows:
        k = int(np.searchsorted(ends, int(row.time.timestamp()), side="right")) - 1
        if row.spot is None or k < 0 or int(row.time.timestamp()) - int(ends[k]) > 600:
            out.append(row)
            continue
        out.append(shifted(row, float(spot.c[k]) - row.spot))
    return out


def next_gap_bp(
    direction: Direction, own: tuple[float, float], row: WallRow | None, price: float
) -> float | None:
    """bp from the entry range's far edge to the next wall range's near edge (X5's, as `aim`
    finds it at `price`), of that far edge; None with no walls row or no next range."""
    if row is None:
        return None
    side: exits.Side = "long" if direction == "buy" else "short"
    x5 = exits.x5_range(exits.wall_ranges(row, side), side, price, own)
    if x5 is None:
        return None
    if side == "long":
        return (x5[0] - own[1]) / own[1] * 1e4
    return (own[0] - x5[1]) / own[0] * 1e4


def dvol_at_midnight(dvol_t: np.ndarray, dvol: np.ndarray, day: int) -> float | None:
    """The DVOL of the hourly candle closed by 00:00 UTC of `day` (C1's daily close)."""
    if len(dvol_t) == 0:
        return None
    k = int(np.searchsorted(dvol_t + 3600, day * DAY, side="right")) - 1
    if k < 0 or day * DAY - int(dvol_t[k]) > 6 * 3600:
        return None
    return float(dvol[k])


# --------------------------------------------------------------------------- the walls


class WallsSource(Protocol):
    """Where the replay reads its walls row at each 30 s close (`row`: the row and whether it
    counts as fresh)."""

    name: str

    def reset(self) -> None: ...

    def row(
        self, k: int, now: datetime, close: float, five: bool
    ) -> tuple[WallRow | None, bool]: ...


class HourlyWalls:
    """The rebuilt hourly rows as they are (moved into spot terms on spot days): the newest row
    stamped by `now`, fresh while it is at most `max_age` old."""

    name = "hourly rows"

    def __init__(self, rows: Sequence[WallRow], max_age: timedelta) -> None:
        self.at = WallsAt(rows, max_age)

    def reset(self) -> None:
        return None

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        r = self.at.at(now)
        return r, self.at.fresh(r, now)


class RepricedWalls:
    """The walls recomputed at each 5-minute close from the last snapshot's chain at the price
    known then (`walls_history.reprice`), in the bars' terms; between closes, the last one.

    `rules` (research, the range-width study): the range rule of each UTC day (its half-widths
    by day type); None: the bot's defaults (`DEFAULT_RANGE_RULE`, PRD E4 §1)."""

    name = "repriced at each 5-minute close"

    def __init__(
        self,
        chains: Sequence[Chain],
        series: "Series",
        spot_days: set[int],
        max_age: timedelta,
        rules: Callable[[date], RangeSettings] | None = None,
    ) -> None:
        self.chains = sorted(chains, key=lambda c: c.time)
        self.times = [c.time for c in self.chains]
        self.ends = series.bars.t + series.bars.seconds
        self.closes = series.bars.c
        self.spot_days = spot_days
        self.max_age = max_age
        self.current: tuple[WallRow | None, bool] = (None, False)
        self.at_k = -1
        self.rules = rules

    def reset(self) -> None:
        self.current = (None, False)
        self.at_k = -1

    def basis(self, chain: Chain) -> float | None:
        """The chain's underlying - the bar close known at its snapshot (None: no bar within
        10 minutes before it)."""
        ts = int(chain.time.timestamp())
        j = int(np.searchsorted(self.ends, ts, side="right")) - 1
        if j < 0 or ts - int(self.ends[j]) > 600:
            return None
        return chain.underlying - float(self.closes[j])

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        if not five and self.at_k >= 0:
            return self.current
        self.at_k = k
        i = bisect.bisect_right(self.times, now) - 1
        if i < 0:
            self.current = (None, False)
            return self.current
        chain = self.chains[i]
        basis = self.basis(chain)
        if basis is None:
            self.current = (None, False)
            return self.current
        rule = DEFAULT_RANGE_RULE if self.rules is None else self.rules(now.astimezone(UTC).date())
        row = reprice(chain, now, close + basis, rule=rule)
        if (int(now.timestamp()) - 1) // DAY in self.spot_days:
            row = shifted(row, -basis)
        fresh = row.reason is None and now - chain.time <= self.max_age
        self.current = (row, fresh)
        return self.current


# --------------------------------------------------------------------------- outputs


@dataclass
class Fill:
    time: datetime
    kind: str  # "entry", "stop", "step 1".."step 5", "close"
    price: float
    usd: float
    pnl_btc: float  # net of this fill's fee (an entry: minus its fee)
    fee_btc: float
    levels: str = ""  # an exit's target: "X1", "X1+X2", "X5", "runner"
    label: str = ""  # the slice it entered or closed ("<trade>-<n>", "-add", "-pb<n>")


@dataclass
class ReplayTrade:
    number: int
    direction: Direction
    decided_at: datetime
    rule: str
    reason: str
    regime: str | None
    rank: int | None
    wall: float | None
    day_type: str | None
    range_low: float
    range_high: float
    stop: float
    stop_reason: str
    aggressor: bool
    walls_time: datetime | None
    fills: list[Fill] = field(default_factory=list)
    ended: str = ""
    closed_at: datetime | None = None
    slices: int = 0
    add: str = ""
    """The breakout add (#210): "" none, "refused", "unfilled", "filled", "stopped"."""
    pb_signals: int = 0
    """Pullback signals (#222) in this trade, and what came of them."""
    pb_refused: int = 0
    pb_unfilled: int = 0
    pb_stops: dict[str, float] = field(default_factory=dict)
    """Each filled pullback slice's label -> its own stop."""
    pb_ended: bool = False
    """A close across SMA 20 ended the setup in this trade."""
    skipped_closes: int = 0
    """5-minute closes before the first exit at which a level was inside the entry range (#246)."""
    trend_skipped: int = 0
    """X1-X3 skipped on the trend side (#262), one per level per 5-minute close."""
    guarded: int = 0
    """Resting exits the guard did not place (#262), one per exit and price."""
    taker_exits: int = 0
    """Resting exits placed on the wrong side of the market: filled at once, as takers."""
    re_signals: int = 0
    """§7 re-entries (#262) signalled, filled, refused, not filled by the next 5-minute close."""
    re_fills: int = 0
    re_refused: int = 0
    re_unfilled: int = 0
    re_stops: dict[str, float] = field(default_factory=dict)
    """Each filled re-entry's label -> its own stop at the fill (v3.31: one tick beyond the 30 s
    entry bar; v3.30: beyond its touch candle)."""
    re_time_stops: int = 0
    """Re-entered slices closed by the time stop (#267)."""
    all_time_stops: int = 0
    """Slices closed by `time_stop_all`, and their P&L in BTC (the exit's fee included)."""
    all_time_stops_btc: float = 0.0
    negative_gamma_flow: bool = False
    """Opened by `negative_gamma_buys="flow"`: a buy the playbook blocks in negative gamma."""
    re_widened: int = 0
    """Filled re-entries whose stop a floor moved away from the price (`reentry_min_stop_bp`, U1's
    25 bp, `reentry_min_stop_points`, `stop_atr`)."""
    runner_goal: float | None = None
    """`runner_to_next_range`: the near edge of the range after X5's where a resting last exit
    filled (None: none did)."""
    location: str = ""
    """Where the trade was entered: in a ranked wall range (either side), between ranges, or no
    walls row: the decision's close (the bot's), the first fill (the setup's)."""
    setup_stops: dict[str, float] = field(default_factory=dict)
    """`trend_pullback_setup`: each filled slice's label -> its own stop."""
    live_delays: dict[str, int] = field(default_factory=dict)
    """`entry_model="live_candle"`: each slice filled on the running candle -> the seconds from
    its arming to its fill (a market breakout entry: not here)."""
    build_ended: str = ""
    """#304: why the build ended (its first reason: a breakout add, a stop, an exit, the next
    5-minute decision, 5 slices...), "" when it had not ended by the trade's close."""
    fa_signals: int = 0
    """`favour_adds` (#304): signals, fills, refusals, and unfilled by the next 5-minute close."""
    fa_fills: int = 0
    fa_refused: int = 0
    fa_unfilled: int = 0
    fa_stops: dict[str, float] = field(default_factory=dict)
    """Each filled favour add's label -> its own stop."""
    fast_exits: dict[str, int] = field(default_factory=dict)
    """#309: slices closed by the fast exit, by rule ("no progress", "opposing flow", "tight
    stop"), and their P&L in BTC (the exit's fee included)."""
    fast_exits_btc: float = 0.0
    intra_armed: dict[str, int] = field(default_factory=dict)
    """`intra_candle` (#311): armings inside the forming candle by kind ("reentry", "pullback"),
    and the slices they filled."""
    intra_fills: dict[str, int] = field(default_factory=dict)
    intra_repaint: int = 0
    """Armings inside the candle whose 5-minute close came back across the average against the
    trade (the touch repainted), and of them those whose slice had filled."""
    intra_repaint_filled: int = 0
    intra_waits: int = 0
    """`intra_confirm` (#319): touches inside the candle that waited for a confirming 30 s close
    (those confirmed are the armings above; the rest lapsed at the 5-minute candle's end)."""
    blocks_first: dict[str, int] = field(default_factory=dict)
    """#327: the build's 30 s closes (and the decision's first gate reading) that placed no slice
    before E1 filled, by what blocked it (`blocker`: the DCA order, the flow gate, outside the
    range and its edge, at or beyond the stop, a refusal by a rule, the slip refusal)."""
    blocks_next: dict[str, int] = field(default_factory=dict)
    """#327: the same after E1 filled: what blocked the next slice."""
    slip_moves: int = 0
    """`slip_refusal` (#327): moves of the working stop skipped, its new trigger passed."""
    slip_late: int = 0
    """`slip_refusal`: new slices whose trigger the price had passed within the allowed slip
    (the client sends them as a limit)."""

    @property
    def side(self) -> int:
        return 1 if self.direction == "buy" else -1

    gap_bp: float | None = None
    """The gap at the decision from the entry range's far edge to the next wall range's near
    edge (X5's), in bp of that far edge (the owner, 2026-12-26); None: no next range."""
    dvol: float | None = None
    """The day's DVOL at 00:00 (the day budget's)."""
    best_btc: float = -math.inf
    """The trade's best P&L while open (BTC): realized so far, net, and the open slices at each
    30 s bar's favourable extreme, before the exit fee (the giveback, 2026-12-26)."""

    @property
    def entries(self) -> list[Fill]:
        return [f for f in self.fills if f.kind == "entry"]

    @property
    def filled_usd(self) -> float:
        return sum(f.usd for f in self.entries)

    @property
    def average_entry(self) -> float | None:
        e = self.entries
        if not e:
            return None
        return sum(f.usd for f in e) / sum(f.usd / f.price for f in e)

    @property
    def entry_time(self) -> datetime:
        e = self.entries
        return e[0].time if e else self.decided_at

    @property
    def pnl_btc(self) -> float:
        return sum(f.pnl_btc for f in self.fills)

    @property
    def gross_btc(self) -> float:
        return sum(f.pnl_btc + f.fee_btc for f in self.fills)

    @property
    def fees_btc(self) -> float:
        return sum(f.fee_btc for f in self.fills)

    def risk_btc(self, config: ConstitutionConfig) -> float:
        """1 R: the loss in BTC if every slice were stopped at the trade's initial stop, one tick
        and the taker fees of both sides included (C2's worst case)."""
        legs = [Leg(f.usd, f.price) for f in self.entries]
        if not legs:
            return math.nan
        fee = config.taker_fee
        own_stops = {**self.pb_stops, **self.re_stops, **self.setup_stops, **self.fa_stops}
        own = [  # a pullback slice (#222) and a re-entry (#262) count to their own stops
            worst_case_loss([Leg(f.usd, f.price)], None, own_stops.get(f.label, self.stop),
                            config)
            for f in self.entries
        ]  # fmt: skip
        return sum(own) + sum(leg.amount * fee / leg.price for leg in legs)

    def r(self, config: ConstitutionConfig) -> float:
        risk = self.risk_btc(config)
        return self.pnl_btc / risk if risk and risk > 0 else math.nan

    @property
    def bp(self) -> float:
        notional = sum(f.usd / f.price for f in self.entries)
        return self.pnl_btc / notional * 1e4 if notional > 0 else math.nan

    @property
    def steps(self) -> set[int]:
        return {int(f.kind.split()[1]) for f in self.fills if f.kind.startswith("step")}


@dataclass
class DayBook:
    day: int
    b_usd: float
    b_btc: float
    dvol: float | None
    start_equity: float
    end_equity: float = 0.0
    c3: bool = False
    """C3's drawdown was reached (or passed) at a 30 s close."""
    c4: bool = False
    """C4's target was reached at a 30 s close."""
    c5: bool = False
    """The week's drawdown (C5) stood reached at a 30 s close of this day."""
    low_pct_b: float = 0.0
    """The day's lowest P&L at a 30 s close, % of B."""
    trades: int = 0
    aggressor: bool = False
    size_factor: float = 1.0
    """The day's slice size (#214): 0.5 on a quiet day (B / 10), else 1."""
    size_reason: SizeReason | None = None

    @property
    def date(self) -> date:
        return day_of(self.day)

    @property
    def pnl_btc(self) -> float:
        return self.end_equity - self.start_equity

    @property
    def pnl_pct_b(self) -> float:
        return self.pnl_btc / self.b_btc * 100 if self.b_btc > 0 else math.nan


@dataclass
class DecisionRecord:
    time: datetime
    action: str
    rule: str | None
    reason: str
    regime: str | None
    rank: int | None
    opened: bool  # it opened a build (no trade was open)


@dataclass
class Run:
    config: ReplayConfig
    trades: list[ReplayTrade]
    days: list[DayBook]
    decisions: list[DecisionRecord]
    counts: dict[str, int] = field(default_factory=dict)
    """The research options' tallies: decisions the entry filter skipped, setups armed..."""

    @property
    def filled(self) -> list[ReplayTrade]:
        return [t for t in self.trades if t.entries]


# --------------------------------------------------------------------------- the replay


@dataclass
class _Open:
    trade: ReplayTrade
    build: Build
    position: exits.Position | None = None
    pending_filled: float = 0.0
    pending_price: float | None = None
    fills_by_label: dict[str, float] = field(default_factory=dict)
    add: entries.Slice | None = None  # the breakout add while it works (one bar)
    pb_state: pullback.State = field(default_factory=pullback.State)  # #222
    pb_check: pullback.Check | reentry.Signal | None = None
    """A pullback slice's or a re-entry's signal (#262) until the next 5-minute close."""
    fa: bool = False
    """`pb_check` is a `favour_adds` signal (#304), entered as a re-entry, labelled "-fa"."""
    pb: entries.Slice | None = None  # its working entry
    re_state: reentry.State = field(default_factory=reentry.State)  # #262
    re_timers: dict[str, datetime] = field(default_factory=dict)
    """#267: each filled re-entry's label -> the 30 s close its time stop reads."""
    all_timers: dict[str, datetime] = field(default_factory=dict)
    """`time_stop_all`: each filled slice's label -> the 30 s close its time stop reads, until
    the slice closes in its favour."""
    guarded: set[tuple[int, float]] = field(default_factory=set)  # (exit step, price) kept
    re_widened: bool = False
    """The working re-entry's stop was moved by a floor (`ReplayTrade.re_widened`)."""
    goal: float | None = None
    """`runner_to_next_range`: the last exit's target at the latest 30 s close, when moved."""
    setup: bool = False
    """Opened by `trend_pullback_setup` (its own entries, not `entries.on_close`)."""
    own: tuple[float, float] | None = None
    """A setup trade's own range: the ranked wall range its first fill was in (None: none)."""
    setup_order: entries.Slice | None = None
    """The setup's working stop entry (one bar: moved or cancelled at the next 30 s close)."""
    pb_live: "_LiveOrder | None" = None
    """`entry_model="live_candle"`: a v3.31 re-entry armed on the running candle."""
    setup_live: "_LiveOrder | None" = None
    """`entry_model="live_candle"`: the setup's entry armed on the running candle."""
    fast_due: dict[str, Due] = field(default_factory=dict)
    """#309: each open slice's label -> when and where its fast exit fires."""
    fast_fired: bool = False
    """A fast exit closed a slice in the bar being replayed (the build ends after it)."""
    intra_seed: intra_candle.Seed | None = None
    """`intra_candle` (#311): the forming 5-minute candle's seed, from the last 5-minute close."""
    intra_arm: reentry.Signal | None = None
    """...the arming inside that candle (kept after its fill, for the repaint count)."""
    intra_arm_filled: bool = False
    intra_wait: "tuple[intra_candle.Touch, float] | None" = None
    """`intra_confirm` (#319): a touch in the forming candle waiting for a confirming 30 s close,
    and the touch bar's close."""

    @property
    def side(self) -> exits.Side:
        return "long" if self.trade.direction == "buy" else "short"

    @property
    def size(self) -> float:
        return 0.0 if self.position is None else self.position.size


@dataclass(frozen=True)
class _ResearchBuild(Build):
    """The bot's `Build` with research switches; `entries` keeps the class through its `replace`
    calls, and every other rule of the build is the bot's.

    `both` (`dca="both"`, #304 E, #327 A): the DCA order lifted, so a 30 s close on either side
    of the previous fill may place the next slice. `favour_to` (`favour_until_x1`, #327 D): the
    zone's side in the trade's favour reaches this price when it lies beyond the edge."""

    both: bool = False
    favour_to: float | None = None

    def beyond_previous_fill(self, price: float) -> bool:
        return True if self.both else super().beyond_previous_fill(price)

    @property
    def zone(self) -> tuple[float, float]:
        low, high = super().zone
        to = self.favour_to
        if to is None:
            return low, high
        return (low, max(high, to)) if self.direction == "buy" else (min(low, to), high)


_BothWaysBuild = _ResearchBuild
"""#304's name for the DCA both ways (`both_ways`)."""


def research_build(build: Build, *, both: bool = False) -> _ResearchBuild:
    """The build as a `_ResearchBuild` (the same fields)."""
    return _ResearchBuild(**{f.name: getattr(build, f.name) for f in fields(Build)}, both=both)


def both_ways(build: Build) -> Build:
    """The build with the DCA order lifted (`dca="both"`)."""
    return research_build(build, both=True)


def blocker(event: entries.Event) -> str | None:
    """#327: what an entries event says blocked a slice at that close, or None (an event that
    blocks nothing: a slice placed or moved, a fill, the gate turning, a cancel)."""
    if event.kind == entries.REFUSED:
        return f"refused by {event.data.get('rule', '?')}"
    if event.kind != entries.NO_SLICE:
        return None
    text = event.reason
    if "(DCA)" in text:
        return BLOCK_DCA
    if "outside the range and its edge" in text:
        return BLOCK_ZONE
    if "at or beyond the trade's stop" in text:
        return BLOCK_STOP
    if "flow gate" in text:
        return BLOCK_GATE
    return "other"


BLOCK_DCA = "the DCA order"
BLOCK_GATE = "the flow gate no-go"
BLOCK_ZONE = "outside the range and its edge"
BLOCK_STOP = "at or beyond the stop"
BLOCK_SLIP = "price passed the trigger beyond the slip"
"""#327: the blockers' names (`blocker`, `ReplayTrade.blocks_first`, `blocks_next`)."""


@dataclass
class _LiveOrder:
    """An entry armed on the running candle (`entry_model="live_candle"`): its size (fixed when
    armed, cut at the fill if C2 needs it) and the candles it has worked."""

    amount: float
    signal_k: int
    """The closed 30 s candle the signal was at: the arming works from the next one."""
    candles: int = 0


@dataclass
class _Arm:
    """`trend_pullback_setup`: the side a 5-minute close armed, and whether the 30 s RSI has
    dipped since the arming or the last fill."""

    direction: Direction
    armed_at: datetime
    dipped: bool = False


class Admit(Protocol):
    """A research filter on the decisions that would open a trade (#237): called at the 5-minute
    close with the decision, its build (the stop is known) and the walls row known then; False
    leaves the decision unopened (recorded with `opened` False). Never the bot's rule."""

    def __call__(self, k: int, decision: Decision, build: Build, row: WallRow | None) -> bool: ...


class Replay:
    def __init__(
        self,
        series: Series,
        walls: WallsSource,
        dvol_t: np.ndarray,
        dvol: np.ndarray,
        config: ReplayConfig | None = None,
        constitution: ConstitutionConfig | None = None,
        admit: Admit | None = None,
    ) -> None:
        self.s = series
        self.admit = admit
        self.walls = walls
        self.dvol_t = dvol_t
        self.dvol = dvol
        self.cfg = config or ReplayConfig()
        self.const = constitution or ConstitutionConfig()
        self.entry_settings = entries.DEFAULT_SETTINGS.model_copy(
            update={"dca_order": self.cfg.dca == "against"}
        )
        self.per_slice = self.cfg.exits == "per_slice"
        self.X: Any = exits if self.per_slice else exits_v3_23
        """The exits' module: the bot's (#210), or today's before it (the comparison)."""
        self.exit_settings: Any = (
            replace(
                exits.DEFAULT_EXIT_SETTINGS,
                taker_fee=self.cfg.taker_fee,
                beyond_entry_range=self.cfg.beyond_range,
                trend_side=self.cfg.averages_pullbacks,
                exit_fee=self.cfg.exit_fee,
                maker_fee=self.cfg.maker_fee,
                fee_scope=self.cfg.fee_scope,
                first_exit_min_profit=self.cfg.first_exit_min_profit,
                first_exit_levels=(exits.X1, exits.X2) if self.cfg.first_exit_averages else (),
                breakout_add=self.cfg.breakout_add,
                wall_ladder=self.cfg.wall_ladder,
                first_exit_target=self.cfg.first_exit_target,
                first_exit_scope=self.cfg.first_exit_scope,
                first_exit_front_atr=self.cfg.first_exit_front_atr,
            )
            if self.per_slice
            else exits_v3_23.DEFAULT_EXIT_SETTINGS
        )
        self.cont_settings = continuation.DEFAULT_CONTINUATION
        rules = self.cfg.reentries
        floor_bp = self.cfg.reentry_min_stop_bp
        self.re_settings = reentry.ReentrySettings(
            enabled=self.cfg.averages_pullbacks and self.per_slice and rules != "off",
            rules="v3.30" if rules == "v3.30" else "v3.31",
            time_stop_candles=(
                reentry.V3_37.time_stop_candles if self.cfg.reentry_time_stop else None
            ),
            min_stop_bp=0.0 if floor_bp is None else floor_bp,  # U1: `reentry.entry_stop`
            # #313's band in place of the bot's, for the re-entries and the pullback slices
            ema9_buy_rsi=self.cfg.ema9_rsi_band or reentry.DEFAULT_REENTRY.ema9_buy_rsi,
        )
        self.pb_settings = pullback.PullbackSettings(
            rsi_table=self.cfg.pullback_rsi, min_stop_bp=self.cfg.pullback_min_stop_bp
        )
        self.atr_stop: list[float | None] = []
        """#313 A: per 30 s bar k, the ATR 14 known at its close (`stop_atr`), else empty."""
        if self.cfg.stop_atr == "30s":
            self.atr_stop = atr(series.c30)
        elif self.cfg.stop_atr == "5m":
            atr5 = atr(series.c5)
            self.atr_stop = [None] * len(series.c30)
            j = -1
            for k in range(len(series.c30)):  # the last 5-minute candle closed by bar k
                while j + 1 < len(series.five_last) and series.five_last[j + 1] <= k:
                    j += 1
                self.atr_stop[k] = atr5[j] if j >= 0 else None
        b = series.bars
        self.t = [int(x) for x in b.t]
        self.o = b.o.tolist()
        self.h = b.h.tolist()
        self.lo = b.low.tolist()
        self.c = b.c.tolist()
        self.buy = np.nan_to_num(b.buy).tolist()
        self.sell = np.nan_to_num(b.sell).tolist()
        self.agg = [bool(x) for x in series.aggressor]
        need = self.cfg.entry_filter or self.cfg.trend_pullback_setup
        self.f5 = Features5m.of(series.c5) if need else None
        self.r30 = rsi30(self.c) if self.cfg.trend_pullback_setup else None
        sec = series.sec
        self.live = self.cfg.entry_model == "live_candle" and sec is not None and len(sec) > 0
        """The owner's live-candle entry, with the 1 s bars to read it on."""
        self.sec_ok = sec is not None and len(sec) > 0
        """The 1 s bars are loaded (`intra_candle` reads them without the live-candle entry)."""
        self._sec_cache: tuple[int, tuple[list[float], ...] | None] = (-1, None)
        self._slip_settings: dict[int, entries.EntrySettings] = {}
        """`slip_pct` (#327 B): the entries' settings by their limit offset in ticks."""
        rule = self.cfg.fast_rule
        self.fast: FastRule | None = rule if rule.on else None
        """#309's fast exit (None: the bot's exits)."""

    # -- state helpers
    def _reset(self) -> None:
        self.open: _Open | None = None
        self.watch: continuation.Watch | None = None
        self.market: exits.Market5m | None = None
        self.realized = 0.0  # BTC, net, cumulative
        self.book: DayBook | None = None
        self.week_start = 0.0
        self.week = -1
        self.trades: list[ReplayTrade] = []
        self.days: list[DayBook] = []
        self.decisions: list[DecisionRecord] = []
        self.fresh = False
        self.walls.reset()
        self.arm: _Arm | None = None
        self.row: WallRow | None = None
        self.counts: dict[str, int] = {}

    def equity(self, price: float) -> float:
        return self.realized + self._open_pnl(price)

    def _open_pnl(self, price: float) -> float:
        op = self.open
        if op is None or op.position is None:
            return 0.0
        sign = 1 if op.side == "long" else -1
        return sum(
            sign * s.size * (1 / s.fill_price - 1 / price) for s in op.position.slices if s.size > 0
        )

    def _new_day(self, k: int) -> None:
        day = self.t[k] // DAY
        price = self.o[k]
        eq = self.equity(price)
        if self.book is not None:
            self.book.end_equity = eq
            self.days.append(self.book)
        dv = dvol_at_midnight(self.dvol_t, self.dvol, day)
        band = margin_band(dv, self.const) if dv is not None else 0.0
        b = day_budget(band, self.cfg.collateral_usd, self.cfg.im_rate)
        size = (
            day_size(day_of(day), QUIET_DAYS, self.const.quiet_day_size)
            if self.cfg.quiet_size
            else DaySize()
        )
        self.book = DayBook(day, b, b_in_btc(b, price), dv, eq, aggressor=self.agg[k],
                            size_factor=size.factor, size_reason=size.reason)  # fmt: skip
        week = (day + 3) // 7  # weeks starting on Monday
        if week != self.week:
            self.week = week
            self.week_start = eq

    def account(self, now: datetime, price: float, walls_age: timedelta) -> AccountState:
        book = self.book
        assert book is not None
        eq = self.equity(price)
        op = self.open
        open_slices = (
            0
            if op is None or op.position is None
            else sum(1 for s in op.position.slices if s.size > EPS)
        )
        return AccountState(
            b=book.b_usd,
            b_btc=book.b_btc,
            day_pnl_btc=eq - book.start_equity,
            week_pnl_btc=eq - self.week_start,
            open_slices=open_slices,
            data_age={"candles_30s": timedelta(0), "walls": walls_age, "flow": timedelta(0)},
            building_trade=op is not None
            and op.build.ended is None
            and (op.position is None or op.position.steps_taken == 0),
            size_factor=book.size_factor,
            size_reason=book.size_reason,
        )

    def _walls_age(self, row: WallRow | None, now: datetime) -> timedelta:
        """C10's walls age: 0 when the row counts as fresh, else past the limit."""
        if row is not None and self.fresh:
            return timedelta(0)
        return timedelta(days=1)

    def context(self, now: datetime, price: float, row: WallRow | None) -> entries.Context:
        state = self.account(now, price, self._walls_age(row, now))
        amount = slice_amount(state.b, self.const, state.size_factor) if state.b > 0 else 0.0
        size = SliceSize(amount, state.size_factor, state.size_reason)
        op = self.open
        held: tuple[tuple[Leg, float], ...] = ()
        if op is not None and op.position is not None:  # outside the build: own stops (#222)
            held = tuple(
                (Leg(s.size, s.fill_price), s.stop)
                for s in op.position.slices
                if s.size > EPS and any(x in s.label for x in ("-pb", "-re", "-add", "-fa"))
            )
        settings = self._entry_settings(price)
        return entries.Context(state, size, settings, self.const, None, held)

    def flow(self, k: int, direction: Direction) -> list[FlowRow]:
        """The flow rows at the close of bar k: the last 6 bars' aggression, or, with no
        aggressor side or the gate off, a row that makes `direction`'s gate go."""
        end = datetime.fromtimestamp(self.t[k] + 30, tz=UTC)
        if not self.cfg.gate or not self.agg[k]:
            buy = 1.0 if direction == "buy" else 0.0
            return [flow_row(end, buy, 1.0 - buy)]
        if self.cfg.gate_window == "close30":  # #304 D: the closing bar alone, no decay
            return [flow_row(end, self.buy[k], self.sell[k])]
        return self.real_flow(k)

    def real_flow(self, k: int) -> list[FlowRow]:
        """The last 6 bars' aggression as flow rows (the gate's 10 half-lives are 150 s)."""
        out = []
        for j in range(max(0, k - 5), k + 1):
            out.append(flow_row(datetime.fromtimestamp(self.t[j] + 30, tz=UTC),
                                self.buy[j], self.sell[j]))  # fmt: skip
        return out

    # -- fills
    def _fill(self, op: _Open, when: datetime, kind: str, price: float, usd: float,
              entry_price: float | None, maker: bool, levels: str = "",
              label: str = "") -> None:  # fmt: skip
        fee_rate = self.cfg.maker_fee if maker else self.cfg.taker_fee
        fee = fee_rate * usd / price
        if entry_price is None:  # an entry
            pnl = -fee
        else:
            sign = 1 if op.side == "long" else -1
            pnl = sign * usd * (1 / entry_price - 1 / price) - fee
        self.realized += pnl
        op.trade.fills.append(Fill(when, kind, price, usd, pnl, fee, levels, label))

    def _exit_fills(self, op: _Open, d: exits.ExitDecision, when: datetime,
                    market_price: float | None, maker: bool) -> None:  # fmt: skip
        """Book an exit decision's steps: at their limit (resting) or at `market_price`."""
        for step in d.steps:
            if step.size <= EPS:
                continue
            price = step.price if market_price is None else market_price
            if op.goal is not None and exits.X5 in step.levels and market_price is None:
                op.trade.runner_goal = op.goal  # the last exit filled at the next range
            for label, usd in step.allocations:
                if usd <= EPS:
                    continue
                self._fill(op, when, f"step {step.step}", price, usd,
                           op.fills_by_label[label], maker, "+".join(step.levels),
                           label)  # fmt: skip

    def _close_all(self, op: _Open, when: datetime, price: float, why: str) -> None:
        pos = op.position
        if pos is not None:
            for s in pos.slices:
                if s.size > EPS:
                    self._fill(op, when, "close", price, s.size, s.fill_price, False, "",
                               s.label)  # fmt: skip
            op.position = replace(pos, slices=tuple(replace(s, size=0.0) for s in pos.slices))
        self._end_build(op, why, when)

    def _best(self, op: _Open, k: int) -> None:
        """The trade's best P&L so far: its fills' net and the open slices at bar k's favourable
        extreme (the giveback, 2026-12-26)."""
        pos = op.position
        if pos is None:
            return
        side = 1 if op.side == "long" else -1
        extreme = self.h[k] if side == 1 else self.lo[k]
        open_btc = sum(
            side * s.size * (1 / s.fill_price - 1 / extreme) for s in pos.slices if s.size > EPS
        )
        op.trade.best_btc = max(op.trade.best_btc, op.trade.pnl_btc + open_btc)

    def _end_build(self, op: _Open, why: str, when: datetime) -> None:
        op.setup_order = None
        op.setup_live = None
        if op.build.ended is None:
            op.build = entries.end_build(op.build, why, when).build
        if not op.trade.ended:
            op.trade.ended = why

    # -- #327: the build's steps, the slip
    def _entry_step(self, op: _Open, step: entries.Step, k: int) -> None:
        """The build after an entries step at bar k's close: the order client's slip refusal on
        its new or moved slice (`slip_refusal`), then each event that placed nothing, tallied
        by what blocked it (before E1 or after it)."""
        build = step.build
        tally = op.trade.blocks_next if build.slices else op.trade.blocks_first
        if self.cfg.slip_refusal:
            build = self._slip(op, op.build.pending, build, k, tally)
        op.build = build
        for event in step.events:
            why = blocker(event)
            if why is not None:
                tally[why] = tally.get(why, 0) + 1

    def _slip(self, op: _Open, before: entries.Slice | None, build: Build, k: int,
              tally: dict[str, int]) -> Build:  # fmt: skip
        """`slip_refusal` (#216 as `execution/client.py` applies it): the working slice against
        the last price when its order reaches the exchange (`_last_after`). A new slice passed
        beyond its limit is refused (the close used up); a move to a passed trigger is skipped."""
        new = build.pending
        if new is None:
            return build
        moved = before is not None and before.number == new.number
        if moved and before is not None and abs(before.trigger - new.trigger) <= EPS:
            return build
        last = self._last_after(k)
        if last is None:
            return build
        side = 1 if build.direction == "buy" else -1
        if side * (last - new.trigger) < 0:  # not passed: the stop-limit rests
            return build
        if moved:
            op.trade.slip_moves += 1
            return replace(build, pending=before)
        if side * (last - new.limit) <= 0:  # within the slip: sent as a limit, fills as a stop
            op.trade.slip_late += 1
            return build
        tally[BLOCK_SLIP] = tally.get(BLOCK_SLIP, 0) + 1
        return entries.refused(build)

    def _last_after(self, k: int) -> float | None:
        """The last price `slip_latency_s` after bar k's close: that 1 s bar's close in bar k+1,
        or bar k+1's open where it has no 1 s bars; None after the data."""
        j = k + 1
        if j >= len(self.c):
            return None
        secs = self._sec_bars(j)
        if secs is not None:
            return float(secs[3][self.cfg.slip_latency_s - 1])
        return float(self.o[j])

    def _entry_settings(self, price: float) -> entries.EntrySettings:
        """The entries' settings at a trigger of `price`: the bot's, or with `slip_pct` (#327 B)
        the limit that share past the trigger (never under the bot's offset)."""
        pct = self.cfg.slip_pct
        base = self.entry_settings
        if pct is None:
            return base
        ticks = max(base.limit_offset_ticks, math.ceil(pct * price / self.cfg.tick - EPS))
        cached = self._slip_settings.get(ticks)
        if cached is None:
            cached = self._slip_settings[ticks] = base.model_copy(
                update={"limit_offset_ticks": ticks}
            )
        return cached

    def _offset(self, price: float) -> float:
        """The limit's distance past a trigger at `price` (USD)."""
        return self._entry_settings(price).limit_offset_ticks * self.cfg.tick

    def _favour_to(self, op: _Open) -> Build:
        """`favour_until_x1` (#327 D): the build with its zone's favour side out to the nearest
        resting exit (the exits' plan at the last 5-minute close); none resting: the edge."""
        build = op.build
        if not isinstance(build, _ResearchBuild):
            return build
        pos = op.position
        to: float | None = None
        if pos is not None and pos.size > EPS and self.market is not None and self.per_slice:
            rest = exits.resting_exits(pos, self.market, self.exit_settings)
            if rest:
                levels = [x.level for x in rest]
                to = min(levels) if build.direction == "buy" else max(levels)
        return build if to == build.favour_to else replace(build, favour_to=to)

    # -- the loop
    def run(self, start: int = 0, end: int | None = None) -> Run:
        self._reset()
        stop_at = len(self.c) if end is None else min(end, len(self.c))
        tick = self.cfg.tick
        for k in range(start, stop_at):
            day = self.t[k] // DAY
            if self.book is None or day != self.book.day:
                self._new_day(k)
            now = datetime.fromtimestamp(self.t[k] + 30, tz=UTC)
            five_close = k in self.s.closing
            row, self.fresh = self.walls.row(k, now, self.c[k], five_close)
            self.row = row
            op = self.open
            stopped = stepped = False
            if op is not None:
                stopped, stepped = self._intrabar(op, k, now)
                self._best(op, k)
            candle = self.s.c30[k]
            if op is not None:
                if stopped:
                    self._end_build(op, "stopped out: a protective stop fired", now)
                if stepped:
                    self._end_build(op, "exit step taken: the build ends", now)
                if op.fast_fired:
                    op.fast_fired = False
                    self._end_build(op, "fast exit (#309): the build ends", now)
                if op.re_timers:
                    self._time_stops(op, k, now)
                if op.all_timers:
                    self._time_stops_all(op, k, now)
                if self._build_capped(op):
                    self._end_build(op, f"{self.cfg.slice_cap} slices entered (slice cap)", now)
                if not op.setup and op.build.ended is None and candle.end > op.build.decided_at:
                    if self.cfg.favour_until_x1:
                        op.build = self._favour_to(op)
                    step = entries.on_close(
                        op.build,
                        candle,
                        flow=self.flow(k, op.build.direction),
                        context=self.context(now, self.c[k], row),
                        now=now,
                        pending_filled=op.pending_filled,
                        pending_price=op.pending_price,
                    )
                    self._entry_step(op, step, k)
                op.pending_filled, op.pending_price = 0.0, None
                if op.add is not None:  # the breakout add works one bar: not filled, cancelled
                    op.trade.add = "unfilled"
                    op.add = None
                if self.per_slice and op.size > EPS and row is not None:
                    self._aim(op, k, row)
                if op.size > EPS and row is not None and k >= 2:
                    self._x5(op, k, now, row)
                if (
                    self.per_slice
                    and not op.setup
                    and op.size > EPS
                    and candle.end > op.build.decided_at
                ):
                    self._breakout_add(op, k, now, row)
                if self.cfg.intra_candle and not five_close and self.open is op:
                    self._intra(op, k, now)  # #311: a touch inside the forming candle arms
                if op.pb_check is not None and self.open is op:
                    self._pb_entry(op, k, now, row)
            five = self.s.closing.get(k)
            if five is not None:
                self._on_5m(five, k, now, row)
            if self.cfg.trend_pullback_setup:
                self._setup_30s(k, now, row)
            op = self.open
            if self.book is not None and (op is not None or self.book.b_btc > 0):
                state = self.account(now, self.c[k], self._walls_age(row, now))
                if op is not None:
                    why = close_all_due(state, now, self.const)
                    if why is not None and op.size > EPS:
                        side = 1 if op.side == "long" else -1
                        self._close_all(op, now, self.c[k] - side * tick, f"close-all: {why}")
                        self.book.c3 = True
                    self._maybe_finish(op, now)
                self._flags(state)
        if self.open is not None:
            k = stop_at - 1
            now = datetime.fromtimestamp(self.t[k] + 30, tz=UTC)
            side = 1 if self.open.side == "long" else -1
            self._close_all(self.open, now, self.c[k] - side * tick, "end of the data")
            self._maybe_finish(self.open, now)
        if self.book is not None:
            self.book.end_equity = self.equity(self.c[stop_at - 1])
            self.days.append(self.book)
        return Run(self.cfg, self.trades, self.days, self.decisions, self.counts)

    def _flags(self, state: AccountState) -> None:
        book = self.book
        if book is None or book.b_btc <= 0:
            return
        lim = day_limits(book.b_btc, self.const)
        pnl = state.day_pnl_btc
        book.c4 = book.c4 or pnl >= lim.daily_target
        book.c3 = book.c3 or pnl <= lim.daily_drawdown
        book.c5 = book.c5 or state.week_pnl_btc <= lim.weekly_drawdown
        book.low_pct_b = min(book.low_pct_b, pnl / book.b_btc * 100)

    def _maybe_finish(self, op: _Open, now: datetime) -> None:
        if (
            op.build.ended is not None
            and op.build.pending is None
            and op.setup_order is None
            and op.setup_live is None
            and op.size <= EPS
        ):
            op.trade.closed_at = now
            op.trade.build_ended = op.build.ended or ""
            if op.position is not None:
                op.trade.slices = len(op.position.slices)
            self.trades.append(op.trade)
            if self.book is not None and op.trade.entries:
                self.book.trades += 1
            self.open = None

    def _intrabar(self, op: _Open, k: int, now: datetime) -> tuple[bool, bool]:
        """The exchange during bar k: stops, resting exits, the working entry. Returns (a stop
        fired, an exit step was taken)."""
        tick = self.cfg.tick
        side = 1 if op.side == "long" else -1
        o, h, lo = self.o[k], self.h[k], self.lo[k]
        adverse = lo if side == 1 else h
        fav = h if side == 1 else lo
        stopped = stepped = False
        secs = self._secs(k)
        fast_secs, fast30 = self._fast_bar(op, k) if op.fast_due else (None, False)
        pos = op.position
        if pos is not None and pos.size > EPS:
            if self.cfg.optimistic:
                stepped = self._resting(op, pos, fav, now, None)
                stopped = self._stops(op, k, now)
            elif fast_secs is not None:  # #309: a fast exit falls in this bar, read by the second
                stopped, stepped = self._position_1s(op, k, fast_secs)
            elif secs is not None and any(
                s.size > EPS and side * (adverse - s.stop) <= 0 for s in pos.slices
            ):  # a stop is reached in this bar: the order of the seconds is known
                stopped, stepped = self._position_1s(op, k, secs)
            else:
                if fast30:  # #309 C on the 30 s path: a stop, before the resting exits
                    self._fast_fire_in(op, k, now, tight=True)
                stopped = self._stops(op, k, now)
                pos = op.position
                if not stopped and pos is not None and pos.size > EPS:
                    stepped = self._resting(op, pos, fav, now, self.c[k - 1] if k else None)
                if fast30:  # A and B on the 30 s path: at the close
                    self._fast_fire_in(op, k, now, tight=False)
        if op.add is not None:
            stopped = self._add_fill(op, k, now) or stopped
        if op.pb is not None:
            stopped = self._pb_fill(op, k, now) or stopped
        if op.setup_order is not None:
            stopped = self._setup_fill(op, k, now) or stopped
        if op.pb_live is not None:
            stopped = self._live_fill(op, k, now, again=True) or stopped
        if op.setup_live is not None:
            stopped = self._live_fill(op, k, now, again=False) or stopped
        pending = op.build.pending
        if (
            pending is not None
            and op.build.ended is None
            and self.cfg.live_candle_all
            and secs is not None
        ):
            stopped = self._live_first(op, k, now, pending, secs) or stopped
        elif pending is not None and op.build.ended is None:
            trig, limit = pending.trigger, pending.limit
            if side * (fav - trig) >= 0:
                price = (o if side * (o - trig) >= 0 else trig) + side * tick
                if side * (price - limit) > 0:
                    price = limit if side * (adverse - limit) <= 0 else math.nan
                if math.isfinite(price):
                    label = f"{op.trade.number}-{pending.number}"
                    usd = pending.amount
                    new = self.X.Slice(label, price, usd, usd, pending.stop)
                    op.fills_by_label[label] = price
                    self._fill(op, now, "entry", price, usd, None, False, "", label)
                    if op.position is None and self.per_slice:  # the entry range (#246)
                        own = (op.build.range_low, op.build.range_high)
                        op.position = exits.Position(op.side, (new,), entry_range=own)
                    elif op.position is None:
                        op.position = self.X.Position(side=op.side, slices=(new,))
                    else:
                        op.position = replace(op.position, slices=(*op.position.slices, new))
                    op.pending_filled, op.pending_price = usd, price
                    # the worse order: a bar that also reaches the stop stops the new slice
                    if not self.cfg.optimistic and side * (adverse - pending.stop) <= 0:
                        sp = pending.stop - side * tick
                        self._fill(op, now, "stop", sp, usd, price, False, "", label)
                        kept = tuple(
                            replace(s, size=0.0) if s.label == label else s
                            for s in op.position.slices
                        )
                        op.position = replace(op.position, slices=kept)
                        stopped = True
                    else:
                        self._arm_time_stop(op, label, now)
        return stopped, stepped

    def _stops(self, op: _Open, k: int, now: datetime,
               bar: tuple[float, float, float] | None = None) -> bool:  # fmt: skip
        """Each open slice's stop on the exchange: filled at its trigger (the open on a gap) less
        one tick, taker. `bar`: one second's (open, high, low) in place of bar k's."""
        pos = op.position
        if pos is None:
            return False
        tick = self.cfg.tick
        side = 1 if op.side == "long" else -1
        o, h, lo = bar if bar is not None else (self.o[k], self.h[k], self.lo[k])
        adverse = lo if side == 1 else h
        stopped = False
        slices = list(pos.slices)
        for i, s in enumerate(slices):
            if s.size <= EPS or side * (adverse - s.stop) > 0:
                continue
            price = (o if side * (o - s.stop) <= 0 else s.stop) - side * tick
            self._fill(op, now, "stop", price, s.size, s.fill_price, False, "", s.label)
            slices[i] = replace(s, size=0.0)
            stopped = True
            if s.label.endswith("-add"):
                op.trade.add = "stopped"
        op.position = replace(pos, slices=tuple(slices))
        return stopped

    def _resting(self, op: _Open, pos: exits.Position, fav: float, now: datetime,
                 last: float | None, guard_close: float | None = None) -> bool:  # fmt: skip
        """The resting exits (`exits.on_touch`): filled when the price trades one tick through
        them (on a touch with `optimistic`), at their limit, maker. `last` is the close they
        were placed at: one on its wrong side fills at once at it less a tick, taker (the
        exchange), or, with the guard (#262), is not placed."""
        if self.market is None:
            return False
        side = 1 if op.side == "long" else -1
        stepped = False
        if self.per_slice and last is not None:
            if self.cfg.averages_pullbacks:
                for o in exits.resting_exits(pos, self.market, self.exit_settings):
                    if (
                        exits.wrong_side(op.side, o.price, last)
                        and (o.step, o.price) not in op.guarded
                    ):
                        op.guarded.add((o.step, o.price))
                        op.trade.guarded += 1
            else:
                for _ in range(len(pos.slices) + 1):  # each new plan may place another one
                    d = exits.on_touch(pos, self.market, last, now, self.exit_settings)
                    if not d.steps:
                        break
                    op.trade.taker_exits += sum(len(st.allocations) for st in d.steps)
                    self._exit_fills(op, d, now, last - side * self.cfg.tick, False)
                    op.position = pos = d.position
                    stepped = True
                    if pos.size <= EPS:
                        return True
        through = fav if self.cfg.optimistic else fav - side * self.cfg.tick
        at = last if guard_close is None else guard_close
        guard = at if self.per_slice and self.cfg.averages_pullbacks else None
        if self.per_slice:
            d = exits.on_touch(pos, self.market, through, now, self.exit_settings, guard)
        else:
            d = self.X.on_touch(pos, self.market, through, now, self.exit_settings)
        if d.steps:
            self._exit_fills(op, d, now, None, True)
        op.position = d.position
        return stepped or bool(d.steps)

    def _x5(self, op: _Open, k: int, now: datetime, row: WallRow) -> None:
        pos = op.position
        assert pos is not None
        recent = self.s.c30[k - 2 : k + 1]
        if recent[0].end != recent[1].start or recent[1].end != recent[2].start:
            return
        ranges = self.X.wall_ranges(row, op.side)
        own = self._own(op)
        settings = self.exit_settings
        if self.per_slice and op.goal is not None:  # the last exit rides to the next range
            if len(pos.open_slices) <= 1:
                return
            settings = replace(settings, runner_slices=len(pos.entered))  # kept as a runner
        d = self.X.on_close_30s(pos, recent, ranges, settings, own)
        if not d.steps:
            return
        side = 1 if op.side == "long" else -1
        self._exit_fills(op, d, now, self.c[k] - side * self.cfg.tick, False)
        op.position = d.position
        self._end_build(op, "exit step taken (X5): the build ends", now)

    # -- the breakout add (#210)
    def _aim(self, op: _Open, k: int, row: WallRow) -> None:
        """X5 and the range after it at this close (the last exit rests at X5's far edge)."""
        assert op.position is not None
        own = self._own(op)
        ranges = exits.wall_ranges(row, op.side)
        op.position = exits.aim(op.position, ranges, own, self.c[k])
        if self.cfg.runner_to_next_range:
            op.position = self._next_range(op, ranges, own, self.c[k])

    def _own(self, op: _Open) -> tuple[float, float] | None:
        """The trade's own range for the exits: its decision's range (the bot's), or the range
        a setup trade's first fill was in (None: between ranges)."""
        return op.own if op.setup else (op.build.range_low, op.build.range_high)

    def _next_range(self, op: _Open, ranges: Sequence[tuple[float, float]],
                    own: tuple[float, float] | None, price: float) -> exits.Position:  # fmt: skip
        """`runner_to_next_range`: X5 stretched so its far edge, where the last exit rests, is
        the near edge of the range after the first one beyond the trade's own range."""
        pos = op.position
        assert pos is not None
        op.goal = None
        if pos.x5 is None or exits.has_runner(pos, self.exit_settings):
            return pos
        side = 1 if pos.side == "long" else -1
        first = exits.x5_range(ranges, pos.side, pos.average_entry, own)
        after = None if first is None else exits.runner_range(ranges, pos.side, first)
        if after is None:
            return pos
        goal = after[0] if side == 1 else after[1]
        if side * (goal - price) <= 0:  # the price is there or past it: the bot's X5
            return pos
        op.goal = goal
        x5 = (pos.x5[0], goal) if side == 1 else (goal, pos.x5[1])
        return replace(pos, x5=x5)

    def _breakout_add(self, op: _Open, k: int, now: datetime, row: WallRow | None) -> None:
        """A 1-slice trade's close outside its range in its favour: the build ends and one more
        slice works for one bar, a stop entry at the close (as the bot's `_breakout_add`)."""
        pos = op.position
        if pos is None:
            return
        candle = self.s.c30[k]
        low, high = op.build.range_low, op.build.range_high
        add = exits.breakout_add(pos, candle, low, high, self.exit_settings)
        if add is None:
            return
        if self.cfg.breakout_ends_build:
            self._end_build(op, "breakout add: the build ends", now)
        op.position = pos = replace(pos, added=True)
        if self._capped(op, working=self._working(op)):
            op.trade.add = "refused"
            self._count("slice cap: breakout adds not placed")
            return
        context = self.context(now, self.c[k], row)
        size = context.size.amount
        verdict = check_order(
            context.account,
            Order(Intent.ENTRY, slices=1, amount=size, has_stop=True),
            now,
            self.const,
        )
        fee = self.cfg.taker_fee
        room = drawdown_room(context.account, self.const)
        base = sum(
            worst_case_loss([Leg(s.size, s.fill_price)], None, s.stop, self.const, fee)
            for s in pos.slices
            if s.size > EPS
        )
        per_usd = worst_case_loss([], Leg(1.0, add.trigger), add.stop, self.const, fee)
        step = self.const.contract_usd
        fits = (room - base) / per_usd if per_usd > 0 else 0.0
        amount = min(size, math.floor(max(fits, 0.0) / step + EPS) * step)
        if isinstance(verdict, Refused) or amount < step:
            op.trade.add = "refused"
            return
        offset = self._offset(add.trigger)
        side = 1 if op.side == "long" else -1
        op.add = entries.Slice(0, add.trigger, add.trigger + side * offset, add.stop, amount, now)
        op.trade.add = "placed"

    def _add_fill(self, op: _Open, k: int, now: datetime) -> bool:
        """The add's stop entry in bar k, as a slice's (trigger + a tick, capped by its limit,
        stopped in the same bar on the worse order). True when it was stopped in the bar."""
        add, pos = op.add, op.position
        assert add is not None and pos is not None
        tick = self.cfg.tick
        side = 1 if op.side == "long" else -1
        o, h, lo = self.o[k], self.h[k], self.lo[k]
        fav, adverse = (h, lo) if side == 1 else (lo, h)
        if side * (fav - add.trigger) < 0:
            return False
        price = (o if side * (o - add.trigger) >= 0 else add.trigger) + side * tick
        if side * (price - add.limit) > 0:
            if side * (adverse - add.limit) > 0:
                return False  # gapped past its limit: no fill
            price = add.limit
        label = f"{op.trade.number}-add"
        op.add = None
        op.fills_by_label[label] = price
        self._fill(op, now, "entry", price, add.amount, None, False, "", label)
        op.position = replace(
            pos, slices=(*pos.slices, exits.Slice(label, price, add.amount, add.amount, add.stop))
        )
        op.trade.add = "filled"
        if not self.cfg.optimistic and side * (adverse - add.stop) <= 0:
            self._fill(op, now, "stop", add.stop - side * tick, add.amount, price, False, "", label)
            kept = tuple(replace(s, size=0.0) if s.label == label else s
                         for s in op.position.slices)  # fmt: skip
            op.position = replace(op.position, slices=kept)
            op.trade.add = "stopped"
            return True
        self._arm_time_stop(op, label, now)
        return False

    # -- pullback slices (#222)
    def _pb_5m(self, ind: IndicatorSet, k: int, now: datetime, row: WallRow | None) -> None:
        """At a 5-minute close: an unfilled pullback entry is cancelled; the detector reads the
        close of the open trade; a signal places its entry at the close (as the bot's live
        mode)."""
        op = self.open
        if op is None:
            return
        armed_30s = isinstance(op.pb_check, reentry.Signal) and op.pb_check.on_30s
        if op.pb is not None or armed_30s:
            if op.fa:
                op.trade.fa_unfilled += 1
            elif _is_re(op.pb_check):
                op.trade.re_unfilled += 1
            else:
                op.trade.pb_unfilled += 1
        self._intra_close(op, ind)
        op.pb, op.pb_check, op.pb_live, op.fa = None, None, None, False
        pos = op.position
        if pos is None or not ind.candles:
            return
        if self.cfg.intra_candle:
            close = ind.candles[-1].close
            op.intra_seed = intra_candle.seed_at(
                ind, op.trade.direction, in_range=pullback.in_a_wall_range(close, row),
                settings=self.re_settings, pullback_settings=self.pb_settings,
            )  # fmt: skip
        armed = self._re_5m(op, ind, k, now, row)
        if not armed and self.cfg.favour_adds:
            armed = self._fa_5m(op, ind, k, now)
        if not self.cfg.pullback:
            return
        i = len(ind.candles) - 1
        inside = pullback.in_a_wall_range(ind.candles[i].close, row)
        settings = self.pb_settings
        reading = pullback.reading_at(ind, i, inside, settings)
        if reading is None:
            return
        direction = op.trade.direction
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        open_n = len(pos.entered)  # a trade is up to 5 slices entered (C2)
        op.pb_state, check = pullback.assess(
            op.pb_state, reading, direction, filled=open_n, gate=gate.go, settings=settings,
            rsi_settings=self.re_settings,  # v3.36: the re-entries' RSI band, as the bot
        )  # fmt: skip
        if check.ended:
            op.trade.pb_ended = True
        if not check.fired:
            return
        op.trade.pb_signals += 1
        if armed:  # one slice, not two: the re-entry takes it (#262)
            return
        op.pb_check = check
        self._pb_entry(op, k, now, row)

    def _fa_5m(self, op: _Open, ind: IndicatorSet, k: int, now: datetime) -> bool:
        """`favour_adds` (#304) at a 5-minute close: a trend-side touch of EMA 9 or SMA 20 closed
        back beyond it, EMA 9 beyond SMA 20 in the trade's favour, the gate go, a slice open, no
        exit at X5, fewer slices than the cap: armed for the next 30 s closes. True when armed."""
        pos = op.position
        if pos is None or pos.size <= EPS or exits.reached_x5(pos.used):
            return False
        cap = self.cfg.slice_cap or self.entry_settings.max_slices
        if len(pos.entered) + self._working(op) >= cap:
            return False
        i = len(ind.candles) - 1
        c, ema, sma = ind.candles[i], ind.ema9[i], ind.sma20[i]
        if ema is None or sma is None:
            return False
        direction = op.trade.direction
        buy = direction == "buy"
        if (ema <= sma + EPS) if buy else (ema >= sma - EPS):
            return False  # no trend in the trade's favour
        touch = favour_touch(direction, c, ema, sma)
        if touch is None:
            return False
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        if not gate.go:
            return False
        name, level = touch
        stop = reentry.reentry_stop(direction, c.high, c.low, self.cfg.tick)
        why = f"favour add at {name} {level:,.1f} (#304)"
        op.pb_check = reentry.Signal(direction, name, level, c.end, c.open, c.high, c.low,
                                     c.close, ind.rsi14[i], stop, why, on_30s=True)  # fmt: skip
        op.fa = True
        op.trade.fa_signals += 1
        return True

    def _re_5m(self, op: _Open, ind: IndicatorSet, k: int, now: datetime,
               row: WallRow | None) -> bool:  # fmt: skip
        """§7 at a 5-minute close: `reentry.assess`; a v3.31 signal arms the entry for the next
        30 s closes (#267), a v3.30 one places it at the close (`_pb_entry`, as the bot's, #262).
        True when it is armed."""
        pos = op.position
        if not self.re_settings.enabled or pos is None or pos.size <= EPS:
            return False
        direction = op.trade.direction
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        working = 1 if op.build.pending is not None and op.build.ended is None else 0
        op.re_state, check = reentry.assess(
            op.re_state, ind, len(ind.candles) - 1, direction, since=op.build.decided_at,
            open_slices=len(pos.open_slices), working=working, gate=gate.go,
            settings=self.re_settings,
            x5_taken=exits.reached_x5(pos.used), x5=pos.x5,
        )  # fmt: skip
        if check.signal is None:
            return False
        op.trade.re_signals += 1
        op.pb_check, op.fa = check.signal, False
        if check.signal.on_30s:  # never at the 5-minute close: from the next 30 s close
            return True
        self._pb_entry(op, k, now, row)
        return op.pb_check is not None

    def _pb_entry(self, op: _Open, k: int, now: datetime, row: WallRow | None) -> None:
        """The pullback entry at the close of bar k: placed, moved, or cancelled (gate no-go,
        beyond X5, no room)."""
        check, pos = op.pb_check, op.position
        if check is None or pos is None or pos.size <= EPS:
            op.pb = op.pb_live = None
            return
        direction = op.trade.direction
        price = self.c[k]
        side = 1 if direction == "buy" else -1
        limit = price + side * self._offset(price)
        again = _is_re(check)  # a re-entry: v3.31 30 s stop, v3.30 fixed
        if isinstance(check, reentry.Signal) and again:
            stop = reentry.entry_stop(check, self.h[k], self.lo[k], self.re_settings, trigger=price)
            raw = (
                reentry.reentry_stop(direction, self.h[k], self.lo[k], self.cfg.tick)
                if check.on_30s
                else check.stop
            )  # the 30 s bar's stop before any floor (U1's bp included)
            stop, widened = self._reentry_floor(direction, price, stop, k, check)
            op.re_widened = widened or stop != raw
            if check.on_30s and exits.reached_x5(pos.used):  # X5 taken since it armed: no re-entry
                op.pb = op.pb_live = op.pb_check = None
                return
        elif isinstance(check, reentry.Signal):  # #311: a pullback slice armed inside the candle
            extreme = self.lo[k] if direction == "buy" else self.h[k]  # the 30 s entry bar's
            stop = pullback.pullback_stop(direction, extreme, price, self.pb_settings)
            stop, _ = self._atr_floor(direction, price, stop, k, None)
        else:
            stop = pullback.pullback_stop(direction, check.extreme, price, self.pb_settings)
            stop, _ = self._atr_floor(direction, price, stop, k, None)
        working = self._working(op)
        if self._capped(op, working=working):
            op.pb = op.pb_live = None  # the cap: nothing placed; the signal stands
            return
        open_n = len(pos.open_slices if again else pos.entered)
        most = self.re_settings.max_slices if again else pullback.DEFAULT_PULLBACK.max_slices
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        if (
            open_n + working >= most
            or not gate.go
            or not pullback.within_bounds(direction, price, pos.x5)
            or (again and not reentry.safe_trigger(direction, price, stop))
        ):
            op.pb = op.pb_live = None  # cancelled; the signal stands until the next 5-minute close
            return
        context = self.context(now, price, row)
        held = tuple((Leg(s.size, s.fill_price), s.stop) for s in pos.slices if s.size > EPS)
        size = context.size.amount
        intent = Intent.REENTRY if again else Intent.ENTRY
        amount, refused = pullback.slice_amount(
            context.account, held, price, stop, size, self.const, None, now, intent
        )
        if refused is not None:
            if op.pb is None and op.pb_live is None:
                if op.fa:
                    op.trade.fa_refused += 1
                elif again:
                    op.trade.re_refused += 1
                else:
                    op.trade.pb_refused += 1
                op.pb_check = None  # a refusal spends the signal
            op.pb = op.pb_live = None
            return
        if op.pb is not None and amount < op.pb.amount - EPS:
            op.pb = op.pb_live = None
            return
        on_30s = isinstance(check, reentry.Signal) and check.on_30s
        if again and on_30s and self._secs(k + 1) is not None:
            # the owner's entry: armed on the next candle, read on its 1 s bars (`_live_fill`)
            live = op.pb_live
            if live is not None and amount < live.amount - EPS:
                op.pb_live = None
                return
            if live is None:
                op.pb_live = _LiveOrder(amount, k)
                self._count("live candle: re-entries armed")
            op.pb = None
            return
        op.pb = entries.Slice(0, price, limit, stop, amount if op.pb is None else op.pb.amount, now)

    def _intra_rooms(self, op: _Open, pos: exits.Position) -> tuple[str | None, str | None]:
        """Why a re-entry / a pullback slice may not arm inside the candle now (the at-close
        rules' own checks), or None for each."""
        re_room: str | None = None
        if not self.re_settings.enabled or self.re_settings.rules != "v3.31":
            re_room = "re-entries off"
        elif not pos.open_slices:
            re_room = "no slice open"
        elif len(pos.open_slices) + self._working(op) >= self.re_settings.max_slices:
            re_room = f"{self.re_settings.max_slices} slices"
        elif exits.reached_x5(pos.used):
            re_room = "after X5"
        pb_room: str | None = None
        if not self.cfg.pullback:
            pb_room = "pullback slices off"
        elif op.pb_state.ended is not None:
            pb_room = "setup ended"
        elif len(pos.entered) >= self.pb_settings.max_slices:
            pb_room = f"{self.pb_settings.max_slices} slices"
        if self._capped(op, working=self._working(op)):
            re_room = pb_room = "slice cap"
        return re_room, pb_room

    def _intra(self, op: _Open, k: int, now: datetime) -> None:
        """`intra_candle` (#311) in bar k, inside the forming 5-minute candle: its 1 s bars in
        order (the 30 s bar when one is missing) against the forming averages; the first touch
        that passes, with the gate go at the bar's close, arms (`op.pb_check`); `_pb_entry` then
        places the 30 s entry at this bar's close, as a re-entry's."""
        seed, pos = op.intra_seed, op.position
        if seed is None or pos is None or pos.size <= EPS:
            return
        if op.pb_check is not None or op.pb is not None or op.pb_live is not None:
            return
        start = datetime.fromtimestamp(self.t[k], tz=UTC)
        if start < seed.start or start + THIRTY >= seed.end:
            return
        if op.intra_arm is not None and op.intra_arm.time == seed.start:
            return  # once a candle
        re_room, pb_room = self._intra_rooms(op, pos)
        if re_room is not None and pb_room is not None:
            return
        if op.intra_wait is not None:
            self._intra_confirm(op, k, now, re_room, pb_room)
            return
        buy = op.trade.direction == "buy"
        secs = self._sec_bars(k)
        bars = (
            list(zip(secs[0], secs[1], secs[2], strict=True))
            if secs is not None
            else [(self.o[k], self.h[k], self.lo[k])]
        )
        found: tuple[int, intra_candle.Touch] | None = None
        for second, (o, h, lo) in enumerate(bars):
            touch = intra_candle.check(
                seed, o, lo if buy else h, reentry_room=re_room, pullback_room=pb_room,
                x5=pos.x5, settings=self.re_settings, pullback_settings=self.pb_settings,
            ).touch  # fmt: skip
            if touch is not None:
                found = (second, touch)
                break
        if found is None:
            return
        j, touch = found
        if self.cfg.intra_confirm != "none":  # #319: wait for a later 30 s close
            op.intra_wait = (touch, self.c[k])
            op.trade.intra_waits += 1
            return
        direction = op.trade.direction
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        if not gate.go:
            self._count("intra-candle: a touch with the gate no-go")
            return
        self._intra_arm(op, touch, seed, self._at(k, j) if secs is not None else now)

    def _intra_confirm(
        self, op: _Open, k: int, now: datetime, re_room: str | None, pb_room: str | None
    ) -> None:
        """#319: bar k's close against the touch waiting in this candle (`op.intra_wait`). A
        close that confirms it (`intra_candle.confirmed`), with room for its kind and the gate
        go at that close, arms it now; otherwise it waits for the next bar (no look-ahead: the
        touch came from an earlier bar, the entry is from this bar's close on)."""
        seed, wait = op.intra_seed, op.intra_wait
        if seed is None or wait is None:
            return
        touch, touch_close = wait
        if not intra_candle.confirmed(
            seed, touch.level, self.c[k], touch_close, self.cfg.intra_confirm
        ):
            return
        if (re_room if touch.kind == "reentry" else pb_room) is not None:
            self._count("intra-candle: a confirming close with no room")
            return
        direction = op.trade.direction
        gate = entries.flow_gate(self.flow(k, direction), direction, now, self.entry_settings)
        if not gate.go:
            self._count("intra-candle: a confirming close with the gate no-go")
            return
        op.intra_wait = None
        self._intra_arm(op, touch, seed, now)

    def _intra_arm(
        self, op: _Open, touch: intra_candle.Touch, seed: intra_candle.Seed, armed_at: datetime
    ) -> None:
        """The arming inside the candle (#311): `op.pb_check`, entered by `_pb_entry`."""
        signal = intra_candle.to_signal(touch, seed, armed_at, self.cfg.tick)
        op.pb_check, op.fa = signal, False
        op.intra_arm, op.intra_arm_filled = signal, False
        armed = op.trade.intra_armed
        armed[touch.kind] = armed.get(touch.kind, 0) + 1
        if touch.kind == "reentry":
            op.trade.re_signals += 1
        else:
            op.trade.pb_signals += 1

    def _intra_filled(self, op: _Open) -> None:
        """The slice the arming inside the candle placed filled (#311)."""
        arm = op.pb_check
        if isinstance(arm, reentry.Signal) and arm.intra:
            op.intra_arm_filled = True
            fills = op.trade.intra_fills
            fills[arm.kind] = fills.get(arm.kind, 0) + 1

    def _intra_close(self, op: _Open, ind: IndicatorSet) -> None:
        """At the 5-minute close ending an arming inside the candle (#311): a close back across
        its average against the trade is a repaint (the unfilled order is cancelled by the
        caller, as every arming lapses there)."""
        if op.intra_wait is not None:
            self._count("intra-candle: touches unconfirmed at the 5-minute close (lapsed)")
        op.intra_wait = None
        arm, op.intra_arm = op.intra_arm, None
        if arm is None or not ind.candles or ind.candles[-1].end != arm.time + FIVE:
            return
        i = len(ind.candles) - 1
        average = ind.ema9[i] if arm.level == reentry.EMA9 else ind.sma20[i]
        if average is None:
            return
        if intra_candle.closed_across(arm.direction, ind.candles[i].close, average):
            op.trade.intra_repaint += 1
            op.trade.intra_repaint_filled += op.intra_arm_filled

    def _working(self, op: _Open) -> int:
        """The build's working entry (0 or 1)."""
        return 1 if op.build.pending is not None and op.build.ended is None else 0

    def _capped(self, op: _Open, working: int = 0) -> bool:
        """`slice_cap` (#304): the trade's slices entered, and `working` entries working, reach
        it. False without a cap."""
        cap = self.cfg.slice_cap
        if cap is None or op.position is None:
            return False
        return len(op.position.entered) + working >= cap

    def _build_capped(self, op: _Open) -> bool:
        """The build reaches `slice_cap` below C2's 5 (at 5 the bot's build ends itself, "5
        slices filled")."""
        cap = self.cfg.slice_cap
        return (
            op.build.ended is None
            and cap is not None
            and cap < self.entry_settings.max_slices
            and self._capped(op)
        )

    def _reentry_floor(self, direction: Direction, price: float, stop: float,
                       k: int | None = None,
                       touch: reentry.Signal | None = None) -> tuple[float, bool]:  # fmt: skip
        """The v3.31 re-entries' research floors: the stop at least `reentry_min_stop_points`
        from the entry trigger (`reentry_min_stop_bp` is the bot's, already in `stop`:
        `reentry.entry_stop`, `floor_stop`), and `stop_atr`'s (`_atr_floor`, read at
        bar k's close, beyond the 5 m touch candle of `touch`), on the tick away from it.
        Returns the stop and whether it moved."""
        if self.re_settings.rules != "v3.31":
            return stop, False
        side = 1 if direction == "buy" else -1
        dist = 0.0
        if self.cfg.reentry_min_stop_points is not None:
            dist = max(dist, self.cfg.reentry_min_stop_points)
        moved = False
        if dist > 0:
            far = self._on_tick(side, price - side * dist)
            if side * (stop - far) > 0:
                stop, moved = far, True
        stop, atr_moved = self._atr_floor(direction, price, stop, k, touch)
        return stop, moved or atr_moved

    def _atr_floor(self, direction: Direction, price: float, stop: float, k: int | None,
                   touch: reentry.Signal | None) -> tuple[float, bool]:  # fmt: skip
        """`stop_atr` (#313 A): the stop at least `stop_atr_k` x the ATR 14 known at bar k's
        close from the trigger `price`, and one tick beyond the 5 m touch candle (`touch`; a
        pullback slice's stop is already beyond its own), whichever is farthest. An ATR not yet
        known (the warm-up) adds no floor. Returns the stop and whether it moved."""
        if self.cfg.stop_atr == "off" or k is None:
            return stop, False
        side = 1 if direction == "buy" else -1
        candidates = [stop]
        if touch is not None:
            candidates.append(reentry.reentry_stop(direction, touch.high, touch.low, self.cfg.tick))
        a = self.atr_stop[k] if 0 <= k < len(self.atr_stop) else None
        if a is not None:
            candidates.append(self._on_tick(side, price - side * self.cfg.stop_atr_k * a))
        far = min(candidates) if side == 1 else max(candidates)
        return far, side * (stop - far) > EPS

    def _on_tick(self, side: int, price: float) -> float:
        """`price` on the tick grid, rounded away from the market on a `side` trade's stop."""
        tick = self.cfg.tick
        if side == 1:
            return math.floor(price / tick + EPS) * tick
        return math.ceil(price / tick - EPS) * tick

    def _time_stops(self, op: _Open, k: int, now: datetime) -> None:
        """#267: each filled re-entry whose time-stop close is this bar's (or passed): a close
        not beyond its entry in the trade's favour closes it at that close less a tick, taker."""
        pos = op.position
        direction = op.trade.direction
        side = 1 if direction == "buy" else -1
        for label, due in list(op.re_timers.items()):
            if now < due:
                continue
            del op.re_timers[label]
            if pos is None:
                continue
            s = next((x for x in pos.slices if x.label == label), None)
            if (
                s is None
                or s.size <= EPS
                or not reentry.time_stop_due(direction, s.fill_price, self.c[k])
            ):
                continue
            self._fill(op, now, "time stop", self.c[k] - side * self.cfg.tick, s.size,
                       s.fill_price, False, "", label)  # fmt: skip
            kept = tuple(replace(x, size=0.0) if x.label == label else x for x in pos.slices)
            op.position = pos = replace(pos, slices=kept)
            op.trade.re_time_stops += 1

    def _arm_time_stop(self, op: _Open, label: str, now: datetime) -> None:
        """`time_stop_all`: a slice filled in the bar closing at `now` (its first close) is read
        at its N-th close, `now` + (N - 1) x 30 s. And #309's fast exit (`_arm_fast`)."""
        n = self.cfg.time_stop_all
        if n is not None:
            op.all_timers[label] = now + (n - 1) * THIRTY
        if self.fast is not None:
            self._arm_fast(op, label, now)

    # -- the fast exit (#309, research)
    def _arm_fast(self, op: _Open, label: str, now: datetime) -> None:
        """A slice that filled in the bar closing at `now` (and was not stopped in it): its path
        from the end of its fill's second, on the 1 s bars (the 30 s bars after the fill's bar
        when a second is missing), and the bar its fast exit fires in, if any."""
        rule = self.fast
        assert rule is not None
        start = int(now.timestamp()) - 30
        k = bisect.bisect_left(self.t, start)
        price = op.fills_by_label[label]
        side = 1 if op.side == "long" else -1
        tick = self.cfg.tick
        flow, path = self.s.flow1s, None
        if flow is not None and k < len(self.t) and self.t[k] == start and self.agg[k]:
            secs = flow.candle(start)
            if secs is not None:
                origin = start + fill_second(secs[1], secs[2], side, price, tick) + 1
                path = second_path(flow, origin, rule.length_s, rule.flow_s)
        if path is None:
            self._count("fast exit: slices on the 30 s path (a second missing)")
            origin = start + 30
            b = self.s.bars
            path = bar_path(b.t, b.o, b.h, b.low, b.c, b.buy, b.sell, self.s.aggressor, k + 1,
                            rule.length_s)  # fmt: skip
        else:
            self._count("fast exit: slices on the 1 s path")
        d = fast_due(path, origin, side, price, rule, tick)
        if d is not None:
            op.fast_due[label] = replace(d, kind=d.kind if path.seconds else f"{d.kind} (30 s)")

    def _fast_bar(self, op: _Open, k: int) -> tuple[tuple[list[float], ...] | None, bool]:
        """Before bar k: a fast exit due inside an earlier bar (the fill's own) is booked at its
        time and price; then (bar k's 1 s bars, when a 1 s due falls in it; a 30 s due falls in
        it)."""
        start = self.t[k]
        for label, d in sorted(op.fast_due.items(), key=lambda x: x[1].end):
            if d.end <= start:
                self._fast_fire(op, label, d, datetime.fromtimestamp(d.end, tz=UTC))
        live = self._fast_open(op)
        inside = [d for d in live.values() if start < d.end <= start + 30]
        if not inside:
            return None, False
        if any(d.kind.endswith("(30 s)") for d in inside):
            return None, True
        flow = self.s.flow1s
        secs = flow.candle(start) if flow is not None else None
        return secs, secs is None

    def _fast_open(self, op: _Open) -> dict[str, Due]:
        """The dues of slices still open (the others are dropped)."""
        pos = op.position
        open_ = {s.label for s in pos.slices if s.size > EPS} if pos is not None else set()
        op.fast_due = {lb: d for lb, d in op.fast_due.items() if lb in open_}
        return op.fast_due

    def _fast_fire_at(self, op: _Open, end: int, when: datetime) -> bool:
        """The fast exits due in the second ending at `end`. True when one fired."""
        fired = False
        for label, d in list(self._fast_open(op).items()):
            if d.end == end:
                fired = self._fast_fire(op, label, d, when) or fired
        return fired

    def _fast_fire_in(self, op: _Open, k: int, now: datetime, tight: bool) -> None:
        """The 30 s path: the dues ending at bar k's close, the tight stops (`tight`) or the
        others."""
        for label, d in list(self._fast_open(op).items()):
            if d.end == self.t[k] + 30 and d.kind.startswith(TIGHT_STOP) == tight:
                self._fast_fire(op, label, d, now)

    def _fast_fire(self, op: _Open, label: str, d: Due, when: datetime) -> bool:
        """Close the slice at the due's price, taker (a market order or a stop)."""
        op.fast_due.pop(label, None)
        pos = op.position
        s = None if pos is None else next((x for x in pos.slices if x.label == label), None)
        if pos is None or s is None or s.size <= EPS:
            return False
        self._fill(op, when, "fast exit", d.price, s.size, s.fill_price, False, d.kind, label)
        op.position = replace(
            pos, slices=tuple(replace(x, size=0.0) if x.label == label else x for x in pos.slices)
        )
        trade = op.trade
        trade.fast_exits[d.kind] = trade.fast_exits.get(d.kind, 0) + 1
        trade.fast_exits_btc += trade.fills[-1].pnl_btc
        op.fast_fired = True
        self._count(f"fast exit: {d.kind}")
        return True

    def _time_stops_all(self, op: _Open, k: int, now: datetime) -> None:
        """`time_stop_all` at bar k's close: a slice whose close is in its favour is free of the
        time stop; one whose N-th close (or later) is not closes at that close less a tick,
        taker, and the build ends."""
        pos = op.position
        direction = op.trade.direction
        side = 1 if direction == "buy" else -1
        fired = False
        for label, due in list(op.all_timers.items()):
            s = None if pos is None else next((x for x in pos.slices if x.label == label), None)
            if s is None or s.size <= EPS:
                del op.all_timers[label]
                continue
            if not reentry.time_stop_due(direction, s.fill_price, self.c[k]):
                del op.all_timers[label]  # in its favour at a close: free of the time stop
                continue
            if now < due:
                continue
            del op.all_timers[label]
            assert pos is not None
            self._fill(op, now, "time stop", self.c[k] - side * self.cfg.tick, s.size,
                       s.fill_price, False, "", label)  # fmt: skip
            kept = tuple(replace(x, size=0.0) if x.label == label else x for x in pos.slices)
            op.position = pos = replace(pos, slices=kept)
            op.trade.all_time_stops += 1
            op.trade.all_time_stops_btc += op.trade.fills[-1].pnl_btc
            fired = True
        if fired:
            self._end_build(op, "time stop: no move in favour by the time-stop close", now)

    def _pb_fill(self, op: _Open, k: int, now: datetime) -> bool:
        """The pullback entry in bar k, as a slice's stop-limit (trigger + a tick, capped by its
        limit, stopped in the same bar on the worse order). True when it was stopped."""
        pb, pos = op.pb, op.position
        assert pb is not None
        if pos is None:
            op.pb = None
            return False
        tick = self.cfg.tick
        side = 1 if op.side == "long" else -1
        o, h, lo = self.o[k], self.h[k], self.lo[k]
        fav, adverse = (h, lo) if side == 1 else (lo, h)
        if side * (fav - pb.trigger) < 0:
            return False
        price = (o if side * (o - pb.trigger) >= 0 else pb.trigger) + side * tick
        if side * (price - pb.limit) > 0:
            if side * (adverse - pb.limit) > 0:
                return False  # gapped past its limit: no fill
            price = pb.limit
        again = _is_re(op.pb_check)
        fa, op.fa = op.fa, False
        self._intra_filled(op)
        if fa:  # #304: entered as a re-entry, its own stop, no time stop
            op.trade.fa_fills += 1
            label = f"{op.trade.number}-fa{op.trade.fa_fills}"
            op.trade.fa_stops[label] = pb.stop
        elif again:
            op.trade.re_fills += 1
            op.trade.re_widened += op.re_widened
            label = f"{op.trade.number}-re{op.trade.re_fills}"
            op.trade.re_stops[label] = pb.stop  # for 1 R
        else:
            label = f"{op.trade.number}-pb{len(op.trade.pb_stops) + 1}"
            op.trade.pb_stops[label] = pb.stop
        op.pb, op.pb_check = None, None
        op.fills_by_label[label] = price
        self._fill(op, now, "entry", price, pb.amount, None, False, "", label)
        own = pos.own_stops | {label} if again else pos.own_stops
        op.position = pos = replace(
            pos,
            slices=(*pos.slices, exits.Slice(label, price, pb.amount, pb.amount, pb.stop)),
            own_stops=own,
        )
        if not self.cfg.optimistic and side * (adverse - pb.stop) <= 0:
            self._fill(op, now, "stop", pb.stop - side * tick, pb.amount, price, False, "", label)
            kept = tuple(replace(s, size=0.0) if s.label == label else s for s in pos.slices)
            op.position = replace(pos, slices=kept)
            return True
        self._arm_time_stop(op, label, now)
        if again and not fa:  # the fill is inside bar k: its close is the first after it (#267)
            due = reentry.time_stop_at(now - THIRTY + SECOND, self.re_settings)
            if due is not None:
                op.re_timers[label] = due
        return False

    def _near(self, candle: Candle, row: WallRow | None) -> bool:
        """The candle reached a range or its edges: only then can a decision or a continuation
        fire, so the indicators are computed only then (or while a trade or a watch stands)."""
        if row is None:
            return False
        for w in (*playbook.ranked_walls(row, "put"), *playbook.ranked_walls(row, "call")):
            half = (w.high - w.low) / 2
            if candle.low <= w.high + half and candle.high >= w.low - half:
                return True
        return False

    def _indicators(self, five: int) -> IndicatorSet:
        end = self.s.c5_start[five] + 300
        first = bisect.bisect_left(self.s.c5_start, end - 2 * DAY)
        return indicator_set(self.s.c5[first : five + 1], self.entry_settings.swing_fractal)

    def _on_5m(self, five: int, k: int, now: datetime, row: WallRow | None) -> None:
        candle5 = self.s.c5[five]
        op = self.open
        need = op is not None or self.watch is not None or self._near(candle5, row)
        ind: IndicatorSet | None = None
        if need:
            ind = self._indicators(five)
            try:
                self.market = self.X.market_5m(ind, now)
            except ValueError:
                self.market = None
        if op is not None and op.size > EPS and self.market is not None:
            assert op.position is not None
            d = self.X.on_close_5m(op.position, self.market, self.exit_settings)
            skipped = getattr(d, "skipped", ())
            if any(x.reason == exits.SKIPPED_REASON for x in skipped) and not op.trade.steps:
                op.trade.skipped_closes += 1  # #246: a level inside the entry range, no exit yet
            op.trade.trend_skipped += sum(x.reason == exits.TREND_SIDE_REASON for x in skipped)
            side = 1 if op.side == "long" else -1
            self._exit_fills(op, d, now, self.c[k] - side * self.cfg.tick, False)
            op.position = d.position
            if d.steps:
                self._end_build(op, "exit step taken: the build ends", now)
        decision = self._negative_gamma_buy(playbook.decide(candle5, row, [], now), k, now)
        use_cont = self.cfg.continuation and self.agg[k]
        if ind is not None and use_cont:
            step = continuation.on_close_5m(
                self.watch,
                ind,
                row,
                self.real_flow(k),
                now,
                self.cont_settings,
                self.entry_settings,
            )
            self.watch = step.watch
            decision = continuation.apply(decision, step)
        elif not use_cont:
            self.watch = None
        decision = self._filter(decision)
        self._on_decision(decision, ind, k, now, row)
        if (self.cfg.pullback or self.cfg.averages_pullbacks) and ind is not None:
            self._pb_5m(ind, k, now, row)
        if self.cfg.trend_pullback_setup:
            self._setup_5m(five, now)

    def _negative_gamma_buy(self, d: Decision, k: int, now: datetime) -> Decision:
        """`negative_gamma_buys="flow"`: the playbook's negative-gamma block on a buy at a put
        range lifted when the flow gate at this close is go with at least
        `negative_gamma_min_net_usd` of net aggressive buying. Bars with no aggressor side keep
        the block (the flow is unknown)."""
        if self.cfg.negative_gamma_buys != "flow" or d.action is not Action.NOTHING:
            return d
        wall = d.snapshot.wall
        if wall is None or wall.side != "put" or d.snapshot.regime != NEGATIVE:
            return d
        if d.reason == playbook.reason(playbook.NO_BUYS_NEGATIVE, wall):
            rule = Rule.CLOSE_INSIDE
        elif d.reason == playbook.reason(playbook.NO_BUYS_NEGATIVE_REJECTED, wall):
            rule = Rule.REJECTION
        else:
            return d
        if not self.agg[k]:
            return d
        gate = entries.flow_gate(self.real_flow(k), "buy", now, self.entry_settings)
        if not gate.go or gate.net < self.cfg.negative_gamma_min_net_usd:
            return d
        why = f"{d.reason}: {NEGATIVE_GAMMA_FLOW} (net {gate.net:,.0f} USD bought)"
        return replace(d, action=Action.LOOK_TO_BUY, rule=rule, reason=why)

    def _filter(self, d: Decision) -> Decision:
        if d.action is Action.NOTHING or d.rule is Rule.CONTINUATION:
            return d
        direction: Direction = "buy" if d.action is Action.LOOK_TO_BUY else "sell"
        wall = d.snapshot.wall
        ok = (
            (d.rule in self.cfg.rules)
            and direction in self.cfg.sides
            and (wall is None or wall.rank in self.cfg.ranks)
        )
        if ok:
            return d
        return replace(d, action=Action.NOTHING, reason=f"variant: not traded ({d.reason})",
                       rule=None)  # fmt: skip

    def _on_decision(
        self, decision: Decision, ind: IndicatorSet | None, k: int, now: datetime,
        row: WallRow | None,
    ) -> None:  # fmt: skip
        op = self.open
        tick = self.cfg.tick
        if decision.rule is Rule.CONTINUATION:
            direction: Direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
            self._record(decision, False)
            if op is not None and op.trade.direction != direction:
                side = 1 if op.side == "long" else -1
                self._close_all(op, now, self.c[k] - side * tick,
                                "trend continuation: the other side closes at once")  # fmt: skip
                self._maybe_finish(op, now)
            return
        look = decision.action in (Action.LOOK_TO_BUY, Action.LOOK_TO_SELL)
        direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
        survives = (  # #327 C: a close between the ranges leaves the build open
            self.cfg.between_keeps_build
            and decision.action is Action.NOTHING
            and decision.reason == playbook.BETWEEN
        )
        if (
            op is not None
            and not op.setup
            and op.build.ended is None
            and (not look or direction != op.trade.direction)
            and not survives
        ):
            self._end_build(op, f"5-minute decision: {decision.reason}", now)
            self._maybe_finish(op, now)
        if not look:
            return
        if self.open is not None:
            self._record(decision, False)
            return
        number = int(decision.time.timestamp()) // 300
        if decision.rule is Rule.PULLBACK and self.watch is not None:
            build = continuation.start_build(self.watch, decision, number)
        else:
            assert ind is not None
            build = entries.start_build(decision, number, swings=ind.swings)
        build = self._floor_stop(build, decision.snapshot.close)
        if self.admit is not None and not self.admit(k, decision, build, row):
            self._record(decision, False)
            return
        if self.cfg.only_trend_pullback:
            self._count("bot decisions not opened (the setup alone)")
            self._record(decision, False)
            return
        if self.cfg.entry_filter and not self._filter_ok(direction, k, now):
            self._record(decision, False)
            return
        if not self._us_open_ok(now):
            self._count(f"decisions skipped: us_open={self.cfg.us_open}")
            self._record(decision, False)
            return
        n = self.cfg.open_blackout_minutes
        if n and near_an_open(now, n, n):
            self._count(f"decisions skipped: within {n} min of an open (#374)")
            self._record(decision, False)
            return
        gap = next_gap_bp(direction, (build.range_low, build.range_high), row, self.c[k])
        if self.cfg.min_gap_bp is not None and (gap is None or gap < self.cfg.min_gap_bp):
            self._count(
                f"decisions skipped: the gap to the next range < {self.cfg.min_gap_bp:g} bp"
            )
            self._record(decision, False)
            return
        self._record(decision, True)
        snap = decision.snapshot
        wall = snap.wall
        trade = ReplayTrade(
            number=number,
            direction=direction,
            decided_at=decision.time,
            rule=decision.rule.value if decision.rule else "",
            reason=decision.reason,
            regime=snap.regime,
            rank=wall.rank if wall else None,
            wall=wall.strike if wall else None,
            day_type=row.day_type if row else None,
            range_low=build.range_low,
            range_high=build.range_high,
            stop=build.fixed_stop if build.fixed_stop is not None else build.edge,
            stop_reason=build.stop_reason,
            aggressor=self.agg[k],
            walls_time=snap.walls_time,
            negative_gamma_flow=NEGATIVE_GAMMA_FLOW in decision.reason,
            location=location(snap.close, row),
            gap_bp=gap,
            dvol=self.book.dvol if self.book is not None else None,
        )
        if self.cfg.dca == "both" or self.cfg.favour_until_x1:
            build = research_build(build, both=self.cfg.dca == "both")
        op = self.open = _Open(trade, build)
        step = entries.on_flow(
            build,
            flow=self.flow(k, direction),
            context=self.context(now, self.c[k], row),
            now=now,
        )
        self._entry_step(op, step, k)

    def _us_open_ok(self, now: datetime) -> bool:
        """`us_open` (#313 B): whether a decision at `now` may open a trade."""
        if self.cfg.us_open == "all":
            return True
        inside = in_open_window(now, self.cfg.us_open_minutes)
        return inside if self.cfg.us_open == "only" else not inside

    # -- the owner's entry context (research: `entry_filter`, `trend_pullback_setup`)
    def _count(self, what: str) -> None:
        self.counts[what] = self.counts.get(what, 0) + 1

    def _net(self, k: int, direction: Direction, now: datetime) -> tuple[bool, float]:
        """The gate at bar k's close in `direction` and its net in the meter's scale (USD);
        (False, NaN) on a bar without the aggressor side."""
        if not self.agg[k]:
            return False, math.nan
        gate = entries.flow_gate(self.real_flow(k), direction, now, self.entry_settings)
        return gate.go, live_net(gate.net)

    def _filter_ok(self, direction: Direction, k: int, now: datetime) -> bool:
        """`entry_filter` at the decision's 5-minute close (bar k closes it)."""
        f5 = self.f5
        assert f5 is not None
        five = self.s.closing[k]
        cfg = self.cfg
        if not f5.trend_ok(five, direction, cfg.trend_min_bp):
            self._count("filter: trend too weak (or the VWAP-reset hour)")
            return False
        if not f5.pullback(five, direction, cfg.pullback_sma20):
            self._count("filter: no pullback")
            return False
        _, net = self._net(k, direction, now)
        if not (net >= cfg.filter_min_net_usd):  # NaN (no aggressor side) fails too
            self._count("filter: flow too weak (or unknown)")
            return False
        self._count("filter: kept")
        return True

    def _setup_5m(self, five: int, now: datetime) -> None:
        """`trend_pullback_setup` at a 5-minute close: disarm (the trend failed, or
        `arm_minutes` passed), then arm a side whose setup holds."""
        f5 = self.f5
        assert f5 is not None
        cfg = self.cfg
        arm = self.arm
        if arm is not None:
            if not f5.trend_ok(five, arm.direction, cfg.trend_min_bp):
                self._disarm(now, "setup disarmed: the 5-minute trend failed")
            elif now - arm.armed_at >= timedelta(minutes=cfg.arm_minutes):
                self._disarm(now, f"setup disarmed: {cfg.arm_minutes} minutes since it armed")
        if self.arm is None:
            side = f5.side(five, cfg.trend_min_bp, cfg.pullback_sma20)
            if side is not None:
                self.arm = _Arm(side, now)
                self._count("setup: armed")

    def _disarm(self, now: datetime, why: str) -> None:
        self.arm = None
        op = self.open
        if op is None or not op.setup:
            return
        if op.position is None:  # nothing filled: no trade
            self.open = None
            return
        self._end_build(op, why, now)
        self._maybe_finish(op, now)

    def _setup_30s(self, k: int, now: datetime, row: WallRow | None) -> None:
        """`trend_pullback_setup` at a 30 s close: the RSI dip, then the stop entry one tick
        beyond this candle's high (a buy), moved here from the last candle, or cancelled."""
        arm = self.arm
        if arm is None:
            return
        cfg = self.cfg
        assert self.r30 is not None
        if rsi_dipped(float(self.r30[k]), arm.direction, cfg.rsi30_max):
            arm.dipped = True
        op = self.open
        if op is not None and (
            not op.setup or op.trade.direction != arm.direction or op.build.ended is not None
        ):
            return  # the bot's trade, or a setup trade that builds no more
        most = self.entry_settings.max_slices
        if op is not None and op.position is not None and len(op.position.entered) >= most:
            self._end_build(op, f"{most} slices filled (C2)", now)
            return
        go, net = self._net(k, arm.direction, now)
        if not arm.dipped or not go or not (net >= cfg.setup_min_net_usd):
            self._setup_cancel(op)
            return
        side = 1 if arm.direction == "buy" else -1
        tick = cfg.tick
        trigger = (self.h[k] if side == 1 else self.lo[k]) + side * tick
        stop = (self.lo[k] if side == 1 else self.h[k]) - side * tick
        stop = self._setup_floor(side, trigger, stop)
        held = (
            ()
            if op is None or op.position is None
            else tuple((Leg(s.size, s.fill_price), s.stop) for s in op.position.slices
                       if s.size > EPS)
        )  # fmt: skip
        context = self.context(now, trigger, row)
        amount, refused = pullback.slice_amount(
            context.account, held, trigger, stop, context.size.amount, self.const, None, now
        )
        if refused is not None:
            self._count("setup: slice refused (C2 or the constitution)")
            self._setup_cancel(op)
            return
        if op is None:
            op = self.open = self._setup_open(arm.direction, k, now, row, stop)
        if self._secs(k + 1) is not None:  # the owner's entry: on the next candle's 1 s bars
            if op.setup_live is None:
                op.setup_live = _LiveOrder(amount, k)
                self._count("live candle: setup entries armed")
            return
        limit = trigger + side * self.entry_settings.limit_offset_ticks * tick
        op.setup_order = entries.Slice(0, trigger, limit, stop, amount, now)

    def _setup_floor(self, side: int, trigger: float, stop: float) -> float:
        """The setup's stop at least `min_stop_points` from its trigger: moved away, on the tick
        grid, when nearer (the setup's closed-bar rule, kept for the live-candle stop)."""
        tick = self.cfg.tick
        far = trigger - side * self.cfg.min_stop_points
        if side * (stop - far) > 0:
            return (
                math.floor(far / tick + EPS) * tick
                if side == 1
                else math.ceil(far / tick - EPS) * tick
            )
        return stop

    def _setup_cancel(self, op: _Open | None) -> None:
        if op is None or not op.setup:
            return
        op.setup_order = None
        op.setup_live = None
        if op.position is None:  # nothing filled: the trade never was
            self.open = None

    def _setup_open(self, direction: Direction, k: int, now: datetime, row: WallRow | None,
                    stop: float) -> _Open:  # fmt: skip
        number = int(now.timestamp()) // 30  # never a 5-minute decision's (time // 300)
        price = self.c[k]
        why = f"stop {stop:,.1f} = one tick beyond the 30 s candle (at least the floor)"
        build = Build(
            trade=number, direction=direction, decided_at=now, range_low=price,
            range_high=price, last_close=None, fixed_stop=stop, stop_reason=why,
        )  # fmt: skip
        trade = ReplayTrade(
            number=number, direction=direction, decided_at=now, rule=TREND_PULLBACK,
            reason="the owner's trend pullback: trend, pullback, 30 s RSI dip, flow",
            regime=row.regime if row else None, rank=None, wall=None,
            day_type=row.day_type if row else None, range_low=price, range_high=price,
            stop=stop, stop_reason=why, aggressor=self.agg[k],
            walls_time=row.time if row else None,
        )  # fmt: skip
        return _Open(trade, build, setup=True)

    def _setup_fill(self, op: _Open, k: int, now: datetime) -> bool:
        """The setup's stop entry in bar k (trigger + a tick, capped by its limit, stopped in the
        same bar on the worse order). True when it was stopped in the bar."""
        order = op.setup_order
        assert order is not None
        tick = self.cfg.tick
        side = 1 if op.side == "long" else -1
        o, h, lo = self.o[k], self.h[k], self.lo[k]
        fav, adverse = (h, lo) if side == 1 else (lo, h)
        op.setup_order = None  # one bar: filled now, or re-placed at this close
        if side * (fav - order.trigger) < 0:
            return False
        price = (o if side * (o - order.trigger) >= 0 else order.trigger) + side * tick
        if side * (price - order.limit) > 0:
            if side * (adverse - order.limit) > 0:
                return False  # gapped past its limit: no fill
            price = order.limit
        trade = op.trade
        label = f"{trade.number}-s{len(trade.setup_stops) + 1}"
        trade.setup_stops[label] = order.stop
        op.fills_by_label[label] = price
        self._fill(op, now, "entry", price, order.amount, None, False, "", label)
        new = exits.Slice(label, price, order.amount, order.amount, order.stop)
        if op.position is None:
            own = wall_range_at(price, self.row)
            op.own = own
            low, high = own if own is not None else (price, price)
            trade.range_low, trade.range_high = low, high
            trade.location = location(price, self.row)
            op.build = replace(op.build, range_low=low, range_high=high)
            op.position = exits.Position(op.side, (new,), entry_range=own)
        else:
            op.position = replace(op.position, slices=(*op.position.slices, new))
        if self.arm is not None:
            self.arm.dipped = False  # the next slice needs a new dip
        if not self.cfg.optimistic and side * (adverse - order.stop) <= 0:
            self._fill(op, now, "stop", order.stop - side * tick, order.amount, price, False, "",
                       label)  # fmt: skip
            kept = tuple(replace(s, size=0.0) if s.label == label else s
                         for s in op.position.slices)  # fmt: skip
            op.position = replace(op.position, slices=kept)
            return True
        self._arm_time_stop(op, label, now)
        return False

    # -- the owner's entry on the running candle (research: `entry_model="live_candle"`)
    def _secs(self, k: int) -> tuple[list[float], ...] | None:
        """Bar k's 30 one-second bars (open, high, low, close), or None: not live_candle, no
        such bar, a spot bar (the 1 s bars are the perpetual's) or a second missing."""
        if not self.live or k >= len(self.t) or not self.agg[k]:
            return None
        if self._sec_cache[0] == k:
            return self._sec_cache[1]
        sec = self.s.sec
        assert sec is not None
        out = sec.candle(self.t[k])
        self._sec_cache = (k, out)
        return out

    def _sec_bars(self, k: int) -> tuple[list[float], ...] | None:
        """Bar k's 30 one-second bars whenever they are loaded (`intra_candle`), live candle or
        not; None as `_secs` says (no such bar, a spot bar, a second missing)."""
        if not self.sec_ok or k >= len(self.t) or not self.agg[k]:
            return None
        if self._sec_cache[0] == k:
            return self._sec_cache[1]
        sec = self.s.sec
        assert sec is not None
        out = sec.candle(self.t[k])
        self._sec_cache = (k, out)
        return out

    def _at(self, k: int, second: int) -> datetime:
        """The end of the second `second` (0-29) of bar k."""
        return datetime.fromtimestamp(self.t[k] + second + 1, tz=UTC)

    def _position_1s(self, op: _Open, k: int, secs: tuple[list[float], ...]) -> tuple[bool, bool]:
        """The open slices' stops and resting exits in bar k, second by second (a bar that
        reaches a stop): in each second the stops first, and a second that stops a slice fills
        no exit (the worse order inside one second only). Returns (stopped, stepped)."""
        o, h, lo, _ = secs
        side = 1 if op.side == "long" else -1
        last = self.c[k - 1] if k else None
        stopped = stepped = placed = False
        for j in range(len(o)):
            when = self._at(k, j)
            hit = self._stops(op, k, when, (o[j], h[j], lo[j]))
            stopped = stopped or hit
            if op.fast_due:  # #309: after the stops, before the resting exits (the worse order)
                hit = self._fast_fire_at(op, self.t[k] + j + 1, when) or hit
            pos = op.position
            if pos is None or pos.size <= EPS:
                break
            if hit:
                continue
            fav = h[j] if side == 1 else lo[j]
            stepped = self._resting(op, pos, fav, when, None if placed else last, last) or stepped
            placed = True
            if op.position is None or op.position.size <= EPS:
                break
        return stopped, stepped

    def _live_amount(self, op: _Open, again: bool, trigger: float, stop: float, cap: float,
                     now: datetime) -> float | None:  # fmt: skip
        """The armed size, cut if C2 needs it with the stop known at the fill; None: refused."""
        pos = op.position
        held = (
            ()
            if pos is None
            else tuple((Leg(s.size, s.fill_price), s.stop) for s in pos.slices if s.size > EPS)
        )
        context = self.context(now, trigger, self.row)
        intent = Intent.REENTRY if again else Intent.ENTRY
        amount, refused = pullback.slice_amount(
            context.account, held, trigger, stop, context.size.amount, self.const, None, now,
            intent,
        )  # fmt: skip
        if refused is not None or amount < self.const.contract_usd - EPS:
            return None
        return min(cap, amount)

    def _live_params(self, k: int, side: int) -> tuple[float, float]:
        """Bar k's move against (a distance) and trigger: the close of the last closed candle,
        k - 1 (the signal's candle when the arming works one candle, the owner's default)."""
        cfg = self.cfg
        j = max(k - 1, 0)
        recent = [self.h[i] - self.lo[i] for i in range(max(0, k - VOL_CANDLES), k)]
        adverse = adverse_distance(self.h[j] - self.lo[j], recent, cfg.adverse_frac,
                                   cfg.adverse_vol_frac)  # fmt: skip
        return adverse, self.c[j]

    def _live_fill(self, op: _Open, k: int, now: datetime, again: bool) -> bool:
        """A re-entry (`again`) or a setup entry armed on the running candle, in bar k's 1 s
        bars (`live_candle.live_candle_entry`): filled, or, by the close, lapsed (after
        `arm_candles`), or entered at market on a breakout (`live_candle_breakout_market`).
        True when it filled and was stopped in the same candle."""
        order = op.pb_live if again else op.setup_live
        assert order is not None
        cfg = self.cfg
        secs = self._secs(k)
        side = 1 if op.side == "long" else -1
        if secs is None:
            self._live_drop(op, again, "live candle: a candle without 1 s bars (dropped)")
            return False
        o, h, lo, c = secs
        adverse, trigger = self._live_params(k, side)
        res = live_candle_entry(o, h, lo, c, side, cfg.tick, adverse, trigger,
                                self.entry_settings.limit_offset_ticks)  # fmt: skip
        if res.fill is not None:
            return self._live_book(op, k, now, again, order, res.fill, secs)
        if not res.moved_against:
            self._count("live candle: a candle without the move against")
            if cfg.live_candle_breakout_market and self._breakout(op, k, now):
                return self._live_market(op, k, now, again, order, secs)
        else:
            self._count("live candle: armed, not filled by the close")
        order.candles += 1
        if order.candles >= cfg.arm_candles:
            self._live_drop(op, again, "live candle: lapsed unfilled")
        return False

    def _breakout(self, op: _Open, k: int, now: datetime) -> bool:
        """The owner's exception: the gate go with `breakout_min_net_usd` net in the trade's
        direction at bar k's close, and that close just beyond a ranked wall range's edge (in
        the trade's favour, by at most the range's width)."""
        go, net = self._net(k, op.trade.direction, now)
        if not go or not (net >= self.cfg.breakout_min_net_usd):
            return False
        side = 1 if op.side == "long" else -1
        close = self.c[k]
        for wall_side in ("put", "call"):
            for w in playbook.ranked_walls(self.row, wall_side):
                edge, width = (w.high if side == 1 else w.low), w.high - w.low
                if 0 < side * (close - edge) <= width + EPS:
                    return True
        return False

    def _live_market(self, op: _Open, k: int, now: datetime, again: bool, order: _LiveOrder,
                     secs: tuple[list[float], ...]) -> bool:  # fmt: skip
        """A market entry at bar k's close (that close + a tick, taker), its stop one tick beyond
        the candle's extreme."""
        side = 1 if op.side == "long" else -1
        tick = self.cfg.tick
        price = self.c[k] + side * tick
        extreme = min(secs[2]) if side == 1 else max(secs[1])
        fill = LiveFill(len(secs[0]) - 1, price - side * tick, price, extreme - side * tick, -1)
        self._count("live candle: breakout entered at market")
        self._live_book(op, k, now, again, order, fill, secs, market=True)
        return False

    def _live_drop(self, op: _Open, again: bool, why: str) -> None:
        """The arming ends unfilled: a re-entry's signal is spent (until a new one), the setup
        needs a new 30 s RSI dip."""
        self._count(why)
        if again:
            op.pb_live = None
            op.pb_check = None
            op.trade.re_unfilled += 1
        else:
            op.setup_live = None
            if self.arm is not None:
                self.arm.dipped = False

    def _live_book(self, op: _Open, k: int, now: datetime, again: bool, order: _LiveOrder,
                   fill: LiveFill, secs: tuple[list[float], ...],
                   market: bool = False) -> bool:  # fmt: skip
        """Book a live-candle fill: its stop beyond the running candle (the floors applied), the
        size checked again with it, the slice, then its stop in the rest of the candle."""
        trade = op.trade
        side = 1 if op.side == "long" else -1
        trigger, price = fill.trigger, fill.price
        widened = False
        if again:
            re = self.re_settings  # U1: at least min_stop_bp from the trigger, as the bot
            floored = reentry.floor_stop(
                trade.direction, fill.stop, trigger, re.min_stop_bp, re.tick
            )
            touch = op.pb_check if isinstance(op.pb_check, reentry.Signal) else None
            stop, widened = self._reentry_floor(trade.direction, trigger, floored, k - 1, touch)
            widened = widened or stop != fill.stop
        else:
            stop = self._setup_floor(side, trigger, fill.stop)
        amount = self._live_amount(op, again, trigger, stop, order.amount, now)
        if amount is None:
            if again:
                trade.re_refused += 1
            self._live_drop(op, again, "live candle: refused at the fill (C2)")
            return False
        when = self._at(k, fill.offset)
        self._count("live candle: filled")
        if again:
            self._intra_filled(op)
            op.pb_live, op.pb_check = None, None
            trade.re_fills += 1
            trade.re_widened += widened
            label = f"{trade.number}-re{trade.re_fills}"
            trade.re_stops[label] = stop
        else:
            op.setup_live = None
            label = f"{trade.number}-s{len(trade.setup_stops) + 1}"
            trade.setup_stops[label] = stop
        op.fills_by_label[label] = price
        self._fill(op, when, "entry", price, amount, None, False, "", label)
        if not market:
            trade.live_delays[label] = fill.delay
        new = exits.Slice(label, price, amount, amount, stop)
        if op.position is None:  # a setup's first fill: the trade's range and location
            own = wall_range_at(price, self.row)
            op.own = own
            low, high = own if own is not None else (price, price)
            trade.range_low, trade.range_high = low, high
            trade.location = location(price, self.row)
            trade.stop = stop
            trade.stop_reason = (
                f"stop {stop:,.1f} = one tick beyond the running 30 s candle at the fill "
                "(at least the floor)"
            )
            op.build = replace(op.build, range_low=low, range_high=high)
            op.position = exits.Position(op.side, (new,), entry_range=own)
        else:
            pos = op.position
            own_stops = pos.own_stops | {label} if again else pos.own_stops
            op.position = replace(pos, slices=(*pos.slices, new), own_stops=own_stops)
        if not again and self.arm is not None:
            self.arm.dipped = False  # the next slice needs a new dip
        if market:  # at the close: its stop is read from the next bar
            self._arm_time_stop(op, label, now)
            if again:
                due = reentry.time_stop_at(now - SECOND, self.re_settings)
                if due is not None:
                    op.re_timers[label] = due
            return False
        return self._live_stop(op, k, now, label, price, amount, stop, fill.offset, secs, again)

    def _live_stop(self, op: _Open, k: int, now: datetime, label: str, price: float,
                   amount: float, stop: float, offset: int, secs: tuple[list[float], ...],
                   again: bool) -> bool:  # fmt: skip
        """A slice filled at second `offset` of bar k: its stop in the rest of the candle's
        seconds (the fill's second on the worse order); else its time stops are armed."""
        o, h, lo, _ = secs
        side = 1 if op.side == "long" else -1
        hit = first_stop(o, h, lo, side, stop, offset, self.cfg.tick)
        if hit is not None:
            j, exit_price = hit
            self._fill(op, self._at(k, j), "stop", exit_price, amount, price, False, "", label)
            pos = op.position
            assert pos is not None
            kept = tuple(replace(s, size=0.0) if s.label == label else s for s in pos.slices)
            op.position = replace(pos, slices=kept)
            self._count("live candle: stopped in the fill's candle")
            return True
        self._arm_time_stop(op, label, now)
        if again:  # #267: the close of the fill's candle is the first after the fill
            due = reentry.time_stop_at(self._at(k, offset) - SECOND, self.re_settings)
            if due is not None:
                op.re_timers[label] = due
        return False

    def _live_first(self, op: _Open, k: int, now: datetime, pending: entries.Slice,
                    secs: tuple[list[float], ...]) -> bool:  # fmt: skip
        """`live_candle_all`: the build's working slice entered on the running candle (its stop
        stays the build's). Unfilled, the build moves or cancels it at the close as today."""
        side = 1 if op.side == "long" else -1
        cfg = self.cfg
        o, h, lo, c = secs
        adverse, trigger = self._live_params(k, side)
        res = live_candle_entry(o, h, lo, c, side, cfg.tick, adverse, trigger,
                                self.entry_settings.limit_offset_ticks)  # fmt: skip
        if res.fill is None:
            return False
        price = res.fill.price
        label = f"{op.trade.number}-{pending.number}"
        usd = pending.amount
        new = self.X.Slice(label, price, usd, usd, pending.stop)
        op.fills_by_label[label] = price
        self._fill(op, self._at(k, res.fill.offset), "entry", price, usd, None, False, "", label)
        op.trade.live_delays[label] = res.fill.delay
        self._count("live candle: first slices filled")
        if op.position is None and self.per_slice:
            own = (op.build.range_low, op.build.range_high)
            op.position = exits.Position(op.side, (new,), entry_range=own)
        elif op.position is None:
            op.position = self.X.Position(side=op.side, slices=(new,))
        else:
            op.position = replace(op.position, slices=(*op.position.slices, new))
        op.pending_filled, op.pending_price = usd, price
        hit = first_stop(o, h, lo, side, pending.stop, res.fill.offset, cfg.tick)
        if hit is None:
            self._arm_time_stop(op, label, now)
            return False
        j, exit_price = hit
        self._fill(op, self._at(k, j), "stop", exit_price, usd, price, False, "", label)
        kept = tuple(replace(s, size=0.0) if s.label == label else s for s in op.position.slices)
        op.position = replace(op.position, slices=kept)
        return True

    def _floor_stop(self, build: Build, close: float) -> Build:
        """`min_stop_bp` (#231): the stop moved to that distance from the close when nearer."""
        floor = self.cfg.min_stop_bp
        if floor is None:
            return build
        side = 1 if build.direction == "buy" else -1
        stop = build.fixed_stop if build.fixed_stop is not None else build.edge
        far = close - side * close * floor / 1e4
        if side * (stop - far) <= 0:
            return build
        tick = self.cfg.tick
        far = math.floor(far / tick) * tick if side == 1 else math.ceil(far / tick) * tick
        why = f"stop {far:,.1f} = the {floor:g} bp floor ({build.stop_reason})"
        return replace(build, fixed_stop=far, stop_reason=why)

    def _record(self, d: Decision, opened: bool) -> None:
        wall = d.snapshot.wall
        self.decisions.append(
            DecisionRecord(
                d.time,
                d.action.value,
                d.rule.value if d.rule else None,
                d.reason,
                d.snapshot.regime,
                wall.rank if wall else None,
                opened,
            )
        )


def favour_touch(
    direction: Direction, candle: Candle, ema9: float, sma20: float
) -> tuple[str, float] | None:
    """`favour_adds` (#304): the first average (EMA 9, then SMA 20) the 5-minute candle touched
    on the trend side and closed back beyond (a buy: low <= it < close; a sell: high >= it >
    close), or None."""
    for name, level in ((reentry.EMA9, ema9), (reentry.SMA20, sma20)):
        if direction == "buy" and candle.low <= level + EPS and candle.close > level + EPS:
            return name, level
        if direction == "sell" and candle.high >= level - EPS and candle.close < level - EPS:
            return name, level
    return None


def wall_range_at(price: float, row: WallRow | None) -> tuple[float, float] | None:
    """The ranked wall range (either side, ranks 1-3) the price is in, borders included."""
    for side in ("put", "call"):
        for w in playbook.ranked_walls(row, side):
            if w.low - EPS <= price <= w.high + EPS:
                return (w.low, w.high)
    return None


def location(price: float, row: WallRow | None) -> str:
    """In a ranked wall range, between the ranges, or no walls row."""
    if row is None:
        return NO_WALLS
    return IN_A_RANGE if pullback.in_a_wall_range(price, row) else BETWEEN_RANGES


# --------------------------------------------------------------------------- loading


def build_series(
    spot: Bars,
    perp: Bars | None,
    days: Sequence[date],
    prefer_perp: bool = True,
    sec: SecondBars | None = None,
    flow1s: SecondFlow | None = None,
) -> tuple[Series, dict[date, str]]:
    """One 30 s series over `days`: the Deribit perpetual on the days it covers whole (2,880
    bars), Binance spot elsewhere, with the perpetual's 1 s bars when given (`sec`, read on the
    perpetual's days only). Returns the series and each day's source."""
    parts: list[Bars] = []
    flags: list[np.ndarray] = []
    used: dict[date, str] = {}
    for day in days:
        a = datetime(day.year, day.month, day.day, tzinfo=UTC)
        b = a + timedelta(days=1)
        p = perp.between(a, b) if perp is not None and prefer_perp else None
        if p is not None and len(p) == 2880 and p.has_aggressor:
            parts.append(p)
            flags.append(np.ones(len(p), dtype=bool))
            used[day] = "deribit-perp"
        else:
            s = spot.between(a, b)
            if len(s) == 0:
                continue
            parts.append(s)
            flags.append(np.zeros(len(s), dtype=bool))
            used[day] = "binance-spot"
    if not parts:
        raise ValueError("no bars on those days")
    bars = Bars(
        interval=THIRTY,
        t=np.concatenate([x.t for x in parts]),
        o=np.concatenate([x.o for x in parts]),
        h=np.concatenate([x.h for x in parts]),
        low=np.concatenate([x.low for x in parts]),
        c=np.concatenate([x.c for x in parts]),
        v=np.concatenate([x.v for x in parts]),
        buy=np.concatenate([x.buy for x in parts]),
        sell=np.concatenate([x.sell for x in parts]),
    )
    return Series.of(bars, np.concatenate(flags), sec, flow1s), used


def walls_for(rows: Sequence[WallRow], spot: Bars, sources: dict[date, str]) -> list[WallRow]:
    """Each row in the terms of the bars it is traded against: as it is on a perpetual day, moved
    by the basis at its snapshot on a spot day."""
    on_spot = [r for r in rows if sources.get(r.time.date()) == "binance-spot"]
    moved = {id(r): m for r, m in zip(on_spot, spot_walls(on_spot, spot), strict=True)}
    return [moved.get(id(r), r) for r in rows]


def first_bar_at(series: Series, when: datetime) -> int:
    return int(np.searchsorted(series.bars.t, int(when.timestamp())))


def _is_re(arm: pullback.Check | reentry.Signal | None) -> bool:
    """A re-entry's (or a favour add's) signal, not a pullback slice's: one armed inside the
    candle keeps the pullback slice's rules (#311)."""
    return isinstance(arm, reentry.Signal) and arm.is_reentry
