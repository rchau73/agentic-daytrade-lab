"""Entries (PRD §9 E4 §3-§4, C2-C5; tier 2): up to 5 slices on 30-second closes, flow-confirmed.

PRD v3.14, E4 §3, "Entries (30-second candles, only after a decision)", quoted:

    - After a 30-second candle closes lower, place a **buy-stop at the high of the next (active)
      candle**. A small pullback up fills it.
    - If price keeps falling after a fill, repeat after each 30-second close below the previous
      candle. Each fill is one tranche of B ÷ 5, at most 5 tranches. [...]
    - **Every tranche needs a market-flow confirmation** in the trade's direction. [...] Without
      flow there is no tranche.
    - **A trade can stay smaller than 5 slices:** if the market moves our way before all 5 fill,
      the bot does not chase. [...]
    - Sells mirror this: a sell-stop at the low of the next candle after a 30-second close higher.

E4 §4: the initial stop sits at the **lower** of the lowest 30-second candle so far and the bottom
of the wall range (a buy); sells mirror it with the higher of the two.

The rules as implemented (a buy; a sell mirrors every line):

| When a 30 s candle closes                            | The bot                                 |
|------------------------------------------------------|-----------------------------------------|
| the slice placed at the last close is unfilled       | cancels it: a slice lives one candle    |
| ... it filled (even partly)                          | counts it as one slice of the trade     |
| 5 slices filled (C2)                                 | ends the build                          |
| the close is above the put range's top               | ends the build: no chasing, the trade   |
|                                                      | stays at the slices it has              |
| (a rejection) the close is below the put range's     | ends the build: no chasing, measured    |
| bottom                                               | from the range's far side               |
| the close is not lower than the previous close       | nothing                                 |
| lower, but no flow confirmation                      | no slice; the journal says why          |
| lower, flow confirmed, `check_order` refuses (C1-C11) | no slice; the refusal is journaled     |
| lower, flow confirmed, allowed                       | a buy stop-limit one tick above the     |
|                                                      | active candle's high, for B ÷ 5         |

- **Flow confirmation, the starting rule** (issue #107; E5 M3 calibrates it): over the last
  30 one-second flow rows (#20), our side's aggressor volume is at least
  `min_aggression_ratio` x the other side's (buy >= sell for a buy), and the liquidity pulled
  from our side of the book (bids for a buy) is at most `max_pull_ratio` x the liquidity added
  there. A missing second or a second without a known book is no confirmation.
- **The stop** is the lower of the trade's lowest 30 s low since the decision and the range's
  bottom, on the tick grid, rounded away from the price. Each slice carries it: the order
  client places a reduce-only stop for the slice the moment it fills (C7) and resizes it with
  every partial fill. If the trade's stop level moves, every filled slice's stop moves with it.
- **A rejection** (#122): a decision fired by a rejection at the range builds like a close
  inside it. Its close is already beyond the range on our side (above the put range for a buy),
  so "no chasing" is measured from the range's far side: a 30 s close below the put range's
  bottom (a buy) or above the call range's top (a sell) ends the build (decision
  2026-12-18-wall-rejection-and-late-book).
- **No slice without a decision:** a `Build` is made only from a look-to-buy or look-to-sell
  5-minute decision (`start_build`), and its range is that decision's range.

Pure: no clock, no I/O, no orders. `on_close` returns the next `Build`, the orders to send
(`PlaceSlice`, `CancelSlice`, `MoveStops`) and the journal events; `entry_orders.py` sends them
through the order client (#100) and writes the journal.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import SECOND, FlowRow
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Intent,
    Order,
    Refused,
    check_order,
)
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule

THIRTY_SECONDS = timedelta(seconds=30)
EPSILON = 1e-9

Direction = Literal["buy", "sell"]

# The journal's event kinds.
SLICE = "slice"  # a slice's stop-limit is placed
NO_SLICE = "no slice"  # a signal without a slice: no flow, or price moved away
REFUSED = "refused"  # the constitution (or the order client) refused the slice
CANCELLED = "cancelled"  # a slice not filled within its candle
FILLED = "filled"  # a slice filled: the trade's stop now covers it
STOP = "stop"  # the trade's stop level moved, or an exchange stop changed (the adapter)
ENDED = "build ended"  # no more slices for this trade


class EntrySettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook). The flow thresholds are the starting rule: E5 M3 calibrates
    them, and the owner approves any change (PRD §2)."""

    version: str = "2026-12-18"
    max_slices: int = Field(default=5, ge=1)  # C2: at most 5 slices of B ÷ 5
    tick: float = Field(default=0.5, gt=0)  # BTC-PERPETUAL's price step
    limit_offset_ticks: int = Field(default=4, ge=0)
    """The stop-limit's limit is this many ticks past its trigger: the slippage a slice accepts
    (the value of the testnet proof, #100)."""
    flow_window: timedelta = THIRTY_SECONDS  # E5 M3 calibrates
    min_aggression_ratio: float = Field(default=1.0, gt=0)  # E5 M3 calibrates
    """Our side's aggressor volume must be at least this x the other side's (buy >= sell)."""
    max_pull_ratio: float = Field(default=1.0, ge=0)  # E5 M3 calibrates
    """Liquidity pulled from our side of the book must be at most this x the liquidity added
    there: the book is not pulling on our side."""


