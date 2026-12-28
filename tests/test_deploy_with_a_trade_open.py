"""Deploys with a trade open (#393, part 5; decision 2026-12-28 "the exchange is the truth"):
"Deploys may restart with a trade open once #393's crash tests pass. They wait only while an
order is in flight and while the price is at a wall."

- The order client counts its order requests sent and not yet answered, and tells the bot.
- The bot writes them to `health/<ASSET>-orders.json`, which `adl-guard` reads
  (`tests/test_guard.py`).
- A restart journals how long the bot was down (`down_since`, `down_s` on the start line).

No network: `FakeDeribit` and `tests/test_bot.py`'s `World`.
"""

from datetime import timedelta
from pathlib import Path

from agentic_daytrade_lab.data import health
from tests.fake_deribit import FakeDeribit
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    no_real_trading_key,
    open_trade,
    run,
)
from tests.test_crash_restart import assert_resumed, kill
from tests.test_execution import buy_stop, make_client
from tests.test_execution import run as run_client


def test_each_order_request_is_counted_in_flight_until_answered() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        told: list[int] = []
        client.on_in_flight = lambda n, ms: told.append(n)
        await client.start()
        assert told == []  # reads are not order requests
        await client.place_entry(buy_stop())
        assert told == [1, 0] and client.orders_in_flight == {}
        await client.close()

    run_client(scenario)


def test_the_bot_keeps_the_flag_the_guard_reads(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        flag = health.orders_in_flight(tmp_path, "BTC")
        assert flag is not None and flag[0] == 0  # written as each request went and came back
        assert bot.client.on_in_flight is not None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_restart_with_a_trade_open_journals_its_downtime(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        await kill(world)
        last = world.lines()[-1]["time"]
        now = world.candles[-1].end + timedelta(minutes=3)
        after = await world.start(now, run=RUN)
        assert after.trade is not None and bot.trade is not None
        assert after.trade.trade == bot.trade.trade
        [start] = [x for x in world.events("bot") if x["status"] == "resumed"]
        assert start["reconciled"]["down_since"] == last
        assert start["reconciled"]["down_s"] > 0
        assert_resumed(world, after)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)
