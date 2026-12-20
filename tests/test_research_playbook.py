"""The E5 playbook studies (#189, #190, #193, #194) on hand-made bars: maker fills need a
trade-through, the fee model, the exit merge rules A / B / C (A as the bot's own `targets`),
the proxy walls, the % ranges' shapes and controls, and no look-ahead in the replay."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.research.harness import (
    LONG,
    SHORT,
    Costs,
    ExitPlan,
    Harness,
    Signal,
    context,
)
from agentic_daytrade_lab.research.playbook import (
    DAY,
    X1,
    X2,
    X3,
    X4,
    Config,
    Days,
    ExitRule,
    Playbook,
    exit_plan,
    levels_5m,
    make_days,
    open_pct,
    proxy_walls,
    same_weekday_sigma,
)
from agentic_daytrade_lab.trading.exits import Market5m, Position, Slice, targets
from tests.research_bars import bars, flat, random_walk

NO_MGMT = ExitPlan(time_stop_bars=None, breakeven_r=None, target_r=None, trail="none")
TARGET = ExitPlan(
    time_stop_bars=None, breakeven_r=None, target_r=1.0, target_fraction=1.0, trail="none"
)
FREE = Costs(fee=0.0, tick=0.5)


def harness(rows: list[tuple[float, float, float, float, float]], costs: Costs) -> Harness:
    return Harness(context(bars(rows)), costs)


# --------------------------------------------------------------------------- #189 maker fills


def test_a_limit_touched_but_not_traded_through_does_not_fill() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.5, 99.0, 100.0, 1.0), *flat(100.0, 4)]  # low = 99.0
    sig = Signal(bar=1, side=LONG, entry=99.0, stop=95.0, expires=5, order="limit")
    trade, _ = harness(rows, FREE).simulate(sig, NO_MGMT)
    assert trade is None


def test_a_limit_traded_through_by_a_tick_fills_at_its_own_price_as_a_maker() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.0, 98.5, 99.0, 1.0), *flat(99.0, 4)]
    sig = Signal(bar=1, side=LONG, entry=99.0, stop=95.0, expires=5, order="limit")
    trade, _ = harness(rows, FREE).simulate(sig, NO_MGMT)
    assert trade is not None
    assert trade.fill == 99.0 and trade.entry_maker
    assert trade.entry_bar == 2


def test_the_queue_penalty_needs_a_deeper_trade_through() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.0, 98.5, 99.0, 1.0), *flat(99.0, 4)]
    sig = Signal(bar=1, side=LONG, entry=99.0, stop=95.0, expires=5, order="limit")
    deep = Costs(fee=0.0, tick=0.5, queue_bp=100.0)  # 0.5 + 0.99 USD past 99
    assert harness(rows, deep).simulate(sig, NO_MGMT)[0] is None


def test_a_sell_limit_mirrors_it() -> None:
    rows = [*flat(100.0, 2), (100.0, 101.0, 100.0, 100.0, 1.0), (100.0, 101.5, 100.0, 101.0, 1.0)]
    rows += flat(101.0, 3)
    sig = Signal(bar=1, side=SHORT, entry=101.0, stop=105.0, expires=5, order="limit")
    trade, _ = harness(rows, FREE).simulate(sig, NO_MGMT)
    assert trade is not None and trade.entry_bar == 3 and trade.fill == 101.0


def test_a_limit_through_the_market_is_a_taker_at_the_next_open() -> None:
    rows = [*flat(100.0, 2), *flat(100.0, 4)]
    sig = Signal(bar=1, side=LONG, entry=101.0, stop=97.0, expires=5, order="limit")
    trade, _ = harness(rows, FREE).simulate(sig, NO_MGMT)
    assert trade is not None and not trade.entry_maker
    assert trade.fill == pytest.approx(100.5)  # the open plus a tick


def test_the_fee_model_uses_the_configured_maker_and_taker_rates() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.0, 98.5, 99.0, 1.0)]
    rows += [(99.0, 104.0, 99.0, 104.0, 1.0), *flat(104.0, 3)]  # target 1R = 103 traded through
    sig = Signal(bar=1, side=LONG, entry=99.0, stop=95.0, expires=5, order="limit")
    costs = Costs(fee=0.001, tick=0.5, maker_fee=0.0002, maker_targets=True)
    trade, _ = harness(rows, costs).simulate(sig, TARGET)
    assert trade is not None and trade.reason == "target"
    fees = 0.0002 * 99.0 + 0.0002 * 103.0
    assert trade.r == pytest.approx((103.0 - 99.0 - fees) / 4.0)
    taker_target = Costs(fee=0.001, tick=0.5, maker_fee=0.0002)  # the entry is still a maker
    t2, _ = harness(rows, taker_target).simulate(sig, TARGET)
    assert t2 is not None
    assert t2.r == pytest.approx((103.0 - 99.0 - 0.0002 * 99.0 - 0.001 * 103.0) / 4.0)


def test_a_maker_target_touched_but_not_traded_through_does_not_fill() -> None:
    rows = [*flat(100.0, 2), (100.0, 100.0, 98.5, 99.0, 1.0)]
    rows += [(99.0, 103.0, 99.0, 102.0, 1.0), *flat(102.0, 3)]  # touches 103, no further
    sig = Signal(bar=1, side=LONG, entry=99.0, stop=95.0, expires=5, order="limit")
    trade, _ = harness(rows, Costs(fee=0.0, tick=0.5, maker_targets=True)).simulate(sig, TARGET)
    assert trade is not None and trade.reason != "target"


# --------------------------------------------------------------------------- #193 merge rules


ATR = 100.0
ENTRY = 45_000.0
LEVELS = {X1: 45_100.0, X2: 45_120.0, X3: 44_900.0, X4: 45_400.0}
"""EMA 9 and SMA 20 within 0.25 ATR (20 USD apart), VWAP behind the entry, the swing 300 away."""


def test_a_merges_ema9_and_sma20_into_one_step_and_moves_step_2_to_x4() -> None:
    plan = exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset(), 0, ExitRule(merge_k=0.25))
    assert plan == [(1, (X1, X2), 45_100.0), (2, (X4,), 45_400.0)]


def test_a_matches_the_bots_own_targets() -> None:
    position = Position("long", (Slice("adl-1-1-1", ENTRY, 100.0, 100.0, 44_800.0),))
    market = Market5m(
        time=datetime(2026, 12, 20, tzinfo=UTC),
        close=ENTRY,
        ema9=LEVELS[X1],
        sma20=LEVELS[X2],
        vwap=LEVELS[X3],
        rsi=50.0,
        atr=ATR,
        swing_highs=(LEVELS[X4],),
    )
    bot = [(t.levels, t.price) for t in targets(position, market)]
    ours = [(g, p) for _, g, p in exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset(), 0, ExitRule())]
    assert ours == bot


def test_b_keeps_every_level_its_own_step() -> None:
    plan = exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset(), 0, ExitRule(merge_k=0.0))
    assert plan == [(1, (X1,), 45_100.0), (2, (X2,), 45_120.0), (3, (X4,), 45_400.0)]


def test_c_rests_step_2_at_the_merged_level_when_the_next_one_is_far() -> None:
    far = exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset(), 0, ExitRule(0.25, split_m=2.0))
    assert far == [(1, (X1, X2), 45_100.0), (2, (X1, X2), 45_100.0), (3, (X4,), 45_400.0)]
    near = exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset(), 0, ExitRule(0.25, split_m=4.0))
    assert near == [(1, (X1, X2), 45_100.0), (2, (X4,), 45_400.0)]


def test_used_levels_and_taken_steps_move_the_ladder_on() -> None:
    plan = exit_plan(LONG, ENTRY, LEVELS, ATR, frozenset({X1, X2}), 1, ExitRule())
    assert plan == [(2, (X4,), 45_400.0)]


def test_a_short_mirrors_the_ladder() -> None:
    levels = {X1: 44_900.0, X2: 44_880.0, X3: 45_100.0, X4: 44_600.0}
    plan = exit_plan(SHORT, ENTRY, levels, ATR, frozenset(), 0, ExitRule())
    assert plan == [(1, (X1, X2), 44_900.0), (2, (X4,), 44_600.0)]


# --------------------------------------------------------------------------- walls and days


def test_proxy_walls_are_round_strikes_beyond_the_offset() -> None:
    calls, puts = proxy_walls(44_164.0, 1000.0, 0.5, 3)
    assert calls == [45_000.0, 46_000.0, 47_000.0]
    assert puts == [43_000.0, 42_000.0, 41_000.0]


def test_the_realised_sigma_uses_only_earlier_same_weekdays() -> None:
    realised = {100 - 7 * w: float(w) for w in range(1, 5)} | {100: 999.0}
    assert same_weekday_sigma(realised, 100) == pytest.approx(2.5)
    assert same_weekday_sigma({93: 1.0}, 100) is None


def test_open_pct_controls_are_seeded_and_0_10_to_0_25_points_away() -> None:
    assert open_pct(-2.0, 20_000, None) == -2.0
    a = open_pct(-2.0, 20_000, 7)
    assert a == open_pct(-2.0, 20_000, 7)
    assert 0.10 <= abs(a + 2.0) <= 0.25


def _days(t0: int, open_price: float) -> Days:
    d = t0 // DAY
    return Days({d: open_price}, {d: open_price * 0.02}, {}, {d: "normal"})


def test_open_pct_range_shapes() -> None:
    b = bars(flat(100.0, 30))
    ctx = context(b)
    pb = Playbook(b, ctx, _days(int(b.t[0]), 100.0))
    d = int(b.t[0]) // DAY
    # w = 0.1 % of the level (98): the -2 % level's range, both sides or one
    for shape, want in (
        ("sym", (97.902, 98.098)),
        ("inner", (98.0, 98.098)),
        ("outer", (97.902, 98.0)),
    ):
        cands = pb.candidates(d, Config(levels="open_pct", shape=shape, range_pct=0.1))
        assert cands is not None
        m2 = next(c for c in cands if c[4] == "-2 %")
        assert (m2[1], m2[2]) == pytest.approx(want, abs=1e-6)


# --------------------------------------------------------------------------- no look-ahead


def test_decisions_stops_and_levels_never_read_bars_after_the_decision() -> None:
    rows = random_walk(3000, seed=4, price=45_000.0)
    full = bars(rows)
    ctx = context(full)
    days = make_days(full, ctx)
    cfg = Config(wall_step=100.0, wall_offset_pct=0.05)
    pb = Playbook(full, ctx, days)
    lv = levels_5m(ctx)
    checked = 0
    for f in range(30, len(ctx.known) - 1, 7):
        j = ctx.known[f]
        cut = full.slice(0, j + 1)
        cctx = context(cut)
        cpb = Playbook(cut, cctx, make_days(cut, cctx))
        clv = levels_5m(cctx)
        assert cpb.decide(f, cfg) == pb.decide(f, cfg)
        assert clv.ema9[f] == pytest.approx(lv.ema9[f], nan_ok=True)
        assert clv.sma20[f] == pytest.approx(lv.sma20[f], nan_ok=True)
        assert clv.vwap[f] == pytest.approx(lv.vwap[f])
        assert cpb.swing_beyond("low", j, SHORT, full.c[j]) == pb.swing_beyond(
            "low", j, SHORT, full.c[j]
        )
        checked += 1
    assert checked > 20


def test_no_entry_on_the_decision_bar_and_the_replay_runs() -> None:
    rows = random_walk(4000, seed=9, price=45_000.0)
    b = bars(rows)
    ctx = context(b)
    pb = Playbook(b, ctx, make_days(b, ctx))
    run = pb.run(Config(wall_step=100.0, wall_offset_pct=0.05))
    assert run.trades
    for t in run.trades:
        assert t.entry_bar > t.decision_bar
        assert sum(f.fraction for f in t.fills) == pytest.approx(1.0)
        assert t.risk > 0


def test_days_take_dvol_from_the_candle_closed_by_midnight() -> None:
    start = datetime(2026, 12, 14, tzinfo=UTC)
    b = bars(flat(100.0, 10), start=start)
    t_mid = int(start.timestamp())
    dvol_t = np.array([t_mid - 3600, t_mid], np.int64)  # the 00:00 candle is not closed yet
    dvol = np.array([50.0, 99.0])
    ctx = context(b, dvol_t, dvol)
    days = make_days(b, ctx)
    d = t_mid // DAY
    assert days.sigma_dvol[d] == pytest.approx(100.0 * 0.50 / np.sqrt(365))


def test_research_days_adapter_for_the_event_study() -> None:
    from agentic_daytrade_lab.research.open_levels import days_from_bars

    start = datetime(2026, 12, 14, tzinfo=UTC)
    five = bars(flat(100.0, 288 + 10), start=start, seconds=300)
    days = days_from_bars(five)
    assert len(days) == 1 and days[0].open == 100.0
    assert isinstance(days[0].candles[0], Candle)
    assert days[0].candles[0].interval == timedelta(minutes=5)
