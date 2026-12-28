"""Outages (#393, part 4; decision 2026-12-28 "the exchange is the truth"): "At every start and
every reconnect, the bot reads them, adopts them and journals the difference."

The connection drops with a trade open; while it is down a slice fills and an order the bot did
not place appears. At the reconnect the client replays the fills, protects them, cancels the
foreign order (its stops placed first), and the bot journals `bot` `reconnected`, "reconciled
while down", with what it read and did and how long it was down; the fill line says
`while_down`.

No network: `FakeDeribit` and `tests/test_bot.py`'s `World`.
"""

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest

from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    no_real_trading_key,
    open_trade,
    run,
    until,
)
from tests.test_crash_restart import assert_resumed


def test_a_fill_and_a_foreign_order_while_disconnected_are_reconciled_and_journaled(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        client = world.client
        assert trade is not None and client is not None
        third = bot.entry_orders.labels[(trade.trade, 3)]
        [order_id] = [o for o, v in world.fake.open.items() if v["label"] == third]

        world.fake.drop()
        await until(lambda: not client.ready.is_set())
        world.fake.connections[-1].inbox = asyncio.Queue()  # what happens now reaches no one
        new = world.fake.trigger(order_id)
        world.fake.fill(new["order_id"], 100.0, 43_480.0, push_order=False, push_trade=False)
        world.fake.open["999"] = {
            "order_id": "999",
            "instrument_name": INSTRUMENT,
            "direction": "sell",
            "amount": 100.0,
            "filled_amount": 0.0,
            "order_type": "limit",
            "order_state": "open",
            "price": 45_000.0,
            "label": "by hand",
        }
        await until(lambda: client.reconnects == 1, within=5.0)
        assert client.halted is None and "999" not in world.fake.open
        entry = client.state.entries[third]
        assert entry.filled == 100.0 and entry.protected

        await world.tick(world.candles[-1].end + timedelta(seconds=3))
        [line] = [x for x in world.events("bot") if x["status"] == "reconnected"]
        assert "reconciled while down" in line["reason"]
        reconciled = line["reconciled"]
        assert reconciled["position"] == world.fake.position
        assert len(reconciled["fills_while_down"]) == 1
        assert "cancel by hand" in reconciled["sent"]
        assert reconciled["down_since"] is not None and reconciled["down_s"] >= 0
        [fill] = [x for x in world.events("fill") if x.get("label") == third]
        assert fill["while_down"] is True
        assert_resumed(world, bot)
        await client.close()

    run(scenario)


def test_a_reconnect_with_nothing_missed_is_journaled_too(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        client = world.client
        assert client is not None
        world.fake.drop()
        await until(lambda: client.reconnects == 1, within=5.0)
        await world.tick(world.candles[-1].end + timedelta(seconds=3))
        [line] = [x for x in world.events("bot") if x["status"] == "reconnected"]
        assert line["reconciled"]["fills_while_down"] == []
        assert line["reconciled"]["sent"] == []
        await world.tick(world.candles[-1].end + timedelta(seconds=4))
        assert len([x for x in world.events("bot") if x["status"] == "reconnected"]) == 1
        assert bot.trade is not None
        await client.close()

    run(scenario)


# --- the monitor: "Bot offline since HH:MM BRT" -------------------------------------------------


def test_the_freshness_message_says_when_the_bot_was_last_connected(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from agentic_daytrade_lab.data import health
    from agentic_daytrade_lab.monitor.app import MarketService, bot_link_reader
    from agentic_daytrade_lab.monitor.market import Market
    from tests.test_monitor import T0, quiet

    now = datetime(2026, 12, 28, 20, 0, tzinfo=UTC)
    read = bot_link_reader(tmp_path, "BTC")
    assert read(now) is None  # never stamped
    service = MarketService(Market("BTC", [], started=T0), quiet, bot_link=read, clock=lambda: now)
    assert service.freshness().data.bot_link is None

    health.write_bot_connected(tmp_path, "BTC", now - timedelta(seconds=10))
    link = service.freshness().model_dump(mode="json")["data"]["bot_link"]
    assert link == {"connected_at": "2026-12-28T19:59:50.000Z", "age_s": 10.0, "connected": True}

    health.write_bot_connected(tmp_path, "BTC", now - timedelta(minutes=13))
    link = service.freshness().model_dump(mode="json")["data"]["bot_link"]
    assert link["connected"] is False and link["age_s"] == 780.0


def test_an_unreadable_stamp_is_logged_and_gives_no_answer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from datetime import UTC, datetime

    from agentic_daytrade_lab.data import health
    from agentic_daytrade_lab.monitor.app import bot_link_reader

    path = health.bot_health_path(tmp_path, "BTC")
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    assert bot_link_reader(tmp_path, "BTC")(datetime(2026, 12, 28, tzinfo=UTC)) is None
    assert "bot link: cannot read" in caplog.text
