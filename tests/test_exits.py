"""Exits (#108, #130, #210; PRD v3.24 E4 §4-§7): one test per Gherkin scenario of #210, named
after it, then the fees on the inverse contract, the break-even stop that pays them, shorts
mirrored, the merge rule, the runner's trail only on impulsive candles, X5's 30-second
exception, the journal and the order adapter.

The exits rest on the exchange and fill on touch (#130): `touch` plays the price trading up to
a 5-minute close, every resting exit it reaches filling at its limit. The resting orders on the
fake exchange: tests/test_exits_on_touch.py; the bot: tests/test_bot.py.

A long of 1,000 USD slices filled at 40,000 with stops at 39,800 unless a test says otherwise;
the call wall ranges 43,450-44,550 (X5, its order at the top, 44,550) and 45,450-46,550 (the
runner's). Taker 0.05 % a side: a first exit closing one slice pays the round trip of every
slice entered at 40,040.02 (1 slice), 40,080.08 (2), 40,120.18 (3), 40,200.50 (5).
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.trading import journal
from agentic_daytrade_lab.trading.exit_orders import MoveStop, Reduce, calls, execute
from agentic_daytrade_lab.trading.exits import (
    X5,
    ExitDecision,
    ExitSettings,
    Instrument,
    Market5m,
    Position,
    Side,
    Slice,
    aim,
    break_even_stop,
    breakout_add,
    is_impulsive,
    journal_lines,
    market_5m,
    on_close_5m,
    on_close_30s,
    on_exit_fill,
    on_touch,
    pays_fees,
    resting_exits,
    round_trip_fees,
    slice_gain,
    wall_ranges,
    x5_range,
)


@pytest.fixture(autouse=True)
def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
    """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
    (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
    scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
    from agentic_daytrade_lab.trading import exits as _exits

    monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)


T0 = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
CALL_RANGES = [(43_450.0, 44_550.0), (45_450.0, 46_550.0)]
PUT_RANGES = [(33_455.0, 34_545.0), (35_455.0, 36_545.0), (37_450.0, 38_550.0)]
PUT = (39_900.0, 40_100.0)  # the long's own range (a put range)
FEE = 0.0005
BE_LONG = 40_060.5  # 40,000 x 1.0005 / 0.999 = 40,060.06, up to the tick
BE_SHORT = 43_934.0  # 44,000 x 0.9995 / 1.001 = 43,934.07, down to the tick
V3_34 = ExitSettings(
    exit_fee="taker",
    fee_scope="trade",
    first_exit_min_profit=0.0,
    first_exit_levels=(),
    breakout_add=True,
    wall_ladder=False,
)
"""The first exit and the breakout add before PRD v3.35 (2026-12-27): the whole trade's taker
fees, the ladder alone, the add on, the last exits at X5 (before v3.42). The defaults are
v3.35's since; the replay keeps this."""


def label(i: int) -> str:
    return f"adl-run-1-{i}"


def position(
    n: int = 5,
    side: Side = "long",
    size: float = 1_000.0,
    price: float | None = None,
    stop: float | None = None,
    ranges: list[tuple[float, float]] | None = None,
) -> Position:
    """`n` slices, aimed at the next wall range (X5) from the entry price."""
    price = price if price is not None else (40_000.0 if side == "long" else 44_000.0)
    stop = stop if stop is not None else (price - 200 if side == "long" else price + 200)
    p = Position(
        side=side,
        slices=tuple(Slice(label(i), price, size, size, stop) for i in range(1, n + 1)),
    )
    if ranges is None:
        ranges = CALL_RANGES if side == "long" else PUT_RANGES
    return aim(p, ranges, None, price)


def market(
    close: float,
    ema9: float | None = None,
    sma20: float | None = None,
    vwap: float | None = None,
    rsi: float | None = 50.0,
    atr: float | None = 100.0,
    highs: tuple[float, ...] = (),
    lows: tuple[float, ...] = (),
    candles: tuple[Candle, ...] = (),
    atrs: tuple[float | None, ...] = (),
) -> Market5m:
    """A 5-minute close; a level left out is far away (behind the entry or not reached)."""
    return Market5m(
        time=T0 + FIVE,
        close=close,
        ema9=ema9,
        sma20=sma20,
        vwap=vwap,
        rsi=rsi,
        atr=atr,
        swing_highs=highs,
        swing_lows=lows,
        candles=candles,
        atrs=atrs,
    )


