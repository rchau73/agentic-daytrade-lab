"""Trend continuation at a wall range (#143, PRD v3.18 E4 §2 and §7): one test per Gherkin
scenario, named after it, on the replay of 2026-12-18 (BTC-PERPETUAL, 5 minutes), then the
rules around them: a touch counts, the RSI filter, the opposite trade closing at once, and no
continuation when any single condition fails.

The 5-minute candles and the walls row are the monitor's (`fixtures/replay_2026-12-18_trend_
continuation.json`). The issue's times are BRT (UTC - 3) and name the candle's start: the
15:00 BRT candle starts at 18:00 UTC and closes at 18:05 UTC.
"""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, indicator_set
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.trading import continuation as ct
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.continuation import ContinuationSettings, Step, Watch
from agentic_daytrade_lab.trading.entries import PlaceSlice
from agentic_daytrade_lab.trading.playbook import (
    REJECTED_AT_BOTH,
    SELL_REJECTED_POSITIVE,
    Action,
    Decision,
    Rule,
    decide,
    journal_line,
)
from tests import test_bot as tb
from tests.test_entries import BUYERS, SELLERS, context, flow
from tests.test_playbook import _replay_walls, _utc

FIVE = timedelta(minutes=5)
FRACTAL_143 = 2
"""#143 was decided and replayed on the 2-candle 5-minute swing (the 14:35 BRT high 45,720). #149
makes the 5-minute swing 5/5, under which the 15:00 BRT close is no breakout
(`test_under_the_5_5_swing_the_15_00_close_is_no_breakout`); the continuation's own rules are
tested on the swing they were decided with."""
REPLAY = Path(__file__).parent / "fixtures" / "replay_2026-12-18_trend_continuation.json"
CALL_RANGE = (45_770.0, 46_230.0)  # the second call range of the day (rank 1 from 17:45 UTC)
PIVOT = 45_000.0  # the put-range mirror reflects every price around it


def _load() -> tuple[list[Candle], WallRow]:
    data = json.loads(REPLAY.read_text())
    candles = [
        Candle(
            _utc(r["start"]),
            FIVE,
            r["open"],
            r["high"],
            r["low"],
            r["close"],
            r["buy_volume"],
            r["sell_volume"],
            0,
        )
        for r in data["candles_5m"]
    ]
    return candles, _replay_walls(data["walls"][0], data["asset"])


CANDLES, ALL_WALLS = _load()
WALLS = replace(ALL_WALLS, call_walls=[], put_walls=[])
"""#143 was decided and replayed when only the main walls (rank 1) were traded. #164 trades every
ranked wall, and in this row Put 2 (45,500: 45,272.5-45,727.5) sits just under Call 1's range,
so the 15:00 BRT candle is rejected at both (`test_every_ranked_wall_at_15_00`). The
continuation's own rules are tested on the main walls they were decided with: a row with no
ranked walls is read as its main walls, rank 1."""


