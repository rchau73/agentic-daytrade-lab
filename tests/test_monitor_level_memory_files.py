"""The DOM's level memory kept on disk for 5 days (owner, 2026-12-28; #348): a monitor restart
keeps the live events, old days are deleted, a broken line is logged and skipped, and the reads
stay bounded (`monitor/level_memory.py`, `monitor/level_memory_files.py`)."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.monitor import level_memory as level_memory_module
from agentic_daytrade_lab.monitor.level_memory import (
    MAX_PER_LEVEL,
    LevelMemory,
    LevelMemoryReader,
    memory_days,
)
from agentic_daytrade_lab.monitor.level_memory_files import (
    LEVEL_MEMORY_DIR_ENV,
    LevelMemoryFiles,
    level_memory_dir,
)
from tests.test_monitor_level_memory import (
    ABOVE,
    ABSORBED_AT,
    AT,
    INSTRUMENT,
    THIRTY_S,
    absorption,
    candle,
    first_event,
    path,
    signal,
    write_candles,
)

# 23:31 BRT on 2026-12-28 is 02:31 UTC on 2026-12-29: the memory keeps 25 to 29 December (UTC)
TODAY = ABSORBED_AT.date()
STARTED = ABSORBED_AT - timedelta(hours=1)


def files(tmp_path: Path) -> LevelMemoryFiles:
    return LevelMemoryFiles(tmp_path / "level-memory", "BTC")


def lines(store: LevelMemoryFiles, day: date) -> list[dict[str, object]]:
    text = store.path(day).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_the_folder_is_in_the_cases_volume_unless_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(LEVEL_MEMORY_DIR_ENV, raising=False)
    monkeypatch.delenv("ADL_CASES_DIR", raising=False)
    assert level_memory_dir(tmp_path) == tmp_path / "cases" / "level-memory"
    monkeypatch.setenv("ADL_CASES_DIR", str(tmp_path / "volume"))
    assert level_memory_dir(tmp_path) == tmp_path / "volume" / "level-memory"
    monkeypatch.setenv(LEVEL_MEMORY_DIR_ENV, str(tmp_path / "elsewhere"))
    assert level_memory_dir(tmp_path) == tmp_path / "elsewhere"


def test_a_restart_keeps_the_live_events_and_their_revisits(tmp_path: Path) -> None:
    # Given an absorption at 48,700, a pull, and the price away and back at the level
    store = files(tmp_path)
    before = LevelMemory(STARTED, store)
    before.on_live([absorption()])
    before.on_pulled(ABSORBED_AT, [(48_690.0, 6.0)], 48_700.0)
    # the event loop only marks them: nothing is written until a flush
    assert not store.path(TODAY).exists()
    candles = path(ABSORBED_AT.replace(second=30), [ABOVE, AT, ABOVE])
    now = candles[-1].end
    seen = first_event(before.read(now, candles), 48_700)
    assert seen.revisit_count == 1
    assert before.flush(now) == 2
    # When the monitor restarts
    after = LevelMemory(now + timedelta(minutes=5), files(tmp_path))
    assert after.load(now + timedelta(minutes=5)) == 2
    # Then the same events are there, with their revisits, read back from the file (no candle
    # given here)
    restored = first_event(after.read(now + timedelta(minutes=5), []), 48_700)
    assert [(r.at, r.outcome) for r in restored.revisits] == [(candles[1].start, "held")]
    assert restored.checked_until == now
    # and the candles already read are not read again (one revisit, not two)
    kept = first_event(after.read(now + timedelta(minutes=5), candles), 48_700)
    assert kept.model_dump() == seen.model_dump()
    levels = after.read(now + timedelta(minutes=5), candles)
    assert sorted(e.kind for lv in levels for e in lv.events) == ["absorbed", "pulled"]
    # and the live marks are known from the earliest one kept, before this start
    assert after.live_since() == ABSORBED_AT
    assert LevelMemory(STARTED).live_since() == STARTED


def test_a_flush_writes_only_what_changed(tmp_path: Path) -> None:
    store = files(tmp_path)
    memory = LevelMemory(STARTED, store)
    memory.on_live([absorption()])
    assert memory.flush(ABSORBED_AT) == 1
    # the same mark again, unchanged: no line
    memory.on_live([absorption()])
    assert memory.flush(ABSORBED_AT + timedelta(seconds=5)) == 0
    # candles that do not change the tracker: no line either
    memory.read(ABSORBED_AT + timedelta(minutes=1), path(ABSORBED_AT.replace(second=30), [AT]))
    assert memory.flush(ABSORBED_AT + timedelta(seconds=10)) == 0
    # the mark goes on: one line, the latest state
    memory.on_live(
        [absorption(ABSORBED_AT + timedelta(seconds=3)).model_copy(update={"since": ABSORBED_AT})]
    )
    assert memory.flush(ABSORBED_AT + timedelta(seconds=15)) == 1
    written = lines(store, TODAY)
    assert [r["id"] for r in written] == ["live:A-b-1", "live:A-b-1"]
    assert written[-1]["last"].startswith("2026-12-29T02:31:10")  # type: ignore[union-attr]


def test_the_latest_line_wins_and_a_dropped_event_does_not_come_back(tmp_path: Path) -> None:
    memory = LevelMemory(STARTED, files(tmp_path))
    for i in range(MAX_PER_LEVEL + 1):
        memory.on_live([absorption(ABSORBED_AT + timedelta(seconds=i), mark_id=f"a{i}")])
        memory.flush(ABSORBED_AT + timedelta(seconds=i))  # a0 written, then dropped by the bound
    after = LevelMemory(STARTED, files(tmp_path))
    assert after.load(ABSORBED_AT + timedelta(minutes=1)) == MAX_PER_LEVEL
    [level] = after.read(ABSORBED_AT + timedelta(minutes=1), [])
    assert "live:a0" not in {e.id for e in level.events}


def test_retention_deletes_the_sixth_day_once_a_utc_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = files(tmp_path)
    store.folder.mkdir(parents=True)
    kept_days = memory_days(ABSORBED_AT)
    assert kept_days[0] == date(2026, 12, 25) and kept_days[-1] == TODAY
    sixth = kept_days[0] - timedelta(days=1)
    for day in [sixth, *kept_days]:
        store.path(day).write_text("", encoding="utf-8")
    (store.folder / "notes.txt").write_text("not a day file", encoding="utf-8")
    memory = LevelMemory(STARTED, store)
    memory.flush(ABSORBED_AT)
    assert not store.path(sixth).exists()
    assert all(store.path(d).exists() for d in kept_days)
    assert (store.folder / "notes.txt").exists()
    # later the same UTC day the folder is not listed again; the next day it is
    swept: list[date] = []
    monkeypatch.setattr(store, "sweep", lambda keep_from: swept.append(keep_from) or [])
    memory.flush(ABSORBED_AT + timedelta(hours=10))
    assert swept == []
    memory.flush(ABSORBED_AT + timedelta(days=1))
    assert swept == [date(2026, 12, 26)]


def test_a_corrupt_line_is_logged_and_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = files(tmp_path)
    memory = LevelMemory(STARTED, store)
    memory.on_live([absorption()])
    memory.flush(ABSORBED_AT)
    # a write cut short, and a line that is not an event
    with store.path(TODAY).open("a", encoding="utf-8") as f:
        f.write('{"id": "nothing like an event"}\n{"id": "live:cut", "kind": "abs')
    # a fresh process appends after the broken line on a line of its own
    again = LevelMemory(STARTED, files(tmp_path))
    again.on_live([absorption(ABSORBED_AT, 48_800.0, "B-1")])
    again.flush(ABSORBED_AT + timedelta(seconds=5))
    caplog.set_level(logging.WARNING, logger="agentic_daytrade_lab.monitor.level_memory_files")
    after = LevelMemory(STARTED, files(tmp_path))
    assert after.load(ABSORBED_AT + timedelta(minutes=1)) == 2
    skipped = [r.getMessage() for r in caplog.records if "skipped line" in r.getMessage()]
    assert len(skipped) == 2
    assert "line 2 of" in skipped[0] and "line 3 of" in skipped[1]


def test_a_start_reads_only_the_5_day_files_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = files(tmp_path)
    store.folder.mkdir(parents=True)
    old = store.path(date(2026, 12, 1))
    old.write_text('{"id": "old"}\n', encoding="utf-8")
    opened: list[Path] = []
    read_text = Path.read_text

    def spy(self: Path, *args: object, **kwargs: object) -> str:
        opened.append(self)
        return read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", spy)
    for day in memory_days(ABSORBED_AT):
        store.path(day).write_text("", encoding="utf-8")
    LevelMemory(STARTED, store).load(ABSORBED_AT)
    assert opened == [store.path(d) for d in memory_days(ABSORBED_AT)]


def test_a_failed_write_keeps_the_changes_for_the_next_flush(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = files(tmp_path)
    memory = LevelMemory(STARTED, store)
    memory.on_live([absorption()])

    def full(day: date, records: object) -> None:
        raise OSError("no space left on device")

    monkeypatch.setattr(store, "append", full)
    with pytest.raises(OSError):
        memory.flush(ABSORBED_AT)
    monkeypatch.undo()
    assert memory.flush(ABSORBED_AT + timedelta(seconds=5)) == 1


def test_the_flow_service_flushes_in_a_thread_and_logs_a_failure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pytest.importorskip("fastapi")
    from agentic_daytrade_lab.monitor.app import FlowService
    from agentic_daytrade_lab.monitor.flow import Flow

    async def nothing() -> AsyncGenerator[tuple[str, Any], None]:
        return
        yield

    store = files(tmp_path)
    memory = LevelMemory(STARTED, store)
    service = FlowService(Flow("BTC"), nothing, clock=lambda: ABSORBED_AT, memory=memory)
    memory.on_live([absorption()])
    asyncio.run(service.flush_memory())
    assert [r["id"] for r in lines(store, TODAY)] == ["live:A-b-1"]
    # a failing write is logged, never raised into the loop
    memory.on_live([absorption(ABSORBED_AT, 48_800.0, "B-1")])
    store.path(TODAY).unlink()
    store.path(TODAY).mkdir()  # a folder where the day file should be: the append fails
    asyncio.run(service.flush_memory())
    assert any("a flush failed" in r.getMessage() for r in caplog.records)


def test_the_journal_s_day_files_are_read_again_only_when_they_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = BotJournal(tmp_path, "BTC")
    earlier = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
    fields = {k: v for k, v in signal("d0").items() if k not in ("event", "time")}
    journal.write(earlier, "shadow signal", **fields)
    write_candles(tmp_path, path(earlier, [AT, ABOVE]))
    read_days: list[date] = []
    shadow_lines = level_memory_module.shadow_lines

    def spy(j: BotJournal, day: date) -> list[dict[str, object]]:
        read_days.append(day)
        return shadow_lines(j, day)

    monkeypatch.setattr(level_memory_module, "shadow_lines", spy)
    reader = LevelMemoryReader(
        Stores(tmp_path, "BTC", INSTRUMENT), journal, LevelMemory(STARTED, files(tmp_path))
    )
    data = reader.read(ABSORBED_AT)
    assert read_days == [date(2026, 12, 26)]  # the days with a file, once
    assert {e.id for lv in data.levels for e in lv.events} >= {"journal:d0"}
    read_days.clear()
    reader.read(ABSORBED_AT + THIRTY_S)
    assert read_days == []
    # a change to today's file re-reads only today
    later = {k: v for k, v in signal("d1").items() if k not in ("event", "time")}
    journal.write(ABSORBED_AT, "shadow signal", **{**later, "level": 48_900.0})
    data = reader.read(ABSORBED_AT + 2 * THIRTY_S)
    assert read_days == [TODAY]
    assert {"journal:d0", "journal:d1"} <= {e.id for lv in data.levels for e in lv.events}
    # the 30 s candles of 26 December are in the cache: 5 days, not 2
    assert data.candles_until == candle(earlier + THIRTY_S, *ABOVE).end
