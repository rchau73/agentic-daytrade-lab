"""The bot's journal (#109): `<root>/journal/<ASSET>/<day>.jsonl`, one JSON object a line, UTC.

The rules write their own lines (`playbook.journal_line`, `entries.journal_line`,
`exits.journal_lines`); the bot adds what only the loop knows, each with an `event`:

| `event`        | when                                                                     |
|----------------|--------------------------------------------------------------------------|
| `bot`          | started, took over a trade, refused to start, stopped or started by the owner |
|                | or `reconnected` (#393): "reconciled while down" after an outage, with   |
|                | the same `reconciled` (its `down_since`, `down_s` from the client's gap) |
|                | (#393: the start's `reconciled`: the exchange's `position`, the open      |
|                | `orders`, the `fills` replayed, the stops `sent`, `fills_while_down`,     |
|                | `stops_moved`, `down_since` and `down_s`, `torn_lines`: lines a power    |
|                | cut tore, skipped)                                                       |
| `trade`        | a look-to decision opens a trade: its number, the run, side and range    |
|                | (and since #154 its zone and the stop's edge)                            |
| `exit order`   | just BEFORE an exit order is sent: its label and the slices it closes; a |
|                | resting exit (#130) also its `action` (place, move, cancel), levels,     |
|                | level, limit price and amount                                            |
| `exit state`   | the exits' ladder after a decision (steps taken, base, levels used)      |
| `fill`         | a fill of the bot's orders, as the order client linked it: the price it  |
|                | touched and the exchange's time (`fill_time`); since #215 the exchange's |
|                | `fee` (in `fee_currency`, the coin), and `liquidity` (M maker, T taker); |
|                | `while_down` (#393) when a restart found it on the exchange, not in the  |
|                | journal                                                                  |
| `mark`         | what the monitor draws: signal, entry, exit or stop (`trade_event`)      |
|                | a signal's, entry's and exit's `evidence` (#154, `evidence.py`): the 5 m |
|                | levels and swings, the flow gate, B, the slice, the drawdown left        |
| `open trade`   | the open-trade card: side, average entry, slices, stops, exits taken     |
| `close all`    | the constitution's close-all (C3, C9, C11) and why                       |
| `close`        | a playbook rule closes the trade at once: "trend continuation" (#143)    |
| `continuation` | a trend continuation confirmed, its pullback, or its end (#143), and the |
|                | continuation standing after it (`watch`): what a restart takes back      |
| `protective stop` | C7 (#281, `stop_keeper.py`): a slice's stop refused or dropped, its   |
|                | `action`: `retry` (placed again at once), `stop` (it rests again),       |
|                | `flatten` (it could not be placed: the slice closed at market, `label`   |
|                | the close) or `error` (that close not sent); the manual desk's fields    |
| `trade closed` | the trade is flat: its last line (a taken-over trade's also carries      |
|                | `taken_over_at` and `taken_over_price`)                                  |
| `takeover`     | the owner took the open bot trade over (PRD E9, `bot/takeover.py`):      |
|                | `action` `taken over` (the time, `price`, `reason`, `note`, the trade's  |
|                | `orders` and the market as the bot reads it, `context`); then each change |
|                | the owner made to it (`move`, `cancel`, `flatten`) and the optional      |
|                | `reason` given after a change. Its P&L stays the bot's: the manual book  |
|                | reads only `manual` lines                                                |
| `volume profile` | each 5-minute decision (#247, `data/volume_profile.py`): its `decision_time` |
|                | and close, the anchor (time, price, kind, ranges crossed), the POC, the  |
|                | value area, the node and the close's `vp_position` (inside, above, below |
|                | the node). The same `vp_...` fields ride on every mark's `evidence`      |
|                | (signals, entries, exits). Recorded only: no rule reads them             |
| `entry filter` | each 5-minute close (`trading/entry_filter.py`): a decision that would   |
|                | open a trade (`decision: true`): its rule, side, `opened`, `blocked`,    |
|                | `refused`, the owner's 24/12 features (`trend_bp`, `pullback_ema9`,      |
|                | `pullback_sma20`, `rsi30`, `net_usd`) and per variant `keep` / `reason`; |
|                | else (`decision: false`) whether the owner's setup is `armed`. Recorded  |
|                | only: no rule reads it                                                   |
| `flow state`   | the open trade's flow state changed (#325, `trading/flow_state.py`):     |
|                | `state` (for, neutral, turning, against), `previous`, `score`, the        |
|                | `evidence`, the second read (`at`), its figures and the risk/return left  |
|                | (`target`, `stop`, `reward_pts`, `risk_pts`, `rr`). `recorded_only`: no   |
|                | rule reads it                                                            |
| `error`        | an order the client refused or could not send                            |
| `found`        | #393 (`bot/found.py`): an order on the exchange the journal did not name |
|                | at start: `action` `adopted` (its `role` stop or exit, the `label` it    |
|                | now goes by, its `order_id`) or `cancelled` (it did not fit). A position |
|                | it did not name opens a `trade` line with `rule` "found on the exchange" |
|                | (`found: true`), its one `slice` (`found: true`), `build ended` and E1   |
| `shadow ...`   | defended levels in shadow mode (#178, `shadow/runner.py`): `shadow`      |
|                | `signal`, `entry`, `update` and `exit`, `shadow: true`, `trade` a string |
|                | id (never an int number): hypothetical, never orders, never in the books |
|                | (also `setup` "flow exit", #248, and "edge first exit", PRD v3.43:      |
|                | `shadow/first_exit_edge_live.py`, a continuation pullback's exits with   |
|                | the first one at the entry range's edge, `trade` "E-<trade>", the live   |
|                | trade in `live_trade`; and "bot path after takeover", PRD E9:            |
|                | `shadow/takeover_path_live.py`, a taken-over trade managed as the bot    |
|                | would have, `trade` "T-<trade>", the comparison's figures in             |
|                | `state.path`; and "sigma defence" / "phase A", PRD v3.48:                |
|                | `shadow/direction_live.py`, its own simulated trade from a 5-minute      |
|                | decision, `trade` "SD-<n>" / "PA-<n>", `state` with the sigma band and   |
|                | the gamma regime; and "1DTE walls", PRD v3.50: `shadow/dte1_live.py`,    |
|                | the playbook on the next day's expiry's walls, `trade` "1D-<n>")          |
| `shadow decision` | PRD v3.48 (`shadow/direction_live.py`): a direction shadow's decision |
|                | at a 5-minute close at a wall range, beside the live one: `setup`,       |
|                | `side`, `verdict`, `opens` (the trade id it opens), `live`, the regime,  |
|                | and the reading below. `shadow: true`; never an order                    |
|                | (the 1DTE shadow's, PRD v3.50: its `dte1_*` row and decision instead)    |
|                | The 5-minute decision line itself (no `event`) carries the reading when  |
|                | the direction shadows are on: `sigma_level`, `sigma_k`, `sigma_price`,   |
|                | `sigma_widths`, `sigma_bp`, `sigma_band` or `sigma_missing` (never a     |
|                | zero), and `wyckoff_phase`, `wyckoff_event`, `wyckoff_age`, `wyckoff_val`,|
|                | `wyckoff_vah`. Recorded only: no rule reads them                         |
| `shadow pullback slice` / `shadow pullback exit` | pullback slices in shadow mode (#222,  |
|                | `trading/pullback.py`): the signal, the hypothetical fill, its stop move or |
|                | expiry, then its exit; `shadow: true`, `trade` "P-<trade>-<n>", the live |
|                | trade in `live_trade`. Live mode: `pullback` (signal, ended), and the    |
|                | slice's own `slice`/`moved`/`cancelled` lines with `pullback: true`      |
| `reentry`      | re-entries (#262, #267, v3.34, `trading/reentry.py`): `signal`, `skipped`, |
|                | `armed`, `adverse move`, `no pullback`, `not placed`, `filled`, `stop`,  |
|                | `lapsed`, `time stop`. v3.37 (#311, `trading/intra_candle.py`): `armed   |
|                | (intra-candle)` (a touch inside the forming 5-minute candle: `kind`      |
|                | reentry or pullback, `touch_price`, `forming_ema9`, `forming_sma20`,     |
|                | `forming_rsi`, `armed_at`), `skipped` with `intra_candle: true` (once a  |
|                | candle), and at its close `lapsed` or `cancelled (close across)`         |

**Test mode** (#227, PRD C12): every line of a test trade (any line whose int `trade` is one)
carries `mode: "test"`, the `trade` line first. `BotJournal.test_trades` names them: the bot adds
a trade there before its first line, and a restart from its `trade` line (`JournaledTrade.mode`).
The bot's own switch changes are `bot` lines with `status` "trading mode changed" and `mode`.

A fill's fee is read back by `fill_fee` (the Detail and Performance pages, the analyst): the
exchange's `fee` when the line has one, else an estimate, the rate (maker on an "M" fill, else
taker) x the fill's USD amount / its price, the inverse perpetual's fee in the coin.

Intent is written before action (a slice's line before its order, an exit's before its
order), so after a crash the journal never misses an order that was sent: at worst it names
one that never reached the exchange, which the restart finds absent and treats as unfilled.
That is how a restart never places anything twice.

A day's file holds that UTC day's lines; an open trade carries over 00:00 (C8), so reading it
back (`open_trade`) walks the days before today too.

`read_open_trade` is the one reader of the open trade for everyone outside the loop: `adl-bot
status` and `adl-guard` both call it (#135), and it says which journal it read, so a wrong
`--journal-root` shows instead of reading as "no open trade". In the stack the journal is the
`bot` volume (`/app/bot`), not the data volume: `ADL_JOURNAL_ROOT` (and `ADL_DATA_ROOT` for the
stores) set the commands' defaults there, so `docker exec <bot> adl-bot status` reads the right one.
"""

