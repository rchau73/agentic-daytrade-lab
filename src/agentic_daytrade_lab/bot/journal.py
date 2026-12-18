"""The bot's journal (#109): `<root>/journal/<ASSET>/<day>.jsonl`, one JSON object a line, UTC.

The rules write their own lines (`playbook.journal_line`, `entries.journal_line`,
`exits.journal_lines`); the bot adds what only the loop knows, each with an `event`:

| `event`        | when                                                                     |
|----------------|--------------------------------------------------------------------------|
| `bot`          | started, took over a trade, refused to start, stopped or started by the owner |
| `trade`        | a look-to decision opens a trade: its number, the run, side and range    |
| `exit order`   | just BEFORE an exit order is sent: its label and the slices it closes; a |
|                | resting exit (#130) also its `action` (place, move, cancel), levels,     |
|                | level, limit price and amount                                            |
| `exit state`   | the exits' ladder after a decision (steps taken, base, levels used)      |
| `fill`         | a fill of the bot's orders, as the order client linked it: the price it  |
|                | touched and the exchange's time (`fill_time`)                            |
| `mark`         | what the monitor draws: signal, entry, exit or stop (`trade_event`)      |
| `open trade`   | the open-trade card: side, average entry, slices, stops, exits taken     |
| `close all`    | the constitution's close-all (C3, C9, C11) and why                       |
| `trade closed` | the trade is flat: its last line                                         |
| `error`        | an order the client refused or could not send                            |

Intent is written before action (a slice's line before its order, an exit's before its
order), so after a crash the journal never misses an order that was sent: at worst it names
one that never reached the exchange, which the restart finds absent and treats as unfilled.
That is how a restart never places anything twice.

A day's file holds that UTC day's lines; an open trade carries over 00:00 (C8), so reading it
back (`open_trade`) walks the days before today too.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from agentic_daytrade_lab.trading import journal as trading_journal
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.playbook import Rule

TRADE = "trade"
TRADE_CLOSED = "trade closed"
EXIT_ORDER = "exit order"
EXIT_STATE = "exit state"
FILL = "fill"
MARK = "mark"
OPEN_TRADE = "open trade"
CLOSE_ALL = "close all"
BOT = "bot"
ERROR = "error"
STOP_SUFFIX = "-stop"
RESUME_DAYS = 7
"""How many days back a restart looks for the open trade's first line."""


def dumps(record: dict[str, Any]) -> str:
    return json.dumps(record, default=_json_default, separators=(",", ":"))


def _json_default(value: object) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, frozenset | set | tuple):
        return sorted(value) if isinstance(value, frozenset | set) else list(value)
    raise TypeError(f"cannot journal {type(value).__name__}")


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


class BotJournal:
    """Where the day's lines go, and the open trade read back from them."""

    def __init__(self, root: Path, asset: str) -> None:
        self.root = root
        self.asset = asset

    def path(self, when: datetime | date) -> Path:
        day = when.astimezone(UTC).date() if isinstance(when, datetime) else when
        return self.root / "journal" / self.asset / f"{day.isoformat()}.jsonl"

    def write(self, now: datetime, event: str, **fields: Any) -> dict[str, Any]:
        record = {"time": now, "asset": self.asset, "event": event, **fields}
        trading_journal.append_line(self.path(now), dumps(record))
        return record

    def write_line(self, now: datetime, line: str) -> None:
        """A line one of the rules built (its own `time` may be the close it is about)."""
        trading_journal.append_line(self.path(now), line)

    def lines(self, day: date) -> Iterator[dict[str, Any]]:
        path = self.path(day)
        if not path.exists():
            return
        with path.open(encoding="utf-8") as text:
            for raw in text:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    record = json.loads(raw)
                except json.JSONDecodeError:  # a line cut short by a crash
                    continue
                if isinstance(record, dict):
                    yield record

    def open_trade(self, now: datetime, days: int = RESUME_DAYS) -> "JournaledTrade | None":
        """The trade the journal opened and never closed, as the journal knows it, or None."""
        today = now.astimezone(UTC).date()
        trades: dict[int, JournaledTrade] = {}
        for back in range(days, -1, -1):
            for record in self.lines(today - timedelta(days=back)):
                _read(trades, record)
        open_ = [t for t in trades.values() if not t.closed]
        return max(open_, key=lambda t: t.opened_at) if open_ else None


@dataclass
class JournaledSlice:
    number: int
    trigger: float
    limit: float
    stop: float
    amount: float
    placed_at: datetime


