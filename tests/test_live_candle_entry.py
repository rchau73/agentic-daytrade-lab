"""The owner's 30 s entry on the running candle (2026-12-26), read on 1 s bars: the move against
(a share of the previous candle's range or of the recent median range), the stop entry at the
signal candle's close, no tick added, armed only after the move against, the protective stop one
tick beyond the running candle's extreme as of the fill, the worse order inside one second only,
the lapse, the breakout-at-market exception; the replay's default left as it was; the 1 s bars
from trades (the history download and the live recorder's raw messages)."""

import itertools
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.deribit import USER_AGENT, DeribitPublic
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.store import FlowStore, RawMessage
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.downloads import (
    candles_table,
    day_candles,
    day_seconds,
    live_day_trades,
    live_seconds,
    missing_trades,
    rebuild_seconds,
)
from agentic_daytrade_lab.research.live_candle import (
    SecondBars,
    adverse_distance,
    first_stop,
    live_candle_entry,
)
from agentic_daytrade_lab.research.playbook_replay import (
    TREND_PULLBACK,
    V3_37_REENTRIES,
    HourlyWalls,
    Replay,
    ReplayConfig,
    Series,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import (
    DERIBIT_PERP,
    DERIBIT_PERP_1S,
    DERIBIT_PERP_1S_LIVE,
    ONE_S,
    Bars,
    ResearchStore,
    aggregate,
)
from agentic_daytrade_lab.trading import reentry
from tests.research_bars import START, bars
from tests.test_research_entry_filter import far_walls
from tests.test_research_playbook_replay import DVOL, DVOL_T, scenario, walls_row

TICK = 0.5
THIRTY = timedelta(seconds=30)


def secs(*rows: tuple[float, float, float, float]) -> tuple[list[float], ...]:
    """1 s bars (open, high, low, close) as the engine's four lists."""
    return tuple([r[i] for r in rows] for i in range(4))


def entry(rows: tuple[list[float], ...], side: int = 1, adverse: float = 1.0,
          trigger: float = 100.0):  # type: ignore[no-untyped-def]  # fmt: skip
    o, h, lo, c = rows
    return live_candle_entry(o, h, lo, c, side, TICK, adverse, trigger)


# --------------------------------------------------------------------------- the engine


def test_no_entry_without_the_move_against() -> None:
    """The candle never goes 1 point under its open: nothing is placed, the price passing the
    signal close later does not fill."""
    rows = secs((100, 100, 99.5, 99.5), (99.5, 100, 99.5, 100), (100, 102, 100, 102))
    out = entry(rows, adverse=1.0)
    assert out.fill is None and not out.armed and not out.moved_against


def test_armed_after_the_move_against_at_the_signal_close_without_a_tick() -> None:
    """Open 100, the signal candle's close 100: a second closes 1 under the open (armed at
    its close, the buy-stop at 100 exactly); 3 seconds later a second reaches 100: filled at
    100 + a tick (the stop-limit's slippage); the stop a tick under the running low."""
    rows = secs(
        (100, 100, 99.5, 99.5),
        (99.5, 99.5, 99, 99),  # 1 under the open: armed at the close of second 1
        (99, 99.5, 98.5, 99.5),  # a new low before the fill: the stop follows it
        (99.5, 99.5, 99, 99.5),
        (99.5, 100.5, 99.5, 100.5),  # reaches 100: filled
    )
    out = entry(rows)
    assert out.armed and out.fill is not None
    f = out.fill
    assert (f.offset, f.trigger, f.price) == (4, 100.0, 100.5)
    assert f.stop == 98.5 - TICK  # the running low of the seconds before the fill's
    assert f.delay == 3  # armed at the close of second 1, filled in second 4


def test_armed_only_once_a_second_closes_under_the_trigger() -> None:
    """The move against comes in a second that closes back above the signal close: the order is not
    placed there (it would sit under the price); the next second that closes under it arms."""
    rows = secs(
        (100, 101, 98, 100.5),  # 2 under the open, closes above 100: not armed
        (100.5, 100.5, 99.5, 99.5),  # closes under: armed here
        (99.5, 100, 99.5, 100),
    )
    out = entry(rows, adverse=1.0)
    assert out.fill is not None and out.fill.offset == 2 and out.fill.delay == 1
    assert out.fill.stop == 98 - TICK


def test_armed_but_not_filled_by_the_close() -> None:
    rows = secs((100, 100, 99, 99), (99, 99.5, 98, 98), (98, 99, 98, 99))
    out = entry(rows)
    assert out.armed and out.moved_against and out.fill is None


def test_the_worse_order_only_inside_one_second() -> None:
    """A second that reaches the trigger and a new low fills first, then is stopped in it."""
    rows = secs((100, 100, 99, 99), (99, 100.5, 97, 98))
    out = entry(rows)
    assert out.fill is not None and out.fill.stop == 99 - TICK
    o, h, lo, _ = rows
    assert first_stop(o, h, lo, 1, out.fill.stop, out.fill.offset, TICK) == (1, 98.0)


def test_a_gap_past_the_limit_fills_at_the_limit_later() -> None:
    rows = secs((100, 100, 99, 99), (103, 104, 103, 104), (103, 103, 102, 102))
    out = entry(rows)  # limit: 100 + 4 ticks = 102
    assert out.fill is not None and (out.fill.offset, out.fill.price) == (2, 102.0)


def test_a_sell_is_the_mirror() -> None:
    """Open 100, the signal close 100: 1 above the open arms a sell-stop at 100; stop a tick
    above the running high."""
    rows = secs((100, 100.5, 100, 100.5), (100.5, 101, 100.5, 101), (101, 101, 99.5, 99.5))
    out = entry(rows, side=-1)
    assert out.fill is not None
    assert (out.fill.offset, out.fill.price, out.fill.stop, out.fill.delay) == (2, 99.5, 101.5, 1)


def test_the_stop_later_in_the_candle_and_on_a_gap() -> None:
    o, h, lo, _ = secs((100, 101, 100, 101), (101, 101, 100, 100), (99, 99, 98, 98))
    assert first_stop(o, h, lo, 1, 99.5, 0, TICK) == (2, 98.5)  # opened past it: the open - tick
    assert first_stop(o, h, lo, 1, 99.0, 0, TICK) == (2, 98.5)
    assert first_stop(o, h, lo, 1, 97.0, 0, TICK) is None


def test_the_move_against_is_the_larger_of_the_two_shares() -> None:
    assert adverse_distance(40.0, [8.0] * 20, 0.25, 0.25) == 10.0  # a quarter of the last range
    assert adverse_distance(4.0, [8.0] * 19 + [100.0], 0.25, 0.25) == 2.0  # small: the median's
    assert adverse_distance(4.0, [], 0.25, 0.5) == 1.0


# --------------------------------------------------------------------------- the replay


def path(o: float, h: float, lo: float, c: float) -> list[float]:
    """31 prices through a 30 s bar: the open, the low at second 5 (the high first on a falling
    bar), the other extreme at second 20, the close; on the tick grid."""
    first, second = (lo, h) if c >= o else (h, lo)
    keys = [(0, o), (5, first), (20, second), (30, c)]
    out = []
    for j in range(31):
        for (a, pa), (b, pb) in itertools.pairwise(keys):
            if a <= j <= b:
                out.append(round((pa + (pb - pa) * (j - a) / (b - a)) / TICK) * TICK)
                break
    return out


def seconds_for(b: Bars) -> SecondBars:
    """1 s bars consistent with each 30 s bar (its open, high, low and close)."""
    t, o, h, lo, c = [], [], [], [], []
    for k in range(len(b)):
        p = path(float(b.o[k]), float(b.h[k]), float(b.low[k]), float(b.c[k]))
        for j in range(30):
            t.append(int(b.t[k]) + j)
            o.append(p[j])
            c.append(p[j + 1])
            h.append(max(p[j], p[j + 1]))
            lo.append(min(p[j], p[j + 1]))
    f = np.array
    return SecondBars(f(t, dtype=np.int64), f(o), f(h), f(lo), f(c))


def test_the_seconds_helper_rebuilds_its_30s_bars() -> None:
    b = rebound_with_dips()
    sec = seconds_for(b)
    for k in (0, 250, 300):
        o, h, lo, c = sec.candle(int(b.t[k]))  # type: ignore[misc]
        assert (o[0], max(h), min(lo), c[-1]) == (b.o[k], b.h[k], b.low[k], b.c[k])
    assert sec.candle(int(b.t[0]) + 1) is None  # not a candle's start


Row = tuple[float, float, float, float, float]


def rebound_with_dips(dip: float = 8.0, rebound_buy: float = 0.8) -> Bars:
    """`test_research_entry_filter.trend_pullback`, each rebound bar first dipping `dip` under
    its open (0: the original bars)."""
    rows: list[Row] = []
    buy: list[float] = []
    vol = 1_000_000.0
    price = 45_000.0

    def add(o: float, c: float, share: float, low: float | None = None) -> None:
        rows.append((o, max(o, c), min(o, c) if low is None else low, c, vol))
        buy.append(share * vol)

    for _ in range(120):
        add(price, price, 0.5)
    for _ in range(120):
        add(price, price + 7.5, 0.7)
        price += 7.5
    for _ in range(10):
        add(price, price - 35, 0.3)
        price -= 35
    for _ in range(80):
        add(price, price + 10, rebound_buy, price - dip)
        price += 10
    for _ in range(200):
        add(price, price, 0.5)
    return bars(rows, buy=buy)


def run(b: Bars, config: ReplayConfig, row: WallRow | None = None,
        sec: bool = True) -> ReplayRun:  # fmt: skip
    s = Series.of(b, np.isfinite(b.buy), seconds_for(b) if sec else None)
    source = HourlyWalls([row or far_walls(START)], timedelta(hours=6))
    return Replay(s, source, DVOL_T, DVOL, config).run()


SETUP = ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True, min_stop_points=0.0)
LIVE = ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True, min_stop_points=0.0,
                    entry_model="live_candle")  # fmt: skip


