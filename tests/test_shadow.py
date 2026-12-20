"""Defended levels in shadow mode (#178): one test per Gherkin scenario, named after it, then the
others the issue asks for: a replay equals live, no look-ahead, no order path, settings reload,
the journal kept out of the books, and the monitor's `GET /api/shadow`.

The stores are written here as the recorders write them; the flow rows come from an in-memory
source (the runner's `flow`), or from the recent file the flow recorder rewrites.
"""

import asyncio
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.indicators import Swing, SwingKind
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.monitor import schema
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.trades import TradeJournal
from agentic_daytrade_lab.shadow import defended, simulator
from agentic_daytrade_lab.shadow.runner import ShadowRunner, exit_word, replay, shadow_lines
from agentic_daytrade_lab.shadow.settings import (
    DEFAULT_SETTINGS,
    DefendedSettings,
    FixedDefended,
    RuntimeDefended,
    settings_path,
)
from tests import shadow_day
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, SECRET, FakeDeribit
from tests.test_bot import book
from tests.test_monitor import Clock, candles, quiet

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
DAY = date(2026, 12, 18)
T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SUPPORT = 44_000.0  # a round number: a candidate level with no other data
EXTREME = 44_002.0  # the lowest low of the two tests
REJECTION_HIGH = 44_036.0
ENTRY = 44_045.0  # the close above the rejection candle's high + 1 tick
STOP = EXTREME - 6 * 0.5  # 6 ticks beyond the defended extreme
FlowSource = Callable[[datetime, datetime], list[FlowRow]]


@pytest.fixture(autouse=True)
def no_real_trading_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV", "ADL_SETTINGS_DIR"):
        monkeypatch.delenv(name, raising=False)


# --- the market --------------------------------------------------------------------------------


def c30(
    start: datetime,
    o: float,
    h: float,
    low: float,
    c: float,
    buy: float = 10_000.0,
    sell: float = 10_000.0,
) -> Candle:
    return Candle(start, THIRTY_S, o, h, low, c, buy, sell, 10)


def row(
    time: datetime,
    buy: float = 300.0,
    sell: float = 300.0,
    *,
    bid_absorption: float = 0.0,
    bids: tuple[tuple[float, float], ...] = (),
) -> FlowRow:
    return FlowRow(
        time, buy, sell, buy - sell, 0.0, 4, 0.0, 0.0, 0.0, None, 0, 0.0, True,
        bids[0][0] if bids else None, None,
        tuple(p for p, _ in bids), tuple(s for _, s in bids), (), (),
        0.0, 0.0, 0.0, 0.0, bid_absorption, 0.0,
    )  # fmt: skip


def rows_of(c: Candle, **kwargs: Any) -> list[FlowRow]:
    return [row(c.start + timedelta(seconds=s), **kwargs) for s in range(30)]


def support_tested_twice() -> tuple[list[Candle], list[FlowRow]]:
    """20 quiet candles above 44,000, a first rejected test (low 44,002), 4 candles away, a
    second rejected test with absorption (60k USD sold into the level, 30k absorbed, no new low),
    then a 30 s close at 44,045, above the rejection candle's high 44,036."""
    out: list[Candle] = []
    t = T0
    for _ in range(20):
        out.append(c30(t, 44_080, 44_090, 44_070, 44_082))
        t += THIRTY_S
    out.append(c30(t, 44_040, 44_045, EXTREME, 44_038))  # test 1: a lower wick, back above
    t += THIRTY_S
    for _ in range(4):
        out.append(c30(t, 44_050, 44_070, 44_045, 44_060))
        t += THIRTY_S
    rejection = c30(t, 44_030, REJECTION_HIGH, 44_004, 44_032, sell=60_000.0)
    out.append(rejection)
    t += THIRTY_S
    out.append(c30(t, 44_032, 44_050, 44_030, ENTRY))
    flow = rows_of(rejection, sell=2_000.0, bid_absorption=1_000.0)
    return out, flow


def after_entry(last: Candle, closes: list[tuple[float, float, float]]) -> list[Candle]:
    """Candles after `last`: (high, low, close) each, opening at the previous close."""
    out = []
    prev = last
    for high, low, close in closes:
        prev = c30(prev.end, prev.close, high, low, close)
        out.append(prev)
    return out


