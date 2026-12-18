"""Times & Trades and the DOM on the monitor (#29): `monitor/flow.py` and `WS /ws/flow`.

No network: Deribit is a fake feed of (channel, data) as `live_messages` yields them, in the
shape Deribit sends on `trades.*.100ms` and `book.*.100ms`; the clock is passed in.
"""

import asyncio
import time
from collections.abc import AsyncGenerator, Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.deribit import parse_trade
from agentic_daytrade_lab.data.flow import parse_book
from agentic_daytrade_lab.monitor.app import FlowService, MarketService, Settings, create_app
from agentic_daytrade_lab.monitor.flow import Flow, size_bucket
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import BookMessage, DayDeltaMessage, TradeMessage

T0 = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
TRADES = "trades.BTC-PERPETUAL.100ms"
BOOK = "book.BTC-PERPETUAL.100ms"
PRICE = 100_000.0


def ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def raw_trade(
    at: datetime, btc: float, side: str = "buy", seq: int = 1, price: float = PRICE, **extra: Any
) -> dict[str, Any]:
    """A trade as Deribit sends it: the amount in USD."""
    return {
        "timestamp": ms(at),
        "price": price,
        "amount": btc * price,
        "direction": side,
        "trade_id": f"T{seq}",
        "trade_seq": seq,
        **extra,
    }


def raw_book(
    at: datetime,
    change_id: int,
    bids: Sequence[tuple[float, float]] = (),
    asks: Sequence[tuple[float, float]] = (),
    snapshot: bool = False,
) -> dict[str, Any]:
    """A book message as Deribit sends it, sizes given in BTC (sent in USD); 0 deletes."""

    def side(levels: Sequence[tuple[float, float]]) -> list[list[Any]]:
        return [
            ["new" if snapshot else ("delete" if btc == 0 else "change"), p, btc * p]
            for p, btc in levels
        ]

    body: dict[str, Any] = {
        "type": "snapshot" if snapshot else "change",
        "timestamp": ms(at),
        "change_id": change_id,
        "bids": side(bids),
        "asks": side(asks),
    }
    if not snapshot:
        body["prev_change_id"] = change_id - 1
    return body


def snapshot(at: datetime = T0, change_id: int = 1) -> dict[str, Any]:
    return raw_book(
        at,
        change_id,
        bids=[(PRICE - 0.5, 3.0), (PRICE - 1.0, 10.0), (PRICE - 2_999.0, 1.0), (PRICE - 3_500, 9)],
        asks=[(PRICE + 0.5, 50.0), (PRICE + 1.0, 2.0), (PRICE + 4_000.0, 7.0)],
        snapshot=True,
    )


def books(messages: list[TradeMessage | BookMessage]) -> list[BookMessage]:
    return [m for m in messages if isinstance(m, BookMessage)]


# --- the flow (pure) ---------------------------------------------------------------------------


def test_the_book_is_sent_within_3000_usd_of_the_mid_in_btc_best_first() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    (book,) = books(flow.drain(T0))
    assert book.data.bids == [(PRICE - 0.5, 3.0), (PRICE - 1.0, 10.0), (PRICE - 2_999.0, 1.0)]
    assert book.data.asks == [(PRICE + 0.5, 50.0), (PRICE + 1.0, 2.0)]
    assert book.data.tick_size == 0.5
    assert book.data.added == [] and book.data.pulled == []  # a new book is not a flag


def test_after_the_first_book_only_the_changed_levels_are_sent() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    flow.add_book(parse_book(raw_book(T0, 2, bids=[(PRICE - 1.0, 0.0)], asks=[(PRICE + 1, 3)])))
    (book,) = books(flow.drain(T0 + timedelta(seconds=0.1)))
    assert book.data.snapshot is False
    assert book.data.bids == [(PRICE - 1.0, 0.0)]  # gone
    assert book.data.asks == [(PRICE + 1.0, 3.0)]


def test_liquidity_pulled_is_visible() -> None:
    """Scenario: liquidity pulled is visible. When 50 resting at the best ask disappear without
    a trade, then that level flashes as pulled (the page flags each `pulled` level for 1 s)."""
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    flow.add_book(parse_book(raw_book(T0 + timedelta(seconds=0.05), 2, asks=[(PRICE + 0.5, 0)])))
    (book,) = books(flow.drain(T0 + timedelta(seconds=0.1)))
    assert book.data.pulled == [(PRICE + 0.5, 50.0)]
    assert book.data.asks == [(PRICE + 0.5, 0.0)]


def test_size_that_traded_away_is_not_pulled() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    flow.add_trade(parse_trade(raw_trade(T0 + timedelta(seconds=0.02), 50.0, price=PRICE + 0.5)))
    flow.add_book(parse_book(raw_book(T0 + timedelta(seconds=0.05), 2, asks=[(PRICE + 0.5, 0)])))
    (book,) = books(flow.drain(T0 + timedelta(seconds=0.1)))
    assert book.data.pulled == []


