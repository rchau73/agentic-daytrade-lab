"""The range edge as the first target for pullback entries, in shadow (PRD v3.43, #361).

Trade 5994751 (27-28/12): a sell entered on a continuation pullback, 5 slices around 48,639,
stop 48,776.5, entry range 48,354.5-48,645.5, the live exits at the next put range
(48,144 / 48,000 / 47,856 ...). The shadow is the same trade with its first exit at the range's
bottom. No network: the stores in `tmp_path`, the fake exchange of `tests/fake_deribit.py`.
"""

import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.monitor.shadow import ShadowReader
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.first_exit_edge import EdgeShadow, EdgeShadowSettings
from agentic_daytrade_lab.shadow.first_exit_edge_live import EdgeExitShadow
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build

THIRTY = timedelta(seconds=30)
T = datetime(2026, 12, 27, 23, 0, tzinfo=UTC)  # a 5-minute close: the shadow starts on it
DAY = T.date()
STOP = 48_776.5
RANGE = (48_354.5, 48_645.5)
PUTS = [(47_356.0, 47_644.0), (47_856.0, 48_144.0), RANGE]
FILLS = (48_600.0, 48_620.0, 48_640.0, 48_660.0, 48_677.5)
SLICE = 10_000.0
LIVE = exits.ExitSettings()
MINE = fe.shadow_rules(LIVE)


def live_position(**changes: Any) -> exits.Position:
    slices = tuple(
        exits.Slice(f"adl-r-5994751-{i}", p, SLICE, SLICE, STOP)
        for i, p in enumerate(FILLS, start=1)
    )
    p = exits.Position(side="short", slices=slices, entry_range=RANGE)
    p = exits.aim(p, PUTS, RANGE, 48_600.0)
    return replace(p, **changes)


def market(at: datetime = T, close: float = 48_600.0) -> exits.Market5m:
    """EMA 9, SMA 20 and VWAP above the short's entry: on the trend side, pullbacks, no exit."""
    return exits.Market5m(at, close, 48_700.0, 48_720.0, 48_750.0, None, 60.0)


def bar(end: datetime, low: float, high: float, close: float, o: float | None = None) -> Candle:
    o = close if o is None else o
    return Candle(end - THIRTY, THIRTY, o, high, low, close, 1.0, 1.0, 3)


def shadow_of(position: exits.Position) -> EdgeShadow:
    f = EdgeShadow(
        5994751,
        "short",
        T - timedelta(minutes=5),
        T,
        exits.Position(side="short", slices=(), entry_range=RANGE),
    )
    f.join(position, LIVE.taker_fee)
    return f


def run(f: EdgeShadow, bars: list[Candle], m: exits.Market5m) -> list[fe.Line]:
    lines: list[fe.Line] = []
    recent: list[Candle] = []
    for n, b in enumerate(bars):
        recent.append(b)
        lines += f.bar(b, m, PUTS, recent[-3:], MINE, fills=n > 0)
    return lines


def test_the_live_first_exit_is_far_and_the_shadow_s_is_the_range_bottom() -> None:
    p = live_position()
    assert p.x5 == (47_856.0, 48_144.0)
    live = exits.resting_exits(p, market(), LIVE)
    assert [o.price for o in live] == [48_144.0, 48_000.0, 47_856.0, 47_644.0]  # 5th: the runner
    f = shadow_of(p)
    line = f.plan(market(), MINE, p, LIVE)
    assert line is not None
    _, fields = line
    # limit_price rounds a short's buy down to the tick: 48,354.5 is on it already
    assert (fields["first_exit"], fields["first_exit_levels"]) == (48_354.5, ["EDGE"])
    assert fields["live_first_exit"] == 48_144.0
    assert "EDGE 48,354.5" in fields["reason"] and "X5-edge 48,144.0" in fields["reason"]
    assert f.plan(market(), MINE, p, LIVE) is None  # unchanged: no second line


