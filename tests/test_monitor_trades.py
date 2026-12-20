"""The bot's trades on the monitor (#109): `trade_event` and `open_trade` on `WS /ws/market`,
read from the bot's journal in a temporary folder. The monitor only reads the journal."""

import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.monitor.app import MarketService, Settings, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import OpenTradeMessage, TradeEventMessage
from agentic_daytrade_lab.monitor.trades import TradeJournal
from tests.test_monitor import Clock, candles, quiet, receive_until

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FAST = Settings(publish_every=0.02, freshness_every=0.1, levels_every=0.05)
TRADE = 5991984


def mark(journal: BotJournal, now: datetime, kind: str, label: str, **fields: object) -> None:
    journal.write(
        now, "mark", kind=kind, mark_time=now, price=fields.pop("price", 43_551.0), side="buy",
        label=label, trade=TRADE, **fields,
    )  # fmt: skip


def card(journal: BotJournal, now: datetime, status: str = "building") -> None:
    journal.write(
        now,
        "open trade",
        trade=TRADE,
        run="1218115950",
        status=status,
        side="buy",
        decided_at=T0,
        range=[43_300.0, 43_700.0],
        average_entry=43_551.0,
        slices=1,
        max_slices=5,
        filled=200.0,
        open=200.0,
        stops=[{"price": 43_300.0, "amount": 200.0}],
        exits=[],
        steps_taken=0,
        build=None,
    )


def test_a_trade_event_reaches_the_page_within_1_s(tmp_path: Path) -> None:
    """Given the page is open, when the bot journals a slice's fill, then its `trade_event`
    reaches the page within 1 s; a page that connects later gets every event and the card."""
    journal = BotJournal(tmp_path, "BTC")
    mark(journal, T0, "signal", "Look to buy", price=43_607.5)
    clock = Clock(T0)
    market = Market("BTC", candles(20), started=T0)
    service = MarketService(
        market, quiet, clock=clock, settings=FAST, trades=TradeJournal(tmp_path, "BTC")
    )
    with TestClient(create_app(service)) as client, client.websocket_connect("/ws/market") as ws:
        first = receive_until(ws, lambda m: m["type"] == "open_trade")
        signals = [m for m in first if m["type"] == "trade_event"]
        assert [m["data"]["label"] for m in signals] == ["Look to buy"]
        assert first[-1]["data"] is None  # no open trade yet

        mark(journal, T0 + timedelta(seconds=31), "entry", "E1", amount=200.0)
        card(journal, T0 + timedelta(seconds=31))
        sent = time.monotonic()
        entry = receive_until(ws, lambda m: m["type"] == "trade_event")[-1]
        assert time.monotonic() - sent < 1.0
        assert entry["data"] == {
            "kind": "entry",
            "time": "2026-12-18T12:00:31.000Z",
            "price": 43_551.0,
            "side": "buy",
            "label": "E1",
            "trade_id": str(TRADE),
            "amount": 200.0,
            "stops": [],
            "reason": None,
            "mode": "counted",
        }
        opened = receive_until(ws, lambda m: m["type"] == "open_trade")[-1]["data"]
        assert opened["status"] == "building" and opened["slices"] == 1
        assert opened["stops"] == [{"price": 43_300.0, "amount": 200.0}]

    with TestClient(create_app(service)) as client, client.websocket_connect("/ws/market") as ws:
        later = receive_until(ws, lambda m: m["type"] == "open_trade")
        labels = [m["data"]["label"] for m in later if m["type"] == "trade_event"]
        assert labels == ["Look to buy", "E1"]
        assert later[-1]["data"]["trade_id"] == str(TRADE)


