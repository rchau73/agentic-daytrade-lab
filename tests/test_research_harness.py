"""The replay harness (E2) on hand-made bars: fills, stops on gaps, the worse order inside a bar,
no fill on the signal's own bar, fees, break-even, time stop, partial and runner, metrics."""

from datetime import UTC, datetime

import numpy as np
import pytest

from agentic_daytrade_lab.research.harness import (
    FIXED_2R,
    LONG,
    SHORT,
    Costs,
    ExitPlan,
    Harness,
    Signal,
    Trade,
    context,
    fractal_swings,
    session,
    summarize,
)
from agentic_daytrade_lab.research.store import aggregate
from tests.research_bars import bars, flat, random_walk

FREE = Costs(fee=0.0, tick=0.0)
TICK = Costs(fee=0.0, tick=0.5)
NO_MGMT = ExitPlan(time_stop_bars=None, breakeven_r=None, target_r=None, trail="none")


def harness(rows: list[tuple[float, float, float, float, float]], costs: Costs = FREE) -> Harness:
    return Harness(context(bars(rows)), costs)


def test_buy_stop_fills_at_its_price_plus_a_tick_and_never_on_the_signal_bar() -> None:
    rows = flat(100.0, 3)
    rows[1] = (100.0, 106.0, 99.0, 100.0, 1.0)  # the signal bar itself trades through 105
    rows += [(100.0, 105.5, 100.0, 105.0, 1.0), *flat(105.0, 3)]
    h = harness(rows, TICK)
    trade, _ = h.simulate(Signal(bar=1, side=LONG, entry=105.0, stop=95.0, expires=5), FIXED_2R)
    assert trade is not None
    assert trade.entry_bar == 3  # bar 2 is flat at 100: no fill; bar 3 reaches 105
    assert trade.fill == pytest.approx(105.5)
    assert trade.risk == pytest.approx(10.0)  # planned entry - stop, not the fill


def test_a_gap_through_the_entry_fills_at_the_open() -> None:
    rows = [*flat(100.0, 2), (108.0, 109.0, 107.0, 108.0, 1.0), *flat(108.0, 2)]
    trade, _ = harness(rows, TICK).simulate(Signal(1, LONG, 105.0, 95.0, 5), NO_MGMT)
    assert trade is not None and trade.fill == pytest.approx(108.5)


def test_a_stop_filled_on_a_gap_is_filled_at_the_open_not_the_stop() -> None:
    rows = [*flat(100.0, 2), (105.0, 106.0, 104.0, 106.0, 1.0)]
    rows += [(90.0, 91.0, 89.0, 90.0, 1.0), *flat(90.0, 2)]  # opens 5 under the stop
    trade, _ = harness(rows, TICK).simulate(Signal(1, LONG, 105.0, 95.0, 5), NO_MGMT)
    assert trade is not None
    assert trade.reason == "stop"
    assert trade.exits[-1][1] == pytest.approx(89.5)  # the open minus a tick
    assert trade.r == pytest.approx((89.5 - 105.5) / 10.0)


def test_short_stop_and_gap_mirror() -> None:
    rows = [*flat(100.0, 2), (95.0, 96.0, 94.0, 95.0, 1.0), (103.0, 104.0, 102.0, 103.0, 1.0)]
    rows += flat(103.0, 2)
    trade, _ = harness(rows, FREE).simulate(Signal(1, SHORT, 95.0, 100.0, 5), NO_MGMT)
    assert trade is not None and trade.reason == "stop"
    assert trade.exits[-1][1] == pytest.approx(103.0)
    assert trade.r == pytest.approx(-8.0 / 5.0)


def test_a_bar_that_reaches_the_stop_and_the_target_counts_as_stopped() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0)]
    rows += [(105.0, 130.0, 90.0, 105.0, 1.0), *flat(105.0, 2)]
    trade, _ = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), FIXED_2R)
    assert trade is not None and trade.reason == "stop" and trade.r == pytest.approx(-1.0)


