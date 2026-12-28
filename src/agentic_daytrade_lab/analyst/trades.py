"""The closed trades of a period, read from the bot's journal (read only) for the statistics.

**Live trades** are folded from the lines the bot writes (`bot/journal.py`):

| Line                  | What the analyst takes                                                 |
|-----------------------|------------------------------------------------------------------------|
| a decision (no event) | the gamma regime at that 5-minute close (`snapshot.regime`)            |
| `trade`               | side, rule (the setup), decision time, the initial stop (R's risk)     |
| `exit order`          | each exit label's step (1-4 the ladder, 5 the runner)                   |
| `fill`                | entries, exit steps (`close`) and protective stops (`stop`)             |
| `trade closed`        | the trade is flat: it counts on that day; `mae_r` and `mfe_r` if there |
| `mark`, `close`...    | the lines a narrative may cite (`lines`)                                |

The setup is the rule: "continuation pullback" or "trend continuation" is **continuation**,
anything else (close inside, rejection) the **wall range**. The result in BTC is the Detail
page's (`journal_day.figures`): each closing fill's amount x (1/average entry - 1/price), signed
by the side, **net of fees** (#215): every fill's fee, entries and exits, the exchange's when the
`fill` line carries it, else the taker rate (maker on an "M" fill) x amount / price
(`bot.journal.fill_fee`). **R** is that net result over the risk to the initial stop, Σ amount x
|1/entry - 1/stop|. A stop's or the runner's share is net of its own fills' fees.
A **stop** is a protective stop's fill; once step 4 has filled, a stop fill is the **runner's**
trailing stop, and so is a step 5 fill.

**Taken-over trades** (PRD E9, decision 2026-12-28): a live trade the owner took over from the
bot (its `takeover` `taken over` line) stays a live trade of the bot's book and counts in every
result here, as before; `ClosedTrade.taken_over_at` (and the analyst's `AnalystTrade` row) names
it, so a study can split "finished by the bot" from "taken over". No result changes by default.

**Test trades** (#227, PRD C12: lines with `mode: "test"`) are left out: they count in no
result. Their `trade` line is skipped, so none of their later lines is folded.

**Shadow trades** (#178: the defended-level setup in shadow mode, never an order; #204: the
sweep reclaim, `setup` "sweep reclaim") are lines with `"shadow": true` or an event starting with
"shadow". The contract the analyst reads:

    {"event": "shadow signal", "shadow": true, "trade": "D-0193", "setup": "defended level",
     "side": "buy", "score": 72, "reason": "...", "regime": "positive", "time": "..."}
    {"event": "shadow entry", "shadow": true, "trade": "D-0193", "side": "buy",
     "price": 45210.5, "stop": 45180.0, "time": "..."}
    {"event": "shadow exit", "shadow": true, "trade": "D-0193", "exit": "partial", "price": ...,
     "r": 1.0, "pnl_btc": 0.00004, "final": false, "mae_r": 0.3, "mfe_r": 2.1, "time": "..."}

A sweep reclaim's lines carry `"setup": "sweep reclaim"` on every line; its signal adds a `sweep`
object (the extremes swept, how far beyond in bp, the reclaim's close and aggression, the day's %
and sigma at the sweep) and its exits are the E4 §6 ladder's: `exit 1`...`exit 4`, `break-even
stop`, `stop`, `no breakout`, and the runner's (`runner trail stop`, `runner target`, `runner max
time`). Its ids start with "W-" (a defended level's with "S-").

A shadow trade's result is the sum of its exits' `r` and `pnl_btc` (`btc` is read too); it
is closed at an exit with `final` (or `closed`) true, or `remaining` 0, or, when its exits say
none of these, at its last exit. Its `exit` is the last exit's `exit` (or `kind`); an exit whose
word holds "stop" counts as a stop, "runner" as the runner. Unknown fields are ignored.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.journal import (
    TAKEN_OVER,
    TAKEOVER,
    TEST_MODE,
    BotJournal,
    fill_fee,
    parse_time,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig

log = logging.getLogger(__name__)

EPSILON = 1e-12
RUNNER_STEP = 5
LAST_LEVEL_STEP = 4
CONTINUATION_RULES = frozenset({"continuation pullback", "trend continuation"})
WALL_RANGE = "wall range"
CONTINUATION = "continuation"
DEFENDED_LEVEL = "defended level"
SESSIONS = ("Asia", "Europe", "US")
TAKER_FEE = ConstitutionConfig().taker_fee
"""The rate a fill journaled without the exchange's fee (before #215) is estimated with."""
MAX_LINES = 8
"""Journal lines kept per trade for the narrative: enough to say why, short enough to send."""


