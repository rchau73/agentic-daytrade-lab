"""The wall ranges' half-widths at runtime (#139, #166): a file the owner changes, read each minute.

The owner's decisions of 2026-12-18 (narrower ranges, adjustable while they are tested) and
2026-12-19 (separate widths for the call and the put ranges, set from the monitor's Settings page
as well as the command line):

- `settings/wall_ranges.json` holds the half-widths in percent, per side and day type:
  `{"call": {"quiet": 0.10, "normal": 0.20, "high": 0.30}, "put": {...}, "changed_at": "...",
  "by": "owner"}`. The older flat form, `{"quiet": 0.10, "normal": 0.20, "high": 0.30}`, stays
  valid and means both sides.
- The folder is `<root>/settings`, or `ADL_SETTINGS_DIR` when set: in the stack it is its own
  volume, the one folder the monitor may write (compose.yaml). `migrate_legacy` moves a file left
  in `<root>/settings` by #139 there.
- The walls recorder reads it at each minute's snapshot, so a change applies from the next minute
  with no restart and no deploy. Each wall row stores the half-width each side used; stored rows
  are never rewritten.
- A valid file overrides the settings (`ADL_WALL_HALF_WIDTH_PCT_*`, both sides); a missing file
  means the settings apply. A bad file (unparsable, a value <= 0 or > 2 %, or not
  quiet <= normal <= high on a side) is ignored with a warning, and the settings apply.
- A change of the active widths is logged once, old -> new; each change made through `change`
  (the CLI and the Settings page) is also kept in `settings/wall_ranges_history.jsonl`.

`adl-walls ranges show|set|reset` (`data.cli`) and `PUT /api/settings/ranges` (`monitor`) write it.
"""

import json
import logging
import os
import shutil
import tempfile
from collections.abc import Collection
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.data.wall_range import RangeRule, RangeSettings, RangeSide

SETTINGS_FILE = Path("settings") / "wall_ranges.json"
FILE_NAME = "wall_ranges.json"
HISTORY_NAME = "wall_ranges_history.jsonl"
SETTINGS_DIR_ENV = "ADL_SETTINGS_DIR"
MAX_HALF_WIDTH_PCT = 2.0
Source = Literal["file", "env"]
DayField = Literal["quiet", "normal", "high"]
Field = Literal[DayField, "order"]
DAY_TYPES: tuple[DayField, DayField, DayField] = ("quiet", "normal", "high")
SIDES: tuple[RangeSide, RangeSide] = ("call", "put")


@dataclass(frozen=True)
class Widths:
    """The three half-widths of one side, in percent."""

    quiet: float
    normal: float
    high: float

    def text(self) -> str:
        return f"quiet {self.quiet:.2f} %, normal {self.normal:.2f} %, high {self.high:.2f} %"


@dataclass(frozen=True)
class SideWidths:
    """The call ranges' widths and the put ranges'; the same values unless the owner splits them."""

    call: Widths
    put: Widths

    @classmethod
    def both(cls, widths: Widths) -> "SideWidths":
        return cls(widths, widths)

    def of(self, side: RangeSide) -> Widths:
        return self.call if side == "call" else self.put

    def with_values(self, side: RangeSide | None, **given: float) -> "SideWidths":
        """These widths with `given` (quiet/normal/high) changed on one side, or both (None)."""
        call = replace(self.call, **given) if side in (None, "call") else self.call
        put = replace(self.put, **given) if side in (None, "put") else self.put
        return SideWidths(call, put)

    def text(self) -> str:
        if self.call == self.put:
            return self.call.text()
        return f"call {self.call.text()}; put {self.put.text()}"


@dataclass(frozen=True)
class Problem:
    """Why one width (or a side's order) is refused; `side` None for the flat file form."""

    side: RangeSide | None
    field: Field
    message: str


@dataclass(frozen=True)
class ActiveRule:
    """The rule a minute's snapshot uses (`PerSide`), and where its widths came from."""

    call: Widths
    put: Widths
    holidays: Collection[date]
    source: Source
    problem: str | None = None  # why a file that exists was ignored

    @property
    def widths(self) -> SideWidths:
        return SideWidths(self.call, self.put)

    def for_side(self, side: RangeSide) -> RangeSettings:
        """One side's rule: its widths and the settings' holidays."""
        widths = self.widths.of(side)
        return RangeRule(widths.quiet, widths.normal, widths.high, self.holidays)