def fills(out: ReplayRun) -> list[tuple[Any, ...]]:
    return [
        (t.number, f.time, f.kind, f.price, f.usd, f.label) for t in out.trades for f in t.fills
    ]


@pytest.mark.parametrize(
    "cfg",
    [ReplayConfig(), SETUP, ReplayConfig(continuation=False, pullback=True),
     ReplayConfig(time_stop_all=3)],
    ids=["baseline", "setup", "pullback slices", "time stop"],
)  # fmt: skip
def test_the_default_replays_exactly_as_before_with_the_1s_bars_loaded(cfg: ReplayConfig) -> None:
    """closed_bar (the default) never reads the 1 s bars: the same fills with or without them;
    live_candle with no 1 s bars is closed_bar too."""
    assert cfg.entry_model == "closed_bar"
    for b, row in ((rebound_with_dips(), far_walls(START)), (scenario(0.9), walls_row(START))):
        plain = run(b, cfg, row, sec=False)
        assert fills(run(b, cfg, row)) == fills(plain)
        live = ReplayConfig(**{**cfg.__dict__, "entry_model": "live_candle"})
        assert fills(run(b, live, row, sec=False)) == fills(plain)
    assert ps.config_name(ReplayConfig()) == "baseline"


def test_the_setup_enters_on_the_next_candle_at_the_signal_close() -> None:
    """The arming candle closes at O (the next candle's open). The next
    candle dips 8 (more than the move against) and turns: a buy-stop at O exactly, filled at
    O + a tick some seconds after the arming, its stop a tick under that candle's running low,
    not the signal candle's; closed_bar enters at the signal candle's high + 2 ticks."""
    b = rebound_with_dips()
    closed = next(t for t in run(b, SETUP).filled if t.rule == TREND_PULLBACK)
    out = run(b, LIVE)
    live = next(t for t in out.filled if t.rule == TREND_PULLBACK)
    first = live.entries[0]
    k = (int(first.time.timestamp()) - 1 - int(START.timestamp())) // 30  # the fill's bar
    assert first.time.microsecond == 0 and first.label in live.live_delays  # to the second
    assert first.price == float(b.c[k - 1]) + TICK  # the signal close, a tick of slippage
    sec = seconds_for(b)
    _, _, lo, _ = sec.candle(int(b.t[k]))  # type: ignore[misc]
    offset = int(first.time.timestamp()) - int(b.t[k]) - 1
    assert live.setup_stops[first.label] == min(lo[:offset]) - TICK
    assert closed.entries[0].price > first.price  # the closed candle's high + 2 ticks
    assert live.setup_stops[first.label] > closed.setup_stops[closed.entries[0].label]
    delay = live.live_delays[first.label]
    assert delay >= 1 and out.counts["live candle: setup entries armed"] >= 1
    text, sidecar = ps.render_single(out, START.date(), START.date())
    assert "Live-candle fills:" in text and "within 2 s" in text
    assert sidecar["live_delays"]["fills"] == len(live_delays := ps.live_delays(out.filled))
    assert sidecar["live_delays"]["within_2s"] == sum(d <= 2 for d in live_delays)