def session_of(when: datetime) -> str:
    """The session by the UTC hour, as the studies cut it: Asia 00-08, Europe 08-13, US 13-24."""
    hour = when.astimezone(UTC).hour
    if hour < 8:
        return "Asia"
    if hour < 13:
        return "Europe"
    return "US"


def day_type_of(when: datetime) -> str:
    return "weekend" if when.astimezone(UTC).weekday() >= 5 else "weekday"


def setup_of(rule: str | None) -> str:
    return CONTINUATION if rule in CONTINUATION_RULES else WALL_RANGE


@dataclass
class ClosedTrade:
    """One closed trade as the statistics count it."""

    trade_id: str
    source: str  # "live" or "shadow"
    setup: str
    side: str
    decided_at: datetime
    closed_at: datetime
    regime: str
    pnl_btc: float
    """Net of fees (#215): a live trade's gross less its fills' fees; a shadow's as it says."""
    r: float | None
    exit: str
    fees_btc: float = 0.0
    stops_btc: float = 0.0
    stops: int = 0
    runner_btc: float = 0.0
    runner: bool = False
    mae_r: float | None = None
    mfe_r: float | None = None
    lines: list[str] = field(default_factory=list)
    taken_over_at: datetime | None = None
    """PRD E9: when the owner took the live trade over (None: the bot finished it)."""

    @property
    def session(self) -> str:
        return session_of(self.decided_at)

    @property
    def day_type(self) -> str:
        return day_type_of(self.decided_at)


@dataclass
class _Fill:
    amount: float
    price: float
    at: datetime
    label: str
    kind: str
    fee: float = 0.0
    """In the coin: the exchange's, or estimated (`fill_fee`)."""


@dataclass
class _Live:
    number: int
    side: str
    rule: str | None
    decided_at: datetime
    stop: float | None
    fills: list[_Fill] = field(default_factory=list)
    steps: dict[str, int] = field(default_factory=dict)
    closed_at: datetime | None = None
    mae_r: float | None = None
    mfe_r: float | None = None
    lines: list[str] = field(default_factory=list)
    taken_over_at: datetime | None = None


@dataclass
class _Shadow:
    key: str
    setup: str = DEFENDED_LEVEL
    side: str | None = None
    regime: str | None = None
    decided_at: datetime | None = None
    exits: list[dict[str, Any]] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)


def read_trades(journal_root: Path, asset: str, first: date, last: date) -> list[ClosedTrade]:
    """The live and shadow trades closed from `first` to `last` (UTC days), by close time.

    The day before `first` is read too (a trade decided before 00:00 UTC that closes on
    `first`), and up to a week before for a trade carried over longer (C8)."""
    journal = BotJournal(journal_root, asset)
    decisions: dict[datetime, str] = {}
    live: dict[int, _Live] = {}
    shadow: dict[str, _Shadow] = {}
    for n in range((last - first).days + 8):
        day = first - timedelta(days=7) + timedelta(days=n)
        for record in journal.lines(day):
            try:
                _fold(record, decisions, live, shadow)
            except (KeyError, TypeError, ValueError) as error:
                log.warning("analyst: skipped a journal line it cannot read (%s)", error)
    out: list[ClosedTrade] = []
    for trade in live.values():
        closed = _live_closed(trade, decisions)
        if closed is not None and first <= closed.closed_at.date() <= last:
            out.append(closed)
    for each in shadow.values():
        closed = _shadow_closed(each)
        if closed is not None and first <= closed.closed_at.date() <= last:
            out.append(closed)
    return sorted(out, key=lambda t: (t.closed_at, t.trade_id))


# --- folding the lines ----------------------------------------------------------------------------


