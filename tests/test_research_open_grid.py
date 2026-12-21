"""#231: the open's % levels as a parameter (the 1 % grid with the open itself), #194's default
kept exactly, the grid's controls, and the % levels as the bot replay's walls."""

import random
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.research import open_grid, open_levels, open_ranges
from agentic_daytrade_lab.research.harness import context
from agentic_daytrade_lab.research.open_grid import PctWalls, level_name, parse_levels
from agentic_daytrade_lab.research.playbook import DAY, Config, Days, Playbook, open_pct
from agentic_daytrade_lab.research.playbook_replay import Replay, ReplayConfig, Series
from agentic_daytrade_lab.trading.entries import Build
from tests.research_bars import START, bars, flat

OPEN = 47_056.5

# #194's levels, frozen before the level set became a parameter (seed 194, three controls).
FROZEN_194 = [
    (2.0, 47997.6, False),
    (1.777766, 47893.054584615275, True),
    (2.187207, 48085.72315054126, True),
    (2.15801, 48071.98392330725, True),
    (1.5, 47762.3, False),
    (1.711013, 47861.64282861302, True),
    (-2.0, 46115.4, False),
    (-2.162852, 46038.73770002099, True),
]
FROZEN_OPEN_PCT = [0.251007739, -0.659983164, 1.144747493, -0.80420002]  # seed 1, day 20,000


# --------------------------------------------------------------------------- #194 reproduces


def test_the_default_level_set_is_194s_and_its_levels_reproduce_exactly() -> None:
    assert open_ranges.PCTS == (0.5, 1.0, 1.5, 2.0)
    assert Config().pct_levels == open_ranges.PCTS
    assert Config().control_range == (0.10, 0.25)
    assert parse_levels("0.5,1,1.5,2") == open_ranges.PCTS  # the CLI's default: #194's study
    levels = open_levels.day_levels(OPEN, random.Random(194), 3)
    got = [(round(x.pct, 6), x.price, x.control) for x in levels]
    assert len(levels) == 32
    for want in FROZEN_194:
        assert want in got
    assert got[:4] == FROZEN_194[:4] and got[-4:-2] == FROZEN_194[-2:]
    # the same set passed explicitly draws the same levels
    explicit = open_levels.day_levels(OPEN, random.Random(194), 3, (0.5, 1.0, 1.5, 2.0))
    assert explicit == levels


def test_194s_controls_in_the_playbook_reproduce_exactly() -> None:
    got = [open_pct(s * p, 20_000, 1) for p in (0.5, 1.0) for s in (1, -1)]
    assert got == pytest.approx(FROZEN_OPEN_PCT, abs=1e-9)


# --------------------------------------------------------------------------- the grid


def test_parse_levels_and_the_signed_grid_with_the_open_once() -> None:
    assert parse_levels("0,1,2,3") == (0.0, 1.0, 2.0, 3.0)
    assert parse_levels("3, -1, 1,0") == (0.0, 1.0, 3.0)
    assert open_levels.grid_pcts((0, 1, 2, 3)) == (3.0, 2.0, 1.0, 0.0, -1.0, -2.0, -3.0)
    assert level_name(0.0) == "0 % (the open)" and level_name(-2.0) == "-2 %"
    with pytest.raises(ValueError):
        parse_levels(" ")


def test_grid_levels_are_rounded_like_the_charts_and_controls_lie_0_10_to_0_50_away() -> None:
    prices = open_levels.pct_prices(45_709.5, (0, 1))
    assert prices == {1.0: 46_166.6, 0.0: 45_709.5, -1.0: 45_252.4}  # half up, as the chart
    rng = random.Random(1)
    sides_of_open: set[float] = set()
    for _ in range(50):
        levels = open_levels.day_levels(OPEN, rng, 3, (0, 1, 2, 3), (0.10, 0.50))
        assert sum(not x.control for x in levels) == 7
        for x in levels:
            if x.control:
                assert 0.10 - 1e-9 <= abs(x.pct - x.band) <= 0.50 + 1e-9
                if x.band == 0:
                    sides_of_open.add(np.sign(x.pct))
    assert sides_of_open == {-1.0, 1.0}  # the open's controls fall on both sides


def test_the_playbook_takes_the_grid_with_the_open_once() -> None:
    b = bars(flat(100.0, 30))
    d = int(b.t[0]) // DAY
    pb = Playbook(b, context(b), Days({d: 100.0}, {d: 2.0}, {}, {d: "normal"}))
    cands = pb.candidates(d, Config(levels="open_pct", pct_levels=(0, 1, 2, 3), range_pct=0.3))
    assert cands is not None
    assert sorted(round(c[0], 6) for c in cands) == [97.0, 98.0, 99.0, 100.0, 101.0, 102.0, 103.0]
    assert pb.ahead(d, Config(levels="open_pct", pct_levels=(0, 1), range_pct=0.3), 1, (98.7, 99.3))
    c = open_pct(1.0, 20_000, 3, (0.10, 0.50))
    assert 0.10 <= abs(c - 1.0) <= 0.50


# --------------------------------------------------------------------------- the reach


def _day(prices: list[float]) -> open_levels.DayData:
    t0 = datetime(2026, 1, 5, tzinfo=UTC)
    candles = [
        Candle(t0 + timedelta(minutes=5 * i), timedelta(minutes=5), p, p + 0.5, p - 0.5, p, 1, 0, 1)
        for i, p in enumerate(prices)
    ]
    return open_levels.DayData(t0.date(), candles, [], None, prices[0])


