"""The walls and the day's sigma on the monitor (#28): `walls` and `sigma` on `WS /ws/market`,
and `GET /api/walls`. Read from the recorders' stores in a temporary folder; no network.
"""

import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import SigmaStore, WallStore
from agentic_daytrade_lab.data.walls import NO_CHAIN, RankedWall, WallRow
from agentic_daytrade_lab.monitor.app import MarketService, Settings, create_app
from agentic_daytrade_lab.monitor.levels import Levels
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import iso_ms
from tests.test_monitor import Clock, candles, quiet, receive_until

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FAST = Settings(publish_every=0.02, freshness_every=0.1, levels_every=0.05)


def wall_row(
    at: datetime, put: float = 40_000.0, call: float = 44_000.0, flip: float | None = 42_000.0
) -> WallRow:
    """A row with the main walls at `put` and `call` (ranges ±500) and two lesser walls a side."""

    def side(main: float, step: float) -> list[RankedWall]:
        return [
            RankedWall(
                rank,
                strike := main + (rank - 1) * step,
                strike - 500,
                strike + 500,
                gex=277_373_204.0 / rank,
                oi=2_140.0 / rank,
            )
            for rank in (1, 2, 3)
        ]

    ranked = {"put": side(put, -1_000), "call": side(call, 1_000)}
    return WallRow(
        time=at,
        asset="BTC",
        spot=42_100.0,
        expiry=datetime(2026, 12, 19, 8, tzinfo=UTC),
        call_wall=call,
        put_wall=put,
        call_low=call - 500,
        call_high=call + 500,
        put_low=put - 500,
        put_high=put + 500,
        flip=flip,
        regime=POSITIVE,
        score=1.0,
        call_walls=ranked["call"],
        put_walls=ranked["put"],
    )


def sigma_row(day: date) -> SigmaRow:
    return SigmaRow(
        day=day,
        time=datetime(day.year, day.month, day.day, tzinfo=UTC),
        asset="BTC",
        open=100_000.0,
        strike=100_000.0,
        iv=0.4,
        sd=2_000.0,
    )


def client_for(root: Path, clock: Clock) -> TestClient:
    market = Market("BTC", candles(40), started=clock())
    service = MarketService(market, quiet, clock=clock, settings=FAST, levels=Levels(root, "BTC"))
    return TestClient(create_app(service))


def first_of(ws: Any, kind: str) -> dict[str, Any]:
    return receive_until(ws, lambda m: m["type"] == kind)[-1]


def test_a_wall_range_on_the_chart(tmp_path: Path) -> None:
    """Scenario: a wall range on the chart. Given a put wall at 40,000 with the range
    39,500-40,500, then the page is sent that wall and its range (the chart draws the band from
    39,500 to 40,500, its dotted edges and the yellow dotted line at 40,000: see the frontend)."""
    WallStore(tmp_path).append(wall_row(T0 - timedelta(minutes=1)))
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        message = first_of(ws, "walls")
    data = message["data"]
    assert message["v"] == 1 and message["asset"] == "BTC"
    assert data["put"][0] == {
        "rank": 1,
        "wall": 40_000.0,
        "low": 39_500.0,
        "high": 40_500.0,
        "oi": 2_140.0,
        "gex": 277_373_204.0,
    }
    assert [w["rank"] for w in data["put"]] == [1, 2, 3]
    assert [w["wall"] for w in data["call"]] == [44_000.0, 45_000.0, 46_000.0]
    assert data["computed_at"] == iso_ms(T0 - timedelta(minutes=1))
    assert data["regime"] == "positive" and data["flip"] == 42_000.0
    assert data["expiry"] == "2026-12-19T08:00:00.000Z"


def test_walls_move(tmp_path: Path) -> None:
    """Scenario: walls move. When the walls are recomputed, then the new walls reach the page
    within 1 second, and the old ones stay in the history at their time."""
    store = WallStore(tmp_path)
    store.append(wall_row(T0 - timedelta(minutes=1)))
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        assert first_of(ws, "walls")["data"]["put"][0]["wall"] == 40_000.0
        written = time.monotonic()
        store.append(wall_row(T0, put=41_000.0))  # the recorder's next minute
        moved = receive_until(
            ws, lambda m: m["type"] == "walls" and m["data"]["put"][0]["wall"] == 41_000.0
        )[-1]
        assert time.monotonic() - written < 1.0
        assert moved["data"]["computed_at"] == iso_ms(T0)
        history = client.get("/api/walls").json()
    assert history["asset"] == "BTC"
    assert [(w["computed_at"], w["put"][0]["wall"]) for w in history["walls"]] == [
        (iso_ms(T0 - timedelta(minutes=1)), 40_000.0),
        (iso_ms(T0), 41_000.0),
    ]


