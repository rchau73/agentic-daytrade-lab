"""The Cockpit's stamp bar (#371): market labels saved in the flow labels' day files, an "I'd
enter" stamp's ★ case, the coverage by session and the research columns. The owner's decisions
of 2026-12-28 (issue #371): seven kinds, stale flow saved marked stale, a label attaches to an
open bot trade, an "I'd enter long / short" also makes a ★ case linked by id, four sessions, the
random ask saved with `source: "ask"`. No network: `TestClient`, `tmp_path`, fixed times."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.manual_channel import Channel, ManualCommand
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.case_store import CaseStore
from agentic_daytrade_lab.monitor.cases import CasesPage
from agentic_daytrade_lab.monitor.flow_labels import COVERAGE_DAYS, FlowLabelStore, session_of
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.research import flow_labels as research
from tests.test_monitor import Clock, candles, quiet

NOW = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)  # 11:00 BRT
T = datetime(2026, 12, 28, 13, 59, 30, 400000, tzinfo=UTC)  # 10:59:30 BRT, the US session
OWN = {"Origin": "http://127.0.0.1:8000"}
SNAPSHOT = {
    "price": 98620.0,
    "flow_age_s": 0.4,
    "aggression_buy_btc": 7.6,
    "aggression_sell_btc": 5.0,
    "gate_min_ratio": 1.2,
    "gate_side": "buy",
    "big_min_btc": 1.0,
    "big_buy_btc": 7.5,
    "big_sell_btc": 2.0,
    "big_net_btc": 5.5,
    "flow_tape_min_btc": 0.1,
    "flow_tape_max_btc": 1.0,
    "flow_tape_buy_btc": 3.2,
    "flow_tape_sell_btc": 1.1,
    "flow_tape_net_btc": 2.1,
    "dom_pulled_per_s": 1.4,
    # dom_added_per_s not sent: null
    "dom_bid_btc": 41.2,
    "dom_ask_btc": 18.7,
    "dom_imbalance": 0.38,
    "spread": None,  # the page did not have it: null, never 0
}
STAMP: dict[str, Any] = {
    "t": "2026-12-28T13:59:30.400Z",
    "label": "turn_up",
    "source": "live",
    "judged": "live",
    "snapshot": SNAPSHOT,
}


class Monitor:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sent: list[ManualCommand] = []
        monkeypatch.setattr(Channel, "send", lambda _self, command: self.sent.append(command))
        market = Market("BTC", candles(20, end=NOW), started=NOW)
        self.channel = Channel(tmp_path, "BTC")
        page = ManualPage(self.channel, "BTC")
        service = MarketService(market, quiet, clock=Clock(NOW), manual=page)
        self.store = FlowLabelStore(tmp_path / "labels", "BTC")
        self.cases = CaseStore(tmp_path / "cases")
        app = create_app(service, flow_labels=self.store, cases=CasesPage(self.cases, "BTC"))
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")
        token = self.client.get("/api/manual/session").json()["token"]
        self.headers = {**OWN, "X-ADL-Token": token}

    def post(self, body: dict[str, Any]) -> Any:
        return self.client.post("/api/flow-labels", headers=self.headers, json=body)

    def no_order(self) -> bool:
        """Nothing went to the bot's manual channel: no order placed, moved or cancelled."""
        return self.sent == [] and self.channel.pending() == []


@pytest.fixture
def monitor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Monitor:
    return Monitor(tmp_path, monkeypatch)


def test_a_flat_stamp_is_saved_with_its_snapshot(monitor: Monitor) -> None:
    answer = monitor.post(STAMP)
    assert answer.status_code == 200, answer.text
    saved = answer.json()
    assert (saved["trade"], saved["direction"], saved["case"]) == (None, None, None)
    assert (saved["source"], saved["judged"], saved["stale"]) == ("live", "live", False)
    assert saved["t"] == "2026-12-28T13:59:30.400Z"
    [line] = monitor.store.path(date(2026, 12, 28)).read_text().splitlines()
    snapshot = json.loads(line)["snapshot"]
    assert snapshot["price"] == 98620.0 and snapshot["spread"] is None
    assert monitor.no_order()


def test_a_shake_out_is_labelled(monitor: Monitor) -> None:
    """When I press "7", then a label "shakeout_trap" is saved with the snapshot, and no order
    route is called."""
    saved = monitor.post({**STAMP, "label": "shakeout_trap"}).json()
    assert saved["label"] == "shakeout_trap"
    assert saved["snapshot"]["gate_side"] == "buy"
    assert monitor.no_order()


def test_a_stale_stamp_is_saved_marked_stale(monitor: Monitor) -> None:
    snapshot = {**SNAPSHOT, "flow_age_s": 2.8}
    saved = monitor.post({**STAMP, "stale": True, "snapshot": snapshot}).json()
    assert saved["stale"] is True and saved["snapshot"]["flow_age_s"] == 2.8


