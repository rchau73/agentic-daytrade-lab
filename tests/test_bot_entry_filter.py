"""The entry filter in shadow (`trading/entry_filter.py`): one `entry filter` line at each 5-minute
close, the owner's 24/12 features and each variant's keep and reason. Recorded only: the same
orders with it and without it, and no extra store read."""

import math
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.trading import entry_filter as ef
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    DAY,
    NOON,
    THIRTY_S,
    World,
    candle,
    flow_rows,
    no_real_trading_key,
    open_trade,
    run,
)

VARIANT_NAMES = ["trend50_net100k", "trend50_net150k", "trend80_net100k", "trend80_net150k"]
FEATURES = ("trend_bp", "pullback_ema9", "pullback_sma20", "rsi30", "net_usd")


def rally(until: datetime) -> list[Candle]:
    """30 s candles from 00:00: flat near 43,000 to 10:00, up to 43,750 at 11:50, then a
    pullback to 43,600 at `until`: the close is well above the session VWAP and below the EMA 9."""
    start = until.replace(hour=0, minute=0, second=0, microsecond=0)
    rise_from, rise_to = until - timedelta(hours=2), until - timedelta(minutes=10)
    out: list[Candle] = []
    price, t = 43_000.0, start
    while t < until:
        end = t + THIRTY_S
        if t < rise_from:
            close = 43_000.0 + 20 * math.sin((t - start) / timedelta(minutes=25) * 2 * math.pi)
        elif t < rise_to:
            close = 43_000.0 + 750 * (end - rise_from) / (rise_to - rise_from)
        else:
            close = 43_750.0 - 150 * (end - rise_to) / (until - rise_to)
        out.append(candle(t, price, round(close * 2) / 2))
        price = out[-1].close
        t = end
    return out


def kept_world(root: Path) -> World:
    world = World.at_noon(root)
    world.candles = rally(NOON)
    world.write(NOON)
    FlowStore(root).write_recent(INSTRUMENT, flow_rows(NOON, buy=10_000.0, sell=1_000.0))
    return world


# --- the line ----------------------------------------------------------------------------------


def test_a_skipped_decision_is_journaled_with_its_features_and_reasons(tmp_path: Path) -> None:
    """The noon look-to-buy comes after a 400-point fall: the trend is against it, every variant
    skips it for the trend; the bot still opened it (shadow: nothing changes)."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        [line] = world.events(ef.EVENT)
        assert line["decision_time"] == NOON.isoformat()
        assert line["decision"] is True
        assert (line["rule"], line["side"]) == ("close inside", "buy")
        assert line["opened"] is True and bot.trade is not None
        assert line["blocked"] is None and line["refused"] is None
        assert line["defined"] is True
        assert set(FEATURES) <= line.keys()
        assert line["trend_bp"] < -50  # far below the VWAP: against a buy
        assert 0 <= line["rsi30"] <= 100
        assert line["net_usd"] > 0  # buyers in the test's flow, but small
        assert line["keep"] == dict.fromkeys(VARIANT_NAMES, False)
        assert line["reason"] == dict.fromkeys(VARIANT_NAMES, ef.TREND_FAILS)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_kept_decision_and_the_closes_after_it(tmp_path: Path) -> None:
    """A buy after a rally, pulled back below the EMA 9, with 190 K USD of net buying: every
    variant keeps it. At 12:05 the next buy is blocked by the open trade; at 12:10 (no decision)
    the line says whether the owner's setup is armed."""

    async def scenario() -> None:
        world = kept_world(tmp_path)
        await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON + timedelta(milliseconds=200))
        [line] = world.events(ef.EVENT)
        assert (line["decision"], line["rule"], line["side"]) == (True, "close inside", "buy")
        assert line["opened"] is True
        assert line["trend_bp"] >= 80
        assert line["pullback_ema9"] is True
        assert line["net_usd"] >= 150_000
        assert line["keep"] == dict.fromkeys(VARIANT_NAMES, True)
        assert line["reason"] == dict.fromkeys(VARIANT_NAMES, None)
        # 12:05: the 5-minute candle still reached the put range: a buy, the trade already open
        for _ in range(10):
            await world.close(43_650.0)
        second = world.events(ef.EVENT)[1]
        assert second["decision"] is True and second["opened"] is False
        assert second["blocked"] == "a trade is open on the same side: its build goes on"
        # 12:10: every candle above the put range, below the calls: no decision
        for _ in range(10):
            await world.close(44_200.0, low=44_190.0)
        third = world.events(ef.EVENT)[2]
        assert third["decision_time"] == (NOON + timedelta(minutes=10)).isoformat()
        assert third["decision"] is False
        assert third["side"] == "buy" and third["defined"] is True
        assert third["pullback_ema9"] is False  # 44,200 is above the EMA 9: no pullback
        assert third["armed"] is False
        assert "keep" not in third
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_c_rule_refusal_is_named(tmp_path: Path) -> None:
    """C3: after the day's drawdown the 12:05 buy still opens a trade, its first slice refused by
    the constitution: the line names the refusal."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        await open_trade(world)
        world.fake.balance_usd = 1_000.0 - 6.0  # past -0.5 % of B: the close-all (C3)
        world.fake.market_price = 43_400.0
        await world.tick(world.candles[-1].end + timedelta(seconds=11))
        for price in (43_480.0, 43_450.0, 43_420.0, 43_400.0, 43_380.0, 43_360.0, 43_340.0):
            await world.close(price, low=price - 10)
        second = world.events(ef.EVENT)[1]
        assert second["decision"] is True and second["opened"] is True
        assert second["refused"] is not None and second["refused"].startswith("C3: ")
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_decision_in_the_vwap_reset_hour_is_undefined(tmp_path: Path) -> None:
    """The 00:25-00:30 UTC candle starts in the VWAP-reset hour: no trend, nothing kept."""
    end = datetime(2026, 12, 19, 0, 30, tzinfo=UTC)

    async def scenario() -> None:
        world = World.at_noon(tmp_path, end=end)
        await world.start(end - timedelta(seconds=10))
        await world.tick(end + timedelta(milliseconds=200))
        [line] = world.events(ef.EVENT, day=end.date())
        assert line["decision"] is True
        assert line["defined"] is False
        assert line["trend_bp"] is None
        assert line["keep"] == dict.fromkeys(VARIANT_NAMES, False)
        assert line["reason"] == dict.fromkeys(VARIANT_NAMES, ef.RESET_HOUR)
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


# --- recorded only ------------------------------------------------------------------------------

SENT = ("private/buy", "private/sell", "private/edit", "private/cancel")


async def _scenario(world: World, shadow: bool) -> None:
    bot = await world.start(NOON - timedelta(seconds=10))
    bot.entry_filter_shadow = shadow
    await world.tick(NOON + timedelta(milliseconds=200))
    await world.close(43_550.0, low=43_540.0)
    await world.fill_entry(1, 43_551.0)
    for price in (43_500.0, 43_490.0, 43_520.0, 43_560.0, 43_600.0, 43_640.0, 43_650.0, 43_660.0):
        await world.close(price)  # through the 12:05 close: a second decision
    for price in (43_720.0, 43_800.0, 43_900.0):
        await world.close(price)
    await world.client.close()  # type: ignore[union-attr]


def _orders(world: World) -> list[tuple[str, list[dict[str, Any]]]]:
    return [(m, world.fake.called(m)) for m in SENT]


def _journal(world: World) -> list[dict[str, Any]]:
    return [x for x in world.lines(DAY) if x.get("event") != ef.EVENT]


@pytest.mark.parametrize("make", [World.at_noon, kept_world], ids=["skipped", "kept"])
def test_the_same_orders_and_journal_with_and_without_it(
    tmp_path: Path, make: Callable[[Path], World]
) -> None:
    worlds = {}
    for shadow in (True, False):
        world = make(tmp_path / str(shadow))
        run(lambda world=world, shadow=shadow: _scenario(world, shadow))  # type: ignore[misc]
        worlds[shadow] = world
    on, off = worlds[True], worlds[False]
    assert len(on.events(ef.EVENT)) == 2 and not off.events(ef.EVENT)
    assert _orders(on) == _orders(off)
    assert any(calls for _, calls in _orders(on))
    assert _journal(on) == _journal(off)


def test_no_extra_store_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The line reads what the 5-minute close already read: the same store reads, call for
    call, with it and without it."""
    counts: Counter[str] = Counter()
    for name in ("closed", "last_closed", "walls_at", "flow_rows", "flow_end"):
        original = getattr(Stores, name)

        def counted(self: Stores, *args: Any, _f: Any = original, _n: str = name) -> Any:
            counts[_n] += 1
            return _f(self, *args)

        monkeypatch.setattr(Stores, name, counted)
    seen = {}
    for shadow in (True, False):
        counts.clear()
        world = kept_world(tmp_path / str(shadow))
        run(lambda world=world, shadow=shadow: _scenario(world, shadow))  # type: ignore[misc]
        seen[shadow] = dict(counts)
    assert seen[True] == seen[False]
    assert seen[True]["closed"] > 0 and seen[True]["flow_rows"] > 0


