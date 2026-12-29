"""#412: the flow recorder is live within seconds of a restart, the day's history comes later.

Replaying 800k+ history trades before the first live second left the flow stale ~6.5 minutes
after every restart. Now the live seconds close at once; the fields that need the history (the
CVD since 00:00 UTC, the large-print threshold and the large prints) are None until it is in,
never guessed, and filled from the next row on. No network: fabricated trades, a fake stream.
"""

import asyncio
import threading
from collections.abc import AsyncGenerator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.cli import record_flow
from agentic_daytrade_lab.data.deribit import to_ms, trades_channel
from agentic_daytrade_lab.data.flow import (
    FlowEngine,
    FlowHistory,
    build_history,
    flow_features,
)
from agentic_daytrade_lab.data.store import FlowStore

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
MIDNIGHT = T0.replace(hour=0)
INSTRUMENT = "BTC-PERPETUAL"


def at(second: float) -> datetime:
    return T0 + timedelta(seconds=second)


def history_trades(count: int, last_seq: int) -> list[Trade]:
    """`count` trades spread over the day before T0, ending at sequence `last_seq`."""
    span = (T0 - MIDNIGHT).total_seconds()
    first = last_seq - count + 1
    return [
        Trade(
            MIDNIGHT + timedelta(seconds=span * i / count),
            100.0,
            float(1 + i % 7) * (50 if i % 101 == 0 else 1),
            Side.BUY if i % 3 else Side.SELL,
            seq=first + i,
        )
        for i in range(count)
    ]


# --- The engine -------------------------------------------------------------------------------


def test_while_warming_the_history_fields_are_none_and_the_rest_is_live() -> None:
    engine = FlowEngine(warming=True)
    engine.add_trade(Trade(at(0.1), 100, 5, Side.BUY, seq=1_001))
    engine.add_trade(Trade(at(0.2), 100, 2, Side.SELL, seq=1_002))
    (row,) = engine.close(at(1))
    assert (row.buy_volume, row.sell_volume, row.delta, row.trades) == (5, 2, 3, 2)
    assert row.cvd is None and row.large_threshold is None
    assert row.large_prints is None and row.large_volume is None
    assert engine.warming


def test_after_the_history_the_rows_match_a_replay_of_the_whole_day() -> None:
    """The overlap (history trades the stream also gave) is not counted twice, and every row
    after the history is in equals what one batch run over the whole day computes."""
    history = history_trades(5_000, last_seq=5_000)
    live = [
        Trade(at(s / 10), 100.0, float(1 + s % 5) * (80 if s % 17 == 0 else 1), Side.BUY, seq=n)
        for n, s in zip(range(4_991, 5_100), range(0, 109 * 2, 2), strict=True)
    ]  # the stream starts at 4,991: the history's last ten trades are repeated
    history = [
        *history[:-10],
        *(Trade(t.time, 100.0, t.amount, t.side, seq=t.seq) for t in live[:10]),
    ]

    engine = FlowEngine(warming=True)
    rows = []
    for trade in live[:25]:  # seconds 0-4
        engine.add_trade(trade)
    rows += engine.close(at(5))
    engine.apply_history(build_history(history, keep_from=at(-60)))
    for trade in live[25:]:
        engine.add_trade(trade)
    rows += engine.close(at(25))

    assert [r.time for r in rows] == [at(s) for s in range(25)]  # no gap
    warming, warmed = rows[:5], rows[5:]
    assert all(r.cvd is None and r.large_prints is None for r in warming)
    assert all(r.cvd is not None and r.large_prints is not None for r in warmed)
    whole_day = flow_features([*history, *live], [], now=at(25))
    expected = {r.time: r for r in whole_day}
    for row in warmed:
        assert row.cvd == pytest.approx(expected[row.time].cvd)
        assert row.large_threshold == pytest.approx(expected[row.time].large_threshold)
        assert (row.large_prints, row.large_volume) == (
            expected[row.time].large_prints,
            expected[row.time].large_volume,
        )


def test_a_history_of_yesterday_leaves_a_new_days_live_cvd_alone() -> None:
    """00:00 UTC passed while the history was read: the stream saw the whole new day."""
    engine = FlowEngine(warming=True)
    before = T0.replace(hour=23, minute=59, second=59)
    engine.add_trade(Trade(before + timedelta(seconds=0.5), 100, 4, Side.BUY, seq=10))
    engine.add_trade(Trade(before + timedelta(seconds=1.5), 100, 3, Side.BUY, seq=11))
    engine.close(before + timedelta(seconds=2))
    engine.apply_history(build_history([Trade(before, 100, 9, Side.SELL, seq=9)], at(-60)))
    engine.add_trade(Trade(before + timedelta(seconds=2.5), 100, 1, Side.BUY, seq=12))
    (row,) = engine.close(before + timedelta(seconds=3))
    assert row.cvd == 4  # 3 + 1 since 00:00 UTC; yesterday's -9 not added


