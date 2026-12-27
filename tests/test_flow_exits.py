"""#248: the flow-trailed last target and the exit on reversal, in shadow (E4 §6, PRD v3.28).

The issue's three scenarios with the figures recorded on 2026-12-22 (Deribit 5-minute candles,
the day's sigma from the 00:00 UTC open of 44,997, sd 1,285.7), the owner's clarification (the
reversal closes every slice and the runner), and the live shadow: journal lines only, no order.
"""

import asyncio
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.shadow import ShadowReader
from agentic_daytrade_lab.shadow import flow_exits as fx
from agentic_daytrade_lab.shadow.flow_exits import FlowExitSettings, Rung, Trail
from agentic_daytrade_lab.shadow.flow_exits_live import FlowExitShadow
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, SECRET, FakeDeribit
from tests.test_bot import book


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
OPEN, SD = 44_997.0, 1_285.731315903187
M = 1_000_000.0
T0 = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)


def c5(
    start: datetime,
    close: float,
    balance: float,
    volume: float,
    *,
    o: float | None = None,
    high: float | None = None,
    low: float | None = None,
) -> Candle:
    buy = (volume + balance) / 2
    o = close if o is None else o
    return Candle(
        start, FIVE, o, high or max(o, close), low or min(o, close), close, buy, volume - buy, 10
    )


def history(n: int, volume: float, close: float, start: datetime) -> list[Candle]:
    return [c5(start + i * FIVE, close, 0.0, volume) for i in range(n)]


# --- the trail -----------------------------------------------------------------------------------


def test_the_ladder_steps_range_low_wall_range_top_then_the_next_range() -> None:
    rungs = fx.ladder(
        "long",
        [(47_358.0, 47_642.0), (48_904.0, 49_096.0), (46_000.0, 46_100.0)],
        (47_358.0, 47_642.0),
    )
    assert [(r.price, r.name) for r in rungs] == [
        (47_358.0, "range low"),
        (47_500.0, "wall"),
        (47_642.0, "range top"),
        (48_904.0, "range low"),
        (49_000.0, "wall"),
        (49_096.0, "range top"),
    ]
    short = fx.ladder("short", [(42_916.0, 43_084.0), (41_916.0, 42_084.0)], (42_916.0, 43_084.0))
    assert [r.price for r in short] == [43_084.0, 43_000.0, 42_916.0, 42_084.0, 42_000.0, 41_916.0]


def test_the_target_steps_out_on_strong_flow() -> None:
    """Given a long targeting the 47,500 range low at 47,358 with strong buy aggression and no
    return to EMA 9, when the price comes within k x ATR of 47,358, then the shadow target moves
    to the wall 47,500, and later to the range top 47,642."""
    s = FlowExitSettings(trail_k_atr=0.5)
    trail = Trail("long", fx.ladder("long", [(47_358.0, 47_642.0)], (47_358.0, 47_642.0)))
    last = c5(T0, 47_250.0, 1 * M, 5 * M, o=47_150.0, high=47_300.0, low=47_100.0)
    strong = fx.flow_strong("long", 0.70, last, 46_990.0, s)  # EMA 9 before it: 46,925
    assert strong
    far = fx.trail_step(trail, time=T0, high=47_200.0, low=47_100.0, atr=240.0, strong=True, s=s)
    assert far.trail.target.price == 47_358.0 and not far.steps  # 158 > 0.5 x 240 away
    near = fx.trail_step(
        far.trail, time=T0 + THIRTY, high=47_250.0, low=47_200.0, atr=240.0, strong=True, s=s
    )
    assert [st.after.price for st in near.steps] == [47_500.0]
    assert near.trail.target.name == "wall" and near.hit is None
    later = fx.trail_step(
        near.trail, time=T0 + 2 * THIRTY, high=47_400.0, low=47_300.0, atr=240.0, strong=True, s=s
    )
    assert later.trail.target.price == 47_642.0 and later.trail.target.name == "range top"
    assert len(later.trail.steps) == 2


