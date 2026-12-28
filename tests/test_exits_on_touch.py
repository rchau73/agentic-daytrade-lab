"""Exits on touch (#130, PRD v3.16 E4 §5): one test per Gherkin scenario, named after it, with
the issue's numbers, then the rest the issue asks for: longs mirrored, X2, merged levels as one
order, a partial fill, a level that stops being a target, the runner, X5, and reconciliation by
label. The order client talks to `FakeDeribit` (no network); the credentials are made up.

Since #210 each exit is one whole slice (1,000 USD here) and the first exit moves every open stop
to the break-even that pays its fees: a short averaging 45,112 has it at 45,044.0 (45,112 x
0.9995 / 1.001, down to the tick). No wall range is given here, so X5 has no order: a 5-slice
short rests its ladder exits only, its 5th slice being the runner.

The owner's correction of 2026-12-18 holds: the RSI filters do not apply to exits at all.
Prices rest on the instrument's 0.5 USD tick, rounded toward the touch: a short's buy at EMA 9
44,584.7 rests at 44,584.5, the first tick that has reached the level.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.execution.state import Adoption, EntryRequest
from agentic_daytrade_lab.trading.exit_orders import (
    Cancel,
    Rest,
    Resting,
    execute,
    execute_rests,
    rest_calls,
)
from agentic_daytrade_lab.trading.exits import (
    Market5m,
    Position,
    Side,
    Slice,
    limit_price,
    on_close_5m,
    on_close_30s,
    on_exit_fill,
    on_touch,
    resting_exits,
)
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, NOW_MS, SECRET, FakeDeribit

RUN = "1218120000"
T0 = datetime(2026, 12, 18, 14, 55, tzinfo=UTC)
SHORT_ENTRY = 45_112.0
SHORT_STOP = 45_312.0
SLICE_USD = 1_000.0


def market(
    close: float,
    ema9: float | None = None,
    sma20: float | None = None,
    vwap: float | None = None,
    rsi: float | None = 50.0,
    atr: float | None = 100.0,
    highs: tuple[float, ...] = (),
    lows: tuple[float, ...] = (),
) -> Market5m:
    return Market5m(T0, close, ema9, sma20, vwap, rsi, atr, highs, lows)


def short(n: int = 5, steps_taken: int = 0) -> Position:
    slices = tuple(
        Slice(f"s{i}", SHORT_ENTRY, SLICE_USD, SLICE_USD, SHORT_STOP) for i in range(1, n + 1)
    )
    return Position("short", slices, steps_taken=steps_taken)


def long(n: int = 5) -> Position:
    slices = tuple(
        Slice(f"l{i}", 40_000.0, SLICE_USD, SLICE_USD, 39_800.0) for i in range(1, n + 1)
    )
    return Position("long", slices)


# --- the order client on the fake exchange ------------------------------------------------------


def run(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=5))


async def until(condition: Callable[[], bool], within: float = 1.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"not within {within} s")
        await asyncio.sleep(0.005)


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


def sell(slice_: int) -> EntryRequest:
    return EntryRequest(1, slice_, "sell", SLICE_USD, SHORT_ENTRY, SHORT_STOP)


async def open_short(fake: FakeDeribit, client: DeribitOrderClient, n: int = 5) -> None:
    """`n` slices of 1,000 USD sold at 45,112, each protected by its stop at 45,312."""
    await client.start()
    for i in range(1, n + 1):
        entry = await client.place_entry(sell(i))
        fake.fill(entry.order_ids[0], SLICE_USD, SHORT_ENTRY)
        await until(lambda e=entry: e.protected and e.stop is not None and e.stop.resting)  # type: ignore[misc]


def position_of(client: DeribitOrderClient, side: Side, **meta: Any) -> Position:
    """The trade as the bot sees it: the client's slices, what is open of each, their stops."""
    slices = []
    for label, entry in client.state.entries.items():
        stop = entry.stop.trigger_price if entry.stop else entry.request.stop_price
        slices.append(Slice(label, entry.request.price, entry.filled, entry.open_amount, stop))
    return Position(side, tuple(slices), **meta)


def label_of(client: DeribitOrderClient) -> Callable[[int], str]:
    return lambda step: client.state.exit_label(1, step)


def resting(client: DeribitOrderClient) -> dict[str, Resting]:
    return {
        label: Resting(order.price, order.remaining)
        for label, order in client.state.resting_exits.items()
    }


