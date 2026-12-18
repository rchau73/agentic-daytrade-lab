"""The wall range is the wall +/- a half-width set by the UTC day's type (#99)."""

from datetime import date

import pytest
from pydantic import ValidationError

from agentic_daytrade_lab.config import NYSE_HOLIDAYS, Settings
from agentic_daytrade_lab.data.wall_range import (
    DEFAULT_RANGE_RULE,
    RangeRule,
    day_type,
    half_width_pct,
    wall_range,
)

WALL = 40_000


def range_on(day: date, rule: RangeRule = DEFAULT_RANGE_RULE) -> tuple[float, float]:
    low, high = wall_range(WALL, half_width_pct(day, rule))
    return (round(low, 6), round(high, 6))


# The issue's scenarios, one test each.


def test_a_normal_day() -> None:
    wednesday = date(2026, 12, 16)
    assert day_type(wednesday, NYSE_HOLIDAYS) == "normal"
    assert range_on(wednesday) == (39_920, 40_080)


def test_a_friday() -> None:
    friday = date(2026, 12, 18)
    assert day_type(friday, NYSE_HOLIDAYS) == "high"
    assert range_on(friday) == (39_880, 40_120)


def test_a_weekend() -> None:
    saturday = date(2026, 12, 19)
    assert day_type(saturday, NYSE_HOLIDAYS) == "quiet"
    assert range_on(saturday) == (39_960, 40_040)
    assert day_type(date(2026, 12, 20), NYSE_HOLIDAYS) == "quiet"  # Sunday


def test_a_holiday_friday_is_quiet() -> None:
    christmas = date(2026, 12, 25)  # a Friday, and in the default ADL_HOLIDAYS
    assert christmas.weekday() == 4
    assert day_type(christmas, NYSE_HOLIDAYS) == "quiet"
    assert range_on(christmas) == (39_960, 40_040)


def test_the_last_business_day_of_the_month() -> None:
    thursday = date(2026, 12, 31)
    assert thursday.weekday() == 3
    assert day_type(thursday, NYSE_HOLIDAYS) == "high"
    assert range_on(thursday) == (39_880, 40_120)


# More cases.


def test_the_last_day_of_a_month_on_a_saturday() -> None:
    """October 2026 ends on a Saturday: its last business day is Friday the 30th, high anyway."""
    assert day_type(date(2026, 10, 31), NYSE_HOLIDAYS) == "quiet"
    assert day_type(date(2026, 10, 30), NYSE_HOLIDAYS) == "high"
    assert day_type(date(2026, 10, 29), NYSE_HOLIDAYS) == "normal"


def test_a_holiday_monday_is_quiet() -> None:
    labor_day = date(2026, 9, 7)
    assert day_type(labor_day, NYSE_HOLIDAYS) == "quiet"
    assert day_type(labor_day, []) == "normal"  # not a holiday without the list


def test_a_holiday_on_the_last_weekday_moves_the_last_business_day() -> None:
    """Friday 2027-12-31 as a holiday (a test list): Thursday the 30th is the last business day."""
    assert day_type(date(2027, 12, 30), []) == "normal"
    assert day_type(date(2027, 12, 30), [date(2027, 12, 31)]) == "high"


def test_the_monthly_expiry_is_high_on_its_own() -> None:
    """Deribit's monthly expiry is the last Friday: 2026-12-25. Here it is not a holiday."""
    assert day_type(date(2026, 12, 25), []) == "high"


def test_the_widths_come_from_the_rule() -> None:
    rule = RangeRule(wall_half_width_pct_normal=1.0)
    assert range_on(date(2026, 12, 16), rule) == (39_600, 40_400)


def test_default_settings_are_the_owners_values() -> None:
    settings = Settings(_env_file=None)
    assert settings.wall_half_width_pct_quiet == 0.10
    assert settings.wall_half_width_pct_normal == 0.20
    assert settings.wall_half_width_pct_high == 0.30
    assert settings.holidays == list(NYSE_HOLIDAYS)
    assert len(NYSE_HOLIDAYS) == 20


def test_settings_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_WALL_HALF_WIDTH_PCT_HIGH", "0.75")
    monkeypatch.setenv("ADL_HOLIDAYS", '["2026-12-16"]')
    settings = Settings(_env_file=None)
    assert settings.wall_half_width_pct_high == 0.75
    assert settings.holidays == [date(2026, 12, 16)]
    assert half_width_pct(date(2026, 12, 16), settings) == 0.10
    assert half_width_pct(date(2026, 12, 25), settings) == 0.75


@pytest.mark.parametrize("name", ["QUIET", "NORMAL", "HIGH"])
@pytest.mark.parametrize("value", ["0", "-1"])
def test_bad_setting_is_refused(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(f"ADL_WALL_HALF_WIDTH_PCT_{name}", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
