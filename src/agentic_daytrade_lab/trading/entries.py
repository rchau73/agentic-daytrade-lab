"""Entries (PRD §9 E4 §3-§4, C2-C5; tier 2): a stop at the last 30-second close, moved with each
new close, only inside the range or its edge, behind a continuous flow gate.

The owner's decision of 2026-12-18 (`docs/product/decisions/2026-12-18-entries-at-the-range.md`,
PRD v3.16 E4 §3), for a sell; a buy mirrors every line:

    1. The decision is taken at the 5-minute close: a close inside the range, or a rejection.
    2. The flow is a go/no-go gate, read continuously after the 5-minute close [...]. Go means
       the aggression is on our side [...]. While the gate says no-go, there is no working
       entry: a pending stop is cancelled. The decision still stands until the next 5-minute
       close.
    3. With the decision and the gate both go, a sell stop is placed at the close of the last
       30-second candle.
    4. While the stop has not filled, each new 30-second close inside the range or its edge
       moves the stop to that close.
    5. The edge is one half-width of the range beyond its border, on the side the price leaves
       toward [...]. No slice is placed or moved beyond the edge. This is the chase limit.
    6. The next slice follows the same rule from the next 30-second close [...], up to 5 slices
       of B ÷ 5. A trade may stay smaller.
    7. The initial stop follows §4 as before.

The owner's decision of 2026-12-18 after trade 5992083 (`docs/product/decisions/2026-12-18-dca-
entries-and-swing-stop.md`, PRD v3.19 E4 §3/§4, #149) changes 6 and 7, for a buy:

    E2 to E5 always enter below the previous fill, like a DCA. Each next slice is still a
    buy-stop at a 30-second close; it is placed or moved only to a 30-second close below the
    previous slice's fill price. There is no fixed step. [...] One stop for the whole trade:
    the previous 5-minute swing low, the last confirmed one when the trade is decided. Every
    slice shares it, and it does not move while the trade is built. [...] If the swing low is
    beyond the range's edge (the bottom minus one half-width), the stop goes at the edge.

It replaces the pullback mechanics of #107 (a stop one tick past the active candle after a
30-second close against us, flow checked per candle, a slice living one candle) and #122's
far-side "no chasing" for rejections.

**The zone.** The range plus its edge: one half-width ((top - bottom) ÷ 2, the walls'
`half_width_pct` of the wall) beyond the border the price leaves toward. A sell at the call
range: [bottom - half-width, top]; a buy at the put range: [bottom, top + half-width]. Both ends are
inside. A close inside the range and a rejection use the same zone.

**The gate** (`flow_gate`): the monitor meter's decay (#113, `frontend/src/lib/aggression.ts`)
over the one-second flow rows (#20): each second's buy and sell aggression weighs
2^(-age / half-life), age from the second's end to `now`, summed over 10 half-lives. Go when
our side's decayed volume beats the other's: `ours - theirs > gate_min_net` and
`ours >= gate_min_ratio * theirs`. No row within `gate_max_age` of `now` is no-go (stale flow).
The half-life and the thresholds are settings; E5 M3 calibrates them.

The rules as implemented (a sell; a buy mirrors it):

| When                                        | The bot                                        |
|---------------------------------------------|------------------------------------------------|
| the gate turns go, nothing working, the     | places a sell stop-limit at that close (after  |
| last close is in the zone and unused        | `check_order`), limit a few ticks below        |
| the gate turns no-go                        | cancels the working stop (a part fill counts   |
|                                             | as a slice); the decision stands               |
| a 30 s close, a working stop, not filled,   | moves the stop to that close (`private/edit`)  |
| the close in the zone, the gate go          |                                                |
| a 30 s close, nothing working, in the zone, | places the next slice's stop at that close     |
| the gate go                                 |                                                |
| a 30 s close outside the zone, or at or     | cancels the working stop; nothing placed there |
| beyond the trade's stop                     |                                                |
| a 30 s close not above the previous slice's | nothing placed; a working stop stays where it  |
| fill (a sell; E2-E5, the DCA rule)          | is                                             |
| the working stop filled                     | one slice; the next starts at the next close   |
| 5 slices filled (C2)                        | ends the build                                 |

- **A part fill** is counted as one slice at the next close (or when the gate turns no-go), and
  the rest is cancelled.
- **The DCA rule (E2-E5, 2026-12-18):** the next slice's stop is placed or moved only to a 30 s
  close strictly above the previous slice's fill price (a sell; below it for a buy), the
  exchange's average fill, or its trigger before the fill is seen. No fixed step. The zone,
  the edge and the gate stand.
- **The drawdown cap (C2, 2026-12-19, #152):** before a slice is placed or its working stop
  moved, `constitution.cap_slice` checks the trade's loss if the filled slices and this one
  were stopped at the trade's stop (fees and one tick included) against the drawdown left.
  Too big: the slice is placed smaller, at least one contract; a working stop that no longer
  fits is cancelled and replaced by a smaller one; nothing fits: no slice, journaled
  "capped by the drawdown left: room X BTC, needs Y BTC" (in BTC since #168).
- **The stop (E4 §4, 2026-12-18, `initial_stop`):** set when the trade is decided, at the last
  5-minute swing high confirmed by then (a fractal of `swing_fractal` candles on each side)
  above the decision's close (a sell), clamped to the edge: never above the call range's top
  plus one half-width. No such swing known: the edge. On the tick grid, rounded away from the
  price.
  One price for every slice: the order client places each fill's reduce-only stop there the
  moment it fills (C7), and it does not move while the trade is built (the break-even moves
  after exits 1 and 2 are the exits', `exits.py`). A 30 s close at or beyond it places nothing.
  A trend continuation (#143) keeps its own stop, the confirming candle's extreme.
- **The build ends** at 5 slices, at exit 1, at the next 5-minute decision that differs, on
  close-all, or by the owner's stop-bot (`end_build`, called by the bot).
- **No slice without a decision:** a `Build` is made only from a look-to-buy or look-to-sell
  5-minute decision (`start_build`), and its range is that decision's range.

Pure: no clock, no I/O, no orders. `on_close` (each 30 s close) and `on_flow` (each flow
second) return the next `Build`, the orders to send (`PlaceSlice`, `MoveSlice`, `CancelSlice`)
and the journal events; `entry_orders.py` sends them through the order client
(#100) and writes the journal.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, Swing, SwingKind, known_swings
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    Cap,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    cap_slice,
    check_order,
)
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule
from agentic_daytrade_lab.trading.quiet_days import SizeReason

THIRTY_SECONDS = timedelta(seconds=30)
EPSILON = 1e-9
GATE_HORIZON = 10
"""Seconds older than this many half-lives weigh under 0.1 %: the gate stops summing there (as
the monitor's meter)."""

Direction = Literal["buy", "sell"]

# The journal's event kinds.
SLICE = "slice"  # a slice's stop-limit is placed
MOVED = "moved"  # the working stop-limit moved to a new 30 s close
NO_SLICE = "no slice"  # a close with no stop: outside the zone, or the gate is no-go
GATE = "gate"  # the flow gate turned go or no-go
REFUSED = "refused"  # the constitution (or the order client) refused the slice
CANCELLED = "cancelled"  # the working stop-limit is cancelled, unfilled
FILLED = "filled"  # a slice filled: the trade's stop now covers it
STOP = "stop"  # an exchange-side stop changed (the adapter)
ENDED = "build ended"  # no more slices for this trade


class EntrySettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook). The gate's half-life and thresholds are the starting rule:
    E5 M3 calibrates them, and the owner approves any change (PRD §2)."""

    version: str = "2026-12-27-gate-1.2-slip-10"
    max_slices: int = Field(default=5, ge=1)  # C2: at most 5 slices of B ÷ 5
    dca_order: bool = False
    """The DCA order (2026-12-18): E2-E5 only at a better price than the previous fill. Removed
    by the owner 2026-12-27 (`decisions/2026-12-27-no-dca-order.md`): it selected losers (a trade
    going our way stayed at 1 slice). True: the 2026-12-18 rule, for the comparison replays."""
    tick: float = Field(default=0.5, gt=0)  # BTC-PERPETUAL's price step
    limit_offset_ticks: int = Field(default=20, ge=0)
    """The stop-limit's limit is this many ticks past its trigger: the slippage a slice accepts.
    20 ticks = 10 points since PRD v3.41 (2026-12-27, the owner; was 4, the testnet proof #100)."""
    gate_half_life: timedelta = timedelta(seconds=15)  # the meter's default (#113); E5 M3
    gate_min_net: float = Field(default=0.0, ge=0)  # E5 M3 calibrates
    """Go needs our side's decayed aggression to beat the other's by more than this (USD)."""
    gate_min_ratio: float = Field(default=1.2, gt=0)  # PRD v3.41 (2026-12-27); E5 M3 calibrates
    """Go needs our side's decayed aggression to be at least this x the other side's."""
    gate_max_age: timedelta = timedelta(seconds=5)
    """No flow second ended within this of `now`: the flow is stale, the gate is no-go."""
    swing_fractal: int = Field(default=SWING_FRACTAL, ge=1)
    """The 5-minute swing: a fractal of this many candles on each side (2026-12-18; E5 M5). It
    is the stop's swing, and the bot computes the 5-minute swings of X4, the continuation
    breakout and the chart's markers with it."""


DEFAULT_SETTINGS = EntrySettings()


# --- the flow gate -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Gate:
    """The gate and the figures it read, journaled when it turns and with every slice."""

    go: bool
    reason: str
    seconds: int  # one-second rows summed
    ours: float  # our side's decayed aggressor volume (sells for a sell), USD
    theirs: float

    @property
    def net(self) -> float:
        return self.ours - self.theirs


def flow_gate(
    rows: Sequence[FlowRow],
    direction: Direction,
    now: datetime,
    settings: EntrySettings = DEFAULT_SETTINGS,
) -> Gate:
    """The decayed net aggression of the rows that ended by `now`, as the monitor's meter."""
    half = settings.gate_half_life.total_seconds()
    seen = {row.time: row for row in rows if row.end <= now}.values()
    buy = direction == "buy"
    ours = theirs = 0.0
    count = 0
    newest: datetime | None = None
    for row in seen:
        age = (now - row.end).total_seconds()
        if age > GATE_HORIZON * half:
            continue
        weight = 2 ** (-age / half)
        ours += (row.buy_volume if buy else row.sell_volume) * weight
        theirs += (row.sell_volume if buy else row.buy_volume) * weight
        count += 1
        newest = row.end if newest is None else max(newest, row.end)
    side, other = ("buy", "sell") if buy else ("sell", "buy")
    figures = f"decayed {side} {ours:,.0f} vs {other} {theirs:,.0f} (half-life {half:g} s)"
    if newest is None or now - newest > settings.gate_max_age:
        return Gate(False, "no-go: no recent flow", count, ours, theirs)
    go = ours - theirs > settings.gate_min_net and ours >= settings.gate_min_ratio * theirs
    return Gate(go, f"{'go' if go else 'no-go'}: {figures}", count, ours, theirs)


# --- the trade being built -----------------------------------------------------------------------


@dataclass(frozen=True)
class Slice:
    """One entry order. `number` is its order's number in the trade (the label's last part):
    a cancelled, unfilled order's number is never reused."""

    number: int
    trigger: float
    limit: float
    stop: float
    amount: float  # USD
    placed_at: datetime
    filled: float = 0.0  # USD filled when it was counted
    price: float | None = None  # the average fill price, when the order client had seen it

    @property
    def fill(self) -> float:
        """Its fill price: the exchange's average, or its trigger before a fill was seen."""
        return self.trigger if self.price is None else self.price


@dataclass(frozen=True)
class Build:
    """One trade being built, from its 5-minute decision until its build ends."""

    trade: int
    direction: Direction
    decided_at: datetime
    range_low: float  # the decision's put range (a buy) or call range (a sell)
    range_high: float
    last_close: float | None
    """The last 30 s close a stop may still be placed at; None once a fill or a refusal used it,
    or when it closed outside the zone."""
    rejection: bool = False  # which rule fired (#122): journaled, the same zone
    slices: tuple[Slice, ...] = ()  # the filled ones
    pending: Slice | None = None  # the working stop-limit
    stop: float | None = None  # where the filled slices' stops rest
    orders: int = 0  # entry orders sent in this trade
    gate: bool | None = None  # the gate's last reading (None: not read yet)
    ended: str | None = None
    continuation: bool = False
    """A trend continuation's pullback entry (#143): its zone is the range and both edges."""
    fixed_stop: float | None = None
    """The trade's one stop, set when it is decided and shared by every slice (E4 §4): the
    previous 5-minute swing, edge-limited (`initial_stop`); a continuation's, the confirming
    candle's extreme (#143). None (a build from before it was journaled): the edge."""
    stop_reason: str = ""
    """Why the stop is there, journaled with the trade: "stop 45,462 = swing low 19:50 UTC"."""

    @property
    def filled(self) -> float:
        return sum(s.filled for s in self.slices)

    @property
    def half_width(self) -> float:
        return (self.range_high - self.range_low) / 2

    @property
    def zone(self) -> tuple[float, float]:
        """The range and its edge, one half-width beyond the border the price leaves toward.
        A continuation's (#143): the range and both its edges."""
        if self.continuation:
            return self.range_low - self.half_width, self.range_high + self.half_width
        if self.direction == "buy":
            return self.range_low, self.range_high + self.half_width
        return self.range_low - self.half_width, self.range_high

    def in_zone(self, price: float) -> bool:
        low, high = self.zone
        return low - EPSILON <= price <= high + EPSILON

    @property
    def previous_fill(self) -> float | None:
        """The last filled slice's fill price: E2-E5 enter only beyond it (None before E1)."""
        return self.slices[-1].fill if self.slices else None

    def beyond_previous_fill(self, price: float) -> bool:
        """The DCA rule (2026-12-18): strictly below the previous fill (a buy), above (a sell).
        True for E1."""
        ref = self.previous_fill
        if ref is None:
            return True
        return price < ref - EPSILON if self.direction == "buy" else price > ref + EPSILON

    @property
    def edge(self) -> float:
        """Where the stop may lie at the farthest: the range's far border plus one half-width,
        on the side a losing trade goes (the bottom for a buy)."""
        if self.direction == "buy":
            return self.range_low - self.half_width
        return self.range_high + self.half_width


def initial_stop(
    direction: Direction,
    swings: Sequence[Swing],
    close: float,
    now: datetime,
    range_low: float,
    range_high: float,
    tick: float = DEFAULT_SETTINGS.tick,
) -> tuple[float, str]:
    """E4 §4 (2026-12-18): the trade's one stop and why, for a decision at `now` closing at
    `close`. A buy: the last 5-minute swing low confirmed by `now` (`known_swings`) below the
    close, never below the edge (the range's bottom minus one half-width); none known: the edge.
    A sell mirrors it. On the tick grid, rounded away from the price.

    A swing low at or above the close cannot be a buy's stop, so the last one below it is used.
    """
    buy = direction == "buy"
    half = (range_high - range_low) / 2
    edge = range_low - half if buy else range_high + half
    kind = SwingKind.LOW if buy else SwingKind.HIGH
    name = "swing low" if buy else "swing high"
    side = "below" if buy else "above"
    found = [
        s
        for s in known_swings(swings, now)
        if s.kind is kind and (s.price < close if buy else s.price > close)
    ]
    swing = max(found, key=lambda s: s.time) if found else None
    if swing is None:
        stop = _on_grid(edge, buy, tick)
        reason = f"no 5-minute {name} known {side} the close {_num(close)}"
        return stop, f"stop {_num(stop)} = the edge ({reason})"
    when = f"{swing.time:%H:%M} UTC"
    if (swing.price < edge) if buy else (swing.price > edge):
        stop = _on_grid(edge, buy, tick)
        return stop, f"stop {_num(stop)} = the edge ({name} {_num(swing.price)} {when} beyond it)"
    stop = _on_grid(swing.price, buy, tick)
    return stop, f"stop {_num(stop)} = {name} {when}"


def start_build(decision: Decision, trade: int, *, swings: Sequence[Swing]) -> Build:
    """The build a 5-minute decision opens. No slice without a look-to decision and its range.

    `swings`: the 5-minute swings (`swing_fractal` on each side); the stop is `initial_stop`."""
    snapshot = decision.snapshot
    if decision.action is Action.LOOK_TO_BUY:
        direction: Direction = "buy"
        bounds = snapshot.put_range
    elif decision.action is Action.LOOK_TO_SELL:
        direction = "sell"
        bounds = snapshot.call_range
    else:
        raise ValueError(f"no slice without a decision: the decision was {decision.action.value}")
    if bounds is None:
        raise ValueError("the decision has no wall range")
    stop, reason = initial_stop(
        direction, swings, snapshot.close, decision.time, bounds[0], bounds[1]
    )
    build = Build(
        trade=trade,
        direction=direction,
        decided_at=decision.time,
        range_low=bounds[0],
        range_high=bounds[1],
        last_close=snapshot.close,  # the 5-minute close is the last 30 s close
        rejection=decision.rule is Rule.REJECTION,
        fixed_stop=stop,
        stop_reason=reason,
    )
    return build if build.in_zone(snapshot.close) else replace(build, last_close=None)


# --- what to send, and what to journal -----------------------------------------------------------


@dataclass(frozen=True)
class SliceSize:
    """One slice: B ÷ 5 of notional (#109, #152), B ÷ 10 on a quiet day (#214), before the
    drawdown cap. `factor` and `reason` are the day's size (`quiet_days.DaySize`), journaled
    with each slice."""

    amount: float  # USD contracts (Deribit's inverse perpetual: multiples of 10)
    factor: float = 1.0  # 1: B ÷ 5; 0.5: B ÷ 10 on a quiet day
    reason: SizeReason | None = None  # "weekend", "holiday", "year-end"; None at full size

    def journal(self) -> dict[str, Any]:
        """The size's fields on a slice's journal line."""
        return {"size_factor": self.factor, "size_reason": self.reason}


@dataclass(frozen=True)
class PlaceSlice:
    trade: int
    slice: int
    direction: Direction
    amount: float
    trigger: float
    limit: float
    stop: float


@dataclass(frozen=True)
class MoveSlice:
    """Move the working stop-limit (not filled) to a new trigger and limit, and its stop."""

    trade: int
    slice: int
    trigger: float
    limit: float
    stop: float


@dataclass(frozen=True)
class CancelSlice:
    trade: int
    slice: int


Command = PlaceSlice | MoveSlice | CancelSlice


@dataclass(frozen=True)
class Event:
    """One journal line: what happened to the trade's entries, and why."""

    time: datetime
    trade: int
    direction: Direction
    kind: str
    reason: str
    slice: int | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    build: Build
    commands: tuple[Command, ...] = ()
    events: tuple[Event, ...] = ()


@dataclass(frozen=True)
class Context:
    """What placing a slice needs: the account for `check_order` and the drawdown cap, the
    slice's size, and the taker fee the exchange quoted (None: the constitution's)."""

    account: AccountState
    size: SliceSize
    settings: EntrySettings = DEFAULT_SETTINGS
    constitution: ConstitutionConfig | None = None
    taker_fee: float | None = None
    held: tuple[tuple[Leg, float], ...] = ()
    """The trade's open slices outside this build (a pullback slice, #222), each with its own
    stop: C2's cap counts them too."""


class _Steps:
    """The build, the commands and the events of one call, as they accumulate."""

    def __init__(
        self,
        build: Build,
        now: datetime,
        context: Context | None,
        pending_price: float | None = None,
    ) -> None:
        self.build = build
        self.now = now
        self._context = context
        self.pending_price = pending_price  # the working slice's average fill price, if seen
        self.commands: list[Command] = []
        self.events: list[Event] = []

    def event(self, kind: str, reason: str, number: int | None = None, **data: Any) -> None:
        build = self.build
        self.events.append(
            Event(self.now, build.trade, build.direction, kind, reason, number, data)
        )

    def step(self) -> Step:
        return Step(self.build, tuple(self.commands), tuple(self.events))

    @property
    def context(self) -> Context:
        assert self._context is not None, "placing needs the account and the slice's size"
        return self._context

    # --- the working stop ---

    def count_fill(self, filled: float, why: str) -> None:
        """The working stop filled (or partly): one slice; the rest of a part fill is cancelled."""
        pending = self.build.pending
        if pending is None or filled <= EPSILON:
            return
        if filled < pending.amount - EPSILON:
            self.commands.append(CancelSlice(self.build.trade, pending.number))
        done = replace(pending, filled=filled, price=self.pending_price)
        build = self.build
        self.build = replace(
            build, slices=(*build.slices, done), pending=None, stop=pending.stop, last_close=None
        )
        max_slices = self.context.settings.max_slices
        self.event(
            FILLED,
            f"slice {len(self.build.slices)} of {max_slices} filled {filled:g} USD at "
            f"{done.fill:g}{why}; the trade's stop at {pending.stop:g} covers "
            f"{self.build.filled:g} USD",
            pending.number,
            filled=filled,
            price=done.fill,
            stop=pending.stop,
            slices=len(self.build.slices),
            protected=self.build.filled,
        )

    def cancel(self, filled: float, reason: str) -> None:
        """No working entry: cancel it (a part fill counts as a slice)."""
        pending = self.build.pending
        if pending is None:
            return
        if filled > EPSILON:
            self.count_fill(filled, f" before {reason}")
            return
        self.commands.append(CancelSlice(self.build.trade, pending.number))
        self.build = replace(self.build, pending=None)
        self.event(CANCELLED, f"{reason}: the working stop is cancelled", pending.number)

    def read_gate(self, gate: Gate) -> None:
        if gate.go != self.build.gate:
            self.event(GATE, f"flow gate {gate.reason}", **_gate_data(gate))
        self.build = replace(self.build, gate=gate.go)

    def full(self) -> bool:
        return len(self.build.slices) >= self.context.settings.max_slices

    def end(self, reason: str) -> None:
        pending = self.build.pending
        if pending is not None:
            self.commands.append(CancelSlice(self.build.trade, pending.number))
            self.build = replace(self.build, pending=None)
        self.build = replace(self.build, ended=reason)
        build = self.build
        self.event(
            ENDED,
            reason,
            slices=len(build.slices),
            filled=build.filled,
            stop=build.stop,
        )

    def stop_for(self) -> float:
        """The trade's one stop (E4 §4): every slice carries it."""
        return _stop(self.build, self.context.settings.tick)

    def beyond_stop(self, price: float) -> bool:
        """A stop at `price` would not be at least a tick inside the trade's stop."""
        stop, tick = self.stop_for(), self.context.settings.tick
        gap = price - stop if self.build.direction == "buy" else stop - price
        return gap < tick - EPSILON

    def limit_for(self, trigger: float) -> float:
        settings = self.context.settings
        offset = settings.limit_offset_ticks * settings.tick
        return trigger + offset if self.build.direction == "buy" else trigger - offset

    def cap(self, price: float, amount: float) -> Cap:
        """C2's drawdown cap for a slice of `amount` at `price`, with the filled slices, all
        stopped at the trade's stop, and the trade's other open slices at their own (#222)."""
        context = self.context
        filled = [Leg(s.filled, s.fill) for s in self.build.slices if s.filled > EPSILON]
        return cap_slice(
            context.account,
            filled,
            Leg(amount, price),
            self.stop_for(),
            context.constitution or ConstitutionConfig(),
            context.taker_fee,
            context.held,
        )

    def capped_out(self, cap: Cap, signal: str, gate: Gate) -> None:
        """Nothing fits in the drawdown left: no slice at this close."""
        self.build = replace(self.build, last_close=None)
        detail = cap.reason()
        self.event(
            REFUSED,
            f"{signal}; refused by C2: {detail}",
            rule="C2",
            detail=detail,
            room=round(cap.room, 8),
            needs=round(cap.needs, 8),
            **_gate_data(gate),
        )

    def place_or_move(self, price: float, gate: Gate, signal: str) -> None:
        """A stop-limit at `price`: move the working one there, or place the next slice.

        The drawdown cap (C2) is checked first, on a move too: a working stop that no longer
        fits is cancelled and, if a smaller one fits, a new slice of that size is placed."""
        build = self.build
        settings = self.context.settings
        stop = self.stop_for()
        limit = self.limit_for(price)
        pending = build.pending
        if pending is not None:
            if abs(pending.trigger - price) <= EPSILON and abs(pending.stop - stop) <= EPSILON:
                return
            cap = self.cap(price, pending.amount)
            if cap.amount >= pending.amount - EPSILON:
                self.commands.append(MoveSlice(build.trade, pending.number, price, limit, stop))
                self.build = replace(
                    build, pending=replace(pending, trigger=price, limit=limit, stop=stop)
                )
                self.event(
                    MOVED,
                    f"{signal}: the working {build.direction} stop moves from "
                    f"{pending.trigger:g} to {price:g}, limit {limit:g}, stop on fill {stop:g}",
                    pending.number,
                    trigger=price,
                    limit=limit,
                    stop=stop,
                    **_gate_data(gate),
                )
                return
            self.commands.append(CancelSlice(build.trade, pending.number))
            self.build = build = replace(build, pending=None)
            self.event(
                CANCELLED,
                f"{signal}: {cap.reason()}: the working stop of {pending.amount:g} USD is "
                "cancelled",
                pending.number,
                room=round(cap.room, 8),
                needs=round(cap.needs, 8),
            )
        context = self.context
        size = context.size.amount
        if size < (context.constitution or ConstitutionConfig()).contract_usd:
            self.build = replace(build, last_close=None)
            self.event(
                REFUSED,
                f"{signal}; refused by C2: B / 5 is below one contract (no B today?)",
                rule="C2",
                detail="B / 5 is below one contract",
                **_gate_data(gate),
            )
            return
        verdict = check_order(
            context.account,
            Order(Intent.ENTRY, slices=1, amount=size, has_stop=True),
            self.now,
            context.constitution or ConstitutionConfig(),
        )
        if isinstance(verdict, Refused):
            self.build = replace(build, last_close=None)
            self.event(
                REFUSED,
                f"{signal}; refused by {verdict.rule}: {verdict.detail}",
                rule=verdict.rule,
                detail=verdict.detail,
                **_gate_data(gate),
            )
            return
        cap = self.cap(price, size)
        if cap.amount <= 0:
            self.capped_out(cap, signal, gate)
            return
        number = build.orders + 1
        amount = cap.amount
        self.build = replace(
            build,
            pending=Slice(number, price, limit, stop, amount, self.now),
            orders=number,
        )
        self.commands.append(
            PlaceSlice(build.trade, number, build.direction, amount, price, limit, stop)
        )
        smaller = f"; {cap.reason()}: {amount:g} USD of {size:g}" if cap.capped else ""
        self.event(
            SLICE,
            f"{signal}: {build.direction} stop-limit for slice {len(build.slices) + 1} of "
            f"{settings.max_slices}, trigger {price:g}, limit {limit:g}, stop on fill {stop:g}"
            f"{smaller}",
            number,
            amount=amount,
            trigger=price,
            limit=limit,
            stop=stop,
            room=round(cap.room, 8),
            needs=round(cap.needs, 8),
            capped=cap.capped,
            **context.size.journal(),
            **_gate_data(gate),
        )


def on_close(
    build: Build,
    candle: Candle,
    *,
    flow: Sequence[FlowRow],
    context: Context,
    now: datetime,
    pending_filled: float = 0.0,
    pending_price: float | None = None,
) -> Step:
    """The build at a 30-second close (the table in the module docstring).

    `pending_filled`: what the order client saw fill of the working stop-limit, and
    `pending_price` its average fill price (None: not seen yet, the trigger stands in). Raises
    ValueError for a candle that is not 30 s, still forming, or from before the decision.
    """
    if candle.interval != THIRTY_SECONDS:
        raise ValueError(f"expected a 30-second candle, got {candle.interval}")
    if candle.end > now:
        raise ValueError("the 30-second candle has not closed yet")
    if candle.end <= build.decided_at:
        raise ValueError("the 30-second candle closed before the decision")
    if build.ended is not None:
        return Step(build)

    run = _Steps(build, now, context, pending_price)
    run.count_fill(pending_filled, " within its candle")  # a part fill: the rest is cancelled

    if run.full():
        run.end(f"{context.settings.max_slices} slices filled")
        return run.step()

    price = candle.close
    gate = flow_gate(flow, build.direction, now, context.settings)
    run.read_gate(gate)
    low, high = run.build.zone
    signal = f"30 s close {price:g}"
    if not run.build.in_zone(price):
        run.build = replace(run.build, last_close=None)
        where = f"outside the range and its edge [{low:g}, {high:g}]"
        run.cancel(0.0, f"{signal} {where}")
        run.event(NO_SLICE, f"{signal} {where}: no stop there")
        return run.step()
    if run.beyond_stop(price):
        run.build = replace(run.build, last_close=None)
        where = f"at or beyond the trade's stop {run.stop_for():g}"
        run.cancel(0.0, f"{signal} {where}")
        run.event(NO_SLICE, f"{signal} {where}: no stop there")
        return run.step()
    if context.settings.dca_order and not run.build.beyond_previous_fill(price):
        run.build = replace(run.build, last_close=None)
        side = "below" if build.direction == "buy" else "above"
        previous = run.build.previous_fill
        kept = " the working stop stays where it is" if run.build.pending else " no stop"
        run.event(
            NO_SLICE,
            f"{signal} not {side} the previous slice's fill {previous:g} (DCA):{kept}",
            previous_fill=previous,
        )
        return run.step()
    run.build = replace(run.build, last_close=price)
    if not gate.go:
        run.cancel(0.0, f"flow gate {gate.reason}")
        run.event(NO_SLICE, f"{signal}; flow gate {gate.reason}", **_gate_data(gate))
        return run.step()
    run.place_or_move(price, gate, f"{signal}, flow gate {gate.reason}")
    return run.step()


def on_flow(
    build: Build,
    *,
    flow: Sequence[FlowRow],
    context: Context,
    now: datetime,
    pending_filled: float = 0.0,
    pending_price: float | None = None,
) -> Step:
    """The build at a new flow second: a filled stop, and the gate turning.

    A no-go cancels the working stop; a go with nothing working places one at the last close,
    if it is still unused and in the zone.
    """
    if build.ended is not None:
        return Step(build)
    run = _Steps(build, now, context, pending_price)
    pending = build.pending
    if pending is not None and pending_filled >= pending.amount - EPSILON:
        run.count_fill(pending_filled, "")
        if run.full():
            run.end(f"{context.settings.max_slices} slices filled")
            return run.step()
    gate = flow_gate(flow, build.direction, now, context.settings)
    run.read_gate(gate)
    if not gate.go:
        run.cancel(pending_filled, f"flow gate {gate.reason}")
        return run.step()
    last = run.build.last_close
    placeable = last is not None and run.build.in_zone(last) and not run.beyond_stop(last)
    if run.build.pending is None and last is not None and placeable:
        run.place_or_move(last, gate, f"flow gate {gate.reason}, last 30 s close {last:g}")
    return run.step()


def end_build(build: Build, reason: str, now: datetime) -> Step:
    """End the build from outside (exit 1 taken, stopped out, another decision, close-all):
    cancel the working stop."""
    if build.ended is not None:
        return Step(build)
    run = _Steps(build, now, None)
    run.end(reason)
    return run.step()


def refused(build: Build) -> Build:
    """The order client refused the slice just placed: nothing works, and the close is used up
    (the next close tries again)."""
    return replace(build, pending=None, last_close=None)


def _stop(build: Build, tick: float) -> float:
    """E4 §4: the trade's fixed stop (the edge when it has none), on the tick grid."""
    stop = build.edge if build.fixed_stop is None else build.fixed_stop
    return _on_grid(stop, build.direction == "buy", tick)


def _on_grid(price: float, buy: bool, tick: float) -> float:
    """On the tick grid, rounded away from the price (down for a buy's stop), so rounding never
    brings the stop closer."""
    if buy:
        return math.floor(price / tick + EPSILON) * tick
    return math.ceil(price / tick - EPSILON) * tick


def _num(price: float) -> str:
    """A price as the journal reads it: 45,462 or 45,462.5."""
    return f"{price:,.2f}".rstrip("0").rstrip(".")


def _gate_data(gate: Gate) -> dict[str, Any]:
    return {
        "gate": gate.go,
        "gate_seconds": gate.seconds,
        "our_volume": round(gate.ours, 2),
        "their_volume": round(gate.theirs, 2),
    }


def journal_line(event: Event) -> str:
    """One JSON line for the trade journal. Times are ISO 8601 UTC; no trailing newline."""
    record = asdict(event)
    data = record.pop("data")
    record["event"] = record.pop("kind")
    return json.dumps({**record, **data}, default=_json_default, separators=(",", ":"))


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"cannot journal {type(value).__name__}")
