"""Crash tests (#393): the bot killed at each restart point, then started again on the same journal.

The kill is abrupt: `FakeDeribit.kill_on` lets the exchange apply the request the bot just sent
and loses its answer, the running tick is cancelled where it awaits, and the order client's
reader stops. No shutdown path runs: no journal line, no cancel. The fake exchange carries on
(fills while the bot is down), then a new `Bot` starts on the same journal directory.

After every restart (`assert_resumed`):
- the bot's position is the exchange's;
- every open contract has its stop on the exchange (C7);
- no order is duplicated or orphaned: each open order is one of the trade's, once;
- the journal says what the restart found and did (`bot` `resumed`, its `reconciled` part);
- the trade card (`open trade`) matches the exchange.

No network: Deribit is `FakeDeribit`, the stores are written as the recorders write them
(`tests/test_bot.py`'s `World`).
"""

import asyncio
import contextlib
import math
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.trading import pullback
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    CALLS,
    CAPPED,
    RUN,
    SLICE,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    ms,
    no_real_trading_key,
    open_trade,
    run,
    until,
    x_orders,
)
from tests.test_manual import NOW as MANUAL_NOW
from tests.test_manual import command as manual_command
from tests.test_manual import manual_order
from tests.test_manual import started as manual_started
from tests.test_pullback import one_slice_until_the_5m_close
from tests.test_reentry_v334 import T0, THIRTY, Seconds, arm_once, expected_threshold
from tests.test_takeover import order_requests, taken_over
from tests.test_takeover_path import PathWorld, path_lines

EPSILON = 1e-9
KillOn = Callable[[str, dict[str, Any]], bool]


async def crash(world: World, action: Awaitable[Any], kill_on: KillOn) -> None:
    """Run `action` until the bot sends the request `kill_on` matches, then kill the process:
    the exchange applied that request, its answer is lost, and nothing else the bot would do
    happens (the tick is cancelled where it awaits; the client's reader stops)."""
    world.fake.kill_on = kill_on
    task = asyncio.ensure_future(action)
    await until(lambda: world.fake.killed or task.done(), within=5.0)
    assert world.fake.killed, "the bot never sent the request the crash waits for"
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert world.client is not None
    await world.client.close()  # the process is gone: its socket with it, nothing sent
    world.fake.killed = False
    world.fake.kill_on = None
    world.bot = None


async def kill(world: World) -> None:
    """The bot dies between ticks: nothing in flight."""
    assert world.client is not None
    await world.client.close()
    world.bot = None


def sends(method: str, **match: Any) -> KillOn:
    """A kill point: the first `method` request whose params hold every `match` (a callable
    value is a test on that param)."""

    def test(sent: str, params: dict[str, Any]) -> bool:
        if sent != method:
            return False
        for key, want in match.items():
            value = params.get(key)
            if callable(want):
                if not want(value):
                    return False
            elif value != want:
                return False
        return True

    return test


def by_label(world: World) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for order in world.fake.open.values():  # an adopted foreign order has no label of ours
        out.setdefault(order["label"] or order["order_id"], []).append(order)
    return out


def assert_resumed(world: World, bot: Bot) -> None:
    """The five checks of #393 after a restart (see the module's docstring)."""
    fake, client = world.fake, bot.client
    # 1. the position is the exchange's
    assert abs(client.state.position - fake.position) <= EPSILON, (
        f"the bot holds {client.state.position:g}, the exchange {fake.position:g}"
    )
    position = bot.position()
    if bot.manual.trade is None:  # the bot's trade holds the whole position
        held = 0.0 if position is None else position.size
        assert abs(held - abs(fake.position)) <= EPSILON, (held, fake.position)
    # 2. C7: every open contract has its stop on the exchange, sized to what is open
    stops = fake.stops()
    covered = sum(s["amount"] for s in stops)
    assert abs(covered - abs(fake.position)) <= EPSILON, (
        f"stops cover {covered:g} USD of a {abs(fake.position):g} USD position"
    )
    for entry in client.state.entries.values():
        if entry.open_amount > EPSILON:
            assert entry.protected, f"{entry.label}: {entry.open_amount:g} USD open, no stop"
    # 3. no duplicate, no orphan
    for label, orders in by_label(world).items():
        assert len(orders) == 1, f"{label} rests {len(orders)} times"
        known = client.state.knows(orders[0]) or label in client.state.exit_orders
        assert known, f"{label} rests on the exchange and the bot does not know it"
    if abs(fake.position) <= EPSILON and bot.trade is None and bot.manual.trade is None:
        assert not fake.open, f"flat with no trade, yet {sorted(by_label(world))} rest"
    # 4. the journal says what the restart (or the last reconnect, #393 part 4) found and did
    read_again = ("resumed", "started", "reconnected")
    started = [x for x in world.events("bot") if x.get("status") in read_again]
    assert started, "no start line"
    reconciled = started[-1].get("reconciled")
    assert isinstance(reconciled, dict), "the start line names no reconciliation"
    assert reconciled["position"] == fake.position
    # 5. the trade card matches the exchange
    trade = bot.trade
    if trade is not None and position is not None:
        cards = [x for x in world.events("open trade") if x.get("trade") == trade.trade]
        assert cards, "no card for the open trade"
        card = cards[-1]
        assert abs(float(card["open"]) - abs(fake.position)) <= EPSILON, card
        on_exchange: dict[float, float] = {}
        for s in stops:
            on_exchange[s["trigger_price"]] = on_exchange.get(s["trigger_price"], 0.0) + s["amount"]
        assert {float(s["price"]): float(s["amount"]) for s in card["stops"]} == on_exchange


