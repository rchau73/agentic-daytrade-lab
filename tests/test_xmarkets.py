"""The cross-asset recorder (#328): Binance's TradFi perpetuals as 1 min and 30 s bars.

No network: the WebSocket is a fake async generator of parsed updates, the REST backfill a fake
function or `httpx.MockTransport`; the store is `tmp_path`; the clock is fixed.
"""

import asyncio
import json
import math
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.xmarkets import (
    BY_SYMBOL,
    DXY_SCALE,
    GRACE,
    ONE_MINUTE,
    THIRTY_S,
    BinancePublic,
    Connected,
    Instrument,
    KlineUpdate,
    MarkUpdate,
    StreamItem,
    SymbolBars,
    XBar,
    XmarketsRecorder,
    XmarketStore,
    clean_xmarkets,
    cme_open,
    dxy_log,
    fx_open,
    merge_bar,
    parse_index_klines,
    parse_klines,
    parse_message,
    rest_bars,
    stream_url,
    synthetic_dxy,
    us_cash_open,
)
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.xmarkets import XmarketsReader
from agentic_daytrade_lab.research import xmarkets as study
from tests.test_monitor import FAST, Clock, quiet

QQQ = BY_SYMBOL["QQQUSDT"]
EUR, JPY, GBP = BY_SYMBOL["EURUSDUSDC"], BY_SYMBOL["USDJPYUSDC"], BY_SYMBOL["GBPUSDUSDC"]
# Friday 2026-12-18, 15:00 UTC = 10:00 New York (EST): the US cash session is open.
SESSION = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)  # type: ignore[misc]  # (year, month, day, ...) ints


def ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def mark(t: datetime, index: float, symbol: str = "QQQUSDT") -> MarkUpdate:
    return MarkUpdate(symbol, t, mark=index + 0.1, index=index, funding_rate=0.0001)


def kline(
    t: datetime,
    start: datetime,
    o: float,
    h: float,
    low: float,
    c: float,
    trades: int,
    volume: float = 0.0,
    closed: bool = False,
    symbol: str = "QQQUSDT",
) -> KlineUpdate:
    return KlineUpdate(
        symbol, t, start, o, h, low, c, volume, volume * c, trades, closed
    )  # fmt: skip


def minute_of_marks(start: datetime, first: float, symbol: str = "QQQUSDT") -> list[MarkUpdate]:
    """One index update a second, rising by 0.01: 60 updates."""
    return [
        mark(start + timedelta(seconds=k, milliseconds=5), first + k / 100, symbol)
        for k in range(60)
    ]


def bar(
    start: datetime,
    index_close: float | None = 100.0,
    updates: int = 60,
    trades: int | None = 5,
    source: str = "live",
    instrument: Instrument = QQQ,
    interval: timedelta = ONE_MINUTE,
) -> XBar:
    from agentic_daytrade_lab.data.xmarkets import NO_INDEX, NO_LAST, _Index, _Last, make_bar

    index = (
        _Index(index_close, index_close, index_close, index_close, updates)
        if index_close is not None
        else NO_INDEX
    )
    last = _Last(100.0, 100.0, 100.0, 100.0, 1.0, 100.0, trades) if trades is not None else NO_LAST
    return make_bar(instrument, start, interval, index, last, source)  # type: ignore[arg-type]


# --- the synthetic DXY --------------------------------------------------------------------------


def test_the_synthetic_dxy_is_ices_formula_on_three_legs_renormalised() -> None:
    eur, jpy, gbp = 1.17, 156.0, 1.34
    expected = (-0.576 * math.log(eur) + 0.136 * math.log(jpy) - 0.119 * math.log(gbp)) / 0.831
    assert dxy_log(eur, jpy, gbp) == pytest.approx(expected)
    assert pytest.approx(1 / 0.831) == DXY_SCALE
    assert dxy_log(1.0, 1.0, 1.0) == 0.0
    # EURUSD up 1 %: the dollar down by 0.576 / 0.831 of that, in log terms.
    move = dxy_log(eur * 1.01, jpy, gbp) - dxy_log(eur, jpy, gbp)
    assert move == pytest.approx(-0.576 / 0.831 * math.log(1.01))
    # USDJPY up: the dollar up.
    assert dxy_log(eur, jpy * 1.01, gbp) > dxy_log(eur, jpy, gbp)


