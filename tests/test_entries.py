"""Entries at the range (#129, PRD v3.16 E4 §3-§4, C2-C5): one test per Gherkin scenario, named
after it with its numbers, then the rules around them. The pure rules are `entries.on_close` and
`entries.on_flow`; the order-client tests run the adapter against `FakeDeribit` (no network,
made-up credentials)."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.constitution import AccountState
from agentic_daytrade_lab.trading.entries import (
    CANCELLED,
    ENDED,
    FILLED,
    GATE,
    MOVED,
    NO_SLICE,
    REFUSED,
    SLICE,
    Build,
    CancelSlice,
    Context,
    EntrySettings,
    MoveSlice,
    PlaceSlice,
    Slice,
    SliceSize,
    Step,
    end_build,
    flow_gate,
    on_close,
    on_flow,
    start_build,
)
from agentic_daytrade_lab.trading.entry_orders import EntryOrders
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule, decide
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, NOW_MS, SECRET, FakeDeribit
from tests.test_playbook import REPLAY, _replay_walls, _utc

DECIDED = datetime(2026, 12, 18, 14, 50, tzinfo=UTC)  # the 5-minute close of the replay
THIRTY = timedelta(seconds=30)
CALL_RANGE = (45_272.5, 45_727.5)  # 2026-12-18's call range: half-width 227.5, edge 45,045
PUT_RANGE = (43_282.5, 43_717.5)  # its put range: half-width 217.5, edge 43,935
SELL_STOP = 45_955.0  # no swing known (#149): the stop at the edge, the top + 227.5
BUY_STOP = 43_065.0  # the bottom - 217.5
SIZE = SliceSize(amount=100.0)  # below B ÷ 5 = 20,000: the drawdown cap never binds here


# --- builders -----------------------------------------------------------------------------------


def walls() -> WallRow:
    return WallRow(
        time=DECIDED - timedelta(minutes=1),
        asset="BTC",
        spot=44_500.0,
        expiry=datetime(2026, 12, 19, 8, 0, tzinfo=UTC),
        call_wall=45_500.0,
        put_wall=43_500.0,
        call_low=CALL_RANGE[0],
        call_high=CALL_RANGE[1],
        put_low=PUT_RANGE[0],
        put_high=PUT_RANGE[1],
        flip=44_300.0,
        regime=POSITIVE,
        score=1.0,
    )


def decision(close: float, high: float | None = None, low: float | None = None) -> Decision:
    five = Candle(
        start=DECIDED - timedelta(minutes=5),
        interval=timedelta(minutes=5),
        open=close,
        high=close + 20 if high is None else high,
        low=close - 20 if low is None else low,
        close=close,
        buy_volume=5.0,
        sell_volume=5.0,
        trades=10,
    )
    return decide(five, walls(), [], DECIDED)


def sell_build(close: float = 45_400.0) -> Build:
    made = decision(close)
    assert made.action is Action.LOOK_TO_SELL and made.rule is Rule.CLOSE_INSIDE
    return start_build(made, trade=1, swings=())


def buy_build(close: float = 43_500.0) -> Build:
    made = decision(close)
    assert made.action is Action.LOOK_TO_BUY
    return start_build(made, trade=1, swings=())


def rejected_sell() -> Build:
    """Rejected at the call range: high 45,496.5 into it, close 45,136.5 below it (14:50)."""
    made = decision(45_136.5, high=45_496.5, low=44_831.5)
    assert made.action is Action.LOOK_TO_SELL and made.rule is Rule.REJECTION
    return start_build(made, trade=1, swings=())


def working(build: Build, trigger: float) -> Build:
    """`build` with a sell (or buy) stop-limit working at `trigger`, not filled."""
    tick = 0.5
    sell = build.direction == "sell"
    stop = build.fixed_stop
    assert stop is not None
    limit = trigger - 4 * tick if sell else trigger + 4 * tick
    pending = Slice(1, trigger, limit, stop, SIZE.amount, DECIDED)
    return replace(build, pending=pending, orders=1, gate=True)


def candle(n: int, close: float, low: float | None = None, high: float | None = None) -> Candle:
    """The n-th 30-second candle after the decision (n = 1 closes 30 s after it)."""
    return Candle(
        start=DECIDED + (n - 1) * THIRTY,
        interval=THIRTY,
        open=close,
        high=close + 5 if high is None else high,
        low=close - 5 if low is None else low,
        close=close,
        buy_volume=1.0,
        sell_volume=1.0,
        trades=4,
    )


def row(time: datetime, buy: float, sell: float) -> FlowRow:
    return FlowRow(
        time=time,
        buy_volume=buy,
        sell_volume=sell,
        delta=buy - sell,
        cvd=0.0,
        trades=2,
        slope_5s=0.0,
        slope_15s=0.0,
        slope_30s=0.0,
        large_threshold=None,
        large_prints=0,
        large_volume=0.0,
        book_ok=True,
        best_bid=None,
        best_ask=None,
        bid_prices=(),
        bid_sizes=(),
        ask_prices=(),
        ask_sizes=(),
        bid_added=0.0,
        bid_pulled=0.0,
        ask_added=0.0,
        ask_pulled=0.0,
        bid_absorption=0.0,
        ask_absorption=0.0,
    )


def flow(now: datetime, buy: float = 1.0, sell: float = 2.0, seconds: int = 120) -> list[FlowRow]:
    """`seconds` one-second rows ending at `now`, each with these volumes (sellers by default)."""
    return [row(now - timedelta(seconds=s), buy, sell) for s in range(seconds, 0, -1)]


SELLERS = {"buy": 1.0, "sell": 2.0}
BUYERS = {"buy": 2.0, "sell": 1.0}


def account(**changes: Any) -> AccountState:
    state = AccountState(
        b=100_000.0,
        # B fixed in BTC at 45,000 (#168): daily target +0.02222222, daily drawdown -0.01111111
        # (about +1,000 and -500 USD near the trades' prices)
        b_btc=2.22222222,
        day_pnl_btc=0.0,
        week_pnl_btc=0.0,
        open_slices=0,
        data_age={
            "candles_30s": timedelta(seconds=1),
            "walls": timedelta(seconds=30),
            "flow": timedelta(milliseconds=500),
        },
    )
    return replace(state, **changes)


def context(build: Build, state: AccountState | None = None, **settings: Any) -> Context:
    state = state or account(open_slices=len(build.slices), building_trade=bool(build.slices))
    return Context(state, SIZE, EntrySettings(**settings))


def close(
    build: Build,
    bar: Candle,
    *,
    filled: float = 0.0,
    rows: Sequence[FlowRow] | None = None,
    sides: dict[str, float] | None = None,
    state: AccountState | None = None,
    **settings: Any,
) -> Step:
    """`on_close` at the candle's end, with sellers (or `sides`) in the flow."""
    now = bar.end
    rows = flow(now, **(sides or SELLERS)) if rows is None else rows
    return on_close(
        build,
        bar,
        flow=rows,
        context=context(build, state, **settings),
        now=now,
        pending_filled=filled,
    )


