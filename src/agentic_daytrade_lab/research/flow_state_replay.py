"""The flow state replayed over recorded days (#325, research): the same states as the bot's
shadow, for the calibration study (E5 M3).

`replay` feeds seconds to the one `trading.flow_state.FlowStateTracker` the bot and the monitor
use, and keeps each confirmed change of state per direction. The seconds come from one of:

- **recorded**: the flow recorder's per-second rows (`FlowStore.read_features`) under a copy of
  the recorder's `data/` (`--data-root`), with the DOM (added, pulled, absorption);
- **store**: the research store's 1 s bars (`source=deribit-perp-1s`, `adl-research trades-1s`):
  the aggression and the last trade's price, **no DOM** (the DOM parts read as missing);
- **trades**: Deribit's public trades for the window only, fetched now (public market data, no
  key, nothing personal sent), turned into the same 1 s seconds: no DOM either.

A second with no trade has zero aggression (nothing traded: a fact, not a fill) and the last
trade's price; a second before the window's first trade has no price and reads as missing.

`adl-research flow-state` prints the timeline: for a trade (from its journal, or the monitor's
read-only `GET /api/trade-review` on 127.0.0.1), each change of the trade side's state between
its decision and its close, its entries and stops, and the state read at each of them, with the
risk/return left from the targets and the stop journaled by then; for a day, both directions'
changes. Times in BRT (UTC-3) for the owner.
"""

import json
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.monitor.schema import TradeReview
from agentic_daytrade_lab.research.second_flow import read_day
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.flow_state import (
    DEFAULT_FLOW_STATE,
    SECOND,
    FlowState,
    FlowStateSettings,
    FlowStateTracker,
    RiskReturn,
    Second,
    missing,
    risk_return,
    second_from_row,
)

BRT = timezone(timedelta(hours=-3))
WARM = timedelta(seconds=120)
"""Seconds read before the decision: the 30 s window full, the state confirmed, by then."""
AFTER = timedelta(seconds=30)
INSTRUMENT = "BTC-PERPETUAL"
Levels = Callable[[datetime], tuple[tuple[float, ...], float | None]]


# --- the seconds ---------------------------------------------------------------------------------


def seconds_from_recorded(
    root: Path, start: datetime, end: datetime, instrument: str = INSTRUMENT
) -> list[Second]:
    """The recorder's rows in [start, end) under a copy of its `data/` folder."""
    return [second_from_row(r) for r in FlowStore(root).read_features(instrument, start, end)]


def seconds_from_trades(trades: Iterable[Trade], start: datetime, end: datetime) -> list[Second]:
    """1 s seconds in [start, end) from the book's trades (block trades and combo legs left out,
    as in the candles): each side's aggression and the last trade's price at the second's end."""
    by_second: dict[datetime, list[Trade]] = {}
    for t in trades:
        if not t.off_book and start <= t.time < end:
            by_second.setdefault(t.time.replace(microsecond=0), []).append(t)
    out: list[Second] = []
    price: float | None = None
    t0 = start.replace(microsecond=0)
    for k in range(int((end - t0) / SECOND)):
        second = t0 + k * SECOND
        prints = sorted(by_second.get(second, []), key=lambda x: (x.time, x.seq))
        buy = sum(p.amount for p in prints if p.side is Side.BUY)
        sell = sum(p.amount for p in prints if p.side is not Side.BUY)
        if prints:
            price = prints[-1].price
        out.append(Second(second, buy, sell, price) if price is not None else missing(second))
    return out


def seconds_from_store(root: Path, start: datetime, end: datetime) -> list[Second]:
    """The research store's 1 s bars in [start, end), day by day (no DOM)."""
    out: list[Second] = []
    day = start.date()
    while day <= (end - SECOND).date():
        bars = read_day(root, day)
        day += timedelta(days=1)
        if bars is None:
            continue
        lo, hi = int(start.timestamp()), int(end.timestamp())
        for i in range(len(bars)):
            t = int(bars.t[i])
            if lo <= t < hi:
                out.append(
                    Second(
                        datetime.fromtimestamp(t, UTC),
                        float(bars.buy[i]),
                        float(bars.sell[i]),
                        float(bars.c[i]),
                    )
                )
    return out


# --- the replay ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """One confirmed change of a direction's state, at the end of the second that made it."""

    state: FlowState
    previous: str | None
    price: float | None
    risk: RiskReturn | None


