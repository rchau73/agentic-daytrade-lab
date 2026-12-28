"""Flow features every second: Times & Trades aggression read together with the DOM (#20).

Every entry tranche needs a flow confirmation no older than 1.5 s (C10). This module measures the
flow; the confirmation rule itself is calibrated later (E5 M3).

- **Times & Trades:** buy and sell aggressor volume, their delta, CVD since 00:00 UTC, the slope
  of the delta over the last 5, 15 and 30 seconds, and large prints (at or above the 99th
  percentile of the last hour's trade sizes).
- **DOM** (Deribit's `book.{instrument}.100ms`): resting size at the best 10 levels per side,
  liquidity added and pulled per side, and absorption: aggressor volume traded at a level whose
  resting size did not drop.

Everything here is pure: no clock, no I/O. `FlowEngine` is fed events in order and asked for the
seconds that closed by `now`; `flow_features` runs the same engine over a batch, so a backtest
gets exactly the rows the live recorder wrote.
"""

import bisect
import heapq
import json
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pyarrow as pa

from agentic_daytrade_lab.data.candles import Side, Trade, bucket_start
from agentic_daytrade_lab.data.deribit import from_ms, parse_trade

SECOND = timedelta(seconds=1)
DEPTH = 10  # levels per side the DOM features read
SLOPE_WINDOWS = (5, 15, 30)  # seconds
LARGE_QUANTILE = 0.99
LARGE_WINDOW = timedelta(hours=1)
LARGE_MIN_TRADES = 100
"""Below this many trades in the hour the 99th percentile is the biggest trade or close to it, so
nearly every print would look large: no threshold (and no large prints) until there are enough."""


# --- Deribit book messages -------------------------------------------------------------------


@dataclass(frozen=True)
class BookUpdate:
    """One `book.{instrument}.100ms` message: a full snapshot, or the changes since the last one.

    Each level is (price, new resting size); a deleted level has size 0.
    """

    time: datetime
    snapshot: bool
    change_id: int
    prev_change_id: int | None
    bids: tuple[tuple[float, float], ...]
    asks: tuple[tuple[float, float], ...]


def parse_book(raw: Mapping[str, Any]) -> BookUpdate:
    """Deribit sends levels as [action, price, amount], action "new", "change" or "delete"."""

    def levels(side: Sequence[Sequence[Any]]) -> tuple[tuple[float, float], ...]:
        return tuple(
            (float(price), 0.0 if action == "delete" else float(amount))
            for action, price, amount in side
        )

    snapshot = raw.get("type") == "snapshot"
    prev = raw.get("prev_change_id")
    return BookUpdate(
        time=from_ms(raw["timestamp"]),
        snapshot=snapshot,
        change_id=int(raw["change_id"]),
        prev_change_id=None if snapshot or prev is None else int(prev),
        bids=levels(raw.get("bids", [])),
        asks=levels(raw.get("asks", [])),
    )


def parse_message(channel: str, data: Any) -> list[Trade | BookUpdate]:
    """The events in one channel message: trades come in a list, a book update alone."""
    if channel.startswith("trades."):
        return [parse_trade(raw) for raw in data]
    if channel.startswith("book."):
        return [parse_book(data)]
    return []


def replay(raw: Iterable[tuple[str, str]]) -> list[Trade | BookUpdate]:
    """Events from recorded (channel, data JSON) rows, as `FlowStore.read_raw` returns them."""
    return [event for channel, text in raw for event in parse_message(channel, json.loads(text))]


# --- The per-second row ----------------------------------------------------------------------


