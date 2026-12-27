"""#328 follow-up: the cross-asset recorder's live path, on Binance's real messages.

Deployed on Sunday 27/12/2026, the recorder wrote bars only from its REST backfill: the
WebSocket on the legacy `wss://fstream.binance.com/stream` path connected and then sent nothing
(BTCUSDT neither), while the same subscription on `/market/stream` sends a mark price every
second. The fake Binance here behaves the same way, and the fixture is a minute of QQQUSDT
captured from the real public stream that day (public market data, nothing about who asked).
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, aclosing, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import websockets

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.xmarkets import (
    BY_SYMBOL,
    GRACE,
    ONE_MINUTE,
    Connected,
    Instrument,
    KlineUpdate,
    MarkUpdate,
    Socket,
    StreamItem,
    XBar,
    XmarketsRecorder,
    XmarketStore,
    binance_stream,
    parse_message,
)
from tests.test_xmarkets import FakeClock, bar, mark, minute_of_marks, no_sleep

FIXTURE = Path(__file__).parent / "fixtures" / "xmarkets" / "binance_qqq_market_stream.jsonl"
"""74 raw messages of `qqqusdt@markPrice@1s/qqqusdt@kline_1m`, 15:49:58-15:51:03 UTC on
Sunday 27/12/2026 (US markets closed): a mark price every second, sparse klines."""
MINUTE = datetime(2026, 12, 27, 15, 50, tzinfo=UTC)
QQQ = BY_SYMBOL["QQQUSDT"]


def raw_messages() -> list[str]:
    return FIXTURE.read_text().splitlines()


class SilentSocket:
    """Binance's legacy path: the connection is accepted, then nothing is ever sent."""

    async def recv(self) -> str | bytes:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class ScriptedSocket:
    """Sends the messages, then closes the connection as Binance does."""

    def __init__(self, messages: list[str]) -> None:
        self._messages = list(messages)

    async def recv(self) -> str | bytes:
        if not self._messages:
            raise websockets.ConnectionClosedOK(None, None)
        return self._messages.pop(0)


class FakeBinance:
    """`connect` for `binance_stream`: the fixture on `/market/stream`, silence elsewhere."""

    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        self.urls: list[str] = []

    def __call__(self, url: str) -> AbstractAsyncContextManager[Socket]:
        self.urls.append(url)
        return self._open(url)

    @asynccontextmanager
    async def _open(self, url: str) -> AsyncGenerator[Socket]:
        if urlsplit(url).path == "/market/stream":
            yield ScriptedSocket(self.messages)
        else:
            yield SilentSocket()


def test_binances_real_messages_parse() -> None:
    parsed = [parse_message(json.loads(m)) for m in raw_messages()]
    marks = [p for p in parsed if isinstance(p, MarkUpdate)]
    klines = [p for p in parsed if isinstance(p, KlineUpdate)]
    assert len(marks) + len(klines) == len(parsed) == 74
    assert all(m.symbol == "QQQUSDT" and m.index and m.mark for m in marks)
    assert all(m.funding_rate == 0.0 for m in marks)  # "0.00000000": a rate, not a price
    assert sum(MINUTE <= m.time < MINUTE + ONE_MINUTE for m in marks) == 60
    closed = [k for k in klines if k.closed]
    assert [k.start for k in closed] == [MINUTE - ONE_MINUTE, MINUTE]
    assert closed[-1].trades == 49 and closed[-1].close == 680.13


def test_the_stream_connects_to_binances_market_path_and_yields_its_messages() -> None:
    binance = FakeBinance(raw_messages())

    async def first_connection() -> list[StreamItem]:
        items: list[StreamItem] = []
        stream = binance_stream(["QQQUSDT"], connect=binance, sleep=no_sleep)
        async with asyncio.timeout(5):  # a guard: the legacy path never answers
            async for item in stream:
                if isinstance(item, Connected) and items:
                    break
                items.append(item)
        await stream.aclose()
        return items

    items = asyncio.run(first_connection())
    assert urlsplit(binance.urls[0]).path == "/market/stream"
    assert isinstance(items[0], Connected) and len(items) == 75


def test_a_silent_socket_is_dropped_and_reconnected(caplog: pytest.LogCaptureFixture) -> None:
    """The watchdog's first half: open but silent for `idle_s` (a mark price is due every
    second) is a dead connection."""
    connects: list[str] = []

    @asynccontextmanager
    async def silent(url: str) -> AsyncGenerator[Socket]:
        connects.append(url)
        yield SilentSocket()

    async def two_connects() -> list[StreamItem]:
        stream = binance_stream(["QQQUSDT"], idle_s=0.01, connect=silent, sleep=no_sleep)
        items = [await anext(stream), await anext(stream)]
        await stream.aclose()
        return items

    with caplog.at_level(logging.WARNING):
        items = asyncio.run(two_connects())
    assert all(isinstance(i, Connected) for i in items) and len(connects) == 2
    assert "no message for" in caplog.text