def later(world: World, seconds: float) -> Any:
    return world.candles[-1].end + timedelta(seconds=seconds)


# --- an entry resting ---------------------------------------------------------------------------


def test_killed_as_an_entry_is_sent(tmp_path: Path) -> None:
    """The slice's line is written, its stop-limit reaches the exchange, the answer is lost:
    the restart links it by its label as the build's working entry, places nothing twice."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(later(world, -10))
        await crash(
            world,
            world.tick(later(world, 0.2)),
            sends("private/buy", type="stop_limit"),
        )
        assert bot.trade is not None
        [resting] = [o for o in world.fake.open.values() if o["order_type"] == "stop_limit"]
        sent = len(world.fake.requests)

        after = await world.start(later(world, 5), run=RUN)
        assert after.trade is not None and after.trade.trade == bot.trade.trade
        pending = after.trade.build.pending
        assert pending is not None and pending.number == 1
        new = world.fake.requests[sent:]
        assert not [r for r in new if r.method in ("private/buy", "private/sell")]
        assert by_label(world)[resting["label"]] == [resting]
        assert_resumed(world, after)
        # the trade goes on: the next close moves the same working entry
        await world.close(43_550.0, low=43_540.0)
        assert [o["label"] for o in world.fake.open.values()] == [resting["label"]]
        assert world.fake.open[resting["order_id"]]["trigger_price"] == 43_550.0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- a fill arriving ----------------------------------------------------------------------------


def test_killed_as_a_fill_s_stop_is_sent(tmp_path: Path) -> None:
    """Slice 1 fills; the bot sends its stop and dies before the answer: the restart finds the
    stop resting by its label and places no second one."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(later(world, -10))
        await world.tick(later(world, 0.2))
        await world.close(43_550.0, low=43_540.0)
        assert bot.trade is not None and world.client is not None
        label = bot.entry_orders.labels[(bot.trade.trade, 1)]
        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
        world.fake.kill_on = sends("private/sell", type="stop_market")
        new = world.fake.trigger(order_id)
        world.fake.fill(new["order_id"], SLICE, 43_551.0)
        await until(lambda: world.fake.killed)
        await crash_now(world)
        assert len(world.fake.stops()) == 1

        after = await world.start(later(world, 5), run=RUN)
        assert len(world.fake.stops()) == 1, "no second stop"
        assert_resumed(world, after)
        # the fill came before the death, the journal never had it: written at the restart
        fills = [x for x in world.events("fill") if x["label"] == label]
        assert len(fills) == 1 and fills[0]["while_down"] is True
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


async def crash_now(world: World) -> None:
    """The kill point was reached outside a tick (a fill's own stop): the process dies now."""
    assert world.client is not None
    await world.client.close()
    world.fake.killed = False
    world.fake.kill_on = None
    world.bot = None


