"""The Overview's trade review (#321): `GET /api/trade-review?trade=&date=`, one past trade's
marks and target changes, read only from its own day files in a temporary journal, and
`GET /api/volume-profile?at=` as it stood then. No network."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.trade_review import TradeReviewReader
from agentic_daytrade_lab.monitor.trades import TradeJournal
from agentic_daytrade_lab.monitor.volume_profile import empty
from tests.test_monitor import Clock, candles, quiet

TRADE = 5994410
OTHER = 5994000
OPENED = datetime(2026, 12, 18, 23, 50, tzinfo=UTC)  # carried over 00:00 UTC (C8)
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
CLOSE_DAY = date(2026, 12, 19)


def write_trade(journal: BotJournal) -> None:
    """A long decided at 23:50 UTC on the 18th: E1, its stop, X1 placed then moved and filled,
    break-even, the rest stopped at 00:20 on the 19th; and another trade's lines between."""
    t = OPENED
    journal.write(
        t, "mark", kind="signal", mark_time=t, price=43_600.0, side="buy", label="Look to buy",
        trade=TRADE, reason="close inside the put range, positive gamma",
    )  # fmt: skip
    journal.write(
        t, "trade", trade=TRADE, run="r1", direction="buy", decided_at=t,
        range=[43_300.0, 43_700.0], reason="close inside the put range, positive gamma",
        rule="close inside", stop=43_400.0,
    )  # fmt: skip
    e1 = t + timedelta(seconds=40)
    journal.write(
        e1, "fill", trade=TRADE, fill_time=e1, label="adl-r1-5994410-1", kind="entry",
        direction="buy", amount=400.0, price=43_610.0,
    )  # fmt: skip
    journal.write(
        e1, "mark", kind="entry", mark_time=e1, price=43_610.0, side="buy", label="E1",
        trade=TRADE, amount=400.0,
    )  # fmt: skip
    journal.write(
        e1, "mark", kind="stop", mark_time=e1, price=43_400.0, side="buy", label="Stop",
        trade=TRADE, stops=[{"price": 43_400.0, "amount": 400.0}],
    )  # fmt: skip
    journal.write(
        t, "mark", kind="entry", mark_time=t, price=1.0, side="buy", label="E1", trade=OTHER
    )
    place = t + timedelta(minutes=5)
    journal.write(
        place, "exit order", trade=TRADE, step=1, label="adl-r1-5994410-x1", action="place",
        reason="X1 at EMA 9", levels=["X1"], level=43_700.0, price=43_700.0, amount=200.0,
    )  # fmt: skip
    move = datetime(2026, 12, 19, 0, 5, tzinfo=UTC)
    journal.write(
        move, "exit order", trade=TRADE, step=1, label="adl-r1-5994410-x1", action="move",
        reason="X1 at EMA 9", levels=["X1"], level=43_720.0, price=43_720.0, amount=200.0,
    )  # fmt: skip
    x1 = move + timedelta(minutes=3)
    journal.write(
        x1, "fill", trade=TRADE, fill_time=x1, label="adl-r1-5994410-x1", kind="close",
        direction="sell", amount=200.0, price=43_720.0,
    )  # fmt: skip
    journal.write(
        x1, "mark", kind="exit", mark_time=x1, price=43_720.0, side="buy", label="X1",
        trade=TRADE, amount=200.0, reason="exit step 1",
    )  # fmt: skip
    journal.write(
        x1, "mark", kind="stop", mark_time=x1, price=43_610.0, side="buy", label="Stop",
        trade=TRADE, stops=[{"price": 43_610.0, "amount": 200.0}],
    )  # fmt: skip
    stop = datetime(2026, 12, 19, 0, 20, tzinfo=UTC)
    journal.write(
        stop, "fill", trade=TRADE, fill_time=stop, label="adl-r1-5994410-1-stop", kind="stop",
        direction="sell", amount=200.0, price=43_610.0,
    )  # fmt: skip
    journal.write(
        stop, "mark", kind="exit", mark_time=stop, price=43_610.0, side="buy", label="Stop",
        trade=TRADE, amount=200.0, reason="a protective stop fired",
    )  # fmt: skip
    journal.write(
        stop, "mark", kind="stop", mark_time=stop, price=None, side="buy", label="Stop",
        trade=TRADE, stops=[],
    )  # fmt: skip
    journal.write(stop + timedelta(seconds=1), "trade closed", trade=TRADE, reason="flat")


class CountingJournal(BotJournal):
    """A journal that records which day files were read."""

    def __init__(self, root: Path, asset: str) -> None:
        super().__init__(root, asset)
        self.read: list[date] = []

    def lines(self, day: date) -> Any:
        self.read.append(day)
        return super().lines(day)


