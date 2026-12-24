"""#267 (PRD v3.31 E4 §7): re-entries decided on 5 minutes and entered on 30 seconds, with a
30-second stop, a time stop, a strong-trend filter, none after or beyond X5, and no VWAP cross or
retest in the first UTC hour.

One test per Gherkin scenario of the issue, named after it, then the bot (the entry from the next
30 s close, its move, the time stop at market) and the replay's switch.

The dates are the issue's (BRT = UTC - 3): 2026-11-06 11:30 BRT (EMA 9 75,573, SMA 20 75,734, a
gap of 161 under the mean body), 2026-12-08 trade 5989109 (a short whose exit filled at X5 at
11:42 BRT) and 2026-11-25 21:05 BRT (00:05 UTC on the 26th). The issue gives no other prices for
those candles: the tests take values that keep the rest of the rule out of the way.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.research import averages_pullbacks as ap
from agentic_daytrade_lab.research.playbook_replay import Fill, ReplayConfig, ReplayTrade
from agentic_daytrade_lab.trading import exits, pullback, reentry
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.exits import Position, Slice
from agentic_daytrade_lab.trading.reentry import (
    EMA9,
    SMA20,
    VWAP,
    ReentrySettings,
    State,
)

ON = ReentrySettings(enabled=True)  # v3.31, the default rules; off live by default
V330 = ReentrySettings(enabled=True, rules="v3.30")
FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
BRT = timedelta(hours=3)


def series(
    rows: list[tuple[float, float, float, float]],
    last_close: datetime,
    *,
    ema9: list[float | None],
    sma20: list[float | None],
    vwap: list[float],
    rsi: list[float | None] | None = None,
) -> IndicatorSet:
    """5-minute candles (open, high, low, close), the last one closing at `last_close`."""
    n = len(rows)
    candles = [
        Candle(last_close - (n - i) * FIVE, FIVE, o, h, lo, c, 1.0, 1.0, 1)
        for i, (o, h, lo, c) in enumerate(rows)
    ]
    return IndicatorSet(candles, ema9, sma20, vwap, vwap, vwap, vwap, vwap, rsi or [50.0] * n, [])


def assess(
    ind: IndicatorSet, direction: Direction, settings: ReentrySettings = ON, **kw: Any
) -> reentry.Check:
    _, check = reentry.assess(
        State(), ind, len(ind.candles) - 1, direction, since=ind.candles[0].start,
        open_slices=2, gate=True, settings=settings, **kw,
    )  # fmt: skip
    return check


# --- the entry on 30 seconds ----------------------------------------------------------------


def armed_short() -> reentry.Signal:
    """A short armed by an SMA 20 touch at a 5-minute close, in a strong sell trend."""
    rows = [(46_900.0, 46_910.0, 46_780.0, 46_800.0)] * 4 + [
        (46_760.0, 46_850.0, 46_700.0, 46_740.0)
    ]
    ind = series(rows, datetime(2026, 12, 23, 15, 0, tzinfo=UTC), ema9=[46_760.0] * 5,
                 sma20=[46_845.0] * 5, vwap=[47_000.0] * 5, rsi=[45.0] * 5)  # fmt: skip
    check = assess(ind, "sell")
    assert check.signal is not None, check.reason
    return check.signal


def test_the_entry_is_on_30_seconds_not_at_the_5_minute_close() -> None:
    """Given a short armed by an SMA 20 touch at a 5-minute close, the flow gate go, when the next
    30-second candle closes at 46,700 with a high of 46,720, then a sell-stop rests at 46,700 with
    its stop at 46,720.5."""
    signal = armed_short()
    assert signal.level == SMA20 and signal.on_30s
    assert signal.data()["stop"] is None and signal.data()["entry"] == "30 s"
    assert "armed until the next 5-minute close" in signal.reason
    assert reentry.entry_stop(signal, 46_720.0, 46_690.0, ON) == 46_720.5
    assert reentry.safe_trigger("sell", 46_700.0, 46_720.5)
    # v3.30 kept for the comparison: the stop beyond the 5-minute touch candle
    old = replace(signal, on_30s=False)
    assert reentry.entry_stop(old, 46_720.0, 46_690.0, V330) == old.stop == 46_850.5


def test_the_time_stop() -> None:
    """Given a re-entered short filled at 46,700, when the third 30-second close after the fill is
    46,705, then the re-entered slice closes at market and the journal says "reentry time
    stop"."""
    fill = datetime(2026, 12, 23, 15, 0, 41, tzinfo=UTC)  # inside 15:00:30-15:01:00
    due = reentry.time_stop_at(fill, ON)
    assert due == datetime(2026, 12, 23, 15, 2, 0, tzinfo=UTC)  # 15:01:00, 15:01:30, 15:02:00
    assert reentry.time_stop_due("sell", 46_700.0, 46_705.0)
    assert reentry.time_stop_due("sell", 46_700.0, 46_700.0)  # not beyond the entry
    assert not reentry.time_stop_due("sell", 46_700.0, 46_699.5)  # in the trade's favour
    assert reentry.time_stop_due("buy", 46_700.0, 46_700.0)
    reason = reentry.time_stop_reason("sell", 46_700.0, 46_705.0, 3)
    assert reason.startswith("reentry time stop")
    assert reentry.time_stop_at(fill, V330) is None  # no time stop in v3.30
    assert reentry.time_stop_at(fill, ReentrySettings(time_stop_candles=None)) is None


