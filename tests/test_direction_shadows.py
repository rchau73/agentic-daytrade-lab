"""The direction shadows, pure (PRD v3.48, `docs/product/decisions/2026-12-30-sigma-and-phase-a-
shadows.md`; tier 2, record and shadow, no live rule change, no orders).

The decision, quoted (sigma for its sign): "Record the sigma distance with every 5-minute
decision [...] in range widths and in bp; which level it is (+1, -1, +2, -2 sigma)"; "Shadow
'sigma defence' (insight 3). When the wall range is within one range width of a ±1 sigma or ±2
sigma level, the shadow takes the wall's defence: look to buy at a put range, look to sell at a
call range. That holds in either gamma regime, and when the live rules would choose otherwise";
"Shadow 'phase A' (insight 5) [...] takes the live decision only when the range is in phase A,
and stands aside otherwise".

Covered here: the sigma distance (which level, widths, bp, the band, missing sigma), each
shadow's decision (when it fires and when it does not), and the simulated trade (its fills, its
exits and its result net of fees, never an order: nothing here holds an order client).
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.sigma import SigmaDistance, sigma_distance
from agentic_daytrade_lab.data.wyckoff import WyState
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.trading import entries, exits, playbook
from agentic_daytrade_lab.trading.continuation import REASON
from agentic_daytrade_lab.trading.entries import Context, EntrySettings, SliceSize
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule
from tests.test_bot import flow_rows, wall_row
from tests.test_entries import account

T = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
HALF = timedelta(seconds=30)
LEVELS = {-2: 43_000.0, -1: 43_520.0, 0: 44_000.0, 1: 44_480.0, 2: 45_000.0}
"""A day's levels: the open 44,000 and sd 480; -1 sigma, 43,520, lies inside the put range."""
CTX = Context(account(), SliceSize(200.0), EntrySettings())


def decide(close: float, regime: str = POSITIVE, low: float | None = None) -> Decision:
    walls = replace(wall_row(T - timedelta(minutes=1)), regime=regime)
    lo = close - 20 if low is None else low
    c5 = Candle(T - FIVE, FIVE, close + 50, close + 60, lo, close, 500, 500, 10)
    return playbook.decide(c5, walls, [], T)


def reading(d: Decision, levels: dict[int, float] | None = LEVELS, phase: str = "B") -> dr.Reading:
    wall = d.snapshot.wall
    s = None if wall is None else sigma_distance(levels, wall.low, wall.high, d.snapshot.close)
    missing = dr.NO_RANGE if wall is None else None if s is not None else dr.NO_SIGMA
    return dr.Reading(s, missing, WyState(phase, None, 43_400.0, 43_800.0, 43_600.0, 3))


