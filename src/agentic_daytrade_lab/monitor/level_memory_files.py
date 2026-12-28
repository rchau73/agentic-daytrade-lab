"""The DOM's level memory on disk (owner, 2026-12-28; #348): its live events (absorbed, iceberg?,
pulled) kept for 5 days, so a monitor restart keeps them.

**Storage.** One JSON line per change of an event, one file per UTC day of the write:

    <level memory dir>/<ASSET>/<YYYY-MM-DD>.jsonl

The folder is `ADL_LEVEL_MEMORY_DIR` when set, else `level-memory/` in the cases folder
(`ADL_CASES_DIR`: in the stack the `cases` volume, the monitor's writable mount), as
`flow_labels.py` keeps its files. A line is the event's whole state, its revisit tracker
included, so the latest line of an id wins on read; a `gone` line says the memory's bounds
dropped it. Lines are appended, never rewritten: a write cut short leaves a broken last line,
which the next read logs and skips (the next append starts on a new line).

**Bounds.** A read opens only the day files it is given, by name (the memory asks for its 5 UTC
days, once, at start); the sweep lists the folder's names once per UTC day and deletes the days
before the first kept one. Nothing here runs on the event loop: the memory calls it from a
thread.
"""

import json
import logging
import os
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from agentic_daytrade_lab.monitor.case_store import cases_dir
from agentic_daytrade_lab.monitor.schema import (
    LevelKind,
    LevelMemoryKind,
    LevelMemorySource,
    LevelOutcome,
)

log = logging.getLogger(__name__)

LEVEL_MEMORY_DIR_ENV = "ADL_LEVEL_MEMORY_DIR"
SUFFIX = ".jsonl"


def level_memory_dir(root: Path) -> Path:
    """`ADL_LEVEL_MEMORY_DIR` when set, else `level-memory/` in the cases folder."""
    configured = os.environ.get(LEVEL_MEMORY_DIR_ENV)
    return Path(configured) if configured else cases_dir(root) / "level-memory"


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StoredEvent(_Line):
    """One event's state when it was written: what it is, and where its revisit tracker was."""

    id: str
    kind: LevelMemoryKind
    source: LevelMemorySource
    time: AwareDatetime
    last: AwareDatetime
    price: float
    side: LevelKind
    text: str
    btc: float
    pulls: int
    role: LevelKind
    phase: Literal["at", "away", "revisit"]
    revisits: list[tuple[AwareDatetime, LevelOutcome]]
    count: int
    checked: AwareDatetime | None


class StoredGone(_Line):
    """The memory's bounds dropped this event: an older line of it must not come back."""

    id: str
    gone: Literal[True]


Stored = StoredEvent | StoredGone


def parse_line(text: str) -> Stored:
    """One line, or ValueError (a `ValidationError` is one) when it is not a stored event."""
    raw = json.loads(text)
    if isinstance(raw, dict) and raw.get("gone") is True:
        return StoredGone.model_validate(raw)
    return StoredEvent.model_validate(raw)


class LevelMemoryFiles:
    """The day files of one asset's level memory."""

    def __init__(self, directory: Path, asset: str) -> None:
        self.folder = directory / asset
        self._ends_clean: set[date] = set()
        """The day files this process has appended to: known to end on a whole line."""

    def path(self, day: date) -> Path:
        return self.folder / f"{day.isoformat()}{SUFFIX}"

    def read(self, days: Sequence[date]) -> list[Stored]:
        """The lines of these day files, in day and line order; a missing day is no line, an
        unreadable file or line is logged and skipped, never silently."""
        out: list[Stored] = []
        for day in days:
            path = self.path(day)
            try:
                text = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                continue
            except OSError:
                log.exception("level memory: cannot read %s; its events are not kept", path)
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if not line.strip():
                    continue
                try:
                    out.append(parse_line(line))
                except (ValueError, ValidationError) as error:
                    log.warning(
                        "level memory: skipped line %d of %s, it is not a stored event (%s)",
                        number,
                        path,
                        str(error).splitlines()[0],
                    )
        return out

    def append(self, day: date, records: Iterable[Stored]) -> None:
        """The records as lines at the end of the day's file (made when missing)."""
        lines = "".join(r.model_dump_json() + "\n" for r in records)
        if not lines:
            return
        path = self.path(day)
        self.folder.mkdir(parents=True, exist_ok=True)
        if day not in self._ends_clean and _ends_mid_line(path):
            lines = "\n" + lines  # a write cut short: its broken line stays one line, skipped
        with path.open("a", encoding="utf-8") as f:
            f.write(lines)
        self._ends_clean.add(day)

    def sweep(self, keep_from: date) -> list[date]:
        """Delete the day files before `keep_from`, by their names; returns the days deleted."""
        try:
            names = [p.name for p in self.folder.iterdir()]
        except FileNotFoundError:
            return []
        deleted: list[date] = []
        for name in sorted(names):
            day = _day_of(name)
            if day is None or day >= keep_from:
                continue
            self.path(day).unlink(missing_ok=True)
            deleted.append(day)
        if deleted:
            log.info("level memory: deleted %d day file(s) before %s", len(deleted), keep_from)
        return deleted


def _day_of(name: str) -> date | None:
    if not name.endswith(SUFFIX):
        return None
    try:
        return datetime.strptime(name.removesuffix(SUFFIX), "%Y-%m-%d").date()
    except ValueError:
        return None


def _ends_mid_line(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                return False
            f.seek(-1, os.SEEK_END)
            return f.read(1) != b"\n"
    except FileNotFoundError:
        return False
