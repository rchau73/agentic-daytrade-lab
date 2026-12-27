"""The recorded DOM and Times & Trades of a past span, for the trade playback (#330):
`GET /api/replay/book-tape?from=&to=`, at most 5 minutes a call.

- **The DOM.** Deribit sends a whole book only when the recorder subscribes (and again after a
  sequence gap), then the changes every 100 ms. The book at a past second is the last snapshot
  plus every change since: hours of messages, days even, since the recorder runs for weeks, and
  the snapshot may be in a day retention already deleted. The flow recorder rebuilt that book
  live from the snapshots and changes (`data.flow.FlowEngine`) and kept its best 10 levels per
  side at the end of every second (`FlowRow`, with `book_ok`). The replay reads those rows, only
  the feature parts of the span (`FlowStore.read_features`), so the DOM replayed is the book the
  recorder knew, never rebuilt a second way. A second with `book_ok` false, or with no row, is
  missing.
- **The tape.** The trades of the span from the raw `trades.*` messages, only the raw parts that
  can hold them (`FlowStore.read_raw_between`), parsed as the recorder does (`flow.replay`), once
  each, as the live tape sends them (`monitor.flow.tape_trade`).
- **Where the recorder ran.** The whole seconds with a raw message (`FlowStore.raw_seconds`), as
  spans: outside them the page says "no recorded book for this time" (the raw flow is kept since
  18/12/2026, for `retention.RAW_FLOW_DAYS`).

Plain sync code: the route is a plain `def`, which FastAPI runs in its thread pool, so a read
never stalls the streams.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.flow import SECOND, FlowRow, replay
from agentic_daytrade_lab.data.store import FlowStore, RawMessage
from agentic_daytrade_lab.monitor.flow import SIZE_DP, TICK_SIZE, tape_trade
from agentic_daytrade_lab.monitor.schema import (
    REPLAY_MAX_SPAN_S,
    BookTapeReplay,
    Level,
    RecordedSpan,
    ReplayBook,
    TapeTrade,
)

MAX_SPAN = timedelta(seconds=REPLAY_MAX_SPAN_S)
RECEIVE_SLACK = timedelta(seconds=5)
"""A trade is filed by when the recorder received it, a little after its exchange time (and the
two clocks differ a little): the raw messages are read this much wider than the span."""
GAP = timedelta(seconds=2)
"""Seconds with a raw message closer than this are one recorded span: the book alone sends ten
messages a second, so a longer silence is the recorder not running."""


class BookTapeReader:
    def __init__(self, store: FlowStore, asset: str, instrument: str) -> None:
        self.store = store
        self.asset = asset
        self.instrument = instrument

    def read(self, start: datetime, end: datetime) -> BookTapeReplay:
        """The books and trades of [start, end); `ValueError` past 5 minutes or when empty."""
        check_span(start, end)
        # a row is the second [time, time + 1 s): its book stood at time + 1 s
        rows = self.store.read_features(self.instrument, start - SECOND, end - SECOND)
        raw = self.store.read_raw_between(
            self.instrument, start - RECEIVE_SLACK, end + RECEIVE_SLACK, "trades."
        )
        seconds = self.store.raw_seconds(self.instrument, start, end)
        return BookTapeReplay(
            asset=self.asset,
            start=start,
            end=end,
            tick_size=TICK_SIZE.get(self.asset, 0.5),
            recorded=recorded_spans(seconds, start, end),
            books=[replay_book(r) for r in rows if r.book_ok],
            trades=span_trades(raw, start, end),
        )


def check_span(start: datetime, end: datetime) -> None:
    if end <= start:
        raise ValueError("`to` must be after `from`")
    if end - start > MAX_SPAN:
        raise ValueError(f"at most {REPLAY_MAX_SPAN_S} s a call")


def empty_replay(asset: str, start: datetime, end: datetime) -> BookTapeReplay:
    """No flow store: nothing recorded."""
    return BookTapeReplay(
        asset=asset,
        start=start,
        end=end,
        tick_size=TICK_SIZE.get(asset, 0.5),
        recorded=[],
        books=[],
        trades=[],
    )


def replay_book(row: FlowRow) -> ReplayBook:
    """A recorded second's best 10 levels per side, in the coin as the live DOM gets them."""

    def levels(prices: Sequence[float], sizes: Sequence[float]) -> list[Level]:
        return [(p, round(usd / p, SIZE_DP)) for p, usd in zip(prices, sizes, strict=True)]

    return ReplayBook(
        time=row.end,
        bids=levels(row.bid_prices, row.bid_sizes),
        asks=levels(row.ask_prices, row.ask_sizes),
    )


def span_trades(raw: Iterable[RawMessage], start: datetime, end: datetime) -> list[TapeTrade]:
    """The trades of [start, end) in the raw messages, once each (a reconnect repeats some),
    by time and Deribit's sequence."""
    seen: dict[str, Trade] = {}
    for event in replay((m.channel, m.data) for m in raw):
        if isinstance(event, Trade) and start <= event.time < end:
            seen.setdefault(event.trade_id, event)
    return [tape_trade(t) for t in sorted(seen.values(), key=lambda t: (t.time, t.seq))]


def recorded_spans(
    seconds: Sequence[datetime], start: datetime, end: datetime
) -> list[RecordedSpan]:
    """The sorted whole seconds with a raw message as spans, inside [start, end)."""
    spans: list[RecordedSpan] = []
    first: datetime | None = None
    last: datetime | None = None
    for second in seconds:
        if first is None or last is None:
            first = last = second
        elif second - last > GAP:
            spans.append(_span(first, last, start, end))
            first = last = second
        else:
            last = second
    if first is not None and last is not None:
        spans.append(_span(first, last, start, end))
    return spans


def _span(first: datetime, last: datetime, start: datetime, end: datetime) -> RecordedSpan:
    return RecordedSpan(start=max(first, start), end=min(last + SECOND, end))
