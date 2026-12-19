"""Every ranked wall is traded (#164, PRD v3.21 E4 §1, decision 2026-12-19-trade-all-three-walls).

One test per Gherkin scenario of the issue, named after it, with its numbers; then the rules
around them: the put mirror, between the ranges, X5 beyond the trade's range.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from agentic_daytrade_lab import guard
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.exits import on_close_30s, x5_range
from agentic_daytrade_lab.trading.playbook import (
    BETWEEN,
    Action,
    Rule,
    SelectedWall,
    decide,
)
from tests.test_exits import c30, position

FIVE = timedelta(minutes=5)
START = datetime(2026, 12, 19, 1, 50, tzinfo=UTC)
NOW = START + FIVE  # 01:55 UTC, the candle's close; the walls row is of 01:56 at the latest


def rank(n: int, strike: float, low: float, high: float) -> RankedWall:
    return RankedWall(n, strike, low, high)


# The walls row of 2026-12-19 01:56 UTC (a Saturday: half-width 0.10 %), as the issue and the
# decision give it: Call 1 47,500, Call 2 47,000 (GEX 324M, 71 % of Call 1), Call 3 48,000.
# The put walls are made up around them, below the price.
CALLS = [
    rank(1, 47_500.0, 47_452.5, 47_547.5),
    rank(2, 47_000.0, 46_953.0, 47_047.0),
    rank(3, 48_000.0, 47_952.0, 48_048.0),
]
PUTS = [
    rank(1, 46_000.0, 45_954.0, 46_046.0),
    rank(2, 46_500.0, 46_453.5, 46_546.5),
    rank(3, 45_000.0, 44_955.0, 45_045.0),
]


def row_of_01_56(regime: str = POSITIVE) -> WallRow:
    return WallRow(
        time=NOW,
        asset="BTC",
        spot=47_020.5,
        expiry=datetime(2026, 12, 19, 8, tzinfo=UTC),
        call_wall=47_500.0,
        put_wall=46_000.0,
        call_low=47_452.5,
        call_high=47_547.5,
        put_low=45_954.0,
        put_high=46_046.0,
        flip=46_700.0,
        regime=regime,
        score=1.0,
        call_walls=list(CALLS),
        put_walls=list(PUTS),
        day_type="weekend",
        half_width_pct=0.1,
    )


def candle(close: float, *, high: float | None = None, low: float | None = None) -> Candle:
    """A closed 5-minute candle; its high and low are 10 from the close unless given."""
    return Candle(
        START,
        FIVE,
        close,
        close + 10 if high is None else high,
        close - 10 if low is None else low,
        close,
        1.0,
        1.0,
        10,
    )


# --- the issue's scenarios ---------------------------------------------------------------------


def test_a_close_inside_call_2_is_traded() -> None:
    """Given the walls row of 2026-12-19 01:56 UTC (Call 1 47,500, Call 2 47,000 with range
    46,953-47,047) and a 5-minute close at 47,020.5, then the decision uses Call 2's range and
    names it."""
    decision = decide(candle(47_020.5), row_of_01_56(), [], NOW)
    assert decision.action is Action.LOOK_TO_SELL
    assert decision.rule is Rule.CLOSE_INSIDE
    assert decision.reason == "close inside Call 2 (47,000), positive gamma"
    assert decision.snapshot.wall == SelectedWall("call", 2, 47_000.0, 46_953.0, 47_047.0)
    assert decision.snapshot.call_range == (46_953.0, 47_047.0)
    # every other rule works on that range: the build's range, its edge and its stop
    build = entries.start_build(decision, trade=1, swings=[])
    assert (build.range_low, build.range_high) == (46_953.0, 47_047.0)
    assert build.edge == 47_047.0 + 47.0  # one half-width beyond the range's top


def test_overlapping_ranges_the_nearer_wall_wins() -> None:
    """Given two call ranges that overlap and a close inside both, then the range of the wall
    nearer the close is used."""
    overlapping = [rank(1, 47_100.0, 47_000.0, 47_200.0), rank(2, 47_000.0, 46_900.0, 47_100.0)]
    walls = replace(row_of_01_56(), call_walls=overlapping)
    near_2 = decide(candle(47_040.0), walls, [], NOW)  # 40 from Call 2, 60 from Call 1
    assert near_2.reason == "close inside Call 2 (47,000), positive gamma"
    assert near_2.snapshot.call_range == (46_900.0, 47_100.0)
    near_1 = decide(candle(47_060.0), walls, [], NOW)  # 40 from Call 1, 60 from Call 2
    assert near_1.reason == "close inside Call 1 (47,100), positive gamma"
    assert near_1.snapshot.call_range == (47_000.0, 47_200.0)
    tie = decide(candle(47_050.0), walls, [], NOW)  # 50 from both: the stronger rank
    assert tie.reason.startswith("close inside Call 1 (47,100)")


def test_the_guard_is_busy_near_call_3() -> None:
    """Given the price within one range width of Call 3 (47,952-48,048, half-width 48: busy from
    47,904 to 48,096), then the guard reports busy."""
    busy, _ = guard.wall_reasons(47_920.0, row_of_01_56())
    assert busy == [
        "price 47,920.0 within one range width of the call range 47,952.0-48,048.0 (Call 3)"
    ]
    busy, _ = guard.wall_reasons(48_000.0, row_of_01_56())
    assert busy == ["price 48,000.0 inside the call range 47,952.0-48,048.0 (Call 3)"]
    busy, quiet = guard.wall_reasons(47_750.0, row_of_01_56())  # 155 past Call 1, 154 to Call 3
    assert busy == []
    assert "154 from the call range's guard band (Call 3, the nearest)" in quiet


# --- the rules around them ---------------------------------------------------------------------


def test_the_put_mirror() -> None:
    """A close inside Put 2 is a buy at Put 2; a low into Put 2 closing above it is a rejection
    there; in negative gamma neither buys."""
    inside = decide(candle(46_500.0), row_of_01_56(), [], NOW)
    assert (inside.action, inside.reason) == (
        Action.LOOK_TO_BUY,
        "close inside Put 2 (46,500), positive gamma",
    )
    assert entries.start_build(inside, 1, swings=[]).range_low == 46_453.5
    rejected = decide(candle(46_600.0, low=46_530.0), row_of_01_56(), [], NOW)
    assert (rejected.action, rejected.rule) == (Action.LOOK_TO_BUY, Rule.REJECTION)
    assert rejected.reason == "rejected at Put 2 (46,500), positive gamma"
    assert rejected.snapshot.put_range == (46_453.5, 46_546.5)
    negative = decide(candle(46_500.0), row_of_01_56(NEGATIVE), [], NOW)
    assert (negative.action, negative.reason) == (
        Action.NOTHING,
        "negative gamma: no buys at Put 2 (46,500)",
    )


def test_a_rejection_at_call_2_from_below() -> None:
    """The high reached Call 2's range (46,953) and the close stayed below it: a sell there."""
    decision = decide(candle(46_900.0, high=46_960.0), row_of_01_56(), [], NOW)
    assert (decision.action, decision.rule) == (Action.LOOK_TO_SELL, Rule.REJECTION)
    assert decision.reason == "rejected at Call 2 (47,000), positive gamma"


