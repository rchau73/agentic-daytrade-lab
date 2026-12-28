"""#294: the monitor shows the newest hole in the recorded 30 s candles (the Data popover)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore
from agentic_daytrade_lab.monitor.app import MarketService, gap_reader
from agentic_daytrade_lab.monitor.market import Market
from tests.test_monitor import T0, quiet

S30 = timedelta(seconds=30)
INSTRUMENT = "BTC-PERPETUAL"
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def candles(start: datetime, n: int) -> list[Candle]:
    return [Candle(start + i * S30, S30, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1) for i in range(n)]


def test_the_holes_are_where_a_candle_does_not_follow_the_last(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    a = candles(datetime(2026, 12, 24, 23, 50, tzinfo=UTC), 10)  # to 23:55
    b = candles(datetime(2026, 12, 25, 0, 10, tzinfo=UTC), 10)  # across midnight
    c = candles(datetime(2026, 12, 25, 7, 35, tzinfo=UTC), 4)
    d = candles(datetime(2026, 12, 25, 8, 0, tzinfo=UTC), 4)
    store.write(INSTRUMENT, a + b + c + d)
    holes = health.candle_holes(health.candle_file_paths(tmp_path, INSTRUMENT, NOW))
    assert holes == [
        (datetime(2026, 12, 24, 23, 55, tzinfo=UTC), datetime(2026, 12, 25, 0, 10, tzinfo=UTC)),
        (datetime(2026, 12, 25, 0, 15, tzinfo=UTC), datetime(2026, 12, 25, 7, 35, tzinfo=UTC)),
        (datetime(2026, 12, 25, 7, 37, tzinfo=UTC), datetime(2026, 12, 25, 8, 0, tzinfo=UTC)),
    ]
    assert health.newest_candle_hole(holes, NOW) == holes[-1]
    assert health.newest_candle_hole(holes, NOW + timedelta(days=1)) is None  # past 24 h


def test_the_freshness_message_carries_the_newest_gap(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, candles(NOW - timedelta(hours=1), 4) + candles(NOW - S30 * 4, 4))
    read = gap_reader(tmp_path, INSTRUMENT)
    service = MarketService(Market("BTC", [], started=T0), quiet, gap=read, clock=lambda: NOW)
    gap = service.freshness().model_dump(mode="json")["data"]["candle_gap"]
    assert gap == {
        "start": "2026-12-25T08:02:00.000Z",
        "end": "2026-12-25T08:58:00.000Z",
        "seconds": 3360.0,
    }


def test_no_hole_and_no_file_give_no_gap(tmp_path: Path) -> None:
    assert gap_reader(tmp_path, INSTRUMENT)(NOW) is None
    CandleStore(tmp_path).write(INSTRUMENT, candles(NOW - timedelta(minutes=10), 20))
    assert gap_reader(tmp_path, INSTRUMENT)(NOW) is None
    service = MarketService(Market("BTC", [], started=T0), quiet)
    assert service.freshness().data.candle_gap is None


def test_the_reader_reads_the_files_again_only_when_they_change(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, candles(NOW - timedelta(minutes=10), 20))
    read = gap_reader(tmp_path, INSTRUMENT)
    assert read(NOW) is None
    store.write(INSTRUMENT, candles(NOW - timedelta(minutes=10), 2) + candles(NOW - S30, 1))
    found = read(NOW)
    assert found is not None and found.seconds == 8 * 60 + 30
