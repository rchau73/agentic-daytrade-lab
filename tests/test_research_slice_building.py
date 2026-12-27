"""#304: the slice-building variants of the replay (A: the breakout add keeps the build open and
favour adds; B: pullback slices live; D: the gate over the 30 s close; E: the DCA both ways; the
slice cap) and the study's figures. Each option is off by default and the defaults replay as
before; on hand-made bars each changes what it should."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_replay as pr
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import slice_building as sb
from agentic_daytrade_lab.research.playbook_replay import (
    HourlyWalls,
    Replay,
    ReplayConfig,
    both_ways,
    favour_touch,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading import entries
from tests.research_bars import START
from tests.test_research_owner_variants import breakout, dip, fills
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

ADD = ReplayConfig(breakout_add=True)  # v3.35 (2026-12-27): the add is off by default; #304 had it
A = replace(ADD, breakout_ends_build=False, favour_adds=True, slice_cap=3)
OOS = datetime(2026, 11, 26, tzinfo=UTC)


def run(b: Bars, config: ReplayConfig | None = None) -> ReplayRun:
    source = HourlyWalls([walls_row(START)], timedelta(hours=6))
    return Replay(series_of(b), source, DVOL_T, DVOL, config).run()


# --- the defaults -------------------------------------------------------------------------------


def test_the_options_are_off_by_default() -> None:
    cfg = ReplayConfig()
    assert cfg.slice_cap is None and cfg.breakout_ends_build and not cfg.favour_adds
    assert cfg.dca == "against" and cfg.gate_window == "decayed" and not cfg.pullback
    assert cfg.changed() == {} and ps.config_name(cfg) == "baseline"


@pytest.mark.parametrize("bars_", [dip(), dip(1e6, 0.6), breakout()])
def test_the_defaults_replay_as_today(bars_: Bars) -> None:
    """Every default spelled out replays fill for fill, and a cap of 5 (C2's) changes nothing."""
    base = fills(run(bars_))
    spelled = ReplayConfig(slice_cap=None, breakout_ends_build=True, favour_adds=False,
                           dca="against", gate_window="decayed")  # fmt: skip
    assert fills(run(bars_, spelled)) == base
    assert fills(run(bars_, ReplayConfig(slice_cap=5))) == base


def test_the_breakout_add_ends_the_build_by_default() -> None:
    # v3.35 (2026-12-27): with the add switched on, it still ends the build by default
    [t] = run(breakout(), ADD).filled
    assert t.add == "filled" and t.build_ended == "breakout add: the build ends"


def test_favour_adds_need_the_closed_bar_entry() -> None:
    with pytest.raises(ValueError, match="favour_adds"):
        ReplayConfig(favour_adds=True, entry_model="live_candle")
    with pytest.raises(ValueError, match="slice_cap"):
        ReplayConfig(slice_cap=0)


# --- A: the breakout add keeps the build open, favour adds ---------------------------------------


def test_the_breakout_add_can_keep_the_build_open() -> None:
    # v3.35 (2026-12-27): the add switched on, as #304 ran it
    [t] = run(breakout(), replace(ADD, breakout_ends_build=False)).filled
    assert t.add == "filled"
    assert t.build_ended != "breakout add: the build ends"


def test_favour_touch() -> None:
    at = START
    c = Candle(at, timedelta(minutes=5), 100.0, 104.0, 97.0, 103.0, 1.0, 1.0, 1)
    assert favour_touch("buy", c, 98.0, 96.0) == ("EMA 9", 98.0)  # low 97 <= 98 < close 103
    assert favour_touch("buy", c, 95.0, 97.0) == ("SMA 20", 97.0)  # EMA 9 not touched
    assert favour_touch("buy", c, 103.5, 90.0) is None  # closed below EMA 9, SMA 20 untouched
    s = Candle(at, timedelta(minutes=5), 100.0, 103.0, 96.0, 97.0, 1.0, 1.0, 1)
    assert favour_touch("sell", s, 102.0, 104.0) == ("EMA 9", 102.0)
    assert favour_touch("sell", s, 96.5, 105.0) is None  # closed above EMA 9, SMA 20 untouched


def test_favour_adds_build_up_to_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every 5-minute close of the rise reads as a touch: favour adds fill as 30 s stop entries
    with their own stop, no time stop, and the trade stops at 3 slices."""

    def touch(direction, candle, ema9, sma20):  # type: ignore[no-untyped-def]
        return ("EMA 9", candle.close)

    monkeypatch.setattr(pr, "favour_touch", touch)
    off = run(breakout(240), replace(ADD, breakout_ends_build=False, slice_cap=3))  # v3.35: ADD
    on = run(breakout(240), A)
    assert not any(t.fa_signals for t in off.filled)
    [t, *_] = on.filled
    assert t.fa_signals >= 1 and t.fa_fills >= 1 and t.fa_stops
    assert len(t.entries) == 3
    label = next(iter(t.fa_stops))
    fill = next(f for f in t.entries if f.label == label)
    assert fill.price > t.fa_stops[label]  # a buy's own stop under its fill
    assert not [f for f in t.fills if f.label == label and f.kind == "time stop"]
    assert all(len(x.entries) <= 3 for x in on.filled)


# --- the slice cap --------------------------------------------------------------------------------


def test_a_cap_of_one_refuses_the_breakout_add() -> None:
    out = run(breakout(), replace(ADD, slice_cap=1))  # v3.35 (2026-12-27): the add switched on
    [t] = out.filled
    assert len(t.entries) == 1 and t.add == "refused"
    assert out.counts["slice cap: breakout adds not placed"] == 1


# --- E: the DCA both ways -------------------------------------------------------------------------


def test_both_ways_lifts_only_the_dca_order() -> None:
    e1 = entries.Slice(1, 105.0, 106.0, 95.0, 10.0, START, 10.0)
    build = entries.Build(1, "buy", START, 100.0, 110.0, None, slices=(e1,))
    assert not build.beyond_previous_fill(106.0) and build.beyond_previous_fill(104.0)
    both = both_ways(build)
    assert both.beyond_previous_fill(106.0) and both.beyond_previous_fill(104.0)
    assert replace(both, last_close=1.0).beyond_previous_fill(106.0)  # `entries` keeps the class
    assert both.zone == build.zone and both.edge == build.edge


def test_the_dca_both_ways_adds_in_the_trades_favour() -> None:
    """The dip, then a straight rise: the bot's DCA waits for a close under E1 (none comes; the
    breakout add is the second slice); both ways, the rise's closes in the zone add slices above
    E1 up to the cap, and the add finds the cap reached."""
    # v3.35 (2026-12-27): the add switched on, as #304 ran it
    [t0] = run(breakout(), ADD).filled
    [t1] = run(breakout(), replace(ADD, dca="both", slice_cap=3)).filled
    assert [sb.slice_kind(e.label) for e in t0.entries] == ["build", "breakout add"]
    assert [sb.slice_kind(e.label) for e in t1.entries] == ["build"] * 3
    prices = [e.price for e in t1.entries]
    assert prices == sorted(prices) and prices[1] > prices[0]  # adds in the trade's favour
    assert t1.add in ("", "refused")


# --- D: the gate over the 30 s close --------------------------------------------------------------


def test_the_gate_over_the_30s_close_reads_the_closing_bar_alone() -> None:
    b = dip(1e6, 0.6)
    s = series_of(b)
    source = HourlyWalls([walls_row(START)], timedelta(hours=6))
    k = 300
    decayed = Replay(s, source, DVOL_T, DVOL).flow(k, "buy")
    close30 = Replay(s, source, DVOL_T, DVOL, ReplayConfig(gate_window="close30")).flow(k, "buy")
    assert len(decayed) == 6 and len(close30) == 1
    assert close30[0].end == decayed[-1].end
    assert close30[0].buy_volume == decayed[-1].buy_volume


# --- the study's figures --------------------------------------------------------------------------


def test_slice_kind() -> None:
    assert sb.slice_kind("123-1") == "build" and sb.slice_kind("123-4") == "build"
    assert sb.slice_kind("123-add") == "breakout add"
    assert sb.slice_kind("123-pb1") == "pullback slice"
    assert sb.slice_kind("123-re2") == "re-entry"
    assert sb.slice_kind("123-fa1") == "favour add"


def test_the_report_counts_the_slices_and_their_pnl() -> None:
    out = run(breakout(), ADD)  # v3.35 (2026-12-27): the add switched on, as #304 ran it
    [t] = out.filled
    lines, side = sb.report(out, OOS)
    text = "\n".join(lines)
    assert "**Slice building (#304)**" in text
    assert "Trades by slices entered (0 = no slice filled): " in text
    assert side["slice_counts"] == {"2": 1}
    assert side["build_ends"] == {"breakout add": 1}
    by_number = side["by_number"]
    assert isinstance(by_number, dict) and set(by_number) == {"E1", "E2"}
    xs = sb.slice_pnls(out.filled, OOS)
    assert sum(x.pnl_btc for x in xs) == pytest.approx(t.pnl_btc, abs=1e-12)
    assert [x.kind for x in xs] == ["build", "breakout add"]
    sizes = sb.size_split(out.filled)
    assert sizes["winners"].n + sizes["losers"].n == 1
    assert sizes["winners" if t.pnl_btc > 0 else "losers"].usd == pytest.approx(t.filled_usd)


def test_the_drawdown_in_b() -> None:
    out = run(breakout())
    [t] = out.filled
    net, dd = sb.drawdown_b(out, out.filled)
    b = out.days[0].b_btc
    assert net == pytest.approx(t.pnl_btc / b)
    assert dd == pytest.approx(max(0.0, -t.pnl_btc / b))
    assert np.isnan(sb.fee_share([])) and sb.counts([]) == {}


def test_render_single_carries_the_study() -> None:
    out = run(breakout(), ADD)  # v3.35 (2026-12-27): the add switched on, as #304 ran it
    text, side = ps.render_single(out, START.date(), START.date())
    assert "P&L by slice number, all days:" in text and "| E2 |" in text
    assert side["slice_building"]["slice_counts"] == {"2": 1}  # type: ignore[index]


def test_the_cli_builds_the_variants() -> None:
    p = cli._parser()
    # v3.35 (2026-12-27): A needs --breakout-add, off by default since
    args = p.parse_args(["playbook-replay", "--single", "--breakout-keeps-build",
                         "--favour-adds", "--slice-cap", "3", "--breakout-add"])  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg == replace(A, name=cfg.name)
    assert cfg.name == (
        "slice cap 3 + the breakout add keeps the build open + favour adds (EMA 9 / SMA 20 "
        "pullbacks, 30 s entry) + the breakout add"
    )
    b = cli.single_config(p.parse_args(["playbook-replay", "--single", "--pullback-live"]))
    assert b.pullback and b.name == "pullback slices live"
    d = cli.single_config(p.parse_args(["playbook-replay", "--single", "--gate-window",
                                        "close30"]))  # fmt: skip
    assert d.gate_window == "close30" and d.name == "flow gate over the 30 s close"
    e = cli.single_config(p.parse_args(["playbook-replay", "--single", "--dca", "both",
                                        "--slice-cap", "3"]))  # fmt: skip
    assert e.dca == "both" and e.slice_cap == 3
    assert cli.main(["playbook-replay", "--dca", "both"]) == 2  # needs --single
