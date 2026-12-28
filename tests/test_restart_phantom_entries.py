"""#398: after a restart, the trade's old cancelled or replaced entries came back as "sending".

Trade 5994919 (2026-12-28, restarts at 16:22 and 16:47 BRT): 8 working stop-limit entries the
flow gate had cancelled, or that a later slice replaced (no cancel line), were adopted from the
journal with no order on the exchange and no fill, so they stayed "sending" in the bot's orders,
even after the trade closed. The fix: `resume` closes each adopted entry the exchange neither
holds nor filled (`ExecutionState.close_unseen`, "not on the exchange at restart"), the bot
journals the ones its journal never closed, and `bot_orders` lists only the open trade's.

No network: `FakeDeribit` and the stores of `tests/test_bot.py`'s `World`.
"""

from datetime import timedelta
from pathlib import Path

from agentic_daytrade_lab.bot.bot_orders import bot_orders
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.execution.client import NOT_AT_RESTART
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    flow_rows,
    no_real_trading_key,
    open_trade,
    run,
)


def entry_orders(bot: Bot) -> list[tuple[str, str]]:
    return [(o.label, o.status) for o in bot_orders(bot).orders if o.role == "entry"]


async def cancel_then_replace(world: World, bot: Bot) -> tuple[str, str]:
    """`open_trade`'s slices 1 and 2 filled, slice 3 working; the flow turns to sellers (the
    gate cancels slice 3), then back to buyers (slice 4 at the last close). Returns the labels
    of slices 3 and 4."""
    assert bot.trade is not None
    number = bot.trade.trade
    flow = FlowStore(world.root)
    at = world.candles[-1].end + timedelta(seconds=7)
    flow.write_recent(INSTRUMENT, flow_rows(at, buy=1.0, sell=3.0))
    flow.write_latest(INSTRUMENT, at, at)
    await world.tick(at + timedelta(milliseconds=200))
    cancelled = [x for x in world.events("cancelled") if x["slice"] == 3]
    assert len(cancelled) == 1 and "flow gate no-go" in cancelled[0]["reason"]
    again = at + timedelta(seconds=1)
    flow.write_recent(INSTRUMENT, flow_rows(again))
    flow.write_latest(INSTRUMENT, again, again)
    await world.tick(again + timedelta(milliseconds=200))
    third, fourth = f"adl-{RUN}-{number}-3", f"adl-{RUN}-{number}-4"
    assert [o["label"] for o in world.fake.open.values() if o["order_type"] == "stop_limit"] == [
        fourth
    ]
    return third, fourth


def test_an_entry_the_gate_cancelled_is_not_sending_after_a_restart(tmp_path: Path) -> None:
    """Gherkin (#398): an entry cancelled by the gate, then a restart, gives no "sending"
    order; the bot's slices and build are as before, and its working entry still works."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        third, fourth = await cancel_then_replace(world, bot)
        assert entry_orders(bot) == [(fourth, "resting")]
        assert world.client is not None
        await world.client.close()
        cancels = len(world.events("cancelled"))

        after = await world.start(world.candles[-1].end + timedelta(seconds=20), run=RUN)
        assert entry_orders(after) == [(fourth, "resting")]
        state = after.client.state
        assert state.entries[third].state == "cancelled"
        assert len(world.events("cancelled")) == cancels, "the journal had closed it already"
        trade = after.trade
        assert trade is not None
        assert [s.number for s in trade.build.slices] == [1, 2]
        assert trade.build.pending is not None and trade.build.pending.number == 4
        # the next close moves slice 4; slice 3 is never sent again
        await world.close(43_480.0, low=43_470.0)
        assert [p["label"] for p in world.entry_calls()].count(third) == 1
        assert world.fake.called("private/edit")[-1]["trigger_price"] == 43_480.0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_slice_replaced_with_no_line_is_closed_and_journaled_at_the_restart(
    tmp_path: Path,
) -> None:
    """The working entry is gone from the exchange with no cancel line (replaced by the next
    slice; or its cancel line lost): the restart closes it "not on the exchange at restart",
    journals it once, and lists no "sending" order; the next close places the next slice."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        _, fourth = await cancel_then_replace(world, bot)
        assert world.client is not None
        await world.client.close()
        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == fourth]
        world.fake.open.pop(order_id)  # gone, and the journal never said so

        after = await world.start(world.candles[-1].end + timedelta(seconds=20), run=RUN)
        assert entry_orders(after) == []
        assert after.client.unseen == (fourth,) or fourth in after.client.unseen
        [line] = [x for x in world.events("cancelled") if x["slice"] == 4]
        assert NOT_AT_RESTART in line["reason"]
        trade = after.trade
        assert trade is not None and trade.build.pending is None
        await world.close(43_480.0, low=43_470.0)
        last = world.entry_calls()[-1]
        assert last["label"] == f"adl-{RUN}-{trade.trade}-5", "the next slice, never 4 again"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_closed_trade_lists_no_bot_order(tmp_path: Path) -> None:
    """A trade with cancelled entries in its history, resumed and then closed: the bot's
    orders are empty."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        await cancel_then_replace(world, bot)
        assert world.client is not None
        await world.client.close()
        after = await world.start(world.candles[-1].end + timedelta(seconds=20), run=RUN)
        await world.fire_stops(43_000.0)
        world.fake.open.clear()  # the working entry and the exits went with the close
        await world.tick(world.candles[-1].end + timedelta(seconds=30))
        await world.close(43_000.0)
        assert after.trade is None
        assert bot_orders(after).orders == []
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)
