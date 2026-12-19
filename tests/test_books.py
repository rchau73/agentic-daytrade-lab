"""The books at 00:00 UTC (#106, #152): the DVOL margin band, the collateral, the initial-margin
rate, B and the limits, the day and week P&L, and deposits or withdrawals flagged; a late book
when 00:00 UTC was missed (#123).

No network: the account is an `httpx.MockTransport` (the credentials here are made up), and the
DVOL closes are given or served by a mock of Deribit's public answer.
"""

import asyncio
import json
import logging
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.bot.sizing import slice_size
from agentic_daytrade_lab.monitor.account import (
    AccountReading,
    AccountService,
    DeribitAccount,
    account_data,
)
from agentic_daytrade_lab.monitor.books import (
    BOOK_SCHEMA,
    LATE_BOOK,
    BooksRecorder,
    BooksStore,
    DayBook,
    Transfer,
    books_inputs,
    books_state,
    deribit_dvol,
    dvol_closes,
    late_gap,
    transfer_between,
    week_start,
)
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Intent,
    Order,
    Refused,
    b_in_btc,
    check_order,
    day_limits,
)

CFG = ConstitutionConfig()
CLIENT_ID = "fake-books-client-id-41c2"
SECRET = "fake-books-client-secret-8e0d"
TOKEN = "fake-books-token-6a17"
PRICE = 100_000.0  # USD per BTC in the fake account
NORMAL = [40.0, 42.0, 45.0]  # DVOL daily closes: the last, 45, is in the 5 % band
RATE = 0.05  # the fake's initial-margin rate: at 5 % B is the collateral (5 % / 5 %)
THURSDAY = date(2026, 12, 17)
FRIDAY = date(2026, 12, 18)
SUNDAY = date(2026, 12, 20)
MONDAY = date(2026, 12, 21)
TUESDAY = date(2026, 12, 22)


