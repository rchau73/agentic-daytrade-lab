"""The test trades' P&L (#227, PRD C12) from the bot's journal: what the counted P&L leaves out.

A test trade's lines carry `mode: "test"` (`bot/journal.py`). Both modes share one account, so
the account's change holds the test trades' P&L too; **the counted P&L = the account's change -
the test trades' net P&L, fees included** (`docs/product/decisions/2026-12-20-test-mode.md`).
This module gives that test P&L over any window, fill by fill:

- each **entry fill** costs its fee;
- each **closing fill** (an exit step, a close, a stop) earns amount x (1/average entry -
  1/price), signed by the side (the inverse perpetual's, as `journal_day.figures`), less its fee;
- the **open test trade** (one at a time: test and counted trades never overlap) adds its
  floating P&L now, which the account holds too.

A window's test P&L is the fills in it plus the open test trade's floating P&L now. A test
trade still open at the window's start (carried over 00:00 UTC, C8) had a floating P&L then
that is in the start equity; it is not known here and not taken out (a known, small error in
the first day only: the next book starts from the equity with it).

**Manual trades** (#269, PRD C13) are folded too, from their `manual` lines (`bot/manual.py`:
`action` "opened", "fill", "closed"), with `mode` "manual": the counted P&L leaves out both
books (`books_state`), and `only("test")` / `only("manual")` give each book its own figures.

Fees: the exchange's per fill when journaled, else estimated (`bot.journal.fill_fee`), as the
Detail page's. A day file is parsed again only when it changed (its size or mtime).
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.journal import TEST_MODE, BotJournal, fill_fee, parse_time
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig

log = logging.getLogger(__name__)

EPSILON = 1e-12
MANUAL_MODE = "manual"
"""A manual trade's ledger mode (#269, C13)."""
MANUAL_EVENT = "manual"
"""The journal's event for every manual action (`bot/manual.py`)."""
CARRY_DAYS = 7
"""Days read before a window's first: a test trade opened then and still filling."""


@dataclass(frozen=True)
class LedgerFill:
    """One fill of a test trade and what it did to the P&L, net of its fee."""

    trade: int
    time: datetime
    pnl_btc: float
    pnl_usd: float
    mode: str = TEST_MODE


@dataclass(frozen=True)
class LedgerTrade:
    """A test trade's span: from its first fill to its last once closed."""

    trade: int
    first_fill: datetime | None
    last_fill: datetime | None
    closed: bool
    mode: str = TEST_MODE

    def open_at(self, when: datetime) -> bool:
        """It held a position at `when` (filled, and not yet flat)."""
        if self.first_fill is None or when < self.first_fill:
            return False
        return not self.closed or self.last_fill is None or when < self.last_fill


@dataclass(frozen=True)
class ModeLedger:
    """The test trades of the days read and each of their fills' net P&L."""

    fills: tuple[LedgerFill, ...] = ()
    trades: tuple[LedgerTrade, ...] = ()

    def only(self, mode: str) -> "ModeLedger":
        """The trades and fills of one book: "test" (C12) or "manual" (C13, #269)."""
        return ModeLedger(
            tuple(f for f in self.fills if f.mode == mode),
            tuple(t for t in self.trades if t.mode == mode),
        )

    def realized(self, start: datetime | None, end: datetime) -> tuple[float, float]:
        """The test fills' net P&L in (start, end] (BTC, USD); `start` None: from the first."""
        btc = usd = 0.0
        for fill in self.fills:
            if (start is None or fill.time > start) and fill.time <= end:
                btc += fill.pnl_btc
                usd += fill.pnl_usd
        return btc, usd

    def open_at(self, when: datetime) -> bool:
        """A test trade held the position at `when`."""
        return any(t.open_at(when) for t in self.trades)

    def open_now(self) -> bool:
        """A test trade is filled and not closed: the position now is a test one."""
        return any(t.first_fill is not None and not t.closed for t in self.trades)

    def window_btc(self, start: datetime | None, end: datetime, open_btc: float | None) -> float:
        """The test P&L in (start, end] in BTC, to the satoshi: the fills, and the open test
        trade's floating P&L now (`open_btc`; None reads as 0)."""
        realized, _ = self.realized(start, end)
        floating = (open_btc or 0.0) if self.open_now() else 0.0
        return round(realized + floating, 8)


@dataclass
class _Trade:
    side: str
    mode: str = TEST_MODE
    entries: list[tuple[float, float, datetime, float]] = field(default_factory=list)
    exits: list[tuple[float, float, datetime, float]] = field(default_factory=list)
    """(USD amount, price, time, fee in the coin) of each fill."""
    closed: bool = False