def c30(i: int, close: float, low: float | None = None, high: float | None = None) -> Candle:
    return Candle(
        start=T0 + i * THIRTY,
        interval=THIRTY,
        open=close,
        high=high if high is not None else close + 5,
        low=low if low is not None else close - 5,
        close=close,
        buy_volume=1.0,
        sell_volume=1.0,
        trades=3,
    )


def sell_signal(at: float = 44_000.0) -> list[Candle]:
    """Inside the call range: a close higher (low at-10), then a candle trading below that low."""
    return [c30(0, at), c30(1, at + 50, low=at + 40), c30(2, at + 20, low=at + 30)]


def buy_signal(at: float = 36_000.0) -> list[Candle]:
    return [c30(0, at), c30(1, at - 50, high=at - 40), c30(2, at - 20, high=at - 30)]


def touch(p: Position, m: Market5m) -> ExitDecision:
    """The 5-minute close (its break-even catch-up), then the price trades up to `m.close`:
    every resting exit it reaches fills at its limit.

    The exits rest where a close at the average entry put them (#262: X1-X3 rest only on the
    target side of the close they were planned at), then the price moves to `m.close`."""
    closed = on_close_5m(p, m)
    before = replace(m, close=p.average_entry)
    touched = on_touch(closed.position, before, m.close, m.time)
    return ExitDecision(
        m.time,
        p.side,
        closed.steps + touched.steps,
        closed.stop_moves + touched.stop_moves,
        touched.position,
        closed.notes + touched.notes,
    )


def stops(p: Position) -> dict[str, float]:
    return {s.label: s.stop for s in p.slices if s.size > 0}


def plan(
    p: Position, m: Market5m, settings: ExitSettings | None = None
) -> list[tuple[int, tuple[str, ...], float, float, str]]:
    """(exit, levels, limit, size, the slice it closes) of each resting exit."""
    out = []
    for o in resting_exits(p, m) if settings is None else resting_exits(p, m, settings):
        [(name, usd)] = o.allocations
        assert usd == o.size
        out.append((o.step, o.levels, o.price, o.size, name))
    return out


def net_at_stop(p: Position, s: Slice, stop: float, fee: float = FEE) -> float:
    """BTC a stop-out of slice `s` at `stop` nets after the taker fee on both sides."""
    sign = 1 if p.side == "long" else -1
    gross = sign * s.size * (1 / s.fill_price - 1 / stop)
    return gross - s.size * fee * (1 / s.fill_price + 1 / stop)


# --- the Gherkin scenarios of #210 --------------------------------------------------------------


def test_given_2_slices_then_exactly_2_exits_rest_the_first_fee_paying_level_and_x5() -> None:
    """EMA 9 at 40,050 does not pay the two slices' round trip (40,080.08 needed): exit 1 is
    SMA 20, the first level that does, and exit 2 is X5, each one whole slice."""
    p = position(n=2)
    m = market(40_020.0, ema9=40_050.0, sma20=40_150.0, vwap=40_400.0)
    # v3.35 (2026-12-27): #210's whole-trade fee test is V3_34 now; the default takes EMA 9
    assert plan(p, m, V3_34) == [
        (1, ("X2",), 40_150.0, 1_000.0, label(2)),  # the latest slice first on equal risk
        (2, ("X5",), 44_550.0, 1_000.0, label(1)),  # X5: the next call range's top
    ]
    assert [o[1] for o in plan(p, m)] == [("X1",), ("X5",)]  # v3.35: 40,040.04 is enough
    # the same EMA 9 pays a 1-slice trade's fees, but one slice targets X4 (none here: X5)
    assert plan(position(n=1), m) == [(1, ("X5",), 44_550.0, 1_000.0, label(1))]


