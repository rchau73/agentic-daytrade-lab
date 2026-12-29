"""The bot on testnet (#109): one test per Gherkin scenario, named after it, then the others the
issue asks for (a foreign position, 00:00 with an open trade, the daily loss limit).

No network: Deribit is `FakeDeribit` (a fake WebSocket that answers JSON-RPC and lets a test
trigger and fill orders), and the stores are written here, close by close, as the recorders
write them. The credentials are made up.
"""

import asyncio
import json
import math
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.sizing import slice_size
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot, trade_number
from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient, StartupRefused
from agentic_daytrade_lab.monitor.books import BooksStore, DayBook, week_start
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.trades import TradeJournal
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, b_in_btc, day_limits
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, SECRET, FakeDeribit


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


@pytest.fixture(autouse=True)
def _the_2026_12_18_dca_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """These bot scenarios were written for the 2026-12-18 DCA order (E2-E5 only beyond the
    previous fill against the trade). PRD v3.40 (2026-12-27) removed it by default; the
    scenarios keep it, and `tests/test_no_dca_order.py` covers the new rule."""
    from agentic_daytrade_lab.trading import entries as _entries

    monkeypatch.setattr(
        _entries,
        "DEFAULT_SETTINGS",
        _entries.DEFAULT_SETTINGS.model_copy(update={"dca_order": True}),
    )


THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
DAY = date(2026, 12, 18)
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
RUN = "1218115950"
PUT = (43_300.0, 43_700.0)
CALLS = [(45_300.0, 45_700.0), (46_300.0, 46_700.0)]
B = 1_000.0  # the day's B (#152): 5 % of 1,000 USD of collateral at a 5 % initial-margin rate
SLICE = 20 * 10.0  # B / 5 = 200 USD of notional: 20 contracts
CAPPED = 70.0  # `open_trade`'s 3rd slice, made smaller by the drawdown cap (#152, in BTC #168)


@pytest.fixture(autouse=True)
def no_real_trading_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV"):
        monkeypatch.delenv(name, raising=False)


def run(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=60))


async def until(condition: Callable[[], bool], within: float = 1.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"not within {within} s")
        await asyncio.sleep(0.005)


def ms(time: datetime) -> int:
    return int(time.timestamp() * 1000)


def candle(start: datetime, open_: float, close: float, low: float | None = None) -> Candle:
    low = min(open_, close) - 5 if low is None else low
    return Candle(start, THIRTY_S, open_, max(open_, close) + 5, low, close, 1_000.0, 1_000.0, 10)


def history(until: datetime) -> list[Candle]:
    """30 s candles from 00:00: around 44,000 until 10:00, then down to 43,600 at `until`."""
    start = until.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    price = 44_000.0
    t = start
    fall_from = until - timedelta(hours=2)
    while t < until:
        if t < fall_from:
            close = 44_000.0 + 30 * math.sin((t - start) / timedelta(minutes=25) * 2 * math.pi)
        else:
            done = (t + THIRTY_S - fall_from) / (until - fall_from)
            close = 44_000.0 - 400 * done + 10 * math.sin(done * 40)
        out.append(candle(t, price, round(close * 2) / 2))
        price = out[-1].close
        t += THIRTY_S
    return out


def flow_rows(end: datetime, buy: float = 3.0, sell: float = 1.0) -> list[FlowRow]:
    """The 120 one-second rows up to `end`: buyers aggressive, bids added, none pulled."""
    rows = []
    for i in range(120, 0, -1):
        t = end - timedelta(seconds=i)
        rows.append(
            FlowRow(
                t,
                buy,
                sell,
                buy - sell,
                0.0,
                2,
                0.0,
                0.0,
                0.0,
                None,
                0,
                0.0,
                True,
                43_500.0,
                43_500.5,
                (),
                (),
                (),
                (),
                5.0,
                0.0,
                5.0,
                0.0,
                0.0,
                0.0,
            )
        )
    return rows


def wall_row(at: datetime) -> WallRow:
    calls = [RankedWall(i + 1, (lo + hi) / 2, lo, hi) for i, (lo, hi) in enumerate(CALLS)]
    return WallRow(
        time=at,
        asset="BTC",
        spot=43_600.0,
        expiry=datetime(2026, 12, 19, 8, tzinfo=UTC),
        call_wall=45_500.0,
        put_wall=43_500.0,
        call_low=CALLS[0][0],
        call_high=CALLS[0][1],
        put_low=PUT[0],
        put_high=PUT[1],
        flip=43_000.0,
        regime=POSITIVE,
        score=None,
        call_walls=calls,
        put_walls=[RankedWall(1, 43_500.0, *PUT)],
    )


def book(day: date, balance: float = 1_000.0, b: float = B) -> DayBook:
    """The day's book as the recorder writes it (#152, #168): B and the limits in % of B, in USD
    and fixed in BTC at the fake's index, 44,000."""
    limits = day_limits(b, ConstitutionConfig(), places=2)
    b_btc = b_in_btc(b, 44_000.0)
    limits_btc = day_limits(b_btc, ConstitutionConfig())
    return DayBook(
        asset="BTC",
        day=day,
        recorded_at=datetime.combine(day, datetime.min.time(), UTC),
        currency="BTC",
        balance_coin=balance / 44_000.0,
        day_start_balance=balance,
        dvol=45.0,
        week_start=week_start(day),
        config_version="2026-12-19",
        margin_band_pct=0.05,
        im_rate=0.05 * balance / b,
        im_rate_source="get_margins",
        b_usd=b,
        daily_target_usd=limits.daily_target,
        daily_drawdown_usd=limits.daily_drawdown,
        weekly_goal_usd=limits.weekly_goal,
        weekly_drawdown_usd=limits.weekly_drawdown,
        index_usd=44_000.0,
        day_start_equity_btc=balance / 44_000.0,
        b_btc=b_btc,
        daily_target_btc=limits_btc.daily_target,
        daily_drawdown_btc=limits_btc.daily_drawdown,
        weekly_goal_btc=limits_btc.weekly_goal,
        weekly_drawdown_btc=limits_btc.weekly_drawdown,
    )