import contextlib
import json
import logging
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Final, cast

from agentic_daytrade_lab.trading import flow_state
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.playbook import Rule

log = logging.getLogger(__name__)

TRADE = "trade"
TRADE_CLOSED = "trade closed"
EXIT_ORDER = "exit order"
EXIT_STATE = "exit state"
FILL = "fill"
MARK = "mark"
OPEN_TRADE = "open trade"
CLOSE_ALL = "close all"
CLOSE = "close"
CONTINUATION = "continuation"
VOLUME_PROFILE = "volume profile"
BOT = "bot"
PROTECTIVE_STOP = "protective stop"
"""C7 (#281): a bot slice's refused or dropped stop: `action` retry, stop, flatten or error."""
MANUAL = "manual"
"""The owner's manual actions from the monitor (#269, `bot/manual.py`)."""
TAKEOVER = "takeover"
"""The owner took the open bot trade over, and changed it after (PRD E9, `bot/takeover.py`)."""
TAKEN_OVER = "taken over"
"""The `takeover` line's `action` at the takeover itself: what a restart reads back."""
ERROR = "error"
FOUND = "found"
"""#393: an order found on the exchange that the journal did not name: `adopted` (its `role`,
stop or exit, and the bot's `label` it now goes by) or `cancelled`, with its `order_id`."""
PULLBACK: Final = "pullback"
"""`trading.pullback.LIVE_EVENT`: a live pullback slice's signal, skip or the setup's end."""
REENTRY: Final = "reentry"
"""`trading.reentry.EVENT`: a re-entry's signal, stop or time stop."""
FOUND_RULE = "found on the exchange"
"""#393: the `trade` line's `rule` of a position the journal did not name (`bot/found.py`)."""
FLOW_STATE: Final = flow_state.EVENT
"""The open trade's flow state changed (#325, `shadow/flow_state.py`): recorded only."""
STOP_SUFFIX = "-stop"
TEST_MODE: Final = "test"
"""The `mode` of every line of a test trade (#227); counted trades' lines carry none."""
RESUME_DAYS = 7
TAIL_BYTES = 64 * 1024
"""How much of a day file's end `last_time` reads: many lines, never the whole day."""
"""How many days back a restart looks for the open trade's first line."""
DATA_ROOT_ENV = "ADL_DATA_ROOT"
JOURNAL_ROOT_ENV = "ADL_JOURNAL_ROOT"