def test_given_1_slice_one_exit_rests_at_x4_then_the_breakout_add() -> None:
    """One slice: one exit, at X4 (the swing). A 30 s close above the range adds a second slice
    with its stop at that candle's low; the exits become [the first fee-paying level, X5]."""
    p = position(n=1)
    m = market(40_050.0, ema9=40_100.0, sma20=40_200.0, highs=(40_800.0,))
    assert plan(p, m) == [(1, ("X4",), 40_800.0, 1_000.0, label(1))]

    inside = c30(1, 40_090.0, low=40_060.0)
    # v3.35 (2026-12-27): no breakout add by default; #210's add is V3_34's
    assert breakout_add(p, inside, *PUT, V3_34) is None  # still inside the range
    out = c30(2, 40_130.0, low=40_104.3)
    assert breakout_add(p, out, *PUT) is None  # v3.35: off
    add = breakout_add(p, out, *PUT, V3_34)
    assert add is not None and (add.trigger, add.stop) == (40_130.0, 40_104.0)
    assert "breakout add" in add.reason and "40104" in add.reason

    added = replace(
        p,
        slices=(*p.slices, Slice(label(2), 40_130.5, 1_000.0, 1_000.0, add.stop)),
        added=True,
    )
    assert breakout_add(added, out, *PUT, V3_34) is None  # once per trade
    # E1 still has the most risk (its stop at 39,800): it takes the first fee-paying level;
    # the add, stopped close under its fill, rides to X5
    assert plan(added, m) == [
        (1, ("X1",), 40_100.0, 1_000.0, label(1)),
        (2, ("X5",), 44_550.0, 1_000.0, label(2)),
    ]


def test_the_added_slice_stopped_is_back_to_1_slice_and_x4() -> None:
    p = position(n=1)
    stopped = replace(
        p,
        slices=(*p.slices, Slice(label(2), 40_130.5, 1_000.0, 0.0, 40_104.0)),
        added=True,
    )
    m = market(40_050.0, ema9=40_100.0, sma20=40_200.0, highs=(40_800.0,))
    assert plan(stopped, m) == [(1, ("X4",), 40_800.0, 1_000.0, label(1))]
    assert breakout_add(stopped, c30(3, 40_200.0), *PUT, V3_34) is None  # no second add


def test_given_the_first_exit_fills_every_remaining_stop_pays_its_fees() -> None:
    """Exit 1 fills: every open stop moves to the average entry + the round trip's taker fees
    + 0.05 %, and covers exactly the open amount; a stop-out there nets a small win."""
    p = position(n=3)
    d = touch(p, market(40_300.0, ema9=40_200.0))
    [step] = d.steps
    assert (step.step, step.levels, step.size, step.allocations) == (
        1,
        ("X1",),
        1_000.0,
        ((label(3), 1_000.0),),
    )
    assert [(m.label, m.old, m.new) for m in d.stop_moves] == [
        (label(1), 39_800.0, BE_LONG),
        (label(2), 39_800.0, BE_LONG),
    ]
    assert stops(d.position) == {label(1): BE_LONG, label(2): BE_LONG}
    assert d.position.size == 2_000.0 and d.position.steps_taken == 1
    for s in d.position.open_slices:
        assert net_at_stop(d.position, s, BE_LONG) >= s.size * 0.0005 / 40_000 - 1e-12
    assert "fees 0.10% + 0.05%" in d.stop_moves[0].reason


def test_given_5_slices_three_ladder_exits_x5_and_the_runner() -> None:
    p = position(n=5)
    m = market(40_100.0, ema9=40_250.0, sma20=40_500.0, vwap=41_000.0, highs=(41_500.0,))
    assert plan(p, m) == [
        (1, ("X1",), 40_250.0, 1_000.0, label(5)),
        (2, ("X2",), 40_500.0, 1_000.0, label(4)),
        (3, ("X3",), 41_000.0, 1_000.0, label(3)),
        (4, ("X5",), 44_550.0, 1_000.0, label(2)),
    ]  # slice 1 is the runner: no exit until X5 is taken
    taken = touch(p, replace(m, close=41_200.0))
    assert [s.step for s in taken.steps] == [1, 2, 3]
    p = taken.position
    d = on_close_30s(p, sell_signal(), CALL_RANGES)
    [x5] = d.steps
    assert (x5.step, x5.levels, x5.price, x5.allocations) == (
        4,
        ("X5",),
        44_040.0,
        ((label(2), 1_000.0),),
    )
    assert [s.label for s in d.position.open_slices] == [label(1)]
    assert d.position.runner_target == (45_450.0, 46_550.0)
    assert resting_exits(d.position, m) == ()  # the runner never rests
    done = on_close_5m(d.position, market(45_500.0))
    [runner] = done.steps
    assert (runner.step, runner.levels, runner.size) == (5, ("runner",), 1_000.0)
    assert done.position.size == 0.0


