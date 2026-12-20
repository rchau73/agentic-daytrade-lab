"""The shadow's marks every second (#197): `shadow/live.py`, `monitor/shadow_live.py` and the
`shadow` message on `WS /ws/flow`.

No network and no orders: the flow recorder's seconds are written to a store in a temporary
folder (`recent.parquet`, as the recorder writes it every second), the candles to the candle
store, and the clock is passed in (the WebSocket tests use the real one).
"""

import asyncio
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.monitor.app import FlowService, MarketService, Settings, create_app
from agentic_daytrade_lab.monitor.flow import Flow
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import ShadowLiveData, ShadowLiveMessage
from agentic_daytrade_lab.monitor.shadow_live import ShadowLive
from agentic_daytrade_lab.shadow import defended, simulator
from agentic_daytrade_lab.shadow.live import LiveShadow, Mark
from agentic_daytrade_lab.shadow.settings import DEFAULT_SETTINGS, DefendedSettings, FixedDefended
from tests.fake_deribit import INSTRUMENT
from tests.test_shadow import T0, World, support_tested_twice

S = DEFAULT_SETTINGS
SECOND = timedelta(seconds=1)
ICEBERG = 46_500.0
SUPPORT = 46_344.0


def row(
    at: datetime,
    *,
    buy: float = 0.0,
    sell: float = 0.0,
    bids: tuple[tuple[float, float], ...] = (),
    asks: tuple[tuple[float, float], ...] = (),
    bid_absorption: float = 0.0,
    ask_absorption: float = 0.0,
    book_ok: bool = True,
) -> FlowRow:
    return FlowRow(
        at, buy, sell, buy - sell, 0.0, 4, 0.0, 0.0, 0.0, None, 0, 0.0, book_ok,
        bids[0][0] if bids else None, asks[0][0] if asks else None,
        tuple(p for p, _ in bids), tuple(s for _, s in bids),
        tuple(p for p, _ in asks), tuple(s for _, s in asks),
        0.0, 0.0, 0.0, 0.0, bid_absorption, ask_absorption,
    )  # fmt: skip


def iceberg_rows(start: datetime) -> list[FlowRow]:
    """Resting asks at 46,500 (200k USD) hit and refilled 3 times: each hit is a buy of 150k
    that takes the size to ~55k, each refill puts it back near 200k (no trade)."""
    sizes = [200_000, 60_000, 190_000, 50_000, 195_000, 60_000, 200_000]
    out = []
    for i, size in enumerate(sizes):
        out.append(
            row(
                start + i * SECOND,
                buy=150_000.0 if i % 2 else 0.0,
                bids=((ICEBERG - 0.5, 10_000.0),),
                asks=((ICEBERG, float(size)), (ICEBERG + 0.5, 5_000.0)),
            )
        )
    return out


def absorption_rows(start: datetime, *, falling: float = 0.0) -> list[FlowRow]:
    """60 quiet seconds (2k sold a second), then 5 s of 60k USD sold a second into the bids at
    46,344, 30k of it absorbed each second; with `falling`, the best bid gives way by that many
    USD a second."""
    book = ((SUPPORT, 20_000.0), (SUPPORT - 0.5, 20_000.0))
    asks = ((SUPPORT + 0.5, 20_000.0),)
    quiet = [
        row(start + i * SECOND, buy=2_000.0, sell=2_000.0, bids=book, asks=asks) for i in range(60)
    ]
    heavy = []
    for i in range(5):
        price = SUPPORT - falling * (i + 1)
        heavy.append(
            row(
                start + (60 + i) * SECOND,
                sell=60_000.0,
                bids=((price, 20_000.0),),
                asks=asks,
                bid_absorption=30_000.0,
            )
        )
    return quiet + heavy


def feed(live: LiveShadow, rows: list[FlowRow], settings: DefendedSettings = S) -> None:
    for r in rows:
        live.on_second(r, settings)


def of(marks: list[Mark], kind: str) -> list[Mark]:
    return [m for m in marks if m.mark == kind]


def write_recent(root: Path, rows: list[FlowRow]) -> None:
    FlowStore(root).write_recent(INSTRUMENT, rows[-120:])