# --- the pure features --------------------------------------------------------------------------

START = datetime(2026, 12, 24, 14, 30, tzinfo=UTC)


def _f(**over: Any) -> ef.Features:
    values: dict[str, Any] = {"start": START, "close": 100_000.0, "vwap": 99_000.0,
                              "ema9": 100_200.0, "sma20": 100_100.0, "rsi30": 35.0,
                              "net_usd": 160_000.0}  # fmt: skip
    values.update(over)
    direction = values.pop("direction", "buy")
    return ef.features(direction, **values)


def test_the_features_and_the_first_failing_condition() -> None:
    f = _f()
    assert f.trend_bp == pytest.approx(101.0101, abs=1e-3)
    assert f.pullback_ema9 and f.pullback_sma20 and f.armed()
    assert ef.verdicts(f)["keep"] == dict.fromkeys(VARIANT_NAMES, True)
    weak = ef.verdicts(_f(net_usd=120_000.0))["reason"]
    assert weak == {"trend50_net100k": None, "trend50_net150k": ef.FLOW_FAILS,
                    "trend80_net100k": None, "trend80_net150k": ef.FLOW_FAILS}  # fmt: skip
    assert ef.check(_f(vwap=99_400.0), ef.VARIANTS[2]) == ef.TREND_FAILS  # +60 bp < 80
    assert ef.check(_f(ema9=99_900.0), ef.VARIANTS[0]) == ef.NO_PULLBACK
    assert ef.check(_f(net_usd=None), ef.VARIANTS[0]) == ef.FLOW_FAILS
    sell = _f(direction="sell")  # the same close is against a sell
    assert sell.trend_bp < 0 and not sell.pullback_ema9
    assert ef.check(sell, ef.VARIANTS[0]) == ef.TREND_FAILS


def test_the_vwap_reset_hour_has_no_trend() -> None:
    for minute in (0, 30, 55):
        start = datetime(2026, 12, 24, 0, minute, tzinfo=UTC)
        f = _f(start=start)
        assert not f.defined and not f.armed()
        assert f.fields()["trend_bp"] is None
        assert ef.check(f, ef.VARIANTS[0]) == ef.RESET_HOUR
        assert ef.trend_side(100_000.0, 99_000.0, start) is None
    assert _f(start=datetime(2026, 12, 24, 1, 0, tzinfo=UTC)).defined