@dataclass(frozen=True)
class Replay:
    changes: tuple[Change, ...]
    states: dict[datetime, dict[Direction, FlowState | None]]
    """Every second's confirmed state per direction, by the second's end."""
    prices: dict[datetime, float | None]


def replay(
    seconds: Iterable[Second],
    directions: Sequence[Direction] = ("buy", "sell"),
    settings: FlowStateSettings = DEFAULT_FLOW_STATE,
    levels: Levels | None = None,
) -> Replay:
    """The states over `seconds` (oldest first), as the bot's shadow would read them second by
    second, with each change's risk/return from `levels` (the targets and the stop known then)."""
    tracker = FlowStateTracker(settings)
    last: dict[Direction, str | None] = {d: None for d in directions}
    changes: list[Change] = []
    states: dict[datetime, dict[Direction, FlowState | None]] = {}
    prices: dict[datetime, float | None] = {}
    for second in seconds:
        tracker.add(second)
        states[second.end] = {d: tracker.state(d) for d in directions}
        prices[second.end] = second.price
        for d in directions:
            state = states[second.end][d]
            if state is None or state.state == last[d]:
                continue
            risk = None
            if levels is not None and second.price is not None:
                targets, stop = levels(second.end)
                risk = risk_return(second.price, d, targets, stop)
            changes.append(Change(state, last[d], second.price, risk))
            last[d] = state.state
    return Replay(tuple(changes), states, prices)


# --- a trade -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TradeSpec:
    trade: str
    direction: Direction
    start: datetime  # the decision (or the first fill)
    end: datetime  # its close (or the last fill)
    review: TradeReview


def trade_spec(review: TradeReview) -> TradeSpec:
    if review.side is None:
        raise ValueError(f"trade {review.trade_id}: no side in the journal")
    start = review.decided_at or review.first_fill
    end = review.closed_at or review.last_fill
    if start is None or end is None:
        raise ValueError(f"trade {review.trade_id}: no decision or no close in the journal")
    return TradeSpec(review.trade_id, review.side, start, end, review)


def review_from_monitor(base: str, trade: str, day: str) -> TradeReview:
    """The trade as the running monitor serves it (`GET /api/trade-review`), on this machine."""
    host = urllib.parse.urlparse(base).hostname
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("--monitor: only the local monitor (127.0.0.1)")
    query = urllib.parse.urlencode({"trade": trade, "date": day})
    with urllib.request.urlopen(f"{base}/api/trade-review?{query}", timeout=10) as answer:
        return TradeReview.model_validate(json.loads(answer.read()))


def levels_of(review: TradeReview) -> Levels:
    """The resting targets and the stop as journaled by a time: each exit label's last place or
    move (a cancel or a fill removes it), the last stop mark's price."""

    def at(t: datetime) -> tuple[tuple[float, ...], float | None]:
        targets: dict[str, float] = {}
        for change in review.targets:
            if change.time > t:
                break
            if change.action in ("place", "move") and change.price is not None:
                targets[change.label] = change.price
            elif change.action in ("cancel", "fill"):
                targets.pop(change.label, None)
        stop = None
        for event in review.events:
            if event.time > t:
                break
            if event.kind == "stop" and event.price is not None:
                stop = event.price
        return tuple(targets.values()), stop

    return at


def brt(t: datetime) -> str:
    return t.astimezone(BRT).strftime("%H:%M:%S")


def state_at(result: Replay, t: datetime, direction: Direction) -> FlowState | None:
    """The confirmed state of the last second that ended at or before `t`."""
    ends = [e for e in result.states if e <= t]
    return result.states[max(ends)][direction] if ends else None


def _short(state: FlowState | None) -> str:
    if state is None:
        return "no reading (missing flow)"
    head = f"{state.state} ({state.score:+.2f})"
    return head + ": " + "; ".join(state.evidence)


def _risk(risk: RiskReturn | None) -> str:
    if risk is None:
        return ""
    ratio = risk.ratio
    parts = [
        f"target {risk.target:g}" if risk.target is not None else "no target ahead",
        f"stop {risk.stop:g}" if risk.stop is not None else "no stop",
        f"rr {ratio:.2f}" if ratio is not None else "rr n/a",
    ]
    return " [" + ", ".join(parts) + "]"


