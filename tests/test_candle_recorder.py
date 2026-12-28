"""The candle recorder across a lost feed (#294): the missed trades are backfilled from the trades
history, and a window it cannot fill stays missing, never flat filler candles."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.candle_recorder import complete
from agentic_daytrade_lab.data.candles import Side, Trade, aggregate, bucket_start, build_candles
from agentic_daytrade_lab.data.cli import record
from agentic_daytrade_lab.data.store import CandleStore

S30 = timedelta(seconds=30)
M5 = timedelta(minutes=5)
INSTRUMENT = "BTC-PERPETUAL"
T0 = datetime(2026, 12, 25, 7, 0, tzinfo=UTC)
MS = timedelta(milliseconds=1)


def tape(start: datetime, minutes: float, first_seq: int, every: float = 10.0) -> list[Trade]:
    """A trade every `every` seconds, buys and sells in turn, the price stepping."""
    out = []
    n = int(minutes * 60 / every)
    for i in range(n):
        side = Side.BUY if i % 2 == 0 else Side.SELL
        out.append(
            Trade(
                start + timedelta(seconds=every * i + 1),
                50_000.0 + (i % 7) * 0.5,
                10.0 * (1 + i % 3),
                side,
                trade_id=str(first_seq + i),
                seq=first_seq + i,
            )
        )
    return out


def stream(trades: Iterable[Trade]) -> Callable[[], AsyncIterator[Trade]]:
    async def live() -> AsyncIterator[Trade]:
        for t in trades:
            yield t
            await asyncio.sleep(0)

    return live


class History:
    """Deribit's trades history: what it holds, and every window it was asked for (and from
    which thread)."""

    def __init__(self, trades: list[Trade], fail: int = 0, lag: int = 0) -> None:
        self.trades = trades
        self.asked: list[tuple[datetime, datetime]] = []
        self.threads: list[int] = []
        self.fail = fail  # this many first asks raise
        self.lag = lag  # this many first asks miss the hole's last trade

    def between(self, start: datetime, end: datetime) -> list[Trade]:
        self.asked.append((start, end))
        self.threads.append(threading.get_ident())
        if len(self.asked) <= self.fail:
            raise ConnectionError("history down")
        found = [t for t in self.trades if start <= t.time < end]
        if len(self.asked) <= self.fail + self.lag:
            return found[:-2]
        return found

    def since(self, start: datetime) -> list[Trade]:
        raise AssertionError("nothing on disk: no restart catch-up")


def run(store: CandleStore, live: list[Trade], history: History, now: datetime) -> list[float]:
    """Record `live` with the clock at `now`; the waits the backfill asked for."""
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    asyncio.run(
        record(
            store,
            INSTRUMENT,
            stream(live),
            history.since,
            clock=lambda: now,
            between=history.between,
            sleep=sleep,
        )
    )
    return slept


def read(store: CandleStore, interval: timedelta, start: datetime, end: datetime) -> list[Any]:
    return store.read(INSTRUMENT, interval, start, end)


def outage(minutes: float) -> tuple[list[Trade], list[Trade], list[Trade]]:
    """Ten minutes recorded, `minutes` lost, ten minutes recorded again: (before, lost, after)."""
    before = tape(T0, 10, 1)
    lost = tape(T0 + timedelta(minutes=10), minutes, before[-1].seq + 1)
    after = tape(T0 + timedelta(minutes=10 + minutes), 10, lost[-1].seq + 1)
    return before, lost, after


def test_a_25_minute_outage_is_backfilled_from_the_history_with_no_flat_filler(
    tmp_path: Path,
) -> None:
    """Scenario: a 25-minute outage. Given the recorder lost its feed for 25 minutes, when it
    reconnects, then the 5 m and 30 s candles of those minutes are backfilled from Deribit's
    history, and none is a flat filler."""
    store = CandleStore(tmp_path)
    before, lost, after = outage(25)
    history = History(before + lost + after)
    run(store, before + after, history, now=T0 + timedelta(minutes=45))

    end = T0 + timedelta(minutes=44, seconds=30)  # the last bucket is still forming
    thirty = read(store, S30, T0, end)
    five = read(store, M5, T0, end)
    expected = build_candles(before + lost + after, S30, end)
    assert thirty == expected
    assert five == aggregate(expected, M5)
    assert len(thirty) == 89 and len(five) == 8
    assert all(c.trades > 0 for c in thirty)  # none is a flat filler
    lost_minutes = [c for c in five if T0 + timedelta(minutes=10) <= c.start < end - S30]
    assert lost_minutes and all(c.buy_volume > 0 and c.sell_volume > 0 for c in lost_minutes)
    # Asked once, from the bucket of the last trade seen to the first one after the loss.
    assert history.asked == [(T0 + timedelta(minutes=9, seconds=30), after[0].time + MS)]


def test_the_backfill_runs_in_a_worker_thread(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    before, lost, after = outage(3)
    history = History(before + lost + after)
    run(store, before + after, history, now=T0 + timedelta(minutes=30))
    assert history.threads and threading.get_ident() not in history.threads


def test_a_failed_backfill_leaves_a_gap_logged_and_never_fillers(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = CandleStore(tmp_path)
    before, lost, after = outage(25)
    history = History(before + lost + after, fail=99)
    with caplog.at_level(logging.WARNING):
        slept = run(store, before + after, history, now=T0 + timedelta(minutes=45))

    thirty = read(store, S30, T0, T0 + timedelta(hours=1))
    window = (before[-1].time, after[0].time)
    inside = [c for c in thirty if window[0] < c.start and c.end <= window[1]]
    assert inside == []  # no candle at all where the trades are not known
    assert all(c.trades > 0 for c in thirty)
    five = read(store, M5, T0, T0 + timedelta(hours=1))
    assert [c.start for c in five] == [T0, T0 + M5, T0 + 7 * M5]  # 35-40 is still forming
    assert len(history.asked) == 4  # the first ask and its 3 retries
    assert slept == [30.0, 60.0, 120.0]  # the reconnect was long ago: no settling wait
    assert "the gap stays" in caplog.text


def test_a_lagging_history_is_asked_again_until_the_hole_is_filled(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    before, lost, after = outage(5)
    history = History(before + lost + after, lag=2)
    run(store, before + after, history, now=T0 + timedelta(minutes=30))
    assert len(history.asked) == 3
    end = T0 + timedelta(minutes=24, seconds=30)
    assert read(store, S30, T0, end) == build_candles(before + lost + after, S30, end)


def test_the_first_ask_waits_for_the_history_to_settle(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    before, lost, after = outage(2)
    history = History(before + lost + after)
    reconnect = after[0].time
    slept = run(store, before + after, history, now=reconnect)
    assert slept[0] == pytest.approx(10.0)


def test_a_quiet_market_on_a_live_feed_still_gets_no_trade_candles(tmp_path: Path) -> None:
    """No hole in the trade sequence: the feed was there and nobody traded, so the empty buckets
    are no-trade candles (`trades == 0`, at the last close), and the history is never asked."""
    store = CandleStore(tmp_path)
    before = tape(T0, 2, 1)
    after = tape(T0 + timedelta(minutes=4), 2, before[-1].seq + 1)
    history = History(before + after)
    run(store, before + after, history, now=T0 + timedelta(minutes=10))

    thirty = read(store, S30, T0, T0 + timedelta(minutes=10))
    quiet = [c for c in thirty if c.trades == 0]
    assert [c.start for c in quiet] == [T0 + timedelta(minutes=2) + i * S30 for i in range(4)]
    assert all(c.open == c.close == before[-1].price and c.volume == 0 for c in quiet)
    assert history.asked == []


def test_a_long_outage_is_backfilled_for_its_last_6_hours_only(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    start = datetime(2026, 12, 26, 3, 0, tzinfo=UTC)
    before = tape(start, 5, 1)
    lost = tape(start + timedelta(minutes=5), 8 * 60, before[-1].seq + 1, every=30.0)
    after = tape(start + timedelta(minutes=5 + 8 * 60), 5, lost[-1].seq + 1)
    history = History(before + lost + after)
    run(store, before + after, history, now=after[-1].time + timedelta(minutes=1))

    ((asked_from, _),) = history.asked
    assert asked_from == datetime(2026, 12, 26, 5, 5, tzinfo=UTC)  # 6 h before the reconnect
    thirty = read(store, S30, start, start + timedelta(days=1))
    cut = asked_from
    assert all(c.trades > 0 for c in thirty)  # no filler, before the cut or after it
    assert not [c for c in thirty if before[-1].time + S30 <= c.start < cut]
    assert [c for c in thirty if c.start >= cut and c.start < after[0].time]


def test_an_outage_across_midnight_is_backfilled_into_both_days(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    start = datetime(2026, 12, 25, 23, 50, tzinfo=UTC)
    before, lost, after = (
        tape(start, 5, 1),
        tape(start + timedelta(minutes=5), 15, 31),
        tape(start + timedelta(minutes=20), 5, 121),
    )
    history = History(before + lost + after)
    run(store, before + after, history, now=after[-1].time + timedelta(minutes=1))

    end = bucket_start(after[-1].time, S30)
    got = read(store, S30, start, end)
    assert got == [c for c in build_candles(before + lost + after, S30, end) if c.start < end]
    assert all(c.trades > 0 for c in got)


def test_complete_needs_every_sequence_of_the_hole() -> None:
    trades = [Trade(T0, 1.0, 1.0, Side.BUY, seq=s) for s in (4, 5, 7)]
    assert not complete(trades, after_seq=3, before_seq=8)
    assert complete([*trades, Trade(T0, 1.0, 1.0, Side.BUY, seq=6)], after_seq=3, before_seq=8)
    assert complete(trades[:2], after_seq=None, before_seq=6)
    assert not complete([], after_seq=None, before_seq=6)
