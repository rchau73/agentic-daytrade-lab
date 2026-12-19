"""The range around a wall: the wall plus and minus a half-width set by the type of day (#99).

| Day type | Days (UTC) | Default half-width |
|---|---|---|
| quiet | Saturday, Sunday, a holiday | 0.10 % |
| high | Friday, the month's last business day, the monthly options expiry | 0.30 % |
| normal | every other day | 0.20 % |

Quiet wins over high: a holiday Friday is quiet. The owner's experiment of 2026-12-18 (narrower
ranges, #139), until the volatility study (E5 M2) calibrates them. They change at runtime, with
no deploy: `data.range_widths` reads `settings/wall_ranges.json` each minute. Since #166 the call
and put ranges may have their own widths (`PerSide`); by default they share them.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Protocol, runtime_checkable

from agentic_daytrade_lab.config import (
    DEFAULT_WALL_HALF_WIDTH_PCT_HIGH,
    DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL,
    DEFAULT_WALL_HALF_WIDTH_PCT_QUIET,
    NYSE_HOLIDAYS,
)

DayType = Literal["quiet", "high", "normal"]
RangeSide = Literal["call", "put"]

FRIDAY = 4
SATURDAY = 5


class RangeSettings(Protocol):
    """What the rule reads from the settings; `config.Settings` has these fields."""

    @property
    def wall_half_width_pct_quiet(self) -> float: ...
    @property
    def wall_half_width_pct_normal(self) -> float: ...
    @property
    def wall_half_width_pct_high(self) -> float: ...
    @property
    def holidays(self) -> Collection[date]: ...


@runtime_checkable
class PerSide(Protocol):
    """A rule with its own widths for the call ranges and the put ranges (#166)."""

    def for_side(self, side: RangeSide) -> RangeSettings: ...


def side_rule(rule: RangeSettings | PerSide, side: RangeSide) -> RangeSettings:
    """The rule of one side's ranges: its own with `PerSide`, else the one rule for both."""
    return rule.for_side(side) if isinstance(rule, PerSide) else rule


@dataclass(frozen=True)
class RangeRule:
    """The rule's values without reading the environment: the defaults, or a test's own."""

    wall_half_width_pct_quiet: float = DEFAULT_WALL_HALF_WIDTH_PCT_QUIET
    wall_half_width_pct_normal: float = DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL
    wall_half_width_pct_high: float = DEFAULT_WALL_HALF_WIDTH_PCT_HIGH
    holidays: Collection[date] = NYSE_HOLIDAYS


DEFAULT_RANGE_RULE = RangeRule()


def wall_range(wall: float, half_width_pct: float) -> tuple[float, float]:
    """Return (low, high) = wall -/+ half_width_pct percent of the wall.

    Example: a wall at 40,000 with 0.25 % gives (39,900.0, 40,100.0).
    """
    half_width = wall * half_width_pct / 100
    return (wall - half_width, wall + half_width)


def _last_day_of_month(day: date) -> date:
    first_of_next = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first_of_next - timedelta(days=1)


def _is_business_day(day: date, holidays: Collection[date]) -> bool:
    return day.weekday() < SATURDAY and day not in holidays


def last_business_day(day: date, holidays: Collection[date]) -> date:
    """The last weekday of `day`'s month that is not a holiday."""
    last = _last_day_of_month(day)
    while not _is_business_day(last, holidays):
        last -= timedelta(days=1)
    return last


def monthly_expiry(day: date) -> date:
    """Deribit's monthly options expiry in `day`'s month: the last Friday."""
    last = _last_day_of_month(day)
    return last - timedelta(days=(last.weekday() - FRIDAY) % 7)


def day_type(day: date, holidays: Collection[date]) -> DayType:
    """The type of a UTC day. Pure: the holidays are passed in."""
    if not _is_business_day(day, holidays):
        return "quiet"
    if (
        day.weekday() == FRIDAY
        or day == last_business_day(day, holidays)
        or day == monthly_expiry(day)
    ):
        return "high"
    return "normal"


def half_width_pct(day: date, settings: RangeSettings) -> float:
    """The half-width, in percent, of a wall's range on a UTC day."""
    widths: dict[DayType, float] = {
        "quiet": settings.wall_half_width_pct_quiet,
        "normal": settings.wall_half_width_pct_normal,
        "high": settings.wall_half_width_pct_high,
    }
    return widths[day_type(day, settings.holidays)]