def test_reached_counts_the_open_only_when_the_price_comes_back() -> None:
    away = _day([100.0, 103.0, 104.0, 104.5])  # leaves the open, never back
    back = _day([100.0, 103.0, 100.5, 100.0])  # comes back to it
    share = open_grid.reached([away, back], (0, 1))
    assert share["0 % (the open)"] == 0.5
    assert share["+1 %"] == 1.0
    assert share["-1 %"] == 0.0


# --------------------------------------------------------------------------- % walls


def _series(rows: list[tuple[float, float, float, float, float]]) -> Series:
    b = bars(rows)
    return Series.of(b, np.isfinite(b.buy))


def test_pct_walls_side_by_the_previous_5_minute_close_and_zones_of_0_30_pct() -> None:
    s = _series(flat(45_000.0, 60))
    w = PctWalls(s, (0, 1, 2, 3), 0.30)
    now = START + timedelta(seconds=30)
    assert w.row(0, now, 45_000.0, False) == (None, False)  # no 5-minute close known yet
    w.row(9, START + timedelta(minutes=5), 45_000.0, True)  # the first close: the approach
    row, fresh = w.row(19, START + timedelta(minutes=10), 45_000.0, True)
    assert fresh and row is not None
    puts = [x.strike for x in row.put_walls]
    calls = [x.strike for x in row.call_walls]
    assert puts == pytest.approx([44_550.0, 44_100.0, 43_650.0])  # -1, -2, -3 %: nearest first
    assert calls == pytest.approx([45_450.0, 45_900.0, 46_350.0])
    assert [x.rank for x in row.put_walls] == [1, 2, 3]
    top = row.call_walls[0]
    assert (top.low, top.high) == pytest.approx((45_450 * 0.997, 45_450 * 1.003))
    w.row(29, START + timedelta(minutes=15), 45_010.0, True)  # approach 45,000 still
    row2, _ = w.row(39, START + timedelta(minutes=20), 45_010.0, True)  # approach 45,010
    assert row2 is not None and row2.put_walls[0].strike == pytest.approx(45_000.0)  # the open


def test_pct_wall_controls_are_seeded_and_mapped_back_to_their_level() -> None:
    s = _series(flat(45_000.0, 60))
    a = PctWalls(s, (0, 1, 2, 3), 0.30, seed=2)
    b = PctWalls(s, (0, 1, 2, 3), 0.30, seed=2)
    d = int(s.bars.t[0]) // DAY
    pa, pb = a.prices(d), b.prices(d)
    assert pa == pb
    for pct, price in pa:
        moved = (price / 45_000.0 - 1) * 100
        assert 0.10 - 1e-9 <= abs(moved - pct) <= 0.50 + 1e-9
        assert a.band[(d, round(price, 2))] == pct


def test_the_replay_buys_the_minus_1_pct_zone_with_the_25_bp_floor() -> None:
    rows: list[tuple[float, float, float, float, float]] = []
    price = 45_000.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):  # down into the -1 % zone (44,550 ± 133.65)
        o, price = price, price - 44
        rows.append((o, o, price, price, 1.0))
    rows += [(price, price + 1, price - 1, price, 1.0)] * 10
    for _ in range(60):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    s = _series(rows)
    walls = PctWalls(s, (0, 1, 2, 3), 0.30)
    cfg = ReplayConfig(min_stop_bp=25.0)
    dvol_t = np.array([int(START.timestamp()) - 3600], dtype=np.int64)
    out = Replay(s, walls, dvol_t, np.array([50.0]), cfg).run()
    trades = out.filled
    assert trades and trades[0].direction == "buy"
    t = trades[0]
    assert walls.level_of(t) == "-1 %"
    assert t.wall == pytest.approx(44_550.0)
    close = 44_560.0
    assert t.stop <= close * (1 - 25 / 1e4) + 1e-6


def test_the_stop_floor_moves_only_a_nearer_stop() -> None:
    s = _series(flat(45_000.0, 20))
    rep = Replay(s, PctWalls(s, (0, 1), 0.3), np.zeros(0, np.int64), np.zeros(0),
                 ReplayConfig(min_stop_bp=25.0))  # fmt: skip
    at = START + timedelta(minutes=5)
    near = Build(1, "buy", at, 44_900.0, 45_100.0, 45_000.0, fixed_stop=44_950.0)
    far = Build(1, "buy", at, 44_900.0, 45_100.0, 45_000.0, fixed_stop=44_800.0)
    assert rep._floor_stop(near, 45_000.0).fixed_stop == 44_887.5  # 25 bp, on the tick grid
    assert rep._floor_stop(far, 45_000.0).fixed_stop == 44_800.0
    sell = Build(1, "sell", at, 44_900.0, 45_100.0, 45_000.0, fixed_stop=45_050.0)
    assert rep._floor_stop(sell, 45_000.0).fixed_stop == 45_112.5
    plain = Replay(s, PctWalls(s, (0, 1), 0.3), np.zeros(0, np.int64), np.zeros(0))
    assert plain._floor_stop(near, 45_000.0) is near


def test_the_oos_split_and_the_declared_zones() -> None:
    assert open_grid.ZONES == (0.30, 0.15) and open_grid.MAIN_ZONE == 0.30
    assert date(2026, 10, 20) == open_grid.OOS
    assert open_grid.CONTROL_RANGE == (0.10, 0.50)
