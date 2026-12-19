"""The 5-minute decision (#21, PRD E4 §2): one test per Gherkin scenario, then the edge cases.

Since #164 every ranked wall (ranks 1-3 a side) is traded, and the reasons name the wall."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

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
    BUY_REJECTED_NEUTRAL,
    BUY_REJECTED_POSITIVE,
    NO_BUYS_NEGATIVE_REJECTED,
    NO_WALLS,
    OUTSIDE,
    OVERLAPPING,
    REJECTED_AT_BOTH,
    SELL_NEUTRAL,
    SELL_POSITIVE,
    SELL_REJECTED_NEGATIVE,
    SELL_REJECTED_NEUTRAL,
    SELL_REJECTED_POSITIVE,
    Action,
    Rule,
    TimeframeLevels,
    decide,
    higher_timeframe_levels,
    journal_line,
)

START = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
NOW = START + timedelta(minutes=5)  # the candle's close
FIVE = timedelta(minutes=5)
P1, C1 = "Put 1 (40,000)", "Call 1 (44,000)"  # the main walls of `walls()`, as reasons name them


def candle(
    close: float,
    start: datetime = START,
    volume: float = 10.0,
    *,
    high: float | None = None,
    low: float | None = None,
) -> Candle:
    """A closed 5-minute candle; its high and low are 50 from the close unless given."""
    return Candle(
        start=start,
        interval=FIVE,
        open=close,
        high=close + 50 if high is None else high,
        low=close - 50 if low is None else low,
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
    assert decision.reason == "close inside Put 1 (40,000), positive gamma"


def test_no_buys_in_negative_gamma() -> None:
    decision = decide(candle(40_100), walls(NEGATIVE), [], NOW)
    assert decision.action == Action.NOTHING
    assert decision.reason == "negative gamma: no buys at Put 1 (40,000)"


def test_sell_at_the_call_range_in_negative_gamma() -> None:
    decision = decide(candle(44_000), walls(NEGATIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_SELL
    assert decision.reason == "close inside Call 1 (44,000), negative gamma"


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
    assert (decision.action, decision.reason) == (
        Action.LOOK_TO_SELL,
        SELL_POSITIVE.format(wall=C1),
    )


@pytest.mark.parametrize(
    ("close", "action", "reason"),
    [
        (40_100, Action.LOOK_TO_BUY, BUY_NEUTRAL.format(wall=P1)),
        (44_000, Action.LOOK_TO_SELL, SELL_NEUTRAL.format(wall=C1)),
    ],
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
    # Above, the low stays above the range: no touch, so no rejection either. Below, the high
    # reached the range but the close went through it: that is no rejection.
    bar = candle(close, low=close) if close > 40_500 else candle(close)
    assert decide(bar, walls(POSITIVE), [], NOW).action == Action.NOTHING


def test_between_the_ranges_is_nothing() -> None:
    decision = decide(candle(42_000), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, BETWEEN)


@pytest.mark.parametrize("close", [35_000.0, 46_000.0], ids=["below put 3", "above call 2"])
def test_outside_every_range_is_nothing(close: float) -> None:
    decision = decide(candle(close), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, OUTSIDE)


def overlapping_call(row: WallRow) -> WallRow:
    """The main call range moved down to 40,300-41,300 (wall 40,800): it overlaps Put 1's."""
    call = RankedWall(1, 40_800.0, 40_300.0, 41_300.0)
    return replace(
        row, call_wall=40_800.0, call_low=40_300.0, call_high=41_300.0, call_walls=[call]
    )


def test_overlapping_ranges_are_nothing() -> None:
    overlapping = overlapping_call(walls(POSITIVE))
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


