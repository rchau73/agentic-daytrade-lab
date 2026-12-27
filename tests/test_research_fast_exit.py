"""#309, the fast exit for slices that don't move: the 1 s bars with their flow, the rule (A no
progress, B opposing flow, C a tight stop until progress), the replay's switches (off by default:
the replay is unchanged, the 1 s bars loaded or not) and the study's bookkeeping. Hand-made bars,
no network."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import fast_exit as fe
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import (
    HourlyWalls,
    Replay,
    ReplayConfig,
    Series,
    flow_row,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.second_flow import (
    NO_PROGRESS,
    OPPOSING_FLOW,
    TIGHT_STOP,
    DaySeconds,
    FastRule,
    SecondFlow,
    SlicePath,
    due,
    fill_second,
    net_flow,
    second_path,
    tight_level,
)
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading.entries import flow_gate
from tests.research_bars import START, bars
from tests.test_live_candle_entry import seconds_for
from tests.test_research_owner_variants import breakout, dip, fills, two_calls
from tests.test_research_playbook_replay import DVOL, DVOL_T, walls_row

Row = tuple[float, float, float, float, float]
T0 = int(START.timestamp())


def seconds_of(b: Bars, net: dict[int, float] | None = None) -> DaySeconds:
    """1 s bars consistent with each 30 s bar of `b` (`seconds_for`), no aggression but `net`:
    epoch second -> net USD bought (negative: sold)."""
    s = seconds_for(b)
    buy = np.zeros(len(s))
    sell = np.zeros(len(s))
    for t, x in (net or {}).items():
        i = int(t - s.t[0])
        buy[i], sell[i] = max(x, 0.0), max(-x, 0.0)
    return DaySeconds(s.t, s.o, s.h, s.low, s.c, buy, sell)


def stall(buy: float = 0.6) -> Bars:
    """2 h flat at 45,700, a dip to 45,550 (the first slice fills at 45,550.5 in the next bar),
    then 30 minutes flat at 45,549-45,550 and 3 h flat: a slice that never moves its way. Each
    bar `buy` of its volume bought (the gate is go for a buy)."""
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    rows.append((price, price + 10, price - 1, price, 1.0))
    rows += [(price - 1, price, price - 2, price - 1, 1.0)] * 60
    rows += [(price, price + 2, price - 2, price, 1.0)] * 360
    return bars(rows, buy=[buy] * len(rows))


def run(b: Bars, config: ReplayConfig | None = None, sec: DaySeconds | None = None,
        row: object = None) -> ReplayRun:  # fmt: skip
    flow = SecondFlow.of(sec) if sec is not None else None
    s = Series.of(b, np.isfinite(b.buy), None, flow)
    walls = HourlyWalls([row or walls_row(START)], timedelta(hours=6))  # type: ignore[list-item]
    return Replay(s, walls, DVOL_T, DVOL, config).run()


def first_slice(out: ReplayRun) -> list[tuple[object, ...]]:
    trade = out.filled[0]
    label = trade.entries[0].label
    return [f for f in fills(out) if f[8] == label]


# --- the defaults -------------------------------------------------------------------------------


def test_the_fast_exit_is_off_by_default() -> None:
    cfg = ReplayConfig()
    assert not cfg.fast_rule.on
    assert not any(k.startswith("fast") for k in cfg.changed())
    for bad in (
        {"fast_no_progress_s": 0},
        {"fast_flow_usd": 0.0},
        {"fast_tight_bp": -1.0},
        {"fast_flow_window_s": 0},
    ):
        with pytest.raises(ValueError):
            ReplayConfig(**bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("make", [stall, breakout, dip])
def test_the_default_replays_as_before_with_the_1s_bars_loaded(make: object) -> None:
    b = make()  # type: ignore[operator]
    plain = run(b)
    loaded = run(b, sec=seconds_of(b))
    assert fills(loaded) == fills(plain)
    assert loaded.counts == plain.counts
    assert all(not t.fast_exits for t in loaded.trades)


def test_options_that_cannot_fire_replay_as_the_defaults() -> None:
    """A with x = 0 bp (any slice has moved >= 0), B above any flow, C wider than any move."""
    b = stall()
    sec = seconds_of(b)
    plain = fills(run(b, sec=sec))
    for cfg in (
        ReplayConfig(fast_no_progress_s=60, fast_no_progress_bp=-1e9),
        ReplayConfig(fast_flow_usd=1e12),
        ReplayConfig(fast_tight_bp=5_000.0),
    ):
        assert fills(run(b, cfg, sec)) == plain


# --- the 1 s bars and their flow --------------------------------------------------------------


def test_a_window_with_a_missing_second_is_missing() -> None:
    b = stall()
    sec = seconds_of(b)
    flow = SecondFlow.of(sec)
    w = flow.window(T0 + 100, T0 + 160)
    assert w is not None and len(w) == 60 and int(w.t[0]) == T0 + 100
    keep = np.ones(len(sec), dtype=bool)
    keep[130] = False  # one second gone
    holed = SecondFlow.of(DaySeconds(*(x[keep] for x in sec._arrays())))
    assert holed.window(T0 + 100, T0 + 160) is None
    assert holed.window(T0 + 131, T0 + 160) is not None
    assert holed.candle(T0 + 120) is None and holed.candle(T0 + 150) is not None


def test_the_days_are_read_once_and_the_cache_is_bounded() -> None:
    days = {}
    reads: list[object] = []

    def read(day: object) -> DaySeconds | None:
        reads.append(day)
        return days.get(day)

    flow = SecondFlow(read, cache_days=2)  # type: ignore[arg-type]
    d0 = START.date()
    for _ in range(3):
        flow.window(T0, T0 + 10)
    assert reads == [d0]
    flow.window(T0 + 86_400, T0 + 86_410)
    flow.window(T0 + 2 * 86_400, T0 + 2 * 86_400 + 10)
    flow.window(T0, T0 + 10)  # evicted: read again
    assert len(reads) == 4 and flow.reads == 4


def test_the_net_flow_is_the_meters() -> None:
    """The decayed net at a second's end is `entries.flow_gate`'s on 1 s rows (15 s half-life,
    up to 150 s back), in USD."""
    rng = np.random.default_rng(3)
    n = 400
    buy, sell = rng.uniform(0, 1e5, n), rng.uniform(0, 1e5, n)
    warm = 150
    net = net_flow(buy, sell, warm)
    for i in (0, 7, 100, n - warm - 1):
        end = datetime.fromtimestamp(T0 + warm + i + 1, tz=UTC)
        rows = [
            flow_row(datetime.fromtimestamp(T0 + j + 1, tz=UTC), float(buy[j]), float(sell[j]))
            for j in range(warm + i + 1)
        ]
        gate = flow_gate(rows, "buy", end)
        assert net[i] == pytest.approx(gate.net, rel=1e-9)


def test_the_fill_second_is_the_first_to_reach_the_trigger() -> None:
    h = [100.0, 100.5, 101.0, 102.0]
    lo = [99.0, 99.5, 100.0, 101.0]
    assert fill_second(h, lo, 1, 101.5, 0.5) == 2  # the trigger 101.0
    lows = [101.0, 100.6, 99.4, 99.0]
    assert fill_second(h, lows, -1, 99.0, 0.5) == 2  # a sell: the low reaches its 99.5
    assert fill_second(h, lo, 1, 200.0, 0.5) == 29  # never: the bar's last second


def test_the_path_reads_the_flow_before_the_fill() -> None:
    b = stall()
    t = T0 + 300
    sec = seconds_of(b, {t - 10: -200_000.0})  # sold 10 s before the path starts
    path = second_path(SecondFlow.of(sec), t, 60, 30)
    assert path is not None and path.seconds and len(path) == 60
    assert int(path.end[0]) == t + 1
    assert path.net_buy[0] == pytest.approx(-200_000 * 2 ** (-10 / 15))  # its end 10 s before
    assert np.isnan(path.net_buy[30:]).all()


# --- the rule -----------------------------------------------------------------------------------


def path_of(prices: list[float], net: list[float] | None = None, start: int = 0) -> SlicePath:
    """1 s bars ending at start + 1, + 2...: each second's close the price, its high and low the
    move from the second before."""
    p = np.array(prices)
    o = np.concatenate(([p[0]], p[:-1]))
    return SlicePath(
        np.arange(len(p)) + start + 1, o, np.maximum(o, p), np.minimum(o, p), p,
        np.array(net if net is not None else [0.0] * len(p)), True,
    )  # fmt: skip


def test_a_fires_at_n_seconds_without_progress() -> None:
    price = 50_000.0
    flat = path_of([price + 5] * 120)  # 1 bp of MFE
    rule = FastRule(no_progress_s=60, no_progress_bp=5.0)
    d = due(flat, 0, 1, price, rule, 0.5)
    assert d is not None and d.kind == NO_PROGRESS and d.end == 60
    assert d.price == price + 5 - 0.5
    moved = path_of([price + 5] * 30 + [price + 30] + [price] * 89)  # 6 bp at 31 s
    assert due(moved, 0, 1, price, rule, 0.5) is None
    late = path_of([price] * 60 + [price + 30] * 60)  # the move comes after N
    assert due(late, 0, 1, price, rule, 0.5) is not None
    short = path_of([price - 5] * 120)
    d = due(short, 0, -1, price, rule, 0.5)
    assert d is not None and d.price == price - 5 + 0.5


def test_b_fires_on_flow_against_inside_its_window() -> None:
    price = 50_000.0
    net = [0.0] * 50 + [-160_000.0] + [0.0] * 200
    p = path_of([price] * len(net), net)
    d = due(p, 0, 1, price, FastRule(flow_usd=150_000), 0.5)
    assert d is not None and d.kind == OPPOSING_FLOW and d.end == 51
    assert due(p, 0, 1, price, FastRule(flow_usd=250_000), 0.5) is None
    assert due(p, 0, -1, price, FastRule(flow_usd=150_000), 0.5) is None  # for a short: with it
    late = path_of([price] * 251, [0.0] * 130 + [-300_000.0] + [0.0] * 120)
    assert due(late, 0, 1, price, FastRule(flow_usd=150_000), 0.5) is None  # after 120 s
    unknown = path_of([price] * 60, [float("nan")] * 60)
    assert due(unknown, 0, 1, price, FastRule(flow_usd=1.0), 0.5) is None


def test_c_is_a_tight_stop_until_the_mfe_releases_it() -> None:
    price = 50_000.0
    rule = FastRule(tight_bp=8.0, release_bp=10.0)
    stop = tight_level(price, 1, 8.0, 0.5)
    assert stop == 49_960.0
    down = path_of([price - 10, price - 30, price - 45, price - 20])
    d = due(down, 0, 1, price, rule, 0.5)
    assert d is not None and d.kind == TIGHT_STOP and d.end == 3 and d.price == stop - 0.5
    released = path_of([price + 60, price - 45])  # 12 bp up first: the bot's stop alone
    assert due(released, 0, 1, price, rule, 0.5) is None
    same_bar = path_of([price + 60])  # one bar up 12 bp and down 8 bp: the stop first
    gap = SlicePath(same_bar.end, np.array([price]), np.array([price + 60]),
                    np.array([price - 45]), np.array([price + 60]), np.zeros(1), True)  # fmt: skip
    assert due(gap, 0, 1, price, rule, 0.5) is not None
    one = np.ones(1)
    gapped = SlicePath(one, one * (price - 100), one * (price - 100), one * (price - 120),
                       one * (price - 110), np.zeros(1), True)  # fmt: skip
    d = due(gapped, 0, 1, price, rule, 0.5)
    assert d is not None and d.price == price - 100 - 0.5  # the open past the stop
    assert tight_level(price, -1, 8.0, 0.5) == 50_040.0


def test_in_one_bar_c_comes_before_a() -> None:
    price = 50_000.0
    p = path_of([price] * 59 + [price - 45])
    d = due(p, 0, 1, price, FastRule(no_progress_s=60, tight_bp=8.0), 0.5)
    assert d is not None and d.kind == TIGHT_STOP and d.end == 60


# --- the replay ---------------------------------------------------------------------------------


def test_a_closes_a_slice_that_does_not_move() -> None:
    b = stall()
    sec = seconds_of(b)
    cfg = ReplayConfig(fast_no_progress_s=60, fast_no_progress_bp=5.0)
    out = run(b, cfg, sec)
    entry, exit_ = first_slice(out)[:2]
    assert entry[3] == "entry" and entry[4] == 45_550.5
    assert exit_[3] == "fast exit" and exit_[7] == NO_PROGRESS
    when = exit_[2]
    assert isinstance(when, datetime)
    # the fill's second is the bar's first (its open reaches the trigger): 60 s after its end
    assert when == entry[2] - timedelta(seconds=30) + timedelta(seconds=61)  # type: ignore[operator]
    end = int(when.timestamp())
    assert exit_[4] == float(sec.c[end - 1 - int(sec.t[0])]) - 0.5
    trade = out.filled[0]
    assert trade.fast_exits.get(NO_PROGRESS, 0) >= 1
    assert trade.fast_exits_btc == pytest.approx(
        sum(f.pnl_btc for f in trade.fills if f.kind == "fast exit")
    )
    assert trade.ended.startswith("fast exit") or trade.build_ended.startswith("fast exit")
    assert out.counts["fast exit: slices on the 1 s path"] >= 1
    rows = ps.slice_results(out.filled)
    assert any(r.stopped for r in rows)  # a fast exit counts as stopped for the owner's table


def test_b_closes_a_slice_on_opposing_flow() -> None:
    b = stall()
    base = run(b, None, seconds_of(b))
    entry = base.filled[0].entries[0]
    hit = int(entry.time.timestamp()) + 20  # sold 20 s after the fill's bar
    out = run(b, ReplayConfig(fast_flow_usd=150_000), seconds_of(b, {hit: -400_000.0}))
    exit_ = first_slice(out)[1]
    assert exit_[3] == "fast exit" and exit_[7] == OPPOSING_FLOW
    assert exit_[2] == datetime.fromtimestamp(hit + 1, tz=UTC)


def test_a_slice_with_a_missing_second_is_read_on_30s_bars() -> None:
    b = stall()
    sec = seconds_of(b)
    base = run(b, None, sec)
    start = int(base.filled[0].entries[0].time.timestamp())
    keep = sec.t != start + 10  # a second missing in the slice's first minute
    holed = DaySeconds(*(x[keep] for x in sec._arrays()))
    cfg = ReplayConfig(fast_no_progress_s=60, fast_no_progress_bp=5.0)
    out = run(b, cfg, holed)
    assert out.counts["fast exit: slices on the 30 s path (a second missing)"] >= 1
    exit_ = first_slice(out)[1]
    assert exit_[3] == "fast exit" and exit_[7] == f"{NO_PROGRESS} (30 s)"
    when = exit_[2]
    assert isinstance(when, datetime) and int(when.timestamp()) % 30 == 0  # at a 30 s close
    assert when == datetime.fromtimestamp(start + 60, tz=UTC)  # two closes after the fill's bar


def test_without_aggression_the_slice_is_on_30s_bars_and_b_cannot_fire() -> None:
    b = stall()
    spot = replace(b, buy=np.full(len(b), np.nan), sell=np.full(len(b), np.nan))
    out = run(spot, ReplayConfig(fast_flow_usd=1.0, fast_no_progress_s=60), seconds_of(b))
    kinds = {k for t in out.filled for k in t.fast_exits}
    assert kinds and all(k.endswith("(30 s)") for k in kinds)
    assert not any(k.startswith(OPPOSING_FLOW) for k in kinds)


def test_c_fires_inside_the_fills_bar_at_the_next_bar() -> None:
    """A tight stop of 1 bp is reached in the fill's own bar (after the fill's second): booked
    at its second and price when the replay reaches the next bar."""
    b = stall()
    sec = seconds_of(b)
    out = run(b, ReplayConfig(fast_tight_bp=0.2, fast_release_bp=50.0), sec)
    entry, exit_ = first_slice(out)[:2]
    assert exit_[3] == "fast exit" and exit_[7] == TIGHT_STOP
    assert entry[2] - timedelta(seconds=30) < exit_[2] <= entry[2]  # type: ignore[operator]
    assert exit_[4] == tight_level(45_550.5, 1, 0.2, 0.5) - 0.5


def test_the_cli_builds_each_rule() -> None:
    base = ["playbook-replay", "--single"]
    args = cli._parser().parse_args(
        [*base, "--fast-no-progress-s", "60", "--fast-no-progress-bp", "3"]
    )
    cfg = cli.single_config(args)
    assert cfg.fast_no_progress_s == 60 and cfg.fast_no_progress_bp == 3.0
    assert cfg.name == "fast exit A: MFE < 3 bp at 60 s"
    args = cli._parser().parse_args([*base, "--fast-flow-usd", "250000"])
    assert cli.single_config(args).name == "fast exit B: flow against ≥ 250,000 USD in 120 s"
    args = cli._parser().parse_args([*base, "--fast-tight-bp", "8", "--fast-release-bp", "5"])
    assert cli.single_config(args).name == "fast exit C: stop 8 bp until MFE ≥ 5 bp"
    assert cli._variant_flags(cli._parser().parse_args(["playbook-replay", "--fast-tight-bp", "8"]))
    assert not cli._variant_flags(cli._parser().parse_args(["playbook-replay"]))


def test_the_report_tallies_the_fast_exits() -> None:
    b = stall()
    out = run(b, ReplayConfig(fast_no_progress_s=60), seconds_of(b))
    text, _ = ps.render_single(out, START.date(), START.date())
    assert "Slices closed by the fast exit (#309):" in text and NO_PROGRESS in text


# --- the study ----------------------------------------------------------------------------------


def test_the_variants_and_the_grid() -> None:
    assert len(fe.grid()) == 18  # A 12, B 2, C 4; D follows from A and B
    assert fe.variant("baseline") == replace(ReplayConfig(), name="baseline")
    a = fe.variant("A-60-5")
    assert a.fast_no_progress_s == 60 and a.fast_no_progress_bp == 5.0
    d = fe.variant("D-30-3-250000")
    assert d.fast_no_progress_s == 30 and d.fast_flow_usd == 250_000.0
    c = fe.variant("C-12-10")
    assert c.fast_tight_bp == 12.0 and c.fast_release_bp == 10.0
    with pytest.raises(ValueError):
        fe.variant("E-1")


def test_a_cached_run_reads_back_the_same(tmp_path: Path) -> None:
    b = stall()
    out = run(b, fe.variant("A-60-5"), seconds_of(b))
    path = fe.cache_path(tmp_path, "A-60-5", "in")
    fe.save_run(out, "A-60-5", path)
    back = fe.load_run(path)
    assert fills(back) == fills(out)
    assert [t.fast_exits for t in back.trades] == [t.fast_exits for t in out.trades]
    assert [d.b_btc for d in back.days] == [d.b_btc for d in out.days]
    assert back.config.name == out.config.name or back.config.fast_no_progress_s == 60


def test_the_runs_go_in_order_and_the_choice_reads_in_sample_only(tmp_path: Path) -> None:
    b = stall()
    base = run(b, None, seconds_of(b))
    assert fe.pending(tmp_path) == ("baseline", "in")
    fe.save_run(base, "baseline", fe.cache_path(tmp_path, "baseline", "in"))
    assert fe.pending(tmp_path) == ("baseline", "out")
    fe.save_run(base, "baseline", fe.cache_path(tmp_path, "baseline", "out"))
    assert fe.pending(tmp_path) == ("A-30-3", "in")
    assert fe.chosen({"baseline": base}) is None  # n < 100: nothing is chosen
    assert fe.d_variant({}) is None


def test_the_difference_and_the_cut_winners() -> None:
    b = stall()
    sec = seconds_of(b)
    base = run(b, None, sec)
    fast = run(b, ReplayConfig(fast_no_progress_s=60), sec)
    c = fe.cut(fast.filled, base.filled)
    assert c.fast == sum(sum(t.fast_exits.values()) for t in fast.filled)
    assert c.matched <= c.fast and c.winners + c.losers == c.matched
    d = fe.diff(base.filled, base.filled)
    assert d.paired[0] == pytest.approx(0.0) or np.isnan(d.paired[0])
    row = fe.grid_row("A", fast, base)
    assert row.startswith("| A | ") and row.count("|") == 12


def test_step_1_reads_each_slice_first_two_minutes() -> None:
    b = stall()
    sec = seconds_of(b)
    base = run(b, None, sec)
    series = Series.of(b, np.isfinite(b.buy))
    events = fe.slice_events(base.filled, series, SecondFlow.of(sec))
    assert events and all(e.seconds for e in events)
    e = events[0]
    assert e.mfe[30] <= e.mfe[60] <= e.mfe[120]
    assert e.mae[30] <= e.mae[120]
    assert e.mfe[60] < 5  # the stall: no progress
    no_flow = fe.slice_events(base.filled, series, None)
    assert all(not x.seconds for x in no_flow)  # the 30 s bars
    lines, side = fe.study_tables(events)
    assert side["slices"] == len(events)
    assert any("after 60 s with MFE < 5 bp" in x for x in lines)


def test_the_owner_table_has_the_owners_row() -> None:
    b = two_calls(START)
    out = run(breakout(), None, None, b)
    lines = fe.owner_table(out.filled, None, None)
    assert "Owner, 24/12" in lines[2] and "-53.5, 0.8" in lines[2]