def default_roots() -> tuple[str, str | None]:
    """The `--root` and `--journal-root` defaults: the environment's, else `data` and None."""
    return os.environ.get(DATA_ROOT_ENV) or "data", os.environ.get(JOURNAL_ROOT_ENV) or None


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
        self.test_trades: set[int] = set()
        """The test trades (#227): their lines are written with `mode: "test"`."""
        self.torn: list[str] = []
        """#393: the lines read that were not whole JSON (a power cut mid-write), each once:
        `<file>:<line>`. The start line names them (`Bot.start`)."""
        self._reported: set[tuple[str, int]] = set()
        self._checked: set[Path] = set()  # the files whose end `_append` has checked

    def tag(self, record: dict[str, Any]) -> dict[str, Any]:
        """The record with `mode: "test"` when it is a test trade's line."""
        number = record.get("trade")
        if isinstance(number, int) and number in self.test_trades:
            return {**record, "mode": TEST_MODE}
        return record

    def tag_line(self, line: str) -> str:
        """An already-built line, with `mode: "test"` when it is a test trade's."""
        if not self.test_trades:
            return line
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            return line
        if not isinstance(record, dict):
            return line
        tagged = self.tag(record)
        return line if tagged is record else dumps(tagged)

    def path(self, when: datetime | date) -> Path:
        day = when.astimezone(UTC).date() if isinstance(when, datetime) else when
        return self.directory() / f"{day.isoformat()}.jsonl"

    def write(self, now: datetime, event: str, **fields: Any) -> dict[str, Any]:
        record = self.tag({"time": now, "asset": self.asset, "event": event, **fields})
        self._append(self.path(now), dumps(record))
        return record

    def write_line(self, now: datetime, line: str) -> None:
        """A line one of the rules built (its own `time` may be the close it is about)."""
        self._append(self.path(now), self.tag_line(line))

    def _append(self, path: Path, line: str) -> None:
        """#393, power-cut safe: the line goes out whole, in one `write` on a file opened for
        appending, then `fsync`, so a line the bot moved on from is on the disk. A file whose
        last line a power cut tore (no newline at its end) gets a newline first, checked once
        a file a process, so the torn line stays alone and the next one is whole."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (line + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            if path not in self._checked:
                self._checked.add(path)
                if not _ends_whole(path):
                    log.warning("journal %s ends in a torn line: closed with a newline", path)
                    data = b"\n" + data
            written = 0
            while written < len(data):
                written += os.write(fd, data[written:])
            os.fsync(fd)
        finally:
            os.close(fd)

    def directory(self) -> Path:
        return self.root / "journal" / self.asset

    def lines(self, day: date) -> Iterator[dict[str, Any]]:
        path = self.path(day)
        if not path.exists():
            return
        with path.open(encoding="utf-8", errors="replace") as text:
            for number, raw in enumerate(text, start=1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    record = json.loads(raw)
                except json.JSONDecodeError as error:  # a line cut short by a power cut
                    self._report_torn(path, number, error)
                    continue
                if isinstance(record, dict):
                    yield record

    def _report_torn(self, path: Path, number: int, error: json.JSONDecodeError) -> None:
        """#393: a line that is not whole JSON is skipped, never a crash, and reported once."""
        key = (str(path), number)
        if key in self._reported:
            return
        self._reported.add(key)
        self.torn.append(f"{path.name}:{number}")
        log.warning("journal %s line %d is not whole (%s): skipped", path, number, error)

    def last_time(self, now: datetime, days: int = RESUME_DAYS) -> datetime | None:
        """When the bot was last heard of (#393): the latest `time` of the newest day file's
        last whole lines, read from its end (`TAIL_BYTES`), never the whole history. None with
        no journal in `days`."""
        today = now.astimezone(UTC).date()
        for back in range(days + 1):
            path = self.path(today - timedelta(days=back))
            if not path.exists():
                continue
            times = []
            for record in _tail(path):
                with contextlib.suppress(KeyError, TypeError, ValueError):
                    times.append(parse_time(str(record["time"])))
            if times:
                return max(times)
        return None

    def open_trade(self, now: datetime, days: int = RESUME_DAYS) -> "JournaledTrade | None":
        """The trade the journal opened and never closed, as the journal knows it, or None."""
        today = now.astimezone(UTC).date()
        trades: dict[int, JournaledTrade] = {}
        for back in range(days, -1, -1):
            for record in self.lines(today - timedelta(days=back)):
                _read(trades, record)
        open_ = [t for t in trades.values() if not t.closed]
        return max(open_, key=lambda t: t.opened_at) if open_ else None

    def open_manual_trade(self, now: datetime, days: int = RESUME_DAYS) -> int | None:
        """The owner's manual trade (#269, `bot/manual.py`) opened and never closed, or None:
        a light read of the `manual` lines' "opened" and "closed" actions (the guard's)."""
        today = now.astimezone(UTC).date()
        open_: set[int] = set()
        for back in range(days, -1, -1):
            for record in self.lines(today - timedelta(days=back)):
                number = record.get("trade")
                if record.get("event") != MANUAL or not isinstance(number, int):
                    continue
                if record.get("action") == "opened":
                    open_.add(number)
                elif record.get("action") == "closed":
                    open_.discard(number)
        return max(open_) if open_ else None

    def continuation(self, now: datetime) -> dict[str, Any] | None:
        """The trend continuation standing after the last `continuation` line of today or
        yesterday (#143), as `continuation.watch_record` wrote it, or None."""
        today = now.astimezone(UTC).date()
        last: dict[str, Any] | None = None
        for day in (today - timedelta(days=1), today):
            for record in self.lines(day):
                if record.get("event") == CONTINUATION:
                    last = record
        watch = last.get("watch") if last is not None else None
        return watch if isinstance(watch, dict) else None


