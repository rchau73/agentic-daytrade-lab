"""The bot's own resting orders on the monitor: published by the bot in its state file, pushed by
the monitor as `bot_orders` on `/ws/market` only when they change (the owner's bot trade lines).
"""

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentic_daytrade_lab.bot.bot_orders import _entry_kind, _entry_order
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.execution.state import Entry, EntryRequest
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.schema import (
    BotOrdersData,
    BotOrdersMessage,
    ManualStateData,
    ManualStateMessage,
)
from agentic_daytrade_lab.trading import reentry
from tests.test_bot import NOON, RUN, World, open_trade, run
from tests.test_manual import command, fill_stop_limit, fresh_state, market_5m, monitor, started


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


NOW = NOON + timedelta(minutes=3)


def written(root: Path) -> BotOrdersData:
    """The bot's orders as the monitor reads them: from the bot's manual state file."""
    state = Channel(root, "BTC").state()
    assert state is not None and state.bot_orders is not None
    return state.bot_orders


def test_the_bot_publishes_its_trade_s_resting_orders(tmp_path: Path) -> None:
    """Given a bot trade with 2 slices filled and a 3rd working, then its state file lists each
    slice's stop with its reason, the working entry at its trigger and each exit step's target
    with its level, with the trade's id and side."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None
        data = written(tmp_path)
        assert (data.run, data.trade_id, data.side, data.stale) == (
            RUN,
            str(trade.trade),
            "buy",
            False,
        )
        prefix = f"adl-{RUN}-{trade.trade}-"
        by_label = {o.label: o for o in data.orders}
        stop1 = by_label[prefix + "1-stop"]
        assert (stop1.role, stop1.name, stop1.slice, stop1.side, stop1.type) == (
            "stop",
            "E1",
            1,
            "sell",
            "stop_market",
        )
        assert (stop1.price, stop1.amount, stop1.status) == (43_100.0, 200.0, "resting")
        assert stop1.reason is not None and stop1.reason.startswith("stop 43,100 = ")
        assert by_label[prefix + "2-stop"].price == 43_100.0
        working = by_label[prefix + "3"]
        assert (working.role, working.kind, working.type, working.side) == (
            "entry",
            "entry",
            "stop_limit",
            "buy",
        )
        assert (working.price, working.trigger_price, working.slice) == (43_490.0, 43_490.0, 3)
        x1 = by_label[prefix + "x1"]
        assert (x1.role, x1.kind, x1.name, x1.step, x1.type, x1.side) == (
            "target",
            "exit",
            "X1",
            1,
            "limit",
            "sell",
        )
        assert x1.levels == ["X2"] and x1.reason is not None and "X2" in x1.reason
        assert by_label[prefix + "x2"].levels == ["X5"]
        # what the exchange holds is what is listed
        resting = {o["label"] for o in world.fake.open.values()}
        assert {o.label for o in data.orders} == resting
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_flat_bot_publishes_no_orders(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON - timedelta(seconds=9))
        assert bot.trade is None
        data = written(tmp_path)
        assert (data.trade_id, data.side, data.orders) == (None, None, [])
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_manual_trade_s_orders_are_not_the_bot_s(tmp_path: Path) -> None:
    """The manual desk lists its own orders; the bot's lines never repeat them."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        bot.market = market_5m()
        start = NOON - timedelta(seconds=9)
        result = await bot.manual.execute(command("order", side="buy", price=43_700.0), start)
        assert result.ok, result.reason
        assert result.label is not None
        await fill_stop_limit(world, result.label, 43_700.0)
        await world.tick(start + timedelta(seconds=1))
        state = Channel(tmp_path, "BTC").state()
        assert state is not None and state.bot_orders is not None
        assert {o.role for o in state.orders} >= {"stop", "target"}
        assert state.bot_orders.orders == []
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_working_re_entry_is_named_by_its_arm() -> None:
    """Generic: the kind comes from the open trade's working labels, whatever arms them."""
    request = EntryRequest(
        trade=7, slice=4, direction="buy", amount=200.0, price=1.0, stop_price=0.5
    )
    entry = Entry(request=request, label="adl-r-7-4")
    signal = reentry.Signal(
        direction="buy",
        level="EMA 9",
        average=1.0,
        time=NOON,
        open=1.0,
        high=1.0,
        low=1.0,
        close=1.0,
        rsi=None,
        stop=0.5,
        reason="re-entry at EMA 9",
    )
    trade = SimpleNamespace(add_label=None, pb_label="adl-r-7-4", pb_arm=signal)
    assert _entry_kind(entry, trade) == "re-entry"  # type: ignore[arg-type]
    assert _entry_kind(entry, SimpleNamespace(add_label="adl-r-7-4", pb_label=None)) == (  # type: ignore[arg-type]
        "breakout add"
    )
    other = SimpleNamespace(add_label=None, pb_label=None, pb_arm=None)
    assert _entry_kind(entry, other) == "entry"  # type: ignore[arg-type]


# --- the monitor -------------------------------------------------------------------------------