def test_a_stamp_during_a_bot_trade_attaches_to_it(monitor: Monitor) -> None:
    body = {**STAMP, "trade": "5994544", "direction": "buy", "label": "would_exit"}
    saved = monitor.post(body).json()
    window = {"trade": "5994544", "from": "2026-12-28T13:00:00Z", "to": "2026-12-28T14:00:00Z"}
    listed = monitor.client.get("/api/flow-labels", params=window).json()
    assert [x["id"] for x in listed["labels"]] == [saved["id"]]  # the trade's flow labels
    assert monitor.no_order()


def test_i_would_enter_becomes_a_case(monitor: Monitor) -> None:
    """When I press "4", then a flow label "would_enter_long" and a ★ case at the same second
    are saved, linked by id; Undo deletes both."""
    saved = monitor.post({**STAMP, "label": "would_enter_long"}).json()
    [case] = monitor.cases.read()
    assert saved["case"] == case.id
    assert saved["id"] in case.note
    assert (case.tf, case.side, case.entry, case.stop, case.target) == (
        "30s",
        "long",
        98620.0,
        None,
        None,
    )
    assert case.candle == datetime(2026, 12, 28, 13, 59, 30, tzinfo=UTC)  # the stamp's candle
    short = monitor.post({**STAMP, "label": "would_enter_short", "snapshot": None}).json()
    assert {c.side for c in monitor.cases.read()} == {"long", "short"}
    assert next(c for c in monitor.cases.read() if c.id == short["case"]).entry is None
    gone = monitor.client.delete(f"/api/flow-labels/{saved['id']}", headers=monitor.headers)
    assert gone.status_code == 204
    assert [c.id for c in monitor.cases.read()] == [short["case"]]
    assert monitor.no_order()


def test_the_random_ask_is_saved_as_an_ask(monitor: Monitor) -> None:
    saved = monitor.post({**STAMP, "source": "ask", "label": "noise"}).json()
    assert (saved["source"], saved["judged"]) == ("ask", "live")
    assert monitor.cases.read() == []  # only "I'd enter" makes a case


def test_a_reason_is_added_after_the_stamp(monitor: Monitor) -> None:
    saved = monitor.post(STAMP).json()
    edit = {**STAMP, "id": saved["id"], "note": "sell wall at 98,650 pulled"}
    changed = monitor.post(edit).json()
    assert changed["note"] == "sell wall at 98,650 pulled"
    assert changed["snapshot"] == saved["snapshot"] and changed["created_at"] == saved["created_at"]


@pytest.mark.parametrize(
    "change",
    [
        {"label": "flow_for"},  # a review's kind from the bar
        {"source": "review"},  # a review's label names a trade and a review kind
        {"trade": "5994544"},  # a trade without its direction
        {"direction": "buy"},
        {"source": "ask", "judged": "hindsight"},
        {"source": "elsewhere"},
        {"snapshot": {**SNAPSHOT, "secret": 1}},
        {"anchor": {"time": "2026-12-28T13:59:00Z", "price": 0, "amount_btc": 2, "side": "buy"}},
    ],
)
def test_the_stamp_is_validated(monitor: Monitor, change: dict[str, Any]) -> None:
    answer = monitor.post({**STAMP, **change})
    assert answer.status_code == 422, answer.text
    assert monitor.store.day(date(2026, 12, 28)) == []


def test_stamps_need_the_guard(monitor: Monitor) -> None:
    assert monitor.client.post("/api/flow-labels", headers=OWN, json=STAMP).status_code == 403
    assert monitor.client.get("/api/flow-labels/coverage").json()["total"] == 0


def test_a_line_written_before_371_reads_as_a_review(monitor: Monitor) -> None:
    old = {
        "id": "20261228-0123456789ab",
        "trade": "5994544",
        "direction": "sell",
        "t": "2026-12-28T09:22:33.000Z",
        "label": "absorption_against",
        "note": "",
        "created_at": "2026-12-28T12:00:00.000Z",
        "updated_at": "2026-12-28T12:00:00.000Z",
    }
    path = monitor.store.path(date(2026, 12, 28))
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(old) + "\n")
    [label] = monitor.store.day(date(2026, 12, 28))
    assert (label.source, label.judged, label.stale, label.snapshot, label.case) == (
        "review",
        "hindsight",
        False,
        None,
        None,
    )