def _tail(path: Path) -> list[dict[str, Any]]:
    """The whole JSON lines in the last `TAIL_BYTES` of a journal file (a cut first or last line
    left out)."""
    with path.open("rb") as raw:
        size = raw.seek(0, os.SEEK_END)
        start = max(size - TAIL_BYTES, 0)
        raw.seek(start)
        text = raw.read().decode("utf-8", errors="replace")
    lines = text.splitlines()
    if start > 0 and lines:
        lines = lines[1:]  # it may start mid-line
    out = []
    for line in lines:
        with contextlib.suppress(json.JSONDecodeError):
            record = json.loads(line)
            if isinstance(record, dict):
                out.append(record)
    return out


@dataclass
class JournaledSlice:
    number: int
    trigger: float
    limit: float
    stop: float
    amount: float
    placed_at: datetime
    extra: bool = False
    """A slice placed outside the build, with its own stop: a breakout add (#210), a pullback
    slice (#222) or a re-entry (#262). A restart never makes it the build's working stop."""
    reentry: bool = False
    """A re-entry (#262): it keeps its own stop, out of the break-even moves (`own_stops`), even
    when the bot died before the `exit state` line that says so (#393)."""
    found: bool = False
    """#393: the slice of a position found on the exchange: `amount` held at `trigger` (the
    exchange's average) before the trade's first line, so no replayed trade explains it."""
    closed: bool = False
    """#398: a `cancelled` or `refused` line closed it (a replaced slice has none)."""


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
    continuation_stop: float | None = None
    """A trend continuation's pullback entry (#143): its fixed initial stop."""
    initial_stop: float | None = None
    """The trade's one stop as decided (E4 §4, #149; a continuation's too); None in lines
    from before it was journaled."""
    slices: dict[int, JournaledSlice] = field(default_factory=dict)
    stops: dict[str, float] = field(default_factory=dict)
    """Entry label -> the stop the journal last gave it."""
    stop_moves: dict[str, tuple[float | None, float]] = field(default_factory=dict)
    """Entry label -> its stop's last move the journal wrote before sending it (#393): (from,
    to), from the exits' break-even moves and the owner's moves of a taken-over trade (`from`
    None when the line has none). A restart finishes a move the exchange never got."""
    trade_stop: float | None = None
    filled: float = 0.0
    """USD filled by the entries' slices (their `filled` lines)."""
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
    card: dict[str, Any] | None = None
    """The last `open trade` card the loop wrote: average entry, filled, stops, exits taken."""
    closed: bool = False
    test: bool = False
    """A test trade (#227): its `trade` line says `mode: "test"`."""
    taken_over: dict[str, Any] | None = None
    """Its `takeover` line `taken over` (PRD E9): the owner manages it, the bot no longer does."""
    found: bool = False
    """#393: a position found on the exchange that the journal did not name (`bot/found.py`)."""
    aliases: dict[str, str] = field(default_factory=dict)
    """#393: order id -> the bot's label of an order found on the exchange and adopted."""
    pb_signals: int = 0
    """#393: the live pullback slices' signals (`pullback` lines `signal` or `skipped`)."""
    pb_ended: str | None = None
    """#393: why the pullback setup ended (its `pullback` line `ended`): no more slices."""
    re_signals: int = 0
    """#393: the re-entries' signals (`reentry` lines `signal`)."""
    re_vwap_used: datetime | None = None
    """#393: the last VWAP cross a re-entry took: one re-entry per cross."""
    re_time_stopped: set[str] = field(default_factory=set)
    """#393: the re-entered slices whose time stop already ran (`reentry` `time stop`)."""

    def label(self, number: int) -> str:
        return f"adl-{self.run}-{self.trade}-{number}"