def test_no_move_against_the_signal_lapses() -> None:
    """Rebound candles that never go under their open: no entry, each arming lapses after its one
    candle (`arm_candles` 1); with 3 candles it works three before lapsing."""
    b = rebound_with_dips(dip=0.0)
    out = run(b, LIVE)
    assert not out.filled
    assert out.counts["live candle: lapsed unfilled"] >= 1
    assert (
        out.counts["live candle: a candle without the move against"]
        == out.counts["live candle: lapsed unfilled"]
    )
    three = run(b, ReplayConfig(**{**LIVE.__dict__, "arm_candles": 3}))
    assert (
        three.counts["live candle: a candle without the move against"]
        == 3 * three.counts["live candle: lapsed unfilled"]
    )


def breakout_walls(at: datetime) -> WallRow:
    """A call range the rebound breaks out of: 45,560-45,600."""
    put = RankedWall(1, 44_000.0, 43_900.0, 44_100.0)
    call = RankedWall(1, 45_580.0, 45_560.0, 45_600.0)
    return WallRow(
        time=at, asset="BTC", spot=45_000.0, expiry=at + timedelta(hours=20),
        call_wall=call.strike, put_wall=put.strike, call_low=call.low, call_high=call.high,
        put_low=put.low, put_high=put.high, flip=44_500.0, regime=POSITIVE, score=1.0,
        call_walls=[call], put_walls=[put], day_type="normal", half_width_pct=0.2,
    )  # fmt: skip


