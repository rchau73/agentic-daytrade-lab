"""Raw flow kept 90 days and the disk guard (#240), on a fake filesystem in a temp folder.

A raw flow day is a folder with one file of a chosen size, and the free space is a function the
test controls (it grows by what was deleted), so no test needs a real full disk.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import get_args

import pytest

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data import disk as disk_module
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.cli import retain
from agentic_daytrade_lab.data.disk import (
    GB,
    RawDay,
    disk_state,
    guard_disk,
    guard_plan,
)
from agentic_daytrade_lab.data.retention import RAW_FLOW_DAYS, clean_flow
from agentic_daytrade_lab.data.store import CandleStore, FlowStore
from agentic_daytrade_lab.monitor import schema
from agentic_daytrade_lab.monitor.app import MarketService, disk_reader
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import DiskData
from tests.test_monitor import T0, quiet

TODAY = date(2026, 12, 22)
BTC, ETH = "BTC-PERPETUAL", "ETH-PERPETUAL"
S30 = timedelta(seconds=30)


def aged(days: int) -> date:
    return TODAY - timedelta(days=days)


def put_raw(root: Path, instrument: str, day: date, size: int, kind: str = "raw") -> None:
    """One flow day on the fake filesystem: a folder with one file of `size` bytes (sparse)."""
    folder = root / "flow" / kind / f"instrument={instrument}" / f"date={day.isoformat()}"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "part-000000000000.parquet").open("wb") as f:
        f.truncate(size)


class FakeDisk:
    """Free space that grows by the bytes of every flow day deleted from `root`."""

    def __init__(self, root: Path, free: int) -> None:
        self.root, self.start = root, free
        self.used_at_start = self.used()

    def used(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())

    def __call__(self) -> int:
        return self.start + self.used_at_start - self.used()


# --- 90 days of raw flow -----------------------------------------------------------------------


def test_raw_flow_is_kept_90_days_by_default() -> None:
    assert RAW_FLOW_DAYS == 90
    assert Settings(_env_file=None).raw_flow_days == 90  # type: ignore[call-arg]


def test_the_setting_reads_adl_raw_flow_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_RAW_FLOW_DAYS", "30")
    assert Settings(_env_file=None).raw_flow_days == 30  # type: ignore[call-arg]


def test_days_older_than_90_are_deleted_and_the_rest_stay(tmp_path: Path) -> None:
    """Given raw flow days from 100 days ago to today, when retention runs, then days older than
    90 are deleted and the rest stay."""
    store = FlowStore(tmp_path)
    for age in range(101):
        put_raw(tmp_path, BTC, aged(age), 10)
    deleted = clean_flow(store, TODAY)
    assert deleted == [("raw", BTC, aged(age)) for age in range(100, 90, -1)]
    assert store.days(BTC, "raw") == [aged(age) for age in range(90, -1, -1)]


def test_a_shorter_setting_keeps_fewer_days(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    for age in (5, 6, 7):
        put_raw(tmp_path, BTC, aged(age), 10)
    clean_flow(store, TODAY, raw_days=5)
    assert store.days(BTC, "raw") == [aged(5)]


# --- the disk guard: pure --------------------------------------------------------------------


def test_the_disk_states() -> None:
    assert disk_state(10 * GB) == "ok"
    assert disk_state(10 * GB - 1) == "low"
    assert disk_state(5 * GB) == "low"
    assert disk_state(5 * GB - 1) == "critical"


def test_nothing_is_planned_at_5_gb_or_more() -> None:
    days = [RawDay(BTC, aged(50), 3 * GB)]
    assert guard_plan(5 * GB, days, TODAY) == []
    assert guard_plan(9 * GB, days, TODAY) == []


def test_the_plan_takes_the_oldest_days_until_5_gb_are_free() -> None:
    days = [
        RawDay(BTC, aged(10), GB),
        RawDay(BTC, aged(30), GB),
        RawDay(ETH, aged(30), GB),
        RawDay(BTC, aged(20), GB),
    ]
    plan = guard_plan(int(2.5 * GB), days, TODAY)
    assert plan == [RawDay(BTC, aged(30), GB), RawDay(ETH, aged(30), GB), RawDay(BTC, aged(20), GB)]


def test_the_plan_never_takes_today() -> None:
    days = [RawDay(BTC, aged(1), GB), RawDay(BTC, TODAY, 50 * GB)]
    assert guard_plan(GB, days, TODAY) == [RawDay(BTC, aged(1), GB)]


# --- the disk guard on the fake filesystem ---------------------------------------------------


def test_at_4_gb_free_the_oldest_raw_flow_goes_until_5_gb_and_candles_stay(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Given 4 GB free, then the oldest raw flow days are deleted until 5 GB are free, and
    candles are untouched."""
    size = 400_000_000  # 0.4 GB a day
    for age in range(1, 11):
        put_raw(tmp_path, BTC, aged(age), size)
    put_raw(tmp_path, BTC, aged(80), 3 * GB, kind="features")  # never the features either
    candles = CandleStore(tmp_path)
    start = datetime.combine(aged(10), datetime.min.time(), tzinfo=UTC)
    candles.write(BTC, [Candle(start, S30, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1, 0.0)])
    other = tmp_path / "journal" / "BTC" / "2026-12-12.jsonl"
    other.parent.mkdir(parents=True)
    other.write_text("{}\n")
    disk = FakeDisk(tmp_path, 4 * GB)
    store = FlowStore(tmp_path)

    with caplog.at_level(logging.WARNING):
        deleted = guard_disk(store, TODAY, disk)

    assert [r.day for r in deleted] == [aged(10), aged(9), aged(8)]  # 1.2 GB freed
    assert disk() >= 5 * GB
    assert store.days(BTC, "raw") == [aged(age) for age in range(7, 0, -1)]
    assert store.days(BTC, "features") == [aged(80)]
    assert candles.days(BTC) == {S30: [aged(10)]}
    assert other.exists()
    logged = [r.getMessage() for r in caplog.records]
    assert any("4.0 GB free, under 10 GB" in m for m in logged)
    assert sum("raw flow" in m and "delete" in m for m in logged) == 3