def test_a_dxy_bar_needs_all_three_legs() -> None:
    t0, t1 = SESSION, SESSION + ONE_MINUTE
    eur = [bar(t0, 1.17, instrument=EUR), bar(t1, 1.18, instrument=EUR)]
    jpy = [bar(t0, 156.0, instrument=JPY), bar(t1, 156.0, instrument=JPY)]
    gbp = [bar(t0, 1.34, instrument=GBP)]  # the second minute is missing
    out = synthetic_dxy(eur, jpy, gbp)
    assert [b.start for b in out] == [t0]
    assert out[0].close == pytest.approx(dxy_log(1.17, 156.0, 1.34))
    assert out[0].in_session  # FX hours on a Friday morning
    no_index = [bar(t0, None, instrument=GBP)]
    assert synthetic_dxy(eur, jpy, no_index) == []


# --- session flags, across the US daylight-time changes ----------------------------------------


@pytest.mark.parametrize(
    ("t", "is_open"),
    [
        (utc(2026, 3, 6, 14, 30), True),  # Friday, EST: 09:30 New York
        (utc(2026, 3, 6, 14, 29), False),
        (utc(2026, 3, 6, 20, 59), True),  # 15:59 EST
        (utc(2026, 3, 6, 21, 0), False),
        (utc(2026, 3, 9, 13, 30), True),  # Monday after the change, EDT: 09:30 at 13:30 UTC
        (utc(2026, 3, 9, 13, 29), False),
        (utc(2026, 3, 9, 20, 0), False),  # 16:00 EDT
        (utc(2026, 10, 30, 13, 30), True),  # Friday, still EDT
        (utc(2026, 11, 2, 13, 30), False),  # Monday after the change back, EST: 08:30
        (utc(2026, 11, 2, 14, 30), True),
        (utc(2026, 12, 25, 15, 0), False),  # Christmas: an NYSE holiday
        (utc(2026, 12, 26, 15, 0), False),  # Saturday
    ],
)
def test_the_us_cash_session_follows_new_york_time(t: datetime, is_open: bool) -> None:
    assert us_cash_open(t) is is_open


def test_fx_and_cme_hours() -> None:
    # FX: Sunday 17:00 to Friday 17:00 New York, in EST and in EDT.
    assert not fx_open(utc(2026, 12, 27, 21, 59))  # Sunday 16:59 EST
    assert fx_open(utc(2026, 12, 27, 22, 0))  # Sunday 17:00 EST
    assert fx_open(utc(2026, 7, 12, 21, 0))  # Sunday 17:00 EDT
    assert not fx_open(utc(2026, 7, 12, 20, 59))
    assert fx_open(utc(2026, 12, 18, 21, 59))  # Friday 16:59 EST
    assert not fx_open(utc(2026, 12, 18, 22, 0))
    assert not fx_open(utc(2026, 12, 19, 15, 0))  # Saturday
    # CME: Sunday 18:00 to Friday 17:00 New York, less the daily 17:00-18:00 break.
    assert not cme_open(utc(2026, 12, 27, 22, 30))  # Sunday 17:30 EST
    assert cme_open(utc(2026, 12, 27, 23, 0))  # Sunday 18:00 EST
    assert not cme_open(utc(2026, 12, 21, 22, 30))  # Monday's break
    assert cme_open(utc(2026, 12, 21, 23, 0))
    assert not cme_open(utc(2026, 12, 18, 22, 0))  # Friday 17:00 EST


def test_each_bar_is_flagged_by_its_own_market() -> None:
    night = utc(2026, 12, 18, 3, 0)  # Friday 22:00 New York Thursday: FX open, NYSE closed
    assert not bar(night).in_session and bar(night).fx_hours and not bar(night).us_cash
    assert bar(night, instrument=EUR).in_session
    assert bar(SESSION).in_session and bar(SESSION).us_cash


# --- the stream's messages ---------------------------------------------------------------------


def test_parse_the_combined_stream() -> None:
    t = SESSION + timedelta(seconds=3)
    mark_body = {
        "stream": "qqqusdt@markPrice@1s",
        "data": {
            "e": "markPriceUpdate", "E": ms(t), "s": "QQQUSDT", "p": "680.15000000",
            "i": "680.06663757", "P": "680.1", "r": "0.00010000", "T": ms(t) + 3600_000,
        },
    }  # fmt: skip
    parsed = parse_message(mark_body)
    assert parsed == MarkUpdate("QQQUSDT", t, 680.15, 680.06663757, 0.0001)
    kline_body = {
        "stream": "qqqusdt@kline_1m",
        "data": {
            "e": "kline", "E": ms(t), "s": "QQQUSDT",
            "k": {
                "t": ms(SESSION), "T": ms(SESSION) + 59_999, "s": "QQQUSDT", "i": "1m",
                "o": "680.23", "c": "680.15", "h": "680.24", "l": "680.15", "v": "231.19",
                "n": 55, "x": False, "q": "157257.066",
            },
        },
    }  # fmt: skip
    k = parse_message(kline_body)
    assert isinstance(k, KlineUpdate)
    assert (k.start, k.open, k.high, k.low, k.close, k.trades) == (
        SESSION, 680.23, 680.24, 680.15, 680.15, 55
    )  # fmt: skip
    assert parse_message({"result": None, "id": 1}) is None
    no_index = {**mark_body, "data": {**mark_body["data"], "i": "0"}}
    assert parse_message(no_index) == MarkUpdate("QQQUSDT", t, 680.15, None, 0.0001)


