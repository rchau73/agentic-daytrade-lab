"""Re-entries (PRD v3.31 E4 §7, #267; v3.30 #262; tier 2): in the trend, EMA 9, SMA 20 and VWAP
are pullbacks, not exits; a pullback to one of them re-enters one slice. Decided on 5 minutes,
entered on 30 seconds.

The owner's decisions of 2026-12-23 (`docs/product/decisions/2026-12-23-averages-are-pullbacks-in-
trend.md`, the RSI table) and 2026-12-24 (`decisions/2026-12-24-reentry-on-30s-with-a-time-
stop.md`, the 30-second entry and stop, the time stop, the strong trend, X5, the VWAP hour):

    | Re-entry at | Short (in a sell trend) | Long (in a buy trend) |
    |-------------|-------------------------|-----------------------|
    | EMA 9       | 40 <= RSI <= 50 (U1)    | 50 <= RSI <= 60 (U1)  |
    | SMA 20      | 40 <= RSI <= 60         | 40 <= RSI <= 60       |
    | VWAP        | no RSI filter, a retest | no RSI filter, a retest |

    - **v3.38, the unified pullback rule U1** (`decisions/2026-12-27-unified-pullback-rule-u1.md`,
      the defaults): the re-entries and the pullback slices are one rule. At EMA 9 the RSI must
      lie in a band on the trend side, 50-60 for a long and its mirror 40-50 for a short
      (`ema9_buy_rsi`, `ema9_sell_rsi`; it replaces >= 65 / <= 35); the re-entered slice's stop
      is the farther of v3.34's (one tick beyond the running fill candle) and `min_stop_bp`
      (25 bp) from the entry trigger (`floor_stop`); no time stop (`time_stop_candles` None).
      `V3_37` keeps the rules before it (RSI >= 65 / <= 35, the 1-tick stop, the time stop) for
      the comparison replays. The trend continuation keeps its own one-sided table.

    - **v3.31 (`ReentrySettings.rules = "v3.31"`, the default):**
      - the 5-minute close *arms* the re-entry until the next 5-minute close (`assess`);
      - a **strong trend** is required at that close (`strong_trend`): for a short, close < EMA 9
        < SMA 20, close < VWAP, and SMA 20 - EMA 9 >= the mean body of the last 5 candles (#222's
        measure, `continuation.trend_test`); a long mirrors it;
      - **none after X5** (an exit of the trade filled at X5: `x5_taken`) and none whose entry
        would lie beyond the trade's current X5 (the bug of 2026-12-08, trade 5989109);
      - **no VWAP cross or retest in the first UTC hour**: a cross or a retest candle starting in
        00:00-01:00 UTC does not count (the session VWAP has just reset);
      - **the entry** is a stop at the last 30-second close (never the 5-minute close itself),
        its stop one tick beyond *that 30-second candle's* high (a short; the low for a long,
        `entry_stop`); each new 30-second close while unfilled moves both; it is cancelled at the
        next 5-minute close or when the flow gate goes no-go;
      - **the time stop** (`time_stop_at`, `time_stop_due`): at the 3rd 30-second close after the
        fill (`time_stop_candles`, tier 3), a close not beyond the entry in the trade's favour
        (>= the entry for a short) closes the re-entered slice at market, journaled
        `reentry time stop`.
    - **v3.30 (`rules = "v3.30"`, kept for the comparison replay):** the stop entry at the
      5-minute close, its stop one tick beyond the 5-minute touch candle, no time stop, no trend,
      X5 or VWAP-hour filter.
    - The VWAP re-entry is a retest. For a short: a 5-minute close below the VWAP after closes
      above it (the cross); then a later candle whose high reaches the VWAP and that closes back
      below it (the rejection), with no close above the VWAP in between (a close across voids the
      cross). A touch with no earlier cross is not a VWAP re-entry. A long mirrors it.
    - Before the first exit too: a trade still building re-enters one slice on a trend-side
      pullback. It is an exception to the DCA order (§3), within C2 (at most 5 slices open), and
      it adds one exit (one exit per slice). On the same candle as a pullback slice (#222), one
      slice is added, not two.
    - **v3.34 (`decisions/2026-12-26-reentries-live-with-the-30s-pullback-entry.md`), live on
      testnet: `enabled = True` by default.** The owner's 30-second entry replaces the stop at
      each 30 s close (the bot; the replay keeps v3.31's for its comparison):
      - after a 30 s close inside the arming (the *entry candle*), the bot watches the next
        candle (`Watch`, `start_watch`); it needs a move against the trade of at least
        `adverse_threshold`: max(`adverse_frac` x the entry candle's range, `adverse_vol_frac`
        x the median range of the last `adverse_median_candles` closed 30 s candles), both 1/4;
      - only then a stop order **at the entry candle's close**, no tick added (a sell-stop for a
        short, a buy-stop for a long);
      - no such move by the next 30 s close: no order, that close is the next entry candle; an
        order resting unfilled at the next 30 s close is cancelled and the watch starts again
        from that close; at the next 5-minute close the arming lapses;
      - the slice's stop: one tick beyond the running fill candle's high (a short; the low for a
        long) as of the fill (`fill_stop`).
      The bot reads the running candle from the flow's one-second rows it already reads for the
      gate (`observe`: each second's top of book, `row_price`), once per second while it
      watches.
    - Unchanged (v3.34): the RSI table, the flow gate, C2, C4 (no re-entries after the day's
      target), one exit per slice.

**How each condition is read** (`assess`, at a 5-minute close, a short; a long mirrors it):

- *A trade open:* at least one slice open; the open slices and the one working entry fewer than
  `max_slices` (C2 counts the slices open: a re-entry replaces a slice an exit closed).
- *A touch of EMA 9 or SMA 20 on the trend side:* the candle's high >= the average and its close
  strictly below it (the close is back on the trend side), with the RSI of the table at that
  close.
- *The VWAP retest:* the candle's high >= the VWAP and its close strictly below it; before it,
  the cross: the latest candle whose close is not below the VWAP, the cross candle the one after
  it, earlier than this one and closed once the trade began (`since`: the trade's decision), and
  not a cross a retest already re-entered on (`State.vwap_used`: one re-entry per cross). Every
  close between the cross and this candle is below the VWAP by construction. With
  `vwap_retest_max_candles`, the retest must come within that many candles of the cross.
- *v3.31's filters:* the strong trend at the close (`strong_trend`), no re-entry once an exit
  filled at X5 (`x5_taken`) or with the close beyond the trade's X5 (`x5`), and no VWAP cross or
  retest candle starting in 00:00-01:00 UTC (`vwap_first_hour`).
- *The order:* EMA 9, SMA 20, VWAP; the first that passes is the re-entry; a touch whose RSI
  fails is a note (journaled).
- *The flow gate:* `entries.flow_gate` for our side at the close (and at each 30-second close
  while the entry works).
- *C4 and the rest of the constitution:* the slice is sized by `check_order` with
  `Intent.REENTRY` (C4 refuses re-entries once the day's target is reached) and C2's drawdown
  cap, every open slice to its own stop (`pullback.slice_amount`).

**Its entry.** The bot, v3.34: the 30-second entry above (`Watch`). The replay, v3.31: nothing
at the 5-minute close; from the next 30-second close, a stop at that close with its stop one tick
beyond that candle (`entry_stop`), moved to each next 30-second close while the gate is go, until
the next 5-minute close: an unfilled one is then cancelled. v3.30: the same from the 5-minute
close itself, its stop `Signal.stop`, fixed from the touch candle. Either way the break-even moves
leave the slice out (`exits.Position.own_stops`).

The trend continuation (§2, `continuation.py`) reads its EMA 9 RSI through the same `rsi_filter`
with its own one-sided values (>= 65 / <= 35): U1 does not change it.

Pure: no clock, no I/O.
"""

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.trading.entries import EPSILON, Direction