@dataclass(frozen=True)
class FlowRow:
    """The flow in one second [time, time + 1 s).

    Volumes are in the instrument's amount (USD for Deribit's inverse perpetuals). Block trades
    and combo legs are off the book: they are in no aggression or DOM figure, as in the candles.
    When `book_ok` is False the book was not known for the whole second (not yet snapshotted, or
    a sequence gap): the DOM fields are then empty or zero and must not be read as a signal.

    Just after a restart the recorder closes live seconds at once while the day's history is
    still read in the background (#412). Until it is in, the fields that need it are None: the
    CVD (since 00:00 UTC), the large-print threshold, and the large prints and their volume.
    Everything else in the row is the live second's own and is complete.
    """

    time: datetime
    buy_volume: float
    sell_volume: float
    delta: float  # buy minus sell aggression
    cvd: float | None  # cumulative delta since 00:00 UTC; None while the history warms (#412)
    trades: int
    slope_5s: float  # least-squares slope of the delta over the last 5 s, per second
    slope_15s: float
    slope_30s: float
    large_threshold: float | None  # 99th percentile of the last hour's trade sizes
    large_prints: int | None  # None while the history warms (#412): unknown, not zero
    large_volume: float | None
    book_ok: bool
    best_bid: float | None
    best_ask: float | None
    bid_prices: tuple[float, ...]  # the best 10 bids, best first
    bid_sizes: tuple[float, ...]
    ask_prices: tuple[float, ...]
    ask_sizes: tuple[float, ...]
    bid_added: float
    bid_pulled: float  # resting size removed without a trade at its level
    ask_added: float
    ask_pulled: float
    bid_absorption: float  # sell aggression at bids that did not drop by as much
    ask_absorption: float
    late_events: int = 0  # events stamped in an earlier, already closed second (live only)

    @property
    def end(self) -> datetime:
        """When the row could first be computed: the end of its second."""
        return self.time + SECOND


FLOW_SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("buy_volume", pa.float64()),
        ("sell_volume", pa.float64()),
        ("delta", pa.float64()),
        ("cvd", pa.float64()),
        ("trades", pa.int64()),
        ("slope_5s", pa.float64()),
        ("slope_15s", pa.float64()),
        ("slope_30s", pa.float64()),
        ("large_threshold", pa.float64()),
        ("large_prints", pa.int64()),
        ("large_volume", pa.float64()),
        ("book_ok", pa.bool_()),
        ("best_bid", pa.float64()),
        ("best_ask", pa.float64()),
        ("bid_prices", pa.list_(pa.float64())),
        ("bid_sizes", pa.list_(pa.float64())),
        ("ask_prices", pa.list_(pa.float64())),
        ("ask_sizes", pa.list_(pa.float64())),
        ("bid_added", pa.float64()),
        ("bid_pulled", pa.float64()),
        ("ask_added", pa.float64()),
        ("ask_pulled", pa.float64()),
        ("bid_absorption", pa.float64()),
        ("ask_absorption", pa.float64()),
        ("late_events", pa.int64()),
    ]
)
LIST_FIELDS = ("bid_prices", "bid_sizes", "ask_prices", "ask_sizes")


CONFIRM_EVERY = timedelta(milliseconds=250)
"""How often the recorder confirms it is up to date with the exchange (C10, PRD v3.47)."""


def flow_age(confirmed: datetime | None, now: datetime) -> timedelta | None:
    """How old the flow reading is at `now` (C10, at most 1.5 s): the time since the recorder last
    confirmed it was up to date with the exchange (PRD v3.47, 2026-12-28).

    This is the value for `AccountState.data_age["flow"]`. None means no confirmation at all,
    which C10 also refuses. A quiet market with no trades is still confirmed (the book keeps
    moving); a lost connection, a book gap or a recorder behind the exchange is not. For a
    `latest.json` written before v3.47 the caller passes the last row's end instead
    (`health.latest_confirmed`).
    """
    return None if confirmed is None else now - confirmed


def confirmation(
    newest_event: datetime | None, last_end: datetime | None, book_ok: bool, now: datetime
) -> datetime | None:
    """Up to when the recorder is known to be up to date with the exchange, or None (C10, v3.47).

    It is the exchange's timestamp of the newest message read, so the age counts from what the
    exchange last said: a stream that stalls (a lost connection, or the recorder behind on its
    messages) goes stale exactly C10's limit (1.5 s) after its last message. Not confirmed
    while the book is not known (a sequence gap, until the next snapshot) or before the first
    row. Capped at the next row's due end, so a ticker that stops closing seconds goes stale
    too, and at `now`, so a clock a few ms behind the exchange never gives a time in the future.
    """
    if newest_event is None or last_end is None or not book_ok:
        return None
    return min(newest_event, last_end + SECOND, now)


