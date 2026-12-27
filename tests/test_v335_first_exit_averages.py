"""PRD v3.35 (2026-12-27, `decisions/2026-12-27-first-exit-at-the-averages-and-no-breakout-add.md`):
the first exit at the averages (variant D) is the live default, and there is no breakout add.
The replay keeps v3.34's rule as an explicit preset (`playbook_replay.V3_34`) for comparisons."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import V3_34, ReplayConfig
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.exits import (
    DEFAULT_EXIT_SETTINGS,
    Market5m,
    Position,
    Slice,
    break_even_stop,
    breakout_add,
    pays_fees,
    resting_exits,
)
from tests.research_bars import START
from tests.test_exits import V3_34 as V3_34_EXITS
from tests.test_research_owner_variants import breakout, fills, run
from tests.test_research_playbook_replay import walls_row


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


T = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
ENTRY = 49_127.5  # trade 5994416, 26/12: 2 slices
SMA20 = 49_216.8  # its SMA 20, dropped by v3.34's rule (it needed >= 49,226)
RANGE = (48_950.0, 49_150.0)  # the entry range: the exits fire beyond its top
X5 = (49_700.0, 49_900.0)


def trade_5994416() -> Position:
    slices = tuple(Slice(f"adl-run-5994416-{i}", ENTRY, 1_000.0, 1_000.0, 48_900.0) for i in (1, 2))
    return Position("long", slices, x5=X5, entry_range=RANGE)


def market(
    close: float, ema9: float | None = None, sma20: float | None = None, vwap: float | None = None
) -> Market5m:
    return Market5m(T, close, ema9, sma20, vwap, 50.0, 100.0)


def levels(
    p: Position, m: Market5m, settings: exits.ExitSettings = DEFAULT_EXIT_SETTINGS
) -> list[tuple[int, tuple[str, ...], float]]:
    return [(o.step, o.levels, o.level) for o in resting_exits(p, m, settings)]


def test_the_live_defaults_are_variant_d() -> None:
    s = DEFAULT_EXIT_SETTINGS
    assert (s.exit_fee, s.maker_fee, s.fee_scope) == ("maker", 0.0, "slice")
    assert s.first_exit_min_profit == 0.0005 and s.first_exit_levels == (exits.X1, exits.X2)
    assert not s.breakout_add
    assert s.version == "2026-12-27-wall-exit-ladder"  # v3.42 since, on top of v3.35
    # the rest of the exits is as before
    assert s.beyond_entry_range and s.trend_side and s.taker_fee == 0.0005
    assert s.break_even_profit == 0.0005


def test_the_26_12_sma_20_is_the_first_exit_and_v3_34_rejected_it() -> None:
    p = trade_5994416()
    m = market(49_160.0, sma20=SMA20)
    assert pays_fees(p, p.slices[0], SMA20)  # its own slice's taker entry + 0.05 %: 49,176.7
    assert not pays_fees(p, p.slices[0], SMA20, V3_34_EXITS)  # the whole trade's: 49,226
    assert levels(p, m) == [(1, ("X2",), SMA20), (2, ("X5",), X5[1])]
    assert ("X2",) not in [lv for _, lv, _ in levels(p, m, V3_34_EXITS)]


def test_the_first_exit_is_an_average_before_a_nearer_vwap() -> None:
    p = trade_5994416()
    m = market(49_160.0, sma20=SMA20, vwap=49_190.0)  # VWAP nearer, also paying
    assert levels(p, m)[0] == (1, ("X2",), SMA20)
    assert levels(p, m, replace(DEFAULT_EXIT_SETTINGS, first_exit_levels=()))[0][1] == ("X3",)


def test_neither_average_pays_then_the_ladder() -> None:
    """EMA 9 past the range's edge but under 49,176.7, no SMA 20 ahead: the first exit is the
    first ladder level that pays, the VWAP."""
    p = trade_5994416()
    m = market(49_155.0, ema9=49_160.0, vwap=49_300.0)
    assert not pays_fees(p, p.slices[0], 49_160.0)
    assert levels(p, m) == [(1, ("X3",), 49_300.0), (2, ("X5",), X5[1])]
    # nothing on the ladder pays: X5 for both
    bare = market(49_155.0, ema9=49_160.0)
    assert [lv for _, lv, _ in levels(p, bare)] == [("X5",), ("X5",)]


def test_no_exit_inside_the_entry_range_and_the_break_even_after_it() -> None:
    p = trade_5994416()
    inside = market(49_130.0, sma20=49_140.0)  # SMA 20 inside the range: no exit there
    assert ("X2",) not in [lv for _, lv, _ in levels(p, inside)]
    assert break_even_stop(p) == break_even_stop(p, V3_34_EXITS)  # the stop formula is unchanged
    m = market(49_160.0, sma20=SMA20)
    after = exits.on_touch(p, m, SMA20 + 1, T + timedelta(minutes=1))
    [step] = after.steps
    assert (step.step, step.levels) == (1, ("X2",))
    [still] = after.position.open_slices
    assert still.stop == break_even_stop(after.position)  # break-even after the first exit
    assert [(o.step, o.levels) for o in resting_exits(after.position, m)] == [(2, ("X5",))]


def test_no_breakout_add() -> None:
    p = replace(trade_5994416(), slices=trade_5994416().slices[:1])
    c = Candle(T, timedelta(seconds=30), 49_140.0, 49_170.0, 49_135.0, 49_165.0, 1.0, 1.0, 1)
    assert breakout_add(p, c, *RANGE) is None  # a close outside the range in favour: nothing
    on = breakout_add(p, c, *RANGE, replace(DEFAULT_EXIT_SETTINGS, breakout_add=True))
    assert on is not None and on.trigger == 49_165.0  # the replay's option still works


# --- the replay ---------------------------------------------------------------------------------


def test_the_replay_defaults_are_v3_35_and_the_preset_is_v3_34() -> None:
    cfg = ReplayConfig()
    assert (cfg.exit_fee, cfg.fee_scope, cfg.first_exit_min_profit) == ("maker", "slice", 0.0005)
    assert cfg.first_exit_averages and not cfg.breakout_add and cfg.breakout_ends_build
    assert ps.config_name(cfg) == "baseline"
    assert (V3_34.exit_fee, V3_34.fee_scope, V3_34.first_exit_min_profit) == ("taker", "trade", 0)
    assert not V3_34.first_exit_averages and V3_34.breakout_add
    assert ReplayConfig().v3_34() == V3_34
    assert ps.config_name(V3_34) == "v3.34 first exit and breakout add"
    with pytest.raises(ValueError, match="per_slice"):
        replace(V3_34, exits="steps_v3_23")
    ReplayConfig(exits="steps_v3_23")  # the defaults are fine with the frozen steps
    p = cli._parser()
    old = cli.single_config(p.parse_args(["playbook-replay", "--single", "--v3-34"]))
    assert replace(old, name="") == replace(V3_34, name="")
    assert old.name == "v3.34 first exit and breakout add"


OLD_BASELINE = [
    # (kind, price, levels, label) of the breakout bars at the put range, replayed on main before
    # v3.35 with the defaults of then (2026-12-26): the add, the first exit at EMA 9, X5
    ("entry", 45_550.5, "", "5990713-1"),
    ("entry", 45_600.5, "", "5990713-add"),
    ("step 1", 45_666.0, "X1", "5990713-1"),
    ("step 2", 46_593.0, "X5", "5990713-add"),
]


def test_the_v3_34_preset_replays_the_old_baseline() -> None:
    old = run(breakout(), walls_row(START), V3_34)
    [t] = old.trades
    assert t.ended == "breakout add: the build ends"
    assert [(f.kind, f.price, f.levels, f.label) for f in t.fills] == OLD_BASELINE
    assert t.fills[0].usd == 14_870.0
    new = run(breakout(), walls_row(START))
    assert fills(new) != fills(old)
    assert not any(f.label.endswith("-add") for t in new.trades for f in t.fills)
    assert all(t.ended != "breakout add: the build ends" for t in new.trades)
