"""The replay's variants from the owner's manual trades of 2026-12-24 (11:31-12:38 BRT): buys just
above Put 2 in negative gamma on the flow, re-entries with a wider stop, the last exit ridden to
the next wall range. Each is off by default; on hand-made bars and walls each changes what it
should, and the defaults replay as before."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import (
    NEGATIVE_GAMMA_FLOW,
    V3_37_REENTRIES,
    HourlyWalls,
    Replay,
    ReplayConfig,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading import exits, reentry
from agentic_daytrade_lab.trading.reentry import EMA9, ReentrySettings, State
from tests.research_bars import START, bars
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

Row = tuple[float, float, float, float, float]
DIP_CLOSE = START + timedelta(minutes=125)  # the 5-minute close inside the put range


def two_calls(at: datetime, regime: str = POSITIVE) -> WallRow:
    """Put 1 at 45,500 as `walls_row`, Call 1 at 46,000 (X5 of a buy at the put) and Call 2 at
    46,500, the range after X5's: 46,407 - 46,593."""
    c1 = RankedWall(1, 46_000.0, 46_000.0 * 0.998, 46_000.0 * 1.002)
    c2 = RankedWall(2, 46_500.0, 46_500.0 * 0.998, 46_500.0 * 1.002)
    return replace(walls_row(at, regime), call_walls=[c1, c2], call_wall=c1.strike,
                   call_low=c1.low, call_high=c1.high)  # fmt: skip


def run(b: Bars, row: WallRow, config: ReplayConfig | None = None) -> ReplayRun:
    return Replay(series_of(b), HourlyWalls([row], timedelta(hours=6)), DVOL_T, DVOL,
                  config).run()  # fmt: skip


def fills(out: ReplayRun) -> list[tuple[object, ...]]:
    return [
        (t.number, t.ended, f.time, f.kind, f.price, f.usd, f.pnl_btc, f.levels, f.label)
        for t in out.trades
        for f in t.fills
    ]


def dip(volume: float = 1.0, buy: float | None = None, rise: int = 60) -> Bars:
    """2 h flat at 45,700, a 5-minute dip into the put range (close 45,550), 5 minutes there,
    a rise of `rise` x 10 and flat. `buy`: each bar's share bought (None: no aggressor side)."""
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, volume)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, volume))
    rows += [(price, price + 1, price - 1, price, volume)] * 10
    for _ in range(rise):
        o, price = price, price + 10
        rows.append((o, price, o, price, volume))
    rows += [(price, price + 2, price - 2, price, volume)] * 240
    return bars(rows, buy=None if buy is None else [buy * volume] * len(rows))


def breakout(rise: int = 120) -> Bars:
    """The dip, then a straight rise through the put range's top: one slice and the breakout
    add (two slices, no runner), on past Call 1 (X5) into Call 2."""
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(rise):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    return bars(rows)


# --- the defaults -------------------------------------------------------------------------------


def test_the_variants_are_off_by_default() -> None:
    cfg = ReplayConfig()
    assert cfg.negative_gamma_buys == "off" and cfg.negative_gamma_min_net_usd == 150_000.0
    assert cfg.reentry_min_stop_points is None and cfg.runner_to_next_range is False
    assert cfg.changed() == {}
    assert ps.config_name(cfg) == "baseline"


@pytest.mark.parametrize("regime", [POSITIVE, NEGATIVE])
def test_options_that_cannot_fire_replay_as_the_defaults(regime: str) -> None:
    """Positive gamma has no block to lift, re-entries off take no floor, and with one call range
    there is no range after X5's: each option alone leaves every fill as it was."""
    b = dip(1e6, 0.6)
    base = run(b, walls_row(START, regime))
    for cfg in (
        ReplayConfig(negative_gamma_buys="flow") if regime == POSITIVE else None,
        ReplayConfig(reentries="off", reentry_min_stop_points=50.0),
        ReplayConfig(reentries="v3.30", reentry_min_stop_points=50.0),
        ReplayConfig(runner_to_next_range=True),
    ):
        if cfg is None:
            continue
        ref = run(b, walls_row(START, regime), replace(ReplayConfig(), reentries=cfg.reentries))
        assert fills(run(b, walls_row(START, regime), cfg)) == fills(ref)
    assert base.trades or regime == NEGATIVE


# --- 1. negative-gamma buys on the flow --------------------------------------------------------


