"""The Settings page's API (#166): `GET`/`PUT`/`DELETE /api/settings/ranges` and the preview.

A wall row of a quiet day (Saturday 2026-12-19) with put wall 46,000 and call wall 47,000, in a
temporary data root; the widths file under it. No Deribit, no Docker.
"""

import json
import os
import stat
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.data.range_widths import active_rule, history_path, settings_path
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.wall_range import RangeRule, half_width_pct, wall_range
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.range_settings import RangeSettingsPage
from tests.test_monitor import Clock, candles, quiet

SATURDAY = datetime(2026, 12, 19, 14, 0, tzinfo=UTC)  # a quiet day
OWN = "http://127.0.0.1:8000"
ENV = RangeRule()  # 0.10 / 0.20 / 0.30 %
DEFAULT = {"quiet": 0.10, "normal": 0.20, "high": 0.30}


def ranked(strike: float, rank: int, pct: float) -> RankedWall:
    return RankedWall(rank, strike, *wall_range(strike, pct))


def wall_row(at: datetime) -> WallRow:
    return WallRow(
        time=at,
        asset="BTC",
        spot=46_500.0,
        expiry=at.replace(hour=8),
        call_wall=47_000.0,
        put_wall=46_000.0,
        call_low=46_953.0,
        call_high=47_047.0,
        put_low=45_954.0,
        put_high=46_046.0,
        flip=46_200.0,
        regime="positive",
        score=1.0,
        call_walls=[ranked(47_000, 1, 0.10), ranked(48_000, 2, 0.10)],
        put_walls=[ranked(46_000, 1, 0.10), ranked(45_000, 2, 0.10), ranked(44_000, 3, 0.10)],
        day_type="quiet",
        half_width_pct=0.10,
        call_half_width_pct=0.10,
        put_half_width_pct=0.10,
    )


@pytest.fixture(autouse=True)
def no_settings_dir(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("ADL_SETTINGS_DIR", raising=False)
    yield


@pytest.fixture
def root(tmp_path: Path) -> Path:
    WallStore(tmp_path).append(wall_row(SATURDAY.replace(minute=59, hour=13)))
    return tmp_path


def client_for(root: Path, static: Path | None = None) -> TestClient:
    market = Market("BTC", candles(20, end=SATURDAY), started=SATURDAY)
    manual = ManualPage(Channel(root / "bot", "BTC"), "BTC")
    service = MarketService(market, quiet, clock=Clock(SATURDAY), manual=manual)
    page = RangeSettingsPage(root, "BTC", ENV)
    client = TestClient(create_app(service, static_dir=static, ranges=page), base_url=OWN)
    # #382: the writes sit behind the monitor's guard; send the page's own token and Origin
    token = client.get("/api/manual/session").json()["token"]
    client.headers.update({"Origin": OWN, "X-ADL-Token": token})
    return client


def body(call: dict[str, float] | None = None, put: dict[str, float] | None = None) -> Any:
    return {"call": call or DEFAULT, "put": put or DEFAULT}


def ranges_of(preview: Any, side: str) -> list[tuple[int, float, float]]:
    return [(r["rank"], r["low"], r["high"]) for r in preview["ranges"] if r["side"] == side]


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_change_the_put_range_width_from_the_page(root: Path) -> None:
    """Given a quiet day and put wall 46,000, when the owner sets put quiet to 0.15 % and saves,
    then the next minute's put range is 45,931-46,069 and the call ranges keep 0.10 %."""
    with client_for(root) as client:
        before = client.get("/api/settings/ranges").json()
        assert before["source"] == "env" and before["writable"] is True
        assert before["active"] == body() and before["defaults"] == body()
        assert before["preview"]["day_type"] == "quiet"

        put_quiet = {**DEFAULT, "quiet": 0.15}
        saved = client.put("/api/settings/ranges", json=body(put=put_quiet))
        assert saved.status_code == 200, saved.text
        view = saved.json()
    assert view["source"] == "file" and view["by"] == "Settings page"
    assert view["changed_at"] == "2026-12-19T14:00:00.000Z"
    assert view["active"] == body(put=put_quiet)
    preview = view["preview"]
    assert (preview["call_pct"], preview["put_pct"]) == (0.10, 0.15)
    assert ranges_of(preview, "put")[0] == (1, 45_931.0, 46_069.0)
    assert ranges_of(preview, "call")[0] == (1, 46_953.0, 47_047.0)
    [change] = view["history"]
    assert (change["old_source"], change["new_source"], change["by"]) == (
        "env",
        "file",
        "Settings page",
    )
    assert change["old"] == body() and change["new"] == body(put=put_quiet)

    # what the walls recorder reads at its next minute
    rule = active_rule(root, ENV)
    day = SATURDAY.date()
    assert wall_range(46_000, half_width_pct(day, rule.for_side("put"))) == pytest.approx(
        (45_931.0, 46_069.0)
    )
    assert half_width_pct(day, rule.for_side("call")) == 0.10


def test_a_bad_value_is_refused_and_nothing_is_written(root: Path) -> None:
    """When the owner enters call normal 3 %, then the page says "at most 2 %" and nothing is
    written."""
    bad = body(call={**DEFAULT, "normal": 3.0})
    with client_for(root) as client:
        preview = client.post("/api/settings/ranges/preview", json=bad).json()
        refused = client.put("/api/settings/ranges", json=bad)
        after = client.get("/api/settings/ranges").json()
    [problem] = preview["problems"]
    assert (problem["side"], problem["field"]) == ("call", "normal")
    assert "at most 2 %" in problem["message"]
    assert preview["call_pct"] is None and ranges_of(preview, "call") == []
    assert ranges_of(preview, "put")  # the valid side still previews
    assert refused.status_code == 422
    detail = refused.json()["detail"]
    assert "call normal 3 % is not above 0 and at most 2 %" in detail["message"]
    assert [p["field"] for p in detail["problems"]] == ["normal"]
    assert not settings_path(root).exists() and not history_path(root).exists()
    assert after["source"] == "env" and after["history"] == []


def test_the_old_file_still_works(root: Path) -> None:
    """Given a file {"quiet": 0.1, "normal": 0.2, "high": 0.3}, then both sides use those."""
    path = settings_path(root)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"quiet": 0.12, "normal": 0.2, "high": 0.3}))
    with client_for(root) as client:
        view = client.get("/api/settings/ranges").json()
    assert view["source"] == "file"
    assert (
        view["active"]["call"]
        == view["active"]["put"]
        == {"quiet": 0.12, "normal": 0.2, "high": 0.3}
    )
    assert (view["preview"]["call_pct"], view["preview"]["put_pct"]) == (0.12, 0.12)
    assert (view["changed_at"], view["by"]) == (None, None)  # the old file did not say


