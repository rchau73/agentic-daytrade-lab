"""Pullback slices (#222, PRD v3.25 E4 §3): the detector, its stop, C2 with every slice to its own
stop, shadow mode (journalled, never an order) and live mode (the slice placed with its own stop
on the exchange, one more exit).

The owner's three cases (2026-12-20, 5 min, UTC) come with their low, EMA 9, SMA 20 and close;
the issue does not give their open, their 5-candle body average or the crossings of the hour
before, so the tests take an open between EMA 9 and the close (above EMA 9, as the owner's
refinement asks), a body average below the gap, and a trending hour (no crossing). The open
below EMA 9, the lateral hour and the close across SMA 20 are tested on their own.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.shadow import ShadowReader
from agentic_daytrade_lab.trading import exits, pullback
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Leg,
    cap_slice,
    day_limits,
    worst_case_loss,
)
from agentic_daytrade_lab.trading.pullback import (
    PullbackSettings,
    Reading,
    State,
    assess,
    crossings,
    in_a_wall_range,
    pullback_stop,
    shadow_on_close,
    slice_amount,
    start_shadow,
)
from tests.test_bot import NOON, RUN, SLICE, World, book, history, run, wall_row


@pytest.fixture(autouse=True)
def _the_2026_12_18_dca_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """These bot scenarios were written for the 2026-12-18 DCA order (E2-E5 only beyond the
    previous fill against the trade). PRD v3.40 (2026-12-27) removed it by default; the
    scenarios keep it, and `tests/test_no_dca_order.py` covers the new rule."""
    from agentic_daytrade_lab.trading import entries as _entries

    monkeypatch.setattr(
        _entries,
        "DEFAULT_SETTINGS",
        _entries.DEFAULT_SETTINGS.model_copy(update={"dca_order": True}),
    )


DAY = datetime(2026, 12, 20, tzinfo=UTC)


def at(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return DAY.replace(hour=int(h), minute=int(m))


def case(
    start: str,
    low: float,
    ema9: float,
    sma20: float,
    close: float,
    *,
    open_: float | None = None,
    body: float = 60.0,
    crosses: int = 0,
    in_range: bool = False,
    rsi: float | None = 55.0,  # v3.38 (U1): inside the EMA 9 band 50-60 (v3.36: 70, >= 65)
) -> Reading:
    """A 5-minute candle starting at `start` as the detector reads it at its close."""
    opened = (ema9 + close) / 2 if open_ is None else open_  # above EMA 9: not given in the issue
    return Reading(
        time=at(start) + timedelta(minutes=5),
        open=opened,
        high=max(opened, close) + 50,
        low=low,
        close=close,
        ema9=ema9,
        sma20=sma20,
        body=body,
        crosses=crosses,
        in_range=in_range,
        rsi=rsi,
    )


OWNER = {
    "16:15": (case("16:15", 46_409.5, 46_413.6, 46_322.0, 46_433.0), 46_316.5),
    "16:30": (case("16:30", 46_391.0, 46_436.0, 46_357.1, 46_444.5), 46_328.0),
    "16:50": (case("16:50", 46_525.0, 46_530.8, 46_434.0, 46_711.0), 46_524.5),
}
"""Each case and its stop for a fill at its close: one tick below the low (46,409.0, 46,390.5,
46,524.5) or 25 bp below the fill (46,316.9, 46,328.4, 46,594.2), whichever is farther."""


# --- the Gherkin: the owner's cases ---------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(OWNER))
def test_given_a_long_with_1_slice_the_owner_s_case_signals_a_pullback_slice(name: str) -> None:
    reading, stop = OWNER[name]
    state, check = assess(State(), reading, "buy", filled=1, gate=True)
    assert check.fired, check.reason
    assert state.signals == 1 and state.trend_seen
    assert check.extreme == reading.low
    assert pullback_stop("buy", check.extreme, reading.close) == stop


def test_the_16_15_stop_is_25_bp_below_the_fill_when_that_is_farther() -> None:
    reading, _ = OWNER["16:15"]
    tick_below = pullback_stop("buy", reading.low, reading.low + 5)  # a fill 5 USD above the low
    assert tick_below == 46_298.0  # 25 bp below 46,414.5 (46,298.46): farther than one tick
    near = pullback_stop("buy", 46_409.5, 46_433.0, PullbackSettings(min_stop_bp=0))
    assert near == 46_409.0  # one tick beyond the touch candle's low


def test_given_no_trade_open_there_is_no_pullback_slice() -> None:
    reading, _ = OWNER["16:15"]
    _, check = assess(State(), reading, "buy", filled=0, gate=True)
    assert not check.fired and "no trade open" in check.failed


def test_given_5_slices_filled_there_is_none() -> None:
    reading, _ = OWNER["16:15"]
    _, check = assess(State(), reading, "buy", filled=5, gate=True)
    assert not check.fired and "5 slices" in check.failed


def test_the_flow_gate_no_go_gives_none() -> None:
    _, check = assess(State(), OWNER["16:30"][0], "buy", filled=2, gate=False)
    assert check.failed == ("flow",)


def test_no_trend_no_touch_no_rejection() -> None:
    reading, _ = OWNER["16:15"]
    _, weak = assess(State(), replace(reading, body=100.0), "buy", filled=1, gate=True)
    assert "trend" in weak.failed  # the gap 91.6 is below the body average
    _, high = assess(State(), replace(reading, low=46_420.0), "buy", filled=1, gate=True)
    assert "touch" in high.failed
    _, under = assess(State(), replace(reading, close=46_410.0), "buy", filled=1, gate=True)
    assert "rejection" in under.failed


def test_a_sell_mirrors_it() -> None:
    reading = Reading(at("10:05"), 46_000.0, 46_090.5, 45_950.0, 45_980.0, 46_090.0, 46_190.0,
                      60.0, 0, False, 45.0)  # fmt: skip  # v3.38 (U1): RSI 45 in 40-50 passes
    _, check = assess(State(), reading, "sell", filled=1, gate=True)
    assert check.fired, check.reason
    assert pullback_stop("sell", reading.high, reading.close) == 46_095.0  # 25 bp above 45,980


# --- the owner's refinement (2026-12-20) --------------------------------------------------------


def test_the_touch_candle_must_open_above_ema_9() -> None:
    reading, _ = OWNER["16:50"]
    _, check = assess(State(), replace(reading, open=46_528.0), "buy", filled=1, gate=True)
    assert not check.fired and check.failed == ("open across EMA 9",)


def test_a_close_across_sma_20_ends_the_setup_for_the_trade() -> None:
    reading, _ = OWNER["16:15"]
    state, first = assess(State(), reading, "buy", filled=1, gate=True)
    assert first.fired and state.trend_seen
    below = replace(reading, time=reading.time + timedelta(minutes=5), close=46_300.0)
    state, ended = assess(state, below, "buy", filled=2, gate=True)
    assert ended.ended and not ended.fired and state.ended is not None
    assert "no more pullback slices" in ended.reason
    later = replace(reading, time=reading.time + timedelta(minutes=30))
    _, after = assess(state, later, "buy", filled=2, gate=True)
    assert not after.fired and after.failed == ("ended",)


def test_a_close_below_sma_20_before_any_trend_does_not_end_the_setup() -> None:
    """A long bought at the put range in a fall closes below SMA 20 before a trend exists."""
    falling = case("10:00", 46_000.0, 46_050.0, 46_100.0, 46_020.0)
    state, check = assess(State(), falling, "buy", filled=1, gate=True)
    assert not check.ended and state.ended is None and not state.trend_seen


def test_inside_a_range_2_crossings_still_give_a_slice_between_the_walls_none() -> None:
    reading, _ = OWNER["16:15"]
    inside = replace(reading, crosses=3, in_range=True)
    _, fired = assess(State(), inside, "buy", filled=1, gate=True)
    assert fired.fired, fired.reason
    between = replace(reading, crosses=3, in_range=False)
    _, lateral = assess(State(), between, "buy", filled=1, gate=True)
    assert lateral.failed == ("lateral",)
    _, once = assess(State(), replace(reading, crosses=1), "buy", filled=1, gate=True)
    assert once.fired  # one crossing is not lateral
    loose = PullbackSettings(lateral_crosses=4)
    _, setting = assess(State(), between, "buy", filled=1, gate=True, settings=loose)
    assert setting.fired  # the count is a setting


def _indicators(diffs: list[float]) -> IndicatorSet:
    n = len(diffs)
    t = at("12:00")
    candles = [
        Candle(t + i * timedelta(minutes=5), timedelta(minutes=5), 1.0, 1.0, 1.0, 1.0, 1, 1, 1)
        for i in range(n)
    ]
    return IndicatorSet(
        candles=candles,
        ema9=[100.0 + d for d in diffs],
        sma20=[100.0] * n,
        vwap=[0.0] * n,
        vwap_p1=[0.0] * n,
        vwap_m1=[0.0] * n,
        vwap_p2=[0.0] * n,
        vwap_m2=[0.0] * n,
        rsi14=[None] * n,
        swings=[],
    )


def test_crossings_counts_the_last_12_candles() -> None:
    diffs = [5.0] * 6 + [-5.0, -5.0, 5.0, 0.0, 5.0, -5.0, 5.0, 5.0]  # 4 changes of sign
    ind = _indicators(diffs)
    assert crossings(ind, len(diffs) - 1, 12) == 4
    assert crossings(ind, len(diffs) - 1, 3) == 2
    assert crossings(_indicators([5.0] * 13), 12, 12) == 0
    assert crossings(_indicators([5.0] * 5), 4, 12) is None  # not warm: no slice


def test_inside_a_wall_range_or_between_the_walls() -> None:
    row = wall_row(NOON)
    assert in_a_wall_range(43_500.0, row)  # the put range 43,300-43,700
    assert in_a_wall_range(45_300.0, row)  # a call range's border
    assert not in_a_wall_range(44_500.0, row)
    assert not in_a_wall_range(44_500.0, None)


# --- C2: every slice to its own stop ------------------------------------------------------------


def account(room_btc: float) -> AccountState:
    b_btc = room_btc / 0.005
    return AccountState(
        b=10_000.0,
        b_btc=b_btc,
        day_pnl_btc=0.0,
        week_pnl_btc=0.0,
        open_slices=1,
        data_age={"candles_30s": timedelta(0), "walls": timedelta(0), "flow": timedelta(0)},
        limits=day_limits(b_btc, ConstitutionConfig()),
    )


def test_c2_counts_each_slice_to_its_own_stop() -> None:
    config = ConstitutionConfig()
    held = [(Leg(2_000.0, 46_000.0), 45_500.0)]  # E1 with the trade's stop 500 below
    new_stop = pullback_stop("buy", 46_400.0, 46_434.0)
    own = worst_case_loss([Leg(2_000.0, 46_000.0)], None, 45_500.0, config)
    add = worst_case_loss([], Leg(2_000.0, 46_432.0), new_stop, config)
    roomy = account(own + add + 1e-6)
    assert (
        cap_slice(roomy, [], Leg(2_000.0, 46_432.0), new_stop, config, None, held).amount == 2_000
    )
    tight = account(own + add / 2)
    capped = cap_slice(tight, [], Leg(2_000.0, 46_432.0), new_stop, config, None, held)
    assert 0 < capped.amount < 2_000 and capped.capped
    # without E1's own loss the same room would take the whole slice: E1 is counted
    assert cap_slice(tight, [], Leg(2_000.0, 46_432.0), new_stop, config).amount == 2_000
    now = at("16:20")
    amount, why = slice_amount(tight, held, 46_432.0, new_stop, 2_000.0, config, None, now)
    assert (amount, why) == (capped.amount, None)
    none, refused = slice_amount(account(own / 2), held, 46_432.0, new_stop, 2_000.0, config,
                                 None, now)  # fmt: skip
    assert none == 0 and refused is not None and refused.startswith("refused by C2")


# --- shadow mode: the hypothetical slice, followed ------------------------------------------------


def c30(start: datetime, open_: float, high: float, low: float, close: float) -> Candle:
    return Candle(start, timedelta(seconds=30), open_, high, low, close, 1.0, 1.0, 1)


def test_a_shadow_slice_fills_then_takes_its_own_stop() -> None:
    reading, _ = OWNER["16:15"]
    _, check = assess(State(), reading, "buy", filled=1, gate=True)
    s, signal = start_shadow(check, 7, 1, 2_000.0)
    assert (signal["event"], signal["status"], signal["shadow"]) == (pullback.SLICE_EVENT,
                                                                   "signal", True)  # fmt: skip
    t = reading.time
    s, lines = shadow_on_close(s, c30(t, 46_430, 46_440, 46_425, 46_438), trade_open=True,
                               exit_price=None, break_even=None)  # fmt: skip
    assert s.entry == 46_433.5 and lines[0]["status"] == "entry"
    assert s.stop == pullback_stop("buy", reading.low, 46_433.5)
    t += timedelta(seconds=30)
    s, lines = shadow_on_close(s, c30(t, 46_400, 46_410, 46_300, 46_310), trade_open=True,
                               exit_price=None, break_even=None)  # fmt: skip
    [line] = lines
    assert line["event"] == pullback.EXIT_EVENT and line["exit"] == "stop" and line["final"]
    assert line["r"] < -1 and s.done


def test_a_shadow_slice_takes_its_planned_exit_and_expires_unfilled() -> None:
    reading, _ = OWNER["16:30"]
    _, check = assess(State(), reading, "buy", filled=1, gate=True)
    s, _ = start_shadow(check, 7, 1, 2_000.0)
    t = reading.time
    s, _ = shadow_on_close(s, c30(t, 46_440, 46_450, 46_440, 46_448), trade_open=True,
                           exit_price=None, break_even=None)  # fmt: skip
    s, lines = shadow_on_close(s, c30(t + timedelta(seconds=30), 46_448, 46_570, 46_446, 46_560),
                               trade_open=True, exit_price=46_560.0, break_even=None)  # fmt: skip
    assert lines[-1]["exit"] == "exit" and lines[-1]["price"] == 46_560.0 and lines[-1]["r"] > 0
    t2, _ = start_shadow(check, 7, 2, 2_000.0)
    late = c30(reading.time + timedelta(minutes=5), 46_400, 46_420, 46_390, 46_410)
    t2, lines = shadow_on_close(t2, late, trade_open=True, exit_price=None, break_even=None)
    assert lines[0]["status"] == "expired" and t2.done


def test_the_planned_exit_is_one_more_exit_on_the_ladder() -> None:
    position = exits.Position("long", (exits.Slice("e1", 46_300.0, 2_000.0, 2_000.0, 46_000.0),))
    s = pullback.ShadowSlice("P-7-1", 7, "buy", at("16:20"), 46_433.0, 46_409.5, 2_000.0,
                             at("16:25"), 46_433.5, at("16:20"), 46_316.5, 46_316.5)  # fmt: skip
    market = exits.Market5m(at("16:20"), 46_433.0, 46_500.0, 46_550.0, 46_600.0, 55.0, 40.0,
                            swing_highs=(46_700.0,))  # fmt: skip
    one = exits.resting_exits(position, market)
    assert len(one) == 1  # one slice, one exit
    price = pullback.planned_exit(s, replace(position, x5=(46_900.0, 47_000.0)), market)
    assert price is not None  # with the pullback slice: two slices, two exits (1 = 1)


# --- the bot: shadow sends no order, live places it with its own stop ---------------------------


def fire_at_the_next_5m_close(monkeypatch: pytest.MonkeyPatch, low: float, close: float) -> None:
    """The bot's indicators are the stores' (a synthetic day): the detector's reading is set."""

    def reading_at(ind: IndicatorSet, i: int, in_range: bool, settings: object) -> Reading:
        end = ind.candles[i].end
        return Reading(end, close - 10, close + 5, low, close, low + 10, low - 100, 30.0, 0,
                       in_range, 55.0)  # fmt: skip  # v3.38 (U1): an RSI the band passes

    monkeypatch.setattr(pullback, "reading_at", reading_at)


