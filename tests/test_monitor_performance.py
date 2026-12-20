"""The Performance page (#155): `GET /api/performance`, the equity snapshots and their store.

One test per Gherkin scenario (the server's half), then the others the issue asks for: an empty
history, stale data, the unit switch, the buckets, the books' fill-in before the snapshots, the
deposits, the tiles, the store, its retention and the books service that writes it.

The world: books every day from Friday 2026-12-18 to Tuesday 2026-12-22, equity snapshots every
minute for the last 3 days (from Saturday 21:00 UTC to Tuesday 21:00 UTC, now), and the journal
of trade 5992083 (closed on 2026-12-18, `fixtures/journal`).
"""

import asyncio
import json
import math
import os
import shutil
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.data.retention import clean_account
from agentic_daytrade_lab.data.store import AccountStore, EquitySnapshot
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import (
    BooksStore,
    DayBook,
    Transfer,
    midnight,
    snapshot_of,
    week_start,
)
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.performance import (
    MAX_POINTS,
    Performance,
    bucket_for,
    max_drawdown,
    thin,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, b_in_btc, day_limits
from tests import test_books
from tests.test_monitor import Clock, candles, quiet

JOURNAL = Path(__file__).parent / "fixtures" / "journal" / "BTC" / "2026-12-18.jsonl"
PAGE_FIXTURE = Path(__file__).parents[1] / "frontend" / "src" / "lib" / "performance.fixture.json"
NOW = datetime(2026, 12, 22, 21, 0, tzinfo=UTC)  # a Tuesday
SNAPS_FROM = NOW - timedelta(days=3)  # Saturday 2026-12-19 21:00 UTC
FIRST_BOOK = date(2026, 12, 18)
BOOK_DAYS = [FIRST_BOOK + timedelta(days=n) for n in range(5)]  # Friday to Tuesday
RATE = 0.05  # initial-margin rate: at a 5 % band B is the collateral


def coin_at(t: datetime) -> float:
    """The made-up equity in BTC: a slow rise with a wave on it."""
    m = (t - SNAPS_FROM).total_seconds() / 60
    return round(0.0100 + 0.00000002 * m + 0.000005 * math.sin(m / 90), 8)


def index_at(t: datetime) -> float:
    m = (t - SNAPS_FROM).total_seconds() / 60
    return round(45_000 + 50 * math.sin(m / 600), 1)


def snapshot(t: datetime) -> EquitySnapshot:
    return EquitySnapshot(t, "BTC", coin_at(t), coin_at(t), index_at(t), 0.0, 0.0)


def write_snapshots(root: Path, start: datetime = SNAPS_FROM, end: datetime = NOW) -> None:
    store = AccountStore(root)
    by_day: dict[date, list[EquitySnapshot]] = {}
    t = start
    while t <= end:
        by_day.setdefault(t.date(), []).append(snapshot(t))
        t += timedelta(minutes=1)
    for day, rows in by_day.items():
        store.write_day("BTC", day, rows)


def day_book(day: date) -> DayBook:
    t = midnight(day)
    coin = coin_at(t) if t >= SNAPS_FROM else 0.0098 + 0.0001 * (day - FIRST_BOOK).days
    usd = round(coin * (index_at(t) if t >= SNAPS_FROM else 45_000.0), 2)
    b = 0.05 * usd / RATE
    limits = day_limits(b, ConstitutionConfig(), places=2)  # a book from before #168: USD only
    return DayBook(
        asset="BTC",
        day=day,
        recorded_at=t + timedelta(seconds=5),
        currency="BTC",
        balance_coin=coin,
        day_start_balance=usd,
        dvol=45.0,
        week_start=week_start(day),
        config_version="2026-12-19",
        taken_at=t,
        margin_band_pct=0.05,
        im_rate=RATE,
        im_rate_source="get_margins",
        b_usd=b,
        daily_target_usd=limits.daily_target,
        daily_drawdown_usd=limits.daily_drawdown,
        weekly_goal_usd=limits.weekly_goal,
        weekly_drawdown_usd=limits.weekly_drawdown,
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    books = BooksStore(tmp_path)
    for day in BOOK_DAYS:
        books.write(day_book(day))
    write_snapshots(tmp_path)
    folder = tmp_path / "journal" / "BTC"
    folder.mkdir(parents=True)
    shutil.copy(JOURNAL, folder / JOURNAL.name)
    return tmp_path


def client_for(root: Path, now: datetime = NOW) -> TestClient:
    market = Market("BTC", candles(20, end=now), started=now)
    service = MarketService(market, quiet, clock=Clock(now))
    books = BooksStore(root)
    performance = Performance("BTC", books, AccountStore(root), JournalReader(root, "BTC", books))
    return TestClient(create_app(service, performance=performance))


def get(root: Path, period: str, unit: str = "btc", now: datetime = NOW) -> dict[str, Any]:
    with client_for(root, now) as client:
        response = client.get("/api/performance", params={"period": period, "unit": unit})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def usd_at(t: datetime) -> float:
    return coin_at(t) * index_at(t)


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_the_period_switch(root: Path) -> None:
    """Given snapshots every minute for 3 days, when the owner picks 8h, then the chart shows the
    last 8 hours and the tile shows that period's P&L in BTC and USD."""
    data = get(root, "8h")
    start = NOW - timedelta(hours=8)
    points = data["points"]
    assert data["start"] == iso(start)
    assert points[0] == {
        "time": iso(start),
        "pnl": 0.0,
        "balance": coin_at(start),
        "source": "snapshot",
    }
    assert points[-1]["time"] == iso(NOW)
    assert all(iso(start) <= p["time"] <= iso(NOW) for p in points)
    # the 0, then the last minute of each 2-minute bucket: 240 of them and 21:00 itself
    assert data["bucket_s"] == 120 and len(points) == 242
    tiles = data["tiles"]
    assert tiles["pnl_btc"] == round(coin_at(NOW) - coin_at(start), 8)
    assert tiles["pnl_usd"] == round(usd_at(NOW) - usd_at(start), 2)
    assert points[-1]["pnl"] == tiles["pnl_btc"]
    assert data["stale"] is False and data["age_s"] == 0.0


def test_from_the_start(root: Path) -> None:
    """When the owner picks All, then the line starts at the first book row (2026-12-18) at 0."""
    data = get(root, "all")
    first = data["points"][0]
    assert first == {
        "time": "2026-12-18T00:00:00.000Z",
        "pnl": 0.0,
        "balance": day_book(FIRST_BOOK).balance_coin,
        "source": "book",
    }
    assert data["start"] == "2026-12-18T00:00:00.000Z"
    assert data["first_book"] == "2026-12-18"
    # the books fill the days before the snapshots: Friday and Saturday 00:00, then snapshots
    books = [p["time"] for p in data["points"] if p["source"] == "book"]
    assert books == ["2026-12-18T00:00:00.000Z", "2026-12-19T00:00:00.000Z"]
    assert data["points"][-1]["time"] == iso(NOW)
    assert data["tiles"]["pnl_btc"] == round(coin_at(NOW) - day_book(FIRST_BOOK).balance_coin, 8)
    # trade 5992083 closed on 2026-12-18: one marker, on the point at or after its close
    [trade] = data["trades"]
    assert trade["trade_id"] == "5992083" and trade["side"] == "buy"
    assert trade["day"] == "2026-12-18"
    assert trade["at"] >= trade["closed_at"]
    assert trade["at"] in {p["time"] for p in data["points"]}
    assert trade["pnl_usd"] is not None and trade["pnl_usd"] < 0
    assert data["tiles"]["trades"] == 1 and data["tiles"]["losses"] == 1
    assert data["tiles"]["win_rate_pct"] == 0.0


def today_s_trade(root: Path, fee: float | None = None) -> None:
    """Trade 5992083 again, as if today (2026-12-22, its fills 20:15-20:40 UTC); with `fee`,
    every fill carries the exchange's fee (#215)."""
    lines = []
    for raw in JOURNAL.read_text().replace("2026-12-18", "2026-12-22").splitlines():
        record = json.loads(raw)
        if fee is not None and record.get("event") == "fill":
            record |= {"fee": fee, "fee_currency": "BTC", "liquidity": "T"}
        lines.append(json.dumps(record))
    (root / "journal" / "BTC" / "2026-12-22.jsonl").write_text("\n".join(lines) + "\n")


def test_today_s_trades_net_and_funding_add_up_to_the_account(root: Path) -> None:
    """#215: given today's trades, when the performance page loads, then the trades' net sum +
    funding & other equals the balance change since 00:00 (±0.5 USD), and the fees show."""
    today_s_trade(root)
    data = get(root, "8h")
    fees = data["tiles"]["fees_today"]
    [trade] = data["trades"]
    assert trade["day"] == "2026-12-22" and trade["fees_source"] == "estimated"
    assert trade["pnl_usd"] == round(trade["gross_pnl_usd"] - trade["fees_usd"], 2)
    assert trade["fees_usd"] == pytest.approx(0.0005 * 2 * 14_670, abs=0.01)
    assert fees["trades"] == 1 and fees["fees_source"] == "estimated"
    assert (fees["net_usd"], fees["fees_usd"]) == (trade["pnl_usd"], trade["fees_usd"])
    assert fees["gross_usd"] == trade["gross_pnl_usd"]
    account = data["tiles"]["today"]
    assert (fees["account_usd"], fees["account_btc"]) == (account["pnl_usd"], account["pnl_btc"])
    assert fees["net_usd"] + fees["other_usd"] == pytest.approx(fees["account_usd"], abs=0.5)
    assert fees["net_btc"] + fees["other_btc"] == pytest.approx(fees["account_btc"], abs=1e-8)
    # the period's fees: the closed trades of the last 8 hours
    assert data["tiles"]["fees_usd"] == trade["fees_usd"]


def test_the_exchange_s_fees_are_used_and_said(root: Path) -> None:
    today_s_trade(root, fee=0.0001)
    fees = get(root, "8h")["tiles"]["fees_today"]
    assert (fees["fees_btc"], fees["fees_source"]) == (0.0004, "exchange")
    assert fees["net_btc"] == round(fees["gross_btc"] - 0.0004, 8)


def test_no_trade_today_leaves_the_account_as_funding_and_other(root: Path) -> None:
    fees = get(root, "8h")["tiles"]["fees_today"]
    assert (fees["trades"], fees["fees_usd"], fees["net_usd"], fees["fees_source"]) == (
        0,
        0.0,
        0.0,
        None,
    )
    assert fees["other_btc"] == fees["account_btc"]


# --- the others ---------------------------------------------------------------------------------


def test_an_empty_history(tmp_path: Path) -> None:
    data = get(tmp_path, "1d")
    assert data["points"] == [] and data["trades"] == []
    assert (data["books_found"], data["snapshots_found"]) == (False, False)
    assert data["first_book"] is None and data["last_snapshot"] is None
    assert data["stale"] is False and data["age_s"] is None
    tiles = data["tiles"]
    assert tiles["pnl_btc"] is None and tiles["trades"] == 0 and tiles["win_rate_pct"] is None
    assert tiles["today"]["pnl_usd"] is None


def test_stale_data_says_its_age(root: Path) -> None:
    later = NOW + timedelta(minutes=10)
    data = get(root, "1h", now=later)
    assert data["stale"] is True and data["age_s"] == 600.0
    assert data["last_snapshot"] == iso(NOW)
    assert data["stale_after_s"] == 180.0
    # the period still shows what there is: 50 minutes of it
    assert data["points"][0]["time"] == iso(later - timedelta(hours=1))
    assert data["points"][-1]["time"] == iso(NOW)


def test_the_unit_switch(root: Path) -> None:
    btc, usd = get(root, "4h", "btc"), get(root, "4h", "usd")
    start = NOW - timedelta(hours=4)
    assert usd["unit"] == "usd" and btc["unit"] == "btc"
    assert [p["time"] for p in usd["points"]] == [p["time"] for p in btc["points"]]
    assert usd["points"][0]["pnl"] == 0.0
    assert usd["points"][-1]["pnl"] == round(usd_at(NOW) - usd_at(start), 2)
    assert btc["points"][-1]["pnl"] == round(coin_at(NOW) - coin_at(start), 8)
    # the balance stays in BTC and the tiles carry both units either way
    assert usd["points"][-1]["balance"] == btc["points"][-1]["balance"] == coin_at(NOW)
    assert usd["tiles"] == btc["tiles"]


def test_a_bad_period_or_unit_is_refused(root: Path) -> None:
    with client_for(root) as client:
        assert client.get("/api/performance", params={"period": "5h"}).status_code == 422
        assert client.get("/api/performance", params={"unit": "eur"}).status_code == 422


def test_the_buckets() -> None:
    assert bucket_for(timedelta(hours=1)) == timedelta(minutes=1)
    assert bucket_for(timedelta(hours=8)) == timedelta(minutes=2)
    assert bucket_for(timedelta(days=1)) == timedelta(minutes=5)
    assert bucket_for(timedelta(days=3)) == timedelta(minutes=15)
    assert bucket_for(timedelta(days=30)) == timedelta(hours=2)
    assert bucket_for(timedelta(days=3650)) == timedelta(days=1)
    t0 = datetime(2026, 12, 22, 12, 0, 30, tzinfo=UTC)
    times = [t0 + timedelta(minutes=n) for n in range(6)]
    # the first point (the 0), then the last of each 2-minute bucket, at its own time
    assert thin(times, timedelta(minutes=2)) == [0, 1, 3, 5]
    assert thin([], timedelta(minutes=1)) == []


def test_every_period_stays_under_the_points_cap(root: Path) -> None:
    for period in ("1h", "4h", "12h", "1d", "2d", "3d", "1w", "1M", "all"):
        points = get(root, period)["points"]
        assert 1 < len(points) <= MAX_POINTS + 1, period
        times = [p["time"] for p in points]
        assert times == sorted(set(times)), period


def test_the_books_fill_in_the_days_before_the_snapshots(root: Path) -> None:
    data = get(root, "1w")  # from Tuesday 2026-12-15 21:00: the books start on Friday
    sources = [p["source"] for p in data["points"]]
    assert sources[:2] == ["book", "book"] and set(sources[2:]) == {"snapshot"}
    assert data["points"][0]["time"] == "2026-12-18T00:00:00.000Z"
    assert data["points"][0]["pnl"] == 0.0
    second = day_book(date(2026, 12, 19))
    first = day_book(FIRST_BOOK)
    assert data["points"][1]["pnl"] == round(second.balance_coin - first.balance_coin, 8)


def test_books_only_before_the_first_snapshot(tmp_path: Path) -> None:
    books = BooksStore(tmp_path)
    for day in BOOK_DAYS[:2]:
        books.write(day_book(day))
    data = get(tmp_path, "all", now=datetime(2026, 12, 19, 12, 0, tzinfo=UTC))
    assert [p["source"] for p in data["points"]] == ["book", "book"]
    assert data["snapshots_found"] is False and data["books_found"] is True
    assert any("No equity snapshots yet" in m for m in data["missing"])


def test_a_deposit_is_kept_out_of_the_p_and_l(root: Path) -> None:
    before = get(root, "1h")
    at = NOW - timedelta(minutes=30)
    deposit = 0.001
    # the deposit lands in the balance from that minute on, and the books record it
    store = AccountStore(root)
    rows = store.read_day("BTC", NOW.date())
    moved = [replace(s, equity_coin=s.equity_coin + deposit, balance_coin=s.balance_coin + deposit)
             if s.time >= at else s for s in rows]  # fmt: skip
    store.write_day("BTC", NOW.date(), moved)
    BooksStore(root).add_transfer("BTC", Transfer(at, "BTC", deposit, deposit * index_at(at)))
    after = get(root, "1h")
    assert after["tiles"]["pnl_btc"] == before["tiles"]["pnl_btc"]
    assert after["points"][-1]["balance"] == round(coin_at(NOW) + deposit, 8)


def test_the_largest_drawdown() -> None:
    assert max_drawdown([0.0, 5.0, 2.0, 7.0, 1.0, 3.0]) == -6.0
    assert max_drawdown([0.0, 1.0, 2.0]) == 0.0
    assert max_drawdown([]) is None


def test_the_drawdown_tile_is_the_line_s_worst_fall(root: Path) -> None:
    data = get(root, "1d")
    start = NOW - timedelta(days=1)
    minutes = [start + timedelta(minutes=n) for n in range(24 * 60 + 1)]
    coin = [round(coin_at(t) - coin_at(start), 8) for t in minutes]
    assert data["tiles"]["max_drawdown_btc"] == round(max_drawdown(coin) or 0.0, 8)
    assert data["tiles"]["max_drawdown_btc"] < 0
    assert data["tiles"]["max_drawdown_usd"] < 0


def test_today_and_this_week_against_the_target_and_the_drawdown(root: Path) -> None:
    tiles = get(root, "1d")["tiles"]
    today, week = tiles["today"], tiles["week"]
    book = day_book(NOW.date())
    monday = day_book(date(2026, 12, 21))
    # In BTC (#168): these books are from before it, so their BTC figures are derived on read,
    # at the book's own index (its USD balance over its coin balance).
    assert today["pnl_btc"] == round(coin_at(NOW) - book.balance_coin, 8)
    assert week["pnl_btc"] == round(coin_at(NOW) - monday.balance_coin, 8)
    assert today["pnl_usd"] == round(today["pnl_btc"] * index_at(NOW), 2)  # the reference
    assert (today["target_pct"], today["drawdown_pct"]) == (1.0, 0.5)
    assert (week["target_pct"], week["drawdown_pct"]) == (3.0, 1.5)
    at_book = book.day_start_balance / book.balance_coin
    assert book.b_usd is not None and book.daily_target_usd is not None
    assert book.daily_drawdown_usd is not None
    target, drawdown = today["target_btc"], today["drawdown_btc"]
    assert target == round(book.daily_target_usd / at_book, 8)
    assert drawdown == round(book.daily_drawdown_usd / at_book, 8)
    assert today["target_usd"] == round(target * index_at(NOW), 2)
    b_btc = b_in_btc(book.b_usd, at_book)
    assert tiles["b"] == book.b_usd and tiles["b_btc"] == b_btc
    assert tiles["pnl_b_pct"] == round(tiles["pnl_btc"] / b_btc * 100, 3)
    pnl = today["pnl_btc"]
    if pnl > 0:
        assert today["of_target_pct"] == round(pnl / target * 100, 1)
        assert today["of_drawdown_pct"] is None
    else:
        assert today["of_drawdown_pct"] == round(pnl / drawdown * 100, 1)
        assert today["of_target_pct"] is None


# --- the store and who writes it ----------------------------------------------------------------


def test_the_store_keeps_one_snapshot_a_minute(tmp_path: Path) -> None:
    store = AccountStore(tmp_path)
    t = datetime(2026, 12, 22, 12, 0, 1, tzinfo=UTC)
    store.append("BTC", snapshot(t))
    store.append("BTC", snapshot(t + timedelta(seconds=30)))  # a retry in the same minute
    store.append("BTC", snapshot(t + timedelta(minutes=1)))
    rows = store.read_day("BTC", t.date())
    assert [r.time for r in rows] == [t + timedelta(seconds=30), t + timedelta(minutes=1)]
    assert store.path("BTC", t.date()) == (
        tmp_path / "account" / "BTC" / "date=2026-12-22" / "part.parquet"
    )
    later = t + timedelta(seconds=30)
    assert rows[0].equity_usd == pytest.approx(coin_at(later) * index_at(later))


def test_the_store_reads_across_days(tmp_path: Path) -> None:
    write_snapshots(tmp_path, NOW - timedelta(hours=26), NOW)
    store = AccountStore(tmp_path)
    assert store.days("BTC") == [date(2026, 12, 21), date(2026, 12, 22)]
    rows = store.read("BTC", NOW - timedelta(hours=25), NOW)
    assert rows[0].time == NOW - timedelta(hours=25) and rows[-1].time == NOW - timedelta(minutes=1)
    assert store.assets() == ["BTC"]


def test_retention_deletes_snapshots_past_two_years(tmp_path: Path) -> None:
    store = AccountStore(tmp_path)
    today = date(2026, 12, 22)
    old, kept = today - timedelta(days=731), today - timedelta(days=730)
    for day in (old, kept):
        store.append("BTC", snapshot(midnight(day)))
    assert clean_account(store, today, dry_run=True) == [("BTC", old)]
    assert store.days("BTC") == [old, kept]
    assert clean_account(store, today) == [("BTC", old)]
    assert store.days("BTC") == [kept]
    with pytest.raises(ValueError):
        AccountStore(tmp_path).delete_day("..", today)


def test_the_books_service_stores_the_minute_s_snapshot(tmp_path: Path) -> None:
    """The books service reads the account every minute (with the monitor's read-only key); the
    same reading is the minute's snapshot: no extra call to Deribit."""
    clock = test_books.Clock(test_books.at(test_books.FRIDAY, 0, 1))
    fake = test_books.FakeAccount(coin=0.01)
    recorder = test_books.BooksRecorder(
        BooksStore(tmp_path),
        "BTC",
        test_books.reader(fake, clock),
        test_books.dvol(test_books.NORMAL),
        clock=clock,
        snapshots=AccountStore(tmp_path),
    )
    asyncio.run(recorder.step())
    clock.now += timedelta(minutes=1)
    fake.coin = 0.0101
    calls = len(fake.requests)
    asyncio.run(recorder.step())
    [first, second] = AccountStore(tmp_path).read_day("BTC", test_books.FRIDAY)
    assert (first.equity_coin, second.equity_coin) == (0.01, 0.0101)
    assert second.balance_coin == 0.0101 and second.open_pnl_coin == 0.0
    assert second.index_usd == pytest.approx(test_books.PRICE)
    methods = [json.loads(r.content)["method"] for r in fake.requests[calls:]]
    assert methods.count("private/get_account_summary") == 1


def test_a_snapshot_splits_the_open_p_and_l_out_of_the_balance() -> None:
    t = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    reading = test_books.AccountReading(
        t, "BTC", 0.0105, 472.5, 0.001, open_pnl_usd=4.5, open_pnl_coin=0.0001, index_usd=45_000
    )
    snap = snapshot_of(reading)
    assert (snap.equity_coin, snap.balance_coin, snap.index_usd) == (0.0105, 0.0104, 45_000)
    assert (snap.open_pnl_coin, snap.open_pnl_usd) == (0.0001, 4.5)


def test_the_page_s_fixture_is_what_the_server_sends(root: Path) -> None:
    """`frontend/src/lib/performance.fixture.json` (the page's Vitest and Playwright tests) is
    this world as the server answers it, so the page is tested on the server's real shape.
    `ADL_WRITE_FIXTURES=1` writes it again."""
    answers = {
        "8h": get(root, "8h"),
        "8h_usd": get(root, "8h", "usd"),
        "all": get(root, "all"),
    }
    if os.environ.get("ADL_WRITE_FIXTURES"):
        PAGE_FIXTURE.write_text(json.dumps(answers, ensure_ascii=False) + "\n")
    assert json.loads(PAGE_FIXTURE.read_text()) == answers
