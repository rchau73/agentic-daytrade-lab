"""The owner's question of 2026-12-26 ("run the replay with the maker exit"): two research
switches on the first exit's "pays the fees" test (`ExitSettings.exit_fee`, `fee_scope`). The
switches move the threshold as the arithmetic says, and the replay's fee accounting charges a
resting exit as maker. Since PRD v3.35 (2026-12-27) variant D is the default; each variant here
is built on v3.34's rule (`V3_34`), so the scenarios are unchanged."""

from dataclasses import replace
from datetime import timedelta

import pytest

from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_replay as rp
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import HourlyWalls, Replay, ReplayConfig
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.exits import (
    DEFAULT_EXIT_SETTINGS,
    ExitSettings,
    Position,
    Slice,
    exit_fees,
    pays_fees,
    round_trip_fees,
)
from tests.research_bars import START
from tests.test_exits import V3_34, market, plan, position
from tests.test_research_owner_variants import breakout, fills, run, two_calls
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

# v3.35 (2026-12-27): the variants on v3.34's rule, as the study ran them
MAKER = replace(V3_34, exit_fee="maker")
SLICE = replace(V3_34, fee_scope="slice")
BOTH = replace(V3_34, exit_fee="maker", fee_scope="slice")
WALLS = HourlyWalls([walls_row(START)], timedelta(hours=6))


def two_slices(entry: float = 40_000.0, side: exits.Side = "long") -> Position:
    stop = entry - 200 if side == "long" else entry + 200
    return Position(
        side=side,
        slices=tuple(Slice(f"adl-run-1-{i}", entry, 1_000.0, 1_000.0, stop) for i in (1, 2)),
    )


def test_the_defaults_are_section_6_as_written() -> None:
    # v3.35 (2026-12-27): the defaults are D; v3.34's §6 is V3_34, its fees the round trip
    assert DEFAULT_EXIT_SETTINGS.exit_fee == "maker"
    assert DEFAULT_EXIT_SETTINGS.fee_scope == "slice"
    for n in (1, 2, 3, 5):
        p = position(n=n)
        for price in (40_010.0, 40_080.0, 40_200.5, 41_000.0):
            assert exit_fees(p, p.slices[0], price, V3_34) == round_trip_fees(p, price)
    # the replay's settings are the bot's but for the replay's own fee quote
    replay = Replay(series_of(breakout()), WALLS, DVOL_T, DVOL)
    # but the wall ladder (PRD v3.42): the replay keeps X5 until a study replays it
    assert replay.exit_settings == replace(
        DEFAULT_EXIT_SETTINGS, taker_fee=0.0005, wall_ladder=False
    )


@pytest.mark.parametrize(
    ("settings", "threshold"),
    [
        (V3_34, 40_080.08),  # both slices' round trip, taker: ~ 2 x 0.1 % (v3.35: V3_34)
        (MAKER, 40_040.04),  # both entries' taker fee, the exit free: ~ 2 x 0.05 %
        (SLICE, 40_040.02),  # the slice's own round trip, taker: ~ 0.1 %
        (BOTH, 40_020.01),  # the slice's own entry fee: ~ 0.05 %
    ],
)
def test_each_switch_moves_the_two_slice_threshold(
    settings: ExitSettings, threshold: float
) -> None:
    p = two_slices()
    assert not pays_fees(p, p.slices[0], threshold - 0.05, settings)
    assert pays_fees(p, p.slices[0], threshold + 0.05, settings)


def test_a_short_mirrors_the_switches() -> None:
    p = two_slices(44_000.0, "short")
    # a maker exit: the slice must gain the two entries' taker fees, 44,000 x (1 - 0.001)
    assert not pays_fees(p, p.slices[0], 43_956.05, MAKER)
    assert pays_fees(p, p.slices[0], 43_955.95, MAKER)
    assert not pays_fees(p, p.slices[0], 43_955.95, V3_34)  # v3.35: v3.34's rule explicitly


def test_trade_5994416_the_sma_20_target_pays_with_either_switch() -> None:
    """26/12: 2 slices at 49,127.5; the SMA 20 at 49,216.8 was dropped (it needed >= 49,226)."""
    p = two_slices(49_127.5)
    s = p.slices[0]
    # v3.35 (2026-12-27): the rule of the day is V3_34; the default (D) takes the SMA 20
    assert not pays_fees(p, s, 49_216.8, V3_34)
    assert not pays_fees(p, s, 49_225.5, V3_34) and pays_fees(p, s, 49_226.0, V3_34)
    for settings in (MAKER, SLICE, BOTH, DEFAULT_EXIT_SETTINGS):
        assert pays_fees(p, s, 49_216.8, settings)


