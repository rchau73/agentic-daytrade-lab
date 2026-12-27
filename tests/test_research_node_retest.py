"""#303, the retest of the VPVR node with the SMA 20: the profile cache against the bot's own
profile, the anchor with no look-ahead, the fillers, the outcomes, the bracket and its stops, the
re-entry, the flow's persistence and the report, on small synthetic data. No recorded data, no
network."""

import random
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data import volume_profile as vp
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import node_retest as nr
from agentic_daytrade_lab.research.node_retest import Market, NodeAt, Outcome
from agentic_daytrade_lab.research.playbook_replay import Series
from agentic_daytrade_lab.research.store import Bars

T0 = datetime(2026, 11, 2, tzinfo=UTC)
THIRTY = timedelta(seconds=30)

Bar = tuple[float, float, float, float, float, float]  # open, high, low, close, buy, sell


def market(
    bars: list[Bar], start: datetime = T0, aggressor: bool = True, slots: list[int] | None = None
) -> Market:
    """30 s bars from `start`, bar i in 30 s slot `slots[i]` (default: i, no gap)."""
    a = np.asarray(bars, dtype=np.float64)
    n = len(bars)
    at = slots if slots is not None else list(range(n))
    t = np.asarray([int(start.timestamp()) + 30 * i for i in at], dtype=np.int64)
    b = Bars(THIRTY, t, a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4] + a[:, 5], a[:, 4], a[:, 5])
    return Market.of(Series.of(b, np.full(n, aggressor)))


def walk(n: int, seed: int = 7, price: float = 48_000.0) -> list[Bar]:
    rng = random.Random(seed)
    out: list[Bar] = []
    for _ in range(n):
        o = price
        price = round((o + rng.gauss(0, 8)) * 2) / 2
        h, low = max(o, price) + rng.choice((0, 0.5, 2)), min(o, price) - rng.choice((0, 0.5, 2))
        out.append((o, h, low, price, rng.uniform(1e3, 5e4), rng.uniform(1e3, 5e4)))
    return out


def flat_bars(n: int, price: float, vol: float = 1e4) -> list[Bar]:
    return [(price, price + 1, price - 1, price, vol, vol) for _ in range(n)]


def row(calls: list[float], puts: list[float], half: float = 0.2) -> WallRow:
    def ranked(strikes: list[float]) -> list[RankedWall]:
        return [
            RankedWall(i + 1, s, s * (1 - half / 100), s * (1 + half / 100))
            for i, s in enumerate(strikes)
        ]

    return WallRow(
        time=T0, asset="BTC", spot=None, expiry=None, call_wall=None, put_wall=None,
        call_low=None, call_high=None, put_low=None, put_high=None, flip=None, regime="positive",
        score=None, call_walls=ranked(calls), put_walls=ranked(puts),
    )  # fmt: skip


def c30_candles(m: Market) -> list[Candle]:
    out = []
    for i in range(len(m.t)):
        start = datetime.fromtimestamp(int(m.t[i]), tz=UTC)
        ohlc = (float(m.o[i]), float(m.h[i]), float(m.low[i]), float(m.c[i]))
        out.append(Candle(start, THIRTY, *ohlc, float(m.buy[i]), float(m.sell[i]), 1))
    return out


# --- the profile cache ------------------------------------------------------------------------


def test_the_cached_profile_is_the_bots_profile_bin_for_bin() -> None:
    m = market(walk(10 * 40))
    run = nr.Running(nr.Grid.of(m))
    candles = c30_candles(m)
    for i0, j in ((0, 39), (3, 20), (3, 25), (10, 39)):
        run.to(i0, j)
        start, end = m.c5[i0].start, m.c5[j].end
        width = vp.bin_width(m.c5[j].close)
        mine = run.profile(width, start, end)
        theirs = vp.profile(candles, start, end, width)
        assert len(mine.bins) == len(theirs.bins)
        for a, b in zip(mine.bins, theirs.bins, strict=True):
            assert a.low == pytest.approx(b.low) and a.high == pytest.approx(b.high)
            assert a.buy == pytest.approx(b.buy) and a.sell == pytest.approx(b.sell)
        assert vp.poc(mine) == pytest.approx(vp.poc(theirs))
        assert vp.nodes(mine) == vp.nodes(theirs)
        assert vp.value_area(mine) == pytest.approx(vp.value_area(theirs))


def test_the_running_profile_adds_candles_and_rebuilds_on_a_new_anchor() -> None:
    m = market(walk(10 * 30, seed=2))
    grid = nr.Grid.of(m)
    moving, fresh = nr.Running(grid), nr.Running(grid)
    moving.to(2, 10)
    moving.to(2, 18)  # added
    moving.to(5, 18)  # rebuilt
    fresh.to(5, 18)
    w = vp.bin_width(48_000)
    assert moving.profile(w, T0, T0).bins == fresh.profile(w, T0, T0).bins


