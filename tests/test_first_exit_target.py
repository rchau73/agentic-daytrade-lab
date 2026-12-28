"""The first exit's target, research options (the owner, 2026-12-28): off by default, so the bot's
decisions are today's; EDGE (the entry range's far edge), BAND (the nearest VWAP sigma band) and
their front-run versions move the first exit nearer when it pays the fees.

Trade 5994751 (27/12): a sell, average 48,639.4, stop 48,776.5, entry range 48,354.5-48,645.5;
the exits rested at 48,144 / 48,000 / 47,856 (the next put range's edge, wall and far edge),
the price reached 48,414.5 and no exit filled.
"""

from dataclasses import replace

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import indicator_set, vwap_sd
from agentic_daytrade_lab.trading.exits import (
    DEFAULT_EXIT_SETTINGS,
    EDGE,
    ExitSettings,
    Market5m,
    Position,
    Slice,
    band_name,
    break_even_stop,
    first_exit_alternative,
    market_5m,
    on_touch,
    resting_exits,
)
from tests.test_exits import FIVE, T0, market

AVG, STOP = 48_639.4, 48_776.5
ENTRY_RANGE = (48_354.5, 48_645.5)
NEXT_PUT = (47_856.0, 48_144.0)
TODAY = [(("X5-edge",), 48_144.0), (("X5-wall",), 48_000.0), (("X5",), 47_856.0)]


def sell_5994751(n: int = 3) -> Position:
    slices = tuple(Slice(f"adl-run-1-{i}", AVG, 1_000.0, 1_000.0, STOP) for i in range(1, n + 1))
    return Position("short", slices, x5=NEXT_PUT, entry_range=ENTRY_RANGE)


def close_5994751(atr: float = 260.0) -> Market5m:
    """The close at 48,600 with EMA 9, SMA 20 and VWAP above it (the trend side of a short:
    pullbacks, no exits, #262), no swing low: no X1-X4, the ladder goes to the next range."""
    m = market(48_600.0, ema9=48_650.0, sma20=48_680.0, vwap=48_700.0, atr=atr)
    return replace(m, vwap_sd=100.0)  # bands: 48,600 (-1), 48,500 (-2), 48,400 (-3)


def plan(p: Position, m: Market5m, s: ExitSettings = DEFAULT_EXIT_SETTINGS) -> list:
    return [(o.levels, o.price) for o in resting_exits(p, m, s)]


def variant(target: str, front: float = 0.0, scope: str = "far") -> ExitSettings:
    return replace(
        DEFAULT_EXIT_SETTINGS,
        first_exit_target=target,  # type: ignore[arg-type]  # a test's parameter: the Literal's
        first_exit_front_atr=front,
        first_exit_scope=scope,  # type: ignore[arg-type]  # same
    )


# --- the defaults are today's ---------------------------------------------------------------------


def test_the_options_are_off_by_default() -> None:
    s = ExitSettings()
    assert (s.first_exit_target, s.first_exit_scope, s.first_exit_front_atr) == ("ladder", "far", 0)


def test_the_defaults_plan_5994751_as_the_bot_did() -> None:
    assert plan(sell_5994751(), close_5994751()) == TODAY


@pytest.mark.parametrize("front", [0.0, 0.25])
@pytest.mark.parametrize("scope", ["far", "all"])
def test_the_ladder_ignores_the_scope_and_the_front_run(front: float, scope: str) -> None:
    """With target "ladder" the other two options change nothing, in every scenario here."""
    cases = [
        (sell_5994751(), close_5994751()),
        (sell_5994751(1), close_5994751()),
        (long_trade(), market(40_050.0, ema9=40_300.0)),
        (long_trade(), market(40_050.0, ema9=40_300.0, sma20=40_320.0, vwap=40_500.0)),
    ]
    for p, m in cases:
        assert plan(p, m, variant("ladder", front, scope)) == plan(p, m)


def test_market_5m_reads_the_session_vwap_sigma() -> None:
    candles = [
        Candle(T0 + i * FIVE, FIVE, 100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 1.0 + i % 3, 1.0, 5)
        for i in range(30)
    ]
    m = market_5m(indicator_set(candles), candles[-1].end)
    assert m.vwap_sd == pytest.approx(vwap_sd(candles)[-1])


# --- 5994751 ----------------------------------------------------------------------------------


def test_edge_moves_the_first_exit_to_the_range_bottom() -> None:
    assert plan(sell_5994751(), close_5994751(), variant("edge")) == [
        ((EDGE,), 48_354.5),
        *TODAY[1:],
    ]