def second(
    build: Build,
    now: datetime,
    *,
    filled: float = 0.0,
    sides: dict[str, float] | None = None,
    rows: Sequence[FlowRow] | None = None,
    state: AccountState | None = None,
) -> Step:
    """`on_flow` at a new flow second."""
    rows = flow(now, **(sides or SELLERS)) if rows is None else rows
    return on_flow(build, flow=rows, context=context(build, state), now=now, pending_filled=filled)


def placed(step: Step) -> list[PlaceSlice]:
    return [c for c in step.commands if isinstance(c, PlaceSlice)]


def moved(step: Step) -> list[MoveSlice]:
    return [c for c in step.commands if isinstance(c, MoveSlice)]


def kinds(step: Step) -> list[str]:
    return [e.kind for e in step.events]


# --- the order client ---------------------------------------------------------------------------

RUN = "1218145000"


def make_client(fake: FakeDeribit) -> DeribitOrderClient:
    return DeribitOrderClient(
        SecretStr(CLIENT_ID),
        SecretStr(SECRET),
        "testnet",
        INSTRUMENT,
        connect=fake.connect,
        run=RUN,
        request_timeout=1.0,
        now_ms=lambda: NOW_MS + 150,
    )


def run(test: Any) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=5))


async def until(condition: Any, within: float = 1.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"not within {within} s")
        await asyncio.sleep(0.005)


def lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


# --- the Gherkin scenarios ----------------------------------------------------------------------


def replay_decision() -> Decision:
    """The 14:50 UTC decision of 2026-12-18 from the recorded candles and walls (#122)."""
    data = json.loads(REPLAY.read_text())
    rows = [_replay_walls(r, data["asset"]) for r in data["walls"]]
    [raw] = [c for c in data["candles_5m"] if c["start"].startswith("2026-12-18T14:45")]
    bar = Candle(_utc(raw["start"]), timedelta(minutes=5), raw["open"], raw["high"], raw["low"],
                 raw["close"], raw["buy_volume"], raw["sell_volume"], 0)  # fmt: skip
    return decide(bar, [r for r in rows if r.time <= bar.end][-1], [], bar.end)


def test_the_replay_of_2026_12_18() -> None:
    """Given the rejection decided at 14:50 UTC, the call range 45,272.5-45,727.5 with
    half-width 227.5, the gate go, and the 30-second closes 45,136.5 (14:49:30), 45,113.5,
    45,087.0, 45,040.0 with next lows 45,028.5, 45,041.5, 45,034.0, then the first slice fills
    at 45,136.5, and no stop is placed at 45,040.0 (beyond the edge from 45,045).

    #149 (the DCA rule): 45,113.5 and 45,087.0 are below the first fill, so for a sell they
    place nothing (#129 filled slices there). The fixture holds no 5-minute history, so no
    swing is known: the stop is the edge, 45,955."""
    made = replay_decision()
    assert made.rule is Rule.REJECTION and made.snapshot.close == 45_136.5  # 14:49:30's close
    build = start_build(made, trade=1, swings=())
    assert (build.range_low, build.range_high, build.half_width) == (*CALL_RANGE, 227.5)
    assert build.fixed_stop == SELL_STOP
    assert build.zone == (45_045.0, 45_727.5)

    # 14:50:00, the gate is go (3.40M USD sold against 2.24M bought): a sell stop at 45,136.5
    sides = {"buy": 2_240_000 / 120, "sell": 3_400_000 / 120}
    step = second(build, DECIDED, sides=sides)
    assert kinds(step) == [GATE, SLICE] and step.events[0].data["gate"] is True
    [first] = placed(step)
    assert (first.direction, first.trigger, first.stop) == ("sell", 45_136.5, SELL_STOP)
    build = step.build

    # each next candle's low comes down through the stop: it fills; its close places the next
    filled_at = []
    last = step
    for n, (price, low) in enumerate(
        [(45_113.5, 45_028.5), (45_087.0, 45_041.5), (45_040.0, 45_034.0)], start=1
    ):
        pending = build.pending
        fills = pending is not None and low <= pending.trigger
        if fills and pending is not None:
            filled_at.append(pending.trigger)
        bar = candle(n, price, low=low, high=price + 30)
        # the 2026-12-18 replay: the DCA order of that day (off by default since PRD v3.40)
        last = close(build, bar, filled=SIZE.amount if fills else 0.0, sides=sides, dca_order=True)
        build = last.build

    assert filled_at == [45_136.5]
    assert [s.trigger for s in build.slices] == filled_at
    assert not placed(last) and build.pending is None  # no stop at 45,040.0
    assert kinds(last) == [NO_SLICE]
    assert "outside the range and its edge [45045, 45727.5]" in last.events[-1].reason
    assert build.stop == SELL_STOP and build.ended is None