@dataclass
class World:
    """The recorders' stores, the fake exchange and the bot, moved close by close."""

    root: Path
    fake: FakeDeribit = field(default_factory=FakeDeribit)
    candles: list[Candle] = field(default_factory=list)
    bot: Bot | None = None
    client: DeribitOrderClient | None = None
    exit_settings: exits.ExitSettings | None = None  # None: the bot's defaults

    @classmethod
    def at_noon(cls, root: Path, end: datetime = NOON) -> "World":
        world = cls(root)
        world.candles = history(end)
        world.write(end)
        for day in {end.date(), (end - timedelta(days=1)).date()}:
            BooksStore(root).write(book(day))
        return world

    def write(self, now: datetime) -> None:
        """What the recorders write by `now`: candles, the minute's walls, the last flow."""
        store = CandleStore(self.root)
        days = sorted({c.start.date() for c in self.candles})
        for day in days:
            of_day = [c for c in self.candles if c.start.date() == day]
            store.write(INSTRUMENT, of_day)
            store.write(INSTRUMENT, aggregate(of_day, FIVE_MIN))
        WallStore(self.root).append(wall_row(now.replace(second=0, microsecond=0)))
        flow = FlowStore(self.root)
        flow.write_recent(INSTRUMENT, flow_rows(now))
        flow.write_latest(INSTRUMENT, now, now)

    def new_client(self, run: str = RUN) -> DeribitOrderClient:
        return DeribitOrderClient(
            SecretStr(CLIENT_ID),
            SecretStr(SECRET),
            "testnet",
            INSTRUMENT,
            connect=self.fake.connect,
            run=run,
            request_timeout=1.0,
            now_ms=lambda: self.fake.now_ms,  # the exchange's clock: a gap replays from it
        )

    async def start(self, now: datetime, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        self.bot = Bot(
            self.client,
            Stores(self.root, "BTC", INSTRUMENT),
            BotJournal(self.root, "BTC"),
            Control(self.root, "BTC"),
            exit_settings=self.exit_settings,
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot

    async def close(self, close: float, low: float | None = None) -> datetime:
        """The next 30 s candle closes at `close`; the recorders write it; the bot ticks.

        On the way, the price touches its close: any resting exit it reaches fills (#130)."""
        last = self.candles[-1]
        await self.touch(close)
        self.candles.append(candle(last.end, last.close, close, low))
        end = self.candles[-1].end
        self.write(end)
        return await self.tick(end + timedelta(milliseconds=200))

    async def touch(self, price: float, amount: float | None = None) -> list[dict[str, Any]]:
        """A trade prints at `price`; the resting exits it reaches fill and the client sees it."""
        fills = self.fake.touch(price, amount)
        ids = {f["trade_id"] for f in fills}
        await until(
            lambda: self.client is not None and ids <= {f.trade_id for f in self.client.state.fills}
        )
        return fills

    async def tick(self, now: datetime) -> datetime:
        assert self.bot is not None
        self.fake.now_ms = ms(now)
        await self.bot.tick(now)
        return now

    async def fill_entry(self, number: int, price: float, amount: float = SLICE) -> None:
        """The slice's stop-limit triggers and fills; the client protects it within 1 s."""
        assert self.client is not None and self.bot is not None
        trade = self.bot.trade
        assert trade is not None
        label = self.bot.entry_orders.labels[(trade.trade, number)]
        [order_id] = [o for o, v in self.fake.open.items() if v["label"] == label]
        new = self.fake.trigger(order_id)
        self.fake.fill(new["order_id"], amount, price)
        entry = self.client.state.entries[label]
        await until(lambda: entry.stop is not None and entry.stop.resting)

    async def fire_stops(self, price: float) -> None:
        """The market falls through the resting stops: each fills at `price`."""
        assert self.client is not None
        for order in list(self.fake.stops()):
            self.fake.fill(order["order_id"], order["amount"], price)
        await until(lambda: self.fake.position == 0 and self.client is not None
                    and abs(self.client.state.position) < 1e-9)  # fmt: skip

    def lines(self, day: date = DAY) -> list[dict[str, Any]]:
        path = BotJournal(self.root, "BTC").path(day)
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def events(self, name: str, day: date = DAY) -> list[dict[str, Any]]:
        return [x for x in self.lines(day) if x.get("event") == name]

    def entry_calls(self) -> list[dict[str, Any]]:
        """The entry orders sent: buys and sells that are not reduce-only."""
        return [
            p
            for p in self.fake.called("private/buy") + self.fake.called("private/sell")
            if not p.get("reduce_only")
        ]


def entry_edits(world: World) -> list[dict[str, Any]]:
    """The entries' moves (a trigger and a limit price): not the stops' or the resting exits'."""
    edits = world.fake.called("private/edit")
    return [p for p in edits if "trigger_price" in p and "price" in p]


async def open_trade(world: World) -> Bot:
    """Up to a trade of 2 slices, both filled and protected, and a 3rd working (#129)."""
    bot = await world.start(NOON - timedelta(seconds=10))
    # 12:00: a close inside the put range, buyers in the flow: a buy stop at that close, 43,607.5
    await world.tick(NOON + timedelta(milliseconds=200))
    await world.close(43_550.0, low=43_540.0)  # not filled: the stop moves to 43,550
    await world.fill_entry(1, 43_551.0)
    await world.close(43_500.0, low=43_490.0)  # slice 1 counted; slice 2's stop at 43,500
    await world.fill_entry(2, 43_501.0)
    await world.close(43_490.0)  # slice 2 counted; slice 3's stop at 43,490 (below 43,501), working
    return bot


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_a_full_trade_on_testnet(tmp_path: Path) -> None:
    """Given a look-to-buy at the put range, then entries, the protective stop, exits and
    break-even moves happen on (fake) testnet, and each appears on the monitor."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and trade.trade == trade_number(NOON)
        # slices of B / 5: 20 contracts each, a stop-limit at the last close; the 3rd is capped
        # by the drawdown left (#152, in BTC #168): -0.5 % of B_btc (1,000 / 44,000) is
        # 0.00011364 BTC of room, slices 1 and 2 at the stop 43,100 lose about 0.0000956 BTC
        # (fees and a tick included), so 70 USD fit at 43,490, not 200
        entries = world.entry_calls()
        assert [(p["type"], p["amount"], p["trigger_price"]) for p in entries] == [
            ("stop_limit", SLICE, 43_607.5),
            ("stop_limit", SLICE, 43_500.0),
            ("stop_limit", CAPPED, 43_490.0),
        ]
        [capped] = [x for x in world.events("slice") if x["capped"]]
        reason = "capped by the drawdown left: room 0.00011364 BTC, needs 0.00014186 BTC"
        assert reason in capped["reason"]
        assert [p["label"] for p in entries] == [f"adl-{RUN}-{trade.trade}-{n}" for n in (1, 2, 3)]
        [edit] = entry_edits(world)  # slice 1 moved to the next close
        assert (edit["trigger_price"], edit["price"]) == (
            43_550.0,
            43_560.0,
        )  # 10-point slip (v3.41)
        # C7: each fill has its reduce-only stop at the trade's one stop (#149): the history has
        # no 5-minute swing low below the close, so the edge, the bottom - half-width 200
        [opened] = world.events("trade")
        assert opened["stop"] == 43_100.0
        assert opened["stop_reason"] == (
            "stop 43,100 = the edge (no 5-minute swing low known below the close 43,607.5)"
        )
        assert sorted((s["amount"], s["trigger_price"]) for s in world.fake.stops()) == [
            (SLICE, 43_100.0),
            (SLICE, 43_100.0),
        ]
        # the market rallies: slice 3's stop stays at 43,490, the closes are not below the last
        # fill (the DCA rule, #149); on the way to 43,720 the price touches exit 1 resting at
        # the nearest level (#130), the build ends, slice 3 cancelled; the price goes on through
        # the other resting exits
        for price in (43_650.0, 43_720.0, 43_800.0, 43_900.0, 44_000.0, 44_100.0, 44_150.0):
            await world.close(price)
        moves = [p["trigger_price"] for p in entry_edits(world)[1:4]]
        # on the way to 43,720 the price touched exit 1 (#130): the build ends there
        assert moves == []
        assert "exit step 1" in str(trade.build.ended)
        assert not [o for o in world.fake.open.values() if o["label"].endswith("-3")]
        assert trade.build.ended is not None
        sells = [p for p in world.fake.called("private/sell") if p.get("reduce_only")]
        exits = [p for p in sells if p["type"] != "stop_market"]
        # exits on touch (#130): reduce-only limits resting at the levels, labelled -x<step>
        assert exits and all(p["type"] == "limit" and not p["post_only"] for p in exits)
        # one exit per slice (#210): 2 slices, 2 exits, the last at X5 (the call range's top)
        assert {p["label"] for p in exits} == {f"adl-{RUN}-{trade.trade}-x{n}" for n in (1, 2)}
        assert {p["amount"] for p in exits} == {SLICE}
        assert [(o["price"], o["amount"]) for o in x_orders(world)] == [(CALLS[0][1], SLICE)]
        assert trade.meta.steps_taken == 1
        # after exit 1 the open slice's stop pays its fees: slice 1's fill + 0.10 % + 0.05 %
        be = math.ceil(43_551.0 * 1.0005 / 0.999 * 2) / 2
        assert {s["trigger_price"] for s in world.fake.stops()} == {be}
        assert sum(s["amount"] for s in world.fake.stops()) == world.fake.position == SLICE
        # the market comes back: the break-even stops close the rest; the trade is flat
        await world.fire_stops(be)
        await world.close(43_700.0)
        assert bot.trade is None
        assert [x["trade"] for x in world.events("trade closed")] == [trade.trade]

        # the monitor reads the same journal: every event, in order, and the card emptied
        page = TradeJournal(tmp_path, "BTC").snapshot(NOON + timedelta(minutes=10))
        events = [m.data for m in page if m.type == "trade_event"]
        labels = [(e.kind, e.label) for e in events]
        assert labels[0] == ("signal", "Look to buy")
        assert ("entry", "E1") in labels and ("entry", "E2") in labels
        assert any(kind == "exit" and label.startswith("X") for kind, label in labels)
        assert ("exit", "Stop") in labels
        stops = [e for e in events if e.kind == "stop"]
        assert [s.price for s in stops[0].stops] == [43_100.0]
        assert any(s.price == be for e in stops for s in e.stops)
        assert stops[-1].stops == []
        assert page[-1].type == "open_trade" and page[-1].data is None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_restart_mid_trade(tmp_path: Path) -> None:
    """Given an open trade with resting stops, when the bot restarts, then it resumes the trade
    from its journal and the exchange state, and places nothing twice."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        before = await open_trade(world)
        trade = before.trade
        assert trade is not None
        await world.close(43_480.0, low=43_470.0)  # slice 3 moves to 43,480: working at the crash
        resting = world.entry_calls()[-1]["label"]
        stops_before = sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops())
        assert world.client is not None
        await world.client.close()  # the process dies; the orders stay on the exchange
        sent = len(world.fake.requests)

        now = world.candles[-1].end + timedelta(seconds=10)
        assert BotJournal(tmp_path, "BTC").open_trade(now) is not None
        after = await world.start(now, run=RUN)  # the run that opened the trade
        new = [r for r in world.fake.requests[sent:]]
        placed = [r for r in new if r.method in ("private/buy", "private/sell", "private/edit")]
        assert placed == [], "nothing placed again: the stops rest, the slices are known"
        assert [r for r in new if r.method == "private/cancel"] == []  # the working stop works
        assert [o["label"] for o in world.fake.open.values() if o["label"] == resting] == [resting]
        assert (
            sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops()) == stops_before
        )
        resumed = after.trade
        assert resumed is not None and resumed.trade == trade.trade
        assert [s.number for s in resumed.build.slices] == [1, 2]
        pending = resumed.build.pending
        assert pending is not None and (pending.number, pending.trigger) == (3, 43_480.0)
        assert after.position() is not None and after.position().size == 2 * SLICE
        assert world.events("bot")[-1]["status"] == "resumed"

        # the trade goes on: the next close moves the working stop; nothing is placed twice
        await world.close(43_460.0, low=43_455.0)
        labels = [p["label"] for p in world.entry_calls()]
        assert len(labels) == len(set(labels)) == 3
        assert world.fake.called("private/edit")[-1]["trigger_price"] == 43_460.0
        await world.fill_entry(3, 43_461.0, CAPPED)
        await world.close(43_450.0)  # slice 3 counted; slice 4 at this close, below 43,461
        last = world.entry_calls()[-1]
        assert last["label"] == f"adl-{RUN}-{trade.trade}-4"
        assert last["amount"] == 10.0  # one contract is all the drawdown left still holds
        await world.client.close()

    run(scenario)


