"""Times & Trades and the DOM for the monitor (#29): what `WS /ws/flow` sends.

Pure: no clock, no I/O, as `market.py`. The server feeds it Deribit's `trades.*` and `book.*`
events, raw or 100 ms (#102, `flow_feed.py`; `add_trade`, `add_book`, parsed by `data/flow.py`)
and asks it every 100 ms, or 50 ms on the raw channels, what changed (`drain`), which keeps the
browser at 10 (20) book messages a second at most.

- Trades go out as they came, one row each, in USD and in the coin (`amount_btc`), with their
  millisecond and Deribit's sequence; the browser aggregates the fills of one millisecond and
  one side into one aggressive order (#113), filters the tapes by the owner's thresholds (#102)
  and sums the aggression meter from them.
- The UTC day's net aggression by order size (`day_delta`, #113) goes to a page when it
  connects, so it can show the cumulative delta since 00:00 for any threshold; the page adds
  the trades that follow.
- The book is kept whole; the browser gets the levels within 3,000 USD of the mid, in the coin,
  first as a snapshot and then as the levels that changed, so it can group them by 0.01 to
  1000 USD without another request (ADR 0008).
- A level is flagged "added" or "pulled" when at least 5 BTC came or left in one message's
  interval; size that left because it traded there (a trade at that price in the last second)
  is consumed, not pulled, as in `data/flow.py`.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.flow import BookUpdate
from agentic_daytrade_lab.monitor.schema import (
    BookData,
    BookMessage,
    DayDeltaData,
    DayDeltaMessage,
    DeltaBucket,
    Level,
    TapeTrade,
    TradeData,
    TradeMessage,
)

WINDOW_USD = 3000.0
"""The book is sent within this distance of the mid (ADR 0008): enough for 1000 USD groups."""
LARGE_BTC = 20.0
"""Prints this big are bold on the tape (handoff)."""
FLAG_MIN_BTC = 5.0
"""A level is flagged added or pulled from this much change: smaller requotes are noise."""
BACKLOG = timedelta(minutes=5)
BACKLOG_MAX = 20_000
"""A new page gets the last 5 minutes of trades (at most this many), for the tapes' summaries
and the aggression meter: about 54 trades a second on a busy day (#113)."""
TRADED_MEMORY = timedelta(seconds=1)
"""Trades and book changes travel on two channels: a trade this recent at a level explains the
size that left it."""
KEEPALIVE = timedelta(seconds=1)
"""An empty book message at least this often, so the page knows the link is alive."""
SIZE_DP = 6
TICK_SIZE = {"BTC": 0.5, "ETH": 0.05}
"""Deribit's perpetuals' price steps (`public/get_instrument`)."""

FlowUpdate = TradeMessage | BookMessage
FlowWelcome = TradeMessage | BookMessage | DayDeltaMessage


def size_bucket(btc: float) -> int:
    """An order's size in hundredths of BTC, rounded down: an order is >= a threshold of
    hundredths exactly when its bucket is (the page uses the same rule, `lib/aggression.ts`)."""
    return int(btc * 100 + 1e-9)


class DayDelta:
    """The UTC day's net BTC of aggressive orders by size bucket (#113).

    Fills of one millisecond and one side are one order, as on the tapes: a fill that joins an
    order moves the order's delta from the bucket of its old size to that of its new size.
    Block trades are off the book and not counted.
    """

    def __init__(self) -> None:
        self.day: date | None = None
        self.since: datetime | None = None
        self.net: dict[int, float] = {}
        self._open_time: datetime | None = None
        self._open: dict[str, float] = {}  # the open millisecond's orders: side -> BTC

    def add(self, trade: TapeTrade) -> None:
        if trade.block:
            return
        day = trade.time.astimezone(UTC).date()
        if day != self.day:
            # the first day starts when counting starts; the next ones at 00:00 UTC
            self.since = trade.time if self.day is None else _midnight(day)
            self.day = day
            self.net = {}
            self._open = {}
        if trade.time != self._open_time:
            self._open_time = trade.time
            self._open = {}
        sign = 1.0 if trade.side == "buy" else -1.0
        before = self._open.get(trade.side, 0.0)
        after = before + trade.amount_btc
        self._open[trade.side] = after
        if before > 0:
            self._move(size_bucket(before), -sign * before)
        self._move(size_bucket(after), sign * after)

    def _move(self, bucket: int, btc: float) -> None:
        value = self.net.get(bucket, 0.0) + btc
        if abs(value) < 1e-9:
            self.net.pop(bucket, None)
        else:
            self.net[bucket] = value

    def data(self, now: datetime) -> DayDeltaData:
        today = now.astimezone(UTC).date()
        if self.day == today and self.since is not None:
            buckets: list[DeltaBucket] = [
                (b, round(v, SIZE_DP)) for b, v in sorted(self.net.items())
            ]
            return DayDeltaData(day=today, since=self.since, net=buckets)
        # no trade yet today: from midnight if counting started on an earlier day, else from now
        since = now if self.day is None else _midnight(today)
        return DayDeltaData(day=today, since=since, net=[])


def tape_trade(trade: Trade) -> TapeTrade:
    """One trade as the tapes get it, live or replayed (#330)."""
    btc = trade.amount / trade.price
    return TapeTrade(
        id=trade.trade_id,
        seq=trade.seq,
        time=trade.time,
        price=trade.price,
        amount=trade.amount,
        amount_btc=round(btc, SIZE_DP),
        side=trade.side.value,
        large=btc >= LARGE_BTC,
        block=trade.off_book,
    )


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(0), tzinfo=UTC)


