"""PRD v3.37 (E4 §3 and §7, `decisions/2026-12-27-touch-inside-the-forming-candle.md`, #311): a
touch of EMA 9 / SMA 20 inside the forming 5-minute candle arms the re-entry or the pullback
slice; the forming candle's EMA 9, SMA 20 and RSI 14 are computed in O(1) from the last closed
values with the last price as the close.

The bot's scenario is `test_pullback.one_slice_until_the_5m_close` (a long of one slice filled at
43,551, the 5-minute close of 12:05 UTC), with the at-the-close re-entry detector silenced and
the forming candle's seed set to known values (the real indicators of that history are not a
trend). The flow recorder's rows carry the candles' price (43,640) unless a test writes its own.
"""

import asyncio
import math
import random
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import IndicatorSet, indicator_set, rsi, rsi_averages
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import V3_37_REENTRIES, ReplayConfig
from agentic_daytrade_lab.trading import intra_candle, pullback, reentry
from agentic_daytrade_lab.trading.intra_candle import Seed
from agentic_daytrade_lab.trading.reentry import EMA9, SMA20, ReentrySettings, State
from tests import research_bars, test_bot
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import RUN, World, run
from tests.test_live_candle_entry import run as replay
from tests.test_pullback import one_slice_until_the_5m_close
from tests.test_research_playbook_replay import walls_row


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


FIVE = timedelta(minutes=5)
SECOND = timedelta(seconds=1)
THIRTY = timedelta(seconds=30)
T0 = datetime(2026, 12, 18, 12, 5, tzinfo=UTC)  # the forming candle opens here
START_REPLAY = research_bars.START