def test_a_trade_keeps_its_range_when_the_ranks_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#164: a trade decided at Put 1 (43,300-43,700) keeps that range when a new walls row ranks
    another strike first (42,000) and the old wall second: the build, its zone and the journal
    stay on the range it was decided on."""

    def reranked(at: datetime) -> WallRow:
        row = original(at)
        puts = [RankedWall(1, 42_000.0, 41_800.0, 42_200.0), RankedWall(2, 43_500.0, *PUT)]
        return replace(row, put_wall=42_000.0, put_low=41_800.0, put_high=42_200.0, put_walls=puts)

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and (trade.build.range_low, trade.build.range_high) == PUT
        monkeypatch.setattr(sys.modules[__name__], "wall_row", reranked)
        await world.close(43_480.0, low=43_470.0)  # the recorder now writes the new ranks
        assert WallStore(tmp_path).read("BTC", DAY)[-1].put_wall == 42_000.0
        kept = bot.trade
        assert kept is not None and kept.trade == trade.trade
        assert (kept.build.range_low, kept.build.range_high) == PUT
        assert kept.build.zone == trade.build.zone
        assert world.events("trade")[-1]["range"] == list(PUT)
        pending = kept.build.pending
        assert pending is not None and pending.trigger == 43_480.0  # still moved in its zone
        assert world.client is not None
        await world.client.close()

    original = wall_row
    run(scenario)


def test_the_trade_s_stop_is_the_previous_5_5_swing_low(tmp_path: Path) -> None:
    """#149 through the bot: a dip to 43,450 in the 11:20 five-minute candle, with 5 higher ones
    on each side, is the last confirmed 5/5 swing low at the noon decision: the trade's stop,
    journaled with its reason, on E1's stop-limit and on a restart."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        dip = NOON - timedelta(minutes=40)
        world.candles = [
            replace(c, low=43_450.0) if c.start == dip + timedelta(minutes=2) else c
            for c in world.candles
        ]
        world.write(NOON)
        bot = await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON + timedelta(milliseconds=200))
        [opened] = world.events("trade")
        assert opened["stop"] == 43_450.0
        assert opened["stop_reason"] == "stop 43,450 = swing low 11:20 UTC"
        [e1] = world.entry_calls()
        assert bot.trade is not None and bot.trade.build.fixed_stop == 43_450.0
        assert (e1["trigger_price"], e1["label"]) == (43_607.5, f"adl-{RUN}-{bot.trade.trade}-1")
        await world.fill_entry(1, 43_608.0)
        [stop] = world.fake.stops()
        assert stop["trigger_price"] == 43_450.0

        assert world.client is not None
        await world.client.close()
        after = await world.start(NOON + timedelta(seconds=40), run=RUN)
        assert after.trade is not None and after.trade.build.fixed_stop == 43_450.0
        await world.client.close()

    run(scenario)


