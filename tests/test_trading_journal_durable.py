"""`trading/journal.append_line` is power-cut safe (#393; the owner's go of 2026-12-28: "Yes, add
the disk flush to the journal writer"). An I/O change, not a rule: each line is written whole,
then fsync'd; a torn last line (a power cut mid-write) is still skipped on read, and the next
line is whole.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.trading import journal

AT = datetime(2026, 12, 28, 20, 0, tzinfo=UTC)


def test_a_line_is_written_whole_and_fsynced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []
    real = journal.os.fsync
    monkeypatch.setattr(journal.os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    path = tmp_path / "journal" / "BTC" / "2026-12-28.jsonl"
    journal.append_line(path, '{"event": "slice", "slice": 1}')
    journal.append_line(path, '{"event": "slice", "slice": 2}')
    assert len(synced) == 2
    assert path.read_text() == '{"event": "slice", "slice": 1}\n{"event": "slice", "slice": 2}\n'


def test_a_torn_last_line_is_skipped_on_read_and_the_next_line_is_whole(tmp_path: Path) -> None:
    bot = BotJournal(tmp_path, "BTC")
    path = bot.path(AT)
    journal.append_line(path, '{"time": "2026-12-28T20:00:00+00:00", "event": "slice"}')
    with path.open("ab") as raw:
        raw.write(b'{"time": "2026-12-28T20:00:01+00:00", "event": "fi')  # the power cut
    assert [x["event"] for x in bot.lines(AT.date())] == ["slice"]
    journal.append_line(path, '{"time": "2026-12-28T20:00:02+00:00", "event": "cancelled"}')
    assert [x["event"] for x in bot.lines(AT.date())] == ["slice", "cancelled"]
    assert path.read_bytes().endswith(b'"cancelled"}\n')