def test_one_websocket_for_every_symbol() -> None:
    url = stream_url(["QQQUSDT", "EURUSDUSDC"])
    assert url == (
        "wss://fstream.binance.com/market/stream?streams=qqqusdt@markPrice@1s/qqqusdt@kline_1m/"
        "eurusdusdc@markPrice@1s/eurusdusdc@kline_1m"
    )


# --- the bar builder ---------------------------------------------------------------------------


def test_a_minute_of_index_and_trades_becomes_one_bar_and_two_halves() -> None:
    bars = SymbolBars(QQQ)
    for update in minute_of_marks(SESSION, 680.0):
        bars.add_mark(update)
    s = SESSION
    bars.add_kline(kline(s + timedelta(seconds=5), s, 680.2, 680.3, 680.1, 680.25, 3, 1.0))
    bars.add_kline(kline(s + timedelta(seconds=20), s, 680.2, 680.5, 680.1, 680.4, 5, 2.0))
    bars.add_kline(kline(s + timedelta(seconds=40), s, 680.2, 680.5, 679.9, 680.0, 8, 3.5))
    bars.add_kline(kline(s + timedelta(seconds=60.2), s, 680.2, 680.6, 679.9, 680.6, 9, 4.0, True))
    (first,) = bars.close(s + ONE_MINUTE + GRACE - timedelta(seconds=1))  # within the grace
    assert (first.start, first.interval_s) == (s, 30)
    out = bars.close(s + ONE_MINUTE + GRACE)
    assert [(b.start, b.interval_s) for b in out] == [(s, 60), (s + THIRTY_S, 30)]
    minute, second = out
    assert (minute.index_open, minute.index_close, minute.index_updates) == (680.0, 680.59, 60)
    assert (minute.index_high, minute.index_low) == (680.59, 680.0)
    assert (minute.last_open, minute.last_high, minute.last_low, minute.last_close) == (
        680.2, 680.6, 679.9, 680.6
    )  # fmt: skip
    assert (minute.volume, minute.trades, minute.mark_close) == (4.0, 9, 680.69)
    assert minute.in_session and minute.source == "live"
    # 30 s: the first half from the kline's own open, the second from the updates inside it.
    assert (first.index_updates, first.index_close) == (30, 680.29)
    assert (first.last_open, first.last_high, first.last_low, first.last_close) == (
        680.2, 680.5, 680.1, 680.4
    )  # fmt: skip
    assert (first.trades, first.volume) == (5, 2.0)
    assert (second.last_open, second.last_high, second.last_low, second.last_close) == (
        679.9, 680.6, 679.9, 680.6
    )  # fmt: skip
    assert (second.trades, second.volume) == (4, 2.0)


def test_a_minute_without_a_trade_has_no_traded_price() -> None:
    """Binance's kline repeats the previous close when nothing traded: never stored as a price."""
    bars = SymbolBars(QQQ)
    for update in minute_of_marks(SESSION, 680.0):
        bars.add_mark(update)
    final = kline(SESSION + timedelta(seconds=60.1), SESSION, 680.2, 680.2, 680.2, 680.2, 0)
    bars.add_kline(final)
    minute = next(b for b in bars.close(SESSION + timedelta(minutes=2)) if b.interval_s == 60)
    assert (minute.last_open, minute.last_close, minute.volume, minute.trades) == (
        None, None, 0.0, 0
    )  # fmt: skip
    assert minute.index_close == 680.59


def test_a_bar_with_no_update_is_missing_not_copied() -> None:
    bars = SymbolBars(QQQ)
    for update in minute_of_marks(SESSION, 680.0):
        bars.add_mark(update)
    # Nothing for the next two minutes, then one update.
    bars.add_mark(mark(SESSION + timedelta(minutes=3, seconds=1), 681.0))
    out = bars.close(SESSION + timedelta(minutes=5))
    minutes = [b.start for b in out if b.interval_s == 60]
    assert minutes == [SESSION, SESSION + timedelta(minutes=3)]


