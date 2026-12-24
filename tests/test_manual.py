"""Manual trading from the monitor (#269, PRD E9, C13): one test per Gherkin scenario, then the
others the issue asks for (the auto switch, the bot paused by a manual trade, a restart, the
manual book, the channel, the journal's context).

No network and no real order: Deribit is `FakeDeribit`, the stores are written as the recorders
write them (`tests/test_bot.py`'s `World`), the monitor runs in `TestClient`.
"""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.manual import ManualTrade, _read
from agentic_daytrade_lab.bot.manual_channel import Channel, ManualCommand, new_id
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import BooksStore, books_state
from agentic_daytrade_lab.monitor.manual import ManualPage, same_origin
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.mode_ledger import fold
from agentic_daytrade_lab.monitor.schema import ManualBookData, ManualStateData
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading import manual as rules
from agentic_daytrade_lab.trading.constitution import (
    MANUAL_DRAWDOWN,
    AccountState,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    b_in_btc,
    c13_limits,
    cap_slice,
    check_order,
    close_all_due,
    drawdown_room,
    manual_goal,
    manual_slice_amount,
    worst_case_loss,
)
from tests.test_bot import (
    DAY,
    NOON,
    RUN,
    World,
    book,
    open_trade,
    run,
    until,
    wall_row,
)
from tests.test_bot import SLICE as BOT_SLICE
from tests.test_monitor import Clock, candles, quiet

SLICE = 3 * BOT_SLICE
"""A manual click (PRD v3.33): 3 x the C2 slice, 600 USD of B 1,000 on a normal day."""

LAST = 43_600.0
START = NOON - timedelta(seconds=10)
NOW = NOON - timedelta(seconds=9)  # before the 12:00 close: the bot has decided nothing yet


async def started(root: Path) -> tuple[World, Bot]:
    """The stores at 11:59:50, the last price 43,600, the bot flat: no decision yet."""
    world = World.at_noon(root)
    WallStore(root).append(wall_row(NOON - timedelta(minutes=1)))  # C10: walls a minute old
    world.fake.last_price = LAST
    world.fake.market_price = LAST
    bot = await world.start(START)
    return world, bot


def command(kind: str, at: datetime = NOW, **fields: Any) -> ManualCommand:
    return ManualCommand(id=new_id(), kind=kind, at=at, **fields)  # type: ignore[arg-type]


def manual_lines(world: World, action: str | None = None) -> list[dict[str, Any]]:
    return [x for x in world.events("manual") if action is None or x.get("action") == action]


def manual_order(world: World, suffix: str = "") -> list[dict[str, Any]]:
    return [
        o for o in world.fake.open.values() if "-m" in o["label"] and o["label"].endswith(suffix)
    ]