def aggression_slope(deltas: Sequence[float]) -> float:
    """Least-squares slope of per-second deltas: > 0 when buying aggression is growing.

    A straight line is fitted rather than last minus first so one odd second does not flip it.
    """
    n = len(deltas)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(deltas) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(deltas))
    den = sum((x - mean_x) ** 2 for x in range(n))
    return num / den


def quantile(ordered: Sequence[float], q: float) -> float:
    """Linear-interpolated quantile of an already sorted sequence (numpy's default method)."""
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


# --- The engine ------------------------------------------------------------------------------


@dataclass
class _SideSecond:
    """What happened on one side of the book during the open second, by price."""

    start: dict[float, float] = field(default_factory=dict)  # resting size at first touch
    added: dict[float, float] = field(default_factory=dict)
    removed: dict[float, float] = field(default_factory=dict)
    traded: dict[float, float] = field(default_factory=dict)  # aggressor volume against it


class FlowEngine:
    """Turns trades and book updates, fed in time order, into one `FlowRow` per second.

    No clock and no I/O: the caller passes the events and `now`. Memory stays bounded over a
    day: the book, the last hour's trade sizes, the last 30 deltas and the open second.

    A second is closed when an event of a later second arrives or when `close(now)` is called
    with `now` past its end. Live, an event can still arrive for a second already closed (the
    two channels are batched every 100 ms and travel separately); it is counted in the open
    second and in `late_events`, so no volume is lost from the CVD.
    """

    def __init__(self, warming: bool = False) -> None:
        """`warming`: the day's history comes later through `apply_history` (#412); until then
        the rows' history fields are None."""
        self._warming = warming
        self._first_live_seq: int | None = None  # the first trade the stream gave (#412)
        self._second: datetime | None = None
        self._newest: datetime | None = None  # the newest event's exchange time (C10, v3.47)
        self._ready: list[FlowRow] = []
        # Times & Trades
        self._buy = self._sell = 0.0
        self._trades = 0
        self._sizes_now: list[float] = []
        self._deltas: deque[float] = deque(maxlen=max(SLOPE_WINDOWS))
        self._cvd = 0.0
        self._cvd_day: date | None = None
        self._last_seq = 0
        self._window: deque[tuple[datetime, float]] = deque()
        self._sorted: list[float] = []
        self._late = 0
        # DOM
        self._bids: dict[float, float] = {}
        self._asks: dict[float, float] = {}
        self._change_id: int | None = None
        self._book_ok = False
        self._gap = False  # the book was not continuous at some point in the open second
        self._bid = _SideSecond()
        self._ask = _SideSecond()

    @property
    def warming(self) -> bool:
        """True until `apply_history`: the rows' CVD and large prints are then None."""
        return self._warming

    @property
    def newest_event(self) -> datetime | None:
        """The exchange's timestamp of the newest trade or book update fed (C10, v3.47)."""
        return self._newest

    @property
    def book_ok(self) -> bool:
        """False until a snapshot, and after a sequence gap until the next snapshot."""
        return self._book_ok

    def warm_up(self, trade: Trade) -> None:
        """A trade from before the live stream (the REST history since 00:00 UTC).

        It counts in the CVD and the last hour's sizes but makes no row, so a recorder started
        at 15:00 still reports the CVD since midnight.
        """
        if trade.off_book or self._seen(trade):
            return
        day = trade.time.date()
        if self._cvd_day != day:
            self._cvd, self._cvd_day = 0.0, day
        self._cvd += trade.amount if trade.side is Side.BUY else -trade.amount
        self._remember_size(trade)

    def apply_history(self, history: "FlowHistory") -> None:
        """The day's trades before the live stream, read in the background (#412).

        The stream started first, so the two overlap: a history trade the stream also gave (its
        sequence at or after the stream's first trade) is not counted twice. The CVD is added
        only when the history is of the day the rows are on: if 00:00 UTC passed while it was
        read, the live stream saw the whole new day and its CVD is already complete. From the
        next row on, the CVD and the large prints are filled.
        """
        cut = self._first_live_seq
        same_day = self._cvd_day is None or history.day == self._cvd_day
        if history.day is not None and same_day:
            self._cvd += history.cvd_before(cut)
            self._cvd_day = history.day
        older = [(t, size) for t, seq, size in history.sizes if cut is None or seq < cut]
        self._window = deque(sorted([*older, *self._window], key=lambda item: item[0]))
        self._sorted = sorted(size for _, size in self._window)
        self._last_seq = max(self._last_seq, history.last_seq)
        self._warming = False

    def add_trade(self, trade: Trade) -> None:
        if trade.off_book or self._seen(trade):
            return
        if self._first_live_seq is None and trade.seq:
            self._first_live_seq = trade.seq
        self._enter(trade.time)
        if trade.side is Side.BUY:
            self._buy += trade.amount
            book, side = self._asks, self._ask  # a buyer lifts the asks
        else:
            self._sell += trade.amount
            book, side = self._bids, self._bid
        self._trades += 1
        self._sizes_now.append(trade.amount)
        self._remember_size(trade)
        side.start.setdefault(trade.price, book.get(trade.price, 0.0))
        side.traded[trade.price] = side.traded.get(trade.price, 0.0) + trade.amount

    def add_book(self, update: BookUpdate) -> None:
        self._enter(update.time)
        if update.snapshot:
            self._bids = {p: s for p, s in update.bids if s > 0}
            self._asks = {p: s for p, s in update.asks if s > 0}
            self._change_id, self._book_ok = update.change_id, True
            # A new book: what changed while it was unknown cannot be told apart from adds and
            # pulls, so this second's DOM is partial (not ok) and the next one starts clean.
            self._gap = True
            self._bid, self._ask = _SideSecond(), _SideSecond()
            return
        if not self._book_ok:
            return
        if update.prev_change_id != self._change_id:
            self._book_ok, self._gap = False, True
            self._bids, self._asks = {}, {}
            return
        self._change_id = update.change_id
        self._apply(self._bids, self._bid, update.bids, bids=True)
        self._apply(self._asks, self._ask, update.asks, bids=False)

    def close(self, now: datetime) -> list[FlowRow]:
        """The rows of every second that ended at or before `now`, oldest first.

        Seconds without events still get a row (zero aggression, the book as it stands), so the
        reading stays fresh in a quiet market.
        """
        if self._second is not None:
            self._advance_to(bucket_start(now, SECOND))
        rows, self._ready = self._ready, []
        return rows

    # -- internals --

    def _seen(self, trade: Trade) -> bool:
        """A trade already counted: the REST warm-up and the stream overlap, and a reconnect
        can repeat trades. Deribit's trade sequence only grows, per instrument."""
        if trade.seq and trade.seq <= self._last_seq:
            return True
        self._last_seq = max(self._last_seq, trade.seq)
        return False

    def _enter(self, time: datetime) -> None:
        if self._newest is None or time > self._newest:
            self._newest = time
        second = bucket_start(time, SECOND)
        if self._second is None:
            self._second = second
        elif second > self._second:
            self._advance_to(second)
        elif second < self._second:
            self._late += 1

    def _advance_to(self, second: datetime) -> None:
        assert self._second is not None
        while self._second < second:
            self._ready.append(self._row(self._second))
            self._reset_second()
            self._second += SECOND

    def _remember_size(self, trade: Trade) -> None:
        self._window.append((trade.time, trade.amount))
        bisect.insort(self._sorted, trade.amount)

    def _apply(
        self,
        book: dict[float, float],
        side: _SideSecond,
        levels: tuple[tuple[float, float], ...],
        bids: bool,
    ) -> None:
        # Only the best 10 levels count for added and pulled: an order moved deep in the book
        # says nothing about where the move stops. The band is taken before the message applies.
        top = heapq.nlargest(DEPTH, book) if bids else heapq.nsmallest(DEPTH, book)
        edge = top[-1] if len(top) == DEPTH else None
        for price, size in levels:
            old = book.get(price, 0.0)
            in_band = edge is None or (price >= edge if bids else price <= edge)
            side.start.setdefault(price, old)
            if in_band and size > old:
                side.added[price] = side.added.get(price, 0.0) + size - old
            elif in_band and size < old:
                side.removed[price] = side.removed.get(price, 0.0) + old - size
            if size > 0:
                book[price] = size
            else:
                book.pop(price, None)

    def _row(self, second: datetime) -> FlowRow:
        end = second + SECOND
        # The day's CVD starts again at 00:00 UTC.
        if self._cvd_day != second.date():
            self._cvd, self._cvd_day = 0.0, second.date()
        delta = self._buy - self._sell
        self._cvd += delta
        self._deltas.append(delta)
        deltas = list(self._deltas)
        while self._window and self._window[0][0] < end - LARGE_WINDOW:
            _, size = self._window.popleft()
            del self._sorted[bisect.bisect_left(self._sorted, size)]
        threshold = (
            quantile(self._sorted, LARGE_QUANTILE)
            if len(self._sorted) >= LARGE_MIN_TRADES and not self._warming
            else None
        )
        large = [s for s in self._sizes_now if threshold is not None and s >= threshold]
        warming = self._warming
        ok = self._book_ok and not self._gap
        bids = heapq.nlargest(DEPTH, self._bids.items()) if ok else []
        asks = heapq.nsmallest(DEPTH, self._asks.items()) if ok else []
        bid_added, bid_pulled, bid_abs = (
            _side_flow(self._bid, self._bids) if ok else (0.0, 0.0, 0.0)
        )
        ask_added, ask_pulled, ask_abs = (
            _side_flow(self._ask, self._asks) if ok else (0.0, 0.0, 0.0)
        )
        return FlowRow(
            time=second,
            buy_volume=self._buy,
            sell_volume=self._sell,
            delta=delta,
            cvd=None if warming else self._cvd,
            trades=self._trades,
            slope_5s=aggression_slope(deltas[-5:]),
            slope_15s=aggression_slope(deltas[-15:]),
            slope_30s=aggression_slope(deltas[-30:]),
            large_threshold=threshold,
            large_prints=None if warming else len(large),
            large_volume=None if warming else sum(large),
            book_ok=ok,
            best_bid=bids[0][0] if bids else None,
            best_ask=asks[0][0] if asks else None,
            bid_prices=tuple(p for p, _ in bids),
            bid_sizes=tuple(s for _, s in bids),
            ask_prices=tuple(p for p, _ in asks),
            ask_sizes=tuple(s for _, s in asks),
            bid_added=bid_added,
            bid_pulled=bid_pulled,
            ask_added=ask_added,
            ask_pulled=ask_pulled,
            bid_absorption=bid_abs,
            ask_absorption=ask_abs,
            late_events=self._late,
        )

    def _reset_second(self) -> None:
        self._buy = self._sell = 0.0
        self._trades = 0
        self._sizes_now = []
        self._late = 0
        self._gap = not self._book_ok
        self._bid, self._ask = _SideSecond(), _SideSecond()


