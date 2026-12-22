"""Retention: coarser candles for older days, nothing kept past two years.

The owner's ladder (PRD v3.13). A candle day lives at one interval while its age is within the
limit; past it, the day is rolled up into a coarser interval and the finer files are deleted.

| Interval | Kept while age <= | Then                       |
|----------|-------------------|----------------------------|
| 30 s     | 90 days           | rolled up, finer deleted   |
| 5 min    | 182 days          | rolled up, finer deleted   |
| 15 min   | 365 days          | rolled up, finer deleted   |
| 1 h      | 730 days          | deleted                    |

The 0DTE walls follow the same ladder from 1 minute instead of 30 s (`WALL_LADDER`, #74): a
coarser wall row is the wall row at that candle's close, not an average (`walls_at_close`).

Raw flow (the DOM and Times & Trades messages) is kept 90 days (PRD v3.27, #240; the setting
`ADL_RAW_FLOW_DAYS`), then deleted (`clean_flow`); the disk guard (`data.disk`) deletes the
oldest raw flow days sooner when the data volume runs under 5 GB free.
The account's equity snapshots (#155, one a minute) are kept two years, then deleted
(`clean_account`), as the per-second flow features.

Age is `today - day` in whole UTC days. `retention_plan` is pure (it takes `today`);
`apply` does the file work and never deletes a day before its coarser replacement is written.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from agentic_daytrade_lab.data.candles import aggregate, bucket_start
from agentic_daytrade_lab.data.store import (
    ONE_MINUTE,
    AccountStore,
    CandleStore,
    FlowStore,
    WallStore,
)
from agentic_daytrade_lab.data.walls import WallRow

log = logging.getLogger(__name__)

# (interval, last age in days it is kept). Order matters: finest first.
LADDER: tuple[tuple[timedelta, int], ...] = (
    (timedelta(seconds=30), 90),
    (timedelta(minutes=5), 182),
    (timedelta(minutes=15), 365),
    (timedelta(hours=1), 730),
)
MAX_AGE_DAYS = LADDER[-1][1]

# The walls: recorded every minute, then the candles' own steps and limits.
WALL_LADDER: tuple[tuple[timedelta, int], ...] = ((ONE_MINUTE, LADDER[0][1]), *LADDER[1:])

Ladder = tuple[tuple[timedelta, int], ...]


@dataclass(frozen=True)
class Action:
    kind: Literal["roll_up", "delete"]
    interval: timedelta  # the interval of the file acted on
    day: date
    into: timedelta | None  # the coarser interval for roll_up


def retention_plan(
    days: dict[timedelta, list[date]], today: date, ladder: Ladder = LADDER
) -> list[Action]:
    """Pure: which days to roll up and which to delete, oldest first.

    A day too old for its interval rolls up straight into the finest interval that still keeps
    that age (a 30 s day aged 200 goes to 15 min, not 5 min), so one run settles everything and
    a second run finds nothing to do. Past two years a day is deleted at any interval.
    """
    actions: list[Action] = []
    max_age = ladder[-1][1]
    for interval, keep in ladder:
        for day in days.get(interval, []):
            age = (today - day).days
            if age > max_age:
                actions.append(Action("delete", interval, day, None))
            elif age > keep:
                actions.append(Action("roll_up", interval, day, _target(ladder, interval, age)))
    return sorted(actions, key=lambda a: (a.day, a.interval))


def _target(ladder: Ladder, interval: timedelta, age: int) -> timedelta:
    """The first coarser interval whose limit still covers `age`."""
    return next(i for i, keep in ladder if i > interval and keep >= age)


def apply(store: CandleStore, instrument: str, plan: list[Action]) -> None:
    """Roll up by reading, aggregating and writing the coarser day; then delete the finer day.

    The delete comes only after the write returned, so a failed write (it raises) leaves the
    finer day in place. The roll-up is partial: a bucket with only some of its finer candles (a
    recorder gap) still becomes a coarser candle, so coarsening a day never loses data.
    """
    for action in plan:
        if action.kind == "roll_up" and action.into is not None:
            start = datetime.combine(action.day, time.min, tzinfo=UTC)
            fine = store.read(instrument, action.interval, start, start + timedelta(days=1))
            coarse = aggregate(fine, action.into, partial=True)
            gaps = len(coarse) - len(aggregate(fine, action.into))
            if gaps:
                log.info("%s %s: %d partial bucket(s) rolled up", instrument, action.day, gaps)
            store.write(instrument, coarse)
        store.delete_day(instrument, action.interval, action.day)


def walls_at_close(rows: list[WallRow], interval: timedelta) -> list[WallRow]:
    """Pure: per UTC-aligned `interval` bucket, the last row inside it, oldest first.

    That is the wall row at the candle's close: the newest walls known when the candle
    [start, start + interval) closed. A row stamped exactly at the close belongs to the next
    candle (it was fetched just after the close), so it is never used: no look-ahead.
    The row is kept whole, its own `time` included (the minute it describes), so the ranked
    walls survive and rolling 1 min -> 5 min -> 15 min gives the same rows as 1 min -> 15 min.
    """
    last: dict[datetime, WallRow] = {}
    for row in sorted(rows, key=lambda r: r.time):
        last[bucket_start(row.time, interval)] = row
    return [last[start] for start in sorted(last)]


def apply_walls(store: WallStore, asset: str, plan: list[Action]) -> None:
    """Like `apply`, for the walls: write the coarser day, then delete the finer one.

    The coarser day is merged with what is already there (another finer interval may have rolled
    into it before), so a re-run after a crash between the write and the delete changes nothing.
    """
    for action in plan:
        if action.kind == "roll_up" and action.into is not None:
            fine = store.read(asset, action.day, action.interval)
            already = store.read(asset, action.day, action.into)
            coarse = walls_at_close(already + fine, action.into)
            store.write_day(asset, action.day, coarse, action.into)
        store.delete_day(asset, action.interval, action.day)


RAW_FLOW_DAYS = 90
"""Raw DOM and Times & Trades (millisecond book updates and aggressions): the last 90 days (PRD
v3.27, #240; 5 days before), enough to study the flow over a quarter. The default of the setting
`ADL_RAW_FLOW_DAYS` (`Settings.raw_flow_days`). They are big: the disk guard watches the space."""


def expired(days: list[date], today: date, keep: int) -> list[date]:
    """Pure: the days older than `keep` whole days, oldest first; a day aged `keep` stays."""
    return [day for day in sorted(days) if (today - day).days > keep]


def clean_flow(
    store: FlowStore, today: date, dry_run: bool = False, raw_days: int = RAW_FLOW_DAYS
) -> list[tuple[str, str, date]]:
    """Delete raw flow days past `raw_days` (90 by default) and per-second feature days past
    2 years.

    Returns what was (or, with `dry_run`, would be) deleted as (kind, instrument, day).
    Per-second features follow the candles' two-year limit; rolling them up to a coarser grain
    is not defined yet (which columns sum, which keep the last value), so they stay at 1 s.
    """
    deleted = []
    for kind, keep in (("raw", raw_days), ("features", MAX_AGE_DAYS)):
        for instrument in store.instruments(kind):
            for day in expired(store.days(instrument, kind), today, keep):
                if not dry_run:
                    store.delete_day(instrument, kind, day)
                deleted.append((kind, instrument, day))
    return deleted


def clean_account(
    store: AccountStore, today: date, dry_run: bool = False
) -> list[tuple[str, date]]:
    """Delete the equity snapshot days past two years (#155); returns (asset, day) deleted (or,
    with `dry_run`, that would be). The Performance page reads the books' daily rows for older
    days, which are kept."""
    deleted = []
    for asset in store.assets():
        for day in expired(store.days(asset), today, MAX_AGE_DAYS):
            if not dry_run:
                store.delete_day(asset, day)
            deleted.append((asset, day))
    return deleted