def test_the_maker_exit_moves_the_first_exit_nearer_in_the_plan() -> None:
    p = position(n=2)
    m = market(40_000.0, ema9=40_060.0, sma20=40_150.0)  # EMA 9 pays only a maker exit
    assert [x[1] for x in plan(p, m, V3_34)] == [("X2",), ("X5",)]  # v3.35: V3_34 explicitly
    with_maker = [(o.step, o.levels) for o in exits.resting_exits(p, m, MAKER)]
    assert with_maker == [(1, ("X1",)), (2, ("X5",))]


def test_a_slice_scope_counts_a_closed_slice_no_more() -> None:
    p = two_slices()
    closed = replace(p, slices=(p.slices[0], replace(p.slices[1], size=0.0)))
    assert exit_fees(closed, closed.slices[0], 40_100.0, SLICE) == pytest.approx(
        1_000.0 * 0.0005 * (1 / 40_000 + 1 / 40_100)
    )


def test_the_replay_passes_the_switches_and_the_default_replays_as_before() -> None:
    # v3.35 (2026-12-27): the defaults are D; the explicit config is the default's values
    for b, row in ((breakout(), two_calls(START)), (breakout(), walls_row(START))):
        explicit = ReplayConfig(exit_fee="maker", fee_scope="slice")
        assert fills(run(b, row, explicit)) == fills(run(b, row))
    cfg = rp.V3_34
    replay = Replay(series_of(breakout()), WALLS, DVOL_T, DVOL, cfg)
    assert replay.exit_settings.exit_fee == "taker"
    assert replay.exit_settings.fee_scope == "trade"
    assert replay.exit_settings.maker_fee == 0.0
    with pytest.raises(ValueError, match="per_slice"):
        ReplayConfig(exit_fee="taker", exits="steps_v3_23")


def test_the_replay_charges_resting_exits_as_maker_and_market_exits_as_taker() -> None:
    out = run(breakout(), two_calls(START))
    trades = out.filled
    assert trades
    seen = set()
    for t in trades:
        for x in t.fills:
            rate = x.fee_btc * x.price / x.usd
            if x.kind.startswith("step") and x.levels != "runner":
                assert rate in (0.0, pytest.approx(0.0005))  # maker at rest, taker at market
            else:
                assert rate == pytest.approx(0.0005)  # entries, stops, close-alls: taker
            seen.add((x.kind.split()[0], rate == 0.0))
    assert ("step", True) in seen  # a resting exit filled, at no fee


def test_the_cli_and_the_report_line() -> None:
    p = cli._parser()
    # v3.35 (2026-12-27): maker and slice are the defaults; the flags name v3.34's values
    args = p.parse_args(["playbook-replay", "--single", "--exit-fee", "taker", "--fee-scope",
                         "trade"])  # fmt: skip
    assert cli._variant_flags(args)
    cfg = cli.single_config(args)
    assert (cfg.exit_fee, cfg.fee_scope) == ("taker", "trade")
    assert cfg.name == "first exit pays fees with a taker exit + first exit pays its trade's fees"
    base = cli.single_config(p.parse_args(["playbook-replay", "--single"]))
    assert base.name == "baseline" and not cli._variant_flags(p.parse_args(["playbook-replay"]))
    out = run(breakout(), two_calls(START))
    text, sidecar = ps.render_single(out, START.date(), START.date())
    d = sidecar["fees"]
    assert d["trades"] == len(out.filled)
    assert d["fees_btc"] == pytest.approx(sum(t.fees_btc for t in out.filled))
    assert f"First exit filled in {d['first_exit_filled']} of {d['trades']} trades" in text
    assert d["exit_fills_maker"] + d["exit_fills_taker"] == sum(
        x.kind.startswith("step") for t in out.filled for x in t.fills
    )


def test_the_first_exit_distance_is_on_the_trades_side() -> None:
    out = run(breakout(), two_calls(START))
    for t in out.filled:
        d = ps.first_exit_bp(t)
        if 1 in t.steps:
            assert d is not None and d > 0  # a resting exit fills in the trade's favour
        else:
            assert d is None


# --- variant D and the gap between the wall ranges (the owner, 2026-12-26 20:15) -------------

D = replace(  # v3.35 (2026-12-27): D on v3.34's rule, as the study built it; the default now
    V3_34,
    exit_fee="maker",
    fee_scope="slice",
    first_exit_min_profit=0.0005,
    first_exit_levels=("X1", "X2"),
    breakout_add=False,
)


def test_d_needs_the_slices_entry_fee_and_a_minimal_profit() -> None:
    p = two_slices()
    # the slice's taker entry fee + 0.05 %: 40,000 / (1 - 0.001) = 40,040.04, for any n
    assert not pays_fees(p, p.slices[0], 40_039.99, D)
    assert pays_fees(p, p.slices[0], 40_040.1, D)
    big = position(n=5)
    assert pays_fees(big, big.slices[0], 40_040.1, D)
    assert not pays_fees(big, big.slices[0], 40_040.1, V3_34)  # v3.34's: ~ 5 x 0.1 %
    # v3.35: D is the default (v3.42 adds the wall ladder on top)
    assert replace(DEFAULT_EXIT_SETTINGS, version=D.version, wall_ladder=False) == D


