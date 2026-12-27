"""#327: why the live trades fill 1 slice, and the variants toward 5. The replay's new options
(the slip refusal, the slip as a share, the build surviving a close between the ranges, adds in
favour until X1) are off by default and replay as before; on hand-made bars each changes what
it should. The blocker tally names what stopped the next slice."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import slice_building as sb
from agentic_daytrade_lab.research.playbook_replay import (
    BLOCK_DCA,
    BLOCK_GATE,
    BLOCK_SLIP,
    BLOCK_STOP,
    BLOCK_ZONE,
    HourlyWalls,
    Replay,
    ReplayConfig,
    blocker,
    research_build,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading import entries
from tests.research_bars import START, Row, bars
from tests.test_research_owner_variants import breakout, dip, fills
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

OOS = START + timedelta(days=1)


def run(b: Bars, config: ReplayConfig | None = None) -> ReplayRun:
    source = HourlyWalls([walls_row(START)], timedelta(hours=6))
    return Replay(series_of(b), source, DVOL_T, DVOL, config).run()


def _dip_rows() -> tuple[list[Row], float]:
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    return rows, price


def gapped(gap: float = 5.0) -> Bars:
    """The dip into the put range (close 45,550), then a rise in which every 30 s bar opens `gap`
    above the last close: a buy stop at a close is passed before its order arrives."""
    rows, price = _dip_rows()
    for _ in range(60):
        o = price + gap
        price += 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    return bars(rows)


def jump() -> Bars:
    """The dip, two bars of +90 to 45,730 (beyond the zone's edge, 45,682, short of the call
    range) and flat there: the trade holds E1 and the price waits beyond the edge."""
    rows, price = _dip_rows()
    for _ in range(2):
        o = price
        price += 90
        rows.append((o, price, o, price, 1.0))
    for i in range(60):
        rows.append((price, price + 1, price - 1, price + (0.5 if i % 2 else -0.5), 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    return bars(rows)


# --- the defaults ---------------------------------------------------------------------------------


def test_the_options_are_off_by_default() -> None:
    cfg = ReplayConfig()
    assert not cfg.slip_refusal and cfg.slip_latency_s == 1 and cfg.slip_pct is None
    assert not cfg.between_keeps_build and not cfg.favour_until_x1
    assert cfg.changed() == {} and ps.config_name(cfg) == "baseline"


@pytest.mark.parametrize("bars_", [dip(), dip(1e6, 0.6), breakout(), gapped(), jump()])
def test_the_defaults_replay_as_today(bars_: Bars) -> None:
    """Every new default spelled out replays fill for fill."""
    base = fills(run(bars_))
    spelled = ReplayConfig(slip_refusal=False, slip_latency_s=1, slip_pct=None,
                           between_keeps_build=False, favour_until_x1=False)  # fmt: skip
    assert fills(run(bars_, spelled)) == base


def test_the_options_validate() -> None:
    with pytest.raises(ValueError, match="slip_latency_s"):
        ReplayConfig(slip_latency_s=0)
    with pytest.raises(ValueError, match="slip_latency_s"):
        ReplayConfig(slip_latency_s=30)
    with pytest.raises(ValueError, match="slip_pct"):
        ReplayConfig(slip_pct=0.0)


# --- the blocker tally ----------------------------------------------------------------------------


def _event(kind: str, reason: str, **data: Any) -> entries.Event:
    return entries.Event(START, 1, "buy", kind, reason, None, data)


def test_blocker_names_each_no_slice_line() -> None:
    no = entries.NO_SLICE
    assert blocker(_event(no, "30 s close 1 not below ... (DCA): x")) == BLOCK_DCA
    zone = "30 s close 1 outside the range and its edge [1, 2]: x"
    assert blocker(_event(no, zone)) == BLOCK_ZONE
    assert blocker(_event(no, "30 s close 1 at or beyond the trade's stop 0: x")) == BLOCK_STOP
    assert blocker(_event(no, "30 s close 1; flow gate no-go: decayed")) == BLOCK_GATE
    assert blocker(_event(entries.REFUSED, "x; refused by C2", rule="C2")) == "refused by C2"
    assert blocker(_event(entries.SLICE, "a stop-limit")) is None
    assert blocker(_event(entries.MOVED, "moved")) is None


def test_the_tally_splits_before_and_after_e1() -> None:
    """The breakout: E1 fills at the dip, the rise's closes are above it (the DCA order) and then
    beyond the zone's edge; nothing blocked the first slice."""
    [t] = run(breakout()).trades
    assert len(t.entries) == 1 and t.blocks_first == {}
    assert t.blocks_next[BLOCK_DCA] > 0 and t.blocks_next[BLOCK_ZONE] > 0
    assert BLOCK_SLIP not in t.blocks_next