def service(root: Path, settings: DefendedSettings = S) -> ShadowLive:
    return ShadowLive(
        Stores(root, "BTC", INSTRUMENT), BotJournal(root, "BTC"), FixedDefended(settings)
    )


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_an_iceberg_hit_and_refilled_3_times_is_streamed_within_1_s(tmp_path: Path) -> None:
    """Given resting size at 46,500 hit and refilled 3 times, then an iceberg mark with count 3
    is streamed within 1 s of the third refill."""
    rows = iceberg_rows(T0)
    loop = service(tmp_path)
    for i in range(1, len(rows) + 1):
        write_recent(tmp_path, rows[:i])  # the recorder, a moment after each second closed
        data = loop.step(rows[i - 1].end + timedelta(milliseconds=300))
    assert data is not None
    (mark,) = [m for m in data.marks if m.mark == "iceberg"]
    assert mark.refills == 3 and mark.price == ICEBERG and mark.kind == "resistance"
    assert mark.sizes == [200_000, 60_000, 190_000, 50_000, 195_000, 60_000, 200_000]
    assert mark.time == rows[-1].time  # the third refill's second
    assert "asks at 46,500.0 hit and refilled 3 times: 200k -> 60k -> 190k" in mark.text


def test_the_iceberg_count_shows_from_the_second_refill_and_a_pull_is_not_a_hit() -> None:
    live = LiveShadow()
    rows = iceberg_rows(T0)
    feed(live, rows[:4])  # one refill so far
    assert of(live.marks(rows[3].end, S), "iceberg") == []
    feed(live, rows[4:5])
    assert [m.refills for m in of(live.marks(rows[4].end, S), "iceberg")] == [2]
    pulled = LiveShadow()  # the same sizes with no buying: pulled and re-added, not traded
    feed(pulled, [replace_buy(r, 0.0) for r in rows])
    assert of(pulled.marks(rows[-1].end, S), "iceberg") == []


def test_size_traded_without_dropping_is_a_refill_within_the_second() -> None:
    """The best bid at 46,344 holds 200k; 3 seconds of 80k sold into it, half absorbed, and the
    size never drops: 3 hits refilled inside their seconds (the DOM's 1 s snapshot misses them)."""
    book = ((SUPPORT, 200_000.0),)
    asks = ((SUPPORT + 0.5, 20_000.0),)
    rows = [row(T0, bids=book, asks=asks)] + [
        row(T0 + i * SECOND, sell=80_000.0, bids=book, asks=asks, bid_absorption=40_000.0)
        for i in (1, 2, 3)
    ]
    live = LiveShadow()
    feed(live, rows)
    (mark,) = of(live.marks(rows[-1].end, S), "iceberg")
    assert (mark.kind, mark.price, mark.refills) == ("support", SUPPORT, 3)
    assert mark.text.endswith("; 3 within a second (absorbed)")


def replace_buy(r: FlowRow, buy: float) -> FlowRow:
    return replace(r, buy_volume=buy, delta=buy - r.sell_volume)


def test_absorption_anywhere_is_streamed_with_the_absorbed_volume(tmp_path: Path) -> None:
    """Given aggressive selling of 300k USD into 46,344 without a trade below it, then an
    absorption mark is streamed with the absorbed volume."""
    rows = absorption_rows(T0)
    write_recent(tmp_path, rows)
    data = service(tmp_path).step(rows[-1].end + timedelta(milliseconds=300))
    assert data is not None
    (mark,) = [m for m in data.marks if m.mark == "absorption"]
    assert mark.price == SUPPORT and mark.kind == "support"
    assert mark.volume == 300_000.0 and mark.absorbed == 150_000.0
    assert mark.ratio == 30.0  # 300k against 10k in 5 s before
    assert mark.time == rows[-1].time
    assert "300k USD sold into 46,344.0 in 5 s (30.0x the average), 150k absorbed" in mark.text


def test_selling_that_moves_through_the_price_is_not_absorption() -> None:
    live = LiveShadow()
    rows = absorption_rows(T0, falling=10.0)  # the bids give way, 10 USD a second
    feed(live, rows)
    assert of(live.marks(rows[-1].end, S), "absorption") == []
    small = DefendedSettings(live_absorption_min_usd=1_000_000)  # adjustable: needs 1M now
    live = LiveShadow()
    feed(live, absorption_rows(T0), small)
    assert of(live.marks(rows[-1].end, small), "absorption") == []