def test_a_bar_with_no_range_puts_its_volume_in_one_cell() -> None:
    first, b, s = nr.candle_cells(
        np.array([100.2]), np.array([100.2]), np.array([3.0]), np.array([1.0])
    )
    assert first == 200 and list(b) == [3.0] and list(s) == [1.0]


# --- missing data -----------------------------------------------------------------------------


def test_filler_candles_are_dropped_never_filled() -> None:
    bars = walk(10 * 3) + [(48_000.0, 48_000.0, 48_000.0, 48_000.0, 0.0, 0.0)] * 10 + walk(10)
    m = market(bars)
    assert len(m.c5) == 4  # the flat no-volume 5-minute candle is missing
    assert m.c5[2].end != m.c5[3].start
    assert nr.is_filler(Candle(T0, nr.FIVE, 1, 1, 1, 1, 5, 5, 1))  # flat with volume too
    assert not m.five_close[39] and m.five_close[49]


# --- the node per close: no look-ahead --------------------------------------------------------


def test_the_node_as_of_a_close_never_reads_the_future() -> None:
    bars = walk(10 * 120, seed=11)
    full = market(bars)
    cut = market(bars[: 10 * 80])
    w = row([48_300], [47_700])
    swings_full = indicator_set(full.c5).swings
    swings_cut = indicator_set(cut.c5).swings
    a = nr.node_states(full, swings_full, lambda k, now, c: w, 0, 80)
    b = nr.node_states(cut, swings_cut, lambda k, now, c: w, 0, 80)
    assert a[:80] == b[:80]
    assert all(s is not None for s in a[:80])


def test_no_walls_row_no_node() -> None:
    m = market(walk(10 * 10))
    states = nr.node_states(m, [], lambda k, now, c: None, 0, 10)
    assert states == [None] * 10


# --- the outcomes -----------------------------------------------------------------------------


def path_market(prices: list[tuple[float, float, float]]) -> Market:
    """One bar per (high, low, close), 30 s apart, from T0 (5-minute closes every 10 bars)."""
    return market([(c, h, lo, c, 1e4, 1e4) for h, lo, c in prices])


def test_a_sell_retest_continues_to_1r_before_a_close_past_the_poc() -> None:
    # edge 100, POC 110, stop 112 (one bin of 2): R = 12; 1R = 88, 2R = 76
    prices = [(101.0, 99.0, 100.0)] + [(100.0, 95.0, 96.0)] * 5 + [(96.0, 87.0, 90.0)]
    prices += [(91.0, 89.0, 90.0)] * 30
    m = path_market(prices)
    o = nr.outcome(m, 0, "sell", 100.0, 110.0, 112.0)
    assert o.t1 == 6 * 30 and o.t2 is None and o.broke is None and o.stop is None
    assert o.result(30) == "continued" and o.result(30, 2) == "open"


def test_a_close_past_the_poc_breaks_and_the_same_bar_counts_as_broke() -> None:
    prices = [(101.0, 99.0, 100.0)] + [(105.0, 99.0, 104.0)] * 8 + [(115.0, 87.0, 111.0)]
    prices += [(111.0, 109.0, 110.0)] * 20
    m = path_market(prices)
    o = nr.outcome(m, 0, "sell", 100.0, 110.0, 112.0)
    assert o.broke == o.t1 == 9 * 30  # bar 9 closes the first 5-minute candle above the POC
    assert o.result(60) == "broke"


def test_the_decision_bars_own_range_is_not_an_outcome() -> None:
    m = path_market([(120.0, 80.0, 100.0)] + [(101.0, 99.0, 100.0)] * 20)
    o = nr.outcome(m, 0, "sell", 100.0, 110.0, 112.0)
    assert o.t1 is None and o.stop is None


def test_outcome_results() -> None:
    assert Outcome(100, None, 200, None).result(30) == "continued"
    assert Outcome(300, None, 200, None).result(30) == "broke"
    assert Outcome(None, None, None, None).result(120) == "open"
    assert Outcome(4000, None, None, None).result(60) == "open"


# --- the bracket and the stops ----------------------------------------------------------------


