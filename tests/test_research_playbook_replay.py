"""#198: the bot's own playbook replayed on hand-made bars and walls: a decision only once the
walls row exists, the bot's entry and stop, P&L on the inverse contract, the flow gate."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research.playbook_replay import (
    HourlyWalls,
    Replay,
    ReplayConfig,
    RepricedWalls,
    Series,
    dvol_at_midnight,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.research.walls_history import Chain
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig
from tests.research_bars import START, bars

WALL = 45_500.0
HALF = WALL * 0.002  # a Monday: a normal day, ± 0.20 %
DVOL_T = np.array([int(START.timestamp()) - 3600], dtype=np.int64)  # 23:00 the day before
DVOL = np.array([50.0])  # the 10 % band


def walls_row(at: datetime, regime: str = POSITIVE) -> WallRow:
    put = RankedWall(1, WALL, WALL - HALF, WALL + HALF)
    call = RankedWall(1, 46_500.0, 46_500.0 * 0.998, 46_500.0 * 1.002)
    return WallRow(
        time=at, asset="BTC", spot=45_700.0, expiry=at + timedelta(hours=20),
        call_wall=call.strike, put_wall=put.strike, call_low=call.low, call_high=call.high,
        put_low=put.low, put_high=put.high, flip=45_000.0, regime=regime, score=1.0,
        call_walls=[call], put_walls=[put], day_type="normal", half_width_pct=0.2,
    )  # fmt: skip


def scenario(buy_share: float | None = None) -> Bars:
    """2 h flat at 45,700, a 5-minute dip into the put range (close 45,550), 5 minutes there,
    then a rise to 46,150 and flat: a buy at the put range that runs to its exits."""
    rows: list[tuple[float, float, float, float, float]] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    rows += [(price, price + 1, price - 1, price, 1.0)] * 10
    for _ in range(60):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    buy = None if buy_share is None else [buy_share] * len(rows)
    return bars(rows, buy=buy)


def series_of(b: Bars) -> Series:
    return Series.of(b, np.isfinite(b.buy))


def run(
    b: Bars, walls_at: datetime, regime: str = POSITIVE, config: ReplayConfig | None = None
) -> ReplayRun:
    s = series_of(b)
    source = HourlyWalls([walls_row(walls_at, regime)], timedelta(hours=6))
    return Replay(s, source, DVOL_T, DVOL, config).run()


DIP_CLOSE = START + timedelta(minutes=125)  # the 5-minute candle 02:00-02:05 closes at 45,550


BEFORE_262 = ReplayConfig(averages_pullbacks=False)
"""The rules before PRD v3.30 (#262): a long's averages below the price were still exits."""


def test_a_buy_at_the_put_range_with_the_bots_entry_stop_and_exits() -> None:
    out = run(scenario(), START, config=BEFORE_262)
    trades = out.filled
    assert trades, "the dip into the put range is a look-to-buy"
    t = trades[0]
    assert t.direction == "buy" and t.decided_at == DIP_CLOSE
    assert t.rule == "close inside" and t.rank == 1 and t.regime == POSITIVE
    first = t.entries[0]
    assert first.time > t.decided_at  # never filled on or before its decision's close
    assert first.price == pytest.approx(45_550.5)  # the stop at the last close + one tick
    # no 5-minute swing low below the close: the stop is the edge, the bottom - one half-width
    assert t.stop == pytest.approx(np.floor((WALL - 2 * HALF) / 0.5) * 0.5)
    assert 1 in t.steps  # the rise takes the exits
    # P&L on the inverse contract, fee by fee
    avg = t.average_entry
    assert avg is not None
    pnl = 0.0
    for f in t.fills:
        if f.kind == "entry":
            pnl -= 0.0005 * f.usd / f.price
    for f in t.fills:
        if f.kind != "entry":
            fee = (0.0 if f.kind in ("step 1", "step 2", "step 3") else 0.0005) * f.usd / f.price
            entry = next(e.price for e in t.entries)  # one slice here
            pnl += f.usd * (1 / entry - 1 / f.price) - fee
    if len(t.entries) == 1:
        assert t.pnl_btc == pytest.approx(pnl, rel=1e-9)
    assert t.pnl_btc > 0 and t.r(ConstitutionConfig()) > 0
    day = out.days[0]
    assert day.b_usd == pytest.approx(round(0.10 * 22_979 / 0.0309))  # C1: DVOL 50, 10 %
    assert day.pnl_btc == pytest.approx(sum(x.pnl_btc for x in out.trades), abs=1e-12)


def test_no_decision_before_the_walls_row_exists() -> None:
    late = DIP_CLOSE + timedelta(minutes=1)  # the row is stamped after the dip's close
    out = run(scenario(), late)
    assert all(d.time >= late for d in out.decisions)
    assert not [t for t in out.trades if t.decided_at < late]


def test_negative_gamma_takes_no_buy_at_the_put_range() -> None:
    out = run(scenario(), START, NEGATIVE)
    assert not [
        d for d in out.decisions if d.action == "look to buy" and d.rule != "trend continuation"
    ]


def test_the_flow_gate_blocks_a_buy_against_selling() -> None:
    selling = scenario(buy_share=0.1)  # 10 % of each bar's volume is bought, 90 % sold
    gated = run(selling, START, config=ReplayConfig(continuation=False))
    assert not gated.filled
    assert [d for d in gated.decisions if d.time == DIP_CLOSE and d.opened]
    open_gate = run(selling, START, config=ReplayConfig(gate=False, continuation=False))
    assert open_gate.filled and open_gate.filled[0].decided_at == DIP_CLOSE


def test_a_variant_that_drops_rank_1_trades_nothing_here() -> None:
    out = run(scenario(), START, config=ReplayConfig(ranks=(2, 3)))
    assert not out.filled


def test_repriced_walls_read_no_chain_after_now() -> None:
    b = scenario()
    s = series_of(b)
    later = START + timedelta(hours=3)
    rows = tuple(
        {"instrument_name": f"BTC-15DEC26-{k}-{'P' if k < 45_700 else 'C'}",
         "open_interest": 100.0, "mark_iv": 50.0, "underlying_price": 45_700.0}
        for k in (44_000, 45_000, 45_500, 46_000, 46_500)
    )  # fmt: skip
    chain = Chain(later, datetime(2026, 12, 15, 8, tzinfo=UTC), rows, 45_700.0)
    source = RepricedWalls([chain], s, set(), timedelta(minutes=90))
    for k in range(0, len(b), 10):
        now = datetime.fromtimestamp(int(b.t[k]) + 30, tz=UTC)
        row, fresh = source.row(k, now, float(b.c[k]), True)
        if now < later:
            assert row is None and not fresh
        else:
            assert row is not None and row.time == now
    out = Replay(s, source, DVOL_T, DVOL).run()
    assert all(d.time >= later for d in out.decisions)


def test_dvol_is_the_candle_closed_by_midnight() -> None:
    day = int(START.timestamp()) // 86400
    assert dvol_at_midnight(DVOL_T, DVOL, day) == 50.0
    t = np.array([int(START.timestamp())], dtype=np.int64)  # the 00:00-01:00 candle: not yet
    assert dvol_at_midnight(t, DVOL, day) is None


def breakout() -> Bars:
    """The dip into the put range, then a straight rise through its top: one slice, then the
    breakout add at the first 30 s close above the range."""
    rows: list[tuple[float, float, float, float, float]] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(80):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    return bars(rows)


def test_the_breakout_add_in_the_replay() -> None:
    # v3.35 (2026-12-27): the add is off by default; switched on, as #210 ran it
    out = run(breakout(), START, config=replace(BEFORE_262, breakout_add=True))
    [t] = out.filled
    assert t.add == "filled" and len(t.entries) == 2
    first, added = t.entries
    assert first.price == pytest.approx(45_550.5)
    assert added.price > t.range_high  # bought above the range: it buys strength
    exits_ = [f for f in t.fills if f.kind.startswith("step")]
    assert all(f.usd in (first.usd, added.usd) for f in exits_)  # one whole slice each


def test_todays_rules_still_replay_for_the_comparison() -> None:
    """`exits="steps_v3_23"`: the steps of a share of the position (15 % first), no add."""
    old = run(scenario(), START, config=ReplayConfig(exits="steps_v3_23"))
    [t, *_] = old.filled
    step1 = [f for f in t.fills if f.kind == "step 1"]
    assert step1 and sum(f.usd for f in step1) == pytest.approx(0.15 * t.filled_usd, abs=10)
    assert t.add == ""
    new = run(scenario(), START)
    assert all(f.usd in {e.usd for e in new.filled[0].entries}
               for f in new.filled[0].fills if f.kind.startswith("step"))  # fmt: skip


def test_the_exits_comparison_report() -> None:
    """#210's comparison renders both rule sets, the exits that filled and the add."""
    from agentic_daytrade_lab.research.exits_per_slice import render

    today = run(scenario(), START, config=ReplayConfig(exits="steps_v3_23"))
    per_slice = run(breakout(), START, config=replace(BEFORE_262, breakout_add=True))  # v3.35
    text, sidecar = render({"steps_v3_23": (today, today), "per_slice": (per_slice, per_slice)}, {})
    assert "One exit per slice vs today's exits" in text
    assert "**The breakout add**" in text and "fired on 1 trades" in text
    assert sidecar["breakout_add"]["no_limits"]["filled"] == 1
    assert sidecar["exits"]["today"]["by_exit"]["step 1"] == 1


# --- pullback slices (#222) ---------------------------------------------------------------------


def fire_pullbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every 5-minute close reads as a touch of EMA 9 with a rejection in a clear trend: the
    detector itself is tested in `tests/test_pullback.py`; here the replay's mechanics."""
    from agentic_daytrade_lab.trading import pullback

    def reading_at(ind, i, in_range, settings=None):  # type: ignore[no-untyped-def]
        c = ind.candles[i]
        return pullback.Reading(c.end, c.close - 2, c.close + 2, c.close - 20, c.close,
                                c.close - 10, c.close - 100, 5.0, 0, in_range,
                                70.0)  # fmt: skip  # v3.36: an RSI the table passes (>= 65)

    monkeypatch.setattr(pullback, "reading_at", reading_at)


def test_pullback_slices_in_the_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    off = run(breakout(), START)
    fire_pullbacks(monkeypatch)
    assert [t.pnl_btc for t in run(breakout(), START).filled] == [t.pnl_btc for t in off.filled]
    on = run(breakout(), START, config=ReplayConfig(pullback=True))
    [t, *_] = on.filled
    assert t.pb_signals >= 1 and t.pb_stops, "the rise fills pullback slices"
    labels = list(t.pb_stops)
    first = next(f for f in t.fills if f.label == labels[0] and f.kind == "entry")
    stop = t.pb_stops[labels[0]]
    assert first.price - stop >= first.price * 0.0025  # at least 25 bp from its fill
    assert len(t.entries) <= 5
    closed = [f for f in t.fills if f.label == labels[0] and f.kind != "entry"]
    assert sum(f.usd for f in closed) == pytest.approx(first.usd)  # one exit for its whole size

    from agentic_daytrade_lab.research.pullback_slices import pullback_results, render

    own = pullback_results(on.filled)
    assert len(own) == sum(len(x.pb_stops) for x in on.filled)
    text, sidecar = render({"today": (off, off), "pullback": (on, on)}, {})
    assert "Pullback slices vs today's rules" in text and "own result" in text
    assert sidecar["frequency"]["no_limits"]["filled"] == len(own)
