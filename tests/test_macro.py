"""The macro panes' reader and `GET /api/macro` (#350): TradingView's bars when they arrive, the
recorder's synthetic DXY and UVXY until then, DVOL from Deribit (a fake here), missing bars kept
missing, rho on open, moving bars only. No network: tmp_path stores and a fake DVOL fetch."""

import asyncio
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.deribit import to_ms
from agentic_daytrade_lab.data.tvbars import TvBar, TvStore
from agentic_daytrade_lab.data.xmarkets import BY_SYMBOL, ONE_MINUTE, XBar, XmarketStore, dxy_log
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.macro import (
    MIN_RHO_N,
    WAITING_TV,
    Bar,
    DvolFeed,
    DvolRow,
    MacroReader,
    MacroService,
    Minute,
    _DayCache,
    change_30m,
    five_minute,
    pearson,
    returns,
    rho,
)
from agentic_daytrade_lab.monitor.market import THIRTY_S, Market
from tests.test_monitor import FAST, Clock, quiet
from tests.test_xmarkets import bar as xbar

# A Monday in the NYSE cash session: 15:00 UTC is 10:00 New York (winter)
NOW = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
SATURDAY = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)


def minute(t: datetime, o: float, c: float, h: float | None = None) -> Minute:
    return Minute(t, o, h if h is not None else max(o, c), min(o, c), c, True)


def five(t: datetime, close: float, open_market: bool = True, flat: bool = False) -> Bar:
    low = close if flat else close - 1
    return Bar(t, close, close if flat else close + 1, low, close, None, open_market)


# --- the 5-minute bars ---------------------------------------------------------------------------


def test_five_minute_bars_from_minutes_keep_a_missing_bucket_missing() -> None:
    t0 = NOW - timedelta(minutes=20)
    points = [
        minute(t0, 10, 11),
        minute(t0 + ONE_MINUTE, 11, 12, h=15),
        minute(t0 + 4 * ONE_MINUTE, 12, 9),
        # nothing in t0+5 .. t0+10: that bar is missing, not a copy
        minute(t0 + 10 * ONE_MINUTE, 20, 21),
        minute(NOW - ONE_MINUTE, 30, 31),  # the forming bucket: not yet closed
    ]
    bars = five_minute(points, NOW - timedelta(seconds=30))
    assert [b.start for b in bars] == [t0, t0 + 2 * FIVE]
    first = bars[0]
    assert (first.open, first.high, first.low, first.close) == (10, 15, 9, 9)


def test_a_point_without_high_or_low_leaves_the_bar_without_them() -> None:
    t0 = NOW - timedelta(minutes=10)
    points = [
        Minute(t0, 1.0, None, None, 2.0, True),
        Minute(t0 + ONE_MINUTE, 2.0, None, None, 3.0, True),
    ]
    (b,) = five_minute(points, NOW)
    assert (b.open, b.high, b.low, b.close) == (1.0, None, None, 3.0)


# --- rho and the 30-minute change ----------------------------------------------------------------


def test_returns_skip_closed_flat_and_missing_bars() -> None:
    t = [NOW - (6 - i) * FIVE for i in range(6)]
    bars = [
        five(t[0], 100),
        five(t[1], 101),  # return from t0
        five(t[2], 101, flat=True),  # flat: none
        five(t[3], 102, open_market=False),  # closed: none
        # t[4] missing: t[5] has no previous bar
        five(t[5], 103),
    ]
    assert returns(bars, log_ratio=True) == {t[1]: pytest.approx(math.log(101 / 100))}
    assert returns(bars[:2], log_ratio=False) == {t[1]: 1}


def test_rho_needs_enough_common_bars_and_is_pearsons() -> None:
    starts = [NOW - i * FIVE for i in range(MIN_RHO_N)]
    mine = {t: float(i % 5) for i, t in enumerate(starts)}
    btc = {t: 2.0 * float(i % 5) + 1 for i, t in enumerate(starts)}
    r, n = rho(mine, btc, NOW - timedelta(days=1), NOW + FIVE)
    assert n == MIN_RHO_N and r == pytest.approx(1.0)
    anti = {t: -v for t, v in btc.items()}
    assert rho(mine, anti, NOW - timedelta(days=1), NOW + FIVE)[0] == pytest.approx(-1.0)
    one_short = dict(list(mine.items())[1:])
    assert rho(one_short, btc, NOW - timedelta(days=1), NOW + FIVE) == (None, MIN_RHO_N - 1)
    assert pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None  # no variance: no rho


