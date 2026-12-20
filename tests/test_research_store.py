"""The research store and its importers on small fixtures (never the owner's exports, never the
network): CSV import and its checks, day partitions, the DVOL pages, the trades rebuild (resumable,
buy and sell volume) and the volatility study's pure parts."""

import math
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.research import cli, volatility
from agentic_daytrade_lab.research.downloads import (
    candles_table,
    day_candles,
    days_to_fetch,
    fetch_dvol,
    rebuild_trades,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    ResearchStore,
    read_export,
    validate,
)

HEADER = "timestamp,open,high,low,close,volume\n"
THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)


def csv(tmp_path: Path, lines: list[str]) -> Path:
    path = tmp_path / "export.csv"
    path.write_text(HEADER + "".join(f"{x}\n" for x in lines))
    return path


ROWS = [
    "2026-12-18T23:59:00+00:00,100.0,101.0,99.0,100.5,1.5",
    "2026-12-18T23:59:30+00:00,100.5,102.0,100.0,101.0,2.0",
    "2026-12-19T00:00:00+00:00,101.0,101.5,100.5,101.2,0.5",
    "2026-12-19T00:00:30+00:00,101.2,101.2,100.8,101.0,0.0",
]


def test_import_writes_day_partitions_and_reads_back(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path / "research-data")
    assert cli.import_export(store, csv(tmp_path, ROWS), "30s", BINANCE_SPOT) == 0
    assert store.days(BINANCE_SPOT, THIRTY_S) == [date(2026, 12, 18), date(2026, 12, 19)]
    part = store.day_dir(BINANCE_SPOT, THIRTY_S, date(2026, 12, 19)) / "part.parquet"
    assert part.exists()
    bars = store.load(BINANCE_SPOT, THIRTY_S)
    assert len(bars) == 4
    assert bars.t[2] == int(datetime(2026, 12, 19, tzinfo=UTC).timestamp())
    assert list(bars.h) == [101.0, 102.0, 101.5, 101.2]
    assert np.isnan(bars.buy).all() and not bars.has_aggressor
    # import again: the days are replaced, not doubled
    assert cli.import_export(store, csv(tmp_path, ROWS), "30s", BINANCE_SPOT) == 0
    assert len(store.load(BINANCE_SPOT, THIRTY_S)) == 4
    some = store.load(
        BINANCE_SPOT,
        THIRTY_S,
        datetime(2026, 12, 19, tzinfo=UTC),
        datetime(2026, 12, 20, tzinfo=UTC),
    )
    assert len(some) == 2


def test_validation_finds_gaps_duplicates_disorder_and_bad_prices(tmp_path: Path) -> None:
    good = validate(read_export(csv(tmp_path, ROWS)), THIRTY_S)
    assert good.ok and good.gaps == 0 and good.rows == 4
    gap = validate(read_export(csv(tmp_path, [ROWS[0], ROWS[3]])), THIRTY_S)
    assert gap.ok and gap.gaps == 1 and gap.missing_bars == 2  # gaps are reported, not fatal
    dup = validate(read_export(csv(tmp_path, [ROWS[0], ROWS[0], ROWS[1]])), THIRTY_S)
    assert not dup.ok and dup.duplicates == 1
    disorder = validate(read_export(csv(tmp_path, [ROWS[1], ROWS[0]])), THIRTY_S)
    assert not disorder.ok and disorder.unsorted == 1
    bad = validate(
        read_export(csv(tmp_path, ["2026-12-19T00:00:00+00:00,100,99,98,100.5,1"])), THIRTY_S
    )
    assert not bad.ok and bad.bad_ohlc == 1
    misaligned = validate(
        read_export(csv(tmp_path, ["2026-12-19T00:00:10+00:00,100,101,99,100,1"])), THIRTY_S
    )
    assert not misaligned.ok


def test_import_refuses_a_bad_export_and_writes_nothing(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path / "rd")
    path = csv(tmp_path, [ROWS[0], ROWS[0]])
    assert cli.import_export(store, path, "30s", BINANCE_SPOT) == 1
    assert store.days(BINANCE_SPOT, THIRTY_S) == []


