"""Half size on quiet days (#214, PRD v3.25 C2, `decisions/2026-12-20-half-size-on-quiet-days.md`).

On a **quiet day** (UTC) each slice is B ÷ 10 instead of B ÷ 5: the size factor is the
constitution's `quiet_day_size` (0.5). A quiet day is

| Reason | Days (UTC) |
|---|---|
| year-end | the year-end window, 24 December to 1 January inclusive (`ADL_YEAR_END_WINDOW`) |
| holiday | a date in `settings.holidays` (the NYSE full-day closures, `config.NYSE_HOLIDAYS`) |
| weekend | Saturday and Sunday |

When more than one applies, the first in that order is the reason: Saturday 26 December is
"year-end", Friday 25 December too. The limits C3, C4 and C5 and the C2 drawdown cap stay on the
**full** B, so a quiet day can only lose less. The books recorder writes the factor and its
reason in the day's book at 00:00 UTC; the bot sizes every new slice from the book of the day it
is placed in, so a trade carried over 00:00 keeps its filled slices and its new ones follow the
new day's size.

Pure: the holidays and the window are passed in.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Literal

SizeReason = Literal["weekend", "holiday", "year-end"]
SATURDAY = 5
FULL_SIZE = 1.0
_WINDOW = re.compile(r"^\s*(\d{1,2})-(\d{1,2})\s*\.\.\s*(\d{1,2})-(\d{1,2})\s*$")
_LEAP_YEAR = 2024  # validates 02-29


@dataclass(frozen=True)
class YearEndWindow:
    """A yearly window of month-days, inclusive; it may wrap the new year (12-24..01-01)."""

    start: tuple[int, int]  # (month, day)
    end: tuple[int, int]

    @classmethod
    def parse(cls, text: str) -> "YearEndWindow":
        """`MM-DD..MM-DD`, e.g. "12-24..01-01". Raises ValueError on anything else."""
        found = _WINDOW.match(text)
        if found is None:
            raise ValueError(f"year-end window {text!r}: expected MM-DD..MM-DD, e.g. 12-24..01-01")
        m1, d1, m2, d2 = (int(g) for g in found.groups())
        for month, day in ((m1, d1), (m2, d2)):
            date(_LEAP_YEAR, month, day)  # ValueError on a day that does not exist
        return cls((m1, d1), (m2, d2))

    def contains(self, day: date) -> bool:
        here = (day.month, day.day)
        if self.start <= self.end:
            return self.start <= here <= self.end
        return here >= self.start or here <= self.end  # wraps the new year

    def __str__(self) -> str:
        (m1, d1), (m2, d2) = self.start, self.end
        return f"{m1:02d}-{d1:02d}..{m2:02d}-{d2:02d}"


DEFAULT_YEAR_END = YearEndWindow((12, 24), (1, 1))


@dataclass(frozen=True)
class QuietDays:
    """What makes a day quiet: the holidays (`settings.holidays`) and the year-end window."""

    holidays: Collection[date]
    year_end: YearEndWindow = DEFAULT_YEAR_END


@dataclass(frozen=True)
class DaySize:
    """The day's slice size factor (1: full, B ÷ 5; 0.5: half, B ÷ 10) and why (None: full)."""

    factor: float = FULL_SIZE
    reason: SizeReason | None = None


def quiet_reason(day: date, quiet: QuietDays) -> SizeReason | None:
    """Why `day` (UTC) is quiet, or None for a full-size day."""
    if quiet.year_end.contains(day):
        return "year-end"
    if day in quiet.holidays:
        return "holiday"
    if day.weekday() >= SATURDAY:
        return "weekend"
    return None


def day_size(day: date, quiet: QuietDays, quiet_factor: float) -> DaySize:
    """The day's size: `quiet_factor` (the constitution's `quiet_day_size`) on a quiet day."""
    reason = quiet_reason(day, quiet)
    return DaySize(FULL_SIZE, None) if reason is None else DaySize(quiet_factor, reason)