def test_the_history_keeps_only_the_last_hour_of_sizes() -> None:
    built = build_history(history_trades(20_000, last_seq=20_000), keep_from=at(-60))
    assert built.trades == 20_000
    assert built.sizes[-1][0] - built.sizes[0][0] <= timedelta(hours=1)
    assert len(built.sizes) < 2_000


def test_a_stream_older_than_the_kept_history_is_refused_not_guessed() -> None:
    built = build_history(history_trades(100, last_seq=100), keep_from=at(-60))
    with pytest.raises(ValueError, match="older than the kept history"):
        built.cvd_before(50)
    assert FlowHistory(keep_from=at(0)).cvd_before(None) == 0.0


# --- The recorder -----------------------------------------------------------------------------


def trades_message(*trades: Trade) -> tuple[str, Any]:
    return trades_channel(INSTRUMENT), [
        {
            "timestamp": to_ms(t.time),
            "price": t.price,
            "amount": t.amount,
            "direction": t.side.value,
            "trade_seq": t.seq,
            "trade_id": str(t.seq),
        }
        for t in trades
    ]


def test_the_first_live_row_comes_at_once_with_a_large_history(tmp_path: Path) -> None:
    """A 300k-trade history that is still being read: the first live second is written at its
    end, with the CVD None; once the history is in, the next rows carry the day's CVD."""
    store = FlowStore(tmp_path)
    history = history_trades(300_000, last_seq=300_000)
    release, read = threading.Event(), threading.Event()

    def slow_history() -> Iterator[Trade]:
        release.wait(timeout=30)
        yield from history
        read.set()

    now = [at(0) - timedelta(microseconds=1)]  # the ticker's first wait is then 1 µs, not 1 s
    seconds = 0

    async def next_second() -> None:
        """Move the clock past the next second's end and wait until its row is written."""
        nonlocal seconds
        seconds += 1
        now[0] = at(seconds) + timedelta(microseconds=999_999 - 1)
        while not [r for r in store.read_recent(INSTRUMENT) if r.end >= at(seconds)]:
            await asyncio.sleep(0)

    async def stream() -> AsyncGenerator[tuple[str, Any], None]:
        yield trades_message(Trade(at(0.5), 100, 5, Side.BUY, seq=300_001))
        await next_second()  # the first live second, while the history is still unread
        assert not read.is_set()
        release.set()
        while not read.is_set():
            await asyncio.sleep(0)
        while not [r for r in store.read_recent(INSTRUMENT) if r.cvd is not None]:
            yield trades_message(Trade(at(seconds + 0.5), 100, 1, Side.BUY, seq=300_001 + seconds))
            await next_second()

    asyncio.run(record_flow(store, INSTRUMENT, stream, slow_history, clock=lambda: now[0]))

    rows = store.read_recent(INSTRUMENT)
    first = rows[0]
    assert first.time == at(0) and first.end - at(0) <= timedelta(seconds=1)
    assert first.cvd is None and first.buy_volume == 5
    assert [r.time for r in rows] == [at(s) for s in range(len(rows))]  # no gap
    assert len(rows) <= 4  # filled within a couple of seconds of the history being read
    warmed = [r for r in rows if r.cvd is not None]
    assert warmed and all(r.cvd is not None for r in rows[rows.index(warmed[0]) :])
    history_cvd = sum(t.amount if t.side is Side.BUY else -t.amount for t in history)
    live_cvd = sum(r.delta for r in rows[: rows.index(warmed[0]) + 1])
    assert warmed[0].cvd == pytest.approx(history_cvd + live_cvd)
    # Trades only, no book: the recorder never confirmed it was up to date (C10, PRD v3.47).
    assert store.age(INSTRUMENT, now[0]) is None


def test_a_failed_history_keeps_the_live_rows_and_leaves_the_cvd_empty(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = FlowStore(tmp_path)

    def broken() -> Iterator[Trade]:
        raise ConnectionError("history unavailable")
        yield  # pragma: no cover

    async def stream() -> AsyncGenerator[tuple[str, Any], None]:
        yield trades_message(Trade(at(0.5), 100, 5, Side.BUY, seq=7))
        while "warm-up failed" not in caplog.text:
            await asyncio.sleep(0)
        yield trades_message(Trade(at(1.5), 100, 2, Side.BUY, seq=8))

    engine = asyncio.run(record_flow(store, INSTRUMENT, stream, broken, clock=lambda: at(2)))
    rows = store.read_recent(INSTRUMENT)
    assert [r.buy_volume for r in rows] == [5, 2]
    assert all(r.cvd is None for r in rows) and engine.warming
    assert "history unavailable" in caplog.text