def test_negative_gamma_buys_on_the_flow() -> None:
    """The bot's rule: no buy at the put range in negative gamma. With "flow" the same close is
    a buy when the gate is go with ≥ 150,000 USD of net buying (here 266,602), and not when the
    threshold is above it or the bars have no aggressor side."""
    b = dip(1e6, 0.6)
    off = run(b, walls_row(START, NEGATIVE))
    assert not [t for t in off.filled if t.direction == "buy"]
    assert not [d for d in off.decisions if d.time == DIP_CLOSE]  # "nothing" is not recorded

    on = run(b, walls_row(START, NEGATIVE), ReplayConfig(negative_gamma_buys="flow"))
    [t, *_] = on.filled
    assert t.direction == "buy" and t.decided_at == DIP_CLOSE and t.negative_gamma_flow
    assert t.rule == "close inside" and NEGATIVE_GAMMA_FLOW in t.reason and "266,602" in t.reason
    assert t.regime == NEGATIVE and t.rank == 1
    assert [d for d in on.decisions if d.time == DIP_CLOSE and d.opened]

    high = ReplayConfig(negative_gamma_buys="flow", negative_gamma_min_net_usd=300_000.0)
    assert not [x for x in run(b, walls_row(START, NEGATIVE), high).filled if x.direction == "buy"]
    selling = dip(1e6, 0.4)  # the gate is no-go: net selling
    flow = ReplayConfig(negative_gamma_buys="flow")
    assert not [x for x in run(selling, walls_row(START, NEGATIVE), flow).filled
                if x.direction == "buy"]  # fmt: skip
    spot = dip(1e6, None)  # no aggressor side: the flow is unknown, the block stands
    assert not [x for x in run(spot, walls_row(START, NEGATIVE), flow).filled
                if x.direction == "buy"]  # fmt: skip


def test_a_negative_gamma_rejection_is_lifted_as_a_rejection() -> None:
    """The close that comes back above the put range after touching it ("rejected at its edge")
    is lifted too, with its rule."""
    b = dip(1e6, 0.6)
    out = run(b, walls_row(START, NEGATIVE), ReplayConfig(negative_gamma_buys="flow"))
    lifted = [d for d in out.decisions if NEGATIVE_GAMMA_FLOW in d.reason]
    assert any("rejected at its edge" in d.reason and d.rule == "rejection" for d in lifted)
    assert all(d.action == "look to buy" for d in lifted)


# --- 2. the re-entries' stop floor -------------------------------------------------------------