class World:
    """The recorders' stores and a shadow runner over them."""

    def __init__(self, root: Path, candles_30s: list[Candle], flow: list[FlowRow]) -> None:
        self.root = root
        self.candles = candles_30s
        self.flow = flow
        store = CandleStore(root)
        store.write(INSTRUMENT, candles_30s)
        store.write(INSTRUMENT, aggregate(candles_30s, FIVE_MIN))
        self.journal = BotJournal(root, "BTC")

    def source(self, start: datetime, end: datetime) -> list[FlowRow]:
        return [r for r in self.flow if start <= r.time < end and r.end <= end]

    def replay(self, settings: DefendedSettings = DEFAULT_SETTINGS) -> ShadowRunner:
        start = self.candles[0].start
        return replay(
            Stores(self.root, "BTC", INSTRUMENT),
            self.journal,
            FixedDefended(settings),
            start,
            self.candles[-1].end,
            flow=self.source,
        )

    def lines(self, event: str | None = None) -> list[dict[str, Any]]:
        days = sorted({c.start.date() for c in self.candles})
        found = [r for d in days for r in shadow_lines(self.journal, d)]
        return [r for r in found if event is None or r["event"] == event]


def spy_on_orders(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every order method of the order client records its call and fails: none may be reached."""
    calls: list[str] = []
    for name in (
        "start", "resume", "place_entry", "cancel_entry", "move_entry", "move_stop",
        "reduce_position", "rest_exit", "cancel_exit", "cancel_all", "close_position", "_call",
    ):  # fmt: skip

        def tripwire(*args: Any, _name: str = name, **kwargs: Any) -> Any:
            calls.append(_name)
            raise AssertionError(f"the shadow reached the order client: {_name}")

        monkeypatch.setattr(DeribitOrderClient, name, tripwire)
    return calls


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_a_support_tested_twice_with_absorption_enters_with_no_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Given a support tested twice with absorption, when a 30 s candle closes above the
    rejection candle's high, then a shadow entry is journaled with its stop beyond the low and
    no order is sent."""
    calls = spy_on_orders(monkeypatch)
    market, flow = support_tested_twice()
    world = World(tmp_path, market, flow)
    world.replay()
    [signal] = world.lines("shadow signal")
    assert signal["status"] == "new" and signal["shadow"] is True
    assert signal["side"] == "buy" and signal["kind"] == "support"
    assert signal["level"] == SUPPORT and signal["tests"] == 2
    assert signal["extreme"] == EXTREME
    assert [s["name"] for s in signal["signs"]] == ["absorption"]
    assert "absorption: 60k USD sold into 44,000.0" in signal["reason"]
    assert "2 rejected tests" in signal["reason"] and "score" in signal["reason"]
    assert signal["trigger"] == REJECTION_HIGH + 0.5
    [entry] = world.lines("shadow entry")
    assert entry["time"] == market[-1].end.isoformat()
    assert entry["price"] == ENTRY
    assert entry["stop"] == STOP < EXTREME  # beyond the defended low
    assert entry["risk"] == ENTRY - STOP
    assert entry["trade"] == signal["trade"] == signal["id"]  # a string: never in the books
    assert isinstance(entry["trade"], str) and signal["setup"] == "defended level"
    assert calls == []


def test_no_half_r_within_the_time_stop_exits_at_the_time_stop(tmp_path: Path) -> None:
    """Given a shadow trade with no +0.5R within the time stop, then it exits at the time stop."""
    market, flow = support_tested_twice()
    half_r = ENTRY + 0.5 * (ENTRY - STOP)
    drift = [(half_r - 1, 44_040.0, 44_048.0)] * DEFAULT_SETTINGS.time_stop_candles
    market += after_entry(market[-1], drift)
    world = World(tmp_path, market, flow)
    world.replay()
    [exit_] = world.lines("shadow exit")
    assert exit_["label"] == "time stop" and exit_["final"] is True
    assert exit_["time"] == market[-1].end.isoformat()
    assert exit_["price"] == 44_048.0
    assert exit_["result_r"] == pytest.approx((44_048.0 - ENTRY) / (ENTRY - STOP), abs=1e-4)


def trade_at(entry: float = 100_000.0, stop: float = 99_900.0) -> simulator.ShadowTrade:
    return simulator.ShadowTrade(
        id="S-1", side="buy", signal_time=T0, entry_time=T0, entry=entry, stop=stop,
        initial_stop=stop, risk=entry - stop, amount_usd=1_000.0, size_note="1 slice",
        score=80.0, inside_wall_range=False, against_gamma=False, target=100_600.0,
    )  # fmt: skip


def quiet_before(n: int = 10) -> list[Candle]:
    return [c30(T0 + i * THIRTY_S, 100_000, 100_020, 99_990, 100_010) for i in range(n)]


def test_a_confirmed_breakout_trails_the_runner_and_none_ends_at_the_partial() -> None:
    """Given a breakout with range expansion, volume and flow, then the runner trails; without
    it, the trade ends at the partial and break-even."""
    s = DEFAULT_SETTINGS
    before = quiet_before()  # ranges of 30, volume 20k each
    reach = T0 + 10 * THIRTY_S
    # +2R (100,200) in a candle of range 260 (8.7x) and 80k volume (4x), buyers in its seconds
    burst = Candle(reach, THIRTY_S, 100_010, 100_250, 99_990, 100_240, 60_000, 20_000, 50)
    buyers = rows_of(burst, buy=2_000.0, sell=500.0)
    trade, legs, note = simulator.on_close(trade_at(), burst, before, buyers, [], s)
    assert [leg.label for leg in legs] == ["partial"]
    assert legs[0].price == 100_200.0 and legs[0].r == pytest.approx(1.0)
    assert trade.runner and trade.breakeven and trade.stop == 100_000.0 and not trade.closed
    assert note is not None and note.startswith("breakout confirmed")
    # at the next 5-minute close the runner's stop trails to the last 5 m swing low below it
    swing = Swing(SwingKind.LOW, T0 + timedelta(minutes=1), 100_120.0, T0 + timedelta(minutes=3))
    five = T0 + timedelta(minutes=10)
    later = c30(five - THIRTY_S, 100_240, 100_300, 100_200, 100_280)
    trade, legs, note = simulator.on_close(trade, later, [*before, burst], [], [swing], s)
    assert legs == [] and trade.stop == 100_120.0
    assert note is not None and "trailed" in note

    # without the breakout (sellers in its seconds): the rest exits at the partial
    sellers = rows_of(burst, buy=500.0, sell=2_000.0)
    ended, legs, note = simulator.on_close(trade_at(), burst, before, sellers, [], s)
    assert [leg.label for leg in legs] == ["partial", "no breakout"]
    assert {leg.price for leg in legs} == {100_200.0}
    assert ended.closed and ended.breakeven and not ended.runner and ended.result_r == 2.0
    assert note is not None and note.startswith("no breakout")


def test_a_replay_over_a_recorded_day_produces_the_same_signals_as_live(tmp_path: Path) -> None:
    """A replay over a recorded day produces the same signals as live (no look-ahead): the
    runner ticking on its own clock every 10 s, the stores holding the whole day from the start,
    writes the same lines as `replay`, close by close."""
    c5 = [c for c in shadow_day.five_minute() if c.start.date() == date(2026, 12, 16)]
    window = [c for c in c5 if datetime(2026, 12, 16, 11, 30, tzinfo=UTC) <= c.start]
    window = [c for c in window if c.start < datetime(2026, 12, 16, 13, 0, tzinfo=UTC)]
    c30s = shadow_day.thirty_second(window)
    flow = shadow_day.flow(c30s)
    live_root, replay_root = tmp_path / "live", tmp_path / "replay"
    worlds = []
    for root in (live_root, replay_root):
        world = World(root, c30s, flow)
        CandleStore(root).write(INSTRUMENT, c5)  # the day's 5-minute levels too
        worlds.append(world)
    live, replayed = worlds
    replayed.replay()
    runner = ShadowRunner(
        Stores(live_root, "BTC", INSTRUMENT), live.journal, FixedDefended(),
        flow=live.source, since=c30s[0].start,
    )  # fmt: skip
    now = c30s[0].start
    while now <= c30s[-1].end + timedelta(seconds=10):
        runner.tick(now)
        now += timedelta(seconds=10)
    signals = replayed.lines("shadow signal")
    assert len([s for s in signals if s["status"] == "new"]) >= 2
    assert replayed.lines("shadow entry")
    assert live.lines() == replayed.lines()


def test_no_look_ahead(tmp_path: Path) -> None:
    """The lines up to a time are the same whether the stores hold the rest of the day or not."""
    c5 = [c for c in shadow_day.five_minute() if c.start.date() == date(2026, 12, 16)]
    start, cut = (datetime(2026, 12, 16, h, m, tzinfo=UTC) for h, m in ((11, 30), (12, 25)))
    whole = shadow_day.thirty_second([c for c in c5 if start <= c.start < cut + FIVE_MIN * 6])
    flow = shadow_day.flow(whole)
    full = World(tmp_path / "full", whole, flow)
    part = World(
        tmp_path / "part", [c for c in whole if c.end <= cut], [r for r in flow if r.end <= cut]
    )
    for world, upto in ((full, whole[-1].end), (part, cut)):
        CandleStore(world.root).write(INSTRUMENT, [c for c in c5 if c.end <= upto])
    full.replay()
    part.replay()
    before_cut = [r for r in full.lines() if datetime.fromisoformat(r["time"]) <= cut]
    assert before_cut and before_cut == part.lines()
    assert any(r["event"] == "shadow entry" for r in before_cut)


# --- no order path --------------------------------------------------------------------------------


def test_the_shadow_package_cannot_reach_an_order_client() -> None:
    """Importing the shadow runner and the monitor's reader loads no execution module (the order
    client), and the runner is built from the stores, the journal and the settings only."""
    code = (
        "import sys, inspect\n"
        "import agentic_daytrade_lab.shadow.runner as r, agentic_daytrade_lab.monitor.shadow\n"
        "bad = [m for m in sys.modules if m.startswith('agentic_daytrade_lab.execution')\n"
        "       or m in ('agentic_daytrade_lab.trading.entry_orders',\n"
        "                'agentic_daytrade_lab.trading.exit_orders')]\n"
        "assert not bad, bad\n"
        "params = list(inspect.signature(r.ShadowRunner).parameters)\n"
        "assert params == ['stores', 'journal', 'settings', 'flow', 'since'], params\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_a_full_replay_calls_no_order_method(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full replay with a shadow entry and exits: no order client method is ever reached."""
    calls = spy_on_orders(monkeypatch)
    market, flow = support_tested_twice()
    market += after_entry(market[-1], [(44_200.0, 44_040.0, 44_190.0)])  # +2R, no breakout
    world = World(tmp_path, market, flow)
    world.replay()
    assert world.lines("shadow entry") and world.lines("shadow exit")
    assert calls == []


def test_the_bot_runs_the_shadow_and_sends_no_order(tmp_path: Path) -> None:
    """The bot's loop with its shadow runner on a day with no walls (no playbook decision): the
    shadow journals its trade, and the fake exchange receives no order of any kind."""
    market, flow = support_tested_twice()
    market += after_entry(market[-1], [(44_200.0, 44_040.0, 44_190.0)])
    world = World(tmp_path, market, flow)
    FlowStore(tmp_path).write_recent(INSTRUMENT, flow)  # the flow recorder's recent rows
    BooksStore(tmp_path).write(book(DAY))
    fake = FakeDeribit()

    async def scenario() -> None:
        client = DeribitOrderClient(
            SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", INSTRUMENT,
            connect=fake.connect, run="1218115950", request_timeout=1.0,
        )  # fmt: skip
        stores = Stores(tmp_path, "BTC", INSTRUMENT)
        shadow = ShadowRunner(stores, world.journal, FixedDefended(), since=market[0].start)
        bot = Bot(client, stores, world.journal, Control(tmp_path, "BTC"), shadow=shadow)
        start = market[0].start
        fake.now_ms = int(start.timestamp() * 1000)
        await bot.start(start)
        for candle in market:
            now = candle.end + timedelta(seconds=2, milliseconds=200)
            fake.now_ms = int(now.timestamp() * 1000)
            await bot.tick(now)
        await client.close()

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
    [entry] = world.lines("shadow entry")
    assert entry["price"] == ENTRY and entry["amount_usd"] == 200.0  # 1 slice of B ÷ 5
    assert world.lines("shadow exit")
    for method in ("private/buy", "private/sell", "private/edit", "private/cancel",
                   "private/cancel_all", "private/close_position"):  # fmt: skip
        assert fake.called(method) == [], method


# --- the detector and the size ------------------------------------------------------------------


def test_one_test_or_no_flow_sign_is_not_defended() -> None:
    market, flow = support_tested_twice()
    window = market[:-1]  # up to the rejection candle
    levels = [defended.Level(SUPPORT, ("round 44,000",))]
    assert defended.detect(window, levels, flow, None, DEFAULT_SETTINGS) is not None
    assert defended.detect(window, levels, [], None, DEFAULT_SETTINGS) is None  # no flow sign
    three = DefendedSettings(min_tests=3)
    assert defended.detect(window, levels, flow, None, three) is None
    # the same test does not signal twice: one more rejecting candle in the same test
    again = [*window, c30(window[-1].end, 44_030, 44_036, 44_006, 44_032, sell=60_000.0)]
    assert defended.detect(again, levels, rows_of(again[-1], sell=2_000.0), None,
                           DEFAULT_SETTINGS) is None  # fmt: skip


def test_dom_refill_and_delta_turning_are_flow_signs() -> None:
    market, _ = support_tested_twice()
    rejection = market[-2]
    rows = []
    for s in range(30):
        size = 100_000.0 if s < 5 else 30_000.0 if s < 15 else 90_000.0
        buy, sell = (500.0, 5_000.0) if s < 20 else (5_000.0, 500.0)
        rows.append(row(rejection.start + timedelta(seconds=s), buy, sell,
                        bids=((44_000.0, size), (43_999.5, 10.0))))  # fmt: skip
    signs = defended.flow_signs(
        "support", SUPPORT, rejection, rows, market[:-1], [], DEFAULT_SETTINGS
    )
    assert [s.name for s in signs] == ["dom refill", "delta turning"]
    assert "100k -> 30k -> 90k" in signs[0].text
    assert "sellers 90k USD, then buyers 45k USD in the last 10 s" in signs[1].text


def test_the_levels_come_from_closed_data_only() -> None:
    day = shadow_day.five_minute()
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    levels = defended.structural_levels(day, now, DEFAULT_SETTINGS)
    names = [n for _, n in levels]
    assert "previous day high" in names and "day open" in names and "open +1.0 %" in names
    assert any(n.startswith("5m swing") for n in names)
    # the candles after `now` change nothing: only what had closed is read
    closed = [c for c in day if c.end <= now]
    assert defended.structural_levels(closed, now, DEFAULT_SETTINGS) == levels
    # a swing is a level only once its 5 right-side candles closed: the last 25 minutes' pivots
    # are not levels yet
    recent = {f"{c.start:%H:%M}" for c in closed[-5:]}
    assert not [n for n in names if n.startswith("5m swing") and n[-5:] in recent]
    assert defended.round_levels(44_120.0, 500.0) == [
        (44_000.0, "round 44,000"),
        (44_500.0, "round 44,500"),
    ]


def test_the_size_outside_a_wall_range_and_against_the_gamma_rule() -> None:
    p = simulator.Pending(
        id="S-1", side="buy", signal_time=T0, level=SUPPORT, trigger=44_036.5, stop=STOP,
        extreme=EXTREME, score=80.0, inside_wall_range=True, against_gamma=False, target=None,
    )  # fmt: skip
    b_usd, b_btc = 10_000.0, 10_000.0 / 44_000.0
    assert simulator.size(p, ENTRY, b_usd, b_btc, DEFAULT_SETTINGS)[0] == 2_000.0  # B ÷ 5
    outside = replace(p, inside_wall_range=False)
    assert simulator.size(outside, ENTRY, b_usd, b_btc, DEFAULT_SETTINGS)[0] == 2_000.0
    wide = replace(outside, stop=43_500.0)  # a wide stop: 1 slice would cost more than 0.1 % of B
    amount, note = simulator.size(wide, ENTRY, b_usd, b_btc, DEFAULT_SETTINGS)
    loss = amount * (1 / 43_500 - 1 / ENTRY) + amount * 0.0005 * (1 / ENTRY + 1 / 43_500)
    assert amount == 730.0 and loss <= 0.001 * b_btc and "0.1 % of B" in note
    against = replace(p, against_gamma=True)
    assert simulator.size(against, ENTRY, b_usd, b_btc, DEFAULT_SETTINGS)[0] == 1_000.0
    assert simulator.size(p, ENTRY, None, None, DEFAULT_SETTINGS)[0] == 0.0


def test_against_the_gamma_rule_needs_a_high_score(tmp_path: Path) -> None:
    market, flow = support_tested_twice()
    world = World(tmp_path, market, flow)
    WallStore(tmp_path).append(
        WallRow(
            time=T0 - timedelta(minutes=1), asset="BTC", spot=44_080.0, expiry=None,
            call_wall=46_000.0, put_wall=42_000.0, call_low=45_900.0, call_high=46_100.0,
            put_low=41_900.0, put_high=42_100.0, flip=45_000.0, regime=NEGATIVE, score=1.0,
            call_walls=[RankedWall(1, 46_000.0, 45_900.0, 46_100.0)],
            put_walls=[RankedWall(1, 42_000.0, 41_900.0, 42_100.0)],
        )
    )  # fmt: skip
    world.replay()
    [signal] = world.lines("shadow signal")
    assert signal["against_gamma"] is True and signal["status"] == "skipped"
    assert "against the gamma rule" in signal["why"] and signal["regime"] == NEGATIVE
    assert not world.lines("shadow entry")


def test_the_result_in_btc_is_the_inverse_formula_less_taker_fees() -> None:
    trade = replace(
        trade_at(),
        legs=(simulator.Leg(T0, "partial", 100_200.0, 0.5, 1.0),
              simulator.Leg(T0, "break-even", 100_000.0, 0.5, 0.0)),
    )  # fmt: skip
    done = simulator.result(trade, DEFAULT_SETTINGS)
    gross = 500 * (1 / 100_000 - 1 / 100_200)
    fees = 1_000 * 0.0005 / 100_000 + 500 * 0.0005 / 100_200 + 500 * 0.0005 / 100_000
    assert done.r == 1.0
    assert done.pnl_btc == pytest.approx(gross - fees, abs=1e-8)
    assert done.fees_btc == pytest.approx(fees, abs=1e-8)


# --- the settings -------------------------------------------------------------------------------


def test_the_settings_reload_within_a_minute_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "settings-volume"
    monkeypatch.setenv("ADL_SETTINGS_DIR", str(folder))
    runtime = RuntimeDefended(tmp_path)
    assert runtime.current(T0) == DEFAULT_SETTINGS  # no file: the defaults
    folder.mkdir()
    settings_path(tmp_path).write_text(json.dumps({"min_tests": 3, "stop_ticks": 8}))
    assert runtime.current(T0 + timedelta(seconds=30)) == DEFAULT_SETTINGS  # not reread yet
    changed = runtime.current(T0 + timedelta(minutes=1))
    assert changed.min_tests == 3 and changed.stop_ticks == 8
    assert changed.touch_pct == DEFAULT_SETTINGS.touch_pct  # the rest keep their defaults
    settings_path(tmp_path).write_text(json.dumps({"min_tests": 0}))  # out of bounds
    assert runtime.current(T0 + timedelta(minutes=2)) == DEFAULT_SETTINGS
    settings_path(tmp_path).write_text(json.dumps({"no_such_threshold": 1}))
    assert runtime.current(T0 + timedelta(minutes=3)) == DEFAULT_SETTINGS
    settings_path(tmp_path).write_text("{not json")
    assert runtime.current(T0 + timedelta(minutes=4)) == DEFAULT_SETTINGS


def test_disabled_journals_nothing(tmp_path: Path) -> None:
    market, flow = support_tested_twice()
    world = World(tmp_path, market, flow)
    world.replay(DefendedSettings(enabled=False))
    assert world.lines() == []


# --- the journal and the monitor ----------------------------------------------------------------


def test_shadow_lines_never_count_in_the_books(tmp_path: Path) -> None:
    """The restart's open trade, the Detail page and the Performance page's trades ignore them."""
    market, flow = support_tested_twice()
    market += after_entry(market[-1], [(44_200.0, 44_040.0, 44_190.0)])
    world = World(tmp_path, market, flow)
    world.replay()
    assert world.lines("shadow exit")
    now = market[-1].end
    assert world.journal.open_trade(now) is None
    reader = JournalReader(tmp_path, "BTC")
    journal_day = reader.day(DAY, now)
    assert journal_day.trades == [] and journal_day.events == []
    assert reader.trades(DAY, DAY) == []


def test_a_restart_takes_the_open_shadow_trade_back(tmp_path: Path) -> None:
    market, flow = support_tested_twice()
    world = World(tmp_path, market, flow)
    first = world.replay()
    assert first.trade is not None
    second = ShadowRunner(Stores(tmp_path, "BTC", INSTRUMENT), world.journal, FixedDefended())
    second.tick(market[-1].end + timedelta(seconds=3))
    assert second.trade == first.trade


def test_the_monitor_serves_the_day_s_shadow_signals_and_trades(tmp_path: Path) -> None:
    market, flow = support_tested_twice()
    market += after_entry(market[-1], [(44_200.0, 44_040.0, 44_190.0)])
    world = World(tmp_path, market, flow)
    world.replay()
    now = market[-1].end
    service = MarketService(
        Market("BTC", candles(20, end=now), started=now), quiet, clock=Clock(now),
        trades=TradeJournal(tmp_path, "BTC"),
    )  # fmt: skip
    client = TestClient(create_app(service))
    response = client.get("/api/shadow", params={"date": DAY.isoformat()})
    assert response.status_code == 200, response.text
    body = schema.ShadowDay.model_validate(response.json())
    [signal] = body.signals
    assert signal.status == "entered" and signal.level == SUPPORT and signal.score > 0
    [trade] = body.trades
    assert trade.status == "closed" and trade.entry == ENTRY and trade.initial_stop == STOP
    assert [e.label for e in trade.exits] == ["partial", "no breakout"]
    assert trade.result_r == 2.0 and trade.result_btc is None  # no B that day: R only
    empty = client.get("/api/shadow", params={"date": "2026-12-17"}).json()
    assert empty["signals"] == [] and empty["trades"] == []


def test_the_shadow_day_carries_the_detector_s_tolerance_and_delta_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#182: the DOM's Shadow lane draws a level's tolerance (`touch_pct`) and the tape's delta
    turn line (`delta_turn_seconds`) from the detector's active settings, as the runner reads
    them; the defaults without a file, and the defaults when the monitor has no journal."""
    folder = tmp_path / "settings-volume"
    monkeypatch.setenv("ADL_SETTINGS_DIR", str(folder))
    now = T0 + timedelta(hours=2)
    service = MarketService(
        Market("BTC", candles(20, end=now), started=now), quiet, clock=Clock(now),
        trades=TradeJournal(tmp_path, "BTC"),
    )  # fmt: skip
    client = TestClient(create_app(service))
    body = client.get("/api/shadow", params={"date": DAY.isoformat()}).json()
    assert body["touch_pct"] == DEFAULT_SETTINGS.touch_pct == 0.03
    assert body["delta_turn_seconds"] == DEFAULT_SETTINGS.delta_turn_seconds == 10
    assert body["absorption_volume_ratio"] == DEFAULT_SETTINGS.absorption_volume_ratio == 1.5
    folder.mkdir()
    settings_path(tmp_path).write_text(
        json.dumps({"touch_pct": 0.05, "delta_turn_seconds": 8, "absorption_volume_ratio": 2.0})
    )
    body = client.get("/api/shadow", params={"date": DAY.isoformat()}).json()
    assert body["touch_pct"] == 0.05 and body["delta_turn_seconds"] == 8
    assert body["absorption_volume_ratio"] == 2.0
    schema.ShadowDay.model_validate(body)
    no_journal = MarketService(
        Market("BTC", candles(20, end=now), started=now), quiet, clock=Clock(now)
    )
    empty = TestClient(create_app(no_journal)).get("/api/shadow", params={"date": DAY.isoformat()})
    assert empty.json()["journal_found"] is False
    assert empty.json()["touch_pct"] == DEFAULT_SETTINGS.touch_pct
    assert empty.json()["delta_turn_seconds"] == DEFAULT_SETTINGS.delta_turn_seconds


def test_the_schema_names_match_the_simulator_s() -> None:
    assert get_args(schema.ShadowExitLabel) == get_args(simulator.ExitLabel)
    assert get_args(schema.ShadowSignName) == get_args(defended.SignName)


def test_the_analyst_reads_the_shadow_trades_by_its_contract(tmp_path: Path) -> None:
    """#180's contract (`analyst/trades.py`): a shadow trade with its setup, side, regime, the
    sum of its exits' R and BTC, its last exit word and its excursions; never a live trade."""
    market, flow = support_tested_twice()
    market += after_entry(market[-1], [(44_200.0, 44_040.0, 44_190.0)])  # +2R, no breakout
    world = World(tmp_path, market, flow)
    BooksStore(tmp_path).write(book(DAY))  # B: the result in BTC too
    world.replay()
    exits = world.lines("shadow exit")
    assert [e["exit"] for e in exits] == ["partial", "no breakout"]
    assert all(isinstance(e["pnl_btc"], float) for e in exits)
    [trade] = read_trades(tmp_path, "BTC", DAY, DAY)
    assert (trade.source, trade.setup, trade.side) == ("shadow", "defended level", "buy")
    assert trade.trade_id == exits[-1]["trade"] and trade.exit == "no breakout"
    assert trade.r == pytest.approx(2.0)
    assert trade.pnl_btc == pytest.approx(exits[-1]["result_btc"], abs=1e-8)
    assert trade.pnl_btc > 0
    risk = ENTRY - STOP
    assert trade.mfe_r == pytest.approx((44_200.0 - ENTRY) / risk, abs=1e-4)
    assert trade.mae_r == pytest.approx((ENTRY - 44_040.0) / risk, abs=1e-4)


def test_the_exit_words_tell_the_analyst_stops_and_the_runner_apart() -> None:
    assert exit_word("stop", False) == "stop"
    assert exit_word("break-even", False) == "break-even stop"
    assert exit_word("trail", True) == "runner trail stop"
    assert exit_word("target", True) == "runner target"
    assert exit_word("time stop", False) == "time stop"


def test_the_studys_minimum_stop_widens_a_stop_closer_than_it() -> None:
    """The defended-levels study (2026-12-20): a stop near 8 bp loses to ~10 bp of fees, so the
    owner set a minimum stop; the stop is widened to it, never narrowed."""
    rejection = Candle(T0, THIRTY_S, 99_960.0, 99_999.5, 99_950.0, 99_990.0, 10.0, 6.0, 4)
    signal = defended.Signal(
        time=T0, kind="support", level=defended.Level(99_950.0, ("round",)), tests=(),
        extreme=99_950.0, rejection=rejection, signs=(), score=80.0, reason="",
        inside_wall_range=False, against_gamma=False, regime=None,
    )  # fmt: skip
    wide = DEFAULT_SETTINGS.model_copy(update={"min_stop_bp": 25.0})
    got = simulator.pending(signal, [], wide)
    assert got.trigger - got.stop == pytest.approx(got.trigger * 25 / 10_000)
    narrow = DEFAULT_SETTINGS.model_copy(update={"min_stop_bp": 1.0})
    assert simulator.pending(signal, [], narrow).stop == signal.extreme - 6 * 0.5


def test_fees_in_r_widen_the_risk_and_net_each_exit() -> None:
    """With `fees_in_r` the risk counts the round trip's taker fees and each exit's R is net."""
    p = simulator.Pending(
        id="S-1", side="buy", signal_time=T0, level=99_750.0, trigger=100_000.0,
        stop=99_750.0, extreme=99_753.0, score=80.0, inside_wall_range=False,
        against_gamma=False, target=None,
    )  # fmt: skip
    candle = Candle(T0, THIRTY_S, 99_990.0, 100_010.0, 99_980.0, 100_000.0, 10.0, 5.0, 3)
    s = DEFAULT_SETTINGS.model_copy(update={"fees_in_r": True})
    t = simulator.enter(p, candle, 1_000.0, "1 slice", s)
    assert t.risk == pytest.approx(250.0 + 2 * 0.0005 * 100_000.0)  # 250 + 100
    assert t.net_r_at(100_000.0) == pytest.approx(-0.0005 * 200_000.0 / 350.0)
    gross = simulator.enter(p, candle, 1_000.0, "1 slice", DEFAULT_SETTINGS)
    assert gross.risk == 250.0 and gross.net_r_at(100_250.0) == pytest.approx(1.0)


def test_a_time_stop_of_0_candles_is_off() -> None:
    """The study: the clock time stop hurt; 0 turns it off and the trade waits for its stop."""
    off = DEFAULT_SETTINGS.model_copy(update={"time_stop_candles": 0})
    trade = replace(trade_at(), candles=500)
    flat = Candle(T0, THIRTY_S, 100_000.0, 100_010.0, 99_990.0, 100_000.0, 1.0, 0.5, 1)
    ended, legs, _ = simulator.on_close(trade, flat, [flat] * 10, [], [], off)
    assert legs == [] and not ended.closed