def test_no_re_entry_without_a_strong_trend_2026_11_06_11_30_brt() -> None:
    """Given a short, EMA 9 75,573, SMA 20 75,734, the last 5 bodies averaging more than 161, then
    no re-entry: EMA 9 is not apart from SMA 20 by the average body."""
    close = datetime(2026, 11, 6, 11, 30, tzinfo=UTC) + BRT
    bodies = [(75_800.0, 75_820.0, 75_620.0, 75_630.0)] * 4  # bodies of 170
    touch = (75_640.0, 75_600.0, 75_450.0, 75_470.0)  # high above EMA 9, close below: body 170
    ind = series([*bodies, touch], close, ema9=[75_573.0] * 5, sma20=[75_734.0] * 5,
                 vwap=[76_000.0] * 5, rsi=[30.0] * 5)  # fmt: skip
    check = assess(ind, "sell")
    assert check.signal is None and "trend" in check.failed
    assert "EMA 9 is not apart from SMA 20 by the average body (161.0 < 170.0)" in check.reason
    assert assess(ind, "sell", V330).signal is not None  # v3.30 had no trend filter
    # with bodies of 150 the gap of 161 is enough
    calm = [(75_780.0, 75_800.0, 75_620.0, 75_630.0)] * 4 + [
        (75_620.0, 75_640.0, 75_450.0, 75_470.0)
    ]
    candles = [
        replace(c, open=o, high=h, low=lo, close=cl)
        for c, (o, h, lo, cl) in zip(ind.candles, calm, strict=True)
    ]
    ind2 = replace(ind, candles=candles)
    ok = assess(ind2, "sell")
    assert ok.signal is not None and ok.signal.level == EMA9 and "a strong trend" in ok.reason


def test_the_strong_trend_needs_the_order_and_the_vwap() -> None:
    close = datetime(2026, 11, 6, 14, 30, tzinfo=UTC)
    rows = [(75_500.0, 75_520.0, 75_480.0, 75_490.0)] * 4 + [
        (75_560.0, 75_600.0, 75_450.0, 75_470.0)
    ]
    ind = series(rows, close, ema9=[75_573.0] * 5, sma20=[75_734.0] * 5, vwap=[75_400.0] * 5,
                 rsi=[30.0] * 5)  # fmt: skip
    strong, why = reentry.strong_trend(ind, 4, "sell")
    assert not strong and "the close is not below the VWAP" in why
    flipped = replace(ind, sma20=[75_500.0] * 5, vwap=[76_000.0] * 5)
    strong, why = reentry.strong_trend(flipped, 4, "sell")
    assert not strong and "EMA 9 75,573.0 is not below SMA 20" in why