def test_after_a_reconnect_the_joined_bucket_has_no_index() -> None:
    """The minute we joined mid-way is partial: its index is left for the backfill."""
    bars = SymbolBars(QQQ)
    joined = SESSION + timedelta(seconds=40)
    bars.reset(joined)
    for update in minute_of_marks(SESSION, 680.0)[41:]:
        bars.add_mark(update)
    bars.add_kline(kline(joined + timedelta(seconds=1), SESSION, 680.0, 681.0, 679.0, 680.5, 30))
    for update in minute_of_marks(SESSION + ONE_MINUTE, 681.0):
        bars.add_mark(update)
    out = bars.close(SESSION + timedelta(minutes=2) + GRACE + timedelta(seconds=1))
    joined_minute = next(b for b in out if b.interval_s == 60 and b.start == SESSION)
    assert joined_minute.index_close is None and joined_minute.index_updates == 0
    assert joined_minute.last_close == 680.5  # the kline is cumulative: complete
    halves = [b for b in out if b.interval_s == 30 and b.start < SESSION + ONE_MINUTE]
    assert all(b.last_close is None and b.index_close is None for b in halves)
    full = next(b for b in out if b.interval_s == 60 and b.start == SESSION + ONE_MINUTE)
    assert full.index_updates == 60


def test_a_late_update_for_a_closed_bar_is_dropped() -> None:
    bars = SymbolBars(QQQ)
    bars.add_mark(mark(SESSION + timedelta(seconds=1), 680.0))
    assert len(bars.close(SESSION + ONE_MINUTE + GRACE)) == 2
    bars.add_mark(mark(SESSION + timedelta(seconds=59), 690.0))
    assert bars.late == 2 and bars.close(SESSION + timedelta(minutes=5)) == []


# --- merging live and REST ---------------------------------------------------------------------


def test_merging_keeps_the_more_complete_side() -> None:
    partial = bar(SESSION, 680.0, updates=12, trades=None)
    full = bar(SESSION, 681.0, updates=60, trades=4, source="rest")
    merged = merge_bar(partial, full)
    assert (merged.index_close, merged.index_updates, merged.trades) == (681.0, 60, 4)
    assert merged.source == "rest"
    live = bar(SESSION, 680.0, updates=60, trades=9)
    mixed = merge_bar(live, bar(SESSION, 681.0, updates=60, trades=None, source="rest"))
    assert mixed == live  # a tie keeps what is stored
    both = merge_bar(bar(SESSION, None, updates=0, trades=9), full)
    assert (both.index_close, both.trades, both.source) == (681.0, 9, "live+rest")


# --- REST ---------------------------------------------------------------------------------------

# Rows as Binance answered the smoke test (2026-12-27), shifted onto SESSION.
T = ms(SESSION)


def row(minute: int, ohlc: str, volume: str, quote: str, count: int) -> list[Any]:
    """A kline row as Binance sends it: [open time, o, h, l, c, volume, close time, quote volume,
    trades (index klines: updates), taker buy base, taker buy quote, ignore]."""
    o, h, low, c = ohlc.split()
    start = T + minute * 60_000
    return [start, o, h, low, c, volume, start + 59_999, quote, count, "0", "0", "0"]


KLINES = [
    row(0, "680.23 680.24 680.15 680.15", "231.19", "157257.066", 55),
    row(1, "680.15 680.15 680.15 680.15", "0", "0", 0),  # no trade: the previous close repeated
    row(2, "680.12 680.12 680.08 680.08", "31.52", "21436.5565", 60),
]
INDEX = [
    row(0, "680.06078311 680.06663757 680.06078311 680.06663757", "0", "0", 60),
    row(1, "680.06671589 680.06995505 680.06671589 680.06995505", "0", "0", 60),
    row(2, "680.07001007 680.07105861 680.07001007 680.07105861", "0", "0", 36),
]


def test_rest_klines_parse_and_a_forming_minute_is_left_out() -> None:
    end = SESSION + timedelta(minutes=2)  # the third minute is still forming
    last = parse_klines(KLINES, end)
    index = parse_index_klines(INDEX, end)
    assert sorted(last) == sorted(index) == [SESSION, SESSION + ONE_MINUTE]
    out = rest_bars(QQQ, last, index)
    assert (out[0].last_close, out[0].trades, out[0].index_close, out[0].index_updates) == (
        680.15, 55, 680.06663757, 60
    )  # fmt: skip
    assert (out[1].last_close, out[1].volume, out[1].trades) == (None, 0.0, 0)  # no trade
    assert all(b.source == "rest" and b.in_session for b in out)