def test_on_5994751_s_own_path_the_edge_does_not_fill() -> None:
    """The price reached 48,414.5, about 60 points above the range bottom: the shadow's first
    exit (one tick through 48,354.5 needed) does not fill either; both stay at full risk."""
    f = shadow_of(live_position())
    m = market()
    path = [bar(T, 48_590.0, 48_610.0, 48_600.0)]
    path += [bar(T + k * THIRTY, 48_414.5 + 20 * (k == 1), 48_560.0, 48_450.0) for k in (1, 2)]
    path += [bar(T + 3 * THIRTY, 48_440.0, 48_700.0, 48_690.0)]
    lines = run(f, path, m)
    assert not [x for x in lines if x[0] == fe.EXIT]
    assert f.first_filled_at is None and f.break_even_at is None
    assert {s.stop for s in f.position.open_slices} == {STOP}


def test_a_deeper_dip_fills_the_edge_and_the_stop_goes_to_break_even() -> None:
    """The same trade, the price one tick through 48,354.5: the shadow's first exit fills at the
    range bottom (maker), its other stops move to the break-even that pays the fees; the live
    exits (48,144 ...) do not fill and the live stop stays at 48,776.5. Back up, the shadow is
    stopped at break-even with a small gain on the four slices."""
    live = live_position()
    f = shadow_of(live)
    m = market()
    dip = bar(T + THIRTY, 48_350.0, 48_600.0, 48_380.0)
    lines = run(f, [bar(T, 48_590.0, 48_610.0, 48_600.0), dip], m)
    [(_, first)] = [x for x in lines if x[0] == fe.EXIT]
    assert (first["exit"], first["price"], first["levels"]) == ("first exit", 48_354.5, ["EDGE"])
    assert first["fee_btc"] == 0.0 and first["pnl_btc"] > 0 and first["final"] is False
    assert first["fraction"] == 0.2
    assert f.first_filled_at == dip.end and f.first_fill_price == 48_354.5
    be = exits.break_even_stop(f.position, MINE)
    assert f.break_even_at == dip.end
    assert {s.stop for s in f.position.open_slices} == {be} and be < 48_639.4
    [(_, moved)] = [x for x in lines if x[0] == fe.UPDATE and "break_even" in x[1]]
    assert moved["break_even"] == be
    # the live trade on the same bar: no exit fills, its stop stays at full risk
    d = exits.on_touch(live, m, dip.low + 0.5, dip.end, LIVE, last=48_600.0)
    assert not d.steps and {s.stop for s in d.position.open_slices} == {STOP}
    # the price comes back: the shadow's four slices stop at break-even, the trade ends
    back = bar(T + 2 * THIRTY, 48_380.0, be + 10, be + 5, o=48_400.0)
    lines = f.bar(back, m, PUTS, [dip, back], MINE)
    [(_, last)] = [x for x in lines if x[0] == fe.EXIT]
    assert last["exit"] == "break-even" and last["price"] == be + 0.5 and last["final"] is True
    assert last["fraction"] == 0.8 and last["pnl_btc"] > 0
    assert f.done and last["result_btc"] == pytest.approx(f.realised_btc - f.entry_fees_btc)
    assert last["result_btc"] > 0 and last["fees_btc"] > f.entry_fees_btc > 0


def test_a_live_close_all_closes_the_shadow_too() -> None:
    f = shadow_of(live_position())
    b = bar(T + THIRTY, 48_500.0, 48_600.0, 48_550.0)
    [(_, line)] = f.live_closes({"adl-r-close-1": "C3: the day's loss"}, {}, b, LIVE)
    assert (line["exit"], line["price"], line["final"]) == ("live close", 48_550.5, True)
    assert "C3" in line["note"] and f.done
    assert f.live_closes({"adl-r-close-1": "again"}, {}, b, LIVE) == []