def test_the_kill_switch(tmp_path: Path) -> None:
    """When the owner runs stop-bot, then no new entry is placed, and the open position keeps
    its stops."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        await world.close(43_480.0, low=43_470.0)  # slice 3 working
        resting = world.entry_calls()[-1]["label"]
        stops = sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops())

        Control(tmp_path, "BTC").stop()  # what `deploy.sh stop-bot` writes
        await world.tick(world.candles[-1].end + timedelta(seconds=1))
        assert world.client is not None
        assert world.client.state.entries[resting].cancel_requested
        assert not [o for o in world.fake.open.values() if o["label"] == resting]
        assert bot.trade is not None and "stopped by the owner" in str(bot.trade.build.ended)
        entries = len(world.entry_calls())
        for price in (43_450.0, 43_400.0, 43_350.0):  # lower closes, flow confirmed
            await world.close(price, low=price - 10)
        assert len(world.entry_calls()) == entries, "no new entry"
        assert sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops()) == stops
        assert world.fake.position == 2 * SLICE
        assert [x["status"] for x in world.events("bot")][-1] == "paused"

        # a look-to decision while stopped opens no trade; start-bot allows entries again
        Control(tmp_path, "BTC").start()
        await world.tick(world.candles[-1].end + timedelta(seconds=2))
        assert world.events("bot")[-1]["status"] == "started"
        await world.client.close()

    run(scenario)


# --- the others the issue asks for --------------------------------------------------------------


def test_a_foreign_position_with_no_average_price_refuses_to_trade(tmp_path: Path) -> None:
    """Given a position the journal does not name and no average price from the exchange, the
    bot refuses to start and sends nothing. Since #393 (decision 2026-12-28) such a position is
    the bot's (`tests/test_exchange_is_the_truth.py`), but it is managed from the exchange's
    average price, which is never guessed: without it the start is still refused."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.position = 500.0
        with pytest.raises(StartupRefused, match="gave no average price"):
            await world.start(NOON - timedelta(seconds=10))
        assert world.fake.order_calls() == []
        assert world.events("bot")[-1]["status"] == "refused"

    run(scenario)


