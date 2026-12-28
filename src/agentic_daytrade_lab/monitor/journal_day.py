"""The Detail page's day (#154): `GET /api/journal?date=YYYY-MM-DD`, the bot's journal read only.

The bot writes `<journal root>/journal/<ASSET>/<day>.jsonl` (`bot/journal.py`); the monitor
mounts that volume read only and never holds the trading key. This module turns one UTC day's
lines into the page's rows, one per event, grouped by trade:

| Row (`kind`)   | From the journal                                                          |
|----------------|---------------------------------------------------------------------------|
| `signal`       | a `mark` of kind signal ("Look to buy/sell", "Continuation buy/sell")     |
| `entry`        | a `mark` of kind entry (E1-E5: a slice's first fill)                       |
| `exit`         | a `mark` of kind exit (X1-X5, "Close", "Stop": protective stops filled)    |
| `stop`         | a `stop` line: a slice's stop placed, or the trade's stop moved            |
| `refused`      | a `refused` line; a slice placed smaller or cancelled by the drawdown cap |
| `build`        | `build ended`                                                             |
| `continuation` | a `continuation` line: confirmed, pullback or ended (not "watching")      |
| `close`        | `close all` (C3, C9, C11) or `close` (a playbook close, #143)             |
| `closed`       | `trade closed`                                                            |
| `takeover`     | a `takeover` line (PRD E9): the owner took the trade over, or changed it |
|                | after; the trade carries `taken_over_at`, `_price` and `_reason`          |

Each signal, entry and exit row carries its **evidence**: the 5-minute decision line's snapshot
(the close, the wall range, the regime, the flip), the `trade` line (the stop and why, the
zone and its edge) and the `evidence` the bot adds to its marks since #154 (EMA 9, SMA 20, VWAP,
RSI 14, the last 5/5 swings, the flow gate, B, the slice and the drawdown left). Older lines
have no `evidence`: the row then shows what the other lines hold, and the gate from the last
`slice`, `moved` or `gate` line of the trade.

Per trade the server computes what the page shows (ADR 0008: no trading arithmetic in the
browser): the average entry, the P&L in USD, BTC and % of B, and the duration. The P&L is **net
of fees** (#215): each fill's fee is the exchange's when the `fill` line carries it, else the
taker rate (maker on a fill marked "M") x its amount / its price (`bot.journal.fill_fee`); the
gross P&L, the fees and where they came from (`fees_source`) ride along.

**Test trades** (#227, PRD C12): a trade whose `trade` line says `mode: "test"` is a test trade;
the day lists it apart (`JournalDay.test_trades`), never among the counted `trades`.

A trade's lines may cross 00:00 UTC (C8): the day before and the day after are read too, so a
trade with any line on the day shows whole. A trade carried over more than a day shows only its
rows, outside a trade group.
"""

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agentic_daytrade_lab.bot.journal import (
    TAKEN_OVER,
    TAKEOVER,
    TEST_MODE,
    BotJournal,
    fill_fee,
    parse_time,
)
from agentic_daytrade_lab.monitor.books import BooksStore, book_index
from agentic_daytrade_lab.monitor.schema import (
    FeeSource,
    JournalDay,
    JournalEventData,
    JournalEvidence,
    JournalRowKind,
    JournalTradeData,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, b_in_btc

log = logging.getLogger(__name__)

EPSILON = 1e-9
CAPPED = "capped by the drawdown left"
CONTINUATION_ROWS = ("confirmed", "pullback", "ended")
EVIDENCE_FIELDS = frozenset(JournalEvidence.model_fields)
GATE_FIELDS = ("gate", "our_volume", "their_volume")
SWING_STOP = re.compile(r"= swing (?:low|high) (\d{2}):(\d{2}) UTC")
"""`entries.initial_stop`'s reason for a stop at a swing: "stop 45,462 = swing low 19:50 UTC"."""
EDGE_STOP = "= the edge"


@dataclass
class _Line:
    day: date
    record: dict[str, Any]


@dataclass
class _Trade:
    number: int
    side: str
    decided_at: datetime
    range_low: float
    range_high: float
    rule: str | None
    stop: float | None
    stop_reason: str | None
    zone: tuple[float, float] | None
    edge: float | None
    days: set[date] = field(default_factory=set)
    rows: list[JournalEventData] = field(default_factory=list)
    entries: list[tuple[float, float, datetime]] = field(default_factory=list)
    """(USD, price, time) of each entry fill."""
    exits: list[tuple[float, float, datetime]] = field(default_factory=list)
    """(USD, price, time) of each closing fill: an exit step, a close, a stop."""
    fills: list[dict[str, Any]] = field(default_factory=list)
    """Every `fill` line, entries and exits: their fees (#215)."""
    closed: bool = False
    gate: dict[str, Any] = field(default_factory=dict)
    """The last gate reading a `slice`, `moved` or `gate` line gave (lines before #154)."""
    b: float | None = None
    test: bool = False
    taken_over: dict[str, Any] | None = None
    """Its `takeover` `taken over` line (PRD E9): the owner took it over then."""


class JournalReader:
    """One asset's journal, read for the Detail page. `books` (the recorders' stores) gives B
    for a trade whose lines carry none (journaled before #154); `taker_fee` estimates the fee of
    a fill journaled without the exchange's (before #215)."""

    def __init__(
        self,
        root: Path,
        asset: str,
        books: BooksStore | None = None,
        taker_fee: float | None = None,
    ) -> None:
        self.journal = BotJournal(root, asset)
        self.asset = asset
        self.books = books
        self.taker_fee = ConstitutionConfig().taker_fee if taker_fee is None else taker_fee

    def day(self, day: date, now: datetime) -> JournalDay:
        directory = self.journal.directory()
        lines = list(self._lines(day))
        of_day = [line.record for line in lines if line.day == day]
        last = max((t for r in of_day if (t := _time(r)) is not None), default=None)
        trades, loose = _rows(lines, {day})
        shown = [self._trade(t) for t in trades]
        return JournalDay(
            asset=self.asset,
            day=day.isoformat(),
            journal_found=directory.is_dir(),
            day_found=self.journal.path(day).exists(),
            trades=[t for t in shown if t.mode != TEST_MODE],
            test_trades=[t for t in shown if t.mode == TEST_MODE],
            events=loose,
            last_line=last,
            as_of=now,
        )

    def trades(self, first: date, last: date) -> list[JournalTradeData]:
        """The trades with a line from `first` to `last` (UTC days), by decision time: the
        Performance page's closed trades (#155), counted and test (`mode`, #227). Each file is
        read once."""
        days = {first + timedelta(days=n) for n in range((last - first).days + 1)}
        lines = [
            _Line(each, record)
            for n in range(-1, (last - first).days + 2)
            for each in [first + timedelta(days=n)]
            for record in self.journal.lines(each)
        ]
        trades, _ = _rows(lines, days)
        return [self._trade(t) for t in trades]

    def _lines(self, day: date) -> Iterator[_Line]:
        for each in (day - timedelta(days=1), day, day + timedelta(days=1)):
            for record in self.journal.lines(each):
                yield _Line(each, record)

    def _trade(self, trade: _Trade) -> JournalTradeData:
        b, b_btc = trade.b, None
        if self.books is not None:
            try:
                book = self.books.read(self.asset, trade.decided_at.date())
            except (OSError, ValueError):
                book = None
            if book is not None:
                b = b if b is not None else book.b_usd
                index = book_index(book)  # B in BTC at the book's index, the same B (#168)
                b_btc = b_in_btc(b, index) if b and index else None
        return figures(trade, b, b_btc, self.taker_fee)


def figures(
    trade: _Trade,
    b: float | None,
    b_btc: float | None = None,
    taker_fee: float | None = None,
) -> JournalTradeData:
    """The trade's average entry, P&L (USD, BTC, % of B) and duration, from its fill lines. % of
    B is in BTC (#168: the P&L in BTC over the day's B_btc) when the book has B_btc, else the
    USD P&L over B. The P&L is net of every fill's fee (#215), entries and exits; the fees in
    USD are each fill's at its own price."""
    rate = ConstitutionConfig().taker_fee if taker_fee is None else taker_fee
    fees = [(fill_fee(r, rate), float(r["price"])) for r in trade.fills]
    fees_btc = sum(f.coin for f, _ in fees)
    fees_usd = sum(f.coin * p for f, p in fees)
    source: FeeSource | None = None
    if fees:
        told = sum(1 for f, _ in fees if f.exchange)
        source = "exchange" if told == len(fees) else "estimated" if told == 0 else "mixed"
    filled = sum(a for a, _, _ in trade.entries)
    average = None
    if filled > EPSILON:
        average = filled / sum(a / p for a, p, _ in trade.entries)  # inverse: harmonic
    exited = sum(a for a, _, _ in trade.exits)
    pnl_btc = pnl_usd = pnl_b = gross_btc = gross_usd = None
    if average is not None and trade.exits:
        sign = 1.0 if trade.side == "buy" else -1.0
        gross_btc = gross_usd = 0.0
        for amount, price, _ in trade.exits:
            btc = sign * amount * (1 / average - 1 / price)
            gross_btc += btc
            gross_usd += btc * price
        pnl_btc, pnl_usd = gross_btc - fees_btc, gross_usd - fees_usd
        if b_btc:
            pnl_b = round(pnl_btc / b_btc * 100, 3)
        elif b:
            pnl_b = round(pnl_usd / b * 100, 3)
        pnl_btc, pnl_usd = round(pnl_btc, 8), round(pnl_usd, 2)
        gross_btc, gross_usd = round(gross_btc, 8), round(gross_usd, 2)
    times = [t for _, _, t in trade.entries + trade.exits]
    first = min((t for _, _, t in trade.entries), default=None)
    last = max(times, default=None)
    duration = (last - first).total_seconds() if trade.closed and first and last else None
    return JournalTradeData(
        trade_id=str(trade.number),
        side=trade.side,  # type: ignore[arg-type]
        status="closed" if trade.closed else "open",
        rule=trade.rule,
        decided_at=trade.decided_at,
        range_low=trade.range_low,
        range_high=trade.range_high,
        stop=trade.stop,
        stop_reason=trade.stop_reason,
        slices=sum(1 for r in trade.rows if r.kind == "entry"),
        filled_usd=filled,
        filled_btc=round(sum(a / p for a, p, _ in trade.entries), 8) if trade.entries else None,
        exited_usd=exited,
        average_entry=None if average is None else round(average, 2),
        pnl_usd=pnl_usd,
        pnl_btc=pnl_btc,
        pnl_b_pct=pnl_b,
        gross_pnl_usd=gross_usd,
        gross_pnl_btc=gross_btc,
        fees_usd=round(fees_usd, 2) if fees else None,
        fees_btc=round(fees_btc, 8) if fees else None,
        fees_source=source,
        b=b,
        first_fill=first,
        last_fill=last,
        duration_s=duration,
        events=sorted(trade.rows, key=lambda r: r.time),
        mode=TEST_MODE if trade.test else "counted",
        **taken_over_fields(trade.taken_over),
    )


def taken_over_fields(record: dict[str, Any] | None) -> dict[str, Any]:
    """`taken_over_at`, `taken_over_price` and `taken_over_reason` from a trade's `takeover`
    `taken over` line (PRD E9); empty with none."""
    if record is None:
        return {}
    return {
        "taken_over_at": _time(record),
        "taken_over_price": _float(record.get("price")),
        "taken_over_reason": None if record.get("reason") is None else str(record["reason"]),
    }


# --- the rows ----------------------------------------------------------------------------------


def _rows(lines: list[_Line], days: set[date]) -> tuple[list[_Trade], list[JournalEventData]]:
    """The trades with a line on `days` (or decided on one), by decision time, and the rows of
    those days outside any trade."""
    decisions: dict[datetime, dict[str, Any]] = {}
    trades: dict[int, _Trade] = {}
    for line in lines:  # first pass: the decisions and the trades (a mark comes before its trade)
        record = line.record
        if "decision" in record and "event" not in record:
            when = _time(record)
            if when is not None:
                decisions[when] = record
        elif record.get("event") == "trade" and isinstance(record.get("trade"), int):
            trade = _new_trade(record)
            if trade is not None:
                trades[trade.number] = trade
    loose: list[JournalEventData] = []
    for line in lines:
        record = line.record
        number = record.get("trade")
        trade = trades.get(number) if isinstance(number, int) else None
        if trade is not None:
            trade.days.add(line.day)
        try:
            row = _row(record, trade, decisions)
        except (KeyError, TypeError, ValueError, ValidationError) as error:
            log.warning("journal: skipped a line it cannot read (%s)", error)
            continue
        if row is None:
            continue
        if trade is not None:
            trade.rows.append(row)
        elif line.day in days:
            loose.append(row)
    shown = [t for t in trades.values() if days & t.days or t.decided_at.date() in days]
    for trade in shown:
        trade.rows = [_stops_together(r, trade) for r in trade.rows]
    return sorted(shown, key=lambda t: t.decided_at), sorted(loose, key=lambda r: r.time)


def _stops_together(row: JournalEventData, trade: _Trade) -> JournalEventData:
    """A "Stop" row is one marker for every protective stop that filled in that second at that
    price (the bot marks one): its amount is all of them, from the fill lines."""
    if row.kind != "exit" or row.label != "Stop" or row.price is None:
        return row
    second = int(row.time.timestamp())
    amount = sum(
        a
        for a, p, t in trade.exits
        if abs(p - row.price) < EPSILON and int(t.timestamp()) == second
    )
    if amount <= EPSILON:
        return row
    return row.model_copy(update={"amount_usd": amount, "amount_btc": _btc(amount, row.price)})


def _new_trade(record: dict[str, Any]) -> _Trade | None:
    try:
        low, high = record["range"]
        zone = record.get("zone")
        return _Trade(
            number=int(record["trade"]),
            side=str(record["direction"]),
            decided_at=parse_time(record["decided_at"]),
            range_low=float(low),
            range_high=float(high),
            rule=record.get("rule"),
            stop=_float(record.get("stop")),
            stop_reason=record.get("stop_reason"),
            zone=None if not zone else (float(zone[0]), float(zone[1])),
            edge=_float(record.get("edge")),
            test=record.get("mode") == TEST_MODE,
        )
    except (KeyError, TypeError, ValueError):
        log.warning("journal: skipped a trade line it cannot read")
        return None


def _row(
    record: dict[str, Any], trade: _Trade | None, decisions: dict[datetime, dict[str, Any]]
) -> JournalEventData | None:
    """The row of one line (None: no row), keeping the trade's stop, gate and fills current."""
    event = record.get("event")
    if event == "mark":
        return _mark(record, trade, decisions)
    if trade is not None:
        _follow(record, trade)
    time = _time(record)
    if time is None:
        return None
    side = trade.side if trade is not None else _side(record.get("direction"))
    reason = record.get("reason")
    if event == "stop":
        if "old" in record:  # an exit's move (break-even)
            new = float(record["new"])
            return _plain(time, "stop", "Stop moved", side, new, None, new, None, reason)
        if "trigger" in record:  # a slice's exchange-side stop
            if "placed" not in str(reason):
                return None  # triggered, filled: the exit row says it
            price = float(record["trigger"])
            amount = _float(record.get("amount"))
            return _plain(time, "stop", "Stop placed", side, price, amount, price, None, reason)
        if "stop" in record:  # the trade's stop level moved (entries)
            stop = float(record["stop"])
            return _plain(time, "stop", "Stop moved", side, stop, None, stop, None, reason)
        return None
    if event == "build ended":
        return _plain(time, "build", "Build ended", side, None, None, _float(record.get("stop")),
                      None, reason)  # fmt: skip
    if event == "refused":
        capped = CAPPED in str(reason)
        label = "Capped by the drawdown left" if capped else f"Refused ({record.get('rule')})"
        return _plain(time, "refused", label, side, None, None, None, record.get("rule"), reason)
    if event == "slice" and record.get("capped"):
        trigger, amount = _float(record.get("trigger")), _float(record.get("amount"))
        return _plain(time, "refused", "Capped by the drawdown left", side, trigger, amount,
                      _float(record.get("stop")), "C2", reason)  # fmt: skip
    if event == "cancelled" and CAPPED in str(reason):
        return _plain(time, "refused", "Capped by the drawdown left", side, None, None, None,
                      "C2", reason)  # fmt: skip
    if event == "continuation" and record.get("status") in CONTINUATION_ROWS:
        label = f"Continuation {record['status']}"
        return _plain(time, "continuation", label, None, None, None, None, None,
                      reason or record.get("ended"))  # fmt: skip
    if event == TAKEOVER:
        return _takeover_row(time, side, record)
    if event in ("close all", "close"):
        label = "Close-all" if event == "close all" else "Close"
        return _plain(time, "close", label, side, None, None, None, None, reason)
    if event == "trade closed":
        if trade is not None:
            trade.closed = True
        return _plain(time, "closed", "Trade closed", side, None, None, None, None, reason)
    return None


TAKEOVER_LABELS = {
    TAKEN_OVER: "Taken over",
    "move": "Owner moved the {role}",
    "cancel": "Owner cancelled a target",
    "flatten": "Owner flattened",
    "reason": "Owner's reason",
}
"""The Detail page's row of each `takeover` line (PRD E9)."""


def _takeover_row(time: datetime, side: str | None, record: dict[str, Any]) -> JournalEventData:
    action = str(record.get("action"))
    label = TAKEOVER_LABELS.get(action, f"Takeover {action}").format(
        role=record.get("role") or "order"
    )
    why = [str(x) for x in (record.get("reason"), record.get("note")) if x]
    return _plain(
        time,
        "takeover",
        label,
        side,
        _float(record.get("price")),
        _float(record.get("amount")),
        _float(record.get("price")) if record.get("role") == "stop" else None,
        None,
        " · ".join(why) or None,
    )


def _follow(record: dict[str, Any], trade: _Trade) -> None:
    """What a line changes in the trade: its stop, its last gate reading, its fills."""
    event = record.get("event")
    if event == TAKEOVER and record.get("action") == TAKEN_OVER:
        trade.taken_over = record
    if event == "fill":
        amount, price = float(record["amount"]), float(record["price"])
        at = parse_time(record.get("fill_time") or record["time"])
        (trade.entries if record.get("kind") == "entry" else trade.exits).append(
            (amount, price, at)
        )
        trade.fills.append(record)
    elif event == "filled" and record.get("stop") is not None:
        trade.stop = float(record["stop"])
    elif event == "stop" and "old" in record:
        trade.stop = float(record["new"])
    elif event == "stop" and "trigger" not in record and record.get("stop") is not None:
        trade.stop = float(record["stop"])
    if event in ("slice", "moved", "gate") and record.get("gate") is not None:
        trade.gate = {k: record.get(k) for k in GATE_FIELDS}
        if event == "gate":
            trade.gate["gate_reason"] = str(record.get("reason", "")).removeprefix("flow gate ")


def _mark(
    record: dict[str, Any], trade: _Trade | None, decisions: dict[datetime, dict[str, Any]]
) -> JournalEventData | None:
    kind = record.get("kind")
    if kind not in ("signal", "entry", "exit"):
        return None  # the resting stops' line: the stop rows say it
    time = parse_time(record["mark_time"])
    price = _float(record.get("price"))
    amount = _float(record.get("amount"))
    side = _side(record.get("side"))
    raw = record.get("evidence")
    journaled: dict[str, Any] = raw if isinstance(raw, dict) else {}
    found: dict[str, Any] = {}
    if kind == "signal":
        found.update(_snapshot(decisions.get(time), side))
    elif trade is not None:
        decided = decisions.get(trade.decided_at)
        found.update(_snapshot(decided, side))
        found.pop("close", None)  # the decision's close is the signal's, not this fill's
        found.pop("candle_time", None)
    if trade is not None:
        if trade.b is None and journaled.get("b"):
            trade.b = float(journaled["b"])
        found.update(_trade_evidence(trade))
        if "gate" not in journaled:
            found.update({k: v for k, v in trade.gate.items() if v is not None})
            if trade.gate.get("our_volume") is not None:
                found["net_volume"] = round(
                    float(trade.gate["our_volume"]) - float(trade.gate["their_volume"]), 2
                )
    found.update({k: v for k, v in journaled.items() if k in EVIDENCE_FIELDS})
    evidence = JournalEvidence(**found) if found else None
    stop = trade.stop if trade is not None and kind != "exit" else None
    return JournalEventData(
        time=time,
        kind=kind,
        label=str(record["label"]),
        side=side,
        price=price,
        amount_usd=amount,
        amount_btc=_btc(amount, price),
        stop=stop,
        rule=trade.rule if trade is not None and kind == "signal" else None,
        reason=record.get("reason"),
        evidence=evidence,
    )


def _snapshot(decision: dict[str, Any] | None, side: str | None) -> dict[str, Any]:
    """The 5-minute decision line's evidence: its close, the range its rule used, the regime."""
    if decision is None:
        return {}
    snap = decision.get("snapshot") or {}
    out: dict[str, Any] = {
        "candle_time": decision.get("time"),
        "close": snap.get("close"),
        "regime": snap.get("regime"),
        "flip": snap.get("flip"),
    }
    name = "put" if side == "buy" else "call"
    bounds = snap.get(f"{name}_range")
    if bounds:
        out.update(range_side=name, range_low=bounds[0], range_high=bounds[1])
    return out


def _trade_evidence(trade: _Trade) -> dict[str, Any]:
    out: dict[str, Any] = {
        "range_low": trade.range_low,
        "range_high": trade.range_high,
        "range_side": "put" if trade.side == "buy" else "call",
        "stop": trade.stop,
        "stop_reason": trade.stop_reason,
        "edge": trade.edge,
    }
    if trade.zone is not None:
        out.update(zone_low=trade.zone[0], zone_high=trade.zone[1])
    out.update(stop_basis(trade.stop_reason, trade.decided_at))
    return out


def stop_basis(reason: str | None, decided_at: datetime) -> dict[str, Any]:
    """Why the trade's stop is where it is: at a 5-minute swing (and the swing's pivot candle's
    start, the last such time before the decision), at the edge, or another rule's."""
    if not reason:
        return {}
    if EDGE_STOP in reason:
        return {"stop_basis": "edge"}
    found = SWING_STOP.search(reason)
    if found is None:
        return {"stop_basis": "other"}
    hour, minute = int(found.group(1)), int(found.group(2))
    at = decided_at.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if at > decided_at:  # a swing from before 00:00 UTC
        at -= timedelta(days=1)
    return {"stop_basis": "swing", "stop_swing_time": at}


def _plain(
    time: datetime,
    kind: JournalRowKind,
    label: str,
    side: str | None,
    price: float | None,
    amount: float | None,
    stop: float | None,
    rule: str | None,
    reason: Any,
) -> JournalEventData:
    return JournalEventData(
        time=time,
        kind=kind,
        label=label,
        side=_side(side),
        price=price,
        amount_usd=amount,
        amount_btc=_btc(amount, price),
        stop=stop,
        rule=None if rule is None else str(rule),
        reason=None if reason is None else str(reason),
        evidence=None,
    )


def _btc(amount: float | None, price: float | None) -> float | None:
    """USD ÷ price: the inverse perpetual's amount in BTC at that price."""
    if amount is None or not price:
        return None
    return round(amount / price, 6)


def _side(value: Any) -> Any:
    return value if value in ("buy", "sell") else None


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _time(record: dict[str, Any]) -> datetime | None:
    text = record.get("time")
    if not isinstance(text, str):
        return None
    try:
        return parse_time(text).astimezone(UTC)
    except ValueError:
        return None
