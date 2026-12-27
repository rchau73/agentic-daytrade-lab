"""#262 (PRD v3.30 E4 §2, §5, §7): in the trend, EMA 9, SMA 20 and VWAP are pullbacks, not exits;
the re-entry RSI follows the trend; no exit on the wrong side of the market.

One test per Gherkin scenario of the issue, named after it, then the #246 interplay (the entry
range filter and the trend-side filter together), the re-entered slice's own stop, and the bot:
one slice, not two, when a pullback slice (#222) fires on the same candle.

The real numbers are 2026-12-23's (BRT = UTC - 3): trade 5993443, a short at the 47,000 call range
(average 46,984), the 11:30 BRT close 46,694.5 with EMA 9 at 46,834; the 11:45 BRT candle (high
46,666, EMA 9 46,646, RSI 40.5); the 12:00 BRT candle (SMA 20 46,753, high 46,887.5, close 46,685,
RSI 45.1) against trade 5993455, a short of one slice at 46,308.5. The issue gives no open, low or
other averages for those candles: the tests take values that keep the other averages untouched.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig
from agentic_daytrade_lab.trading import continuation, pullback, reentry
from agentic_daytrade_lab.trading.constitution import AccountState, ConstitutionConfig, Intent
from agentic_daytrade_lab.trading.exit_orders import Cancel, Rest, Resting, Skip, rest_calls
from agentic_daytrade_lab.trading.exits import (
    EXIT_SKIPPED,
    SKIPPED_REASON,
    TREND_SIDE_REASON,
    ExitSettings,
    Market5m,
    Position,
    Slice,
    aim,
    journal_lines,
    on_close_5m,
    on_exit_fill,
    on_touch,
    resting_exits,
    skipped_levels,
    targets,
    wrong_side,
)
from agentic_daytrade_lab.trading.reentry import (
    EMA9,
    SMA20,
    VWAP,
    ReentrySettings,
    State,
    reentry_stop,
    rsi_filter,
    vwap_cross,
)


@pytest.fixture(autouse=True)
def _the_2026_12_18_dca_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """These bot scenarios were written with the 2026-12-18 DCA order on, so a build slice never
    competes with the re-entry under test. PRD v3.40 (2026-12-27) removed it by default; the
    scenarios keep it, and `tests/test_no_dca_order.py` covers the new rule."""
    from agentic_daytrade_lab.trading import entries as _entries

    monkeypatch.setattr(
        _entries,
        "DEFAULT_SETTINGS",
        _entries.DEFAULT_SETTINGS.model_copy(update={"dca_order": True}),
    )


ON = reentry.V3_37.model_copy(update={"enabled": True, "rules": "v3.30"})
"""The rule under test: #262's re-entries (v3.30, kept for the comparison replay; v3.31's are
tested in `test_reentry_v331.py`). Re-entries are off live by default. v3.38: these scenarios
read the RSI table of 2026-12-23 (>= 65 / <= 35), now `reentry.V3_37`; U1's band (50-60 / 40-50)
is tested in `test_reentry_v338.py`."""


def assess(
    *args: object, settings: ReentrySettings = ON, **kw: object
) -> tuple[State, reentry.Check]:
    return reentry.assess(*args, settings=settings, **kw)  # type: ignore[arg-type]


FIVE = timedelta(minutes=5)
BRT = timedelta(hours=3)  # BRT = UTC - 3
DAY = datetime(2026, 12, 23, tzinfo=UTC)
CALL_47000 = (46_906.0, 47_094.0)  # 47,000 +- 0.20 %: the short's entry range
PUTS = [(45_908.0, 46_092.0), (46_407.0, 46_593.0)]  # the short's X5 candidates
OFF = ExitSettings(trend_side=False)


def brt(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return DAY.replace(hour=int(h), minute=int(m)) + BRT


def short(
    n: int = 3,
    price: float = 46_984.0,
    entry_range: tuple[float, float] | None = CALL_47000,
    size: float = 1_000.0,
) -> Position:
    p = Position(
        side="short",
        slices=tuple(
            Slice(f"adl-run-1-{i}", price, size, size, price + 300) for i in range(1, n + 1)
        ),
        entry_range=entry_range,
    )
    return aim(p, PUTS, entry_range or CALL_47000, price)


def market(
    close: float,
    ema9: float | None = None,
    sma20: float | None = None,
    vwap: float | None = None,
    at: datetime | None = None,
    lows: tuple[float, ...] = (),
) -> Market5m:
    return Market5m(
        time=at or brt("11:35"),
        close=close,
        ema9=ema9,
        sma20=sma20,
        vwap=vwap,
        rsi=40.0,
        atr=100.0,
        swing_lows=lows,
    )


# --- 1. the exits: X1-X3 only on the target side of the close ----------------------------------


def test_a_short_below_ema_9_has_no_exit_at_ema_9() -> None:
    """Given a short with the 5-minute close at 46,694.5 and EMA 9 at 46,834, then no exit rests
    at EMA 9, and the skipped level is journaled "on the trend side: a pullback, not an exit"."""
    p = short()
    m = market(46_694.5, ema9=46_834.0)
    assert not any("X1" in o.levels for o in resting_exits(p, m))
    assert all(o.price < m.close for o in resting_exits(p, m))
    [skipped] = skipped_levels(p, m)
    assert (skipped.levels, skipped.price, skipped.edge) == (("X1",), 46_834.0, 46_694.5)
    assert skipped.reason == TREND_SIDE_REASON == "on the trend side: a pullback, not an exit"
    d = on_close_5m(p, m)
    [line] = [json.loads(x) for x in journal_lines(d, "BTC")]
    assert line["event"] == EXIT_SKIPPED and line["reason"] == TREND_SIDE_REASON
    assert line["levels"] == ["X1"] and line["price"] == 46_834.0
    assert any(TREND_SIDE_REASON in n for n in d.notes)
    # before the rule, the buy limit rested at X1, above the market: the bug of trade 5993443
    [x1, *_] = resting_exits(p, m, OFF)
    assert x1.levels == ("X1",) and x1.price == 46_834.0 > m.close


def test_the_target_side_levels_stay_exits() -> None:
    """A short's averages below the close are exits, as before; a long mirrors it."""
    p = short()
    m = market(46_850.0, ema9=46_800.0, sma20=46_700.0)
    assert [t.levels for t in targets(p, m)] == [("X1",), ("X2",)]
    assert skipped_levels(p, m) == ()
    long_ = Position("long", (Slice("adl-run-1-1", 40_000.0, 1_000.0, 1_000.0, 39_700.0),))
    up = market(40_300.0, ema9=40_200.0, sma20=40_400.0)  # EMA 9 below a long's close: skipped
    assert [t.levels for t in targets(long_, up)] == [("X2",)]
    assert [k.levels for k in skipped_levels(long_, up)] == [("X1",)]


