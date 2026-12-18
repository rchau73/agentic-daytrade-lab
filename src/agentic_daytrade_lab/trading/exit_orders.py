"""Exit decisions as order-client calls (#108): the step from `exits` to `execution`.

`exits.py` decides; this module only turns an `ExitDecision` into the order client's calls,
in the order the PRD gives (E4 §4: the stops move *after* the exit):

1. each exit step with a size: one reduce-only market order for its slices' amounts
   (`reduce_position`); as it fills, the execution state shrinks those slices' stops, or cancels
   a stop whose slice is closed, so the resting stops cover exactly what stays open;
2. each stop move: `move_stop` (`private/edit` on the resting reduce-only stop).

A step that rounded to no contract sends nothing. No loop and no clock: the live loop that feeds
candles in and calls this is #109. The decision calls are pure (`calls`); `execute` sends them.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from agentic_daytrade_lab.trading.exits import EPSILON, ExitDecision


class ExitClient(Protocol):
    """What the adapter needs of `execution.DeribitOrderClient` (a fake in the tests)."""

    async def reduce_position(self, allocations: Mapping[str, float]) -> str: ...

    async def move_stop(self, label: str, trigger_price: float) -> None: ...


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