EMA9, SMA20, VWAP = "EMA 9", "SMA 20", "VWAP"
LEVELS = (EMA9, SMA20, VWAP)
EVENT = "reentry"
"""The journal's event: a re-entry signal (`status` "signal"), a touch not taken ("skipped") or
the time stop ("time stop", its reason starting with `TIME_STOP`)."""
TIME_STOP = "reentry time stop"
THIRTY_S = timedelta(seconds=30)
Rules = Literal["v3.31", "v3.30"]


class ReentrySettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook, PRD v3.31 §7). E5 (M7) calibrates them; the owner approves."""

    version: str = "2026-12-27-unified-pullback-rule-u1"
    enabled: bool = True
    """On live (testnet) since PRD v3.34 (2026-12-26): the owner turned them on to compare the
    live trades with the replay of the 30-second entry. Off from 2026-12-23 to 2026-12-26."""
    rules: Rules = "v3.31"
    """v3.31 (#267): armed at the 5-minute close, entered on 30 s with a 30 s stop, the time
    stop, the strong trend, none after or beyond X5, no VWAP in the first UTC hour. v3.30 (#262):
    the entry and its touch-candle stop at the 5-minute close, none of those (the comparison)."""
    time_stop_candles: int | None = Field(default=None, ge=1)
    """The time stop at this 30-second close after the fill (v3.31 only); None: no time stop,
    the default since U1 (PRD v3.38: the tight stop, not the time, killed the re-entries).
    `V3_37`: 3 (the owner's "2 to 3")."""
    body_candles: int = Field(default=5, ge=1)
    """The strong trend: EMA 9 apart from SMA 20 by the mean body of this many 5-minute candles."""
    ema9_buy_rsi: tuple[float, float] = (50.0, 60.0)
    """A long's re-entry or pullback slice at EMA 9 needs the RSI within these bounds, both
    included (U1, PRD v3.38); a short's band is its mirror (`ema9_sell_rsi`). `V3_37`: (65, 100),
    v3.37's RSI >= 65."""
    sma20_rsi: tuple[float, float] = (40.0, 60.0)
    """A re-entry at SMA 20 needs the RSI within these bounds, both included."""
    vwap_retest_max_candles: int | None = Field(default=None, ge=1)
    """The retest within this many 5-minute candles of the cross; None: no limit (for now)."""
    adverse_frac: float = Field(default=0.25, ge=0)
    """v3.34: the move against needed on the candle after the entry candle, as a fraction of the
    entry candle's range (the owner's "usually about 1/4 of the previous candle")."""
    adverse_vol_frac: float = Field(default=0.25, ge=0)
    """v3.34: ... or this fraction of the median range of the recent 30 s candles, whichever is
    larger ("if the previous candle is too small, it can be even bigger than it")."""
    adverse_median_candles: int = Field(default=20, ge=1)
    """v3.34: the recent closed 30 s candles of that median, the entry candle included."""
    max_slices: int = Field(default=5, ge=1)
    """C2: at most this many slices open, the re-entry's working entry included."""
    min_stop_bp: float = Field(default=25.0, ge=0)
    """U1 (PRD v3.38): the re-entered slice's stop at least this many bp from its entry trigger
    (the pullback slices' minimum), moved away from the price when the 30 s stop is nearer; 0:
    v3.37's 1-tick stop alone. Study #313 may replace it with a minimum scaled to volatility."""
    tick: float = Field(default=0.5, gt=0)
    intra_candle: bool = False
    """Off since 2026-12-27 (the owner, after the v3.38 replay: re-entries 121 -> 348 at -8.3 bp
    against -4.4; 55 % of the touches repainted). PRD v3.37
    (`decisions/2026-12-27-touch-inside-the-forming-candle.md`, #311): a touch of EMA 9 or SMA 20
    inside the forming 5-minute candle also arms the re-entry and the pullback slice
    (`intra_candle.py`), entered on the same 30 s entry; it lapses at that 5-minute close.
    False: only the closed candle arms (v3.36's behaviour, exactly)."""

    @model_validator(mode="after")
    def _band(self) -> "ReentrySettings":
        for name, (low, high) in (("EMA 9", self.ema9_buy_rsi), ("SMA 20", self.sma20_rsi)):
            if low > high:
                raise ValueError(f"the {name} RSI band's low is above its high")
            if not 0 <= low <= 100 or not 0 <= high <= 100:
                raise ValueError(f"the {name} RSI band must lie within 0-100")
        return self

    @property
    def ema9_sell_rsi(self) -> tuple[float, float]:
        """A short's EMA 9 band: the long's mirrored around 50 (50-60 -> 40-50)."""
        low, high = self.ema9_buy_rsi
        return 100.0 - high, 100.0 - low


DEFAULT_REENTRY = ReentrySettings()

V3_37 = ReentrySettings(
    version="2026-12-26-reentries-live-with-the-30s-pullback-entry",
    time_stop_candles=3,
    ema9_buy_rsi=(65.0, 100.0),
    min_stop_bp=0.0,
)
"""The re-entries before U1 (PRD v3.34-v3.37), for the comparison replays: RSI >= 65 for a long
(<= 35 for a short) at EMA 9, the stop one tick beyond the 30 s candle, the time stop at the 3rd
30 s close after the fill."""


def rsi_filter(
    level: str,
    buy: bool,
    rsi: float | None,
    *,
    ema9_buy_min: float,
    ema9_sell_max: float,
    sma20_band: tuple[float, float],
    ema9_buy_max: float = 100.0,
    ema9_sell_min: float = 0.0,
) -> tuple[bool, str]:
    """The RSI table (§7): whether the RSI allows a pullback entry at `level` for a buy (`buy`)
    or a sell, and the rule in words. The RSI follows the trend. At EMA 9 a band: `ema9_buy_min`
    to `ema9_buy_max` for a buy, `ema9_sell_min` to `ema9_sell_max` for a sell; with the far
    bound left at 100 (0 for a sell) it is one-sided, as the trend continuation reads it (>= 65 /
    <= 35, corrected 2026-12-23). U1 (PRD v3.38) passes 50-60 / 40-50 for the re-entries."""
    if level == VWAP:
        return True, "no RSI filter at VWAP"
    shown = "none" if rsi is None else f"{rsi:.1f}"
    if level == EMA9:
        low, high = (ema9_buy_min, ema9_buy_max) if buy else (ema9_sell_min, ema9_sell_max)
        ok = rsi is not None and low - EPSILON <= rsi <= high + EPSILON
        if buy and high >= 100.0:
            return ok, f"RSI {shown} (≥ {low:g} at EMA 9)"
        if not buy and low <= 0.0:
            return ok, f"RSI {shown} (≤ {high:g} at EMA 9)"
        return ok, f"RSI {shown} ({low:g}-{high:g} at EMA 9)"
    low, high = sma20_band
    ok = rsi is not None and low - EPSILON <= rsi <= high + EPSILON
    return ok, f"RSI {shown} ({low:g}-{high:g} at SMA 20)"


def settings_filter(
    level: str, buy: bool, rsi: float | None, settings: ReentrySettings = DEFAULT_REENTRY
) -> tuple[bool, str]:
    """The re-entries' and pullback slices' RSI table with `settings`' bands (U1 at EMA 9)."""
    (buy_min, buy_max), (sell_min, sell_max) = settings.ema9_buy_rsi, settings.ema9_sell_rsi
    return rsi_filter(
        level,
        buy,
        rsi,
        ema9_buy_min=buy_min,
        ema9_sell_max=sell_max,
        sma20_band=settings.sma20_rsi,
        ema9_buy_max=buy_max,
        ema9_sell_min=sell_min,
    )


def reentry_stop(direction: Direction, candle_high: float, candle_low: float, tick: float) -> float:
    """One tick beyond a candle (v3.31: the 30-second entry candle; v3.30: the 5-minute touch
    candle): above its high for a sell, below its low for a buy, on the tick grid rounded away
    from the price."""
    if direction == "buy":
        return math.floor((candle_low - tick) / tick + EPSILON) * tick
    return math.ceil((candle_high + tick) / tick - EPSILON) * tick


def floor_stop(
    direction: Direction, stop: float, trigger: float, min_stop_bp: float, tick: float
) -> float:
    """U1 (PRD v3.38): the farther of `stop` and `min_stop_bp` from the entry `trigger` (below it
    for a buy, above for a sell), the floor on the tick grid rounded away from the price. 0 bp:
    `stop` as it is."""
    if min_stop_bp <= 0:
        return stop
    share = min_stop_bp / 1e4
    if direction == "buy":
        far = math.floor(trigger * (1 - share) / tick + EPSILON) * tick
        return min(stop, far)
    far = math.ceil(trigger * (1 + share) / tick - EPSILON) * tick
    return max(stop, far)


@dataclass(frozen=True)
class State:
    """A trade's re-entries: the VWAP cross a retest already re-entered on, and the count."""

    vwap_used: datetime | None = None  # the cross candle's close
    signals: int = 0


@dataclass(frozen=True)
class Signal:
    """A re-entry at one 5-minute close: one slice, a stop entry at the close."""

    direction: Direction
    level: str  # "EMA 9", "SMA 20" or "VWAP"
    average: float  # the level's price at the close
    time: datetime  # the touch candle's close
    open: float
    high: float
    low: float
    close: float  # where the stop entry goes
    rsi: float | None
    stop: float  # one tick beyond the touch candle (`reentry_stop`)
    reason: str
    cross: datetime | None = None  # VWAP: the cross candle's close
    on_30s: bool = False
    """v3.31: the entry and its stop come from each 30-second close after this one (`entry_stop`);
    False (v3.30): a stop at `close` with `stop`, from this 5-minute close."""
    kind: Literal["reentry", "pullback"] = "reentry"
    """v3.37 (#311): an arming inside the forming candle may be a pullback slice's (§3), entered
    on the same 30 s entry; it keeps the pullback slice's own rules (C2 counts the slices
    entered, the 25 bp minimum stop, the break-even moves, no time stop)."""
    intra: bool = False
    """v3.37: armed inside the forming 5-minute candle (`intra_candle.py`); `time` is then that
    candle's open (the last 5-minute close), the arming lapses at its close."""
    armed_at: datetime | None = None
    """v3.37: when the touch was seen; the first entry candle is the 30 s candle that closes
    after it (the one the touch is in)."""

    @property
    def extreme(self) -> float:
        """The touch candle's high (a sell) or low (a buy): the stop's reference."""
        return self.low if self.direction == "buy" else self.high

    def data(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "average": round(self.average, 2),
            "touch_time": self.time,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "rsi": None if self.rsi is None else round(self.rsi, 2),
            "stop": None if self.on_30s else self.stop,
            "cross": self.cross,
            "entry": "30 s" if self.on_30s else "5 min",
            **({"intra_candle": True, "kind": self.kind, "armed_at": self.armed_at}
               if self.intra else {}),
        }  # fmt: skip

    @property
    def is_reentry(self) -> bool:
        """A re-entry's arming (§7), not a pullback slice's armed inside the candle (#311)."""
        return self.kind == "reentry"


@dataclass(frozen=True)
class Check:
    """The re-entry test at one 5-minute close: a signal, or why not (journaled)."""

    signal: Signal | None
    reason: str
    failed: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()  # averages touched whose RSI or retest did not pass

    @property
    def fired(self) -> bool:
        return self.signal is not None


def vwap_first_hour(start: datetime) -> bool:
    """A candle starting in 00:00-01:00 UTC: the session VWAP has just reset (v3.31)."""
    return start.astimezone(UTC).hour == 0


def vwap_cross(
    ind: IndicatorSet, i: int, direction: Direction, since: datetime, first_hour: bool = False
) -> int | None:
    """The cross before candle `i`, for a retest at `i`: the candle after the latest one whose
    close is not on the trend side of the VWAP (not below it for a sell), when it is earlier than
    `i` and closed at or after `since`; None: no cross (every close on the trend side since the
    trade began, or the latest close is across). With `first_hour` (v3.31), a cross candle that
    starts in 00:00-01:00 UTC is no cross."""
    buy = direction == "buy"
    m = i - 1
    while m >= 0:
        v, close = ind.vwap[m], ind.candles[m].close
        if v is None:
            return None
        across = close <= v + EPSILON if buy else close >= v - EPSILON
        if across:
            break
        m -= 1
    if m < 0:
        return None
    j = m + 1
    if j >= i or ind.candles[j].end < since:
        return None
    if first_hour and vwap_first_hour(ind.candles[j].start):
        return None
    return j


def strong_trend(
    ind: IndicatorSet, i: int, direction: Direction, body_candles: int = 5
) -> tuple[bool, str]:
    """v3.31's strong trend at candle `i`, and the reading in words. For a sell: close < EMA 9 <
    SMA 20, close < VWAP, and SMA 20 - EMA 9 >= the mean body of the last `body_candles` candles
    (#222's measure, `continuation.trend_test`). A buy mirrors it."""
    from agentic_daytrade_lab.trading.continuation import trend_test  # it imports this module

    buy = direction == "buy"
    sign = 1 if buy else -1
    close = ind.candles[i].close
    ema9, sma20, vwap = ind.ema9[i], ind.sma20[i], ind.vwap[i]
    if ema9 is None or sma20 is None or vwap is None:
        return False, "no strong trend: the averages are not known yet"
    gap, body, _ = trend_test(ind, i, direction, body_candles, 1.0)
    if gap is None or body is None:
        return False, "no strong trend: too few candles for the mean body"
    apart = sign * gap
    lt, gt = ("above", "below") if buy else ("below", "above")
    failed: list[str] = []
    if not sign * (close - ema9) > EPSILON:
        failed.append(f"the close {close:,.1f} is not {lt} EMA 9 {ema9:,.1f}")
    if not apart > EPSILON:
        failed.append(f"EMA 9 {ema9:,.1f} is not {lt} SMA 20 {sma20:,.1f}")
    if not sign * (close - vwap) > EPSILON:
        failed.append(f"the close is not {lt} the VWAP {vwap:,.1f}")
    if apart > EPSILON and apart < body - EPSILON:
        failed.append(
            f"EMA 9 is not apart from SMA 20 by the average body ({apart:,.1f} < {body:,.1f})"
        )
    reading = (
        f"close {close:,.1f}, EMA 9 {ema9:,.1f}, SMA 20 {sma20:,.1f}, VWAP {vwap:,.1f}, "
        f"gap {apart:,.1f} vs body {body:,.1f}"
    )
    if failed:
        return False, f"no strong trend: {'; '.join(failed)} ({reading})"
    return True, f"a strong trend ({reading}; SMA 20 {gt} EMA 9 by at least the body)"


def beyond_x5(direction: Direction, price: float, x5: tuple[float, float] | None) -> bool:
    """`price` beyond the far edge of the trade's X5 (below its bottom for a sell): the slice's
    last exit there would be a loss."""
    if x5 is None:
        return False
    return price > x5[1] + EPSILON if direction == "buy" else price < x5[0] - EPSILON


def assess(
    state: State,
    ind: IndicatorSet,
    i: int,
    direction: Direction,
    *,
    since: datetime,
    open_slices: int,
    working: int = 0,
    gate: bool,
    settings: ReentrySettings = DEFAULT_REENTRY,
    x5_taken: bool = False,
    x5: tuple[float, float] | None = None,
) -> tuple[State, Check]:
    """The re-entry test at candle `i` (a 5-minute close) of a trade decided at `since`, with
    `open_slices` open and `working` entries working (the build's next slice). v3.31 also reads
    `x5_taken` (an exit of the trade filled at X5) and `x5` (the trade's X5 now)."""
    if not settings.enabled:
        return state, Check(None, "re-entries are off", ("off",))
    v331 = settings.rules == "v3.31"
    buy = direction == "buy"
    c = ind.candles[i]
    rsi = ind.rsi14[i]
    tick = settings.tick
    failed = []
    if open_slices < 1:
        failed.append("no slice open")
    if open_slices + working >= settings.max_slices:
        failed.append(f"{settings.max_slices} slices")
    if not gate:
        failed.append("flow")
    trend_note = ""
    if v331:
        if x5_taken:
            failed.append("after X5")
        if beyond_x5(direction, c.close, x5):
            failed.append("beyond X5")
        strong, trend_note = strong_trend(ind, i, direction, settings.body_candles)
        if not strong:
            failed.append("trend")
    notes: list[str] = []
    chosen: Signal | None = None
    for name, series in ((EMA9, ind.ema9), (SMA20, ind.sma20), (VWAP, ind.vwap)):
        level = series[i]
        if level is None:
            continue
        touched = c.low <= level + EPSILON if buy else c.high >= level - EPSILON
        back = c.close > level + EPSILON if buy else c.close < level - EPSILON
        if not touched or not back:
            continue
        extreme = c.low if buy else c.high
        touch = (
            f"{'low' if buy else 'high'} {extreme:,.1f} {'≤' if buy else '≥'} {name} "
            f"{level:,.1f}, close {c.close:,.1f} back {'above' if buy else 'below'} it"
        )
        cross: datetime | None = None
        if name == VWAP:
            if v331 and vwap_first_hour(c.start):
                notes.append(f"{touch}, but in the first UTC hour (the VWAP has just reset)")
                continue
            j = vwap_cross(ind, i, direction, since, first_hour=v331)
            if j is None:
                notes.append(f"{touch}, but no cross before it in the trade: not a retest")
                continue
            cross = ind.candles[j].end
            if state.vwap_used == cross:
                notes.append(f"{touch}, but the cross of {cross:%H:%M} was already re-entered")
                continue
            limit = settings.vwap_retest_max_candles
            if limit is not None and i - j > limit:
                notes.append(f"{touch}, but {i - j} candles after the cross (limit {limit})")
                continue
            rule = f"a retest after the cross of {cross:%H:%M}, no RSI filter"
        else:
            ok, rule = settings_filter(name, buy, rsi, settings)
            if not ok:
                notes.append(f"{touch}, but {rule}")
                continue
        stop = reentry_stop(direction, c.high, c.low, tick)
        extreme_name = "low" if buy else "high"
        if v331:
            reason = (
                f"re-entry at {name}: {touch}, {rule}; {trend_note}; armed until the next "
                f"5-minute close: one slice, a {direction}-stop at each 30 s close, its stop one "
                f"tick beyond that candle's {extreme_name}"
            )
        else:
            reason = (
                f"re-entry at {name}: {touch}, {rule}; one slice, a {direction}-stop at the "
                f"close {c.close:,.1f}, its stop {stop:g} one tick beyond the candle's "
                f"{extreme_name}"
            )
        chosen = Signal(direction, name, level, c.end, c.open, c.high, c.low, c.close, rsi, stop,
                        reason, cross, on_30s=v331)  # fmt: skip
        break
    if chosen is None:
        why = "; ".join(notes) if notes else "no trend-side touch of EMA 9, SMA 20 or VWAP"
        return state, Check(None, f"no re-entry: {why}", ("touch", *failed), tuple(notes))
    if failed:
        reason = f"no re-entry ({', '.join(failed)}): {chosen.reason}"
        if "trend" in failed:
            notes.append(trend_note)
        return state, Check(None, reason, tuple(failed), tuple(notes))
    state = replace(state, signals=state.signals + 1)
    if chosen.cross is not None:
        state = replace(state, vwap_used=chosen.cross)
    return state, Check(chosen, chosen.reason, (), tuple(notes))


def safe_trigger(direction: Direction, trigger: float, stop: float) -> bool:
    """The stop entry's trigger on the safe side of its stop (below it for a sell)."""
    return trigger > stop + EPSILON if direction == "buy" else trigger < stop - EPSILON


def entry_stop(
    signal: Signal, high: float, low: float, settings: ReentrySettings, *, trigger: float
) -> float:
    """The working stop entry's own stop: v3.31, one tick beyond the 30-second candle whose close
    sets the entry (`high`, `low`: that candle's), at least `min_stop_bp` from the entry's
    `trigger` (U1, `floor_stop`); v3.30, the touch candle's (`Signal.stop`)."""
    if not signal.on_30s:
        return signal.stop
    stop = reentry_stop(signal.direction, high, low, settings.tick)
    return floor_stop(signal.direction, stop, trigger, settings.min_stop_bp, settings.tick)


def time_stop_at(fill_time: datetime, settings: ReentrySettings) -> datetime | None:
    """The 30-second close at which the time stop reads a re-entry filled at `fill_time`: the
    `time_stop_candles`-th close after the fill (the first is the close of the candle the fill
    is in). None: no time stop (v3.30, or `time_stop_candles` None)."""
    n = settings.time_stop_candles
    if settings.rules != "v3.31" or n is None:
        return None
    seconds = THIRTY_S.total_seconds()
    first = math.floor(fill_time.timestamp() / seconds) * seconds + seconds
    return datetime.fromtimestamp(first, tz=UTC) + (n - 1) * THIRTY_S


def time_stop_due(direction: Direction, entry: float, close: float) -> bool:
    """The time stop fires: the close is not beyond the entry in the trade's favour (>= the entry
    for a sell, <= for a buy)."""
    return close <= entry + EPSILON if direction == "buy" else close >= entry - EPSILON


def time_stop_reason(direction: Direction, entry: float, close: float, n: int) -> str:
    side = "below" if direction == "sell" else "above"
    return (
        f"{TIME_STOP}: the 30 s close {close:g}, {n} closes after the fill at {entry:g}, is not "
        f"{side} the entry: the re-entered slice closes at market"
    )


# --- v3.34: the owner's 30-second entry on the running candle (the bot) -----------------------


def adverse_threshold(
    entry_range: float, recent_ranges: Sequence[float], settings: ReentrySettings
) -> tuple[float, float | None]:
    """The move against the next candle needs (v3.34): max(`adverse_frac` x the entry candle's
    range, `adverse_vol_frac` x the median of `recent_ranges`), never under one tick (a flat
    candle and no history would otherwise take any print); and that median (None: no candles)."""
    median = statistics.median(recent_ranges) if recent_ranges else None
    vol = 0.0 if median is None else settings.adverse_vol_frac * median
    return max(settings.adverse_frac * entry_range, vol, settings.tick), median


def row_price(row: FlowRow) -> float | None:
    """A one-second flow row's price: the middle of its top of book at the second's end (one
    side when only one is known; None when neither is)."""
    bid, ask = row.best_bid, row.best_ask
    if bid is not None and ask is not None:
        return (bid + ask) / 2
    return bid if bid is not None else ask


@dataclass(frozen=True)
class Watch:
    """v3.34: the candle running after one entry candle, as the bot watches it. A short waits for
    it to rise `threshold` above `close` (a long: to fall), then rests a stop order at `close`."""

    direction: Direction
    start: datetime  # the entry candle's close: the running candle's open
    close: float  # the entry candle's close: the stop order's trigger
    threshold: float
    entry_range: float
    median_range: float | None
    high: float | None = None  # the running candle's high and low so far (`observe`)
    low: float | None = None
    last: float | None = None  # its last price seen
    seen: datetime | None = None  # the newest flow second read into it
    reached: bool = False  # the move against came
    placed_at: datetime | None = None  # the stop order went out
    label: str | None = None  # its entry order
    why: str | None = None  # why no order went out yet (journaled once)
    stopped: bool = False  # cancelled inside the candle (the gate): no new order in it
    done: bool = False  # filled and its stop set

    @property
    def end(self) -> datetime:
        return self.start + THIRTY_S

    @property
    def adverse(self) -> float:
        """The move against so far: the running high above the close for a short (the low under
        it for a long), 0 when none."""
        if self.direction == "buy":
            return 0.0 if self.low is None else max(self.close - self.low, 0.0)
        return 0.0 if self.high is None else max(self.high - self.close, 0.0)

    @property
    def adverse_reached(self) -> bool:
        return self.adverse >= self.threshold - EPSILON

    @property
    def far_side(self) -> bool:
        """The last price on the adverse side of the trigger (above it for a short): a stop
        order there rests instead of triggering at once."""
        if self.last is None:
            return False
        if self.direction == "buy":
            return self.last < self.close - EPSILON
        return self.last > self.close + EPSILON

    def data(self) -> dict[str, Any]:
        return {
            "entry_candle": self.start,
            "trigger": self.close,
            "threshold": round(self.threshold, 2),
            "entry_range": round(self.entry_range, 2),
            "median_range": None if self.median_range is None else round(self.median_range, 2),
            "high": self.high,
            "low": self.low,
            "adverse": round(self.adverse, 2),
        }


def start_watch(
    direction: Direction, entry: Candle, recent: Sequence[Candle], settings: ReentrySettings
) -> Watch:
    """The watch on the candle after `entry` (a closed 30 s candle): the threshold from its range
    and the median range of the last `adverse_median_candles` of `recent` (closed 30 s candles
    up to and including `entry`)."""
    ranges = [c.high - c.low for c in recent if c.end <= entry.end]
    ranges = ranges[-settings.adverse_median_candles :]
    span = entry.high - entry.low
    threshold, median = adverse_threshold(span, ranges, settings)
    return Watch(direction, entry.end, entry.close, threshold, span, median)


def observe(watch: Watch, rows: Iterable[FlowRow], until: datetime | None = None) -> Watch:
    """The running candle's high, low and last price with the one-second rows not yet read: rows
    inside the candle, newer than `watch.seen`, and (with `until`, the fill's time) only those
    whose second ended by it (a row's price is its top of book at the second's end). A min and a
    max per row: nothing else."""
    high, low, last, seen = watch.high, watch.low, watch.last, watch.seen
    for row in rows:
        t = row.time
        if t < watch.start or t >= watch.end or (seen is not None and t <= seen):
            continue
        if until is not None and row.end > until:
            continue
        price = row_price(row)
        if price is None:
            continue
        high = price if high is None else max(high, price)
        low = price if low is None else min(low, price)
        last, seen = price, t
    if seen == watch.seen:
        return watch
    return replace(watch, high=high, low=low, last=last, seen=seen)


def fill_stop(watch: Watch, tick: float, min_stop_bp: float = 0.0) -> float:
    """The slice's stop as of the fill: one tick beyond the running candle's high for a short
    (its low for a long), the trigger counted in (the candle opened at it); with `min_stop_bp`
    (U1, `ReentrySettings.min_stop_bp`), at least that far from the trigger (`floor_stop`)."""
    high = watch.close if watch.high is None else max(watch.high, watch.close)
    low = watch.close if watch.low is None else min(watch.low, watch.close)
    stop = reentry_stop(watch.direction, high, low, tick)
    return floor_stop(watch.direction, stop, watch.close, min_stop_bp, tick)
