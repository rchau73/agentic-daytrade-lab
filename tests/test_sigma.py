"""Story #85: the day's sigma from the 0DTE ATM IV, recorded once a day at 00:00 UTC."""

import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.cli import record_sigma, record_walls
from agentic_daytrade_lab.data.sigma import (
    MISSED_OPEN,
    NO_ATM_IV,
    NO_CHAIN,
    atm_iv,
    day_sigma,
    sigma_at,
)
from agentic_daytrade_lab.data.store import SigmaStore, WallStore
from agentic_daytrade_lab.data.wall_range import RangeRule
from agentic_daytrade_lab.data.zero_dte import ChainRow

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
MIDNIGHT = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
PERP = 45_200.0


def fake_get(chain: dict[str, Any] | None = None, urls: list[str] | None = None) -> Any:
    """The fixture chain (or `chain`) for the book summary, `PERP` for the perpetual's ticker."""

    def get(url: str) -> Any:
        if urls is not None:
            urls.append(url)
        if "public/ticker" in url:
            return {"result": {"last_price": PERP}}
        return chain if chain is not None else json.loads(FIXTURE.read_text())

    return get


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


def test_too_late_for_the_open_no_sigma(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    urls: list[str] = []
    store = SigmaStore(tmp_path)
    with caplog.at_level(logging.WARNING):
        record_sigma(store, "BTC", MIDNIGHT + timedelta(hours=14), fake_get(urls=urls))
    assert store.read("BTC", MIDNIGHT.date()) is None
    assert MISSED_OPEN in caplog.text and not urls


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
    assert found is not None and found.time == MIDNIGHT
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