def test_the_preview_before_saving(root: Path) -> None:
    """When the owner types a value, then the page shows the ranges it would give before saving:
    every ranked wall, beside the range its row recorded; nothing is written."""
    with client_for(root) as client:
        response = client.post(
            "/api/settings/ranges/preview", json=body(put={**DEFAULT, "quiet": 0.15})
        )
    assert response.status_code == 200
    preview = response.json()
    assert preview["day"] == "2026-12-19" and preview["day_type"] == "quiet"
    assert preview["walls_at"] == "2026-12-19T13:59:00.000Z"
    assert ranges_of(preview, "put") == [
        (1, 45_931.0, 46_069.0),
        (2, 44_932.5, 45_067.5),
        (3, 43_934.0, 44_066.0),
    ]
    first = next(r for r in preview["ranges"] if r["side"] == "put")
    assert (first["recorded_low"], first["recorded_high"]) == pytest.approx((45_954.0, 46_046.0))
    assert first["changed"] is True
    assert not any(r["changed"] for r in preview["ranges"] if r["side"] == "call")  # 0.10 kept
    assert len(ranges_of(preview, "call")) == 2
    assert not settings_path(root).exists()


# --- only these widths, and only where it may write -------------------------------------------


@pytest.mark.parametrize(
    "sent",
    [
        {**body(), "path": "/app/data/walls"},
        {"call": {**DEFAULT, "extra": 1}, "put": DEFAULT},
        {"call": DEFAULT},
        {"call": {**DEFAULT, "quiet": "wide"}, "put": DEFAULT},
        {"quiet": 0.1, "normal": 0.2, "high": 0.3},
    ],
)
def test_put_accepts_only_the_widths(root: Path, sent: Any) -> None:
    with client_for(root) as client:
        assert client.put("/api/settings/ranges", json=sent).status_code == 422
    assert not settings_path(root).exists()


def test_reset_to_defaults(root: Path) -> None:
    with client_for(root) as client:
        client.put("/api/settings/ranges", json=body(put={**DEFAULT, "quiet": 0.15}))
        view = client.delete("/api/settings/ranges").json()
    assert view["source"] == "env" and view["active"] == body()
    assert not settings_path(root).exists()
    assert [c["new_source"] for c in view["history"]] == ["env", "file"]  # newest first


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
def test_a_read_only_settings_folder_refuses_to_save(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The monitor without its settings mount: the page shows the values and cannot save."""
    folder = tmp_path / "settings-ro"
    folder.mkdir()
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    monkeypatch.setenv("ADL_SETTINGS_DIR", str(folder))
    try:
        with client_for(root) as client:
            assert client.get("/api/settings/ranges").json()["writable"] is False
            refused = client.put("/api/settings/ranges", json=body())
        assert refused.status_code == 409 and "nothing was written" in refused.text
        assert list(folder.iterdir()) == []
    finally:
        folder.chmod(stat.S_IRWXU)


def test_no_wall_row_today_gives_no_ranges(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        preview = client.get("/api/settings/ranges").json()["preview"]
    assert preview["walls_at"] is None and preview["ranges"] == []
    assert preview["call_pct"] == 0.10


def test_the_settings_route_serves_the_page(root: Path, tmp_path: Path) -> None:
    """`/settings` is a client-side route: a reload or a link there gets `index.html`."""
    static = tmp_path / "dist"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>monitor</title>")
    with client_for(root, static) as client:
        response = client.get("/settings")
        assert response.status_code == 200 and "monitor" in response.text
        assert client.get("/api/settings/ranges").status_code == 200
