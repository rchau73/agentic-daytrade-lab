"""Exits (#108, PRD E4 §4-§6): one test per Gherkin scenario, named after it, then shorts
mirrored, a 3-slice trade's 5 steps, rounding, stops never moved against the trade, the runner's
trail only on impulsive candles, X5's 30-second exception, the journal and the order adapter.

Since #130 exits 1-3 rest on the exchange and fill on touch: `touch` plays a 5-minute candle
whose price reaches its close (a step too small to rest is taken at the close, then every
resting exit the price reached fills). The resting orders themselves: tests/test_exits_on_touch.py.

A long of 1,000 USD slices filled at 40,000 (break-even 40,000) with stops at 39,800 unless a
test says otherwise; the call wall ranges 43,450-44,550 (X5) and 45,450-46,550 (the runner's).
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
    ExitDecision,
    Instrument,
    Market5m,
    Position,
    Side,
    Slice,
    is_impulsive,
    journal_lines,
    market_5m,
    on_close_5m,
    on_close_30s,
    on_touch,
    resting_exits,
    step_size,
    wall_ranges,
    x5_range,
)

T0 = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
CALL_RANGES = [(43_450.0, 44_550.0), (45_450.0, 46_550.0)]
PUT_RANGES = [(33_455.0, 34_545.0), (35_455.0, 36_545.0), (37_450.0, 38_550.0)]


def label(i: int) -> str:
    return f"adl-run-1-{i}"


def position(
    n: int = 5,
    side: Side = "long",
    size: float = 1_000.0,
    price: float | None = None,
    stop: float | None = None,
) -> Position:
    price = price if price is not None else (40_000.0 if side == "long" else 44_000.0)
    stop = stop if stop is not None else (price - 200 if side == "long" else price + 200)
    return Position(
        side=side,
        slices=tuple(Slice(label(i), price, size, size, stop) for i in range(1, n + 1)),
    )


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
    """The price trades up to the close `m.close` and closes there: the zero-size steps the
    close takes, then every resting exit the price reached, filled at its limit."""
    closed = on_close_5m(p, m)
    touched = on_touch(closed.position, m, m.close, m.time)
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


def sizes(p: Position) -> dict[str, float]:
    return {s.label: s.size for s in p.slices}


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_exit_1_cuts_the_risk() -> None:
    """Given a long of 5 slices and a 5-minute close at EMA 9 with RSI 33, then 15 % is sold and
    two slices' stops move to break-even."""
    d = touch(position(), market(40_300.0, ema9=40_200.0, rsi=33.0))
    [step] = d.steps
    assert (step.step, step.levels, step.size) == (1, ("X1",), 750.0)  # 15 % of 5,000
    assert step.allocations == ((label(5), 750.0),)  # the latest slice on equal risk
    assert [(m.label, m.old, m.new) for m in d.stop_moves] == [
        (label(1), 39_800.0, 40_000.0),
        (label(2), 39_800.0, 40_000.0),
    ]
    assert d.position.size == 4_250.0 and d.position.steps_taken == 1


def test_after_exit_2_the_trade_cannot_lose() -> None:
    """Given exit 2 is taken, then every resting stop is at break-even or better."""
    first = touch(position(), market(40_300.0, ema9=40_200.0, rsi=33.0)).position
    d = touch(first, market(41_100.0, ema9=40_250.0, sma20=41_000.0, rsi=50.0))
    [step] = d.steps
    assert (step.step, step.levels, step.size) == (2, ("X2",), 1_000.0)  # 35 % - 15 %
    # most risk per USD first (slices 3-5 still at 39,800), the latest first
    assert step.allocations == ((label(5), 250.0), (label(4), 750.0))
    assert all(stop >= d.position.break_even for stop in stops(d.position).values())
    assert d.position.size == 3_250.0


def test_close_levels_merge() -> None:
    """Given EMA 9 and SMA 20 within 0.25 x ATR, then they count as one target and the next exit
    moves to VWAP."""
    d1 = touch(position(), market(40_300.0, ema9=40_200.0, sma20=40_220.0, vwap=40_500.0, rsi=33.0))
    [step1] = d1.steps  # 20 apart, ATR 100: 20 <= 25, one target
    assert step1.levels == ("X1", "X2") and step1.price == 40_200.0
    # SMA 20 now qualifies by RSI and is reached, but it was used: the next exit is VWAP.
    d2 = touch(
        d1.position, market(40_600.0, ema9=40_250.0, sma20=40_260.0, vwap=40_500.0, rsi=50.0)
    )
    [step2] = d2.steps
    assert (step2.step, step2.levels) == (2, ("X3",))


