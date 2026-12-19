"""Story #85: the day's sigma from the 0DTE ATM IV, recorded once a day at 00:00 UTC; #119: a
late sigma when the recorder missed 00:00."""

import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.cli import record_sigma, record_walls
from agentic_daytrade_lab.data.sigma import (
    NO_ATM_IV,
    NO_CHAIN,
    NO_OPEN,
    SigmaRow,
    atm_iv,
    candle_open,
    day_sigma,
    open_pct_levels,
    pct_key,
    sigma_at,
)
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.wall_range import RangeRule
from agentic_daytrade_lab.data.zero_dte import ChainRow

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
MIDNIGHT = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
PERP = 45_200.0


MIDNIGHT_MS = int(MIDNIGHT.timestamp() * 1000)
CHART_OPEN = 44_800.0  # Deribit's 1-minute candle at 00:00 UTC
STORE_OPEN = 44_750.0  # the candle store's first 30 s candle at 00:00 UTC


def fake_get(chain: dict[str, Any] | None = None, urls: list[str] | None = None) -> Any:
    """The fixture chain (or `chain`) for the book summary, `PERP` for the perpetual's ticker,
    and a 1-minute candle opening at `CHART_OPEN` at any UTC midnight for the chart data."""

    def get(url: str) -> Any:
        if urls is not None:
            urls.append(url)
        if "public/ticker" in url:
            return {"result": {"last_price": PERP}}
        if "get_tradingview_chart_data" in url:
            start = int(url.split("start_timestamp=")[1].split("&")[0])
            return {"result": {"status": "ok", "ticks": [start], "open": [CHART_OPEN]}}
        return chain if chain is not None else two_days()

    return get


def two_days(text: str | None = None) -> dict[str, Any]:
    """The fixture chain (18 Dec) and the same chain again for 19 Dec: after 08:00 UTC the 0DTE
    is the next morning's expiry, so a late sigma at 14:04 reads the 19 Dec chain."""
    text = text or FIXTURE.read_text()
    payload: dict[str, Any] = json.loads(text)
    payload["result"] += json.loads(text.replace("18DEC26", "19DEC26"))["result"]
    return payload


def bar(start: datetime, open_price: float) -> Candle:
    p = open_price
    return Candle(start, timedelta(seconds=30), p, p, p, p, 1.0, 0.0, 1)


def row(strike: float, is_call: bool, iv: float, spot: float = 45_100.0) -> ChainRow:
    kind = "C" if is_call else "P"
    return ChainRow(f"BTC-18DEC26-{strike:.0f}-{kind}", EXPIRY, strike, is_call, 1.0, iv, spot)


# --- the Gherkin scenarios --------------------------------------------------------------------


def test_the_days_implied_range() -> None:
    sigma = day_sigma(98_000, 0.42)
    assert sigma is not None
    assert round(sigma.sd, 2) == 2_154.41
    assert round(sigma.levels[-1], 2) == 95_845.59
    assert round(sigma.levels[1], 2) == 100_154.41
    assert sigma.levels[0] == 98_000
    assert sigma.levels[2] == pytest.approx(98_000 + 2 * sigma.sd)
    assert sigma.levels[-2] == pytest.approx(98_000 - 2 * sigma.sd)


def test_the_open_percent_levels() -> None:
    """#157, "the levels on the chart": the open 45,709.5 and ±0.5…2 %, rounded to 0.1 USD."""
    levels = open_pct_levels(45_709.5)
    assert {pct_key(p): v for p, v in levels.items()} == {
        "+2.0": 46_623.7,
        "+1.5": 46_395.1,
        "+1.0": 46_166.6,  # 46,166.595 rounded half up
        "+0.5": 45_938.0,
        "-0.5": 45_481.0,
        "-1.0": 45_252.4,
        "-1.5": 45_023.9,
        "-2.0": 44_795.3,
    }


