"""Store writes are atomic (#176): a reader never sees half a file, no temporary file is left.

The recorders rewrite a day's `part.parquet` while the bot, the monitor and the books read it.
Written in place, readers failed with duckdb's "No magic bytes found at end of file", "too small
to be a Parquet file" and "Could not read enough bytes" (9 lost bot ticks on 2026-12-19/20).
"""

import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pytest

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore, FlowStore
from tests.test_bot import flow_rows

INSTRUMENT = "BTC-PERPETUAL"
THIRTY_S = timedelta(seconds=30)
DAY_START = datetime(2026, 12, 19, tzinfo=UTC)
LOOP = 1.5  # seconds of writing and reading at once


def candles(n: int) -> list[Candle]:
    return [
        Candle(
            DAY_START + i * THIRTY_S, THIRTY_S, 47_000.0, 47_010.0, 46_990.0, 47_005.0, 1.0, 1.0, 3
        )
        for i in range(n)
    ]


def leftovers(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.name.endswith(atomic.TMP_SUFFIX)]


def test_a_day_rewritten_while_it_is_read_never_fails_a_read(tmp_path: Path) -> None:
    """One thread rewrites a day's file again and again (it grows, as the recorder's does);
    another reads it in a loop: every read succeeds and sees a whole day."""
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, candles(10))
    stop = threading.Event()
    errors: list[BaseException] = []
    reads: list[int] = []

    def writer() -> None:
        n = 10
        try:
            while not stop.is_set():
                n = 10 + (n + 37) % 2_800  # up to a full day of 30 s candles
                store.write(INSTRUMENT, candles(n))
        except BaseException as error:
            errors.append(error)

    def reader() -> None:
        end = DAY_START + timedelta(days=1)
        while not stop.is_set():
            try:
                found = store.read(INSTRUMENT, THIRTY_S, DAY_START, end)
            except BaseException as error:  # a half-written file: what #176 is about
                errors.append(error)
                return
            if not found or found[0].start != DAY_START:
                errors.append(AssertionError(f"a partial day: {len(found)} candles"))
                return
            reads.append(len(found))

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for thread in threads:
        thread.start()
    time.sleep(LOOP)
    stop.set()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert len(reads) > 10 and len(set(reads)) > 1, "the reader saw the file change"
    assert leftovers(tmp_path) == []


def test_the_flow_s_latest_second_rewritten_while_it_is_read(tmp_path: Path) -> None:
    """`latest.json`, read by the bot every tick for C10, is never seen empty or cut short."""
    store = FlowStore(tmp_path)
    now = DAY_START + timedelta(hours=1)
    store.write_latest(INSTRUMENT, now, now)
    stop = threading.Event()
    errors: list[BaseException] = []

    def writer() -> None:
        i = 0
        while not stop.is_set():
            i += 1
            store.write_latest(
                INSTRUMENT, now - timedelta(seconds=i % 5), now - timedelta(seconds=i % 5)
            )

    def reader() -> None:
        while not stop.is_set():
            try:
                age = store.age(INSTRUMENT, now)
            except BaseException as error:
                errors.append(error)
                return
            if age is None:
                errors.append(AssertionError("latest.json missing or unreadable mid-write"))
                return

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for thread in threads:
        thread.start()
    time.sleep(0.5)
    stop.set()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert leftovers(tmp_path) == []


def test_the_recent_flow_rewritten_while_it_is_read(tmp_path: Path) -> None:
    """`recent.parquet`, rewritten every second and read by the bot's flow gate: pyarrow, given
    a path, opens it twice (footer, then data), so a replace between the two mixed versions
    even when the write itself was atomic. Read through one open file, it never fails."""
    store = FlowStore(tmp_path)
    end = DAY_START + timedelta(hours=1)
    store.write_recent(INSTRUMENT, flow_rows(end))
    stop = threading.Event()
    errors: list[BaseException] = []
    reads: list[int] = []

    def writer() -> None:
        i = 0
        while not stop.is_set():
            i += 1
            store.write_recent(INSTRUMENT, flow_rows(end + timedelta(seconds=i))[: 60 + i % 60])

    def reader() -> None:
        while not stop.is_set():
            try:
                reads.append(len(store.read_recent(INSTRUMENT)))
            except BaseException as error:
                errors.append(error)
                return

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for thread in threads:
        thread.start()
    time.sleep(LOOP)
    stop.set()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert reads and min(reads) >= 60
    assert leftovers(tmp_path) == []


def test_no_temporary_file_is_left_after_a_failed_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that fails half way leaves the old file as it was and no `.tmp` behind."""
    store = CandleStore(tmp_path)
    [path] = store.write(INSTRUMENT, candles(5))
    before = path.read_bytes()

    def half_then_fail(table: pa.Table, where: Path, **_: object) -> None:
        Path(where).write_bytes(b"PAR1 half a file")
        raise OSError("disk full")

    monkeypatch.setattr(atomic.pq, "write_table", half_then_fail)
    with pytest.raises(OSError, match="disk full"):
        store.write(INSTRUMENT, candles(50))
    assert path.read_bytes() == before
    assert leftovers(tmp_path) == []
    assert sorted(p.name for p in path.parent.iterdir()) == ["part.parquet"]


def test_no_temporary_file_is_left_after_a_write(tmp_path: Path) -> None:
    """Every store's write moves its temporary file into place: none is left, and the file
    keeps a plain write's mode (the other containers read it)."""
    CandleStore(tmp_path).write(INSTRUMENT, candles(3))
    FlowStore(tmp_path).write_latest(INSTRUMENT, DAY_START, DAY_START)
    Control(tmp_path, "BTC").stop()
    assert leftovers(tmp_path) == []
    assert Control(tmp_path, "BTC").read() == "pause"
    [part] = tmp_path.rglob("part.parquet")
    assert part.stat().st_mode & 0o777 == atomic.MODE


def test_the_text_writer_cleans_up_on_an_error(tmp_path: Path) -> None:
    target = tmp_path / "x" / "latest.json"
    with pytest.raises(RuntimeError), atomic.replacing(target) as tmp:
        tmp.write_text("{")
        raise RuntimeError("interrupted")
    assert not target.exists()
    assert leftovers(tmp_path) == []