def test_without_strong_flow_the_target_is_hit_not_moved() -> None:
    trail = Trail("long", fx.ladder("long", [(47_358.0, 47_642.0)], (47_358.0, 47_642.0)))
    back = c5(T0, 47_250.0, 1 * M, 5 * M, o=47_150.0, high=47_300.0, low=46_900.0)
    assert not fx.flow_strong("long", 0.70, back, 46_990.0)  # the low came back to 46,925
    ok = c5(T0, 47_250.0, 1 * M, 5 * M, o=47_150.0, high=47_300.0, low=47_100.0)
    assert not fx.flow_strong("long", 0.45, ok, 46_990.0)  # sellers lead
    move = fx.trail_step(trail, time=T0, high=47_360.0, low=47_200.0, atr=240.0, strong=False)
    assert move.hit == Rung(47_358.0, "range low", 47_500.0) and move.trail.hit


def test_the_impulse_candle_itself_is_not_a_return_to_ema9() -> None:
    """2026-12-22 20:25 UTC: the +1,013 candle (low 45,530, close 46,550) ends with EMA 9 at about
    45,645, above its low; EMA 9 stood at about 45,419 when it opened: no return, the flow is
    strong."""
    impulse = c5(T0, 46_550.0, 3.79 * M, 10 * M, o=45_538.0, high=46_616.0, low=45_530.0)
    assert fx.flow_strong("long", 0.6, impulse, 45_645.0)
    assert abs(fx.ema9_before(45_645.0, 46_550.0) - 45_418.75) < 1e-9


def test_a_short_trail_mirrors() -> None:
    trail = Trail("short", fx.ladder("short", [(42_916.0, 43_084.0)], (42_916.0, 43_084.0)))
    move = fx.trail_step(trail, time=T0, high=43_200.0, low=43_150.0, atr=200.0, strong=True)
    assert move.trail.target.price == 43_000.0


def test_the_decayed_share() -> None:
    rows = [(T0 - timedelta(seconds=300), 0.0, 100.0), (T0, 100.0, 0.0)]
    share = fx.decayed_share(rows, "long", T0, 300.0)
    assert share is not None and abs(share - 1 / 1.5) < 1e-9
    assert fx.decayed_share([], "long", T0, 300.0) is None


# --- the reversal --------------------------------------------------------------------------------


def test_one_strong_opposing_candle_is_not_a_reversal() -> None:
    """Given 2026-12-22 21:15 UTC, a balance of -3.0 M with the price at +1.7 sigma and close -
    EMA 9 = +267, then no shadow reversal exit fires."""
    start = datetime(2026, 12, 22, 21, 15, tzinfo=UTC)
    candles = [
        *history(20, 8.30 * M, 47_000.0, start - 20 * FIVE),
        c5(start, 47_220.0, -2.99 * M, 8.0 * M, o=47_424.0),
    ]
    check = fx.reversal(
        "long",
        candles,
        ema9=47_220.0 - 267,
        sma20=47_220.0 - 990,
        atr=245.0,
        sigma_open=OPEN,
        sigma_sd=SD,
    )
    assert check is not None and not check.fired
    assert check.z is not None and round(check.z, 1) == 1.7
    assert check.balance_ratio is not None and round(check.balance_ratio, 2) == 0.36
    assert check.ema9_atr is not None and check.ema9_atr < 1.1 and not check.stretch


def test_the_reversal_at_the_stretch() -> None:
    """Given 2026-12-22 22:20 UTC, three opposing-balance candles while the price rose, close at
    +3.3 sigma, close - EMA 9 = +826, then the shadow reversal exit fires at that close."""
    t = datetime(2026, 12, 22, 22, 5, tzinfo=UTC)
    candles = [
        *history(18, 10.4 * M, 48_000.0, t - 18 * FIVE),
        c5(t, 48_414.0, 2.95 * M, 10.0 * M, o=48_283.0),
        c5(t + FIVE, 48_616.0, -3.55 * M, 12.0 * M, o=48_418.0),
        c5(t + 2 * FIVE, 48_958.0, -2.03 * M, 11.0 * M, o=48_614.0),
        c5(t + 3 * FIVE, 49_276.0, -0.61 * M, 14.0 * M, o=48_952.0, high=49_559.0),
    ]
    check = fx.reversal(
        "long",
        candles,
        ema9=49_276.0 - 826,
        sma20=49_276.0 - 1_500,
        atr=332.0,
        sigma_open=OPEN,
        sigma_sd=SD,
    )
    assert check is not None and check.fired
    assert check.time == datetime(2026, 12, 22, 22, 25, tzinfo=UTC)  # the 22:20 candle's close
    assert check.run == 3 and check.extending and check.level == 3
    two = fx.reversal(
        "long",
        candles[:-1],
        ema9=48_958.0 - 713,
        sma20=48_958.0 - 1_308,
        atr=298.0,
        sigma_open=OPEN,
        sigma_sd=SD,
    )
    assert two is not None and not two.fired  # two candles against are not yet the run