def test_the_rest_of_a_part_filled_exit_does_not_stay_on_the_trend_side() -> None:
    """A slice that X1 filled in part keeps its remainder at X1 only while X1 is an exit; once
    the close has passed it, the remainder takes the next target like the other slices."""
    p = short(n=2)
    part = replace(
        p,
        slices=(p.slices[0], replace(p.slices[1], size=400.0)),
        steps_taken=1,
        closing=(("adl-run-1-2", 1, ("X1",)),),
        used=frozenset({"X1"}),
    )
    below = market(46_850.0, ema9=46_800.0)  # X1 still under the close: the rest stays there
    assert next((o.step, o.levels) for o in resting_exits(part, below)) == (1, ("X1",))
    above = market(46_700.0, ema9=46_800.0)  # the close went through it: no rest at X1
    assert not any(o.levels == ("X1",) for o in resting_exits(part, above))


# --- 2. the guard --------------------------------------------------------------------------------


def label_of(step: int) -> str:
    return f"adl-run-1-x{step}"


def test_an_exit_never_rests_on_the_wrong_side_of_the_market() -> None:
    """Given a short and an exit level computed above the last price, then no buy limit is
    placed or moved there (whatever level produced it, here X1 with the filter off)."""
    p = short()
    m = market(46_694.5, ema9=46_834.0)
    plan = resting_exits(p, m, OFF)
    calls = rest_calls(plan, {}, label_of, "short", 46_694.5)
    [skip] = [c for c in calls if isinstance(c, Skip)]
    assert skip.order.levels == ("X1",) and skip.last == 46_694.5
    assert not any(isinstance(c, Rest) and c.order.price >= 46_694.5 for c in calls)
    # one already resting under its label is neither moved nor cancelled
    resting = {label_of(1): Resting(46_600.0, 1_000.0)}
    again = rest_calls(plan, resting, label_of, "short", 46_694.5)
    assert not [c for c in again if getattr(c, "label", None) == label_of(1) and not
                isinstance(c, Skip)]  # fmt: skip
    assert not any(isinstance(c, Cancel) for c in again)
    # without a last price nothing is guarded (the call as before #262)
    assert any(isinstance(c, Rest) and c.order.levels == ("X1",) for c in rest_calls(
        plan, {}, label_of))  # fmt: skip