def test_a_slice_filled_after_the_shadow_s_first_exit_is_left_out() -> None:
    p = live_position()
    four = replace(p, slices=p.slices[:4])
    f = shadow_of(four)
    f.position = replace(f.position, steps_taken=1)
    joined, left = f.join(p, LIVE.taker_fee)
    assert (joined, left) == ([], ["adl-r-5994751-5"])
    assert len(f.position.slices) == 4


# --- the live shadow: stores and the journal ------------------------------------------------------


class _Trade:
    def __init__(self, number: int, continuation: bool) -> None:
        self.trade = number
        self.build = Build(
            number,
            "sell",
            T - timedelta(minutes=5),
            *RANGE,
            None,
            continuation=continuation,
            fixed_stop=STOP,
        )
        self.closes: dict[str, str] = {}
        self.stop_closed: dict[str, str] = {}

    @property
    def side(self) -> exits.Side:
        return "short"


def _walls(at: datetime) -> WallRow:
    ranked = [
        RankedWall(rank=i + 1, strike=(lo + hi) / 2, low=lo, high=hi)
        for i, (lo, hi) in enumerate(reversed(PUTS))
    ]
    return WallRow(
        at,
        "BTC",
        48_600.0,
        None,
        49_500.0,
        ranked[0].strike,
        49_400.0,
        49_600.0,
        RANGE[0],
        RANGE[1],
        None,
        None,
        None,
        put_walls=ranked,
    )


def live_shadow(root: Path, settings: EdgeShadowSettings | None = None) -> EdgeExitShadow:
    WallStore(root).append(_walls(T - timedelta(minutes=10)))
    shadow = EdgeExitShadow(
        Stores(root, "BTC", "BTC-PERPETUAL"),
        BotJournal(root, "BTC"),
        settings or EdgeShadowSettings(),
    )
    shadow._read_market = lambda now: market()  # type: ignore[method-assign]
    return shadow


def lines_of(root: Path) -> list[dict[str, Any]]:
    return [r for r in BotJournal(root, "BTC").lines(DAY) if r.get("setup") == fe.SETUP]


def test_a_trade_not_entered_on_a_pullback_gets_no_shadow(tmp_path: Path) -> None:
    shadow = live_shadow(tmp_path)
    trade = _Trade(5994751, continuation=False)
    for k in range(3):
        shadow.on_close(bar(T + k * THIRTY, 48_350.0, 48_610.0, 48_600.0), trade, live_position())
    assert lines_of(tmp_path) == [] and not shadow.followed


def test_the_live_shadow_journals_beside_the_live_trade_and_the_monitor_shows_it(
    tmp_path: Path,
) -> None:
    shadow = live_shadow(tmp_path)
    trade = _Trade(5994751, continuation=True)
    p = live_position()
    shadow.on_close(bar(T, 48_590.0, 48_610.0, 48_600.0), trade, p, LIVE)
    shadow.on_close(bar(T + THIRTY, 48_350.0, 48_600.0, 48_380.0), trade, p, LIVE)
    lines = lines_of(tmp_path)
    assert [r["event"] for r in lines][:2] == ["shadow entry", "shadow update"]
    assert all(r["shadow"] is True and r["trade"] == "E-5994751" for r in lines)
    assert all(r["live_trade"] == 5994751 for r in lines)
    assert lines[1]["first_exit"] == 48_354.5 and lines[1]["live_first_exit"] == 48_144.0
    exits_ = [r for r in lines if r["event"] == "shadow exit"]
    assert [(r["exit"], r["price"]) for r in exits_] == [("first exit", 48_354.5)]
    shown = ShadowReader(tmp_path, "BTC").day(DAY, T + timedelta(minutes=5))
    [card] = shown.trades
    assert card.setup == "edge first exit" and card.side == "sell" and card.status == "open"
    assert card.live_trade == 5994751 and card.first_exit_fill == 48_354.5
    assert card.first_exit_at == T + THIRTY and card.break_even_at == T + THIRTY
    assert card.live_first_exit == 48_144.0
    assert [e.label for e in card.exits] == ["first exit"]
    assert card.stop < STOP  # at break-even, the live's still at 48,776.5