def test_target_and_fees() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0)]
    rows += [(105.0, 126.0, 104.0, 125.0, 1.0), *flat(125.0, 2)]
    plain, _ = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), FIXED_2R)
    assert plain is not None and plain.reason == "target" and plain.r == pytest.approx(2.0)
    costs = Costs(fee=0.0005, tick=0.5)
    paid, _ = harness(rows, costs).simulate(Signal(1, LONG, 105.0, 95.0, 5), FIXED_2R)
    assert paid is not None
    fees = 0.0005 * (105.5 + 125.0)
    assert paid.r == pytest.approx((125.0 - 105.5 - fees) / 10.0)
    assert paid.r_gross == pytest.approx((125.0 - 105.5) / 10.0)
    maker, _ = harness(rows, Costs(fee=0.0005, tick=0.5, target_fee=0.0)).simulate(
        Signal(1, LONG, 105.0, 95.0, 5), FIXED_2R
    )
    assert maker is not None and maker.r == pytest.approx((125.0 - 105.5 - 0.0005 * 105.5) / 10)


def test_the_entry_is_cancelled_when_the_stop_trades_first_or_time_runs_out() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.0, 94.0, 96.0, 1.0), *flat(110.0, 3)]
    trade, last = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), NO_MGMT)
    assert trade is None and last == 2
    rows = flat(100.0, 10)
    trade, last = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 3), NO_MGMT)
    assert trade is None and last == 4


def test_market_entry_with_a_stop_distance() -> None:
    rows = [*flat(100.0, 2), (101.0, 101.0, 101.0, 101.0, 1.0), *flat(101.0, 3)]
    rows[4] = (101.0, 101.0, 95.0, 96.0, 1.0)
    sig = Signal(1, LONG, None, 0.0, 1, stop_distance=5.0)
    trade, _ = harness(rows).simulate(sig, NO_MGMT)
    assert trade is not None and trade.fill == 101.0 and trade.stop == 96.0
    assert trade.r == pytest.approx(-1.0)


def test_time_stop_fails_fast_when_the_trade_does_not_go_half_r() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0)]
    rows += [(105.0, 107.0, 104.0, 106.0, 1.0)] * 5 + flat(106.0, 5)
    plan = ExitPlan(time_stop_bars=4, time_stop_r=0.5, breakeven_r=None, target_r=None)
    trade, _ = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), plan)
    assert trade is not None and trade.reason == "time"
    assert trade.exit_bar == trade.entry_bar + 3
    assert trade.r == pytest.approx(0.1)  # out at the close, 106


def test_break_even_after_one_r() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0)]
    rows += [(105.0, 116.0, 105.0, 115.0, 1.0)]  # +1.1R
    rows += [(115.0, 115.0, 100.0, 101.0, 1.0), *flat(101.0, 2)]
    plan = ExitPlan(time_stop_bars=None, breakeven_r=1.0, target_r=None, trail="none")
    trade, _ = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), plan)
    assert trade is not None and trade.reason == "stop" and trade.r == pytest.approx(0.0)


def test_half_at_the_target_then_the_runner_keeps_break_even() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0)]
    rows += [(105.0, 126.0, 105.0, 125.0, 1.0)]  # +2R: half out at 125
    rows += [(125.0, 140.0, 124.0, 139.0, 1.0)]  # runner up
    rows += [(139.0, 139.0, 100.0, 101.0, 1.0), *flat(101.0, 2)]  # back to break-even
    plan = ExitPlan(time_stop_bars=None, breakeven_r=1.0, target_r=2.0, trail="none")
    trade, _ = harness(rows).simulate(Signal(1, LONG, 105.0, 95.0, 5), plan)
    assert trade is not None
    assert [(e[2], e[3]) for e in trade.exits] == [(0.5, "target"), (0.5, "stop")]
    assert trade.r == pytest.approx(1.0)
    assert trade.mfe_r == pytest.approx(3.5)