def test_the_report_says_what_blocked_the_next_slice() -> None:
    out = run(breakout())
    lines, side = sb.report(out, OOS)
    text = "\n".join(lines)
    assert "**What blocked the next slice (#327)**" in text
    assert f"| {BLOCK_DCA} | 0 | " in text
    assert side["five_slices"] == 0 and side["five_share"] == 0
    assert side["build_end_details"] == {"5-minute decision: close between the wall ranges": 1}
    per_build = side["builds_blocked"]
    assert isinstance(per_build, dict) and per_build[BLOCK_DCA] == [1, 1]
    five = sb.report(run(dip()), OOS)[1]
    assert five["five_slices"] == 1 and five["five_share"] == 100


def test_end_detail() -> None:
    assert sb.end_detail("5-minute decision: close between the wall ranges") == (
        "5-minute decision: close between the wall ranges"
    )
    assert sb.end_detail("5-minute decision: negative gamma: no buys at Put 1 (45,500)") == (
        "5-minute decision: negative gamma, no buys"
    )
    assert sb.end_detail("5-minute decision: close inside Call 1 (46,500), positive gamma") == (
        "5-minute decision: the other side's signal"
    )
    assert sb.end_detail("stopped out: a protective stop fired") == "stopped out"
    assert sb.end_detail("") == "not ended (the trade closed first)"


# --- the slip refusal -----------------------------------------------------------------------------


def test_the_slip_refusal_refuses_a_slice_passed_beyond_its_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each bar opens 5 USD above the close: beyond the 2 USD slip, every slice is refused (the
    replay without the refusal leaves the stop working, and the gaps never fill it either).
    The scenario is the 2 USD slip of #327's day: PRD v3.41 (2026-12-27) made the bot's 10."""
    monkeypatch.setattr(
        entries,
        "DEFAULT_SETTINGS",
        entries.DEFAULT_SETTINGS.model_copy(update={"limit_offset_ticks": 4}),
    )
    [t0] = run(gapped()).trades
    [t1] = run(gapped(), ReplayConfig(slip_refusal=True)).trades
    assert not t0.entries and BLOCK_SLIP not in t0.blocks_first
    assert not t1.entries and t1.blocks_first[BLOCK_SLIP] > 0


def test_a_wider_slip_fills_what_the_2_usd_slip_refuses() -> None:
    """B: a slip of 0.1 % (45 USD) takes the gapped open: the slice fills at it plus a tick, as
    a late limit when the refusal is modelled."""
    [t] = run(gapped(), ReplayConfig(slip_pct=0.001)).filled
    assert t.entries[0].price == 45_555.5
    [t2] = run(gapped(), ReplayConfig(slip_pct=0.001, slip_refusal=True)).filled
    assert t2.entries[0].price == 45_555.5 and t2.slip_late == 1


def test_the_slip_refusal_leaves_an_unpassed_slice() -> None:
    """The dip's slices are placed at closes the next open equals: passed within the slip (late
    limits), so every fill is as before."""
    base = run(dip())
    out = run(dip(), ReplayConfig(slip_refusal=True))
    assert fills(out) == fills(base)
    assert out.filled[0].slip_late == len(out.filled[0].entries)


def test_the_slip_pct_sets_the_limit() -> None:
    replay = Replay(series_of(dip()), HourlyWalls([walls_row(START)], timedelta(hours=6)),
                    DVOL_T, DVOL, ReplayConfig(slip_pct=0.0004))  # fmt: skip
    assert replay._offset(50_000.0) == 20.0  # 0.04 % of 50,000
    assert replay._offset(1_000.0) == 10.0  # never under the bot's 20 ticks (PRD v3.41)
    assert replay._entry_settings(50_000.0) is replay._entry_settings(50_000.0)  # cached
    default = Replay(series_of(dip()), HourlyWalls([walls_row(START)], timedelta(hours=6)),
                     DVOL_T, DVOL)  # fmt: skip
    assert default._offset(50_000.0) == 10.0  # the bot's 20 ticks since PRD v3.41


