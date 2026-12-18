"""The 5-minute decision (#21, PRD E4 §2): one test per Gherkin scenario, then the edge cases."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE
from agentic_daytrade_lab.data.indicators import by_timeframe
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.trading import journal
from agentic_daytrade_lab.trading.playbook import (
    BETWEEN,
    BOTH_RANGES,
    BUY_NEUTRAL,
    NO_WALLS,
    OUTSIDE,
    SELL_NEUTRAL,
    SELL_POSITIVE,
    Action,
    TimeframeLevels,
    decide,
    higher_timeframe_levels,
    journal_line,
)

START = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
NOW = START + timedelta(minutes=5)  # the candle's close
FIVE = timedelta(minutes=5)


def candle(close: float, start: datetime = START, volume: float = 10.0) -> Candle:
    return Candle(
        start=start,
        interval=FIVE,
        open=close,
        high=close + 50,
        low=close - 50,
        close=close,
        buy_volume=volume / 2,
        sell_volume=volume / 2,
        trades=20,
    )


def walls(regime: str | None = POSITIVE) -> WallRow:
    """Put range 39,500-40,500 (the PRD's example), call range 43,450-44,550."""
    return WallRow(
        time=NOW - timedelta(minutes=1),
        asset="BTC",
        spot=41_000.0,
        expiry=datetime(2026, 12, 19, 8, 0, tzinfo=UTC),
        call_wall=44_000.0,
        put_wall=40_000.0,
        call_low=43_450.0,
        call_high=44_550.0,
        put_low=39_500.0,
        put_high=40_500.0,
        flip=41_500.0,
        regime=regime,
        score=1.0,
        call_walls=[
            RankedWall(1, 44_000.0, 43_450.0, 44_550.0, gex=90_000_000.0, oi=900.0),
            RankedWall(2, 45_000.0, 44_437.5, 45_562.5, gex=40_000_000.0, oi=400.0),
        ],
        put_walls=[
            RankedWall(1, 40_000.0, 39_500.0, 40_500.0, gex=80_000_000.0, oi=800.0),
            RankedWall(2, 38_000.0, 37_525.0, 38_475.0, gex=30_000_000.0, oi=300.0),
            RankedWall(3, 36_000.0, 35_550.0, 36_450.0, gex=25_000_000.0, oi=250.0),
        ],
    )


# --- The issue's scenarios -------------------------------------------------------------------


def test_buy_in_positive_gamma() -> None:
    decision = decide(candle(40_100), walls(POSITIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_BUY
    assert decision.action == "look to buy"
    assert decision.reason == "close inside the put range, positive gamma"


def test_no_buys_in_negative_gamma() -> None:
    decision = decide(candle(40_100), walls(NEGATIVE), [], NOW)
    assert decision.action == Action.NOTHING
    assert decision.reason == "negative gamma: no buys at the put range"


def test_sell_at_the_call_range_in_negative_gamma() -> None:
    decision = decide(candle(44_000), walls(NEGATIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_SELL
    assert decision.reason == "close inside the call range, negative gamma"


def test_higher_timeframes_are_recorded_not_used() -> None:
    swing_high_in_call_range = TimeframeLevels("1h", 44_200.0, 41_000.0, 43_000.0, 1234.5)
    without = decide(candle(44_000), walls(POSITIVE), [], NOW)
    with_level = decide(candle(44_000), walls(POSITIVE), [swing_high_in_call_range], NOW)
    assert (with_level.action, with_level.reason) == (without.action, without.reason)

    line = json.loads(journal_line(with_level))
    [hour] = line["snapshot"]["higher_timeframes"]
    assert hour["timeframe"] == "1h"
    assert hour["swing_high"] == 44_200.0
    assert hour["volume"] == 1234.5
    recorded = {(lv["timeframe"], lv["name"]): lv for lv in line["snapshot"]["levels"]}
    assert recorded["1h", "swing_high"]["distance"] == pytest.approx(44_000 - 44_200)


# --- The rest of the rule table --------------------------------------------------------------


def test_sell_at_the_call_range_in_positive_gamma() -> None:
    decision = decide(candle(44_000), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.LOOK_TO_SELL, SELL_POSITIVE)


@pytest.mark.parametrize(
    ("close", "action", "reason"),
    [(40_100, Action.LOOK_TO_BUY, BUY_NEUTRAL), (44_000, Action.LOOK_TO_SELL, SELL_NEUTRAL)],
    ids=["put", "call"],
)
def test_neutral_gamma_follows_the_positive_rules(
    close: float, action: Action, reason: str
) -> None:
    decision = decide(candle(close), walls(NEUTRAL), [], NOW)
    assert (decision.action, decision.reason) == (action, reason)


def test_an_unknown_regime_is_nothing_and_named() -> None:
    decision = decide(candle(40_100), walls("SIDEWAYS"), [], NOW)
    assert decision.action == Action.NOTHING
    assert "SIDEWAYS" in decision.reason


# --- Edges --------------------------------------------------------------------------------------


@pytest.mark.parametrize("close", [39_500.0, 40_500.0], ids=["low edge", "high edge"])
def test_a_close_exactly_on_a_put_range_edge_is_inside(close: float) -> None:
    assert decide(candle(close), walls(POSITIVE), [], NOW).action == Action.LOOK_TO_BUY


@pytest.mark.parametrize("close", [43_450.0, 44_550.0], ids=["low edge", "high edge"])
def test_a_close_exactly_on_a_call_range_edge_is_inside(close: float) -> None:
    assert decide(candle(close), walls(POSITIVE), [], NOW).action == Action.LOOK_TO_SELL


@pytest.mark.parametrize("close", [39_499.99, 40_500.01], ids=["below", "above"])
def test_a_close_just_outside_the_put_range_is_not_a_buy(close: float) -> None:
    assert decide(candle(close), walls(POSITIVE), [], NOW).action == Action.NOTHING


def test_between_the_ranges_is_nothing() -> None:
    decision = decide(candle(42_000), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, BETWEEN)


@pytest.mark.parametrize("close", [38_000.0, 46_000.0], ids=["below put", "above call"])
def test_outside_every_range_is_nothing(close: float) -> None:
    decision = decide(candle(close), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, OUTSIDE)


def test_overlapping_ranges_are_nothing() -> None:
    overlapping = replace(walls(POSITIVE), call_low=40_300.0, call_high=41_300.0)
    decision = decide(candle(40_400), overlapping, [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, BOTH_RANGES)


def test_no_walls_yet_is_nothing() -> None:
    decision = decide(candle(40_100), None, [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, NO_WALLS)
    assert decision.asset is None


def test_a_walls_row_without_a_chain_is_nothing() -> None:
    empty = WallRow(
        time=NOW,
        asset="BTC",
        spot=None,
        expiry=None,
        call_wall=None,
        put_wall=None,
        call_low=None,
        call_high=None,
        put_low=None,
        put_high=None,
        flip=None,
        regime=None,
        score=None,
        reason="no 0DTE chain",
    )
    decision = decide(candle(40_100), empty, [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, NO_WALLS)
    assert decision.asset == "BTC"


def test_ranks_2_and_3_are_recorded_not_used() -> None:
    # 38,000 is inside the 2nd put wall's range but not the main one's: no buy.
    decision = decide(candle(38_000), walls(POSITIVE), [], NOW)
    assert decision.action == Action.NOTHING
    assert [w.rank for w in decision.snapshot.put_walls] == [1, 2, 3]


# --- Guards: nothing acts on a candle still forming -----------------------------------------


def test_a_candle_still_forming_is_refused() -> None:
    with pytest.raises(ValueError, match="not closed"):
        decide(candle(40_100), walls(), [], NOW - timedelta(seconds=1))


def test_walls_from_after_now_are_refused() -> None:
    late = replace(walls(), time=NOW + timedelta(minutes=1))
    with pytest.raises(ValueError, match="after now"):
        decide(candle(40_100), late, [], NOW)


def test_only_5_minute_candles() -> None:
    thirty = Candle(START, timedelta(seconds=30), 1, 1, 1, 1, 1, 1, 1)
    with pytest.raises(ValueError, match="5-minute"):
        decide(thirty, walls(), [], START + timedelta(seconds=30))


# --- The journal line ---------------------------------------------------------------------------


def test_the_journal_line_shape() -> None:
    level = TimeframeLevels("15m", 40_600.0, 39_800.0, 40_200.0, 55.0)
    line = journal_line(decide(candle(40_100, volume=42.0), walls(POSITIVE), [level], NOW))
    assert "\n" not in line
    record = json.loads(line)
    assert list(record) == ["time", "asset", "decision", "reason", "snapshot"]
    assert record["time"] == "2026-12-18T14:05:00+00:00"
    assert record["asset"] == "BTC"
    assert record["decision"] == "look to buy"
    snap = record["snapshot"]
    assert snap["close"] == 40_100
    assert snap["volume"] == 42.0
    assert snap["regime"] == POSITIVE
    assert snap["put_range"] == [39_500.0, 40_500.0]
    assert snap["call_range"] == [43_450.0, 44_550.0]
    assert snap["walls_time"] == "2026-12-18T14:04:00+00:00"
    assert snap["put_walls"][1] == {
        "rank": 2,
        "strike": 38_000.0,
        "low": 37_525.0,
        "high": 38_475.0,
        "gex": 30_000_000.0,
        "oi": 300.0,
    }
    assert {(lv["name"], lv["distance"]) for lv in snap["levels"]} == {
        ("swing_high", -500.0),
        ("swing_low", 300.0),
        ("sma20", -100.0),
    }


def test_nothing_is_journaled_too(tmp_path: Path) -> None:
    path = tmp_path / "journal" / "decisions.jsonl"
    journal.append(path, decide(candle(40_100), None, [], NOW))
    journal.append(path, decide(candle(40_100, start=NOW), walls(), [], NOW + FIVE))
    lines = [json.loads(raw) for raw in path.read_text().splitlines()]
    assert [line["decision"] for line in lines] == ["nothing", "look to buy"]
    assert lines[0]["reason"] == NO_WALLS
    assert lines[0]["snapshot"]["put_range"] is None


# --- Higher-timeframe levels from the indicators ---------------------------------------------


def series(count: int, start: datetime) -> list[Candle]:
    """5-minute candles rising then falling, so the hour has a swing high."""
    closes = [40_000 + 100 * min(i, count - i) for i in range(count)]
    return [candle(c, start + i * FIVE, volume=float(i + 1)) for i, c in enumerate(closes)]


def test_higher_timeframe_levels_use_only_what_is_closed_by_now() -> None:
    day = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    candles = series(12 * 8, day)  # 8 hours
    sets = by_timeframe(candles)
    now = day + timedelta(hours=8)
    fifteen, hour = higher_timeframe_levels(sets, now)
    assert (fifteen.timeframe, hour.timeframe) == ("15m", "1h")
    assert hour.volume == sets[timedelta(hours=1)].candles[-1].volume
    assert hour.swing_high is not None
    assert fifteen.sma20 is not None

    early = day + timedelta(minutes=30)
    fifteen_early, hour_early = higher_timeframe_levels(sets, early)
    assert hour_early == TimeframeLevels("1h", None, None, None, None)
    assert fifteen_early.volume == sets[timedelta(minutes=15)].candles[1].volume
    assert fifteen_early.swing_high is None  # no swing confirmed in the first 30 minutes


def test_higher_timeframe_levels_with_no_sets() -> None:
    assert higher_timeframe_levels({}, NOW) == [
        TimeframeLevels("15m", None, None, None, None),
        TimeframeLevels("1h", None, None, None, None),
    ]