def test_the_rest_client_asks_public_endpoints_with_a_generic_user_agent() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        rows = KLINES if request.url.path == "/fapi/v1/klines" else INDEX
        start = int(request.url.params["startTime"])
        return httpx.Response(200, json=[r for r in rows if int(str(r[0])) >= start][:2])

    client = httpx.Client(
        transport=httpx.MockTransport(answer), headers={"User-Agent": "research-client/1.0"}
    )
    api = BinancePublic("https://fapi.example", client, min_interval=0.0)
    out = api.bars(QQQ, SESSION, SESSION + timedelta(minutes=3))
    assert [b.start for b in out] == [SESSION + k * ONE_MINUTE for k in range(3)]
    assert out[2].index_updates == 36  # REST had it whole by then (the end was the third close)
    paths = [(r.url.path, dict(r.url.params)) for r in seen]
    assert paths[0] == (
        "/fapi/v1/klines",
        {"symbol": "QQQUSDT", "interval": "1m", "startTime": str(T),
         "endTime": str(T + 179_999), "limit": "3"},
    )  # fmt: skip
    assert paths[2][0] == "/fapi/v1/indexPriceKlines" and paths[2][1]["pair"] == "QQQUSDT"
    assert len(seen) == 4  # two pages each: two rows, then the third
    for request in seen:
        assert request.headers["User-Agent"] == "research-client/1.0"
        assert "X-MBX-APIKEY" not in request.headers and "signature" not in request.url.params


def test_the_rest_client_waits_out_a_rate_limit() -> None:
    answers = [httpx.Response(429, headers={"Retry-After": "3"}), httpx.Response(200, json=[])]
    pauses: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: answers.pop(0)))
    api = BinancePublic("https://fapi.example", client, min_interval=0.0, sleep=pauses.append)
    assert api._paged("/fapi/v1/klines", "symbol", "QQQUSDT", SESSION, SESSION + ONE_MINUTE) == []
    assert pauses == [3.0]


# --- the store, retention and health -----------------------------------------------------------


def test_the_store_writes_one_file_per_symbol_interval_and_day(tmp_path: Path) -> None:
    store = XmarketStore(tmp_path)
    store.write_day("QQQUSDT", ONE_MINUTE, SESSION.date(), [bar(SESSION)])
    store.write_day("QQQUSDT", THIRTY_S, SESSION.date(), [bar(SESSION, interval=THIRTY_S)])
    assert (tmp_path / "xmarkets/QQQUSDT/date=2026-12-18.parquet").exists()
    assert (tmp_path / "xmarkets/QQQUSDT/30s/date=2026-12-18.parquet").exists()
    assert store.read("QQQUSDT", ONE_MINUTE, SESSION, SESSION + ONE_MINUTE) == [bar(SESSION)]
    assert store.symbols() == ["QQQUSDT"]
    with pytest.raises(ValueError, match="not a symbol"):
        store.path("../etc", ONE_MINUTE, SESSION.date())


def test_retention_deletes_30s_past_90_days_and_1m_past_two_years(tmp_path: Path) -> None:
    store = XmarketStore(tmp_path)
    today = date(2026, 12, 27)
    for back in (90, 91, 730, 731):
        day = today - timedelta(days=back)
        start = datetime.combine(day, datetime.min.time(), UTC)
        store.write_day("QQQUSDT", ONE_MINUTE, day, [bar(start)])
        store.write_day("QQQUSDT", THIRTY_S, day, [bar(start, interval=THIRTY_S)])
    assert clean_xmarkets(store, today, dry_run=True) == [
        ("QQQUSDT", "30s", today - timedelta(days=731)),
        ("QQQUSDT", "30s", today - timedelta(days=730)),
        ("QQQUSDT", "30s", today - timedelta(days=91)),
        ("QQQUSDT", "1m", today - timedelta(days=731)),
    ]
    clean_xmarkets(store, today)
    assert store.days("QQQUSDT", THIRTY_S) == [today - timedelta(days=90)]
    assert len(store.days("QQQUSDT", ONE_MINUTE)) == 3


def test_the_health_check_reads_what_the_recorder_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = XmarketStore(tmp_path)
    assert health.check("xmarkets", tmp_path, "QQQUSDT", SESSION) == 1  # never recorded
    end = SESSION + ONE_MINUTE
    ends = {"QQQUSDT": end, "SPYUSDT": end - timedelta(minutes=5)}
    store.write_latest(ends, end, live=ends)
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + timedelta(seconds=120)) == 0
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + timedelta(seconds=121)) == 1
    assert health.check("xmarkets", tmp_path, "all", end + timedelta(seconds=10)) == 1  # SPY
    assert "SPYUSDT live 1m bars" in capsys.readouterr().out


