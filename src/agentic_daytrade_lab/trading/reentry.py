"""Re-entries (PRD v3.30 E4 §7, #262; tier 2): in the trend, EMA 9, SMA 20 and VWAP are pullbacks,
not exits; a pullback to one of them re-enters one slice.

The owner's decision of 2026-12-23 (`docs/product/decisions/2026-12-23-averages-are-pullbacks-in-
trend.md`), correcting the re-entry RSI of 2026-12-18 (whose values were inverted):

    | Re-entry at | Short (in a sell trend) | Long (in a buy trend) |
    |-------------|-------------------------|-----------------------|
    | EMA 9       | RSI <= 35               | RSI >= 65             |
    | SMA 20      | 40 <= RSI <= 60         | 40 <= RSI <= 60       |
    | VWAP        | no RSI filter, a retest | no RSI filter, a retest |

    - The re-entered slice's stop: one tick beyond the high (a short; the low for a long) of the
      5-minute candle that touched the average, the candle whose close decides the re-entry. It
      replaces the pullback's 30-second low and the break-even after exit 2 for that slice.
    - The VWAP re-entry is a retest. For a short: a 5-minute close below the VWAP after closes
      above it (the cross); then a later candle whose high reaches the VWAP and that closes back
      below it (the rejection), with no close above the VWAP in between (a close across voids the
      cross). A touch with no earlier cross is not a VWAP re-entry. The stop one tick above the
      retest candle's high. A long mirrors it.
    - Before the first exit too: a trade still building re-enters one slice on a trend-side
      pullback. It is an exception to the DCA order (§3), within C2 (at most 5 slices open), and
      it adds one exit (one exit per slice). On the same candle as a pullback slice (#222), one
      slice is added, not two.
    - Unchanged: the 5-minute decision, the §3 timing, the flow gate, C2, one exit per slice,
      no re-entries after C4.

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
- *The order:* EMA 9, SMA 20, VWAP; the first that passes is the re-entry; a touch whose RSI
  fails is a note (journaled).
- *The flow gate:* `entries.flow_gate` for our side at the close (and at each 30-second close
  while the entry works).
- *C4 and the rest of the constitution:* the slice is sized by `check_order` with
  `Intent.REENTRY` (C4 refuses re-entries once the day's target is reached) and C2's drawdown
  cap, every open slice to its own stop (`pullback.slice_amount`).

**Its entry** (the bot and the replay): a stop at the 5-minute close (the last 30-second close),
moved to each next 30-second close while the gate is go and the trigger stays on the safe side of
its stop, until the next 5-minute close: an unfilled one is then cancelled. Its stop is
`reentry_stop`, fixed from the touch candle; the break-even moves leave it out
(`exits.Position.own_stops`).

The same RSI table is the trend continuation's (§2, `continuation.py`, through `rsi_filter`).

Pure: no clock, no I/O.
"""

import math
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.trading.entries import EPSILON, Direction

EMA9, SMA20, VWAP = "EMA 9", "SMA 20", "VWAP"
LEVELS = (EMA9, SMA20, VWAP)
EVENT = "reentry"
"""The journal's event: a re-entry signal (`status` "signal") or a touch not taken ("skipped")."""


class ReentrySettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook, PRD v3.30 §7). E5 (M7) calibrates them; the owner approves."""

    version: str = "2026-12-23-averages-are-pullbacks"
    enabled: bool = False
    """Off live for now (2026-12-23): the quick replay (2026-12-06 to 12-19) had re-entries
    at -11.7 bp a trade against -8.6 without them. The full-history replay decides, and the
    owner approves turning them on. The replay's `--averages-pullbacks` runs them on."""
    ema9_buy_rsi_min: float = Field(default=65.0, ge=0, le=100)
    """A long's re-entry at EMA 9 needs RSI >= this (in a buy trend)."""
    ema9_sell_rsi_max: float = Field(default=35.0, ge=0, le=100)
    """A short's re-entry at EMA 9 needs RSI <= this (in a sell trend)."""
    sma20_rsi: tuple[float, float] = (40.0, 60.0)
    """A re-entry at SMA 20 needs the RSI within these bounds, both included."""
    vwap_retest_max_candles: int | None = Field(default=None, ge=1)
    """The retest within this many 5-minute candles of the cross; None: no limit (for now)."""
    max_slices: int = Field(default=5, ge=1)
    """C2: at most this many slices open, the re-entry's working entry included."""
    tick: float = Field(default=0.5, gt=0)

    @model_validator(mode="after")
    def _band(self) -> "ReentrySettings":
        if self.sma20_rsi[0] > self.sma20_rsi[1]:
            raise ValueError("the SMA 20 RSI band's low is above its high")
        return self


