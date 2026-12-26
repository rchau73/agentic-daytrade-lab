"""The owner's question of 2026-12-26 ("run the replay with the maker exit"): two research
switches on the first exit's "pays the fees" test (`ExitSettings.exit_fee`, `fee_scope`). The
defaults are §6 as written, so the bot is unchanged; the switches move the threshold as the
arithmetic says, and the replay's fee accounting charges a resting exit as maker."""

from dataclasses import replace
from datetime import timedelta

import pytest

from agentic_daytrade_lab.research import cli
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
from tests.test_exits import market, plan, position
from tests.test_research_owner_variants import breakout, fills, run, two_calls
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

MAKER = ExitSettings(exit_fee="maker")
SLICE = ExitSettings(fee_scope="slice")
BOTH = ExitSettings(exit_fee="maker", fee_scope="slice")
WALLS = HourlyWalls([walls_row(START)], timedelta(hours=6))


def two_slices(entry: float = 40_000.0, side: exits.Side = "long") -> Position:
    stop = entry - 200 if side == "long" else entry + 200
    return Position(
        side=side,
        slices=tuple(Slice(f"adl-run-1-{i}", entry, 1_000.0, 1_000.0, stop) for i in (1, 2)),
    )


def test_the_defaults_are_section_6_as_written() -> None:
    assert DEFAULT_EXIT_SETTINGS.exit_fee == "taker"
    assert DEFAULT_EXIT_SETTINGS.fee_scope == "trade"
    for n in (1, 2, 3, 5):
        p = position(n=n)
        for price in (40_010.0, 40_080.0, 40_200.5, 41_000.0):
            assert exit_fees(p, p.slices[0], price) == round_trip_fees(p, price)
    # the replay's settings are the bot's but for the replay's own fee quote
    replay = Replay(series_of(breakout()), WALLS, DVOL_T, DVOL)
    assert replay.exit_settings == replace(DEFAULT_EXIT_SETTINGS, taker_fee=0.0005)


@pytest.mark.parametrize(
    ("settings", "threshold"),
    [
        (DEFAULT_EXIT_SETTINGS, 40_080.08),  # both slices' round trip, taker: ~ 2 x 0.1 %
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
    assert not pays_fees(p, p.slices[0], 43_955.95)


def test_trade_5994416_the_sma_20_target_pays_with_either_switch() -> None:
    """26/12: 2 slices at 49,127.5; the SMA 20 at 49,216.8 was dropped (it needed >= 49,226)."""
    p = two_slices(49_127.5)
    s = p.slices[0]
    assert not pays_fees(p, s, 49_216.8)
    assert not pays_fees(p, s, 49_225.5) and pays_fees(p, s, 49_226.0)
    for settings in (MAKER, SLICE, BOTH):
        assert pays_fees(p, s, 49_216.8, settings)


def test_the_maker_exit_moves_the_first_exit_nearer_in_the_plan() -> None:
    p = position(n=2)
    m = market(40_000.0, ema9=40_060.0, sma20=40_150.0)  # EMA 9 pays only a maker exit
    assert [x[1] for x in plan(p, m)] == [("X2",), ("X5",)]
    with_maker = [(o.step, o.levels) for o in exits.resting_exits(p, m, MAKER)]
    assert with_maker == [(1, ("X1",)), (2, ("X5",))]


def test_a_slice_scope_counts_a_closed_slice_no_more() -> None:
    p = two_slices()
    closed = replace(p, slices=(p.slices[0], replace(p.slices[1], size=0.0)))
    assert exit_fees(closed, closed.slices[0], 40_100.0, SLICE) == pytest.approx(
        1_000.0 * 0.0005 * (1 / 40_000 + 1 / 40_100)
    )


def test_the_replay_passes_the_switches_and_the_default_replays_as_before() -> None:
    for b, row in ((breakout(), two_calls(START)), (breakout(), walls_row(START))):
        explicit = ReplayConfig(exit_fee="taker", fee_scope="trade")
        assert fills(run(b, row, explicit)) == fills(run(b, row))
    cfg = ReplayConfig(exit_fee="maker", fee_scope="slice")
    replay = Replay(series_of(breakout()), WALLS, DVOL_T, DVOL, cfg)
    assert replay.exit_settings.exit_fee == "maker"
    assert replay.exit_settings.fee_scope == "slice"
    assert replay.exit_settings.maker_fee == 0.0
    with pytest.raises(ValueError, match="per_slice"):
        ReplayConfig(exit_fee="maker", exits="steps_v3_23")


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
    args = p.parse_args(["playbook-replay", "--single", "--exit-fee", "maker", "--fee-scope",
                         "slice"])  # fmt: skip
    assert cli._variant_flags(args)
    cfg = cli.single_config(args)
    assert (cfg.exit_fee, cfg.fee_scope) == ("maker", "slice")
    assert cfg.name == "first exit pays fees with a maker exit + first exit pays its slice's fees"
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