@dataclass
class JournaledTrade:
    """An open trade as its journal lines describe it: what a restart takes over."""

    trade: int
    run: str
    direction: Direction
    decided_at: datetime
    range_low: float
    range_high: float
    last_close: float
    """The decision's close (`last_close`; `previous_close` in lines before #129)."""
    opened_at: datetime
    rejection: bool = False
    """The decision was a rejection at the range (#122): journaled, the same zone (#129)."""
    slices: dict[int, JournaledSlice] = field(default_factory=dict)
    stops: dict[str, float] = field(default_factory=dict)
    """Entry label -> the stop the journal last gave it."""
    trade_stop: float | None = None
    ended: str | None = None
    exits: dict[str, tuple[int, tuple[tuple[str, float], ...]]] = field(default_factory=dict)
    """Exit label -> (step, the slices it closes)."""
    exit_levels: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Resting exit label (#130) -> the levels it rests at (its step's target)."""
    exit_state: dict[str, Any] | None = None
    fills: set[str] = field(default_factory=set)
    """Deribit trade ids already journaled as fills."""
    entry_marks: dict[str, str] = field(default_factory=dict)
    """Entry label -> its marker ("E1"...)."""
    last_stops: list[dict[str, float]] = field(default_factory=list)
    closed: bool = False

    def label(self, number: int) -> str:
        return f"adl-{self.run}-{self.trade}-{number}"


def _read(trades: dict[int, JournaledTrade], record: dict[str, Any]) -> None:
    event = record.get("event")
    number = record.get("trade")
    if event == TRADE and isinstance(number, int):
        low, high = record["range"]
        trades[number] = JournaledTrade(
            trade=number,
            run=str(record["run"]),
            direction=cast(Direction, record["direction"]),
            decided_at=parse_time(record["decided_at"]),
            range_low=float(low),
            range_high=float(high),
            last_close=float(record.get("last_close") or record["previous_close"]),
            opened_at=parse_time(record["time"]),
            rejection=record.get("rule") == Rule.REJECTION,
        )
        return
    trade = trades.get(number) if isinstance(number, int) else None
    if trade is None:
        return
    if event == TRADE_CLOSED:
        trade.closed = True
    elif event == "slice" and isinstance(record.get("slice"), int):
        n = record["slice"]
        trade.slices[n] = JournaledSlice(
            n,
            float(record["trigger"]),
            float(record["limit"]),
            float(record["stop"]),
            float(record["amount"]),
            parse_time(record["time"]),
        )
        trade.stops[trade.label(n)] = float(record["stop"])
    elif event == "moved" and record.get("slice") in trade.slices:  # the working stop (#129)
        moved = trade.slices[record["slice"]]
        moved.trigger = float(record["trigger"])
        moved.limit = float(record["limit"])
        moved.stop = float(record["stop"])
        trade.stops[trade.label(moved.number)] = moved.stop
    elif event == "stop" and "old" in record:  # an exit's stop move
        trade.stops[str(record["label"])] = float(record["new"])
    elif event == "stop" and "trigger" in record:  # an exchange-side stop the entries saw
        trade.stops[str(record["label"]).removesuffix(STOP_SUFFIX)] = float(record["trigger"])
    elif event == "stop" and "stop" in record:  # the trade's stop level moved (entries)
        trade.trade_stop = float(record["stop"])
        for label in trade.stops:
            trade.stops[label] = trade.trade_stop
    elif event == "filled":
        trade.trade_stop = float(record["stop"])
    elif event == "build ended":
        trade.ended = str(record["reason"])
    elif event == EXIT_ORDER:
        label = str(record["label"])
        if record.get("levels"):
            trade.exit_levels[label] = tuple(str(n) for n in record["levels"])
        if record.get("action") == "cancel":  # the label stays known: a fill may race it
            if label not in trade.exits and isinstance(record.get("step"), int):
                trade.exits[label] = (int(record["step"]), ())
            return
        allocations = tuple((str(a), float(b)) for a, b in record["allocations"])
        trade.exits[label] = (int(record["step"]), allocations)
    elif event == EXIT_STATE:
        trade.exit_state = record
    elif event == FILL:
        trade.fills.add(str(record["trade_id"]))
    elif event == MARK and record.get("kind") == "entry" and record.get("order"):
        trade.entry_marks[str(record["order"])] = str(record["label"])
    elif event == MARK and record.get("kind") == "stop":
        trade.last_stops = list(record.get("stops") or [])