def test_liquidity_added_is_flagged_and_small_requotes_are_not() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    flow.add_book(
        parse_book(raw_book(T0, 2, bids=[(PRICE - 1.0, 40.0)], asks=[(PRICE + 1.0, 0.0)]))
    )
    (book,) = books(flow.drain(T0 + timedelta(seconds=0.1)))
    assert book.data.added == [(PRICE - 1.0, 30.0)]
    assert book.data.pulled == []  # 2 BTC left: under the 5 BTC flag


def test_a_quiet_book_sends_a_keepalive_each_second() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    assert flow.drain(T0 + timedelta(seconds=0.5)) == []
    (book,) = books(flow.drain(T0 + timedelta(seconds=1)))
    assert (book.data.bids, book.data.asks) == ([], [])


def test_a_book_sequence_gap_stops_the_book_until_a_new_snapshot() -> None:
    flow = Flow("BTC")
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    gap = raw_book(T0, 5, asks=[(PRICE + 0.5, 0)])  # prev 4, the flow has 1
    assert flow.add_book(parse_book(gap)) is False
    assert not flow.book_ok
    assert books(flow.drain(T0 + timedelta(seconds=2))) == []
    assert flow.add_book(parse_book(snapshot(change_id=9))) is True
    assert flow.book_ok


def test_trades_carry_btc_large_and_block_and_repeats_are_dropped() -> None:
    flow = Flow("BTC")
    flow.add_trade(parse_trade(raw_trade(T0, 0.4, seq=1)))
    flow.add_trade(parse_trade(raw_trade(T0, 25.0, "sell", seq=2)))
    flow.add_trade(parse_trade(raw_trade(T0, 6.0, seq=3, block_trade_id="B1")))
    flow.add_trade(parse_trade(raw_trade(T0, 6.0, seq=2)))  # a reconnect repeating one
    (message,) = flow.drain(T0)
    assert isinstance(message, TradeMessage)
    got = [(t.amount_btc, t.side, t.large, t.block) for t in message.data.trades]
    assert got == [
        (0.4, "buy", False, False),
        (25.0, "sell", True, False),
        (6.0, "buy", False, True),
    ]
    assert message.data.trades[1].amount == 2_500_000.0


def test_a_new_page_gets_the_last_5_minutes_of_trades_and_the_book() -> None:
    flow = Flow("BTC")
    flow.add_trade(parse_trade(raw_trade(T0 - timedelta(minutes=6), 2.0, seq=1)))
    flow.add_trade(parse_trade(raw_trade(T0 - timedelta(minutes=1), 3.0, seq=2)))
    flow.add_book(parse_book(snapshot()))
    flow.drain(T0)
    trades, day, book = flow.welcome(T0)
    assert isinstance(trades, TradeMessage) and isinstance(book, BookMessage)
    assert isinstance(day, DayDeltaMessage)
    assert [t.amount_btc for t in trades.data.trades] == [3.0]
    assert [t.seq for t in trades.data.trades] == [2]
    assert book.data.snapshot is True
    assert book.data.asks == [(PRICE + 0.5, 50.0), (PRICE + 1.0, 2.0)]


def test_trades_carry_the_millisecond_and_the_sequence_of_a_sweep() -> None:
    """#113: the fills of one aggressive order share a millisecond; `seq` orders them."""
    flow = Flow("BTC")
    at = T0 + timedelta(milliseconds=250)
    for seq, price in enumerate((44_250.0, 44_251.0, 44_253.5), start=10):
        flow.add_trade(parse_trade(raw_trade(at, 0.1, seq=seq, price=price)))
    (message,) = flow.drain(T0 + timedelta(seconds=1))
    assert isinstance(message, TradeMessage)
    assert [t.seq for t in message.data.trades] == [10, 11, 12]
    text = message.model_dump_json()
    assert text.count('"time":"2026-12-18T14:00:00.250Z"') == 3


def test_the_day_delta_counts_one_sweep_as_one_order_by_its_size() -> None:
    """#113: the cumulative delta since 00:00 UTC, by aggregated order size, for any filter."""
    flow = Flow("BTC")
    at = T0 + timedelta(milliseconds=5)
    for seq in range(1, 8):  # 7 buy fills of one millisecond: 0.7 BTC
        flow.add_trade(parse_trade(raw_trade(at, 0.1, seq=seq)))
    flow.add_trade(parse_trade(raw_trade(at, 0.05, "sell", seq=8)))  # another order, same ms
    flow.add_trade(parse_trade(raw_trade(T0 + timedelta(seconds=1), 2.0, "sell", seq=9)))
    block = raw_trade(T0 + timedelta(seconds=2), 9.0, seq=10, block_trade_id="B")
    flow.add_trade(parse_trade(block))
    flow.drain(T0 + timedelta(seconds=3))
    (day,) = [m for m in flow.welcome(T0 + timedelta(seconds=3)) if isinstance(m, DayDeltaMessage)]
    assert day.data.day.isoformat() == "2026-12-18"
    assert day.data.since == at  # the server started counting at its first trade
    assert day.data.net == [(5, -0.05), (70, 0.7), (200, -2.0)]  # the block is not counted


