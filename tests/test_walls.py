"""The walls recorder: one row from the fixture chain, one row a minute on disk, one asset."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data.cli import record_walls
from agentic_daytrade_lab.data.gex import StrikeGEX
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import (
    NO_CHAIN,
    snapshot,
    to_option_rows,
    to_strike_rows,
)
from agentic_daytrade_lab.data.zero_dte import ChainRow

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
NOW = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)


def fake_get(urls: list[str] | None = None) -> Any:
    def get(url: str) -> Any:
        if urls is not None:
            urls.append(url)
        return json.loads(FIXTURE.read_text())

    return get


def test_a_row_from_the_fixture() -> None:
    row = snapshot("BTC", NOW, fake_get())
    assert row.expiry == datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
    assert row.reason is None
    assert row.call_wall is not None and row.put_wall is not None
    assert row.call_low == pytest.approx(row.call_wall * (1 - 0.0125))
    assert row.call_high == pytest.approx(row.call_wall * (1 + 0.0125))
    assert row.put_low == pytest.approx(row.put_wall * (1 - 0.0125))
    assert row.put_high == pytest.approx(row.put_wall * (1 + 0.0125))
    assert row.regime is not None


def test_the_wall_is_one_of_the_chain_strikes() -> None:
    chain_strikes = {
        float(r["instrument_name"].split("-")[2]) for r in json.loads(FIXTURE.read_text())["result"]
    }
    row = snapshot("BTC", NOW, fake_get())
    assert row.call_wall in chain_strikes
    assert row.put_wall in chain_strikes


def test_no_chain_gives_a_row_with_a_reason() -> None:
    late = NOW.replace(year=2027)
    row = snapshot("BTC", late, fake_get())
    assert row.reason == NO_CHAIN
    assert row.call_wall is None and row.put_wall is None and row.spot is None
    assert row.time == late


def test_a_failed_fetch_is_raised_not_hidden() -> None:
    def get(url: str) -> Any:
        raise ConnectionError("down")

    with pytest.raises(ConnectionError):
        snapshot("BTC", NOW, get)


def test_the_converters_keep_every_number() -> None:
    chain = ChainRow("BTC-18DEC26-60000-C", NOW, 60000.0, True, 5.0, 1.5, 45000.0)
    option = to_option_rows([chain])[0]
    assert (option.strike, option.is_call, option.open_interest) == (60000.0, True, 5.0)
    assert (option.mark_iv, option.spot, option.expiry) == (1.5, 45000.0, NOW)
    strike = to_strike_rows([StrikeGEX(60000.0, 5.0, 2.0, 10.0, 4.0, 6.0)])[0]
    assert (strike.strike, strike.call_oi, strike.put_oi, strike.gex_signed) == (
        60000.0,
        5.0,
        2.0,
        6.0,
    )


class Clock:
    """A fake clock that moves a minute each time the loop sleeps."""

    def __init__(self) -> None:
        self.now = NOW + timedelta(seconds=17)

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_one_row_per_minute(tmp_path: Path) -> None:
    clock = Clock()
    store = WallStore(tmp_path)
    record_walls(store, "BTC", 1.25, fake_get(), clock, clock.sleep, ticks=3)
    rows = store.read("BTC", NOW.date())
    assert [r.time for r in rows] == [NOW + timedelta(minutes=i) for i in range(3)]
    assert (tmp_path / "walls" / "BTC" / "2026-12-17.parquet").exists()


def test_a_failed_minute_is_skipped_and_the_loop_goes_on(tmp_path: Path) -> None:
    clock = Clock()
    calls = 0

    def flaky(url: str) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ConnectionError("down")
        return json.loads(FIXTURE.read_text())

    store = WallStore(tmp_path)
    record_walls(store, "BTC", 1.25, flaky, clock, clock.sleep, ticks=3)
    times = [r.time for r in store.read("BTC", NOW.date())]
    assert times == [NOW, NOW + timedelta(minutes=2)]


def test_a_retried_minute_is_not_duplicated(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    store.append(snapshot("BTC", NOW, fake_get()))
    store.append(snapshot("BTC", NOW, fake_get()))
    assert len(store.read("BTC", NOW.date())) == 1


def test_a_no_chain_row_round_trips(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    row = snapshot("BTC", NOW.replace(year=2027), fake_get())
    store.append(row)
    assert store.read("BTC", row.time.date()) == [row]


def test_only_the_bots_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_ASSET", "ETH")
    from agentic_daytrade_lab.config import Settings

    urls: list[str] = []
    clock = Clock()
    asset = Settings().asset
    record_walls(WallStore(tmp_path), asset, 1.25, fake_get(urls), clock, clock.sleep, ticks=1)
    assert urls and all("currency=ETH" in url for url in urls)
    assert (tmp_path / "walls" / "ETH" / "2026-12-17.parquet").exists()
    assert not (tmp_path / "walls" / "BTC").exists()