def test_the_health_check_ignores_bars_that_did_not_come_from_the_live_stream(
    tmp_path: Path,
) -> None:
    """#328 follow-up: each reconnect backfills from REST, so fresh bar files alone do not
    mean the live stream works; the check reads the newest live bar."""
    store = XmarketStore(tmp_path)
    end = SESSION + ONE_MINUTE
    store.write_latest({"QQQUSDT": end}, end, live={"QQQUSDT": end - timedelta(minutes=20)})
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + timedelta(seconds=5)) == 1
    store.write_latest({"QQQUSDT": end}, end)  # a backfill before any live bar
    assert health.check("xmarkets", tmp_path, "QQQUSDT", end + timedelta(seconds=5)) == 1


# --- the recorder: a fake WebSocket and a fake REST --------------------------------------------


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


async def no_sleep(seconds: float) -> None:
    await asyncio.sleep(0)


Script = list[StreamItem | datetime]
"""What the fake WebSocket does: yield an update, or (a datetime) move the clock there and let
the recorder close and write its bars."""


def fake_stream(
    script: Script, clock: FakeClock, recorder: Callable[[], XmarketsRecorder]
) -> Callable[[], AsyncGenerator[StreamItem]]:
    async def stream() -> AsyncGenerator[StreamItem]:
        for step in script:
            if isinstance(step, datetime):
                clock.now = step
                await recorder().tick()
                continue
            yield step

    return stream


def run_recorder(
    tmp_path: Path,
    script: Script,
    backfill: Callable[[Instrument, datetime, datetime], list[XBar]] | None,
) -> XmarketsRecorder:
    clock = FakeClock(SESSION)
    holder: list[XmarketsRecorder] = []
    recorder = XmarketsRecorder(
        XmarketStore(tmp_path),
        fake_stream(script, clock, lambda: holder[0]),
        backfill,
        instruments=[QQQ],
        clock=clock,
        sleep=no_sleep,
    )
    holder.append(recorder)
    asyncio.run(recorder.run())
    return recorder


def test_a_qqq_minute_is_stored_within_5_s_of_its_close_flagged_in_session(
    tmp_path: Path,
) -> None:
    """Scenario: record QQQ during the US session (the `GRACE` timing: the next test)."""
    script: Script = [Connected(SESSION - timedelta(seconds=1)), *minute_of_marks(SESSION, 680.0)]
    script += [
        kline(SESSION + timedelta(seconds=60.3), SESSION, 680, 681, 679, 680.5, 7, 2.0, True)
    ]
    script += [SESSION + ONE_MINUTE + GRACE]
    recorder = run_recorder(tmp_path, script, backfill=None)
    stored = recorder.store.read("QQQUSDT", ONE_MINUTE, SESSION, SESSION + ONE_MINUTE)
    assert len(stored) == 1
    assert stored[0].in_session and stored[0].index_updates == 60
    assert stored[0].index_close == 680.59 and stored[0].last_close == 680.5
    latest = json.loads((tmp_path / "xmarkets/latest.json").read_text())
    assert latest["bars"] == {"QQQUSDT": "2026-12-18T15:01:00+00:00"}
    assert latest["live"] == {"QQQUSDT": "2026-12-18T15:01:00+00:00"}


def test_the_minute_is_on_disk_grace_after_its_close(tmp_path: Path) -> None:
    clock = FakeClock(SESSION)
    recorder = XmarketsRecorder(
        XmarketStore(tmp_path), fake_stream([], clock, lambda: recorder), None,
        instruments=[QQQ], clock=clock, sleep=no_sleep,
    )  # fmt: skip
    path = tmp_path / "xmarkets/QQQUSDT/date=2026-12-18.parquet"

    async def scenario() -> None:
        for update in minute_of_marks(SESSION, 680.0):
            recorder.builders["QQQUSDT"].add_mark(update)
        clock.now = SESSION + ONE_MINUTE + GRACE - timedelta(seconds=1)
        await recorder.tick()
        assert not path.exists()
        clock.now = SESSION + ONE_MINUTE + GRACE
        await recorder.tick()
        assert path.exists()

    asyncio.run(scenario())