def test_the_30_minute_change_needs_the_bar_30_minutes_before() -> None:
    bars = [five(NOW - 7 * FIVE, 100), five(NOW - FIVE, 104)]
    assert change_30m(bars) == 4
    assert change_30m([five(NOW - 6 * FIVE, 100), five(NOW - FIVE, 104)]) is None
    assert change_30m([]) is None


# --- the day files' cache


def test_a_day_file_is_parsed_again_only_when_it_changed(tmp_path: Path) -> None:
    path = tmp_path / "day.parquet"
    path.write_text("a")
    loads: list[int] = []

    def load() -> list[object]:
        loads.append(1)
        return [len(loads)]

    cache = _DayCache(limit=2)
    assert cache.get(path, load) == [1]
    assert cache.get(path, load) == [1] and len(loads) == 1
    path.write_text("ab")
    assert cache.get(path, load) == [2]
    assert cache.get(tmp_path / "missing.parquet", load) == [] and len(loads) == 2


# --- DVOL from Deribit, held


def dvol_row(t: datetime, value: float) -> DvolRow:
    return (to_ms(t), value, value + 0.2, value - 0.2, value + 0.1)


def test_dvol_is_asked_for_only_what_is_not_held_and_at_most_once_a_minute() -> None:
    asked: list[tuple[datetime, datetime]] = []

    async def fetch(start: datetime, end: datetime) -> list[DvolRow]:
        asked.append((start, end))
        t, out = start, []
        while t < end:
            out.append(dvol_row(t, 50.0))
            t += ONE_MINUTE
        return out

    feed = DvolFeed(fetch)
    start = NOW - timedelta(hours=1)

    async def run() -> None:
        rows, problem = await feed.minutes(start, NOW, NOW)
        assert len(rows) == 60 and problem is None
        await feed.minutes(start, NOW + timedelta(seconds=30), NOW + timedelta(seconds=30))
        assert len(asked) == 1  # within the minute: nothing asked
        later = NOW + timedelta(minutes=2)
        rows, _ = await feed.minutes(start - timedelta(hours=1), later, later)
        assert asked[1:] == [(start - timedelta(hours=1), start), (NOW - FIVE, later)]
        assert len(rows) == 122

    asyncio.run(run())


def test_a_failed_dvol_read_is_said_and_not_retried_within_the_minute() -> None:
    calls: list[int] = []

    async def fetch(start: datetime, end: datetime) -> list[DvolRow]:
        calls.append(1)
        raise ValueError("bad answer")

    feed = DvolFeed(fetch)

    async def run() -> None:
        rows, problem = await feed.minutes(NOW - timedelta(hours=1), NOW, NOW)
        assert rows == [] and problem is not None and "could not be read" in problem
        await feed.minutes(NOW - timedelta(hours=1), NOW, NOW + timedelta(seconds=10))
        assert len(calls) == 1

    asyncio.run(run())


# --- the reader: sources, fallbacks, states


def tv(symbol: str, start: datetime, close: float, volume: float | None = None) -> TvBar:
    return TvBar(symbol, start, close, close + 0.05, close - 0.05, close, start + FIVE, volume)


def leg(symbol: str, start: datetime, price: float) -> XBar:
    return replace(xbar(start, price, instrument=BY_SYMBOL[symbol]), index_open=price * 0.9999)


def write_fx(root: Path, start: datetime, minutes: int) -> None:
    store = XmarketStore(root)
    for symbol, price in (("EURUSDUSDC", 1.17), ("USDJPYUSDC", 156.0), ("GBPUSDUSDC", 1.34)):
        bars = [leg(symbol, start + i * ONE_MINUTE, price) for i in range(minutes)]
        store.write_day(symbol, ONE_MINUTE, start.date(), bars)


def by_key(data: object) -> dict[str, dict[str, object]]:
    assert isinstance(data, dict)
    return {s["key"]: s for s in data["series"]}