DEFAULT_SETTINGS = EntrySettings()


# --- flow confirmation ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FlowCheck:
    """The flow confirmation and the figures it read, journaled with every slice or no-slice."""

    confirmed: bool
    reason: str
    seconds: int  # one-second rows in the window
    our_volume: float  # aggressor volume on our side (buys for a buy)
    their_volume: float
    our_added: float  # liquidity added to our side of the book (bids for a buy)
    our_pulled: float


def flow_confirmation(
    rows: Sequence[FlowRow],
    direction: Direction,
    now: datetime,
    settings: EntrySettings = DEFAULT_SETTINGS,
) -> FlowCheck:
    """The starting rule over the rows that closed in the last `flow_window` before `now`."""
    start = now - settings.flow_window
    window = {row.time: row for row in rows if start < row.end <= now}.values()
    needed = round(settings.flow_window / SECOND)
    buy = direction == "buy"
    ours, theirs = ("buy", "sell") if buy else ("sell", "buy")
    book = "bids" if buy else "asks"
    our_volume = sum(r.buy_volume if buy else r.sell_volume for r in window)
    their_volume = sum(r.sell_volume if buy else r.buy_volume for r in window)
    added = sum(r.bid_added if buy else r.ask_added for r in window)
    pulled = sum(r.bid_pulled if buy else r.ask_pulled for r in window)

    def check(confirmed: bool, reason: str) -> FlowCheck:
        return FlowCheck(confirmed, reason, len(window), our_volume, their_volume, added, pulled)

    if len(window) < needed:
        return check(False, f"no flow confirmation: {len(window)} of {needed} flow seconds")
    if not all(row.book_ok for row in window):
        return check(False, "no flow confirmation: the book was not known for the whole window")
    if our_volume <= 0 or our_volume < settings.min_aggression_ratio * their_volume:
        return check(
            False,
            f"no flow confirmation: {theirs} aggression dominates "
            f"({ours} {our_volume:g} vs {theirs} {their_volume:g} over {needed} s)",
        )
    if pulled > settings.max_pull_ratio * added:
        return check(
            False,
            f"no flow confirmation: {book} pulled ({pulled:g} pulled vs {added:g} added "
            f"over {needed} s)",
        )
    return check(
        True,
        f"flow confirmed: {ours} {our_volume:g} vs {theirs} {their_volume:g}, "
        f"{book} {pulled:g} pulled vs {added:g} added over {needed} s",
    )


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
    filled: float = 0.0  # USD filled by the close that resolved it


@dataclass(frozen=True)
class Build:
    """One trade being built, from its 5-minute decision until its build ends."""

    trade: int
    direction: Direction
    decided_at: datetime
    range_low: float  # the decision's put range (a buy) or call range (a sell)
    range_high: float
    previous_close: float
    rejection: bool = False  # a rejection decision (#122): no chasing from the far side
    extreme: float | None = None  # lowest 30 s low (a buy) / highest high (a sell) so far
    slices: tuple[Slice, ...] = ()  # the filled ones
    pending: Slice | None = None  # the stop-limit resting for the active candle
    stop: float | None = None  # where the filled slices' stops rest
    orders: int = 0  # entry orders sent in this trade
    ended: str | None = None

    @property
    def filled(self) -> float:
        return sum(s.filled for s in self.slices)


