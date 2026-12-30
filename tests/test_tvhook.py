"""The TradingView webhook receiver (ADR 0010): what an alert must hold, and the store."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data import tvhook
from agentic_daytrade_lab.data.tvbars import Refused, TvBar, TvStore, parse_alert

TOKEN = "t" * 40
NOW = datetime(2026, 12, 28, 14, 7, 3, tzinfo=UTC)
BAR = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)


def alert(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "token": TOKEN, "symbol": "TVC:US10Y", "interval": "5",
        "t": int(BAR.timestamp() * 1000), "o": 4.301, "h": 4.305, "l": 4.299, "c": 4.303,
    }  # fmt: skip
    body.update(changes)
    return body


def test_an_etf_alert_carries_its_volume() -> None:
    etf = alert(symbol="NASDAQ:IBIT", o=52.1, h=52.3, l=52.0, c=52.2, v=1_234_567)
    bar = parse_alert(etf, TOKEN, NOW)
    assert isinstance(bar, TvBar) and (bar.symbol, bar.volume) == ("IBIT", 1_234_567.0)
    assert parse_alert(dict(etf, symbol="CBOE:FBTC"), TOKEN, NOW).symbol == "FBTC"  # type: ignore[union-attr]
    missing = parse_alert(dict(etf, v=None), TOKEN, NOW)
    assert isinstance(missing, Refused) and "no volume" in missing.reason
    negative = parse_alert(dict(etf, v=-5), TOKEN, NOW)
    assert isinstance(negative, Refused) and ">= 0" in negative.reason
    assert parse_alert(alert(v=None), TOKEN, NOW).volume is None  # type: ignore[union-attr]  # an index


def test_a_good_alert_is_its_bar() -> None:
    bar = parse_alert(alert(), TOKEN, NOW)
    assert bar == TvBar("US10Y", BAR, 4.301, 4.305, 4.299, 4.303, NOW)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"token": "x" * 40}, "bad token"),
        ({"token": None}, "bad token"),
        ({"symbol": "NASDAQ:AAPL"}, "symbol not accepted"),
        ({"interval": "1"}, "not 5 minutes"),
        ({"c": "nan"}, "not a positive number"),
        ({"l": 0}, "not a positive number"),
        ({"h": 4.302}, "high/low"),
        ({"t": int((BAR + timedelta(minutes=1)).timestamp() * 1000)}, "not a 5-minute bar open"),
        ({"t": int((BAR + timedelta(minutes=10)).timestamp() * 1000)}, "in the future"),
        ({"t": int((BAR - timedelta(days=4)).timestamp() * 1000)}, "too old"),
        ({"t": True}, "no bar time"),
    ],
)
def test_a_bad_alert_is_refused_with_its_reason(changes: dict[str, Any], reason: str) -> None:
    result = parse_alert(alert(**changes), TOKEN, NOW)
    assert isinstance(result, Refused) and reason in result.reason
    assert TOKEN not in result.reason


def test_the_store_keeps_one_bar_per_open_and_the_latest(tmp_path: Path) -> None:
    store = TvStore(tmp_path)
    first = TvBar("US10Y", BAR, 4.301, 4.305, 4.299, 4.303, NOW)
    retry = TvBar("US10Y", BAR, 4.301, 4.306, 4.299, 4.304, NOW + timedelta(seconds=9))
    later = TvBar("US10Y", BAR + timedelta(minutes=5), 4.304, 4.31, 4.3, 4.309, NOW)
    etf = TvBar("IBIT", BAR, 52.1, 52.3, 52.0, 52.2, NOW, 1_234_567.0)
    store.add(etf)
    assert [b.volume for b in store.read_day("IBIT", BAR.date())] == [1_234_567.0]
    store.add(later)
    store.add(first)
    store.add(retry)  # a retry of the same bar replaces it
    assert [b.close for b in store.read_day("US10Y", BAR.date())] == [4.304, 4.309]
    assert [b.volume for b in store.read_day("US10Y", BAR.date())] == [None, None]
    assert store.path("US10Y", BAR.date()) == tmp_path / "tv/US10Y/date=2026-12-28.parquet"
    assert (
        store.latest()["US10Y"]["start"] == later.start.isoformat()
    )  # an older bar never rolls it back


def test_the_receiver_stores_good_alerts_and_refuses_the_rest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = TvStore(tmp_path)
    client = TestClient(tvhook.make_app(store, TOKEN, clock=lambda: NOW))
    assert client.post("/tv", json=alert()).status_code == 204
    assert client.post("/tv", json=alert(token="y" * 40)).status_code == 400
    assert client.post("/tv", content=b"{not json").status_code == 400
    assert client.post("/tv", content=b"x" * 5000).status_code == 413
    assert client.get("/healthz").text == "ok"
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    assert [b.symbol for b in store.read_day("US10Y", BAR.date())] == ["US10Y"]
    assert TOKEN not in caplog.text and "y" * 40 not in caplog.text


def test_a_short_token_does_not_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="at least"):
        tvhook.make_app(TvStore(tmp_path), "short")
    monkeypatch.setenv(tvhook.TOKEN_ENV, "short")
    assert tvhook.main(["--root", str(tmp_path)]) == 2


def test_the_nasdaq_futures_alert_is_accepted_with_or_without_volume() -> None:
    # The owner, 2026-12-30: CME_MINI:NQ1! for the Nasdaq's 5-minute trend (insight 6.2)
    nq = alert(symbol="CME_MINI:NQ1!", o=21_450.25, h=21_462.0, l=21_441.5, c=21_455.75, v=3_210)
    bar = parse_alert(nq, TOKEN, NOW)
    assert isinstance(bar, TvBar) and (bar.symbol, bar.volume) == ("NQ1", 3_210.0)
    assert isinstance(parse_alert(dict(nq, v=None), TOKEN, NOW), TvBar)  # volume optional
    delayed = parse_alert(dict(nq, symbol="CME_MINI_DL:NQ1!"), TOKEN, NOW)  # no CME real-time plan
    assert isinstance(delayed, TvBar) and delayed.symbol == "NQ1"
    other = parse_alert(dict(nq, symbol="CME_MINI:ES1!"), TOKEN, NOW)
    assert isinstance(other, Refused) and "not accepted" in other.reason