def test_the_bracket_checks_the_stop_first_and_pays_the_fees() -> None:
    m = path_market([(101.0, 99.0, 100.0), (113.0, 70.0, 100.0)] + [(100.0, 99.0, 100.0)] * 5)
    t = nr.bracket(m, 0, "sell", stop=112.0, target=76.0, fee=0.0)
    assert t is not None and t.exit == "stop" and t.stop_bar == 1
    # entry 100 - 0.5 = 99.5, exit 112 + 0.5: -13 over a risk of 12.5
    assert t.r == pytest.approx(-13 / 12.5)
    m2 = path_market([(101.0, 99.0, 100.0), (100.0, 75.0, 80.0)] + [(80.0, 79.0, 80.0)] * 5)
    t2 = nr.bracket(m2, 0, "sell", stop=112.0, target=76.0)
    assert t2 is not None and t2.exit == "target"
    assert t2.r == pytest.approx((99.5 - 76 - 0.0005 * 99.5) / 12.5)


def test_no_bracket_when_the_close_is_already_past_the_stop() -> None:
    m = path_market([(115.0, 99.0, 113.0)] + [(100.0, 99.0, 100.0)] * 5)
    assert nr.bracket(m, 0, "sell", stop=112.0, target=76.0) is None


def test_the_three_stops_poc_node_edge_and_value_area() -> None:
    st = NodeAt(99.0, vp.Anchor(T0, 120.0, "swing high", 1), 110.0, (102.0, 118.0),
                (100.0, 130.0), 2.0)  # fmt: skip
    s = nr.stops(st, "sell", 100.0)
    assert s == {"POC": 112.0, "node far edge": 132.0, "value area far edge": 120.0}
    buy = nr.stops(st, "buy", 130.0)
    assert buy["POC"] == 108.0 and buy["node far edge"] == 98.0
    assert buy["value area far edge"] == 100.0


def test_a_stop_level_on_the_wrong_side_of_the_edge_is_none() -> None:
    st = NodeAt(99.0, vp.Anchor(T0, 120.0, "swing high", 1), 110.0, (90.0, 98.0),
                (100.0, 130.0), 2.0)  # fmt: skip
    assert nr.stops(st, "sell", 100.0)["value area far edge"] is None


def test_the_poc_stop_needs_the_poc_inside_the_node() -> None:
    inside = NodeAt(99.0, vp.Anchor(T0, 1, "day open", 0), 110.0, None, (100.0, 130.0), 2.0)
    outside = NodeAt(99.0, vp.Anchor(T0, 1, "day open", 0), 90.0, None, (100.0, 130.0), 2.0)
    assert nr.stop_of(inside, "sell") == 112.0
    assert nr.stop_of(outside, "sell") is None


# --- the buckets ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("against", "bucket"),
    [
        (None, nr.FLOW_UNKNOWN),
        (-150_000.0, nr.FLOW_BUCKETS[0]),
        (0.0, nr.FLOW_BUCKETS[1]),
        (149_999.0, nr.FLOW_BUCKETS[1]),
        (150_000.0, nr.FLOW_BUCKETS[2]),
        (250_000.0, nr.FLOW_BUCKETS[3]),
    ],
)
def test_the_flow_buckets(against: float | None, bucket: str) -> None:
    assert nr.flow_bucket(against) == bucket


def test_the_flow_persistence_owner_case_is_a_fade() -> None:
    assert nr.persistence(243_000, -122_000) == nr.FADES  # 26/12 19:00 then 19:05 BRT
    assert nr.persistence(243_000, 50_000) == nr.PERSISTS
    assert nr.persistence(100_000, 300_000) == nr.NOT_STRONG
    assert nr.persistence(243_000, None) is None


def test_the_candle_delta_against_needs_the_aggressor_side() -> None:
    m = market([(100.0, 101.0, 99.0, 100.0, 3e4, 1e4)] * 10)
    assert m.delta_against(0, "sell") == pytest.approx(10 * 2e4)
    assert m.delta_against(0, "buy") == pytest.approx(-10 * 2e4)
    spot = market([(100.0, 101.0, 99.0, 100.0, 3e4, 1e4)] * 10, aggressor=False)
    assert spot.delta_against(0, "sell") is None


# --- the legs and the retest ------------------------------------------------------------------


def node(close: float, poc: float = 110.0, band: tuple[float, float] = (100.0, 120.0)) -> NodeAt:
    return NodeAt(close, vp.Anchor(T0, 130.0, "swing high", 1), poc, (95.0, 125.0), band, 2.0)