def test_a_fill_while_down_gets_its_stop_at_the_restart(tmp_path: Path) -> None:
    """Slice 2's stop-limit triggers and fills while the bot is down: no stop protects it. The
    restart replays the fill, places its stop at once (C7) and journals it "while down"."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(later(world, -10))
        await world.tick(later(world, 0.2))
        await world.close(43_550.0, low=43_540.0)
        await world.fill_entry(1, 43_551.0)
        await world.close(43_500.0, low=43_490.0)  # slice 2 working at 43,500
        assert bot.trade is not None
        label = bot.entry_orders.labels[(bot.trade.trade, 2)]
        await kill(world)

        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
        world.fake.now_ms = ms(later(world, 12))
        new = world.fake.trigger(order_id)
        world.fake.fill(new["order_id"], SLICE, 43_499.0)
        assert len(world.fake.stops()) == 1 and world.fake.position == 2 * SLICE

        after = await world.start(later(world, 20), run=RUN)
        await world.tick(later(world, 20.25))
        assert len(world.fake.stops()) == 2
        assert_resumed(world, after)
        [fill] = [x for x in world.events("fill") if x["label"] == label]
        assert fill["while_down"] is True and fill["price"] == 43_499.0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- an exit: resting, part-filled, filled while down -------------------------------------------


def test_killed_as_an_exit_is_sent(tmp_path: Path) -> None:
    """The exit's line is written, its reduce-only limit reaches the exchange, the answer is
    lost: the restart links it by its label; none is placed twice."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(later(world, -10))
        await world.tick(later(world, 0.2))
        await world.close(43_550.0, low=43_540.0)
        await world.fill_entry(1, 43_551.0)
        await crash(
            world,
            world.close(43_500.0, low=43_490.0),
            sends("private/sell", type="limit", reduce_only=True),
        )
        [exit_] = x_orders(world)
        assert bot.trade is not None

        after = await world.start(later(world, 5), run=RUN)
        assert [o["order_id"] for o in x_orders(world)] == [exit_["order_id"]]
        assert_resumed(world, after)
        await world.close(43_510.0)
        labels = [o["label"] for o in x_orders(world)]
        assert len(labels) == len(set(labels)) == 1
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_an_exit_filled_while_down(tmp_path: Path) -> None:
    """Gherkin: given target X1 fills while the bot is down, when it restarts, then the fill is
    journaled "filled while down", the stops are resized to the remaining position, and the
    plan continues (the exit step taken, the break-even move made)."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None
        first = x_orders(world)[0]
        await kill(world)

        world.fake.now_ms = ms(later(world, 9))
        world.fake.fill(first["order_id"], first["amount"], first["price"])
        assert world.fake.position == SLICE

        after = await world.start(later(world, 15), run=RUN)
        await world.tick(later(world, 15.25))
        resumed = after.trade
        assert resumed is not None and resumed.trade == trade.trade
        assert resumed.meta.steps_taken == 1
        [fill] = [x for x in world.events("fill") if x["label"] == first["label"]]
        assert fill["while_down"] is True
        be = math.ceil(43_551.0 * 1.0005 / 0.999 * 2) / 2
        assert [(s["trigger_price"], s["amount"]) for s in world.fake.stops()] == [(be, SLICE)]
        assert_resumed(world, after)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_an_exit_part_filled_while_down(tmp_path: Path) -> None:
    """Half of exit 1 fills while the bot is down: the restart counts it, the stops cover what
    stays open, and the remainder keeps resting once."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert bot.trade is not None
        first = x_orders(world)[0]
        await kill(world)

        world.fake.now_ms = ms(later(world, 9))
        world.fake.fill(first["order_id"], SLICE / 2, first["price"])
        assert world.fake.position == 1.5 * SLICE

        after = await world.start(later(world, 15), run=RUN)
        await world.tick(later(world, 15.25))
        assert_resumed(world, after)
        assert len([o for o in x_orders(world) if o["label"] == first["label"]]) <= 1
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- a stop being moved: the break-even move ----------------------------------------------------


