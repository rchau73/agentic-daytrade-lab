"""Candles built from trades: 30-second candles do not exist on Deribit's chart API.

Everything here is pure: no clock, no I/O. `now` is passed in, so a backtest replays the past
with the same code that runs live.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum


class Side(StrEnum):
    """The aggressor: who crossed the spread (Deribit's `direction` of a trade)."""

    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True)
class Trade:
    time: datetime
    price: float
    amount: float
    side: Side
    trade_id: str = ""
    off_book: bool = False
    """A block trade or a combo leg: its price was negotiated or implied by a spread, not set on
    the instrument's own book, so it is not a market price (Deribit's candles skip both)."""
    seq: int = 0
    """The instrument's trade sequence: orders trades that share a millisecond."""


@dataclass(frozen=True)
class Candle:
    start: datetime
    interval: timedelta
    open: float
    high: float
    low: float
    close: float
    buy_volume: float
    sell_volume: float
    trades: int
    off_book_volume: float = 0.0
    """Block trades and combo legs in the bucket: not in OHLC or aggressor volume."""

    @property
    def end(self) -> datetime:
        return self.start + self.interval

    @property
    def volume(self) -> float:
        return self.buy_volume + self.sell_volume

    @property
    def delta(self) -> float:
        """Buy aggression minus sell aggression: positive when buyers were the aggressors."""
        return self.buy_volume - self.sell_volume


EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

Window = tuple[datetime, datetime]
"""[start, end): a time the feed was lost and its trades are not known (#294)."""


def bucket_start(time: datetime, interval: timedelta) -> datetime:
    """The start of the UTC-aligned bucket that holds `time` (12:00:29 → 12:00:00 for 30 s)."""
    _require_aware(time)
    buckets = (time - EPOCH) // interval
    return EPOCH + buckets * interval


def build_candles(
    trades: Iterable[Trade],
    interval: timedelta,
    now: datetime,
    missing: Sequence[Window] = (),
) -> list[Candle]:
    """Closed candles from trades, oldest first.

    - A trade belongs to the bucket that contains its time; the bucket's end is exclusive.
    - Only candles that ended at or before `now` are returned: a candle still forming is never
      shown to a decision.
    - A bucket without trades between two traded ones becomes a no-trade candle at the previous
      close, so a 30-second series has no holes while the trades are known to be complete.
    - Except inside `missing` (#294): a time the feed was lost. A bucket there without trades is
      not known to have had none, so it is left out (missing, never a flat filler).
    - Block trades and combo legs are priced off the book: they never set a price or aggressor
      volume and are counted in `off_book_volume` only (in the first checks, a 41M USD block 60 USD
      under the market set a false low, and a futures-spread leg a false close).
    """
    _require_aware(now)
    book: list[Trade] = []
    blocks: dict[datetime, float] = {}
    for trade in trades:
        if trade.off_book:
            start = bucket_start(trade.time, interval)
            blocks[start] = blocks.get(start, 0.0) + trade.amount
        else:
            book.append(trade)
    candles = _from_book(book, interval, now)
    if missing:
        candles = [c for c in candles if c.trades or not overlaps(c, missing)]
    return [
        replace(c, off_book_volume=blocks[c.start]) if c.start in blocks else c for c in candles
    ]


def overlaps(candle: Candle, windows: Sequence[Window]) -> bool:
    """Whether the candle's [start, end) shares any time with one of `windows`."""
    return any(candle.start < end and start < candle.end for start, end in windows)


def _from_book(trades: list[Trade], interval: timedelta, now: datetime) -> list[Candle]:
    ordered = sorted(trades, key=lambda t: (t.time, t.seq))
    candles: list[Candle] = []
    current: list[Trade] = []
    current_start: datetime | None = None
    for trade in ordered:
        start = bucket_start(trade.time, interval)
        if start + interval > now:
            break
        if current_start is not None and start != current_start:
            candles.extend(_close(current, current_start, interval, candles))
            current = []
        current_start = start
        current.append(trade)
    if current_start is not None:
        candles.extend(_close(current, current_start, interval, candles))
    return candles


def aggregate(
    candles: Sequence[Candle], interval: timedelta, partial: bool = False
) -> list[Candle]:
    """Bigger candles from smaller ones (30 s → 5 min), aligned to UTC.

    By default the input must be complete: a bigger bucket is returned only when all its smaller
    candles are there, so a partial 5-minute candle is never mistaken for a closed one.
    With `partial=True` every bucket that has at least one smaller candle is returned, built from
    the candles it has: retention uses it so a recorder gap never loses data on a roll-up.
    """
    if not candles:
        return []
    small = candles[0].interval
    if interval % small:
        raise ValueError(f"{interval} is not a multiple of {small}")
    needed = interval // small
    groups: dict[datetime, list[Candle]] = {}
    for candle in candles:
        groups.setdefault(bucket_start(candle.start, interval), []).append(candle)
    out = []
    for start, group in sorted(groups.items()):
        if len(group) != needed and not partial:
            continue
        group.sort(key=lambda c: c.start)
        out.append(
            Candle(
                start=start,
                interval=interval,
                open=group[0].open,
                high=max(c.high for c in group),
                low=min(c.low for c in group),
                close=group[-1].close,
                buy_volume=sum(c.buy_volume for c in group),
                sell_volume=sum(c.sell_volume for c in group),
                trades=sum(c.trades for c in group),
                off_book_volume=sum(c.off_book_volume for c in group),
            )
        )
    return out


def _close(
    trades: list[Trade], start: datetime, interval: timedelta, before: list[Candle]
) -> list[Candle]:
    """The no-trade candles since the last one, then the candle of `trades`."""
    gap = flat_gap(before[-1], start) if before else []
    prices = [t.price for t in trades]
    candle = Candle(
        start=start,
        interval=interval,
        open=prices[0],
        high=max(prices),
        low=min(prices),
        close=prices[-1],
        buy_volume=sum(t.amount for t in trades if t.side is Side.BUY),
        sell_volume=sum(t.amount for t in trades if t.side is Side.SELL),
        trades=len(trades),
    )
    return [*gap, candle]


def flat_gap(last: Candle, until: datetime) -> list[Candle]:
    """The no-trade candles between `last` and the candle starting at `until`, at its close."""
    out = []
    t = last.end
    while t < until:
        out.append(_flat(t, last.interval, last.close))
        t += last.interval
    return out


def _flat(start: datetime, interval: timedelta, price: float) -> Candle:
    return Candle(start, interval, price, price, price, price, 0.0, 0.0, 0)


def _require_aware(time: datetime) -> None:
    if time.tzinfo is None:
        raise ValueError("times must be timezone-aware (UTC)")


@dataclass(frozen=True)
class Mismatch:
    start: datetime
    field: str
    ours: float
    theirs: float


def ohlc_mismatches(
    ours: Sequence[Candle], theirs: Sequence[Candle], tick: float
) -> tuple[list[Mismatch], int]:
    """Compare our candles with the exchange's on the starts both have.

    Returns the prices that differ by more than one tick, and how many candles were compared.
    """
    exchange = {c.start: c for c in theirs}
    mismatches = []
    compared = 0
    for candle in ours:
        other = exchange.get(candle.start)
        if other is None:
            continue
        compared += 1
        for name in ("open", "high", "low", "close"):
            a, b = getattr(candle, name), getattr(other, name)
            if abs(a - b) > tick + 1e-9:
                mismatches.append(Mismatch(candle.start, name, a, b))
    return mismatches, compared