def test_the_day_delta_starts_again_at_midnight_and_counts_only_sent_trades() -> None:
    flow = Flow("BTC")
    flow.add_trade(parse_trade(raw_trade(T0, 3.0, seq=1)))
    flow.drain(T0)
    next_day = datetime(2026, 12, 19, 0, 0, 1, tzinfo=UTC)
    (day,) = [m for m in flow.welcome(next_day) if isinstance(m, DayDeltaMessage)]
    assert day.data.since == datetime(2026, 12, 19, tzinfo=UTC) and day.data.net == []
    flow.add_trade(parse_trade(raw_trade(next_day, 1.0, seq=2)))
    # not drained yet: the page gets it in the next `trade` message and adds it itself
    (day,) = [m for m in flow.welcome(next_day) if isinstance(m, DayDeltaMessage)]
    assert day.data.net == []
    flow.drain(next_day)
    (day,) = [m for m in flow.welcome(next_day) if isinstance(m, DayDeltaMessage)]
    assert day.data.net == [(100, 1.0)]


def test_size_buckets_are_hundredths_rounded_down() -> None:
    assert [size_bucket(b) for b in (0.995, 1.0, 1.004, 0.3, 0.29999999)] == [99, 100, 100, 30, 29]


# --- the server --------------------------------------------------------------------------------


async def quiet_market(on_state: Callable[[bool], None]) -> AsyncGenerator[Any, None]:
    on_state(True)
    await asyncio.sleep(3600)
    yield None  # never reached


def client_for(feed: Callable[[], AsyncGenerator[tuple[str, Any], None]]) -> TestClient:
    market = MarketService(Market("BTC", [], started=T0), quiet_market, settings=Settings())
    flow = FlowService(Flow("BTC"), feed, publish_every=0.05)
    return TestClient(create_app(market, None, flow))


def receive_until(ws: Any, done: Callable[[dict[str, Any]], bool], limit: int = 500) -> Any:
    for _ in range(limit):
        message = ws.receive_json()
        if done(message):
            return message
    raise AssertionError(f"not received in {limit} messages")


def test_the_tape_is_live() -> None:
    """Scenario: the tape is live. When a trade prints on Deribit, then it is at the top of the
    tape within 1 second (the server's part: it reaches the page well within 1 s)."""
    sent: dict[str, float] = {}

    async def feed() -> AsyncGenerator[tuple[str, Any], None]:
        yield BOOK, snapshot(datetime.now(UTC))
        for seq in range(1, 200):
            await asyncio.sleep(0.05)
            sent[f"T{seq}"] = time.monotonic()
            yield TRADES, [raw_trade(datetime.now(UTC), 7.5, seq=seq)]

    with client_for(feed) as client, client.websocket_connect("/ws/flow") as ws:
        delays = []
        for _ in range(5):
            message = receive_until(ws, lambda m: m["type"] == "trade")
            assert message["v"] == 1 and message["asset"] == "BTC"
            for trade in message["data"]["trades"]:
                assert trade["amount_btc"] == 7.5 and trade["side"] == "buy"
                delays.append(time.monotonic() - sent[trade["id"]])
        assert delays and max(delays) < 1.0


def test_book_messages_are_throttled_to_10_a_second() -> None:
    async def feed() -> AsyncGenerator[tuple[str, Any], None]:
        yield BOOK, snapshot(datetime.now(UTC))
        for change in range(2, 100_000):  # a change every 5 ms: 200 a second
            await asyncio.sleep(0.005)
            size = 1.0 + change % 7
            yield BOOK, raw_book(datetime.now(UTC), change, bids=[(PRICE - 1.0, size)])

    market = MarketService(Market("BTC", [], started=T0), quiet_market)
    flow = FlowService(Flow("BTC"), feed)  # the real 100 ms
    with (
        TestClient(create_app(market, None, flow)) as client,
        client.websocket_connect("/ws/flow") as ws,
    ):
        receive_until(ws, lambda m: m["type"] == "book")
        start = time.monotonic()
        count = 0
        while time.monotonic() - start < 1.0:
            receive_until(ws, lambda m: m["type"] == "book")
            count += 1
        assert 3 <= count <= 11


def test_a_sequence_gap_subscribes_again() -> None:
    calls = []

    async def feed() -> AsyncGenerator[tuple[str, Any], None]:
        calls.append(1)
        now = datetime.now(UTC)
        yield BOOK, snapshot(now, change_id=10 * len(calls))
        if len(calls) == 1:
            yield BOOK, raw_book(now, 99, asks=[(PRICE + 0.5, 0)])  # a gap
        await asyncio.sleep(3600)

    with client_for(feed) as client, client.websocket_connect("/ws/flow") as ws:
        receive_until(ws, lambda m: m["type"] == "book")
        deadline = time.monotonic() + 2
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(calls) == 2
