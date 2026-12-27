"""The trade playback's DOM and tape (#330): `GET /api/replay/book-tape?from=&to=`.

Raw Deribit messages and the per-second features are written to a temporary flow store the way
the recorder writes them (one part a minute), then read back for a span: the cap, the parts read,
the book at each second against a book rebuilt by hand from the snapshot and every change, the
trades, and the gaps that stay gaps. No network.
"""

import heapq
import json
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.deribit import to_ms
from agentic_daytrade_lab.data.flow import BookUpdate, flow_features, replay
from agentic_daytrade_lab.data.store import FlowStore, RawMessage
from agentic_daytrade_lab.monitor.app import create_app
from agentic_daytrade_lab.monitor.replay import BookTapeReader, recorded_spans
from tests.test_monitor_trade_review import service

INSTRUMENT = "BTC-PERPETUAL"
T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
LATENCY = timedelta(milliseconds=30)
"""When the recorder received a message after the exchange stamped it."""
Message = tuple[datetime, str, dict[str, Any]]  # (exchange time, channel, data)


def at(second: float) -> datetime:
    return T0 + timedelta(seconds=second)


def book_message(
    second: float,
    change_id: int,
    bids: list[list[Any]],
    asks: list[list[Any]],
    snapshot: bool = False,
    prev: int | None = None,
) -> Message:
    data: dict[str, Any] = {
        "type": "snapshot" if snapshot else "change",
        "timestamp": to_ms(at(second)),
        "change_id": change_id,
        "bids": bids,
        "asks": asks,
    }
    if not snapshot:
        data["prev_change_id"] = change_id - 1 if prev is None else prev
    return at(second), f"book.{INSTRUMENT}.100ms", data


def trade_message(second: float, seq: int, price: float, usd: float, side: str) -> Message:
    data = [
        {
            "timestamp": to_ms(at(second)),
            "price": price,
            "amount": usd,
            "direction": side,
            "trade_id": f"t{seq}",
            "trade_seq": seq,
        }
    ]
    return at(second), f"trades.{INSTRUMENT}.100ms", data


def market(first: float, last: float, skip: tuple[float, float] | None = None) -> list[Message]:
    """A snapshot at `first`, then a change every 100 ms and a trade every 500 ms until `last`
    (seconds after T0); nothing at all in `skip` [from, to) (the recorder was down). The book has
    30 levels a side, so levels outside the best 10 move into it as the best ones go."""
    bids = [["new", 50_000.0 - 0.5 * i, 1000.0 + i] for i in range(30)]
    asks = [["new", 50_000.5 + 0.5 * i, 2000.0 + i] for i in range(30)]
    out = [book_message(first, 1, bids, asks, snapshot=True)]
    change_id, seq, step = 1, 0, 1
    while (second := first + step / 10) < last:
        step += 1
        change_id += 1  # a change missed while the recorder was down breaks the chain
        if skip and skip[0] <= second < skip[1]:
            continue
        price = 50_000.0 - 0.5 * (step % 12)  # a bid inside the best 10 changes size
        size = 0.0 if step % 7 == 0 else 1500.0 + step
        action = "delete" if size == 0 else "change"
        out.append(book_message(second, change_id, [[action, price, size]], []))
        if step % 5 == 0:
            seq += 1
            out.append(trade_message(second, seq, 50_000.5, 100.0 * seq, "buy"))
    return out