def test_the_breakout_enters_at_market_on_strong_flow() -> None:
    """No move against, but the close just beyond a range's edge with the flow net >= 250K: a
    market entry at that close + a tick, its stop a tick under the candle's low; off by default,
    and not on weak flow."""
    b = rebound_with_dips(dip=0.0)
    row = breakout_walls(START)
    on = ReplayConfig(**{**LIVE.__dict__, "live_candle_breakout_market": True,
                         "breakout_min_net_usd": 1.0})  # fmt: skip
    out = run(b, on, row)
    assert out.counts.get("live candle: breakout entered at market", 0) >= 1
    t = next(t for t in out.filled if t.rule == TREND_PULLBACK)
    e = t.entries[0]
    k = (int(e.time.timestamp()) - int(START.timestamp())) // 30 - 1
    assert int(e.time.timestamp()) % 30 == 0 and e.price == float(b.c[k]) + TICK
    assert t.setup_stops[e.label] == float(b.low[k]) - TICK
    assert e.label not in t.live_delays
    assert 0 < e.price - TICK - 45_600.0 <= 40.0  # just beyond the range's top
    assert not run(b, LIVE, row).filled
    weak = ReplayConfig(**{**on.__dict__, "breakout_min_net_usd": 1e12})
    assert not run(b, weak, row).filled
    with pytest.raises(ValueError):
        ReplayConfig(live_candle_breakout_market=True)


def test_the_bots_first_slices_keep_their_entry_unless_live_candle_all() -> None:
    b = scenario(0.9)
    closed = run(b, ReplayConfig(), walls_row(START))
    live = run(b, ReplayConfig(entry_model="live_candle"), walls_row(START))
    assert closed.filled
    assert [t.entries[0].price for t in live.filled] == [t.entries[0].price for t in closed.filled]
    every = run(
        b,
        ReplayConfig(entry_model="live_candle", live_candle_all=True, adverse_frac=0.0,
                     adverse_vol_frac=0.0),
        walls_row(START),
    )  # fmt: skip
    firsts = [t.entries[0] for t in every.filled]
    assert firsts
    assert all(t.entries[0].label in t.live_delays for t in every.filled)
    with pytest.raises(ValueError):
        ReplayConfig(live_candle_all=True)