def test_under_10_gb_it_only_warns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    put_raw(tmp_path, BTC, aged(50), 10)
    with caplog.at_level(logging.WARNING):
        assert guard_disk(FlowStore(tmp_path), TODAY, lambda: 8 * GB) == []
    assert FlowStore(tmp_path).days(BTC, "raw") == [aged(50)]
    assert "8.0 GB free, under 10 GB" in caplog.text


def test_the_dry_run_deletes_nothing(tmp_path: Path) -> None:
    put_raw(tmp_path, BTC, aged(50), GB)
    deleted = guard_disk(FlowStore(tmp_path), TODAY, lambda: 4 * GB, dry_run=True)
    assert deleted == [RawDay(BTC, aged(50), GB)]
    assert FlowStore(tmp_path).days(BTC, "raw") == [aged(50)]


def test_not_enough_raw_flow_is_logged_and_nothing_else_goes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    put_raw(tmp_path, BTC, aged(3), 100)
    put_raw(tmp_path, BTC, TODAY, 100)
    disk = FakeDisk(tmp_path, GB)
    with caplog.at_level(logging.WARNING):
        guard_disk(FlowStore(tmp_path), TODAY, disk)
    assert FlowStore(tmp_path).days(BTC, "raw") == [TODAY]
    assert "nothing else is deleted" in caplog.text


def test_an_unreadable_disk_skips_the_guard(tmp_path: Path) -> None:
    def broken() -> int:
        raise OSError("no such volume")

    put_raw(tmp_path, BTC, aged(3), 100)
    assert guard_disk(FlowStore(tmp_path), TODAY, broken) == []
    assert FlowStore(tmp_path).days(BTC, "raw") == [aged(3)]


def test_retain_runs_the_guard_after_the_90_days(tmp_path: Path) -> None:
    for age in (95, 60, 59):
        put_raw(tmp_path, BTC, aged(age), GB)
    disk = FakeDisk(tmp_path, int(4.5 * GB))
    assert retain(CandleStore(tmp_path), TODAY, False, free=disk) == 0
    # 95 goes by age, which frees 1 GB: the guard then reads 5.5 GB and deletes nothing more
    assert FlowStore(tmp_path).days(BTC, "raw") == [aged(60), aged(59)]
    disk = FakeDisk(tmp_path, 3 * GB)
    assert retain(CandleStore(tmp_path), TODAY, False, free=disk) == 0
    assert FlowStore(tmp_path).days(BTC, "raw") == []


# --- the monitor shows it: `freshness.disk` (the data-age card of the top bar) ----------------


def test_the_monitor_reads_the_data_volume(tmp_path: Path) -> None:
    read = disk_reader(tmp_path)()
    assert read is not None and read.total_gb > 0 and read.state in ("ok", "low", "critical")
    assert disk_reader(tmp_path / "missing")() is None


def test_the_freshness_message_carries_the_disk_state() -> None:
    low = DiskData(free_gb=8.2, total_gb=200.0, state="low")
    service = MarketService(Market("BTC", [], started=T0), quiet, disk=lambda: low)
    assert service.freshness().data.disk == low
    payload = service.freshness().model_dump(mode="json")["data"]["disk"]
    assert payload == {"free_gb": 8.2, "total_gb": 200.0, "state": "low"}
    assert MarketService(Market("BTC", [], started=T0), quiet).freshness().data.disk is None


def test_the_two_disk_states_agree() -> None:
    assert get_args(schema.DiskState) == get_args(disk_module.DiskState)