def exit_limits(fake: FakeDeribit) -> list[dict[str, Any]]:
    sent = fake.called("private/buy") + fake.called("private/sell")
    return [p for p in sent if p.get("reduce_only") and p["type"] == "limit"]


def stop_triggers(fake: FakeDeribit) -> list[tuple[float, float]]:
    return sorted((s["trigger_price"], s["amount"]) for s in fake.stops())


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_an_exit_on_touch() -> None:
    """Given a short averaging 45,112 with EMA 9 at 44,584.7, when a trade prints at 44,584.5
    inside the 5-minute candle, then exit 1 fills at the resting limit (EMA 9 on the tick)
    without waiting for the close: one slice; every other stop moves to the break-even that
    pays its fees and covers exactly what is open."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        client = make_client(fake)
        await open_short(fake, client)
        p = position_of(client, "short")
        assert p.average_entry == pytest.approx(SHORT_ENTRY) and p.break_even == 45_112.0

        # the 5-minute close: EMA 9 at 44,584.7, a reduce-only limit rests there
        plan = resting_exits(p, market(44_900.0, ema9=44_584.7))
        [x1] = plan
        assert (x1.step, x1.levels, x1.level, x1.price, x1.size) == (
            1,
            ("X1",),
            44_584.7,
            44_584.5,
            1_000.0,  # one whole slice
        )
        await execute_rests(client, rest_calls(plan, resting(client), label_of(client)))
        [sent] = exit_limits(fake)
        assert sent["label"] == f"adl-{RUN}-1-x1" and sent["price"] == 44_584.5
        assert sent["amount"] == 1_000.0 and sent["reduce_only"] and not sent["post_only"]

        # inside the candle: a print above the level fills nothing, one at it fills exit 1
        assert fake.touch(44_585.0) == []
        [trade] = fake.touch(44_584.5)
        assert trade["price"] == 44_584.5 and trade["direction"] == "buy"
        await until(lambda: any(f.kind == "close" for f in client.state.fills))
        [fill] = [f for f in client.state.fills if f.kind == "close"]
        decision = on_exit_fill(
            position_of(client, "short"), 1, ("X1",), fill.price, fill.amount, T0,
            slices=(x1.allocations[0][0],),
        )  # fmt: skip
        [step] = decision.steps
        assert (step.step, step.price, step.size) == (1, 44_584.5, 1_000.0)
        assert [m.new for m in decision.stop_moves] == [45_044.0] * 4
        await execute(client, decision)  # the moves only: the fill already happened
        assert not [p for p in fake.called("private/buy") if p["type"] == "market"]
        # the latest slice paid exit 1: its stop is cancelled; the others cover what is open
        assert stop_triggers(fake) == [(45_044.0, 1_000.0)] * 4
        assert fake.position == -4_000.0 == client.state.position
        await client.close()

    run(scenario)


def test_no_rsi_filter_on_exits() -> None:
    """Given the last closed RSI 64.3 for a short, then an X1 order rests at EMA 9."""
    [x1] = resting_exits(short(), market(44_900.0, ema9=44_584.7, rsi=64.3))
    assert (x1.levels, x1.level, x1.price) == (("X1",), 44_584.7, 44_584.5)
    for rsi in (None, 10.0, 50.0, 90.0):  # whatever the RSI, or none yet
        [same] = resting_exits(short(), market(44_900.0, ema9=44_584.7, rsi=rsi))
        assert same.levels == ("X1",)


def test_the_level_moves_at_the_5_minute_close() -> None:
    """Given an X3 order resting at VWAP 44,350.0, when the next 5-minute close moves VWAP to
    44,362.3, then the resting order moves to 44,362.3 (44,362.0 on the tick, toward the touch)."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        client = make_client(fake)
        await open_short(fake, client)
        p = position_of(client, "short")
        first = resting_exits(p, market(44_900.0, vwap=44_350.0))
        assert [(o.levels, o.level, o.price) for o in first] == [(("X3",), 44_350.0, 44_350.0)]
        await execute_rests(client, rest_calls(first, resting(client), label_of(client)))
        [placed] = exit_limits(fake)

        moved = resting_exits(p, market(44_850.0, vwap=44_362.3))
        assert [(o.levels, o.level, o.price) for o in moved] == [(("X3",), 44_362.3, 44_362.0)]
        calls = rest_calls(moved, resting(client), label_of(client))
        assert [(type(c), c.label) for c in calls] == [(Rest, f"adl-{RUN}-1-x1")]
        assert isinstance(calls[0], Rest) and calls[0].action == "move"
        await execute_rests(client, calls)
        [edit] = fake.called("private/edit")
        assert edit["price"] == 44_362.0 and edit["amount"] == 1_000.0
        assert len(exit_limits(fake)) == 1, "moved, not placed again"
        [order] = [o for o in fake.open.values() if o["label"] == placed["label"]]
        assert order["price"] == 44_362.0
        # the same plan again sends nothing
        assert rest_calls(moved, resting(client), label_of(client)) == []
        await client.close()

    run(scenario)