def short_position(at_x5: bool) -> Position:
    """A short of 3 slices at 46,900; with `at_x5`, its last exit filled at X5 at 11:42 BRT."""
    p = Position(
        side="short",
        slices=tuple(
            Slice(f"adl-run-5989109-{i}", 46_900.0, 200.0, 200.0, 47_200.0) for i in range(1, 4)
        ),
        x5=(46_100.0, 46_300.0),
    )
    if not at_x5:
        return p
    first = p.slices[0]
    reduced = replace(p, slices=(replace(first, size=0.0), *p.slices[1:]))
    at = datetime(2026, 12, 8, 11, 42, tzinfo=UTC) + BRT
    return exits.on_exit_fill(reduced, 1, (exits.X5,), 46_100.0, 200.0, at).position


def test_no_re_entry_after_x5_2026_12_08_trade_5989109() -> None:
    """Given a short whose exit filled at X5 at 11:42 BRT, then no re-entry signal arms for that
    trade afterwards."""
    close = datetime(2026, 12, 8, 11, 45, tzinfo=UTC) + BRT
    rows = [(46_500.0, 46_520.0, 46_400.0, 46_420.0)] * 4 + [
        (46_430.0, 46_470.0, 46_380.0, 46_400.0)
    ]
    ind = series(rows, close, ema9=[46_450.0] * 5, sma20=[46_700.0] * 5, vwap=[46_900.0] * 5,
                 rsi=[30.0] * 5)  # fmt: skip
    before = short_position(at_x5=False)
    assert assess(ind, "sell", x5_taken=exits.X5 in before.used, x5=before.x5).signal is not None
    after = short_position(at_x5=True)
    assert exits.X5 in after.used
    check = assess(ind, "sell", x5_taken=exits.X5 in after.used, x5=after.x5)
    assert check.signal is None and "after X5" in check.failed
    # and none beyond the trade's X5: an entry below a short's X5 bottom (the 2026-12-08 bug)
    check = assess(ind, "sell", x5=(46_450.0, 46_600.0))
    assert check.signal is None and "beyond X5" in check.failed
    assert not reentry.beyond_x5("sell", 46_400.0, (46_100.0, 46_300.0))


def test_no_vwap_cross_in_the_first_utc_hour_2026_11_25_21_05_brt() -> None:
    """Given a long and a 5-minute close above the VWAP at 00:05 UTC, then it is not a cross, and
    the 00:10 UTC candle is not a retest."""
    rows = [
        (89_900.0, 89_960.0, 89_880.0, 89_950.0),  # closes 23:50 UTC, below the VWAP
        (89_950.0, 89_970.0, 89_930.0, 89_960.0),  # 23:55, below
        (89_960.0, 89_990.0, 89_940.0, 89_970.0),  # 00:00, below
        (89_970.0, 90_060.0, 89_960.0, 90_050.0),  # 00:05 = 21:05 BRT: above, the "cross"
        (90_050.0, 90_120.0, 89_995.0, 90_100.0),  # 00:10: back to the VWAP, closes above
    ]
    close = datetime(2026, 11, 25, 21, 10, tzinfo=UTC) + BRT  # 00:10 UTC on the 26th
    kw = dict(ema9=[89_900.0] * 5, sma20=[89_600.0] * 5, vwap=[90_000.0] * 5)
    ind = series(rows, close, **kw)  # type: ignore[arg-type]
    assert ind.candles[3].end == datetime(2026, 11, 26, 0, 5, tzinfo=UTC)
    assert reentry.vwap_cross(ind, 4, "buy", ind.candles[0].start, first_hour=True) is None
    assert reentry.vwap_cross(ind, 4, "buy", ind.candles[0].start) == 3  # v3.30 saw a cross
    check = assess(ind, "buy")
    assert check.signal is None
    assert any("first UTC hour" in n for n in check.notes)
    assert assess(ind, "buy", V330).signal is not None  # v3.30 re-entered there
    # the same shape after 01:00 UTC is a retest
    later = series(rows, close + timedelta(hours=2), **kw)  # type: ignore[arg-type]
    fired = assess(later, "buy")
    assert fired.signal is not None and fired.signal.level == VWAP