def test_a_foreign_order_beside_the_journaled_trade_is_cancelled(tmp_path: Path) -> None:
    """Since #393 (decision 2026-12-28: orders the journal does not name are adopted when they
    fit the position, cancelled otherwise): a foreign limit beside the journaled trade, which
    has its own stops and exits, is cancelled; the trade resumes, nothing is placed."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        assert world.client is not None
        await world.client.close()
        world.fake.open["999"] = {
            "order_id": "999",
            "instrument_name": INSTRUMENT,
            "direction": "sell",
            "amount": 100.0,
            "filled_amount": 0.0,
            "order_type": "limit",
            "order_state": "open",
            "price": 50_000.0,
            "label": "manual",
        }
        sent = len(world.fake.requests)
        after = await world.start(world.candles[-1].end + timedelta(seconds=5))
        later = world.fake.requests[sent:]
        assert not [r for r in later if r.method in ("private/buy", "private/sell")]
        assert [r.params for r in later if r.method == "private/cancel"] == [{"order_id": "999"}]
        assert "999" not in world.fake.open
        assert after.trade is not None and after.client.halted is None
        [start] = [x for x in world.events("bot") if x["status"] == "resumed"]
        assert "cancel manual" in start["reconciled"]["sent"]
        await world.client.close()

    run(scenario)


def test_an_open_trade_carries_over_00_00(tmp_path: Path) -> None:
    """C8: 00:00 UTC closes the books, not the trade: it keeps its stops, its lines go to the
    new day's journal, and a restart after 00:00 still finds it."""

    async def scenario() -> None:
        late = datetime(2026, 12, 18, 23, 55, tzinfo=UTC)
        world = World.at_noon(tmp_path, end=late)
        BooksStore(tmp_path).write(book(date(2026, 12, 19), balance=1_000.0))
        bot = await world.start(late - timedelta(seconds=10))
        await world.tick(late + timedelta(milliseconds=200))  # 23:55: look to buy
        await world.close(43_550.0, low=43_540.0)
        await world.fill_entry(1, 43_551.0)
        for _ in range(8):  # to 23:59:30, quiet
            await world.close(43_555.0)
        stops = sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops())
        await world.close(43_552.0)  # the candle that ends at 00:00
        await world.close(43_553.0)  # 00:00:30
        assert bot.trade is not None
        assert not [p for p in world.fake.called("private/sell") if p["type"] == "market"]
        assert sorted((s["order_id"], s["trigger_price"]) for s in world.fake.stops()) == stops
        new_day = date(2026, 12, 19)
        assert world.lines(new_day), "the new day's lines go to the new day's file"
        assert all(x["time"].startswith("2026-12-19") for x in world.lines(new_day))
        now = datetime(2026, 12, 19, 0, 1, tzinfo=UTC)
        journaled = BotJournal(tmp_path, "BTC").open_trade(now)
        assert journaled is not None and journaled.trade == bot.trade.trade
        page = TradeJournal(tmp_path, "BTC").snapshot(now)
        assert any(m.type == "trade_event" and m.data.label == "E1" for m in page)
        assert page[-1].type == "open_trade" and page[-1].data is not None
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_daily_drawdown_stops_entries(tmp_path: Path) -> None:
    """C3: at -0.5 % of B the bot goes flat, and no entry is placed for the rest of the day."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        world.fake.balance_usd = 1_000.0 - 6.0  # the day is down 6 USD: past -0.5 % of B (-5)
        world.fake.market_price = 43_400.0
        await world.tick(world.candles[-1].end + timedelta(seconds=11))
        assert world.fake.position == 0
        assert world.fake.called("private/cancel_all_by_instrument")
        assert [x["reason"] for x in world.events("close all")] == ["C3: daily drawdown"]
        await world.close(43_480.0)
        assert bot.trade is None
        entries = len(world.entry_calls())
        # the next look-to decision (12:05) and lower closes after it: no entry is sent
        for price in (43_450.0, 43_420.0, 43_400.0, 43_380.0, 43_360.0, 43_340.0, 43_320.0):
            await world.close(price, low=price - 10)
        assert len(world.entry_calls()) == entries
        [opened] = world.events("trade")[1:]
        ended = [x for x in world.events("build ended") if x["trade"] == opened["trade"]]
        assert [x["reason"] for x in ended] == ["close-all: C3: daily drawdown"]
        assert len(world.events("close all")) == 1, "flat once; nothing left to close after"
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_the_bot_sizes_from_a_late_book(tmp_path: Path) -> None:
    """#123 (C8): a book taken late (a books restart at 11:39 UTC) gives B like an on-time one:
    the bot sizes its slices from it and trades."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        taken = datetime(2026, 12, 18, 11, 39, tzinfo=UTC)
        late = replace(book(NOON.date()), recorded_at=taken, late=True, taken_at=taken)
        BooksStore(tmp_path).write(late)
        bot = await open_trade(world)
        assert bot.trade is not None
        assert {p["amount"] for p in world.entry_calls()} == {SLICE, CAPPED}  # B = 1,000: B / 5
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_slice_is_b_over_5_of_notional_in_contracts() -> None:
    """#152: no leverage: B is already the full trade's notional."""
    config = ConstitutionConfig()
    assert slice_size(1_000.0, config).amount == 200.0
    assert slice_size(1_015.0, config).amount == 200.0  # rounded down to the contract
    assert slice_size(74_366.0, config).amount == 14_870.0
    assert slice_size(40.0, config).amount == 0  # 8 USD: no contract; nothing is placed
    assert slice_size(None, config).amount == 0