def test_the_guard_mirrors_for_a_long_and_holds_on_the_tick() -> None:
    assert wrong_side("long", 40_000.0, 40_100.0)  # a sell limit below the market
    assert wrong_side("long", 40_100.0, 40_100.0)  # at it: it would fill at once too
    assert not wrong_side("long", 40_100.5, 40_100.0)
    assert wrong_side("short", 46_834.0, 46_694.5)
    assert not wrong_side("short", 46_694.0, 46_694.5)


def test_a_wrong_side_exit_does_not_fill_on_touch_with_the_guard() -> None:
    """The research's exchange: with `last`, an exit on its wrong side is not placed, so the next
    touch does not fill it at its limit."""
    p = short()
    m = market(46_694.5, ema9=46_834.0)
    assert on_touch(p, m, 46_690.0, m.time, OFF).steps  # before: it "filled" at its limit
    assert not on_touch(p, m, 46_690.0, m.time, OFF, last=46_694.5).steps


# --- 3. re-entries ---------------------------------------------------------------------------


def series(
    rows: list[tuple[float, float, float, float]],
    *,
    ema9: list[float | None] | None = None,
    sma20: list[float | None] | None = None,
    vwap: list[float] | None = None,
    rsi: list[float | None] | None = None,
    last_close: datetime | None = None,
) -> IndicatorSet:
    """5-minute candles (open, high, low, close), the last one closing at `last_close`, with the
    averages given (far away when left out)."""
    n = len(rows)
    end = last_close or brt("12:05")
    candles = [
        Candle(end - (n - i) * FIVE, FIVE, o, h, lo, c, 1.0, 1.0, 1)
        for i, (o, h, lo, c) in enumerate(rows)
    ]
    far: list[float | None] = [99_999.0] * n
    v = vwap or [99_999.0] * n
    return IndicatorSet(candles, ema9 or far, sma20 or far, v, v, v, v, v, rsi or [50.0] * n, [])


