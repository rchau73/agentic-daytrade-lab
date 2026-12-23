"""Exit decisions as order-client calls (#108, #130): the step from `exits` to `execution`.

`exits.py` decides; this module only turns its output into the order client's calls.

**Resting exits (#130; #210: one per slice).** `rest_calls` compares the plan
(`exits.resting_exits`: one reduce-only limit per open slice, its whole size) with the exits
resting on the exchange, by label (`adl-<run>-<trade>-x<exit>`): a planned exit with nothing
resting is placed, one resting at another price or size is moved (`private/edit`), and one
resting but no longer planned (its level went behind the entry, its slice was stopped, or X5's
signal took the exits) is cancelled. An order that already rests as
planned sends nothing, so a restart that finds its orders resting places none twice.

**The guard (#262).** Given the trade's side and the last price, a planned exit on the wrong side
of it (`exits.wrong_side`: a long's sell limit at or below the last price, a short's buy limit at
or above it) is neither placed nor moved there: that reduce-only limit would fill at once as a
taker (trade 5993443, 2026-12-23: a buy limit at "X1 46,834.2" with the market at 46,694.5). It
comes back as a `Skip`, for the journal, whatever level produced it; an order already resting
under its label is left as it is (it rests on the right side, or it would have filled).

**Decisions** (`calls`), in the order the PRD gives (E4 §4: the stops move *after* the exit):

1. each exit step with a size and allocations: one reduce-only market order for its slices'
   amounts (`reduce_position`: X5 and the runner); as it fills, the execution state shrinks
   those slices' stops, or cancels a stop whose slice is closed. A step a resting exit's fill
   took has no allocations here: the fill already happened;
2. each stop move: `move_stop` (`private/edit` on the resting reduce-only stop).

A step that rounded to no contract sends nothing. The calls are pure; `execute` sends them.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from agentic_daytrade_lab.trading.exits import EPSILON, ExitDecision, RestingExit, Side, wrong_side

GUARD_REASON = "on the wrong side of the market: it would fill at once as a taker"
"""The journal's reason for an exit the guard keeps from being placed or moved (#262)."""


class ExitClient(Protocol):
    """What the adapter needs of `execution.DeribitOrderClient` (a fake in the tests)."""

    async def reduce_position(self, allocations: Mapping[str, float]) -> str: ...

    async def move_stop(self, label: str, trigger_price: float) -> None: ...

    async def rest_exit(
        self, label: str, allocations: Mapping[str, float], price: float
    ) -> None: ...

    async def cancel_exit(self, label: str) -> None: ...


@dataclass(frozen=True)
class Resting:
    """An exit resting on the exchange, as the order client knows it."""

    price: float
    remaining: float  # USD still to fill


@dataclass(frozen=True)
class Rest:
    """Place a resting exit, or move it: `action` says which, for the journal."""

    label: str
    action: str  # "place" or "move"
    order: RestingExit

    @property
    def allocations(self) -> dict[str, float]:
        return {label: usd for label, usd in self.order.allocations if usd > EPSILON}


@dataclass(frozen=True)
class Cancel:
    label: str


@dataclass(frozen=True)
class Skip:
    """A planned exit the guard did not place or move (#262): journaled, nothing sent."""

    label: str
    order: RestingExit
    last: float  # the last price it was on the wrong side of
    reason: str = GUARD_REASON


RestCall = Rest | Cancel | Skip


def rest_calls(
    plan: Sequence[RestingExit],
    resting: Mapping[str, Resting],
    label_of: Callable[[int], str],
    side: Side | None = None,
    last: float | None = None,
) -> list[RestCall]:
    """What to send so that exactly the plan rests: cancels first, then places and moves.

    With `side` and `last` (the last price), the guard: a place or a move on the wrong side of
    `last` is a `Skip` instead, and what rests under its label stays."""
    wanted = {label_of(order.step): order for order in plan if order.size > EPSILON}
    out: list[RestCall] = [Cancel(label) for label in sorted(resting) if label not in wanted]
    for label, order in wanted.items():
        now = resting.get(label)
        action = None
        if now is None:
            action = "place"
        elif abs(now.price - order.price) > EPSILON or abs(now.remaining - order.size) > EPSILON:
            action = "move"
        if action is None:
            continue
        if side is not None and last is not None and wrong_side(side, order.price, last):
            out.append(Skip(label, order, last))
        else:
            out.append(Rest(label, action, order))
    return out


async def execute_rests(client: ExitClient, rests: Sequence[RestCall]) -> None:
    """Send the resting exits' calls in order (a `Skip` sends nothing). An error is raised as
    it is (the next plan re-reads what rests and asks again)."""
    for call in rests:
        if isinstance(call, Cancel):
            await client.cancel_exit(call.label)
        elif isinstance(call, Rest):
            await client.rest_exit(call.label, call.allocations, call.order.price)


@dataclass(frozen=True)
class Reduce:
    step: int
    allocations: dict[str, float]  # entry label -> USD


@dataclass(frozen=True)
class MoveStop:
    label: str  # the entry label: the order client finds its stop
    trigger_price: float


Call = Reduce | MoveStop


def calls(decision: ExitDecision) -> list[Call]:
    """The order client's calls for a decision: the exits first, then the stop moves."""
    out: list[Call] = []
    for step in decision.steps:
        allocations = {label: amount for label, amount in step.allocations if amount > EPSILON}
        if allocations:
            out.append(Reduce(step.step, allocations))
    out += [MoveStop(move.label, move.new) for move in decision.stop_moves]
    return out


async def execute(client: ExitClient, decision: ExitDecision) -> list[str]:
    """Send the decision's calls in order; the labels of the exit orders sent.

    An error from the client (refused, disconnected) is raised as it is, and the calls after it
    are not sent: #109 re-reads the exchange and decides again on the next close.
    """
    labels = []
    for call in calls(decision):
        if isinstance(call, Reduce):
            labels.append(await client.reduce_position(call.allocations))
        else:
            await client.move_stop(call.label, call.trigger_price)
    return labels