def test_a_re_entered_slice_adds_one_exit() -> None:
    """After exit 1 of a 3-slice trade, 2 exits rest; a re-entered slice (§7) adds one: 1 = 1,
    on the next ladder level, the last still X5."""
    m = market(40_300.0, ema9=40_200.0, sma20=40_600.0, vwap=41_000.0)
    p = touch(position(n=3), m).position
    assert [(o[0], o[1]) for o in plan(p, m)] == [(2, ("X2",)), (3, ("X5",))]
    back = replace(p, slices=(*p.slices, Slice(label(4), 40_150.0, 1_000.0, 1_000.0, 39_900.0)))
    after = plan(back, m)
    assert [(o[0], o[1]) for o in after] == [(2, ("X2",)), (3, ("X3",)), (4, ("X5",))]
    assert len(after) == len(back.open_slices) == 3
    # once the first exit is taken, the re-entered slice's stop moves too, at the next close
    moved = on_close_5m(back, m)
    assert {s.label: s.stop for s in moved.position.open_slices}[label(4)] == pytest.approx(
        break_even_stop(back), abs=0.5
    )


# --- the fees, on the inverse contract ----------------------------------------------------------


def test_the_fees_are_every_slices_round_trip_on_the_inverse_contract() -> None:
    p = position(n=2)
    exit_price = 40_200.0
    fees = round_trip_fees(p, exit_price)
    assert fees == pytest.approx(2 * 1_000.0 * FEE * (1 / 40_000 + 1 / exit_price))
    s = p.slices[0]
    assert slice_gain(p, s, exit_price) == pytest.approx(1_000.0 * (1 / 40_000 - 1 / exit_price))
    # the decision's example: 2 slices of 15,000 USD, 30 USD of fees, ~0.20 % on one slice
    big = position(n=2, size=15_000.0)
    usd = round_trip_fees(big, 40_080.08) * 40_000
    assert usd == pytest.approx(30.0, abs=0.05)
    # v3.35 (2026-12-27): the whole trade's round trip is V3_34's test now
    assert not pays_fees(big, big.slices[0], 40_080.0, V3_34)
    assert pays_fees(big, big.slices[0], 40_080.5, V3_34)


def test_the_fee_threshold_grows_with_the_slices_entered() -> None:
    for n, threshold in ((1, 40_040.02), (2, 40_080.08), (3, 40_120.18), (5, 40_200.50)):
        p = position(n=n)
        # v3.35 (2026-12-27): V3_34's test grows with n; the default's is 40,040.04 for any n
        assert not pays_fees(p, p.slices[0], threshold - 0.05, V3_34)
        assert pays_fees(p, p.slices[0], threshold + 0.05, V3_34)
        assert not pays_fees(p, p.slices[0], 40_039.99) and pays_fees(p, p.slices[0], 40_040.1)
    # a closed slice still counts: its fees were paid
    p = position(n=2)
    closed = replace(p, slices=(p.slices[0], replace(p.slices[1], size=0.0)))
    assert round_trip_fees(closed, 40_100.0) == round_trip_fees(p, 40_100.0)


def test_a_short_pays_the_fees_below_its_entry() -> None:
    p = position(n=2, side="short")
    m = market(43_990.0, ema9=43_950.0, sma20=43_900.0)  # 43,912.2 is the 2-slice threshold
    # v3.35 (2026-12-27): the 2-slice threshold is V3_34's (the default's: 43,956.04, EMA 9)
    assert [o[1] for o in plan(p, m)] == [("X1",), ("X5",)]
    assert plan(p, m, V3_34) == [
        (1, ("X2",), 43_900.0, 1_000.0, label(2)),
        (2, ("X5",), 37_450.0, 1_000.0, label(1)),  # the next put range's bottom
    ]