def test_a_restart_keeps_one_order_per_level() -> None:
    """Given resting exit orders and a bot restart, then the orders are reconciled by label and
    none is placed twice (the bot's own restart: tests/test_bot.py)."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        first = make_client(fake)
        await open_short(fake, first)
        m = market(44_900.0, ema9=44_584.7, vwap=44_350.0, lows=(44_100.0,))
        plan = resting_exits(position_of(first, "short"), m)
        assert [o.levels for o in plan] == [("X1",), ("X3",), ("X4",)]
        await execute_rests(first, rest_calls(plan, resting(first), label_of(first)))
        assert len(exit_limits(fake)) == 3
        await first.close()  # the process dies; the orders stay on the exchange
        sent = len(fake.requests)

        again = make_client(fake)
        adoption = Adoption(
            entries=tuple((first.state.entry_label(sell(i)), sell(i)) for i in range(1, 6)),
            exits=tuple(
                (first.state.exit_label(1, o.step), o.allocations) for o in plan
            ),  # what the journal names
            since_ms=NOW_MS - 60_000,
        )
        await again.resume(adoption)
        assert sorted(again.state.resting_exits) == [f"adl-{RUN}-1-x{n}" for n in (1, 2, 3)]
        replan = resting_exits(position_of(again, "short"), m)
        await execute_rests(again, rest_calls(replan, resting(again), label_of(again)))
        later = [r.method for r in fake.requests[sent:]]
        assert not set(later) & {"private/buy", "private/sell", "private/edit"}
        labels = [o["label"] for o in fake.open.values() if o["order_type"] == "limit"]
        assert sorted(labels) == [f"adl-{RUN}-1-x{n}" for n in (1, 2, 3)]
        await again.close()

    run(scenario)


# --- the rest the issue asks for ----------------------------------------------------------------


def test_a_long_mirrors_the_short() -> None:
    """A long averaging 40,000 with EMA 9 at 40,415.3: the sell rests at 40,415.5 (up, toward
    the touch), fills on a print there, and the other four stops go to 40,060.5."""
    p = long()
    [x1] = resting_exits(p, market(40_100.0, ema9=40_415.3))
    assert (x1.price, x1.size) == (40_415.5, 1_000.0)
    assert on_touch(p, market(40_100.0, ema9=40_415.3), 40_415.0, T0).steps == ()
    d = on_touch(p, market(40_100.0, ema9=40_415.3), 40_415.5, T0)
    [step] = d.steps
    assert (step.step, step.price, step.size) == (1, 40_415.5, 1_000.0)
    assert [m.new for m in d.stop_moves] == [40_060.5] * 4
    assert limit_price("long", 40_415.3, 0.5) == 40_415.5
    assert limit_price("short", 40_415.3, 0.5) == 40_415.0
    assert limit_price("long", 40_415.0, 0.5) == 40_415.0  # on the tick already


def test_x2_rests_at_sma_20_with_no_rsi_band() -> None:
    for rsi in (25.0, 50.0, 75.0):
        [x2] = resting_exits(short(), market(44_900.0, sma20=44_700.2, rsi=rsi))
        assert (x2.step, x2.levels, x2.price) == (1, ("X2",), 44_700.0)


def test_steps_go_to_the_nearest_level_first() -> None:
    """Exit 1 is the first level price reaches: for a short, the highest level below the entry
    (that pays the fees); one slice each."""
    plan = resting_exits(short(), market(44_900.0, ema9=44_584.7, sma20=44_800.0, vwap=44_350.0))
    assert [(o.step, o.levels, o.size) for o in plan] == [
        (1, ("X2",), 1_000.0),
        (2, ("X1",), 1_000.0),
        (3, ("X3",), 1_000.0),
    ]


def test_merged_levels_rest_as_one_order() -> None:
    """EMA 9 and SMA 20 within 0.25 x ATR are one target: one order, at the one price meets
    first, and the next step goes to VWAP."""
    m = market(44_900.0, ema9=44_584.7, sma20=44_600.0, vwap=44_350.0, atr=100.0)
    plan = resting_exits(short(), m)
    assert [(o.step, o.levels, o.level) for o in plan] == [
        (1, ("X1", "X2"), 44_600.0),
        (2, ("X3",), 44_350.0),
    ]
    calls = rest_calls(plan, {}, lambda n: f"x{n}")
    assert [c.label for c in calls] == ["x1", "x2"]


def test_a_partial_fill_of_a_resting_exit() -> None:
    """Part of exit 1 fills: the exit is taken (every stop to the break-even that pays) at the
    first fill, the rest of its slice keeps resting at the level, the second part moves nothing
    more."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        client = make_client(fake)
        await open_short(fake, client)
        m = market(44_900.0, ema9=44_584.7)
        plan = resting_exits(position_of(client, "short"), m)
        await execute_rests(client, rest_calls(plan, resting(client), label_of(client)))

        fake.touch(44_584.5, amount=300.0)
        await until(lambda: any(f.kind == "close" for f in client.state.fills))
        [x1] = plan
        [(sliced, _)] = x1.allocations
        d1 = on_exit_fill(
            position_of(client, "short"), 1, ("X1",), 44_584.5, 300.0, T0,
            slices=(sliced,),
        )  # fmt: skip
        assert len(d1.stop_moves) == 5 and d1.position.steps_taken == 1
        assert d1.position.closing == ((sliced, 1, ("X1",)),)
        await execute(client, d1)
        p1 = position_of(
            client,
            "short",
            steps_taken=1,
            base=d1.position.base,
            exited=300.0,
            used=d1.position.used,
            current=("X1",),
            closing=d1.position.closing,
        )
        assert p1.base == 5_000.0
        # the remainder (700) still rests at EMA 9: the plan sends nothing
        [rest] = resting_exits(p1, m)
        assert (rest.step, rest.levels, rest.price, rest.size) == (1, ("X1",), 44_584.5, 700.0)
        assert resting(client) == {f"adl-{RUN}-1-x1": Resting(44_584.5, 700.0)}
        assert rest_calls([rest], resting(client), label_of(client)) == []

        fake.touch(44_584.0)
        await until(lambda: len([f for f in client.state.fills if f.kind == "close"]) == 2)
        d2 = on_exit_fill(
            position_of(client, "short", **_meta(p1)), 1, ("X1",), 44_584.5, 700, T0,
            slices=(sliced,),
        )  # fmt: skip
        assert d2.stop_moves == () and d2.position.exited == 1_000.0
        assert d2.position.steps_taken == 1 and fake.position == -4_000.0
        assert d2.position.closing == ()
        assert resting_exits(d2.position, m) == ()  # exit 1 done; no other level, no X5
        await client.close()

    run(scenario)


