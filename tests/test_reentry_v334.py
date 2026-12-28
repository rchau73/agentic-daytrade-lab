"""PRD v3.34 (E4 §7, `decisions/2026-12-26-reentries-live-with-the-30s-pullback-entry.md`):
re-entries live on testnet, with the owner's 30-second entry.

After a 30 s close inside the arming (the entry candle) the bot waits for the next 30 s candle to
move against the trade by max(1/4 of the entry candle's range, 1/4 of the median range of the
last 20 closed 30 s candles); only then a stop order at the entry candle's close, no tick added.
The slice's stop is one tick beyond the running fill candle's extreme as of the fill. No move:
no order, the next close starts again; an order unfilled at the next close is cancelled and the
watch starts again; the next 5-minute close lapses the arming. The time stop is unchanged.

The bot's scenario is `test_pullback.one_slice_until_the_5m_close`: a long of one slice filled at
43,551, the 5-minute close of 12:05 UTC arms a re-entry (the detector is replaced: its own tests
are `test_reentry_v331.py`). The running candle is read from the flow's one-second rows, each
second's top of book at its end (here bid = price - 0.25, ask = price + 0.25: the middle is the
price).
"""

import math
import statistics
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.trading import pullback, reentry
from agentic_daytrade_lab.trading.reentry import EMA9, ReentrySettings, State
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import RUN, SLICE, World, flow_rows, ms, run
from tests.test_pullback import one_slice_until_the_5m_close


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


SECOND = timedelta(seconds=1)
THIRTY = timedelta(seconds=30)
T0 = datetime(2026, 12, 18, 12, 5, tzinfo=UTC)  # the 5-minute close that arms the re-entry
SETTINGS = ReentrySettings()


