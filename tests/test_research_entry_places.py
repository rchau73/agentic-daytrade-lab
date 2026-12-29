"""Study 2 (the owner, 2026-12-29): where to enter inside the range. The places' orders, their
fills, the trade they lead to with the bot's exits, study 1's direction label, and the figures.

Every tape here is made up: no network, no research store."""

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.research import entry_places as ep
from agentic_daytrade_lab.trading.exits import DEFAULT_EXIT_SETTINGS, Market5m
from tests.test_exits import market

T0 = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
RANGE = (39_900.0, 40_100.0)  # a put range: width 200, the edge at 39,800


def tape(bars: list[tuple[float, float, float, float]], *, gate: bool = True,
         m: Market5m | None = None, agg: bool = True) -> ep.Tape:  # fmt: skip
    """30 s bars (open, high, low, close) from T0; bar 0 closes the decision's 5-minute candle."""
    n = len(bars)
    return ep.Tape(
        t=[int(T0.timestamp()) - 30 + 30 * i for i in range(n)],
        o=[b[0] for b in bars],
        h=[b[1] for b in bars],
        lo=[b[2] for b in bars],
        c=[b[3] for b in bars],
        buy=[2.0] * n,
        sell=[1.0] * n,
        agg=[agg] * n,
        c30=[],
        five_last=[0],
        rows=[None] * n,
        market_of=lambda five: m,
        settings=DEFAULT_EXIT_SETTINGS,
        gate_of=lambda k, direction: gate,
    )


def decision(close: float = 40_050.0, stop: float = 39_850.0, direction: str = "buy",
             **kw: object) -> ep.Decision:  # fmt: skip
    base: dict[str, object] = dict(
        k=0, time=T0, direction=direction, rule="close inside", regime="positive",
        wall_side="put", rank=1, wall=40_000.0, range_low=RANGE[0], range_high=RANGE[1],
        continuation=False, stop=stop, close=close, gate=True, gate_net=1.0, ema9=None,
        sma20=None, vwap=None, poc=None, va_low=None, va_high=None, node_low=None,
        node_high=None, b_btc=0.02, slice_usd=10_000.0, source="deribit-perp",
    )  # fmt: skip
    base.update(kw)
    return ep.Decision(**base)  # type: ignore[arg-type]


FLAT = (40_050.0, 40_055.0, 40_045.0, 40_050.0)


def test_a_limit_fills_a_tick_through_it_at_its_price_as_maker() -> None:
    t = tape([FLAT, (40_050.0, 40_050.0, 40_000.0, 40_010.0),
              (40_010.0, 40_010.0, 39_999.5, 40_005.0)])  # fmt: skip
    d = decision()
    got = ep.entry(t, d, ep.BY_ID["WALL"])
    assert got == (2, 40_000.0, True)  # bar 1 only touched 40,000; bar 2 traded a tick through


def test_a_limit_the_close_has_passed_or_beyond_the_stop_is_not_placed() -> None:
    t = tape([FLAT] * 3)
    assert ep.entry(t, decision(close=39_990.0), ep.BY_ID["WALL"]) == (
        "not placed: the close is already past it"
    )
    assert ep.entry(t, decision(stop=39_950.0), ep.BY_ID["EDGE"]) == (
        "not placed: at or beyond the stop"
    )


def test_the_fraction_grid_is_measured_from_the_border_the_price_enters_through() -> None:
    buy, sell = decision(), decision(direction="sell", close=39_950.0, stop=40_150.0)
    assert ep.fraction_level(0.25)(buy) == 40_050.0  # the range's high minus 25 % of 200
    assert ep.fraction_level(0.25)(sell) == 39_950.0  # the range's low plus 25 %
    assert ep.wall_level(buy) == 40_000.0 == ep.fraction_level(0.5)(buy)
    assert ep.edge_level(buy) == 39_900.0 and ep.edge_level(sell) == 40_100.0


def test_the_profile_and_averages_take_the_first_level_met_inside_the_range() -> None:
    d = decision(poc=40_020.0, va_low=39_950.0, node_low=40_150.0, node_high=40_250.0,
                 ema9=40_080.0, sma20=40_030.0, vwap=39_700.0)  # fmt: skip
    assert ep.profile_level(d) == 40_020.0  # the node lies above the range: not a level
    assert ep.average_level(d) == 40_030.0  # EMA 9 is above the close, VWAP below the range
    assert ep.profile_level(decision()) is None


