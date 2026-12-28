"""Taking over a bot trade (PRD E9 "Taking over a bot trade", C13; decision 2026-12-28).

`docs/product/decisions/2026-12-28-take-over-a-bot-trade.md`:

1. Take over, only with Auto off; journaled with the market as the bot reads it.
2. After it, the bot no longer manages that trade: no stop moves, no exits placed or moved, no
   new slice or re-entry.
3. The owner manages it as a manual trade: drag the stop and the targets, cancel a target,
   Flatten. The stop moves but is never removed (C7). C9-C11 and the kill switch apply.
4. Auto back on does not return the trade; the bot takes no new entry meanwhile.
5. It stays in the bot's book, marked "taken over"; the manual limits (C13) do not apply.
6. The reason is asked at the takeover and, optionally, after each change.
7. Without a takeover nothing changes: `tests/test_bot.py` and `tests/test_manual.py` stay as
   they were (`test_auto_off_with_a_bot_trade_open_keeps_the_trade` among them).

No network: Deribit is `FakeDeribit`, the stores are written as the recorders write them
(`tests/test_bot.py`'s `World`), the monitor runs in `TestClient`.
"""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.manual_channel import ManualCommand, new_id
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.mode_ledger import fold
from agentic_daytrade_lab.monitor.trade_review import TradeReviewReader
from tests.test_bot import DAY, NOON, RUN, SLICE, World, open_trade, run, until
from tests.test_manual import fresh_state, monitor

ORDER_METHODS = ("private/buy", "private/sell", "private/edit", "private/cancel")


def command(kind: str, at: datetime, **fields: Any) -> ManualCommand:
    return ManualCommand(id=new_id(), kind=kind, at=at, **fields)  # type: ignore[arg-type]


def later(world: World, seconds: float = 1.0) -> datetime:
    return world.candles[-1].end + timedelta(seconds=seconds)


def order_requests(world: World, since: int) -> list[Any]:
    return [r for r in world.fake.requests[since:] if r.method in ORDER_METHODS]


def takeover_lines(world: World, action: str | None = None) -> list[dict[str, Any]]:
    return [x for x in world.events("takeover") if action is None or x.get("action") == action]


def stops(world: World) -> list[tuple[str, float, float]]:
    return sorted((s["label"], s["trigger_price"], s["amount"]) for s in world.fake.stops())


def targets(world: World) -> dict[str, float]:
    return {
        o["label"]: o["price"]
        for o in world.fake.open.values()
        if o["order_type"] == "limit" and o["reduce_only"]
    }


async def paused_trade(world: World) -> Bot:
    """`open_trade`'s 2 slices filled and protected, their exits resting, slice 3 working; then
    the owner turns Auto off (the build ends, slice 3 cancelled)."""
    bot = await open_trade(world)
    now = later(world)
    off = await bot.manual.execute(command("auto", now, on=False), now)
    assert off.ok, off.reason
    await world.tick(now + timedelta(milliseconds=250))
    return bot


async def taken_over(world: World, reason: str = "stop too far") -> Bot:
    bot = await paused_trade(world)
    now = later(world, 2)
    result = await bot.manual.execute(
        command("takeover", now, reason=reason, note="the stop is 450 points away"), now
    )
    assert result.ok, result.reason
    return bot


# --- 1. only with Auto off --------------------------------------------------------------------


