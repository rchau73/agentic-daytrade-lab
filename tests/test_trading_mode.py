"""Test mode (#227, PRD C12): the bot trades, test trades count in no metric, own limits.

One test per Gherkin scenario of the issue, named after it, then the switch's file, the journal's
tag, the constitution's test limits, the books, the monitor's API and the analyst.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.bot.trading_mode import (
    REREAD_EVERY,
    RuntimeMode,
    mode_path,
    read_mode,
    write_mode,
)
from agentic_daytrade_lab.monitor.account import AccountReading, account_data
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import (
    BooksRecorder,
    BooksStore,
    DayBook,
    Rate,
    books_state,
    open_book,
)
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.mode_ledger import LedgerReader, fold
from agentic_daytrade_lab.monitor.performance import Performance
from agentic_daytrade_lab.trading.constitution import (
    TEST_DRAWDOWN,
    AccountState,
    ConstitutionConfig,
    Intent,
    Order,
    Refused,
    c12_limits,
    check_order,
    close_all_due,
    drawdown_room,
)
from tests.test_bot import INSTRUMENT, NOON, RUN, World, open_trade, run
from tests.test_monitor import Clock, candles, quiet

CFG = ConstitutionConfig()
DAY = date(2026, 12, 18)
INDEX = 50_000.0
B_USD = 10_000.0
B_BTC = B_USD / INDEX  # 0.2 BTC: -0.5 % of it is -0.001 BTC, -50 USD at the index
FRESH = {
    "candles_30s": timedelta(seconds=1),
    "walls": timedelta(seconds=30),
    "flow": timedelta(milliseconds=500),
}
ENTRY = Order(Intent.ENTRY, amount=100.0)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 18, hour, minute, tzinfo=UTC)


def state(**fields: Any) -> AccountState:
    base: dict[str, Any] = {
        "b": B_USD,
        "b_btc": B_BTC,
        "day_pnl_btc": 0.0,
        "week_pnl_btc": 0.0,
        "open_slices": 0,
        "data_age": FRESH,
    }
    return AccountState(**{**base, **fields})


def line(journal: Path, record: dict[str, Any]) -> None:
    path = journal / "journal" / "BTC" / f"{DAY.isoformat()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(record) + "\n")


def a_trade(
    root: Path,
    number: int,
    opened: datetime,
    *,
    test: bool,
    fee: float = 0.0005,
    exit_price: float = INDEX,
    closed: bool = True,
) -> None:
    """A journaled trade: bought 1,000 USD at 50,000 and sold at `exit_price`, each fill paying
    `fee` BTC (the exchange's). At 50,000 out, it loses its two fees: -0.001 BTC, -50 USD."""
    mode = {"mode": "test"} if test else {}
    t = opened.isoformat()
    line(
        root,
        {
            "time": t,
            "event": "trade",
            "trade": number,
            "run": RUN,
            "direction": "buy",
            "decided_at": t,
            "range": [49_000, 50_100],
            "last_close": INDEX,
            **mode,
        },
    )
    t1 = (opened + timedelta(minutes=1)).isoformat()
    line(
        root,
        {
            "time": t1,
            "event": "fill",
            "trade": number,
            "kind": "entry",
            "label": "e",
            "amount": 1_000.0,
            "price": INDEX,
            "trade_id": f"{number}-1",
            "fee": fee,
            **mode,
        },
    )
    if not closed:
        return
    t2 = (opened + timedelta(minutes=10)).isoformat()
    line(
        root,
        {
            "time": t2,
            "event": "fill",
            "trade": number,
            "kind": "close",
            "label": "x",
            "amount": 1_000.0,
            "price": exit_price,
            "trade_id": f"{number}-2",
            "fee": fee,
            **mode,
        },
    )
    line(root, {"time": t2, "event": "trade closed", "trade": number, "reason": "x", **mode})


def a_book(root: Path, coin: float = 1.0) -> DayBook:
    """The day's book at 00:00: `coin` BTC of collateral at 50,000, B 10,000 USD (0.2 BTC)."""
    reading = AccountReading(at(0), "BTC", coin, coin * INDEX, 0.0, 0.0, 0.0, INDEX)
    book = open_book("BTC", at(0), reading, [65.6], Rate(0.10 * coin * INDEX / B_USD, "x"), CFG)
    assert isinstance(book, DayBook)
    BooksStore(root).write(book)
    return book


def now_reading(coin: float, open_coin: float = 0.0) -> AccountReading:
    return AccountReading(
        at(14), "BTC", coin, coin * INDEX, 0.0, open_coin * INDEX, open_coin, INDEX
    )


# --- the Gherkin scenarios ----------------------------------------------------------------------


class ModeWorld(World):
    """`test_bot`'s world, the bot reading the owner's switch from the settings folder."""

    async def start(self, now: datetime, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        self.bot = Bot(
            self.client,
            Stores(self.root, "BTC", INSTRUMENT),
            BotJournal(self.root, "BTC"),
            Control(self.root, "BTC"),
            trading_mode=RuntimeMode(self.root),
        )
        self.fake.now_ms = int(now.timestamp() * 1000)
        await self.bot.start(now)
        return self.bot


def test_a_test_trade_s_lines_say_test_and_the_counted_figures_do_not_move(
    tmp_path: Path,
) -> None:
    """Given the switch is `test`, when the bot opens a trade, then its journal lines carry
    `mode: "test"` and today's counted P&L, win rate and C3 used are unchanged after it closes."""

    async def scenario() -> None:
        write_mode(tmp_path, "test", NOON - timedelta(hours=1), by="owner")
        world = ModeWorld.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and trade.test
        assert world.events("bot")[0]["trading_mode"] == "test"
        await world.fire_stops(43_100.0)  # the test trade loses: its stops fire
        await world.close(43_120.0)
        assert bot.trade is None
        of_trade = [x for x in world.lines() if x.get("trade") == trade.trade]
        assert {x["event"] for x in of_trade} >= {"trade", "slice", "fill", "mark", "trade closed"}
        assert all(x.get("mode") == "test" for x in of_trade), "every line of it says test"

        # the account lost what the trade lost; the counted day did not
        ledger = LedgerReader(tmp_path, "BTC").read(DAY, DAY)
        lost, _ = ledger.realized(None, world.candles[-1].end)
        assert lost < 0
        world.fake.balance_usd = 1_000.0 + lost * world.fake.index_price
        later = world.candles[-1].end + timedelta(seconds=11)
        await world.tick(later)  # the balance and the test trades read again
        counted = bot.account_state(later)
        assert counted.day_pnl_btc == pytest.approx(0.0, abs=2e-8)
        assert counted.test_day_pnl_btc == pytest.approx(lost, abs=1e-8)
        assert close_all_due(counted, later, CFG) is None  # C3 used: nothing
        # the monitor: no counted trade, so no win rate; the test trade is apart
        day = JournalReader(tmp_path, "BTC").day(DAY, later)
        assert day.trades == [] and [t.trade_id for t in day.test_trades] == [str(trade.trade)]
        perf = Performance("BTC", journal=JournalReader(tmp_path, "BTC")).read("1d", "btc", later)
        assert perf.tiles.win_rate_pct is None and perf.tiles.trades == 0
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_test_loss_of_half_a_percent_stops_test_entries_not_the_counted_c3() -> None:
    """Given a test trade lost 0.5 % of B today, then no new test entry today, and the counted
    C3 shows 0 % used."""
    lost = c12_limits(B_BTC, CFG).daily_drawdown  # -0.5 % of B: -0.001 BTC
    assert lost == -0.001
    test = state(test=True, test_day_pnl_btc=lost, test_week_pnl_btc=lost)
    refused = check_order(test, ENTRY, NOON, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C12"
    assert "no test entries until 00:00 UTC" in refused.detail
    counted = state(test=False, test_day_pnl_btc=lost, test_week_pnl_btc=lost)
    assert check_order(counted, ENTRY, NOON, CFG).allowed  # the counted limits never see it
    # the top bar: the counted day is 0, C3 0 % used, not reached
    inputs = books_state(
        _store_with_book(), "BTC", at(14), now_reading(1.0 + lost), fold(_test_lines(lost))
    )
    shown = account_data(now_reading(1.0 + lost), inputs, at(14), CFG)
    assert shown.day_pnl_btc == 0.0 and shown.day_pnl_pct == 0.0
    assert shown.day_limit_reached is False
    assert shown.test_day_pnl_btc == lost


def test_switching_to_counted_keeps_the_open_trade_test(tmp_path: Path) -> None:
    """Given a test trade is open, when the owner switches to `counted`, then the open trade
    stays test until it closes and the next trade is counted."""

    async def scenario() -> None:
        write_mode(tmp_path, "test", NOON - timedelta(hours=1), by="owner")
        world = ModeWorld.at_noon(tmp_path)
        bot = await open_trade(world)
        first = bot.trade
        assert first is not None and first.test
        write_mode(tmp_path, "counted", world.candles[-1].end, by="owner")
        await world.tick(world.candles[-1].end + REREAD_EVERY + timedelta(seconds=1))
        [changed] = [x for x in world.events("bot") if x["status"] == "trading mode changed"]
        assert changed["trading_mode"] == "counted"
        assert f"the open trade {first.trade} stays test" in changed["reason"]
        assert bot.trade is first and first.test
        await world.fire_stops(43_100.0)
        await world.close(43_120.0)
        assert bot.trade is None
        assert all(x.get("mode") == "test" for x in world.lines() if x.get("trade") == first.trade)
        # the next look-to-buy opens a counted trade: its lines carry no mode
        for price in (43_450.0, 43_420.0, 43_400.0, 43_380.0, 43_360.0, 43_340.0, 43_320.0):
            await world.close(price, low=price - 10)
        opened = [x for x in world.events("trade") if x["trade"] != first.trade]
        assert opened, "a second trade opened"
        assert all("mode" not in x for x in world.lines() if x.get("trade") == opened[0]["trade"])
        assert bot.trade is not None and not bot.trade.test
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_counted_loss_and_a_test_loss_are_shown_apart(tmp_path: Path) -> None:
    """Given the day had a counted -100 USD and a test -50 USD, then the main day P&L shows -100
    and the Test panel -50, and the account's change is -150."""
    a_book(tmp_path)
    a_trade(tmp_path, 1, at(9), test=False, fee=0.001)  # two fees of 0.001: -0.002 BTC, -100 USD
    a_trade(tmp_path, 2, at(11), test=True)  # two fees of 0.0005: -0.001 BTC, -50 USD
    reading = now_reading(1.0 - 0.003)
    ledger = LedgerReader(tmp_path, "BTC")
    inputs = books_state(BooksStore(tmp_path), "BTC", at(14), reading, ledger.read(DAY, DAY))
    shown = account_data(reading, inputs, at(14), CFG)
    assert (shown.day_pnl_btc, shown.day_pnl) == (-0.002, -100.0)
    assert (shown.test_day_pnl_btc, shown.test_day_pnl) == (-0.001, -50.0)
    assert (shown.account_day_pnl_btc, shown.account_day_pnl) == (-0.003, -150.0)
    # the Performance page: counted only on the tiles, the Test panel apart
    perf = _performance(tmp_path, reading).read("1d", "btc", at(14))
    assert perf.tiles.today.pnl_usd == -100.0
    assert [t.trade_id for t in perf.trades] == ["1"]
    assert perf.tiles.fees_today is not None and perf.tiles.fees_today.trades == 1
    assert perf.tiles.fees_today.net_usd == -100.0
    assert perf.tiles.fees_today.account_usd == -100.0  # counted: the test trade is not "other"
    test = perf.test
    assert test is not None
    assert [t.trade_id for t in test.trades] == ["2"] and test.losses == 1 and test.wins == 0
    assert (test.today_btc, test.today_usd, test.pnl_usd) == (-0.001, -50.0, -50.0)
    assert test.daily_limit_btc == -0.001 and test.of_daily_pct == 100.0 and test.daily_reached
    assert test.mode == "counted"  # no switch file: counted


# --- the switch ---------------------------------------------------------------------------------


def test_no_switch_file_is_counted(tmp_path: Path) -> None:
    found = read_mode(tmp_path)
    assert (found.mode, found.source, found.problem) == ("counted", "default", None)


@pytest.mark.parametrize(
    "text", ["not json", "[]", '{"trading_mode": "paper"}', '{"trading_mode": null}']
)
def test_a_bad_switch_file_is_counted(tmp_path: Path, text: str) -> None:
    path = mode_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(text)
    found = read_mode(tmp_path)
    assert (found.mode, found.source) == ("counted", "default")
    assert found.problem is not None


def test_the_switch_is_written_atomically_and_read_back(tmp_path: Path) -> None:
    written = write_mode(tmp_path, "test", at(12), by="owner")
    assert (written.mode, written.source, written.by, written.changed_at) == (
        "test",
        "file",
        "owner",
        at(12),
    )
    folder = mode_path(tmp_path).parent
    assert [p.name for p in folder.iterdir()] == ["trading_mode.json"], "no temporary left"
    with pytest.raises(ValueError):
        write_mode(tmp_path, "paper", at(12), by="owner")  # type: ignore[arg-type]


def test_the_bot_rereads_the_switch_every_minute(tmp_path: Path) -> None:
    runtime = RuntimeMode(tmp_path)
    told = runtime.changed(at(12))
    assert told is not None and told.mode == "counted"
    write_mode(tmp_path, "test", at(12), by="owner")
    assert runtime.changed(at(12, 0) + timedelta(seconds=30)) is None  # not reread yet
    changed = runtime.changed(at(12, 1))
    assert changed is not None and changed.mode == "test"
    assert runtime.changed(at(12, 3)) is None  # told once


# --- the journal --------------------------------------------------------------------------------


def test_every_line_of_a_test_trade_is_tagged(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.test_trades.add(7)
    journal.write(
        at(12),
        "trade",
        trade=7,
        run=RUN,
        direction="buy",
        decided_at=at(12),
        range=[1, 2],
        last_close=1.5,
    )
    journal.write_line(
        at(12), json.dumps({"time": at(12).isoformat(), "event": "slice", "trade": 7})
    )
    journal.write(
        at(12),
        "trade",
        trade=8,
        run=RUN,
        direction="buy",
        decided_at=at(12),
        range=[1, 2],
        last_close=1.5,
    )
    journal.write(at(12), "bot", status="started")
    lines = list(journal.lines(DAY))
    assert [x.get("mode") for x in lines] == ["test", "test", None, None]


def test_a_restart_keeps_a_test_trade_test(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.test_trades.add(7)
    journal.write(
        at(12),
        "trade",
        trade=7,
        run=RUN,
        direction="buy",
        decided_at=at(12),
        range=[1, 2],
        last_close=1.5,
    )
    found = BotJournal(tmp_path, "BTC").open_trade(at(13))
    assert found is not None and found.test


# --- the constitution ---------------------------------------------------------------------------


def test_a_test_trade_s_cap_is_the_test_limits_room() -> None:
    counted = state(day_pnl_btc=-0.0009, test_day_pnl_btc=-0.0002)
    test = state(test=True, day_pnl_btc=-0.0009, test_day_pnl_btc=-0.0002)
    assert drawdown_room(counted, CFG) == pytest.approx(0.0001)
    assert drawdown_room(test, CFG) == pytest.approx(0.0008)


def test_the_test_week_stops_test_entries_until_monday() -> None:
    week = c12_limits(B_BTC, CFG).weekly_drawdown
    refused = check_order(state(test=True, test_week_pnl_btc=week), ENTRY, NOON, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C12"
    assert "until Monday 00:00 UTC" in refused.detail


def test_an_open_test_trade_closes_at_the_test_daily_drawdown() -> None:
    lost = c12_limits(B_BTC, CFG).daily_drawdown
    assert close_all_due(state(test=True, test_day_pnl_btc=lost), NOON, CFG) == TEST_DRAWDOWN
    assert close_all_due(state(test=False, test_day_pnl_btc=lost), NOON, CFG) is None


def test_the_other_rules_apply_to_a_test_trade() -> None:
    """C1, C2, C7, C10, C11 unchanged: a test entry is refused by each as a counted one is."""
    assert check_order(state(test=True, b=0.0), ENTRY, NOON, CFG).rule == "C1"  # type: ignore[union-attr]
    many = Order(Intent.ENTRY, amount=1_000_000.0)
    assert check_order(state(test=True), many, NOON, CFG).rule == "C2"  # type: ignore[union-attr]
    unprotected = Order(Intent.ENTRY, amount=100.0, has_stop=False)
    assert check_order(state(test=True), unprotected, NOON, CFG).rule == "C7"  # type: ignore[union-attr]
    assert check_order(state(test=True, data_age={}), ENTRY, NOON, CFG).rule == "C10"  # type: ignore[union-attr]
    assert check_order(state(test=True, kill_switch=True), ENTRY, NOON, CFG).rule == "C11"  # type: ignore[union-attr]


# --- the books ----------------------------------------------------------------------------------


def test_an_open_test_trade_s_floating_p_and_l_is_not_counted(tmp_path: Path) -> None:
    a_book(tmp_path)
    a_trade(tmp_path, 2, at(11), test=True, closed=False)  # entry fee 0.0005, still open
    reading = now_reading(1.0 - 0.0005 - 0.002, open_coin=-0.002)
    inputs = books_state(
        BooksStore(tmp_path), "BTC", at(14), reading, LedgerReader(tmp_path, "BTC").read(DAY, DAY)
    )
    assert inputs.day_pnl_btc == 0.0
    assert inputs.test_day_pnl_btc == -0.0025 and inputs.test_open_pnl_btc == -0.002
    shown = account_data(reading, inputs, at(14), CFG)
    assert shown.open_pnl_btc == 0.0, "the open position is the test trade's"


def test_the_day_s_book_records_the_test_p_and_l(tmp_path: Path) -> None:
    a_trade(tmp_path, 2, at(11), test=True)
    store = BooksStore(tmp_path)
    recorder = BooksRecorder(
        store, "BTC", "no key", lambda now: _closes(), ledger=LedgerReader(tmp_path, "BTC")
    )  # type: ignore[arg-type]
    tomorrow = DAY + timedelta(days=1)
    found = recorder._test_pnl(tomorrow, now_reading(0.999))
    assert found == -0.001
    book = open_book(
        "BTC", at(0), now_reading(0.999), [65.6], Rate(0.05, "x"), CFG, test_pnl_btc=found
    )
    assert isinstance(book, DayBook)
    assert (book.test_pnl_btc, book.test_pnl_usd) == (-0.001, -50.0)
    store.write(book)
    again = store.read("BTC", book.day)
    assert again is not None and again.test_pnl_btc == -0.001


# --- the monitor and the analyst ----------------------------------------------------------------


def test_the_switch_s_api(tmp_path: Path) -> None:
    market = Market("BTC", candles(20, end=NOON), started=NOON)
    manual = ManualPage(Channel(tmp_path / "bot", "BTC"), "BTC")  # #370: the write guard
    service = MarketService(market, quiet, clock=Clock(NOON), manual=manual)
    app = create_app(service, settings_root=tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        token = client.get("/api/manual/session").json()["token"]
        client.headers.update({"Origin": "http://127.0.0.1:8000", "X-ADL-Token": token})
        assert client.get("/api/settings/trading-mode").json()["mode"] == "counted"
        answer = client.post("/api/settings/trading-mode", json={"mode": "test"})
        assert answer.status_code == 200, answer.text
        assert answer.json()["mode"] == "test" and answer.json()["source"] == "file"
        assert read_mode(tmp_path).mode == "test"
        assert client.post("/api/settings/trading-mode", json={"mode": "x"}).status_code == 422
        refused = client.post("/api/settings/trading-mode", json={"mode": "test", "path": "/"})
        assert refused.status_code == 422


def test_the_chart_marks_a_test_trade(tmp_path: Path) -> None:
    from agentic_daytrade_lab.monitor.trades import TradeJournal, trade_event

    mark = {
        "event": "mark",
        "kind": "entry",
        "mark_time": at(12).isoformat(),
        "price": 1.0,
        "side": "buy",
        "label": "E1",
        "trade": 7,
    }
    assert trade_event({**mark, "mode": "test"}).mode == "test"  # type: ignore[union-attr]
    assert trade_event(mark).mode == "counted"  # type: ignore[union-attr]
    assert TradeJournal(tmp_path, "BTC").snapshot(at(12))  # no journal: still answers


def test_the_analyst_leaves_test_trades_out(tmp_path: Path) -> None:
    a_trade(tmp_path, 1, at(9), test=False)
    a_trade(tmp_path, 2, at(11), test=True)
    assert [t.trade_id for t in read_trades(tmp_path, "BTC", DAY, DAY)] == ["1"]


# --- helpers ------------------------------------------------------------------------------------


def _store_with_book() -> BooksStore:
    import tempfile

    root = Path(tempfile.mkdtemp())
    a_book(root)
    return BooksStore(root)


def _test_lines(lost: float) -> list[dict[str, Any]]:
    """A test trade that lost `lost` BTC in its fees alone (bought and sold at 50,000)."""
    fee = -lost / 2
    t = at(11).isoformat()
    return [
        {"time": t, "event": "trade", "trade": 2, "direction": "buy", "mode": "test"},
        {
            "time": t,
            "event": "fill",
            "trade": 2,
            "kind": "entry",
            "amount": 1_000.0,
            "price": INDEX,
            "fee": fee,
            "mode": "test",
        },
        {
            "time": t,
            "event": "fill",
            "trade": 2,
            "kind": "close",
            "amount": 1_000.0,
            "price": INDEX,
            "fee": fee,
            "mode": "test",
        },
        {"time": t, "event": "trade closed", "trade": 2, "mode": "test"},
    ]


def _performance(root: Path, reading: AccountReading) -> Performance:
    """The page over the books and the journal, today's equity the snapshot `reading` is."""
    from agentic_daytrade_lab.data.store import AccountStore
    from agentic_daytrade_lab.monitor.books import snapshot_of

    snapshots = AccountStore(root)
    snapshots.append(
        "BTC", snapshot_of(AccountReading(at(0), "BTC", 1.0, INDEX, 0.0, 0.0, 0.0, INDEX))
    )
    snapshots.append("BTC", snapshot_of(reading))
    return Performance(
        "BTC",
        books=BooksStore(root),
        snapshots=snapshots,
        journal=JournalReader(root, "BTC", BooksStore(root)),
        settings_root=root,
    )


def _closes() -> list[float]:
    return [65.6]