def test_the_sessions() -> None:
    def at(hour: int, minute: int = 0) -> datetime:  # BRT
        return datetime(2026, 12, 28, hour, minute, tzinfo=UTC) + timedelta(hours=3)

    assert session_of(at(21, 0) - timedelta(days=1)) == "asia"
    assert session_of(at(4, 59)) == "asia"
    assert session_of(at(5, 0)) == "europe"
    assert session_of(at(9, 59)) == "europe"
    assert session_of(at(10, 0)) == "us"
    assert session_of(at(17, 59)) == "us"
    assert session_of(at(18, 0)) == "late_us"
    assert session_of(at(20, 59)) == "late_us"


def test_the_coverage_counts_30_days_by_session(
    monitor: Monitor, monkeypatch: pytest.MonkeyPatch
) -> None:
    times = [
        "2026-12-28T13:59:00Z",  # US
        "2026-12-28T03:00:00Z",  # Asia
        "2026-12-27T22:00:00Z",  # late US
        "2026-12-27T09:00:00Z",  # Europe
        "2026-11-29T09:00:00Z",  # day 30: counted
        "2026-11-28T09:00:00Z",  # day 31: not counted
    ]
    for t in times:
        assert monitor.post({**STAMP, "t": t, "label": "noise"}).status_code == 200
    review = {
        "trade": "1",
        "direction": "buy",
        "t": "2026-12-28T13:00:00Z",
        "label": "flow_for",
    }
    assert monitor.post(review).status_code == 200
    coverage = monitor.client.get("/api/flow-labels/coverage").json()
    assert coverage["days"] == COVERAGE_DAYS == 30
    assert (coverage["first_day"], coverage["last_day"]) == ("2026-11-29", "2026-12-28")
    assert {s["session"]: s["count"] for s in coverage["sessions"]} == {
        "asia": 1,
        "europe": 2,
        "us": 2,
        "late_us": 1,
    }
    assert (coverage["total"], coverage["live"]) == (6, 5)
    assert {k["label"]: k["count"] for k in coverage["kinds"]} == {"noise": 5, "flow_for": 1}

    # the cache: a second read reads no file; a write updates its day without a re-read
    reads: list[date] = []
    day = FlowLabelStore.day

    def counted(self: FlowLabelStore, d: date) -> list[Any]:
        reads.append(d)
        return day(self, d)

    monkeypatch.setattr(FlowLabelStore, "day", counted)
    assert monitor.client.get("/api/flow-labels/coverage").json()["total"] == 6
    assert reads == []
    monitor.post({**STAMP, "label": "turn_down"})
    assert reads == [date(2026, 12, 28)]  # the write reads its own day, once
    again = monitor.client.get("/api/flow-labels/coverage").json()
    assert again["total"] == 7 and reads == [date(2026, 12, 28)]
    saved = monitor.store.day(date(2026, 12, 28))[-1]
    reads.clear()
    monitor.client.delete(f"/api/flow-labels/{saved.id}", headers=monitor.headers)
    assert monitor.client.get("/api/flow-labels/coverage").json()["total"] == 6
    assert reads == [date(2026, 12, 28)]


def test_the_research_columns(monitor: Monitor) -> None:
    anchor = {"time": "2026-12-28T13:59:18Z", "price": 98621.5, "amount_btc": 7.5, "side": "buy"}
    monitor.post({**STAMP, "anchor": anchor, "judged": "live", "stale": True})
    monitor.post({**STAMP, "t": "2026-12-28T13:59:40Z", "label": "would_enter_short"})
    review = {"trade": "1", "direction": "buy", "t": "2026-12-28T13:00:00Z", "label": "other"}
    monitor.post(review)
    labels = research.read_labels(monitor.store.directory.parent, "BTC")
    table = research.table(labels)
    assert table.num_rows == 3
    assert table.column("source").to_pylist() == ["review", "live", "live"]
    assert table.column("session").to_pylist() == ["us", "us", "us"]
    assert table.column("stale").to_pylist() == [False, True, False]
    assert table.column("trade").to_pylist() == ["1", None, None]
    assert table.column("anchor_price").to_pylist() == [None, 98621.5, None]
    assert table.column("snapshot_price").to_pylist() == [None, 98620.0, 98620.0]
    assert table.column("snapshot_spread").to_pylist() == [None, None, None]  # never 0
    assert table.column("snapshot_gate_side").to_pylist() == [None, "buy", "buy"]
    # the owner's breakout hypothesis: the two tapes apart, and the DOM's activity
    assert table.column("snapshot_big_net_btc").to_pylist() == [None, 5.5, 5.5]
    assert table.column("snapshot_flow_tape_net_btc").to_pylist() == [None, 2.1, 2.1]
    assert table.column("snapshot_dom_pulled_per_s").to_pylist() == [None, 1.4, 1.4]
    assert table.column("snapshot_dom_added_per_s").to_pylist() == [None, None, None]
    assert table.column("case").to_pylist()[2] is not None
    out = research.text(labels)
    assert "live" in out and "stale" in out and "trade 1" in out