async def one_slice_until_the_5m_close(world: World, settings: PullbackSettings) -> None:
    world.candles = history(NOON)
    world.write(NOON)
    for day in {NOON.date(), (NOON - timedelta(days=1)).date()}:
        BooksStore(world.root).write(book(day))
    await world.start(NOON - timedelta(seconds=10))
    assert world.bot is not None
    world.bot.pullback_settings = settings
    await world.tick(NOON + timedelta(milliseconds=200))
    await world.close(43_550.0, low=43_540.0)
    await world.fill_entry(1, 43_551.0)
    for _ in range(9):  # to 12:05:00, the 5-minute close, above the fill: no DCA slice
        await world.close(43_640.0, low=43_600.0)


def test_shadow_mode_sends_no_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fire_at_the_next_5m_close(monkeypatch, 43_600.0, 43_640.0)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, PullbackSettings(mode="shadow"))
        sent = len(world.entry_calls())
        [signal] = [x for x in world.events(pullback.SLICE_EVENT) if x["status"] == "signal"]
        assert signal["shadow"] is True and signal["live_trade"] == world.bot.trade.trade  # type: ignore[union-attr]
        assert signal["ema9"] == 43_610.0 and signal["low"] == 43_600.0
        await world.close(43_660.0, low=43_640.0)  # through the trigger: the hypothetical fill
        await world.close(43_560.0, low=43_470.0)  # through its own stop, above E1: no DCA
        assert len(world.entry_calls()) == sent  # FakeDeribit saw no order for it
        statuses = [x["status"] for x in world.events(pullback.SLICE_EVENT)]
        assert statuses == ["signal", "entry"]
        [out] = world.events(pullback.EXIT_EVENT)
        assert out["exit"] == "stop" and out["final"] is True
        shown = ShadowReader(tmp_path, "BTC").day(NOON.date(), NOON + timedelta(hours=1))
        [trade] = shown.trades
        assert (trade.setup, trade.status, trade.entry) == ("pullback slice", "closed", 43_640.5)
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_off_mode_journals_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fire_at_the_next_5m_close(monkeypatch, 43_600.0, 43_640.0)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, PullbackSettings(mode="off"))
        assert not world.events(pullback.SLICE_EVENT) and not world.events(pullback.LIVE_EVENT)
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_live_mode_places_the_slice_with_its_own_stop_and_one_more_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fire_at_the_next_5m_close(monkeypatch, 43_600.0, 43_640.0)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, PullbackSettings(mode="live"))
        bot = world.bot
        assert bot is not None and bot.trade is not None and world.client is not None
        trade = bot.trade
        [signal] = world.events(pullback.LIVE_EVENT)
        assert signal["status"] == "signal"
        entry = world.entry_calls()[-1]
        label = f"adl-{RUN}-{trade.trade}-2"
        assert entry["label"] == label and entry["amount"] == SLICE
        own_stop = pullback_stop("buy", 43_600.0, 43_640.0)  # from the trigger: any fill is above
        [line] = [x for x in world.events("slice") if x.get("pullback")]
        assert (line["trigger"], line["stop"]) == (43_640.0, own_stop)
        assert own_stop == 43_530.5  # 25 bp below the trigger: farther than 43,599.5

        await world.fill_entry(2, 43_641.0)
        stops = sorted((s["amount"], s["trigger_price"]) for s in world.fake.stops())
        assert stops == sorted([(SLICE, trade.build.fixed_stop), (SLICE, own_stop)])
        assert world.fake.position == 2 * SLICE  # the stops cover exactly each slice
        await world.close(43_650.0, low=43_640.0)
        position = bot.position()
        assert position is not None and len(position.open_slices) == 2
        assert bot.market is not None
        plan = exits.resting_exits(position, bot.market, bot.exit_rules)
        assert len(plan) <= 2 and {o.allocations[0][0] for o in plan} <= {
            f"adl-{RUN}-{trade.trade}-1",
            label,
        }
        await world.client.close()

    run(scenario)