def test_the_stop_moves_to_the_better_close() -> None:
    """Given a sell stop at 45,300 not filled and a new 30-second close at 45,340 inside the
    range, then the stop moves to 45,340."""
    build = working(sell_build(), 45_300.0)
    step = close(build, candle(1, 45_340.0))

    assert moved(step) == [MoveSlice(1, 1, 45_340.0, 45_330.0, SELL_STOP)]
    assert not placed(step) and kinds(step) == [MOVED]
    assert step.build.pending is not None and step.build.pending.trigger == 45_340.0
    assert step.events[0].data["trigger"] == 45_340.0
    line = json.loads(entries.journal_line(step.events[0]))
    assert line["event"] == "moved" and line["slice"] == 1 and line["limit"] == 45_330.0


def test_the_gate_turns() -> None:
    """Given a working sell stop and the decayed aggression turning to net buying, then the stop
    is cancelled and no slice fills until the gate is go again."""
    build = working(sell_build(), 45_300.0)
    now = DECIDED + timedelta(seconds=10)
    # 90 s of sellers, then 30 s of buyers: summed plainly sellers still lead (180 vs 165),
    # decayed with the meter's 15 s half-life the buyers do.
    rows = flow(now - THIRTY, buy=1.0, sell=2.0, seconds=90) + flow(now, buy=2.5, sell=0.0,
                                                                     seconds=30)  # fmt: skip
    assert sum(r.sell_volume for r in rows) > sum(r.buy_volume for r in rows)
    step = second(build, now, rows=rows)

    assert step.commands == (CancelSlice(1, 1),)
    assert kinds(step) == [GATE, CANCELLED] and step.build.pending is None
    assert step.build.gate is False and "no-go" in step.events[0].reason
    assert step.build.ended is None  # the decision stands

    # no-go: a 30 s close inside the zone places nothing, and nothing fills
    held = close(step.build, candle(1, 45_320.0), sides=BUYERS)
    assert held.commands == () and kinds(held) == [NO_SLICE]
    assert held.build.slices == () and "flow gate no-go" in held.events[0].reason

    # the gate is go again: a stop at the last close
    again = second(held.build, candle(1, 0.0).end + timedelta(seconds=1))
    assert kinds(again) == [GATE, SLICE]
    assert [p.trigger for p in placed(again)] == [45_320.0]


def test_never_beyond_the_edge() -> None:
    """Given a 30-second close 45,000 after a call-range rejection (edge from 45,045), then no
    stop is placed or moved there."""
    build = rejected_sell()
    assert build.zone == (45_045.0, 45_727.5)
    nothing_working = close(build, candle(1, 45_000.0))
    assert nothing_working.commands == () and kinds(nothing_working) == [GATE, NO_SLICE]

    step = close(working(build, 45_100.0), candle(1, 45_000.0))
    assert step.commands == (CancelSlice(1, 1),) and not moved(step)
    assert kinds(step) == [CANCELLED, NO_SLICE] and step.build.pending is None
    # and the next second's gate does not place it there either: the close is not usable
    assert second(step.build, candle(1, 0.0).end + timedelta(seconds=1)).commands == ()


# --- the rules around them ----------------------------------------------------------------------


def test_buys_mirror_sells() -> None:
    """A buy at the put range 43,282.5-43,717.5: the zone is [bottom, top + half-width] =
    [43,282.5, 43,935]; buyers are go; with no swing known the stop is the edge, the bottom -
    half-width (#149); the limit a few ticks up."""
    build = buy_build(43_500.0)
    assert build.zone == (43_282.5, 43_935.0)
    step = second(build, DECIDED, sides=BUYERS)
    [first] = placed(step)
    assert (first.direction, first.trigger, first.limit, first.stop) == (
        "buy",
        43_500.0,
        43_510.0,  # the 10-point slip (PRD v3.41)
        BUY_STOP,
    )
    assert second(build, DECIDED, sides=SELLERS).commands == ()  # sellers: no-go for a buy

    edge = close(step.build, candle(1, 43_930.0), sides=BUYERS)  # within the edge: moves
    assert moved(edge) == [MoveSlice(1, 1, 43_930.0, 43_940.0, BUY_STOP)]
    beyond = close(edge.build, candle(2, 43_940.0), sides=BUYERS)  # beyond 43,935
    assert beyond.commands == (CancelSlice(1, 1),)
    below = close(beyond.build, candle(3, 43_280.0), sides=BUYERS)  # below the range: outside
    assert below.commands == () and kinds(below) == [NO_SLICE]