def bar(start: datetime, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(start, HALF, o, h, low, c, 500, 500, 5)


# --- the sigma distance ---------------------------------------------------------------------------


def test_the_sigma_distance_names_the_nearest_level_in_widths_and_bp() -> None:
    # the put range 43,300-43,700 (width 400): -1 sigma 43,520 is inside it
    s = sigma_distance(LEVELS, 43_300.0, 43_700.0, 43_600.0)
    assert s == SigmaDistance(-1, 43_520.0, 0.0, pytest.approx(20 / 43_600 * 1e4))
    assert s is not None and s.name == "-1\u03c3" and s.near and s.band == "under 0.5 width"
    # the call range 45,300-45,700: +2 sigma 45,000 is 300 below it, 0.75 widths
    s = sigma_distance(LEVELS, 45_300.0, 45_700.0, 45_400.0)
    assert s is not None and (s.k, s.name, s.widths) == (2, "+2\u03c3", 0.75)
    assert s.bp == pytest.approx(500 / 45_400 * 1e4) and s.band == "0.5-1 width"
    # the open is not a level: a range around 44,000 measures to ±1 sigma (a tie: the lower)
    s = sigma_distance(LEVELS, 43_900.0, 44_100.0, 44_000.0)
    assert s is not None and s.k == -1 and s.widths == pytest.approx(1.9) and not s.near
    assert s.band is None


def test_no_sigma_for_the_day_is_missing_never_zero() -> None:
    assert sigma_distance(None, 43_300.0, 43_700.0, 43_600.0) is None
    assert sigma_distance(LEVELS, None, None, 43_600.0) is None
    d = decide(43_600.0)
    fields = reading(d, None).fields()
    assert fields["sigma_missing"] == dr.NO_SIGMA
    assert all(fields[k] is None for k in ("sigma_level", "sigma_widths", "sigma_bp", "sigma_k"))
    between = decide(44_500.0)  # between the put and the call ranges: no wall range
    assert reading(between).fields()["sigma_missing"] == dr.NO_RANGE


def test_the_decision_s_fields_carry_the_level_widths_bp_and_phase() -> None:
    fields = reading(decide(43_600.0)).fields()
    assert fields["sigma_level"] == "-1\u03c3" and fields["sigma_k"] == -1
    assert fields["sigma_widths"] == 0.0 and fields["sigma_price"] == 43_520.0
    assert fields["sigma_bp"] == pytest.approx(4.59, abs=0.01)
    assert fields["sigma_missing"] is None and fields["wyckoff_phase"] == "B"


# --- the shadow "sigma defence" -----------------------------------------------------------------


def test_sigma_defence_buys_a_put_range_near_sigma_where_negative_gamma_blocks_the_live() -> None:
    d = decide(43_600.0, NEGATIVE)
    assert d.action is Action.NOTHING and d.reason.startswith("negative gamma: no buys")
    sd = dr.sigma_defence(d, reading(d), swings=[], live_build=None)
    assert sd.side == "buy" and sd.build is not None
    assert (sd.build.range_low, sd.build.range_high) == (43_300.0, 43_700.0)
    assert "the wall's defence, buy" in sd.reason


def test_sigma_defence_sells_a_call_range_when_the_live_continuation_buys() -> None:
    d = decide(45_400.0)
    assert d.action is Action.LOOK_TO_SELL
    up = replace(d, action=Action.LOOK_TO_BUY, rule=Rule.CONTINUATION, reason=f"{REASON} up")
    sd = dr.sigma_defence(up, reading(up), swings=[], live_build=None)
    assert sd.side == "sell" and sd.build is not None and sd.build.direction == "sell"
    assert "(the live decision: look to buy)" in sd.reason


def test_sigma_defence_takes_the_live_build_when_it_is_the_same_side() -> None:
    d = decide(43_600.0)
    live = entries.start_build(d, dr.trade_number(T), swings=[])
    sd = dr.sigma_defence(d, reading(d), swings=[], live_build=live)
    assert sd.side == "buy" and sd.build is live


def test_sigma_defence_stands_aside_far_from_sigma_without_sigma_or_a_range() -> None:
    d = decide(43_600.0)
    far = {k: v + 2_000 for k, v in LEVELS.items()}
    assert dr.sigma_defence(d, reading(d, far), swings=[], live_build=None).side is None
    none = dr.sigma_defence(d, reading(d, None), swings=[], live_build=None)
    assert (none.side, none.reason) == (None, dr.NO_SIGMA)
    between = decide(44_500.0)
    assert dr.sigma_defence(between, reading(between), swings=[], live_build=None).side is None


# --- the shadow "phase A" -----------------------------------------------------------------------


def test_phase_a_takes_the_live_decision_only_in_phase_a() -> None:
    d = decide(43_600.0)
    live = entries.start_build(d, dr.trade_number(T), swings=[])
    a = dr.phase_a(d, reading(d, phase="A"), live_build=live)
    assert a.side == "buy" and a.build is live
    for phase in ("B", "C", "D/E up", "outside", "none"):
        assert dr.phase_a(d, reading(d, phase=phase), live_build=live).side is None
    assert dr.phase_a(d, dr.Reading(None, None, None), live_build=live).side is None


def test_phase_a_stands_aside_without_a_live_look_to() -> None:
    blocked = decide(43_600.0, NEGATIVE)
    assert dr.phase_a(blocked, reading(blocked, phase="A"), live_build=None).side is None
    d = decide(43_600.0)
    cont = replace(d, rule=Rule.CONTINUATION)
    found = dr.phase_a(cont, reading(cont, phase="A"), live_build=None)
    assert found.side is None and "pullback" in found.reason


# --- the simulated trade ------------------------------------------------------------------------


def slice_(trigger: float) -> entries.Slice:
    return entries.Slice(1, trigger, trigger + 10, trigger - 500, 200.0, T)


def test_a_working_stop_fills_through_its_trigger_within_its_slip() -> None:
    s = slice_(43_600.0)
    assert dr.pending_fill(s, bar(T, 43_590, 43_599, 43_580, 43_595), "buy") is None
    assert dr.pending_fill(s, bar(T, 43_590, 43_601, 43_580, 43_595), "buy") == 43_600.0
    assert dr.pending_fill(s, bar(T, 43_605, 43_620, 43_600, 43_615), "buy") == 43_605.0
    assert dr.pending_fill(s, bar(T, 43_615, 43_620, 43_612, 43_615), "buy") is None  # slip
    sell = replace(s, limit=43_590.0)
    assert dr.pending_fill(sell, bar(T, 43_605, 43_610, 43_599, 43_600), "sell") == 43_600.0
    assert dr.pending_fill(sell, bar(T, 43_585, 43_590, 43_580, 43_585), "sell") is None


def a_trade() -> dr.SimTrade:
    d = decide(43_600.0, NEGATIVE)
    sd = dr.sigma_defence(d, reading(d), swings=[], live_build=None)
    t = dr.SimTrade.start(sd, NEGATIVE, reading(d).fields(), None)
    assert t.first(flow_rows(T), CTX, T) == []
    assert t.build.pending is not None and t.build.pending.trigger == 43_600.0
    return t


RANGES = [(45_300.0, 45_700.0), (46_300.0, 46_700.0)]
RULES = replace(exits.DEFAULT_EXIT_SETTINGS, wall_ladder=False)
MARKET = exits.Market5m(time=T, close=43_600, ema9=None, sma20=None, vwap=None, rsi=50, atr=40)


def test_the_simulated_trade_fills_and_is_stopped_net_of_fees() -> None:
    t = a_trade()
    assert t.id == f"SD-{dr.trade_number(T)}"
    lines = t.bar(bar(T, 43_600, 43_640, 43_595, 43_630), MARKET, RANGES, [], RULES,
                  flow_rows(T + HALF), CTX)  # fmt: skip
    assert [e for e, _ in lines] == ["entry"]
    assert t.shadow.position.slices[0].fill_price == 43_600.0
    assert t.shadow.position.x5 == (45_300.0, 45_700.0)  # aimed at the fill's close
    lines = t.bar(bar(T + HALF, 43_630, 43_632, 43_000, 43_050), MARKET, RANGES, [], RULES,
                  flow_rows(T + 2 * HALF), CTX)  # fmt: skip
    [stop] = [f for e, f in lines if e == "exit"]
    assert stop["exit"] == "stop" and stop["final"] is True
    assert stop["price"] == 43_099.5  # the trade's swing stop (the edge), a tick worse
    gross = 200.0 * (1 / 43_600 - 1 / 43_099.5)
    fees = 200.0 * RULES.taker_fee / 43_600 + 200.0 * RULES.taker_fee / 43_099.5
    assert stop["result_btc"] == pytest.approx(gross - fees)
    assert t.done and t.build.ended == "stopped out"


def test_the_simulated_trade_exits_at_its_target_and_its_state_says_so() -> None:
    t = a_trade()
    t.bar(bar(T, 43_600, 43_640, 43_595, 43_630), MARKET, RANGES, [], RULES, flow_rows(T + HALF),
          CTX)  # fmt: skip
    lines = t.bar(bar(T + HALF, 43_630, 45_710, 43_625, 45_650), MARKET, RANGES, [], RULES,
                  flow_rows(T + 2 * HALF), CTX)  # fmt: skip
    exits_ = [f for e, f in lines if e == "exit"]
    assert exits_ and exits_[0]["exit"] == "first exit" and exits_[0]["levels"] == ["X5"]
    assert any(f.get("build_ended") == "exit 1 taken" for e, f in lines if e == "update")
    state = t.state()
    assert state["setup"] == dr.SIGMA_DEFENCE and state["regime"] == NEGATIVE
    assert state["sigma_band"] == "under 0.5 width" and state["sigma_level"] == "-1\u03c3"
    assert "never an order" in state["size_note"] and state["not_played"]


def test_the_build_ends_at_a_close_where_the_shadow_does_not_decide_the_same_side() -> None:
    t = a_trade()
    again = dr.ShadowDecision(dr.SIGMA_DEFENCE, T + FIVE, "buy", "again")
    assert t.next_decision(again, T + FIVE) == [] and t.build.ended is None
    aside = dr.ShadowDecision(dr.SIGMA_DEFENCE, T + FIVE, None, "far from sigma")
    t.next_decision(aside, T + FIVE)
    assert t.build.ended == "5-minute decision: far from sigma"
    assert t.done  # no slice filled: no trade


def test_a_restart_takes_back_the_held_slices() -> None:
    t = a_trade()
    t.bar(bar(T, 43_600, 43_640, 43_595, 43_630), MARKET, RANGES, [], RULES, flow_rows(T + HALF),
          CTX)  # fmt: skip
    record = {"trade": t.id, "setup": t.setup, "state": t.state()}
    back = dr.restore(record, dr.SIGMA_DEFENCE)
    assert back.id == t.id and back.shadow.position.slices == t.shadow.position.slices
    assert back.build.ended is not None and back.regime == NEGATIVE
    assert back.reading["sigma_level"] == "-1\u03c3"
