"""TODAY'S EXITS BEFORE #210, FROZEN FOR THE REPLAY'S COMPARISON ONLY: never imported by the bot.

`trading/exits.py` as it was at d5e8d86 (PRD v3.23: steps of 15/20/20/20/25 % of the position,
break-even at the average entry, 2 stops after exit 1, all after exit 2), copied verbatim below
this paragraph so `research/playbook_replay.py` can replay today's rules and the new ones (one
exit per slice, PRD v3.24) on the same days in one process (#210). Delete it once the owner has
read the comparison.

The playbook's exits (PRD §9 E4 §4-§6, tier 2): X1-X5, the 5 steps, break-even stops, the runner.

PRD v3.16, E4 §5, "Exit levels (executed on touch, in the trade's favour)", as the owner
corrected it on 2026-12-18 (#130: "the RSI filters do NOT apply to exits at all"):

    | X1 | EMA 9                            | EMA 9                            |
    | X2 | SMA 20                           | SMA 20                           |
    | X3 | VWAP                             | VWAP                             |
    | X4 | Previous swing high              | Previous swing low               |
    | X5 | The next wall range (call range). The one 30-second exception: inside that range,
           a 30-second sell signal triggers the exit. | (put range), mirrored          |
    - Close levels merge: when EMA 9, SMA 20 and VWAP are "close" to each other, they count as
      one target, and the next exit moves to the following level. [...] It starts as
      0.25 * the 5-minute ATR.
    - Exits execute on touch: the exit order rests on the exchange at the level (a reduce-only
      limit) and fills when the price reaches it; it never waits for the 5-minute close. The
      levels are re-read at each 5-minute close, and the resting orders move with them.

E4 §6, "Exit steps": 1 the first level reached, 15 %; 2 X2 or X3, 20 %; 3 X4, 20 %; 4 X5, 20 %;
5 the runner, 25 %: "Target the next wall, trail the stop at the open of the last impulsive candle
(its volume confirms), never at a small candle." "Each step is a share of the position held,
whatever number of slices built it: a trade of 3 slices still has all 5 steps and its runner."

E4 §4, "Stops": "After exit 1: 2 stops move to break-even. After exit 2: all stops move to
break-even; the trade can no longer lose."

The rules as implemented (a long; a short mirrors every comparison):

- **Targets.** On each 5-minute close the levels are read from closed candles only. A level is a
  target when it is above the average entry (it would lock in a profit); no RSI condition (#130).
  X4 is the latest known swing high above the average entry. EMA 9, SMA 20 and VWAP that sit
  within `merge_atr` * the 5-minute ATR of each other (a chain: each within the distance of the
  next) are ONE target; using it uses all of them, and a later group holding a used level is
  that target again, not a new one. Its price is the member price meets first.
- **Steps 1-3 rest on the exchange** (`resting_exits`, #130): one reduce-only limit per target,
  the nearest target first (the first level price reaches is step 1), up to step 3. The limit is
  the level on the instrument's tick, rounded toward the touch (up for a long's sell), so it
  fills when the price reaches the level. A step partly filled keeps its remainder resting at
  its level. At each 5-minute close the plan is made again and the orders move with the levels;
  a target that is no longer one (behind the entry) loses its order.
- **A fill, partial included** (`on_exit_fill`), takes its step: the step's levels are used, and
  the first fill of exit 1 moves two slices' stops to break-even, of exit 2 all of them. A fill
  of a later step before an earlier one (a gap through both) takes the steps in between too.
- **A step too small to round to one contract** cannot rest: it is taken, with size 0, at the
  first 5-minute close at or past its level (`on_close_5m`), so the ladder moves on.
- **Step 4 (X5)** is taken only by the 30-second exception, inside the next wall range on the
  trade's side (the call walls for a long, ranks 1-3): the nearest one whose far edge price has
  not passed and that lies wholly beyond the trade's own range (#164: a trade decided at Call 2
  may be a continuation buy there; its X5 is the next call range above Call 2's, never its own).
  The sell signal is the entries' trigger mirrored: a 30-second candle closed higher than the one
  before, inside the range, and the next 30-second candle traded below its low (where the
  sell-stop would have filled). X5 takes every step not yet taken up to 4, at market, so at the
  wall the runner is what stays.
- **Step 5, the runner,** is what is left. Its target is the wall range after X5's: a 5-minute
  close inside or past it sells the rest. Until then, on each 5-minute close, every remaining
  stop trails to the open of the latest *impulsive* candle (`ImpulseRule`), when that is better.
- **Sizes.** Shares of the position held when step 1 is taken (`base`). Rounded to the
  instrument's contract size on the cumulative share (15, 35, 55, 75, 100 %), to the nearest
  contract, halves up, so the five steps always add up to the whole position and no step is
  more than half a contract off its share. Steps 1-4 leave at least one contract for the runner.
- **Which slices an exit closes:** the slices with the most risk per USD first (the stop
  farthest below the average entry), the latest slice first on a tie. Exits sell risk first.
- **Break-even** is the trade's average entry, rounded to the tick on the trade's side (up for
  a long), so "break-even or better". After exit 1 the two open slices with the most USD at risk
  (size * distance to break-even; the earliest on a tie) move there; after exit 2, all of them.
- **A stop never moves against the trade:** a move that would lower a long's stop is not made,
  and neither is one at or above the reference price (the close, or the exit's fill price).

Every exit step and every stop move is in `ExitDecision`, with its reason, and journaled
(`journal_lines`). Pure: no clock, no I/O; the caller passes the candles, the fills and `now`.
`on_touch` simulates a touch for research and tests: every resting exit the price reaches fills.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, atr, known_swings
from agentic_daytrade_lab.data.walls import WallRow

Side = Literal["long", "short"]
FIVE_MINUTES = timedelta(minutes=5)
THIRTY_SECONDS = timedelta(seconds=30)
EPSILON = 1e-9

X1, X2, X3, X4, X5 = "X1", "X2", "X3", "X4", "X5"
LADDER = (X1, X2, X3, X4)
"""The levels a 5-minute close can take, in the order the steps use them. X5 is 30-second."""
MERGEABLE = (X1, X2, X3)
"""EMA 9, SMA 20 and VWAP: the levels that merge when close (PRD §5)."""
RUNNER = 5
LAST_LEVEL_STEP = 4


@dataclass(frozen=True)
class Instrument:
    """What sizes and prices round to. BTC-PERPETUAL: 10 USD contracts, 0.5 USD ticks, inverse
    (its average entry is the USD-weighted harmonic mean of the fill prices, as Deribit's)."""

    name: str = "BTC-PERPETUAL"
    contract_size: float = 10.0
    tick_size: float = 0.5
    inverse: bool = True


@dataclass(frozen=True)
class ImpulseRule:
    """What makes a 5-minute candle *impulsive*, the runner's trail (PRD §6 step 5).

    A starting definition, for the owner to confirm and E5 M8 to calibrate:
    - it closed in the trade's direction (above its open for a long);
    - its body is at least `body_atr` * the 5-minute ATR before it ("never a small candle");
    - its volume is at least `volume_multiple` * the mean volume of the `volume_lookback`
      candles before it ("its volume confirms").
    """

    body_atr: float = 0.75
    volume_multiple: float = 1.5
    volume_lookback: int = 20


@dataclass(frozen=True)
class ExitSettings:
    """The exits' starting values (PRD §5, §6: tier 2 rules; E5 calibrates the numbers)."""

    merge_atr: float = 0.25
    """Levels closer than this * the 5-minute ATR are one target (E5 calibrates "close")."""
    step_shares: tuple[float, float, float, float, float] = (0.15, 0.20, 0.20, 0.20, 0.25)
    break_even_after_exit_1: int = 2
    """How many slices' stops go to break-even after exit 1; after exit 2, all of them."""
    impulse: ImpulseRule = field(default_factory=ImpulseRule)


DEFAULT_EXIT_SETTINGS = ExitSettings()
DEFAULT_IMPULSE = ImpulseRule()


@dataclass(frozen=True)
class Slice:
    """One slice of the trade: what filled, at what price, what is still open, its stop."""

    label: str  # the order client's entry label, adl-<run>-<trade>-<slice>
    fill_price: float
    filled: float  # USD
    size: float  # USD still open
    stop: float


@dataclass(frozen=True)
class Position:
    """An open trade as the exits see it. #107 (entries) builds it; #109 keeps it in step."""

    side: Side
    slices: tuple[Slice, ...]
    instrument: Instrument = field(default_factory=Instrument)
    steps_taken: int = 0
    base: float | None = None
    """USD held when step 1 was taken: every step's share is of this."""
    exited: float = 0.0
    used: frozenset[str] = frozenset()
    """The levels already taken (a merged target uses all its levels)."""
    runner_target: tuple[float, float] | None = None
    """The wall range after X5's, once X5 is taken: the runner's target."""
    current: tuple[str, ...] = ()
    """The levels of the latest step a resting exit took: its remainder, if any, rests there."""

    @property
    def size(self) -> float:
        return sum(s.size for s in self.slices)

    @property
    def average_entry(self) -> float:
        """The trade's average entry over every fill (harmonic for an inverse contract)."""
        filled = sum(s.filled for s in self.slices)
        if filled <= EPSILON:
            raise ValueError("a position with no fills has no average entry")
        if self.instrument.inverse:
            return filled / sum(s.filled / s.fill_price for s in self.slices)
        return sum(s.filled * s.fill_price for s in self.slices) / filled

    @property
    def break_even(self) -> float:
        """The average entry rounded to the tick on the trade's side: break-even or better."""
        tick = self.instrument.tick_size
        ticks = self.average_entry / tick
        rounded = math.ceil(ticks - EPSILON) if self.side == "long" else math.floor(ticks + EPSILON)
        return rounded * tick


@dataclass(frozen=True)
class Market5m:
    """A 5-minute close as the exits read it: the levels and the candles before it."""

    time: datetime  # the close: the candle's end
    close: float
    ema9: float | None
    sma20: float | None
    vwap: float | None
    rsi: float | None
    atr: float | None
    swing_highs: tuple[float, ...] = ()  # known by `time`, newest first
    swing_lows: tuple[float, ...] = ()
    candles: tuple[Candle, ...] = ()  # closed 5-minute candles, oldest first, the last at `time`
    atrs: tuple[float | None, ...] = ()  # the ATR at each candle, aligned with `candles`


@dataclass(frozen=True)
class Target:
    levels: tuple[str, ...]  # one level, or the merged ones
    price: float


@dataclass(frozen=True)
class RestingExit:
    """One reduce-only limit exit to keep resting on the exchange (#130)."""

    step: int  # 1-3
    levels: tuple[str, ...]  # the target ("X1", or merged ("X1", "X2"))
    level: float  # the level's price, as the indicators read it
    price: float  # the limit: the level on the tick, rounded toward the touch
    size: float  # USD, rounded to the contract
    allocations: tuple[tuple[str, float], ...]  # (slice label, USD) it closes when it fills
    reason: str


@dataclass(frozen=True)
class ExitStep:
    step: int  # 1-5
    levels: tuple[str, ...]  # the target taken ("X1", "X1+X2" merged is ("X1", "X2")), or runner
    price: float  # the level's price (X5: the sell-stop's price; runner: the close or target)
    size: float  # USD, rounded to the contract
    allocations: tuple[tuple[str, float], ...]  # (slice label, USD) closed by this step
    reason: str


@dataclass(frozen=True)
class StopMove:
    label: str
    old: float
    new: float
    reason: str


@dataclass(frozen=True)
class ExitDecision:
    time: datetime
    side: Side
    steps: tuple[ExitStep, ...]
    stop_moves: tuple[StopMove, ...]
    position: Position  # after the steps and the moves
    notes: tuple[str, ...] = ()  # what was considered and not done, in plain words


# --- reading the market --------------------------------------------------------------------


def market_5m(ind: IndicatorSet, now: datetime) -> Market5m:
    """The latest 5-minute close known at `now`, with its levels, from `indicator_set`'s output.

    Only candles closed by `now` and swings confirmed by `now` are read: nothing looks ahead.
    """
    closed = [c for c in ind.candles if c.end <= now]
    if not closed:
        raise ValueError("no 5-minute candle has closed yet")
    if closed[-1].interval != FIVE_MINUTES:
        raise ValueError(f"expected 5-minute candles, got {closed[-1].interval}")
    i = len(closed) - 1
    seen = known_swings(ind.swings, now)
    atrs = atr(closed)
    return Market5m(
        time=closed[-1].end,
        close=closed[-1].close,
        ema9=ind.ema9[i],
        sma20=ind.sma20[i],
        vwap=ind.vwap[i],
        rsi=ind.rsi14[i],
        atr=atrs[i],
        swing_highs=tuple(s.price for s in reversed(seen) if s.kind == SwingKind.HIGH),
        swing_lows=tuple(s.price for s in reversed(seen) if s.kind == SwingKind.LOW),
        candles=tuple(closed),
        atrs=tuple(atrs),
    )


def wall_ranges(walls: WallRow, side: Side) -> list[tuple[float, float]]:
    """The wall ranges an exit can target: the call walls for a long, the put walls for a short.

    The ranked walls (#84, #104), or the row's main range when the file predates them.
    """
    ranked = walls.call_walls if side == "long" else walls.put_walls
    if ranked:
        return sorted((w.low, w.high) for w in ranked)
    low, high = (
        (walls.call_low, walls.call_high) if side == "long" else (walls.put_low, walls.put_high)
    )
    return [] if low is None or high is None else [(low, high)]


# --- the 5-minute close ---------------------------------------------------------------------


def on_close_5m(
    position: Position,
    market: Market5m,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
) -> ExitDecision:
    """At a 5-minute close: the runner's trail and its target; steps 1-3 rest (`resting_exits`).

    The one step 1-3 a close takes is a step too small to round to one contract (it cannot
    rest): taken, with size 0, when the close is at or past its level, so the ladder moves on.
    """
    side = position.side
    notes: list[str] = []
    if position.size <= EPSILON:
        return ExitDecision(market.time, side, (), (), position, ("nothing open",))
    if position.steps_taken >= LAST_LEVEL_STEP:
        return _runner(position, market, settings)
    steps: list[ExitStep] = []
    moves: list[StopMove] = []
    for planned in resting_exits(position, market, settings):
        if planned.size > EPSILON:
            break  # it rests on the exchange: a touch fills it, not the close
        if planned.step != position.steps_taken + 1:
            break
        if not _at_or_beyond(side, market.close, planned.level):
            notes.append(f"{_name(planned.levels)} {planned.level:g} not reached")
            break
        reason = (
            f"5-minute close {market.close:g} reached {_name(planned.levels)} {planned.level:g}"
        )
        step = planned.step
        position, taken = _take(
            position, step, step, planned.levels, planned.level, reason, settings
        )
        position = replace(position, current=planned.levels)
        steps.append(taken)
        position, moved = _after_step(position, step, step, market.close, settings, notes)
        moves += moved
    if not steps:
        notes.append("exits 1-3 rest on the exchange: a touch fills them")
    return ExitDecision(market.time, side, tuple(steps), tuple(moves), position, tuple(notes))


def limit_price(side: Side, level: float, tick: float) -> float:
    """The level on the tick, rounded toward the touch: up for a long's sell, down for a short's
    buy, so the limit fills when the price reaches the level and not before."""
    ticks = level / tick
    rounded = math.ceil(ticks - EPSILON) if side == "long" else math.floor(ticks + EPSILON)
    return rounded * tick


def resting_exits(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> tuple[RestingExit, ...]:
    """The reduce-only limits to keep resting for steps 1-3, nearest first (#130).

    First the remainder of a step partly filled, at its levels; then one order per target not
    used yet, beyond the average entry, the nearest target taking the next step, up to step 3.
    The sizes are simulated in turn, as if each order before filled: the cumulative rounding.
    """
    side = position.side
    if position.size <= EPSILON or position.steps_taken >= LAST_LEVEL_STEP:
        return ()
    tick = position.instrument.tick_size
    entry = position.average_entry
    sim = position if position.base is not None else replace(position, base=position.size)
    out: list[RestingExit] = []
    taken = position.steps_taken
    if 1 <= taken < LAST_LEVEL_STEP and position.current:
        found = _level_prices(position, market)
        prices = [found[n] for n in position.current if n in found]
        size = step_size(sim, taken, taken, settings)
        if prices and size > EPSILON:
            level = min(prices) if side == "long" else max(prices)
            if _beyond(side, level, entry):
                allocations, slices = _allocate(sim, size)
                out.append(
                    RestingExit(
                        step=taken,
                        levels=position.current,
                        level=level,
                        price=limit_price(side, level, tick),
                        size=size,
                        allocations=allocations,
                        reason=f"the rest of step {taken} at {_name(position.current)} {level:g}",
                    )
                )
                sim = replace(sim, slices=slices, exited=sim.exited + size)
    nearest = sorted(
        targets(position, market, settings),
        key=lambda t: (t.price if side == "long" else -t.price, LADDER.index(t.levels[0])),
    )
    for target in nearest:
        step = sim.steps_taken + 1
        if step >= LAST_LEVEL_STEP:
            break
        reason = f"{_name(target.levels)} {target.price:g}"
        sim, planned = _take(sim, step, step, target.levels, target.price, reason, settings)
        out.append(
            RestingExit(
                step=step,
                levels=target.levels,
                level=target.price,
                price=limit_price(side, target.price, tick),
                size=planned.size,
                allocations=planned.allocations,
                reason=f"{planned.reason}: a reduce-only limit rests there",
            )
        )
    return tuple(out)


def on_exit_fill(
    position: Position,
    step: int,
    levels: tuple[str, ...],
    price: float,
    amount: float,
    time: datetime,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
    allocations: tuple[tuple[str, float], ...] = (),
) -> ExitDecision:
    """A resting exit of step `step` filled `amount` USD at `price` (a touch, partial included).

    `position` is the trade as the exchange left it: its slices already smaller by the fill
    (the order client takes the fill off them). The step is taken at its first fill: its levels
    are used, and the break-even moves of every step it reaches are made (exit 1: two slices,
    exit 2: all). A later fill of the same step only counts what it sold.
    """
    side = position.side
    notes: list[str] = []
    old = position.steps_taken
    base = position.base if position.base is not None else position.size + amount
    after = replace(
        position,
        base=base,
        exited=position.exited + amount,
        used=position.used | set(levels),
        steps_taken=max(old, step),
        current=levels if step >= old else position.current,
    )
    share = settings.step_shares[step - 1]
    exit_step = ExitStep(
        step=step,
        levels=levels,
        price=price,
        size=amount,
        allocations=allocations,
        reason=(
            f"step {step} ({share:.0%}): the price touched {_name(levels)}, "
            f"the resting limit filled {amount:g} USD at {price:g}"
        ),
    )
    moves: list[StopMove] = []
    if step > old:
        after, moves = _after_step(after, old + 1, step, price, settings, notes)
    return ExitDecision(time, side, (exit_step,), tuple(moves), after, tuple(notes))


def on_touch(
    position: Position,
    market: Market5m,
    price: float,
    time: datetime,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
) -> ExitDecision:
    """Research and tests: the price trades at `price`; every resting exit it reaches fills
    completely at its limit, nearest first (what the exchange does with `resting_exits`)."""
    side = position.side
    steps: list[ExitStep] = []
    moves: list[StopMove] = []
    notes: list[str] = []
    for order in resting_exits(position, market, settings):
        if order.size <= EPSILON or not _at_or_beyond(side, price, order.price):
            continue
        filled = _reduce(position, order.allocations)
        d = on_exit_fill(
            filled, order.step, order.levels, order.price, order.size, time, settings,
            order.allocations,
        )  # fmt: skip
        position = d.position
        steps += d.steps
        moves += d.stop_moves
        notes += d.notes
    return ExitDecision(time, side, tuple(steps), tuple(moves), position, tuple(notes))


def _reduce(position: Position, allocations: Sequence[tuple[str, float]]) -> Position:
    taken = dict(allocations)
    slices = tuple(replace(s, size=s.size - taken.get(s.label, 0.0)) for s in position.slices)
    return replace(position, slices=slices)


def _level_prices(position: Position, market: Market5m) -> dict[str, float]:
    """X1-X3 where they exist, and X4: the latest known swing beyond the average entry."""
    found = levels(market)
    swings = market.swing_highs if position.side == "long" else market.swing_lows
    beyond = [p for p in swings if _beyond(position.side, p, position.average_entry)]
    if beyond:
        found[X4] = beyond[0]
    return found


def levels(market: Market5m) -> dict[str, float]:
    """X1-X3 where they exist (past the warm-up)."""
    found: dict[str, float] = {}
    for name, price in ((X1, market.ema9), (X2, market.sma20), (X3, market.vwap)):
        if price is not None:
            found[name] = price
    return found


def targets(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> list[Target]:
    """The close's targets, in the ladder's order: merged, beyond the entry, unused."""
    side = position.side
    entry = position.average_entry
    found = _level_prices(position, market)
    groups = _merge({n: p for n, p in found.items() if n in MERGEABLE}, market.atr, settings)
    groups += [(n,) for n in found if n not in MERGEABLE]
    out = []
    for group in sorted(groups, key=lambda g: LADDER.index(g[0])):
        if any(n in position.used for n in group):
            continue
        prices = [found[n] for n in group]
        price = min(prices) if side == "long" else max(prices)  # the first one price meets
        if _beyond(side, price, entry):
            out.append(Target(group, price))
    return out


def _merge(
    found: dict[str, float], atr_value: float | None, settings: ExitSettings
) -> list[tuple[str, ...]]:
    """EMA 9, SMA 20 and VWAP within `merge_atr` * ATR of the next one form one group."""
    if not found:
        return []
    ordered = sorted(found, key=lambda n: found[n])
    if atr_value is None:  # ATR still warming up: nothing to measure "close" with
        return [(n,) for n in ordered]
    limit = settings.merge_atr * atr_value
    groups: list[list[str]] = [[ordered[0]]]
    for name in ordered[1:]:
        if found[name] - found[groups[-1][-1]] <= limit + EPSILON:
            groups[-1].append(name)
        else:
            groups.append([name])
    return [tuple(sorted(g, key=LADDER.index)) for g in groups]


def _runner(position: Position, market: Market5m, settings: ExitSettings) -> ExitDecision:
    """After X5: the runner's target sells the rest; otherwise its stops trail."""
    side = position.side
    notes: list[str] = []
    target = position.runner_target
    if target is not None:
        near = target[0] if side == "long" else target[1]
        if _at_or_beyond(side, market.close, near):
            reason = f"5-minute close {market.close:g} reached the next wall range {target}"
            position, step = _take(position, RUNNER, RUNNER, ("runner",), near, reason, settings)
            return ExitDecision(market.time, side, (step,), (), position, ())
    else:
        notes.append("no wall range after X5's: the runner rides its trail")
    impulsive = last_impulsive(market.candles, market.atrs, side, settings.impulse)
    if impulsive is None:
        notes.append("no impulsive candle: the runner's stops stay")
        return ExitDecision(market.time, side, (), (), position, tuple(notes))
    reason = f"runner trail: open of the impulsive candle of {impulsive.start:%H:%M}"
    position, moves = _move_stops(
        position, [s.label for s in position.slices], impulsive.open, market.close, reason, notes
    )
    return ExitDecision(market.time, side, (), tuple(moves), position, tuple(notes))


def is_impulsive(
    candles: Sequence[Candle],
    atrs: Sequence[float | None],
    i: int,
    side: Side,
    rule: ImpulseRule = DEFAULT_IMPULSE,
) -> bool:
    """`ImpulseRule` for candle `i`: in the trade's direction, a big body, a volume that confirms.

    The ATR and the volume average are those BEFORE the candle, so a huge candle does not raise
    its own bar. Too few candles before it to measure either: not impulsive.
    """
    if i < rule.volume_lookback or i < 1:
        return False
    candle = candles[i]
    body = candle.close - candle.open if side == "long" else candle.open - candle.close
    bar = atrs[i - 1]
    if body <= 0 or bar is None or body < rule.body_atr * bar:
        return False
    before = candles[i - rule.volume_lookback : i]
    average = sum(c.volume for c in before) / rule.volume_lookback
    return candle.volume >= rule.volume_multiple * average and candle.volume > 0


def last_impulsive(
    candles: Sequence[Candle],
    atrs: Sequence[float | None],
    side: Side,
    rule: ImpulseRule = DEFAULT_IMPULSE,
) -> Candle | None:
    """The latest impulsive candle, or None."""
    for i in range(len(candles) - 1, -1, -1):
        if is_impulsive(candles, atrs, i, side, rule):
            return candles[i]
    return None


# --- the 30-second exception: X5 ------------------------------------------------------------


def x5_range(
    ranges: Sequence[tuple[float, float]],
    side: Side,
    price: float,
    trade_range: tuple[float, float] | None = None,
) -> tuple[float, float] | None:
    """The next wall range: the nearest on the trade's side whose far edge price has not passed,
    beyond the trade's own range when it is given (#164): above its top for a long, below its
    bottom for a short."""
    if trade_range is not None:
        ranges = [
            r
            for r in ranges
            if (r[0] > trade_range[1] if side == "long" else r[1] < trade_range[0])
        ]
    if side == "long":
        ahead = sorted(r for r in ranges if r[1] >= price)
        return ahead[0] if ahead else None
    ahead = sorted((r for r in ranges if r[0] <= price), key=lambda r: r[1], reverse=True)
    return ahead[0] if ahead else None


def runner_range(
    ranges: Sequence[tuple[float, float]], side: Side, x5: tuple[float, float]
) -> tuple[float, float] | None:
    """The wall range after X5's on the trade's side: the runner's target."""
    if side == "long":
        after = sorted(r for r in ranges if r[0] > x5[1])
        return after[0] if after else None
    after = sorted((r for r in ranges if r[1] < x5[0]), key=lambda r: r[1], reverse=True)
    return after[0] if after else None


def x5_signal(candles_30s: Sequence[Candle], x5: tuple[float, float], side: Side) -> float | None:
    """The 30-second exit signal inside X5's range, or None; the price it fills at.

    A long's sell signal mirrors the entries' sell (PRD §3): a 30-second candle closed higher
    than the one before, inside the range, and the latest candle traded below its low (where
    the sell-stop at that low fills). A short mirrors it.
    """
    if len(candles_30s) < 3:
        return None
    before, setup, last = candles_30s[-3:]
    if any(c.interval != THIRTY_SECONDS for c in (before, setup, last)):
        raise ValueError("expected 30-second candles")
    if not x5[0] <= setup.close <= x5[1]:
        return None
    if side == "long" and setup.close > before.close and last.low < setup.low:
        return setup.low
    if side == "short" and setup.close < before.close and last.high > setup.high:
        return setup.high
    return None


def on_close_30s(
    position: Position,
    candles_30s: Sequence[Candle],
    ranges: Sequence[tuple[float, float]],
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
    trade_range: tuple[float, float] | None = None,
) -> ExitDecision:
    """X5 at a 30-second close: every step not yet taken up to 4, and the runner's target.

    `ranges` are the wall ranges on the trade's side (`wall_ranges`); `trade_range` is the range
    the trade was decided on (its build's), so X5 is a range beyond it (#164).
    """
    if not candles_30s:
        raise ValueError("no 30-second candle")
    side = position.side
    last = candles_30s[-1]
    nothing = ExitDecision(last.end, side, (), (), position, ())
    if position.size <= EPSILON or position.steps_taken >= LAST_LEVEL_STEP:
        return nothing
    x5 = x5_range(ranges, side, last.close, trade_range)
    if x5 is None or not _beyond(side, x5[0] if side == "long" else x5[1], position.average_entry):
        return replace(nothing, notes=("no wall range ahead of the trade",))
    price = x5_signal(candles_30s, x5, side)
    if price is None:
        return nothing
    first = position.steps_taken + 1
    reason = f"30-second signal inside the next wall range {x5}: the stop at {price:g} filled"
    position, step = _take(position, first, LAST_LEVEL_STEP, (X5,), price, reason, settings)
    position = replace(position, runner_target=runner_range(ranges, side, x5))
    notes: list[str] = []
    position, moves = _after_step(position, first, LAST_LEVEL_STEP, last.close, settings, notes)
    return ExitDecision(last.end, side, (step,), tuple(moves), position, tuple(notes))


# --- sizes, slices and stops ----------------------------------------------------------------


def step_size(
    position: Position, first: int, last: int, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> float:
    """USD to sell for steps `first`..`last` (cumulative rounding, the module docstring)."""
    base = position.base if position.base is not None else position.size
    contract = position.instrument.contract_size
    if last >= RUNNER:
        return position.size  # the runner: whatever is left
    share = sum(settings.step_shares[:last])
    target = _round_contract(share * base, contract)
    size = max(target - position.exited, 0.0)
    keep = contract if position.size >= 2 * contract - EPSILON else position.size
    return max(min(size, position.size - keep), 0.0)


def _round_contract(amount: float, contract: float) -> float:
    """To the nearest contract, halves up."""
    return math.floor(amount / contract + 0.5 + EPSILON) * contract


def _take(
    position: Position,
    first: int,
    last: int,
    names: tuple[str, ...],
    price: float,
    reason: str,
    settings: ExitSettings,
) -> tuple[Position, ExitStep]:
    if position.base is None:
        position = replace(position, base=position.size)
    size = step_size(position, first, last, settings)
    allocations, slices = _allocate(position, size)
    shares = settings.step_shares
    share = sum(shares[first - 1 : last])
    steps = f"step {first}" if first == last else f"steps {first}-{last}"
    if size <= EPSILON and last < RUNNER:
        reason += f"; {share:.0%} of {position.base:g} USD rounds to no contract"
    step = ExitStep(
        step=last,
        levels=names,
        price=price,
        size=size,
        allocations=allocations,
        reason=f"{steps} ({share:.0%}): {reason}",
    )
    after = replace(
        position,
        slices=slices,
        steps_taken=last,
        exited=position.exited + size,
        used=position.used | set(names),
    )
    return after, step


def _risk_per_usd(position: Position, s: Slice) -> float:
    """How far the slice's stop sits on the losing side of break-even (0 at or past it)."""
    gap = position.break_even - s.stop if position.side == "long" else s.stop - position.break_even
    return max(gap, 0.0)


def _allocate(
    position: Position, size: float
) -> tuple[tuple[tuple[str, float], ...], tuple[Slice, ...]]:
    """Which slices the exit closes: most risk per USD first, the latest slice on a tie."""
    order = sorted(
        range(len(position.slices)),
        key=lambda i: (-_risk_per_usd(position, position.slices[i]), -i),
    )
    left = size
    slices = list(position.slices)
    allocations = []
    for i in order:
        if left <= EPSILON:
            break
        take = min(slices[i].size, left)
        if take <= EPSILON:
            continue
        slices[i] = replace(slices[i], size=slices[i].size - take)
        allocations.append((slices[i].label, take))
        left -= take
    return tuple(allocations), tuple(slices)


def _after_step(
    position: Position,
    first: int,
    last: int,
    close: float,
    settings: ExitSettings,
    notes: list[str],
) -> tuple[Position, list[StopMove]]:
    """PRD §4: exit 1 → two slices to break-even; exit 2 → all of them."""
    open_slices = [s for s in position.slices if s.size > EPSILON]
    if first <= 2 <= last:
        chosen = [s.label for s in open_slices]
        reason = "exit 2: every stop to break-even, the trade can no longer lose"
    elif first <= 1 <= last:
        ranked = sorted(
            range(len(open_slices)),
            key=lambda i: (-open_slices[i].size * _risk_per_usd(position, open_slices[i]), i),
        )
        n = settings.break_even_after_exit_1
        chosen = [open_slices[i].label for i in ranked[:n]]
        reason = f"exit 1: {n} slices' stops to break-even"
    else:
        return position, []
    return _move_stops(position, chosen, position.break_even, close, reason, notes)


def _move_stops(
    position: Position,
    labels: Sequence[str],
    price: float,
    close: float,
    reason: str,
    notes: list[str],
) -> tuple[Position, list[StopMove]]:
    """Move these slices' stops to `price`, only where that is better and still a valid stop."""
    side = position.side
    if not _beyond(side, close, price):
        notes.append(f"stop {price:g} not moved: it is not on the safe side of the close {close:g}")
        return position, []
    moves = []
    slices = list(position.slices)
    for i, s in enumerate(slices):
        if s.label not in labels or s.size <= EPSILON:
            continue
        if not _beyond(side, price, s.stop):
            continue  # already there or better: never against the trade
        moves.append(StopMove(s.label, s.stop, price, reason))
        slices[i] = replace(s, stop=price)
    return replace(position, slices=tuple(slices)), moves


def _beyond(side: Side, a: float, b: float) -> bool:
    """`a` is strictly in the trade's favour of `b` (above for a long)."""
    return a > b + EPSILON if side == "long" else a < b - EPSILON


def _at_or_beyond(side: Side, a: float, b: float) -> bool:
    return a >= b - EPSILON if side == "long" else a <= b + EPSILON


def _name(levels: Sequence[str]) -> str:
    return "+".join(levels)


# --- the journal ----------------------------------------------------------------------------


def journal_lines(decision: ExitDecision, asset: str | None = None) -> list[str]:
    """One JSON line per exit step and per stop move (PRD E4: everything journaled).

    `event` is "exit" or "stop"; times are ISO 8601 UTC. A decision with neither writes nothing.
    """
    lines = []
    for step in decision.steps:
        record: dict[str, Any] = {
            "time": decision.time,
            "asset": asset,
            "event": "exit",
            "side": decision.side,
            **asdict(step),
            "remaining": decision.position.size,
        }
        lines.append(_dumps(record))
    for move in decision.stop_moves:
        record = {
            "time": decision.time,
            "asset": asset,
            "event": "stop",
            "side": decision.side,
            **asdict(move),
        }
        lines.append(_dumps(record))
    return lines


def _dumps(record: dict[str, Any]) -> str:
    return json.dumps(record, default=_json_default, separators=(",", ":"))


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"cannot journal {type(value).__name__}")