def test_the_reversal_mirrors_for_a_short() -> None:
    t = T0
    candles = [*history(20, 10 * M, 44_000.0, t - 20 * FIVE), c5(t, OPEN - 2 * SD, 6 * M, 10 * M)]
    close = OPEN - 2 * SD
    check = fx.reversal(
        "short",
        candles,
        ema9=close + 700,
        sma20=close + 900,
        atr=300.0,
        sigma_open=OPEN,
        sigma_sd=SD,
    )
    assert check is not None and check.fired and check.level == 2


def test_the_reversal_closes_every_slice_and_the_runner() -> None:
    slices = [
        fx.ShadowSlice(f"s{i}", 47_000.0, 10_000.0, 46_800.0, runner=i == 5, last_target=i == 4)
        for i in range(1, 6)
    ]
    check = fx.ReversalCheck(
        T0,
        49_276.0,
        True,
        True,
        True,
        True,
        -0.61 * M,
        0.06,
        3,
        True,
        2.49,
        4.5,
        3.33,
        3,
        "reversal",
    )
    out = fx.reversal_exit("long", slices, check, 0.0005, 0.5)
    assert {s.label for s in out.slices} == {"s1", "s2", "s3", "s4", "s5"} and out.runner
    assert out.price == 49_275.5 and out.label == fx.REVERSAL
    gross = 50_000.0 * (1 / 47_000.0 - 1 / 49_275.5)
    assert abs(out.pnl_btc - (gross - 50_000.0 * 0.0005 / 49_275.5)) < 1e-12


# --- the live shadow -----------------------------------------------------------------------------


class _Trade:
    def __init__(self, number: int, build: Build) -> None:
        self.trade = number
        self.build = build

    @property
    def side(self) -> exits.Side:
        return "long"


def test_the_live_shadow_closes_five_slices_and_the_runner_at_a_reversal(tmp_path: Path) -> None:
    """A trade with 5 slices and the runner open; the reversal fires at a 5-minute close: the
    shadow journals one `shadow exit` closing every slice, the runner included; no order."""
    start = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    five = [c5(start + i * FIVE, 47_000.0 + 10 * i, 1 * M, 8 * M) for i in range(40)]
    last_end = five[-1].end
    five.append(c5(last_end, 47_500.0, -3 * M, 9 * M, o=47_400.0))  # sellers at the close
    root = tmp_path
    CandleStore(root).write("BTC-PERPETUAL", five)
    SigmaStore(root).write(
        SigmaRow(
            date(2026, 12, 22),
            datetime(2026, 12, 22, tzinfo=UTC),
            "BTC",
            OPEN,
            45_000.0,
            0.5459,
            SD,
        )
    )
    stores = Stores(root, "BTC", "BTC-PERPETUAL")
    journal = BotJournal(root, "BTC")
    loose = FlowExitSettings(
        reversal_balance_ratio=0.01, stretch_atr=-1e9, sigma_band=0.5, sigma_min_level=0
    )
    shadow = FlowExitShadow(stores, journal, loose)
    position = exits.Position(
        side="long",
        slices=tuple(
            exits.Slice(f"adl-r-7-{i}", 47_000.0 + i, 10_000.0, 10_000.0, 46_800.0)
            for i in range(1, 6)
        ),
    )
    build = Build(7, "buy", start, 46_900.0, 47_100.0, None, fixed_stop=46_800.0)
    trade = _Trade(7, build)
    bar = Candle(five[-1].end - THIRTY, THIRTY, 47_480.0, 47_510.0, 47_470.0, 47_500.0, 1.0, 2.0, 3)
    shadow.on_close(bar, trade, position)
    lines = [r for r in journal.lines(date(2026, 12, 22)) if r.get("setup") == fx.SETUP]
    events = [r["event"] for r in lines]
    assert events == ["shadow entry", "shadow exit"]
    exit_ = lines[-1]
    assert exit_["exit"] == fx.REVERSAL and exit_["final"] is True and exit_["runner"] is True
    assert sorted(s["label"] for s in exit_["slices"]) == [f"adl-r-7-{i}" for i in range(1, 6)]
    assert [s["runner"] for s in exit_["slices"]].count(True) == 1
    assert exit_["fraction"] == 1.0 and exit_["shadow"] is True
    assert exit_["trade"] == "F-7" and exit_["live_trade"] == 7
    assert exit_["price"] == 47_499.5 and "reversal" in exit_["note"]
    assert exit_["inputs"]["sigma_level"] is not None and exit_["inputs"]["balance"] < 0
    # the monitor shows it as a shadow trade, like the defended levels' (#178)
    shown = ShadowReader(root, "BTC").day(date(2026, 12, 22), last_end + FIVE)
    [card] = shown.trades
    assert card.setup == "flow exit" and card.status == "closed" and card.side == "buy"
    assert [e.label for e in card.exits] == ["reversal exit"] and card.exits[0].fraction == 1.0
    assert card.result_btc is not None and card.result_btc > 0


