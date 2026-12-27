"""#246 (PRD v3.28 E4 §5): no exit inside the entry range. An exit level X1-X4 inside the wall
range the trade was entered in, or not yet past its far edge on the target side, does not fire;
the first exit is the first level beyond the edge that pays the whole trade's fees, else X5."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.trading.exit_orders import Rest, Resting, rest_calls
from agentic_daytrade_lab.trading.exits import (
    EXIT_SKIPPED,
    SKIPPED_REASON,
    ExitSettings,
    Market5m,
    Position,
    Side,
    Slice,
    aim,
    journal_lines,
    on_close_5m,
    resting_exits,
    skipped_levels,
    targets,
)
from tests.test_exits import V3_34


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


T0 = datetime(2026, 12, 22, 20, 25, tzinfo=UTC)
PUT_RANGE = (46_360.0, 46_640.0)  # the long's entry range (the issue's example)
CALL_RANGE = (47_400.0, 47_600.0)  # the short's entry range
CALLS = [CALL_RANGE, (48_400.0, 48_600.0)]  # a long's X5 candidates
PUTS = [(45_400.0, 45_600.0), PUT_RANGE]  # a short's X5 candidates
OFF = ExitSettings(beyond_entry_range=False)


def position(
    n: int,
    price: float,
    side: Side = "long",
    entry_range: tuple[float, float] | None = PUT_RANGE,
    size: float = 1_000.0,
) -> Position:
    """`n` slices of `size` USD at `price`, entered in `entry_range`, aimed at X5 beyond it."""
    stop = price - 300 if side == "long" else price + 300
    p = Position(
        side=side,
        slices=tuple(Slice(f"adl-run-1-{i}", price, size, size, stop) for i in range(1, n + 1)),
        entry_range=entry_range,
    )
    own = entry_range or (PUT_RANGE if side == "long" else CALL_RANGE)
    return aim(p, CALLS if side == "long" else PUTS, own, price)


def market(
    close: float,
    ema9: float | None = None,
    sma20: float | None = None,
    vwap: float | None = None,
    highs: tuple[float, ...] = (),
    lows: tuple[float, ...] = (),
    at: datetime = T0,
) -> Market5m:
    return Market5m(
        time=at, close=close, ema9=ema9, sma20=sma20, vwap=vwap, rsi=50.0, atr=100.0,
        swing_highs=highs, swing_lows=lows,
    )  # fmt: skip


def plan(
    p: Position, m: Market5m, settings: ExitSettings | None = None
) -> list[tuple[int, tuple[str, ...], float]]:
    """(exit, levels, limit) of each resting exit."""
    orders = resting_exits(p, m) if settings is None else resting_exits(p, m, settings)
    return [(o.step, o.levels, o.price) for o in orders]


# --- the Gherkin scenarios of #246 --------------------------------------------------------------


def test_sma20_inside_the_put_range_does_not_fire() -> None:
    """Given a long entered in the put range 46,360-46,640 with SMA 20 at 46,600 and EMA 9 at
    46,700, when the ladder is built, then no exit rests at 46,600 and the first exit is EMA 9
    at 46,700, which pays the trade's fees (2 slices at 46,450: 46,543 needed)."""
    p = position(n=2, price=46_450.0)
    m = market(46_500.0, ema9=46_700.0, sma20=46_600.0)
    assert plan(p, m) == [(1, ("X1",), 46_700.0), (2, ("X5",), 47_600.0)]
    assert 46_600.0 not in [price for _, _, price in plan(p, m)]
    # before the rule, SMA 20 was the first fee-paying level
    assert plan(p, m, OFF)[0] == (1, ("X2",), 46_600.0)


def test_the_first_exit_is_ema9_only_if_it_pays_the_fees() -> None:
    """5 slices at 46,630 need 46,863.7 to pay the trade's fees: EMA 9 at 46,700, past the edge
    but short of the fees, is no exit; VWAP at 46,900, the next level past the edge, is."""
    p = position(n=5, price=46_630.0)
    m = market(46_650.0, ema9=46_700.0, sma20=46_600.0, vwap=46_900.0)
    # v3.35 (2026-12-27): the trade's fees are V3_34's test; the default needs 46,676.7: EMA 9
    first = plan(p, m, V3_34)[0]
    assert first == (1, ("X3",), 46_900.0)
    assert plan(p, m)[0] == (1, ("X1",), 46_700.0)