def test_the_break_even_stop_formula() -> None:
    assert break_even_stop(position(n=2)) == BE_LONG
    assert break_even_stop(position(n=2, side="short")) == BE_SHORT
    wider = ExitSettings(taker_fee=0.0003, break_even_profit=0.001)
    assert break_even_stop(position(n=1), wider) == 40_064.5  # 40,000 x 1.0003 / 0.9987
    # the open slices' average, not the trade's: a 40,000 and a 40,400 slice, the cheap one closed
    p = Position(
        "long",
        (
            Slice("a", 40_000.0, 1_000.0, 0.0, 39_800.0),
            Slice("b", 40_400.0, 1_000.0, 1_000.0, 39_800.0),
        ),
    )
    assert p.open_average == 40_400.0
    assert break_even_stop(p) == 40_461.0  # 40,400 x 1.0005 / 0.999 = 40,460.66
    for s in (position(n=1), position(n=1, side="short")):
        stop = break_even_stop(s)
        net = net_at_stop(s, s.slices[0], stop)
        assert net >= 1_000.0 * 0.0005 / s.slices[0].fill_price - 1e-12


def test_short_first_exit_moves_the_stops_down_to_break_even_that_pays() -> None:
    d = touch(position(n=2, side="short"), market(43_850.0, ema9=43_880.0))
    assert [s.step for s in d.steps] == [1]
    assert [(m.label, m.new) for m in d.stop_moves] == [(label(1), BE_SHORT)]


# --- the ladder: merge, entry side, RSI, X4 -------------------------------------------------------


def test_close_levels_merge() -> None:
    """EMA 9 and SMA 20 within 0.25 x ATR are one target: exit 1 uses both, exit 2 VWAP."""
    m = market(40_150.0, ema9=40_200.0, sma20=40_220.0, vwap=40_500.0)
    assert [(o[0], o[1], o[2]) for o in plan(position(n=3), m)] == [
        (1, ("X1", "X2"), 40_200.0),
        (2, ("X3",), 40_500.0),
        (3, ("X5",), 44_550.0),
    ]


def test_a_level_behind_the_entry_is_not_a_target() -> None:
    m = market(40_100.0, ema9=39_900.0, vwap=39_950.0)
    assert [o[1] for o in plan(position(n=2), m)] == [("X5",), ("X5",)]
    assert touch(position(n=2), m).steps == ()


def test_x1_and_x2_rest_whatever_the_rsi() -> None:
    """#130, the owner's correction: the RSI filters do not apply to exits at all."""
    for rsi in (None, 20.0, 33.0, 50.0, 64.3, 80.0):
        [x1, _] = plan(position(n=2), market(40_150.0, ema9=40_200.0, rsi=rsi))
        [x2, _] = plan(position(n=2), market(40_150.0, sma20=40_200.0, rsi=rsi))
        assert (x1[1], x2[1]) == (("X1",), ("X2",))


def test_without_an_atr_nothing_merges() -> None:
    m = market(40_150.0, ema9=40_200.0, sma20=40_210.0, vwap=40_250.0, atr=None)
    assert [o[1] for o in plan(position(n=4), m)] == [("X1",), ("X2",), ("X3",), ("X5",)]


def test_x4_is_the_latest_swing_beyond_the_entry() -> None:
    m = market(41_000.0, highs=(39_500.0, 40_800.0, 41_500.0))
    assert plan(position(n=1), m)[0][1:3] == (("X4",), 40_800.0)


def test_one_slice_with_x4_short_of_the_fees_targets_x5() -> None:
    m = market(40_010.0, highs=(40_030.0,))  # 40,030 < 40,040.02: X4 does not pay one slice
    assert plan(position(n=1), m) == [(1, ("X5",), 44_550.0, 1_000.0, label(1))]


def test_with_no_wall_range_ahead_the_last_exit_waits() -> None:
    p = position(n=2, ranges=[])
    assert p.x5 is None
    assert plan(p, market(40_150.0, ema9=40_200.0)) == [(1, ("X1",), 40_200.0, 1_000.0, label(2))]