def with_orders(channel: Channel, now: datetime, stop: float = 43_100.0) -> None:
    """A running bot's state file whose bot trade has one stop resting at `stop`."""
    fresh_state(channel, now)
    state = channel.state()
    assert state is not None
    orders = BotOrdersData.model_validate(
        {
            "run": RUN,
            "trade_id": "5991984",
            "side": "buy",
            "orders": [
                {
                    "label": f"adl-{RUN}-5991984-1-stop",
                    "trade_id": "5991984",
                    "role": "stop",
                    "kind": "stop",
                    "name": "E1",
                    "slice": 1,
                    "step": None,
                    "side": "sell",
                    "type": "stop_market",
                    "price": stop,
                    "trigger_price": stop,
                    "amount": 200.0,
                    "status": "resting",
                    "levels": [],
                    "reason": "the trade's stop",
                }
            ],
        }
    )
    channel.write_state(state.model_copy(update={"bot_orders": orders, "bot_trade_open": True}))


def page(tmp_path: Path) -> tuple[ManualPage, Channel]:
    channel = Channel(tmp_path, "BTC")
    return ManualPage(channel, "BTC", control=Control(tmp_path, "BTC")), channel


def test_the_monitor_pushes_the_bot_s_orders_only_when_they_change(tmp_path: Path) -> None:
    """The state is rewritten every second; its orders are pushed only when they move."""
    desk, channel = page(tmp_path)
    with_orders(channel, NOW)
    first = desk.messages(NOW)
    assert [m.type for m in first] == ["manual_state", "bot_orders"]
    bot = first[1]
    assert isinstance(bot, BotOrdersMessage) and bot.data is not None
    assert bot.data.orders[0].price == 43_100.0
    # a heartbeat: a new clock, the same orders
    later = NOW + timedelta(seconds=1)
    with_orders(channel, later)
    assert [m.type for m in desk.messages(later)] == ["manual_state"]
    # the bot moved its stop: the line moves
    moved = later + timedelta(seconds=1)
    with_orders(channel, moved, stop=43_480.0)
    out = desk.messages(moved)
    [bot] = [m for m in out if isinstance(m, BotOrdersMessage)]
    assert bot.data is not None and bot.data.orders[0].price == 43_480.0
    # a page that connects gets them at once
    assert [m.type for m in desk.messages(moved, force=True)] == ["manual_state", "bot_orders"]


def test_the_bot_s_orders_go_stale_with_the_bot(tmp_path: Path) -> None:
    desk, channel = page(tmp_path)
    with_orders(channel, NOW)
    desk.messages(NOW)
    out = desk.messages(NOW + timedelta(seconds=6))  # no rewrite for 6 s: the bot is down
    [bot] = [m for m in out if isinstance(m, BotOrdersMessage)]
    assert bot.data is not None and bot.data.stale
    [state] = [m for m in out if isinstance(m, ManualStateMessage)]
    assert state.data is not None and state.data.stale


def test_no_state_file_no_bot_orders(tmp_path: Path) -> None:
    desk, _ = page(tmp_path)
    out = desk.messages(NOW, force=True)
    [bot] = [m for m in out if isinstance(m, BotOrdersMessage)]
    assert bot.data is None


def test_a_state_from_a_bot_before_the_lines_still_reads(tmp_path: Path) -> None:
    desk, channel = page(tmp_path)
    fresh_state(channel, NOW)  # no `bot_orders` field
    state = channel.state()
    assert isinstance(state, ManualStateData) and state.bot_orders is None
    out = desk.messages(NOW, force=True)
    [bot] = [m for m in out if isinstance(m, BotOrdersMessage)]
    assert bot.data is None


def test_a_page_gets_the_bot_s_orders_on_ws_market(tmp_path: Path) -> None:
    client, channel = monitor(tmp_path, NOW)
    with_orders(channel, NOW)
    types = []
    with client.websocket_connect("/ws/market") as ws:
        while "bot_orders" not in types:
            message = ws.receive_json()
            types.append(message["type"])
            if message["type"] == "bot_orders":
                assert message["data"]["orders"][0]["label"].endswith("-1-stop")
                assert message["data"]["trade_id"] == "5991984"
    assert "manual_state" in types


def test_a_triggered_stop_limit_rests_as_its_limit() -> None:
    request = EntryRequest(
        trade=7,
        slice=1,
        direction="buy",
        amount=200.0,
        price=43_502.0,
        stop_price=43_100.0,
        trigger_price=43_500.0,
    )
    entry = Entry(
        request=request, label="adl-r-7-1", order_ids=["a"], order_states={"a": "untriggered"}
    )
    before = _entry_order(entry, None)
    assert before is not None
    assert (before.type, before.price, before.trigger_price, before.status) == (
        "stop_limit",
        43_500.0,
        43_500.0,
        "resting",
    )
    entry.order_ids.append("b")
    entry.order_states["b"] = "open"
    entry.filled_by_orders["b"] = 50.0
    after = _entry_order(entry, None)
    assert after is not None
    assert (after.type, after.price, after.trigger_price, after.amount) == (
        "limit",
        43_502.0,
        None,
        150.0,
    )
    entry.order_states["b"] = "filled"
    assert _entry_order(entry, None) is None