def five(start: datetime, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(start, FIVE, o, h, low, c, 1.0, 1.0, 1)


def walk(n: int, seed: int = 7) -> list[Candle]:
    rng = random.Random(seed)
    start = datetime(2026, 12, 18, tzinfo=UTC)
    out, price = [], 49_000.0
    for i in range(n):
        close = round(price + rng.uniform(-60, 60), 1)
        out.append(five(start + i * FIVE, price, max(price, close) + 10, min(price, close) - 10,
                        close))  # fmt: skip
        price = close
    return out


def intra_on(monkeypatch: pytest.MonkeyPatch, settings: ReentrySettings | None = None) -> None:
    """The touch is off by default since 2026-12-27 (the owner); the bot scenarios turn it on in
    the bot's default settings, which seed the forming candle at the 5-minute close."""
    base = settings or reentry.DEFAULT_REENTRY
    monkeypatch.setattr(reentry, "DEFAULT_REENTRY", base.model_copy(update={"intra_candle": True}))


def check_v337(*args: Any, **kw: Any) -> intra_candle.Check:
    """v3.38: these scenarios read v3.37's RSI table (EMA 9 >= 65 / <= 35, `reentry.V3_37`); U1's
    band (50-60 / 40-50) on the forming RSI is `test_u1_*` below."""
    kw.setdefault("settings", reentry.V3_37)
    return intra_candle.check(*args, **kw)


def sell_seed(**values: Any) -> Seed:
    """A short in a strong down trend: the last close 49,200 under EMA 9 49,240 under SMA 20."""
    base = Seed(start=T0, direction="sell", close=49_200.0, ema9=49_240.0, sma20=49_300.0,
                sma_tail=19 * 49_310.0, gain=2.0, loss=10.0, strong=True, strong_note="strong",
                pb_trend=True, lateral=False, pb_note="trend")  # fmt: skip
    return replace(base, **values)


# --- the pure function --------------------------------------------------------------------------


def test_the_incremental_indicators_equal_the_full_recompute() -> None:
    candles = walk(80)
    ind = indicator_set(candles)
    seed = intra_candle.seed_at(ind, "sell", in_range=False)
    assert seed is not None and seed.start == candles[-1].end
    assert rsi_averages([c.close for c in candles], 14) is not None
    last = candles[-1].close
    for price in (last, last - 137.5, last + 0.5, last + 212.0, 48_000.0, 50_000.0):
        values = intra_candle.forming(seed, price)
        bar = five(seed.start, last, max(last, price), min(last, price), price)
        full = indicator_set([*candles, bar])
        assert values.ema9 == pytest.approx(full.ema9[-1], rel=1e-12)
        assert values.sma20 == pytest.approx(full.sma20[-1], rel=1e-12)
        assert values.rsi14 == pytest.approx(full.rsi14[-1], rel=1e-9)
    # the averages behind the RSI are its own steps
    closes = [c.close for c in candles]
    gain, loss = rsi_averages(closes, 14) or (math.nan, math.nan)
    assert 100 - 100 / (1 + gain / loss) == pytest.approx(rsi(closes, 14)[-1])


def test_not_warm_no_seed() -> None:
    assert intra_candle.seed_at(indicator_set(walk(15)), "buy", in_range=False) is None


def test_a_price_meets_the_forming_average_exactly_at_the_touch_level() -> None:
    seed = sell_seed()
    for level in (EMA9, SMA20):
        at = intra_candle.touch_level(seed, level)
        assert intra_candle.forming(seed, at).average(level) == pytest.approx(at)
        above, below = at + 0.5, at - 0.5
        assert above >= intra_candle.forming(seed, above).average(level)
        assert below < intra_candle.forming(seed, below).average(level)


def test_a_short_touch_of_the_forming_ema9_arms_with_the_rsi_of_the_forming_candle() -> None:
    """The issue's scenario: a short after X1, EMA 9 forming at 49,240 and RSI <= 35; the last
    price trades 49,241 inside the candle: the re-entry is armed."""
    seed = sell_seed()
    check = check_v337(seed, 49_241.0, 49_241.0, reentry_room=None, pullback_room="off")
    touch = check.touch
    assert touch is not None and (touch.kind, touch.level) == ("reentry", EMA9)
    assert touch.price == 49_241.0
    assert touch.values == intra_candle.forming(seed, 49_241.0)
    assert touch.values.rsi14 <= 35.0
    assert touch.average == pytest.approx(49_240.2)
    assert "inside the forming 5-minute candle" in touch.reason
    signal = intra_candle.to_signal(touch, seed, T0 + timedelta(minutes=2, seconds=10), 0.5)
    assert signal.intra and signal.on_30s and signal.is_reentry and signal.time == T0
    assert signal.data()["intra_candle"] is True
    # one tick short of it: no touch at all
    assert check_v337(seed, 49_239.5, 49_239.5, reentry_room=None,
                              pullback_room=None).touch is None  # fmt: skip


def test_a_bar_whose_high_reached_the_level_is_read_at_the_level() -> None:
    seed = sell_seed()
    touch = check_v337(seed, 49_200.0, 49_300.0, reentry_room=None,
                               pullback_room=None).touch  # fmt: skip
    assert touch is not None and touch.price == 49_240.0  # the moment it met EMA 9
    gapped = check_v337(sell_seed(gain=1.0), 49_250.0, 49_300.0, reentry_room=None,
                                pullback_room=None).touch  # fmt: skip
    assert gapped is not None and gapped.price == 49_250.0  # opened beyond it: at the open
    assert intra_candle.touch_price("buy", 100.0, 105.0, 99.0) == 100.0
    assert intra_candle.touch_price("buy", 100.0, 98.0, 97.0) == 98.0
    assert intra_candle.touch_price("buy", 100.0, 105.0, 101.0) is None


def test_the_rsi_table_reads_the_forming_rsi_not_the_closed_one() -> None:
    # closed RSI 33.3 (<= 35) but the move up to EMA 9 lifts the forming RSI above 35: refused
    seed = sell_seed(gain=3.0, loss=6.0)
    assert 100 - 100 / (1 + 3.0 / 6.0) <= 35.0
    check = check_v337(seed, 49_241.0, 49_241.0, reentry_room=None, pullback_room=None)
    assert check.touch is None
    assert any("re-entry at EMA 9 (RSI)" in n for n in check.notes)
    assert any(n.startswith("pullback slice (RSI)") for n in check.notes)
    # SMA 20 needs 40-60 on the forming RSI: a touch of the forming SMA 20 there arms (EMA 9,
    # touched on the way at the same price, fails its <= 35)
    seed = sell_seed(gain=3.0, loss=10.0)
    sma = intra_candle.touch_level(seed, SMA20)
    touch = check_v337(seed, sma, sma, reentry_room=None, pullback_room=None).touch
    assert touch is not None and touch.level == SMA20
    assert 40.0 <= touch.values.rsi14 <= 60.0


def test_the_closed_candle_tests_and_the_rooms_gate_it() -> None:
    # no strong trend at the last close: no re-entry, but the pullback slice's own trend holds
    seed = sell_seed(strong=False)
    touch = check_v337(seed, 49_241.0, 49_241.0, reentry_room=None,
                               pullback_room=None).touch  # fmt: skip
    assert touch is not None and touch.kind == "pullback"
    lateral = sell_seed(strong=False, lateral=True)
    check = check_v337(lateral, 49_241.0, 49_241.0, reentry_room=None, pullback_room=None)
    assert check.touch is None and any("lateral" in n for n in check.notes)
    # the caller's rooms
    full = check_v337(sell_seed(), 49_241.0, 49_241.0, reentry_room="5 slices",
                              pullback_room="5 slices")  # fmt: skip
    assert full.touch is None
    # the last close already across the average: not a pullback to it
    across = sell_seed(close=49_250.0)
    assert check_v337(across, 49_260.0, 49_260.0, reentry_room=None,
                              pullback_room=None).touch is None  # fmt: skip
    # beyond the trade's X5
    beyond = check_v337(sell_seed(), 49_241.0, 49_241.0, reentry_room=None,
                                pullback_room=None, x5=(49_250.0, 49_400.0))  # fmt: skip
    assert beyond.touch is None


def test_a_close_across_the_average_against_the_trade() -> None:
    assert intra_candle.closed_across("sell", 49_250.0, 49_240.0)
    assert not intra_candle.closed_across("sell", 49_230.0, 49_240.0)
    assert intra_candle.closed_across("buy", 43_600.0, 43_610.0)
    assert not intra_candle.closed_across("buy", 43_620.0, 43_610.0)


def test_a_pullback_slice_armed_inside_keeps_its_25_bp_stop() -> None:
    seed = sell_seed(strong=False)
    touch = check_v337(seed, 49_241.0, 49_241.0, reentry_room=None,
                               pullback_room=None).touch  # fmt: skip
    assert touch is not None
    signal = intra_candle.to_signal(touch, seed, T0, 0.5)
    watch = reentry.Watch("sell", T0, 49_230.0, 2.0, 4.0, 4.0, high=49_236.0, low=49_229.0)
    stop = intra_candle.watch_stop(signal, watch, 0.5, reentry_min_stop_bp=25.0)
    assert stop == math.ceil(49_230.0 * 1.0025 / 0.5) * 0.5  # 25 bp beats one tick over 49,236
    re = replace(signal, kind="reentry")
    # v3.38: v3.37's re-entry stop (no floor) is one tick over the running high...
    stop = intra_candle.watch_stop(re, watch, 0.5, reentry_min_stop_bp=0.0)
    assert stop == reentry.fill_stop(watch, 0.5) == 49_236.5
    # ...and U1's (25 bp from the trigger, the farther) is the pullback slice's
    stop = intra_candle.watch_stop(re, watch, 0.5, reentry_min_stop_bp=25.0)
    assert stop == reentry.fill_stop(watch, 0.5, 25.0) == 49_353.5


def test_the_setting_is_off_by_default() -> None:
    """The owner, 2026-12-27: U1 goes live with the touch inside the forming candle off (the
    v3.38 replay: re-entries 121 -> 348 at -8.3 bp against -4.4, 55 % repainted)."""
    assert ReentrySettings().intra_candle is False
    assert reentry.DEFAULT_REENTRY.intra_candle is False
    assert reentry.DEFAULT_REENTRY.version == "2026-12-27-unified-pullback-rule-u1"


# --- the bot ------------------------------------------------------------------------------------

MID = {"price": 43_640.0}


def priced_rows(end: datetime, buy: float = 3.0, sell: float = 1.0) -> list[FlowRow]:
    """The recorder's 120 rows, each second's top of book at `MID` (the candles' price)."""
    p = MID["price"]
    return [replace(r, best_bid=p - 0.25, best_ask=p + 0.25) for r in ORIGINAL(end, buy, sell)]


ORIGINAL = test_bot.flow_rows


def quiet(monkeypatch: pytest.MonkeyPatch, **seed: Any) -> None:
    """No at-the-close re-entry; the forming candle's seed set to known values (a long: EMA 9
    43,610 under the last close 43,640, SMA 20's touch level 43,500, RSI 69.7 at 43,609.5)."""
    monkeypatch.setattr(test_bot, "flow_rows", priced_rows)

    def no_reentry(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        return state, reentry.Check(None, "no re-entry (test)", ("touch",))

    monkeypatch.setattr(reentry, "assess", no_reentry)
    real = intra_candle.seed_at
    values = {"close": 43_640.0, "ema9": 43_610.0, "sma20": 43_560.0, "sma_tail": 19 * 43_500.0,
              "gain": 10.0, "loss": 2.0, "strong": True, **seed}  # fmt: skip

    def seeded(ind: IndicatorSet, direction: str, **kw: Any) -> Seed | None:
        made = real(ind, direction, **kw)  # type: ignore[arg-type]
        return None if made is None else replace(made, **values)

    monkeypatch.setattr(intra_candle, "seed_at", seeded)


async def second(world: World, t: datetime, price: float, rows: list[FlowRow]) -> None:
    """One flow second at `price` (the recorder rewrites its recent rows), then a bot tick."""
    [base] = ORIGINAL(t + SECOND)[-1:]
    rows.append(replace(base, time=t, best_bid=price - 0.25, best_ask=price + 0.25))
    store = FlowStore(world.root)
    store.write_recent(INSTRUMENT, [*priced_rows(t), *rows])
    store.write_latest(INSTRUMENT, t + SECOND, t + SECOND)
    await world.tick(t + SECOND + timedelta(milliseconds=100))


def statuses(world: World) -> list[str]:
    return [x["status"] for x in world.events(reentry.EVENT)]


def test_a_touch_at_minute_2_arms_and_waits_for_the_30s_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Inside the 12:05 candle the price trades 43,612 at 12:07:10, then 43,609.5 at 12:07:11,
    under the forming EMA 9: the re-entry is armed then (the second's end, 12:07:12), journaled
    `armed (intra-candle)` with the forming values; the 30 s candle closing at 12:07:30 is the
    entry candle of the 30 s entry (no order before its next candle moves against the trade)."""
    quiet(monkeypatch)
    intra_on(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot = world.bot
        assert bot is not None and bot.trade is not None
        # v3.38: the scenario's RSI 69.7 is v3.37's pass; the touch is off by default since
        # 2026-12-27, so the scenario turns it on
        bot.reentry_settings = reentry.V3_37.model_copy(update={"intra_candle": True})
        trade = bot.trade
        assert trade.intra_seed is not None and trade.intra_seed.start == T0
        for _ in range(4):  # to 12:07:00, every low above the forming EMA 9
            await world.close(43_640.0, low=43_620.0)
        rows: list[FlowRow] = []
        await second(world, T0 + timedelta(minutes=2, seconds=10), 43_612.0, rows)
        assert trade.pb_arm is None and not statuses(world)
        await second(world, T0 + timedelta(minutes=2, seconds=11), 43_609.5, rows)
        arm = trade.pb_arm
        assert isinstance(arm, reentry.Signal) and arm.intra and arm.level == EMA9
        assert arm.armed_at == T0 + timedelta(minutes=2, seconds=12)
        [armed] = world.events(reentry.EVENT)
        assert armed["status"] == intra_candle.ARMED
        assert armed["touch_price"] == 43_609.5 and armed["kind"] == "reentry"
        values = intra_candle.forming(trade.intra_seed, 43_609.5)
        assert armed["forming_ema9"] == round(values.ema9, 2)
        assert armed["forming_rsi"] == round(values.rsi14, 2) and values.rsi14 >= 65
        before = len(world.entry_calls())
        await world.close(43_640.0, low=43_608.0)  # 12:07:30: the entry candle
        assert statuses(world)[-1] == "armed"
        assert len(world.entry_calls()) == before  # never at the touch, never at a close
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_a_5m_close_across_the_average_cancels_the_unfilled_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Armed by the 30 s candle closing at 12:07:30 (its low 43,605 under the forming EMA 9);
    no move against until the last 30 s candle; there the buy-stop rests, unfilled, and the
    12:10 close comes back under EMA 9: the order is cancelled, `cancelled (close across)`."""
    quiet(monkeypatch)
    intra_on(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot, client = world.bot, world.client
        assert bot is not None and bot.trade is not None and client is not None
        # v3.38: the scenario's RSI 69.7 is v3.37's pass; the touch is off by default since
        # 2026-12-27, so the scenario turns it on
        bot.reentry_settings = reentry.V3_37.model_copy(update={"intra_candle": True})
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        for _ in range(4):
            await world.close(43_640.0, low=43_620.0)
        await world.close(43_640.0, low=43_605.0)  # 12:07:30: the touch, and the entry candle
        arm = trade.pb_arm
        assert isinstance(arm, reentry.Signal) and arm.intra
        assert arm.armed_at == T0 + timedelta(minutes=2, seconds=30)
        assert statuses(world) == [intra_candle.ARMED, "armed"]
        for _ in range(4):  # to 12:09:30, no move against: no order
            await world.close(43_640.0, low=43_635.0)
        assert not [c for c in world.entry_calls() if c["label"] == label]
        threshold = trade.re_watch.threshold if trade.re_watch else 0.0
        rows: list[FlowRow] = []
        drop = math.floor((43_640.0 - threshold - 1.0) * 2) / 2
        await second(world, T0 + timedelta(minutes=4, seconds=31), drop, rows)
        [placed] = [c for c in world.entry_calls() if c["label"] == label]
        assert placed["trigger_price"] == 43_640.0
        MID["price"] = 43_560.0
        try:
            await world.close(43_560.0, low=43_555.0)  # 12:10, under EMA 9: across
        finally:
            MID["price"] = 43_640.0
        [cancelled] = [x for x in world.events("cancelled") if x.get("intra_candle")]
        assert "the touch repainted" in cancelled["reason"]
        assert not [o for o in world.fake.open.values() if o["label"] == label]
        [ended] = [x for x in world.events(reentry.EVENT) if x["status"] == intra_candle.CANCELLED]
        assert ended["level"] == EMA9 and "against the trade" in ended["reason"]
        assert trade.pb_arm is None and trade.re_watch is None
        await client.close()

    run(scenario)


class Counted(Stores):
    """The stores, each read counted."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.reads: Counter[str] = Counter()

    def closed(self, *args: Any, **kw: Any) -> list[Candle]:
        self.reads["closed"] += 1
        return super().closed(*args, **kw)

    def walls_at(self, now: datetime) -> Any:
        self.reads["walls_at"] += 1
        return super().walls_at(now)

    def flow_rows(self, now: datetime) -> list[FlowRow]:
        self.reads["flow_rows"] += 1
        return super().flow_rows(now)

    def flow_end(self) -> datetime | None:
        self.reads["flow_end"] += 1
        return super().flow_end()


async def drive(world: World, settings: ReentrySettings) -> Counter[str]:
    """The scenario to 12:05, then a forming candle with seconds and 30 s closes that never
    touch (the seed's EMA 9 far below): the stores' reads counted from 12:05 on."""
    await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="live"))
    bot = world.bot
    assert bot is not None
    counted = Counted(world.root, "BTC", INSTRUMENT)
    bot.stores = counted
    bot.reentry_settings = settings
    rows: list[FlowRow] = []
    for k in range(2):
        await world.close(43_640.0, low=43_620.0)
        for s in range(3):
            await second(world, T0 + (k + 1) * THIRTY + (s + 1) * SECOND, 43_630.0, rows)
    for _ in range(8):  # through the 12:10 close
        await world.close(43_640.0, low=43_620.0)
    assert world.client is not None
    await world.client.close()
    return counted.reads


def test_no_new_store_reads_per_tick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With the touch test on, the bot reads the stores exactly as often as with it off: the
    forming candle's prices come from the rows a tick already read and the 30 s closes."""
    quiet(monkeypatch, ema9=40_000.0, close=40_100.0)  # never touched: the test runs, never arms

    async def both() -> tuple[Counter[str], Counter[str]]:
        on = await drive(World(tmp_path / "on"), ReentrySettings())
        off = await drive(World(tmp_path / "off"), ReentrySettings(intra_candle=False))
        return on, off

    on, off = asyncio.run(asyncio.wait_for(both(), timeout=120))
    assert on == off and on["flow_rows"] > 0


def test_intra_candle_off_is_the_close_rule_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`intra_candle=False` journals and orders exactly as the bot without the touch test (its
    three hooks removed), through a forming candle that touches EMA 9."""
    quiet(monkeypatch)

    async def once(root: Path, settings: ReentrySettings, hooks: bool) -> tuple[Any, ...]:
        # the bot's default as the run's settings, so the 5-minute close seeds (or not) as they say
        monkeypatch.setattr(reentry, "DEFAULT_REENTRY", settings)
        world = World(root)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot = world.bot
        assert bot is not None and world.client is not None
        bot.reentry_settings = settings
        if not hooks:  # today's bot: no seed, no test at a 30 s close or a second

            async def nothing(*_: Any) -> None:
                return None

            monkeypatch.setattr(bot, "_intra_30s", nothing)
            monkeypatch.setattr(bot, "_intra_tick", nothing)
        rows: list[FlowRow] = []
        await world.close(43_640.0, low=43_605.0)  # a touch of the forming EMA 9
        await second(world, T0 + THIRTY + SECOND, 43_600.0, rows)
        for _ in range(9):
            await world.close(43_640.0, low=43_600.0)
        await world.client.close()
        return tuple(world.lines()), tuple(world.entry_calls())

    async def three() -> tuple[tuple[Any, ...], ...]:
        # v3.38: on v3.37's table (`V3_37`), which the scenario's forming RSI passes
        v337 = reentry.V3_37
        off = await once(tmp_path / "off", v337.model_copy(update={"intra_candle": False}), True)
        today = await once(tmp_path / "today", v337, hooks=False)
        # off by default since 2026-12-27: the scenario turns it on
        on = await once(tmp_path / "on", v337.model_copy(update={"intra_candle": True}), hooks=True)
        return off, today, on

    off, today, on = asyncio.run(asyncio.wait_for(three(), timeout=180))
    assert off == today
    assert [x for x in on[0] if x.get("status") == intra_candle.ARMED]  # the touch was there
    assert not [x for x in off[0] if x.get("intra_candle") or x.get("status") == "armed"]


# --- the replay ---------------------------------------------------------------------------------


def rising_with_dips() -> Any:
    """`test_live_candle_entry`'s long: a range, a fall into the put range, then 30 s bars
    rising 10 each, every one dipping 8 under its open first."""
    rows: list[tuple[float, float, float, float, float]] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    for _ in range(70):
        o, price = price, price + 10
        rows.append((o, price, o - 8, price, 1.0))
    rows += [(price, price + 2, price - 2, price, 1.0)] * 40
    return research_bars.bars(rows, buy=[0.9] * len(rows))


def test_the_replay_arms_inside_the_candle_on_the_1s_bars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No re-entry at the close (silenced); the forming candle's EMA 9 set 5 under the last
    close: the dips of the rising bars touch it inside the candle. With `intra_candle` the
    re-entries arm there and fill (labelled `-re`, counted by kind); without it none."""

    def no_reentry(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        return state, reentry.Check(None, "no re-entry (test)", ("touch",))

    monkeypatch.setattr(reentry, "assess", no_reentry)
    real = intra_candle.seed_at

    def seeded(ind: IndicatorSet, direction: str, **kw: Any) -> Seed | None:
        made = real(ind, direction, **kw)  # type: ignore[arg-type]
        if made is None:
            return None
        return replace(made, ema9=made.close - 5, strong=True, gain=10.0, loss=1.0)

    monkeypatch.setattr(intra_candle, "seed_at", seeded)
    b = rising_with_dips()
    row = walls_row(START_REPLAY)
    # v3.38: the seed's forming RSI (> 90) is a v3.37 pass (`V3_37_REENTRIES`), not a U1 one
    off = replay(b, ReplayConfig(**V3_37_REENTRIES), row)
    assert not [t for t in off.filled if t.re_stops or t.intra_armed]
    out = replay(b, ReplayConfig(intra_candle=True, **V3_37_REENTRIES), row)
    armed = sum(t.intra_armed.get("reentry", 0) for t in out.filled)
    fills = sum(t.intra_fills.get("reentry", 0) for t in out.filled)
    assert armed >= 1 and fills >= 1
    assert fills == sum(len(t.re_stops) for t in out.filled)
    summary = ps.intra_summary(out.filled)
    assert summary["armed"]["reentry"] == armed and summary["repaint"] <= armed
    text, sidecar = ps.render_single(out, START_REPLAY.date(), START_REPLAY.date())
    assert "Inside the forming candle (#311)" in text and sidecar["intra_candle"] == summary
    assert ps.config_name(ReplayConfig(intra_candle=True)) == (
        "touch inside the forming 5-minute candle (#311)"
    )


def test_the_cli_builds_the_intra_candle_config() -> None:
    args = cli._parser().parse_args(
        ["playbook-replay", "--single", "--pullback-live", "--intra-candle"]
    )
    cfg = cli.single_config(args)
    assert cfg.intra_candle and cfg.pullback and cli._variant_flags(args)


# --- #319: the touch confirmed by a later 30 s close (research) ---------------------------------


def test_a_close_back_on_the_trades_side_of_the_forming_average_confirms() -> None:
    """A short touched the forming EMA 9 (touch level 49,240); a later 30 s close confirms it
    when below the forming EMA 9 at that close, and with `close_beyond_touch` also below the
    touch bar's close. A long mirrors it. "none" never waits."""
    seed = sell_seed()
    at = intra_candle.touch_level(seed, EMA9)
    assert intra_candle.confirmed(seed, EMA9, at - 0.5, at + 3.0, "close_back")
    assert not intra_candle.confirmed(seed, EMA9, at + 0.5, at + 3.0, "close_back")
    assert not intra_candle.confirmed(seed, EMA9, at, at + 3.0, "close_back")  # on it: not back
    # beyond the touch bar's close too
    assert intra_candle.confirmed(seed, EMA9, at - 2.0, at - 1.0, "close_beyond_touch")
    assert not intra_candle.confirmed(seed, EMA9, at - 2.0, at - 2.0, "close_beyond_touch")
    assert not intra_candle.confirmed(seed, EMA9, at - 2.0, at - 5.0, "close_beyond_touch")
    assert not intra_candle.confirmed(seed, EMA9, at + 1.0, at + 5.0, "close_beyond_touch")
    # SMA 20 reads its own forming value
    sma = intra_candle.touch_level(seed, SMA20)
    assert intra_candle.confirmed(seed, SMA20, sma - 0.5, sma, "close_back")
    assert not intra_candle.confirmed(seed, SMA20, sma + 0.5, sma, "close_back")
    # a long: above the forming average
    buy = sell_seed(direction="buy", close=49_300.0, ema9=49_240.0)
    assert intra_candle.confirmed(buy, EMA9, 49_241.0, 49_239.0, "close_beyond_touch")
    assert not intra_candle.confirmed(buy, EMA9, 49_239.0, 49_230.0, "close_back")
    assert intra_candle.confirmed(seed, EMA9, at + 100.0, at, "none")


def test_the_replay_arms_a_confirmed_touch_only_at_a_later_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rising bars of `rising_with_dips` close above the forming EMA 9 and above the touch
    bar's close: with `intra_confirm` each touch waits and a later close arms it; with a
    confirmation that never comes, nothing arms and every touch lapses."""

    def no_reentry(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        return state, reentry.Check(None, "no re-entry (test)", ("touch",))

    monkeypatch.setattr(reentry, "assess", no_reentry)
    real = intra_candle.seed_at

    def seeded(ind: IndicatorSet, direction: str, **kw: Any) -> Seed | None:
        made = real(ind, direction, **kw)  # type: ignore[arg-type]
        if made is None:
            return None
        return replace(made, ema9=made.close - 5, strong=True, gain=10.0, loss=1.0)

    monkeypatch.setattr(intra_candle, "seed_at", seeded)
    b = rising_with_dips()
    row = walls_row(START_REPLAY)
    for mode in ("close_back", "close_beyond_touch"):
        cfg = ReplayConfig(intra_candle=True, intra_confirm=mode, **V3_37_REENTRIES)
        out = replay(b, cfg, row)
        armed = sum(t.intra_armed.get("reentry", 0) for t in out.filled)
        waited = sum(t.intra_waits for t in out.filled)
        assert 1 <= armed <= waited
        assert sum(t.intra_fills.get("reentry", 0) for t in out.filled) >= 1
        summary = ps.intra_summary(out.filled)
        assert summary["waited"] == waited
        assert "Touches waiting for a confirming 30 s close (#319)" in ps.intra_line(summary)
    monkeypatch.setattr(intra_candle, "confirmed", lambda *_: False)
    never = replay(b, ReplayConfig(intra_candle=True, intra_confirm="close_back",
                                   **V3_37_REENTRIES), row)  # fmt: skip
    assert sum(t.intra_waits for t in never.filled) >= 1
    assert not [t for t in never.filled if t.intra_armed or t.re_stops]
    assert (
        never.counts.get("intra-candle: touches unconfirmed at the 5-minute close (lapsed)", 0) >= 1
    )


def test_intra_confirm_needs_the_touch_and_the_cli_implies_it() -> None:
    with pytest.raises(ValueError, match="intra_confirm"):
        ReplayConfig(intra_confirm="close_back")
    args = cli._parser().parse_args(
        ["playbook-replay", "--single", "--pullback-live", "--intra-confirm", "close_back"]
    )
    cfg = cli.single_config(args)
    assert cfg.intra_candle and cfg.intra_confirm == "close_back" and cli._variant_flags(args)
    assert ps.config_name(cfg).endswith("the touch confirmed by a 30 s close (close_back, #319)")
    assert ReplayConfig().intra_confirm == "none"


# --- PRD v3.38 (U1): the forming RSI against the 50-60 / 40-50 band ------------------------------


def test_u1_a_short_arms_on_a_forming_rsi_of_40_to_50() -> None:
    """U1's band on the forming candle: the issue's short (forming RSI <= 35) no longer arms at
    EMA 9; with the averages giving a forming RSI in 40-50 at the touch it does, and the note
    names the band."""
    seed = sell_seed()
    check = intra_candle.check(seed, 49_241.0, 49_241.0, reentry_room=None, pullback_room=None)
    assert check.touch is None and any("40-50 at EMA 9" in n for n in check.notes)
    mid = sell_seed(gain=5.0, loss=10.0)
    values = intra_candle.forming(mid, 49_241.0)
    assert 40.0 <= values.rsi14 <= 50.0
    touch = intra_candle.check(mid, 49_241.0, 49_241.0, reentry_room=None,
                               pullback_room="off").touch  # fmt: skip
    assert touch is not None and (touch.kind, touch.level) == ("reentry", EMA9)
    assert "40-50 at EMA 9" in touch.reason


def test_u1_the_intra_candle_re_entry_stop_has_the_25_bp_floor() -> None:
    seed = sell_seed(gain=5.0, loss=10.0)
    touch = intra_candle.check(seed, 49_241.0, 49_241.0, reentry_room=None,
                               pullback_room="off").touch  # fmt: skip
    assert touch is not None
    signal = intra_candle.to_signal(touch, seed, T0, 0.5)
    watch = reentry.Watch("sell", T0, 49_230.0, 2.0, 4.0, 4.0, high=49_236.0, low=49_229.0)
    floor = ReentrySettings().min_stop_bp
    stop = intra_candle.watch_stop(signal, watch, 0.5, reentry_min_stop_bp=floor)
    assert stop == math.ceil(49_230.0 * 1.0025 / 0.5) * 0.5
