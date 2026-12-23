"""No resend loop once the exchange went flat behind a halt, and a long disconnect is loud (#242).

Trade 5993023 (2026-12-22): its stop filled on the exchange while the order client's connection
kept dropping, and the reconcile never read that fill. The position check halted trading (right),
but the bot still held the trade open by its own fills and sent its resting exits again every
30 s for 11 hours, each refused as `invalid_reduce_only_order` (11030). Then the reconnect died
and the bot stayed offline ~20 h with nothing to say so.
"""

import logging
from datetime import timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.trader import EXCHANGE_FLAT
from agentic_daytrade_lab.data import health
from tests.fake_deribit import Error
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    World,
    no_real_trading_key,
    open_trade,
    run,
    x_orders,
)

REFUSED = Error("invalid_reduce_only_order", 11030)
SENDS = ("private/buy", "private/sell", "private/edit")


def test_no_resend_loop_after_the_exchange_went_flat(tmp_path: Path) -> None:
    """Given trading is halted because the exchange is flat and the journal holds an open trade,
    then no resting exit is sent again, and the trade is closed with reason "exchange flat"."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        await world.close(43_495.0)  # one more close: the resting exits are placed
        client, fake = world.client, world.fake
        assert bot.trade is not None and client is not None
        assert x_orders(world), "the trade's exits rest on the exchange"
        number = bot.trade.trade
        # the stops fill while the connection is down; the reconcile never reads those fills
        for stop in list(fake.stops()):
            fake.fill(stop["order_id"], stop["amount"], 43_400.0, False, False)
        fake.open.clear()  # nothing rests on the exchange any more: flat, no order
        assert fake.position == 0 and abs(client.state.position) > 0
        client.state.halt(
            f"after a reconnect, {client.state.check_position(fake.position)}"
        )  # what `_reconcile_after_gap` does
        fake.refuse = dict.fromkeys(SENDS, REFUSED)  # Deribit refuses a reduce-only when flat
        sent = len(fake.requests)

        await world.close(43_480.0)
        assert bot.trade is None
        closed = [x for x in world.events("trade closed") if x["trade"] == number]
        assert [x["reason"] for x in closed] == [EXCHANGE_FLAT]
        for _ in range(3):  # the next closes: nothing more of that trade
            await world.close(43_470.0)
        assert [r.method for r in fake.requests[sent:] if r.method in SENDS] == []
        assert not [x for x in world.events("error") if x.get("trade") == number]
        now = world.candles[-1].end + timedelta(seconds=1)
        assert BotJournal(tmp_path, "BTC").open_trade(now) is None
        await client.close()

    run(scenario)


def test_a_long_disconnect_is_logged_and_fails_the_healthcheck(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Given the order client has not been ready for minutes, then an ERROR is logged once a
    minute after the first two, `connection_ok` is false, and the healthcheck's stamp ages
    until the check fails past 5 minutes."""
    caplog.set_level(logging.INFO)

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        start = world.candles[-1].end + timedelta(seconds=1)
        bot = await world.start(start)
        client = world.client
        assert client is not None
        bot._watch_connection(start)
        assert health.check("bot", tmp_path, "BTC", start) == 0  # connected: stamped

        client.ready.clear()  # the connection is lost; the reconnect keeps failing
        assert bot.account_state(start).connection_ok is False
        for second in range(0, 6 * 60 + 1, 5):
            bot._watch_connection(start + timedelta(seconds=second))
        alarms = [
            r for r in caplog.records if r.levelno == logging.ERROR and "not connected" in r.message
        ]
        # over 2 min: at 2:05, then once a minute (3:05, 4:05, 5:05) up to 6:00
        assert len(alarms) == 4
        assert health.check("bot", tmp_path, "BTC", start + timedelta(minutes=4)) == 0
        assert health.check("bot", tmp_path, "BTC", start + timedelta(minutes=5, seconds=1)) == 1

        client.ready.set()  # reconnected: stamped again, the alarm reset
        back = start + timedelta(minutes=7)
        bot._watch_connection(back)
        assert health.check("bot", tmp_path, "BTC", back) == 0
        assert bot.not_ready_since is None
        await client.close()

    run(scenario)
