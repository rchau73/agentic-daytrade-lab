"""The sweep reclaim in shadow mode (#204): one test per Gherkin scenario, named after it, then the
others the issue asks for: the short mirror, the reclaim's conditions, the extremes, the E4 §5-§6
ladder, a replay equal to live and no look-ahead on the owner's day, the restart, the settings,
the monitor's `GET /api/shadow`, the analyst's contract, and no order path (the #178 proofs).
"""

import asyncio
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.monitor import schema
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.trades import TradeJournal
from agentic_daytrade_lab.shadow import ladder, sweep
from agentic_daytrade_lab.shadow.ladder import LadderTrade
from agentic_daytrade_lab.shadow.runner import ShadowRunner, replay, shadow_lines
from agentic_daytrade_lab.shadow.settings import DEFAULT_SETTINGS, DefendedSettings, FixedDefended
from agentic_daytrade_lab.shadow.sweep import DayContext
from tests import sweep_case
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, SECRET, FakeDeribit
from tests.test_monitor import Clock, candles, quiet
from tests.test_shadow import c30, rows_of, spy_on_orders

THIRTY_S = timedelta(seconds=30)
S = DEFAULT_SETTINGS
CASE_DAY = sweep_case.DAY.date()
REPLAY_START = datetime(2026, 12, 20, 2, 30, tzinfo=UTC)
REPLAY_END = datetime(2026, 12, 20, 5, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_real_trading_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV", "ADL_SETTINGS_DIR"):
        monkeypatch.delenv(name, raising=False)


# --- the owner's day ------------------------------------------------------------------------------


class Case:
    """The recorders' stores holding the owner's day (`tests/sweep_case.py`), cut at `upto`."""

    def __init__(self, root: Path, upto: datetime | None = None, walls: bool = True) -> None:
        self.root = root
        self.c30 = [c for c in sweep_case.thirty_second() if upto is None or c.end <= upto]
        c5 = [c for c in sweep_case.five_minute() if upto is None or c.end <= upto]
        CandleStore(root).write(INSTRUMENT, self.c30)
        CandleStore(root).write(INSTRUMENT, c5)
        SigmaStore(root).write(sweep_case.sigma())
        if walls:
            rows = [w for w in sweep_case.walls() if upto is None or w.time <= upto]
            WallStore(root).write_day("BTC", CASE_DAY, rows)
        self.journal = BotJournal(root, "BTC")

    def stores(self) -> Stores:
        return Stores(self.root, "BTC", INSTRUMENT)

    def replay(self, settings: DefendedSettings = S) -> ShadowRunner:
        """The closes from 02:30 (the day's open, levels and window come from the stores)."""
        end = min(self.c30[-1].end, REPLAY_END)
        return replay(
            self.stores(), self.journal, FixedDefended(settings), REPLAY_START, end, flow=none
        )

    def lines(self, event: str | None = None, setup: str | None = sweep.SETUP) -> list[Any]:
        found = shadow_lines(self.journal, CASE_DAY)
        return [
            r
            for r in found
            if (event is None or r["event"] == event)
            and (setup is None or str(r["id"]).startswith("W-") == (setup == sweep.SETUP))
        ]


def none(start: datetime, end: datetime) -> list[FlowRow]:
    return []  # no per-second flow was kept that day: the candle's aggression is read


def test_the_2026_12_20_replay_fires_a_long_sweep_at_the_reclaim_and_journals_its_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Given the 2026-12-20 replay, then a shadow "sweep" signal fires at the reclaim after
    03:08:30 UTC, long, stop under 46,129.5, and its exits are journaled (and no order is sent)."""
    calls = spy_on_orders(monkeypatch)
    case = Case(tmp_path)
    case.replay()
    signals = case.lines("shadow signal")
    first = signals[0]
    assert first["time"] == (sweep_case.SWEEP_AT + THIRTY_S).isoformat()  # the reclaim's close
    assert first["setup"] == "sweep reclaim" and first["status"] == "new"
    assert first["side"] == "buy" and first["kind"] == "support"
    assert first["level"] == sweep_case.DAY_LOW_BEFORE and first["extreme"] == sweep_case.SWEEP_LOW
    assert first["stop"] < sweep_case.SWEEP_LOW
    evidence = first["sweep"]
    assert evidence["types"] == ["day extreme"] and evidence["after"] == 0
    assert evidence["beyond_bp"] == pytest.approx(10.72, abs=0.01)
    assert evidence["ours"] == 1_863_640.0 and evidence["theirs"] == 1_492_210.0
    assert evidence["flow"] == "candle" and evidence["beyond_one_sigma"] is False
    assert "buys 1.86M vs sells 1.49M" in first["reason"]
    [entry] = [e for e in case.lines("shadow entry") if e["id"] == first["id"]]
    assert entry["stop"] == first["stop"] < sweep_case.SWEEP_LOW
    assert entry["price"] > entry["trigger"] == 46_262.0  # above the reclaim candle's high
    exits = [e for e in case.lines("shadow exit") if e["id"] == first["id"]]
    assert exits and exits[-1]["final"] is True
    assert [e["exit"] for e in exits][:3] == ["exit 1", "exit 2", "exit 3"]
    assert all(e["setup"] == "sweep reclaim" for e in exits)
    assert exits[-1]["result_r"] == pytest.approx(sum(e["r"] for e in exits), abs=1e-3)
    assert calls == []


def day(**kwargs: Any) -> DayContext:
    base: dict[str, Any] = {
        "day_open": 100_000.0, "sd": 1_000.0, "prev_high": None, "prev_low": None,
        "low": 98_400.0, "high": 100_100.0, "until": None, "walls": None,
    }  # fmt: skip
    return DayContext(**{**base, **kwargs})


T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
LOW = 98_400.0  # the day's low: -1.6 % from the open, an extreme


def market(*after: tuple[float, float, float, float]) -> list[Candle]:
    """Quiet candles above the day's low, then the candles given (open, high, low, close)."""
    out = [c30(T0 + i * THIRTY_S, 98_500, 98_520, 98_480, 98_500) for i in range(10)]
    for o, h, low, c in after:
        out.append(c30(out[-1].end, o, h, low, c, buy=30_000.0, sell=20_000.0))
    return out


def test_a_sweep_without_a_reclaim_within_2_candles_gives_no_signal() -> None:
    """Given a sweep without a reclaim within 2 candles, then no signal."""
    sweep_candle = (98_480.0, 98_490.0, 98_350.0, 98_370.0)  # 5 bp below the low, closes below
    below = (98_370.0, 98_395.0, 98_360.0, 98_380.0)
    reclaim = (98_380.0, 98_460.0, 98_375.0, 98_455.0)
    late = market(sweep_candle, below, below, reclaim)
    for i in range(11, len(late) + 1):
        assert sweep.detect(late[:i], day(), lambda: [], S) is None
    in_time = market(sweep_candle, below, reclaim)
    found = sweep.detect(in_time, day(), lambda: [], S)
    assert found is not None and found.after == 2 and found.side == "buy"
    assert found.level.price == LOW and found.extreme == 98_350.0


def test_the_short_mirrors_the_long() -> None:
    """A sweep above the day's high (+1.6 %) closed back below, in the lower part, sellers ahead."""
    ctx = day(low=99_900.0, high=101_600.0)
    quiet = [c30(T0 + i * THIRTY_S, 101_500, 101_520, 101_480, 101_500) for i in range(10)]
    swept = c30(quiet[-1].end, 101_520, 101_660, 101_510, 101_530, buy=20_000.0, sell=30_000.0)
    found = sweep.detect([*quiet, swept], ctx, lambda: [], S)
    assert found is not None and found.side == "sell" and found.kind == "resistance"
    assert found.level.price == 101_600.0 and found.extreme == 101_660.0
    p = sweep.pending(found, S)
    assert p.trigger == swept.low - 0.5 and p.stop > found.extreme
    assert p.stop - p.trigger >= p.trigger * 25 / 10_000 - 1e-6  # the 25 bp minimum stop


def test_the_reclaim_needs_the_upper_part_of_its_range_and_buyers_ahead() -> None:
    weak_close = (98_480.0, 98_490.0, 98_350.0, 98_410.0)  # back above, but at 43 % of its range
    assert sweep.detect(market(weak_close), day(), lambda: [], S) is None
    good = (98_480.0, 98_490.0, 98_350.0, 98_470.0)
    candles_ = market(good)
    assert sweep.detect(candles_, day(), lambda: [], S) is not None
    # the per-second flow, when recorded, decides: sellers ahead in its seconds, no signal
    sellers = rows_of(candles_[-1], buy=500.0, sell=900.0)
    assert sweep.detect(candles_, day(), lambda: sellers, S) is None
    buyers = rows_of(candles_[-1], buy=900.0, sell=500.0)
    found = sweep.detect(candles_, day(), lambda: buyers, S)
    assert found is not None and found.flow == "seconds" and found.ours == 27_000.0
    # too deep is a breakdown, too shallow is no sweep
    deep = (98_480.0, 98_490.0, 97_300.0, 98_470.0)  # 71 bp beyond -2 %, 112 bp the low
    assert sweep.detect(market(deep), day(), lambda: [], S) is None
    shallow = (98_480.0, 98_490.0, 98_390.0, 98_470.0)  # 1 bp below
    assert sweep.detect(market(shallow), day(), lambda: [], S) is None


def test_the_extremes_are_the_day_s_the_open_s_levels_sigma_walls_and_the_previous_day() -> None:
    from tests.test_shadow import RankedWall, WallRow

    walls = WallRow(
        time=T0, asset="BTC", spot=None, expiry=None, call_wall=None, put_wall=None,
        call_low=None, call_high=None, put_low=None, put_high=None, flip=None,
        regime="positive", score=None,
        put_walls=[RankedWall(1, 97_000.0, 96_800.0, 97_200.0)],
        call_walls=[RankedWall(1, 103_000.0, 102_800.0, 103_200.0)],
    )  # fmt: skip
    ctx = day(prev_low=97_500.0, prev_high=102_500.0, walls=walls)
    found = {(lv.type, lv.kind, lv.name) for lv in sweep.extreme_levels(ctx, LOW, 100_100.0, S)}
    assert ("day extreme", "support", "day low -1.60 %") in found
    assert not any(t == "day extreme" and k == "resistance" for t, k, _ in found)  # +0.1 %
    assert {n for t, _, n in found if t == "open %"} == {
        f"open {p} %" for p in ("+2.0", "+1.5", "+1.0", "-1.0", "-1.5", "-2.0")
    }
    assert {n for t, _, n in found if t == "sigma"} == {
        "sigma -2",
        "sigma -1",
        "sigma +1",
        "sigma +2",
    }
    assert ("wall edge", "support", "put wall 97,000 edge") in found
    assert ("wall edge", "resistance", "call wall 103,000 edge") in found
    assert ("previous day", "support", "previous day low") in found
    # not yet an extreme day: the day's low is no level
    calm = {lv.type for lv in sweep.extreme_levels(day(), 99_000.0, 100_100.0, S)}
    assert "day extreme" not in calm
    # -1.5 sigma makes it one too (sigma 500: -1.2 % is -2.4 sigma)
    assert "day extreme" in {
        lv.type for lv in sweep.extreme_levels(day(sd=500.0), 98_800.0, None, S)
    }


# --- the ladder -----------------------------------------------------------------------------------


def ladder_trade(rungs: tuple[tuple[float, str], ...]) -> LadderTrade:
    return LadderTrade(
        id="W-1", side="buy", signal_time=T0, entry_time=T0, entry=100_000.0, stop=99_700.0,
        initial_stop=99_700.0, risk=300.0, amount_usd=0.0, size_note="", score=50.0,
        inside_wall_range=False, against_gamma=False, target=rungs[0][0], setup=sweep.SETUP,
        ladder=rungs,
    )  # fmt: skip


RUNGS = (
    (100_100.0, "X1 EMA 9"),
    (100_200.0, "X2 SMA 20"),
    (100_300.0, "X3 VWAP"),
    (100_400.0, "X4 5 m swing high"),
    (100_600.0, "X5 call wall 101,000 range"),
)


def bar(i: int, h: float, low: float, c: float, buy: float = 10.0, sell: float = 10.0) -> Candle:
    return Candle(T0 + i * THIRTY_S, THIRTY_S, c, h, low, c, buy, sell, 5)


def test_the_ladder_takes_its_steps_in_order_and_moves_the_stops_to_break_even() -> None:
    """E4 §6: 15 % at the first level reached, then 20 % at each next one; §4: after exit 1 two
    slices' stops (40 %) at break-even, after exit 2 all of them."""
    t = ladder_trade(RUNGS)
    t, legs, note = ladder.on_close(t, bar(1, 100_120.0, 99_990.0, 100_110.0), [], [], S)
    assert [(leg.label, leg.price, leg.fraction) for leg in legs] == [("exit 1", 100_100.0, 0.15)]
    assert note == "exit 1 at X1 EMA 9 100,100.0"
    assert t.be_share == 0.4 and t.stop == 99_700.0
    # back to the entry: the 40 % exits at break-even, the rest keeps the initial stop
    t, legs, _ = ladder.on_close(t, bar(2, 100_050.0, 99_990.0, 100_010.0), [], [], S)
    assert [(leg.label, leg.price, leg.fraction) for leg in legs] == [
        ("break-even", 100_000.0, 0.4)
    ]
    assert t.remaining == pytest.approx(0.45) and not t.closed
    # X2 then X3 in one candle: two steps, and every stop at break-even after exit 2
    t, legs, _ = ladder.on_close(t, bar(3, 100_310.0, 100_020.0, 100_300.0), [], [], S)
    assert [leg.label for leg in legs] == ["exit 2", "exit 3"]
    assert t.stop == 100_000.0 and t.breakeven and t.remaining == pytest.approx(0.05)
    t, legs, _ = ladder.on_close(t, bar(4, 100_100.0, 99_990.0, 100_000.0), [], [], S)
    assert [(leg.label, leg.price) for leg in legs] == [("break-even", 100_000.0)] and t.closed


def test_step_4_keeps_the_runner_only_on_a_confirmed_breakout() -> None:
    before = [bar(i, 100_020.0, 99_990.0, 100_000.0) for i in range(10)]
    burst = bar(11, 100_420.0, 100_000.0, 100_410.0, buy=200.0, sell=50.0)
    buyers = rows_of(burst, buy=900.0, sell=100.0)
    t, legs, note = ladder.on_close(ladder_trade(RUNGS), burst, before, buyers, S)
    assert [leg.label for leg in legs] == ["exit 1", "exit 2", "exit 3", "exit 4"]
    assert t.runner and t.remaining == pytest.approx(0.25) and t.target == 100_600.0
    assert note is not None and "breakout confirmed" in note
    # the runner's stop trails to an impulsive candle's open, then exits at its target
    t, legs, note = ladder.on_close(
        t, bar(12, 100_450.0, 100_380.0, 100_440.0), [], [], S, trail_to=100_250.0
    )
    assert legs == [] and t.stop == 100_250.0 and note is not None and "trailed" in note
    t, legs, _ = ladder.on_close(t, bar(13, 100_650.0, 100_440.0, 100_640.0), [], [], S)
    assert [(leg.label, leg.price) for leg in legs] == [("target", 100_600.0)] and t.closed
    # no breakout (sellers in its seconds): the runner exits with step 4
    sellers = rows_of(burst, buy=100.0, sell=900.0)
    t, legs, _ = ladder.on_close(ladder_trade(RUNGS), burst, before, sellers, S)
    assert [leg.label for leg in legs][-1] == "no breakout" and t.closed
    assert t.result_r == pytest.approx(sum(leg.r for leg in t.legs))


def test_no_clock_time_stop() -> None:
    t = ladder_trade(RUNGS)
    for i in range(1, 200):  # 100 minutes flat: nothing happens
        t, legs, _ = ladder.on_close(t, bar(i, 100_050.0, 99_950.0, 100_000.0), [], [], S)
        assert legs == []
    assert not t.closed


def test_the_ladder_levels_merge_close_ones_and_keep_those_beyond_the_entry() -> None:
    c5 = sweep_case.five_minute()
    now = datetime(2026, 12, 20, 3, 10, tzinfo=UTC)
    closed = [c for c in c5 if c.end <= now]
    rungs = ladder.ladder_levels("buy", 46_295.5, closed, [], sweep_case.walls()[-1], S)
    prices = [p for p, _ in rungs]
    assert prices == sorted(prices) and all(p > 46_295.5 for p in prices)
    names = " | ".join(n for _, n in rungs)
    for word in ("X1 EMA 9", "X2 SMA 20", "X3 VWAP", "X5 call wall 46,500 range"):
        assert word in names


# --- replay, live, restart ------------------------------------------------------------------------


def test_a_replay_of_the_owner_s_day_equals_live_and_has_no_look_ahead(tmp_path: Path) -> None:
    """The runner ticking on its own clock every 10 s writes the same lines as the replay; and
    the lines up to 03:30 are the same whether the stores hold the rest of the day or not."""
    replayed, live = Case(tmp_path / "replay"), Case(tmp_path / "live")
    replayed.replay()
    runner = ShadowRunner(
        live.stores(), live.journal, FixedDefended(), flow=none, since=REPLAY_START
    )
    now = REPLAY_START
    while now <= REPLAY_END + timedelta(seconds=10):
        runner.tick(now)
        now += timedelta(seconds=10)
    assert replayed.lines(setup=None) == live.lines(setup=None)
    assert replayed.lines("shadow entry")
    cut = datetime(2026, 12, 20, 3, 30, tzinfo=UTC)
    part = Case(tmp_path / "part", upto=cut)
    part.replay()
    upto = [r for r in replayed.lines(setup=None) if datetime.fromisoformat(r["time"]) <= cut]
    assert upto and upto == part.lines(setup=None)
    assert any(r["event"] == "shadow entry" for r in upto)


MISSED_TICKS = 5
"""Enough bot ticks for a restart's catch-up of the closes since the open trade's last line."""


def test_a_restart_takes_the_open_sweep_trade_back_and_journals_nothing_twice(
    tmp_path: Path,
) -> None:
    cut = datetime(2026, 12, 20, 3, 20, tzinfo=UTC)
    case = Case(tmp_path, upto=cut)
    first = case.replay()
    assert first.sweep_trade is not None
    lines = case.lines(setup=None)
    second = ShadowRunner(case.stores(), case.journal, FixedDefended(), flow=none)
    # the restart steps the closes it missed a few per tick (#290): the bot ticks on
    for _ in range(MISSED_TICKS):
        second.tick(cut + timedelta(seconds=3))
    assert second.last_30s == first.last_30s
    assert second.sweep_trade == first.sweep_trade
    assert case.lines(setup=None) == lines


def test_sweep_enabled_false_journals_no_sweep(tmp_path: Path) -> None:
    case = Case(tmp_path, upto=datetime(2026, 12, 20, 3, 30, tzinfo=UTC))
    case.replay(S.model_copy(update={"sweep_enabled": False}))
    assert case.lines() == []


def test_the_sweep_settings_are_checked() -> None:
    with pytest.raises(ValueError, match="sweep_steps"):
        DefendedSettings(sweep_steps=(0.5, 0.5, 0.5, 0.0, 0.0))
    with pytest.raises(ValueError, match="sweep_min_bp"):
        DefendedSettings(sweep_min_bp=80.0)
    assert S.sweep_min_stop_bp == 25.0 and S.sweep_fees_in_r and S.sweep_reclaim_candles == 2


# --- the monitor and the analyst ------------------------------------------------------------------


def test_the_monitor_serves_the_sweep_signal_and_trade(tmp_path: Path) -> None:
    case = Case(tmp_path)
    case.replay()
    now = case.c30[-1].end
    service = MarketService(
        Market("BTC", candles(20, end=now), started=now), quiet, clock=Clock(now),
        trades=TradeJournal(tmp_path, "BTC"),
    )  # fmt: skip
    body = schema.ShadowDay.model_validate(
        TestClient(create_app(service)).get("/api/shadow", params={"date": "2026-12-20"}).json()
    )
    sweeps = [s for s in body.signals if s.setup == "sweep reclaim"]
    first = sweeps[0]
    assert first.status == "entered" and first.sweep is not None
    assert first.sweep.types == ["day extreme"] and first.sweep.sweep_low == sweep_case.SWEEP_LOW
    assert first.rejection_start == sweep_case.SWEEP_AT and first.test_times == [
        sweep_case.SWEEP_AT
    ]
    [trade] = [t for t in body.trades if t.id == first.id]
    assert trade.setup == "sweep reclaim" and trade.status == "closed"
    assert trade.exits[0].label == "exit 1" and trade.result_r is not None
    assert all(s.sweep is None for s in body.signals if s.setup == "defended level")


def test_the_analyst_reads_the_sweep_trades_by_its_contract(tmp_path: Path) -> None:
    case = Case(tmp_path)
    case.replay()
    trades = [t for t in read_trades(tmp_path, "BTC", CASE_DAY, CASE_DAY) if t.setup == sweep.SETUP]
    assert trades and all(t.source == "shadow" for t in trades)
    exits = [e for e in case.lines("shadow exit") if e["id"] == trades[0].trade_id]
    assert trades[0].r == pytest.approx(sum(e["r"] for e in exits), abs=1e-4)


# --- no order path (the #178 proofs, extended) ----------------------------------------------------


def test_the_bot_runs_the_sweep_shadow_and_sends_no_order(tmp_path: Path) -> None:
    """The bot's loop with its shadow runner over the owner's morning (no walls stored, so the
    playbook decides nothing): the sweep is journaled, entered and exited, and the fake exchange
    receives no order of any kind."""
    case = Case(tmp_path, upto=datetime(2026, 12, 20, 4, 30, tzinfo=UTC), walls=False)
    fake = FakeDeribit()
    start = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)

    async def scenario() -> None:
        client = DeribitOrderClient(
            SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", INSTRUMENT,
            connect=fake.connect, run="1220030000", request_timeout=1.0,
        )  # fmt: skip
        shadow = ShadowRunner(case.stores(), case.journal, FixedDefended(), flow=none, since=start)
        bot = Bot(client, case.stores(), case.journal, Control(tmp_path, "BTC"), shadow=shadow)
        fake.now_ms = int(start.timestamp() * 1000)
        await bot.start(start)
        for candle in [c for c in case.c30 if c.start >= start]:
            now = candle.end + timedelta(seconds=2, milliseconds=200)
            fake.now_ms = int(now.timestamp() * 1000)
            await bot.tick(now)
        await client.close()

    asyncio.run(asyncio.wait_for(scenario(), timeout=120))
    assert case.lines("shadow entry") and case.lines("shadow exit")
    for method in ("private/buy", "private/sell", "private/edit", "private/cancel",
                   "private/cancel_all", "private/close_position"):  # fmt: skip
        assert fake.called(method) == [], method


def test_the_sweep_modules_cannot_reach_an_order_client() -> None:
    """Importing the sweep detector, the ladder, the runner and the monitor's reader loads no
    execution module (the order client)."""
    code = (
        "import sys\n"
        "import agentic_daytrade_lab.shadow.sweep, agentic_daytrade_lab.shadow.ladder\n"
        "import agentic_daytrade_lab.shadow.runner, agentic_daytrade_lab.monitor.shadow\n"
        "bad = [m for m in sys.modules if m.startswith('agentic_daytrade_lab.execution')\n"
        "       or m in ('agentic_daytrade_lab.trading.entry_orders',\n"
        "                'agentic_daytrade_lab.trading.exit_orders')]\n"
        "assert not bad, bad\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