@dataclass(frozen=True)
class Change:
    """One change of the widths, as `history` returns it; a reset has `new_source` "env"."""

    at: datetime
    by: str
    old: SideWidths
    old_source: Source
    new: SideWidths
    new_source: Source


def settings_dir(root: Path) -> Path:
    """`ADL_SETTINGS_DIR` when set (the stack's settings volume), else `<root>/settings`."""
    configured = os.environ.get(SETTINGS_DIR_ENV)
    return Path(configured) if configured else root / SETTINGS_FILE.parent


def settings_path(root: Path) -> Path:
    return settings_dir(root) / FILE_NAME


def history_path(root: Path) -> Path:
    return settings_dir(root) / HISTORY_NAME


def env_widths(settings: RangeSettings) -> Widths:
    return Widths(
        settings.wall_half_width_pct_quiet,
        settings.wall_half_width_pct_normal,
        settings.wall_half_width_pct_high,
    )


def side_problems(widths: Widths, side: RangeSide | None) -> list[Problem]:
    """Each width in (0, 2] %, and quiet <= normal <= high; `side` names them in the messages."""
    label = f"{side} " if side else ""
    out: list[Problem] = []
    for name in DAY_TYPES:
        value = getattr(widths, name)
        if not 0 < value <= MAX_HALF_WIDTH_PCT:
            limit = f"is not above 0 and at most {MAX_HALF_WIDTH_PCT:g} %"
            message = f"{label}{name} {value:g} % {limit}"
            out.append(Problem(side, name, message))
    if not out and not widths.quiet <= widths.normal <= widths.high:
        where = f"{side}: " if side else ""
        message = f"{where}not quiet <= normal <= high ({widths.text()})"
        out.append(Problem(side, "order", message))
    return out


def problems(widths: SideWidths) -> list[Problem]:
    """Every refused width of both sides, call first: empty when the widths are valid."""
    return [p for side in SIDES for p in side_problems(widths.of(side), side)]


def problem_with(widths: Widths | SideWidths) -> str | None:
    """Why the widths are refused, in one line, or None."""
    found = side_problems(widths, None) if isinstance(widths, Widths) else problems(widths)
    return "; ".join(p.message for p in found) or None


def _parse_widths(raw: Any, where: str) -> tuple[Widths | None, str | None]:
    if not isinstance(raw, dict):
        return None, f"{where}is not a JSON object"
    values: dict[str, float] = {}
    for name in DAY_TYPES:
        value = raw.get(name)
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None, f"{where}{name} is missing or not a number"
        values[name] = float(value)
    return Widths(**values), None


def parse(raw: Any) -> tuple[SideWidths | None, str | None]:
    """The file's widths, or why it is refused: the per-side form or the flat one (both sides)."""
    if not isinstance(raw, dict):
        return None, "not a JSON object"
    if not any(side in raw for side in SIDES):
        flat, problem = _parse_widths(raw, "")
        if flat is None:
            return None, problem
        refused = problem_with(flat)
        return (None, refused) if refused else (SideWidths.both(flat), None)
    if any(name in raw for name in DAY_TYPES):
        return None, "both the flat form and call/put: keep one"
    sides: dict[str, Widths] = {}
    for side in SIDES:
        widths, problem = _parse_widths(raw.get(side), f"{side}: ")
        if widths is None:
            return None, problem
        sides[side] = widths
    pair = SideWidths(**sides)
    refused = problem_with(pair)
    return (None, refused) if refused else (pair, None)


def _read_raw(root: Path) -> Any:
    return json.loads(settings_path(root).read_text())


def read_file(root: Path) -> tuple[SideWidths | None, str | None]:
    """(widths, None) for a valid file, (None, why) for a bad one, (None, None) with no file."""
    path = settings_path(root)
    try:
        raw = _read_raw(root)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as error:
        return None, f"{path} is unreadable: {error}"
    widths, problem = parse(raw)
    return (None, f"{path}: {problem}") if problem else (widths, None)


def file_meta(root: Path) -> tuple[str | None, str | None]:
    """The file's (changed_at, by), each None when it does not say or there is no file."""
    try:
        raw = _read_raw(root)
    except (OSError, ValueError):
        return None, None
    if not isinstance(raw, dict):
        return None, None
    changed, by = raw.get("changed_at"), raw.get("by")
    return (changed if isinstance(changed, str) else None, by if isinstance(by, str) else None)