def brt(hhmm: str) -> datetime:
    """The start of the 5-minute candle the issue names in BRT."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime(2026, 12, 18, hour + 3, minute, tzinfo=UTC)


def upto(hhmm: str, candles: Sequence[Candle] = CANDLES) -> list[Candle]:
    """The candles closed by the end of the one starting at `hhmm` BRT."""
    start = brt(hhmm)
    return [c for c in candles if c.start <= start]


def at(
    hhmm: str,
    watch: Watch | None = None,
    *,
    candles: Sequence[Candle] = CANDLES,
    walls: WallRow = WALLS,
    side: dict[str, float] = BUYERS,
    settings: ContinuationSettings = ct.DEFAULT_CONTINUATION,
    ind: IndicatorSet | None = None,
) -> tuple[Step, Decision]:
    """The continuation and the decision at the close of the candle starting at `hhmm` BRT."""
    seen = upto(hhmm, candles)
    now = seen[-1].end
    ind = ind or indicator_set(seen, FRACTAL_143)
    step = ct.on_close_5m(watch, ind, walls, flow(now, **side), now, settings)
    return step, ct.apply(decide(seen[-1], walls, [], now), step)


def index(hhmm: str) -> int:
    return len(upto(hhmm)) - 1


def confirmed_at_1500() -> Watch:
    step, _ = at("15:00")
    assert step.watch is not None and step.started
    return step.watch


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_continuation_instead_of_defence_at_the_second_call_range() -> None:
    """Given the call range 45,770-46,230 and the 15:00 BRT candle closing at 45,740 above the
    14:35 swing high 45,720, EMA 9 - SMA 20 = +80 against a 5-candle mean body of about 34,
    RSI 63.6, buying flow: the bot confirms continuation and does not sell the call range."""
    seen = upto("15:00")
    assert seen[-1].close == 45_740.0
    assert (WALLS.call_low, WALLS.call_high) == CALL_RANGE
    defence = decide(seen[-1], WALLS, [], seen[-1].end)
    rejected = SELL_REJECTED_POSITIVE.format(wall="Call 1 (46,000)")
    assert (defence.action, defence.reason) == (Action.LOOK_TO_SELL, rejected)

    step, decision = at("15:00")
    check = step.check
    assert check is not None and check.confirmed and step.started
    assert check.direction == "buy" and (check.range_low, check.range_high) == CALL_RANGE
    assert check.gap == pytest.approx(80.3, abs=0.05)
    assert check.body == pytest.approx(34.0)
    assert check.rsi == pytest.approx(63.6, abs=0.05)
    assert check.swing == 45_720.0  # the 14:35 BRT swing high
    assert check.flow_net == pytest.approx(594_350 - 422_250 + 663_610)  # 14:50-15:00 BRT
    assert check.flow_minutes == 15 and check.gate_go
    assert check.stop == 45_612.5  # the confirming candle's low
    assert (decision.action, decision.rule) == (Action.LOOK_TO_BUY, Rule.CONTINUATION)
    assert decision.reason == (
        "continuation: gap +80 ≥ body 34, RSI 63.6, close 45,740 > swing 45,720, "
        "flow +836K over 15 min, gate go"
    )
    line = json.loads(journal_line(decision))
    assert line["rule"] == "trend continuation"
    assert line["snapshot"]["continuation"]["rsi"] == pytest.approx(63.6, abs=0.05)

    # the next close was rejected at the call range again: no sell while it stands
    later, after = at("15:05", step.watch)
    assert later.watch is not None
    assert after.action is Action.NOTHING
    assert after.reason == (f"trend continuation stands at the call range: not taken ({rejected})")


def test_every_ranked_wall_at_15_00() -> None:
    """#164 on the real row: Put 2 (45,272.5-45,727.5) lies just under Call 1 (45,770-46,230).
    The 15:00 BRT candle (low 45,612.5, high 45,787, close 45,740) is rejected at both: the
    defence does nothing. The continuation still confirms at Call 1: its trend is up, so of
    the two zones holding the close (Call 1's buy, Put 2's sell) only the buy can confirm."""
    seen = upto("15:00")
    defence = decide(seen[-1], ALL_WALLS, [], seen[-1].end)
    assert (defence.action, defence.reason) == (Action.NOTHING, REJECTED_AT_BOTH)
    step, decision = at("15:00", walls=ALL_WALLS)
    check = step.check
    assert check is not None and check.confirmed and check.direction == "buy"
    assert (check.range_low, check.range_high) == CALL_RANGE
    assert (decision.action, decision.rule) == (Action.LOOK_TO_BUY, Rule.CONTINUATION)
    # 15:05: a close inside Put 2 is a buy, the continuation's own side: it stands
    later, after = at("15:05", step.watch, walls=ALL_WALLS)
    assert later.watch is not None
    assert (after.action, after.reason) == (
        Action.LOOK_TO_BUY,
        "close inside Put 2 (45,500), positive gamma",
    )
    # the mirror: Call 2 (44,500) just above Put 1; the trend is down, so the sell confirms
    mirrored = [mirror(c) for c in CANDLES]
    step, _ = at("15:00", candles=mirrored, walls=mirror_walls(ALL_WALLS), side=SELLERS)
    check = step.check
    assert check is not None and check.confirmed and check.direction == "sell"
    assert (check.range_low, check.range_high) == (2 * PIVOT - 46_230.0, 2 * PIVOT - 45_770.0)


def test_no_pullback_no_entry() -> None:
    """Given the candles after 15:00 BRT with lows above EMA 9 (15:05 low 45,655 vs EMA 9
    45,623): no continuation buy is placed."""
    watch = confirmed_at_1500()
    ind = indicator_set(upto("15:10"), FRACTAL_143)
    assert (CANDLES[index("15:05")].low, round(ind.ema9[index("15:05")] or 0)) == (45_655, 45_623)
    assert (CANDLES[index("15:10")].low, round(ind.ema9[index("15:10")] or 0)) == (45_658, 45_642)
    for hhmm in ("15:05", "15:10", "15:15", "15:20", "15:25", "15:30"):
        step, decision = at(hhmm, watch)
        assert step.pullback is None and step.notes == ()
        assert decision.rule is not Rule.PULLBACK
        assert decision.action is not Action.LOOK_TO_SELL
        assert step.watch is not None
        watch = step.watch


def test_a_touch_of_the_average_is_a_pullback() -> None:
    """Given continuation confirmed and a later 5-minute candle whose low touches EMA 9 with the
    RSI filter passing: a buy-stop at that candle's close, the stop at the confirming candle's
    low. The 15:35 BRT candle's low 45,730.5 touched EMA 9 (45,769.7) and closed above it, at
    45,787; its RSI (60.9) is set to 67 here so the §7 filter (RSI >= 65 for a buy, the trend's,
    #262) passes."""
    watch = confirmed_at_1500()
    i = index("15:35")
    ind = indicator_set(upto("15:35"), FRACTAL_143)
    candle = ind.candles[i]
    assert (candle.low, candle.close) == (45_730.5, 45_787.0)
    assert candle.low < (ind.ema9[i] or 0) < candle.close  # a touch, not a close below
    rsi = list(ind.rsi14)
    rsi[i] = 67.0
    step, decision = at("15:35", watch, ind=replace(ind, rsi14=rsi))

    assert step.pullback is not None and step.pullback.level == "EMA 9"
    assert (decision.action, decision.rule) == (Action.LOOK_TO_BUY, Rule.PULLBACK)
    assert decision.reason == (
        "trend continuation pullback: low 45,730.5 ≤ EMA 9 45,769.7, RSI 67.0 (≥ 65 at EMA 9); "
        "buy-stop at the close 45,787.0, stop 45,612.5"
    )
    build = ct.start_build(watch, decision, trade=1)
    assert (build.direction, build.last_close, build.fixed_stop) == ("buy", 45_787.0, 45_612.5)
    placed = entries.on_flow(
        build, flow=flow(decision.time, **BUYERS), context=context(build), now=decision.time
    )
    [order] = [c for c in placed.commands if isinstance(c, PlaceSlice)]
    assert (order.direction, order.trigger, order.stop) == ("buy", 45_787.0, 45_612.5)


def test_an_open_defence_sell_closes_at_once(tmp_path: Path) -> None:
    """Given an open sell at the call range, when continuation is confirmed, then the sell is
    closed at once with reason "trend continuation", its working entries cancelled."""

    async def scenario() -> None:
        world = SellWorld.rising(tmp_path)
        bot = await world.start(tb.NOON - timedelta(seconds=10))
        await world.tick(tb.NOON + timedelta(milliseconds=200))  # look to sell, a sell stop
        trade = bot.trade
        assert trade is not None and trade.direction == "sell"
        await world.fill_entry(1, 45_499.0)
        await world.close(45_510.0, low=45_480.0)  # slice 1 counted; slice 2's stop works
        assert world.client is not None
        working = [e.label for e in world.client.state.entries.values() if e.filled == 0]
        assert working, "slice 2 is working"
        assert world.fake.position == -tb.SLICE

        now = world.candles[-1].end + timedelta(seconds=1)
        decision = continuation_decision(now)
        await bot._on_decision(decision, tb.wall_row(now), now)

        assert trade.build.ended == "trend continuation: the sell closes at once"
        assert all(world.client.state.entries[label].cancel_requested for label in working)
        [close] = world.events("close")
        assert (close["reason"], close["trade"]) == ("trend continuation", trade.trade)
        market = [p for p in world.fake.called("private/buy") if p.get("type") == "market"]
        assert market and market[-1]["reduce_only"] and market[-1]["amount"] == tb.SLICE
        assert world.fake.position == 0
        signals = [m for m in world.events("mark") if m["kind"] == "signal"]
        assert signals[-1]["label"] == "Continuation buy"
        await world.tick(now + timedelta(seconds=1))
        assert bot.trade is None
        assert [x["trade"] for x in world.events("trade closed")] == [trade.trade]
        marks = [m for m in world.events("mark") if m["kind"] == "exit"]
        assert marks[-1]["reason"] == "trend continuation"

        # the pullback then opens the continuation's buy: a stop at its close, the fixed stop
        watch = Watch("buy", *tb.CALLS[0], now, 45_480.0, "continuation")
        bot.continuation = watch
        later = now + FIVE
        pullback = replace(
            decide(
                Candle(later - FIVE, FIVE, 45_640.0, 45_650.0, 45_560.0, 45_600.0, 3.0, 1.0, 10),
                tb.wall_row(later),
                [],
                later,
            ),
            action=Action.LOOK_TO_BUY,
            rule=Rule.PULLBACK,
            reason="trend continuation pullback: ...",
        )
        world.fake.now_ms = tb.ms(later)
        flow_store = tb.FlowStore(tmp_path)
        flow_store.write_recent(tb.INSTRUMENT, tb.flow_rows(later))  # the buyers now: gate go
        flow_store.write_latest(tb.INSTRUMENT, later, later)
        tb.WallStore(tmp_path).append(tb.wall_row(later.replace(second=0)))
        bot.last_30s = later  # the 30 s candles, the walls and the account are fresh (C10)
        await bot._read_account(later)
        await bot._on_decision(pullback, tb.wall_row(later), later)
        opened = bot.trade
        assert opened is not None and opened.build.continuation and opened.direction == "buy"
        assert world.events("trade")[-1]["rule"] == "continuation pullback"
        assert world.events("trade")[-1]["stop"] == 45_480.0
        [buy] = world.fake.called("private/buy")[-1:]
        assert (buy["type"], buy["trigger_price"]) == ("stop_limit", 45_600.0)
        assert buy["label"] == f"adl-{tb.RUN}-{opened.trade}-1"
        assert opened.build.pending is not None and opened.build.pending.stop == 45_480.0
        journaled = BotJournal(tmp_path, "BTC").open_trade(later)
        assert journaled is not None and journaled.continuation_stop == 45_480.0
        await world.client.close()

    tb.run(scenario)


def test_the_put_range_mirrors_it() -> None:
    """The replay reflected around 45,000: a downtrend into the put range, a close below the
    last swing low, selling flow: the bot confirms continuation and sells instead of buying."""
    candles = [mirror(c) for c in CANDLES]
    walls = mirror_walls(WALLS)
    step, decision = at("15:00", candles=candles, walls=walls, side=SELLERS)
    check = step.check
    assert check is not None and check.confirmed and check.direction == "sell"
    assert (check.range_low, check.range_high) == (2 * PIVOT - 46_230.0, 2 * PIVOT - 45_770.0)
    assert check.gap == pytest.approx(-80.3, abs=0.05)
    assert check.rsi == pytest.approx(100 - 63.6, abs=0.05)
    assert check.swing == 2 * PIVOT - 45_720.0
    assert check.stop == 2 * PIVOT - 45_612.5  # the confirming candle's high
    assert check.flow_net == pytest.approx(-(594_350 - 422_250 + 663_610))
    assert (decision.action, decision.rule) == (Action.LOOK_TO_SELL, Rule.CONTINUATION)
    assert decision.reason == (
        "continuation: gap -80 ≤ -body 34, RSI 36.4, close 44,260 < swing low 44,280, "
        "flow -836K over 15 min, gate go"
    )
    defence = decide(upto("15:05", candles)[-1], walls, [], brt("15:10"))
    assert defence.action is Action.LOOK_TO_BUY  # rejected at the put range
    _, after = at("15:05", step.watch, candles=candles, walls=walls, side=SELLERS)
    assert after.action is Action.NOTHING  # not bought while the continuation stands

    # a high touching EMA 9 with the RSI filter passing (<= 35 for a sell, #262) is the pullback
    i = index("15:35")
    ind = indicator_set(upto("15:35", candles), FRACTAL_143)
    rsi = list(ind.rsi14)
    rsi[i] = 33.0
    pulled, entry = at(
        "15:35", step.watch, candles=candles, walls=walls, side=SELLERS, ind=replace(ind, rsi14=rsi)
    )
    assert pulled.pullback is not None and entry.action is Action.LOOK_TO_SELL
    assert ct.start_build(step.watch, entry, 1).fixed_stop == 2 * PIVOT - 45_612.5  # type: ignore[arg-type]


# --- the rules around them ----------------------------------------------------------------------


def test_a_touch_counts_and_a_close_below_is_not_needed() -> None:
    """A low exactly at the average is a touch; a tick above it is not. The close stays above."""
    watch = confirmed_at_1500()
    i = index("15:35")
    ind = indicator_set(upto("15:35"), FRACTAL_143)
    low = ind.candles[i].low
    rsi = list(ind.rsi14)
    rsi[i] = 50.0  # inside the SMA 20 band (40-60)
    sma = list(ind.sma20)
    sma[i] = low
    step, _ = at("15:35", watch, ind=replace(ind, rsi14=rsi, sma20=sma))
    assert step.pullback is not None and step.pullback.level == "SMA 20"
    assert ind.candles[i].close > low
    sma[i] = low - 0.5
    step, _ = at("15:35", watch, ind=replace(ind, rsi14=rsi, sma20=sma))
    assert step.pullback is None


def test_the_rsi_filter_applies_to_the_continuation_entry() -> None:
    """On 2026-12-18 the 15:35 BRT low touched EMA 9 at RSI 60.9: §7 asks RSI >= 65 at EMA 9 for
    a buy (#262), so there is no entry there; at SMA 20 the RSI must be 40-60; VWAP has no
    filter."""
    watch = confirmed_at_1500()
    step, decision = at("15:35", watch)
    assert step.pullback is None and decision.rule is not Rule.PULLBACK
    assert step.notes == ("low 45,730.5 ≤ EMA 9 45,769.7, but RSI 60.9 (≥ 65 at EMA 9)",)

    i = index("15:35")
    ind = indicator_set(upto("15:35"), FRACTAL_143)
    low = ind.candles[i].low
    sma = list(ind.sma20)
    sma[i] = low + 10
    rsi = list(ind.rsi14)
    rsi[i] = 61.0  # above the SMA 20 band
    step, _ = at("15:35", watch, ind=replace(ind, sma20=sma, rsi14=rsi))
    assert step.pullback is None and "40-60 at SMA 20" in step.notes[-1]
    vwap = list(ind.vwap)
    vwap[i] = low + 10  # VWAP touched: no RSI filter
    step, _ = at("15:35", watch, ind=replace(ind, sma20=sma, rsi14=rsi, vwap=vwap))
    assert step.pullback is not None and step.pullback.level == "VWAP"


def test_continuation_applies_in_negative_gamma_too() -> None:
    step, decision = at("15:00", walls=replace(WALLS, regime=NEGATIVE))
    assert step.started and decision.rule is Rule.CONTINUATION


@pytest.mark.parametrize(
    ("condition", "change"),
    [
        ("trend", {"settings": ContinuationSettings(min_gap_bodies=2.5)}),  # 80 < 2.5 x 34
        ("RSI", {"settings": ContinuationSettings(buy_rsi=(50.0, 60.0))}),  # 63.6 > 60
        ("breakout", "close_below_swing"),
        ("flow", "sellers_in_the_candles"),
        ("gate", {"side": SELLERS}),
    ],
)
def test_no_continuation_when_one_condition_fails(condition: str, change: Any) -> None:
    """Each condition alone: the others pass, the continuation is not confirmed, and the
    defence's decision stands."""
    kwargs: dict[str, Any] = {}
    if change == "close_below_swing":  # a wick through the swing high is not enough
        i = index("15:00")
        candles = list(CANDLES)
        candles[i] = replace(candles[i], close=45_715.0)  # high 45,787 > 45,720 > close
        kwargs["candles"] = candles
    elif change == "sellers_in_the_candles":  # the gate is go, the 15 minutes sold
        candles = [
            replace(c, buy_volume=c.sell_volume, sell_volume=c.buy_volume)
            if brt("14:50") <= c.start <= brt("15:00")
            else c
            for c in CANDLES
        ]
        kwargs["candles"] = candles
    else:
        kwargs.update(change)
    step, decision = at("15:00", **kwargs)
    check = step.check
    assert check is not None and not check.confirmed and not step.started
    passed = {
        "trend": check.trend,
        "RSI": check.rsi_ok,
        "breakout": check.breakout,
        "flow": check.flow_ok,
        "gate": check.gate_go,
    }
    assert [name for name, ok in passed.items() if not ok] == [condition]
    assert decision.rule is not Rule.CONTINUATION
    assert decision.action is Action.LOOK_TO_SELL  # the defence's decision stands
    failed = "flow" if condition == "gate" else condition
    assert check.reason.startswith(f"no continuation ({failed}): ")


def test_no_continuation_away_from_the_range() -> None:
    far = replace(WALLS, call_low=47_000.0, call_high=47_400.0)
    step, _ = at("15:00", walls=far)
    assert step.check is None and step.watch is None


def test_the_continuation_ends_outside_the_range_or_when_the_trend_turns() -> None:
    watch = confirmed_at_1500()
    narrow = replace(watch, range_low=45_900.0, range_high=46_000.0)  # zone 45,850-46,050
    step, _ = at("15:05", narrow)
    assert step.watch is None and "outside the range and its edges" in str(step.ended)
    old = replace(watch, confirmed_at=watch.confirmed_at - timedelta(hours=2))
    step, _ = at("15:05", old)
    assert step.watch is None and step.ended == "no pullback within 1 h"
    i = index("15:05")
    ind = indicator_set(upto("15:05"), FRACTAL_143)
    ema = list(ind.ema9)
    ema[i] = ind.sma20[i]
    step, _ = at("15:05", watch, ind=replace(ind, ema9=ema))
    assert step.ended == "EMA 9 no longer above SMA 20"


def test_a_restart_takes_the_standing_continuation_back(tmp_path: Path) -> None:
    watch = confirmed_at_1500()
    journal = BotJournal(tmp_path, "BTC")
    now = watch.confirmed_at
    journal.write(now, "continuation", status="confirmed", watch=ct.watch_record(watch))
    assert ct.watch_from_record(journal.continuation(now + FIVE)) == watch
    journal.write(now + FIVE, "continuation", status="ended", watch=None)
    assert journal.continuation(now + 2 * FIVE) is None


def test_the_settings_are_checked() -> None:
    with pytest.raises(ValueError):
        ContinuationSettings(flow_min_window=timedelta(minutes=20))
    with pytest.raises(ValueError):
        ContinuationSettings(buy_rsi=(70.0, 50.0))
    with pytest.raises(ValueError):
        ContinuationSettings(flow_max_window=timedelta(minutes=12))


# --- helpers ------------------------------------------------------------------------------------


def mirror(c: Candle) -> Candle:
    m = 2 * PIVOT
    return replace(
        c,
        open=m - c.open,
        high=m - c.low,
        low=m - c.high,
        close=m - c.close,
        buy_volume=c.sell_volume,
        sell_volume=c.buy_volume,
    )


def mirror_walls(w: WallRow) -> WallRow:
    m = 2 * PIVOT

    def flip(side: list[RankedWall]) -> list[RankedWall]:
        return [replace(r, strike=m - r.strike, low=m - r.high, high=m - r.low) for r in side]

    assert w.call_low and w.call_high and w.put_low and w.put_high
    return replace(
        w,
        put_low=m - w.call_high,
        put_high=m - w.call_low,
        call_low=m - w.put_high,
        call_high=m - w.put_low,
        put_walls=flip(w.call_walls),
        call_walls=flip(w.put_walls),
    )


def continuation_decision(now: datetime) -> Decision:
    """A confirmed continuation at the call range (as `continuation.apply` makes it)."""
    bar = Candle(now - FIVE, FIVE, 45_500.0, 45_650.0, 45_480.0, 45_640.0, 3.0, 1.0, 10)
    base = decide(bar, tb.wall_row(now), [], now)
    return replace(
        base,
        action=Action.LOOK_TO_BUY,
        rule=Rule.CONTINUATION,
        reason="continuation: gap +80 ≥ body 34, RSI 63.6, close 45,640 > swing 45,600",
    )


def rising(until: datetime) -> list[Candle]:
    """30 s candles from 00:00: around 44,000 until 10:00, then up to 45,500 at `until`."""
    start = until.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    price = 44_000.0
    t = start
    rise_from = until - timedelta(hours=2)
    while t < until:
        if t < rise_from:
            close = 44_000.0
        else:
            close = 44_000.0 + 1_500 * (t + tb.THIRTY_S - rise_from) / (until - rise_from)
        out.append(tb.candle(t, price, round(close * 2) / 2))
        price = out[-1].close
        t += tb.THIRTY_S
    return out


class SellWorld(tb.World):
    """The bot's world rising into the call range, the sellers aggressive: a defence sell."""

    @classmethod
    def rising(cls, root: Path) -> "SellWorld":
        world = cls(root)
        world.candles = rising(tb.NOON)
        world.write(tb.NOON)
        for day in (tb.DAY, date(2026, 12, 17)):
            tb.BooksStore(root).write(tb.book(day))
        return world

    def write(self, now: datetime) -> None:
        super().write(now)
        rows: list[FlowRow] = tb.flow_rows(now, buy=1.0, sell=3.0)
        tb.FlowStore(self.root).write_recent(tb.INSTRUMENT, rows)


def test_under_the_5_5_swing_the_15_00_close_is_no_breakout() -> None:
    """#149: the 5-minute swing is a 5/5 fractal, also for the breakout. At 15:00 BRT the last
    confirmed 5/5 swing high is 45,908 (13:40 BRT, known at 14:10 BRT): the close 45,740 is no
    breakout, so there is no continuation and the defence sell at the call range stands."""
    seen = upto("15:00")
    ind = indicator_set(seen)  # the default: 5 candles on each side
    step, decision = at("15:00", ind=ind)
    check = step.check
    assert check is not None and check.swing == 45_908.0
    [high] = [s for s in ind.swings if s.time == brt("13:40")]
    assert (high.kind, high.known_at) == (SwingKind.HIGH, brt("14:10"))
    assert not check.confirmed and not step.started
    assert (decision.action, decision.rule) == (Action.LOOK_TO_SELL, Rule.REJECTION)
    assert "close 45,740 ≤ swing 45,908" in check.reason


def test_the_swings_of_the_replay_are_confirmed_before_they_are_used() -> None:
    """The 14:35 BRT swing high is known at 14:50 BRT, before the 15:00 decision."""
    ind = indicator_set(upto("15:00"), FRACTAL_143)
    [swing] = [s for s in ind.swings if s.kind == SwingKind.HIGH and s.time == brt("14:35")]
    assert (swing.price, swing.known_at) == (45_720.0, brt("14:50"))