def fold(records: Iterable[dict[str, Any]], taker_fee: float | None = None) -> ModeLedger:
    """The test and manual trades of the journal lines (in order) and their fills' net P&L."""
    rate = ConstitutionConfig().taker_fee if taker_fee is None else taker_fee
    trades: dict[int, _Trade] = {}
    manual: dict[int, _Trade] = {}
    for record in records:
        number = record.get("trade")
        if not isinstance(number, int):
            continue
        event = record.get("event")
        if event == MANUAL_EVENT:
            _manual(manual, number, record, rate)
            continue
        try:
            if event == "trade":
                if record.get("mode") == TEST_MODE:
                    trades[number] = _Trade(str(record.get("direction")))
                continue
            trade = trades.get(number)
            if trade is None:
                continue
            if event == "fill":
                amount, price = float(record["amount"]), float(record["price"])
                at = parse_time(record.get("fill_time") or record["time"])
                fee = fill_fee(record, rate).coin
                kind = trade.entries if record.get("kind") == "entry" else trade.exits
                kind.append((amount, price, at, fee))
            elif event == "trade closed":
                trade.closed = True
        except (KeyError, TypeError, ValueError) as error:
            log.warning("test ledger: skipped a journal line it cannot read (%s)", error)
    fills: list[LedgerFill] = []
    spans: list[LedgerTrade] = []
    for number, trade in [*trades.items(), *manual.items()]:
        fills.extend(_fills(number, trade))
        times = [t for _, _, t, _ in trade.entries + trade.exits]
        spans.append(
            LedgerTrade(
                number,
                min((t for _, _, t, _ in trade.entries), default=None),
                max(times, default=None),
                trade.closed,
                trade.mode,
            )
        )
    return ModeLedger(tuple(sorted(fills, key=lambda f: f.time)), tuple(spans))


def _manual(trades: dict[int, _Trade], number: int, record: dict[str, Any], rate: float) -> None:
    """A manual line (#269): "opened" starts the trade, "fill" adds a fill (`kind` "entry" or
    a closing one), "closed" ends it."""
    action = record.get("action")
    try:
        if action == "opened":
            trades[number] = _Trade(str(record.get("direction")), MANUAL_MODE)
            return
        trade = trades.get(number)
        if trade is None:
            return
        if action == "fill":
            amount, price = float(record["amount"]), float(record["price"])
            at = parse_time(record.get("fill_time") or record["time"])
            fee = fill_fee(record, rate).coin
            kind = trade.entries if record.get("kind") == "entry" else trade.exits
            kind.append((amount, price, at, fee))
        elif action == "closed":
            trade.closed = True
    except (KeyError, TypeError, ValueError) as error:
        log.warning("manual ledger: skipped a journal line it cannot read (%s)", error)


def _fills(number: int, trade: _Trade) -> list[LedgerFill]:
    mode = trade.mode
    out = [LedgerFill(number, at, -fee, -fee * price, mode) for _, price, at, fee in trade.entries]
    coins = sum(a / p for a, p, _, _ in trade.entries)
    filled = sum(a for a, _, _, _ in trade.entries)
    if coins <= EPSILON:
        return out + [
            LedgerFill(number, at, -fee, -fee * price, mode) for _, price, at, fee in trade.exits
        ]
    average = filled / coins  # the inverse perpetual's: USD-weighted harmonic
    sign = 1.0 if trade.side == "buy" else -1.0
    for amount, price, at, fee in trade.exits:
        gross = sign * amount * (1 / average - 1 / price)
        out.append(LedgerFill(number, at, gross - fee, (gross - fee) * price, mode))
    return out


class LedgerReader:
    """The bot's journal under `root`, read for the test trades; each day file parsed once per
    change."""

    def __init__(self, root: Path, asset: str, taker_fee: float | None = None) -> None:
        self.journal = BotJournal(root, asset)
        self.taker_fee = taker_fee
        self._cache: dict[Path, tuple[tuple[int, int], list[dict[str, Any]]]] = {}

    def read(self, first: date, last: date) -> ModeLedger:
        """The test trades with a line from `first` (less `CARRY_DAYS`) to `last`."""
        start = first - timedelta(days=CARRY_DAYS)
        records: list[dict[str, Any]] = []
        for n in range((last - start).days + 1):
            records.extend(self._day(start + timedelta(days=n)))
        return fold(records, self.taker_fee)

    def _day(self, day: date) -> list[dict[str, Any]]:
        path = self.journal.path(day)
        try:
            stat = path.stat()
        except OSError:
            self._cache.pop(path, None)
            return []
        stamp = (stat.st_size, stat.st_mtime_ns)
        cached = self._cache.get(path)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        kept = [r for r in self.journal.lines(day) if _wanted(r)]
        self._cache[path] = (stamp, kept)
        return kept


def _wanted(record: dict[str, Any]) -> bool:
    """The lines the ledger reads: a trade's opening, its fills and its close; every manual line
    (#269, its "opened", "fill" and "closed" actions are folded)."""
    return record.get("event") in ("trade", "fill", "trade closed", MANUAL_EVENT)