@dataclass
class _Side:
    """One side of the book: resting amounts in USD by price, and this interval's changes."""

    bids: bool
    levels: dict[float, float] = field(default_factory=dict)
    start: dict[float, float] = field(default_factory=dict)  # amount at first change
    shown: dict[float, float] = field(default_factory=dict)  # what the pages have, in the coin

    def apply(self, changes: Iterable[tuple[float, float]]) -> None:
        for price, amount in changes:
            self.start.setdefault(price, self.levels.get(price, 0.0))
            if amount > 0:
                self.levels[price] = amount
            else:
                self.levels.pop(price, None)

    def best(self) -> float | None:
        if not self.levels:
            return None
        return max(self.levels) if self.bids else min(self.levels)

    def window(self, mid: float) -> dict[float, float]:
        return {
            p: round(a / p, SIZE_DP) for p, a in self.levels.items() if abs(p - mid) <= WINDOW_USD
        }

    def ordered(self, sizes: dict[float, float]) -> list[Level]:
        return [(p, sizes[p]) for p in sorted(sizes, reverse=self.bids)]


class Flow:
    """The trades not yet sent, the book, and what the pages were last sent."""

    def __init__(self, asset: str, tick_size: float | None = None) -> None:
        self.asset = asset
        self.tick_size = tick_size or TICK_SIZE.get(asset, 0.5)
        self._pending: list[TapeTrade] = []
        self.day_delta = DayDelta()
        self._backlog: deque[TapeTrade] = deque(maxlen=BACKLOG_MAX)
        self._last_seq = 0
        # (time, at a bid, price, USD) of the last second's trades
        self._traded: deque[tuple[datetime, bool, float, float]] = deque()
        self._bids = _Side(bids=True)
        self._asks = _Side(bids=False)
        self._change_id: int | None = None
        self._book_ok = False
        self._fresh_snapshot = False
        self._last_book: datetime | None = None

    @property
    def book_ok(self) -> bool:
        """False until a snapshot, and after a sequence gap until the next one."""
        return self._book_ok

    # --- input -------------------------------------------------------------------------------

    def add_trade(self, trade: Trade) -> None:
        """One trade from the stream; repeats (by sequence, after a reconnect) are dropped."""
        if trade.seq and trade.seq <= self._last_seq:
            return
        self._last_seq = max(self._last_seq, trade.seq)
        self._pending.append(tape_trade(trade))
        if not trade.off_book:  # a buyer lifts the asks, a seller hits the bids
            self._traded.append((trade.time, trade.side is Side.SELL, trade.price, trade.amount))

    def add_book(self, update: BookUpdate) -> bool:
        """One book message. False on a sequence gap: the caller subscribes again for a new
        snapshot, the only way to repair the book."""
        if update.snapshot:
            self._bids.levels = {p: a for p, a in update.bids if a > 0}
            self._asks.levels = {p: a for p, a in update.asks if a > 0}
            self._change_id, self._book_ok = update.change_id, True
            self._fresh_snapshot = True  # what changed while it was unknown is not a flag
            return True
        if not self._book_ok:
            return True
        if update.prev_change_id != self._change_id:
            self._book_ok = False
            return False
        self._change_id = update.change_id
        self._bids.apply(update.bids)
        self._asks.apply(update.asks)
        return True

    # --- output ------------------------------------------------------------------------------

    def drain(self, now: datetime) -> list[FlowUpdate]:
        """What changed since the last call: the new trades, then the book's changed levels."""
        out: list[FlowUpdate] = []
        if self._pending:
            trades, self._pending = self._pending, []
            self._backlog.extend(trades)
            for trade in trades:
                self.day_delta.add(trade)
            out.append(self._envelope(TradeData(trades=trades), now))
        while self._traded and self._traded[0][0] < now - TRADED_MEMORY:
            self._traded.popleft()
        book = self._book_delta(now)
        if book is not None:
            out.append(book)
        return out

    def welcome(self, now: datetime) -> list[FlowWelcome]:
        """For a page that just connected: the last 5 minutes of trades, the day's delta by
        order size (which counts those trades, #113), and the book as the pages have it, so the
        deltas that follow apply to it."""
        out: list[FlowWelcome] = []
        recent = [t for t in self._backlog if t.time >= now - BACKLOG]
        if recent:
            out.append(self._envelope(TradeData(trades=recent), now))
        out.append(DayDeltaMessage(asset=self.asset, ts=now, data=self.day_delta.data(now)))
        if self._bids.shown or self._asks.shown:
            out.append(
                self._envelope(
                    BookData(
                        snapshot=True,
                        tick_size=self.tick_size,
                        bids=self._bids.ordered(self._bids.shown),
                        asks=self._asks.ordered(self._asks.shown),
                        added=[],
                        pulled=[],
                    ),
                    now,
                )
            )
        return out

    # --- inside ------------------------------------------------------------------------------

    def _book_delta(self, now: datetime) -> BookMessage | None:
        if not self._book_ok:
            return None
        best_bid, best_ask = self._bids.best(), self._asks.best()
        if best_bid is None or best_ask is None:
            return None
        mid = (best_bid + best_ask) / 2
        changed: dict[bool, list[Level]] = {}
        for side in (self._bids, self._asks):
            new = side.window(mid)
            old = side.shown
            diff = {p: s for p, s in new.items() if old.get(p) != s}
            diff.update({p: 0.0 for p in old if p not in new})
            changed[side.bids] = side.ordered(diff)
            side.shown = new
        added, pulled = ([], []) if self._fresh_snapshot else self._flags()
        self._fresh_snapshot = False
        self._bids.start, self._asks.start = {}, {}
        quiet = not (changed[True] or changed[False] or added or pulled)
        if quiet and self._last_book is not None and now - self._last_book < KEEPALIVE:
            return None
        self._last_book = now
        return BookMessage(
            asset=self.asset,
            ts=now,
            data=BookData(
                snapshot=False,
                tick_size=self.tick_size,
                bids=changed[True],
                asks=changed[False],
                added=added,
                pulled=pulled,
            ),
        )

    def _flags(self) -> tuple[list[Level], list[Level]]:
        """The levels near the mid where at least 5 BTC came, or left without trading there."""
        added: list[Level] = []
        pulled: list[Level] = []
        for side in (self._bids, self._asks):
            for price, before in side.start.items():
                if not self._near(price):
                    continue
                after = side.levels.get(price, 0.0)
                if after > before:
                    change, flags = after - before, added
                else:
                    traded = sum(
                        usd for _, bid, p, usd in self._traded if bid == side.bids and p == price
                    )
                    change, flags = before - after - traded, pulled
                if change / price >= FLAG_MIN_BTC:
                    flags.append((price, round(change / price, SIZE_DP)))
        return added, pulled

    def mid(self) -> float | None:
        """The book's mid now, or None without both sides (#348: the pulled levels' side)."""
        best_bid, best_ask = self._bids.best(), self._asks.best()
        if best_bid is None or best_ask is None:
            return None
        return (best_bid + best_ask) / 2

    def _near(self, price: float) -> bool:
        best_bid, best_ask = self._bids.best(), self._asks.best()
        if best_bid is None or best_ask is None:
            return False
        return abs(price - (best_bid + best_ask) / 2) <= WINDOW_USD

    def _envelope(self, data: TradeData | BookData, now: datetime) -> FlowUpdate:
        if isinstance(data, TradeData):
            return TradeMessage(asset=self.asset, ts=now, data=data)
        return BookMessage(asset=self.asset, ts=now, data=data)