DEFAULT_REENTRY = ReentrySettings()


def rsi_filter(
    level: str,
    buy: bool,
    rsi: float | None,
    *,
    ema9_buy_min: float,
    ema9_sell_max: float,
    sma20_band: tuple[float, float],
) -> tuple[bool, str]:
    """The RSI table (§7, corrected 2026-12-23): whether the RSI allows a pullback entry at
    `level` for a buy (`buy`) or a sell, and the rule in words. The RSI follows the trend."""
    if level == VWAP:
        return True, "no RSI filter at VWAP"
    shown = "none" if rsi is None else f"{rsi:.1f}"
    if level == EMA9:
        if buy:
            ok = rsi is not None and rsi >= ema9_buy_min - EPSILON
            return ok, f"RSI {shown} (≥ {ema9_buy_min:g} at EMA 9)"
        ok = rsi is not None and rsi <= ema9_sell_max + EPSILON
        return ok, f"RSI {shown} (≤ {ema9_sell_max:g} at EMA 9)"
    low, high = sma20_band
    ok = rsi is not None and low - EPSILON <= rsi <= high + EPSILON
    return ok, f"RSI {shown} ({low:g}-{high:g} at SMA 20)"


def settings_filter(
    level: str, buy: bool, rsi: float | None, settings: ReentrySettings = DEFAULT_REENTRY
) -> tuple[bool, str]:
    return rsi_filter(
        level,
        buy,
        rsi,
        ema9_buy_min=settings.ema9_buy_rsi_min,
        ema9_sell_max=settings.ema9_sell_rsi_max,
        sma20_band=settings.sma20_rsi,
    )


def reentry_stop(direction: Direction, candle_high: float, candle_low: float, tick: float) -> float:
    """One tick beyond the touch candle: above its high for a sell, below its low for a buy, on
    the tick grid rounded away from the price."""
    if direction == "buy":
        return math.floor((candle_low - tick) / tick + EPSILON) * tick
    return math.ceil((candle_high + tick) / tick - EPSILON) * tick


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
            "stop": self.stop,
            "cross": self.cross,
        }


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


def vwap_cross(ind: IndicatorSet, i: int, direction: Direction, since: datetime) -> int | None:
    """The cross before candle `i`, for a retest at `i`: the candle after the latest one whose
    close is not on the trend side of the VWAP (not below it for a sell), when it is earlier than
    `i` and closed at or after `since`; None: no cross (every close on the trend side since the
    trade began, or the latest close is across)."""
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
    return j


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
) -> tuple[State, Check]:
    """The re-entry test at candle `i` (a 5-minute close) of a trade decided at `since`, with
    `open_slices` open and `working` entries working (the build's next slice)."""
    if not settings.enabled:
        return state, Check(None, "re-entries are off", ("off",))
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
            j = vwap_cross(ind, i, direction, since)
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
        reason = (
            f"re-entry at {name}: {touch}, {rule}; one slice, a {direction}-stop at the close "
            f"{c.close:,.1f}, its stop {stop:g} one tick beyond the candle's "
            f"{'low' if buy else 'high'}"
        )
        chosen = Signal(direction, name, level, c.end, c.open, c.high, c.low, c.close, rsi, stop,
                        reason, cross)  # fmt: skip
        break
    if chosen is None:
        why = "; ".join(notes) if notes else "no trend-side touch of EMA 9, SMA 20 or VWAP"
        return state, Check(None, f"no re-entry: {why}", ("touch", *failed), tuple(notes))
    if failed:
        reason = f"no re-entry ({', '.join(failed)}): {chosen.reason}"
        return state, Check(None, reason, tuple(failed), tuple(notes))
    state = replace(state, signals=state.signals + 1)
    if chosen.cross is not None:
        state = replace(state, vwap_used=chosen.cross)
    return state, Check(chosen, chosen.reason, (), tuple(notes))


def safe_trigger(direction: Direction, trigger: float, stop: float) -> bool:
    """The stop entry's trigger on the safe side of its stop (below it for a sell)."""
    return trigger > stop + EPSILON if direction == "buy" else trigger < stop - EPSILON