def start_build(decision: Decision, trade: int) -> Build:
    """The build a 5-minute decision opens. No slice without a look-to decision and its range."""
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
    return Build(
        trade=trade,
        direction=direction,
        decided_at=decision.time,
        range_low=bounds[0],
        range_high=bounds[1],
        previous_close=snapshot.close,
        rejection=decision.rule is Rule.REJECTION,
    )


# --- what to send, and what to journal -----------------------------------------------------------


@dataclass(frozen=True)
class SliceSize:
    """One slice: B ÷ 5 of margin, and the USD amount the caller sizes from it (#109)."""

    amount: float  # USD contracts (Deribit's inverse perpetual: multiples of 10)
    margin: float  # USD of initial margin, what C2 checks against B ÷ 5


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
class CancelSlice:
    trade: int
    slice: int


@dataclass(frozen=True)
class MoveStops:
    trade: int
    slices: tuple[int, ...]
    stop: float


Command = PlaceSlice | CancelSlice | MoveStops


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


def on_close(
    build: Build,
    candle: Candle,
    *,
    active_high: float,
    active_low: float,
    flow: Sequence[FlowRow],
    account: AccountState,
    size: SliceSize,
    now: datetime,
    pending_filled: float = 0.0,
    settings: EntrySettings = DEFAULT_SETTINGS,
    constitution: ConstitutionConfig | None = None,
) -> Step:
    """The build at a 30-second close (the table in the module docstring).

    `active_high`/`active_low`: the new (active) candle's high and low so far; right after the
    close, its first price. `pending_filled`: what the order client saw fill of the slice
    placed at the previous close. Raises ValueError for a candle that is not 30 s, still
    forming, or from before the decision.
    """
    if candle.interval != THIRTY_SECONDS:
        raise ValueError(f"expected a 30-second candle, got {candle.interval}")
    if candle.end > now:
        raise ValueError("the 30-second candle has not closed yet")
    if candle.end <= build.decided_at:
        raise ValueError("the 30-second candle closed before the decision")
    if build.ended is not None:
        return Step(build)

    buy = build.direction == "buy"
    commands: list[Command] = []
    events: list[Event] = []

    def event(kind: str, reason: str, number: int | None = None, **data: Any) -> None:
        events.append(Event(now, build.trade, build.direction, kind, reason, number, data))

    # The slice placed at the last close lives one candle: filled (even partly), or cancelled.
    if build.pending is not None:
        pending = build.pending
        if pending_filled < pending.amount - EPSILON:
            commands.append(CancelSlice(build.trade, pending.number))
        if pending_filled > EPSILON:
            done = replace(pending, filled=pending_filled)
            build = replace(build, slices=(*build.slices, done), pending=None, stop=pending.stop)
            event(
                FILLED,
                f"slice {len(build.slices)} of {settings.max_slices} filled "
                f"{pending_filled:g} USD; the trade's stop at {pending.stop:g} covers "
                f"{build.filled:g} USD",
                pending.number,
                filled=pending_filled,
                stop=pending.stop,
                slices=len(build.slices),
                protected=build.filled,
            )
        else:
            build = replace(build, pending=None)
            event(CANCELLED, "not filled within its candle: cancelled", pending.number)

    extreme = candle.low if buy else candle.high
    if build.extreme is not None:
        extreme = min(extreme, build.extreme) if buy else max(extreme, build.extreme)
    stop = _stop(build, extreme, settings.tick)
    lower = candle.close < build.previous_close if buy else candle.close > build.previous_close
    build = replace(build, extreme=extreme, previous_close=candle.close)

    if build.slices and build.stop is not None and abs(stop - build.stop) > EPSILON:
        numbers = tuple(s.number for s in build.slices)
        commands.append(MoveStops(build.trade, numbers, stop))
        event(STOP, f"the trade's stop moves from {build.stop:g} to {stop:g}", stop=stop)
        build = replace(build, stop=stop)

    if len(build.slices) >= settings.max_slices:
        return _end(build, f"{settings.max_slices} slices filled", commands, events, now)
    if build.rejection:  # the far side of the range: the price went through it
        away = candle.close < build.range_low if buy else candle.close > build.range_high
        edge = "below the put range's bottom" if buy else "above the call range's top"
    else:
        away = candle.close > build.range_high if buy else candle.close < build.range_low
        edge = "above the put range's top" if buy else "below the call range's bottom"
    if away:
        return _end(
            build,
            f"close {candle.close:g} {edge}: no chasing, the trade stays at "
            f"{len(build.slices)} slice(s)",
            commands,
            events,
            now,
        )
    if not lower:
        return Step(build, tuple(commands), tuple(events))

    signal = f"30 s close {candle.close:g} {'lower' if buy else 'higher'} than the previous"
    check = flow_confirmation(flow, build.direction, now, settings)
    figures = _flow_data(check)
    if not check.confirmed:
        event(NO_SLICE, f"{signal}; {check.reason}", **figures)
        return Step(build, tuple(commands), tuple(events))

    # C2-C5 and the rest of the constitution, before every order.
    verdict = check_order(
        account,
        Order(Intent.ENTRY, slices=1, margin=size.margin, has_stop=True),
        now,
        constitution or ConstitutionConfig(),
    )
    if isinstance(verdict, Refused):
        event(
            REFUSED,
            f"{signal}; refused by {verdict.rule}: {verdict.detail}",
            rule=verdict.rule,
            detail=verdict.detail,
            **figures,
        )
        return Step(build, tuple(commands), tuple(events))

    tick = settings.tick
    trigger = active_high + tick if buy else active_low - tick
    offset = settings.limit_offset_ticks * tick
    limit = trigger + offset if buy else trigger - offset
    number = build.orders + 1
    pending = Slice(number, trigger, limit, stop, size.amount, now)
    build = replace(build, pending=pending, orders=number)
    commands.append(
        PlaceSlice(build.trade, number, build.direction, size.amount, trigger, limit, stop)
    )
    event(
        SLICE,
        f"{signal}; {check.reason}: {build.direction} stop-limit for slice "
        f"{len(build.slices) + 1} of {settings.max_slices}, trigger {trigger:g}, "
        f"limit {limit:g}, stop on fill {stop:g}",
        number,
        amount=size.amount,
        margin=size.margin,
        trigger=trigger,
        limit=limit,
        stop=stop,
        **figures,
    )
    return Step(build, tuple(commands), tuple(events))


