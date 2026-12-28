"""The bot's own path after a takeover, in shadow (PRD E9, decision 2026-12-28, item 6).

1. It changes nothing: the orders sent and every journal line but the shadow's are the same with
   the shadow on and off, fill for fill.
2. From the takeover on it manages a copy of the trade as the bot would have (today's exit
   rules: the exits on touch, the break-even stops) and places no order; it ends when its own
   path is flat.
3. The owner's Flatten does not close it (it goes on alone); the bot's close-all (C11) does.
4. A restart takes it back from its last line; with no line yet there is none (the position at
   the takeover is not known any more).
5. It never raises into the bot.

No network: `FakeDeribit`, the stores written as the recorders write them (`tests/test_bot.py`).
"""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.shadow import takeover_path as tp
from agentic_daytrade_lab.shadow.takeover_path_live import BotPathShadow
from agentic_daytrade_lab.trading import exits
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import RUN, World, ms, run, until
from tests.test_takeover import command, later, order_requests, taken_over

RISE = (43_650.0, 43_720.0, 43_800.0, 43_900.0, 44_000.0, 44_100.0, 44_150.0)
"""`tests/test_bot.py`'s rise: X2 touched on the way (the first exit), then a 5-minute close."""


class PathWorld(World):
    """`World` whose bot carries the bot-path shadow, or not."""

    shadow_on: bool = True

    async def start(self, now: datetime, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        journal = BotJournal(self.root, "BTC")
        stores = Stores(self.root, "BTC", INSTRUMENT)
        self.bot = Bot(
            self.client,
            stores,
            journal,
            Control(self.root, "BTC"),
            exit_settings=self.exit_settings,
            takeover_path=BotPathShadow(stores, journal) if self.shadow_on else None,
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot


def mine(line: dict[str, Any]) -> bool:
    return line.get("setup") == tp.SETUP


def path_lines(world: World) -> list[dict[str, Any]]:
    return [x for x in world.lines() if mine(x)]


async def flatten(world: World, bot: Bot) -> None:
    now = later(world)
    done = await bot.manual.execute(command("flatten", now), now)
    assert done.ok, done.reason
    await until(lambda: world.fake.position == 0)
    await world.tick(later(world, 2))
    assert bot.trade is None


async def owner_rides_it(world: PathWorld) -> None:
    """Taken over at 43,490; the rise fills X2 (the resting target the owner kept); the price
    falls back to 43,600, below the bot's break-even stop, above the owner's 43,100; the owner
    flattens there."""
    bot = await taken_over(world)
    for price in RISE:
        await world.close(price)
    await world.close(43_600.0, low=43_590.0)
    await flatten(world, bot)
    assert world.client is not None
    await world.client.close()


def outcome(root: Path, on: bool) -> tuple[list[Any], list[dict[str, Any]]]:
    world = PathWorld.at_noon(root)
    world.shadow_on = on
    run(lambda: owner_rides_it(world))
    return [(r.method, r.params) for r in world.fake.requests], world.lines()


# --- 1 and 2: it changes nothing, and plays the bot's exits ------------------------------------


def test_the_live_trade_is_the_same_and_the_bot_path_plays_the_bot_s_exits(
    tmp_path: Path,
) -> None:
    off_calls, off_lines = outcome(tmp_path / "off", False)
    on_calls, on_lines = outcome(tmp_path / "on", True)
    assert on_calls == off_calls
    assert [x for x in on_lines if not mine(x)] == off_lines
    shadow = [x for x in on_lines if mine(x)]
    [taken] = [x for x in off_lines if x.get("event") == "takeover"
               and x.get("action") == "taken over"]  # fmt: skip
    number = taken["trade"]
    assert all(x["shadow"] is True and x["trade"] == f"T-{number}" for x in shadow)
    assert {x["live_trade"] for x in shadow} == {number}
    entry = shadow[0]
    assert entry["event"] == "shadow entry"
    assert (entry["price"], entry["takeover_reason"]) == (43_490.0, "stop too far")
    assert entry["time"] == taken["time"]
    assert entry["not_played"] == ["slices not yet placed", "re-entries", "flow exits"]
    exits_ = [x for x in shadow if x["event"] == "shadow exit"]
    # the first exit at X2, as the live target the owner kept filled
    [x2] = [x for x in off_lines if x.get("event") == "fill" and x.get("label", "").endswith("-x1")]
    assert (exits_[0]["exit"], exits_[0]["price"]) == ("first exit", x2["price"])
    # the bot would have moved the stops to break-even; the owner's stayed at 43,100
    [be] = [x for x in shadow if x.get("break_even")]
    assert 43_490.0 < be["break_even"] < 43_650.0
    # the fall to 43,590 took the bot path's break-even stop: it is flat, its last line final
    assert exits_[-1]["exit"] == "break-even" and exits_[-1]["final"] is True
    assert exits_[-1]["result_btc"] is not None
    path = exits_[-1]["state"]["path"]
    assert path["reason"] == "stop too far" and path["takeover_price"] == 43_490.0
    assert path["mae_pts"] == 0.0  # it never went below the takeover price while held
    assert path["risk_btc"] > 0 and path["owner_risk_btc"] >= path["risk_btc"]
    # no order of its own: every order sent is the live trade's, the same as with it off
    assert not [x for x in shadow if x["event"] not in ("shadow entry", "shadow update",
                                                        "shadow exit")]  # fmt: skip


# --- 3. the owner's Flatten, the bot's close-all -----------------------------------------------


def test_the_owner_s_flatten_leaves_the_bot_path_going_alone(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        bot = await taken_over(world)
        await world.close(43_520.0, low=43_515.0)
        await flatten(world, bot)
        await world.close(43_530.0, low=43_525.0)
        lines = path_lines(world)
        assert [x["event"] for x in lines][:1] == ["shadow entry"]
        [closed] = [x for x in lines if x.get("owner_closed")]
        assert "goes on alone" in closed["reason"]
        assert not [x for x in lines if x["event"] == "shadow exit"], "Flatten is the owner's"
        for price in RISE:
            await world.close(price)
        first = [x for x in path_lines(world) if x["event"] == "shadow exit"]
        assert first and first[0]["exit"] == "first exit" and first[0]["final"] is False
        await world.close(43_600.0, low=43_590.0)
        last = [x for x in path_lines(world) if x["event"] == "shadow exit"][-1]
        assert last["final"] is True and last["state"]["path"]["owner_done"] is True
        sent = len(world.fake.requests)
        await world.close(43_000.0, low=42_990.0)
        assert order_requests(world, sent) == [] and not world.fake.stops()
        assert len([x for x in path_lines(world) if x["event"] == "shadow exit"]) == 2
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_bot_s_close_all_closes_the_bot_path_too(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        bot = await taken_over(world)
        await world.close(43_520.0, low=43_515.0)
        Control(tmp_path, "BTC").stop("flatten")  # stop-bot --flatten (C11)
        await world.tick(later(world, 3))
        await until(lambda: world.fake.position == 0)
        await world.tick(later(world, 4))
        assert bot.trade is None
        await world.close(43_530.0, low=43_525.0)
        [last] = [x for x in path_lines(world) if x["event"] == "shadow exit"]
        assert (last["exit"], last["final"]) == ("live close", True)
        assert "the live trade closed" in last["note"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- 4. a restart -------------------------------------------------------------------------------


def test_a_restart_takes_the_bot_path_back(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        await taken_over(world)
        for price in RISE:
            await world.close(price)
        assert world.client is not None
        await world.client.close()  # the process dies
        again = await world.start(later(world, 5))
        assert again.trade is not None and again.trade.taken_over is not None
        assert again.trade.taken_over.position is None  # not journaled: the shadow's lines are
        await world.close(43_640.0, low=43_630.0)  # the shadow's first read after a restart
        await world.close(43_600.0, low=43_590.0)
        lines = path_lines(world)
        [resumed] = [x for x in lines if x.get("resumed") is True and x["event"] == "shadow update"]
        assert "restart" in resumed["reason"]
        assert len([x for x in lines if x["event"] == "shadow entry"]) == 1
        last = [x for x in lines if x["event"] == "shadow exit"][-1]
        assert (last["exit"], last["final"]) == ("break-even", True)
        await world.client.close()

    run(scenario)


def test_a_restart_before_the_first_line_starts_the_bot_path_from_the_takeover(
    tmp_path: Path,
) -> None:
    """#393: the takeover line written, the bot path not started yet, the bot dies. Nothing
    filled since: the restart rebuilds the position the bot held at the takeover (the stops of
    the `takeover` line's orders) and the bot path starts from the takeover."""

    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        world.shadow_on = False
        before = await taken_over(world)
        assert before.trade is not None and before.trade.taken_over is not None
        held = before.trade.taken_over.position
        assert held is not None and world.client is not None
        await world.client.close()
        world.shadow_on = True
        again = await world.start(later(world, 5))
        assert again.trade is not None and again.trade.taken_over is not None
        rebuilt = again.trade.taken_over.position
        assert rebuilt is not None
        assert [(s.label, s.size, s.stop) for s in rebuilt.slices] == [
            (s.label, s.size, s.stop) for s in held.slices
        ]
        await world.close(43_520.0, low=43_515.0)
        [entry] = [x for x in path_lines(world) if x["event"] == "shadow entry"]
        assert entry["live_trade"] == again.trade.trade
        await world.client.close()

    run(scenario)


def test_no_bot_path_when_it_filled_before_the_restart_s_first_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A target filled while the bot was down, before the bot path's first line: the position
    at the takeover is not known any more (#393 rebuilds it only when nothing filled since)."""

    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        world.shadow_on = False
        await taken_over(world)
        assert world.client is not None
        await world.client.close()
        [target] = sorted(
            (o for o in world.fake.open.values() if o["order_type"] == "limit"),
            key=lambda o: o["price"],
        )[:1]
        world.fake.fill(target["order_id"], target["amount"], target["price"])
        world.shadow_on = True
        await world.start(later(world, 5))
        with caplog.at_level(logging.WARNING):
            await world.close(43_520.0, low=43_515.0)  # the shadow's first read after a restart
            await world.close(43_530.0, low=43_525.0)
        assert not path_lines(world), "a path from the owner's stops would not be the bot's"
        assert "no bot path" in caplog.text
        await world.client.close()

    run(scenario)


# --- 5. it never raises -----------------------------------------------------------------------


def test_a_failing_read_is_logged_and_never_reaches_the_bot(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        world = PathWorld.at_noon(tmp_path)
        bot = await taken_over(world)
        shadow = bot.takeover_path
        assert shadow is not None

        class Broken(Stores):
            def closed(self, *_: Any) -> list[Candle]:
                raise OSError("the candle store is gone")

        shadow.stores = Broken(tmp_path, "BTC", INSTRUMENT)  # the shadow's reads only
        with caplog.at_level(logging.ERROR):
            await world.close(43_520.0, low=43_515.0)
        assert "bot path shadow: tick failed" in caplog.text
        assert bot.trade is not None  # the bot ticked on
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_no_store_read_while_no_trade_is_taken_over(tmp_path: Path) -> None:
    shadow = BotPathShadow(Stores(tmp_path, "BTC", INSTRUMENT), BotJournal(tmp_path, "BTC"))
    reads: list[Any] = []
    shadow.stores.closed = lambda *a: reads.append(a) or []  # type: ignore[method-assign]
    shadow.tick(datetime(2026, 12, 18, 12, tzinfo=UTC), None, lambda: None)
    assert reads == [] and shadow.last_30s is None


# --- the figures (pure) ------------------------------------------------------------------------


def a_long(stop: float, size: float = 200.0, fill: float = 43_500.0) -> exits.Position:
    return exits.Position(
        side="long",
        slices=(exits.Slice("a-1", fill, size, size, stop),),
        instrument=exits.Instrument(),
    )


def bar(low: float, high: float) -> Candle:
    start = datetime(2026, 12, 18, 12, tzinfo=UTC)
    return Candle(start, timedelta(seconds=30), high, high, low, low, 1.0, 1.0, 1)


class _Taken:
    at = datetime(2026, 12, 18, 11, 59, tzinfo=UTC)
    price: float | None = 43_490.0
    reason = "news"
    position: exits.Position | None = None


def test_the_risk_to_the_stops_and_the_adverse_excursion() -> None:
    assert tp.at_risk_btc(a_long(43_100.0)) == pytest.approx(200 * (1 / 43_100 - 1 / 43_500))
    assert tp.at_risk_btc(a_long(43_600.0)) == 0.0  # the stop is past the fill: nothing at risk
    path = tp.start(1, "long", _Taken.at, _Taken(), a_long(43_100.0))
    assert path.id == "T-1" and path.filled_usd == 200.0 and path.initial_stop == 43_100.0
    path.track(bar(43_400.0, 43_520.0), a_long(43_000.0))
    assert path.mae_pts == 90.0 and path.owner_mae_pts == 90.0
    assert path.owner_risk_btc > path.risk_max_btc > 0
    path.track(bar(43_450.0, 43_700.0), None)  # the owner's trade is closed: only the bot's
    assert path.mae_pts == 90.0 and path.owner_mae_pts == 90.0
    unknown = _Taken()
    unknown.price = None
    blind = tp.start(2, "long", _Taken.at, unknown, a_long(43_100.0))
    blind.track(bar(43_000.0, 43_100.0), None)
    assert blind.mae_pts == 0.0  # no takeover price: no excursion from it, never invented
    again = tp.restore({"live_trade": 1, "state": path.state()})
    assert (again.id, again.mae_pts, again.reason) == ("T-1", 90.0, "news")