def test_before_any_alert_the_panes_use_the_recorders_and_say_what_they_wait_for(
    tmp_path: Path,
) -> None:
    start = NOW - timedelta(hours=1)
    write_fx(tmp_path, start, 60)
    uvxy = [
        replace(xbar(start + i * ONE_MINUTE, 30.0 + i * 0.01, instrument=BY_SYMBOL["UVXYUSDT"]))
        for i in range(60)
    ]
    XmarketStore(tmp_path).write_day("UVXYUSDT", ONE_MINUTE, start.date(), uvxy)
    data = MacroReader(tmp_path).read(start, NOW, NOW, {}, []).model_dump(mode="json")
    series = by_key(data)
    vix, dxy = series["VIX"], series["DXY"]
    assert vix["source"] == "proxy" and vix["label"] == "UVXY (VIX proxy)" and vix["unit"] == "USD"
    assert dxy["source"] == "synthetic" and dxy["label"] == "DXY (synthetic)"
    assert isinstance(dxy["bars"], list) and dxy["bars"][0]["open"] == 0.0  # % from the first bar
    assert dxy["bars"][0]["high"] is None  # a composite's extremes are not known
    expected = 100 * (
        dxy_log(1.17, 156.0, 1.34) - dxy_log(1.17 * 0.9999, 156.0 * 0.9999, 1.34 * 0.9999)
    )
    assert dxy["bars"][0]["close"] == pytest.approx(expected)
    for key in ("US02Y", "US05Y", "US10Y", "IBIT", "FBTC"):
        assert series[key]["source"] is None and series[key]["waiting"] == WAITING_TV
        assert series[key]["bars"] == [] and series[key]["stale"] is False
    assert series["DVOL"]["source"] == "deribit" and series["DVOL"]["bars"] == []
    assert series["DVOL"]["closed"] == []
    # the ETFs open at 09:30 New York (14:30 UTC)
    assert series["IBIT"]["closed"] == [
        {"start": "2026-12-21T14:00:00.000Z", "end": "2026-12-21T14:30:00.000Z"}
    ]


def test_dxy_falls_back_to_the_synthetic_after_15_minutes_without_tradingview(
    tmp_path: Path,
) -> None:
    start = NOW - timedelta(hours=1)
    write_fx(tmp_path, start, 60)
    store = TvStore(tmp_path)
    store.add(tv("DXY", NOW - 4 * FIVE, 98.5))  # closed 15 min ago
    reader = MacroReader(tmp_path)
    assert (
        by_key(reader.read(start, NOW, NOW, {}, []).model_dump(mode="json"))["DXY"]["source"]
        == "tradingview"
    )
    late = NOW + timedelta(minutes=1)
    dxy = by_key(reader.read(start, late, late, {}, []).model_dump(mode="json"))["DXY"]
    assert dxy["source"] == "synthetic" and dxy["note"] is not None
    # a fresh TradingView bar wins again
    store.add(tv("DXY", NOW - FIVE, 98.6))
    dxy = by_key(reader.read(start, late, late, {}, []).model_dump(mode="json"))["DXY"]
    assert dxy["source"] == "tradingview" and dxy["unit"] == "index pts"
    assert dxy["bars"][-1]["close"] == 98.6 and dxy["stale"] is False
    assert dxy["age_s"] == pytest.approx(60.0)


def test_tradingview_bars_appear_by_themselves_once_they_arrive(tmp_path: Path) -> None:
    store = TvStore(tmp_path)
    for i in range(8):
        store.add(tv("US10Y", NOW - (8 - i) * FIVE, 4.20 + 0.01 * i))
        store.add(tv("IBIT", NOW - (8 - i) * FIVE, 52.0, volume=1000.0 * (i + 1)))
    store.add(tv("US02Y", NOW - 3 * FIVE, 4.0))  # then nothing: missing, not repeated
    series = by_key(
        MacroReader(tmp_path)
        .read(NOW - timedelta(hours=2), NOW, NOW, {}, [])
        .model_dump(mode="json")
    )
    us10 = series["US10Y"]
    assert us10["source"] == "tradingview" and us10["waiting"] is None and us10["unit"] == "%"
    assert len(us10["bars"]) == 8 and us10["change_30m"] == pytest.approx(0.06)
    us02 = series["US02Y"]
    assert len(us02["bars"]) == 1 and us02["stale"] is False  # 10 min old: not yet stale
    ibit = series["IBIT"]
    assert ibit["kind"] == "volume" and ibit["bars"][-1]["volume"] == 8000.0
    assert ibit["rho_24h"] is None and ibit["change_30m"] is None and ibit["market_open"] is True
    assert series["US05Y"]["waiting"] == WAITING_TV


