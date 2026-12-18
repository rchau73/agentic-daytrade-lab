"""The wall ranges' half-widths at runtime (#139): a file the owner changes, read each minute.

The owner's decision of 2026-12-18 (narrower ranges, adjustable while they are tested):

- `<root>/settings/wall_ranges.json`, in the data volume, holds the three half-widths in percent:
  `{"quiet": 0.10, "normal": 0.20, "high": 0.30, "changed_at": "...", "by": "owner"}`.
- The walls recorder reads it at each minute's snapshot, so a change applies from the next minute
  with no restart and no deploy. Each wall row stores the half-width it used; stored rows are
  never rewritten.
- A valid file overrides the settings (`ADL_WALL_HALF_WIDTH_PCT_*`); a missing file means the
  settings apply. A bad file (unparsable, a value <= 0 or > 2 %, or not quiet <= normal <= high)
  is ignored with a warning, and the settings apply.
- A change of the active widths is logged once, old -> new.

`adl-walls ranges show|set|reset` reads and writes the file (`data.cli`).
"""

import json
import logging
import os
import tempfile
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.data.wall_range import RangeSettings

SETTINGS_FILE = Path("settings") / "wall_ranges.json"
MAX_HALF_WIDTH_PCT = 2.0
DAY_TYPES = ("quiet", "normal", "high")

Source = Literal["file", "env"]


@dataclass(frozen=True)
class Widths:
    """The three half-widths, in percent."""

    quiet: float
    normal: float
    high: float

    def text(self) -> str:
        return f"quiet {self.quiet:.2f} %, normal {self.normal:.2f} %, high {self.high:.2f} %"


@dataclass(frozen=True)
class ActiveRule:
    """The rule a minute's snapshot uses (a `RangeSettings`), and where its widths came from."""

    wall_half_width_pct_quiet: float
    wall_half_width_pct_normal: float
    wall_half_width_pct_high: float
    holidays: Collection[date]
    source: Source
    problem: str | None = None  # why a file that exists was ignored

    @property
    def widths(self) -> Widths:
        return Widths(
            self.wall_half_width_pct_quiet,
            self.wall_half_width_pct_normal,
            self.wall_half_width_pct_high,
        )


def settings_path(root: Path) -> Path:
    return root / SETTINGS_FILE


def env_widths(settings: RangeSettings) -> Widths:
    return Widths(
        settings.wall_half_width_pct_quiet,
        settings.wall_half_width_pct_normal,
        settings.wall_half_width_pct_high,
    )


def problem_with(widths: Widths) -> str | None:
    """Why the widths are refused, or None: each in (0, 2] %, and quiet <= normal <= high."""
    for name in DAY_TYPES:
        value = getattr(widths, name)
        if not 0 < value <= MAX_HALF_WIDTH_PCT:
            return f"{name} {value:g} % is not above 0 and at most {MAX_HALF_WIDTH_PCT:g} %"
    if not widths.quiet <= widths.normal <= widths.high:
        return f"not quiet <= normal <= high ({widths.text()})"
    return None


def read_file(root: Path) -> tuple[Widths | None, str | None]:
    """(widths, None) for a valid file, (None, why) for a bad one, (None, None) with no file."""
    path = settings_path(root)
    try:
        raw: Any = json.loads(path.read_text())
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as error:
        return None, f"{path} is unreadable: {error}"
    if not isinstance(raw, dict):
        return None, f"{path} is not a JSON object"
    values: dict[str, float] = {}
    for name in DAY_TYPES:
        value = raw.get(name)
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None, f"{path}: {name} is missing or not a number"
        values[name] = float(value)
    widths = Widths(**values)
    problem = problem_with(widths)
    return (None, f"{path}: {problem}") if problem else (widths, None)


def active_rule(root: Path, settings: RangeSettings) -> ActiveRule:
    """The file's widths when it is valid, else the settings'; the holidays are the settings'."""
    widths, problem = read_file(root)
    source: Source = "file" if widths is not None else "env"
    chosen = widths or env_widths(settings)
    return ActiveRule(
        chosen.quiet, chosen.normal, chosen.high, settings.holidays, source, problem=problem
    )


def write_file(root: Path, widths: Widths, now: datetime, by: str = "owner") -> Path:
    """Validate and write the file atomically: a reader sees the old file or the new, never half.

    Raises ValueError with the reason for widths that `problem_with` refuses.
    """
    problem = problem_with(widths)
    if problem:
        raise ValueError(problem)
    path = settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "quiet": widths.quiet,
        "normal": widths.normal,
        "high": widths.high,
        "changed_at": now.isoformat(),
        "by": by,
    }
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wall_ranges.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(body, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def delete_file(root: Path) -> bool:
    """Remove the file (the settings apply again); False when there was none."""
    try:
        settings_path(root).unlink()
    except FileNotFoundError:
        return False
    return True


class RuntimeRanges:
    """The recorder's view: `current()` rereads the file each minute and logs each change once."""

    def __init__(self, root: Path, settings: RangeSettings) -> None:
        self.root = root
        self.settings = settings
        self._last: tuple[Widths, Source] | None = None
        self._last_problem: str | None = None

    def current(self) -> ActiveRule:
        rule = active_rule(self.root, self.settings)
        if rule.problem and rule.problem != self._last_problem:
            logging.warning("wall ranges: file ignored, using the env widths: %s", rule.problem)
        self._last_problem = rule.problem
        now = (rule.widths, rule.source)
        if self._last is None:
            logging.info("wall ranges: %s (%s)", rule.widths.text(), rule.source)
        elif now != self._last:
            old, old_source = self._last
            logging.info(
                "wall ranges changed: %s (%s) -> %s (%s)",
                old.text(),
                old_source,
                rule.widths.text(),
                rule.source,
            )
        self._last = now
        return rule