def test_a_gap_the_backfill_cannot_get_stays_a_gap(tmp_path: Path) -> None:
    """Scenario: a gap stays a gap. The WebSocket drops for 3 minutes; REST fails."""
    asked: list[tuple[datetime, datetime]] = []

    def failing(instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        asked.append((start, end))
        raise httpx.ConnectError("no route")

    back = SESSION + timedelta(minutes=4, seconds=0.5)
    script: Script = [Connected(SESSION - timedelta(seconds=1)), *minute_of_marks(SESSION, 680.0)]
    script += [SESSION + ONE_MINUTE + GRACE + timedelta(seconds=1)]
    script += [Connected(back), *minute_of_marks(SESSION + timedelta(minutes=4), 690.0)[1:]]
    script += minute_of_marks(SESSION + timedelta(minutes=5), 691.0)
    script += [SESSION + timedelta(minutes=6) + GRACE + timedelta(seconds=1)]
    recorder = run_recorder(tmp_path, script, failing)
    stored = recorder.store.read("QQQUSDT", ONE_MINUTE, SESSION, SESSION + timedelta(hours=1))
    assert [b.start for b in stored] == [
        SESSION,
        SESSION + timedelta(minutes=4),
        SESSION + timedelta(minutes=5),
    ]
    joined = stored[1]
    assert joined.index_close is None  # partial, and the backfill failed: missing
    assert stored[2].index_updates == 60
    # One backfill a connect: the first from midnight (nothing stored), the second from the
    # newest stored minute (asked again) to the end of the joined minute. Each runs in a thread
    # (`asyncio.to_thread`), so the order they record their asks in is not fixed (CI, #359).
    midnight = SESSION.replace(hour=0, minute=0)
    assert len(asked) == 2
    assert asked[0][0] == midnight or asked[1][0] == midnight
    assert (SESSION, SESSION + timedelta(minutes=5)) in asked


def test_a_backfill_fills_the_gap_and_the_joined_minute(tmp_path: Path) -> None:
    def rest(instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        minutes = int((end - start) / ONE_MINUTE)
        return [
            bar(start + k * ONE_MINUTE, 685.0 + k, trades=3, source="rest")
            for k in range(minutes)
            if start + k * ONE_MINUTE != SESSION + timedelta(minutes=2)  # REST lacks one too
        ]

    back = SESSION + timedelta(minutes=4, seconds=0.5)
    script: Script = [
        *minute_of_marks(SESSION, 680.0),
        SESSION + ONE_MINUTE + GRACE + timedelta(seconds=1),
    ]
    script += [Connected(back), *minute_of_marks(SESSION + timedelta(minutes=4), 690.0)[1:]]
    script += minute_of_marks(SESSION + timedelta(minutes=5), 691.0)
    script += [SESSION + timedelta(minutes=6) + GRACE + timedelta(seconds=1)]
    recorder = run_recorder(tmp_path, script, rest)
    stored = recorder.store.read("QQQUSDT", ONE_MINUTE, SESSION, SESSION + timedelta(hours=1))
    by_start = {b.start: b for b in stored}
    assert sorted(by_start) == [SESSION + timedelta(minutes=k) for k in (0, 1, 3, 4, 5)]
    first = by_start[SESSION]  # the live index kept (a tie), the traded price from REST
    assert (first.index_close, first.trades, first.source) == (680.59, 3, "live+rest")
    assert by_start[SESSION + ONE_MINUTE].source == "rest"
    joined = by_start[SESSION + timedelta(minutes=4)]
    assert joined.index_close is not None and joined.index_updates == 60
    assert joined.source == "rest"
    # 30 s bars cannot come from REST: the gap's halves stay missing.
    halves = recorder.store.read("QQQUSDT", THIRTY_S, SESSION, SESSION + timedelta(hours=1))
    assert all(not SESSION + ONE_MINUTE <= b.start < SESSION + timedelta(minutes=4) for b in halves)


def test_a_restart_keeps_the_day_and_backfills_from_the_newest_stored_minute(
    tmp_path: Path,
) -> None:
    XmarketStore(tmp_path).write_day("QQQUSDT", ONE_MINUTE, SESSION.date(), [bar(SESSION)])
    asked: list[tuple[datetime, datetime]] = []

    def rest(instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        asked.append((start, end))
        return []

    at = SESSION + timedelta(minutes=10, seconds=5)
    recorder = run_recorder(tmp_path, [Connected(at)], rest)
    assert asked == [(SESSION, SESSION + timedelta(minutes=11))]
    assert recorder.store.read("QQQUSDT", ONE_MINUTE, SESSION, at) == [bar(SESSION)]


# --- the monitor ------------------------------------------------------------------------------


def monitor(tmp_path: Path, now: datetime) -> TestClient:
    clock = Clock(now)
    service = MarketService(Market("BTC", [], started=now), quiet, clock=clock, settings=FAST)
    return TestClient(create_app(service, None, xmarkets=XmarketsReader(tmp_path)))


def test_the_monitor_serves_the_bars_and_the_synthetic_dxy(tmp_path: Path) -> None:
    store = XmarketStore(tmp_path)
    store.write_day("QQQUSDT", ONE_MINUTE, SESSION.date(), [bar(SESSION)])
    for leg, price in ((EUR, 1.17), (JPY, 156.0), (GBP, 1.34)):
        store.write_day(
            leg.symbol, ONE_MINUTE, SESSION.date(), [bar(SESSION, price, instrument=leg)]
        )
    store.write_latest({"QQQUSDT": SESSION + ONE_MINUTE}, SESSION + ONE_MINUTE)
    now = SESSION + timedelta(minutes=2)
    with monitor(tmp_path, now) as client:
        body = client.get("/api/xmarkets", params={"symbol": "QQQUSDT"}).json()
        assert body["found"] and body["bars"][0]["start"] == "2026-12-18T15:00:00.000Z"
        assert body["bars"][0]["in_session"] is True and body["dxy"] == []
        dxy = client.get("/api/xmarkets", params={"symbol": "DXY"}).json()
        assert dxy["dxy"][0]["close"] == pytest.approx(dxy_log(1.17, 156.0, 1.34))
        assert "not the DXY" in dxy["caveat"]
        assert client.get("/api/xmarkets", params={"symbol": "../x"}).status_code == 422
        too_long = {"symbol": "QQQUSDT", "from": "2026-12-01T00:00:00Z"}
        assert client.get("/api/xmarkets", params=too_long).status_code == 422
        status = client.get("/api/health").json()["xmarkets"]
        assert status == {
            "last_bar_end": "2026-12-18T15:01:00.000Z", "age_s": 60.0, "stale": [],
            "stale_after_s": 180.0,
        }  # fmt: skip


# --- research: BTC's in-session correlation and beta ------------------------------------------


def test_btc_rolling_correlation_and_beta_in_session_only() -> None:
    n = 40
    t = np.arange(n, dtype=np.int64) * 30
    rng = np.random.default_rng(7)
    asset_returns = rng.normal(0, 0.001, n)
    asset = 100 * np.exp(np.cumsum(asset_returns))
    btc = 90_000 * np.exp(np.cumsum(2 * asset_returns))  # BTC moves twice the market
    session = np.ones(n, dtype=bool)
    session[30:] = False  # the market closes
    asset_values = asset.copy()
    asset_values[10] = np.nan  # a missing bar
    market = study.Series(t, asset_values, session)
    result = study.btc_rolling(
        study.Series(t, btc, np.ones(n, dtype=bool)), market, "QQQUSDT", "30s"
    )
    assert result.window == 10
    assert np.isnan(result.returns[10]) and np.isnan(result.returns[11])  # no return over a gap
    assert np.all(np.isnan(result.returns[31:]))  # out of session
    finite = np.isfinite(result.corr)
    assert finite.any()
    assert np.allclose(result.corr[finite], 1.0)
    assert np.allclose(result.beta[finite], 2.0)
    assert result.last() == (pytest.approx(1.0), pytest.approx(2.0))


def test_the_research_loader_puts_bars_on_a_grid_with_gaps_as_nan(tmp_path: Path) -> None:
    store = XmarketStore(tmp_path)
    minutes = [SESSION + timedelta(minutes=k) for k in range(10) if k != 9]
    store.write_day(
        "QQQUSDT", ONE_MINUTE, SESSION.date(),
        [bar(s, 680.0 + k) for k, s in enumerate(minutes)],
    )  # fmt: skip
    five = study.load(tmp_path, "QQQUSDT", "5m", SESSION, SESSION + timedelta(minutes=10))
    assert list(five.t) == [int(SESSION.timestamp()), int(SESSION.timestamp()) + 300]
    assert five.value[0] == 684.0  # the close of 15:04
    assert np.isnan(five.value[1])  # 15:09 is missing: no 5 min close, never 15:08's


def test_nothing_in_the_bot_or_the_rules_reads_the_cross_asset_bars() -> None:
    root = Path(__file__).parent.parent / "src" / "agentic_daytrade_lab"
    for folder in ("bot", "trading", "execution", "shadow"):
        for path in (root / folder).rglob("*.py"):
            assert "xmarkets" not in path.read_text(), path


def test_an_empty_bar_survives_the_store(tmp_path: Path) -> None:
    """Missing values stay null through Parquet: never 0, never NaN."""
    store = XmarketStore(tmp_path)
    empty = bar(SESSION, None, updates=0, trades=None)
    store.write_day("QQQUSDT", ONE_MINUTE, SESSION.date(), [empty])
    (back,) = store.read_day("QQQUSDT", ONE_MINUTE, SESSION.date())
    assert back == empty