def active_rule(root: Path, settings: RangeSettings) -> ActiveRule:
    """The file's widths when it is valid, else the settings'; the holidays are the settings'."""
    widths, problem = read_file(root)
    source: Source = "file" if widths is not None else "env"
    chosen = widths or SideWidths.both(env_widths(settings))
    return ActiveRule(chosen.call, chosen.put, settings.holidays, source, problem=problem)


def _atomic_write(path: Path, text: str) -> None:
    """A temporary file in the same folder, then one rename: readers see old or new, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wall_ranges.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_file(root: Path, widths: SideWidths | Widths, now: datetime, by: str = "owner") -> Path:
    """Validate and write the file atomically, in the per-side form (`Widths`: both sides).

    Raises ValueError with the reason for widths that `problem_with` refuses; nothing is written.
    """
    pair = SideWidths.both(widths) if isinstance(widths, Widths) else widths
    problem = problem_with(pair)
    if problem:
        raise ValueError(problem)
    path = settings_path(root)
    body = {
        "call": asdict(pair.call),
        "put": asdict(pair.put),
        "changed_at": now.isoformat(),
        "by": by,
    }
    _atomic_write(path, json.dumps(body, indent=2) + "\n")
    return path


def delete_file(root: Path) -> bool:
    """Remove the file (the settings apply again); False when there was none."""
    try:
        settings_path(root).unlink()
    except FileNotFoundError:
        return False
    return True


def change(
    root: Path,
    settings: RangeSettings,
    new: SideWidths | None,
    now: datetime,
    by: str = "owner",
) -> tuple[ActiveRule, ActiveRule]:
    """Write `new` (None: remove the file, back to the env widths) and keep it in the history.

    Returns the active rule (before, after). Raises ValueError for refused widths, writing
    nothing: neither the file nor the history.
    """
    before = active_rule(root, settings)
    if new is None:
        delete_file(root)
    else:
        write_file(root, new, now, by)
    after = active_rule(root, settings)
    line = {
        "at": now.isoformat(),
        "by": by,
        "old": asdict(before.widths),
        "old_source": before.source,
        "new": asdict(after.widths),
        "new_source": after.source,
    }
    history_path(root).parent.mkdir(parents=True, exist_ok=True)
    with history_path(root).open("a") as out:
        out.write(json.dumps(line) + "\n")
    logging.info(
        "wall ranges set by %s: %s (%s) -> %s (%s)",
        by,
        before.widths.text(),
        before.source,
        after.widths.text(),
        after.source,
    )
    return before, after


def _side_widths(raw: dict[str, Any]) -> SideWidths:
    return SideWidths(Widths(**raw["call"]), Widths(**raw["put"]))


def history(root: Path, limit: int = 10) -> list[Change]:
    """The last `limit` changes, newest first; a line that does not parse is skipped."""
    try:
        lines = history_path(root).read_text().splitlines()
    except OSError:
        return []
    out: list[Change] = []
    for text in reversed(lines):
        if len(out) >= limit:
            break
        try:
            raw = json.loads(text)
            out.append(
                Change(
                    at=datetime.fromisoformat(raw["at"]),
                    by=str(raw["by"]),
                    old=_side_widths(raw["old"]),
                    old_source=raw["old_source"],
                    new=_side_widths(raw["new"]),
                    new_source=raw["new_source"],
                )
            )
        except (ValueError, KeyError, TypeError):
            continue
    return out


def migrate_legacy(root: Path) -> Path | None:
    """Move a file #139 wrote in `<root>/settings` to `ADL_SETTINGS_DIR` (#166), once.

    Only when the settings folder is elsewhere and has no file of its own; returns the new path
    when a file was moved. The walls recorder calls it at start, where both are writable.
    """
    legacy = root / SETTINGS_FILE
    target = settings_path(root)
    if legacy.resolve() == target.resolve() or not legacy.exists() or target.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{FILE_NAME}.moving")
    shutil.copyfile(legacy, tmp)
    os.replace(tmp, target)
    legacy.unlink()
    logging.info("wall ranges: moved %s to %s", legacy, target)
    return target


def writable(root: Path) -> bool:
    """Whether the settings folder can be written here (the monitor's is a volume of its own)."""
    folder = settings_dir(root)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return os.access(folder, os.W_OK)


class RuntimeRanges:
    """The recorder's view: `current()` rereads the file each minute and logs each change once."""

    def __init__(self, root: Path, settings: RangeSettings) -> None:
        self.root = root
        self.settings = settings
        self._last: tuple[SideWidths, Source] | None = None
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
