"""The monitor's server (#27): the live market, `GET /api/candles`, `WS /ws/market`, the schema.

No network: the Deribit feed is a fake async generator, and the clock is passed in.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.candles import Candle, Side, Trade, aggregate
from agentic_daytrade_lab.data.deribit import StreamState
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.monitor import schema_ts
from agentic_daytrade_lab.monitor.app import MarketService, Settings, create_app
from agentic_daytrade_lab.monitor.market import SWING_SIDES, THIRTY_S, Market, seed
from agentic_daytrade_lab.monitor.schema import CandleMessage, IndicatorMessage, iso_ms

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FAST = Settings(publish_every=0.02, freshness_every=0.1)


def trade(
    at: datetime, price: float, amount: float = 1000.0, side: str = "buy", seq: int = 0
) -> Trade:
    return Trade(at, price, amount, Side(side), trade_id=str(seq), seq=seq)


def candles(n: int, end: datetime = T0, start_price: float = 100_000.0) -> list[Candle]:
    """`n` closed 30 s candles ending at `end`, zig-zagging so swings and RSI have something."""
    out = []
    for i in range(n):
        start = end - (n - i) * THIRTY_S
        price = start_price + (i % 7) * 10 - (i % 3) * 5
        out.append(Candle(start, THIRTY_S, price, price + 8, price - 8, price + 2, 500.0, 300.0, 4))
    return out


def updates(market: Market, now: datetime) -> dict[tuple[str, str], Any]:
    """The last candle and indicator per (type, tf) from one drain."""
    out: dict[tuple[str, str], Any] = {}
    for message in market.drain(now):
        assert isinstance(message, CandleMessage | IndicatorMessage)
        out[(message.type, message.data.tf)] = message.data
    return out


# --- the market --------------------------------------------------------------------------------


def test_a_trade_moves_the_forming_candle_of_every_timeframe() -> None:
    market = Market("BTC", candles(300), started=T0)
    market.add(trade(T0 + timedelta(seconds=3), 101_000.0, seq=1))
    got = updates(market, T0 + timedelta(seconds=3.2))
    for tf in ("30s", "5m", "15m", "1h"):
        candle = got[("candle", tf)]
        assert candle.close == 101_000.0 and candle.closed is False
        assert got[("indicator", tf)].start == candle.start
    assert got[("candle", "30s")].start == T0
    assert got[("candle", "1h")].start == T0  # 12:00 opens a new hour


def test_nothing_is_sent_when_nothing_traded() -> None:
    market = Market("BTC", candles(30), started=T0)
    assert market.drain(T0) == []


def test_the_forming_candles_indicators_are_the_indicator_modules() -> None:
    history = candles(600)
    market = Market("BTC", history, started=T0)
    market.add(trade(T0 + timedelta(seconds=1), 100_050.0, seq=1))
    got = updates(market, T0 + timedelta(seconds=1))[("indicator", "5m")]
    forming = Candle(T0, THIRTY_S, 100_050.0, 100_050.0, 100_050.0, 100_050.0, 1000.0, 0.0, 1)
    expected = indicator_set(aggregate([*history, forming], timedelta(minutes=5), partial=True))
    assert got.ema9 == pytest.approx(expected.ema9[-1])
    assert got.sma20 == pytest.approx(expected.sma20[-1])
    assert got.vwap == pytest.approx(expected.vwap[-1])
    assert got.vwap_p2 == pytest.approx(expected.vwap_p2[-1])
    assert got.rsi14 == pytest.approx(expected.rsi14[-1], abs=1e-6)
    assert got.delta == pytest.approx(1000.0 / 100_050.0)


def test_a_30s_candle_closes_at_the_next_bucket_or_by_the_clock() -> None:
    market = Market("BTC", candles(30), started=T0)
    market.add(trade(T0 + timedelta(seconds=5), 100_000.0, seq=1))
    market.drain(T0 + timedelta(seconds=5))
    market.add(trade(T0 + timedelta(seconds=31), 100_010.0, seq=2))  # the next bucket
    closed = [m.data for m in market.drain(T0 + timedelta(seconds=31)) if m.type == "candle"]
    assert [(c.tf, c.start, c.closed) for c in closed if c.closed] == [("30s", T0, True)]
    assert market.last_closed_end() == T0 + THIRTY_S
    # no later trade: the clock closes it a second after its end
    assert market.drain(T0 + timedelta(seconds=60.5)) == []
    closed = [m.data for m in market.drain(T0 + timedelta(seconds=61)) if m.type == "candle"]
    assert [(c.tf, c.closed) for c in closed] == [("30s", True)]


def test_the_last_30s_candle_of_a_5_minute_bucket_closes_the_5_minute_candle() -> None:
    market = Market("BTC", candles(9, end=T0 + timedelta(seconds=270)), started=T0)
    market.add(trade(T0 + timedelta(seconds=280), 100_000.0, seq=1))
    market.add(trade(T0 + timedelta(seconds=301), 100_000.0, seq=2))
    closed = [m.data for m in market.drain(T0 + timedelta(seconds=301)) if m.type == "candle"]
    assert {(c.tf, c.start) for c in closed if c.closed} == {
        ("30s", T0 + timedelta(seconds=270)),
        ("5m", T0),
    }


def test_repeated_and_late_trades_change_nothing() -> None:
    market = Market("BTC", candles(30), started=T0, last_seq=10)
    market.add(trade(T0 + timedelta(seconds=1), 1.0, seq=9))  # the stream repeating history
    market.add(trade(T0 - timedelta(seconds=1), 1.0, seq=11))  # a closed candle's bucket
    assert market.drain(T0 + timedelta(seconds=2)) == []


def test_a_swing_is_sent_again_once_known() -> None:
    # a high at 11:57:00, then five lower candles: known when the fifth closes (#153: 5/5)
    history = candles(30, end=T0 - timedelta(seconds=30))
    pivot = history[-5]
    history[-5] = Candle(
        pivot.start, THIRTY_S, pivot.open, 200_000.0, pivot.low, pivot.close, 1, 1, 1
    )
    market = Market("BTC", history, started=T0)
    market.add(trade(T0 - timedelta(seconds=10), 100_000.0, seq=1))
    market.add(trade(T0 + timedelta(seconds=1), 100_000.0, seq=2))
    sent = [m.data for m in market.drain(T0 + timedelta(seconds=1)) if m.type == "indicator"]
    swings = {(d.start, d.swing) for d in sent if d.tf == "30s" and d.swing}
    assert (pivot.start, "high") in swings


def test_a_5_minute_swing_is_marked_once_its_5th_right_candle_closes() -> None:
    """#149: the 5-minute swing is a 5/5 fractal. A high at 11:30 with 5 lower 5-minute candles
    before and after: no marker while the 5th right one (11:55) forms; when it closes at 12:00
    the 11:30 indicator is sent again with `swing: "high"`."""
    pivot = T0 - timedelta(minutes=30)
    history = [
        Candle(c.start, THIRTY_S, c.open, 200_000.0, c.low, c.close, 1, 1, 1)
        if pivot <= c.start < pivot + timedelta(minutes=5)
        else c
        for c in candles(120, end=T0 - THIRTY_S)
    ]
    market = Market("BTC", history, started=T0)
    _, before = market.history("5m", pivot, pivot + timedelta(minutes=5))
    assert [d.swing for d in before] == [None]  # 4 of its 5 right candles have closed
    market.add(trade(T0 - timedelta(seconds=10), 100_000.0, seq=1))
    market.add(trade(T0 + timedelta(seconds=1), 100_000.0, seq=2))
    sent = [m.data for m in market.drain(T0 + timedelta(seconds=1)) if m.type == "indicator"]
    assert (pivot, "high") in {(d.start, d.swing) for d in sent if d.tf == "5m"}
    _, after = market.history("5m", pivot, pivot + timedelta(minutes=5))
    assert [d.swing for d in after] == ["high"]


def test_every_chart_uses_the_5_5_swing() -> None:
    """#153: the 30 s, 5 min, 15 min and 1 h charts mark swings by the 5-minute rule (#149)."""
    assert SWING_SIDES == {"30s": 5, "5m": 5, "15m": 5, "1h": 5}


