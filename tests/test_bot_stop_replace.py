"""C7 (PRD v3.33, #281): the bot re-places its own refused stop at once.

A bot slice's protective stop the exchange refused is placed again at the next tick, journaled
`protective stop` (`retry`, then `stop`), and the stop halt lifts once it rests; refused again,
the slice is closed at market (`flatten`). Any other halt (a mismatch, a reconnect) stays.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot import journal as bj
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    NOON,
    SLICE,
    World,
    no_real_trading_key,
    run,
    until,
)


async def slice_1_unprotected(world: World, refusals: int) -> str:
    """12:00's look-to-buy, slice 1 working; it fills and the exchange refuses its stop."""
    bot = await world.start(NOON - timedelta(seconds=10))
    await world.tick(NOON + timedelta(milliseconds=200))
    await world.close(43_550.0, low=43_540.0)  # not filled: the stop moves to 43,550
    trade = bot.trade
    assert trade is not None and world.client is not None
    label = bot.entry_orders.labels[(trade.trade, 1)]
    world.fake.refuse_stops = refusals
    [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
    new = world.fake.trigger(order_id)
    world.fake.fill(new["order_id"], SLICE, 43_551.0)
    entry = world.client.state.entries[label]
    await until(lambda: entry.stop is not None and entry.stop.refused)
    assert world.client.state.halt_cause == "stop"
    assert not [s for s in world.fake.stops() if s["label"] == label + "-stop"]
    return label


def stop_lines(world: World, action: str) -> list[dict[str, Any]]:
    return [x for x in world.events(bj.PROTECTIVE_STOP) if x.get("action") == action]


def resting_stop(world: World, label: str) -> dict[str, Any] | None:
    return next((s for s in world.fake.stops() if s["label"] == label + "-stop"), None)


def test_a_refused_bot_stop_is_placed_again_and_the_halt_lifts(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        label = await slice_1_unprotected(world, refusals=1)
        client = world.client
        assert client is not None and world.bot is not None
        trade = world.bot.trade
        assert trade is not None
        await world.tick(world.candles[-1].end + timedelta(seconds=1))
        stop = resting_stop(world, label)
        assert stop is not None and stop["amount"] == SLICE
        [retry] = stop_lines(world, "retry")
        assert (retry["trade"], retry["label"], retry["slice"], retry["role"]) == (
            trade.trade,
            label + "-stop",
            1,
            "stop",
        )
        assert (retry["attempt"], retry["tries"]) == (1, 1)
        [placed] = stop_lines(world, "stop")
        assert (placed["label"], placed["amount"]) == (label + "-stop", SLICE)
        assert placed["price"] == stop["trigger_price"]
        assert not stop_lines(world, "flatten")
        assert client.halted is None
        [lifted] = [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        assert lifted["reason"] == f"halt lifted: stop {label}-stop resting, position matches"
        assert "failed" in lifted["halt"]
        await world.tick(world.candles[-1].end + timedelta(seconds=2))
        assert len(stop_lines(world, "retry")) == 1  # resting: nothing asked again
        await client.close()

    run(scenario)


def test_a_bot_stop_refused_twice_closes_its_slice_at_market(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        label = await slice_1_unprotected(world, refusals=2)
        client = world.client
        assert client is not None and world.bot is not None
        trade = world.bot.trade
        assert trade is not None
        await world.tick(world.candles[-1].end + timedelta(seconds=1))
        assert world.fake.position == 0
        [flatten] = stop_lines(world, "flatten")
        assert (flatten["trade"], flatten["slice"], flatten["amount"]) == (trade.trade, 1, SLICE)
        assert flatten["reason"] == (
            "C7: slice 1's stop could not be placed (the exchange refused it again): "
            "the slice closed at market"
        )
        assert trade.stop_closed == {label: flatten["label"]}
        assert client.state.entries[label].open_amount == 0
        await world.tick(world.candles[-1].end + timedelta(seconds=2))
        closes = [x for x in world.events("fill") if x["kind"] == "close"]
        assert [x["label"] for x in closes] == [flatten["label"]]
        assert len(stop_lines(world, "flatten")) == 1  # never twice
        assert len(stop_lines(world, "retry")) == 1
        assert client.halted is not None  # no stop rests: the halt stays
        await client.close()

    run(scenario)


def test_a_mismatch_halt_does_not_lift_when_the_bot_stop_rests_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        label = await slice_1_unprotected(world, refusals=1)
        client = world.client
        assert client is not None
        world.fake.position += 10.0  # the exchange holds what the bot's fills do not explain
        for second in range(1, 15, 3):
            await world.tick(world.candles[-1].end + timedelta(seconds=second))
        assert resting_stop(world, label) is not None  # the stop rests again...
        assert client.halted and "exchange position" in client.halted  # ...the halt stays
        assert client.state.halt_cause == "other"
        assert not [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        await client.close()

    run(scenario)


def test_a_reconnect_halt_stays_while_the_bot_stop_is_placed_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        label = await slice_1_unprotected(world, refusals=1)
        client = world.client
        assert client is not None
        client.state.halt("after a reconnect, an order the bot did not open")
        for second in range(1, 15, 3):
            await world.tick(world.candles[-1].end + timedelta(seconds=second))
        assert resting_stop(world, label) is not None
        assert client.halted == "after a reconnect, an order the bot did not open"
        assert not [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        await client.close()

    run(scenario)