def test_no_level_beyond_the_edge_pays_the_fees_then_x5() -> None:
    """Given a short whose X1-X4 all lie inside or above the call range's low, then the first
    exit is the next wall range (X5): the put range 46,360-46,640, resting at its far edge."""
    p = position(n=2, price=47_590.0, side="short", entry_range=CALL_RANGE)
    # VWAP exactly on the low is not past it; every level would pay (47,494.9 needed)
    m = market(47_480.0, ema9=47_450.0, sma20=47_420.0, vwap=47_400.0, lows=(47_410.0,))
    assert plan(p, m) == [(1, ("X5",), 46_360.0), (2, ("X5",), 46_360.0)]
    assert plan(p, m, OFF)[0][1] != ("X5",)  # before the rule a level inside the range fired
    # one slice: its X4 is inside the range too, so it targets X5
    one = position(n=1, price=47_590.0, side="short", entry_range=CALL_RANGE)
    assert plan(one, m) == [(1, ("X5",), 46_360.0)]
    assert plan(one, m, OFF) == [(1, ("X4",), 47_410.0)]


def test_a_level_moves_out_of_the_range() -> None:
    """Given EMA 9 was inside the entry range at the last 5-minute close, when at this close EMA
    9 lies beyond the far edge, then an exit rests at EMA 9: the resting exit 1 moves there."""
    p = position(n=2, price=46_450.0)
    before = market(46_500.0, ema9=46_600.0)
    now = market(46_690.0, ema9=46_700.0, at=T0 + timedelta(minutes=5))
    assert plan(p, before) == [(1, ("X5",), 47_600.0), (2, ("X5",), 47_600.0)]
    assert [k.levels for k in on_close_5m(p, before).skipped] == [("X1",)]
    assert plan(p, now)[0] == (1, ("X1",), 46_700.0)
    assert on_close_5m(p, now).skipped == ()

    def label_of(step: int) -> str:
        return f"adl-run-1-x{step}"

    resting = {label_of(o.step): Resting(o.price, o.size) for o in resting_exits(p, before)}
    calls = rest_calls(resting_exits(p, now), resting, label_of)
    assert [(c.label, c.action, c.order.price) for c in calls if isinstance(c, Rest)] == [
        ("adl-run-1-x1", "move", 46_700.0)
    ]


# --- the rule's edges ---------------------------------------------------------------------------


def test_the_merge_rule_applies_after_the_filter() -> None:
    """EMA 9 at 46,630 (inside) and SMA 20 at 46,650 (past the edge) are within 0.25 x ATR: before
    the rule they were one target at 46,630; now EMA 9 is skipped and merges with nothing."""
    p = position(n=3, price=46_450.0)
    m = market(46_500.0, ema9=46_630.0, sma20=46_650.0)
    assert [(t.levels, t.price) for t in targets(p, m, OFF)] == [(("X1", "X2"), 46_630.0)]
    assert [(t.levels, t.price) for t in targets(p, m)] == [(("X2",), 46_650.0)]
    assert plan(p, m)[0] == (1, ("X2",), 46_650.0)


def test_a_level_on_the_far_edge_is_not_past_it() -> None:
    p = position(n=2, price=46_450.0)
    m = market(46_500.0, ema9=46_640.0, sma20=46_640.5)
    assert [t.levels for t in targets(p, m)] == [("X2",)]
    [skipped] = skipped_levels(p, m)
    assert (skipped.levels, skipped.price, skipped.edge) == (("X1",), 46_640.0, 46_640.0)


def test_a_trade_with_no_entry_range_and_the_switch_off_change_nothing() -> None:
    m = market(46_500.0, ema9=46_700.0, sma20=46_600.0)
    assert plan(position(n=2, price=46_450.0, entry_range=None), m)[0] == (1, ("X2",), 46_600.0)
    assert plan(position(n=2, price=46_450.0), m, OFF)[0] == (1, ("X2",), 46_600.0)
    assert skipped_levels(position(n=2, price=46_450.0), m, OFF) == ()


def test_the_x4_swing_inside_the_range_is_skipped_for_a_long() -> None:
    """One slice targets X4; a swing high inside the entry range is no X4, so X5."""
    p = position(n=1, price=46_450.0)
    assert plan(p, market(46_500.0, highs=(46_620.0,))) == [(1, ("X5",), 47_600.0)]
    assert plan(p, market(46_500.0, highs=(46_800.0,))) == [(1, ("X4",), 46_800.0)]


def test_used_and_behind_the_entry_levels_are_not_reported_as_skipped() -> None:
    p = replace(position(n=2, price=46_450.0), used=frozenset({"X2"}))
    m = market(46_500.0, ema9=46_400.0, sma20=46_600.0, vwap=46_550.0)
    assert [k.levels for k in skipped_levels(p, m)] == [("X3",)]  # X1 behind, X2 used


