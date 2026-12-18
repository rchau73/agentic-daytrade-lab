"""The retention ladder, with temp files only."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.retention import Action, apply, retention_plan
from agentic_daytrade_lab.data.store import CandleStore

TODAY = date(2026, 12, 17)
S30, M5, M15, H1 = (
    timedelta(seconds=30),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
)
INSTRUMENT = "BTC-PERPETUAL"


def aged(days: int) -> date:
    return TODAY - timedelta(days=days)


def test_the_ladder():
    plan = retention_plan(
        {S30: [aged(90), aged(91)], M5: [aged(183)], M15: [aged(366)], H1: [aged(731)]}, TODAY
    )
    assert plan == [
        Action("delete", H1, aged(731), None),
        Action("roll_up", M15, aged(366), H1),
        Action("roll_up", M5, aged(183), M15),
        Action("roll_up", S30, aged(91), M5),
    ]


def test_a_very_old_fine_day_goes_straight_to_the_right_interval():
    plan = retention_plan({S30: [aged(200)]}, TODAY)
    assert plan == [Action("roll_up", S30, aged(200), M15)]


def test_anything_past_two_years_is_deleted_at_any_interval():
    plan = retention_plan({S30: [aged(800)], M5: [aged(800)]}, TODAY)
    assert [a.kind for a in plan] == ["delete", "delete"]


def day_of_candles(day: date, count: int = 10) -> list[Candle]:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return [
        Candle(start + i * S30, S30, 100 + i, 110 + i, 90 - i, 101 + i, 1.0, 2.0, 3)
        for i in range(count)
    ]


def test_the_roll_up_keeps_the_prices(tmp_path: Path):
    store, day = CandleStore(tmp_path), aged(91)
    store.write(INSTRUMENT, day_of_candles(day))
    apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    [candle] = store.read(INSTRUMENT, M5, start, start + timedelta(days=1))
    assert (candle.open, candle.high, candle.low, candle.close) == (100, 119, 81, 110)
    assert (candle.buy_volume, candle.sell_volume, candle.trades) == (10.0, 20.0, 30)
    assert store.days(INSTRUMENT) == {M5: [day]}  # the 30 s day is gone


class FailingStore(CandleStore):
    def write(self, instrument: str, candles):  # type: ignore[no-untyped-def]
        raise OSError("disk full")


def test_a_failed_write_keeps_the_finer_day(tmp_path: Path):
    day = aged(91)
    CandleStore(tmp_path).write(INSTRUMENT, day_of_candles(day))
    store = FailingStore(tmp_path)
    with pytest.raises(OSError):
        apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert store.days(INSTRUMENT) == {S30: [day]}


def test_running_twice_changes_nothing(tmp_path: Path):
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, day_of_candles(aged(91)))
    store.write(INSTRUMENT, day_of_candles(aged(10)))
    apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert retention_plan(store.days(INSTRUMENT), TODAY) == []