def test_impulse_trail_lifts_the_runner_stop_after_a_breakout() -> None:
    # 5-minute bars = 10 x 30 s; quiet history so the ATR and volume median exist
    rows = []
    for k in range(30 * 10):
        p = 100.0 + (k % 2) * 0.5
        rows.append((p, p + 0.5, p - 0.5, p, 1.0))
    n0 = len(rows)
    rows += [(100.0, 100.5, 100.0, 100.5, 1.0)] * 10  # the entry bar inside this 5 minutes
    # an impulsive 5 minutes: opens 101, closes 120, heavy volume
    rows += [(101.0 + 2 * i, 103.0 + 2 * i, 101.0 + 2 * i, 103.0 + 2 * i, 5.0) for i in range(10)]
    rows += [(120.0, 121.0, 119.0, 120.0, 1.0)] * 10
    rows += [(120.0, 120.0, 99.0, 99.0, 1.0), *flat(99.0, 5)]
    plan = ExitPlan(
        time_stop_bars=None, breakeven_r=None, target_r=1.0, target_fraction=0.5, trail="impulse"
    )
    h = harness(rows)
    trade, _ = h.simulate(Signal(n0, LONG, 100.5, 95.5, 5), plan)
    assert trade is not None
    # half at 105.5 (+1R), the rest stopped at the impulsive candle's open (101), not at 95.5
    assert trade.exits[0][3] == "target"
    assert trade.exits[-1][1] == pytest.approx(101.0)


def test_run_takes_one_trade_at_a_time() -> None:
    rows = [*flat(100.0, 2), (105.0, 105.0, 105.0, 105.0, 1.0), *flat(105.0, 10)]
    h = harness(rows)
    sigs = [Signal(1, LONG, 105.0, 95.0, 5), Signal(3, LONG, 105.0, 95.0, 5)]
    plan = ExitPlan(time_stop_bars=None, breakeven_r=None, target_r=None, max_hold_bars=4)
    trades = h.run(sigs, plan)
    assert len(trades) == 1


def test_swings_and_5_minute_bars_are_known_only_once_closed() -> None:
    rows = random_walk(600, seed=3)
    b = bars(rows)
    five, last = aggregate(b, b.interval * 10)
    assert len(five) == 60
    assert list(last[:2]) == [9, 19]
    assert five.h[0] == pytest.approx(max(r[1] for r in rows[:10]))
    ctx = context(b)
    highs, lows = fractal_swings(five.h, five.low, 5)
    assert highs and lows
    for pivot, price in highs:
        if pivot + 5 < len(five):
            known = ctx.known[pivot + 5]
            assert known == (pivot + 6) * 10 - 1  # the 5th 5-minute bar after the pivot closed
            assert (known, price) in ctx.swing_highs
    # a partial 5-minute bucket at the end is not a bar
    five2, _ = aggregate(b.slice(0, 595), b.interval * 10)
    assert len(five2) == 59


def _trade(r: float, mfe: float = 1.0) -> Trade:
    sig = Signal(0, LONG, 100.0, 90.0)
    return Trade(
        sig, 1, 2, datetime(2026, 1, 1, tzinfo=UTC), 100.0, 90.0, 10.0, r, r, r * 10, mfe, 0.5, "x"
    )


def test_summary_metrics() -> None:
    s = summarize([_trade(2.0, 3.0), _trade(-1.0), _trade(-1.0), _trade(1.0, 2.0)])
    assert s is not None
    assert s.n == 4 and s.win_rate == 0.5
    assert s.expectancy_r == pytest.approx(0.25)
    assert s.profit_factor == pytest.approx(3.0 / 2.0)
    assert s.max_drawdown_r == pytest.approx(2.0)
    assert s.total_r == pytest.approx(1.0)
    assert s.reach[1] == pytest.approx(0.5) and s.reach[2] == pytest.approx(0.25)
    assert summarize([]) is None


def test_sessions() -> None:
    assert session(datetime(2026, 1, 1, 7, 59, tzinfo=UTC)).startswith("Asia")
    assert session(datetime(2026, 1, 1, 8, tzinfo=UTC)).startswith("Europe")
    assert session(datetime(2026, 1, 1, 14, tzinfo=UTC)).startswith("US")


def test_dvol_is_the_last_hourly_candle_closed() -> None:
    b = bars(flat(100.0, 10))
    t0 = int(b.t[0])
    ctx = context(
        b, np.array([t0 - 7200, t0 - 3600, t0], dtype=np.int64), np.array([40.0, 50.0, 90.0])
    )
    assert ctx.dvol_at(t0) == 50.0  # the candle that starts at t0 closes at t0 + 1 h
    assert ctx.dvol_at(t0 + 3600) == 90.0