def test_a_first_rejected_test_is_streamed_and_the_second_gives_the_signal(
    tmp_path: Path,
) -> None:
    """Given a level's first rejected test, then a "1 test" mark is streamed; at the second,
    the defended signal follows as today (journaled by the runner on its 30 s close)."""
    market, flow = support_tested_twice()
    live = LiveShadow()
    seen: list[tuple[int, int | None]] = []
    for i in range(1, len(market) + 1):
        window = market[:i]
        levels = defended.candidate_levels([], window[-1].close, S)
        live.on_close(window, levels, S)
        tests = of(live.marks(window[-1].end, S), "level test")
        seen += [(i - 1, m.tests) for m in tests if m.time == window[-1].end]
    assert seen == [(20, 1), (25, 2)]  # the first test's candle, then the rejection candle
    world = World(tmp_path, market, flow)
    world.replay()
    signals = world.lines("shadow signal")
    assert [s["tests"] for s in signals] == [2] and signals[0]["level"] == 44_000.0


def test_the_first_test_mark_reads_as_the_handoff_s_lane() -> None:
    market, _ = support_tested_twice()
    live = LiveShadow()
    window = market[:21]
    live.on_close(window, defended.candidate_levels([], window[-1].close, S), S)
    (mark,) = of(live.marks(window[-1].end, S), "level test")
    assert (mark.kind, mark.price, mark.tests) == ("support", 44_000.0, 1)
    assert mark.level_names == ("round 44,000",)
    assert mark.text.startswith("support 44,000.0 (round 44,000): 1 rejected test (12:10:00)")


def test_with_no_market_activity_heartbeats_keep_arriving_every_second(tmp_path: Path) -> None:
    """Given no market activity (and no flow recorded at all), then a heartbeat comes every
    second: the time of the last check, no marks."""
    loop = service(tmp_path)
    now = T0
    sent: list[ShadowLiveData] = []
    for _ in range(12):  # 3 s, a look every 250 ms
        data = loop.step(now)
        if data is not None:
            sent.append(data)
        now += timedelta(milliseconds=250)
    assert [d.checked_at for d in sent] == [T0, T0 + SECOND, T0 + 2 * SECOND]
    assert all(d.marks == [] and d.second is None and d.enabled for d in sent)


def test_heartbeats_arrive_on_the_websocket_every_second(tmp_path: Path) -> None:
    with client(tmp_path) as c, c.websocket_connect("/ws/flow") as ws:
        got = [receive_shadow(ws) for _ in range(3)]
    times = [datetime.fromisoformat(m["data"]["checked_at"].replace("Z", "+00:00")) for m in got]
    gaps = [(b - a).total_seconds() for a, b in pairwise(times)]
    assert all(0.9 <= g <= 1.4 for g in gaps), gaps
    ShadowLiveMessage.model_validate(got[-1])


def test_a_refill_reaches_the_websocket_within_1_s(tmp_path: Path) -> None:
    """The server's part of "within 1 s": from the recorder writing the third refill's second
    to the `shadow` message on the socket."""
    start = bucket_start(datetime.now(UTC), SECOND) - 7 * SECOND
    rows = iceberg_rows(start)
    write_recent(tmp_path, rows[:5])
    with client(tmp_path) as c, c.websocket_connect("/ws/flow") as ws:
        receive_shadow(ws)
        while datetime.now(UTC) < rows[-1].end:
            time.sleep(0.01)
        written = time.monotonic()
        write_recent(tmp_path, rows)
        for _ in range(20):
            message = receive_shadow(ws)
            marks = [m for m in message["data"]["marks"] if m["mark"] == "iceberg"]
            if marks and marks[0]["refills"] == 3:
                break
        else:
            raise AssertionError("no iceberg mark with 3 refills")
        assert time.monotonic() - written < 1.0


# --- the breakout area --------------------------------------------------------------------------


def candles(n: int = 10, span: float = 20.0) -> list[Candle]:
    return [
        Candle(T0 + i * timedelta(seconds=30), timedelta(seconds=30), 100_000, 100_000 + span,
               100_000, 100_000 + span / 2, 50_000, 50_000, 10)
        for i in range(n)
    ]  # fmt: skip


