"""The first-exit-target study (the owner, 2026-12-28): the replay's options are off by default
and replay as today; the variants replay on hand-made bars; the figures classify the trades;
the study caches each variant's run (resumable) and writes the report with a verdict."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.research import first_exit_target as fe
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import (
    DayBook,
    Fill,
    HourlyWalls,
    Replay,
    ReplayConfig,
    ReplayTrade,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars, ResearchStore
from agentic_daytrade_lab.trading import exits
from tests.research_bars import START
from tests.test_research_five_slices import gapped, jump
from tests.test_research_owner_variants import breakout, dip, fills
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

SCENARIOS = [dip(), dip(1e6, 0.6), breakout(), gapped(), jump()]


def run(b: Bars, config: ReplayConfig | None = None) -> ReplayRun:
    source = HourlyWalls([walls_row(START)], timedelta(hours=6))
    return Replay(series_of(b), source, DVOL_T, DVOL, config).run()


# --- the options ----------------------------------------------------------------------------------


def test_the_options_are_off_by_default_and_reach_the_exits() -> None:
    cfg = ReplayConfig()
    assert (cfg.first_exit_target, cfg.first_exit_scope, cfg.first_exit_front_atr) == (
        "ladder", "far", 0.0,
    )  # fmt: skip
    assert cfg.changed() == {} and ps.config_name(cfg) == "baseline"
    rep = Replay(series_of(dip()), HourlyWalls([], timedelta(hours=1)), DVOL_T, DVOL,
                 fe.config("BAND-F-all"))  # fmt: skip
    s = rep.exit_settings
    got = (s.first_exit_target, s.first_exit_scope, s.first_exit_front_atr)
    assert got == ("band", "all", 0.25)
    assert Replay(series_of(dip()), HourlyWalls([], timedelta(hours=1)), DVOL_T, DVOL
                  ).exit_settings.first_exit_target == "ladder"  # fmt: skip


@pytest.mark.parametrize("bars_", SCENARIOS)
def test_the_defaults_replay_as_today(bars_: Bars) -> None:
    """The ladder with the other two options set replays fill for fill (they are inert)."""
    base = fills(run(bars_))
    inert = ReplayConfig(first_exit_target="ladder", first_exit_scope="all",
                         first_exit_front_atr=0.25)  # fmt: skip
    assert fills(run(bars_, inert)) == base
    assert fills(run(bars_, fe.config("BASE"))) == fills(run(bars_, fe.LIVE))


@pytest.mark.parametrize("vid", [v.vid for v in fe.VARIANTS])
@pytest.mark.parametrize("bars_", SCENARIOS[:3])
def test_every_variant_replays(vid: str, bars_: Bars) -> None:
    out = run(bars_, fe.config(vid))
    for t in out.filled:
        assert t.fills[0].kind == "entry"


def test_band_all_moves_the_dip_s_first_exit_nearer_than_x1() -> None:
    """The dip's long takes its first exit at X1 today; BAND-all rests it at a VWAP band before
    X1, and the exits after it are the ladder's."""

    def first_step(out: ReplayRun) -> tuple[str, float]:
        step = next(f for t in out.filled for f in t.fills if f.kind == "step 1")
        return step.levels, step.price

    base, band = run(dip(), fe.config("BASE")), run(dip(), fe.config("BAND-all"))
    assert first_step(base)[0] == "X1"
    levels, price = first_step(band)
    assert levels.startswith("VWAP") and price < first_step(base)[1]
    assert first_step(run(dip(), fe.config("BAND"))) == first_step(base)  # X1: not "far"


def test_the_options_validate() -> None:
    with pytest.raises(ValueError, match="first_exit_front_atr"):
        ReplayConfig(first_exit_front_atr=-0.1)
    with pytest.raises(ValueError, match="per_slice"):
        ReplayConfig(exits="steps_v3_23", first_exit_target="edge")
    with pytest.raises(ValueError, match="unknown variant"):
        fe.config("EDGE-X")


def test_the_variants_are_named() -> None:
    assert fe.config("BASE").name.startswith("BASE: ")
    assert "entry range's far edge (past X1-X3, 0.25 x ATR earlier)" in fe.config("EDGE-F").name
    assert "nearest VWAP band (every first exit)" in fe.config("BAND-all").name


# --- the figures ----------------------------------------------------------------------------------

T = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def trade(n: int, kinds: list[tuple[str, str]], pnl: float, at: datetime = T) -> ReplayTrade:
    """A sell entered at 48,639.4 with `kinds` [(kind, levels)] after it, `pnl` BTC in all."""
    t = ReplayTrade(n, "sell", at, "close inside", "", "POSITIVE/PINNING", 1, 48_500.0, None,
                    48_354.5, 48_645.5, 48_776.5, "", True, at)  # fmt: skip
    t.fills.append(Fill(at, "entry", 48_639.4, 1_000.0, -0.00001, 0.00001, "", f"{n}-1"))
    for i, (kind, levels) in enumerate(kinds, start=1):
        t.fills.append(Fill(at + timedelta(minutes=i), kind, 48_400.0, 1_000.0,
                            pnl / len(kinds), 0.0, levels, f"{n}-1"))  # fmt: skip
    t.closed_at = at + timedelta(minutes=len(kinds) + 1)
    return t


def a_run(trades: list[ReplayTrade], vid: str = "BASE") -> ReplayRun:
    day = int(T.timestamp()) // 86400
    days = [DayBook(day, 2_000.0, 0.04, 50.0, 1.0), DayBook(day + 1, 2_000.0, 0.04, 50.0, 1.0)]
    return ReplayRun(fe.config(vid), trades, days, [], {})


