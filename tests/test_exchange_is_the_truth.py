"""The exchange is the truth (#393), the owner's decision of 2026-12-28
(`docs/product/decisions/2026-12-28-exchange-is-the-truth.md`, PRD v3.46 "Restarts and outages"):

"It should handle it as any other position as we work with the assumption the account is unique
usage of the bot. meaning we lost track of it, but it is ours as nobody else is supposed to be
using this account."

1. A position the journal does not name is the bot's: its side and average from the exchange;
   its stop kept if one rests there, otherwise placed at once by the playbook's stop rule (C7);
   its exits the live rules; no new slice; journaled "found on the exchange". The start is not
   refused for it.
2. Orders the journal does not name are adopted when they fit the position, cancelled otherwise,
   each journaled.
3. What still refuses the start: a position with no average price from the exchange (never
   guessed), a foreign fill inside a journaled trade's replay window, or an exchange position
   the journaled trade's fills do not explain (`tests/test_execution.py`).

No network: `FakeDeribit`, the stores written as the recorders write them (`tests/test_bot.py`).
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.found import trade_number
from agentic_daytrade_lab.bot.journal import FOUND_RULE, BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.trading import entries
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    NOON,
    PUT,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    no_real_trading_key,
    run,
    x_orders,
)
from tests.test_crash_restart import assert_resumed, kill, later

START = NOON + timedelta(seconds=1)  # the 12:00 walls row is known: the bot reads none ahead
RUN_FOUND = "1218115950"


def foreign(order_id: str, **fields: Any) -> dict[str, Any]:
    order = {
        "order_id": order_id,
        "instrument_name": INSTRUMENT,
        "filled_amount": 0.0,
        "order_state": "open",
        "label": "",
        "reduce_only": False,
    }
    order.update(fields)
    return order


def found_lines(world: World) -> list[dict[str, Any]]:
    return world.events("found")


def test_a_position_the_journal_does_not_name_becomes_the_bot_s_trade(tmp_path: Path) -> None:
    """Gherkin: given the account holds a long of 400 USD at 43,550 and the journal names
    nothing, when the bot starts, then it is a bot trade "found on the exchange": the long at
    the exchange's average, a stop placed at once by the playbook's stop rule at the put range
    that holds the average, the build finished; the next closes place no slice, and its exits
    rest by the live rules."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.position = 400.0
        world.fake.average_price = 43_550.0
        bot = await world.start(START)
        trade = bot.trade
        assert trade is not None and trade.trade == trade_number(START)
        assert trade.direction == "buy" and trade.build.ended is not None
        assert FOUND_RULE in trade.build.ended
        # the playbook's stop rule (E4 §4) at the put range holding 43,550
        stores = Stores(tmp_path, "BTC", INSTRUMENT)
        history = stores.closed(timedelta(minutes=5), START - timedelta(days=2), START)
        swings = indicator_set(history, entries.DEFAULT_SETTINGS.swing_fractal).swings
        stop, _ = entries.initial_stop("buy", swings, 43_550.0, START, *PUT)
        [placed] = world.fake.stops()
        assert (placed["trigger_price"], placed["amount"]) == (stop, 400.0)
        assert placed["label"] == f"adl-{RUN_FOUND}-{trade.trade}-1-stop"
        [opened] = world.events("trade")
        assert opened["rule"] == FOUND_RULE and opened["found"] is True
        assert opened["range"] == list(PUT) and opened["stop"] == stop
        assert "the playbook's stop rule" in opened["stop_reason"]
        [start] = world.events("bot")
        assert start["status"] == "resumed" and FOUND_RULE in start["reason"]
        assert start["reconciled"]["position"] == 400.0
        assert_resumed(world, bot)
        position = bot.position()
        assert position is not None and position.average_entry == 43_550.0
        # the live exits from the next close; no new slice
        for price in (43_560.0, 43_570.0):
            await world.close(price)
        assert world.entry_calls() == [], "no new slice for a found position"
        assert x_orders(world), "its exits rest by the live rules"
        assert_resumed(world, bot)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_with_no_wall_range_at_the_average_c7_s_stop_and_the_journal_says_so(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.position = -200.0
        world.fake.average_price = 44_400.0  # between the put and the call ranges
        bot = await world.start(START)
        assert bot.trade is not None and bot.trade.direction == "sell"
        [placed] = world.fake.stops()
        assert (placed["trigger_price"], placed["amount"], placed["direction"]) == (
            44_450.0,
            200.0,
            "buy",
        )
        [opened] = world.events("trade")
        assert "C7's protective stop" in opened["stop_reason"]
        assert "no ranked wall range holds the average" in opened["stop_reason"]
        assert_resumed(world, bot)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_orders_that_fit_are_adopted_the_others_cancelled(tmp_path: Path) -> None:
    """A stop that protects part of the position is kept and resized to it; a reduce-only target
    that fits is adopted as the trade's exit, which the live plan then manages (here it has no
    target there: "no longer a target"); a second stop, a target beyond the position and a buy
    limit (it would add to it) are cancelled as not fitting, each journaled. A restart later
    takes the found trade back with its adopted stop, refusing nothing, placing nothing."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.position = 400.0
        world.fake.average_price = 43_550.0
        orders = [
            foreign("S1", direction="sell", amount=300.0, order_type="stop_market",
                    order_state="untriggered", trigger_price=43_200.0, reduce_only=True),
            foreign("S2", direction="sell", amount=100.0, order_type="stop_market",
                    order_state="untriggered", trigger_price=43_000.0, reduce_only=True),
            foreign("T1", direction="sell", amount=200.0, order_type="limit", price=43_800.0,
                    reduce_only=True),
            foreign("T2", direction="sell", amount=300.0, order_type="limit", price=44_500.0,
                    reduce_only=True),
            foreign("B1", direction="buy", amount=100.0, order_type="limit", price=43_400.0,
                    label="by hand"),
        ]  # fmt: skip
        world.fake.open = {o["order_id"]: o for o in orders}
        bot = await world.start(START)
        assert bot.trade is not None and bot.client.halted is None
        number = bot.trade.trade
        x1 = f"adl-{RUN_FOUND}-{number}-x1"
        assert "S1" in world.fake.open and not {"S2", "T2", "B1"} & set(world.fake.open)
        assert (world.fake.open["S1"]["amount"], world.fake.open["S1"]["trigger_price"]) == (
            400.0,
            43_200.0,
        )
        assert world.fake.stops() == [world.fake.open["S1"]], "the kept stop, no second one"
        actions = {(x["order_id"], x["action"], x.get("role")) for x in found_lines(world)}
        assert actions == {
            ("S1", "adopted", "stop"),
            ("T1", "adopted", "exit"),
            ("S2", "cancelled", None),
            ("T2", "cancelled", None),
            ("B1", "cancelled", None),
        }
        [adopted] = [x for x in world.events("exit order") if x["action"] == "adopt"]
        assert (adopted["label"], adopted["price"], adopted["amount"]) == (x1, 43_800.0, 200.0)
        plan = [
            x for x in world.events("exit order") if x["label"] == x1 and x["action"] != "adopt"
        ]
        if "T1" not in world.fake.open:  # the live plan has no target there
            assert [x["reason"] for x in plan] == ["no longer a target"]
        [start] = world.events("bot")
        assert {"cancel by hand", "cancel S2", "cancel T2"} <= set(start["reconciled"]["sent"])
        assert_resumed(world, bot)

        # killed; the restart takes the found trade back by the journal, the stop by its id
        await kill(world)
        sent = len(world.fake.requests)
        now = later(world, 30)
        assert BotJournal(tmp_path, "BTC").open_trade(now) is not None
        again = await world.start(now, run=RUN_FOUND)
        assert again.trade is not None and again.trade.trade == number
        assert again.client.halted is None
        new = [r.method for r in world.fake.requests[sent:]]
        assert "private/sell" not in new and "private/edit" not in new
        assert world.fake.stops() == [world.fake.open["S1"]]
        assert_resumed(world, again)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_flat_account_s_orders_are_cancelled(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.open = {
            "E1": foreign("E1", direction="buy", amount=100.0, order_type="stop_limit",
                          order_state="untriggered", price=43_610.0, trigger_price=43_600.0),
            "X1": foreign("X1", direction="sell", amount=100.0, order_type="limit",
                          price=44_000.0, reduce_only=True),
        }  # fmt: skip
        bot = await world.start(START)
        assert bot.trade is None and bot.client.ready.is_set()
        assert world.fake.open == {}
        assert {x["order_id"] for x in found_lines(world)} == {"E1", "X1"}
        assert {x["action"] for x in found_lines(world)} == {"cancelled"}
        [start] = world.events("bot")
        assert start["status"] == "started"
        assert sorted(start["reconciled"]["sent"]) == ["cancel E1", "cancel X1"]
        assert_resumed(world, bot)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)