def test_edge_front_run_aims_a_quarter_atr_earlier_and_fills_at_48_414_5() -> None:
    p, m = sell_5994751(), close_5994751(atr=260.0)  # 0.25 x 260 = 65 above the bottom
    s = variant("edge", 0.25)
    assert plan(p, m, s)[0] == ((EDGE,), 48_419.5)
    assert not on_touch(p, m, 48_414.5, T0, DEFAULT_EXIT_SETTINGS).steps  # today: no fill
    d = on_touch(p, m, 48_414.5, T0, s)
    assert [(st.levels, st.price) for st in d.steps] == [((EDGE,), 48_419.5)]
    be = break_even_stop(d.position, s)
    assert be < AVG
    assert all(x.stop == be for x in d.position.open_slices)  # the stops at break-even
    assert plan(d.position, m, s) == [(("X5-edge",), 48_144.0), (("X5-wall",), 48_000.0)]


def test_band_takes_the_nearest_band_beyond_the_close() -> None:
    """-1 sigma is the close itself (not beyond it): -2 sigma, 48,500."""
    p, m = sell_5994751(), close_5994751()
    assert plan(p, m, variant("band"))[0] == ((band_name(-2),), 48_500.0)
    assert plan(p, m, variant("band", 0.25))[0] == ((band_name(-2),), 48_565.0)


def test_one_slice_alone_moves_too() -> None:
    """One slice targets X4, else X5 (the far side): the alternative applies."""
    assert plan(sell_5994751(1), close_5994751()) == [(("X5",), 47_856.0)]
    assert plan(sell_5994751(1), close_5994751(), variant("edge")) == [((EDGE,), 48_354.5)]


def test_after_the_first_exit_the_plan_is_the_ladder_s() -> None:
    p = replace(sell_5994751(), steps_taken=1, used=frozenset({EDGE}))
    assert plan(p, close_5994751(), variant("band")) == TODAY


# --- the guards: fees, sides, nearer, scope ---------------------------------------------------


def long_trade(n: int = 3) -> Position:
    slices = tuple(Slice(f"adl-run-1-{i}", 40_000.0, 1_000.0, 1_000.0, 39_800.0) for i in
                   range(1, n + 1))  # fmt: skip
    return Position("long", slices, x5=(43_450.0, 44_550.0), entry_range=(39_900.0, 40_100.0))


def test_the_far_scope_leaves_a_first_exit_at_x1_alone_the_all_scope_does_not() -> None:
    p, m = long_trade(), market(40_050.0, ema9=40_300.0)
    assert plan(p, m)[0] == (("X1",), 40_300.0)
    assert plan(p, m, variant("edge"))[0] == (("X1",), 40_300.0)
    assert plan(p, m, variant("edge", scope="all"))[0] == ((EDGE,), 40_100.0)


def test_an_alternative_farther_than_the_ladder_is_not_taken() -> None:
    p = long_trade()
    m = replace(market(40_050.0, ema9=40_300.0, vwap=40_000.0), vwap_sd=400.0)  # +1 sd 40,400
    assert plan(p, m, variant("band", scope="all"))[0] == (("X1",), 40_300.0)


def test_an_alternative_that_does_not_pay_the_fees_is_not_taken() -> None:
    """A long at 40,000 pays its slice's fees (taker in, maker out, + 0.05 %) from 40,040.04."""
    p = replace(long_trade(), entry_range=(39_960.0, 40_030.0))
    m = market(39_990.0)
    assert first_exit_alternative(p, m, p.slices[0], variant("edge")) is None
    assert plan(p, m, variant("edge")) == plan(p, m)


def test_a_front_run_that_does_not_pay_falls_back_to_the_level() -> None:
    p = replace(long_trade(), entry_range=(39_960.0, 40_060.0))
    m = market(39_990.0, atr=100.0)  # 40,060 - 25 = 40,035: under 40,040.04
    alt = first_exit_alternative(p, m, p.slices[0], variant("edge", 0.25))
    assert alt is not None and alt.price == 40_060.0


def test_an_edge_the_close_has_passed_is_no_target() -> None:
    p = long_trade()
    m = market(40_150.0)  # beyond the range top already
    assert first_exit_alternative(p, m, p.slices[0], variant("edge", scope="all")) is None


def test_no_sigma_no_band() -> None:
    p = long_trade()
    m = market(40_050.0, vwap=40_000.0)  # vwap_sd None (a market built by hand)
    assert first_exit_alternative(p, m, p.slices[0], variant("band")) is None