def test_one_trade_across_midnight_reads_only_its_two_day_files(tmp_path: Path) -> None:
    """Given trade 5994410 opened on the 18th and closed on the 19th, when the page asks for it
    with the closing day, then it gets the trade's marks and target changes from both files, and
    no other day is read (the 17th exists and holds nothing of it)."""
    journal = CountingJournal(tmp_path, "BTC")
    write_trade(journal)
    journal.write(datetime(2026, 12, 17, 9, 0, tzinfo=UTC), "bot", status="started")
    reader = TradeReviewReader(journal)

    got = reader.read(str(TRADE), CLOSE_DAY, NOW)

    assert sorted(journal.read) == [date(2026, 12, 18), date(2026, 12, 19)]
    assert got.days_read == ["2026-12-18", "2026-12-19"]
    assert got.found and got.side == "buy" and got.mode == "counted"
    assert got.rule == "close inside"
    assert got.decided_at == OPENED
    assert got.first_fill == OPENED + timedelta(seconds=40)
    assert got.last_fill == datetime(2026, 12, 19, 0, 20, tzinfo=UTC)
    assert got.closed_at == datetime(2026, 12, 19, 0, 20, 1, tzinfo=UTC)
    assert [(e.kind, e.label) for e in got.events] == [
        ("signal", "Look to buy"),
        ("entry", "E1"),
        ("stop", "Stop"),
        ("exit", "X1"),
        ("stop", "Stop"),
        ("exit", "Stop"),
        ("stop", "Stop"),
    ]
    assert all(e.trade_id == str(TRADE) for e in got.events)  # the other trade is left out
    assert [(c.action, c.price, c.step) for c in got.targets] == [
        ("place", 43_700.0, 1),
        ("move", 43_720.0, 1),
        ("fill", 43_720.0, None),
    ]
    assert got.targets[0].levels == ["X1"] and got.targets[0].reason == "X1 at EMA 9"


def test_a_trade_still_open_reads_the_day_after_but_never_past_today(tmp_path: Path) -> None:
    journal = CountingJournal(tmp_path, "BTC")
    t = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    journal.write(t, "trade", trade=TRADE, run="r1", direction="sell", decided_at=t)
    got = TradeReviewReader(journal).read(str(TRADE), date(2026, 12, 20), NOW)
    assert journal.read == [date(2026, 12, 20)]  # opened that day, and the 21st is the future
    assert got.found and got.side == "sell" and got.closed_at is None


def test_an_unknown_trade_reads_a_bounded_number_of_files(tmp_path: Path) -> None:
    journal = CountingJournal(tmp_path, "BTC")
    write_trade(journal)
    got = TradeReviewReader(journal).read("123", date(2026, 12, 19), NOW)
    assert not got.found and got.events == [] and got.targets == []
    assert sorted(journal.read) == [
        date(2026, 12, 17),
        date(2026, 12, 18),
        date(2026, 12, 19),
        date(2026, 12, 20),
    ]


def test_a_test_trade_says_so(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.test_trades.add(TRADE)
    write_trade(journal)
    got = TradeReviewReader(journal).read(str(TRADE), CLOSE_DAY, NOW)
    assert got.mode == "test"
    assert {e.mode for e in got.events} == {"test"}


def service(root: Path) -> MarketService:
    market = Market("BTC", candles(20), started=NOW)
    return MarketService(market, quiet, clock=Clock(NOW), trades=TradeJournal(root, "BTC"))


def test_the_endpoint_serves_the_trade_and_refuses_a_bad_number(tmp_path: Path) -> None:
    write_trade(BotJournal(tmp_path, "BTC"))
    with TestClient(create_app(service(tmp_path))) as client:
        ok = client.get("/api/trade-review", params={"trade": TRADE, "date": "2026-12-19"})
        assert ok.status_code == 200
        body = ok.json()
        assert body["trade_id"] == str(TRADE) and body["found"] is True
        assert body["closed_at"] == "2026-12-19T00:20:01.000Z"
        assert [t["action"] for t in body["targets"]] == ["place", "move", "fill"]
        for bad in ({"trade": "../x", "date": "2026-12-19"}, {"trade": TRADE, "date": "nope"}):
            assert client.get("/api/trade-review", params=bad).status_code == 422
        assert client.get("/api/trade-review", params={"trade": TRADE}).status_code == 422


class FakeProfile:
    def __init__(self) -> None:
        self.asked: list[datetime] = []

    def read(self, now: datetime) -> Any:
        self.asked.append(now)
        return empty("BTC", now)


def test_the_volume_profile_as_of_a_past_time_never_after_now(tmp_path: Path) -> None:
    profile = FakeProfile()
    app = create_app(service(tmp_path), profile=profile)  # type: ignore[arg-type]
    with TestClient(app) as client:
        client.get("/api/volume-profile", params={"at": "2026-12-18T23:50:00Z"})
        client.get("/api/volume-profile", params={"at": "2027-01-01T00:00:00Z"})
        client.get("/api/volume-profile")
    assert profile.asked == [OPENED, NOW, NOW]
