"""The bot's trades on the chart (#109): `trade_event` and `open_trade`, read from its journal.

The bot (`adl-bot run`) journals what the chart draws as `mark` lines (the signal, each slice's
first fill, each exit, the resting stops) and the open-trade card as `open trade` lines, in
`<journal root>/journal/<ASSET>/<day>.jsonl` (`bot/journal.py`). The monitor only reads them:
it mounts the bot's volume read only and never gets the trading key.

`TradeJournal` reads the files as they grow: it keeps where it stopped in each file and reads
only the complete lines written since (the bot appends), so the server can ask several times a
second and a trade event reaches the page within a second of the bot writing it. It reads
yesterday's file and today's: an open trade carries over 00:00 UTC (C8).

The card's exit steps (#191) come from the bot's `exit order` lines (a step's label, and for a
resting limit its price and amount as placed, moved or cancelled) and its `fill` lines (what
each exit order filled, at what price), so each step reads as taken (✓) or resting.

A test trade's marks and card carry `mode: "test"` (#227): the chart draws its own marker.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agentic_daytrade_lab.bot.journal import TEST_MODE
from agentic_daytrade_lab.monitor.schema import (
    OpenTradeData,
    OpenTradeMessage,
    TradeEventData,
    TradeEventMessage,
    TradeExitStepData,
    TradeStopData,
    TradingMode,
)

log = logging.getLogger(__name__)

MAX_EVENTS = 5000
"""Trade events kept for a page that connects: two days of a busy bot, many times over."""
TradeMessage = TradeEventMessage | OpenTradeMessage
DUST = 0.5
"""USD below which a step counts as nothing taken or nothing resting."""


@dataclass
class _File:
    offset: int = 0
    rest: bytes = b""  # a line not yet ended (the bot is writing it)


@dataclass
class _ExitOrder:
    """One exit order of a trade, by label: what it filled and what still rests."""

    step: int | None = None
    taken: float = 0.0
    coins: float = 0.0  # taken / price, summed: the USD-weighted harmonic average's denominator
    resting: float = 0.0
    resting_price: float | None = None


@dataclass
class TradeJournal:
    root: Path
    asset: str
    events: list[TradeEventData] = field(default_factory=list)
    open_trade: OpenTradeData | None = None
    _card: dict[str, Any] | None = None
    _exits: dict[str, dict[str, _ExitOrder]] = field(default_factory=dict)
    _files: dict[date, _File] = field(default_factory=dict)
    _read_once: bool = False

    def path(self, day: date) -> Path:
        return self.root / "journal" / self.asset / f"{day.isoformat()}.jsonl"

    def snapshot(self, now: datetime) -> list[TradeMessage]:
        """Every trade event of yesterday and today, then the open trade: a new page's start.

        Read from disk only the first time; later changes go to every page through `refresh`.
        """
        if not self._read_once:
            self.refresh(now)
        out: list[TradeMessage] = [
            TradeEventMessage(asset=self.asset, ts=now, data=e) for e in self.events
        ]
        out.append(OpenTradeMessage(asset=self.asset, ts=now, data=self.open_trade))
        return out

    def refresh(self, now: datetime) -> list[TradeMessage]:
        """The trade events written since the last call, and the open trade when it changed."""
        first = not self._read_once
        self._read_once = True
        today = now.astimezone(UTC).date()
        for day in list(self._files):
            if day < today - timedelta(days=1):
                del self._files[day]
        out: list[TradeMessage] = []
        before = self.open_trade
        for day in (today - timedelta(days=1), today):
            for record in self._new_lines(day):
                event = record.get("event")
                if event == "mark":
                    data = trade_event(record)
                    if data is not None:
                        self.events.append(data)
                        out.append(TradeEventMessage(asset=self.asset, ts=now, data=data))
                elif event == "open trade":
                    self._card = record
                elif event in ("exit order", "fill", "trade closed"):
                    self._exit_line(record)
        card = self._card
        if card is not None:
            steps = exit_steps(self._exits.get(str(card.get("trade")), {}))
            self.open_trade = open_trade(card, steps)
        self.events = self.events[-MAX_EVENTS:]
        if first or self.open_trade != before:
            out.append(OpenTradeMessage(asset=self.asset, ts=now, data=self.open_trade))
        return out

    def _exit_line(self, record: dict[str, Any]) -> None:
        """An `exit order`, `fill` or `trade closed` line into the trade's exit orders."""
        trade = str(record.get("trade"))
        event = record.get("event")
        if event == "trade closed":
            self._exits.pop(trade, None)
            return
        label = record.get("label")
        if not isinstance(label, str):
            return
        orders = self._exits.setdefault(trade, {})
        try:
            if event == "exit order":
                order = orders.setdefault(label, _ExitOrder())
                if isinstance(record.get("step"), int):
                    order.step = int(record["step"])
                action = record.get("action")
                if action in ("place", "move"):
                    order.resting = float(record["amount"])
                    order.resting_price = float(record["price"])
                elif action == "cancel":
                    order.resting, order.resting_price = 0.0, None
            elif record.get("kind") == "close" and label in orders:
                order = orders[label]
                amount, price = float(record["amount"]), float(record["price"])
                order.taken += amount
                order.coins += amount / price
                order.resting = max(0.0, order.resting - amount)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            log.warning("skipped an exit line it cannot read")

    def _new_lines(self, day: date) -> list[dict[str, Any]]:
        path = self.path(day)
        seen = self._files.setdefault(day, _File())
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return []
        if size < seen.offset:  # replaced, not appended: read it again
            seen.offset, seen.rest = 0, b""
        if size == seen.offset:
            return []
        with path.open("rb") as text:
            text.seek(seen.offset)
            chunk = text.read(size - seen.offset)
        seen.offset += len(chunk)
        *lines, seen.rest = (seen.rest + chunk).split(b"\n")
        out = []
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                log.warning("skipped a journal line that is not JSON in %s", path.name)
                continue
            if isinstance(record, dict):
                out.append(record)
        return out