def test_today_moves_its_stop_to_each_close_and_fills_a_tick_past_it() -> None:
    t = tape([FLAT, (40_049.0, 40_049.5, 40_020.0, 40_020.0),
              (40_020.0, 40_030.0, 40_015.0, 40_025.0)])  # fmt: skip
    got = ep.entry(t, decision(), ep.BY_ID["TODAY"])
    assert got == (2, 40_020.5, False)  # bar 1 did not reach 40,050; its close 40,020 moved it


def test_today_cancels_on_a_no_go_gate_and_not_without_it() -> None:
    bars = [FLAT, (40_050.0, 40_060.0, 40_045.0, 40_055.0)]
    assert ep.entry(tape(bars, gate=False), decision(), ep.BY_ID["TODAY"]) == "gate no-go"
    assert ep.entry(tape(bars, gate=False), decision(), ep.BY_ID["TODAY-NG"]) == (1, 40_050.5,
                                                                                 False)  # fmt: skip


def test_a_stop_entry_never_fills_past_its_ten_point_limit() -> None:
    t = tape([FLAT, (40_080.0, 40_090.0, 40_075.0, 40_085.0)])  # a gap 30 points past the trigger
    assert ep.stop_fill(t, 1, 1, 40_050.0) is None
    t = tape([FLAT, (40_080.0, 40_090.0, 40_055.0, 40_085.0)])  # it came back to the limit
    assert ep.stop_fill(t, 1, 1, 40_050.0) == 40_060.0


def test_the_sweep_needs_a_trade_below_the_range_then_a_close_back_inside() -> None:
    bars = [FLAT, (40_000.0, 40_000.0, 39_890.0, 39_895.0),  # swept, closed outside
            (39_895.0, 39_920.0, 39_890.0, 39_915.0),  # back inside: a stop at 39,915
            (39_915.0, 39_930.0, 39_910.0, 39_925.0)]  # fmt: skip
    assert ep.entry(tape(bars), decision(stop=39_800.0), ep.BY_ID["SWEEP"]) == (3, 39_915.5, False)
    assert ep.entry(tape([FLAT] * 4), decision(), ep.BY_ID["SWEEP"]) == (
        "no signal in the decision's lifetime"
    )


def test_the_turn_is_a_close_our_way_after_one_against() -> None:
    bars = [(40_060.0, 40_060.0, 40_040.0, 40_045.0),  # against (the decision's last bar)
            (40_045.0, 40_052.0, 40_044.0, 40_050.0),  # our way: a stop at 40,050
            (40_050.0, 40_060.0, 40_049.0, 40_058.0)]  # fmt: skip
    assert ep.entry(tape(bars), decision(close=40_045.0), ep.BY_ID["TURN"]) == (2, 40_050.5, False)


def test_the_order_expires_at_the_next_five_minute_close() -> None:
    bars = [FLAT] * 11 + [(40_050.0, 40_050.0, 39_990.0, 39_995.0)]
    assert len(ep.window(tape(bars), decision())) == ep.WINDOW_BARS
    assert ep.entry(tape(bars), decision(), ep.BY_ID["WALL"]) == "not reached"


def test_a_bar_that_fills_and_reaches_the_stop_stops_the_trade_taker() -> None:
    t = tape([FLAT, (40_050.0, 40_050.0, 39_840.0, 39_900.0)])
    out = ep.simulate(t, decision(), ep.BY_ID["WALL"])
    assert out.filled and out.maker and out.fill_price == 40_000.0
    usd = 5 * 10_000.0
    exit_price = 39_849.5
    want = usd * (1 / 40_000.0 - 1 / exit_price) - 0.0005 * usd / exit_price
    assert out.pnl_btc == pytest.approx(want)
    assert not out.first_exit and out.ended == "stopped in the fill's bar"
    assert out.stop_bp == pytest.approx(150 / 40_000 * 1e4)


def test_the_first_exit_at_ema9_then_the_rest_at_the_break_even_that_pays_fees() -> None:
    m = market(40_050.0, ema9=40_200.0)
    bars = [FLAT, (40_050.0, 40_210.0, 40_045.0, 40_200.0),  # market entry at 40,050.5
            (40_200.0, 40_200.0, 39_900.0, 39_950.0)]  # fmt: skip
    out = ep.simulate(tape(bars, m=m), decision(), ep.BY_ID["MARKET"])
    assert out.filled and not out.maker and out.first_exit
    assert out.pnl_btc > 0  # one slice at X1, four at a break-even that pays the fees
    assert out.mfe_bp == pytest.approx((40_210.0 - 40_050.5) / 40_050.5 * 1e4)
    # the adverse extreme lived: bar 1's low; bar 2 stopped it at the break-even, above the entry
    assert out.mae_bp == pytest.approx((40_050.5 - 40_045.0) / 40_050.5 * 1e4)
    assert out.tt == "ours ahead"


