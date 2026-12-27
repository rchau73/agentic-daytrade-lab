"""Pullback slices (PRD v3.25 E4 §3, #222; tier 2): in a clear trend, a touch of EMA 9 with a
rejection adds the next slice to the open trade, even beyond the previous fill.

The owner's decision of 2026-12-20 (`docs/product/decisions/2026-12-20-pullback-slices.md`), for
a long; a sell mirrors every line:

    With a trade already open (at least one slice filled, fewer than 5), on a 5-minute close:
    - Trend: EMA 9 is above SMA 20 by at least the average body of the last 5 candles (the test
      the trend-continuation rule already uses);
    - Touch: the candle's low reached EMA 9 (low <= EMA 9), and the candle did not close below
      SMA 20;
    - Rejection: the candle closed above EMA 9;
    - No close across the average: the touch candle opens and closes above EMA 9. A 5-minute
      close across SMA 20 against the trade (below it for a long) is read as the trend ending:
      no more pullback slices in that trade;
    - No lateral market: between the wall ranges, if EMA 9 and SMA 20 crossed 2 or more times in
      the last 12 five-minute candles there is no pullback slice; inside a wall range the
      standard rule applies and this test is not used;
    - Flow: the gate is go (as for every entry).
    - RSI (PRD v3.36, 2026-12-27, `decisions/2026-12-27-pullback-slices-live.md`): the re-entries'
      table at EMA 9, RSI >= 65 for a long, <= 35 for a short.
    Then the next slice is placed with the usual entry and may fill above the previous fill. Adds
    only. Its own stop one tick beyond the touch candle's low, at least 25 bp from its fill;
    earlier slices keep theirs; C2's cap counts every slice to its own stop. Exits: 1 = 1.

**How each condition is read** (the readings chosen, a long):

- *A trade open with fewer than 5 slices:* at least one slice open, and fewer than
  `max_slices` entered in the trade (a slice an exit closed still counts: a trade is up to 5).
- *The trend* is `continuation.trend_test` on the 5-minute indicators: gap = EMA 9 - SMA 20 at the
  close, body = the mean |close - open| of the last `body_candles` candles, this one included.
- *The touch and the rejection:* low <= EMA 9, open > EMA 9 and close > EMA 9 (strictly), close >=
  SMA 20 (implied by the trend, checked all the same).
- *The setup ends* (`State.ended`) at a 5-minute close below SMA 20 once the trend has been seen
  in this trade (a close with the trend test true while the trade is open): a long bought at the
  put range in a fall closes below SMA 20 before any trend exists, and that is not "the trend
  ending". After it, no pullback slice in that trade.
- *Crossings* (`crossings`): the sign of EMA 9 - SMA 20 changes between consecutive candles; the
  `lateral_window` candles ending at the touch candle are each compared with the one before (12
  comparisons). A zero difference keeps the previous sign. Not warm: no pullback slice.
- *Between the wall ranges / inside one* (`in_a_wall_range`): the touch candle's close inside a
  ranked wall range of either side (ranks 1-3), borders included, is "inside"; else "between".
- *The RSI* (v3.36): the 5-minute RSI 14 at the touch candle's close, read with the re-entries'
  table (`reentry.settings_filter` at EMA 9, `ReentrySettings.ema9_buy_rsi` /
  `ema9_sell_rsi`: one set of values for both; since U1, PRD v3.38, 50-60 for a long and 40-50
  for a short); no RSI (not warm) fails it. Its figure is in
  the slice's reason. `PullbackSettings.rsi_table=False`: the 20/12 rule without it (research).
- *The flow gate:* `entries.flow_gate` for our side, read at the close (the bot) or at each 30 s
  close (the bot's live entry and the replay).
- *Where it may add:* the edge rule does not apply; the entry is not placed beyond X5's far edge
  (the next wall range on the trade's side, the last exit's target) when it is known
  (`within_bounds`).

**Its entry** (live): a stop at the 5-minute close (the last 30 s close), moved to each next 30 s
close while unfilled and the gate is go (cancelled while it is no-go), until the next 5-minute
close: then an unfilled one is cancelled and that close is read again. Its stop is computed from
the entry's trigger: a buy stop fills at or above it, so the stop is at least `min_stop_bp` below
any fill (a sell mirrors it).

**Shadow mode** (`ShadowSlice`, `shadow_on_close`): the same signal journalled with `shadow: true`
against the open trade, a hypothetical stop entry at the close that fills when a later 30 s candle
trades one tick through it before the next 5-minute close, then followed to its own stop, its
planned exit (the exits' plan with it as one more slice: 1 = 1, `planned_exit`), the break-even
that pays its fees once the trade's first exit is taken, or the trade's end. Never an order.

Pure: no clock, no I/O.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.trading import exits, reentry
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    cap_slice,
    check_order,
)
from agentic_daytrade_lab.trading.continuation import trend_test
from agentic_daytrade_lab.trading.entries import EPSILON, Direction
from agentic_daytrade_lab.trading.playbook import ranked_walls

Mode = Literal["off", "shadow", "live"]
SETUP = "pullback slice"
SLICE_EVENT = "shadow pullback slice"
"""A shadow pullback slice's signal, hypothetical fill, stop move or expiry (`status`)."""
EXIT_EVENT = "shadow pullback exit"
"""Its hypothetical exit: the last line, `final`, with its R and BTC after fees."""
LIVE_EVENT = "pullback"
"""Live mode: the signal (`status` "signal") and the setup's end ("ended")."""
FIVE_MINUTES = timedelta(minutes=5)


class PullbackSettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook). E5 calibrates the numbers; the owner approves (PRD §2)."""

    version: str = "2026-12-27-pullback-slices-live"
    mode: Mode = "live"
    """off: nothing; shadow: journalled, never an order; live: the slice is placed (#222). Live
    since PRD v3.36 (2026-12-27); shadow from 2026-12-20 to then."""
    rsi_table: bool = True
    """PRD v3.36: the EMA 9 touch needs the re-entries' RSI (`reentry.ReentrySettings`). False:
    the 20/12 rule without it (the replay's comparison)."""
    body_candles: int = Field(default=5, ge=1)
    min_gap_bodies: float = Field(default=1.0, ge=0)
    min_stop_bp: float = Field(default=25.0, ge=0)
    """The minimum stop distance from the fill, in basis points (the 25 bp minimum stop)."""
    tick: float = Field(default=0.5, gt=0)
    max_slices: int = Field(default=5, ge=1)
    lateral_window: int = Field(default=12, ge=2)
    """The 5-minute candles the lateral test reads (one hour)."""
    lateral_crosses: int = Field(default=2, ge=1)
    """This many crossings of EMA 9 and SMA 20 in the window, between the walls: lateral."""


DEFAULT_PULLBACK = PullbackSettings()


# --- the detector --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """One 5-minute candle as the detector reads it."""

    time: datetime  # its close
    open: float
    high: float
    low: float
    close: float
    ema9: float
    sma20: float
    body: float  # the mean body of the last `body_candles` candles
    crosses: int  # EMA 9 / SMA 20 crossings in the lateral window
    in_range: bool  # the close is inside a wall range: the lateral test is not used
    rsi: float | None = None  # the 5-minute RSI 14 at its close (v3.36); None: not warm


def crossings(ind: IndicatorSet, i: int, window: int) -> int | None:
    """How often EMA 9 - SMA 20 changed sign over the `window` candles ending at `i`, each
    compared with the one before; a zero keeps the sign before. None: not warm."""
    first = i - window
    if first < 0:
        return None
    diffs = []
    for j in range(first, i + 1):
        e, s = ind.ema9[j], ind.sma20[j]
        if e is None or s is None:
            return None
        diffs.append(e - s)
    count = 0
    sign = 0
    for d in diffs:
        now = 1 if d > EPSILON else -1 if d < -EPSILON else sign
        if sign and now and now != sign:
            count += 1
        sign = now or sign
    return count


def in_a_wall_range(price: float, walls: WallRow | None) -> bool:
    """The price inside a ranked wall range of either side (ranks 1-3), borders included."""
    for side in ("put", "call"):
        for w in ranked_walls(walls, side):
            if w.low - EPSILON <= price <= w.high + EPSILON:
                return True
    return False


def reading_at(
    ind: IndicatorSet,
    i: int,
    in_range: bool,
    settings: PullbackSettings = DEFAULT_PULLBACK,
) -> Reading | None:
    """Candle `i` of the 5-minute indicators as a `Reading`; None while they are not warm."""
    c = ind.candles[i]
    ema9, sma20 = ind.ema9[i], ind.sma20[i]
    _, body, _ = trend_test(ind, i, "buy", settings.body_candles, settings.min_gap_bodies)
    crosses = crossings(ind, i, settings.lateral_window)
    if ema9 is None or sma20 is None or body is None or crosses is None:
        return None
    rsi = ind.rsi14[i]
    return Reading(c.end, c.open, c.high, c.low, c.close, ema9, sma20, body, crosses, in_range, rsi)


@dataclass(frozen=True)
class State:
    """The pullback setup of one trade: whether its trend was seen, and why it ended."""

    trend_seen: bool = False
    ended: str | None = None
    signals: int = 0


@dataclass(frozen=True)
class Check:
    """The detector's answer at one 5-minute close, with its figures (journalled)."""

    direction: Direction
    fired: bool
    reason: str
    reading: Reading
    gap: float
    failed: tuple[str, ...] = ()
    ended: bool = False  # this close ended the setup (a close across SMA 20)

    @property
    def extreme(self) -> float:
        """The touch candle's low (a long) or high (a sell): the stop's reference."""
        return self.reading.low if self.direction == "buy" else self.reading.high

    def data(self) -> dict[str, Any]:
        r = self.reading
        return {
            "touch_time": r.time,
            "open": r.open,
            "high": r.high,
            "low": r.low,
            "close": r.close,
            "ema9": round(r.ema9, 2),
            "sma20": round(r.sma20, 2),
            "gap": round(self.gap, 2),
            "body": round(r.body, 2),
            "crosses": r.crosses,
            "in_range": r.in_range,
            "rsi": None if r.rsi is None else round(r.rsi, 2),
            "failed": list(self.failed),
        }


def assess(
    state: State,
    r: Reading,
    direction: Direction,
    *,
    filled: int,
    gate: bool,
    settings: PullbackSettings = DEFAULT_PULLBACK,
    rsi_settings: reentry.ReentrySettings = reentry.DEFAULT_REENTRY,
) -> tuple[State, Check]:
    """The pullback test at one 5-minute close of an open trade with `filled` slices entered (a
    trade is up to 5 slices, C2: a slice an exit closed still counts; the caller passes it only
    while some slice is open). v3.36: the RSI at EMA 9 from `rsi_settings`, the re-entries'
    table (the bot passes its own re-entry settings, so both read the same values)."""
    buy = direction == "buy"
    sign = 1 if buy else -1
    gap = r.ema9 - r.sma20
    trend = sign * gap > 0 and sign * gap >= settings.min_gap_bodies * r.body - EPSILON
    if filled >= 1 and trend and not state.trend_seen:
        state = replace(state, trend_seen=True)
    across = sign * (r.close - r.sma20) < -EPSILON  # a long's close below SMA 20
    avg = "EMA 9 - SMA 20" if buy else "SMA 20 - EMA 9"
    rsi_ok, rsi_rule = reentry.settings_filter(reentry.EMA9, buy, r.rsi, rsi_settings)
    figures = (f"{rsi_rule}, " if settings.rsi_table else "") + (
        f"{avg} {sign * gap:,.1f} vs body {r.body:,.1f}, low {r.low:g}, high {r.high:g}, "
        f"open {r.open:g}, close {r.close:g}, EMA 9 {r.ema9:,.1f}, SMA 20 {r.sma20:,.1f}, "
        f"{r.crosses} crossings, {'inside a wall range' if r.in_range else 'between the walls'}"
    )
    if state.ended is not None:
        return state, Check(direction, False, f"setup ended: {state.ended}", r, gap, ("ended",))
    if filled >= 1 and state.trend_seen and across:
        why = f"5-minute close {r.close:g} {'below' if buy else 'above'} SMA 20 {r.sma20:,.1f}"
        state = replace(state, ended=why)
        reason = f"the trend ends: {why}; no more pullback slices in this trade"
        return state, Check(direction, False, reason, r, gap, ("SMA 20",), ended=True)
    failed = []
    if filled < 1:
        failed.append("no trade open")
    if filled >= settings.max_slices:
        failed.append(f"{settings.max_slices} slices")
    if not trend:
        failed.append("trend")
    touched = r.low <= r.ema9 + EPSILON if buy else r.high >= r.ema9 - EPSILON
    if not touched:
        failed.append("touch")

    def above(x: float) -> bool:  # on the trade's side of EMA 9 (above it for a long)
        return x > r.ema9 + EPSILON if buy else x < r.ema9 - EPSILON

    if not above(r.close):
        failed.append("rejection")
    if not above(r.open):
        failed.append("open across EMA 9")
    if across:
        failed.append("close across SMA 20")
    if not r.in_range and r.crosses >= settings.lateral_crosses:
        failed.append("lateral")
    if settings.rsi_table and not rsi_ok:
        failed.append("RSI")
    if not gate:
        failed.append("flow")
    fired = not failed
    if fired:
        state = replace(state, signals=state.signals + 1)
        reason = f"pullback slice: touch of EMA 9 and rejection in the trend ({figures})"
    else:
        reason = f"no pullback slice ({', '.join(failed)}): {figures}"
    return state, Check(direction, fired, reason, r, gap, tuple(failed))


# --- its stop, its size, where it may add -------------------------------------------------------


def pullback_stop(
    direction: Direction,
    extreme: float,
    fill: float,
    settings: PullbackSettings = DEFAULT_PULLBACK,
) -> float:
    """One tick beyond the touch candle's low (a long), at least `min_stop_bp` from `fill`:
    whichever is farther, on the tick grid rounded away from the price."""
    tick = settings.tick
    share = settings.min_stop_bp / 1e4
    if direction == "buy":
        stop = min(extreme - tick, fill * (1 - share))
        return math.floor(stop / tick + EPSILON) * tick
    stop = max(extreme + tick, fill * (1 + share))
    return math.ceil(stop / tick - EPSILON) * tick


def within_bounds(direction: Direction, price: float, x5: tuple[float, float] | None) -> bool:
    """Not beyond X5's far edge (the next wall range's top for a long) when it is known."""
    if x5 is None:
        return True
    return price <= x5[1] + EPSILON if direction == "buy" else price >= x5[0] - EPSILON


def slice_amount(
    account: AccountState,
    held: Sequence[tuple[Leg, float]],
    trigger: float,
    stop: float,
    size: float,
    config: ConstitutionConfig,
    taker_fee: float | None,
    now: datetime,
    intent: Intent = Intent.ENTRY,
) -> tuple[float, str | None]:
    """One slice of B / 5 after `check_order` and C2's drawdown cap, every open slice in `held`
    counted to its own stop and this one to `stop`: the amount, or 0 and why. A re-entry (§7,
    #262) passes `Intent.REENTRY`: C4 refuses it once the day's target is reached."""
    if size < config.contract_usd:
        return 0.0, "refused by C2: B / 5 is below one contract"
    verdict = check_order(account, Order(intent, slices=1, amount=size, has_stop=True), now, config)
    if isinstance(verdict, Refused):
        return 0.0, f"refused by {verdict.rule}: {verdict.detail}"
    cap = cap_slice(account, [], Leg(size, trigger), stop, config, taker_fee, held)
    if cap.amount <= 0:
        return 0.0, f"refused by C2: {cap.reason()}"
    return cap.amount, None


# --- shadow mode ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShadowSlice:
    """A hypothetical pullback slice against the real open trade (shadow mode)."""

    id: str  # "P-<trade>-<n>": a string, never a live trade's number
    trade: int
    direction: Direction
    signal_time: datetime
    trigger: float
    extreme: float
    amount: float
    expires: datetime
    entry: float | None = None
    entry_time: datetime | None = None
    stop: float | None = None
    initial_stop: float | None = None
    done: bool = False

    @property
    def side(self) -> exits.Side:
        return "long" if self.direction == "buy" else "short"

    @property
    def risk_btc(self) -> float:
        if self.entry is None or self.initial_stop is None:
            return 0.0
        return self.amount * abs(1 / self.entry - 1 / self.initial_stop)

    def state(self) -> dict[str, Any]:
        """What the monitor reads back (`monitor/shadow.py`): the trade card's fields."""
        risk = 0.0
        if self.entry is not None and self.initial_stop is not None:
            risk = abs(self.entry - self.initial_stop)
        return {
            "setup": SETUP,
            "side": self.direction,
            "live_trade": self.trade,
            "signal_time": self.signal_time,
            "entry_time": self.entry_time,
            "entry": self.entry,
            "stop": self.stop,
            "initial_stop": self.initial_stop,
            "risk": risk,
            "amount_usd": self.amount,
            "size_note": f"one slice of B / 5 added to trade {self.trade} (hypothetical)",
            "score": 0.0,
            "target": None,
            "runner": False,
        }


def start_shadow(
    check: Check, trade: int, number: int, amount: float
) -> tuple[ShadowSlice, dict[str, Any]]:
    """The hypothetical slice a fired check makes: a stop at the close until the next 5-minute
    close, and its `shadow pullback slice` line (status "signal")."""
    r = check.reading
    s = ShadowSlice(
        id=f"P-{trade}-{number}",
        trade=trade,
        direction=check.direction,
        signal_time=r.time,
        trigger=r.close,
        extreme=check.extreme,
        amount=amount,
        expires=r.time + FIVE_MINUTES,
    )
    return s, _line(s, SLICE_EVENT, status="signal", reason=check.reason, **check.data())


def planned_exit(
    s: ShadowSlice,
    position: exits.Position | None,
    market: exits.Market5m | None,
    settings: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
) -> float | None:
    """The limit the exits would rest for the hypothetical slice as one more slice of the real
    trade (1 = 1: it takes the next unused ladder level), or None."""
    if s.entry is None or position is None or market is None:
        return None
    slice_ = exits.Slice(s.id, s.entry, s.amount, s.amount, s.stop or s.entry)
    combined = replace(position, slices=(*position.slices, slice_))
    for order in exits.resting_exits(combined, market, settings):
        if any(label == s.id for label, _ in order.allocations):
            return order.price
    return None


def break_even_for(
    s: ShadowSlice,
    position: exits.Position | None,
    settings: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
) -> float | None:
    """After the trade's first exit: the break-even that pays its fees of the open slices with
    the hypothetical one, or None before."""
    if s.entry is None or position is None or position.steps_taken == 0:
        return None
    slice_ = exits.Slice(s.id, s.entry, s.amount, s.amount, s.stop or s.entry)
    return exits.break_even_stop(replace(position, slices=(*position.slices, slice_)), settings)


def shadow_on_close(
    s: ShadowSlice,
    candle: Candle,
    *,
    trade_open: bool,
    exit_price: float | None,
    break_even: float | None,
    settings: PullbackSettings = DEFAULT_PULLBACK,
    taker_fee: float = 0.0005,
) -> tuple[ShadowSlice, list[dict[str, Any]]]:
    """The hypothetical slice at a 30 s close: filled, stopped, moved, exited or expired.

    The worse order inside a bar, as the replay's: the stop before the exit."""
    if s.done or candle.end <= s.signal_time:
        return s, []
    tick = settings.tick
    sign = 1 if s.direction == "buy" else -1
    fav, adverse = (candle.high, candle.low) if sign > 0 else (candle.low, candle.high)
    lines: list[dict[str, Any]] = []
    if s.entry is None:
        if not trade_open or candle.end > s.expires:
            why = "the trade ended" if not trade_open else "not filled by the next 5-minute close"
            s = replace(s, done=True)
            return s, [_line(s, SLICE_EVENT, status="expired", reason=why)]
        if sign * (fav - s.trigger) < tick - EPSILON:
            return s, []
        fill = (candle.open if sign * (candle.open - s.trigger) >= 0 else s.trigger) + sign * tick
        stop = pullback_stop(s.direction, s.extreme, fill, settings)
        s = replace(s, entry=fill, entry_time=candle.end, stop=stop, initial_stop=stop)
        lines.append(
            _line(
                s,
                SLICE_EVENT,
                status="entry",
                price=fill,
                stop=stop,
                reason=f"hypothetical fill {fill:g}, its own stop {stop:g}",
            )
        )
    assert s.entry is not None and s.stop is not None
    if sign * (adverse - s.stop) <= 0:
        word = "stop" if s.stop == s.initial_stop else "break-even stop"
        price = (candle.open if sign * (candle.open - s.stop) <= 0 else s.stop) - sign * tick
        return _exit(s, price, word, False, taker_fee, lines)
    if not trade_open:
        price = candle.close - sign * tick
        return _exit(s, price, "closed with the trade", False, taker_fee, lines)
    if exit_price is not None and sign * (fav - exit_price) >= tick - EPSILON:
        return _exit(s, exit_price, "exit", True, taker_fee, lines)
    moves = break_even is not None and sign * (break_even - s.stop) > EPSILON
    if moves and break_even is not None and sign * (candle.close - break_even) > EPSILON:
        s = replace(s, stop=break_even)
        why = f"the trade's first exit: its stop to break-even {break_even:g}"
        lines.append(_line(s, SLICE_EVENT, status="update", stop=break_even, reason=why))
    return s, lines


def _exit(
    s: ShadowSlice,
    price: float,
    word: str,
    maker: bool,
    taker_fee: float,
    lines: list[dict[str, Any]],
) -> tuple[ShadowSlice, list[dict[str, Any]]]:
    assert s.entry is not None
    sign = 1 if s.direction == "buy" else -1
    gross = sign * s.amount * (1 / s.entry - 1 / price)
    fees = s.amount * taker_fee / s.entry + (0.0 if maker else s.amount * taker_fee / price)
    net = gross - fees
    risk = s.risk_btc
    r = net / risk if risk > 0 else 0.0
    s = replace(s, done=True)
    lines.append(
        _line(
            s,
            EXIT_EVENT,
            exit=word,
            label=word,
            price=price,
            fraction=1.0,
            r=round(r, 4),
            pnl_btc=round(net, 8),
            result_r=round(r, 4),
            result_btc=round(net, 8),
            fees_btc=round(fees, 8),
            final=True,
        )
    )
    return s, lines


def _line(s: ShadowSlice, event: str, **fields: Any) -> dict[str, Any]:
    return {
        "event": event,
        "shadow": True,
        "setup": SETUP,
        "id": s.id,
        "trade": s.id,
        "live_trade": s.trade,
        "side": s.direction,
        **fields,
        "state": s.state(),
    }