def test_d_takes_the_first_exit_at_an_average_not_a_nearer_vwap() -> None:
    p = position(n=3)
    m = market(40_000.0, ema9=40_150.0, vwap=40_100.0)
    c = [o.levels for o in exits.resting_exits(p, m, BOTH)]
    assert c[0] == ("X3",)  # C: the nearest level paying
    d = [o.levels for o in exits.resting_exits(p, m, D)]
    assert d[0] == ("X1",) and d[-1] == ("X5",)


def test_the_new_switches_default_to_the_bots_rule() -> None:
    # v3.35 (2026-12-27): the bot's rule is D now
    assert DEFAULT_EXIT_SETTINGS.first_exit_min_profit == 0.0005
    assert DEFAULT_EXIT_SETTINGS.first_exit_levels == ("X1", "X2")
    cfg = ReplayConfig()
    assert cfg.min_gap_bp is None and cfg.first_exit_averages
    for b, row in ((breakout(), two_calls(START)), (breakout(), walls_row(START))):
        explicit = ReplayConfig(first_exit_min_profit=0.0005, first_exit_averages=True)
        assert fills(run(b, row, explicit)) == fills(run(b, row, ReplayConfig(min_gap_bp=None)))
        assert fills(run(b, row, explicit)) == fills(run(b, row))


def test_the_gap_to_the_next_range() -> None:
    row = two_calls(START)
    ranges = exits.wall_ranges(row, "long")
    own = (45_000.0, 45_200.0)
    gap = rp.next_gap_bp("buy", own, row, 45_100.0)
    x5 = exits.x5_range(ranges, "long", 45_100.0, own)
    assert x5 is not None and gap == pytest.approx((x5[0] - 45_200.0) / 45_200.0 * 1e4)
    assert rp.next_gap_bp("buy", own, None, 45_100.0) is None
    out = run(breakout(), two_calls(START))
    t = out.filled[0]
    assert t.gap_bp is not None and t.dvol is not None
    assert t.best_btc >= t.pnl_btc  # the best P&L while open is never below the end
    # the filter: a gap above the trade's skips it, one below keeps it
    skipped = run(breakout(), two_calls(START), ReplayConfig(min_gap_bp=t.gap_bp + 1))
    assert t.number not in {x.number for x in skipped.filled}
    assert any("gap to the next range" in k for k in skipped.counts)
    kept = run(breakout(), two_calls(START), ReplayConfig(min_gap_bp=t.gap_bp - 1))
    assert fills(kept) == fills(out)


def test_the_report_splits_by_gap_and_dvol_and_counts_the_giveback() -> None:
    out = run(breakout(), two_calls(START))
    text, sidecar = ps.render_single(out, START.date(), START.date())
    assert "**Gap from the entry range to the next wall range, at the decision**" in text
    assert "**The day's DVOL (C1's bands)**" in text
    assert "Giveback:" in text and "At least one exit before the target range:" in text
    d = sidecar["fees"]
    assert d["gave_back"] <= d["reached_1r"] <= d["trades"]
    t = out.filled[0]
    t.best_btc = 2 * t.risk_btc(ps.CONST)
    t.fills.append(rp.Fill(t.fills[-1].time, "stop", 1.0, 0.0, -1.0, 0.0))  # now a loss
    assert ps.fee_summary([t])["gave_back"] == 1
    edges = [10.0, 20.0, 30.0]
    rows = ps.quartile_rows(out.filled, edges)
    assert [name for name, _ in rows] == [
        "Q1: < 10 bp",
        "Q2: 10-20 bp",
        "Q3: 20-30 bp",
        "Q4: >= 30 bp",
    ]


def test_the_cli_builds_d_and_the_gap_filter() -> None:
    p = cli._parser()
    args = p.parse_args(["playbook-replay", "--single", "--exit-fee", "maker", "--fee-scope",
                         "slice", "--first-exit-averages", "--first-exit-min-profit", "0.0005",
                         "--min-gap-bp", "60"])  # fmt: skip
    assert cli._variant_flags(args)
    cfg = cli.single_config(args)
    assert cfg.first_exit_averages and cfg.first_exit_min_profit == 0.0005
    assert cfg.min_gap_bp == 60
    # v3.35 (2026-12-27): D is the baseline, so only the gap filter is named
    assert cfg.name == "no trade when the gap to the next range < 60 bp"
    off = cli.single_config(p.parse_args(["playbook-replay", "--no-first-exit-averages"]))
    assert "first exit on the ladder" in off.name
