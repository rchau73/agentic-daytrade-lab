"""The owner's flow labels (#326): the endpoints behind the manual desk's guard, the day files,
the bounded reads and the research table. No network: `TestClient`, `tmp_path`, fixed times."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.flow_labels import (
    FLOW_LABEL_DAYS,
    FLOW_LABELS_DIR_ENV,
    FlowLabelStore,
    flow_labels_dir,
)
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.research import cli as research_cli
from agentic_daytrade_lab.research import flow_labels as research
from tests.test_monitor import Clock, candles, quiet

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
T = datetime(2026, 12, 27, 9, 22, 33, tzinfo=UTC)  # 06:22:33 BRT
OWN = {"Origin": "http://127.0.0.1:8000"}
BODY = {
    "trade": "5994544",
    "direction": "sell",
    "t": "2026-12-27T09:22:33.000Z",
    "label": "absorption_against",
    "note": "sellers hit, price up",
}
WINDOW = {"trade": "5994544", "from": "2026-12-27T08:00:00Z", "to": "2026-12-27T10:30:00Z"}


def monitor(tmp_path: Path) -> tuple[TestClient, FlowLabelStore, dict[str, str]]:
    market = Market("BTC", candles(20, end=NOW), started=NOW)
    page = ManualPage(Channel(tmp_path, "BTC"), "BTC")
    service = MarketService(market, quiet, clock=Clock(NOW), manual=page)
    store = FlowLabelStore(tmp_path / "labels", "BTC")
    client = TestClient(create_app(service, flow_labels=store), base_url="http://127.0.0.1:8000")
    token = client.get("/api/manual/session").json()["token"]
    return client, store, {**OWN, "X-ADL-Token": token}


def test_label_a_moment_and_read_it_back(tmp_path: Path) -> None:
    """Given trade 5994544 paused at 06:22:33 BRT, when I label it "absorption against" with a
    note, then reloading the review shows it again."""
    client, store, headers = monitor(tmp_path)
    answer = client.post("/api/flow-labels", headers=headers, json=BODY)
    assert answer.status_code == 200, answer.text
    saved = answer.json()
    assert saved["id"].startswith("20261227-")
    assert (saved["t"], saved["created_at"]) == (
        "2026-12-27T09:22:33.000Z",
        "2026-12-27T12:00:00.000Z",
    )
    [line] = store.path(date(2026, 12, 27)).read_text().splitlines()
    assert json.loads(line)["note"] == "sellers hit, price up"
    listed = client.get("/api/flow-labels", params=WINDOW).json()
    assert [x["id"] for x in listed["labels"]] == [saved["id"]]
    assert listed["days_read"] == ["2026-12-27"] and listed["writable"]
    # another trade's labels are not listed
    other = client.get("/api/flow-labels", params={**WINDOW, "trade": "1"}).json()
    assert other["labels"] == []


def test_edit_and_delete(tmp_path: Path) -> None:
    client, store, headers = monitor(tmp_path)
    saved = client.post("/api/flow-labels", headers=headers, json=BODY).json()
    edit = {**BODY, "id": saved["id"], "label": "spike_hold", "note": "only a spike"}
    changed = client.post("/api/flow-labels", headers=headers, json=edit).json()
    assert (changed["id"], changed["label"], changed["note"]) == (
        saved["id"],
        "spike_hold",
        "only a spike",
    )
    assert changed["created_at"] == saved["created_at"] and changed["t"] == saved["t"]
    assert len(store.day(date(2026, 12, 27))) == 1
    # an edit cannot move the label to another day, nor name a label that is not there
    moved = {**edit, "t": "2026-12-26T09:00:00Z"}
    assert client.post("/api/flow-labels", headers=headers, json=moved).status_code == 409
    missing = {**edit, "id": "20261227-000000000000"}
    assert client.post("/api/flow-labels", headers=headers, json=missing).status_code == 404
    gone = client.delete(f"/api/flow-labels/{saved['id']}", headers=headers)
    assert gone.status_code == 204
    assert client.get("/api/flow-labels", params=WINDOW).json()["labels"] == []
    assert client.delete(f"/api/flow-labels/{saved['id']}", headers=headers).status_code == 404


@pytest.mark.parametrize(
    "headers",
    [
        OWN,  # no token
        {**OWN, "X-ADL-Token": "made-up"},
        {"Origin": "https://evil.example", "X-ADL-Token": "TOKEN"},
        {"X-ADL-Token": "TOKEN"},  # no Origin
    ],
)
def test_writes_need_the_token_and_the_origin(tmp_path: Path, headers: dict[str, str]) -> None:
    client, store, good = monitor(tmp_path)
    headers = {k: good["X-ADL-Token"] if v == "TOKEN" else v for k, v in headers.items()}
    assert client.post("/api/flow-labels", headers=headers, json=BODY).status_code == 403
    saved = client.post("/api/flow-labels", headers=good, json=BODY).json()
    assert client.delete(f"/api/flow-labels/{saved['id']}", headers=headers).status_code == 403
    assert len(store.day(date(2026, 12, 27))) == 1  # refused: nothing written, nothing removed
    # a DNS-rebinding name is refused even with a token and a matching Origin
    rebinding = TestClient(client.app, base_url="http://evil.example:8000")
    evil = {"Origin": "http://evil.example:8000", "X-ADL-Token": good["X-ADL-Token"]}
    assert rebinding.post("/api/flow-labels", headers=evil, json=BODY).status_code == 403


@pytest.mark.parametrize(
    "change",
    [
        {"trade": "P-12"},  # a shadow id: digits only
        {"trade": "../../etc"},
        {"label": "buy now"},
        {"direction": "long"},
        {"note": "x" * 201},
        {"t": "2026-12-27T09:22:33"},  # no zone
        {"t": "2026-12-28T09:00:00Z"},  # the future
        {"id": "../x"},
        {"path": "/tmp/x"},  # any other key
    ],
)
def test_the_body_is_validated(tmp_path: Path, change: dict[str, str]) -> None:
    client, store, headers = monitor(tmp_path)
    answer = client.post("/api/flow-labels", headers=headers, json={**BODY, **change})
    assert answer.status_code == 422, answer.text
    assert not store.directory.exists() or not list(store.directory.iterdir())


def test_reads_are_bounded_to_the_window_days(tmp_path: Path) -> None:
    client, _, headers = monitor(tmp_path)
    for day in range(20, 28):  # a label on each of 8 days
        t = T.replace(day=day).isoformat()
        assert (
            client.post("/api/flow-labels", headers=headers, json={**BODY, "t": t}).status_code
            == 200
        )
    window = {**WINDOW, "from": "2026-12-26T22:00:00Z", "to": "2026-12-27T01:00:00Z"}
    listed = client.get("/api/flow-labels", params=window).json()
    assert listed["days_read"] == ["2026-12-26", "2026-12-27"]
    assert [x["t"][:10] for x in listed["labels"]] == ["2026-12-26", "2026-12-27"]
    long = {**WINDOW, "from": "2026-12-20T00:00:00Z"}
    assert client.get("/api/flow-labels", params=long).status_code == 422
    assert FLOW_LABEL_DAYS == 4
    bad = [{**WINDOW, "trade": "abc"}, {**WINDOW, "from": "2026-12-28T00:00:00Z"}]
    for params in bad:
        assert client.get("/api/flow-labels", params=params).status_code == 422
    assert client.delete("/api/flow-labels/not-an-id", headers=headers).status_code == 404


def test_a_damaged_line_is_skipped(tmp_path: Path) -> None:
    client, store, headers = monitor(tmp_path)
    client.post("/api/flow-labels", headers=headers, json=BODY)
    path = store.path(date(2026, 12, 27))
    path.write_text(path.read_text() + "{not json\n")
    assert len(client.get("/api/flow-labels", params=WINDOW).json()["labels"]) == 1


def test_no_flow_label_routes_without_the_manual_guard(tmp_path: Path) -> None:
    market = Market("BTC", candles(20, end=NOW), started=NOW)
    service = MarketService(market, quiet, clock=Clock(NOW))
    with pytest.raises(ValueError, match="guard"):
        create_app(service, flow_labels=FlowLabelStore(tmp_path, "BTC"))


def test_the_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLOW_LABELS_DIR_ENV, raising=False)
    monkeypatch.setenv("ADL_CASES_DIR", str(tmp_path / "cases"))
    assert flow_labels_dir(tmp_path) == tmp_path / "cases" / "flow-labels"
    monkeypatch.setenv(FLOW_LABELS_DIR_ENV, str(tmp_path / "x"))
    assert flow_labels_dir(tmp_path) == tmp_path / "x"


def test_the_research_table_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client, _, headers = monitor(tmp_path)
    client.post("/api/flow-labels", headers=headers, json=BODY)
    later = {**BODY, "t": (T + timedelta(minutes=2)).isoformat(), "label": "turning_against"}
    client.post("/api/flow-labels", headers=headers, json=later)
    client.post("/api/flow-labels", headers=headers, json={**BODY, "trade": "7"})
    labels = research.read_labels(tmp_path / "labels", "BTC", trade="5994544")
    table = research.table(labels)
    assert table.num_rows == 2
    assert table.column("label").to_pylist() == ["absorption_against", "turning_against"]
    assert table.column("t").to_pylist()[0] == T
    assert research.read_labels(tmp_path / "labels", first=date(2026, 12, 28)) == []
    code = research_cli.main(["flow-labels", "--labels-dir", str(tmp_path / "labels")])
    out = capsys.readouterr().out
    assert code == 0
    assert "3 flow labels (times BRT)" in out and "27/12 06:22:33" in out
    assert "sellers hit, price up" in out
