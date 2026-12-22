"""The disk guard (#240, PRD v3.27): raw flow is kept 90 days, so the data volume can fill up.

Each retention run reads the free space of the data volume:

| Free space | What happens                                                              |
|------------|---------------------------------------------------------------------------|
| >= 10 GB   | nothing                                                                   |
| < 10 GB    | a warning: retention logs it, the monitor's top bar shows "disk low"      |
| < 5 GB     | retention deletes the oldest raw flow days until 5 GB are free again       |

Only raw flow (the DOM and Times & Trades messages, `<root>/flow/raw/`) is ever deleted here:
never candles, walls, flow features, the journal, the books, the settings or the cases. Today's
raw flow day is never deleted either: the flow recorder is writing it.

`guard_plan` is pure (free space and day sizes in, the days to delete out); `guard_disk` reads the
sizes from the `FlowStore` and deletes. This module stays light (no DuckDB, no httpx): the
monitor reads `disk_state` every second.
"""

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from agentic_daytrade_lab.data.store import FlowStore

log = logging.getLogger(__name__)

GB = 1_000_000_000
DISK_WARN_BYTES = 10 * GB
"""Under this much free space the monitor warns (top bar) and retention logs a warning."""
DISK_FLOOR_BYTES = 5 * GB
"""Under this much free space retention deletes the oldest raw flow days until it is free again."""

DiskState = Literal["ok", "low", "critical"]


def disk_state(free: int, warn: int = DISK_WARN_BYTES, floor: int = DISK_FLOOR_BYTES) -> DiskState:
    """Pure: "ok" at `warn` or more free, "low" under it, "critical" under `floor`."""
    if free < floor:
        return "critical"
    if free < warn:
        return "low"
    return "ok"


def free_bytes(path: Path) -> int:
    """The free space of the filesystem holding `path` (the data volume in the containers)."""
    return shutil.disk_usage(path).free


@dataclass(frozen=True)
class RawDay:
    """One instrument's raw flow day on disk and its size in bytes."""

    instrument: str
    day: date
    size: int


def guard_plan(
    free: int, days: list[RawDay], today: date, floor: int = DISK_FLOOR_BYTES
) -> list[RawDay]:
    """Pure: the raw flow days to delete, oldest first, to bring `free` back to `floor`.

    Nothing when `free` is already at the floor or above. Days are taken oldest first (all
    instruments of one day before the next day) until the freed bytes cover the gap; today's day
    is never taken. When even every older day is not enough, all of them are returned.
    """
    if free >= floor:
        return []
    plan: list[RawDay] = []
    freed = 0
    for raw in sorted(days, key=lambda r: (r.day, r.instrument)):
        if free + freed >= floor:
            break
        if raw.day >= today:
            continue
        plan.append(raw)
        freed += raw.size
    return plan


def raw_days(store: "FlowStore") -> list[RawDay]:
    """Every raw flow day in the store with its size on disk."""
    return [
        RawDay(instrument, day, store.day_size(instrument, "raw", day))
        for instrument in store.instruments("raw")
        for day in store.days(instrument, "raw")
    ]


def guard_disk(
    store: "FlowStore",
    today: date,
    free: Callable[[], int],
    dry_run: bool = False,
    warn: int = DISK_WARN_BYTES,
    floor: int = DISK_FLOOR_BYTES,
) -> list[RawDay]:
    """Read the free space; warn under `warn`; under `floor` delete the planned raw flow days.

    Each deleted day is logged (instrument, day, size). Returns the days deleted (or, with
    `dry_run`, that would be). `free` is a function so a test can give a fake filesystem.
    """
    try:
        before = free()
    except OSError as error:
        log.warning("disk: cannot read the free space (%s); the disk guard skips this run", error)
        return []
    state = disk_state(before, warn, floor)
    if state == "ok":
        log.info("disk: %.1f GB free", before / GB)
        return []
    log.warning(
        "disk: %.1f GB free, under %.0f GB%s",
        before / GB,
        warn / GB,
        f"; deleting the oldest raw flow days until {floor / GB:.0f} GB are free"
        if state == "critical"
        else "",
    )
    plan = guard_plan(before, raw_days(store), today, floor)
    for raw in plan:
        log.warning(
            "disk guard: %s raw flow %s delete (%.2f GB)%s",
            raw.instrument,
            raw.day,
            raw.size / GB,
            " (dry run)" if dry_run else "",
        )
        if not dry_run:
            store.delete_day(raw.instrument, "raw", raw.day)
    if plan and not dry_run:
        after = free()
        if after < floor:
            log.error(
                "disk guard: still %.1f GB free after deleting %d raw flow day(s); "
                "nothing else is deleted: free space by hand",
                after / GB,
                len(plan),
            )
    elif state == "critical" and not plan:
        log.error("disk guard: under %.0f GB free and no older raw flow day to delete", floor / GB)
    return plan