def test_a_restart_takes_the_shadow_back_from_its_last_line(tmp_path: Path) -> None:
    trade = _Trade(5994751, continuation=True)
    p = live_position()
    first = live_shadow(tmp_path)
    first.on_close(bar(T, 48_590.0, 48_610.0, 48_600.0), trade, p, LIVE)
    first.on_close(bar(T + THIRTY, 48_350.0, 48_600.0, 48_380.0), trade, p, LIVE)
    be = first.followed[5994751].position.open_slices[0].stop
    # the bot restarts: a new shadow, the same journal, the live trade taken over again
    again = live_shadow(tmp_path)
    again.on_close(bar(T + 2 * THIRTY, 48_370.0, 48_420.0, 48_400.0), _Trade(5994751, True), p)
    f = again.followed[5994751]
    assert f.resumed and f.first_filled_at == T + THIRTY and f.position.steps_taken == 1
    assert {s.stop for s in f.position.open_slices} == {be}
    resumed = [r for r in lines_of(tmp_path) if r.get("resumed") is True]
    assert [r["event"] for r in resumed] == ["shadow update"]
    # the monitor keeps one card, its exit kept across the restart
    [card] = ShadowReader(tmp_path, "BTC").day(DAY, T + timedelta(minutes=5)).trades
    assert [e.label for e in card.exits] == ["first exit"]
    # back to break-even: stopped, the shadow ends; the live trade goes on, followed no more
    again.on_close(bar(T + 3 * THIRTY, 48_400.0, be + 10, be + 5), _Trade(5994751, True), p)
    assert not again.followed
    [card] = ShadowReader(tmp_path, "BTC").day(DAY, T + timedelta(minutes=5)).trades
    assert card.status == "closed" and [e.label for e in card.exits][-1] == "break-even"
    assert card.result_btc is not None and card.result_btc > 0


def test_switched_off_it_writes_nothing(tmp_path: Path) -> None:
    shadow = live_shadow(tmp_path, EdgeShadowSettings(enabled=False))
    trade = _Trade(5994751, continuation=True)
    shadow.tick(T + timedelta(seconds=2), trade, live_position, LIVE)
    assert lines_of(tmp_path) == []


def test_the_bot_setting_is_on_by_default() -> None:
    from agentic_daytrade_lab.config import Settings

    assert Settings.model_fields["edge_exit_shadow"].default is True


def test_the_edge_shadow_cannot_reach_an_order_client() -> None:
    code = (
        "import sys, inspect\n"
        "import agentic_daytrade_lab.shadow.first_exit_edge_live as f\n"
        "bad = [m for m in sys.modules if m.startswith('agentic_daytrade_lab.execution')\n"
        "       or m.startswith('agentic_daytrade_lab.research')\n"
        "       or m in ('agentic_daytrade_lab.trading.entry_orders',\n"
        "                'agentic_daytrade_lab.trading.exit_orders')]\n"
        "assert not bad, bad\n"
        "params = list(inspect.signature(f.EdgeExitShadow).parameters)\n"
        "assert params == ['stores', 'journal', 'settings', 'swing_fractal'], params\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_monitor_s_schema_names_the_setup_and_every_exit_label() -> None:
    from typing import get_args

    from agentic_daytrade_lab.monitor import schema

    labels = (
        fe.FIRST,
        fe.LATER,
        fe.STOP,
        fe.BREAK_EVEN,
        fe.X5_SIGNAL,
        fe.RUNNER_EXIT,
        fe.LIVE_CLOSE,
    )
    assert set(labels) <= set(get_args(schema.ShadowExitLabel))
    assert fe.SETUP in get_args(schema.ShadowSetup)