def test_the_runner() -> None:
    """Given X5 is taken, then 25 % stays open, its stop trails at the open of the last
    impulsive candle."""
    p = position()
    p = touch(p, market(40_300.0, ema9=40_200.0, rsi=33.0)).position
    p = touch(p, market(41_100.0, sma20=41_000.0, rsi=50.0)).position
    p = touch(p, market(42_100.0, highs=(42_000.0,))).position
    assert p.steps_taken == 3
    d = on_close_30s(p, sell_signal(), CALL_RANGES)
    [step] = d.steps
    assert (step.step, step.levels, step.price, step.size) == (4, ("X5",), 44_040.0, 1_000.0)
    assert d.position.size == 1_250.0  # 25 % of 5,000
    assert d.position.runner_target == (45_450.0, 46_550.0)

    candles, atrs = trend(impulsive_at=None)
    quiet = on_close_5m(d.position, runner_market(candles, atrs))
    assert quiet.stop_moves == () and "no impulsive candle" in " ".join(quiet.notes)

    candles, atrs = trend(impulsive_at=24)
    trailed = on_close_5m(d.position, runner_market(candles, atrs))
    impulsive = candles[24]
    assert {m.new for m in trailed.stop_moves} == {impulsive.open}
    assert set(stops(trailed.position).values()) == {impulsive.open}

    done = on_close_5m(trailed.position, market(45_500.0))
    [last] = done.steps
    assert (last.step, last.size) == (5, 1_250.0) and done.position.size == 0.0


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

    runner = Position("long", (Slice(label(1), 40_000.0, 1_000.0, 250.0, 40_000.0),), steps_taken=4)
    for candles in (small_body, low_volume, against):
        assert on_close_5m(runner, runner_market(candles, atrs)).stop_moves == ()


def test_the_runners_trail_never_moves_its_stop_back() -> None:
    candles, atrs = trend(impulsive_at=24)
    higher = Position("long", (Slice(label(1), 40_000.0, 1_000.0, 250.0, 44_100.0),), steps_taken=4)
    assert on_close_5m(higher, runner_market(candles, atrs)).stop_moves == ()


# --- shorts mirrored -----------------------------------------------------------------------------


def test_short_exit_1_cuts_the_risk() -> None:
    d = touch(position(side="short"), market(43_700.0, ema9=43_800.0, rsi=67.0))
    [step] = d.steps
    assert (step.step, step.levels, step.size) == (1, ("X1",), 750.0)
    assert [(m.label, m.new) for m in d.stop_moves] == [(label(1), 44_000.0), (label(2), 44_000.0)]
    # no RSI filter on exits (#130): RSI 33 is X1 for a short too
    [same] = touch(position(side="short"), market(43_700.0, ema9=43_800.0, rsi=33.0)).steps
    assert (same.step, same.levels, same.size) == (1, ("X1",), 750.0)


def test_short_after_exit_2_the_trade_cannot_lose() -> None:
    p = touch(position(side="short"), market(43_700.0, ema9=43_800.0, rsi=67.0)).position
    d = touch(p, market(42_900.0, sma20=43_000.0, rsi=50.0))
    assert [s.step for s in d.steps] == [2]
    assert all(stop <= d.position.break_even for stop in stops(d.position).values())


def test_short_x5_and_the_runner() -> None:
    # after steps 1-3: 2,250 of 5,000 USD open
    p = replace(
        position(side="short", size=450.0, price=45_000.0),
        steps_taken=3,
        base=5_000.0,
        exited=2_750.0,
    )
    d = on_close_30s(p, buy_signal(), PUT_RANGES)
    [step] = d.steps
    assert (step.step, step.price, step.size) == (4, 35_960.0, 1_000.0)
    assert d.position.runner_target == (33_455.0, 34_545.0)
    candles, atrs = trend(impulsive_at=24, side="short")
    trailed = on_close_5m(d.position, replace(runner_market(candles, atrs), close=43_700.0))
    assert {m.new for m in trailed.stop_moves} == {44_000.0}  # the red candle's open
    done = on_close_5m(trailed.position, market(34_500.0))
    assert [s.step for s in done.steps] == [5] and done.position.size == 0


def test_short_break_even_rounds_down_to_the_tick() -> None:
    p = Position("short", (Slice("a", 44_000.3, 10.0, 10.0, 44_200.0),))
    assert p.break_even == 44_000.0
    long = Position("long", (Slice("a", 40_000.3, 10.0, 10.0, 39_800.0),))
    assert long.break_even == 40_000.5


# --- sizes: shares of the position held, rounded to the contract -----------------------------