def test_the_stop_line_moves_and_ends(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    reader = TradeJournal(tmp_path, "BTC")
    assert reader.snapshot(T0)[-1] == OpenTradeMessage(asset="BTC", ts=T0, data=None)
    stops = [{"price": 43_300.0, "amount": 200.0}, {"price": 43_526.0, "amount": 60.0}]
    mark(journal, T0, "stop", "Stop", price=43_300.0, stops=stops)
    mark(journal, T0 + timedelta(minutes=5), "stop", "Stop", price=None, stops=[])
    events = [m.data for m in reader.refresh(T0) if isinstance(m, TradeEventMessage)]
    assert [[s.price for s in e.stops] for e in events] == [[43_300.0, 43_526.0], []]
    assert events[1].price is None
    assert reader.refresh(T0) == []  # nothing new: nothing sent


def test_a_half_written_line_waits_for_its_end(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    reader = TradeJournal(tmp_path, "BTC")
    reader.refresh(T0)
    path = journal.path(T0)
    path.parent.mkdir(parents=True, exist_ok=True)
    whole = (
        '{"time":"2026-12-18T12:00:00+00:00","event":"mark","kind":"entry",'
        '"mark_time":"2026-12-18T12:00:00+00:00","price":1.0,"side":"buy","label":"E1",'
        '"trade":1}\n'
    )
    path.write_text(whole[:40])
    assert reader.refresh(T0) == []
    path.write_text(whole)
    [event] = reader.refresh(T0)
    assert isinstance(event, TradeEventMessage) and event.data.label == "E1"


def test_a_closed_trade_empties_the_card_and_00_00_keeps_yesterdays_events(
    tmp_path: Path,
) -> None:
    journal = BotJournal(tmp_path, "BTC")
    late = datetime(2026, 12, 18, 23, 59, tzinfo=UTC)
    mark(journal, late, "entry", "E1")
    card(journal, late)
    after = datetime(2026, 12, 19, 0, 1, tzinfo=UTC)
    page = TradeJournal(tmp_path, "BTC").snapshot(after)
    assert [m.data.label for m in page if isinstance(m, TradeEventMessage)] == ["E1"]
    assert page[-1].data is not None
    reader = TradeJournal(tmp_path, "BTC")
    reader.snapshot(after)
    card(journal, after, status="closed")
    [closed] = reader.refresh(after)
    assert closed == OpenTradeMessage(asset="BTC", ts=after, data=None)
    assert BotJournal(tmp_path, "BTC").path(after).name == f"{date(2026, 12, 19)}.jsonl"


def test_a_line_it_cannot_read_is_skipped(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.write(T0, "mark", kind="entry")  # no time, price or label
    journal.write_line(T0, "not json")
    mark(journal, T0, "exit", "X1", price=44_000.0)
    events = [m for m in TradeJournal(tmp_path, "BTC").refresh(T0)]
    assert [m.data.label for m in events if isinstance(m, TradeEventMessage)] == ["X1"]


def test_the_card_shows_each_exit_step_taken_or_resting(tmp_path: Path) -> None:
    """#191: X1 taken at market (two fills) reads as taken at their average price; X2 rests
    with its limit price and amount, moves, and once filled is taken, nothing resting."""
    journal = BotJournal(tmp_path, "BTC")
    reader = TradeJournal(tmp_path, "BTC")
    card(journal, T0, status="open")
    assert reader.snapshot(T0)[-1].data is not None
    assert reader.open_trade is not None and reader.open_trade.exit_steps == []

    x1, x2 = "adl-1218115950-close-1", "adl-1218115950-5991984-x2"
    journal.write(T0, "exit order", trade=TRADE, step=1, label=x1, allocations=[["a", 30.0]])
    journal.write(T0, "fill", trade=TRADE, label=x1, kind="close", amount=20.0, price=44_000.0)
    journal.write(T0, "fill", trade=TRADE, label=x1, kind="close", amount=10.0, price=44_100.0)
    journal.write(T0, "exit order", trade=TRADE, step=2, label=x2, action="place",
                  price=44_200.0, amount=40.0, levels=["sma20"], allocations=[])  # fmt: skip
    journal.write(T0, "exit order", trade=TRADE, step=2, label=x2, action="move",
                  price=44_150.0, amount=40.0, levels=["sma20"], allocations=[])  # fmt: skip
    journal.write(T0, "fill", trade=TRADE, label="someone else's", kind="close", amount=5.0,
                  price=1.0)  # fmt: skip
    [message] = reader.refresh(T0)
    assert isinstance(message, OpenTradeMessage) and message.data is not None
    taken, resting = message.data.exit_steps
    assert (taken.step, taken.taken, taken.resting, taken.resting_price) == (1, 30.0, 0.0, None)
    assert taken.taken_price == pytest.approx(30.0 / (20.0 / 44_000.0 + 10.0 / 44_100.0))
    assert (resting.step, resting.taken, resting.taken_price) == (2, 0.0, None)
    assert (resting.resting, resting.resting_price) == (40.0, 44_150.0)

    journal.write(T0, "fill", trade=TRADE, label=x2, kind="close", amount=40.0, price=44_150.0)
    [message] = reader.refresh(T0)
    assert message.data is not None
    filled = message.data.exit_steps[1]
    assert (filled.taken, filled.taken_price, filled.resting) == (40.0, 44_150.0, 0.0)

    journal.write(T0, "exit order", trade=TRADE, step=3, label="x3", action="place",
                  price=44_300.0, amount=40.0)  # fmt: skip
    journal.write(T0, "exit order", trade=TRADE, step=3, label="x3", action="cancel")
    assert reader.refresh(T0) == []  # placed then cancelled, never filled: not on the card
