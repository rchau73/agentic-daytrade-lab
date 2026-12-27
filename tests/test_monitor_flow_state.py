"""The flow state on the monitor (#325): `GET /api/flow-state` from the recorder's recent seconds,
and the journaled `flow state` lines in the trade review. A temporary store, no network."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.journal import FLOW_STATE, BotJournal
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.flow_state import FlowStateLive
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.trade_review import review
from agentic_daytrade_lab.monitor.trades import TradeJournal
from tests.test_monitor import Clock, candles, quiet

INSTRUMENT = "BTC-PERPETUAL"
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def rows(end: datetime, n: int = 60) -> list[FlowRow]:
    """`n` seconds up to `end`: sellers hitting the bid while the price rises (absorption against
    a short), the bid refilling."""
    out = []
    for i in range(n, 0, -1):
        t = end - timedelta(seconds=i)
        mid = 49_800.0 + 0.7 * (n - i)
        out.append(
            FlowRow(
                t,
                10_000.0,
                60_000.0,
                -50_000.0,
                0.0,
                3,
                0.0,
                0.0,
                0.0,
                None,
                0,
                0.0,
                True,
                mid - 0.25,
                mid + 0.25,
                (),
                (),
                (),
                (),
                60_000.0,
                0.0,
                0.0,
                5_000.0,
                45_000.0,
                0.0,
            )
        )
    return out


def app(root: Path, live: FlowStateLive | None, now: datetime = NOW) -> TestClient:
    market = Market("BTC", candles(20), started=now)
    service = MarketService(market, quiet, clock=Clock(now), trades=TradeJournal(root, "BTC"))
    return TestClient(create_app(service, flow_state=live))


def test_the_endpoint_serves_both_directions_from_the_recent_seconds(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    store.write_recent(INSTRUMENT, rows(NOW))
    live = FlowStateLive(store, INSTRUMENT, "BTC")
    with app(tmp_path, live, NOW + timedelta(milliseconds=300)) as client:
        body = client.get("/api/flow-state").json()
    assert body["asset"] == "BTC"
    assert body["newest_end"] == "2026-12-18T12:00:00.000Z" and body["stale"] is False
    sell, buy = body["sell"], body["buy"]
    assert sell["direction"] == "sell" and sell["state"] in ("turning", "against")
    assert sell["absorption"] is True
    assert any("absorption" in e for e in sell["evidence"])
    assert buy["direction"] == "buy" and buy["state"] in ("for", "neutral")
    assert len(sell["effective_usd"]) == 3


def test_a_new_second_is_read_once_and_old_flow_is_stale(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    store.write_recent(INSTRUMENT, rows(NOW))
    live = FlowStateLive(store, INSTRUMENT, "BTC")
    first = live.read(NOW)
    assert first.newest_end == NOW
    calls: list[str] = []
    read_recent = store.read_recent

    def counted(instrument: str) -> list[FlowRow]:
        calls.append(instrument)
        return read_recent(instrument)

    store.read_recent = counted  # type: ignore[method-assign]
    live.read(NOW + timedelta(seconds=0.5))
    assert calls == []  # the file did not change: no read
    store.write_recent(INSTRUMENT, rows(NOW + timedelta(seconds=1)))
    after = live.read(NOW + timedelta(seconds=1.2))
    assert calls == [INSTRUMENT] and after.newest_end == NOW + timedelta(seconds=1)
    later = live.read(NOW + timedelta(seconds=5))
    assert later.stale is True  # C10: more than 1 s old


def test_no_flow_recorded_and_no_reader_give_no_reading(tmp_path: Path) -> None:
    live = FlowStateLive(FlowStore(tmp_path), INSTRUMENT, "BTC")
    nothing = live.read(NOW)
    assert nothing.newest_end is None and nothing.stale and nothing.buy is None
    with app(tmp_path, None) as client:
        body = client.get("/api/flow-state").json()
    assert body["stale"] is True and body["buy"] is None and body["sell"] is None


def test_the_trade_review_lists_its_flow_state_changes(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    t = NOW
    journal.write(
        t, "trade", trade=7, run="r1", direction="sell", decided_at=t,
        range=[49_500.0, 50_000.0], reason="r", rule="close inside", stop=49_870.5,
    )  # fmt: skip
    journal.write(
        t + timedelta(seconds=70), FLOW_STATE, trade=7, recorded_only=True, previous=None,
        direction="sell", state="neutral", score=0.02, evidence=["tie"], at=t,
        target=49_765.0, stop=49_870.5, reward_pts=40.0, risk_pts=65.0, rr=0.62,
    )  # fmt: skip
    journal.write(
        t + timedelta(seconds=140), FLOW_STATE, trade=7, recorded_only=True,
        previous="neutral", direction="sell", state="against", score=-0.8,
        evidence=["absorption: net sell 750k USD in 15 s with price +10.0"],
        at=t + timedelta(seconds=139),
    )  # fmt: skip
    journal.write(t, FLOW_STATE, trade=7, direction="sell", state="nonsense")  # skipped
    records = list(journal.lines(t.date()))
    got = review("BTC", "7", records, [t.date()], NOW + timedelta(hours=1))
    assert [(f.previous, f.state) for f in got.flow_states] == [
        (None, "neutral"),
        ("neutral", "against"),
    ]
    assert got.flow_states[0].rr == 0.62 and got.flow_states[1].rr is None
    assert got.flow_states[1].evidence[0].startswith("absorption")