def test_a_close_inside_decision_uses_the_same_zone() -> None:
    """A sell decided on a close inside the call range builds in the same zone as a rejection:
    a close below the range but above the edge places, one below the edge does not."""
    inside, rejected = sell_build(45_400.0), rejected_sell()
    assert not inside.rejection and rejected.rejection
    assert inside.zone == rejected.zone == (45_045.0, 45_727.5)
    step = close(inside, candle(1, 45_100.0))
    assert [p.trigger for p in placed(step)] == [45_100.0]
    assert not placed(close(inside, candle(1, 45_040.0)))


def test_a_close_outside_the_zone_cancels_the_working_stop() -> None:
    """Above the call range's top the working stop is cancelled; the decision stands, and a
    later close back inside places again."""
    build = working(sell_build(), 45_700.0)
    away = close(build, candle(1, 45_730.0))
    assert away.commands == (CancelSlice(1, 1),)
    assert kinds(away) == [CANCELLED, NO_SLICE] and away.build.ended is None
    back = close(away.build, candle(2, 45_600.0))
    [again] = placed(back)
    assert (again.slice, again.trigger) == (2, 45_600.0)  # a new order number


def test_five_slices_at_most() -> None:
    """Six rising closes (each above the previous fill, #149), each one's stop filled in the next
    candle: five slices, no sixth."""
    build = second(sell_build(45_500.0), DECIDED).build
    sent = list(placed(second(sell_build(45_500.0), DECIDED)))
    step = None
    for n, price in enumerate([45_520.0, 45_540.0, 45_560.0, 45_580.0, 45_600.0, 45_620.0], 1):
        step = close(build, candle(n, price), filled=SIZE.amount if build.pending else 0.0)
        sent += placed(step)
        build = step.build
        if n == 5:
            assert kinds(step) == [FILLED, ENDED] and step.commands == ()
    assert step is not None
    assert [s.slice for s in sent] == [1, 2, 3, 4, 5]
    assert [s.trigger for s in sent] == [45_500.0, 45_520.0, 45_540.0, 45_560.0, 45_580.0]
    assert len(build.slices) == 5 and build.ended == "5 slices filled"
    assert step.events == ()  # the build ended at the 5th close, before this one
    later = close(build, candle(7, 45_640.0))
    assert later.commands == () and later.events == ()


def test_a_fill_between_closes_waits_for_the_next_close() -> None:
    """The stop fills between closes: one slice at once, and the next waits for the next close
    (not the old close it filled at, even when the gate turns again)."""
    step = second(sell_build(45_500.0), DECIDED)
    filled = second(step.build, DECIDED + timedelta(seconds=5), filled=SIZE.amount)
    assert kinds(filled) == [FILLED] and filled.commands == ()
    assert len(filled.build.slices) == 1 and filled.build.last_close is None
    off = second(filled.build, DECIDED + timedelta(seconds=6), sides=BUYERS)
    on = second(off.build, DECIDED + timedelta(seconds=7))
    assert not placed(on)
    nxt = close(on.build, candle(1, 45_510.0))
    assert [p.trigger for p in placed(nxt)] == [45_510.0]


