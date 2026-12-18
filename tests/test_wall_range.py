"""The wall range is the wall +/- the half-width setting, and a bad setting is refused."""

import pytest
from pydantic import ValidationError

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.wall_range import wall_range


def test_owners_example() -> None:
    assert wall_range(40_000, 1.25) == (39_500.0, 40_500.0)


def test_default_setting_is_the_owners_value() -> None:
    assert Settings(_env_file=None).wall_half_width_pct == 1.25


def test_setting_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_WALL_HALF_WIDTH_PCT", "2")
    assert Settings(_env_file=None).wall_half_width_pct == 2


@pytest.mark.parametrize("value", ["0", "-1"])
def test_bad_setting_is_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ADL_WALL_HALF_WIDTH_PCT", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