def _mode(record: dict[str, Any]) -> TradingMode:
    """A test trade's line says `mode: "test"` (#227); any other line is a counted trade's."""
    return "test" if record.get("mode") == TEST_MODE else "counted"


def _stops(raw: Any) -> list[TradeStopData]:
    return [TradeStopData(price=float(s["price"]), amount=float(s["amount"])) for s in raw or []]


def trade_event(record: dict[str, Any]) -> TradeEventData | None:
    """A `mark` line as the `trade_event` message's data; None for a line it cannot read."""
    try:
        trade = record.get("trade")
        price = record.get("price")
        amount = record.get("amount")
        return TradeEventData(
            kind=record["kind"],
            time=datetime.fromisoformat(record["mark_time"]),
            price=None if price is None else float(price),
            side=record["side"],
            label=str(record["label"]),
            trade_id=None if trade is None else str(trade),
            amount=None if amount is None else float(amount),
            stops=_stops(record.get("stops")),
            reason=record.get("reason"),
            mode=_mode(record),
        )
    except (KeyError, TypeError, ValueError, ValidationError):
        log.warning("skipped a journal mark it cannot read")
        return None


def exit_steps(orders: dict[str, _ExitOrder]) -> list[TradeExitStepData]:
    """A trade's exit orders by step: what each step took and what still rests, step order."""
    by_step: dict[int, list[_ExitOrder]] = {}
    for order in orders.values():
        if order.step is not None:
            by_step.setdefault(order.step, []).append(order)
    out = []
    for step, group in sorted(by_step.items()):
        taken = sum(o.taken for o in group)
        coins = sum(o.coins for o in group)
        rests = [o for o in group if o.resting >= DUST and o.resting_price is not None]
        resting = sum(o.resting for o in rests)
        if taken < DUST and resting < DUST:
            continue
        out.append(
            TradeExitStepData(
                step=step,
                taken=taken,
                taken_price=taken / coins if taken >= DUST and coins > 0 else None,
                resting=resting,
                resting_price=rests[-1].resting_price if rests else None,
            )
        )
    return out


def open_trade(
    record: dict[str, Any], steps: list[TradeExitStepData] | None = None
) -> OpenTradeData | None:
    """An `open trade` line as the card's data, with its exit steps; None once it is closed."""
    if record.get("status") == "closed":
        return None
    try:
        low, high = record["range"]
        average = record.get("average_entry")
        return OpenTradeData(
            trade_id=str(record["trade"]),
            status=record["status"],
            side=record["side"],
            decided_at=datetime.fromisoformat(record["decided_at"]),
            range_low=float(low),
            range_high=float(high),
            average_entry=None if average is None else float(average),
            slices=int(record["slices"]),
            max_slices=int(record["max_slices"]),
            filled=float(record["filled"]),
            open=float(record["open"]),
            stops=_stops(record.get("stops")),
            exits=[int(s) for s in record.get("exits") or []],
            exit_steps=steps or [],
            as_of=datetime.fromisoformat(record["time"]),
            mode=_mode(record),
        )
    except (KeyError, TypeError, ValueError, ValidationError):
        log.warning("skipped an open-trade line it cannot read")
        return None
