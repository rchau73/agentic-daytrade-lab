"""DCA slices below the previous fill, one stop at the previous 5-minute swing, 5/5 swings (#149,
PRD v3.19 E4 §3/§4, `decisions/2026-12-18-dca-entries-and-swing-stop.md`): one test per Gherkin
scenario, named after it, then the rules around them.

The replay is trade 5992083 of 2026-12-18 (BTC-PERPETUAL, the put range 45,363.5-45,636.5,
half-width 136.5, so the edge is 45,227). The 5-minute candles and the walls rows are the
monitor's (`fixtures/replay_2026-12-18_dca_swing_stop.json`). As in #143's tests, a BRT time
names the candle's start (BRT = UTC - 3): "the 17:15 BRT decision" is the close of the candle
starting 17:15 BRT, 20:20 UTC, the first close at which the 16:50 BRT low has 5 closed candles
after it.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import (
    SWING_FRACTAL,
    Swing,
    SwingKind,
    indicator_set,
    known_swings,
    swings,
)
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import (
    FILLED,
    MOVED,
    NO_SLICE,
    SLICE,
    Build,
    CancelSlice,
    EntrySettings,
    MoveSlice,
    PlaceSlice,
    Step,
    initial_stop,
    on_close,
    on_flow,
    start_build,
)
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule, decide
from tests.test_entries import BUYERS, SELLERS, flow
from tests.test_entries import context as _context
from tests.test_entries import decision as call_decision
from tests.test_playbook import _replay_walls, _utc


def context(build: Build, state: Any = None, **settings: Any) -> Any:
    """These scenarios are the 2026-12-18 DCA rule: since PRD v3.40 (2026-12-27) the order is
    off by default (`EntrySettings.dca_order`), so they turn it on; `test_no_dca_order.py` has
    the new rule."""
    return _context(build, state, **{"dca_order": True, **settings})


FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
REPLAY = Path(__file__).parent / "fixtures" / "replay_2026-12-18_dca_swing_stop.json"
PUT_RANGE = (45_363.5, 45_636.5)
EDGE = 45_227.0  # 45,363.5 - 136.5
AMOUNT = 100.0  # tests.test_entries.SIZE


def _load() -> tuple[list[Candle], dict[datetime, WallRow]]:
    data = json.loads(REPLAY.read_text())
    candles = [
        Candle(
            _utc(r["start"]),
            FIVE,
            r["open"],
            r["high"],
            r["low"],
            r["close"],
            r["buy_volume"],
            r["sell_volume"],
            0,
        )
        for r in data["candles_5m"]
    ]
    walls = {_utc(r["computed_at"]): _replay_walls(r, data["asset"]) for r in data["walls"]}
    return candles, walls


CANDLES, WALLS = _load()


def brt(hhmm: str) -> datetime:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime(2026, 12, 18, hour + 3, minute, tzinfo=UTC)


def upto(hhmm: str) -> list[Candle]:
    """The 5-minute candles closed by the end of the one starting at `hhmm` BRT."""
    return [c for c in CANDLES if c.start <= brt(hhmm)]


def replay(hhmm: str = "17:15") -> tuple[Decision, list[Swing]]:
    """The decision at the close of the candle starting at `hhmm` BRT, and the 5/5 swings."""
    seen = upto(hhmm)
    now = seen[-1].end
    return decide(seen[-1], WALLS[now], [], now), indicator_set(seen).swings


def replay_build() -> Build:
    made, found = replay()
    return start_build(made, trade=1, swings=found)


def candle(decided: datetime, n: int, close: float, low: float | None = None) -> Candle:
    """The n-th 30-second candle after the decision."""
    low = close - 5 if low is None else low
    return Candle(decided + (n - 1) * THIRTY, THIRTY, close, close + 5, low, close, 1, 1, 4)


def at_close(build: Build, bar: Candle, sides: dict[str, float] = BUYERS) -> Step:
    now = bar.end
    return on_close(build, bar, flow=flow(now, **sides), context=context(build), now=now)


def filled(build: Build, price: float, now: datetime) -> Build:
    """The working slice fills `AMOUNT` at `price` (the exchange's average fill)."""
    step = on_flow(
        build,
        flow=flow(now, **BUYERS),
        context=context(build),
        now=now,
        pending_filled=AMOUNT,
        pending_price=price,
    )
    assert [e.kind for e in step.events] == [FILLED]
    assert step.events[0].data["price"] == price
    return step.build


def placed(step: Step) -> list[PlaceSlice]:
    return [c for c in step.commands if isinstance(c, PlaceSlice)]


def e1_filled_at(price: float) -> Build:
    """The replay's build with E1 placed at the decision's close and filled at `price`."""
    build = replay_build()
    first = on_flow(
        build, flow=flow(build.decided_at, **BUYERS), context=context(build), now=build.decided_at
    )
    [e1] = placed(first)
    assert e1.stop == 45_462.0
    return filled(first.build, price, build.decided_at + timedelta(seconds=20))


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_the_stop_is_the_previous_5_5_swing_low() -> None:
    """Given the 5-minute candles up to the 17:15 BRT decision, then the last confirmed 5/5
    swing low is 45,462 (16:50 BRT) and every slice's stop is 45,462."""
    made, found = replay()
    assert made.time == brt("17:20")  # the close of the 17:15 BRT candle
    assert (made.action, made.rule) == (Action.LOOK_TO_BUY, Rule.CLOSE_INSIDE)
    assert made.snapshot.put_range == PUT_RANGE and made.snapshot.close == 45_621.5
    lows = [s for s in known_swings(found, made.time) if s.kind is SwingKind.LOW]
    assert (lows[-1].time, lows[-1].price, lows[-1].known_at) == (
        brt("16:50"),
        45_462.0,
        brt("17:20"),
    )

    build = start_build(made, trade=1, swings=found)
    assert build.half_width == 136.5 and build.edge == EDGE
    assert build.fixed_stop == 45_462.0
    assert build.stop_reason == "stop 45,462 = swing low 19:50 UTC"  # 16:50 BRT

    # every slice carries it: E1 at the decision's close, E2 at a lower close after E1 filled
    build = e1_filled_at(45_626.5)
    assert build.stop == 45_462.0
    step = at_close(build, candle(build.decided_at, 1, 45_610.0))
    step = at_close(step.build, candle(build.decided_at, 2, 45_590.0))
    assert [m.stop for m in step.commands if isinstance(m, MoveSlice)] == [45_462.0]
    build = filled(step.build, 45_590.0, candle(build.decided_at, 3, 0).start)
    third = at_close(build, candle(build.decided_at, 3, 45_570.0))
    assert [(p.slice, p.trigger, p.stop) for p in placed(third)] == [(3, 45_570.0, 45_462.0)]
    assert {s.stop for s in build.slices} == {45_462.0}


def test_slices_only_below_the_previous_fill() -> None:
    """Given E1 filled at 45,626.5, when a 30-second candle closes at 45,646.5 then no buy-stop
    is placed for E2; when a 30-second candle closes at 45,610.0 then E2's buy-stop is placed at
    45,610.0."""
    build = e1_filled_at(45_626.5)
    assert build.previous_fill == 45_626.5

    higher = at_close(build, candle(build.decided_at, 1, 45_646.5))
    assert higher.commands == ()
    assert [e.kind for e in higher.events] == [NO_SLICE]
    assert "not below the previous slice's fill 45626.5" in higher.events[0].reason
    assert higher.build.last_close is None  # the flow gate cannot place it there either
    later = on_flow(
        higher.build,
        flow=flow(candle(build.decided_at, 2, 0).start, **BUYERS),
        context=context(higher.build),
        now=candle(build.decided_at, 2, 0).start,
    )
    assert later.commands == ()

    lower = at_close(higher.build, candle(build.decided_at, 2, 45_610.0))
    assert placed(lower) == [PlaceSlice(1, 2, "buy", AMOUNT, 45_610.0, 45_620.0, 45_462.0)]
    assert [e.kind for e in lower.events] == [SLICE]


def test_the_edge_limits_the_stop() -> None:
    """Given a swing low at 45,100 below the edge 45,227, then the stop is 45,227."""
    made, found = replay()
    swing = Swing(SwingKind.LOW, brt("17:00"), 45_100.0, brt("17:20"))
    build = start_build(made, trade=1, swings=[*found, swing])
    assert build.fixed_stop == EDGE
    assert build.stop_reason == "stop 45,227 = the edge (swing low 45,100 20:00 UTC beyond it)"

    # the replay has one: at 17:15 BRT (the close of the 17:10 candle, when the trade was taken)
    # the 16:50 low was not confirmed yet; the last 5/5 low below the close 45,598 was 45,176
    # (14:05 BRT), beyond the edge, so the stop would have been the edge
    early, found_early = replay("17:10")
    assert (early.action, early.snapshot.close) == (Action.LOOK_TO_BUY, 45_598.0)
    assert start_build(early, trade=1, swings=found_early).stop_reason == (
        "stop 45,227 = the edge (swing low 45,176 17:05 UTC beyond it)"
    )


def test_the_5_5_fractal() -> None:
    """Given a low that is below the 5 candles before it and not above the 5 after, then it is
    a swing low only after the 5th later candle closes."""
    start = datetime(2026, 12, 18, 19, 25, tzinfo=UTC)
    lows = [100, 98, 99, 97, 98, 90, 95, 90, 96, 94, 92, 93]  # an equal low (90) on the right
    bars = [
        Candle(start + i * FIVE, FIVE, low + 5, low + 10, low, low + 5, 1, 1, 1)
        for i, low in enumerate(lows)
    ]
    pivot = bars[5]
    assert SWING_FRACTAL == 5 and EntrySettings().swing_fractal == 5
    fifth_later = bars[10]

    before_it = indicator_set(bars[:10]).swings  # 4 later candles closed
    assert [s for s in before_it if s.kind is SwingKind.LOW] == []
    found = [s for s in indicator_set(bars[:11]).swings if s.kind is SwingKind.LOW]
    assert found == [Swing(SwingKind.LOW, pivot.start, 90, fifth_later.end)]
    assert known_swings(found, fifth_later.end - timedelta(seconds=1)) == []
    assert known_swings(found, fifth_later.end) == found
    # the equal low after it is not one: it is not below the 5 candles before it
    assert [s.time for s in swings(bars) if s.kind is SwingKind.LOW] == [pivot.start]
    # one candle before it lower: not a swing
    lower_left = [*bars[:4], replace(bars[4], low=89), *bars[5:11]]
    assert [s for s in swings(lower_left) if s.kind is SwingKind.LOW and s.price == 90] == []


def test_a_sell_mirrors_it() -> None:
    """A sell at the call range 45,272.5-45,727.5 (half-width 227.5, edge 45,955): the stop at
    the last confirmed swing high above the close, the edge beyond it; each slice only above the
    previous fill."""
    made = call_decision(45_400.0)
    assert made.action is Action.LOOK_TO_SELL
    now = made.time
    high = Swing(SwingKind.HIGH, now - 8 * FIVE, 45_800.0, now - 2 * FIVE)
    newer_below = Swing(SwingKind.HIGH, now - 7 * FIVE, 45_380.0, now - FIVE)  # below the close
    unknown = Swing(SwingKind.HIGH, now - 6 * FIVE, 45_700.0, now + FIVE)  # not confirmed yet
    build = start_build(made, trade=1, swings=[high, newer_below, unknown])
    assert build.edge == 45_955.0 and build.fixed_stop == 45_800.0
    assert build.stop_reason == "stop 45,800 = swing high 14:10 UTC"
    beyond = Swing(SwingKind.HIGH, now - 8 * FIVE, 46_000.0, now - 2 * FIVE)
    assert start_build(made, trade=1, swings=[beyond]).fixed_stop == 45_955.0

    first = on_flow(build, flow=flow(now, **SELLERS), context=context(build), now=now)
    [e1] = placed(first)
    assert (e1.direction, e1.trigger, e1.stop) == ("sell", 45_400.0, 45_800.0)
    step = on_flow(
        first.build,
        flow=flow(now, **SELLERS),
        context=context(first.build),
        now=now + timedelta(seconds=10),
        pending_filled=AMOUNT,
        pending_price=45_398.0,
    )
    assert FILLED in [e.kind for e in step.events]
    build = step.build
    assert build.previous_fill == 45_398.0
    lower = at_close(build, candle(now, 1, 45_380.0), SELLERS)
    assert lower.commands == () and "not above the previous slice's fill 45398" in (
        lower.events[-1].reason
    )
    higher = at_close(lower.build, candle(now, 2, 45_420.0), SELLERS)
    assert [(p.slice, p.trigger, p.stop) for p in placed(higher)] == [(2, 45_420.0, 45_800.0)]


# --- the rules around them ----------------------------------------------------------------------


def test_no_swing_known_uses_the_edge() -> None:
    """No 5-minute swing low known, or only ones at or above the close: the stop is the edge."""
    made, _ = replay()
    none = start_build(made, trade=1, swings=())
    assert none.fixed_stop == EDGE
    assert none.stop_reason == (
        "stop 45,227 = the edge (no 5-minute swing low known below the close 45,621.5)"
    )
    above = Swing(SwingKind.LOW, brt("16:00"), 45_670.5, brt("16:30"))
    assert start_build(made, trade=1, swings=[above]).fixed_stop == EDGE
    # a decision with no swing known at all, as the function sees it
    assert initial_stop("sell", [], 45_400.0, made.time, 45_272.5, 45_727.5)[0] == 45_955.0


def test_the_stop_does_not_move_while_building() -> None:
    """A 30-second low far under the range does not move the stop (#129 followed the lowest
    30 s low): every filled slice keeps 45,462 and no stop is moved."""
    build = e1_filled_at(45_626.5)
    deep = at_close(build, candle(build.decided_at, 1, 45_500.0, low=45_300.0))
    assert [c for c in deep.commands if not isinstance(c, PlaceSlice)] == []
    assert deep.build.stop == 45_462.0 and placed(deep)[0].stop == 45_462.0
    # a close at or under the trade's stop places nothing there, and cancels a working one
    under = at_close(deep.build, candle(build.decided_at, 2, 45_462.0))
    assert under.commands == (CancelSlice(1, 2),)
    assert "at or beyond the trade's stop 45462" in under.events[-1].reason


def test_break_even_after_the_first_exit_still_works() -> None:
    """The exits move the swing stop to break-even (§4, #210): every open stop after the first
    exit, to the break-even that pays its fees, of what is still open."""
    fills = (45_626.5, 45_610.0, 45_590.0)
    position = exits.Position(
        side="long",
        slices=tuple(
            exits.Slice(f"adl-r-1-{n}", p, AMOUNT, AMOUNT, 45_462.0) for n, p in enumerate(fills, 1)
        ),
    )
    now = brt("17:30")
    closed = position.slices[2]
    after_1 = replace(position, slices=(*position.slices[:2], replace(closed, size=0.0)))
    one = exits.on_exit_fill(after_1, 1, ("X3",), 45_700.0, AMOUNT, now, slices=(closed.label,))
    be = exits.break_even_stop(one.position)
    assert be > one.position.open_average > position.break_even
    assert [(m.old, m.new) for m in one.stop_moves] == [(45_462.0, be), (45_462.0, be)]
    closed = one.position.slices[1]
    after_2 = replace(
        one.position,
        slices=(one.position.slices[0], replace(closed, size=0.0), *one.position.slices[2:]),
    )
    two = exits.on_exit_fill(after_2, 2, ("X2",), 45_720.0, AMOUNT, now, slices=(closed.label,))
    # the open slice is now 45,626.5 alone: its break-even that pays rises with it
    [left] = [s for s in two.position.slices if s.size > 0]
    assert left.stop == exits.break_even_stop(two.position) > be


def test_a_higher_30s_close_leaves_the_working_order_alone() -> None:
    """E2 working at 45,610 after E1 filled at 45,626.5: a close at 45,640 (above the fill)
    neither moves nor cancels it; a close at 45,600 moves it there; at 45,615, still below the
    fill, it moves up again (the 30-second breath, no fixed step)."""
    build = e1_filled_at(45_626.5)
    e2 = at_close(build, candle(build.decided_at, 1, 45_610.0))
    working = e2.build.pending
    assert working is not None and working.trigger == 45_610.0

    higher = at_close(e2.build, candle(build.decided_at, 2, 45_640.0))
    assert higher.commands == () and higher.build.pending == working
    assert [e.kind for e in higher.events] == [NO_SLICE]
    assert higher.events[0].reason.endswith("(DCA): the working stop stays where it is")

    lower = at_close(higher.build, candle(build.decided_at, 3, 45_600.0))
    assert lower.commands == (MoveSlice(1, 2, 45_600.0, 45_610.0, 45_462.0),)
    up = at_close(lower.build, candle(build.decided_at, 4, 45_615.0))
    assert up.commands == (MoveSlice(1, 2, 45_615.0, 45_625.0, 45_462.0),)
    assert [e.kind for e in up.events] == [MOVED]


def test_the_trigger_stands_in_for_a_fill_price_not_seen_yet() -> None:
    """A fill whose price the order client has not seen: its trigger is the previous fill."""
    build = replay_build()
    first = on_flow(
        build, flow=flow(build.decided_at, **BUYERS), context=context(build), now=build.decided_at
    )
    step = on_flow(
        first.build,
        flow=flow(build.decided_at, **BUYERS),
        context=context(first.build),
        now=build.decided_at + timedelta(seconds=5),
        pending_filled=AMOUNT,
    )
    assert step.build.previous_fill == 45_621.5  # the decision's close, E1's trigger
    assert step.events[0].data["price"] == 45_621.5


def test_the_swing_fractal_is_a_setting() -> None:
    assert EntrySettings(swing_fractal=3).swing_fractal == 3
    with pytest.raises(ValueError):
        EntrySettings(swing_fractal=0)