def test_a_restart_keeps_the_rule_and_reads_old_journal_lines(tmp_path: Path) -> None:
    """The trade line journals which rule fired (#122); lines written before #129 (the trade's
    `previous_close`, a slice with its per-candle flow figures, a cancelled slice) still read,
    and a `moved` line moves the working stop a restart takes over."""
    journal = BotJournal(tmp_path, "BTC")
    now = datetime(2026, 12, 18, 14, 51, tzinfo=UTC)
    common = {"run": "r", "direction": "sell", "range": [45_272.5, 45_727.5]}
    journal.write(now, "trade", trade=1, decided_at=now, previous_close=45_136.5,
                  reason="rejected at the call range, positive gamma", rule="rejection",
                  **common)  # fmt: skip
    journal.write(now, "slice", trade=1, direction="sell", slice=1, trigger=45_100.0,
                  limit=45_098.0, stop=45_727.5, amount=200.0, margin=40.0,
                  flow_confirmed=True, flow_seconds=30, our_volume=9.0, their_volume=3.0,
                  our_added=5.0, our_pulled=0.0, reason="30 s close 45100 higher")  # fmt: skip
    journal.write(now, "cancelled", trade=1, direction="sell", slice=1,
                  reason="not filled within its candle: cancelled")  # fmt: skip
    journaled = journal.open_trade(now)
    assert journaled is not None and journaled.rejection
    assert journaled.last_close == 45_136.5  # read from the old `previous_close`
    assert journaled.slices[1].trigger == 45_100.0
    journal.write(now, "moved", trade=1, direction="sell", slice=1, trigger=45_080.0,
                  limit=45_078.0, stop=45_730.0, reason="30 s close 45080")  # fmt: skip
    journaled = journal.open_trade(now)
    assert journaled is not None
    assert (journaled.slices[1].trigger, journaled.slices[1].limit) == (45_080.0, 45_078.0)
    assert journaled.stops["adl-r-1-1"] == 45_730.0
    journal.write(now, "trade closed", trade=1)
    journal.write(now + timedelta(minutes=5), "trade", trade=2, decided_at=now,
                  last_close=45_300.0, reason="close inside the call range, positive gamma",
                  rule="close inside", **common)  # fmt: skip
    inside = journal.open_trade(now + timedelta(minutes=5))
    assert inside is not None and inside.trade == 2 and not inside.rejection
    assert inside.last_close == 45_300.0