def _meta(p: Position) -> dict[str, Any]:
    return {
        "steps_taken": p.steps_taken,
        "base": p.base,
        "exited": p.exited,
        "used": p.used,
        "current": p.current,
        "closing": p.closing,
    }


def test_a_level_that_is_no_longer_a_target_is_cancelled() -> None:
    """The next close moves EMA 9 above the short's average entry: no order rests there."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        client = make_client(fake)
        await open_short(fake, client)
        p = position_of(client, "short")
        plan = resting_exits(p, market(44_900.0, ema9=44_584.7))
        await execute_rests(client, rest_calls(plan, resting(client), label_of(client)))
        assert resting(client)

        gone = resting_exits(p, market(45_300.0, ema9=45_150.0))
        assert gone == ()
        calls = rest_calls(gone, resting(client), label_of(client))
        assert calls == [Cancel(f"adl-{RUN}-1-x1")]
        await execute_rests(client, calls)
        assert fake.called("private/cancel")
        assert not [o for o in fake.open.values() if o["order_type"] == "limit"]
        assert resting(client) == {}
        await client.close()

    run(scenario)


def test_the_runner_still_trails_at_the_close_and_never_rests() -> None:
    slices = tuple(
        Slice(f"l{i}", 40_000.0, 1_000.0, 1_000.0 if i == 1 else 0.0, 40_060.5) for i in range(1, 6)
    )
    runner = Position("long", slices, steps_taken=4, base=5_000.0, used=frozenset({"X5"}))
    m = market(43_000.0, ema9=42_900.0, sma20=42_800.0, vwap=42_700.0, highs=(42_950.0,))
    assert resting_exits(runner, m) == ()
    assert rest_calls((), {"x2": Resting(41_000.0, 200.0)}, str) == [Cancel("x2")]
    assert on_close_5m(runner, m).steps == ()  # its target is the next wall range, at a close


def test_x5_is_unchanged_a_30_second_signal_at_market() -> None:
    """X5 still exits at market from its 30-second signal, every slice but the runner; after
    it nothing rests (the bot cancels the resting exits before it sends X5)."""
    candles = _sell_signal_at(44_000.0)
    d = on_close_30s(long(), candles, [(43_450.0, 44_550.0), (45_450.0, 46_550.0)])
    [step] = d.steps
    assert (step.step, step.levels, step.size) == (4, ("X5",), 4_000.0)
    assert step.allocations  # a market reduce, as before
    assert resting_exits(d.position, market(44_000.0, ema9=43_900.0)) == ()


def _sell_signal_at(at: float) -> list[Any]:
    from agentic_daytrade_lab.data.candles import Candle

    def c(i: int, close: float, low: float) -> Candle:
        start = T0 + i * timedelta(seconds=30)
        return Candle(start, timedelta(seconds=30), close, close + 5, low, close, 1.0, 1.0, 3)

    return [c(0, at, at - 5), c(1, at + 50, at + 40), c(2, at + 20, at + 30)]


def test_every_exit_is_a_whole_slice_however_small() -> None:
    """#210: no share of the position rounds to nothing any more; a 30 USD slice rests whole,
    and the 5-minute close takes no exit itself."""
    tiny = Position("long", (Slice("l1", 40_000.0, 30.0, 30.0, 39_800.0),))
    m = market(40_300.0, highs=(40_200.0,))
    [x4] = resting_exits(tiny, m)
    assert (x4.levels, x4.size) == (("X4",), 30.0)
    assert on_close_5m(tiny, m).steps == ()


def test_a_restart_keeps_a_resting_exit_the_journal_does_not_name() -> None:
    """Since #393 (decision 2026-12-28): the trade's own exit resting under its label, whose
    line was lost, fits the position: it is adopted, not refused, and its fill is counted."""

    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        first = make_client(fake)
        await open_short(fake, first, n=1)
        m = market(44_900.0, ema9=44_584.7, lows=(44_100.0,))
        plan = resting_exits(position_of(first, "short"), m)  # one slice: X4
        assert [o.levels for o in plan] == [("X4",)]
        await execute_rests(first, rest_calls(plan, resting(first), label_of(first)))
        await first.close()
        adoption = Adoption(
            entries=((first.state.entry_label(sell(1)), sell(1)),),
            exits=(),  # the journal never named x1
            since_ms=NOW_MS - 60_000,
        )
        again = make_client(fake)
        await again.resume(adoption)
        [x1] = [o for o in fake.open.values() if o["order_type"] == "limit"]
        assert again.state.halted is None
        assert sorted(again.state.resting_exits) == [x1["label"]]
        assert fake.called("private/cancel") == []
        await again.close()

    run(scenario)


def test_a_resting_exit_uses_only_the_allowed_order_methods() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(market_price=44_900.0)
        client = make_client(fake)
        await open_short(fake, client, n=1)
        with pytest.raises(ValueError, match="not a resting exit label"):
            await client.rest_exit(f"adl-{RUN}-1-1", {f"adl-{RUN}-1-1": 10.0}, 44_000.0)
        with pytest.raises(ValueError, match="cannot exit"):
            await client.rest_exit(f"adl-{RUN}-1-x1", {f"adl-{RUN}-1-1": 2_000.0}, 44_000.0)
        before = len(fake.requests)
        await client.rest_exit(f"adl-{RUN}-1-x1", {f"adl-{RUN}-1-1": 150.0}, 44_000.0)
        await client.rest_exit(f"adl-{RUN}-1-x1", {f"adl-{RUN}-1-1": 150.0}, 44_000.0)  # as is
        await client.rest_exit(f"adl-{RUN}-1-x1", {f"adl-{RUN}-1-1": 150.0}, 43_990.0)
        await client.cancel_exit(f"adl-{RUN}-1-x1")
        await client.cancel_exit(f"adl-{RUN}-1-x1")  # nothing rests: nothing sent
        assert [r.method for r in fake.requests[before:]] == [
            "private/buy",
            "private/edit",
            "private/cancel",
        ]
        await client.close()

    run(scenario)