def test_on_a_saturday_the_yields_are_closed_and_show_no_rho(tmp_path: Path) -> None:
    friday = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
    store = TvStore(tmp_path)
    btc: dict[datetime, float] = {}
    for i in range(60):
        t = friday + i * FIVE
        store.add(tv("US10Y", t, 4.2 + 0.01 * (i % 7)))
        btc[t] = 100_000.0 + 10 * (i % 7)
    reader = MacroReader(tmp_path)
    open_friday = by_key(
        reader.read(
            friday, friday + timedelta(hours=6), friday + timedelta(hours=6), btc, []
        ).model_dump(mode="json")
    )["US10Y"]
    assert open_friday["market_open"] is True and open_friday["rho_24h"] == pytest.approx(
        1.0, abs=1e-3
    )
    saturday = by_key(
        reader.read(SATURDAY - timedelta(days=1), SATURDAY, SATURDAY, btc, []).model_dump(
            mode="json"
        )
    )["US10Y"]
    assert saturday["market_open"] is False and saturday["rho_24h"] is None
    assert saturday["stale"] is False  # closed, not stale
    assert saturday["bars"] and saturday["source"] == "tradingview"
    # shaded from Friday 17:00 New York (22:00 UTC) to the window's end
    assert saturday["closed"] == [
        {"start": "2026-12-18T22:00:00.000Z", "end": "2026-12-19T15:00:00.000Z"}
    ]


def test_dvol_is_built_into_5_minute_bars_with_its_note(tmp_path: Path) -> None:
    start = NOW - timedelta(minutes=30)
    rows = [dvol_row(start + i * ONE_MINUTE, 50.0 + i) for i in range(30)]
    dvol = by_key(
        MacroReader(tmp_path).read(start, NOW, NOW, {}, rows, "x").model_dump(mode="json")
    )["DVOL"]
    assert (
        len(dvol["bars"]) == 6
        and dvol["bars"][0]["open"] == 50.0
        and dvol["bars"][0]["close"] == 54.1
    )
    assert (
        dvol["source"] == "deribit" and "1-minute" in dvol["note"] and dvol["note"].endswith("x.")
    )


# --- the route


def btc_candles(end: datetime, hours: int) -> list[Candle]:
    out = []
    n = hours * 120
    for i in range(n):
        start = end - (n - i) * THIRTY_S
        price = 100_000.0 + (i % 11) * 5
        out.append(Candle(start, THIRTY_S, price, price + 3, price - 3, price + 1, 500.0, 300.0, 4))
    return out


def test_the_route_reads_a_bounded_window_and_dvol_from_the_feed(tmp_path: Path) -> None:
    asked: list[tuple[datetime, datetime]] = []

    async def fetch(start: datetime, end: datetime) -> list[DvolRow]:
        asked.append((start, end))
        return [dvol_row(NOW - timedelta(minutes=10) + i * ONE_MINUTE, 48.0) for i in range(10)]

    clock = Clock(NOW)
    service = MarketService(
        Market("BTC", btc_candles(NOW, 25), started=NOW), quiet, clock=clock, settings=FAST
    )
    macro = MacroService(MacroReader(tmp_path), DvolFeed(fetch))
    with TestClient(create_app(service, None, macro=macro)) as client:
        body = client.get("/api/macro").json()
        assert [s["key"] for s in body["series"]] == [
            "DVOL", "VIX", "DXY", "US02Y", "US05Y", "US10Y", "IBIT", "FBTC",
        ]  # fmt: skip
        assert len(by_key(body)["DVOL"]["bars"]) == 2
        # rho's 24 h are read even for a shorter window
        assert asked[0] == (NOW - timedelta(days=1), NOW)
        too_long = {"from": "2026-12-18T00:00:00Z", "to": "2026-12-21T00:00:00Z"}
        assert client.get("/api/macro", params=too_long).status_code == 422
        backwards = {"from": "2026-12-21T00:00:00Z", "to": "2026-12-20T00:00:00Z"}
        assert client.get("/api/macro", params=backwards).status_code == 422


def test_without_a_reader_the_route_answers_no_series(tmp_path: Path) -> None:
    service = MarketService(Market("BTC", [], started=NOW), quiet, clock=Clock(NOW), settings=FAST)
    with TestClient(create_app(service, None)) as client:
        assert client.get("/api/macro").json()["series"] == []