def write(
    store: FlowStore,
    messages: list[Message],
    now: datetime,
    down: tuple[datetime, datetime] | None = None,
) -> None:
    """As the recorder: the raw messages and the feature rows, one part per minute; no row in
    `down` [from, to), when the recorder was not running."""
    raw = [RawMessage(time + LATENCY, ch, json.dumps(data)) for time, ch, data in messages]
    for minute in sorted({m.received_at.replace(second=0, microsecond=0) for m in raw}):
        store.write_raw(INSTRUMENT, [m for m in raw if m.received_at - minute < timedelta(minutes=1)
                                     and m.received_at >= minute])  # fmt: skip
    events = replay((m.channel, m.data) for m in raw)
    rows = flow_features(
        [e for e in events if isinstance(e, Trade)],
        [e for e in events if isinstance(e, BookUpdate)],
        now,
    )
    rows = [r for r in rows if not (down and down[0] <= r.time < down[1])]
    for minute in sorted({r.time.replace(second=0, microsecond=0) for r in rows}):
        store.write_features(
            INSTRUMENT, [r for r in rows if minute <= r.time < minute + timedelta(minutes=1)]
        )


def book_by_hand(messages: Iterable[Message], until: datetime) -> tuple[list[Any], list[Any]]:
    """The best 10 levels per side after every book message before `until`, in BTC: the
    snapshot, then each change applied, independently of `FlowEngine`."""
    bids: dict[float, float] = {}
    asks: dict[float, float] = {}
    for time, channel, data in messages:
        if not channel.startswith("book.") or time >= until:
            continue
        if data["type"] == "snapshot":
            bids, asks = {}, {}
        for book, side in ((bids, data["bids"]), (asks, data["asks"])):
            for action, price, usd in side:
                if action == "delete":
                    book.pop(price, None)
                else:
                    book[price] = usd
    best_bids = heapq.nlargest(10, bids.items())
    best_asks = heapq.nsmallest(10, asks.items())
    return (
        [[p, round(u / p, 6)] for p, u in best_bids],
        [[p, round(u / p, 6)] for p, u in best_asks],
    )


def get(client: TestClient, start: datetime, end: datetime) -> Any:
    response = client.get(
        "/api/replay/book-tape", params={"from": start.isoformat(), "to": end.isoformat()}
    )
    assert response.status_code == 200, response.text
    return response.json()


def client_for(root: Path) -> TestClient:
    reader = BookTapeReader(FlowStore(root), "BTC", INSTRUMENT)
    return TestClient(create_app(service(root), replay=reader))


def iso(time: datetime) -> str:
    return time.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def test_the_book_is_the_one_rebuilt_from_the_snapshot_minutes_before(tmp_path: Path) -> None:
    messages = market(0, 600)  # one snapshot at 12:00, then ten minutes of changes
    write(FlowStore(tmp_path), messages, at(601))
    start, end = at(420), at(480)  # 12:07 to 12:08: the snapshot is seven minutes before
    with client_for(tmp_path) as client:
        body = get(client, start, end)
    expected = [iso(start + timedelta(seconds=s)) for s in range(60)]
    assert [b["time"] for b in body["books"]] == expected
    for book in body["books"]:
        when = datetime.fromisoformat(book["time"])
        assert [book["bids"], book["asks"]] == list(book_by_hand(messages, when))
    assert body["tick_size"] == 0.5
    assert body["recorded"] == [{"start": iso(start), "end": iso(end)}]


def test_the_trades_of_the_span_once_each_in_btc(tmp_path: Path) -> None:
    messages = market(0, 120)
    repeated = next(m for m in messages if m[1].startswith("trades.") and m[0] >= at(40))
    messages.append(repeated)  # a reconnect repeats a trade message
    messages.append(trade_message(59.99, 9999, 50_001.0, 5_000_100.0, "sell"))  # received at :00.02
    write(FlowStore(tmp_path), sorted(messages, key=lambda m: m[0]), at(121))
    with client_for(tmp_path) as client:
        body = get(client, at(30), at(60))
    trades = body["trades"]
    expected = sorted(
        {d[0]["trade_id"]: d[0] for t, c, d in messages if c.startswith("trades.")
         and at(30) <= t < at(60)}.values(),
        key=lambda d: d["timestamp"],
    )  # fmt: skip
    assert [t["id"] for t in trades] == [d["trade_id"] for d in expected]
    last = trades[-1]
    assert last["id"] == "t9999" and last["side"] == "sell" and last["time"] == iso(at(59.99))
    assert last["amount_btc"] == round(5_000_100.0 / 50_001.0, 6) and last["large"] is True
    assert all(at(30) <= datetime.fromisoformat(t["time"]) < at(60) for t in trades)