def test_a_part_fill_counts_at_the_close_and_the_rest_is_cancelled() -> None:
    step = second(sell_build(45_500.0), DECIDED)
    part = close(step.build, candle(1, 45_520.0), filled=40.0)
    assert part.commands[0] == CancelSlice(1, 1)
    assert [s.filled for s in part.build.slices] == [40.0]
    assert [p.trigger for p in placed(part)] == [45_520.0]


def test_the_gate_decays_like_the_monitor_meter() -> None:
    """Each second weighs 2^(-age / half-life), its age from its end: a row ending 15 s before
    `now` counts half, one ending at `now` counts whole."""
    now = DECIDED
    rows = [row(now - timedelta(seconds=16), buy=0.0, sell=8.0),
            row(now - timedelta(seconds=1), buy=3.0, sell=0.0)]  # fmt: skip
    gate = flow_gate(rows, "sell", now)
    assert (gate.ours, gate.theirs, gate.seconds) == (4.0, 3.0, 2) and gate.go
    assert not flow_gate(rows, "buy", now).go
    old = [row(now - timedelta(seconds=200), 0.0, 99.0), *rows]  # beyond 10 half-lives
    assert flow_gate(old, "sell", now).ours == 4.0
    future = flow(now + timedelta(seconds=30), seconds=29)  # after now: never read
    assert flow_gate(future, "sell", now).seconds == 0


def test_the_gate_thresholds_are_settings() -> None:
    now = DECIDED
    rows = flow(now, buy=1.0, sell=1.5)
    assert flow_gate(rows, "sell", now).go
    assert not flow_gate(rows, "sell", now, EntrySettings(gate_min_ratio=2.0)).go
    assert not flow_gate(rows, "sell", now, EntrySettings(gate_min_net=1_000.0)).go
    stale = flow(now - timedelta(seconds=10))
    assert not flow_gate(stale, "sell", now).go
    assert "no recent flow" in flow_gate(stale, "sell", now).reason
    assert flow_gate(stale, "sell", now, EntrySettings(gate_max_age=timedelta(seconds=11))).go
    one = [row(now - timedelta(seconds=6), buy=0.0, sell=8.0)]
    slow = EntrySettings(gate_half_life=timedelta(seconds=60), gate_max_age=timedelta(seconds=9))
    assert flow_gate(one, "sell", now, slow).ours == pytest.approx(8 * 2 ** (-5 / 60))
    assert entries.DEFAULT_SETTINGS.gate_half_life == timedelta(seconds=15)


def test_a_new_high_above_the_range_does_not_move_the_stop() -> None:
    """E4 §4 (#149): the stop no longer follows the highest 30 s high (#129); it is set when the
    trade is decided and every slice keeps it."""
    step = second(sell_build(45_700.0), DECIDED)
    step = close(step.build, candle(1, 45_710.0, high=45_760.0), filled=SIZE.amount)
    assert [c for c in step.commands if not isinstance(c, PlaceSlice)] == []
    assert placed(step)[0].stop == SELL_STOP and step.build.stop == SELL_STOP


def test_the_constitution_refuses_and_the_close_is_used_up() -> None:
    """C3: no slice at -0.5 % of B; the refusal is journaled and the next second does not retry
    it."""
    state = account(day_pnl_btc=-0.01111111)
    step = second(sell_build(), DECIDED, state=state)
    assert not placed(step) and kinds(step) == [GATE, REFUSED]
    assert step.events[-1].data["rule"] == "C3" and step.build.last_close is None
    assert second(step.build, DECIDED + timedelta(seconds=1), state=state).events == ()


def test_the_daily_target_lets_the_trade_being_built_finish() -> None:
    """C4: after +1 % of B a new trade is refused, but the trade being built finishes its
    slices."""
    target = account(day_pnl_btc=0.02222222)
    first = second(sell_build(), DECIDED, state=target)
    assert not placed(first) and first.events[-1].data["rule"] == "C4"
    step = second(sell_build(), DECIDED)
    building = replace(target, open_slices=1, building_trade=True)
    step = close(step.build, candle(1, 45_420.0), filled=SIZE.amount, state=building)
    assert placed(step)