def take_all_steps(p: Position) -> list[float]:
    """Steps 1-3 on 5-minute closes, step 4 at X5, step 5 at the runner's target."""
    out = []
    for m in (
        market(40_300.0, ema9=40_200.0, rsi=33.0),
        market(41_100.0, sma20=41_000.0, rsi=50.0),
        market(42_100.0, highs=(42_000.0,)),
    ):
        d = touch(p, m)
        out += [s.size for s in d.steps]
        p = d.position
    d30 = on_close_30s(p, sell_signal(), CALL_RANGES)
    out += [s.size for s in d30.steps]
    d = on_close_5m(d30.position, market(45_500.0))
    out += [s.size for s in d.steps]
    assert d.position.size == 0
    return out


def test_a_3_slice_trade_has_all_5_steps() -> None:
    assert take_all_steps(position(n=3)) == [450.0, 600.0, 600.0, 600.0, 750.0]


def test_steps_round_to_the_contract_and_add_up_to_the_position() -> None:
    """990 USD in 10 USD contracts: 148.5 → 150, then 346.5 → 350 (200), 544.5 → 540 (190),
    742.5 → 740 (200), and the runner the 250 left."""
    sizes_ = take_all_steps(position(n=3, size=330.0))
    assert sizes_ == [150.0, 200.0, 190.0, 200.0, 250.0]
    assert sum(sizes_) == 990.0 and all(s % 10 == 0 for s in sizes_)


def test_a_tiny_trade_still_takes_its_5_steps_and_keeps_a_runner() -> None:
    sizes_ = take_all_steps(position(n=3, size=10.0))
    assert sizes_ == [0.0, 10.0, 10.0, 0.0, 10.0]  # 4.5 rounds to no contract, but step 1 is taken


def test_steps_1_to_4_always_leave_a_contract_for_the_runner() -> None:
    p = replace(position(n=1, size=20.0), base=20.0, steps_taken=3, exited=0.0)
    assert step_size(p, 4, 4) == 10.0
    one = replace(position(n=1, size=10.0), base=10.0)
    assert step_size(one, 1, 4) == 0.0
    assert step_size(one, 5, 5) == 10.0


def test_a_linear_instrument_averages_arithmetically() -> None:
    linear = Instrument(name="BTC_USDC-PERPETUAL", contract_size=0.001, tick_size=1, inverse=False)
    slices = (Slice("a", 40_000.0, 1.0, 1.0, 39_000.0), Slice("b", 42_000.0, 1.0, 1.0, 39_000.0))
    assert Position("long", slices, linear).average_entry == 41_000.0
    harmonic = Position("long", slices).average_entry
    assert harmonic == pytest.approx(2 / (1 / 40_000 + 1 / 42_000))


# --- levels and targets ----------------------------------------------------------------------


def test_a_level_behind_the_entry_is_not_a_target() -> None:
    d = touch(position(), market(40_100.0, ema9=39_900.0, vwap=39_950.0, rsi=33.0))
    assert d.steps == ()


def test_no_exit_on_a_close_against_the_trade() -> None:
    m = market(39_900.0, ema9=39_850.0, rsi=33.0)
    assert resting_exits(position(), m) == ()  # EMA 9 is behind the entry: nothing rests
    assert touch(position(), m).steps == ()


def test_x1_and_x2_rest_whatever_the_rsi() -> None:
    """#130, the owner's correction: the RSI filters do not apply to exits at all."""
    for rsi in (None, 20.0, 33.0, 50.0, 64.3, 80.0):
        [x1] = touch(position(), market(40_300.0, ema9=40_200.0, rsi=rsi)).steps
        [x2] = touch(position(), market(40_300.0, sma20=40_200.0, rsi=rsi)).steps
        assert (x1.levels, x2.levels) == (("X1",), ("X2",))


def test_without_an_atr_nothing_merges() -> None:
    d = touch(position(), market(40_300.0, ema9=40_200.0, sma20=40_210.0, vwap=40_250.0, atr=None))
    assert [s.levels for s in d.steps] == [("X1",), ("X2",), ("X3",)]


def test_x4_is_the_latest_swing_beyond_the_entry() -> None:
    d = touch(position(), market(41_000.0, highs=(39_500.0, 40_800.0, 41_500.0)))
    [s] = d.steps
    assert (s.levels, s.price) == (("X4",), 40_800.0)


def test_a_close_past_several_levels_takes_several_steps_but_never_step_4() -> None:
    d = touch(
        position(),
        market(42_500.0, ema9=40_200.0, sma20=41_000.0, vwap=41_500.0, rsi=33.0, highs=(42_000.0,)),
    )
    # nearest first: X1, X2 and X3 take steps 1-3; the swing (X4) waits for step 4, X5's
    assert [(s.step, s.levels) for s in d.steps] == [(1, ("X1",)), (2, ("X2",)), (3, ("X3",))]
    assert d.position.steps_taken == 3
    later = touch(d.position, market(42_600.0, highs=(42_000.0,)))
    assert later.steps == ()  # X4 is reached now, but step 4 is X5's