async def fill_stop_limit(world: World, label: str, price: float, amount: float = SLICE) -> None:
    assert world.client is not None
    world.fake.market_price = world.fake.last_price = price  # the market is where it filled
    [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
    new = world.fake.trigger(order_id)
    world.fake.fill(new["order_id"], amount, price)
    entry = world.client.state.entries[label]
    await until(lambda: entry.stop is not None and entry.stop.resting)


async def fill_limit(world: World, label: str, price: float, amount: float = SLICE) -> None:
    assert world.client is not None
    world.fake.market_price = world.fake.last_price = price  # the market is where it filled
    [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
    world.fake.fill(order_id, amount, price)
    entry = world.client.state.entries[label]
    await until(lambda: entry.stop is not None and entry.stop.resting)


def market_5m(ema9: float = 43_800.0) -> exits.Market5m:
    """A 5-minute close below EMA 9, SMA 20 and VWAP, each a long's exit level."""
    return exits.Market5m(
        time=NOON - timedelta(minutes=5),
        close=LAST,
        ema9=ema9,
        sma20=43_900.0,
        vwap=44_000.0,
        rsi=50.0,
        atr=40.0,
    )


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_a_long_above_the_market_is_a_buy_stop_with_its_bracket(tmp_path: Path) -> None:
    """Given the last price and no trade open, when the owner posts a manual buy above it, then a
    buy stop-limit of one slice rests there; when it fills, a stop rests 50 points below and a
    reduce-only target at the first exit level the bot's rules give."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        bot.market = market_5m()  # the last 5-minute close: EMA 9 at 43,800, the first exit
        result = await bot.manual.execute(command("order", side="buy", price=43_700.0), NOW)
        assert result.ok, result.reason
        trade = bot.manual.trade
        assert trade is not None
        label = f"adl-{RUN}-m{trade.trade}-1"
        [entry] = world.entry_calls()
        assert (entry["type"], entry["amount"], entry["trigger_price"], entry["price"]) == (
            "stop_limit",
            SLICE,
            43_700.0,
            43_702.0,
        )
        assert entry["label"] == label == result.label
        await fill_stop_limit(world, label, 43_700.0)
        await world.tick(NOW + timedelta(seconds=1))
        [stop] = world.fake.stops()
        assert (stop["trigger_price"], stop["amount"], stop["label"]) == (
            43_650.0,
            SLICE,
            label + "-stop",
        )
        [target] = manual_order(world, "-tp")
        assert (target["order_type"], target["price"], target["amount"]) == (
            "limit",
            43_800.0,
            SLICE,
        )
        assert target["reduce_only"] and target["direction"] == "sell"
        [placed] = manual_lines(world, "target")
        assert placed["levels"] == ["X1"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_with_no_exit_level_the_target_is_50_points_in_favour(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        assert bot.market is None  # no 5-minute close read yet: no level
        result = await bot.manual.execute(command("order", side="buy", price=43_700.0), NOW)
        assert result.label is not None
        await fill_stop_limit(world, result.label, 43_700.0)
        await world.tick(NOW + timedelta(seconds=1))
        [target] = manual_order(world, "-tp")
        assert target["price"] == 43_750.0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_long_below_the_market_is_a_limit(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        result = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert result.ok, result.reason
        [entry] = world.entry_calls()
        assert (entry["type"], entry["amount"], entry["price"]) == ("limit", SLICE, 43_500.0)
        assert "trigger_price" not in entry and not entry.get("post_only")
        assert not world.fake.stops()  # the bracket rests from the fill (C7)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_oco_the_target_fills_the_stop_is_cancelled(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        result = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert result.label is not None
        await fill_limit(world, result.label, 43_500.0)
        await world.tick(NOW + timedelta(seconds=1))
        assert world.fake.stops() and manual_order(world, "-tp")
        await world.touch(43_550.0)  # the target (50 points: no level) fills
        await until(lambda: not world.fake.stops())
        await world.tick(NOW + timedelta(seconds=2))
        assert world.fake.position == 0
        assert not manual_order(world)
        assert bot.manual.trade is None
        [closed] = manual_lines(world, "closed")
        assert closed["reason"] == "flat"
        kinds = [x["kind"] for x in manual_lines(world, "fill")]
        assert kinds == ["entry", "target"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_oco_the_stop_fills_the_target_is_cancelled(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        result = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert result.label is not None
        await fill_limit(world, result.label, 43_500.0)
        await world.tick(NOW + timedelta(seconds=1))
        await world.fire_stops(43_450.0)
        await world.tick(NOW + timedelta(seconds=2))
        assert not manual_order(world, "-tp")
        assert bot.manual.trade is None
        assert any(x["reason"] == "OCO: the stop filled" for x in manual_lines(world, "cancel"))
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_cancel_a_pending_entry(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        result = await bot.manual.execute(command("cancel", order=placed.label), NOW)
        assert result.ok, result.reason
        assert world.fake.open == {}  # nothing of it rests on the exchange
        await world.tick(NOW + timedelta(seconds=1))
        assert bot.manual.trade is None
        assert manual_lines(world, "closed")[-1]["reason"] == "no slice filled"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_bot_is_busy(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert bot.trade is not None
        sent = len(world.fake.order_calls())
        now = world.candles[-1].end + timedelta(seconds=1)
        result = await bot.manual.execute(command("order", now, side="buy", market=True), now)
        assert (result.status, result.reason) == ("refused", "the bot has a trade open")
        assert len(world.fake.order_calls()) == sent
        assert manual_lines(world, "refused")[-1]["reason"] == "the bot has a trade open"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def monitor(tmp_path: Path, now: datetime, wait: float = 0.05) -> tuple[TestClient, Channel]:
    channel = Channel(tmp_path, "BTC")
    market = Market("BTC", candles(20, end=now), started=now)
    page = ManualPage(channel, "BTC", wait=wait, control=Control(tmp_path, "BTC"))
    service = MarketService(market, quiet, clock=Clock(now), manual=page)
    client = TestClient(create_app(service), base_url="http://127.0.0.1:8000")
    return client, channel


def fresh_state(channel: Channel, now: datetime) -> None:
    """The bot's state file, as a running bot writes it."""
    state = ManualStateData.model_validate(
        {
            "asset": "BTC",
            "as_of": now.isoformat(),
            "run": RUN,
            "stale": False,
            "enabled": True,
            "disabled_reason": None,
            "bot_trade_open": False,
            "last_price": LAST,
            "slice_usd": SLICE,
            "max_slices": 5,
            "trade": None,
            "orders": [],
            "book": {
                "day_pnl_btc": 0.0,
                "week_pnl_btc": 0.0,
                "daily_drawdown_btc": -0.0001,
                "weekly_drawdown_btc": -0.0003,
                "blocked": False,
                "reason": None,
            },
            "auto": {"on": True, "switch": "trading", "since": None, "by": None},
        }
    )
    channel.write_state(state)


def test_a_request_from_another_page(tmp_path: Path) -> None:
    """Given a POST without the session token or with a foreign Origin, then 403 and nothing is
    sent."""
    client, channel = monitor(tmp_path, NOW)
    fresh_state(channel, NOW)
    token = client.get("/api/manual/session").json()["token"]
    own = {"Origin": "http://127.0.0.1:8000"}
    body = {"side": "buy", "price": 43_700.0}
    for path, headers, payload in [
        ("/api/manual/order", own, body),  # no token
        ("/api/manual/order", {**own, "X-ADL-Token": "made-up"}, body),
        ("/api/manual/order", {"Origin": "https://evil.example", "X-ADL-Token": token}, body),
        ("/api/manual/order", {"X-ADL-Token": token}, body),  # no Origin
        ("/api/manual/flatten", {"Origin": "https://evil.example", "X-ADL-Token": token}, None),
        ("/api/bot/auto", {"Origin": "http://evil.example", "X-ADL-Token": token}, {"on": False}),
        ("/api/manual/move", {"Origin": "https://evil.example"}, {"not": "a body"}),
    ]:
        answer = client.post(path, headers=headers, json=payload)
        assert answer.status_code == 403, (path, headers, answer.text)
    assert not channel.commands.exists() or not list(channel.commands.iterdir())
    # a DNS-rebinding name pointed at 127.0.0.1 is not the monitor's own origin either
    assert not same_origin("http://evil.example:8000", "evil.example:8000")
    rebinding = TestClient(client.app, base_url="http://evil.example:8000")
    assert rebinding.get("/api/manual/session").status_code == 403
    # with both, the command reaches the bot's channel (no bot here: 202, watch the state)
    answer = client.post("/api/manual/order", headers={**own, "X-ADL-Token": token}, json=body)
    assert answer.status_code == 202 and answer.json()["status"] == "pending"
    [sent] = list(channel.commands.iterdir())
    assert json.loads(sent.read_text())["kind"] == "order"


def test_the_bot_not_running_refuses_at_once(tmp_path: Path) -> None:
    client, channel = monitor(tmp_path, NOW)
    fresh_state(channel, NOW - timedelta(seconds=30))
    token = client.get("/api/manual/session").json()["token"]
    headers = {"Origin": "http://127.0.0.1:8000", "X-ADL-Token": token}
    answer = client.post("/api/manual/flatten", headers=headers)
    assert answer.status_code == 409
    assert "not running" in answer.json()["reason"]
    Control(tmp_path, "BTC").stop("pause")  # deploy.sh stop-bot, read from the bot's volume
    state = client.get("/api/manual/state").json()
    assert state["stale"] and not state["enabled"]
    assert (state["auto"]["on"], state["auto"]["switch"]) == (False, "pause")
    assert not channel.commands.exists()


# --- the channel, end to end --------------------------------------------------------------------


def test_a_click_reaches_the_exchange_within_a_tick(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, _ = await started(tmp_path)
        channel = Channel(tmp_path, "BTC")
        order = command("order", side="sell", market=True)
        channel.send(order)
        stale = command("order", NOW - timedelta(seconds=30), side="buy", market=True)
        channel.send(stale)
        await world.tick(NOW + timedelta(milliseconds=250))
        result = channel.result(order.id)
        assert result is not None and result.ok, result
        [entry] = world.entry_calls()
        assert (entry["type"], entry["amount"]) == ("market", SLICE)
        assert world.fake.called("private/sell")[0] is entry
        expired = channel.result(stale.id)
        assert expired is not None and expired.status == "expired"  # never executed
        # the market fill has its stop at once, and its target within the tick
        await until(lambda: len(world.fake.stops()) == 1)
        await world.tick(NOW + timedelta(milliseconds=500))
        [stop] = world.fake.stops()
        assert stop["trigger_price"] == LAST + 50
        [target] = manual_order(world, "-tp")
        assert target["price"] == LAST - 50
        state = channel.state()
        assert state is not None and state.trade is not None and state.trade.side == "sell"
        assert {o.role for o in state.orders} == {"stop", "target"}
        assert state.enabled  # a second slice may go
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- interplay and the auto switch --------------------------------------------------------------


def test_the_bot_takes_no_entry_while_a_manual_entry_is_pending(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        placed = await bot.manual.execute(command("order", side="buy", price=43_400.0), NOW)
        assert placed.ok, placed.reason
        await world.tick(NOON + timedelta(milliseconds=200))  # 12:00: a look-to-buy
        assert any(x.get("label") == "Look to buy" for x in world.events("mark"))
        assert bot.trade is None
        [skipped] = manual_lines(world, "bot entry skipped")
        assert "a manual trade is open (C13)" in skipped["reason"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_auto_off_pauses_the_bot_and_on_starts_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        control = Control(tmp_path, "BTC")
        off = await bot.manual.execute(command("auto", on=False), NOW)
        assert off.ok, off.reason
        assert control.read() == "pause" and bot.mode == "pause"  # deploy.sh's own switch
        assert world.events("bot")[-1]["status"] == "paused"
        # manual orders stay allowed while auto is off
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.ok, placed.reason
        state = bot.manual.state(NOW)
        assert (state.auto.on, state.auto.switch, state.auto.by) == (False, "pause", "monitor")
        on = await bot.manual.execute(command("auto", on=True), NOW)
        assert on.ok and control.read() is None and bot.mode is None
        assert [x["on"] for x in manual_lines(world, "auto")] == [False, True]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_auto_off_with_a_bot_trade_open_keeps_the_trade(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None
        stops = [(s["trigger_price"], s["amount"]) for s in world.fake.stops()]
        position = world.fake.position
        now = world.candles[-1].end + timedelta(seconds=1)
        off = await bot.manual.execute(command("auto", now, on=False), now)
        assert off.ok, off.reason
        await world.tick(now + timedelta(milliseconds=250))
        assert bot.trade is trade and trade.build.ended is not None  # no new slice
        assert [(s["trigger_price"], s["amount"]) for s in world.fake.stops()] == stops
        assert world.fake.position == position  # not closed
        assert not world.events("close all")
        # its exits go on: the market rallies through them (as in test_a_full_trade_on_testnet)
        for price in (43_650.0, 43_720.0, 43_800.0, 43_900.0):
            await world.close(price)
        assert world.fake.position < position
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_moves_on_the_wrong_side_of_the_market_are_refused(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_limit(world, placed.label, 43_500.0)
        await world.tick(NOW + timedelta(seconds=1))
        stop, target = placed.label + "-stop", placed.label + "-tp"
        refused = await bot.manual.execute(command("move", order=stop, price=43_650.0), NOW)
        assert refused.status == "refused" and "would fire at once" in str(refused.reason)
        refused = await bot.manual.execute(command("move", order=target, price=43_450.0), NOW)
        assert refused.status == "refused" and "would fill at once" in str(refused.reason)
        moved = await bot.manual.execute(command("move", order=stop, price=43_480.0), NOW)
        assert moved.ok, moved.reason
        assert [s["trigger_price"] for s in world.fake.stops()] == [43_480.0]
        moved = await bot.manual.execute(command("move", order=target, price=43_700.0), NOW)
        assert moved.ok
        [tp] = manual_order(world, "-tp")
        assert tp["price"] == 43_700.0
        trade = bot.manual.trade
        assert trade is not None and trade.slices[1].pinned  # no longer re-read
        cancelled = await bot.manual.execute(command("cancel", order=stop), NOW)
        assert cancelled.status == "refused" and "C7" in str(cancelled.reason)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_flatten_closes_at_market_and_cancels_everything(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        first = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert first.label is not None
        await fill_limit(world, first.label, 43_500.0)
        second = await bot.manual.execute(command("order", side="buy", price=43_400.0), NOW)
        assert second.ok
        await world.tick(NOW + timedelta(seconds=1))
        flat = await bot.manual.execute(command("flatten"), NOW)
        assert flat.ok, flat.reason
        await until(lambda: world.fake.position == 0)
        await world.tick(NOW + timedelta(seconds=2))
        assert world.fake.open == {}
        assert bot.manual.trade is None
        assert manual_lines(world, "closed")[-1]["reason"] == "flattened by the monitor"
        assert [x["kind"] for x in manual_lines(world, "fill")] == ["entry", "close"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_restart_takes_the_manual_trade_back(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_limit(world, placed.label, 43_500.0)
        await world.tick(NOW + timedelta(seconds=1))
        sent = len(world.fake.order_calls())
        await world.client.close()  # type: ignore[union-attr]
        again = await world.start(NOW + timedelta(seconds=5))  # resume: the labels are its own
        trade = again.manual.trade
        assert trade is not None and trade.slices[1].label == placed.label
        await world.tick(NOW + timedelta(seconds=5, milliseconds=250))
        assert len(world.fake.order_calls()) == sent  # nothing placed twice
        assert world.events("bot")[-1]["status"] == "resumed"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_every_manual_line_carries_the_market_context(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        bot.manual.last_decision = {"action": "Look to buy", "reason": "at the put range"}
        await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        [line] = manual_lines(world, "order")
        context = line["context"]
        assert {"5m", "30s", "walls", "flow_gate", "bot_decision"} <= set(context)
        assert {"open", "high", "low", "close", "ema9", "sma20", "vwap", "rsi14"} <= set(
            context["30s"]
        )
        assert {"open", "close"} <= set(context["5m"])
        assert context["walls"]["put_range"] == [43_300.0, 43_700.0]
        assert "gate" in context["flow_gate"]
        assert context["bot_decision"]["reason"] == "at the put range"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- C13, the manual book -----------------------------------------------------------------------

CFG = ConstitutionConfig()
B_BTC = b_in_btc(1_000.0, 44_000.0)


def manual_state(day: float = 0.0, week: float = 0.0, open_slices: int = 0) -> AccountState:
    return AccountState(
        b=1_000.0,
        b_btc=B_BTC,
        day_pnl_btc=0.0,
        week_pnl_btc=0.0,
        open_slices=open_slices,
        data_age={"candles_30s": timedelta(0), "walls": timedelta(0), "flow": timedelta(0)},
        manual=True,
        manual_day_pnl_btc=day,
        manual_week_pnl_btc=week,
    )


def test_c13_the_manual_book_has_its_own_limits() -> None:
    order = Order(Intent.ENTRY, 1, 200.0)
    assert check_order(manual_state(), order, NOW, CFG).allowed
    daily = -round(0.005 * B_BTC, 8)
    refused = check_order(manual_state(day=daily), order, NOW, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C13"
    refused = check_order(manual_state(week=-round(0.015 * B_BTC, 8)), order, NOW, CFG)
    assert isinstance(refused, Refused) and "Monday" in refused.detail
    # the counted day at its C3 limit does not stop a manual order: a book of its own
    counted = AccountState(**{**manual_state().__dict__, "day_pnl_btc": daily})
    assert check_order(counted, order, NOW, CFG).allowed
    # at most 5 slices, 3 x B / 5 each (PRD v3.33)
    assert not check_order(manual_state(open_slices=5), order, NOW, CFG).allowed
    assert check_order(manual_state(), Order(Intent.ENTRY, 1, 600.0), NOW, CFG).allowed
    assert not check_order(manual_state(), Order(Intent.ENTRY, 1, 700.0), NOW, CFG).allowed
    assert close_all_due(manual_state(day=daily), NOW, CFG) == MANUAL_DRAWDOWN


def test_c13_manual_trades_are_out_of_the_counted_pnl(tmp_path: Path) -> None:
    lines = [
        {"time": "2026-12-18T11:00:00+00:00", "event": "manual", "action": "opened", "trade": 7,
         "direction": "buy"},
        {"time": "2026-12-18T11:01:00+00:00", "event": "manual", "action": "fill", "trade": 7,
         "kind": "entry", "amount": 200.0, "price": 44_000.0, "fee": 0.0},
        {"time": "2026-12-18T11:02:00+00:00", "event": "manual", "action": "fill", "trade": 7,
         "kind": "target", "amount": 200.0, "price": 44_440.0, "fee": 0.0},
        {"time": "2026-12-18T11:02:00+00:00", "event": "manual", "action": "closed", "trade": 7},
    ]  # fmt: skip
    ledger = fold(lines)
    won = round(200.0 * (1 / 44_000.0 - 1 / 44_440.0), 8)
    assert ledger.only("test").fills == ()
    manual = ledger.only("manual")
    assert round(sum(f.pnl_btc for f in manual.fills), 8) == won
    store = BooksStore(tmp_path)
    store.write(book(DAY))
    from agentic_daytrade_lab.monitor.account import AccountReading

    reading = AccountReading(
        as_of=NOON, currency="BTC", balance_coin=1_000.0 / 44_000.0 + won, balance_usd=1_000.0
    )
    inputs = books_state(store, "BTC", NOON, reading, ledger)
    assert inputs.manual_day_pnl_btc == won
    assert inputs.day_pnl_btc == 0.0  # the account's change is the manual trade's: not counted
    assert inputs.test_day_pnl_btc == 0.0


def test_the_kind_follows_the_price() -> None:
    assert rules.entry_order("buy", 47_100.0, 47_000.0, False).kind == "stop_limit"
    assert rules.entry_order("buy", 46_900.0, 47_000.0, False).kind == "limit"
    assert rules.entry_order("sell", 46_900.0, 47_000.0, False).kind == "stop_limit"
    assert rules.entry_order("sell", 47_100.0, 47_000.0, False).kind == "limit"
    buy = rules.entry_order("buy", 47_100.0, 47_000.0, False)
    assert (buy.trigger, buy.limit, buy.stop) == (47_100.0, 47_102.0, 47_050.0)
    sell = rules.entry_order("sell", None, 47_000.0, True)
    assert (sell.kind, sell.stop) == ("market", 47_050.0)
    assert rules.fallback_target("buy", 47_100.0) == 47_150.0


def test_slice_n_takes_the_n_th_exit() -> None:
    legs = [exits.Slice(f"s{n}", 43_700.0, 200.0, 200.0, 43_650.0) for n in (1, 2)]
    ladder = rules.ladder("buy", legs, market_5m(), [(45_300.0, 45_700.0)], LAST)
    assert [t.levels for t in ladder] == [("X1",), ("X2",), ("X3",), ("X5",)]
    assert rules.rule_target("buy", 2, 43_700.0, ladder).price == 43_900.0
    assert rules.rule_target("buy", 5, 43_700.0, ladder).price == 43_750.0  # none that far


def test_the_guard_sees_an_open_manual_trade(tmp_path: Path) -> None:
    """A deploy must not restart the bot under the owner's open manual trade (#124, #269)."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        journal = bot.journal
        assert journal.open_manual_trade(NOW) is None
        await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        trade = bot.manual.trade
        assert trade is not None and journal.open_manual_trade(NOW) == trade.trade
        await bot.manual.execute(command("flatten"), NOW)
        await world.tick(NOW + timedelta(seconds=1))
        assert journal.open_manual_trade(NOW) is None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_kill_switch_cancels_the_manual_orders_too(tmp_path: Path) -> None:
    """C11 applies to manual trades: `stop-bot --flatten` cancels and flattens them."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        first = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert first.label is not None
        await fill_limit(world, first.label, 43_500.0)
        await bot.manual.execute(command("order", side="buy", price=43_400.0), NOW)
        await world.tick(NOW + timedelta(seconds=1))
        Control(tmp_path, "BTC").stop("flatten")
        await world.tick(NOW + timedelta(seconds=2))
        await until(lambda: world.fake.position == 0)
        await world.tick(NOW + timedelta(seconds=3))
        assert world.fake.open == {}
        assert bot.manual.trade is None
        refused = await bot.manual.execute(command("order", side="buy", market=True), NOW)
        assert refused.status == "refused" and "C11" in str(refused.reason)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- Deribit's reduce-only rule: a slice never ends without its stop, nor silently without its
# target (the 2026-12-24 14:51:04 sequence: slice 10's stop filled, slice 9's target refused) ---


async def two_slices(world: World, bot: Bot) -> tuple[str, str]:
    """Two long slices filled, each with its stop and its target resting; Deribit's reduce-only
    rule on (`FakeDeribit.reduce_only_check`)."""
    world.fake.reduce_only_check = True
    one = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
    assert one.label is not None, one.reason
    await fill_limit(world, one.label, 43_500.0)
    await world.tick(NOW + timedelta(seconds=1))
    two = await bot.manual.execute(command("order", side="buy", price=43_450.0), NOW)
    assert two.label is not None, two.reason
    assert world.client is not None
    amount = world.client.state.entries[two.label].request.amount
    await fill_limit(world, two.label, 43_450.0, amount)
    await world.tick(NOW + timedelta(seconds=2))
    assert {o["label"] for o in manual_order(world, "-tp")} == {
        one.label + "-tp",
        two.label + "-tp",
    }
    assert len(world.fake.stops()) == 2
    return one.label, two.label


async def fire_stop(world: World, label: str, price: float) -> None:
    """Slice `label`'s stop fills (only it): the position shrinks, and Deribit cancels the
    resting reduce-only orders beyond it, oldest first: the other slice's target."""
    assert world.client is not None
    [stop] = [o for o in world.fake.stops() if o["label"] == label + "-stop"]
    world.fake.market_price = world.fake.last_price = price
    world.fake.fill(stop["order_id"], stop["amount"], price)
    entry = world.client.state.entries[label]
    await until(lambda: entry.stop is not None and entry.stop.fired)
    state = world.client.state
    await until(lambda: list(state.resting_exits) == [state.target_label(label)])


def stops_cover(world: World, label: str) -> bool:
    assert world.client is not None
    entry = world.client.state.entries[label]
    return entry.protected and any(o["label"] == label + "-stop" for o in world.fake.stops())


def test_a_stop_fill_cancels_its_target_before_the_other_target_is_placed(tmp_path: Path) -> None:
    """14:51:04: slice 2's stop fills and Deribit cancels slice 1's target (the targets added up
    to more than the position). Slice 2's target is cancelled first (OCO), then slice 1's placed
    again: no `invalid_reduce_only_order`, slice 1 keeps its stop and gets its target back."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        one, two = await two_slices(world, bot)
        await fire_stop(world, two, 43_400.0)
        assert [o["label"] for o in manual_order(world, "-tp")] == [two + "-tp"]  # 1's: gone
        sent = len(world.fake.requests)
        await world.tick(NOW + timedelta(seconds=3))
        calls = [(r.method, r.params) for r in world.fake.requests[sent:]]
        orders = [m for m, _ in calls if m in ("private/cancel", "private/sell")]
        assert orders == ["private/cancel", "private/sell"]  # the sibling first
        [target] = manual_order(world, "-tp")
        assert target["label"] == one + "-tp" and target["price"] == 43_550.0
        assert stops_cover(world, one)
        assert not manual_lines(world, "error")
        assert manual_lines(world, "cancel")[-1]["reason"] == "OCO: the stop filled"
        placed = manual_lines(world, "target")[-1]
        assert placed["label"] == one + "-tp" and "retries" not in placed
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_refused_target_is_retried_at_the_next_loop(tmp_path: Path) -> None:
    """The exchange still counts slice 2's target (its cancel not processed yet): slice 1's
    target is refused with `invalid_reduce_only_order`; the next loop, the position read again,
    it is placed. Each step journaled; the stop rests all along."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        one, two = await two_slices(world, bot)
        await fire_stop(world, two, 43_400.0)
        world.fake.reduce_held = 10_000.0  # slice 2's target, as the exchange still counts it
        await world.tick(NOW + timedelta(seconds=3))
        assert not manual_order(world, "-tp")
        [error] = manual_lines(world, "error")
        assert error["label"] == one + "-tp" and error["slice"] == 1
        assert error["reason"].startswith("target not placed: private/sell: other_reject ")
        assert "invalid_reduce_only_order (code 11030)" in error["reason"]
        assert error["reason"].endswith("; retry 1 of 5 at the next loop")
        assert stops_cover(world, one)
        await world.tick(NOW + timedelta(seconds=3, milliseconds=250))  # too soon: not asked
        assert not manual_lines(world, "retry")
        world.fake.reduce_held = 0.0  # the exchange has processed the cancel
        await world.tick(NOW + timedelta(seconds=4, milliseconds=500))
        [retry] = manual_lines(world, "retry")
        assert (retry["label"], retry["role"], retry["attempt"], retry["tries"]) == (
            one + "-tp",
            "target",
            1,
            5,
        )
        assert retry["position"] == world.fake.position
        assert "invalid_reduce_only_order" in retry["reason"]
        [target] = manual_order(world, "-tp")
        assert target["label"] == one + "-tp" and target["price"] == 43_550.0
        placed = manual_lines(world, "target")[-1]
        assert placed["label"] == one + "-tp" and placed["retries"] == 1
        assert stops_cover(world, one)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_target_refused_every_time_gives_up_loudly_and_keeps_the_stop(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        one, two = await two_slices(world, bot)
        await fire_stop(world, two, 43_400.0)
        world.fake.reduce_held = 10_000.0  # never processed
        for n in range(8):
            await world.tick(NOW + timedelta(seconds=3 + 1.5 * n))
        assert [x["attempt"] for x in manual_lines(world, "retry")] == [1, 2, 3, 4, 5]
        errors = manual_lines(world, "error")
        assert len(errors) == 6
        assert errors[-1]["reason"].startswith("target not placed after 5 retries: ")
        assert errors[-1]["reason"].endswith(
            "slice 1 keeps its stop, without a target until the owner moves it"
        )
        assert stops_cover(world, one) and not manual_order(world, "-tp")
        world.fake.reduce_held = 0.0
        moved = await bot.manual.execute(command("move", order=one + "-tp", price=43_600.0), NOW)
        assert moved.ok, moved.reason
        [target] = manual_order(world, "-tp")
        assert (target["label"], target["price"]) == (one + "-tp", 43_600.0)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


async def fill_unprotected(world: World, label: str, price: float) -> None:
    """The entry fills and the exchange refuses its protective stop."""
    assert world.client is not None
    world.fake.market_price = world.fake.last_price = price
    [order_id] = [o for o, v in world.fake.open.items() if v["label"] == label]
    world.fake.fill(order_id, SLICE, price)
    entry = world.client.state.entries[label]
    await until(lambda: entry.stop is not None and entry.stop.refused)


def test_a_refused_stop_is_placed_again_at_once(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        world.fake.refuse_stops = 1
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_unprotected(world, placed.label, 43_500.0)
        assert not world.fake.stops()
        await world.tick(NOW + timedelta(seconds=1))
        assert stops_cover(world, placed.label)
        [retry] = manual_lines(world, "retry")
        assert (retry["label"], retry["role"]) == (placed.label + "-stop", "stop")
        [stop] = manual_lines(world, "stop")
        assert (stop["label"], stop["price"], stop["amount"]) == (
            placed.label + "-stop",
            43_450.0,
            SLICE,
        )
        [target] = manual_order(world, "-tp")  # then its target
        assert target["price"] == 43_550.0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_stop_that_cannot_be_placed_closes_its_slice_at_market(tmp_path: Path) -> None:
    """C7: every fill has its stop on the exchange. Refused twice, the slice is closed at market
    and the journal says why; no slice is left open without a stop."""

    async def scenario() -> None:
        world, bot = await started(tmp_path)
        world.fake.refuse_stops = 2
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_unprotected(world, placed.label, 43_500.0)
        await world.tick(NOW + timedelta(seconds=1))
        assert world.fake.position == 0
        [flatten] = manual_lines(world, "flatten")
        assert flatten["slice"] == 1 and flatten["amount"] == SLICE
        assert flatten["reason"] == (
            "C7: slice 1's stop could not be placed (the exchange refused it again): "
            "the slice closed at market"
        )
        await world.tick(NOW + timedelta(seconds=2))
        assert [x["kind"] for x in manual_lines(world, "fill")] == ["entry", "close"]
        assert bot.manual.trade is None and world.fake.open == {}
        assert manual_lines(world, "closed")[-1]["reason"] == "flat"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_slice_closed_at_market_is_not_the_trade_flattened_after_a_restart() -> None:
    trades = {7: ManualTrade(7, RUN, "buy", NOW)}
    close = f"adl-{RUN}-close-1"
    _read(trades, {"trade": 7, "action": "flatten", "label": close, "slice": 1, "reason": "C7"})
    assert trades[7].flattening is None and close in trades[7].closes
    _read(trades, {"trade": 7, "action": "flatten", "label": None, "reason": "by the monitor"})
    assert trades[7].flattening == "by the monitor"


# --- PRD v3.33 (#277): 3 x the slice, the limits and the goal fixed in BTC ----------------------


def test_a_manual_click_is_3_x_the_c2_slice_on_a_normal_and_a_quiet_day() -> None:
    """24/12's B, 71,700 USD: the C2 slice is 14,340 (7,170 on a quiet day); a click 43,020
    (21,510 on a quiet day, as the decision says)."""
    assert CFG.manual_size_multiplier == 3.0
    assert manual_slice_amount(71_700.0, CFG) == 43_020.0
    assert manual_slice_amount(71_700.0, CFG, size_factor=0.5) == 21_510.0
    assert manual_slice_amount(1_000.0, CFG) == SLICE == 600.0
    assert manual_slice_amount(0.0, CFG) == 0.0
    one = ConstitutionConfig(manual_size_multiplier=1.0)
    assert manual_slice_amount(71_700.0, one, size_factor=0.5) == 7_170.0
    # the C2 check holds a manual order to 3 x B / 10 on a quiet day, and a bot order to B / 10
    quiet_state = replace(manual_state(), b=71_700.0, size_factor=0.5)
    assert check_order(quiet_state, Order(Intent.ENTRY, 1, 21_510.0), NOW, CFG).allowed
    refused = check_order(quiet_state, Order(Intent.ENTRY, 1, 21_900.0), NOW, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C2"
    bot_state = replace(quiet_state, manual=False)
    assert not check_order(bot_state, Order(Intent.ENTRY, 1, 21_510.0), NOW, CFG).allowed


def test_the_desk_sends_3_x_the_slice_and_halves_it_on_a_quiet_day(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        assert bot.manual.state(NOW).slice_usd == SLICE
        normal = bot.manual.manual_state(NOW)
        assert bot.manual._slice_amount(replace(normal, size_factor=0.5)) == SLICE / 2
        result = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert result.ok, result.reason
        [entry] = world.entry_calls()
        assert entry["amount"] == SLICE == 3 * BOT_SLICE
        [order] = manual_lines(world, "order")
        assert order["amount"] == SLICE and order["capped"] is False
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_manual_limits_are_not_scaled_with_the_size() -> None:
    limits = c13_limits(B_BTC, CFG)
    assert limits.daily_drawdown == -round(0.005 * B_BTC, 8)
    assert limits.weekly_drawdown == -round(0.015 * B_BTC, 8)
    assert manual_goal(B_BTC, CFG) == round(0.01 * B_BTC, 8)
    assert manual_goal(0.0, CFG) == 0.0


def test_the_drawdown_cap_holds_the_3_x_slices_to_the_manual_drawdown_left() -> None:
    """B 71,700 USD at 43,600 (1.6445 BTC): the manual day's room is 0.5 % of B, 0.00822 BTC. A
    43,020 USD slice stopped 50 points away costs ~0.0018 BTC with its fees: four fit, the
    fifth is shrunk, and with the manual day near its limit a slice is refused. The counted day
    does not matter: the cap is the manual book's."""
    b_btc = b_in_btc(71_700.0, 43_600.0)
    state = replace(manual_state(), b=71_700.0, b_btc=b_btc, open_slices=4)
    click = manual_slice_amount(71_700.0, CFG)
    stop = 43_550.0
    filled = [Leg(click, 43_600.0)] * 4
    assert drawdown_room(state, CFG) == round(0.005 * b_btc, 8)
    cap = cap_slice(state, filled, Leg(click, 43_600.0), stop, CFG)
    assert cap.capped and 0 < cap.amount < click
    assert worst_case_loss(filled, Leg(cap.amount, 43_600.0), stop, CFG) <= cap.room + 1e-9
    # the same slices at 1 x would all fit: it is the 3 x size the cap catches
    one = manual_slice_amount(71_700.0, ConstitutionConfig(manual_size_multiplier=1.0))
    assert not cap_slice(state, [Leg(one, 43_600.0)] * 4, Leg(one, 43_600.0), stop, CFG).capped
    # the counted day at its C3 limit changes nothing; the manual day near its own refuses
    counted = replace(state, day_pnl_btc=-round(0.005 * b_btc, 8))
    assert cap_slice(counted, filled, Leg(click, 43_600.0), stop, CFG) == cap
    near = replace(state, manual_day_pnl_btc=-round(0.005 * b_btc, 8) + 0.002)
    assert cap_slice(near, filled, Leg(click, 43_600.0), stop, CFG).amount == 0.0
    fresh = replace(near, open_slices=0)  # alone, the slice still fits what is left, shrunk
    assert 0 < cap_slice(fresh, [], Leg(click, 43_600.0), stop, CFG).amount < click
    # the week's manual drawdown left counts too
    week = replace(state, manual_week_pnl_btc=-round(0.015 * b_btc, 8) + 0.001)
    assert drawdown_room(week, CFG) == pytest.approx(0.001)


def test_the_desk_shrinks_or_refuses_a_3_x_click_past_the_manual_drawdown_left(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        desk = bot.manual
        daily = c13_limits(desk.manual_state(NOW).b_btc, CFG).daily_drawdown
        loss = worst_case_loss([], Leg(SLICE, 43_500.0), 43_450.0, CFG, bot.taker_fee)
        original = desk.manual_state

        def near(left: float) -> Callable[[datetime], AccountState]:
            return lambda now: replace(original(now), manual_day_pnl_btc=daily + left)

        desk.manual_state = near(loss / 2)  # type: ignore[method-assign]
        result = await desk.execute(command("order", side="buy", price=43_500.0), NOW)
        assert result.ok, result.reason
        [entry] = world.entry_calls()
        assert 0 < entry["amount"] < SLICE
        assert manual_lines(world, "order")[-1]["capped"] is True
        desk.manual_state = near(loss / 1_000)  # type: ignore[method-assign]
        result = await desk.execute(command("order", side="buy", price=43_400.0), NOW)
        assert result.status == "refused" and (result.reason or "").startswith("C2: capped")
        assert len(world.entry_calls()) == 1
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_book_shows_the_daily_goal_and_its_progress(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        desk = bot.manual
        goal = round(0.01 * desk.manual_state(NOW).b_btc, 8)
        book = desk.state(NOW).book
        assert (book.goal_btc, book.goal_progress) == (goal, 0.0)
        original = desk.manual_state
        day = round(goal * 0.32, 8)
        desk.manual_state = lambda now: replace(original(now), manual_day_pnl_btc=day)  # type: ignore[method-assign]
        state = desk.state(NOW)
        assert state.book.goal_progress == 0.32 and state.enabled  # shown, not a lock
        desk.manual_state = lambda now: replace(original(now), manual_day_pnl_btc=goal * 1.5)  # type: ignore[method-assign]
        state = desk.state(NOW)
        assert state.book.goal_progress == 1.5 and state.enabled and not state.book.blocked
        assert ManualStateData.model_validate_json(state.model_dump_json()).book.goal_btc == goal
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_monitor_reads_a_state_from_a_bot_before_the_goal() -> None:
    book = {"day_pnl_btc": 0.0, "week_pnl_btc": 0.0, "daily_drawdown_btc": -0.0001,
            "weekly_drawdown_btc": -0.0003, "blocked": False, "reason": None}  # fmt: skip
    parsed = ManualBookData.model_validate(book)
    assert parsed.goal_btc is None and parsed.goal_progress is None


# --- C7 (PRD v3.33, #277): a stop halt ends when the stop rests again -------------------------


def test_a_refused_then_placed_stop_lifts_the_halt_and_the_next_entry_goes(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        client = world.client
        assert client is not None
        world.fake.refuse_stops = 1
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_unprotected(world, placed.label, 43_500.0)
        assert client.halted and client.state.halt_cause == "stop"
        await world.tick(NOW + timedelta(seconds=1))  # placed again, read back: lifted
        assert stops_cover(world, placed.label)
        assert client.halted is None
        [lifted] = [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        assert lifted["reason"] == (
            f"halt lifted: stop {placed.label}-stop resting, position matches"
        )
        assert "refused" in lifted["halt"] or "failed" in lifted["halt"]
        second = await bot.manual.execute(
            command("order", NOW + timedelta(seconds=2), side="buy", price=43_400.0),
            NOW + timedelta(seconds=2),
        )
        assert second.ok, second.reason
        assert len(world.entry_calls()) == 2
        await client.close()

    run(scenario)


def test_a_stop_not_resting_yet_keeps_the_halt(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        client = world.client
        assert client is not None
        world.fake.refuse_stops = 1
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_unprotected(world, placed.label, 43_500.0)
        halt = client.halted
        assert await client.lift_stop_halt() is None  # refused: not resting by the bot's view
        assert client.halted == halt
        assert await client.replace_stop(placed.label)  # resting by the bot's own view...
        stop_id = next(o for o, v in world.fake.open.items() if v["label"].endswith("-stop"))
        del world.fake.open[stop_id]  # ...but the exchange does not list it
        assert await client.lift_stop_halt() is None
        assert client.halted == halt and client.state.halt_cause == "stop"
        refused = await bot.manual.execute(command("order", side="buy", price=43_400.0), NOW)
        assert refused.status == "refused" and "trading halted" in (refused.reason or "")
        await client.close()

    run(scenario)


def test_a_position_mismatch_keeps_the_stop_halt(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        client = world.client
        assert client is not None
        world.fake.refuse_stops = 1
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_unprotected(world, placed.label, 43_500.0)
        world.fake.position += 10.0  # the exchange holds what the bot's fills do not explain
        await world.tick(NOW + timedelta(seconds=1))
        assert stops_cover(world, placed.label)  # the stop rests again...
        assert client.halted and "exchange position" in client.halted  # ...the halt stays
        assert client.state.halt_cause == "other"
        assert not [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        await client.close()

    run(scenario)


def test_a_mismatch_halt_never_lifts_on_its_own(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        client = world.client
        assert client is not None
        placed = await bot.manual.execute(command("order", side="buy", price=43_500.0), NOW)
        assert placed.label is not None
        await fill_limit(world, placed.label, 43_500.0)
        client.state.halt("before an entry, the exchange position is 610 USD")
        client.state.halt("protective stop x-stop failed: refused", stop="x-stop")
        assert client.state.halt_cause == "other" and not client.state.stop_halt
        for second in range(1, 15, 3):
            await world.tick(NOW + timedelta(seconds=second))
        assert client.halted == "before an entry, the exchange position is 610 USD"
        assert await client.lift_stop_halt() is None
        assert client.state.lift_stop_halt(world.fake.open.values(), world.fake.position) is None
        assert not [x for x in world.events("bot") if x.get("status") == "halt lifted"]
        await client.close()

    run(scenario)