def test_the_export_is_only_read(tmp_path: Path) -> None:
    path = csv(tmp_path, ROWS)
    before = path.read_bytes()
    cli.import_export(ResearchStore(tmp_path / "rd"), path, "30s", BINANCE_SPOT)
    assert path.read_bytes() == before


# --------------------------------------------------------------------------- DVOL


def test_dvol_follows_the_continuation_pages_back_to_the_start() -> None:
    hour = 3_600_000
    start = datetime(2026, 1, 1, tzinfo=UTC)
    s = int(start.timestamp() * 1000)
    pages = {
        s + 10 * hour: {
            "data": [[s + k * hour, 50, 51, 49, 50 + k] for k in (6, 7, 8, 9)],
            "continuation": s + 6 * hour,
        },
        s + 6 * hour: {
            "data": [[s + k * hour, 50, 51, 49, 50 + k] for k in (2, 3, 4, 5)],
            "continuation": s + 2 * hour,
        },
        s + 2 * hour: {
            "data": [[s + k * hour, 50, 51, 49, 50 + k] for k in (0, 1)],
            "continuation": None,
        },
    }
    calls: list[Mapping[str, Any]] = []

    def get(method: str, params: Mapping[str, Any]) -> Any:
        assert method == "public/get_volatility_index_data"
        calls.append(params)
        assert params["resolution"] == "3600" and params["currency"] == "BTC"
        return pages[params["end_timestamp"]]

    rows = fetch_dvol(get, "BTC", start, start + timedelta(hours=10))
    assert [r[0] for r in rows] == [s + k * hour for k in range(10)]
    assert rows[3][4] == 53.0
    assert len(calls) == 3