def _fifteen_minute_lows(lows: dict[int, float]) -> list[Candle]:
    """Six hours of 30 s candles; the 15-minute candle `k` (from the first) dips to `lows[k]`."""
    start = T0 - timedelta(hours=6)
    out = []
    for i in range(6 * 120):
        at = start + i * THIRTY_S
        low = lows.get(i // 30, 99_990.0) if i % 30 == 10 else 99_990.0
        out.append(Candle(at, THIRTY_S, 100_000.0, 100_010.0, low, 100_000.0, 500.0, 300.0, 4))
    return out


def test_no_15_minute_swing_below_only_the_2_candles_around_it() -> None:
    """#153 Scenario: 5/5 swings everywhere. Given 15-minute candles with a low below the 2
    before and after it but not the 5, then the 15 min chart draws no swing marker there."""
    pivot = T0 - timedelta(hours=6) + 10 * timedelta(minutes=15)
    window = (pivot, pivot + timedelta(minutes=15))
    # the low at 99,900 is below the 2 candles on each side; the 3rd later one dips to 99,800
    market = Market("BTC", _fifteen_minute_lows({10: 99_900.0, 13: 99_800.0}), started=T0)
    _, drawn = market.history("15m", *window)
    assert [d.swing for d in drawn] == [None]
    # below all 5 on each side, it is a swing
    market = Market("BTC", _fifteen_minute_lows({10: 99_900.0}), started=T0)
    _, drawn = market.history("15m", *window)
    assert [d.swing for d in drawn] == ["low"]


def test_history_returns_the_window_and_the_forming_candle_last() -> None:
    market = Market("BTC", candles(120), started=T0)
    market.add(trade(T0 + timedelta(seconds=2), 100_000.0, seq=1))
    market.drain(T0 + timedelta(seconds=2))
    got, indicators = market.history("30s", T0 - timedelta(minutes=10), T0 + timedelta(hours=1))
    assert len(got) == 21 and got[-1].start == T0 and got[-1].closed is False
    assert [i.start for i in indicators] == [c.start for c in got]
    assert all(c.closed for c in got[:-1])


def test_seed_fills_the_gap_from_the_trades_history() -> None:
    stored = candles(10, end=T0)
    trades = [
        trade(T0 - timedelta(seconds=5), 1.0, seq=1),  # already in a stored candle
        trade(T0 + timedelta(seconds=40), 100_100.0, seq=2),
        trade(T0 + timedelta(seconds=95), 100_200.0, seq=3),  # the forming bucket
    ]
    closed, forming, last_seq = seed(stored, trades, T0 + timedelta(seconds=96))
    assert [c.start for c in closed[-2:]] == [T0, T0 + THIRTY_S]
    assert closed[-2].close == closed[-3].close  # a no-trade candle at the last price
    assert closed[-1].close == 100_100.0
    assert [t.seq for t in forming] == [3]
    assert last_seq == 3


# --- the server --------------------------------------------------------------------------------


class Clock:
    def __init__(self, start: datetime | None = None) -> None:
        self.offset = timedelta(0)
        self.start = start

    def __call__(self) -> datetime:
        return (self.start or datetime.now(UTC)) + self.offset


def client_for(
    feed: Callable[[StreamState], AsyncIterator[Trade]],
    history: list[Candle],
    clock: Clock,
    tmp_path: Path | None = None,
) -> TestClient:
    market = Market("BTC", history, started=clock())
    service = MarketService(market, feed, clock=clock, settings=FAST)
    return TestClient(create_app(service, tmp_path))


async def quiet(on_state: StreamState) -> AsyncIterator[Trade]:
    on_state(True)
    while True:
        await asyncio.sleep(3600)
        yield trade(T0, 1.0)  # never reached


def receive_until(
    ws: Any, done: Callable[[dict[str, Any]], bool], limit: int = 500
) -> list[dict[str, Any]]:
    seen = []
    for _ in range(limit):
        message = ws.receive_json()
        seen.append(message)
        if done(message):
            return seen
    raise AssertionError(f"not received in {limit} messages; last: {seen[-3:]}")


def test_live_candles() -> None:
    """Scenario: live candles. Given the page is open, when a trade arrives on Deribit, then the
    forming 5-minute candle updates within 1 second without a page reload."""
    sent_at: dict[float, float] = {}

    async def feed(on_state: StreamState) -> AsyncIterator[Trade]:
        on_state(True)
        for i in range(1, 400):
            await asyncio.sleep(0.05)
            price = 100_000.0 + i
            sent_at[price] = time.monotonic()
            yield trade(datetime.now(UTC), price, seq=i)

    with client_for(feed, [], Clock()) as client, client.websocket_connect("/ws/market") as ws:
        first = ws.receive_json()
        assert first["type"] == "freshness" and first["v"] == 1 and first["asset"] == "BTC"
        delays = []
        for message in receive_until(
            ws,
            lambda m: (
                m["type"] == "candle" and m["data"]["tf"] == "5m" and m["data"]["close"] >= 100_010
            ),
        ):
            data = message["data"]
            if message["type"] == "candle" and data["tf"] == "5m":
                assert data["closed"] is False
                delays.append(time.monotonic() - sent_at[data["close"]])
        assert delays and max(delays) < 1.0


def test_the_stream_drops() -> None:
    """Scenario: the stream drops. Given the back end loses Deribit for 10 seconds, then the page
    is told the data's age and the stream's state, and the stream recovers by itself."""
    clock = Clock(T0 + timedelta(seconds=10))

    async def feed(on_state: StreamState) -> AsyncIterator[Trade]:
        on_state(True)
        yield trade(clock(), 100_000.0, seq=1)
        await asyncio.sleep(0.3)
        on_state(False)  # Deribit lost: live_messages reconnects with backoff
        clock.offset += timedelta(seconds=10)
        await asyncio.sleep(0.5)
        on_state(True)
        for i in range(2, 1000):
            yield trade(clock(), 100_000.0 + i, seq=i)
            await asyncio.sleep(0.05)

    with (
        client_for(feed, candles(40), clock) as client,
        client.websocket_connect("/ws/market") as ws,
    ):
        lost = receive_until(
            ws, lambda m: m["type"] == "freshness" and m["data"]["stream"] == "reconnecting"
        )[-1]
        assert lost["data"]["candles_30s"] >= 20.0  # the last closed candle ended at 12:00:00
        assert lost["data"]["since"] == iso_ms(T0 + timedelta(seconds=10))
        back = receive_until(
            ws, lambda m: m["type"] == "freshness" and m["data"]["stream"] == "live"
        )[-1]
        assert back["data"]["since"] == iso_ms(T0 + timedelta(seconds=20))
        after = receive_until(ws, lambda m: m["type"] == "candle" and m["data"]["close"] > 100_002)
        assert after[-1]["data"]["tf"] in {"30s", "5m", "15m", "1h"}
        assert client.get("/api/health").json() == {
            "asset": "BTC",
            "stream": "live",
            "xmarkets": None,  # #328: no cross-asset reader in this app
        }


def test_get_candles_returns_the_history_and_its_indicators() -> None:
    clock = Clock(T0)
    with client_for(quiet, candles(24 * 120, end=T0), clock) as client:
        body = client.get("/api/candles", params={"tf": "1h"}).json()
        assert body["asset"] == "BTC" and body["tf"] == "1h"
        assert len(body["candles"]) == 24 and len(body["indicators"]) == 24
        assert body["candles"][0]["start"] == iso_ms(T0 - timedelta(hours=24))
        assert body["indicators"][-1]["sma20"] is not None
        assert body["indicators"][0]["sma20"] is None  # its warm-up
        window = client.get(
            "/api/candles",
            params={"tf": "5m", "from": "2026-12-18T11:00:00Z", "to": "2026-12-18T11:30:00Z"},
        ).json()
        assert [c["start"][11:16] for c in window["candles"]] == [
            "11:00",
            "11:05",
            "11:10",
            "11:15",
            "11:20",
            "11:25",
        ]
        assert client.get("/api/candles", params={"tf": "2m"}).status_code == 422


def test_the_page_is_served_from_the_built_folder(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>monitor</title>")
    with client_for(quiet, [], Clock(T0), tmp_path) as client:
        assert "monitor" in client.get("/").text
    with client_for(quiet, [], Clock(T0), tmp_path / "missing") as client:
        assert "not built" in client.get("/").text


def test_every_message_carries_the_version_and_utc_milliseconds() -> None:
    market = Market("BTC", candles(30), started=T0)
    market.add(trade(T0 + timedelta(seconds=1, microseconds=250_000), 100_000.0, seq=1))
    message = json.loads(market.drain(T0 + timedelta(seconds=1.25))[0].model_dump_json())
    assert message["v"] == 1 and message["asset"] == "BTC" and message["type"] == "candle"
    assert message["ts"] == "2026-12-18T12:00:01.250Z"
    assert message["data"]["start"] == "2026-12-18T12:00:00.000Z"


def test_nothing_stored_changes_every_time_on_the_wire_stays_utc() -> None:
    """#114 "nothing stored changes": the page shows BRT; a time from any zone is sent in UTC."""
    brt = datetime(2026, 12, 18, 10, 5, 7, 250_000, tzinfo=ZoneInfo("America/Sao_Paulo"))
    assert iso_ms(brt) == "2026-12-18T13:05:07.250Z"
    assert iso_ms(datetime(2026, 12, 18, 0, 0, tzinfo=UTC)) == "2026-12-18T00:00:00.000Z"


def test_the_typescript_schema_is_generated_from_the_pydantic_one() -> None:
    """CI fails when frontend/src/schema.ts drifts from monitor/schema.py (ADR 0008)."""
    assert schema_ts.TARGET.read_text() == schema_ts.render()


def test_each_chart_loads_the_owners_window() -> None:
    """The owner, 2026-12-19: 30 s loads 2 days, 5 min 3 days, 15 min and 1 h 7 days; the
    monitor keeps enough 30 s history for the longest of them."""
    from agentic_daytrade_lab.monitor.app import DEFAULT_WINDOW
    from agentic_daytrade_lab.monitor.market import KEEP

    expected = {
        "30s": timedelta(days=2),
        "5m": timedelta(days=3),
        "15m": timedelta(days=7),
        "1h": timedelta(days=7),
    }
    assert dict(DEFAULT_WINDOW) == expected
    assert max(DEFAULT_WINDOW.values()) <= KEEP