def test_the_defaults_stay_off_live() -> None:
    assert ReentrySettings().enabled is False
    assert ReentrySettings().rules == "v3.31" and ReentrySettings().time_stop_candles == 3
    assert ReplayConfig().reentries == "v3.31"
    assert ap.V330.reentries == "v3.30" and ap.NO_REENTRIES.reentries == "off"
    assert ap.WITH.reentries == "v3.30"  # #262's report stays reproducible


def test_the_report_counts_the_re_entries_by_exit() -> None:
    t0 = datetime(2026, 12, 23, 15, tzinfo=UTC)
    t = ReplayTrade(1, "sell", t0, "close inside", "", None, None, None, None, 0.0, 0.0, 0.0, "",
                    True, None)  # fmt: skip
    t.re_stops = {"1-re1": 46_720.5, "1-re2": 46_710.0, "1-re3": 46_705.0}

    def fills(label: str, kind: str, pnl: float) -> list[Fill]:
        return [Fill(t0, "entry", 46_700.0, 200.0, -1e-7, 1e-7, "", label),
                Fill(t0, kind, 46_650.0, 200.0, pnl, 0.0, "", label)]  # fmt: skip

    t.fills = [*fills("1-re1", "stop", -2e-6), *fills("1-re2", "time stop", -1e-6),
               *fills("1-re3", "step 2", 3e-6)]  # fmt: skip
    r = ap.reentries([t])
    assert (r.filled, r.stopped, r.time_stopped, r.exited) == (3, 1, 1, 1)
    assert r.median_stop_bp == pytest.approx(10 / 46_700 * 1e4)
    assert r.win == pytest.approx(1 / 3)


# --- the bot: armed at the 5-minute close, entered on 30 s, the time stop ---------------------