def test_no_iv_no_sigma(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    payload = json.loads(FIXTURE.read_text())
    for raw in payload["result"]:
        raw["mark_iv"] = 0  # Deribit's "no mark" on every option, the ATM 45000 put included
    store = SigmaStore(tmp_path)
    with caplog.at_level(logging.WARNING):
        record_sigma(store, "BTC", MIDNIGHT, fake_get(payload))
    assert store.read("BTC", MIDNIGHT.date()) is None
    assert not store.path("BTC", MIDNIGHT.date()).exists()
    assert NO_ATM_IV in caplog.text and "45000" in caplog.text


# --- day_sigma and the ATM IV -----------------------------------------------------------------


@pytest.mark.parametrize("iv", [None, 0.0, -0.1, math.nan])
def test_day_sigma_refuses_an_unusable_iv(iv: float | None) -> None:
    assert day_sigma(98_000, iv) is None


def test_atm_is_the_strike_nearest_spot_and_averages_call_and_put() -> None:
    chain = [row(45_000, True, 0.50), row(45_000, False, 0.60), row(46_000, True, 0.90)]
    assert atm_iv(chain, 45_400) == (45_000, pytest.approx(0.55))


def test_atm_iv_skips_a_side_without_a_mark() -> None:
    chain = [row(45_000, True, 0.0), row(45_000, False, 0.60)]
    assert atm_iv(chain, 45_000) == (45_000, pytest.approx(0.60))


def test_atm_tie_goes_to_the_lower_strike() -> None:
    chain = [row(46_000, True, 0.9), row(45_000, True, 0.5)]
    assert atm_iv(chain, 45_500) == (45_000, 0.5)


def test_atm_of_an_empty_chain_is_nothing() -> None:
    assert atm_iv([], 45_000) == (None, None)


def test_sigma_from_the_fixture_chain() -> None:
    found, reason = sigma_at("BTC", MIDNIGHT, fake_get())
    assert reason is None and found is not None
    assert found.strike == 45_000  # spot 45,126.07; only the put sits there, at 67.46 %
    assert found.iv == pytest.approx(0.6746)
    assert found.open == PERP
    assert found.sd == pytest.approx(PERP * 0.6746 / math.sqrt(365))


def test_no_chain_no_sigma() -> None:
    assert sigma_at("BTC", MIDNIGHT.replace(year=2027), fake_get()) == (None, NO_CHAIN)


# --- recording once a day ---------------------------------------------------------------------


def test_the_sigma_round_trips(tmp_path: Path) -> None:
    store = SigmaStore(tmp_path)
    record_sigma(store, "BTC", MIDNIGHT, fake_get())
    expected, _ = sigma_at("BTC", MIDNIGHT, fake_get())
    assert store.read("BTC", MIDNIGHT.date()) == expected
    assert (tmp_path / "sigma" / "BTC" / "2026-12-18.parquet").exists()


def test_no_iv_after_the_grace_window_no_sigma(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    payload = two_days()
    for raw in payload["result"]:
        raw["mark_iv"] = 0
    store = SigmaStore(tmp_path)
    with caplog.at_level(logging.WARNING):
        settled = record_sigma(store, "BTC", MIDNIGHT + timedelta(hours=14), fake_get(payload))
    assert settled and store.read("BTC", MIDNIGHT.date()) is None
    assert NO_ATM_IV in caplog.text


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_the_recorder_takes_the_sigma_once_a_day(tmp_path: Path) -> None:
    urls: list[str] = []
    clock = Clock(MIDNIGHT - timedelta(minutes=1))
    sigmas = SigmaStore(tmp_path)
    get = fake_get(urls=urls)
    record_walls(WallStore(tmp_path), "BTC", RangeRule(), get, clock, clock.sleep, 4, sigmas)
    found = sigmas.read("BTC", MIDNIGHT.date())
    assert found is not None and found.time == MIDNIGHT and not found.late
    assert found.iv_at == MIDNIGHT
    assert sum("public/ticker" in url for url in urls) == 1


def test_a_failed_fetch_at_midnight_is_retried_next_minute(tmp_path: Path) -> None:
    calls = 0

    def flaky(url: str) -> Any:
        nonlocal calls
        if "public/ticker" in url:
            calls += 1
            if calls == 1:
                raise ConnectionError("down")
        return fake_get()(url)

    clock = Clock(MIDNIGHT)
    sigmas = SigmaStore(tmp_path)
    record_walls(WallStore(tmp_path), "BTC", RangeRule(), flaky, clock, clock.sleep, 3, sigmas)
    found = sigmas.read("BTC", MIDNIGHT.date())
    assert found is not None and found.time == MIDNIGHT + timedelta(minutes=1)
    assert len(WallStore(tmp_path).read("BTC", MIDNIGHT.date())) == 3


# --- #119: a late sigma -----------------------------------------------------------------------

RESTART = MIDNIGHT + timedelta(hours=14, minutes=4)  # 11:04 BRT


def test_a_restart_after_0000(tmp_path: Path) -> None:
    # Given the recorder starts at 14:04 UTC and the day has no sigma
    candles = CandleStore(tmp_path)
    candles.write("BTC-PERPETUAL", [bar(MIDNIGHT, STORE_OPEN), bar(MIDNIGHT + THIRTY, 44_760)])
    sigmas = SigmaStore(tmp_path)
    clock = Clock(RESTART + timedelta(seconds=12))
    urls: list[str] = []
    record_walls(
        WallStore(tmp_path), "BTC", RangeRule(), fake_get(urls=urls), clock, clock.sleep, 2,
        sigmas, candles,
    )  # fmt: skip
    # Then a sigma is recorded with the day's 00:00 open and the IV at 14:04, marked late
    found = sigmas.read("BTC", MIDNIGHT.date())
    assert found is not None
    assert found.late and found.iv_at == RESTART
    assert found.open == STORE_OPEN and found.time == MIDNIGHT
    assert found.iv == pytest.approx(0.6746)
    assert found.sd == pytest.approx(STORE_OPEN * 0.6746 / math.sqrt(365))
    assert not any("get_tradingview_chart_data" in url for url in urls)  # the store had it
    assert not any("public/ticker" in url for url in urls)  # the price now is not the open


def test_an_on_time_sigma_is_never_replaced(tmp_path: Path) -> None:
    # Given the sigma was recorded at 00:00
    sigmas = SigmaStore(tmp_path)
    assert record_sigma(sigmas, "BTC", MIDNIGHT, fake_get())
    on_time = sigmas.read("BTC", MIDNIGHT.date())
    assert on_time is not None and not on_time.late
    before = sigmas.path("BTC", MIDNIGHT.date()).stat().st_mtime_ns
    # When the recorder restarts at 14:04
    clock = Clock(RESTART)
    urls: list[str] = []
    record_walls(
        WallStore(tmp_path), "BTC", RangeRule(), fake_get(urls=urls), clock, clock.sleep, 2,
        sigmas, CandleStore(tmp_path),
    )  # fmt: skip
    # Then the sigma stays as recorded
    assert sigmas.read("BTC", MIDNIGHT.date()) == on_time
    assert sigmas.path("BTC", MIDNIGHT.date()).stat().st_mtime_ns == before
    assert not any("get_tradingview_chart_data" in url for url in urls)


def test_no_open_in_the_store(tmp_path: Path) -> None:
    # Given no 30 s candle at 00:00 (the candle recorder was down too: its first is at 00:01)
    candles = CandleStore(tmp_path)
    candles.write("BTC-PERPETUAL", [bar(MIDNIGHT + timedelta(minutes=1), 44_900)])
    sigmas = SigmaStore(tmp_path)
    urls: list[str] = []
    assert record_sigma(sigmas, "BTC", RESTART, fake_get(urls=urls), candles)
    # Then the open comes from Deribit's 1-minute candle at 00:00 UTC
    found = sigmas.read("BTC", MIDNIGHT.date())
    assert found is not None and found.late and found.open == CHART_OPEN
    chart = [url for url in urls if "get_tradingview_chart_data" in url]
    assert len(chart) == 1
    assert "instrument_name=BTC-PERPETUAL" in chart[0] and "resolution=1" in chart[0]
    assert f"start_timestamp={MIDNIGHT_MS}" in chart[0]
    assert chart[0].startswith("https://www.deribit.com/api/v2/public/")  # mainnet, public


def test_no_open_anywhere_no_sigma(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    def get(url: str) -> Any:
        if "get_tradingview_chart_data" in url:
            return {"result": {"status": "no_data", "ticks": [], "open": []}}
        return fake_get()(url)

    sigmas = SigmaStore(tmp_path)
    with caplog.at_level(logging.WARNING):
        assert record_sigma(sigmas, "BTC", RESTART, get, CandleStore(tmp_path))
    assert sigmas.read("BTC", MIDNIGHT.date()) is None
    assert NO_OPEN in caplog.text


def test_the_late_sigma_is_tried_on_the_first_minute_after_the_grace_window(
    tmp_path: Path,
) -> None:
    payload = two_days()
    no_iv = two_days()
    for raw in no_iv["result"]:
        raw["mark_iv"] = 0
    clock = Clock(MIDNIGHT)

    def get(url: str) -> Any:  # no IV until 00:05, then the chain has its marks again
        chain = no_iv if clock.now < MIDNIGHT + timedelta(minutes=5) else payload
        return fake_get(chain)(url)

    sigmas = SigmaStore(tmp_path)
    record_walls(WallStore(tmp_path), "BTC", RangeRule(), get, clock, clock.sleep, 7, sigmas)
    found = sigmas.read("BTC", MIDNIGHT.date())
    assert found is not None and found.late
    assert found.iv_at == MIDNIGHT + timedelta(minutes=5) and found.open == CHART_OPEN


def test_candle_open_is_the_first_candle_in_the_first_minute() -> None:
    day = MIDNIGHT.date()
    bars = [bar(MIDNIGHT + THIRTY, 2.0), bar(MIDNIGHT - THIRTY, 0.5)]
    assert candle_open(bars, day) == 2.0  # 00:00:00 had no trade, 00:00:30 is the first
    assert candle_open([bar(MIDNIGHT, 1.0), *bars], day) == 1.0
    assert candle_open([bar(MIDNIGHT + timedelta(minutes=1), 3.0)], day) is None


def test_an_old_sigma_row_reads_as_on_time(tmp_path: Path) -> None:
    old_schema = pa.schema(
        [
            ("day", pa.date32()),
            ("time", pa.timestamp("ms", tz="UTC")),
            ("asset", pa.string()),
            ("open", pa.float64()),
            ("strike", pa.float64()),
            ("iv", pa.float64()),
            ("sd", pa.float64()),
        ]
    )
    store = SigmaStore(tmp_path)
    path = store.path("BTC", MIDNIGHT.date())
    path.parent.mkdir(parents=True)
    raw = {"day": MIDNIGHT.date(), "time": MIDNIGHT, "asset": "BTC", "open": 98_000.0}
    raw |= {"strike": 98_000.0, "iv": 0.42, "sd": 2_154.41}
    pq.write_table(pa.Table.from_pylist([raw], schema=old_schema), path)
    assert store.read("BTC", MIDNIGHT.date()) == SigmaRow(
        MIDNIGHT.date(), MIDNIGHT, "BTC", 98_000.0, 98_000.0, 0.42, 2_154.41, False, None
    )


def test_a_late_row_round_trips(tmp_path: Path) -> None:
    store = SigmaStore(tmp_path)
    late = SigmaRow(MIDNIGHT.date(), MIDNIGHT, "BTC", 1.0, 1.0, 0.5, 0.02, True, RESTART)
    store.write(late)
    assert store.read("BTC", MIDNIGHT.date()) == late


THIRTY = timedelta(seconds=30)