def test_take_over_is_refused_while_auto_is_on_or_with_no_trade(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(NOON - timedelta(seconds=10))
        now = NOON - timedelta(seconds=9)
        none = await bot.manual.execute(command("takeover", now, reason="news"), now)
        assert (none.status, none.reason) == ("refused", "refused: no bot trade is open")
        assert world.client is not None
        await world.client.close()

        world = World.at_noon(tmp_path / "on")
        bot = await open_trade(world)
        now = later(world)
        state = bot.manual.state(now)
        assert not state.take_over_ready
        assert state.take_over_refusal is not None and "Auto is on" in state.take_over_refusal
        on = await bot.manual.execute(command("takeover", now, reason="news"), now)
        assert on.status == "refused" and "Auto is on" in str(on.reason)
        assert bot.trade is not None and bot.trade.taken_over is None
        assert not takeover_lines(world)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_take_over_needs_its_reason(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await paused_trade(world)
        now = later(world, 2)
        assert bot.manual.state(now).take_over_ready
        refused = await bot.manual.execute(command("takeover", now), now)
        assert refused.status == "refused" and "needs its reason" in str(refused.reason)
        assert bot.trade is not None and bot.trade.taken_over is None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_takeover_is_journaled_with_the_market_and_the_orders(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        trade = bot.trade
        assert trade is not None and trade.taken_over is not None
        [line] = takeover_lines(world, "taken over")
        assert line["trade"] == trade.trade
        assert (line["reason"], line["note"], line["by"]) == (
            "stop too far",
            "the stop is 450 points away",
            "monitor",
        )
        assert line["price"] == 43_490.0  # the last 30 s close: the exchange quoted no ticker
        roles = sorted({o["role"] for o in line["orders"]})
        assert roles == ["stop", "target"]
        assert {"last", "5m", "30s", "walls", "flow_gate"} <= set(line["context"])
        assert f"trade #{trade.trade}" in line["consequence"]
        # the desk now shows it as the owner's position, its stops one line per price
        state = bot.manual.state(later(world, 3))
        assert state.taken_over is not None and state.taken_over.trade_id == str(trade.trade)
        assert state.trade is not None and state.trade.open == 2 * SLICE
        [stop] = [o for o in state.orders if o.role == "stop"]
        assert (stop.price, stop.amount) == (43_100.0, 2 * SLICE)
        assert {o.label for o in state.orders if o.role == "target"} == set(targets(world))
        assert not state.take_over_ready and state.take_over_refusal is None
        again = await bot.manual.execute(command("takeover", later(world, 3), reason="news"),
                                         later(world, 3))  # fmt: skip
        assert again.status == "refused" and "already taken over" in str(again.reason)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- 2. the bot no longer manages it ----------------------------------------------------------


def test_after_the_takeover_the_bot_places_and_moves_nothing(tmp_path: Path) -> None:
    """The closes go on to a 5-minute close (the exits' re-read, the re-entries, the pullback
    slices): the bot sends no order for the trade; the owner's orders rest as they were."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        before_stops, before_targets = stops(world), targets(world)
        sent = len(world.fake.requests)
        for price in (43_520.0, 43_540.0, 43_510.0, 43_560.0, 43_530.0, 43_550.0, 43_525.0,
                      43_545.0, 43_535.0):  # fmt: skip
            await world.close(price, low=price - 5)
        assert world.candles[-1].end >= NOON + timedelta(minutes=5)  # a 5-minute close read
        assert order_requests(world, sent) == []
        assert stops(world) == before_stops and targets(world) == before_targets
        assert not [x for x in world.events("exit order") if x["time"] > _taken_at(world)]
        assert bot.trade is not None and bot.trade.taken_over is not None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def _taken_at(world: World) -> str:
    return str(takeover_lines(world, "taken over")[0]["time"])


# --- 3. the owner manages it -------------------------------------------------------------------


def test_the_owner_moves_the_stop_and_a_target_cancels_a_target_and_flattens(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        trade = bot.trade
        assert trade is not None
        now = later(world, 3)
        stop_label = f"adl-{RUN}-{trade.trade}-1-stop"
        moved = await bot.manual.execute(command("move", now, order=stop_label, price=43_300.2),
                                         now)  # fmt: skip
        assert moved.ok, moved.reason
        # both slices' stops were one line at 43,100: they move together, on the tick
        assert [(p, a) for _, p, a in stops(world)] == [(43_300.0, SLICE), (43_300.0, SLICE)]
        [line] = takeover_lines(world, "move")
        assert (line["role"], line["old"], line["price"]) == ("stop", 43_100.0, 43_300.0)
        assert sorted(line["labels"]) == [f"adl-{RUN}-{trade.trade}-{n}-stop" for n in (1, 2)]
        # the stop is never removed (C7), nor moved past the market
        removed = await bot.manual.execute(command("cancel", now, order=stop_label), now)
        assert removed.status == "refused" and "never cancelled (C7)" in str(removed.reason)
        wrong = await bot.manual.execute(command("move", now, order=stop_label, price=43_700.0),
                                         now)  # fmt: skip
        assert wrong.status == "refused" and "fire at once" in str(wrong.reason)
        assert len(world.fake.stops()) == 2
        # a target dragged further, the other one cancelled
        first, second = sorted(targets(world), key=targets(world).__getitem__)
        drag = await bot.manual.execute(command("move", now, order=first, price=44_000.0), now)
        assert drag.ok, drag.reason
        assert targets(world)[first] == 44_000.0
        cancel = await bot.manual.execute(command("cancel", now, order=second), now)
        assert cancel.ok, cancel.reason
        assert second not in targets(world)
        # an optional reason after a change: journaled, never needed
        why = await bot.manual.execute(
            command("reason", now, change="cancel", order=second, reason="target too far"), now
        )
        assert why.ok, why.reason
        [reason] = takeover_lines(world, "reason")
        assert (reason["change"], reason["label"], reason["reason"]) == (
            "cancel",
            second,
            "target too far",
        )
        # a tick: the bot moves none of it back
        sent = len(world.fake.requests)
        await world.close(43_560.0)
        assert order_requests(world, sent) == []
        # Flatten closes it at market; the trade ends in the bot's book
        flat = await bot.manual.execute(command("flatten", later(world)), later(world))
        assert flat.ok, flat.reason
        await until(lambda: world.fake.position == 0)
        await world.tick(later(world, 2))
        await world.tick(later(world, 3))
        assert bot.trade is None
        [closed] = world.events("trade closed")
        assert closed["trade"] == trade.trade and closed["taken_over_at"] == _taken_at(world)
        assert world.fake.open == {}
        assert [x["action"] for x in takeover_lines(world)] == [
            "taken over",
            "move",
            "move",
            "cancel",
            "reason",
            "flatten",
        ]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_kill_switch_still_closes_a_taken_over_trade(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        Control(tmp_path, "BTC").stop("flatten")  # stop-bot --flatten (C11)
        await world.tick(later(world, 3))
        await until(lambda: world.fake.position == 0)
        await world.tick(later(world, 4))
        assert world.events("close all")
        assert bot.trade is None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- 4. Auto back on does not return it ---------------------------------------------------------


def test_auto_on_does_not_return_the_trade_and_opens_no_new_one(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        trade = bot.trade
        now = later(world, 3)
        on = await bot.manual.execute(command("auto", now, on=True), now)
        assert on.ok and bot.mode is None
        assert "stays the owner's" in world.events("manual")[-1]["reason"]
        entries = len(world.entry_calls())
        sent = len(world.fake.requests)
        for price in (43_520.0, 43_540.0, 43_510.0, 43_560.0, 43_530.0, 43_550.0, 43_525.0,
                      43_545.0, 43_535.0):  # fmt: skip
            await world.close(price, low=price - 5)
        assert bot.trade is trade and trade is not None and trade.taken_over is not None
        assert len(world.entry_calls()) == entries, "no new bot entry while it is open"
        assert order_requests(world, sent) == []
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- a restart -----------------------------------------------------------------------------------


def test_a_restart_keeps_the_takeover(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        before = await taken_over(world)
        trade = before.trade
        assert trade is not None and world.client is not None
        now = later(world, 3)
        stop_label = f"adl-{RUN}-{trade.trade}-1-stop"
        moved = await before.manual.execute(command("move", now, order=stop_label, price=43_250.0),
                                            now)  # fmt: skip
        assert moved.ok, moved.reason
        await world.client.close()  # the process dies; the orders stay on the exchange
        sent = len(world.fake.requests)
        again = await world.start(later(world, 5))
        resumed = again.trade
        assert resumed is not None and resumed.trade == trade.trade
        assert resumed.taken_over is not None
        assert resumed.taken_over.reason == "stop too far"
        assert [p for _, p, _ in stops(world)] == [43_250.0, 43_250.0]
        for price in (43_520.0, 43_540.0, 43_510.0):
            await world.close(price, low=price - 5)
        assert order_requests(world, sent) == [], "the restarted bot manages nothing of it"
        assert again.manual.state(later(world)).taken_over is not None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- 5. the book ---------------------------------------------------------------------------------


def test_it_stays_in_the_bot_s_book_marked_taken_over(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await taken_over(world)
        trade = bot.trade
        assert trade is not None
        flat = await bot.manual.execute(command("flatten", later(world, 3)), later(world, 3))
        assert flat.ok, flat.reason
        await until(lambda: world.fake.position == 0)
        await world.tick(later(world, 4))
        await world.tick(later(world, 5))
        assert bot.trade is None
        lines = world.lines()
        # not a manual trade: the manual book (C13) never sees it
        ledger = fold(lines)
        assert ledger.only("manual").fills == ()
        manual = [x for x in lines if x.get("event") == "manual"]
        assert not [x for x in manual if x.get("trade") == trade.trade]
        # the Detail and Performance pages: a bot trade, marked
        trades = JournalReader(tmp_path, "BTC").day(DAY, later(world)).trades
        [day] = [t for t in trades if t.trade_id == str(trade.trade)]
        assert day.status == "closed" and day.pnl_btc is not None
        assert day.taken_over_at is not None and day.taken_over_reason == "stop too far"
        assert day.taken_over_price == 43_490.0
        assert any(r.kind == "takeover" and r.label == "Taken over" for r in day.events)
        review = TradeReviewReader(BotJournal(tmp_path, "BTC")).read(
            str(trade.trade), DAY, later(world)
        )
        assert review.taken_over_at == day.taken_over_at
        # the analyst's loader exposes the flag; the trade still counts as a live bot trade
        [closed] = read_trades(tmp_path, "BTC", DAY, DAY)
        assert closed.source == "live" and closed.taken_over_at == day.taken_over_at
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- the monitor's guard -------------------------------------------------------------------------


def test_the_take_over_endpoint_is_guarded(tmp_path: Path) -> None:
    now = NOON
    client, channel = monitor(tmp_path, now)
    fresh_state(channel, now)
    body = {"reason": "flow turned against", "note": "sellers lifted"}
    own = {"Origin": "http://127.0.0.1:8000"}
    for path, payload in (
        ("/api/bot/take-over", body),
        ("/api/bot/take-over/reason", {"change": "move", "reason": "news"}),
    ):
        assert client.post(path, headers=own, json=payload).status_code == 403
    assert not channel.commands.exists() or not list(channel.commands.iterdir())
    token = client.get("/api/manual/session").json()["token"]
    headers = {**own, "X-ADL-Token": token}
    too_long = client.post(
        "/api/bot/take-over", headers=headers, json={"reason": "other", "note": "x" * 201}
    )
    assert too_long.status_code == 422
    unknown = client.post("/api/bot/take-over", headers=headers, json={"reason": "bored"})
    assert unknown.status_code == 422
    answer = client.post("/api/bot/take-over", headers=headers, json=body)
    assert answer.status_code == 202  # no bot here: pending, the state will tell
    [sent] = list(channel.commands.iterdir())
    command_ = ManualCommand.model_validate_json(sent.read_text())
    assert (command_.kind, command_.reason, command_.note) == (
        "takeover",
        "flow turned against",
        "sellers lifted",
    )