def test_binances_real_weekend_minute_is_written_by_the_live_path(tmp_path: Path) -> None:
    """The production bug: the real messages, through the real stream and recorder, with the
    clock at each message's exchange time (as the recorder's ticker sees it). On a closed
    Sunday the index still moves every second: the minute is stored, flagged out of session."""
    clock = FakeClock(datetime(2026, 12, 27, 15, 49, 58, 500_000, tzinfo=UTC))
    binance = FakeBinance(raw_messages())
    holder: list[XmarketsRecorder] = []

    async def stream() -> AsyncGenerator[StreamItem]:
        connects = 0
        upstream = binance_stream(["QQQUSDT"], clock=clock, connect=binance, sleep=no_sleep)
        async with aclosing(upstream):
            async for item in upstream:
                if isinstance(item, Connected):
                    connects += 1
                    if connects > 1:  # the fixture is over and Binance closed the stream
                        clock.now = MINUTE + ONE_MINUTE + GRACE  # the ticker's next close
                        await holder[0].tick()
                        return
                else:
                    clock.now = item.time + timedelta(milliseconds=50)
                    await holder[0].tick()
                yield item

    recorder = XmarketsRecorder(
        XmarketStore(tmp_path), stream, None, instruments=[QQQ], clock=clock, sleep=no_sleep
    )
    holder.append(recorder)

    async def scenario() -> None:
        async with asyncio.timeout(10):  # a guard: on the legacy path nothing ever arrives
            await recorder.run()

    asyncio.run(scenario())
    stored = recorder.store.read("QQQUSDT", ONE_MINUTE, MINUTE, MINUTE + ONE_MINUTE)
    assert len(stored) == 1
    minute = stored[0]
    parsed = [parse_message(json.loads(m)) for m in raw_messages()]
    marks = [p for p in parsed if isinstance(p, MarkUpdate)]
    in_minute = [m.index for m in marks if MINUTE <= m.time < MINUTE + ONE_MINUTE]
    assert (minute.index_open, minute.index_close) == (in_minute[0], in_minute[-1])
    assert minute.index_updates == 60 and minute.source == "live"
    # #335: Binance sent this minute's final closed kline 3.0 s after the minute (15:51:03.001);
    # with the former 2 s grace it was dropped as late, and its 49 trades with it
    assert (minute.trades, minute.last_close) == (49, 680.13)
    assert not minute.in_session and not minute.us_cash
    end = MINUTE + ONE_MINUTE
    assert recorder.live_ends == {"QQQUSDT": end}
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + GRACE + timedelta(seconds=1)) == 0


def test_the_watchdog_reconnects_when_messages_arrive_but_no_bar_closes(tmp_path: Path) -> None:
    """The watchdog's second half: the socket talks (here, about a symbol we do not record)
    but no live bar closes for `stall`: the recorder drops the stream and connects again."""
    start = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
    clock = FakeClock(start)
    holder: list[XmarketsRecorder] = []
    opened: list[int] = []
    closed: list[int] = []

    def stream() -> AsyncGenerator[StreamItem]:
        opened.append(len(opened))
        return first() if len(opened) == 1 else second()

    async def first() -> AsyncGenerator[StreamItem]:
        try:
            yield Connected(start)
            for k in range(1, 200):
                clock.now = start + timedelta(seconds=k)
                await holder[0].tick()
                yield mark(clock.now, 600.0, symbol="SPYUSDT")
        finally:
            closed.append(1)

    async def second() -> AsyncGenerator[StreamItem]:
        back = clock.now
        minute = back.replace(second=0, microsecond=0) + ONE_MINUTE
        yield Connected(back)
        for update in minute_of_marks(minute, 680.0):
            clock.now = update.time
            yield update
        clock.now = minute + ONE_MINUTE + GRACE
        await holder[0].tick()

    recorder = XmarketsRecorder(
        XmarketStore(tmp_path), stream, None, instruments=[QQQ], clock=clock, sleep=no_sleep
    )
    holder.append(recorder)
    asyncio.run(recorder.run())
    assert len(opened) == 2 and closed == [1] and recorder.reconnects == 1
    stall_at = start + recorder.stall
    assert stall_at < clock.now  # the first stream was dropped once the stall passed
    stored = recorder.store.read("QQQUSDT", ONE_MINUTE, start, clock.now)
    assert len(stored) == 1 and stored[0].index_updates == 60


def test_a_backfill_alone_leaves_the_health_check_failing(tmp_path: Path) -> None:
    """Connected, the REST backfill fills the gap, and the live stream sends nothing: the bar
    files are fresh, the health check is not."""
    at = datetime(2026, 12, 27, 15, 32, 55, tzinfo=UTC)
    clock = FakeClock(at)

    def rest(instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        return [bar(end - ONE_MINUTE, source="rest")]

    async def stream() -> AsyncGenerator[StreamItem]:
        yield Connected(at)
        await asyncio.sleep(0)

    recorder = XmarketsRecorder(
        XmarketStore(tmp_path), stream, rest, instruments=[QQQ], clock=clock, sleep=no_sleep
    )
    asyncio.run(recorder.run())
    end = datetime(2026, 12, 27, 15, 33, tzinfo=UTC)
    assert health.xmarkets_last_ends(tmp_path) == {"QQQUSDT": end}
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + timedelta(seconds=5)) == 1