def test_the_flow_exit_shadow_cannot_reach_an_order_client() -> None:
    code = (
        "import sys, inspect\n"
        "import agentic_daytrade_lab.shadow.flow_exits_live as f\n"
        "bad = [m for m in sys.modules if m.startswith('agentic_daytrade_lab.execution')\n"
        "       or m in ('agentic_daytrade_lab.trading.entry_orders',\n"
        "                'agentic_daytrade_lab.trading.exit_orders')]\n"
        "assert not bad, bad\n"
        "params = list(inspect.signature(f.FlowExitShadow).parameters)\n"
        "assert params == ['stores', 'journal', 'settings', 'taker_fee', 'swing_fractal'], params\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def _walls(at: datetime, calls: list[tuple[float, float]]) -> WallRow:
    ranked = [
        RankedWall(rank=i + 1, strike=(lo + hi) / 2, low=lo, high=hi)
        for i, (lo, hi) in enumerate(calls)
    ]
    return WallRow(
        at,
        "BTC",
        47_000.0,
        None,
        ranked[0].strike,
        44_000.0,
        calls[0][0],
        calls[0][1],
        43_900.0,
        44_100.0,
        None,
        None,
        None,
        call_walls=ranked,
    )


def test_the_live_shadow_journals_the_trail_s_steps(tmp_path: Path) -> None:
    """A two-slice long whose exits both rest at X5 (47,358-47,642): with buyers leading and the
    candles above EMA 9, the price nearing 47,358 steps the shadow target to the wall 47,500 and
    then to the range top 47,642, each a `shadow update` with its inputs; no exit yet."""
    start = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
    five = []
    for i in range(48):  # a steady rise of 30 a candle, small candles: the lows stay above EMA 9
        close = 45_900.0 + 30 * i
        five.append(
            Candle(
                start + i * FIVE, FIVE, close - 15, close + 5, close - 20, close, 6 * M, 4 * M, 10
            )
        )
    end5 = five[-1].end  # the last 5-minute close: 47,310
    thirty = [
        Candle(
            end5 - (20 - j) * THIRTY,
            THIRTY,
            47_300.0,
            47_305.0,
            47_295.0,
            47_300.0,
            0.6 * M,
            0.4 * M,
            5,
        )
        for j in range(20)
    ]
    CandleStore(tmp_path).write("BTC-PERPETUAL", five)
    CandleStore(tmp_path).write("BTC-PERPETUAL", thirty)
    WallStore(tmp_path).append(_walls(start, [(47_358.0, 47_642.0), (48_904.0, 49_096.0)]))
    stores = Stores(tmp_path, "BTC", "BTC-PERPETUAL")
    journal = BotJournal(tmp_path, "BTC")
    shadow = FlowExitShadow(stores, journal)
    entry = 46_000.0
    position = exits.Position(
        side="long",
        slices=tuple(
            exits.Slice(f"adl-r-9-{i}", entry, 10_000.0, 10_000.0, 45_800.0) for i in (1, 2)
        ),
        x5=(47_358.0, 47_642.0),
    )
    trade = _Trade(9, Build(9, "buy", start, 45_900.0, 46_100.0, None, fixed_stop=45_800.0))
    shadow.on_close(thirty[-1], trade, position)  # the 5-minute close: following, the trail starts
    bars = [(47_345.0, 47_320.0), (47_490.0, 47_400.0)]
    for n, (high, low) in enumerate(bars, start=1):
        bar = Candle(end5 + (n - 1) * THIRTY, THIRTY, low, high, low, high, 0.7 * M, 0.3 * M, 5)
        CandleStore(tmp_path).write("BTC-PERPETUAL", [*thirty, bar])
        thirty.append(bar)
        shadow.on_close(bar, trade, position)
    lines = [r for r in journal.lines(date(2026, 12, 22)) if r.get("setup") == fx.SETUP]
    assert [r["event"] for r in lines][:2] == ["shadow entry", "shadow update"]
    assert "starts at the range low 47,358.0" in lines[1]["reason"]
    steps = [r["step"] for r in lines if r.get("step")]
    assert [(s["from"], s["to"]) for s in steps] == [(47_358.0, 47_500.0), (47_500.0, 47_642.0)]
    assert all(s["share"] > 0.55 for s in steps)
    assert lines[-1]["state"]["target"] == 47_642.0
    assert not [r for r in lines if r["event"] == "shadow exit"]


def test_the_bot_runs_the_flow_exit_shadow_and_sends_no_order(tmp_path: Path) -> None:
    """The bot's loop with the flow-exit shadow on a day with no walls (no live trade): the
    hook runs every tick, writes nothing, and the fake exchange receives no order."""
    from tests.test_shadow import World, support_tested_twice

    market, flow = support_tested_twice()
    world = World(tmp_path, market, flow)
    BooksStore(tmp_path).write(book(date(2026, 12, 18)))
    fake = FakeDeribit()

    async def scenario() -> None:
        client = DeribitOrderClient(
            SecretStr(CLIENT_ID),
            SecretStr(SECRET),
            "testnet",
            INSTRUMENT,
            connect=fake.connect,
            run="1218115950",
            request_timeout=1.0,
        )
        stores = Stores(tmp_path, "BTC", INSTRUMENT)
        flow_exits = FlowExitShadow(stores, world.journal)
        bot = Bot(client, stores, world.journal, Control(tmp_path, "BTC"), flow_exits=flow_exits)
        start = market[0].start
        fake.now_ms = int(start.timestamp() * 1000)
        await bot.start(start)
        for candle in market:
            now = candle.end + timedelta(seconds=2, milliseconds=200)
            fake.now_ms = int(now.timestamp() * 1000)
            await bot.tick(now)
        assert flow_exits.last_30s == market[-1].end  # it read every close
        await client.close()

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
    assert not [
        r for r in world.journal.lines(market[0].start.date()) if r.get("setup") == fx.SETUP
    ]
    for method in ("private/buy", "private/sell", "private/edit", "private/cancel"):
        assert fake.called(method) == [], method


# --- the research helpers ------------------------------------------------------------------------


def test_months_and_the_binance_klines_in_milliseconds_or_microseconds() -> None:
    from agentic_daytrade_lab.research import flow_exits as study

    assert study.months("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    rest = ",93576.00,93610.93,93537.50,93610.93,8.21,{},768585.5,1453,5.1,477000.0,0"
    ms = "1735689600000" + rest.format("1735689899999")
    us = "1735689600000000" + rest.format("1735689899999999")
    for line in (ms, us):
        table = study.parse_klines((line + "\n").encode())
        [row] = table.to_pylist()
        assert row["start"] == datetime(2025, 1, 1, tzinfo=UTC)
        assert row["volume"] == 768_585.5 and row["buy_volume"] == 477_000.0
        assert abs(row["sell_volume"] - 291_585.5) < 1e-6 and row["close"] == 93_610.93