def _side_flow(side: _SideSecond, book: Mapping[float, float]) -> tuple[float, float, float]:
    """(added, pulled, absorbed) on one side in one second.

    - Pulled: size that left a level beyond what aggressors traded there. A level that drops
      from 50 to 0 with no trade is 50 pulled; one that drops by exactly the traded volume was
      consumed, not pulled.
    - Absorbed: traded volume the level's drop does not account for. 30 sold into a bid that
      stays at 40 is 30 absorbed (refilled or hidden size held the price); a level that dropped by
      the full traded amount absorbed nothing. Only a price that was resting at the start or the
      end of the second counts, so a fill against an order placed and taken within the same
      100 ms is not called absorption.
    """
    added = sum(side.added.values())
    pulled = sum(
        max(0.0, removed - side.traded.get(price, 0.0)) for price, removed in side.removed.items()
    )
    absorbed = 0.0
    for price, traded in side.traded.items():
        start, end = side.start.get(price, 0.0), book.get(price, 0.0)
        if start > 0 or end > 0:
            absorbed += max(0.0, traded - max(0.0, start - end))
    return added, pulled, absorbed


@dataclass
class FlowHistory:
    """The day's trades before the live stream, folded as they are read (#412).

    The recorder reads them in a thread while the live seconds are already being closed, then
    hands this to `FlowEngine.apply_history`. Memory stays bounded however long the day: the CVD
    is a running sum, the sizes are only the last hour's, and only the trades from `keep_from`
    (when the stream started, less a margin) are kept by sequence, to take out the overlap with
    the stream.
    """

    keep_from: datetime
    day: date | None = None
    cvd: float = 0.0  # signed aggressor volume since 00:00 UTC of `day`
    last_seq: int = 0
    trades: int = 0
    sizes: deque[tuple[datetime, int, float]] = field(default_factory=deque)  # time, seq, amount
    tail: list[tuple[int, float]] = field(default_factory=list)  # seq, signed amount
    seq_before_tail: int = 0  # the highest sequence of the day's trades not kept in the tail

    def add(self, trade: Trade) -> None:
        if trade.off_book or (trade.seq and trade.seq <= self.last_seq):
            return
        self.last_seq = max(self.last_seq, trade.seq)
        self.trades += 1
        day = trade.time.date()
        if self.day != day:
            self.day, self.cvd, self.tail, self.seq_before_tail = day, 0.0, [], 0
        signed = trade.amount if trade.side is Side.BUY else -trade.amount
        self.cvd += signed
        if trade.time >= self.keep_from:
            self.tail.append((trade.seq, signed))
        else:
            self.seq_before_tail = max(self.seq_before_tail, trade.seq)
        self.sizes.append((trade.time, trade.seq, trade.amount))
        while self.sizes[0][0] < trade.time - LARGE_WINDOW:
            self.sizes.popleft()

    def cvd_before(self, seq: int | None) -> float:
        """The CVD of the trades before sequence `seq` (all of them when None).

        Raises when the stream's first trade is older than the kept tail: the overlap cannot be
        told apart then, and a guessed CVD would be an invented one.
        """
        if seq is None:
            return self.cvd
        if self.seq_before_tail >= seq:
            raise ValueError(f"the stream's first trade {seq} is older than the kept history")
        return self.cvd - sum(signed for s, signed in self.tail if s >= seq)


