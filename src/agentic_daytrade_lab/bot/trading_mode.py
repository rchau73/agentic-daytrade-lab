"""The owner's test-mode switch (#227, PRD C12): `trading_mode` is `counted` or `test`.

`docs/product/decisions/2026-12-20-test-mode.md`: one switch for the whole bot. A trade opened
while it says `test` is a test trade until it closes: its journal lines carry `mode: "test"`, it
counts in no metric, book, tile or analyst result, and it answers to its own limits (C12 in
`trading/constitution.py`). Switching while a trade is open changes the next trade only.

**The file.** `settings/trading_mode.json` in the settings folder (`ADL_SETTINGS_DIR`, else
`<root>/settings`), as the defended levels' settings (#178): `{"trading_mode": "test",
"changed_at": "...", "by": "monitor"}`. The monitor writes it (`POST /api/settings/trading-mode`,
`write`) atomically (`data/atomic.py`): the bot reads the old file or the new, never half. The bot
rereads it at most once a minute (`RuntimeMode`) and journals each change ("trading mode
changed"). **A missing or bad file is `counted`**: not JSON, not an object, an unknown mode.
Nothing defaults to test.
"""

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, get_args

from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.range_widths import settings_dir

TradingMode = Literal["counted", "test"]
MODES: tuple[TradingMode, ...] = get_args(TradingMode)
COUNTED: TradingMode = "counted"
TEST: TradingMode = "test"
FILE_NAME = "trading_mode.json"
REREAD_EVERY = timedelta(minutes=1)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModeReading:
    """The switch as read: its mode, where it came from ("file" or "default"), when and by whom
    it was last set, and why a file was ignored (None: it was not)."""

    mode: TradingMode
    source: Literal["file", "default"]
    changed_at: datetime | None = None
    by: str | None = None
    problem: str | None = None


def mode_path(root: Path) -> Path:
    return settings_dir(root) / FILE_NAME


def parse(raw: Any) -> tuple[TradingMode | None, str | None]:
    """The file's mode, or why it is refused."""
    if not isinstance(raw, dict):
        return None, "not a JSON object"
    mode = raw.get("trading_mode")
    if mode not in MODES:
        return None, f"trading_mode must be one of {', '.join(MODES)}, not {mode!r}"
    return mode, None


def read_mode(root: Path) -> ModeReading:
    """The switch: the file's mode, else `counted` (no file, or a bad one: `problem` says why)."""
    path = mode_path(root)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ModeReading(COUNTED, "default")
    except (OSError, ValueError) as error:
        return ModeReading(COUNTED, "default", problem=f"{path} is unreadable: {error}")
    mode, problem = parse(raw)
    if mode is None:
        return ModeReading(COUNTED, "default", problem=f"{path}: {problem}")
    return ModeReading(mode, "file", _time(raw.get("changed_at")), _text(raw.get("by")))


def write_mode(root: Path, mode: TradingMode, now: datetime, by: str) -> ModeReading:
    """Write the switch atomically (a reader sees the old file or the new); the new reading.
    Raises ValueError for a mode that is not one, OSError when the folder cannot be written."""
    if mode not in MODES:
        raise ValueError(f"trading_mode must be one of {', '.join(MODES)}")
    record = {"trading_mode": mode, "changed_at": now.astimezone(UTC).isoformat(), "by": by}
    atomic.write_text(mode_path(root), json.dumps(record, indent=2) + "\n")
    return read_mode(root)


class RuntimeMode:
    """The bot's view: `current(now)` rereads the file when a minute has passed since the last
    read, and warns once per new problem. `changed(now)` is the mode when it changed since the
    last call (None otherwise): what the bot journals."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._read_at: datetime | None = None
        self._reading: ModeReading | None = None
        self._told: TradingMode | None = None

    def current(self, now: datetime) -> ModeReading:
        if self._reading is None or self._read_at is None or now - self._read_at >= REREAD_EVERY:
            found = read_mode(self.root)
            if found.problem and (self._reading is None or self._reading.problem != found.problem):
                log.warning("trading mode: file ignored, counted: %s", found.problem)
            self._reading, self._read_at = found, now
        return self._reading

    def changed(self, now: datetime) -> ModeReading | None:
        """The reading when its mode differs from the last one told (the first call tells)."""
        reading = self.current(now)
        if reading.mode == self._told:
            return None
        self._told = reading.mode
        return reading


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except ValueError:
        return None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None