def test_dvol_store_round_trip(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    ms = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)
    store.write_dvol([(ms + 3_600_000, 1, 2, 0.5, 61.0), (ms, 1, 2, 0.5, 60.0)], "BTC")
    t, v = store.load_dvol()
    assert list(t) == [ms // 1000, ms // 1000 + 3600] and list(v) == [60.0, 61.0]


# --------------------------------------------------------------------------- trades rebuild

DAY = date(2026, 12, 18)
MIDNIGHT = datetime(2026, 12, 18, tzinfo=UTC)


def trade(sec: float, price: float, amount: float, side: Side, off_book: bool = False) -> Trade:
    return Trade(MIDNIGHT + timedelta(seconds=sec), price, amount, side, str(sec), off_book)


class FakeClient:
    def __init__(self, fail_first: bool = False) -> None:
        self.days: list[date] = []
        self.fail_first = fail_first

    def trades(self, instrument: str, start: datetime, end: datetime) -> Iterator[Trade]:
        assert instrument == "BTC-PERPETUAL" and end - start == timedelta(days=1)
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("busy")
        self.days.append(start.date())
        shift = start - MIDNIGHT
        for t in (
            trade(1, 100.0, 10, Side.BUY),
            trade(5, 101.0, 30, Side.SELL),
            trade(20, 99.0, 1000, Side.SELL, off_book=True),  # a block: not in the candle
            trade(95, 102.0, 20, Side.BUY),
        ):
            yield Trade(t.time + shift, t.price, t.amount, t.side, t.trade_id, t.off_book)


def test_day_candles_carry_buy_and_sell_volume() -> None:
    candles = day_candles(
        FakeClient().trades("BTC-PERPETUAL", MIDNIGHT, MIDNIGHT + timedelta(days=1)), DAY
    )
    assert [c.start.second for c in candles[:2]] == [0, 30]
    first = candles[0]
    assert (first.open, first.high, first.low, first.close) == (100.0, 101.0, 100.0, 101.0)
    assert (first.buy_volume, first.sell_volume) == (10, 30)
    assert len(candles) == 4  # 00:00, 00:30 and 01:00 flat, 01:30 traded
    table = candles_table(candles)
    assert table.column("volume").to_pylist()[0] == 40


def test_rebuild_is_newest_first_resumable_and_retries(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    client = FakeClient(fail_first=True)
    waits: list[float] = []
    newest = date(2026, 12, 19)
    n = rebuild_trades(store, client, newest, 3, sleep=waits.append)  # type: ignore[arg-type]
    assert n == 3 and waits == [5.0]
    assert client.days == [date(2026, 12, 19), date(2026, 12, 18), date(2026, 12, 17)]
    bars = store.load(DERIBIT_PERP, THIRTY_S)
    assert bars.has_aggressor and bars.sell[0] == 30.0
    assert days_to_fetch(store, newest, 5) == [date(2026, 12, 16), date(2026, 12, 15)]
    again = FakeClient()
    assert rebuild_trades(store, again, newest, 4, sleep=waits.append) == 1  # type: ignore[arg-type]
    assert again.days == [date(2026, 12, 16)]


# --------------------------------------------------------------------------- volatility


def five_minute_day(open_: float, path: list[float]) -> list[tuple[float, float, float, float]]:
    """288 bars from a list of 288 closes."""
    out = []
    prev = open_
    for c in path:
        out.append((prev, max(prev, c), min(prev, c), c))
        prev = c
    return out


def test_volatility_days_sigma_and_no_look_ahead_on_dvol() -> None:
    t0 = int(datetime(2026, 1, 5, tzinfo=UTC).timestamp())
    closes = [100.0 + (1.0 if k >= 144 else 0.0) for k in range(288)]
    rows = five_minute_day(100.0, closes)
    t = np.arange(288, dtype=np.int64) * 300 + t0
    o, h, lo, c = (np.array([r[k] for r in rows]) for k in range(4))
    dvol_t = np.array([t0 - 3600, t0], dtype=np.int64)
    dvol = np.array([math.sqrt(365) * 1.0, 999.0])  # sigma = 1 % of the open
    days = volatility.days_from(t, o, h, lo, c, dvol_t, dvol)
    assert len(days) == 1
    d = days[0]
    assert d.dvol == pytest.approx(math.sqrt(365))  # the 23:00 candle, closed at 00:00, not 00:00's
    assert d.sigma == pytest.approx(1.0)
    assert d.at[12] == 100.0 and d.at[16] == 101.0
    assert d.close == 101.0 and d.after[12] == (101.0, 100.0)
    p = volatility.persistence(days, 16, 1)
    assert p.n == 1 and p.end_beyond_1 == 1.0
    # an incomplete day is not a day
    assert volatility.days_from(t[:-1], o[:-1], h[:-1], lo[:-1], c[:-1], dvol_t, dvol) == []


def test_random_walk_reference_values() -> None:
    assert volatility.touch_one_side(1) == pytest.approx(0.3173, abs=1e-3)
    assert volatility.close_beyond(2) == pytest.approx(0.0455, abs=1e-3)
    assert 0.6 < volatility.touch_either(1) < 0.66
    end1, end0, touch0 = volatility.random_walk_persistence(12)
    assert 0.5 < end1 < 0.8 and end0 > end1 and 0 < touch0 < 0.2
    lo, hi = volatility.wilson(0.5, 100)
    assert lo == pytest.approx(0.404, abs=1e-3) and hi == pytest.approx(0.596, abs=1e-3)


def test_report_and_its_json_summary_for_the_analyst(tmp_path: Path) -> None:
    from agentic_daytrade_lab.analyst.studies import read_studies
    from agentic_daytrade_lab.research.store import finding, write_report

    report = tmp_path / "my-study.md"
    report.write_text("# Title\n\nprose\n\n<!-- results:start -->\nold\n<!-- results:end -->\n")
    summary = {
        "study": "my-study",
        "title": "A study",
        "status": "rejected",
        "findings": [finding("expectancy", -0.19, "R", 469, -0.29, -0.09, "out of sample")],
    }
    write_report(report, "new results", summary)
    text = report.read_text()
    assert "prose" in text and "new results" in text and "old" not in text
    studies, missing = read_studies(tmp_path)
    assert missing == []
    (s,) = studies
    assert s.study == "my-study" and s.status == "rejected"
    assert s.findings[0].value == -0.19 and s.findings[0].n == 469 and s.findings[0].low == -0.29