def _fold(
    record: dict[str, Any],
    decisions: dict[datetime, str],
    live: dict[int, _Live],
    shadow: dict[str, _Shadow],
) -> None:
    event = record.get("event")
    if event is None and "decision" in record:
        snap = record.get("snapshot") or {}
        if isinstance(record.get("time"), str):
            decisions[parse_time(record["time"])] = str(snap.get("regime") or "unknown")
        return
    if record.get("shadow") is True or str(event or "").startswith("shadow"):
        _fold_shadow(record, shadow)
        return
    number = record.get("trade")
    if event == "trade" and isinstance(number, int):
        if record.get("mode") == TEST_MODE:
            return  # a test trade (#227): in no result
        new = _Live(
            number=number,
            side=str(record["direction"]),
            rule=record.get("rule"),
            decided_at=parse_time(record["decided_at"]),
            stop=_float(record.get("stop")),
        )
        live[number] = new
        stop = record.get("stop_reason") or "stop not journaled"
        rule = f"trade {record['direction']}, rule {record.get('rule')}"
        new.lines.append(_line(record, f"{rule}: {record.get('reason')}; {stop}"))
        return
    trade = live.get(number) if isinstance(number, int) else None
    if trade is None:
        return
    if event == "exit order" and isinstance(record.get("step"), int):
        trade.steps[str(record["label"])] = int(record["step"])
    elif event == "fill":
        at = parse_time(record.get("fill_time") or record["time"])
        kind = str(record.get("kind"))
        trade.fills.append(
            _Fill(
                float(record["amount"]),
                float(record["price"]),
                at,
                str(record["label"]),
                kind,
                fill_fee(record, TAKER_FEE).coin,
            )
        )
    elif event == "slice" and trade.stop is None and record.get("stop") is not None:
        trade.stop = float(record["stop"])  # a line from before the trade's stop was journaled
    elif event == "trade closed":
        trade.closed_at = parse_time(record["time"])
        trade.mae_r = _float(record.get("mae_r"))
        trade.mfe_r = _float(record.get("mfe_r"))
        trade.lines.append(_line(record, f"trade closed: {record.get('reason')}"))
    elif event == "mark" and record.get("kind") in ("signal", "exit"):
        when = parse_time(record.get("mark_time") or record["time"])
        what = f"{record.get('label')} at {record.get('price')}"
        if record.get("reason"):
            what += f": {record['reason']}"
        trade.lines.append(_line(record, what, when))
    elif event in ("close", "close all"):
        trade.lines.append(_line(record, f"{event}: {record.get('reason')}"))
    elif event == TAKEOVER and record.get("action") == TAKEN_OVER:
        trade.taken_over_at = parse_time(record["time"])
        why = " · ".join(str(x) for x in (record.get("reason"), record.get("note")) if x)
        trade.lines.append(
            _line(record, f"taken over by the owner at {record.get('price')}: {why}")
        )


def _fold_shadow(record: dict[str, Any], shadow: dict[str, _Shadow]) -> None:
    key = record.get("trade", record.get("id", record.get("shadow_id")))
    if key is None:
        return
    trade = shadow.setdefault(str(key), _Shadow(str(key)))
    event = str(record.get("event") or "")
    when = parse_time(record["time"])
    if record.get("setup"):
        trade.setup = str(record["setup"])
    side = record.get("side") or record.get("direction")
    if side in ("buy", "long"):
        trade.side = "buy"
    elif side in ("sell", "short"):
        trade.side = "sell"
    if record.get("regime"):
        trade.regime = str(record["regime"])
    if event.endswith("signal"):
        trade.lines.append(
            _line(record, f"shadow signal, score {record.get('score')}: {record.get('reason')}")
        )
    elif event.endswith("entry"):
        trade.decided_at = when
        trade.lines.append(
            _line(record, f"shadow entry at {record.get('price')}, stop {record.get('stop')}")
        )
    elif event.endswith("exit"):
        trade.exits.append(record)
        word = record.get("exit") or record.get("kind") or "exit"
        trade.lines.append(
            _line(record, f"shadow exit ({word}) at {record.get('price')}, {record.get('r')} R")
        )
    if trade.decided_at is None and event.endswith("signal"):
        trade.decided_at = when


# --- closing them ---------------------------------------------------------------------------------