def end_build(build: Build, reason: str, now: datetime) -> Step:
    """End the build from outside (exit 1 taken, stopped out, close-all): cancel what rests."""
    if build.ended is not None:
        return Step(build)
    return _end(build, reason, [], [], now)


def _end(
    build: Build, reason: str, commands: list[Command], events: list[Event], now: datetime
) -> Step:
    if build.pending is not None:
        commands.append(CancelSlice(build.trade, build.pending.number))
        build = replace(build, pending=None)
    build = replace(build, ended=reason)
    events.append(
        Event(
            now,
            build.trade,
            build.direction,
            ENDED,
            reason,
            data={"slices": len(build.slices), "filled": build.filled, "stop": build.stop},
        )
    )
    return Step(build, tuple(commands), tuple(events))


def _stop(build: Build, extreme: float, tick: float) -> float:
    """E4 §4: the lower of the lowest 30 s low and the range's bottom (a buy), on the tick grid,
    rounded away from the price so rounding never brings the stop closer."""
    if build.direction == "buy":
        return math.floor(min(extreme, build.range_low) / tick + EPSILON) * tick
    return math.ceil(max(extreme, build.range_high) / tick - EPSILON) * tick


def _flow_data(check: FlowCheck) -> dict[str, Any]:
    return {
        "flow_confirmed": check.confirmed,
        "flow_seconds": check.seconds,
        "our_volume": check.our_volume,
        "their_volume": check.their_volume,
        "our_added": check.our_added,
        "our_pulled": check.our_pulled,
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