def short_at(
    i: int, ind: IndicatorSet, open_slices: int = 1, gate: bool = True, **kw: object
) -> tuple[State, reentry.Check]:
    return assess(
        State(), ind, i, "sell", since=ind.candles[0].end, open_slices=open_slices, gate=gate,
        **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def test_a_short_re_enters_at_ema_9_in_the_sell_trend() -> None:
    """Given a short after an intermediate exit, the price pulls back up to EMA 9, RSI 33, the
    flow gate go, then one slice is sold with its stop one tick above the high of the 5-minute
    candle that touched EMA 9."""
    ind = series(
        [(46_700.0, 46_720.0, 46_560.0, 46_600.0), (46_600.0, 46_660.0, 46_580.0, 46_620.0)],
        ema9=[46_700.0, 46_650.0],
        rsi=[30.0, 33.0],
    )
    _, check = short_at(1, ind, open_slices=2)
    signal = check.signal
    assert signal is not None and signal.level == EMA9 and signal.direction == "sell"
    assert (signal.close, signal.high) == (46_620.0, 46_660.0)
    assert signal.stop == 46_660.5  # one tick above the touch candle's high
    assert "RSI 33.0 (≤ 35 at EMA 9)" in signal.reason


def test_a_re_entry_before_the_first_exit_2026_12_23_12_00_brt() -> None:
    """Given a short of one slice at 46,308.5 with no exit yet, the 12:00 BRT candle reaching
    SMA 20 (46,753) with a high of 46,887.5, closing at 46,685, RSI 45.1, the flow gate go, then
    at that candle's close one slice is sold, with its stop at 46,888."""
    ind = series(
        [(46_500.0, 46_640.0, 46_480.0, 46_600.0), (46_610.0, 46_887.5, 46_600.0, 46_685.0)],
        ema9=[46_560.0, 46_640.0],  # the close above it: no trend-side touch of EMA 9
        sma20=[46_760.0, 46_753.0],
        rsi=[40.0, 45.1],
        last_close=brt("12:05"),
    )
    _, check = short_at(1, ind, open_slices=1)
    signal = check.signal
    assert signal is not None and signal.level == SMA20
    assert signal.time == brt("12:05")  # decided at the candle's close
    assert (signal.close, signal.stop) == (46_685.0, 46_888.0)
    assert "RSI 45.1 (40-60 at SMA 20)" in signal.reason
    # the slice: one of B / 5, a re-entry for the constitution (C4 refuses it past the target)
    account = AccountState(b=10_000.0, b_btc=0.2, day_pnl_btc=0.0, week_pnl_btc=0.0,
                           open_slices=1, data_age={
        "candles_30s": timedelta(0), "walls": timedelta(0), "flow": timedelta(0)})  # fmt: skip
    config = ConstitutionConfig()
    amount, why = pullback.slice_amount(account, (), 46_685.0, 46_888.0, 2_000.0, config, None,
                                        brt("12:05"), Intent.REENTRY)  # fmt: skip
    assert (amount, why) == (2_000.0, None)
    won = replace(account, day_pnl_btc=0.2 * config.daily_target_pct + 1e-6)
    amount, why = pullback.slice_amount(won, (), 46_685.0, 46_888.0, 2_000.0, config, None,
                                        brt("12:05"), Intent.REENTRY)  # fmt: skip
    assert amount == 0.0 and why is not None and "C4" in why


def test_rsi_outside_the_band_no_re_entry_2026_12_23_11_45_brt() -> None:
    """Given a short, and the 11:45 BRT candle touching EMA 9 (46,646) with RSI 40.5, then no
    re-entry at EMA 9."""
    ind = series(
        [(46_700.0, 46_720.0, 46_600.0, 46_640.0), (46_630.0, 46_666.0, 46_560.0, 46_600.0)],
        ema9=[46_690.0, 46_646.0],
        rsi=[38.0, 40.5],
        last_close=brt("11:50"),
    )
    _, check = short_at(1, ind)
    assert check.signal is None
    assert check.notes == (
        "high 46,666.0 ≥ EMA 9 46,646.0, close 46,600.0 back below it, but RSI 40.5 (≤ 35 at "
        "EMA 9)",
    )


VWAP_ROWS = [
    (46_750.0, 46_800.0, 46_700.0, 46_780.0),  # above the VWAP (46,750)
    (46_760.0, 46_770.0, 46_650.0, 46_680.0),  # the cross: a close below it
    (46_680.0, 46_720.0, 46_600.0, 46_620.0),  # below, no touch
    (46_630.0, 46_760.0, 46_610.0, 46_700.0),  # the retest: high >= VWAP, close back below
    (46_700.0, 46_755.0, 46_650.0, 46_690.0),  # a second retest of the same cross
]


def test_a_vwap_retest_re_enters_a_short() -> None:
    """Given a short, a 5-minute close below the VWAP after closes above it, and a later candle
    whose high reaches the VWAP and closes back below it, the flow gate go, then one slice is
    sold at that candle's close, with its stop one tick above that candle's high."""
    ind = series(VWAP_ROWS, vwap=[46_750.0] * 5, rsi=[80.0] * 5)  # no RSI filter at VWAP
    assert vwap_cross(ind, 3, "sell", ind.candles[0].end) == 1
    state, check = short_at(3, ind)
    signal = check.signal
    assert signal is not None and signal.level == VWAP
    assert (signal.close, signal.stop) == (46_700.0, 46_760.5)
    assert signal.cross == ind.candles[1].end
    # one re-entry per cross: the next retest of the same cross is a note
    _, again = assess(state, ind, 4, "sell", since=ind.candles[0].end, open_slices=2, gate=True)
    assert again.signal is None and "already re-entered" in again.notes[0]
    # a time limit from the cross, when set
    limited = ReentrySettings(enabled=True, vwap_retest_max_candles=1)
    _, late = short_at(3, ind, settings=limited)
    assert late.signal is None and "limit 1" in late.notes[0]


def test_a_close_across_the_vwap_voids_the_cross() -> None:
    rows = [*VWAP_ROWS[:2], (46_690.0, 46_790.0, 46_680.0, 46_770.0), VWAP_ROWS[3]]
    ind = series(rows, vwap=[46_750.0] * 4)
    _, check = short_at(3, ind)
    assert check.signal is None  # the retest candle is itself the cross after the close above


def test_a_vwap_touch_without_an_earlier_cross_is_not_a_re_entry() -> None:
    """Given a short where every close has been below the VWAP since the trade began, when a
    candle's high touches the VWAP and closes below it, then no VWAP re-entry."""
    rows = [(46_700.0, 46_720.0, 46_600.0, 46_650.0)] * 3 + [VWAP_ROWS[3]]
    ind = series(rows, vwap=[46_750.0] * 4)
    _, check = short_at(3, ind)
    assert check.signal is None and "no cross before it in the trade" in check.notes[0]
    # a cross before the trade began does not count either
    ind = series(VWAP_ROWS[:4], vwap=[46_750.0] * 4)
    since = ind.candles[2].end
    assert vwap_cross(ind, 3, "sell", since) is None
    _, check = assess(State(), ind, 3, "sell", since=since, open_slices=1, gate=True)
    assert check.signal is None


def test_a_long_re_enters_at_ema_9_only_with_rsi_at_least_65() -> None:
    """Given a long after an intermediate exit, a pullback to EMA 9 with RSI 50, then no
    re-entry at EMA 9 (and at 66 there is)."""
    rows = [(40_300.0, 40_320.0, 40_180.0, 40_280.0), (40_280.0, 40_300.0, 40_190.0, 40_260.0)]
    for rsi, fires in ((50.0, False), (64.9, False), (65.0, True), (66.0, True)):
        ind = series(rows, ema9=[40_150.0, 40_200.0], rsi=[60.0, rsi])
        _, check = assess(State(), ind, 1, "buy", since=ind.candles[0].end, open_slices=2,
                          gate=True)  # fmt: skip
        assert check.fired is fires, rsi
        if check.signal is not None:
            assert check.signal.stop == 40_189.5  # one tick below the touch candle's low


def test_the_continuation_entry_uses_the_same_table() -> None:
    """Given a trend-continuation buy and a touch of EMA 9 with RSI 67, then the continuation
    entry is allowed (the 2026-12-18 replay: tests/test_continuation.py, the RSI set to 67)."""
    settings = continuation.DEFAULT_CONTINUATION
    assert (settings.ema9_buy_rsi_min, settings.ema9_sell_rsi_max) == (65.0, 35.0)
    assert continuation._rsi_filter("EMA 9", True, 67.0, settings)[0]
    assert not continuation._rsi_filter("EMA 9", True, 34.0, settings)[0]
    assert continuation._rsi_filter("EMA 9", False, 33.0, settings)[0]
    for level, rsi in ((EMA9, 67.0), (EMA9, 30.0), (SMA20, 45.0), (SMA20, 61.0), (VWAP, 90.0)):
        for buy in (True, False):
            mine = continuation._rsi_filter(level, buy, rsi, settings)
            table = rsi_filter(level, buy, rsi, ema9_buy_min=65.0, ema9_sell_max=35.0,
                               sma20_band=(40.0, 60.0))  # fmt: skip
            assert mine == table


def test_no_re_entry_without_the_gate_a_slice_open_or_room_in_c2() -> None:
    ind = series(
        [(46_700.0, 46_720.0, 46_560.0, 46_600.0), (46_600.0, 46_660.0, 46_580.0, 46_620.0)],
        ema9=[46_700.0, 46_650.0],
        rsi=[30.0, 33.0],
    )
    assert short_at(1, ind, gate=False)[1].failed == ("flow",)
    assert short_at(1, ind, open_slices=0)[1].failed == ("no slice open",)
    assert short_at(1, ind, open_slices=4, working=1)[1].failed == ("5 slices",)
    off = ReentrySettings(enabled=False)
    assert short_at(1, ind, settings=off)[1].failed == ("off",)


def test_the_stop_is_one_tick_beyond_the_touch_candle() -> None:
    assert reentry_stop("sell", 46_887.5, 46_600.0, 0.5) == 46_888.0
    assert reentry_stop("sell", 46_887.2, 46_600.0, 0.5) == 46_888.0  # on the tick, away
    assert reentry_stop("buy", 40_300.0, 40_190.0, 0.5) == 40_189.5
    assert reentry.safe_trigger("sell", 46_685.0, 46_888.0)
    assert not reentry.safe_trigger("sell", 46_890.0, 46_888.0)


def test_a_re_entered_slice_keeps_its_own_stop_and_adds_one_exit() -> None:
    """The break-even moves after an exit leave the re-entered slice out (its stop one tick
    beyond its touch candle); it is one more open slice: one more exit (1 = 1)."""
    p = short(n=3)
    m = market(46_850.0, ema9=46_800.0, sma20=46_700.0, vwap=46_600.0)
    before = len(resting_exits(p, m))
    again = Slice("adl-run-1-4", 46_820.0, 1_000.0, 1_000.0, 46_888.0)
    p2 = replace(p, slices=(*p.slices, again), own_stops=frozenset({again.label}))
    assert len(resting_exits(p2, m)) == before + 1
    [first, *_] = resting_exits(p2, m)
    closed = first.allocations[0][0]
    reduced = replace(
        p2, slices=tuple(replace(s, size=0.0) if s.label == closed else s for s in p2.slices)
    )
    d = on_exit_fill(reduced, first.step, first.levels, first.price, first.size, m.time)
    moved = {mv.label for mv in d.stop_moves}
    assert again.label not in moved and moved
    assert {s.label: s.stop for s in d.position.slices}[again.label] == 46_888.0


# --- the #246 interplay: both filters together -----------------------------------------------


def test_the_entry_range_filter_and_the_trend_side_filter_together() -> None:
    """A short entered at the 47,000 call range: EMA 9 inside the range is skipped for #246,
    SMA 20 above the close for #262, VWAP past the edge and below the close is the first exit.
    A level both would skip is journaled once, for the range (#246 first)."""
    p = short(price=47_050.0)
    m = market(46_800.0, ema9=46_950.0, sma20=46_850.0, vwap=46_750.0)
    assert [t.levels for t in targets(p, m)] == [("X3",)]
    reasons = {k.levels[0]: k.reason for k in skipped_levels(p, m)}
    assert reasons == {"X1": SKIPPED_REASON, "X2": TREND_SIDE_REASON}
    [first, *_] = resting_exits(p, m)
    assert first.levels == ("X3",) and first.price < m.close
    d = on_close_5m(p, m)
    lines = [json.loads(x) for x in journal_lines(d)]
    assert [(x["levels"], x["reason"]) for x in lines] == [
        (["X1"], SKIPPED_REASON),
        (["X2"], TREND_SIDE_REASON),
    ]
    # off, each filter alone
    assert ("X2",) in [t.levels for t in targets(p, m, OFF)]
    alone = ExitSettings(beyond_entry_range=False)
    assert [t.levels for t in targets(p, m, alone)] == [("X3",)]  # X1 above the close too
    assert [k.reason for k in skipped_levels(p, m, alone)] == [TREND_SIDE_REASON] * 2


def test_the_replay_switch_runs_both_rule_sets() -> None:
    assert ReplayConfig().averages_pullbacks is True
    assert ReplayConfig(averages_pullbacks=False).averages_pullbacks is False


# --- the bot: the re-entry's live entry, one slice not two -----------------------------------


def test_the_bot_places_one_slice_with_the_re_entry_stop_not_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long of one slice, no exit yet: at the 5-minute close a re-entry at EMA 9 and a pullback
    slice (#222, live) fire on the same candle. One entry is placed, the re-entry's, its stop one
    tick below the touch candle's low; the pullback slice is journaled as skipped; the slice is
    kept out of the break-even moves."""
    from tests.test_bot import RUN, SLICE, World, run
    from tests.test_pullback import fire_at_the_next_5m_close, one_slice_until_the_5m_close

    fire_at_the_next_5m_close(monkeypatch, 43_600.0, 43_640.0)

    def fake(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        c = ind.candles[i]
        signal = reentry.Signal("buy", EMA9, 43_610.0, c.end, 43_630.0, 43_645.0, 43_600.0,
                                43_640.0, 66.0, 43_599.5, "re-entry at EMA 9 (test)")  # fmt: skip
        return state, reentry.Check(signal, signal.reason)

    monkeypatch.setattr(reentry, "assess", fake)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="live"))
        bot = world.bot
        assert bot is not None and bot.trade is not None and world.client is not None
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        entries = [c for c in world.entry_calls() if c["label"] == label]
        assert len(entries) == 1 and entries[0]["amount"] == SLICE
        [line] = [x for x in world.events("slice") if x.get("reentry")]
        assert (line["trigger"], line["stop"], line["level"]) == (43_640.0, 43_599.5, EMA9)
        assert not [x for x in world.events("slice") if x.get("pullback")]
        [skipped] = world.events(pullback.LIVE_EVENT)
        assert skipped["status"] == "skipped" and "one slice, not two" in skipped["reason"]
        [signal] = world.events(reentry.EVENT)
        assert signal["status"] == "signal" and signal["stop"] == 43_599.5
        assert label in trade.meta.own_stops
        position = bot.position()
        assert position is not None and label in position.own_stops
        await world.client.close()

    run(scenario)


def test_the_bot_journals_a_guarded_exit_once_and_sends_nothing(tmp_path: Path) -> None:
    """The guard in the bot: an exit planned on the wrong side of the last 30 s close (here X4, a
    swing high the price has already passed, #246 switched off to keep it) is not sent; one `exit
    order` line with action "skip", once per price, however often the plan is made again."""
    from tests.test_bot import World, run
    from tests.test_pullback import one_slice_until_the_5m_close

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot = world.bot
        assert bot is not None and bot.trade is not None and world.client is not None
        bot.exit_settings = replace(bot.exit_settings, beyond_entry_range=False)
        assert bot.market is not None
        bot.market = replace(bot.market, close=43_640.0, ema9=None, sma20=None, vwap=None,
                             swing_highs=(43_620.0,))  # fmt: skip
        bot.last_price = 43_640.0
        now = bot.market.time + timedelta(seconds=1)
        for _ in range(3):
            await bot._rest_exits(now)
        skips = [x for x in world.events("exit order") if x.get("action") == "skip"]
        assert len(skips) == 1 and skips[0]["price"] == 43_620.0 and skips[0]["last"] == 43_640.0
        assert skips[0]["levels"] == ["X4"]
        resting = world.client.state.resting_exits
        assert all(o.price > 43_640.0 for o in resting.values())
        await world.client.close()

    run(scenario)