def fall_and_retest() -> tuple[Market, list[NodeAt | None]]:
    """5-minute candles: two inside the node 100-120, a close below it at 98, a leg down to 95
    (0.10 % beyond 100 is 99.9), a pullback back to 100 on the 5th candle, then a fall."""
    bars = flat_bars(10, 110.0) + flat_bars(10, 108.0)
    bars += [(104.0, 105.0, 97.0, 98.0, 3e4, 6e4)] * 10  # the exit
    bars += [(98.0, 98.5, 95.0, 96.0, 1e4, 3e4)] * 10  # the leg
    bars += [(96.0, 97.5, 95.5, 97.0, 1e4, 1e4)] * 10  # the pullback
    bars += [(97.0, 99.98, 97.0, 99.0, 1e4, 1e4)] * 10  # the retest (99.96 is within 0.04 %)
    bars += [(97.0, 98.0, 70.0, 72.0, 1e4, 1e4)] * 60  # the fall
    m = market(bars)
    states: list[NodeAt | None] = [node(110.0), node(108.0), node(98.0), node(96.0), node(97.0)]
    states += [node(c.close) for c in m.c5[5:]]
    return m, states


def test_a_fall_out_of_the_node_and_its_retest() -> None:
    m, states = fall_and_retest()
    found = nr.legs(m, states, lambda k, now, c: row([], [90.0]), 0, len(m.c5))
    assert len(found) == 1
    lg = found[0]
    assert lg.direction == "sell" and lg.end == nr.RETEST and lg.retest is not None
    r = lg.retest
    assert r.edge == 100.0 and r.poc == 110.0 and r.stop == 112.0
    assert r.time == T0 + 50 * THIRTY + THIRTY  # the first bar of the 6th candle, at its close
    assert r.leg_bp == pytest.approx((100 - 95) / 100 * 1e4)
    assert r.wall_bp is not None and r.wall_strong is True  # Put 1 at 90 below
    assert r.regime == "positive"
    assert r.outcome.result(60) == "continued"
    assert r.trades["POC"] is not None and r.trades["POC"].exit == "target"
    assert lg.outcome is not None  # the baseline from the exit's close


def test_a_leg_never_confirmed_has_no_retest() -> None:
    bars = flat_bars(10, 110.0) + flat_bars(10, 108.0)
    bars += [(100.0, 100.5, 99.95, 99.97, 1e4, 1e4)] * 10  # just below 100, never 0.10 % beyond
    bars += [(99.97, 100.0, 99.95, 99.97, 1e4, 1e4)] * 10 * 30
    m = market(bars)
    states: list[NodeAt | None] = [node(c.close) for c in m.c5]
    found = nr.legs(m, states, lambda k, now, c: None, 0, len(m.c5))
    assert [lg.end for lg in found] == [nr.NO_RETEST]


def test_a_gap_ends_the_leg() -> None:
    m, _ = fall_and_retest()
    keep = [i for i in range(len(m.t)) if not 40 <= i < 50]  # the pullback candle is missing
    holed = market(
        [(m.o[i], m.h[i], m.low[i], m.c[i], m.buy[i], m.sell[i]) for i in keep], slots=keep
    )
    assert len(holed.c5) == len(m.c5) - 1
    gap_states: list[NodeAt | None] = [node(c.close) for c in holed.c5]
    gap_states[:3] = [node(110.0), node(108.0), node(98.0)]
    found = nr.legs(holed, gap_states, lambda k, now, c: None, 0, len(holed.c5))
    assert found[0].end == nr.GAP


def test_the_reentry_after_the_stop_on_a_rejection_candle() -> None:
    """Stopped above the POC (112) inside a candle that closes back under the SMA at the edge
    with sell delta: the owner's 19:05 BRT candle."""
    bars = flat_bars(10 * 25, 101.0)  # the SMA 20 settles at 101
    bars += [(100.0, 100.5, 99.5, 100.0, 1e4, 1e4)] * 9 + [(100.0, 114.0, 99.0, 100.5, 1e4, 4e4)]
    bars += [(100.0, 100.5, 60.0, 62.0, 1e4, 1e4)] * 30
    m = market(bars)
    stop_bar = 10 * 25 + 9
    again = nr.reentry(m, stop_bar, "sell", edge=100.0, poc=110.0, ind=indicator_set(m.c5))
    assert again is not None and again.waited == 0 and again.trade is not None
    assert again.trade.exit == "target"


def test_no_reentry_without_the_delta_for_the_trade() -> None:
    bars = flat_bars(10 * 25, 101.0)
    bars += [(100.0, 100.5, 99.5, 100.0, 4e4, 1e4)] * 10  # buyers: no rejection
    bars += [(100.0, 100.5, 99.5, 100.0, 4e4, 1e4)] * 70
    m = market(bars)
    assert nr.reentry(m, 10 * 25 + 9, "sell", 100.0, 110.0, indicator_set(m.c5)) is None


# --- the numbers and the report ---------------------------------------------------------------