def _ends_whole(path: Path) -> bool:
    """True when the file is empty or ends with a newline (its last line is whole)."""
    with path.open("rb") as raw:
        raw.seek(0, os.SEEK_END)
        if raw.tell() == 0:
            return True
        raw.seek(-1, os.SEEK_END)
        return raw.read(1) == b"\n"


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
            continuation_stop=(
                float(record["stop"])
                if record.get("rule") == Rule.PULLBACK and record.get("stop") is not None
                else None
            ),
            initial_stop=float(record["stop"]) if record.get("stop") is not None else None,
            test=record.get("mode") == TEST_MODE,
            found=record.get("rule") == FOUND_RULE,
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
            bool(record.get("pullback") or record.get("breakout_add") or record.get("reentry")),
            bool(record.get("reentry")),
            bool(record.get("found")),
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
        trade.stop_moves[str(record["label"])] = (float(record["old"]), float(record["new"]))
    elif event == "stop" and "trigger" in record:  # an exchange-side stop the entries saw
        trade.stops[str(record["label"]).removesuffix(STOP_SUFFIX)] = float(record["trigger"])
    elif event == "stop" and "stop" in record:  # the trade's stop level moved (entries)
        trade.trade_stop = float(record["stop"])
        for label in trade.stops:
            trade.stops[label] = trade.trade_stop
    elif event == "filled":
        trade.trade_stop = float(record["stop"])
        trade.filled += float(record.get("filled") or 0.0)
    elif event in ("cancelled", "refused") and record.get("slice") in trade.slices:
        trade.slices[record["slice"]].closed = True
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
    elif event == PULLBACK:
        if record.get("status") in ("signal", "skipped"):
            trade.pb_signals += 1
        elif record.get("status") == "ended":
            trade.pb_ended = str(record.get("reason") or "ended")
    elif event == REENTRY:
        if record.get("status") == "signal":
            trade.re_signals += 1
            if record.get("cross"):
                trade.re_vwap_used = parse_time(record["cross"])
        elif record.get("status") == "time stop" and record.get("label"):
            trade.re_time_stopped.add(str(record["label"]))
    elif event == FOUND and record.get("action") == "adopted":
        trade.aliases[str(record["order_id"])] = str(record["label"])
    elif event == FILL:
        trade.fills.add(str(record["trade_id"]))
    elif event == MARK and record.get("kind") == "entry" and record.get("order"):
        trade.entry_marks[str(record["order"])] = str(record["label"])
    elif event == MARK and record.get("kind") == "stop":
        trade.last_stops = list(record.get("stops") or [])
    elif event == OPEN_TRADE:
        trade.card = record
    elif event == TAKEOVER and record.get("action") == TAKEN_OVER:
        trade.taken_over = record
    elif event == TAKEOVER and record.get("action") == "move" and record.get("role") == "stop":
        for label in record.get("labels") or ():  # the owner moved its stops (PRD E9)
            entry = str(label).removesuffix(STOP_SUFFIX)
            trade.stops[entry] = float(record["price"])
            old = record.get("old")
            trade.stop_moves[entry] = (
                float(old) if isinstance(old, int | float) else None,
                float(record["price"]),
            )