def test_the_gate_is_read_every_flow_second(tmp_path: Path) -> None:
    """Between two 30 s closes the flow turns to sellers (a buy's no-go): the working stop is
    cancelled at that flow second; buyers again place it back at the last close."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON + timedelta(milliseconds=200))
        assert bot.trade is not None and bot.trade.build.pending is not None
        [first] = world.entry_calls()
        flow = FlowStore(tmp_path)
        later = NOON + timedelta(seconds=7)
        flow.write_recent(INSTRUMENT, flow_rows(later, buy=1.0, sell=3.0))
        flow.write_latest(INSTRUMENT, later, later)
        await world.tick(later + timedelta(milliseconds=200))
        assert bot.trade.build.pending is None and bot.trade.build.gate is False
        assert not [o for o in world.fake.open.values() if o["label"] == first["label"]]
        cancelled = [x for x in world.events("cancelled") if x["slice"] == 1]
        assert len(cancelled) == 1 and "flow gate no-go" in cancelled[0]["reason"]
        again = later + timedelta(seconds=1)
        flow.write_recent(INSTRUMENT, flow_rows(again))
        flow.write_latest(INSTRUMENT, again, again)
        await world.tick(again + timedelta(milliseconds=200))
        calls = world.entry_calls()
        assert len(calls) == 2 and calls[-1]["trigger_price"] == first["trigger_price"]
        await world.client.close()  # type: ignore[union-attr]


def test_the_marks_carry_their_evidence_for_the_detail_page(tmp_path: Path) -> None:
    """#154: the signal and each fill's mark carry the 5-minute levels, the 5/5 swings, the
    flow gate, B, the slice and the drawdown left; the trade line its zone and edge. The
    Detail page reads them back from the same journal."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        [opened] = world.events("trade")
        assert opened["edge"] == 43_100.0 and opened["zone"] == [PUT[0], PUT[1] + 200.0]
        marks = {m["label"]: m for m in world.events("mark") if m["kind"] != "stop"}
        signal, e1 = marks["Look to buy"]["evidence"], marks["E1"]["evidence"]
        for evidence in (signal, e1):
            assert evidence["candle_time"] == NOON.isoformat()
            assert {"ema9", "sma20", "vwap", "rsi14", "swing_low", "swing_high"} <= set(evidence)
            assert evidence["ema9"] is not None and evidence["rsi14"] is not None
            assert evidence["gate"] is True and evidence["net_volume"] > 0
            assert evidence["gate_reason"].startswith("go: decayed buy")
            assert evidence["b"] == B and evidence["slice_usd"] == SLICE
            # 0.5 % of B_btc, flat so far (#168), and its USD reference at the index
            assert evidence["drawdown_left_btc"] == 0.00011364
            assert evidence["drawdown_left"] == pytest.approx(5.0)
        day = JournalReader(tmp_path, "BTC").day(DAY, NOON + timedelta(minutes=2))
        [trade] = day.trades
        assert [e.label for e in trade.events if e.kind == "entry"] == ["E1", "E2"]
        [row] = [e for e in trade.events if e.label == "E1"]
        assert row.evidence is not None and row.evidence.stop == 43_100.0
        assert row.evidence.stop_basis == "edge" and row.evidence.b == B
        assert row.amount_usd == SLICE and row.amount_btc == round(SLICE / 43_551.0, 6)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_each_decision_and_mark_records_the_volume_profile(tmp_path: Path) -> None:
    """#247: each 5-minute decision is followed by a `volume profile` line (the anchor, the POC,
    the value area, the node and the close's position against it), and every mark's evidence
    carries the same `vp_...` fields; the Detail page reads them back. Recorded only."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        [profile] = world.events("volume profile")
        assert profile["decision_time"] == NOON.isoformat()
        assert profile["vp_anchor_kind"] in ("swing high", "swing low", "day open")
        assert profile["vp_position"] in ("inside", "above", "below")
        assert profile["vp_node_low"] <= profile["vp_poc"] <= profile["vp_node_high"]
        assert profile["vp_va_low"] <= profile["vp_poc"] <= profile["vp_va_high"]
        marks = {m["label"]: m for m in world.events("mark") if m["kind"] != "stop"}
        for label in ("Look to buy", "E1"):
            evidence = marks[label]["evidence"]
            assert evidence["vp_poc"] == profile["vp_poc"]
            assert evidence["vp_position"] == profile["vp_position"]
        day = JournalReader(tmp_path, "BTC").day(DAY, NOON + timedelta(minutes=2))
        [trade] = day.trades
        [row] = [e for e in trade.events if e.label == "E1"]
        assert row.evidence is not None and row.evidence.vp_poc == profile["vp_poc"]
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- exits on touch (#130) ----------------------------------------------------------------------


def x_orders(world: World) -> list[dict[str, Any]]:
    return sorted(
        (o for o in world.fake.open.values() if o["order_type"] == "limit" and o["reduce_only"]),
        key=lambda o: o["price"],
    )


def test_a_resting_exit_fills_between_closes(tmp_path: Path) -> None:
    """The trade's exits rest as reduce-only limits, one slice each (#210); a print at the
    nearest one fills it inside the candle, and the next tick takes exit 1 (the other stop to
    the break-even that pays its fees) with no close."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and world.client is not None
        resting = x_orders(world)
        assert resting and resting[0]["label"] == f"adl-{RUN}-{trade.trade}-x1"
        assert [o["amount"] for o in resting] == [SLICE, SLICE]  # one whole slice each
        assert resting[-1]["price"] == CALLS[0][1]  # the last at X5
        placed = [x for x in world.events("exit order") if x["action"] == "place"]
        assert {x["label"] for x in placed} == {o["label"] for o in resting}
        level = resting[0]["price"]

        last = bot.last_30s
        [fill] = await world.touch(level)
        await world.tick(world.candles[-1].end + timedelta(seconds=7))  # mid-candle: no close
        assert bot.last_30s == last
        assert trade.meta.steps_taken == 1 and trade.meta.exited == SLICE
        be = math.ceil(43_551.0 * 1.0005 / 0.999 * 2) / 2
        assert sorted(s["trigger_price"] for s in world.fake.stops()) == [be]
        assert sum(s["amount"] for s in world.fake.stops()) == world.fake.position == SLICE
        fills = [x for x in world.events("fill") if x["kind"] == "close"]
        assert [(x["price"], x["amount"]) for x in fills] == [(level, SLICE)]
        # #215: the exchange's fee rides on the fill line
        assert (fills[0]["fee"], fills[0]["fee_currency"], fills[0]["liquidity"]) == (
            fill["fee"],
            "BTC",
            "T",
        )
        exit_ = [x for x in world.events("exit")]
        assert exit_[-1]["step"] == 1 and exit_[-1]["price"] == level
        mark = [x for x in world.events("mark") if x["kind"] == "exit"][-1]
        assert (mark["label"], mark["price"]) == ("X1", fill["price"])
        assert (
            mark["mark_time"] == datetime.fromtimestamp(fill["timestamp"] / 1000, UTC).isoformat()
        )
        # the next plan keeps one order per remaining step, none at the level already taken
        labels = [o["label"] for o in x_orders(world)]
        assert f"adl-{RUN}-{trade.trade}-x1" not in labels and len(labels) == len(set(labels))
        await world.client.close()

    run(scenario)


def test_a_restart_keeps_one_resting_exit_per_level(tmp_path: Path) -> None:
    """Given resting exit orders and a bot restart, then the orders are reconciled by label and
    none is placed twice."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        before = {o["label"]: (o["order_id"], o["price"], o["amount"]) for o in x_orders(world)}
        assert before
        assert world.client is not None
        await world.client.close()
        sent = len(world.fake.requests)

        now = world.candles[-1].end + timedelta(seconds=10)
        after = await world.start(now, run=RUN)
        new = world.fake.requests[sent:]
        assert not [r for r in new if r.method in ("private/buy", "private/sell", "private/edit")]
        assert {o["label"]: (o["order_id"], o["price"], o["amount"]) for o in x_orders(world)} == (
            before
        )
        assert world.client is not None
        assert sorted(world.client.state.resting_exits) == sorted(before)
        # the next close plans the same orders again: still one per label
        await world.close(43_530.0)
        labels = [o["label"] for o in x_orders(world)]
        assert len(labels) == len(set(labels)) and set(labels) <= set(before)
        assert after.trade is not None
        await world.client.close()

    run(scenario)


# --- one exit per slice and the breakout add (#210) ---------------------------------------------


def with_swing_high(candles: list[Candle], top: datetime) -> list[Candle]:
    """A bump of up to 150 USD around `top`: a 5-minute swing high the trade's X4 can be."""
    out = []
    for c in candles:
        minutes = abs((c.start - top) / timedelta(minutes=1))
        if minutes < 10:
            up = 15 * (10 - minutes)
            c = replace(c, open=c.open + up, high=c.high + up, low=c.low + up, close=c.close + up)
        out.append(c)
    return out