def trade_timeline(spec: TradeSpec, result: Replay, source: str) -> str:
    """The trade side's state changes from its decision to its close, its events, and the state
    read at each event (the stop above all)."""
    r = spec.review
    lines = [
        f"trade {spec.trade} {'short' if spec.direction == 'sell' else 'long'} "
        f"{brt(spec.start)}-{brt(spec.end)} BRT {spec.start.astimezone(BRT):%d/%m} "
        f"({r.reason or 'no reason'}); flow: {source}",
    ]
    rows: list[tuple[datetime, int, str]] = []
    for c in result.changes:
        if (
            c.state.direction != spec.direction
            or not spec.start - WARM / 4 <= c.state.at <= spec.end
        ):
            continue
        price = "" if c.price is None else f" @ {c.price:,.1f}"
        rows.append(
            (c.state.at, 1, f"  {brt(c.state.at)}  STATE {c.previous or '-'} -> "
             f"{_short(c.state)}{price}{_risk(c.risk)}")
        )  # fmt: skip
    for e in r.events:
        if e.side != spec.direction and e.kind != "stop":
            continue
        at_event = state_at(result, e.time, spec.direction)
        price = "" if e.price is None else f" {e.price:,.1f}"
        label = f"{e.kind} {e.label}{price}"
        rows.append(
            (e.time, 0, f"  {brt(e.time)}  {label:<22} state then: "
             f"{at_event.state if at_event else 'none'}")
        )  # fmt: skip
    for _, _, text in sorted(rows):
        lines.append(text)
    final = state_at(result, spec.end, spec.direction)
    lines.append(f"  before the close ({brt(spec.end)}): {_short(final)}")
    return "\n".join(lines)


def day_timeline(day_start: datetime, result: Replay, source: str) -> str:
    lines = [f"flow state changes on {day_start:%Y-%m-%d} (BRT times); flow: {source}"]
    for c in result.changes:
        price = "" if c.price is None else f" @ {c.price:,.1f}"
        lines.append(
            f"  {brt(c.state.at)}  {c.state.direction:<4} {c.previous or '-'} -> "
            f"{_short(c.state)}{price}"
        )
    return "\n".join(lines)


# --- the command ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """Where the seconds come from: the recorder's copy, the public trades, or the store."""

    data_root: Path | None = None
    fetch_trades: bool = False
    store_root: Path | None = None

    @property
    def name(self) -> str:
        if self.data_root is not None:
            return f"recorded rows under {self.data_root} (with the DOM)"
        if self.fetch_trades:
            return "Deribit public trades, 1 s (no DOM)"
        return f"research store 1 s bars under {self.store_root} (no DOM)"

    def seconds(self, start: datetime, end: datetime) -> list[Second]:
        if self.data_root is not None:
            return seconds_from_recorded(self.data_root, start, end)
        if self.fetch_trades:
            from agentic_daytrade_lab.data.deribit import DeribitPublic  # network: only here

            trades = list(DeribitPublic(min_interval=0.2).trades(INSTRUMENT, start, end))
            return seconds_from_trades(trades, start, end)
        if self.store_root is None:
            raise ValueError("no flow source: --data-root, --fetch-trades or a research store")
        return seconds_from_store(self.store_root, start, end)


def run(
    trades: Sequence[str],
    day: str,
    source: Source,
    journal_root: Path | None = None,
    monitor: str | None = None,
    now: datetime | None = None,
) -> str:
    """The timeline text for `trades` (closed on `day`, UTC), or for the whole `day`."""
    if not trades:
        start = datetime.fromisoformat(day).replace(tzinfo=UTC)
        end = min(start + timedelta(days=1), now or start + timedelta(days=1))
        result = replay(source.seconds(start, end))
        return day_timeline(start, result, source.name)
    out = []
    for trade in trades:
        if journal_root is not None:
            from agentic_daytrade_lab.bot.journal import BotJournal
            from agentic_daytrade_lab.monitor.trade_review import TradeReviewReader

            reader = TradeReviewReader(BotJournal(journal_root, "BTC"))
            review = reader.read(
                trade, datetime.fromisoformat(day).date(), now or datetime.now(UTC)
            )
        elif monitor is not None:
            review = review_from_monitor(monitor, trade, day)
        else:
            raise ValueError("a trade needs --journal-root or --monitor")
        spec = trade_spec(review)
        seconds = source.seconds(spec.start - WARM, spec.end + AFTER)
        result = replay(seconds, (spec.direction,), levels=levels_of(review))
        out.append(trade_timeline(spec, result, source.name))
    return "\n\n".join(out)