# --- X5: the one 30-second exception --------------------------------------------------------


def test_x5_needs_the_30_second_signal_inside_the_range() -> None:
    p = replace(position(), steps_taken=3, base=5_000.0)
    # a 5-minute close inside the call range is not X5
    assert on_close_5m(p, market(44_000.0)).steps == ()
    # no signal: a close higher, but nothing traded below its low
    calm = [c30(0, 44_000.0), c30(1, 44_050.0, low=44_040.0), c30(2, 44_060.0, low=44_045.0)]
    assert on_close_30s(p, calm, CALL_RANGES).steps == ()
    # the same signal below the range is not X5
    assert on_close_30s(p, sell_signal(43_000.0), CALL_RANGES).steps == ()


def test_x5_reached_early_takes_every_step_up_to_4() -> None:
    d = on_close_30s(position(), sell_signal(), CALL_RANGES)
    [step] = d.steps
    assert (step.step, step.size) == (4, 3_750.0) and "steps 1-4 (75%)" in step.reason
    assert all(stop == 40_000.0 for stop in stops(d.position).values())  # exit 2 is in it


def test_x5_is_the_next_range_price_has_not_passed() -> None:
    assert x5_range(CALL_RANGES, "long", 44_000.0) == (43_450.0, 44_550.0)
    assert x5_range(CALL_RANGES, "long", 45_000.0) == (45_450.0, 46_550.0)
    assert x5_range(CALL_RANGES, "long", 47_000.0) is None
    assert x5_range(PUT_RANGES, "short", 36_000.0) == (35_455.0, 36_545.0)
    assert x5_range(PUT_RANGES, "short", 38_000.0) == (37_450.0, 38_550.0)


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


# --- stops are never moved against the trade ------------------------------------------------


def test_a_stop_is_never_moved_against_the_trade() -> None:
    better = position(stop=40_100.0)  # already above break-even
    d = touch(better, market(41_100.0, sma20=41_000.0))
    assert d.stop_moves == ()
    assert set(stops(d.position).values()) == {40_100.0}


def test_a_stop_is_not_moved_through_the_close() -> None:
    p = Position("long", (Slice("a", 40_000.0, 1_000.0, 1_000.0, 39_800.0),))
    trailing = replace(p, steps_taken=4)
    candles, atrs = trend(impulsive_at=24)
    below = replace(runner_market(candles, atrs), close=43_900.0)  # the open 44,000 is above
    d = on_close_5m(trailing, below)
    assert d.stop_moves == () and "not on the safe side" in " ".join(d.notes)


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


# --- the journal ----------------------------------------------------------------------------


def test_every_exit_and_stop_move_is_journaled(tmp_path: Path) -> None:
    d = touch(position(), market(40_300.0, ema9=40_200.0, rsi=33.0))
    path = tmp_path / "journal" / "exits.jsonl"
    journal.append_exits(path, d, asset="BTC")
    journal.append_exits(path, ExitDecision(T0, "long", (), (), d.position))  # nothing to write
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [line["event"] for line in lines] == ["exit", "stop", "stop"]
    assert lines[0]["step"] == 1 and lines[0]["size"] == 750.0 and lines[0]["remaining"] == 4_250
    assert lines[0]["time"] == (T0 + FIVE).isoformat() and lines[0]["asset"] == "BTC"
    assert "15%" in lines[0]["reason"] and lines[1]["new"] == 40_000.0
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
    """X5 (and the runner) still exit at market: the reduce first, then the stop moves."""
    d = on_close_30s(position(), sell_signal(), CALL_RANGES)  # X5 reached early: steps 1-4
    assert calls(d) == [
        Reduce(4, {label(5): 1_000.0, label(4): 1_000.0, label(3): 1_000.0, label(2): 750.0}),
        MoveStop(label(1), 40_000.0),
        MoveStop(label(2), 40_000.0),
    ]
    client = FakeClient()
    assert asyncio.run(execute(client, d)) == ["close-1"]
    assert [kind for kind, _ in client.sent] == ["reduce", "move", "move"]


def test_the_adapter_sends_nothing_for_a_step_that_rounded_to_no_contract() -> None:
    d = touch(position(n=3, size=10.0), market(40_300.0, ema9=40_200.0, rsi=33.0))
    assert [s.size for s in d.steps] == [0.0]
    assert not [c for c in calls(d) if isinstance(c, Reduce)]