def test_the_nested_difference_reads_the_day_bootstrap() -> None:
    days = [date(2026, 11, 1) + timedelta(days=i) for i in range(20)]
    b = [(d, i % 2 == 0) for d in days for i in range(4)]
    a = [x for x in b if x[1]] + [x for x in b if not x[1]][:10]
    d = nr.diff_shares(a, b, nested=True)
    assert d.diff is not None and d.boot is not None
    assert (d.low, d.high) == d.boot
    assert nr.diff_shares(a[:1], b).diff is None


def test_the_report_renders_every_section() -> None:
    m, states = fall_and_retest()
    found = nr.legs(m, states, lambda k, now, c: row([], [90.0]), 0, len(m.c5))
    counts = nr.Counts(1, 1, 0, 0, 0, len(m.c5), 0)
    text, data = nr.render(found * 3, date(2026, 11, 2), date(2026, 11, 2), counts)
    for title in (
        "The outcomes, all",
        "The tests",
        "The decision rule",
        "The flow at the retest",
        "The opposing flow's persistence",
        "The stop's place",
        "The re-entry after the POC stop",
        "too few cases to conclude",
    ):
        assert title in text
    assert data["retests"] == 3 and data["verdict"]["all days"]["edge"] is False


# --- after the entry: the averages as the exit, the bodies and the volume ----------------------


def test_the_averages_exit_at_the_first_close_back_above_them() -> None:
    """A sell under falling averages: out at the 5-minute close that goes back above the EMA 9
    (either), held until the close above both (both)."""
    bars = [(200.0 - i, 200.5 - i, 199.0 - i, 199.0 - i, 1e4, 1e4) for i in range(10 * 30)]
    m0 = market(bars)
    ema, sma = indicator_set(m0.c5).ema9[-1], indicator_set(m0.c5).sma20[-1]
    assert ema is not None and sma is not None and ema < sma
    mid = (ema + sma) / 2
    bars += [(mid, mid + 1, mid - 1, mid, 1e4, 1e4)] * 10  # closes between the EMA and the SMA
    bars += [(sma + 30, sma + 31, sma + 29, sma + 30, 1e4, 1e4)] * 10  # above both
    m = market(bars)
    ind = indicator_set(m.c5)
    k = 10 * 30 - 1
    either = nr.averages_exit(m, k, "sell", stop=500.0, ind=ind, both=False)
    both = nr.averages_exit(m, k, "sell", stop=500.0, ind=ind, both=True)
    assert either is not None and either.exit == "averages"
    assert both is not None and both.exit == "averages" and both.r < either.r


def test_the_averages_exit_keeps_the_stop() -> None:
    bars = [(100.0, 100.5, 99.5, 100.0, 1e4, 1e4)] * 10 * 25 + [(100.0, 120.0, 99.0, 100.0, 1, 1)]
    bars += [(100.0, 100.5, 99.5, 100.0, 1e4, 1e4)] * 30
    m = market(bars)
    t = nr.averages_exit(m, 10 * 25 - 1, "sell", 112.0, indicator_set(m.c5), both=False)
    assert t is not None and t.exit == "stop"


def test_bodies_growing_on_falling_or_rising_volume() -> None:
    def c(o: float, close: float, vol: float) -> Candle:
        return Candle(T0, nr.FIVE, o, max(o, close), min(o, close), close, vol, vol, 1)

    # the owner's 19:05 and 19:10 BRT: bodies -9 then -58, volume 1.9x then 1.5x the median
    assert nr.body_volume(c(100, 91, 1.9), c(91, 33, 1.5), "sell") == nr.GROWING_FALLING
    assert nr.body_volume(c(100, 91, 1.0), c(91, 33, 1.5), "sell") == nr.GROWING_RISING
    assert nr.body_volume(c(100, 50, 1.0), c(50, 40, 0.5), "sell") == nr.NOT_GROWING
    assert nr.body_volume(c(100, 91, 1.0), c(91, 33, 0.5), "buy") == nr.NOT_GROWING


def test_the_nodes_own_poc_stands_in_when_the_profiles_is_elsewhere() -> None:
    bins = tuple(
        vp.Bin(100.0 + 2 * i, 102.0 + 2 * i, v, 0.0) for i, v in enumerate([1, 5, 3, 0, 0, 9, 2])
    )
    p = vp.Profile(T0, T0, 2.0, bins)
    assert vp.poc(p) == 111.0
    assert nr.node_poc(p, (100.0, 106.0)) == 103.0  # the node's peak, not the profile's POC
    assert nr.node_poc(p, (110.0, 114.0)) == 111.0
    assert nr.node_poc(p, None) is None
