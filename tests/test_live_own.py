"""The #12 point 3 runner through our own order client (#100), on the fake Deribit.

No network and no NautilusTrader: the strategy's decisions (`spikes/nautilus/rules.py`, shared
with `WallStopStrategy`) drive the real `DeribitOrderClient` against `FakeDeribit`.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.data.candles import Candle, Side, Trade
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from spikes.nautilus import live_own
from spikes.nautilus.live_own import CandleCloser, OwnWallStop
from spikes.nautilus.rules import entry_prices, initial_stop, walls_fresh
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, NOW_MS, SECRET, FakeDeribit

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
S30 = timedelta(seconds=30)


def walls(at: datetime = T0, put_low: float = 43_000.25) -> WallRow:
    return WallRow(
        time=at,
        asset="BTC",
        spot=44_000.0,
        expiry=None,
        call_wall=46_000.0,
        put_wall=43_500.0,
        call_low=45_425.0,
        call_high=46_575.0,
        put_low=put_low,
        put_high=44_043.75,
        flip=43_800.0,
        regime="POSITIVE",
        score=None,
    )


def candle(start: datetime, high: float, low: float, close: float) -> Candle:
    return Candle(start, S30, close, high, low, close, 10.0, 10.0, 2)


def client(fake: FakeDeribit) -> DeribitOrderClient:
    return DeribitOrderClient(
        SecretStr(CLIENT_ID),
        SecretStr(SECRET),
        "testnet",
        INSTRUMENT,
        connect=fake.connect,
        run="r1",
        request_timeout=1.0,
        now_ms=lambda: NOW_MS,
    )


def test_the_rules_are_the_strategys() -> None:
    assert entry_prices(44_000.0, 0.5, 4) == (44_000.5, 44_002.5)
    assert initial_stop(43_900.0, 43_000.25, 0.5) == 43_000.0  # rounded down to the tick
    assert initial_stop(43_900.0, 44_000.0, 0.5) == 43_900.0
    assert walls_fresh(T0, True, T0 + timedelta(minutes=2))
    assert not walls_fresh(T0, True, T0 + timedelta(minutes=2, seconds=1))
    assert not walls_fresh(T0, False, T0) and not walls_fresh(None, True, T0)


def test_an_entry_after_a_lower_close_then_protected_then_closed_at_the_end() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        orders = client(fake)
        await orders.start()
        strategy = OwnWallStop(orders)
        strategy.on_walls(walls())
        await strategy.on_candle(candle(T0, 44_020.0, 43_990.0, 44_010.0))
        await strategy.on_candle(candle(T0 + S30, 44_005.0, 43_950.0, 43_960.0))
        [sent] = fake.called("private/buy")
        assert sent["type"] == "stop_limit" and sent["amount"] == 10.0
        assert sent["trigger_price"] == 44_005.5 and sent["price"] == 44_007.5
        entry = orders.state.entries[sent["label"]]
        assert entry.request.stop_price == 43_000.0

        new = fake.trigger(entry.order_ids[0])
        fake.fill(new["order_id"], 10.0)
        for _ in range(100):
            if entry.protected and fake.stops():
                break
            await asyncio.sleep(0.005)
        assert fake.stops()[0]["trigger_price"] == 43_000.0

        # filled: the next lower close neither cancels it nor enters again
        await strategy.on_candle(candle(T0 + 2 * S30, 44_000.0, 43_900.0, 43_910.0))
        assert len(fake.called("private/buy")) == 1 and fake.called("private/cancel") == []

        await strategy.stop()
        assert fake.position == 0.0 and fake.open == {}
        [line] = strategy.summary()
        assert "filled 10 USD, protected by" in line
        await orders.close()

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_an_untriggered_entry_is_cancelled_at_the_next_close() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        orders = client(fake)
        await orders.start()
        strategy = OwnWallStop(orders)
        strategy.on_walls(walls())
        await strategy.on_candle(candle(T0, 44_020.0, 43_990.0, 44_010.0))
        await strategy.on_candle(candle(T0 + S30, 44_005.0, 43_950.0, 43_960.0))
        await strategy.on_candle(candle(T0 + 2 * S30, 43_970.0, 43_955.0, 43_965.0))
        assert len(fake.called("private/cancel")) == 1 and strategy.entries == 0
        assert "cancelled" in strategy.notes[-1]
        [line] = strategy.summary()
        assert "not filled" in line
        await orders.close()

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_no_entry_on_stale_walls() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        orders = client(fake)
        await orders.start()
        strategy = OwnWallStop(orders)
        strategy.on_walls(walls(at=T0 - timedelta(minutes=5)))
        await strategy.on_candle(candle(T0, 44_020.0, 43_990.0, 44_010.0))
        await strategy.on_candle(candle(T0 + S30, 44_005.0, 43_950.0, 43_960.0))
        assert fake.called("private/buy") == []
        assert "stale or missing" in strategy.notes[-1]
        await orders.close()

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_candles_close_when_the_next_bucket_starts() -> None:
    closer = CandleCloser(skip_first=False)
    t = [
        Trade(T0 + timedelta(seconds=1), 100.0, 10.0, Side.BUY, "1", seq=1),
        Trade(T0 + timedelta(seconds=20), 102.0, 10.0, Side.BUY, "2", seq=2),
        Trade(T0 + timedelta(seconds=25), 99.0, 10.0, Side.SELL, "3", seq=3, off_book=True),
        Trade(T0 + timedelta(seconds=31), 101.0, 10.0, Side.SELL, "4", seq=4),
    ]
    assert closer.add(t[0]) == [] and closer.add(t[1]) == [] and closer.add(t[2]) == []
    [closed] = closer.add(t[3])
    assert (closed.start, closed.high, closed.low, closed.close) == (T0, 102.0, 100.0, 102.0)


def test_not_testnet_it_does_not_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """DERIBIT_ENV=live: the runner stops before any connection (no .env read: cwd is empty)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DERIBIT_ENV", "live")
    monkeypatch.setenv("DERIBIT_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("DERIBIT_CLIENT_SECRET", SECRET)
    assert asyncio.run(live_own.run(0.01, 10.0, 1)) == 2


def test_the_first_partial_candle_is_dropped() -> None:
    closer = CandleCloser()
    trades = [
        Trade(T0 + timedelta(seconds=s), 100.0 + s, 10.0, Side.BUY, str(s), seq=s)
        for s in (20, 31, 61)
    ]
    assert closer.add(trades[0]) == [] and closer.add(trades[1]) == []  # joined at 12:00:20
    [closed] = closer.add(trades[2])
    assert closed.start == T0 + S30