def test_ranks_2_and_3_are_traded_too() -> None:
    # 38,000 is inside the 2nd put wall's range, not the main one's: a buy at Put 2 (#164).
    decision = decide(candle(38_000), walls(POSITIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_BUY
    assert decision.reason == "close inside Put 2 (38,000), positive gamma"
    assert decision.snapshot.put_range == (37_525.0, 38_475.0)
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
    assert list(record) == ["time", "asset", "decision", "reason", "rule", "snapshot"]
    assert record["rule"] == "close inside"
    assert record["time"] == "2026-12-18T14:05:00+00:00"
    assert record["asset"] == "BTC"
    assert record["decision"] == "look to buy"
    snap = record["snapshot"]
    assert snap["close"] == 40_100
    assert snap["volume"] == 42.0
    assert snap["regime"] == POSITIVE
    assert snap["put_range"] == [39_500.0, 40_500.0]
    assert snap["call_range"] == [43_450.0, 44_550.0]
    assert snap["wall"] == {
        "side": "put",
        "rank": 1,
        "strike": 40_000.0,
        "low": 39_500.0,
        "high": 40_500.0,
    }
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
    assert lines[0]["snapshot"]["wall"] is None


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


# --- A rejection at a wall range (#122) --------------------------------------------------------
# The candle reached the range and closed outside it, on its own side. One test per Gherkin
# scenario of the issue, named after it, with its numbers; then the mirror and the edges.


def call_range_of_2026_12_18(regime: str = POSITIVE) -> WallRow:
    """The main call range of 2026-12-18 14:49 UTC (walls 45,500), as the issue gives it."""
    return replace(
        walls(regime),
        time=datetime(2026, 12, 18, 14, 49, tzinfo=UTC),
        call_wall=45_500.0,
        call_low=45_272.5,
        call_high=45_727.5,
        put_wall=43_500.0,
        put_low=43_282.5,
        put_high=43_717.5,
        call_walls=[RankedWall(1, 45_500.0, 45_272.5, 45_727.5)],
        put_walls=[RankedWall(1, 43_500.0, 43_282.5, 43_717.5)],
    )


def test_the_rejection_of_2026_12_18() -> None:
    """Given the call range 45,272.5-45,727.5 in positive gamma and the 5-minute candle
    14:45-14:50 UTC with high 45,496.5 and close 45,136.5, the decision is look to sell,
    reason "rejected at Call 1 (45,500)"."""
    start = datetime(2026, 12, 18, 14, 45, tzinfo=UTC)
    bar = Candle(start, FIVE, 45_030.5, 45_496.5, 44_831.5, 45_136.5, 5.0, 5.0, 10)
    decision = decide(bar, call_range_of_2026_12_18(POSITIVE), [], start + FIVE)
    assert decision.action == Action.LOOK_TO_SELL
    assert decision.reason == SELL_REJECTED_POSITIVE.format(wall="Call 1 (45,500)")
    assert decision.reason.startswith("rejected at Call 1 (45,500)")
    assert decision.rule == Rule.REJECTION
    assert decision.time == datetime(2026, 12, 18, 14, 50, tzinfo=UTC)


def test_a_rejection_at_the_put_range_in_negative_gamma() -> None:
    """Negative gamma, a 5-minute low inside the put range and the close above it: nothing."""
    bar = candle(40_600, low=40_200)  # put range 39,500-40,500
    decision = decide(bar, walls(NEGATIVE), [], NOW)
    assert decision.action == Action.NOTHING
    assert decision.reason == NO_BUYS_NEGATIVE_REJECTED.format(wall=P1)
    assert decision.rule is None


def test_a_close_inside_still_counts() -> None:
    """A close inside the call range: look to sell, reason "close inside Call 1 (44,000)"."""
    decision = decide(candle(44_000), walls(POSITIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_SELL
    assert decision.reason.startswith("close inside Call 1 (44,000)")
    assert decision.rule == Rule.CLOSE_INSIDE


def test_no_touch_no_signal() -> None:
    """A high below the call range's bottom (43,450): nothing."""
    decision = decide(candle(43_300, high=43_449.5), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, BETWEEN)
    assert decision.rule is None


# --- the rejection's mirror and edges ---------------------------------------------------------


@pytest.mark.parametrize(
    ("regime", "action", "reason"),
    [
        (POSITIVE, Action.LOOK_TO_BUY, BUY_REJECTED_POSITIVE),
        (NEUTRAL, Action.LOOK_TO_BUY, BUY_REJECTED_NEUTRAL),
        (NEGATIVE, Action.NOTHING, NO_BUYS_NEGATIVE_REJECTED),
    ],
    ids=["positive", "neutral", "negative"],
)
def test_a_rejection_at_the_put_range_mirrors_the_call_range(
    regime: str, action: Action, reason: str
) -> None:
    decision = decide(candle(40_600, low=40_450), walls(regime), [], NOW)
    assert (decision.action, decision.reason) == (action, reason.format(wall=P1))


@pytest.mark.parametrize(
    ("regime", "reason"),
    [
        (POSITIVE, SELL_REJECTED_POSITIVE),
        (NEUTRAL, SELL_REJECTED_NEUTRAL),
        (NEGATIVE, SELL_REJECTED_NEGATIVE),  # sells keep the normal rules in negative gamma
    ],
    ids=["positive", "neutral", "negative"],
)
def test_a_rejection_at_the_call_range_in_every_regime(regime: str, reason: str) -> None:
    decision = decide(candle(43_300, high=43_600), walls(regime), [], NOW)
    assert (decision.action, decision.reason) == (Action.LOOK_TO_SELL, reason.format(wall=C1))


def test_a_high_exactly_on_the_call_range_bottom_is_a_touch() -> None:
    decision = decide(candle(43_300, high=43_450), walls(POSITIVE), [], NOW)
    assert decision.reason == SELL_REJECTED_POSITIVE.format(wall=C1)


def test_a_low_exactly_on_the_put_range_top_is_a_touch() -> None:
    decision = decide(candle(40_600, low=40_500), walls(POSITIVE), [], NOW)
    assert decision.reason == BUY_REJECTED_POSITIVE.format(wall=P1)


def test_a_close_through_the_range_is_no_rejection() -> None:
    """The low reached Call 2's range and the close went above it: outside, not rejected."""
    decision = decide(candle(45_700, low=45_000), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, OUTSIDE)


def test_a_close_through_call_1_into_call_2_is_a_sell_at_call_2() -> None:
    """Through Call 1's range (43,450-44,550) and inside Call 2's (44,437.5-45,562.5) (#164)."""
    decision = decide(candle(44_700, low=44_000), walls(POSITIVE), [], NOW)
    assert decision.action == Action.LOOK_TO_SELL
    assert decision.reason == "close inside Call 2 (45,000), positive gamma"


def test_a_close_inside_keeps_its_old_reason_after_a_wick_out() -> None:
    """A close inside wins: the candle wicked above the call range but closed in it."""
    decision = decide(candle(43_500, high=44_900), walls(POSITIVE), [], NOW)
    assert (decision.reason, decision.rule) == (SELL_POSITIVE.format(wall=C1), Rule.CLOSE_INSIDE)


def test_overlapping_ranges_are_still_nothing_on_a_rejection() -> None:
    overlapping = overlapping_call(walls(POSITIVE))
    at_put = decide(candle(41_400, low=40_400), overlapping, [], NOW)  # low into the put range
    assert (at_put.action, at_put.reason) == (Action.NOTHING, OVERLAPPING.format(wall=P1))
    at_call = decide(candle(39_400, high=40_350), overlapping, [], NOW)  # high into the call one
    call = "Call 1 (40,800)"
    assert (at_call.action, at_call.reason) == (Action.NOTHING, OVERLAPPING.format(wall=call))


def test_a_rejection_at_both_ranges_is_nothing() -> None:
    decision = decide(candle(42_000, low=40_400, high=43_500), walls(POSITIVE), [], NOW)
    assert (decision.action, decision.reason) == (Action.NOTHING, REJECTED_AT_BOTH)


def test_the_journal_records_which_rule_fired() -> None:
    rejected = json.loads(journal_line(decide(candle(43_300, high=43_600), walls(), [], NOW)))
    assert rejected["decision"] == "look to sell"
    assert rejected["reason"] == "rejected at Call 1 (44,000), positive gamma"
    assert rejected["rule"] == "rejection"
    inside = json.loads(journal_line(decide(candle(44_000), walls(), [], NOW)))
    assert (inside["reason"], inside["rule"]) == (SELL_POSITIVE.format(wall=C1), "close inside")
    nothing = json.loads(journal_line(decide(candle(42_000, high=42_100), walls(), [], NOW)))
    assert (nothing["decision"], nothing["rule"]) == ("nothing", None)


# --- The replay of 2026-12-18 (#122) ----------------------------------------------------------

REPLAY = Path(__file__).parent / "fixtures" / "replay_2026-12-18_call_rejection.json"


# The monitor's API names the regimes as the chart does; the walls store as the playbook does.
API_REGIMES = {"positive": POSITIVE, "negative": NEGATIVE, "neutral": NEUTRAL}


def _utc(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _replay_walls(row: dict[str, object], asset: str) -> WallRow:
    """A walls row as the monitor's `/api/walls` sends it, as the bot's stores read it."""
    put = cast(list[dict[str, float]], row["put"])
    call = cast(list[dict[str, float]], row["call"])

    def ranked(side: list[dict[str, float]]) -> list[RankedWall]:
        return [
            RankedWall(int(w["rank"]), w["wall"], w["low"], w["high"], w["gex"], w["oi"])
            for w in side
        ]

    return WallRow(
        time=_utc(str(row["computed_at"])),
        asset=asset,
        spot=None,
        expiry=_utc(str(row["expiry"])),
        call_wall=call[0]["wall"],
        put_wall=put[0]["wall"],
        call_low=call[0]["low"],
        call_high=call[0]["high"],
        put_low=put[0]["low"],
        put_high=put[0]["high"],
        flip=cast(float, row["flip"]),
        regime=API_REGIMES[str(row["regime"])],
        score=None,
        call_walls=ranked(call),
        put_walls=ranked(put),
    )


def test_the_replay_of_2026_12_18_decides_to_sell_at_14_50() -> None:
    """`decide()` over the recorded 5-minute candles and walls of 2026-12-18 (read from the
    monitor's API into the fixture): at 14:50 UTC, look to sell, rejected at the call range.
    Before #122 the same candle decided nothing (its close was outside the range)."""
    data = json.loads(REPLAY.read_text())
    rows = [_replay_walls(row, data["asset"]) for row in data["walls"]]
    decisions = {}
    for raw in data["candles_5m"]:
        bar = Candle(
            _utc(raw["start"]),
            FIVE,
            raw["open"],
            raw["high"],
            raw["low"],
            raw["close"],
            raw["buy_volume"],
            raw["sell_volume"],
            0,
        )
        known = [r for r in rows if r.time <= bar.end]
        if known:  # the walls recorded in the fixture: 14:40-14:49 UTC
            decisions[bar.end.strftime("%H:%M")] = decide(bar, known[-1], [], bar.end)

    at_1450 = decisions["14:50"]
    assert at_1450.snapshot.call_range == (45_272.5, 45_727.5)
    assert (at_1450.snapshot.high, at_1450.snapshot.close) == (45_496.5, 45_136.5)
    assert at_1450.snapshot.regime == POSITIVE
    assert at_1450.action == Action.LOOK_TO_SELL
    assert at_1450.reason == SELL_REJECTED_POSITIVE.format(wall="Call 1 (45,500)")
    assert at_1450.rule == Rule.REJECTION
    assert decisions["14:45"].action == Action.NOTHING  # the high 45,044.5 did not reach it
    assert decisions["14:55"].action == Action.NOTHING  # the fall to 44,730: no new signal