def bar(start: datetime, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(start, THIRTY, o, h, low, c, 1.0, 1.0, 1)


def row(t: datetime, price: float, buy: float = 3.0, sell: float = 1.0) -> FlowRow:
    [base] = flow_rows(t + SECOND, buy, sell)[-1:]
    return replace(base, time=t, best_bid=price - 0.25, best_ask=price + 0.25)


# --- the pure rule ------------------------------------------------------------------------------


def test_re_entries_are_on_by_default() -> None:
    assert ReentrySettings().enabled is True
    assert reentry.DEFAULT_REENTRY.enabled is True
    assert (SETTINGS.adverse_frac, SETTINGS.adverse_vol_frac) == (0.25, 0.25)
    # v3.38 (U1): no time stop by default (v3.34-v3.37's 3 closes: `reentry.V3_37`)
    assert SETTINGS.adverse_median_candles == 20 and SETTINGS.time_stop_candles is None
    assert reentry.V3_37.time_stop_candles == 3


def test_the_threshold_is_a_quarter_of_the_range_or_of_the_median() -> None:
    # a wide entry candle: 1/4 of its range (40 -> 10) beats 1/4 of the median (12 -> 3)
    assert reentry.adverse_threshold(40.0, [10.0, 12.0, 14.0], SETTINGS) == (10.0, 12.0)
    # a small one: 1/4 of the median (40 -> 10) beats 1/4 of its range (4 -> 1)
    assert reentry.adverse_threshold(4.0, [30.0, 40.0, 50.0], SETTINGS) == (10.0, 40.0)
    # both settings move it
    wide = ReentrySettings(adverse_frac=0.5, adverse_vol_frac=0.1)
    assert reentry.adverse_threshold(40.0, [100.0], wide) == (20.0, 100.0)
    # never under one tick: a flat candle and no history
    assert reentry.adverse_threshold(0.0, [], SETTINGS) == (0.5, None)


def test_the_watch_takes_the_last_20_candles_and_the_running_extremes() -> None:
    start = datetime(2026, 12, 26, 15, tzinfo=UTC)
    # 25 candles of range 8, then the entry candle of range 2: the median of the last 20 is 8
    recent = [bar(start + k * THIRTY, 100, 104, 96, 100) for k in range(25)]
    entry = bar(start + 25 * THIRTY, 100, 101, 99, 100.5)
    watch = reentry.start_watch("sell", entry, [*recent, entry], SETTINGS)
    assert (watch.start, watch.close, watch.entry_range) == (entry.end, 100.5, 2.0)
    assert watch.median_range == 8.0 and watch.threshold == 2.0  # 1/4 x 8 beats 1/4 x 2
    # a short: the move against is up; a row before the candle is not read
    rows = [
        row(watch.start - SECOND, 120.0),
        row(watch.start, 101.0),
        row(watch.start + SECOND, 102.0),
    ]
    seen = reentry.observe(watch, rows)
    assert (seen.high, seen.low, seen.last) == (102.0, 101.0, 102.0)
    assert seen.adverse == 1.5 and not seen.adverse_reached
    up = reentry.observe(seen, [row(watch.start + 2 * SECOND, 103.0)])
    assert up.adverse_reached and up.far_side  # 2.5 >= 2, the price above the trigger
    # the fill's time: rows whose second ended after it are not the fill candle's extreme
    late = [row(watch.start + 3 * SECOND, 110.0)]
    at_fill = reentry.observe(
        up, late, until=watch.start + 3 * SECOND + timedelta(milliseconds=400)
    )
    assert at_fill.high == 103.0
    assert reentry.fill_stop(at_fill, 0.5) == 103.5  # one tick beyond the running high


# --- the bot ------------------------------------------------------------------------------------


def arm_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The detector fires a long re-entry at the first 5-minute close only."""
    fired: list[datetime] = []

    def fake(state: State, ind: IndicatorSet, i: int, direction: str, **_: object):  # type: ignore[no-untyped-def]
        c = ind.candles[i]
        if fired:
            return state, reentry.Check(None, "no re-entry (test)", ("touch",))
        fired.append(c.end)
        signal = reentry.Signal("buy", EMA9, 43_610.0, c.end, 43_630.0, 43_645.0, 43_600.0,
                                43_640.0, 66.0, 43_599.5, "re-entry at EMA 9 (test)",
                                on_30s=True)  # fmt: skip
        return state, reentry.Check(signal, signal.reason)

    monkeypatch.setattr(reentry, "assess", fake)


class Seconds:
    """The flow recorder inside the running candle: one row a second, then the bot ticks."""

    def __init__(self, world: World, start: datetime) -> None:
        self.world, self.start = world, start
        self.rows: list[FlowRow] = []

    def write(self, k: int, price: float) -> datetime:
        t = self.start + k * SECOND
        self.rows.append(row(t, price))
        store = FlowStore(self.world.root)
        store.write_recent(INSTRUMENT, [*flow_rows(self.start), *self.rows])
        store.write_latest(INSTRUMENT, t + SECOND, t + SECOND)
        return t + SECOND

    async def at(self, k: int, price: float) -> datetime:
        end = self.write(k, price)
        return await self.world.tick(end + timedelta(milliseconds=100))


def expected_threshold(world: World, entry_range: float) -> float:
    ranges = [c.high - c.low for c in world.candles[-20:]]
    return max(0.25 * entry_range, 0.25 * statistics.median(ranges), 0.5)


def statuses(world: World) -> list[str]:
    return [x["status"] for x in world.events(reentry.EVENT)]


def reentry_calls(world: World, label: str) -> list[dict[str, Any]]:
    return [c for c in world.entry_calls() if c["label"] == label]


def test_the_bot_waits_for_the_move_places_at_the_close_and_stops_at_the_fill_extreme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Armed at 12:05; the entry candle closes at 43,650 (high 43,655, low 43,620). The next
    candle's first second is not far enough: no order. The move against comes: a buy-stop at
    43,650, the entry candle's close, no tick added. The fill comes before the bot reads the
    second that made the candle's new low: its stop is moved one tick under that low, as of the
    fill; a later, lower second is not counted. The journal says armed, adverse move, filled (the
    seconds from the order) and stop; the time stop still closes the slice at the third 30 s
    close after the fill. v3.38: the 1-tick stop and the time stop are v3.37's (`V3_37`, set
    here); U1's floor and no time stop are `test_reentry_v338.py`'s."""
    arm_once(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot, client = world.bot, world.client
        assert bot is not None and bot.trade is not None and client is not None
        bot.reentry_settings = reentry.V3_37
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        assert isinstance(trade.pb_arm, reentry.Signal) and statuses(world) == ["signal"]
        assert not reentry_calls(world, label)  # never at the 5-minute close
        await world.close(43_650.0, low=43_620.0)  # the entry candle: range 43,655 - 43,620
        threshold = expected_threshold(world, 35.0)
        [armed] = [x for x in world.events(reentry.EVENT) if x["status"] == "armed"]
        assert armed["trigger"] == 43_650.0 and armed["threshold"] == pytest.approx(threshold)
        assert not reentry_calls(world, label)  # a closed candle places nothing
        running = Seconds(world, T0 + THIRTY)
        await running.at(0, 43_650.0 - threshold + 1.0)  # not far enough
        assert not reentry_calls(world, label)
        low = math.floor((43_650.0 - threshold - 1.0) * 2) / 2
        await running.at(1, low)  # the move against
        [placed] = reentry_calls(world, label)
        assert placed["type"] == "stop_limit"
        assert placed in world.fake.called("private/buy")  # a buy-stop for a long
        assert placed["trigger_price"] == 43_650.0 and placed["amount"] == SLICE
        [line] = [x for x in world.events("slice") if x.get("reentry")]
        assert (line["trigger"], line["stop"]) == (43_650.0, low - 0.5)
        assert statuses(world)[-1] == "adverse move"
        # the next second makes a new low; the order fills before the bot reads it
        running.write(2, low - 4.0)
        running.write(3, low - 10.0)  # its second ends after the fill: not the fill's extreme
        fill_at = T0 + THIRTY + 3 * SECOND + timedelta(milliseconds=500)
        world.fake.now_ms = ms(fill_at)
        await world.fill_entry(2, 43_650.5)
        await world.tick(fill_at + timedelta(milliseconds=600))
        entry = client.state.entries[label]
        assert entry.stop is not None and entry.stop.trigger_price == low - 4.5
        [filled] = [x for x in world.events(reentry.EVENT) if x["status"] == "filled"]
        assert filled["fill_price"] == 43_650.5
        assert filled["seconds"] == pytest.approx(1.4)  # placed at 12:05:32.1, filled at :33.5
        [stop] = [x for x in world.events(reentry.EVENT) if x["status"] == "stop"]
        assert stop["stop"] == low - 4.5 and stop["low"] == low - 4.0
        # the time stop: the fill candle's close is the 1st, the 3rd closes the slice
        for _ in range(2):
            await world.close(43_645.0, low=43_640.0)
        assert "time stop" not in statuses(world)
        await world.close(43_645.0, low=43_640.0)
        [timed] = [x for x in world.events(reentry.EVENT) if x["status"] == "time stop"]
        assert timed["label"] == label
        sells = [p for p in world.fake.called("private/sell") if p.get("reduce_only")]
        assert sells and sells[-1]["type"] == "market" and sells[-1]["amount"] == SLICE
        assert "lapsed" not in statuses(world)
        await client.close()

    run(scenario)


def test_no_move_no_order_an_unfilled_order_restarts_and_the_arming_lapses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No move against in the first running candle: no order, its close is the next entry
    candle. There the move comes and a buy-stop rests at 43,652, unfilled at the next close:
    cancelled, and the watch starts again from that close. No move after it: at 12:10, the next
    5-minute close, the arming lapses."""
    arm_once(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot, client = world.bot, world.client
        assert bot is not None and bot.trade is not None and client is not None
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        await world.close(43_650.0, low=43_620.0)  # entry candle 1
        running = Seconds(world, T0 + THIRTY)
        for k in range(3):
            await running.at(k, 43_649.0)  # a tick or two: never the threshold
        assert not reentry_calls(world, label)
        await world.close(43_652.0, low=43_640.0)  # entry candle 2
        assert statuses(world) == ["signal", "armed", "no pullback", "armed"]
        armed = world.events(reentry.EVENT)[-1]
        assert armed["trigger"] == 43_652.0
        assert datetime.fromisoformat(armed["entry_candle"]) == T0 + 2 * THIRTY
        running = Seconds(world, T0 + 2 * THIRTY)
        await running.at(0, 43_652.0 - armed["threshold"] - 1.0)
        [placed] = reentry_calls(world, label)
        assert placed["trigger_price"] == 43_652.0  # the entry candle's close
        await world.close(43_655.0, low=43_645.0)  # unfilled at the next close: cancelled
        [cancelled] = [x for x in world.events("cancelled") if x.get("reentry")]
        assert "not filled by the next 30 s close" in cancelled["reason"]
        assert not [o for o in world.fake.open.values() if o["label"] == label]
        assert statuses(world)[-1] == "armed"
        assert world.events(reentry.EVENT)[-1]["trigger"] == 43_655.0  # starts again there
        while world.candles[-1].end < T0 + timedelta(minutes=5):
            await world.close(43_655.0, low=43_650.0)  # no ticks: no move against
        assert statuses(world)[-1] == "lapsed"
        assert trade.pb_arm is None and trade.re_watch is None
        assert len(reentry_calls(world, label)) == 1  # one order in all
        assert "-3" not in " ".join(c["label"] for c in world.entry_calls())
        await client.close()

    run(scenario)
