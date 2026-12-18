"""Retention: coarser candles for older days, nothing kept past two years.

The owner's ladder (PRD v3.13). A candle day lives at one interval while its age is within the
limit; past it, the day is rolled up into a coarser interval and the finer files are deleted.

| Interval | Kept while age <= | Then                       |
|----------|-------------------|----------------------------|
| 30 s     | 90 days           | rolled up, finer deleted   |
| 5 min    | 182 days          | rolled up, finer deleted   |
| 15 min   | 365 days          | rolled up, finer deleted   |
| 1 h      | 730 days          | deleted                    |

Raw flow (the DOM and Times & Trades messages) is kept 5 days, then deleted (`clean_flow`).

Age is `today - day` in whole UTC days. `retention_plan` is pure (it takes `today`);
`apply` does the file work and never deletes a day before its coarser replacement is written.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from agentic_daytrade_lab.data.candles import aggregate
from agentic_daytrade_lab.data.store import CandleStore, FlowStore

log = logging.getLogger(__name__)

# (interval, last age in days it is kept). Order matters: finest first.
LADDER: tuple[tuple[timedelta, int], ...] = (
    (timedelta(seconds=30), 90),
    (timedelta(minutes=5), 182),
    (timedelta(minutes=15), 365),
    (timedelta(hours=1), 730),
)
MAX_AGE_DAYS = LADDER[-1][1]


@dataclass(frozen=True)
class Action:
    kind: Literal["roll_up", "delete"]
    interval: timedelta  # the interval of the file acted on
    day: date
    into: timedelta | None  # the coarser interval for roll_up


def retention_plan(days: dict[timedelta, list[date]], today: date) -> list[Action]:
    """Pure: which days to roll up and which to delete, oldest first.

    A day too old for its interval rolls up straight into the finest interval that still keeps
    that age (a 30 s day aged 200 goes to 15 min, not 5 min), so one run settles everything and
    a second run finds nothing to do. Past two years a day is deleted at any interval.
    """
    actions: list[Action] = []
    for interval, keep in LADDER:
        for day in days.get(interval, []):
            age = (today - day).days
            if age > MAX_AGE_DAYS:
                actions.append(Action("delete", interval, day, None))
            elif age > keep:
                actions.append(Action("roll_up", interval, day, _target(interval, age)))
    return sorted(actions, key=lambda a: (a.day, a.interval))


def _target(interval: timedelta, age: int) -> timedelta:
    """The first coarser interval whose limit still covers `age`."""
    return next(i for i, keep in LADDER if i > interval and keep >= age)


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


RAW_FLOW_DAYS = 5
"""Raw DOM and Times & Trades (millisecond book updates and aggressions): the last 5 days only
(PRD v3.13). They are big and only needed to recompute or study recent flow."""


def expired(days: list[date], today: date, keep: int) -> list[date]:
    """Pure: the days older than `keep` whole days, oldest first; a day aged `keep` stays."""
    return [day for day in sorted(days) if (today - day).days > keep]


def clean_flow(store: FlowStore, today: date, dry_run: bool = False) -> list[tuple[str, str, date]]:
    """Delete raw flow days past 5 days and per-second feature days past 2 years.

    Returns what was (or, with `dry_run`, would be) deleted as (kind, instrument, day).
    Per-second features follow the candles' two-year limit; rolling them up to a coarser grain
    is not defined yet (which columns sum, which keep the last value), so they stay at 1 s.
    """
    deleted = []
    for kind, keep in (("raw", RAW_FLOW_DAYS), ("features", MAX_AGE_DAYS)):
        for instrument in store.instruments(kind):
            for day in expired(store.days(instrument, kind), today, keep):
                if not dry_run:
                    store.delete_day(instrument, kind, day)
                deleted.append((kind, instrument, day))
    return deleted