def test_get_walls_returns_the_window_across_days(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    for minutes in (-24 * 60 - 1, -30, -1, 0):
        store.append(wall_row(T0 + timedelta(minutes=minutes)))
    with client_for(tmp_path, Clock(T0)) as client:
        default = client.get("/api/walls").json()["walls"]
        window = client.get(
            "/api/walls", params={"from": "2026-12-17T11:00:00Z", "to": "2026-12-18T11:59:00Z"}
        ).json()["walls"]
    assert [w["computed_at"][11:16] for w in default] == ["11:30", "11:59", "12:00"]
    assert [w["computed_at"] for w in window] == [
        "2026-12-17T11:59:00.000Z",
        "2026-12-18T11:30:00.000Z",
    ]


def test_no_walls_yet(tmp_path: Path) -> None:
    """State "No walls yet": nothing recorded, or a minute with no 0DTE chain, sends empty
    lists (the page shows no walls, ranges or flip, and the banner)."""
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        data = first_of(ws, "walls")["data"]
        assert data["put"] == [] and data["call"] == []
        assert data["regime"] is None and data["flip"] is None and data["expiry"] is None
        assert client.get("/api/walls").json()["walls"] == []

    no_chain = WallRow(T0, "BTC", *([None] * 11), reason=NO_CHAIN)  # type: ignore[arg-type]
    WallStore(tmp_path).append(no_chain)
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        data = first_of(ws, "walls")["data"]
        assert data["put"] == [] and data["call"] == [] and data["regime"] is None
        assert data["computed_at"] == iso_ms(T0)


def test_no_sigma_today(tmp_path: Path) -> None:
    """State "No sigma today": a day with no sigma recorded sends `data: null`; yesterday's sigma is
    never shown today."""
    SigmaStore(tmp_path).write(sigma_row(T0.date() - timedelta(days=1)))
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        assert first_of(ws, "sigma")["data"] is None


def test_the_days_sigma_is_sent_on_connect_and_when_written(tmp_path: Path) -> None:
    clock = Clock(T0)
    with client_for(tmp_path, clock) as client, client.websocket_connect("/ws/market") as ws:
        assert first_of(ws, "sigma")["data"] is None
        SigmaStore(tmp_path).write(sigma_row(T0.date()))
        data = first_of(ws, "sigma")["data"]
    assert data == {
        "day": "2026-12-18",
        "open": 100_000.0,
        "iv": 0.4,
        "sd": 2_000.0,
        "levels": {"-2": 96_000.0, "-1": 98_000.0, "0": 100_000.0, "1": 102_000.0, "2": 104_000.0},
        "open_pct": {  # #157: the open ±0.5…2 %, computed on the server
            "+2.0": 102_000.0,
            "+1.5": 101_500.0,
            "+1.0": 101_000.0,
            "+0.5": 100_500.0,
            "-0.5": 99_500.0,
            "-1.0": 99_000.0,
            "-1.5": 98_500.0,
            "-2.0": 98_000.0,
        },
        "late": False,
        "iv_at": None,  # a row recorded before #119
    }


def test_a_late_sigma_is_sent_with_the_time_of_its_iv(tmp_path: Path) -> None:
    """#119: the `sigma` message says the IV was taken at 14:04 UTC, not at the open."""
    iv_at = datetime(2026, 12, 18, 14, 4, tzinfo=UTC)
    late = SigmaRow(**{**sigma_row(T0.date()).__dict__, "late": True, "iv_at": iv_at})
    SigmaStore(tmp_path).write(late)
    with client_for(tmp_path, Clock(T0)) as client, client.websocket_connect("/ws/market") as ws:
        data = first_of(ws, "sigma")["data"]
    assert data["late"] is True
    assert data["iv_at"] == "2026-12-18T14:04:00.000Z"
    assert data["open"] == 100_000.0 and data["levels"]["1"] == 102_000.0


def test_levels_send_only_what_changed(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    store.append(wall_row(T0 - timedelta(minutes=1)))
    SigmaStore(tmp_path).write(sigma_row(T0.date()))
    levels = Levels(tmp_path, "BTC")
    assert [m.type for m in levels.refresh(T0)] == ["walls", "sigma"]
    assert levels.refresh(T0) == []
    row = wall_row(T0, flip=None)
    store.append(WallRow(**{**row.__dict__, "regime": NEGATIVE}))
    (changed,) = levels.refresh(T0)
    assert changed.type == "walls"
    assert changed.data.regime == "negative" and changed.data.flip is None  # type: ignore[union-attr]
    # the next day: yesterday's walls stay the latest until today's first row; no sigma yet
    tomorrow = T0 + timedelta(days=1)
    assert [(m.type, m.data) for m in levels.refresh(tomorrow)] == [("sigma", None)]