def at(day: date, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class FakeAccount:
    """Deribit's account summary for a BTC account: `coin` BTC at `PRICE`, `margin` initial
    margin (0: no position). `fail` errors that many reads; `scope` is the token's. `rate` is
    the perpetual's initial-margin rate `get_margins` answers with; `margins_fail` makes it err.
    """

    def __init__(
        self,
        coin: float = 0.01,
        scope: str = "account:read",
        fail: int = 0,
        rate: float = RATE,
        margins_fail: bool = False,
    ) -> None:
        self.coin = coin
        self.margin = 0.0
        self.scope = scope
        self.fail = fail
        self.rate = rate
        self.margins_fail = margins_fail
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        method = body["method"]
        if method == "public/auth":
            result: dict[str, Any] = {
                "access_token": TOKEN,
                "expires_in": 900,
                "scope": self.scope,
            }
        elif method == "private/get_account_summary":
            if self.fail > 0:
                self.fail -= 1
                error = {"code": 13009, "message": "unauthorized"}
                return httpx.Response(
                    400, json={"jsonrpc": "2.0", "id": body["id"], "error": error}
                )
            result = {
                "currency": "BTC",
                "margin_balance": self.coin,
                "total_margin_balance_usd": self.coin * PRICE,
                "initial_margin": self.margin,
            }
        elif method == "private/get_position":  # #136: flat, no floating P&L
            result = {"instrument_name": "BTC-PERPETUAL", "size": 0.0, "floating_profit_loss": 0.0}
        elif method == "public/get_index_price":
            result = {"index_price": PRICE, "estimated_delivery_price": PRICE}
        elif method == "private/get_margins":  # #152: margins in BTC for `amount` USD at `price`
            if self.margins_fail:
                error = {"code": 13021, "message": "forbidden"}
                return httpx.Response(
                    400, json={"jsonrpc": "2.0", "id": body["id"], "error": error}
                )
            params = body["params"]
            margin = self.rate * params["amount"] / params["price"]
            result = {"buy": margin, "sell": margin * 0.99, "min_price": 1.0, "max_price": 2.0}
        else:
            return httpx.Response(400, json={"error": {"code": -32601, "message": "not found"}})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


def reader(fake: FakeAccount, clock: Clock) -> DeribitAccount:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return DeribitAccount(SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", http, clock=clock)


def dvol(closes: list[float]) -> Any:
    async def source(now: datetime) -> list[float]:
        return list(closes)

    return source


def recorder(
    tmp_path: Path, fake: FakeAccount, clock: Clock, closes: list[float] = NORMAL
) -> BooksRecorder:
    return BooksRecorder(
        BooksStore(tmp_path), "BTC", reader(fake, clock), dvol(closes), clock=clock
    )


def reading(when: datetime, coin: float, margin: float | None = 0.0) -> AccountReading:
    return AccountReading(when, "BTC", coin, coin * PRICE, margin)


def book(day: date, start: float, band: float = 0.05, rate: float = RATE) -> DayBook:
    """A book as the recorder writes it (#152, #168): B = band x start / rate, the limits in % of
    B, and B and the limits in BTC at the index PRICE."""
    b = float(round(band * start / rate))
    limits = day_limits(b, CFG, places=2)
    b_btc = b_in_btc(b, PRICE)
    limits_btc = day_limits(b_btc, CFG)
    return DayBook(
        asset="BTC",
        day=day,
        recorded_at=at(day, 0, 0, 5),
        currency="BTC",
        balance_coin=start / PRICE,
        day_start_balance=start,
        dvol=45.0,
        week_start=week_start(day),
        config_version=CFG.version,
        margin_band_pct=band,
        im_rate=rate,
        im_rate_source="get_margins",
        b_usd=b,
        daily_target_usd=limits.daily_target,
        daily_drawdown_usd=limits.daily_drawdown,
        weekly_goal_usd=limits.weekly_goal,
        weekly_drawdown_usd=limits.weekly_drawdown,
        index_usd=PRICE,
        day_start_equity_btc=start / PRICE,
        b_btc=b_btc,
        daily_target_btc=limits_btc.daily_target,
        daily_drawdown_btc=limits_btc.daily_drawdown,
        weekly_goal_btc=limits_btc.weekly_goal,
        weekly_drawdown_btc=limits_btc.weekly_drawdown,
    )


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_b_at_00_00(tmp_path: Path) -> None:
    """Scenario: B at 00:00 (#106, updated by #152). Given a collateral of 1,000 USD at 00:00
    UTC, DVOL 45 (the 5 % band) and an initial-margin rate of 5 %, then B is 1,000 USD for the
    day, and the book holds the band, the rate, B and the limits."""
    clock = Clock(at(FRIDAY, 0, 0, 5))
    books = recorder(tmp_path, FakeAccount(coin=0.01), clock)
    asyncio.run(books.step())
    written = BooksStore(tmp_path).read("BTC", FRIDAY)
    assert written is not None
    assert written.day_start_balance == 1_000.0 and written.margin_band_pct == 0.05
    assert written.im_rate == pytest.approx(RATE) and written.im_rate_source == "get_margins"
    assert written.b_usd == 1_000.0
    assert (written.daily_target_usd, written.daily_drawdown_usd) == (10.0, -5.0)
    assert (written.weekly_goal_usd, written.weekly_drawdown_usd) == (30.0, -15.0)
    assert written.band_pct is None and written.b is None  # the pre-#152 fields: history only
    # #168: B fixed in BTC at the index read with the balance, the limits in BTC
    assert written.index_usd == PRICE and written.day_start_equity_btc == 0.01
    assert written.b_btc == 0.01
    assert (written.daily_target_btc, written.daily_drawdown_btc) == (0.0001, -0.00005)
    assert (written.weekly_goal_btc, written.weekly_drawdown_btc) == (0.0003, -0.00015)
    assert (tmp_path / "books" / "BTC" / "2026-12-18.parquet").exists()
    # and the monitor's top bar shows it
    inputs = books_state(BooksStore(tmp_path), "BTC", at(FRIDAY, 9), reading(at(FRIDAY, 9), 0.01))
    data = account_data(None, inputs, at(FRIDAY, 9), CFG)
    assert data.b == 1_000.0 and data.margin_band_pct == 0.05 and data.day_pnl_btc == 0.0
    assert data.b_btc == 0.01


def test_the_day_against_its_limits(tmp_path: Path) -> None:
    """Scenario: the day against its limits (#152 numbers, in BTC since #168). Given B = 1,000
    USD (0.01 BTC) and the equity 0.0000375 BTC below the day's start, then the top bar shows
    -0.0000375 BTC (-3.75 USD at the index), -0.375 % of B (amber at 75 % of the -0.5 %
    drawdown: the page), 0.0000125 BTC (1.25 USD) left to the drawdown."""
    store = BooksStore(tmp_path)
    store.write(book(MONDAY, 1_000.0))
    store.write(book(TUESDAY, 1_000.0))
    clock = Clock(at(TUESDAY, 14))
    fake = FakeAccount(coin=0.0099625)  # 996.25 USD
    service = AccountService("BTC", reader(fake, clock), books_inputs(store, "BTC"), clock=clock)
    asyncio.run(service.poll())
    data = service.messages()[0].data
    assert data.b == 1_000.0 and data.b_btc == 0.01 and data.index_usd == PRICE
    assert data.day_pnl_btc == -0.0000375 and data.week_pnl_btc == -0.0000375
    assert data.day_limit_btc == -0.00005 and data.day_target_btc == 0.0001
    assert data.to_day_limit_btc == 0.0000125 and data.to_day_target_btc == 0.0001375
    assert data.day_pnl == -3.75 and data.day_pnl_pct == pytest.approx(-0.375)
    assert data.week_pnl == -3.75 and data.week_goal == 3.0 and data.week_goal_usd == 30.0
    assert data.day_limit == 0.5 and data.day_limit_usd == -5.0
    assert data.to_day_limit == 1.25 and data.to_day_target == 13.75
    assert data.day_pnl_pct is not None
    assert -data.day_pnl_pct / data.day_limit >= 0.75  # the page's amber threshold
    assert data.day_limit_reached is False
    assert data.missing == [] and data.flags == []


def test_the_week_starts_on_monday(tmp_path: Path) -> None:
    """Scenario: the week starts on Monday. Given Monday 00:00 UTC, then the week's P&L resets and
    the weekly drawdown is -1.5 % of that day's B (#152)."""
    store = BooksStore(tmp_path)
    store.write(book(date(2026, 12, 14), 2_000.0))  # last week's Monday: a bad week since
    store.write(book(SUNDAY, 1_400.0))
    sunday = books_state(store, "BTC", at(SUNDAY, 23, 59), reading(at(SUNDAY, 23, 59), 0.0125))
    assert sunday.week_pnl_btc == pytest.approx(-0.0075)  # 0.0125 against last Monday's 0.02

    clock = Clock(at(MONDAY, 0, 0, 5))
    asyncio.run(recorder(tmp_path, FakeAccount(coin=0.0125), clock).step())
    monday = store.read("BTC", MONDAY)
    assert monday is not None and monday.week_start == MONDAY and monday.b_usd == 1_250.0
    assert monday.weekly_drawdown_usd == -18.75 and monday.weekly_drawdown_btc == -0.0001875
    now = at(MONDAY, 0, 1)
    inputs = books_state(store, "BTC", now, reading(now, 0.0125))
    assert inputs.week_pnl_btc == 0.0 and inputs.day_pnl_btc == 0.0  # the week resets
    # The weekly drawdown is -1.5 % of Monday's B (0.0125 BTC): -0.0001875 BTC.
    state = AccountState(
        b=1_250.0,
        b_btc=0.0125,
        day_pnl_btc=-0.00001,
        week_pnl_btc=-0.0001875,
        open_slices=0,
        data_age={},
        limits=monday.limits,
    )
    refused = check_order(state, Order(Intent.ENTRY, amount=10.0), now, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C5"


# --- the band ----------------------------------------------------------------------------------


def test_the_band_is_the_last_daily_close(tmp_path: Path) -> None:
    """#152: the band follows the last completed DVOL close, with no confirmation."""
    store = BooksStore(tmp_path)
    clock = Clock(at(THURSDAY, 0, 1))
    asyncio.run(recorder(tmp_path, FakeAccount(coin=0.01), clock, [45.0, 62.0]).step())
    clock.now = at(FRIDAY, 0, 1)
    asyncio.run(recorder(tmp_path, FakeAccount(coin=0.01), clock, [45.0, 62.0, 75.0]).step())
    thursday, friday = store.read("BTC", THURSDAY), store.read("BTC", FRIDAY)
    assert thursday is not None and thursday.margin_band_pct == 0.10
    assert thursday.b_usd == 2_000.0
    assert friday is not None and friday.margin_band_pct == 0.15 and friday.b_usd == 3_000.0
    assert friday.dvol == 75.0


def test_dvol_closes_leave_out_the_forming_day() -> None:
    """Deribit's answer (recorded 2026-12-18, rows [ms, open, high, low, close]): today's candle,
    still forming at 00:00, is left out."""
    result = {
        "data": [
            [1797465600000, 73.98, 74.03, 64.23, 68.12],  # 2026-12-17
            [1797379200000, 73.66, 82.34, 71.6, 73.98],  # 2026-12-16, out of order on purpose
            [1797552000000, 68.12, 68.12, 65.63, 67.69],  # 2026-12-18: forming at 00:00:05
        ],
        "continuation": None,
    }
    assert dvol_closes(result, at(FRIDAY, 0, 0, 5)) == [73.98, 68.12]
    assert dvol_closes(result, at(SUNDAY)) == [73.98, 68.12, 67.69]


def test_the_dvol_is_read_from_deribits_public_api_without_a_key() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        rows = [[1797465600000, 1.0, 1.0, 1.0, 48.5]]  # 2026-12-17
        return httpx.Response(200, json={"jsonrpc": "2.0", "result": {"data": rows}})

    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    closes = asyncio.run(deribit_dvol(http, "BTC")(at(FRIDAY, 0, 0, 5)))
    assert closes == [48.5]
    (request,) = seen
    assert request.url.host == "www.deribit.com"
    assert request.url.path == "/api/v2/public/get_volatility_index_data"
    assert request.url.params["currency"] == "BTC" and request.url.params["resolution"] == "1D"
    assert "Authorization" not in request.headers


# --- before the first 00:00, and missed days ---------------------------------------------------


def test_first_run_with_no_books_yet_shows_why_and_does_not_crash(tmp_path: Path) -> None:
    clock = Clock(at(FRIDAY, 14))
    service = AccountService(
        "BTC",
        reader(FakeAccount(), clock),
        books_inputs(BooksStore(tmp_path), "BTC"),
        clock=clock,
    )
    asyncio.run(service.poll())
    data = service.messages()[0].data
    assert data.connected is True and data.balance == 1_000.0
    assert data.b is None and data.margin_band_pct is None
    assert data.day_pnl is None and data.week_pnl is None
    assert any("No book for 2026-12-18" in m for m in data.missing)
    assert any("no book for Monday 2026-12-14" in m for m in data.missing)


# --- a late book (#123, C8) ---------------------------------------------------------------------


def test_a_restart_after_00_00(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Scenario: a restart after 00:00. Given the books service starts at 14:39 UTC and the day
    has no book, then a book is recorded with the balance at 14:39, the band from the last DVOL
    close, marked late, and the bot can size slices that day."""
    caplog.set_level(logging.INFO)
    clock = Clock(at(FRIDAY, 14, 39, 2))
    asyncio.run(recorder(tmp_path, FakeAccount(coin=0.0105), clock).step())  # 1,050 USD at 14:39
    store = BooksStore(tmp_path)
    written = store.read("BTC", FRIDAY)
    assert written is not None
    assert written.late is True and written.taken_at == at(FRIDAY, 14, 39, 2)
    assert written.day_start_balance == pytest.approx(1_050.0)
    assert written.dvol == 45.0 and written.margin_band_pct == 0.05  # the last close
    assert written.b_usd == 1_050.0
    # The gap is recorded in the books log, and logged.
    (line,) = store.log("BTC", FRIDAY)
    assert line["event"] == LATE_BOOK
    assert line["text"] == "day book late at 14:39 UTC; 00:00 → 14:39 not in the day's P&L"
    assert line["gap_from"] == "2026-12-18T00:00:00+00:00"
    assert line["gap_to"] == "2026-12-18T14:39:02+00:00"
    assert "00:00 → 14:39 not in the day's P&L" in caplog.text
    # The day P&L counts from the late book; B is there to size slices with.
    now = at(FRIDAY, 15)
    inputs = books_state(store, "BTC", now, reading(now, 0.0100))
    assert inputs.day_start_balance == pytest.approx(1_050.0) and inputs.margin_band_pct == 0.05
    assert inputs.day_pnl_btc == pytest.approx(-0.0005)
    assert inputs.book_late is True and inputs.book_taken_at == at(FRIDAY, 14, 39, 2)
    assert not any("No book for" in m for m in inputs.missing or ())
    data = account_data(None, inputs, now, CFG)
    assert data.b == 1_050.0 and data.day_pnl_pct == pytest.approx(-50.0 / 1_050.0 * 100)
    assert data.book_late is True and data.book_taken_at == at(FRIDAY, 14, 39, 2)
    size = slice_size(data.b, CFG)  # the bot's sizing (#109, #152)
    assert size.amount == 210.0  # B / 5 of notional


def test_an_on_time_book_is_never_replaced(tmp_path: Path) -> None:
    """Scenario: an on-time book is never replaced. Given the book was recorded at 00:00, when the
    service restarts at 14:39, then the book stays as recorded."""
    clock = Clock(at(FRIDAY, 0, 0, 5))
    asyncio.run(recorder(tmp_path, FakeAccount(coin=0.01), clock).step())
    store = BooksStore(tmp_path)
    before = store.read("BTC", FRIDAY)
    assert before is not None and before.late is False and before.taken_at == at(FRIDAY, 0, 0, 5)
    written = store.path("BTC", FRIDAY).stat().st_mtime_ns
    clock.now = at(FRIDAY, 14, 39)
    restarted = recorder(tmp_path, FakeAccount(coin=0.02), clock)  # a new process, more money
    asyncio.run(restarted.step())
    clock.now = at(FRIDAY, 14, 40)
    asyncio.run(restarted.step())
    assert store.read("BTC", FRIDAY) == before
    assert store.path("BTC", FRIDAY).stat().st_mtime_ns == written
    assert store.log("BTC", FRIDAY) == []


def test_a_late_monday(tmp_path: Path) -> None:
    """Scenario: a late Monday. Given Monday's book is late at 09:10 UTC, then the week starts
    from that book."""
    store = BooksStore(tmp_path)
    store.write(book(SUNDAY, 1_400.0))
    clock = Clock(at(MONDAY, 9, 10))
    fake = FakeAccount(coin=0.012)  # 1,200 USD at 09:10
    books = recorder(tmp_path, fake, clock)
    asyncio.run(books.step())
    monday = store.read("BTC", MONDAY)
    assert monday is not None and monday.late and monday.week_start == MONDAY
    assert monday.day_start_balance == pytest.approx(1_200.0)
    now = at(MONDAY, 12)
    inputs = books_state(store, "BTC", now, reading(now, 0.0125))
    assert inputs.week_pnl_btc == pytest.approx(0.0005)
    assert inputs.day_pnl_btc == pytest.approx(0.0005)
    clock.now = at(TUESDAY, 0, 0, 5)  # Tuesday on time: still Monday's week
    asyncio.run(books.step())
    tuesday = store.read("BTC", TUESDAY)
    assert tuesday is not None and not tuesday.late and tuesday.week_start == MONDAY
    now = at(TUESDAY, 12)
    inputs = books_state(store, "BTC", now, reading(now, 0.013))
    assert inputs.week_pnl_btc == pytest.approx(0.001)  # from Monday's late 0.012, not Sunday's


def test_a_late_book_is_retried_each_minute_until_written(tmp_path: Path) -> None:
    """A failed read or DVOL past the grace: no book yet, the next minute tries again."""
    clock = Clock(at(FRIDAY, 14, 39))
    books = recorder(tmp_path, FakeAccount(coin=0.01, fail=1), clock)
    asyncio.run(books.step())
    assert BooksStore(tmp_path).read("BTC", FRIDAY) is None
    clock.now = at(FRIDAY, 14, 40)
    asyncio.run(books.step())
    written = BooksStore(tmp_path).read("BTC", FRIDAY)
    assert written is not None and written.late and written.taken_at == at(FRIDAY, 14, 40)


def test_within_the_grace_the_book_is_on_time(tmp_path: Path) -> None:
    clock = Clock(at(FRIDAY, 0, 10))
    asyncio.run(recorder(tmp_path, FakeAccount(), clock).step())
    written = BooksStore(tmp_path).read("BTC", FRIDAY)
    assert written is not None and written.late is False
    assert BooksStore(tmp_path).log("BTC", FRIDAY) == []
    clock.now = at(SUNDAY, 0, 10, 1)  # a second past the grace
    asyncio.run(recorder(tmp_path, FakeAccount(), clock).step())
    sunday = BooksStore(tmp_path).read("BTC", SUNDAY)
    assert sunday is not None and sunday.late is True


def test_a_book_before_123_reads_as_on_time(tmp_path: Path) -> None:
    """Old rows have neither `late` nor `taken_at`: they read as on time, taken_at None."""
    old_schema = pa.schema([f for f in BOOK_SCHEMA if f.name not in ("late", "taken_at")])
    row = {k: v for k, v in asdict(book(FRIDAY, 1_000.0)).items() if k in old_schema.names}
    store = BooksStore(tmp_path)
    store.path("BTC", FRIDAY).parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([row], schema=old_schema), store.path("BTC", FRIDAY))
    read = store.read("BTC", FRIDAY)
    assert read is not None and read.late is False and read.taken_at is None
    assert read.day_start_balance == 1_000.0
    inputs = books_state(store, "BTC", at(FRIDAY, 9), reading(at(FRIDAY, 9), 0.01))
    assert inputs.book_late is False and inputs.book_taken_at is None
    data = account_data(None, inputs, at(FRIDAY, 9), CFG)
    assert data.book_late is False and data.book_taken_at is None


def test_the_gap_line_names_the_minutes_left_out() -> None:
    late = DayBook(**{**asdict(book(FRIDAY, 1_000.0)), "late": True, "taken_at": at(FRIDAY, 9, 5)})
    assert late_gap(late) == "day book late at 09:05 UTC; 00:00 → 09:05 not in the day's P&L"


def test_a_deposit_after_a_late_book_is_still_flagged_and_kept_out(tmp_path: Path) -> None:
    """Deposits are still flagged with a late book; one before it is in the start balance."""
    store = BooksStore(tmp_path)
    clock = Clock(at(FRIDAY, 14, 38))
    fake = FakeAccount(coin=0.005)
    books = recorder(tmp_path, fake, clock)
    asyncio.run(books.step())  # the late book: 500 USD
    fake.coin = 0.01  # +0.005 BTC with no position open: a deposit
    clock.now = at(FRIDAY, 14, 39)
    asyncio.run(books.step())
    (deposit,) = store.transfers("BTC", FRIDAY)
    assert deposit.excluded
    late = store.read("BTC", FRIDAY)
    assert late is not None and late.late and late.day_start_balance == pytest.approx(500.0)
    now = at(FRIDAY, 15)
    inputs = books_state(store, "BTC", now, reading(now, 0.0099))
    assert inputs.day_pnl_btc == pytest.approx(-0.0001)  # not +0.0049: the deposit is not P&L
    (flag,) = inputs.flags
    assert flag.startswith("Deposit of +0.005000 BTC") and "kept out of the P&L" in flag


def test_a_failed_read_at_00_00_is_retried_the_next_minute(tmp_path: Path) -> None:
    clock = Clock(at(FRIDAY, 0, 0, 5))
    books = recorder(tmp_path, FakeAccount(fail=1), clock)
    asyncio.run(books.step())
    assert BooksStore(tmp_path).read("BTC", FRIDAY) is None
    clock.now = at(FRIDAY, 0, 1, 5)
    asyncio.run(books.step())
    assert BooksStore(tmp_path).read("BTC", FRIDAY) is not None


def test_no_dvol_close_no_book(tmp_path: Path) -> None:
    clock = Clock(at(FRIDAY, 0, 0, 5))
    asyncio.run(recorder(tmp_path, FakeAccount(), clock, closes=[]).step())
    assert BooksStore(tmp_path).read("BTC", FRIDAY) is None


def test_a_key_that_can_trade_records_nothing(tmp_path: Path) -> None:
    clock = Clock(at(FRIDAY, 0, 0, 5))
    fake = FakeAccount(scope="account:read trade:read_write")
    books = recorder(tmp_path, fake, clock)
    asyncio.run(books.step())
    asyncio.run(books.step())
    assert BooksStore(tmp_path).read("BTC", FRIDAY) is None
    assert [json.loads(r.content)["method"] for r in fake.requests] == ["public/auth"]


def test_no_key_records_nothing(tmp_path: Path) -> None:
    books = BooksRecorder(
        BooksStore(tmp_path), "BTC", "account not connected", dvol(NORMAL), Clock(at(FRIDAY))
    )
    asyncio.run(books.step())
    assert not (tmp_path / "books").exists()


# --- deposits and withdrawals -------------------------------------------------------------------


def test_a_deposit_is_flagged_and_kept_out_of_the_pnl(tmp_path: Path) -> None:
    store = BooksStore(tmp_path)
    clock = Clock(at(FRIDAY, 0, 0, 5))
    fake = FakeAccount(coin=0.01)
    books = recorder(tmp_path, fake, clock)
    asyncio.run(books.step())  # the book: 1,000 USD
    clock.now = at(FRIDAY, 13, 4)
    asyncio.run(books.step())
    fake.coin = 0.02  # +0.01 BTC with no position open: a deposit
    clock.now = at(FRIDAY, 13, 5)
    asyncio.run(books.step())
    (deposit,) = store.transfers("BTC", FRIDAY)
    assert deposit.amount_coin == pytest.approx(0.01)
    assert deposit.amount_usd == pytest.approx(1_000.0) and deposit.excluded
    now = at(FRIDAY, 14)
    inputs = books_state(store, "BTC", now, reading(now, 0.0195))  # then -0.0005 of trading
    assert inputs.day_pnl_btc == pytest.approx(-0.0005)  # not +0.0095: the deposit is not P&L
    (flag,) = inputs.flags
    assert flag.startswith("Deposit of +0.010000 BTC (+1,000.00 USD)")
    assert "kept out of the P&L" in flag
    data = account_data(None, inputs, now, CFG)
    assert data.flags == [flag]


def test_a_withdrawal_is_flagged_but_stays_counted() -> None:
    """The books cannot tell a withdrawal from a quick losing round trip: counting it errs on the
    side of the loss limits."""
    t = transfer_between(reading(at(FRIDAY, 13), 0.01), reading(at(FRIDAY, 13, 1), 0.007))
    assert t is not None and t.amount_coin == pytest.approx(-0.003) and not t.excluded


def test_a_balance_move_with_a_position_open_is_pnl_not_a_transfer() -> None:
    before, after = reading(at(FRIDAY, 13), 0.01, 0.001), reading(at(FRIDAY, 13, 1), 0.02, 0.0)
    assert transfer_between(before, after) is None
    assert transfer_between(reading(at(FRIDAY, 13), 0.01, None), after) is None
    assert transfer_between(None, after) is None
    tiny = reading(at(FRIDAY, 13, 1), 0.010001)
    assert transfer_between(reading(at(FRIDAY, 13), 0.01), tiny) is None


def test_a_deposit_before_the_book_is_in_the_start_not_subtracted(tmp_path: Path) -> None:
    store = BooksStore(tmp_path)
    store.write(book(FRIDAY, 2_000.0))  # recorded at 00:00:05, the deposit already in it
    store.add_transfer("BTC", Transfer(at(FRIDAY, 0, 0, 1), "BTC", 0.01, 1_000.0))
    inputs = books_state(store, "BTC", at(FRIDAY, 9), reading(at(FRIDAY, 9), 0.02))
    assert inputs.day_pnl_btc == 0.0


# --- Monday rollover --------------------------------------------------------------------------


def test_monday_rollover(tmp_path: Path) -> None:
    """Sunday's week ends at Monday 00:00; Tuesday is measured from Monday's start."""
    store = BooksStore(tmp_path)
    clock = Clock(at(SUNDAY, 0, 0, 5))
    fake = FakeAccount(coin=0.01)
    books = recorder(tmp_path, fake, clock)
    asyncio.run(books.step())
    sunday = store.read("BTC", SUNDAY)
    assert sunday is not None and sunday.week_start == date(2026, 12, 14)
    fake.margin = 0.001  # a position: the balance moves with its P&L
    fake.coin = 0.011
    clock.now = at(MONDAY, 0, 0, 5)
    asyncio.run(books.step())
    clock.now = at(TUESDAY, 0, 0, 5)
    fake.coin = 0.012
    asyncio.run(books.step())
    monday, tuesday = store.read("BTC", MONDAY), store.read("BTC", TUESDAY)
    assert monday is not None and monday.week_start == MONDAY
    assert tuesday is not None and tuesday.week_start == MONDAY
    now = at(TUESDAY, 12)
    inputs = books_state(store, "BTC", now, reading(now, 0.0125))
    assert inputs.day_pnl_btc == pytest.approx(0.0005)  # from Tuesday's 0.012
    assert inputs.week_pnl_btc == pytest.approx(0.0015)  # from Monday's 0.011, not Sunday's
    assert store.transfers("BTC", MONDAY) == []  # P&L with a position open is not a transfer


# --- secrets -----------------------------------------------------------------------------------


def test_the_read_only_key_and_the_token_are_never_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    clock = Clock(at(FRIDAY, 0, 0, 5))
    fake = FakeAccount(fail=2)
    books = recorder(tmp_path, fake, clock)
    for minute in range(4):
        clock.now = at(FRIDAY, 0, minute, 5)
        asyncio.run(books.step())
        if minute == 2:
            fake.coin = 0.02  # a deposit, logged as a warning
    assert "account read failed" in caplog.text and "Deposit" in caplog.text
    stored = b"".join(p.read_bytes() for p in tmp_path.rglob("*.parquet"))
    assert stored  # the book and the transfer were written
    for secret in (CLIENT_ID, SECRET, TOKEN):
        assert secret not in caplog.text
        assert secret.encode() not in stored
        assert secret not in repr(books._reader)