def _live_closed(trade: _Live, decisions: dict[datetime, str]) -> ClosedTrade | None:
    entries = [f for f in trade.fills if f.kind == "entry"]
    exits = sorted((f for f in trade.fills if f.kind != "entry"), key=lambda f: f.at)
    if trade.closed_at is None or not entries or not exits:
        return None  # open, or never filled: nothing to count
    filled = sum(f.amount for f in entries)
    coins = sum(f.amount / f.price for f in entries)
    average = filled / coins
    sign = 1.0 if trade.side == "buy" else -1.0

    def pnl(fill: _Fill) -> float:
        return sign * fill.amount * (1 / average - 1 / fill.price) - fill.fee

    fees = sum(f.fee for f in trade.fills)
    total = -sum(f.fee for f in entries)
    stops_btc = runner_btc = 0.0
    stops = 0
    runner = False
    level_done = False
    how = "close"
    for fill in exits:
        result = pnl(fill)
        total += result
        step = trade.steps.get(fill.label)
        if fill.kind == "stop" and level_done:
            runner_btc += result
            runner = True
            how = "runner"
        elif fill.kind == "stop":
            stops_btc += result
            stops += 1
            how = "stop"
        elif step == RUNNER_STEP:
            runner_btc += result
            runner = True
            how = "runner"
        elif step is not None:
            how = "target"
        else:
            how = "close"
        if step is not None and step >= LAST_LEVEL_STEP:
            level_done = True
    risk = None
    if trade.stop is not None:
        risk = abs(coins - filled / trade.stop)
    r = total / risk if risk is not None and risk > EPSILON else None
    return ClosedTrade(
        trade_id=str(trade.number),
        source="live",
        setup=setup_of(trade.rule),
        side=trade.side,
        decided_at=trade.decided_at,
        closed_at=trade.closed_at,
        regime=decisions.get(trade.decided_at, "unknown"),
        pnl_btc=total,
        r=r,
        exit=how,
        fees_btc=fees,
        stops_btc=stops_btc,
        stops=stops,
        runner_btc=runner_btc,
        runner=runner,
        mae_r=trade.mae_r,
        mfe_r=trade.mfe_r,
        lines=_keep(trade.lines),
        taken_over_at=trade.taken_over_at,
    )


def _shadow_closed(trade: _Shadow) -> ClosedTrade | None:
    if not trade.exits or trade.side is None:
        return None
    exits = sorted(trade.exits, key=lambda e: parse_time(e["time"]))
    said = [e for e in exits if any(k in e for k in ("final", "closed", "remaining"))]
    if said:
        ends = [e for e in said if _is_final(e)]
        if not ends:
            return None  # still open
        last = ends[-1]
        exits = [e for e in exits if parse_time(e["time"]) <= parse_time(last["time"])]
    else:
        last = exits[-1]
    total = r_total = stops_btc = runner_btc = 0.0
    stops = 0
    runner = False
    have_r = True
    mae = mfe = None
    for each in exits:
        btc = _float(each.get("pnl_btc", each.get("btc"))) or 0.0
        r = _float(each.get("r"))
        total += btc
        if r is None:
            have_r = False
        else:
            r_total += r
        word = str(each.get("exit") or each.get("kind") or "").lower()
        if "runner" in word:
            runner_btc += btc
            runner = True
        elif "stop" in word:
            stops_btc += btc
            stops += 1
        mae = _float(each.get("mae_r")) if each.get("mae_r") is not None else mae
        mfe = _float(each.get("mfe_r")) if each.get("mfe_r") is not None else mfe
    closed_at = parse_time(last["time"])
    return ClosedTrade(
        trade_id=trade.key,
        source="shadow",
        setup=trade.setup,
        side=trade.side,
        decided_at=trade.decided_at or parse_time(exits[0]["time"]),
        closed_at=closed_at,
        regime=trade.regime or "unknown",
        pnl_btc=total,
        r=r_total if have_r else None,
        exit=str(last.get("exit") or last.get("kind") or "shadow"),
        stops_btc=stops_btc,
        stops=stops,
        runner_btc=runner_btc,
        runner=runner,
        mae_r=mae,
        mfe_r=mfe,
        lines=_keep(trade.lines),
    )


def _is_final(record: dict[str, Any]) -> bool:
    if record.get("final") is True or record.get("closed") is True:
        return True
    remaining = record.get("remaining")
    return remaining is not None and abs(float(remaining)) < EPSILON


def _keep(lines: list[str]) -> list[str]:
    """The first lines (the decision and the entry) and the last (how it ended), in time order."""
    ordered = sorted(lines)
    if len(ordered) <= MAX_LINES:
        return ordered
    return ordered[:3] + ordered[-(MAX_LINES - 3) :]


def _line(record: dict[str, Any], what: str, when: datetime | None = None) -> str:
    at = when or parse_time(record["time"])
    return f"{at:%Y-%m-%d %H:%M:%S} UTC {what}"


def _float(value: Any) -> float | None:
    return None if value is None else float(value)