def test_a_span_reads_only_the_parts_that_can_hold_it(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    write(store, market(0, 600), at(601))
    names = [p.name for p in store.raw_parts(INSTRUMENT, at(200), at(260))]
    assert names == ["part-120300030000.parquet", "part-120400030000.parquet"]
    assert len(list((tmp_path / "flow" / "raw").rglob("part-*.parquet"))) == 10
    assert store.raw_parts(INSTRUMENT, at(-3600), at(-60)) == []


def test_a_span_across_midnight_reads_both_days(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    midnight = datetime(2026, 12, 19, tzinfo=UTC)
    first = (midnight - T0).total_seconds() - 90
    write(store, market(first, first + 180), midnight + timedelta(minutes=2))
    start, end = midnight - timedelta(seconds=20), midnight + timedelta(seconds=20)
    parts = store.raw_parts(INSTRUMENT, start, end)
    assert [p.parent.name for p in parts] == ["date=2026-12-18", "date=2026-12-19"]
    with client_for(tmp_path) as client:
        body = get(client, start, end)
    assert len(body["books"]) == 40
    assert body["recorded"] == [{"start": iso(start), "end": iso(end)}]


def test_missing_seconds_stay_missing(tmp_path: Path) -> None:
    # the recorder down from 12:01:00 to 12:01:20, and back without a new snapshot: the change
    # ids no longer chain, so the book stays unknown until the next snapshot at 12:01:40
    messages = market(0, 100, skip=(60, 80)) + market(100, 120)
    write(FlowStore(tmp_path), messages, at(121), down=(at(60), at(80)))
    with client_for(tmp_path) as client:
        body = get(client, at(50), at(120))
    seconds = [(datetime.fromisoformat(b["time"]) - T0).total_seconds() for b in body["books"]]
    assert 60 in seconds  # the book that stood at 12:01:00, the end of the last whole second
    assert not [s for s in seconds if 60 < s <= 101]  # the gap, then the unchained changes
    assert set(range(102, 120)) <= set(seconds)  # a new snapshot: known again
    assert body["recorded"] == [
        {"start": iso(at(50)), "end": iso(at(60))},
        {"start": iso(at(80)), "end": iso(at(120))},
    ]


def test_before_the_recorder_there_is_nothing(tmp_path: Path) -> None:
    write(FlowStore(tmp_path), market(0, 60), at(61))
    with client_for(tmp_path) as client:
        body = get(client, at(-600), at(-300))
    assert body["books"] == [] and body["trades"] == [] and body["recorded"] == []


def test_the_span_is_capped_at_five_minutes(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        assert get(client, at(0), at(300))["books"] == []  # exactly 5 minutes: fine
        for start, end in ((at(0), at(301)), (at(10), at(10)), (at(10), at(5))):
            params = {"from": start.isoformat(), "to": end.isoformat()}
            assert client.get("/api/replay/book-tape", params=params).status_code == 422
        only_from = {"from": at(0).isoformat()}
        assert client.get("/api/replay/book-tape", params=only_from).status_code == 422


def test_without_a_flow_store_nothing_is_recorded(tmp_path: Path) -> None:
    with TestClient(create_app(service(tmp_path))) as client:
        body = get(client, at(0), at(60))
    assert body["recorded"] == [] and body["books"] == [] and body["trades"] == []


def test_recorded_spans_join_seconds_closer_than_the_gap() -> None:
    seconds = [at(s) for s in (0, 1, 2, 4, 9, 10)]
    spans = recorded_spans(seconds, at(0.5), at(10.5))
    assert [(s.start, s.end) for s in spans] == [(at(0.5), at(5)), (at(9), at(10.5))]