def test_one_slice_the_breakout_add_stopped_and_back_to_x4(tmp_path: Path) -> None:
    """Given 1 slice, one exit rests at X4; a 30 s close above the put range adds a second
    slice, a buy-stop at that close with its stop at the candle's low; filled, the exits are
    [the first fee-paying level, X5]; stopped, the trade is back to 1 slice and X4, and the
    stops cover exactly what is open."""

    async def scenario() -> None:
        world = World(tmp_path)
        # v3.35 (2026-12-27): the add is off by default; switched on here, as #210 had it
        world.exit_settings = replace(exits.DEFAULT_EXIT_SETTINGS, breakout_add=True)
        world.candles = with_swing_high(history(NOON), NOON - timedelta(hours=1))
        world.write(NOON)
        for day in {NOON.date(), (NOON - timedelta(days=1)).date()}:
            BooksStore(tmp_path).write(book(day))
        bot = await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON + timedelta(milliseconds=200))
        assert bot.market is not None
        [swing, *_] = bot.market.swing_highs
        await world.close(43_550.0, low=43_540.0)
        await world.fill_entry(1, 43_551.0)
        await world.close(43_650.0)  # above the fill: no DCA slice; one slice, one exit at X4
        trade = bot.trade
        assert trade is not None and world.client is not None
        x1 = f"adl-{RUN}-{trade.trade}-x1"
        assert [(o["label"], o["price"], o["amount"]) for o in x_orders(world)] == [
            (x1, swing, SLICE)
        ]

        await world.close(43_760.0)  # above the range top 43,700: the breakout add
        assert trade.build.ended == "breakout add: the build ends"
        add = world.entry_calls()[-1]
        assert add["label"] == f"adl-{RUN}-{trade.trade}-2"
        assert (add["type"], add["amount"], add["trigger_price"]) == ("stop_limit", SLICE, 43_760.0)
        [line] = [x for x in world.events("slice") if x.get("breakout_add")]
        assert line["stop"] == 43_645.0  # the breakout candle's low
        assert trade.meta.added and world.events("exit state")[-1]["added"] is True

        await world.fill_entry(2, 43_761.0)
        position = bot.position()
        assert position is not None and len(position.open_slices) == 2
        plan = exits.resting_exits(position, bot.market, bot.exit_rules)
        assert [(o.step, o.allocations[0][0]) for o in plan] == [
            (1, f"adl-{RUN}-{trade.trade}-1"),  # E1 has the most risk: it pays the fees first
            (2, f"adl-{RUN}-{trade.trade}-2"),
        ]
        assert plan[0].levels[0] in ("X1", "X2", "X3", "X4")  # the ladder, not X5
        assert (plan[1].levels, plan[1].price) == (("X5",), CALLS[0][1])
        assert exits.pays_fees(position, position.slices[0], plan[0].level, bot.exit_rules)

        # the add's stop fires before the next close: back to 1 slice, whose exit is X4 again
        [stop] = [s for s in world.fake.stops() if s["label"].endswith("-2-stop")]
        assert stop["trigger_price"] == 43_645.0
        world.fake.fill(stop["order_id"], stop["amount"], 43_645.0)
        await world.close(43_690.0)
        assert [(o["label"], o["price"], o["amount"]) for o in x_orders(world)] == [
            (x1, swing, SLICE)
        ]
        assert [(s["amount"], s["trigger_price"]) for s in world.fake.stops()] == [
            (SLICE, 43_100.0)
        ]
        assert world.fake.position == SLICE
        await world.close(43_800.0)  # outside the range again: no second add
        assert len(world.entry_calls()) == 2
        await world.client.close()

    run(scenario)


def test_v335_no_breakout_add_the_build_goes_on(tmp_path: Path) -> None:
    """PRD v3.35 (2026-12-27): the same 1-slice trade and the same 30 s close above the put
    range add no slice and do not end the build; the one exit still rests at X4 and the stop
    covers the one slice."""

    async def scenario() -> None:
        world = World(tmp_path)
        world.candles = with_swing_high(history(NOON), NOON - timedelta(hours=1))
        world.write(NOON)
        for day in {NOON.date(), (NOON - timedelta(days=1)).date()}:
            BooksStore(tmp_path).write(book(day))
        bot = await world.start(NOON - timedelta(seconds=10))
        assert not bot.exit_settings.breakout_add
        await world.tick(NOON + timedelta(milliseconds=200))
        assert bot.market is not None
        [swing, *_] = bot.market.swing_highs
        await world.close(43_550.0, low=43_540.0)
        await world.fill_entry(1, 43_551.0)
        await world.close(43_650.0)
        trade = bot.trade
        assert trade is not None and world.client is not None
        calls = len(world.entry_calls())
        x1 = f"adl-{RUN}-{trade.trade}-x1"

        await world.close(43_760.0)  # above the range top 43,700: no add
        assert trade.build.ended is None  # the build goes on
        assert len(world.entry_calls()) == calls
        assert not [x for x in world.events("slice") if x.get("breakout_add")]
        assert not trade.meta.added and trade.add_label is None
        assert [(o["label"], o["price"], o["amount"]) for o in x_orders(world)] == [
            (x1, swing, SLICE)
        ]
        assert [s["amount"] for s in world.fake.stops()] == [SLICE]
        await world.client.close()

    run(scenario)
