"""The walls follow the candles' retention ladder from 1 minute (#74), with temp files only."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.cli import retain
from agentic_daytrade_lab.data.retention import walls_at_close
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, RankedWall, WallRow

TODAY = date(2026, 12, 17)
M1, M5, M15, H1 = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
)
ASSET = "BTC"


def aged(days: int) -> date:
    return TODAY - timedelta(days=days)


def row(time: datetime) -> WallRow:
    """A wall row whose numbers say which minute it is, so the chosen row is easy to see."""
    minute = time.hour * 60 + time.minute
    ranked = [RankedWall(rank, 100_000.0 + rank * 1000 + minute, 0.5, 1.0, 2.0) for rank in (1, 2)]
    return WallRow(
        time=time,
        asset=ASSET,
        spot=99_000.0 + minute,
        expiry=None,
        call_wall=100_000.0 + minute,
        put_wall=98_000.0 + minute,
        call_low=None,
        call_high=None,
        put_low=None,
        put_high=None,
        flip=None,
        regime="positive",
        score=1.0,
        call_walls=ranked,
        put_walls=ranked[:1],
    )


def minutes(day: date, count: int) -> list[WallRow]:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return [row(start + i * M1) for i in range(count)]


def run(tmp_path: Path) -> WallStore:
    """The daily job, as the `retention` service runs it."""
    retain(CandleStore(tmp_path), TODAY, dry_run=False)
    return WallStore(tmp_path)


def at(day: date, hour: int, minute: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def test_walls_older_than_90_days_become_5_minute_rows(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    old, recent = aged(91), aged(90)
    store.write_day(ASSET, old, minutes(old, 10))
    store.write_day(ASSET, recent, minutes(recent, 10))

    run(tmp_path)

    rolled = store.read(ASSET, old, M5)
    assert [r.time for r in rolled] == [at(old, 0, 4), at(old, 0, 9)]  # each candle's last minute
    assert rolled == [row(at(old, 0, 4)), row(at(old, 0, 9))]  # the row itself, not an average
    assert store.days(ASSET) == {M1: [recent], M5: [old]}  # the 1-minute day aged 90 stays


def test_a_row_stamped_at_the_close_belongs_to_the_next_candle() -> None:
    rows = minutes(aged(91), 6)  # 00:00 .. 00:05
    assert [r.time.minute for r in walls_at_close(rows, M5)] == [4, 5]


@pytest.mark.parametrize(
    ("interval", "age", "into"),
    [(M5, 183, M15), (M15, 366, H1), (M1, 200, M15), (M1, 400, H1)],
)
def test_each_coarser_step(tmp_path: Path, interval: timedelta, age: int, into: timedelta) -> None:
    store, day = WallStore(tmp_path), aged(age)
    one_minute = minutes(day, 120)  # 00:00 .. 01:59
    store.write_day(ASSET, day, walls_at_close(one_minute, interval), interval)

    run(tmp_path)

    assert store.days(ASSET) == {into: [day]}
    # Rolled step by step or straight from 1 minute: the same rows.
    assert store.read(ASSET, day, into) == walls_at_close(one_minute, into)


@pytest.mark.parametrize("interval", [M1, M5, M15, H1])
def test_walls_are_deleted_after_two_years(tmp_path: Path, interval: timedelta) -> None:
    store = WallStore(tmp_path)
    store.write_day(ASSET, aged(731), minutes(aged(731), 5), interval)
    store.write_day(ASSET, aged(730), minutes(aged(730), 60), H1)

    run(tmp_path)

    assert store.days(ASSET) == {H1: [aged(730)]}


def test_running_it_twice_changes_nothing(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    for age in (10, 91, 183, 366, 800):
        store.write_day(ASSET, aged(age), minutes(aged(age), 90))
    run(tmp_path)
    first = {i: {d: store.read(ASSET, d, i) for d in ds} for i, ds in store.days(ASSET).items()}

    run(tmp_path)

    assert {i: {d: store.read(ASSET, d, i) for d in ds} for i, ds in store.days(ASSET).items()} == (
        first
    )


def test_a_rerun_after_a_crash_before_the_delete_changes_nothing(tmp_path: Path) -> None:
    store, day = WallStore(tmp_path), aged(91)
    store.write_day(ASSET, day, minutes(day, 10))
    store.write_day(ASSET, day, walls_at_close(minutes(day, 10), M5), M5)  # written, not deleted

    run(tmp_path)

    assert store.days(ASSET) == {M5: [day]}
    assert store.read(ASSET, day, M5) == walls_at_close(minutes(day, 10), M5)


def test_old_schema_files_roll_up(tmp_path: Path) -> None:
    store, day = WallStore(tmp_path), aged(91)
    old_schema = pa.schema([f for f in WALL_SCHEMA if f.name not in ("call_walls", "put_walls")])
    old_rows = [
        {name: None for name in old_schema.names}
        | {"time": at(day, 0, m), "asset": ASSET, "call_wall": 100_000.0 + m}
        for m in range(10)
    ]
    path = store.path(ASSET, day)
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(old_rows, schema=old_schema), path)

    run(tmp_path)

    rolled = store.read(ASSET, day, M5)
    assert [(r.call_wall, r.call_walls, r.put_walls) for r in rolled] == [
        (100_004.0, [], []),
        (100_009.0, [], []),
    ]


def test_the_ranked_walls_are_kept(tmp_path: Path) -> None:
    store, day = WallStore(tmp_path), aged(400)
    store.write_day(ASSET, day, minutes(day, 60))

    run(tmp_path)

    [rolled] = store.read(ASSET, day, H1)
    assert rolled.call_walls == row(at(day, 0, 59)).call_walls
    assert rolled.put_walls == row(at(day, 0, 59)).put_walls
    assert [w.rank for w in rolled.call_walls] == [1, 2]


def test_a_dry_run_changes_nothing(tmp_path: Path) -> None:
    store, day = WallStore(tmp_path), aged(91)
    store.write_day(ASSET, day, minutes(day, 10))
    retain(CandleStore(tmp_path), TODAY, dry_run=True)
    assert store.days(ASSET) == {M1: [day]}


def test_a_strange_asset_cannot_delete_outside_the_wall_store(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the wall store"):
        WallStore(tmp_path).delete_day("..", M1, TODAY)