def test_the_bot_enters_on_30_s_moves_the_stop_and_takes_the_time_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long of one slice: a v3.31 re-entry arms at the 5-minute close; nothing is placed at that
    close. The next 30 s close (43,650, low 43,620) places a buy-stop at 43,650, its stop one tick
    below that candle's low; the next one moves both. Filled at 43,650.5, the third 30 s close
    after the fill (43,645) is not above the entry: the slice closes at market, reduce-only,
    journaled `reentry time stop`."""
    from tests.test_bot import RUN, SLICE, World, run
    from tests.test_pullback import one_slice_until_the_5m_close

    def fake(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        c = ind.candles[i]
        signal = reentry.Signal("buy", EMA9, 43_610.0, c.end, 43_630.0, 43_645.0, 43_600.0,
                                43_640.0, 66.0, 43_599.5, "re-entry at EMA 9 (test)",
                                on_30s=True)  # fmt: skip
        return state, reentry.Check(signal, signal.reason)

    monkeypatch.setattr(reentry, "assess", fake)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot = world.bot
        assert bot is not None and bot.trade is not None and world.client is not None
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        assert isinstance(trade.pb_arm, reentry.Signal)  # armed
        assert not [c for c in world.entry_calls() if c["label"] == label]  # not at the close
        await world.close(43_650.0, low=43_620.0)
        [placed] = [c for c in world.entry_calls() if c["label"] == label]
        assert placed["trigger_price"] == 43_650.0 and placed["amount"] == SLICE
        [line] = [x for x in world.events("slice") if x.get("reentry")]
        assert (line["trigger"], line["stop"]) == (43_650.0, 43_619.5)
        await world.close(43_655.0, low=43_640.0)
        [moved] = [x for x in world.events("moved") if x.get("reentry")]
        assert (moved["trigger"], moved["stop"]) == (43_655.0, 43_639.5)
        await world.fill_entry(2, 43_655.5)
        for _ in range(2):
            await world.close(43_650.0, low=43_645.0)
        assert not world.events(reentry.EVENT)[1:]  # only the signal so far
        await world.close(43_650.0, low=43_645.0)  # the third close after the fill
        [stop] = [x for x in world.events(reentry.EVENT) if x["status"] == "time stop"]
        assert stop["reason"].startswith("reentry time stop") and stop["label"] == label
        sells = [p for p in world.fake.called("private/sell") if p.get("reduce_only")]
        assert sells and sells[-1]["type"] == "market" and sells[-1]["amount"] == SLICE
        await world.client.close()

    run(scenario)


# --- the replay: the 30 s entry and the time stop ---------------------------------------------


def test_the_replay_enters_on_30_s_and_takes_the_time_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every 5-minute close of the open trade arms a v3.31 re-entry (the detector is tested
    above; here the replay's mechanics): each fill's stop is one tick below the 30 s bar its
    entry was set at, that bar is never a 5-minute close, and a re-entry filled in the flat
    stretch is closed by the time stop at the 3rd 30 s close after its fill. v3.30 enters from
    the 5-minute close."""
    from tests.research_bars import START, bars
    from tests.test_research_playbook_replay import run, series_of

    def fake(state: State, ind: IndicatorSet, i: int, direction: str, **kw: object):  # type: ignore[no-untyped-def]
        settings = kw["settings"]
        assert isinstance(settings, ReentrySettings)
        if not settings.enabled or int(kw["open_slices"]) + int(kw["working"]) >= 5:  # type: ignore[call-overload]
            return state, reentry.Check(None, "no", ("x",))
        c = ind.candles[i]
        on_30s = settings.rules == "v3.31"
        stop = reentry.reentry_stop("buy", c.high, c.low, 0.5)
        signal = reentry.Signal("buy", EMA9, c.close - 5, c.end, c.open, c.high, c.low, c.close,
                                66.0, stop, "test", on_30s=on_30s)  # fmt: skip
        return state, reentry.Check(signal, "test")

    monkeypatch.setattr(reentry, "assess", fake)
    rows: list[tuple[float, float, float, float, float]] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):  # the dip into the put range
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(30):  # out of it: one slice, the breakout add, re-entries
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 40  # a stall: the time stop
    for _ in range(40):
        o, price = price, price + 10
        rows.append((o, price, o, price, 1.0))
    b = bars(rows)
    s = series_of(b)
    t0 = int(START.timestamp())
    out = run(b, START, config=ReplayConfig(reentries="v3.31"))
    labels = [(t, label) for t in out.filled for label in t.re_stops]
    assert labels, "the trade re-enters"
    for t, label in labels:
        entry = next(f for f in t.fills if f.label == label and f.kind == "entry")
        k = (int(entry.time.timestamp()) - 30 - t0) // 30  # the fill's bar
        assert k - 1 not in s.closing  # set at a 30 s close, never at a 5-minute close
        assert t.re_stops[label] == b.low[k - 1] - 0.5  # one tick below that 30 s bar
    timed = [f for t in out.filled for f in t.fills if f.kind == "time stop"]
    assert timed and sum(t.re_time_stops for t in out.filled) == len(timed)
    for f in timed:
        [t] = [t for t in out.filled if f in t.fills]
        entry = next(x for x in t.fills if x.label == f.label and x.kind == "entry")
        assert f.time - entry.time == 2 * THIRTY  # the 3rd close: the fill's bar's is the 1st
        assert f.price <= entry.price
    old = run(b, START, config=ReplayConfig(reentries="v3.30"))
    for t in old.filled:
        for label in t.re_stops:
            entry = next(f for f in t.fills if f.label == label and f.kind == "entry")
            k = (int(entry.time.timestamp()) - 30 - t0) // 30
            assert k - 1 in s.closing or t.re_stops[label] != b.low[k - 1] - 0.5
    assert not [f for t in old.filled for f in t.fills if f.kind == "time stop"]
    none = run(b, START, config=ReplayConfig(reentries="off"))
    assert not [label for t in none.filled for label in t.re_stops]
