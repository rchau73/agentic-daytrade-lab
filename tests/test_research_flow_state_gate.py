"""#341: the flow state as the gate and the exit, replayed. Hand-made bars, tapes, recorder
files under tmp_path and a hand-made trade review; no network."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle, Side, Trade
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, WallStore
from agentic_daytrade_lab.monitor.schema import TradeEventData, TradeReview
from agentic_daytrade_lab.research import flow_state_gate as fsg
from agentic_daytrade_lab.research.flow_state_replay import seconds_from_trades
from agentic_daytrade_lab.research.playbook_replay import HourlyWalls, ReplayConfig
from agentic_daytrade_lab.trading.flow_state import Second
from tests.research_bars import START
from tests.test_research_playbook_replay import (
    DIP_CLOSE,
    DVOL,
    DVOL_T,
    scenario,
    series_of,
    walls_row,
)

S = timedelta(seconds=1)
CONFIG = ReplayConfig(continuation=False, dca="both")


def tape(n: int, buy: int, sell: int = fsg.CODE["neutral"], t0: datetime = START) -> fsg.StateTape:
    return fsg.StateTape(
        int(t0.timestamp()),
        np.full(n, buy, dtype=np.int8),
        np.full(n, sell, dtype=np.int8),
        np.zeros(n, dtype=bool),
        np.zeros(n, dtype=bool),
        np.full(n, 45_600.0),
    )


def inputs(buy_share: float = 0.9) -> fsg.Inputs:
    b = scenario(buy_share=buy_share)
    walls = HourlyWalls([walls_row(START)], timedelta(hours=6))
    end = datetime.fromtimestamp(int(b.t[-1]) + 30, tz=UTC)
    return fsg.Inputs(series_of(b), walls, DVOL_T, DVOL, START, end)


# --- the tape ----------------------------------------------------------------------------------


def test_the_tape_reads_the_bots_tracker_and_keeps_gaps_missing() -> None:
    """Buyers lifting the price for a minute read "for" a buy and "against" a sell; seconds not
    given stay missing."""
    seconds = [Second(START + k * S, 60_000.0, 5_000.0, 45_000.0 + 2.0 * k) for k in range(60)]
    t = fsg.tape_of(seconds, int(START.timestamp()), 70)
    assert t.code("buy", int(START.timestamp()) + 59) == fsg.FOR
    assert t.code("sell", int(START.timestamp()) + 59) == fsg.AGAINST
    assert t.code("buy", int(START.timestamp()) + 65) == fsg.NONE  # no row: missing
    assert t.code("buy", int(START.timestamp()) - 1) == fsg.NONE  # before the tape
    assert t.price_at(int(START.timestamp()) + 65) is None
    assert t.price_at(int(START.timestamp()) + 10) == 45_020.0
    first = t.first_against("sell", int(START.timestamp()), int(START.timestamp()) + 60)
    assert first is not None and first < int(START.timestamp()) + 60
    share = t.share("buy")
    assert share["missing"] == pytest.approx(1 - np.mean(t.buy != fsg.NONE)) and share["for"] > 0.5


def test_first_against_skips_spikes_and_reads_only_the_window(tmp_path: Path) -> None:
    t = tape(30, fsg.CODE["neutral"])
    t.buy[10] = t.buy[20] = fsg.AGAINST
    t.buy_spike[10] = True  # a spike stays "turning": never an exit
    t0 = t.t0
    assert t.first_against("buy", t0, t0 + 30) == t0 + 20
    assert t.first_against("buy", t0, t0 + 20) is None
    assert t.first_against("sell", t0, t0 + 30) is None
    t.save(tmp_path / "t.npz")
    back = fsg.StateTape.load(tmp_path / "t.npz")
    assert back.t0 == t0 and np.array_equal(back.buy, t.buy) and back.buy_spike[10]


# --- the recorder's files ----------------------------------------------------------------------


def flow_row(t: datetime, price: float) -> FlowRow:
    return FlowRow(
        t, 30_000.0, 10_000.0, 20_000.0, 0.0, 2, 0.0, 0.0, 0.0, None, 0, 0.0, True,
        price - 0.5, price + 0.5, (), (), (), (), 1.0, 2.0, 3.0, 4.0, 0.0, 0.0,
    )  # fmt: skip


def test_the_recorders_files_read_as_bars_walls_and_seconds(tmp_path: Path) -> None:
    day = datetime(2026, 12, 20, tzinfo=UTC)
    candles = [
        Candle(day + k * timedelta(seconds=30), timedelta(seconds=30), 100.0 + k, 101.0 + k,
               99.0 + k, 100.5 + k, 3.0, 1.0, 2)
        for k in range(4)
    ]  # fmt: skip
    CandleStore(tmp_path).write("BTC-PERPETUAL", candles)
    b = fsg.recorder_bars(tmp_path, day, day + timedelta(minutes=1, seconds=30))
    assert list(b.t) == [int((day + k * timedelta(seconds=30)).timestamp()) for k in range(3)]
    assert b.v[0] == 4.0 and b.buy[0] == 3.0 and b.sell[0] == 1.0 and b.has_aggressor
    warm = fsg.recorder_bars(tmp_path, day, day + timedelta(minutes=2))
    joined = fsg.joined(warm.slice(0, 2), b.slice(1, 3))
    assert list(joined.t) == list(b.t)  # the warm bars up to the recorder's first candle
    WallStore(tmp_path).write_day("BTC", day.date(), [walls_row(day), walls_row(day + S * 60)])
    rows = fsg.walls_rows(tmp_path, day, day + timedelta(hours=1))
    assert [r.time for r in rows] == [day, day + S * 60]
    FlowStore(tmp_path).write_features("BTC-PERPETUAL", [flow_row(day + k * S, 100.0)
                                                         for k in range(5)])  # fmt: skip
    with_dom = list(fsg.recorded_seconds(tmp_path, day, day + 5 * S))
    tape_only = list(fsg.recorded_seconds(tmp_path, day, day + 5 * S, dom=False))
    assert len(with_dom) == 5 and with_dom[0].book is not None and with_dom[0].price == 100.0
    assert all(s.book is None for s in tape_only) and tape_only[0].buy_usd == 30_000.0


# --- the replay --------------------------------------------------------------------------------


def run(variant: fsg.Variant, t: fsg.StateTape | None) -> fsg.Result:
    run_, against = fsg.run_variant(inputs(), variant, t, CONFIG)
    return fsg.Result(variant, run_, against)


def test_the_baseline_trades_and_the_ratio_is_the_variants() -> None:
    l12 = run(fsg.Variant("L12"), None)
    assert l12.trades and l12.trades[0].decided_at == DIP_CLOSE
    rep = fsg.FlowStateReplay(inputs(), fsg.VARIANTS[0], None, CONFIG)  # L: 1.0
    assert rep.entry_settings.gate_min_ratio == 1.0
    assert fsg.FlowStateReplay(inputs(), fsg.Variant("L12"), None, CONFIG).entry_settings \
        .gate_min_ratio == 1.2  # fmt: skip
    with pytest.raises(ValueError, match="give a tape"):
        fsg.FlowStateReplay(inputs(), fsg.Variant("G", gate="state"), None, CONFIG)


def test_g_enters_only_while_the_state_is_for() -> None:
    n = 1200 * 30
    neutral = run(fsg.Variant("G", gate="state"), tape(n, fsg.CODE["neutral"]))
    assert not neutral.trades  # the gate went, the state did not: no slice
    missing = run(fsg.Variant("G", gate="state"), tape(n, fsg.NONE))
    assert not missing.trades  # no reading is no-go, never a guess
    for_us = run(fsg.Variant("G", gate="state"), tape(n, fsg.FOR))
    assert for_us.trades and for_us.trades[0].decided_at == DIP_CLOSE


def test_x_closes_the_whole_trade_on_a_confirmed_against() -> None:
    n = 1200 * 30
    base = run(fsg.Variant("L12"), None).trades[0]
    t = tape(n, fsg.CODE["neutral"])
    second = int(base.entries[0].time.timestamp()) + 60 - t.t0  # a minute after the first fill
    t.buy[second:] = fsg.AGAINST
    x = run(fsg.Variant("X", exit_against=True), t)
    trade = x.trades[0]
    assert trade.ended == fsg.AGAINST_EXIT
    assert [f.kind for f in trade.fills if f.kind == "close"]
    hit = x.against[trade.number]
    assert hit.seen == datetime.fromtimestamp(t.t0 + second + 1, tz=UTC)
    assert hit.filled >= hit.seen and hit.seen_price == 45_600.0 and hit.slices >= 1
    assert trade.closed_at is not None and trade.closed_at <= base.closed_at  # type: ignore[operator]
    spiked = tape(n, fsg.CODE["neutral"])
    spiked.buy[second:] = fsg.AGAINST
    spiked.buy_spike[second:] = True
    held = run(fsg.Variant("X", exit_against=True), spiked)
    assert held.trades[0].ended != fsg.AGAINST_EXIT and not held.against  # a spike: held
    lag = fsg.lag_bp(x)
    assert lag is not None and np.isfinite(lag)


def test_the_figures() -> None:
    assert fsg.max_drawdown([1.0, -2.0, 0.5, -1.0, 3.0]) == pytest.approx(2.5)
    assert fsg.max_drawdown([-1.0, -1.0]) == pytest.approx(2.0)  # the peak starts at 0
    r = run(fsg.Variant("L12"), None)
    f = fsg.figures(r.run.trades, fsg.day_b(r.run))
    assert f.n == len(r.trades) and f.slices >= 1 and 0 <= f.at5 <= 1
    assert f.net_btc == pytest.approx(sum(t.pnl_btc for t in r.trades))
    assert fsg.figures([], fsg.day_b(r.run)).n == 0
    text, sidecar = fsg.render([r], {"dom": tape(10, fsg.FOR)}, START, START + S * 10)
    assert "| L12 | 1 |" in text and "### Out of sample" in text and "Asia 00-08" in text
    assert sidecar["variants"]["L12"]["All"]["n"] == 1


# --- the live trades ---------------------------------------------------------------------------

T0 = datetime(2026, 12, 27, 9, 19, tzinfo=UTC)


def event(kind: str, t: datetime, price: float, label: str, amount: float | None) -> TradeEventData:
    return TradeEventData(kind=kind, time=t, price=price, side="sell", label=label,  # type: ignore[arg-type]
                          trade_id="1", amount=amount, stops=[], reason=None)  # fmt: skip


def short_review() -> TradeReview:
    fills = [T0 + timedelta(seconds=150), T0 + timedelta(seconds=200)]
    closed = T0 + timedelta(seconds=300)
    return TradeReview(
        asset="BTC", trade_id="1", found=True, side="sell", mode="counted", rule="rejection",
        reason=None, decided_at=T0 + timedelta(seconds=120), first_fill=fills[0],
        last_fill=closed, closed_at=closed,
        events=[event("entry", fills[0], 49_800.0, "E1", 7_790.0),
                event("entry", fills[1], 49_820.0, "E2", 7_790.0),
                event("exit", closed, 49_872.5, "Stop", 15_580.0)],
        targets=[], days_read=["2026-12-27"], as_of=closed,
    )  # fmt: skip


def rising_against_the_short() -> list[Second]:
    """Sellers ahead for 170 s (the price flat), then buyers lifting it 0.5 a second: against
    a short."""
    out = []
    seq = 1
    for k in range(330):
        t = T0 + k * S
        if k < 170:
            buys, sells, price = 20_000.0, 40_000.0, 49_800.0
        else:
            buys, sells, price = 60_000.0, 5_000.0, 49_800.0 + 0.5 * (k - 169)
        out += [Trade(t, price, buys, Side.BUY, seq=seq), Trade(t, price, sells, Side.SELL,
                                                               seq=seq + 1)]  # fmt: skip
        seq += 2
    return seconds_from_trades(out, T0, T0 + 330 * S)


def test_the_live_whatif_keeps_its_fills_and_closes_on_against() -> None:
    w = fsg.live_whatif(short_review(), rising_against_the_short())
    assert w.kept["L"] == 2 and w.exit_price == 49_872.5
    assert w.against_at is not None and T0 + 170 * S < w.against_at < T0 + 200 * S
    assert w.slices[0].ratio == pytest.approx(2.0) and w.slices[1].ratio is not None
    assert w.slices[1].ratio < 1.2  # E2 against the buyers: the 1.2 gate drops it
    assert w.kept["L12"] == 1 and w.kept["X"] == 1  # X closes E1 at the "against"
    assert w.against_price is not None
    loss_l12, loss_x = w.pnl_btc["L12"], w.pnl_btc["X"]
    assert loss_l12 is not None and loss_x is not None and loss_x > loss_l12
    assert w.kept["G"] == 0 and w.pnl_btc["G"] == 0.0  # neither fill read "for" a short
    lines, side = fsg.live_trades(["1"], lambda _t: short_review(),
                                  lambda a, b: rising_against_the_short(),
                                  lambda t: t.strftime("%H:%M:%S"))  # fmt: skip
    assert any("**Trade 1** (short)" in x for x in lines)
    assert side["1"]["kept"]["X"] == 1
