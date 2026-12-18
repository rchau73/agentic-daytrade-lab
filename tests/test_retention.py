"""The retention ladder, with temp files only."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.cli import retain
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


def write_h1(store: CandleStore, instrument: str, day: date) -> None:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    store.write(instrument, [Candle(start, H1, 1, 2, 0.5, 1.5, 1.0, 1.0, 1)])


def test_instruments_and_days_list_exactly_what_is_on_disk(tmp_path: Path):
    store = CandleStore(tmp_path)
    assert store.instruments() == []
    store.write("ETH-PERPETUAL", day_of_candles(aged(5)))
    store.write(INSTRUMENT, day_of_candles(aged(3)) + day_of_candles(aged(4)))
    write_h1(store, INSTRUMENT, aged(400))
    assert store.instruments() == [INSTRUMENT, "ETH-PERPETUAL"]
    assert store.days(INSTRUMENT) == {S30: [aged(4), aged(3)], H1: [aged(400)]}
    assert store.days("ETH-PERPETUAL") == {S30: [aged(5)]}
    assert store.days("SOL-PERPETUAL") == {}


def test_deleting_a_day_that_does_not_exist_is_a_no_op(tmp_path: Path):
    store = CandleStore(tmp_path)
    write_h1(store, INSTRUMENT, aged(10))
    store.delete_day(INSTRUMENT, H1, aged(11))
    store.delete_day("SOL-PERPETUAL", S30, aged(11))
    assert store.days(INSTRUMENT) == {H1: [aged(10)]}


def test_delete_day_refuses_a_path_outside_the_store(tmp_path: Path):
    store = CandleStore(tmp_path)
    write_h1(store, INSTRUMENT, aged(10))
    for evil in ("x/../../..", "../../../.."):
        with pytest.raises(ValueError):
            store.delete_day(evil, S30, aged(1))
    assert store.days(INSTRUMENT) == {H1: [aged(10)]}


def test_apply_deletes_a_day_past_two_years_and_keeps_the_last_kept_one(tmp_path: Path):
    store = CandleStore(tmp_path)
    write_h1(store, INSTRUMENT, aged(731))
    write_h1(store, INSTRUMENT, aged(730))
    apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert store.days(INSTRUMENT) == {H1: [aged(730)]}


def test_a_gap_day_rolls_up_its_partial_bucket_from_the_candles_it_has(tmp_path: Path, caplog):
    store, day = CandleStore(tmp_path), aged(91)
    full = day_of_candles(day, 20)  # two 5-min buckets of ten
    gappy = full[:10] + full[10:17]  # the second bucket has 7 of its 10
    store.write(INSTRUMENT, gappy)
    with caplog.at_level("INFO"):
        apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert "1 partial bucket(s) rolled up" in caplog.text
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    first, second = store.read(INSTRUMENT, M5, start, start + timedelta(days=1))
    assert first.start == start and second.start == start + M5
    part = full[10:17]
    assert second.open == part[0].open and second.close == part[-1].close
    assert second.high == max(c.high for c in part) and second.low == min(c.low for c in part)
    assert (second.buy_volume, second.sell_volume, second.trades) == (7.0, 14.0, 21)
    assert store.days(INSTRUMENT) == {M5: [day]}  # the 30 s day goes only after the write
    assert retention_plan(store.days(INSTRUMENT), TODAY) == []


def test_three_candles_still_make_a_five_minute_candle_and_the_day_goes(tmp_path: Path):
    store, day = CandleStore(tmp_path), aged(91)
    store.write(INSTRUMENT, day_of_candles(day, 3))
    apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert store.days(INSTRUMENT) == {M5: [day]}
    assert retention_plan(store.days(INSTRUMENT), TODAY) == []


def test_a_failed_write_of_a_partial_day_keeps_the_finer_day(tmp_path: Path):
    day = aged(91)
    CandleStore(tmp_path).write(INSTRUMENT, day_of_candles(day, 3))
    store = FailingStore(tmp_path)
    with pytest.raises(OSError):
        apply(store, INSTRUMENT, retention_plan(store.days(INSTRUMENT), TODAY))
    assert store.days(INSTRUMENT) == {S30: [day]}


def test_retain_dry_run_changes_nothing(tmp_path: Path):
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, day_of_candles(aged(91)))
    before = store.days(INSTRUMENT)
    assert retain(store, TODAY, dry_run=True) == 0
    assert store.days(INSTRUMENT) == before


def test_retain_applies_the_plan_to_every_instrument(tmp_path: Path):
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, day_of_candles(aged(91)))
    store.write("ETH-PERPETUAL", day_of_candles(aged(91)))
    write_h1(store, "ETH-PERPETUAL", aged(731))
    assert retain(store, TODAY, dry_run=False) == 0
    assert store.days(INSTRUMENT) == {M5: [aged(91)]}
    assert store.days("ETH-PERPETUAL") == {M5: [aged(91)]}