def test_the_flow_at_the_fill_is_missing_on_spot_bars_never_invented() -> None:
    out = ep.simulate(tape([FLAT, FLAT], agg=False), decision(), ep.BY_ID["MARKET"])
    assert out.tt == "missing"


def test_the_direction_label_is_one_width_our_way_before_one_against() -> None:
    up = [FLAT, (40_050.0, 40_250.0, 40_040.0, 40_240.0)]
    down = [FLAT, (40_050.0, 40_060.0, 39_850.0, 39_860.0)]
    both = [FLAT, (40_050.0, 40_250.0, 39_850.0, 40_000.0)]
    assert ep.direction_label(tape(up), decision()) == "right"
    assert ep.direction_label(tape(down), decision()) == "wrong"
    assert ep.direction_label(tape(both), decision()) == "wrong"  # the worse order
    assert ep.direction_label(tape([FLAT] * 3), decision()) == "neither"


def test_one_trade_at_a_time_skips_decisions_while_one_is_open() -> None:
    ds = [decision(k=i) for i in (0, 5, 12)]
    os_ = [ep.Outcome("X", True, close_k=10, pnl_btc=1.0, notional_btc=1.0),
           ep.Outcome("X", True, close_k=11, pnl_btc=1.0, notional_btc=1.0),
           ep.Outcome("X", True, close_k=20, pnl_btc=1.0, notional_btc=1.0)]  # fmt: skip
    seq = ep.sequence(list(zip(ds, os_, strict=True)))
    assert [d.k for d, _ in seq] == [0, 12]


def test_the_day_bootstrap_is_reproducible_and_brackets_the_mean() -> None:
    pairs = [
        (decision(time=T0 + timedelta(days=i)), ep.Outcome("X", True, pnl_btc=x, notional_btc=1e-4))
        for i, x in enumerate([1e-7, -2e-7, 3e-7, 0.0, 1e-7])
    ]
    lo, hi = ep.by_day_boot(pairs)
    assert (lo, hi) == ep.by_day_boot(pairs)
    assert lo <= 6.0 <= hi  # the mean, 0.6e-7 / 1e-4 x 1e4 = 6 bp
    point, dlo, dhi = ep.diff_boot(pairs, pairs)
    assert point == 0.0 and dlo == 0.0 and dhi == 0.0


def test_the_cache_round_trips(tmp_path: Path) -> None:
    d = decision(right="right")
    res = ep.Results([d], {p.pid: [ep.Outcome(p.pid, False, "not reached")] for p in ep.PLACES},
                     date(2026, 12, 18), date(2026, 12, 18))  # fmt: skip
    path = tmp_path / "c.json"
    ep.save(path, res)
    back = ep.load(path)
    assert back.decisions[0] == d
    assert back.outcomes["WALL"][0].why == "not reached"
    assert math.isnan(back.outcomes["WALL"][0].fill_price)
    text, side = ep.render(back, [], (date(2026, 12, 20), date(2026, 12, 28)))
    assert "every decision" in text and "WALL" in side["places"]


def test_a_live_trade_reads_its_first_fill_and_its_initial_stop() -> None:
    t = {
        "trade_id": "5994734", "side": "sell", "status": "closed", "rule": "rejection",
        "decided_at": "2026-12-28T01:10:00.000Z", "range_low": 49_351.5, "range_high": 49_648.5,
        "stop": 49_189.5, "filled_btc": 0.46, "pnl_btc": 0.00046,
        "events": [
            {"kind": "signal", "stop": 49_642.5, "evidence": {"stop": 49_642.5, "gate": False}},
            {"kind": "entry", "price": 49_300.0},
            {"kind": "entry", "price": 49_250.0},
        ],
    }  # fmt: skip
    lt = ep.live_trade(t)
    assert lt is not None
    assert lt.first_fill == 49_300.0 and lt.stop == 49_642.5 and lt.gate is False
    assert lt.pnl_bp == pytest.approx(10.0)
    assert lt.depth == pytest.approx((49_300.0 - 49_351.5) / 297.0)  # below the range: < 0
    assert ep.live_trade({**t, "status": "open"}) is None
    assert ep.live_trade({**t, "pnl_btc": None}) is None
