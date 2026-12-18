"""The 0DTE chain: parsing the recorded Deribit answer, and the request, with no network."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.zero_dte import parse_book_summary, zero_dte_chain

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
NOW = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)


def payload() -> dict:
    return json.loads(FIXTURE.read_text())


def test_the_fixture_is_parsed() -> None:
    expiry, spot, rows = parse_book_summary(payload(), NOW)
    assert expiry == datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
    assert len(rows) == 6
    first = rows[0]
    assert (first.strike, first.is_call, first.open_interest) == (60000, True, 2638.2)
    assert first.mark_iv == pytest.approx(1.5049)
    assert spot == pytest.approx(45126.07)


def test_only_the_nearest_expiry() -> None:
    data = payload()
    later = dict(data["result"][0], instrument_name="BTC-19DEC26-60000-C")
    data["result"] = [later, *data["result"]]
    expiry, _, rows = parse_book_summary(data, NOW)
    assert expiry.day == 18
    assert len(rows) == 6
    assert all("18DEC26" in row.instrument for row in rows)


def test_an_expiry_exactly_at_now_is_not_0dte() -> None:
    """Strictly after `now`: at 08:00 sharp the chain has expired."""
    with pytest.raises(ValueError):
        parse_book_summary(payload(), datetime(2026, 12, 18, 8, 0, tzinfo=UTC))


def test_nothing_after_now_is_an_error() -> None:
    with pytest.raises(ValueError):
        parse_book_summary(payload(), datetime(2027, 1, 1, tzinfo=UTC))


def test_no_network_in_tests() -> None:
    asked: list[str] = []

    def fake_get(url: str) -> dict:
        asked.append(url)
        return payload()

    expiry, _, rows = zero_dte_chain("BTC", NOW, get=fake_get)
    assert len(asked) == 1
    assert "currency=BTC" in asked[0] and "kind=option" in asked[0]
    assert len(rows) == 6 and expiry.day == 18


def test_an_api_error_is_raised() -> None:
    with pytest.raises(RuntimeError):
        zero_dte_chain("BTC", NOW, get=lambda url: {"error": {"code": 1}})


def test_the_asset_setting_defaults_to_btc() -> None:
    assert Settings(_env_file=None).asset == "BTC"
