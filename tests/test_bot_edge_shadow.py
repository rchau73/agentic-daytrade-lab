"""The edge first exit in shadow beside the live trade (PRD v3.43): journals, changes nothing.

The same full trade of `tests/test_bot.py` (two slices, exit 1 on touch, the break-even stops)
is run with the shadow off and on: the orders sent and every journal line but the shadow's are
identical, fill for fill. The World's trade is a close-inside buy, not a continuation pullback:
with the decision's scope it gets no shadow; with `pullbacks_only=False` it is followed. No
network: `FakeDeribit`, the stores written as the recorders write them."""

from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.first_exit_edge import EdgeShadowSettings
from agentic_daytrade_lab.shadow.first_exit_edge_live import EdgeExitShadow
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401 (the scenarios' autouse fixtures)
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    ms,
    open_trade,
    run,
)


class EdgeWorld(World):
    """`World` whose bot carries the edge shadow, or not."""

    edge: EdgeShadowSettings | None = None

    async def start(self, now: Any, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        journal = BotJournal(self.root, "BTC")
        stores = Stores(self.root, "BTC", INSTRUMENT)
        self.bot = Bot(
            self.client,
            stores,
            journal,
            Control(self.root, "BTC"),
            exit_settings=self.exit_settings,
            edge_exit=None if self.edge is None else EdgeExitShadow(stores, journal, self.edge),
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot


async def a_full_trade(world: EdgeWorld) -> None:
    bot = await open_trade(world)
    trade = bot.trade
    assert trade is not None
    for price in (43_650.0, 43_720.0, 43_800.0, 43_900.0, 44_000.0, 44_100.0, 44_150.0):
        await world.close(price)
    assert trade.meta.steps_taken == 1  # exit 1 filled on touch
    stop = {s["trigger_price"] for s in world.fake.stops()}.pop()
    await world.fire_stops(stop)
    await world.close(43_700.0, low=stop - 10)  # the candle shows the print the stops took
    assert bot.trade is None
    assert world.client is not None
    await world.client.close()


def outcome(root: Path, edge: EdgeShadowSettings | None) -> tuple[list[Any], list[dict[str, Any]]]:
    world = EdgeWorld.at_noon(root)
    world.edge = edge
    run(lambda: a_full_trade(world))
    calls = [(r.method, r.params) for r in world.fake.requests]
    return calls, world.lines()


def mine(line: dict[str, Any]) -> bool:
    return line.get("setup") == fe.SETUP


def test_the_live_trade_is_the_same_fill_for_fill_with_the_shadow_on(tmp_path: Path) -> None:
    off_calls, off_lines = outcome(tmp_path / "off", None)
    on_calls, on_lines = outcome(tmp_path / "on", EdgeShadowSettings(pullbacks_only=False))
    assert on_calls == off_calls
    assert [x for x in on_lines if not mine(x)] == off_lines
    shadow = [x for x in on_lines if mine(x)]
    assert shadow and shadow[0]["event"] == "shadow entry"
    assert all(x["shadow"] is True and isinstance(x["trade"], str) for x in shadow)
    [opened] = [x for x in off_lines if x.get("event") == "trade"]
    assert {x["live_trade"] for x in shadow} == {opened["trade"]}
    assert {x["trade"] for x in shadow} == {f"E-{opened['trade']}"}
    exits_ = [x for x in shadow if x["event"] == "shadow exit"]
    # two slices and an average beyond the range: the ladder's X2 is nearer than the edge, so
    # the shadow's first exit is the live one, at the same price
    [live_exit] = [x for x in off_lines if x.get("event") == "exit"]
    assert (exits_[0]["exit"], exits_[0]["price"]) == ("first exit", live_exit["price"])
    assert exits_[0]["levels"] == ["X2"] == live_exit["levels"]
    assert exits_ and exits_[-1]["final"] is True  # it ended with the live trade's stops
    assert exits_[-1]["exit"] == "break-even"
    assert exits_[-1]["result_btc"] is not None


def test_a_close_inside_trade_gets_no_shadow(tmp_path: Path) -> None:
    off_calls, off_lines = outcome(tmp_path / "off", None)
    on_calls, on_lines = outcome(tmp_path / "on", EdgeShadowSettings())
    assert on_calls == off_calls and on_lines == off_lines
    assert not [x for x in on_lines if mine(x)]
