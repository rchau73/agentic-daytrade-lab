"""Turns the entries' decisions (`entries.py`) into order-client calls (#100), and journals them.

The rules are all in `entries.on_close` and `entries.on_flow`, pure. This adapter only:

- reads from the order client what the working slice filled, and at what price, and passes
  them in;
- writes every event to the trade journal (`journal.py`);
- sends the commands: a slice is a stop-limit entry (`place_entry`) whose `stop_price` is the
  trade's stop, so the client places its reduce-only stop the moment it fills (C7) and resizes
  it with every partial fill; `MoveSlice` is `move_entry` (`private/edit`, #129);
  `CancelSlice` is `cancel_entry`. The trade's stop does not move while it is built (E4 §4,
  2026-12-18): the break-even moves are the exits' (`exit_orders.py`);
- journals each change of a slice's exchange-side stop (placed, resized, moved), as the client's
  state shows it.

No loop and no clock: the bot's loop (#109) calls it at each 30 s close and flow second.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from agentic_daytrade_lab.execution.client import DeribitError, TradingHalted
from agentic_daytrade_lab.execution.state import Entry, EntryRequest, ExecutionState
from agentic_daytrade_lab.trading import entries, journal
from agentic_daytrade_lab.trading.entries import (
    REFUSED,
    STOP,
    Build,
    CancelSlice,
    Command,
    Event,
    MoveSlice,
    PlaceSlice,
    Step,
)


class OrderClient(Protocol):
    """The part of `DeribitOrderClient` the entries use."""

    @property
    def state(self) -> ExecutionState: ...

    async def place_entry(self, request: EntryRequest) -> Entry: ...

    async def cancel_entry(self, label: str) -> None: ...

    async def move_entry(
        self, label: str, trigger_price: float, price: float, stop_price: float
    ) -> bool: ...


@dataclass(frozen=True)
class _StopSeen:
    amount: float
    trigger: float
    state: str


class EntryOrders:
    """One bot's entries on one order client, journaled to `journal_path`."""

    def __init__(self, client: OrderClient, journal_path: Path) -> None:
        self.client = client
        self.journal_path = journal_path
        self.labels: dict[tuple[int, int], str] = {}  # (trade, slice number) -> entry label
        self.tag: Callable[[str], str] = str
        """Each line before it is written: the bot's journal adds a test trade's mode (#227)."""
        self._stops: dict[str, _StopSeen] = {}

    def pending_filled(self, build: Build) -> float:
        """What the order client saw fill of the working slice."""
        if build.pending is None:
            return 0.0
        label = self.labels.get((build.trade, build.pending.number))
        entry = self.client.state.entries.get(label) if label else None
        return entry.filled if entry is not None else 0.0

    def pending_price(self, build: Build) -> float | None:
        """The working slice's average fill price, once the order client saw a fill."""
        if build.pending is None:
            return None
        label = self.labels.get((build.trade, build.pending.number))
        return self.client.state.fill_price(label) if label else None

    async def run(self, step: Step, now: datetime) -> Build:
        """Journal the step's events, send its commands, journal the stops; the next build."""
        for event in step.events:
            self._write(event)
        build = step.build
        for command in step.commands:
            build = await self._send(build, command, now)
        self.journal_stops(build, now)
        return build

    def journal_stops(self, build: Build, now: datetime) -> None:
        """Journal every exchange-side stop of this trade that changed since the last call.

        Called after each close, and by the live loop (#109) after a fill.
        """
        state = self.client.state
        for (trade, number), label in self.labels.items():
            entry = state.entries.get(label)
            if trade != build.trade or entry is None or entry.stop is None:
                continue
            stop = entry.stop
            seen = _StopSeen(stop.amount, stop.trigger_price, stop.state)
            if self._stops.get(stop.label) == seen:
                continue
            first = stop.label not in self._stops
            self._stops[stop.label] = seen
            protected = self._protected(trade)
            what = "placed" if first else "now"
            self._write(
                Event(
                    now,
                    trade,
                    build.direction,
                    STOP,
                    f"slice {number}'s stop {what}: {stop.direction} {stop.amount:g} USD at "
                    f"{stop.trigger_price:g} ({stop.state}); the trade's resting stops cover "
                    f"{protected:g} USD",
                    number,
                    {
                        "label": stop.label,
                        "amount": stop.amount,
                        "trigger": stop.trigger_price,
                        "state": stop.state,
                        "protected": protected,
                    },
                )
            )

    def _protected(self, trade: int) -> float:
        """USD the trade's resting exchange-side stops cover."""
        total = 0.0
        for (t, _), label in self.labels.items():
            entry = self.client.state.entries.get(label)
            if t == trade and entry is not None and entry.stop is not None and entry.stop.resting:
                total += entry.stop.amount
        return total

    async def _send(self, build: Build, command: Command, now: datetime) -> Build:
        if isinstance(command, PlaceSlice):
            request = EntryRequest(
                trade=command.trade,
                slice=command.slice,
                direction=command.direction,
                amount=command.amount,
                price=command.limit,
                stop_price=command.stop,
                trigger_price=command.trigger,
            )
            try:
                entry = await self.client.place_entry(request)
            except (TradingHalted, DeribitError) as error:
                self._write(
                    Event(
                        now,
                        build.trade,
                        build.direction,
                        REFUSED,
                        f"slice order {command.slice} not sent: the order client refused ({error})",
                        command.slice,
                        {"rule": "order client", "detail": str(error)},
                    )
                )
                return entries.refused(build)
            self.labels[(command.trade, command.slice)] = entry.label
        elif isinstance(command, MoveSlice):
            label = self.labels.get((command.trade, command.slice))
            if label is None:
                return build
            try:
                moved = await self.client.move_entry(
                    label, command.trigger, command.limit, command.stop
                )
            except (TradingHalted, DeribitError, ValueError) as error:
                reason = (
                    f"slice order {command.slice} not moved: the order client refused ({error})"
                )
                moved = False
            else:
                reason = f"slice order {command.slice} not moved: it has triggered or filled"
            if not moved:
                self._write(
                    Event(
                        now,
                        build.trade,
                        build.direction,
                        REFUSED,
                        reason,
                        command.slice,
                        {"rule": "order client", "detail": reason},
                    )
                )
        elif isinstance(command, CancelSlice):
            label = self.labels.get((command.trade, command.slice))
            if label is not None:
                await self.client.cancel_entry(label)
        return build

    def _write(self, event: Event) -> None:
        journal.append_line(self.journal_path, self.tag(entries.journal_line(event)))
