"""The order client's reconnect (#242): never given up, one at a time, from the first gap.

2026-12-22 on testnet: a loss during a running reconnect started a second one and moved the
gap's start forward, so the replay missed a stop fill; later an HTTP 502 at the handshake
(`websockets.InvalidStatus`) ended the reconnect task for good and the bot stayed offline for
~20 h. No network: Deribit is `FakeDeribit`; the credentials are made up.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

from agentic_daytrade_lab.execution.client import (
    REPLAY_MARGIN_MS,
    Connect,
    DeribitOrderClient,
)
from tests.fake_deribit import (
    CLIENT_ID,
    CLOSED,
    INSTRUMENT,
    NOW_MS,
    SECRET,
    FakeConnection,
    FakeDeribit,
)
from tests.test_execution import (  # noqa: F401  (the autouse fixture: no real key)
    RUN,
    buy_stop,
    no_real_trading_key,
    run,
    until,
)


def make_client(
    connect: Connect, now_ms: Callable[[], int] = lambda: NOW_MS + 150, **options: Any
) -> DeribitOrderClient:
    """A client on the fake exchange through `connect`, which may refuse a handshake."""
    return DeribitOrderClient(
        SecretStr(CLIENT_ID),
        SecretStr(SECRET),
        "testnet",
        INSTRUMENT,
        connect=connect,
        run=RUN,
        request_timeout=1.0,
        now_ms=now_ms,
        **options,
    )


def bad_gateway() -> InvalidStatus:
    return InvalidStatus(Response(502, "Bad Gateway", Headers(), b"temporarily_unavailable"))


def test_a_502_during_reconnect_is_retried(caplog: pytest.LogCaptureFixture) -> None:
    """Given the connection is lost, when the next handshake raises InvalidStatus(502), then
    the client logs "reconnect failed" and retries with backoff, and reconnects when the
    server answers again."""
    caplog.set_level(logging.WARNING)

    async def scenario() -> None:
        fake = FakeDeribit()
        refusals = [bad_gateway(), bad_gateway()]

        async def connect(url: str) -> FakeConnection:
            if len(fake.connections) >= 1 and refusals:
                raise refusals.pop(0)
            return await fake.connect(url)

        bot = make_client(connect, max_backoff=0.5)
        await bot.start()
        fake.drop()
        await until(lambda: not bot.ready.is_set())

        await until(lambda: bot.reconnects == 1 and bot.ready.is_set(), within=4.0)
        assert refusals == []
        failed = [r.getMessage() for r in caplog.records if "reconnect failed" in r.getMessage()]
        assert len(failed) == 2 and all("InvalidStatus" in m for m in failed)
        assert "retrying in 0.5 s" in failed[0] and "retrying in 0.5 s" in failed[1]  # capped
        assert bot.halted is None
        await bot.close()

    run(scenario)


def test_any_error_of_an_attempt_is_retried() -> None:
    """Not only the network's errors: whatever an attempt raises, the task goes on."""

    async def scenario() -> None:
        fake = FakeDeribit()
        failures = [RuntimeError("something unexpected")]

        async def connect(url: str) -> FakeConnection:
            if len(fake.connections) >= 1 and failures:
                raise failures.pop(0)
            return await fake.connect(url)

        bot = make_client(connect)
        await bot.start()
        fake.drop()
        await until(lambda: bot.reconnects == 1 and bot.ready.is_set(), within=3.0)
        await bot.close()

    run(scenario)


def test_close_ends_a_reconnect_that_keeps_failing() -> None:
    """The reconnect ends only when the client is closed."""

    async def scenario() -> None:
        fake = FakeDeribit()

        async def connect(url: str) -> FakeConnection:
            if fake.connections:
                raise bad_gateway()
            return await fake.connect(url)

        bot = make_client(connect)
        await bot.start()
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        await asyncio.sleep(0.6)  # one failed attempt
        reconnecting = bot._reconnecting
        assert reconnecting is not None and not reconnecting.done()
        await bot.close()
        assert reconnecting.done() and bot.reconnects == 0

    run(scenario)


def test_a_loss_during_a_reconnect_keeps_the_earliest_gap_start() -> None:
    """Given the connection was lost at T1 and a reconnect is running, when the connection is
    lost again at T2 > T1, then no second reconnect task starts, the reconcile reads the
    account's trades since T1 - margin, and a stop fill between T1 and T2 is taken as the
    trade's fill."""
    t1 = NOW_MS + 1_000
    t2 = t1 + 60_000

    async def scenario() -> None:
        fake = FakeDeribit()
        clock = [NOW_MS]

        async def connect(url: str) -> FakeConnection:
            conn = await fake.connect(url)
            if len(fake.connections) == 2:  # the first reconnect's connection drops at once
                clock[0] = t2
                conn.inbox.put_nowait(CLOSED)
            return conn

        bot = make_client(connect, now_ms=lambda: clock[0])
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        new = fake.trigger(entry.order_ids[0])
        fake.fill(new["order_id"], 10.0)
        await until(lambda: entry.protected and bool(fake.stops()))
        [stop] = fake.stops()

        clock[0] = t1
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        fake.connections[-1].inbox = asyncio.Queue()  # what follows reaches no one
        fake.now_ms = t1 + 5_000
        fake.fill(stop["order_id"], 10.0, 43_500.0, push_order=False, push_trade=False)
        assert fake.position == 0

        await until(lambda: bot.reconnects == 1 and bot.ready.is_set(), within=4.0)
        await asyncio.sleep(0.1)  # a second reconnect, were there one, would show now
        assert bot.reconnects == 1
        assert fake.methods().count("public/auth") == 3  # start, the dropped try, the reconnect
        [replay] = fake.called("private/get_user_trades_by_instrument")
        assert replay["start_timestamp"] == t1 - REPLAY_MARGIN_MS
        assert entry.stop is not None and entry.stop.fired
        assert bot.state.position == 0
        assert bot.halted is None
        assert bot._lost_at_ms is None  # reconciled: the next loss starts a new gap
        await bot.close()

    run(scenario)