def test_killed_while_moving_the_stops(tmp_path: Path) -> None:
    """Gherkin (#393): given 3 slices open and the bot moving their stops to break-even after
    exit 1, the first edit sent and the bot killed, when it restarts, then the exchange holds
    exactly one stop per open slice at the new price, and the journal says what was found and
    done."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert bot.trade is not None
        await world.fill_entry(3, 43_491.0, CAPPED)
        await world.close(43_495.0)  # slice 3 counted
        first = x_orders(world)[0]
        assert len(world.fake.stops()) == 3
        # exit 1 fills; the bot moves the other stops: the first edit reaches the exchange
        await world.touch(first["price"])
        await crash(
            world,
            world.tick(later(world, 3)),
            sends("private/edit", trigger_price=lambda p: p is not None and p > 43_400.0),
        )
        triggers = sorted(s["trigger_price"] for s in world.fake.stops())
        assert len(set(triggers)) == 2, f"one stop moved, one not: {triggers}"

        after = await world.start(later(world, 10), run=RUN)
        await world.tick(later(world, 10.25))
        stops = world.fake.stops()
        assert len(stops) == 2
        assert len({s["trigger_price"] for s in stops}) == 1, "every stop at the new price"
        assert_resumed(world, after)
        [start] = [x for x in world.events("bot") if x.get("status") == "resumed"]
        assert start["reconciled"]["stops_moved"], "the journal says the move was finished"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- after the restart the X5 ladder and the last exit stay at CALLS -----------------------------


def test_the_restart_s_exits_rest_where_they_rested(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        before = {o["label"]: o["price"] for o in x_orders(world)}
        assert before[max(before)] == CALLS[0][1]
        await kill(world)
        after = await world.start(later(world, 5), run=RUN)
        assert {o["label"]: o["price"] for o in x_orders(world)} == before
        assert_resumed(world, after)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- a re-entry ---------------------------------------------------------------------------------


def test_killed_as_a_re_entry_is_sent_and_it_fills_while_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The re-entry's slice line is written and its stop-limit sent; the bot dies before the
    `exit state` line that keeps its stop its own, and the order fills while it is down. The
    restart protects the fill at the re-entry's own stop (C7), keeps that stop out of the
    break-even moves (`own_stops`), and never takes the re-entry for the build's working
    entry."""
    arm_once(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot = world.bot
        assert bot is not None and bot.trade is not None
        number = bot.trade.trade
        label = f"adl-{RUN}-{number}-2"
        await world.close(43_650.0, low=43_620.0)  # the entry candle
        threshold = expected_threshold(world, 35.0)
        running = Seconds(world, T0 + THIRTY)
        low = math.floor((43_650.0 - threshold - 1.0) * 2) / 2
        end = running.write(1, low)  # the move against: the bot sends the re-entry
        await crash(
            world,
            world.tick(end + timedelta(milliseconds=100)),
            sends("private/buy", label=label),
        )
        [line] = [x for x in world.events("slice") if x.get("reentry")]
        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
        world.fake.now_ms = ms(end + timedelta(seconds=2))
        new = world.fake.trigger(order_id)
        world.fake.fill(new["order_id"], SLICE, 43_650.5)

        after = await world.start(end + timedelta(seconds=8), run=RUN)
        await world.tick(end + timedelta(seconds=8, milliseconds=250))
        resumed = after.trade
        assert resumed is not None and resumed.trade == number
        assert label in resumed.meta.own_stops
        pending = resumed.build.pending
        assert pending is None or pending.number != 2
        [stop] = [s for s in world.fake.stops() if s["label"] == label + "-stop"]
        assert stop["trigger_price"] == line["stop"] and stop["amount"] == SLICE
        assert_resumed(world, after)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- a takeover ---------------------------------------------------------------------------------


def test_killed_after_a_takeover_before_the_bot_path_starts(tmp_path: Path) -> None:
    """The `takeover` line is written; the bot dies before the bot-path shadow's first line
    (#393: "today this leaves no bot path"). The restart keeps the trade the owner's (nothing
    managed), its stops on the exchange, and the bot path starts from the takeover."""

    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        before = await taken_over(world)
        assert before.trade is not None
        await kill(world)
        sent = len(world.fake.requests)

        after = await world.start(later(world, 5), run=RUN)
        assert after.trade is not None and after.trade.taken_over is not None
        assert_resumed(world, after)
        await world.close(43_520.0, low=43_515.0)
        assert order_requests(world, sent) == [], "the restarted bot manages nothing of it"
        entries = [x for x in path_lines(world) if x["event"] == "shadow entry"]
        assert len(entries) == 1 and entries[0]["live_trade"] == before.trade.trade
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- the manual desk ----------------------------------------------------------------------------


def test_killed_as_a_manual_order_is_sent_and_it_fills_while_down(tmp_path: Path) -> None:
    """The owner's manual limit: its `manual` line written and the order sent, the answer lost;
    it fills while the bot is down. The restart takes the manual trade back, protects the fill
    (C7) and places nothing twice."""

    async def scenario() -> None:
        world, bot = await manual_started(tmp_path)
        order = manual_command("order", side="buy", price=43_500.0)
        await crash(world, bot.manual.execute(order, MANUAL_NOW), sends("private/buy"))
        [resting] = manual_order(world)
        world.fake.market_price = world.fake.last_price = 43_500.0  # the market where it filled
        world.fake.fill(resting["order_id"], resting["amount"], 43_500.0)
        assert not world.fake.stops()

        after = await world.start(MANUAL_NOW + timedelta(seconds=5), run=RUN)
        await world.tick(MANUAL_NOW + timedelta(seconds=5, milliseconds=250))
        trade = after.manual.trade
        assert trade is not None and trade.slices[1].label == resting["label"]
        assert [s["label"] for s in world.fake.stops()] == [resting["label"] + "-stop"]
        assert_resumed(world, after)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)