def test_live_mode_an_unfilled_entry_is_cancelled_at_the_next_5m_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fire_at_the_next_5m_close(monkeypatch, 43_600.0, 43_640.0)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, PullbackSettings(mode="live"))
        bot = world.bot
        assert bot is not None and bot.trade is not None and world.client is not None
        label = bot.trade.pb_label
        assert label is not None
        for _ in range(10):  # below the trigger until the next 5-minute close
            await world.close(43_630.0, low=43_620.0)
        cancelled = [x for x in world.events("cancelled") if x.get("pullback")]
        assert cancelled and "next 5-minute close" in cancelled[0]["reason"]
        assert world.client.state.entries[label].state not in ("open", "untriggered")
        await world.client.close()

    run(scenario)


def test_a_restart_never_makes_a_pullback_entry_the_build_s_working_stop(tmp_path: Path) -> None:
    from agentic_daytrade_lab.bot.journal import BotJournal

    journal = BotJournal(tmp_path, "BTC")
    now = NOON
    journal.write(now, "trade", trade=7, run=RUN, direction="buy", decided_at=now,
                  range=[43_300.0, 43_700.0], last_close=43_550.0, stop=43_100.0)  # fmt: skip
    for n, extra in ((1, False), (2, True)):
        journal.write(now, "slice", trade=7, slice=n, trigger=43_550.0, limit=43_552.0,
                      stop=43_100.0, amount=200.0, pullback=extra or None)  # fmt: skip
    journaled = journal.open_trade(now + timedelta(minutes=1))
    assert journaled is not None
    assert [(n, s.extra) for n, s in sorted(journaled.slices.items())] == [(1, False), (2, True)]