def test_a_partial_fill_keeps_its_rest_at_the_same_exit() -> None:
    m = market(40_100.0, ema9=40_200.0, sma20=40_400.0)
    p = position(n=3)
    [x1, x2, x3] = resting_exits(p, m)
    part = replace(p, slices=(*p.slices[:2], replace(p.slices[2], size=600.0)))
    d = on_exit_fill(part, 1, x1.levels, x1.price, 400.0, T0, allocations=((label(3), 400.0),))
    assert d.position.closing == ((label(3), 1, ("X1",)),)
    assert len(d.stop_moves) == 3  # the first fill takes exit 1: every open stop moves
    again = plan(d.position, m)
    assert again[0] == (1, ("X1",), 40_200.0, 600.0, label(3))
    assert [(o[0], o[1], o[4]) for o in again[1:]] == [
        (2, ("X2",), label(2)),
        (3, ("X5",), label(1)),
    ]
    assert (x2.step, x3.step) == (2, 3)


# --- X5: the one 30-second exception --------------------------------------------------------


def test_x5_needs_the_30_second_signal_inside_the_range() -> None:
    p = position(n=2)
    assert on_close_5m(p, market(44_000.0)).steps == ()  # a 5-minute close inside is not X5
    calm = [c30(0, 44_000.0), c30(1, 44_050.0, low=44_040.0), c30(2, 44_060.0, low=44_045.0)]
    assert on_close_30s(p, calm, CALL_RANGES).steps == ()
    assert on_close_30s(p, sell_signal(43_000.0), CALL_RANGES).steps == ()


def test_x5_reached_early_closes_every_slice_but_the_runner() -> None:
    d = on_close_30s(position(n=3), sell_signal(), CALL_RANGES)
    [step] = d.steps
    assert (step.step, step.size) == (3, 3_000.0) and "exits 1-3" in step.reason
    assert d.position.size == 0.0
    five = on_close_30s(position(n=5), sell_signal(), CALL_RANGES)
    [step] = five.steps
    assert (step.step, step.size) == (4, 4_000.0)
    assert [s.label for s in five.position.open_slices] == [label(1)]
    assert stops(five.position) == {label(1): BE_LONG}


def test_x5_is_the_next_range_price_has_not_passed() -> None:
    assert x5_range(CALL_RANGES, "long", 44_000.0) == (43_450.0, 44_550.0)
    assert x5_range(CALL_RANGES, "long", 45_000.0) == (45_450.0, 46_550.0)
    assert x5_range(CALL_RANGES, "long", 47_000.0) is None
    assert x5_range(PUT_RANGES, "short", 36_000.0) == (35_455.0, 36_545.0)
    assert x5_range(PUT_RANGES, "short", 38_000.0) == (37_450.0, 38_550.0)


def test_aim_sets_x5_beyond_the_trades_own_range() -> None:
    p = aim(position(n=2, ranges=[]), CALL_RANGES, (43_450.0, 44_550.0), 44_000.0)
    assert (p.x5, p.beyond_x5) == ((45_450.0, 46_550.0), None)
    assert aim(p, [], None, 44_000.0).x5 is None


def test_wall_ranges_come_from_the_ranked_walls_on_the_trades_side() -> None:
    row = WallRow(
        time=T0,
        asset="BTC",
        spot=41_000.0,
        expiry=None,
        call_wall=44_000.0,
        put_wall=38_000.0,
        call_low=43_450.0,
        call_high=44_550.0,
        put_low=37_450.0,
        put_high=38_550.0,
        flip=None,
        regime="positive",
        score=None,
        call_walls=[
            RankedWall(1, 46_000.0, 45_450.0, 46_550.0),
            RankedWall(2, 44_000.0, 43_450.0, 44_550.0),
        ],
    )
    assert wall_ranges(row, "long") == CALL_RANGES  # by price, not by rank
    assert wall_ranges(row, "short") == [(37_450.0, 38_550.0)]  # the main range: no ranked puts


# --- the runner's trail: impulsive candles only -------------------------------------------------