@dataclass(frozen=True)
class FillFee:
    """A fill's fee in the coin (negative: a rebate) and whether the exchange said it."""

    coin: float
    exchange: bool


def fill_fee(record: dict[str, Any], taker_fee: float, maker_fee: float = 0.0) -> FillFee:
    """A `fill` line's fee in the coin (#215): the exchange's `fee` when the line carries one,
    else the rate x amount / price (inverse: a USD amount's fee in the coin), maker when the
    line says `liquidity` "M", taker otherwise (lines before #215 say neither: taker, the
    conservative case); a `fee` it cannot read is estimated too. Raises KeyError, TypeError or
    ValueError on a line without an amount or a price."""
    fee = record.get("fee")
    if fee is not None:
        try:
            return FillFee(float(fee), exchange=True)
        except (TypeError, ValueError):
            pass
    rate = maker_fee if record.get("liquidity") == "M" else taker_fee
    return FillFee(rate * float(record["amount"]) / float(record["price"]), exchange=False)


@dataclass(frozen=True)
class OpenTradeReport:
    """The open trade as `adl-bot status` and `adl-guard` both report it (#135)."""

    journal: Path
    """The asset's journal directory that was read."""
    found: bool
    """False when that directory does not exist: the wrong root, or the bot never ran there."""
    trade: JournaledTrade | None

    def headline(self) -> str:
        """One line: `trade 5992036 open (sell, position open)`, else why there is none."""
        trade = self.trade
        if trade is None:
            return (
                "no open trade" if self.found else f"no open trade (no journal at {self.journal})"
            )
        what = "entries working" if trade.ended is None else "position open"
        return f"trade {trade.trade} open ({trade.direction}, {what})"

    def details(self) -> list[str]:
        """The open trade's fields, from its last card, else from the lines that built it."""
        trade = self.trade
        if trade is None:
            return []
        card = trade.card or {}
        slices = card.get("slices", len(trade.slices))
        most = card.get("max_slices")
        filled = card.get("filled", trade.filled)
        average = card.get("average_entry")
        stops = card.get("stops") if trade.card is not None else trade.last_stops
        exits = card.get("exits", sorted({step for step, _ in trade.exits.values()}))
        lines = [
            f"run {trade.run}, decided {trade.decided_at:%Y-%m-%d %H:%M} UTC, range "
            f"{trade.range_low:,.1f}-{trade.range_high:,.1f}",
            f"slices {slices}{f' of {most}' if most else ''}, filled {float(filled):,.0f} USD, "
            f"average entry {'-' if average is None else f'{float(average):,.1f}'}"
            + (f", open {float(card['open']):,.0f} USD" if "open" in card else ""),
        ]
        if stops:
            shown = ", ".join(
                f"{float(s['price']):,.1f} x {float(s['amount']):,.0f}" for s in stops
            )
            lines.append(f"stops {shown}")
        elif trade.trade_stop is not None:
            lines.append(f"stop {trade.trade_stop:,.1f}")
        else:
            lines.append("stops none")
        lines.append(f"exits taken: {', '.join(str(s) for s in exits) if exits else 'none'}")
        lines.append(f"build {trade.ended or 'open'}")
        return lines


def read_open_trade(root: Path, asset: str, now: datetime) -> OpenTradeReport:
    """The one reader of the open trade outside the loop (#135): status and the guard agree."""
    journal = BotJournal(root, asset)
    directory = journal.directory()
    return OpenTradeReport(directory, directory.is_dir(), journal.open_trade(now))
