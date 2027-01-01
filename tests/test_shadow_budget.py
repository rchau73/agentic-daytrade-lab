"""#290: the shadows read a few closes per bot tick, so a backlog never freezes the event loop.

The issue's scenario (the shadow runner 500 closes behind, the bot ticking: no tick spends more
than 200 ms in the shadows, the order client and the health stamp keep running), then the
equivalence the design rests on: a backlog read a few closes per tick writes the same lines,
in the same order, as one read in one go, for each shadow that reads closes (the defended-level
runner, the flow-exit shadow, the edge-first-exit shadow). No network: `FakeDeribit`, `tmp_path`.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import HEALTH_EVERY, Bot
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow import flow_exits as fx
from agentic_daytrade_lab.shadow.budget import MAX_CLOSES, SLOW_S, UNLIMITED, CloseBudget
from agentic_daytrade_lab.shadow.first_exit_edge_live import EdgeExitShadow
from agentic_daytrade_lab.shadow.flow_exits_live import FlowExitShadow
from agentic_daytrade_lab.shadow.runner import ShadowRunner
from agentic_daytrade_lab.shadow.settings import FixedDefended
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build
from tests import shadow_day
from tests import test_first_exit_edge_shadow as edge
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, SECRET, FakeDeribit
from tests.test_bot import book
from tests.test_shadow import World

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
BACKLOG = 500
START = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
TICK = timedelta(milliseconds=250)  # the bot's `TICK`


def backlog_world(root: Path) -> World:
    """The recorded day's 500 closes from 09:00 UTC (and its 5-minute candles), as stored."""
    c5 = [c for c in shadow_day.five_minute() if c.start.date() == date(2026, 12, 16)]
    window = [c for c in c5 if c.start >= START][: BACKLOG // 10]
    c30s = shadow_day.thirty_second(window)
    assert len(c30s) == BACKLOG
    world = World(root, c30s, shadow_day.flow(c30s))
    CandleStore(root).write(INSTRUMENT, c5)  # the day's 5-minute levels too
    return world


def caught_up(runner: ShadowRunner, now: datetime, end: datetime, ticks: int = 1_000) -> int:
    """Tick at `now` until the runner read its last close; the ticks it took."""
    for n in range(1, ticks + 1):
        runner.tick(now)
        if runner.last_30s == end:
            return n
    raise AssertionError(f"not caught up after {ticks} ticks: {runner.last_30s}")


# --- the budget ----------------------------------------------------------------------------------


def frozen() -> float:
    """A clock that never moves: only the close cap limits a tick, on any machine."""
    return 0.0


def candle(n: int) -> Candle:
    return Candle(START + n * THIRTY_S, THIRTY_S, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0)


def test_the_budget_takes_the_oldest_closes_in_order_up_to_its_cap() -> None:
    seen: list[Candle] = []
    closes = [candle(n) for n in range(25)]
    assert CloseBudget(clock=frozen).run(closes, seen.append) == MAX_CLOSES == 10
    assert seen == closes[:10]


def test_the_budget_stops_once_its_time_is_spent_and_always_takes_one() -> None:
    clock = iter(float(n) * 0.03 for n in range(100))  # 30 ms per close
    seen: list[Candle] = []
    budget = CloseBudget(seconds=0.05, clock=lambda: next(clock))
    assert budget.run([candle(n) for n in range(10)], seen.append) == 2  # 30 ms, then 60 ms
    slow = iter((0.0, 10.0))
    once = CloseBudget(seconds=0.05, clock=lambda: next(slow))
    assert once.run([candle(0), candle(1)], seen.append) == 1  # one slow close still moves on


def test_a_budget_of_no_close_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        CloseBudget(max_closes=0)


# --- the issue's scenario ------------------------------------------------------------------------


def backlogged_bot(
    root: Path, *, shadows: bool, ticks: int = 4 * BACKLOG // MAX_CLOSES
) -> tuple[list[dict[str, Any]], list[Any], int]:
    """The bot started after the 500 closes with the shadow runner 500 closes behind (and the
    flow-exit and edge shadows on), ticked every 250 ms until the runner caught up: each tick
    spends at most 200 ms in the shadows and stamps the health; returns every journal line, the
    requests the exchange received and the ticks it took (at most `ticks`)."""
    world = backlog_world(root)
    BooksStore(root).write(book(date(2026, 12, 16)))
    fake = FakeDeribit()
    end = world.candles[-1].end
    done = 0

    async def scenario() -> None:
        nonlocal done
        client = DeribitOrderClient(
            SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", INSTRUMENT,
            connect=fake.connect, run="1216090000", request_timeout=1.0,
        )  # fmt: skip
        stores = Stores(root, "BTC", INSTRUMENT)
        runner = ShadowRunner(
            stores, world.journal, FixedDefended(), flow=world.source, since=START
        )
        bot = Bot(
            client,
            stores,
            world.journal,
            Control(root, "BTC"),
            shadow=runner if shadows else None,
            flow_exits=FlowExitShadow(stores, world.journal) if shadows else None,
            edge_exit=EdgeExitShadow(stores, world.journal) if shadows else None,
        )
        now = end + timedelta(seconds=2, milliseconds=200)
        fake.now_ms = int(now.timestamp() * 1000)
        await bot.start(now)
        for _ in range(ticks):
            before = runner.last_30s
            await bot.tick(now)
            assert bot.shadow_s <= SLOW_S, f"{bot.shadow_s * 1000:.0f} ms in the shadows"
            if before is not None and runner.last_30s is not None:
                assert runner.last_30s - before <= MAX_CLOSES * THIRTY_S
            assert client.ready.is_set() and bot.health_at is not None
            assert now - bot.health_at < HEALTH_EVERY
            assert health.bot_connected_at(root, "BTC") == bot.health_at
            done += 1
            if shadows and runner.last_30s == end:
                break
            now += TICK
            fake.now_ms = int(now.timestamp() * 1000)
        await client.close()

    asyncio.run(asyncio.wait_for(scenario(), timeout=120))
    days = sorted({c.start.date() for c in world.candles} | {end.date()})
    lines = [r for d in days for r in world.journal.lines(d)]
    return lines, [(r.method, r.params) for r in fake.requests], done


def test_a_long_shadow_backlog(tmp_path: Path) -> None:
    """Given the shadow runner is 500 closes behind, when the bot ticks, then no tick spends more
    than 200 ms in the shadows and the order client and the health stamp keep running; the
    backlog is caught up in order, with the lines of a catch-up in one go, and the bot's own
    lines and requests are those of a bot with no shadow at all."""
    lines, requests, ticks = backlogged_bot(tmp_path / "on", shadows=True)
    assert ticks >= BACKLOG // MAX_CLOSES  # at most 10 closes a tick
    shadow = [r for r in lines if r.get("shadow") is True]
    assert any(r["event"] == "shadow entry" for r in shadow)
    # the same lines as the whole backlog read in one tick
    reference = backlog_world(tmp_path / "one go")
    BooksStore(reference.root).write(book(date(2026, 12, 16)))  # the size reads the day's B
    runner = ShadowRunner(
        Stores(reference.root, "BTC", INSTRUMENT), reference.journal, FixedDefended(),
        flow=reference.source, since=START,
    )  # fmt: skip
    runner.budget = UNLIMITED
    end = reference.candles[-1].end
    assert caught_up(runner, end + timedelta(seconds=3), end) == 1
    assert shadow == reference.lines()
    # the bot's own work is the same with no shadow, for as many ticks
    off_lines, off_requests, _ = backlogged_bot(tmp_path / "off", shadows=False, ticks=ticks)
    assert [r for r in lines if r.get("shadow") is not True] == off_lines
    assert requests == off_requests


def test_a_backlog_read_a_few_closes_a_tick_writes_the_lines_of_one_go(tmp_path: Path) -> None:
    """The defended-level and sweep runner: in one go, 10 a tick, 1 a tick (its time spent at
    each close) and the replay, close by close, write the same lines."""
    results = []
    budgets = (
        UNLIMITED,
        CloseBudget(clock=frozen),  # the close cap alone: 10 a tick
        CloseBudget(seconds=0.0),  # the time is spent after each close: one a tick
    )
    for n, budget in enumerate(budgets):
        world = backlog_world(tmp_path / str(n))
        runner = ShadowRunner(
            Stores(world.root, "BTC", INSTRUMENT), world.journal, FixedDefended(),
            flow=world.source, since=START,
        )  # fmt: skip
        runner.budget = budget
        end = world.candles[-1].end
        ticks = caught_up(runner, end + timedelta(seconds=3), end)
        assert ticks == {0: 1, 1: BACKLOG // MAX_CLOSES, 2: BACKLOG}[n]
        results.append(world.lines())
    replayed = backlog_world(tmp_path / "replay")
    replayed.replay()
    assert results[0] and any(r["event"] == "shadow entry" for r in results[0])
    assert results[0] == results[1] == results[2] == replayed.lines()


# --- the shadows that follow the live trade ------------------------------------------------------


def edge_lines(root: Path, budget: CloseBudget) -> tuple[list[dict[str, Any]], int]:
    """The edge shadow 22 closes behind the live short (the trade of
    `tests/test_first_exit_edge_shadow.py`): the first exit, then a drift down."""
    shadow = edge.live_shadow(root)
    shadow.budget = budget
    bars = [
        edge.bar(edge.T, 48_590.0, 48_610.0, 48_600.0),
        edge.bar(edge.T + THIRTY_S, 48_350.0, 48_600.0, 48_380.0),
    ]
    for n in range(2, 22):
        close = 48_380.0 - 15 * n
        bars.append(edge.bar(edge.T + n * THIRTY_S, close - 10, close + 20, close))
    CandleStore(root).write("BTC-PERPETUAL", bars)
    shadow.last_30s = bars[0].start  # the bot's loop stalled after its last tick
    trade = edge._Trade(5994751, continuation=True)
    p = edge.live_position()
    now = bars[-1].end + timedelta(seconds=2)
    ticks = 0
    while shadow.last_30s != bars[-1].end:
        shadow.tick(now, trade, lambda: p, edge.LIVE)
        ticks += 1
        assert ticks <= len(bars)
    return edge.lines_of(root), ticks


def test_the_edge_shadow_s_backlog_a_close_a_tick_writes_the_lines_of_one_go(
    tmp_path: Path,
) -> None:
    whole, one_tick = edge_lines(tmp_path / "one go", UNLIMITED)
    chunked, ticks = edge_lines(tmp_path / "a close a tick", CloseBudget(max_closes=1))
    assert (one_tick, ticks) == (1, 22)
    assert any(r["event"] == "shadow exit" and r["exit"] == "first exit" for r in whole)
    assert all(r["setup"] == fe.SETUP for r in whole)
    assert chunked == whole


def flow_exit_lines(root: Path, budget: CloseBudget) -> tuple[list[dict[str, Any]], int]:
    """The flow-exit shadow 21 closes behind a two-slice long whose exits rest at X5
    (`tests/test_flow_exits.py`'s trail): following it at the 5-minute close, then the trail."""
    from tests.test_flow_exits import _Trade, _walls

    m = 1_000_000.0
    start = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
    five = [
        Candle(start + i * FIVE_MIN, FIVE_MIN, c - 15, c + 5, c - 20, c, 6 * m, 4 * m, 10)
        for i in range(48)
        for c in (45_900.0 + 30 * i,)
    ]
    end5 = five[-1].end
    flat = (47_300.0, 47_305.0, 47_295.0, 47_300.0, 0.6 * m, 0.4 * m, 5)
    thirty = [Candle(end5 - (20 - j) * THIRTY_S, THIRTY_S, *flat) for j in range(20)]
    rising = [
        Candle(end5 + n * THIRTY_S, THIRTY_S, low, high, low, high, 0.7 * m, 0.3 * m, 5)
        for n, (high, low) in enumerate([(47_345.0 + 40 * k, 47_320.0 + 40 * k) for k in range(20)])
    ]
    CandleStore(root).write("BTC-PERPETUAL", five)
    CandleStore(root).write("BTC-PERPETUAL", [*thirty, *rising])
    WallStore(root).append(_walls(start, [(47_358.0, 47_642.0), (48_904.0, 49_096.0)]))
    journal = BotJournal(root, "BTC")
    shadow = FlowExitShadow(Stores(root, "BTC", "BTC-PERPETUAL"), journal)
    shadow.budget = budget
    shadow.last_30s = thirty[-1].start  # behind from the 5-minute close on
    position = exits.Position(
        side="long",
        slices=tuple(
            exits.Slice(f"adl-r-9-{i}", 46_000.0, 10_000.0, 10_000.0, 45_800.0) for i in (1, 2)
        ),
        x5=(47_358.0, 47_642.0),
    )
    trade = _Trade(9, Build(9, "buy", start, 45_900.0, 46_100.0, None, fixed_stop=45_800.0))
    now = rising[-1].end + timedelta(seconds=2)
    ticks = 0
    while shadow.last_30s != rising[-1].end:
        shadow.tick(now, trade, lambda: position)
        ticks += 1
        assert ticks <= 1 + len(rising)
    lines = [r for r in journal.lines(date(2026, 12, 22)) if r.get("setup") == fx.SETUP]
    return lines, ticks


def test_the_flow_exit_shadow_s_backlog_a_close_a_tick_writes_the_lines_of_one_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the scenario's last exits rest at X5, as in `tests/test_flow_exits.py` (v3.24-v3.41)
    monkeypatch.setitem(vars(exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)
    whole, one_tick = flow_exit_lines(tmp_path / "one go", UNLIMITED)
    chunked, ticks = flow_exit_lines(tmp_path / "a close a tick", CloseBudget(max_closes=1))
    assert (one_tick, ticks) == (1, 21)
    assert [r["event"] for r in whole][:2] == ["shadow entry", "shadow update"]
    assert len([r for r in whole if r.get("step")]) >= 2  # the trail stepped on the way up
    assert chunked == whole


# --- the warning ---------------------------------------------------------------------------------


def test_a_tick_over_200_ms_in_the_shadows_logs_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The shadows' time is measured each tick; a slow one names each shadow's share."""
    import agentic_daytrade_lab.bot.trader as trader

    clock = [0.0]
    monkeypatch.setattr(trader, "perf_counter", lambda: clock[0])
    stores = Stores(tmp_path, "BTC", INSTRUMENT)
    journal = BotJournal(tmp_path, "BTC")
    runner = ShadowRunner(stores, journal, FixedDefended())
    monkeypatch.setattr(runner, "tick", lambda now: clock.__setitem__(0, clock[0] + 0.25))
    client = DeribitOrderClient(
        SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", INSTRUMENT,
        connect=FakeDeribit().connect, run="1216090000", request_timeout=1.0,
    )  # fmt: skip
    bot = Bot(client, stores, journal, Control(tmp_path, "BTC"), shadow=runner)
    with caplog.at_level("WARNING", logger="agentic_daytrade_lab.bot.trader"):
        bot._shadows(START)
    assert bot.shadow_s == pytest.approx(0.25)
    [record] = [r for r in caplog.records if "shadows:" in r.getMessage()]
    assert record.getMessage() == "shadows: 250 ms in one tick (over 200 ms): runner 250 ms"
    clock[0] = 0.0
    monkeypatch.setattr(runner, "tick", lambda now: clock.__setitem__(0, clock[0] + 0.15))
    caplog.clear()
    with caplog.at_level("WARNING", logger="agentic_daytrade_lab.bot.trader"):
        bot._shadows(START)
    assert not [r for r in caplog.records if "shadows:" in r.getMessage()]