def trend(
    impulsive_at: int | None,
    body: float = 200.0,
    volume: float = 30.0,
    n: int = 26,
    side: Side = "long",
) -> tuple[tuple[Candle, ...], tuple[float | None, ...]]:
    """`n` quiet 5-minute candles at 44,000 (range 100, volume 10, ATR 100); one impulsive."""
    out = []
    for i in range(n):
        start = T0 + i * FIVE
        if i == impulsive_at:
            open_ = 44_000.0
            close = open_ + body if side == "long" else open_ - body
            out.append(
                Candle(
                    start,
                    FIVE,
                    open_,
                    max(open_, close) + 10,
                    min(open_, close) - 10,
                    close,
                    volume / 2,
                    volume / 2,
                    9,
                )
            )
        else:
            out.append(Candle(start, FIVE, 44_000.0, 44_050.0, 43_950.0, 44_000.0, 5.0, 5.0, 9))
    return tuple(out), tuple(100.0 for _ in out)


def runner_market(candles: tuple[Candle, ...], atrs: tuple[float | None, ...]) -> Market5m:
    return replace(market(44_300.0, candles=candles, atrs=atrs), time=candles[-1].end)


def runner(stop: float, side: Side = "long", target: tuple[float, float] | None = None) -> Position:
    """A 5-slice trade after X5: the runner is all that is left."""
    price = 40_000.0 if side == "long" else 45_000.0
    slices = tuple(
        Slice(label(i), price, 1_000.0, 1_000.0 if i == 1 else 0.0, stop) for i in range(1, 6)
    )
    return Position(side, slices, steps_taken=4, used=frozenset({X5}), runner_target=target)


def test_the_runner_trails_only_at_impulsive_candles() -> None:
    small_body, _ = trend(impulsive_at=24, body=50.0)  # 50 < 0.75 x ATR 100
    low_volume, _ = trend(impulsive_at=24, volume=12.0)  # 12 < 1.5 x 10
    against, _ = trend(impulsive_at=24, side="short")  # a big red candle in a long
    good, atrs = trend(impulsive_at=24)
    assert not is_impulsive(small_body, atrs, 24, "long")
    assert not is_impulsive(low_volume, atrs, 24, "long")
    assert not is_impulsive(against, atrs, 24, "long")
    assert is_impulsive(good, atrs, 24, "long")
    assert is_impulsive(against, atrs, 24, "short")
    early, atrs = trend(impulsive_at=10)  # 10 candles before it: too few to judge its volume
    assert not is_impulsive(early, atrs, 10, "long")
    for candles in (small_body, low_volume, against):
        assert on_close_5m(runner(40_060.5), runner_market(candles, atrs)).stop_moves == ()
    trailed = on_close_5m(runner(40_060.5), runner_market(good, atrs))
    assert {m.new for m in trailed.stop_moves} == {good[24].open}


def test_the_runners_trail_never_moves_its_stop_back() -> None:
    candles, atrs = trend(impulsive_at=24)
    assert on_close_5m(runner(44_100.0), runner_market(candles, atrs)).stop_moves == ()


def test_short_runner_and_its_target() -> None:
    p = runner(44_900.0, side="short", target=(33_455.0, 34_545.0))
    candles, atrs = trend(impulsive_at=24, side="short")
    trailed = on_close_5m(p, replace(runner_market(candles, atrs), close=43_700.0))
    assert {m.new for m in trailed.stop_moves} == {44_000.0}  # the red candle's open
    done = on_close_5m(trailed.position, market(34_500.0))
    assert [s.step for s in done.steps] == [5] and done.position.size == 0


def test_no_runner_below_5_slices() -> None:
    """A 4-slice trade has 4 exits, the last at X5; nothing is left to run."""
    m = market(40_100.0, ema9=40_250.0, sma20=40_500.0, vwap=41_000.0)
    assert [o[1] for o in plan(position(n=4), m)] == [("X1",), ("X2",), ("X3",), ("X5",)]


# --- stops are never moved against the trade ------------------------------------------------


def test_a_stop_is_never_moved_against_the_trade() -> None:
    better = position(n=2, stop=40_100.0)  # already above the break-even that pays
    d = touch(better, market(40_300.0, sma20=40_200.0))
    assert [s.step for s in d.steps] == [1] and d.stop_moves == ()
    assert set(stops(d.position).values()) == {40_100.0}


