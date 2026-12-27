"""PRD v3.42 (2026-12-27, `decisions/2026-12-27-wall-exit-ladder.md`): the exits after X1-X4
climb the next wall ranges, one slice a level: X5's range's near edge, its wall, its far edge
(X5), then the range after it. The owner, on trade 5994675: "X2 and X3 and X4 at the same
target … It should have set for the next walls. Top and bottom ranges."
"""

from dataclasses import replace

from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.exits import (
    DEFAULT_EXIT_SETTINGS,
    Market5m,
    Position,
    Slice,
    reached_x5,
    resting_exits,
    runner_phase,
)
from tests.test_exits import market

NEXT = (50_898.0, 51_102.0)  # the call range around the 51,000 wall (27/12)
AFTER = (51_397.0, 51_603.0)  # the 51,500 wall's


def long_trade(n: int, x5: tuple[float, float] | None = NEXT) -> Position:
    """A long of n slices of 1,000 USD at about 50,125, its X5 the next call range."""
    slices = tuple(
        Slice(f"adl-run-1-{i}", 50_120.0 + i, 1_000.0, 1_000.0, 49_843.0) for i in range(1, n + 1)
    )
    return Position("long", slices, x5=x5, beyond_x5=AFTER, entry_range=(49_900.0, 50_100.0))


def plan(p: Position, m: Market5m, settings: exits.ExitSettings = DEFAULT_EXIT_SETTINGS) -> list:
    return [(o.levels, o.price) for o in resting_exits(p, m, settings)]


def at(close: float, **levels: float) -> Market5m:
    """A 5-minute close with X4 at 50,299.5 (the swing high) and the averages below the price:
    on the trend side, pullbacks, no exits (#262)."""
    m = market(close, ema9=close - 30, sma20=close - 60, vwap=close - 90, **levels)
    return replace(m, swing_highs=(50_299.5,))


def test_5994675_x4_then_the_next_range_s_bottom_wall_top_then_the_runner() -> None:
    """5 slices: X4 50,299.5 -> 50,898 -> 51,000 (the wall) -> 51,102 (X5); the fifth slice is
    the runner (no exit until X5's range is taken). Before v3.42, exits 2-4 all rested at
    51,102."""
    p = long_trade(5)
    m = at(50_150.0)
    assert plan(p, m) == [
        (("X4",), 50_299.5),
        (("X5-edge",), 50_898.0),
        (("X5-wall",), 51_000.0),
        (("X5",), 51_102.0),
    ]
    old = replace(DEFAULT_EXIT_SETTINGS, wall_ladder=False)
    assert plan(p, m, old)[1:] == [(("X5",), 51_102.0)] * 3


def test_more_exits_than_the_next_range_go_on_to_the_range_after_it() -> None:
    """No X4: four exits take the next range's three levels, then the range after it."""
    p = long_trade(5)
    m = replace(at(50_150.0), swing_highs=())
    assert [lv for lv, _ in plan(p, m)] == [("X5-edge",), ("X5-wall",), ("X5",), ("X6-edge",)]


def test_a_level_the_close_has_passed_is_skipped() -> None:
    """The 5-minute close at 50,950, inside the next range: its bottom is behind, so the exits
    take the wall and the top."""
    p = long_trade(3)
    m = replace(at(50_950.0), swing_highs=())
    assert [lv for lv, _ in plan(p, m)] == [("X5-wall",), ("X5",), ("X6-edge",)]


def test_a_short_mirrors_it() -> None:
    """A short: the next put range's top, its wall, its bottom."""
    slices = tuple(Slice(f"adl-run-1-{i}", 50_000.0, 1_000.0, 1_000.0, 50_300.0) for i in (1, 2, 3))
    p = Position("short", slices, x5=(49_401.0, 49_599.0), beyond_x5=(48_902.0, 49_098.0))
    m = market(49_950.0, ema9=49_990.0, sma20=50_020.0, vwap=50_050.0)
    assert plan(p, m) == [
        (("X5-edge",), 49_599.0),
        (("X5-wall",), 49_500.0),
        (("X5",), 49_401.0),
    ]


def test_an_exit_in_the_next_range_starts_the_runner_s_phase() -> None:
    """X5's range reached by its near edge: the runner's phase may start, no re-entry follows."""
    assert reached_x5(frozenset({"X5-edge"})) and reached_x5(frozenset({"X5"}))
    assert not reached_x5(frozenset({"X1", "X4"}))
    p = long_trade(5)
    one = replace(p, slices=(p.slices[0], *(replace(s, size=0.0) for s in p.slices[1:])))
    assert runner_phase(replace(one, used=frozenset({"X4", "X5-edge", "X5-wall"})))
    assert not runner_phase(replace(one, used=frozenset({"X4"})))