def test_the_figures_classify_the_first_exit_and_the_stops() -> None:
    ts = [
        trade(1, [("step 1", exits.EDGE), ("stop", "")], 0.0002),  # first exit, then BE stop
        trade(2, [("stop", "")], -0.0003),  # full risk
        trade(3, [("step 1", "X5-edge"), ("step 2", "X5-wall")], 0.0004),
        trade(4, [("step 1", exits.band_name(-2))], 0.0001),
    ]
    f = fe.figures(a_run(ts))
    assert f is not None and f.n == 4
    assert f.first_exit == 0.75 and f.moved == 0.5
    assert fe.moved(trade(5, [("step 1", exits.band_name(1))], 0.0001))  # "+" joins levels
    assert f.be_stopped == 0.25 and f.full_risk == 0.25
    assert f.net_btc == pytest.approx(0.0004 - 4 * 0.00001)
    assert f.win == 0.75
    assert f.dd_b == pytest.approx((0.0003 + 0.00001) / 0.04)


def test_the_paired_difference_counts_a_day_with_no_trade_as_zero() -> None:
    base = a_run([trade(1, [("stop", "")], -0.0004)])
    better = a_run([trade(1, [("step 1", exits.EDGE)], 0.0004)], "EDGE")
    p = fe.paired(better, base)
    assert p.days == 2
    assert p.mean_b == pytest.approx((0.0008 / 0.04) / 2)


def test_a_small_sample_gets_iterate() -> None:
    base = a_run([trade(1, [("stop", "")], -0.0004)])
    f = fe.figures(base)
    assert fe.verdict(f, fe.paired(base, base), f).startswith("ITERATE: 1 trades")


def test_the_verdict_rules() -> None:
    many = [trade(i, [("step 1", exits.EDGE)], 0.0004) for i in range(120)]
    f = fe.figures(a_run(many))
    assert f is not None
    worse = fe.Paired(30, -0.01, (-0.02, -0.001), -0.07)
    unclear = fe.Paired(30, 0.01, (-0.001, 0.02), 0.07)
    clear = fe.Paired(30, 0.01, (0.001, 0.02), 0.07)
    base = fe.Figures(**{**f.__dict__, "oos_bp": -10.0, "oos_n": 50})
    good = fe.Figures(**{**f.__dict__, "oos_bp": 5.0, "oos_n": 50})
    assert fe.verdict(good, worse, base).startswith("REJECT")
    assert fe.verdict(good, unclear, base).startswith("ITERATE")
    assert fe.verdict(good, clear, base).startswith("PROPOSE") is (good.bp_ci[0] > 0)
    neg = fe.Figures(**{**good.__dict__, "bp_ci": (-3.0, 1.0)})
    assert fe.verdict(neg, clear, base).startswith("CHALLENGER IN PAPER")
    assert fe.verdict(fe.Figures(**{**good.__dict__, "oos_bp": -20.0}), clear, base).startswith(
        "ITERATE"
    )


# --- the study: cached, resumable, the report ---------------------------------------------------


def test_the_study_caches_each_variant_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replayed: list[str] = []

    def fake_load(store: ResearchStore, first: date, last: date) -> Any:
        return type("I", (), {"chains": [object()]})()

    def fake_replay(inputs: Any, cfg: ReplayConfig, **_: Any) -> tuple[ReplayRun, dict]:
        vid = cfg.name.split(":", 1)[0]
        replayed.append(vid)
        won = cfg.first_exit_target != "ladder"
        return a_run([trade(1, [("step 1", exits.EDGE) if won else ("stop", "")],
                            0.0004 if won else -0.0004)], vid), {}  # fmt: skip

    monkeypatch.setattr(fe.ps, "load", fake_load)
    monkeypatch.setattr(fe.ps, "replay", fake_replay)
    report, cache = tmp_path / "first-exit-target.md", tmp_path / "cache"
    report.write_text("# The prose\n\nkept\n")
    said: list[str] = []
    first = last = date(2026, 12, 18)
    code = fe.study(ResearchStore(tmp_path), first, last, report, cache, ("EDGE",),
                    say=said.append)  # fmt: skip
    assert code == 0 and replayed == ["BASE", "EDGE"]
    assert "2 of 2 variants to replay over 1 days" in said[0]
    assert sorted(p.name for p in cache.iterdir()) == [
        "BASE-2026-12-18-2026-12-18.json", "EDGE-2026-12-18-2026-12-18.json",
    ]  # fmt: skip
    text = report.read_text()
    assert text.startswith("# The prose\n\nkept\n")
    assert "<!-- first-exit-target:2026-12-18:2026-12-18:start -->" in text
    assert "Variants tried: **2**" in text and "| EDGE | 2 |" in text and "ITERATE" in text
    side = json.loads((tmp_path / "first-exit-target-2026-12-18-2026-12-18.json").read_text())
    assert side["variants"]["EDGE"]["verdict"].startswith("ITERATE")
    # resumed: both cached, nothing replays; a new variant replays alone
    assert fe.study(ResearchStore(tmp_path), first, last, report, cache, ("EDGE", "BAND"),
                    say=said.append) == 0  # fmt: skip
    assert replayed == ["BASE", "EDGE", "BAND"]
    assert fe.study(ResearchStore(tmp_path), first, last, None, cache, ("BAND-F",),
                    report_only=True, say=said.append) == 1  # fmt: skip


def test_the_estimate() -> None:
    assert fe.estimate_s(0, 74) == 0
    assert fe.estimate_s(9, 74) == pytest.approx(fe.LOAD_SECONDS + 9 * 74 * fe.SECONDS_PER_DAY)