def test_skipped_levels_are_journaled_with_their_reason() -> None:
    p = position(n=2, price=46_450.0)
    d = on_close_5m(p, market(46_500.0, ema9=46_700.0, sma20=46_600.0))
    assert any(SKIPPED_REASON in note for note in d.notes)
    [line] = [json.loads(x) for x in journal_lines(d, "BTC")]
    assert line["event"] == EXIT_SKIPPED == "exit skipped"
    assert line["reason"] == "inside the entry range"
    assert (line["levels"], line["price"], line["edge"]) == (["X2"], 46_600.0, 46_640.0)
    assert line["time"] == T0.isoformat() and line["side"] == "long"


@pytest.mark.parametrize("side", ["long", "short"])
def test_x5_is_never_filtered(side: Side) -> None:
    """X5 is a range beyond the trade's own: the last exit always rests there."""
    if side == "long":
        p, m = position(n=2, price=46_450.0), market(46_500.0)
        assert plan(p, m)[-1] == (2, ("X5",), 47_600.0)
    else:
        p = position(n=2, price=47_590.0, side="short", entry_range=CALL_RANGE)
        assert plan(p, market(47_500.0))[-1] == (2, ("X5",), 46_360.0)


# --- the bot and the replay ---------------------------------------------------------------------


def test_the_bot_passes_the_trades_entry_range_and_journals_skipped_levels(tmp_path: Path) -> None:
    """The bot's position carries the range its trade was decided on (journaled with the trade,
    restored on a restart); a 5-minute close with a level inside it writes an `exit skipped`
    line with the reason, and nothing else (no exit state, no order)."""
    from tests.test_bot import PUT, World, open_trade
    from tests.test_bot import run as run_bot

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        p = bot.position()
        assert trade is not None and p is not None and world.client is not None
        assert p.entry_range == (trade.build.range_low, trade.build.range_high) == PUT
        [opened] = world.events("trade")
        assert opened["range"] == list(PUT)  # recorded on the trade: a restart reads it back
        states = len(world.events("exit state"))
        sent = len(world.fake.requests)
        now = world.candles[-1].end
        inside = market(p.average_entry, ema9=PUT[1] - 10.0, at=now)
        d = on_close_5m(p, inside, bot.exit_rules)
        assert [k.levels for k in d.skipped] == [("X1",)]
        await bot._apply_exits(d, now)
        [line] = world.events(EXIT_SKIPPED)
        assert (line["trade"], line["reason"], line["edge"]) == (
            trade.trade,
            SKIPPED_REASON,
            PUT[1],
        )
        assert len(world.events("exit state")) == states and len(world.fake.requests) == sent
        await world.client.close()

    run_bot(scenario)


def test_the_replay_applies_the_rule_through_the_same_function() -> None:
    """The replay's per-slice exits carry the build's range; with the switch every ladder exit
    fills past the range's top, and the switch off is the rule before it."""
    from agentic_daytrade_lab.research.exits_beyond_range import render
    from agentic_daytrade_lab.research.playbook_replay import ReplayConfig
    from tests.test_research_playbook_replay import START, scenario
    from tests.test_research_playbook_replay import run as replay

    on = replay(scenario(), START)
    off = replay(scenario(), START, config=ReplayConfig(beyond_range=False))
    assert on.config.beyond_range and not off.config.beyond_range
    for t in on.filled:
        ladder = [f for f in t.fills if f.kind.startswith("step") and f.levels[:1] == "X"]
        assert all(f.price > t.range_high for f in ladder if f.levels != "X5")
    text, sidecar = render(on, off, START.date(), START.date())
    assert "No exit inside the entry range" in text and "First exits moved" in text
    assert sidecar["with"]["n"] == len(on.filled)


def test_the_report_keeps_its_prose_and_one_block_per_window(tmp_path: Path) -> None:
    from datetime import date

    from agentic_daytrade_lab.research.exits_beyond_range import write_block

    doc = tmp_path / "exits-beyond-range.md"
    doc.write_text("# Prose\n\nkept\n")
    write_block(doc, "sample v1", date(2026, 12, 6), date(2026, 12, 19))
    write_block(doc, "full", date(2026, 10, 7), date(2026, 12, 19))
    write_block(doc, "sample v2", date(2026, 12, 6), date(2026, 12, 19))
    text = doc.read_text()
    assert text.startswith("# Prose\n\nkept\n")
    assert "sample v2" in text and "sample v1" not in text and "full" in text
    assert text.index("sample v2") < text.index("full")