def test_the_re_entries_enter_on_the_running_candle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every 5-minute close of the open trade arms a v3.31 re-entry (the detector is tested in
    `test_reentry_v331.py`): with live_candle each fill is inside the candle after a 30 s close,
    at that candle's close + a tick (slippage), its stop a tick under the candle's running low.
    v3.38: that 1-tick stop is v3.37's (`V3_37_REENTRIES`); U1 floors it at 25 bp."""

    def fake(state, ind, i, direction, **kw):  # type: ignore[no-untyped-def]
        settings = kw["settings"]
        if not settings.enabled or int(kw["open_slices"]) + int(kw["working"]) >= 5:
            return state, reentry.Check(None, "no", ("x",))
        c = ind.candles[i]
        stop = reentry.reentry_stop("buy", c.high, c.low, 0.5)
        signal = reentry.Signal("buy", reentry.EMA9, c.close - 5, c.end, c.open, c.high, c.low,
                                c.close, 66.0, stop, "test", on_30s=True)  # fmt: skip
        return state, reentry.Check(signal, "test")

    monkeypatch.setattr(reentry, "assess", fake)
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(70):  # out of the range, each bar dipping 8 first
        o, price = price, price + 10
        rows.append((o, price, o - 8, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 40
    b = bars(rows, buy=[0.9] * len(rows))  # the perpetual's bars: the 1 s bars apply
    sec = seconds_for(b)
    out = run(b, ReplayConfig(entry_model="live_candle", **V3_37_REENTRIES), walls_row(START))
    labels = [(t, label) for t in out.filled for label in t.re_stops]
    assert labels, "the trade re-enters"
    t0 = int(START.timestamp())
    for t, label in labels:
        e = next(f for f in t.fills if f.label == label and f.kind == "entry")
        k = (int(e.time.timestamp()) - 1 - t0) // 30  # the bar the fill's second is in
        assert e.price == float(b.c[k - 1]) + TICK
        _, _, lo, _ = sec.candle(int(b.t[k]))  # type: ignore[misc]
        offset = int(e.time.timestamp()) - int(b.t[k]) - 1
        assert t.re_stops[label] == min(lo[:offset]) - TICK
        assert label in t.live_delays
    assert out.counts["live candle: re-entries armed"] >= len(labels)


def test_the_cli_builds_the_live_candle_config() -> None:
    args = cli._parser().parse_args(
        ["playbook-replay", "--single", "--entry-model", "live_candle", "--adverse-frac", "0.5",
         "--adverse-vol-frac", "0.5", "--live-candle-breakout-market"]
    )  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg.entry_model == "live_candle" and cfg.adverse_frac == 0.5
    assert cfg.live_candle_breakout_market and cfg.breakout_min_net_usd == 250_000
    assert cfg.arm_candles == 1 and cli._variant_flags(args)
    assert cfg.name == (
        "live-candle entry (against ≥ max(0.5 x last range, 0.5 x median range), 1 candle, "
        "breakout at market ≥ 250,000 USD)"
    )
    args = cli._parser().parse_args(["trades-1s", "--from", "2026-10-07", "--to", "2026-12-19"])
    assert (args.first, args.last, args.min_interval) == (
        date(2026, 10, 7),
        date(2026, 12, 19),
        0.1,
    )


# --------------------------------------------------------------------------- the 1 s bars

DAY = date(2026, 12, 18)
MIDNIGHT = datetime(2026, 12, 18, tzinfo=UTC)


def trade(sec: float, price: float, amount: float, side: Side, seq: int,
          off_book: bool = False) -> Trade:  # fmt: skip
    return Trade(MIDNIGHT + timedelta(seconds=sec), price, amount, side, f"t{seq}", off_book, seq)


TRADES = [
    trade(0.1, 100.0, 10, Side.BUY, 1),
    trade(0.5, 101.0, 30, Side.SELL, 2),
    trade(0.9, 99.5, 5, Side.SELL, 3),
    trade(1.2, 90.0, 1000, Side.SELL, 4, off_book=True),  # a block: no price, no aggression
    trade(3.0, 102.0, 20, Side.BUY, 5),
    trade(3.5, 101.5, 1, Side.BUY, 6),
]


def test_the_1s_bars_from_a_hand_made_list_of_trades() -> None:
    out = day_seconds(TRADES, DAY)
    assert [c.start.second for c in out] == [0, 1, 2, 3]
    first = out[0]
    assert (first.open, first.high, first.low, first.close) == (100.0, 101.0, 99.5, 99.5)
    assert (first.buy_volume, first.sell_volume, first.trades) == (10, 35, 3)
    flat = out[1]  # only the block: a flat bar at the last close, its volume off the book
    assert (flat.open, flat.high, flat.low, flat.close, flat.volume) == (99.5,) * 4 + (0.0,)
    assert flat.off_book_volume == 1000
    assert out[2].close == 99.5 and out[2].volume == 0
    assert (out[3].open, out[3].high, out[3].close, out[3].buy_volume) == (102, 102, 101.5, 21)
    table = candles_table(out)
    assert table.column("buy_volume").to_pylist() == [10, 0, 0, 21]


def test_the_1s_bars_add_up_to_the_30s_candles() -> None:
    many = [trade(s * 0.7, 100 + (s % 7) - 3, 1 + s % 3, Side.BUY if s % 2 else Side.SELL, s)
            for s in range(1, 200)]  # fmt: skip
    store_bars = []
    for interval in (ONE_S, THIRTY):
        cs = day_candles(many, DAY, interval)
        tab = candles_table(cs)
        store_bars.append(
            Bars(interval, np.array([int(c.start.timestamp()) for c in cs], dtype=np.int64),
                 *(np.array(tab.column(n).to_pylist(), dtype=np.float64)
                   for n in ("open", "high", "low", "close", "volume", "buy_volume",
                             "sell_volume")))
        )  # fmt: skip
    ones, thirties = store_bars
    agg, _ = aggregate(ones, THIRTY)
    n = len(agg)
    assert n >= 3
    for name in ("t", "o", "h", "low", "c", "v", "buy", "sell"):
        assert np.allclose(getattr(agg, name), getattr(thirties, name)[:n]), name


class FakeClient:
    def __init__(self, fail_first: bool = False) -> None:
        self.days: list[date] = []
        self.fail_first = fail_first

    def trades(self, instrument: str, start: datetime, end: datetime) -> Iterator[Trade]:
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("busy")
        self.days.append(start.date())
        for t in TRADES:
            yield Trade(t.time + (start - MIDNIGHT), t.price, t.amount, t.side, t.trade_id,
                        t.off_book, t.seq)  # fmt: skip


def test_the_1s_download_is_resumable_and_fills_missing_30s_days(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    store.write_table(DERIBIT_PERP, THIRTY, candles_table(day_candles(TRADES, DAY)))
    client, waits = FakeClient(fail_first=True), []
    first, last = date(2026, 12, 17), date(2026, 12, 19)
    n = rebuild_seconds(store, client, first, last, sleep=waits.append)  # type: ignore[arg-type]
    assert n == 3 and waits == [5.0] and client.days == [first, DAY, last]
    assert store.days(DERIBIT_PERP_1S, ONE_S) == [first, DAY, last]
    assert store.days(DERIBIT_PERP, THIRTY) == [first, DAY, last]  # the missing 30 s days too
    sec = store.load_seconds(DERIBIT_PERP_1S, MIDNIGHT, MIDNIGHT + timedelta(days=1))
    assert list(sec.t - sec.t[0]) == [0, 1, 2, 3] and list(sec.low) == [99.5, 99.5, 99.5, 101.5]
    again = FakeClient()
    assert rebuild_seconds(store, again, first, date(2026, 12, 20)) == 1  # type: ignore[arg-type]
    assert again.days == [date(2026, 12, 20)]
    path = store.day_dir(DERIBIT_PERP_1S, ONE_S, DAY) / "part.parquet"
    assert "source=deribit-perp-1s/interval=1s/date=2026-12-18" in str(path) and path.exists()


def raw_trade(sec: float, price: float, seq: int, direction: str = "buy") -> dict[str, Any]:
    ms = int((MIDNIGHT + timedelta(seconds=sec)).timestamp() * 1000)
    return {"timestamp": ms, "price": price, "amount": 10.0, "direction": direction,
            "trade_id": f"BTC-{seq}", "trade_seq": seq}  # fmt: skip


def test_the_live_recorders_raw_trades_make_1s_bars(tmp_path: Path) -> None:
    """Trades channel only, a repeated trade kept once, the day's last trade received after
    midnight kept, the next day's left out, and the sequence gap reported."""
    channel = "trades.BTC-PERPETUAL.100ms"

    def msg(at_sec: float, data: Any, ch: str = channel) -> RawMessage:
        return RawMessage(MIDNIGHT + timedelta(seconds=at_sec), ch, json.dumps(data))

    end = 86_400.0
    FlowStore(tmp_path).write_raw("BTC-PERPETUAL", [
        msg(0.2, [raw_trade(0.1, 100.0, 1), raw_trade(0.15, 101.0, 2, "sell")]),
        msg(0.3, {"type": "snapshot", "bids": [], "asks": []}, "book.BTC-PERPETUAL.100ms"),
        msg(5.0, [raw_trade(0.15, 101.0, 2, "sell")]),  # repeated after a reconnect
        msg(2.1, [raw_trade(2.0, 99.0, 5)]),  # seq 3 and 4 never arrived
        msg(end + 0.1, [raw_trade(end - 0.05, 98.0, 6)]),  # the day's, filed the next day
        msg(end + 0.2, [raw_trade(end + 0.1, 97.0, 7)]),  # the next day's
    ])  # fmt: skip
    trades = live_day_trades(tmp_path, DAY)
    assert [t.seq for t in trades] == [1, 2, 5, 6]
    assert missing_trades(trades) == 2
    store = ResearchStore(tmp_path / "research")
    [done] = live_seconds(store, tmp_path, DAY, DAY + timedelta(days=1))[:1]
    assert (done.trades, done.missing, done.seconds) == (4, 2, 86_400)
    sec = store.load_seconds(DERIBIT_PERP_1S_LIVE, MIDNIGHT, MIDNIGHT + timedelta(days=1))
    assert sec.o[0] == 100.0 and sec.low[0] == 100.0 and sec.c[0] == 101.0 and sec.c[-1] == 98.0
    assert store.days(DERIBIT_PERP_1S, ONE_S) == []  # never mixed with the history's


def test_the_public_client_is_polite(monkeypatch: pytest.MonkeyPatch) -> None:
    """A generic User-Agent, requests spaced by `min_interval`, a 429 waited out and retried."""
    seen: list[str] = []
    too_many = {"error": {"code": 10028, "message": "too_many_requests"}}
    answers = [httpx.Response(429, headers={"Retry-After": "2"}),
               httpx.Response(400, json=too_many)]  # fmt: skip

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["user-agent"])
        if answers:
            return answers.pop(0)
        return httpx.Response(200, json={"result": {"trades": [], "has_more": False}})

    sleeps: list[float] = []
    clock = iter(float(x) for x in range(100))
    api = DeribitPublic(
        "https://test",
        httpx.Client(transport=httpx.MockTransport(handler), headers={"User-Agent": USER_AGENT}),
        history_url="https://history.test", min_interval=5.0, sleep=sleeps.append,
        clock=lambda: next(clock),
    )  # fmt: skip
    assert list(api.trades("BTC-PERPETUAL", MIDNIGHT, MIDNIGHT + THIRTY)) == []
    assert len(seen) == 3 and set(seen) == {USER_AGENT}
    assert 2.0 in sleeps and 2.0**1 in sleeps  # Retry-After, then the doubling wait
    assert any(s > 0 for s in sleeps if s not in (2.0,))  # the spacing between requests
    assert "adl" not in USER_AGENT.lower() and "daytrade" not in USER_AGENT.lower()