def build_history(trades: Iterable[Trade], keep_from: datetime) -> FlowHistory:
    """Fold the history into a `FlowHistory` (blocking: the recorder runs it in a thread)."""
    history = FlowHistory(keep_from)
    for trade in trades:
        history.add(trade)
    return history


def flow_features(
    trades: Iterable[Trade], book_updates: Iterable[BookUpdate], now: datetime
) -> list[FlowRow]:
    """One row per second, from the first event's second to the last second closed at `now`.

    Pure: events at or after `now` are ignored (no look-ahead), and the second still forming is
    not returned. Pass the day's trades from 00:00 UTC for a true CVD. Within one millisecond,
    trades go by their sequence and before the book update of that millisecond.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")
    events: list[tuple[datetime, int, int, Trade | BookUpdate]] = [
        (t.time, 0, t.seq, t) for t in trades if t.time < now
    ]
    events += [(u.time, 1, u.change_id, u) for u in book_updates if u.time < now]
    events.sort(key=lambda e: e[:3])
    engine = FlowEngine()
    for _, _, _, event in events:
        if isinstance(event, Trade):
            engine.add_trade(event)
        else:
            engine.add_book(event)
    return engine.close(now)


def row_to_dict(row: FlowRow) -> dict[str, Any]:
    out = {name: getattr(row, name) for name in FLOW_SCHEMA.names}
    for name in LIST_FIELDS:
        out[name] = list(out[name])
    return out


def row_from_dict(raw: Mapping[str, Any]) -> FlowRow:
    values = {name: raw[name] for name in FLOW_SCHEMA.names}
    for name in LIST_FIELDS:
        values[name] = tuple(values[name] or ())
    return FlowRow(**values)