def test_an_open_shadow_trade_shows_where_its_breakout_would_confirm() -> None:
    """A long entered at 100,050 with R 20: the partial at +2R (100,090) is where the simulator
    checks the breakout; the area goes up from there by 1.5x the average range (20)."""
    live = LiveShadow()
    window = candles()
    live.on_close(window, [], S)
    trade = simulator.ShadowTrade(
        id="S-1-1", side="buy", signal_time=T0, entry_time=T0, entry=100_050.0, stop=100_030.0,
        initial_stop=100_030.0, risk=20.0, amount_usd=0.0, size_note="", score=80.0,
        inside_wall_range=False, against_gamma=False, target=None,
    )  # fmt: skip
    live.set_open(trade)
    at = window[-1].end
    feed(live, [row(at, buy=30_000.0, bids=((100_060.0, 1.0),), asks=((100_060.5, 1.0),))])
    (area,) = of(live.marks(at + SECOND, S), "breakout area")
    assert (area.low, area.high, area.direction) == (100_090.0, 100_120.0, "up")
    assert area.id == "B-S-1-1" and area.volume == 30_000.0
    assert "150k USD volume (1.5x) and buyers ahead confirms it" in area.text
    live.set_open(None)
    assert of(live.marks(at + SECOND, S), "breakout area") == []


# --- the 30 s path is unchanged, no orders, nothing journaled ------------------------------------


def test_the_per_second_marks_are_the_same_live_and_in_a_replay(tmp_path: Path) -> None:
    """The loop reading the recorder's file second by second sees what the pure evaluator sees
    fed the same seconds at once (a replay of the day)."""
    rows = iceberg_rows(T0) + absorption_rows(T0 + 10 * SECOND)
    loop = service(tmp_path)
    for i in range(1, len(rows) + 1):
        write_recent(tmp_path, rows[:i])
        loop.step(rows[i - 1].end + timedelta(milliseconds=200))
    replayed = LiveShadow()
    feed(replayed, rows)
    end = rows[-1].end + SECOND
    assert loop.live.marks(end, S) == replayed.marks(end, S)


def test_the_loop_journals_nothing_and_reaches_no_order_client(tmp_path: Path) -> None:
    rows = absorption_rows(T0)
    write_recent(tmp_path, rows)
    loop = service(tmp_path)
    loop.step(rows[-1].end + SECOND)
    assert not (tmp_path / "journal").exists()
    code = (
        "import sys\n"
        "import agentic_daytrade_lab.shadow.live, agentic_daytrade_lab.monitor.shadow_live\n"
        "bad = [m for m in sys.modules if m.startswith('agentic_daytrade_lab.execution')\n"
        "       or m in ('agentic_daytrade_lab.trading.entry_orders',\n"
        "                'agentic_daytrade_lab.trading.exit_orders')]\n"
        "assert not bad, bad\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_marks_off_in_the_settings_sends_heartbeats_only(tmp_path: Path) -> None:
    write_recent(tmp_path, absorption_rows(T0))
    off = DefendedSettings(live_marks=False)
    data = service(tmp_path, off).step(T0 + 70 * SECOND)
    assert data is not None and data.enabled is False and data.marks == []


def test_event_marks_leave_the_stream_after_live_mark_seconds() -> None:
    live = LiveShadow()
    rows = absorption_rows(T0)
    feed(live, rows)
    assert of(live.marks(rows[-1].end + 15 * SECOND, S), "absorption")
    assert of(live.marks(rows[-1].end + 16 * SECOND, S), "absorption") == []


# --- helpers ------------------------------------------------------------------------------------


async def quiet(on_state: Any) -> AsyncGenerator[Any, None]:
    on_state(True)
    await asyncio.sleep(3600)
    yield None  # never reached


async def no_flow() -> AsyncGenerator[tuple[str, Any], None]:
    await asyncio.sleep(3600)
    yield "", None  # never reached


def client(root: Path) -> TestClient:
    market = MarketService(Market("BTC", [], started=T0), quiet, settings=Settings())
    loop = service(root)
    flow = FlowService(Flow("BTC"), no_flow, shadow=loop, shadow_every=0.05)
    return TestClient(create_app(market, None, flow))


def receive_shadow(ws: Any, limit: int = 200) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = ws.receive_json()
        if message["type"] == "shadow":
            return message
    raise AssertionError("no shadow message")
