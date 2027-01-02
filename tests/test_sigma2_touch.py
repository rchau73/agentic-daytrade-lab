"""The "sigma 2 touch" rule, pure (#463, PRD v3.52, `docs/product/decisions/2027-01-01-sigma-2-
touch-shadow.md`; tier 3 settings, shadow only, no orders).

The owner's case, 2027-01-01: a 5-minute low came close to -2 sigma near Put 2, price reverted,
and neither the live bot (negative gamma: no buys) nor "sigma defence" bought. Covered here: the
case, a low too far from -2 sigma, a wall range too far, the mirror (+2 sigma, a call range) in
both gamma regimes, and a missing sigma or range (the reason says so, never a zero).

The issue's example prints 0.87 and 1.62 widths; its prices (-2 sigma 47,298.4, range 47,451.5-
47,548.5, low 47,382.0) give 0.86 and 1.58, so the tests pin what the prices give.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.sigma import DaySigma
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.trading import playbook
from agentic_daytrade_lab.trading.playbook import Action, Decision, SelectedWall
from tests.test_bot import wall_row

T = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
SETTINGS = DefendedSettings()
SIGMA = DaySigma(open=48_000.0, iv=0.5, sd=350.8)
"""-2 sigma is 47,298.4 and +2 sigma 48,701.6."""
MINUS_2 = 47_298.4
PLUS_2 = 48_701.6
WIDTH = 97.0


def candle(low: float, high: float) -> Candle:
    return Candle(T - FIVE, FIVE, 47_500.0, high, low, 47_450.0, 500, 500, 10)


def decision(wall: SelectedWall | None, regime: str = NEGATIVE) -> Decision:
    """A decision at T whose used range is `wall` (the live action is the playbook's own)."""
    walls = replace(wall_row(T - timedelta(minutes=1)), regime=regime)
    c5 = Candle(T - FIVE, FIVE, 47_500.0, 47_520.0, 47_380.0, 47_450.0, 500, 500, 10)
    d = playbook.decide(c5, walls, [], T)
    return replace(d, snapshot=replace(d.snapshot, wall=wall))


def put_range(low: float) -> SelectedWall:
    return SelectedWall("put", 2, low + WIDTH / 2, low, low + WIDTH)


def call_range(low: float) -> SelectedWall:
    return SelectedWall("call", 2, low + WIDTH / 2, low, low + WIDTH)


def test_the_first_of_january_buys_in_shadow_in_negative_gamma() -> None:
    d = decision(put_range(47_451.5))
    assert d.action is not Action.LOOK_TO_BUY  # the live decision does not buy here
    out = dr.sigma2_touch(d, candle(47_382.0, 47_520.0), SIGMA, SETTINGS)
    assert (out.setup, out.side, out.time) == (dr.SIGMA2_TOUCH, "buy", T)
    assert "low 0.86 widths from \u22122\u03c3, range 1.58 widths" in out.reason
    assert "Put 2" in out.reason


def test_a_low_too_far_above_minus_2_sigma_stands_aside_with_the_distance() -> None:
    d = decision(put_range(47_451.5))
    out = dr.sigma2_touch(d, candle(MINUS_2 + 1.2 * WIDTH, 47_520.0), SIGMA, SETTINGS)
    assert out.side is None
    assert "low 1.20 widths from \u22122\u03c3" in out.reason


def test_a_low_below_minus_2_sigma_counts_as_a_touch() -> None:
    d = decision(put_range(47_451.5))
    out = dr.sigma2_touch(d, candle(MINUS_2 - 300.0, 47_520.0), SIGMA, SETTINGS)
    assert out.side == "buy"
    assert "low 0.00 widths from \u22122\u03c3" in out.reason


def test_a_wall_range_too_far_from_minus_2_sigma_stands_aside() -> None:
    d = decision(put_range(MINUS_2 + 2.5 * WIDTH))
    out = dr.sigma2_touch(d, candle(MINUS_2, 47_520.0), SIGMA, SETTINGS)
    assert out.side is None
    assert "range 2.50 widths" in out.reason


@pytest.mark.parametrize("regime", [NEGATIVE, POSITIVE])
def test_the_mirror_sells_at_a_call_range_in_either_gamma_regime(regime: str) -> None:
    d = decision(call_range(PLUS_2 + 0.8 * WIDTH), regime)
    out = dr.sigma2_touch(d, candle(47_400.0, PLUS_2 - 0.5 * WIDTH), SIGMA, SETTINGS)
    assert out.side == "sell"
    assert "high 0.50 widths from +2\u03c3, range 0.80 widths" in out.reason


def test_the_settings_move_the_limits() -> None:
    d = decision(put_range(47_451.5))
    tight = SETTINGS.model_copy(update={"sigma2_touch_widths": 0.5})
    assert dr.sigma2_touch(d, candle(47_382.0, 47_520.0), SIGMA, tight).side is None
    near = SETTINGS.model_copy(update={"sigma2_wall_widths": 1.0})
    assert dr.sigma2_touch(d, candle(47_382.0, 47_520.0), SIGMA, near).side is None


def test_no_sigma_or_no_range_stands_aside_and_says_why() -> None:
    d = decision(put_range(47_451.5))
    none = dr.sigma2_touch(d, candle(47_382.0, 47_520.0), None, SETTINGS)
    assert (none.side, none.reason) == (None, dr.NO_SIGMA)
    between = dr.sigma2_touch(decision(None), candle(47_382.0, 47_520.0), SIGMA, SETTINGS)
    assert (between.side, between.reason) == (None, dr.NO_RANGE)


def test_the_two_settings_default_to_the_decision_and_must_be_positive() -> None:
    assert (SETTINGS.sigma2_touch_widths, SETTINGS.sigma2_wall_widths) == (1.0, 2.0)
    with pytest.raises(ValueError):
        DefendedSettings(sigma2_touch_widths=0)
    with pytest.raises(ValueError):
        DefendedSettings(sigma2_wall_widths=-1)


def test_a_range_with_no_width_stands_aside_without_dividing_by_zero() -> None:
    flat = SelectedWall("put", 2, 47_451.5, 47_451.5, 47_451.5)
    out = dr.sigma2_touch(decision(flat), candle(47_382.0, 47_520.0), SIGMA, SETTINGS)
    assert out.side is None
    assert "no usable range" in out.reason
