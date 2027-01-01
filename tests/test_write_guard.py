"""The monitor's write guard covers the test-mode switch and the cases (#370).

The X-ADL-Token / Origin guard (`monitor/manual.py` `GUARDED`) stood in front of `/api/manual/`,
`/api/bot/` and `/api/flow-labels` only. A page in the owner's browser could post to
`POST /api/settings/trading-mode` (whether bot trades count) and to the cases cross-origin.
Each route: 403 without the token, with a made-up one or with a foreign Origin, and nothing
changes; 2xx with the page's own; the GETs need nothing. No network: `TestClient`, `tmp_path`.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.bot.trading_mode import read_mode
from agentic_daytrade_lab.data.range_widths import settings_path
from agentic_daytrade_lab.data.wall_range import RangeRule
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.case_store import CaseStore, cases_dir
from agentic_daytrade_lab.monitor.cases import CasesPage
from agentic_daytrade_lab.monitor.manual import GUARDED, ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.range_settings import RangeSettingsPage
from tests.test_cases import GHERKIN
from tests.test_cases import NOW as CASES_NOW
from tests.test_monitor import Clock, candles, quiet

OWN = "http://127.0.0.1:8000"
MODE = "/api/settings/trading-mode"
REFUSED = [
    {"Origin": OWN},  # no token
    {"Origin": OWN, "X-ADL-Token": "made-up"},
    {"Origin": "https://evil.example", "X-ADL-Token": "TOKEN"},  # the Gherkin's foreign page
    {"X-ADL-Token": "TOKEN"},  # no Origin
]


def monitor(tmp_path: Path, now: datetime) -> tuple[TestClient, dict[str, str]]:
    market = Market("BTC", candles(20, end=now), started=now)
    manual = ManualPage(Channel(tmp_path / "bot", "BTC"), "BTC")
    service = MarketService(market, quiet, clock=Clock(now), manual=manual)
    cases = CasesPage(CaseStore(cases_dir(tmp_path)), "BTC")
    ranges = RangeSettingsPage(tmp_path, "BTC", RangeRule())
    app = create_app(service, cases=cases, settings_root=tmp_path, ranges=ranges)
    client = TestClient(app, base_url=OWN)
    token = client.get("/api/manual/session").json()["token"]
    return client, {"Origin": OWN, "X-ADL-Token": token}


def headers_for(refused: dict[str, str], good: dict[str, str]) -> dict[str, str]:
    return {k: good["X-ADL-Token"] if v == "TOKEN" else v for k, v in refused.items()}


def test_both_routes_are_guarded() -> None:
    assert MODE.startswith(GUARDED) and "/api/cases".startswith(GUARDED)
    assert "/api/cases/c-1".startswith(GUARDED)
    assert "/api/settings/ranges".startswith(GUARDED)  # #382
    assert "/api/settings/ranges/preview".startswith(GUARDED)


RANGES = "/api/settings/ranges"
WIDTHS = {
    "call": {"quiet": 0.10, "normal": 0.20, "high": 0.30},
    "put": {"quiet": 0.15, "normal": 0.20, "high": 0.30},
}


def range_writes(client: TestClient, headers: dict[str, str]) -> list[Any]:
    return [
        client.put(RANGES, headers=headers, json=WIDTHS),
        client.post(f"{RANGES}/preview", headers=headers, json=WIDTHS),
        client.delete(RANGES, headers=headers),
    ]


@pytest.mark.parametrize("refused", REFUSED)
def test_a_foreign_page_cannot_change_the_wall_ranges(
    tmp_path: Path, refused: dict[str, str]
) -> None:
    """Given a request to PUT /api/settings/ranges with Origin https://evil.example and no
    token, then it is refused with 403 and the ranges file is unchanged."""
    client, good = monitor(tmp_path, datetime(2026, 12, 18, 12, 0, tzinfo=UTC))
    for answer in range_writes(client, headers_for(refused, good)):
        assert answer.status_code == 403, answer.text
    assert not settings_path(tmp_path).exists()  # nothing written
    assert client.get(RANGES).status_code == 200  # the GET needs no token
    saved = client.put(RANGES, headers=good, json=WIDTHS)
    assert saved.status_code == 200, saved.text
    assert settings_path(tmp_path).exists()
    assert client.post(f"{RANGES}/preview", headers=good, json=WIDTHS).status_code == 200
    assert client.delete(RANGES, headers=good).status_code == 200
    assert not settings_path(tmp_path).exists()


@pytest.mark.parametrize("refused", REFUSED)
def test_a_foreign_page_cannot_change_the_trading_mode(
    tmp_path: Path, refused: dict[str, str]
) -> None:
    """Given a request to POST /api/settings/trading-mode with Origin https://evil.example and
    no token, then it is refused with 403 and the mode is unchanged."""
    client, good = monitor(tmp_path, datetime(2026, 12, 18, 12, 0, tzinfo=UTC))
    answer = client.post(MODE, headers=headers_for(refused, good), json={"mode": "test"})
    assert answer.status_code == 403, answer.text
    assert read_mode(tmp_path).mode == "counted" and read_mode(tmp_path).source == "default"
    assert client.get(MODE).json()["mode"] == "counted"  # the GET needs no token
    saved = client.post(MODE, headers=good, json={"mode": "test"})
    assert saved.status_code == 200, saved.text
    assert read_mode(tmp_path).mode == "test"


def case_writes(client: TestClient, headers: dict[str, str], case_id: str) -> list[Any]:
    return [
        client.post("/api/cases", headers=headers, json=GHERKIN),
        client.put(f"/api/cases/{case_id}", headers=headers, json={**GHERKIN, "note": "x"}),
        client.delete(f"/api/cases/{case_id}", headers=headers),
    ]


@pytest.mark.parametrize("refused", REFUSED)
def test_a_foreign_page_cannot_write_the_cases(tmp_path: Path, refused: dict[str, str]) -> None:
    client, good = monitor(tmp_path, CASES_NOW)
    saved = client.post("/api/cases", headers=good, json=GHERKIN)
    assert saved.status_code == 201, saved.text
    case_id = saved.json()["id"]
    before = (tmp_path / "cases" / "cases.json").read_bytes()
    for answer in case_writes(client, headers_for(refused, good), case_id):
        assert answer.status_code == 403, answer.text
    assert (tmp_path / "cases" / "cases.json").read_bytes() == before  # nothing written
    assert [c["id"] for c in client.get("/api/cases").json()["cases"]] == [case_id]
    changed = client.put(f"/api/cases/{case_id}", headers=good, json={**GHERKIN, "note": "y"})
    assert changed.status_code == 200 and changed.json()["note"] == "y"
    assert client.delete(f"/api/cases/{case_id}", headers=good).status_code == 204


def test_a_dns_rebinding_name_is_refused_even_with_a_token(tmp_path: Path) -> None:
    client, good = monitor(tmp_path, datetime(2026, 12, 18, 12, 0, tzinfo=UTC))
    rebinding = TestClient(client.app, base_url="http://evil.example:8000")
    evil = {"Origin": "http://evil.example:8000", "X-ADL-Token": good["X-ADL-Token"]}
    assert rebinding.post(MODE, headers=evil, json={"mode": "test"}).status_code == 403
    assert rebinding.post("/api/cases", headers=evil, json=GHERKIN).status_code == 403
    assert read_mode(tmp_path).mode == "counted"


def test_no_cases_or_mode_routes_without_the_guard(tmp_path: Path) -> None:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    service = MarketService(Market("BTC", candles(20, end=now), started=now), quiet)
    with pytest.raises(ValueError, match="guard"):
        create_app(service, settings_root=tmp_path)
    with pytest.raises(ValueError, match="guard"):
        create_app(service, cases=CasesPage(CaseStore(cases_dir(tmp_path)), "BTC"))