def test_between_the_ranges_no_new_trade() -> None:
    """Between Call 2 (47,047) and Call 1 (47,452.5), touching neither: nothing, no trade."""
    decision = decide(candle(47_250.0), row_of_01_56(), [], NOW)
    assert (decision.action, decision.reason, decision.rule) == (Action.NOTHING, BETWEEN, None)
    assert decision.snapshot.wall is None
    # between Put 2 (46,546.5) and Call 2 (46,953) too
    assert decide(candle(46_750.0), row_of_01_56(), [], NOW).reason == BETWEEN


def test_x5_is_the_next_ranked_wall_beyond_the_trade_s_range() -> None:
    """A long decided at Call 2's range (a continuation buy there): its X5 is the next call range
    above it, Call 1, never its own range, even while the price is still in it."""
    calls = sorted((w.low, w.high) for w in CALLS)
    own = (46_953.0, 47_047.0)
    assert x5_range(calls, "long", 47_000.0) == own  # without the trade's range: its own
    assert x5_range(calls, "long", 47_000.0, own) == (47_452.5, 47_547.5)  # Call 1
    assert x5_range(calls, "long", 47_500.0, own) == (47_452.5, 47_547.5)
    assert x5_range(calls, "long", 47_600.0, own) == (47_952.0, 48_048.0)  # Call 3
    # the short's mirror: decided at Put 2, X5 is Put 1 below it, then Put 3
    puts = sorted((w.low, w.high) for w in PUTS)
    put_2 = (46_453.5, 46_546.5)
    assert x5_range(puts, "short", 46_500.0, put_2) == (45_954.0, 46_046.0)
    assert x5_range(puts, "short", 45_900.0, put_2) == (44_955.0, 45_045.0)


def test_x5_at_the_trade_s_own_range_is_not_taken() -> None:
    """The 30-second sell signal inside the trade's own range (Call 2) is not X5; inside Call 1
    it is, and the runner then targets Call 3."""
    calls = sorted((w.low, w.high) for w in CALLS)
    own = (46_953.0, 47_047.0)
    p = position(price=46_990.0, stop=46_900.0)
    signal_in_own = [
        c30(0, 47_000.0),
        c30(1, 47_020.0, low=47_010.0),
        c30(2, 47_015.0, low=47_005.0),
    ]
    assert on_close_30s(p, signal_in_own, calls, trade_range=own).steps == ()
    signal_at_1 = [c30(0, 47_480.0), c30(1, 47_500.0, low=47_490.0), c30(2, 47_495.0, low=47_485.0)]
    d = on_close_30s(p, signal_at_1, calls, trade_range=own)
    [step] = d.steps
    assert step.step == 4
    assert d.position.runner_target == (47_952.0, 48_048.0)