def fire_reentries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every 5-minute close of the open trade arms a re-entry (the detector is tested in
    `tests/test_reentry_v331.py`; here the stop)."""

    def fake(state: State, ind, i: int, direction: str, **kw: object):  # type: ignore[no-untyped-def]
        settings = kw["settings"]
        assert isinstance(settings, ReentrySettings)
        if not settings.enabled or int(kw["open_slices"]) + int(kw["working"]) >= 5:  # type: ignore[call-overload]
            return state, reentry.Check(None, "no", ("x",))
        c = ind.candles[i]
        on_30s = settings.rules == "v3.31"
        stop = reentry.reentry_stop("buy", c.high, c.low, 0.5)
        signal = reentry.Signal("buy", EMA9, c.close - 5, c.end, c.open, c.high, c.low, c.close,
                                66.0, stop, "test", on_30s=on_30s)  # fmt: skip
        return state, reentry.Check(signal, "test")

    monkeypatch.setattr(reentry, "assess", fake)


def stall() -> Bars:
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(30):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 40
    for _ in range(40):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    return bars(rows)


def test_the_reentry_stop_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    """v3.31's stop is one tick beyond the 30 s bar (a few points); with the floor each
    re-entry's stop is at least 50 points below its trigger (the fill is a tick above it).
    v3.38: on v3.37's 1-tick stop (`V3_37_REENTRIES`); U1's own 25 bp floor is wider."""
    fire_reentries(monkeypatch)
    b = stall()
    row = walls_row(START)
    base = run(b, row, ReplayConfig(reentries="v3.31", **V3_37_REENTRIES))
    near = [(t, label) for t in base.filled for label in t.re_stops]
    assert near
    gaps = []
    for t, label in near:
        entry = next(f for f in t.fills if f.label == label and f.kind == "entry")
        gaps.append(entry.price - t.re_stops[label])
    assert min(gaps) < 50, "the bot's 30 s stop is nearer than the floor"
    assert sum(t.re_widened for t in base.filled) == 0

    wide = run(
        b, row, ReplayConfig(reentries="v3.31", reentry_min_stop_points=50.0, **V3_37_REENTRIES)
    )
    labels = [(t, label) for t in wide.filled for label in t.re_stops]
    assert labels
    for t, label in labels:
        entry = next(f for f in t.fills if f.label == label and f.kind == "entry")
        assert entry.price - t.re_stops[label] >= 50.0
        assert t.re_stops[label] % 0.5 == 0  # on the tick
    assert sum(t.re_widened for t in wide.filled) >= 1
    assert [t.re_stops for t in wide.filled] != [t.re_stops for t in base.filled]
    # the trade's first slices keep the bot's stop: only the re-entries move
    assert [t.stop for t in wide.filled][:1] == [t.stop for t in base.filled][:1]


# --- 3. the last exit to the next range --------------------------------------------------------


def test_the_last_exit_rides_to_the_next_range() -> None:
    """A two-slice trade (the breakout add, no runner): the bot's last exit rests at X5's far
    edge (Call 1's top, 46,092); with the variant at the near edge of the range after it (Call 2's
    bottom, 46,407), where it fills on the rise."""
    b = breakout()
    add = ReplayConfig(breakout_add=True)  # v3.35 (2026-12-27): the add is off by default
    base = run(b, two_calls(START), add)
    [t0, *_] = base.filled
    assert len(t0.entries) == 2 and t0.runner_goal is None
    assert max(f.price for f in t0.fills if f.levels == "X5") == pytest.approx(46_092.0)

    on = run(b, two_calls(START), replace(add, runner_to_next_range=True))
    [t1, *_] = on.filled
    goal = 46_500.0 * 0.998
    assert t1.runner_goal == pytest.approx(goal)
    last = [f for f in t1.fills if f.levels == "X5"]
    assert last and last[-1].price == pytest.approx(goal)
    assert t1.pnl_btc > t0.pnl_btc  # the same rise, ridden further
    # the earlier exits are the bot's
    assert [f.price for f in t1.fills if f.levels != "X5"] == [
        f.price for f in t0.fills if f.levels != "X5"
    ]


def test_no_range_after_x5_keeps_the_bots_x5() -> None:
    b = breakout()
    assert fills(run(b, walls_row(START), ReplayConfig(runner_to_next_range=True))) == fills(
        run(b, walls_row(START))
    )


def test_x5s_30_second_exception_keeps_the_slice_riding(monkeypatch: pytest.MonkeyPatch) -> None:
    """X5's 30 s signal closes every slice but the runner; with the variant the slice whose
    exit rides to the next range is kept as the runner is (a 1-slice-open trade is left alone)."""
    real = exits.x5_signal

    def always(candles, x5, side):  # type: ignore[no-untyped-def]
        last = candles[-1].close
        return last if x5[0] <= last <= x5[1] else real(candles, x5, side)

    monkeypatch.setattr(exits, "x5_signal", always)
    b = breakout()
    base = run(b, two_calls(START))
    on = run(b, two_calls(START), ReplayConfig(runner_to_next_range=True))
    goal = 46_500.0 * 0.998
    [t0, *_] = base.filled
    [t1, *_] = on.filled
    assert all(f.price < goal for f in t0.fills if f.kind.startswith("step"))
    assert any(f.price == pytest.approx(goal) for f in t1.fills if f.levels == "X5")


# --- the CLI and the report --------------------------------------------------------------------


def test_the_cli_builds_each_config() -> None:
    p = cli._parser()
    base = cli.single_config(p.parse_args(["playbook-replay", "--single"]))
    assert base == replace(ReplayConfig(), name="baseline")
    args = p.parse_args(
        ["playbook-replay", "--single", "--negative-gamma-buys", "flow",
         "--reentry-min-stop-points", "50", "--runner-to-next-range",
         "--first", "2026-10-07", "--last", "2026-12-19"]
    )  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg.negative_gamma_buys == "flow" and cfg.negative_gamma_min_net_usd == 150_000.0
    assert cfg.reentry_min_stop_points == 50.0 and cfg.runner_to_next_range
    assert cfg.name == (
        "negative-gamma buys on flow ≥ 150,000 USD + re-entry stop ≥ 50 points + last exit to "
        "the next range"
    )
    assert cli.main(["playbook-replay", "--runner-to-next-range"]) == 2  # needs --single


def test_the_report_has_the_config_block(tmp_path: Path) -> None:
    cfg = ReplayConfig(negative_gamma_buys="flow")
    cfg = replace(cfg, name=ps.config_name(cfg))
    out = run(dip(1e6, 0.6), walls_row(START, NEGATIVE), cfg)
    first, last = START.date(), START.date()
    text, sidecar = ps.render_single(out, first, last)
    assert f"Config: **{cfg.name}**" in text
    assert "| negative_gamma_buys | **`flow`** |" in text
    assert "| runner_to_next_range | `False` |" in text
    assert "Negative-gamma buys opened on the flow: 1 trades" in text
    assert sidecar["config"] == {"name": cfg.name, "negative_gamma_buys": "flow"}
    assert sidecar["negative_gamma_trades"] == 1
    assert sidecar["slices"]["slices"] == sum(len(t.entries) for t in out.filled)
    report = tmp_path / "owner-variants.md"
    ps.write_single(report, text, "k1")
    ps.write_single(report, "other", "k2")
    ps.write_single(report, text + "\nagain", "k1")
    doc = report.read_text()
    assert doc.count("<!-- k1:start -->") == 1 and "again" in doc and "other" in doc


def test_slice_figures() -> None:
    """Points on the trade's side from the USD-weighted exit, held minutes, stopped or not."""
    on = ReplayConfig(runner_to_next_range=True, breakout_add=True)  # v3.35: the add switched on
    out = run(breakout(), two_calls(START), on)
    results = ps.slice_results(out.filled)
    assert len(results) == sum(len(t.entries) for t in out.filled)
    t = out.filled[0]
    add = next(r for r in results if r.label == f"{t.number}-add")
    entry = next(f for f in t.entries if f.label == add.label)
    assert add.points == pytest.approx(46_500.0 * 0.998 - entry.price)
    assert add.minutes > 0 and not add.stopped
    summary = ps.slice_summary(results)
    assert summary["slices"] == len(results)
    assert np.isfinite(summary["win_median_points"])