def test_no_slice_without_a_decision() -> None:
    nothing = decision(44_200.0)  # between the walls
    assert nothing.action is Action.NOTHING
    with pytest.raises(ValueError, match="no slice without a decision"):
        start_build(nothing, trade=1, swings=())


def test_end_build_cancels_the_working_stop() -> None:
    step = second(sell_build(), DECIDED)
    ended = end_build(step.build, "exit 1 taken", DECIDED + timedelta(minutes=1))
    assert ended.commands == (CancelSlice(1, 1),) and ended.build.ended == "exit 1 taken"
    assert end_build(ended.build, "again", DECIDED).events == ()
    assert second(ended.build, DECIDED + timedelta(minutes=2)).events == ()


def test_look_ahead_is_refused() -> None:
    bar = candle(1, 45_400.0)
    build = sell_build()
    with pytest.raises(ValueError, match="not closed"):
        on_close(build, bar, flow=[], context=context(build), now=bar.end - timedelta(seconds=1))
    with pytest.raises(ValueError, match="before the decision"):
        close(build, candle(0, 45_400.0))


# --- through the order client -------------------------------------------------------------------


def test_the_working_stop_moves_on_the_exchange(tmp_path: Path) -> None:
    """Placed at 45,400, moved to 45,380 with `private/edit` (trigger and limit), then filled:
    its protective stop rests at the trade's stop, the edge 45,955 (#149); every step is
    journaled."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = await orders.run(second(sell_build(), DECIDED), DECIDED)
        label = orders.labels[(1, 1)]
        entry = client.state.entries[label]
        assert entry.request.trigger_price == 45_400.0

        bar = candle(1, 45_380.0)
        build = await orders.run(close(build, bar, filled=orders.pending_filled(build)), bar.end)
        [edit] = fake.called("private/edit")
        assert (edit["trigger_price"], edit["price"], edit["amount"]) == (45_380.0, 45_370.0, 100)
        assert (entry.request.trigger_price, entry.request.price) == (45_380.0, 45_370.0)
        assert fake.open[entry.order_ids[0]]["trigger_price"] == 45_380.0

        new = fake.trigger(entry.order_ids[0])
        fake.fill(new["order_id"], SIZE.amount, price=45_379.0)
        await until(lambda: entry.protected and bool(fake.stops()))
        [stop] = fake.stops()
        assert (stop["direction"], stop["trigger_price"]) == ("buy", SELL_STOP)
        assert orders.pending_filled(build) == SIZE.amount
        assert [x["event"] for x in lines(path)] == [GATE, SLICE, MOVED]
        await client.close()

    run(scenario)


def test_a_triggered_stop_is_not_moved(tmp_path: Path) -> None:
    """Once the stop-limit has triggered, a new close does not edit it: the journal says so."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = await orders.run(second(sell_build(), DECIDED), DECIDED)
        entry = client.state.entries[orders.labels[(1, 1)]]
        fake.trigger(entry.order_ids[0])
        await until(lambda: entry.state == "open")
        bar = candle(1, 45_380.0)
        await orders.run(close(build, bar), bar.end)
        assert fake.called("private/edit") == []
        assert lines(path)[-1]["event"] == REFUSED
        assert "has triggered or filled" in lines(path)[-1]["reason"]
        await client.close()

    run(scenario)


def test_an_order_client_refusal_is_journaled(tmp_path: Path) -> None:
    """A halted client sends nothing; the journal says the slice was not sent and why; the
    close is used up, so the next second does not send it again."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        client.state.halt("test halt")
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = await orders.run(second(sell_build(), DECIDED), DECIDED)
        assert build.pending is None and build.last_close is None
        assert fake.order_calls() == []
        assert [line["event"] for line in lines(path)] == [GATE, SLICE, REFUSED]
        assert "test halt" in lines(path)[-1]["reason"]
        assert second(build, DECIDED + timedelta(seconds=1)).commands == ()
        await client.close()

    run(scenario)