# --- PRD v3.36 (2026-12-27): pullback slices live, validated by the RSI table and the flow -------


def test_v336_pullback_slices_are_live_by_default() -> None:
    from agentic_daytrade_lab.config import Settings

    assert pullback.DEFAULT_PULLBACK.mode == "live" and pullback.DEFAULT_PULLBACK.rsi_table
    assert pullback.DEFAULT_PULLBACK.version == "2026-12-27-pullback-slices-live"
    assert Settings.model_fields["pullback_slices"].default == "live"


@pytest.mark.parametrize(
    ("direction", "blocked", "passed"),
    [("buy", 55.0, 66.0), ("sell", 45.0, 34.0)],
)
def test_v336_the_rsi_table_gates_the_ema9_touch(
    direction: str, blocked: float, passed: float
) -> None:
    """The re-entries' table at EMA 9: RSI >= 65 for a long, <= 35 for a short. v3.38: that is
    v3.37's table (`reentry.V3_37`), passed explicitly; U1's band is tested in
    `test_reentry_v338.py`."""
    from agentic_daytrade_lab.trading.reentry import V3_37

    if direction == "buy":
        reading = OWNER["16:15"][0]
    else:
        reading = Reading(at("10:05"), 46_000.0, 46_090.5, 45_950.0, 45_980.0, 46_090.0,
                          46_190.0, 60.0, 0, False)  # fmt: skip
    d = "buy" if direction == "buy" else "sell"
    kw = {"filled": 1, "gate": True, "rsi_settings": V3_37}
    _, no = assess(State(), replace(reading, rsi=blocked), d, **kw)  # type: ignore[arg-type]
    assert not no.fired and no.failed == ("RSI",)
    assert f"RSI {blocked:.1f}" in no.reason
    _, yes = assess(State(), replace(reading, rsi=passed), d, **kw)  # type: ignore[arg-type]
    assert yes.fired, yes.reason
    assert f"RSI {passed:.1f}" in yes.reason  # journaled in the slice's reason
    assert yes.data()["rsi"] == passed
    _, missing = assess(State(), replace(reading, rsi=None), d, **kw)  # type: ignore[arg-type]
    assert missing.failed == ("RSI",)  # no RSI (not warm): no slice
    # the 20/12 rule without the table (the replay's comparison) fires at either RSI
    off = PullbackSettings(rsi_table=False)
    _, old = assess(State(), replace(reading, rsi=blocked), d, filled=1, gate=True, settings=off)
    assert old.fired


def test_v336_the_values_are_the_reentries() -> None:
    from agentic_daytrade_lab.trading import reentry

    reading = replace(OWNER["16:15"][0], rsi=55.0)
    # v3.38: from v3.37's table (>= 65 blocks 55), a looser band set on the re-entries' settings
    _, before = assess(State(), reading, "buy", filled=1, gate=True, rsi_settings=reentry.V3_37)
    assert not before.fired
    looser = reentry.V3_37.model_copy(update={"ema9_buy_rsi": (50.0, 100.0)})
    _, check = assess(State(), reading, "buy", filled=1, gate=True, rsi_settings=looser)
    assert check.fired  # one table: the re-entries' settings move both


def test_v336_the_flow_gate_no_go_still_blocks() -> None:
    reading = replace(OWNER["16:15"][0], rsi=55.0)  # v3.38 (U1): in the band (v3.36: 66)
    _, check = assess(State(), reading, "buy", filled=1, gate=False)
    assert not check.fired and check.failed == ("flow",)
