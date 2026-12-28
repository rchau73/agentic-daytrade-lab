"""The trade journal: one JSON line per 5-minute close, "nothing" included (PRD E4 §2, #21), one
per entry event: every slice, refusal and stop change (E4 §3-§4, #107), and one per exit step and
stop move (E4 §4-§6, #108).

The lines themselves are `playbook.journal_line`, `entries.journal_line` and
`exits.journal_lines`, pure. This module only writes them, so the decisions stay free of I/O and
the same code runs in backtest and paper (E2).
"""

import os
from pathlib import Path

from agentic_daytrade_lab.trading.exits import ExitDecision, journal_lines
from agentic_daytrade_lab.trading.playbook import Decision, journal_line


def append(path: Path, decision: Decision) -> None:
    """Add the decision as one line at the end of the journal file, creating it if needed."""
    append_line(path, journal_line(decision))


def append_line(path: Path, line: str) -> None:
    """Add one already-built JSON line at the end of the journal file, creating it if needed.

    Power-cut safe (#393, the owner's go of 2026-12-28; I/O only, no rule): the line goes out
    whole, in one `write` on a file opened for appending, then `fsync`, so a line the bot moved
    on from is on the disk. A file whose last line a power cut tore (no newline at its end) gets
    a newline first, so the torn line stays alone and this one is whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (line + "\n").encode("utf-8")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)  # read: its last byte
    try:
        if not _ends_whole(fd):
            data = b"\n" + data
        written = 0
        while written < len(data):
            written += os.write(fd, data[written:])
        os.fsync(fd)
    finally:
        os.close(fd)


def _ends_whole(fd: int) -> bool:
    """True when the open file is empty or ends with a newline (its last line is whole)."""
    size = os.fstat(fd).st_size
    return size == 0 or os.pread(fd, 1, size - 1) == b"\n"


def append_exits(path: Path, decision: ExitDecision, asset: str | None = None) -> None:
    """Add the decision's exit steps and stop moves, one line each (nothing when it has none)."""
    lines = journal_lines(decision, asset)
    if not lines:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as journal:
        journal.writelines(line + "\n" for line in lines)
