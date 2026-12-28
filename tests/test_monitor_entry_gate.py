"""`GET /api/entry-gate` (#347): the entries' flow gate, read only, for the Flow card."""

from pathlib import Path

import pytest

from agentic_daytrade_lab.trading.entries import DEFAULT_SETTINGS


def test_the_endpoint_serves_the_bots_gate_settings(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from agentic_daytrade_lab.monitor.app import create_app
    from tests.test_monitor_trade_review import service

    with TestClient(create_app(service(tmp_path))) as client:
        body = client.get("/api/entry-gate").json()
    assert body == {
        "version": DEFAULT_SETTINGS.version,
        "min_ratio": DEFAULT_SETTINGS.gate_min_ratio,
        "min_net_usd": DEFAULT_SETTINGS.gate_min_net,
        "half_life_s": DEFAULT_SETTINGS.gate_half_life.total_seconds(),
    }
    assert body["min_ratio"] == 1.2  # PRD v3.41: what the card shows today


def test_the_endpoint_only_reads(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from agentic_daytrade_lab.monitor.app import create_app
    from tests.test_monitor_trade_review import service

    with TestClient(create_app(service(tmp_path))) as client:
        assert client.post("/api/entry-gate", json={"min_ratio": 1.0}).status_code == 405
        assert client.get("/api/entry-gate").json()["min_ratio"] == DEFAULT_SETTINGS.gate_min_ratio