def test_a_stop_is_not_moved_through_the_close() -> None:
    p = Position("long", (Slice("a", 40_000.0, 1_000.0, 1_000.0, 39_800.0),), steps_taken=1)
    d = on_close_5m(p, market(40_050.0))  # the break-even that pays, 40,060.5, is above
    assert d.stop_moves == () and "not on the safe side" in " ".join(d.notes)
    later = on_close_5m(p, market(40_200.0))  # the price allows it now: the catch-up
    assert [m.new for m in later.stop_moves] == [BE_LONG]


# --- reading the market ---------------------------------------------------------------------


def test_market_5m_reads_only_closed_candles() -> None:
    candles = [
        Candle(T0 + i * FIVE, FIVE, 100.0 + i, 102.0 + i, 99.0 + i, 101.0 + i, 5.0, 5.0, 3)
        for i in range(30)
    ]
    ind = indicator_set(candles)
    now = candles[24].end + timedelta(minutes=2)  # candle 25 is still forming
    m = market_5m(ind, now)
    assert m.time == candles[24].end and m.close == candles[24].close
    assert m.ema9 == ind.ema9[24] and m.sma20 == ind.sma20[24] and m.rsi == ind.rsi14[24]
    assert m.atr == pytest.approx(3.0) and len(m.candles) == 25
    with pytest.raises(ValueError, match="no 5-minute candle"):
        market_5m(ind, T0)


def test_a_linear_instrument_averages_arithmetically() -> None:
    linear = Instrument(name="BTC_USDC-PERPETUAL", contract_size=0.001, tick_size=1, inverse=False)
    slices = (Slice("a", 40_000.0, 1.0, 1.0, 39_000.0), Slice("b", 42_000.0, 1.0, 1.0, 39_000.0))
    assert Position("long", slices, linear).average_entry == 41_000.0
    harmonic = Position("long", slices).average_entry
    assert harmonic == pytest.approx(2 / (1 / 40_000 + 1 / 42_000))


def test_break_even_rounds_on_the_trades_side() -> None:
    assert Position("short", (Slice("a", 44_000.3, 10.0, 10.0, 44_200.0),)).break_even == 44_000.0
    assert Position("long", (Slice("a", 40_000.3, 10.0, 10.0, 39_800.0),)).break_even == 40_000.5


# --- the journal ----------------------------------------------------------------------------


def test_every_exit_and_stop_move_is_journaled(tmp_path: Path) -> None:
    d = touch(position(n=3), market(40_300.0, ema9=40_200.0))
    path = tmp_path / "journal" / "exits.jsonl"
    journal.append_exits(path, d, asset="BTC")
    journal.append_exits(path, ExitDecision(T0, "long", (), (), d.position))  # nothing to write
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [line["event"] for line in lines] == ["exit", "stop", "stop"]
    assert lines[0]["step"] == 1 and lines[0]["size"] == 1_000.0 and lines[0]["remaining"] == 2_000
    assert lines[0]["time"] == (T0 + FIVE).isoformat() and lines[0]["asset"] == "BTC"
    assert "exit 1" in lines[0]["reason"] and lines[1]["new"] == BE_LONG
    assert len(journal_lines(d)) == 3


# --- the order adapter ----------------------------------------------------------------------


class FakeClient:
    def __init__(self) -> None:
        self.sent: list[tuple[str, object]] = []

    async def reduce_position(self, allocations: Mapping[str, float]) -> str:
        self.sent.append(("reduce", dict(allocations)))
        return f"close-{len(self.sent)}"

    async def move_stop(self, label: str, trigger_price: float) -> None:
        self.sent.append(("move", (label, trigger_price)))


def test_the_adapter_sends_the_exit_then_moves_the_stops() -> None:
    """X5's signal (and the runner) exit at market: the reduce first, then the stop moves."""
    d = on_close_30s(position(n=5), sell_signal(), CALL_RANGES)  # all but the runner
    assert calls(d) == [
        Reduce(4, {label(5): 1_000.0, label(4): 1_000.0, label(3): 1_000.0, label(2): 1_000.0}),
        MoveStop(label(1), BE_LONG),
    ]
    client = FakeClient()
    assert asyncio.run(execute(client, d)) == ["close-1"]
    assert [kind for kind, _ in client.sent] == ["reduce", "move"]