def test_a_move_to_a_passed_trigger_is_skipped() -> None:
    b = gapped()
    replay = Replay(series_of(b), HourlyWalls([walls_row(START)], timedelta(hours=6)),
                    DVOL_T, DVOL, ReplayConfig(slip_refusal=True))  # fmt: skip
    k = 260  # in the rise: bar k+1 opens 5 above bar k's close
    last = float(b.o[k + 1])
    working = entries.Slice(1, last - 20, last - 18, 45_000.0, 10.0, START)
    build = entries.Build(1, "buy", START, 45_400.0, 45_600.0, None, pending=working)
    op: Any = SimpleNamespace(trade=SimpleNamespace(slip_moves=0, slip_late=0))
    tally: dict[str, int] = {}
    passed = replace(build, pending=replace(working, trigger=last - 1, limit=last + 1))
    assert replay._slip(op, working, passed, k, tally).pending == working
    assert op.trade.slip_moves == 1
    ahead = replace(build, pending=replace(working, trigger=last + 1, limit=last + 3))
    assert replay._slip(op, working, ahead, k, tally) == ahead  # not passed: moved
    new = replace(build, pending=replace(working, number=2, trigger=last - 3, limit=last - 1))
    refused = replay._slip(op, working, new, k, tally)
    assert refused.pending is None and refused.last_close is None
    assert tally == {BLOCK_SLIP: 1}


# --- C: the build survives a close between the ranges ---------------------------------------------


def test_the_build_survives_a_close_between_the_ranges() -> None:
    [t0] = run(breakout()).trades
    [t1] = run(breakout(), ReplayConfig(between_keeps_build=True)).trades
    assert t0.build_ended == "5-minute decision: close between the wall ranges"
    assert t1.build_ended.startswith("5-minute decision: close inside Call 1")  # the other side
    assert t1.blocks_next[BLOCK_ZONE] > t0.blocks_next[BLOCK_ZONE]


# --- D: adds in favour until X1 -------------------------------------------------------------------


def test_the_zone_reaches_x1_on_the_favour_side() -> None:
    build = entries.Build(1, "buy", START, 100.0, 110.0, None)
    research = research_build(build)
    assert research.zone == build.zone == (100.0, 115.0)
    assert replace(research, favour_to=130.0).zone == (100.0, 130.0)
    assert replace(research, favour_to=112.0).zone == (100.0, 115.0)  # never narrower
    sell = research_build(entries.Build(1, "sell", START, 100.0, 110.0, None))
    assert replace(sell, favour_to=80.0).zone == (80.0, 110.0)
    assert not research.both and research.beyond_previous_fill(120.0)  # no fill yet: E1


def test_adds_in_favour_until_x1() -> None:
    """The jump past the edge: both ways alone, the closes there are outside the zone; with D
    the build adds there (until C2's room is spent). D alone changes nothing (the DCA order)."""
    both = run(jump(), ReplayConfig(dca="both")).filled[0]
    d = run(jump(), ReplayConfig(dca="both", favour_until_x1=True)).filled[0]
    edge = 45_591.0 + 91.0
    build_prices = [e.price for e in both.entries if sb.slice_kind(e.label) == "build"]
    d_prices = [e.price for e in d.entries if sb.slice_kind(e.label) == "build"]
    assert all(p <= edge + 1 for p in build_prices)
    assert any(p > edge for p in d_prices)
    assert fills(run(jump(), ReplayConfig(favour_until_x1=True))) == fills(run(jump()))


# --- the CLI --------------------------------------------------------------------------------------


def test_the_cli_builds_the_variants() -> None:
    p = cli._parser()
    args = p.parse_args(["playbook-replay", "--single", "--pullback-live", "--slip-refusal",
                         "--dca", "both", "--slip-pct", "0.0002", "--between-keeps-build",
                         "--favour-until-x1"])  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg.slip_refusal and cfg.slip_pct == 0.0002 and cfg.dca == "both"
    assert cfg.between_keeps_build and cfg.favour_until_x1 and cfg.pullback
    assert cfg.name == (
        "pullback slices live + DCA both ways + the slip refusal modelled (#327) + slip 0.02% "
        "(#327 B) + the build survives a close between the ranges (#327 C) + adds in favour "
        "until X1 (#327 D)"
    )
    lat = cli.single_config(p.parse_args(["playbook-replay", "--single", "--slip-refusal",
                                          "--slip-latency-s", "3"]))  # fmt: skip
    assert lat.slip_latency_s == 3 and "the last price 3 s after the close" in lat.name
    assert cli.main(["playbook-replay", "--slip-refusal"]) == 2  # needs --single
