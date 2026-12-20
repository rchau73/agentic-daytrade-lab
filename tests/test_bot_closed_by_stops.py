"""A trade closed by its stops is closed in the journal (#175).

Trade 5992334 (2026-12-19): 2 slices filled (29,500 USD), a 3rd working; at 17:13:49 UTC exit 1
filled 4,430 USD, the build ended and the stops moved to break-even; at 17:14:03 the stops
filled 210 + 14,540 + 10,320 USD (one stop in two parts). The exchange was flat with no order,
but the journal's card stayed `open`, `stops: []`, with no `trade closed`: the order client
still held an order open that the exchange no longer had (its end never reached the bot), and
the trade waited on it for hours. The replay here is the same shape in the fake world's sizes:
slices of 200 USD, exit 1 one whole slice (#210), the other's stop filled in two parts, 10 + 190.
"""

import math
from datetime import timedelta
from pathlib import Path

from agentic_daytrade_lab.bot.journal import BotJournal, read_open_trade
from agentic_daytrade_lab.bot.trader import RECONCILED
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    RUN,
    SLICE,
    World,
    no_real_trading_key,
    open_trade,
    run,
    until,
    x_orders,
)

# exit 1 closes slice 2 (the latest, on equal risk); slice 1's stop goes to the break-even that
# pays its fees (#210): its fill 43,551 x 1.0005 / 0.999 = 43,616.39, up to the tick
BREAK_EVEN = math.ceil(43_551.0 * 1.0005 / 0.999 * 2) / 2


async def exit_1(world: World) -> None:
    """The price touches exit 1 (slice 2, whole); the next tick takes it: the build ends, the
    other stop goes to the break-even that pays its fees."""
    bot = world.bot
    assert bot is not None and bot.trade is not None
    [x1] = [o for o in x_orders(world) if o["label"].endswith("-x1")]
    await world.touch(x1["price"])
    await world.tick(world.candles[-1].end + timedelta(seconds=7))
    trade = bot.trade
    assert trade is not None and trade.meta.steps_taken == 1
    assert "exit step 1" in str(trade.build.ended)
    assert sorted((s["amount"], s["trigger_price"]) for s in world.fake.stops()) == [
        (SLICE, BREAK_EVEN)
    ]


async def stops_fill(world: World) -> None:
    """The break-even stop fills the rest: slice 1's, in two parts."""
    assert world.client is not None
    [stop] = world.fake.stops()
    world.fake.fill(stop["order_id"], 10.0, BREAK_EVEN)
    world.fake.fill(stop["order_id"], 190.0, BREAK_EVEN)
    await until(lambda: world.client is not None and abs(world.client.state.position) < 1e-9)
    assert world.fake.position == 0


def closed_reasons(world: World, trade: int) -> list[str]:
    return [x["reason"] for x in world.events("trade closed") if x["trade"] == trade]


def test_stops_that_fill_the_rest_after_exit_1_close_the_trade(tmp_path: Path) -> None:
    """Given a trade with exit 1 taken and its stops at break-even, when the stops fill the
    rest, then the journal has `trade closed` and status shows no open trade."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert bot.trade is not None
        number = bot.trade.trade
        await exit_1(world)
        await stops_fill(world)
        await world.tick(world.candles[-1].end + timedelta(seconds=14))  # no close needed
        assert bot.trade is None
        assert closed_reasons(world, number) == ["flat"]
        now = world.candles[-1].end + timedelta(seconds=15)
        assert read_open_trade(tmp_path, "BTC", now).headline() == "no open trade"
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_the_replay_of_trade_5992334_ends_with_the_trade_closed(tmp_path: Path) -> None:
    """A replay of the 2026-12-19 events: the working slice's end never reaches the bot (the
    exchange no longer lists it, the cancel finds nothing), exit 1, then the stops fill the
    rest. The exchange is flat with no order: the trade closes as reconciled, and only then
    is the exchange asked."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and world.client is not None
        number = trade.trade
        working = f"adl-{RUN}-{number}-3"
        # the exchange drops the working slice; its update is lost
        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == working]
        world.fake.open.pop(order_id)
        await exit_1(world)  # the build ends; the cancel of slice 3 answers order_not_found
        assert world.client.state.entries[working].state == "untriggered"
        positions = len(world.fake.called("private/get_position"))
        for second in (8, 9, 10):  # a trade still open: the ticks ask the exchange nothing
            await world.tick(world.candles[-1].end + timedelta(seconds=second))
        assert len(world.fake.called("private/get_position")) == positions

        await stops_fill(world)
        await world.tick(world.candles[-1].end + timedelta(seconds=14))
        assert bot.trade is None, "flat on the exchange with no order: the trade is closed"
        assert closed_reasons(world, number) == [RECONCILED]
        assert len(world.fake.called("private/get_position")) == positions + 1
        assert world.client.state.entries[working].state == "cancelled"
        card = world.events("open trade")[-1]
        assert (card["status"], card["open"], card["stops"]) == ("closed", 0.0, [])
        now = world.candles[-1].end + timedelta(seconds=15)
        assert BotJournal(tmp_path, "BTC").open_trade(now) is None
        assert read_open_trade(tmp_path, "BTC", now).headline() == "no open trade"
        # the bot can trade again: nothing of the old trade counts, the position matches
        assert bot.account_state(now).open_slices == 0
        assert world.client.state.check_position(world.fake.position) is None
        await world.client.close()

    run(scenario)


def test_a_trade_the_exchange_holds_flat_is_reconciled_at_start(tmp_path: Path) -> None:
    """Given a journal with an open trade, and the exchange flat with no order (the stops filled
    while the bot was down), when the bot starts, then the trade is closed as reconciled and
    the bot is free to trade."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert bot.trade is not None and world.client is not None
        number = bot.trade.trade
        await exit_1(world)
        await world.client.close()  # the bot is down
        for stop in list(world.fake.stops()):
            world.fake.fill(stop["order_id"], stop["amount"], BREAK_EVEN)
        world.fake.open.clear()  # the exchange dropped what was left: flat, no order
        assert world.fake.position == 0

        now = world.candles[-1].end + timedelta(seconds=20)
        assert BotJournal(tmp_path, "BTC").open_trade(now) is not None
        after = await world.start(now, run=RUN)
        assert after.trade is None
        assert closed_reasons(world, number) == [RECONCILED]
        started = world.events("bot")[-1]
        assert started["status"] == "resumed" and RECONCILED in started["reason"]
        assert BotJournal(tmp_path, "BTC").open_trade(now) is None
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_a_trade_waiting_for_its_first_slice_is_kept_at_start(tmp_path: Path) -> None:
    """A restart with a trade decided but nothing filled and nothing resting takes it over: the
    next close places its slice. Only a trade that has filled or ended is reconciled."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(world.candles[-1].end - timedelta(seconds=10))
        await world.tick(world.candles[-1].end + timedelta(milliseconds=200))
        trade = bot.trade
        assert trade is not None and trade.build.ended is None
        assert world.client is not None
        await world.client.close()
        world.fake.open.clear()  # its working stop gone: nothing rests, nothing filled

        now = world.candles[-1].end + timedelta(seconds=10)
        after = await world.start(now, run=RUN)
        assert after.trade is not None and after.trade.trade == trade.trade
        assert world.events("trade closed") == []
        assert world.client is not None
        await world.client.close()

    run(scenario)
