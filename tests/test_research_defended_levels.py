"""Study A's level detector on hand-made bars: a level defended twice gives one signal with the
entry above the rejection bar and the stop under the tests; one test, a weak bar or a break give
none; the aggressor filter; and no look-ahead (cutting the bars never changes past signals)."""

from dataclasses import replace

import pytest

from agentic_daytrade_lab.research import defended_levels as dl
from agentic_daytrade_lab.research.harness import LONG, SHORT, ExitPlan, Harness, context
from tests.research_bars import Row, bars, flat, random_walk

LEVEL = 45_000.0  # a round number (every 500 USD)
TEST: Row = (45_060.0, 45_075.0, 45_001.0, 45_070.0, 10.0)  # wick to 45,001, back up, heavy
P = dl.Params(near_bp=5.0, wick=0.5, volume=2.0, window_min=120, away_bp=10.0, buffer_bp=2.0)


def two_tests(between: list[Row] | None = None, second: Row = TEST) -> list[Row]:
    rows = flat(45_100.0, 80)  # the day opens at 45,100: no % level near 45,000
    rows += [TEST]
    rows += between if between is not None else flat(45_100.0, 30)
    rows += [second]
    rows += flat(45_090.0, 20)
    return rows


def signals(rows: list[Row], params: dl.Params = P) -> list[dl.Signal]:
    b = bars(rows)
    return dl.detect(b, context(b), params)


def test_a_level_defended_twice_gives_a_buy_stop_above_the_rejection_bar() -> None:
    sigs = signals(two_tests())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.bar == 111  # the second test's own bar: decided at its close
    assert s.side == LONG
    assert s.entry == pytest.approx(45_075.5)  # one tick above the rejection bar's high
    assert s.stop == pytest.approx(45_001.0 - 9.0)  # the tests' low - 2 bp
    assert s.tag == "round 500"


def test_one_test_is_not_a_defence() -> None:
    rows = [*flat(45100.0, 80), TEST, *flat(45100.0, 50)]
    assert signals(rows) == []


def test_the_same_touch_is_not_a_second_test() -> None:
    # the price stays at the level between the two bars: one touch, not a re-test
    assert signals(two_tests(between=flat(45_020.0, 30))) == []


def test_a_break_between_the_tests_forgets_them() -> None:
    between = flat(45_100.0, 10) + flat(44_900.0, 5) + flat(45_100.0, 15)
    assert signals(two_tests(between=between)) == []


def test_a_weak_bar_is_not_a_test() -> None:
    light = (*TEST[:4], 1.0)  # no volume
    assert signals(two_tests(second=light)) == []
    no_wick: Row = (45_005.0, 45_075.0, 45_001.0, 45_070.0, 10.0)  # opened at the level
    assert signals(two_tests(second=no_wick)) == []


def test_tests_too_far_apart_do_not_count() -> None:
    rows = two_tests(between=flat(45_100.0, 300))  # 150 minutes > 120
    assert signals(rows) == []
    assert len(signals(rows, dl.Params(window_min=240))) == 1


def test_resistance_mirrors() -> None:
    top: Row = (44_940.0, 44_999.0, 44_925.0, 44_930.0, 10.0)  # a wick up to 44,999, back down
    rows = [*flat(44900.0, 80), top, *flat(44900.0, 30), top, *flat(44910.0, 20)]
    sigs = signals(rows)
    assert len(sigs) == 1
    assert sigs[0].side == SHORT
    assert sigs[0].entry == pytest.approx(44_924.5)
    assert sigs[0].stop == pytest.approx(44_999.0 + 9.0)


def test_absorption_needs_heavy_aggressive_selling_into_the_support() -> None:
    rows = two_tests()
    sellers = [0.5 * r[4] for r in rows]  # half the volume bought
    b = bars(rows, buy=sellers)
    assert dl.detect(b, context(b), P) != []
    assert dl.detect(b, context(b), replace(P, absorption=0.6)) == []
    heavy_sell = [0.2 * r[4] for r in rows]  # 80 % of the volume sold into the level
    b2 = bars(rows, buy=heavy_sell)
    assert len(dl.detect(b2, context(b2), replace(P, absorption=0.6))) == 1


def test_the_minimum_stop_widens_a_short_stop_only() -> None:
    s = signals(two_tests())[0]
    wide = dl.widen([s], 40.0)[0]
    assert wide.stop == pytest.approx(s.entry - s.entry * 40 / 1e4)  # type: ignore[operator]
    assert dl.widen([s], 1.0)[0].stop == s.stop


def test_no_look_ahead_cutting_the_future_never_changes_past_signals() -> None:
    rows = random_walk(3000, seed=11)
    loose = dl.Params(near_bp=8.0, wick=0.3, volume=1.2, window_min=240, away_bp=5.0)
    full = signals(rows, loose)
    assert len(full) >= 5  # the check needs signals to bite
    for cut in (full[1].bar + 1, full[len(full) // 2].bar + 1, full[-1].bar + 1):
        part = signals(rows[:cut], loose)
        assert part == [s for s in full if s.bar < cut]


def test_the_harness_trades_a_defended_level() -> None:
    rows = [*two_tests(), (45090.0, 45200.0, 45090.0, 45190.0, 1.0), *flat(45190.0, 5)]
    b = bars(rows)
    ctx = context(b)
    sigs = dl.detect(b, ctx, P)
    trades = Harness(ctx).run(sigs, ExitPlan(time_stop_bars=None, max_hold_bars=3))
    assert len(trades) == 1
    assert trades[0].entry_bar > sigs[0].bar
