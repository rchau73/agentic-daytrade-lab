"""The books, targets and drawdowns counted in BTC; USD only a reference (#168; PRD v3.22 C2-C5,
`decisions/2026-12-19-targets-in-btc.md`).

One test per Gherkin scenario, named after it, with the issue's numbers; then a book written
before #168 (2026-12-19's live book) read with its BTC fields derived, the week across days in BTC
with a deposit, C3, C4 and C5 triggered by BTC and not by USD, and the cap in BTC for a buy and a
sell. No network.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.monitor.account import AccountInputs, AccountReading, account_data
from agentic_daytrade_lab.monitor.books import (
    BOOK_SCHEMA,
    BooksStore,
    DayBook,
    Rate,
    Transfer,
    books_state,
    open_book,
    week_start,
)
from agentic_daytrade_lab.trading.constitution import (
    C3_DRAWDOWN,
    AccountState,
    Allowed,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    b_in_btc,
    cap_slice,
    check_order,
    close_all_due,
    day_limits,
    worst_case_loss,
)

CFG = ConstitutionConfig()
SATURDAY = date(2026, 12, 19)  # 2026-12-19, the day the owner decided it
MONDAY = date(2026, 12, 21)
TUESDAY = date(2026, 12, 22)
B = 73_755.0  # USD: 2026-12-19's B (C1)
INDEX = 45_700.0  # the index at its book
COIN = 0.49868  # the balance at its book, in BTC
COLLATERAL = 22_790.0  # the same in USD
SLICE = 14_750.0  # B / 5, rounded down to the contract
FRESH = {
    "candles_30s": timedelta(seconds=1),
    "walls": timedelta(seconds=30),
    "flow": timedelta(milliseconds=500),
}
ENTRY = Order(Intent.ENTRY, amount=SLICE)


def at(day: date, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=UTC)


def reading(when: datetime, coin: float, index: float, margin: float = 0.0) -> AccountReading:
    """The account read at `when`: `coin` BTC of equity, flat, valued at `index`."""
    return AccountReading(when, "BTC", coin, coin * index, margin, 0.0, 0.0, index)


def new_book(day: date, coin: float, index: float, b: float = B) -> DayBook:
    """A book as the recorder writes it since #168, through `open_book`: B at the 10 % band (DVOL
    65.6), the rate set so B is `b` USD, fixed in BTC at `index`."""
    usd = coin * index
    rate = Rate(0.10 * usd / b, "get_margins")
    book = open_book("BTC", at(day, 0, 0, 5), reading(at(day, 0, 0, 5), coin, index), [65.6],
                     rate, CFG)  # fmt: skip
    assert isinstance(book, DayBook)
    return book


def state(inputs: AccountInputs) -> AccountState:
    """The constitution's state from the books, as the bot builds it (`Trader.account_state`)."""
    return AccountState(
        b=inputs.b or 0.0,
        b_btc=inputs.b_btc or 0.0,
        day_pnl_btc=inputs.day_pnl_btc or 0.0,
        week_pnl_btc=inputs.week_pnl_btc or 0.0,
        open_slices=0,
        data_age=FRESH,
        limits=inputs.limits,
    )


def write_old_book(store: BooksStore, day: date) -> Path:
    """2026-12-19's live book as the recorder wrote it before #168: no BTC field at all (the file's
    schema is the old one)."""
    usd = day_limits(B, CFG, places=2)
    row = {
        "asset": "BTC",
        "day": day,
        "recorded_at": at(day, 0, 0, 5),
        "currency": "BTC",
        "balance_coin": COIN,
        "day_start_balance": COLLATERAL,
        "dvol": 65.6,
        "week_start": week_start(day),
        "config_version": "2026-12-19",
        "late": False,
        "taken_at": at(day, 0, 0, 5),
        "margin_band_pct": 0.10,
        "im_rate": 0.0309,
        "im_rate_source": "get_margins",
        "b_usd": B,
        "daily_target_usd": usd.daily_target,
        "daily_drawdown_usd": usd.daily_drawdown,
        "weekly_goal_usd": usd.weekly_goal,
        "weekly_drawdown_usd": usd.weekly_drawdown,
        "band_pct": None,
        "b": None,
    }
    old = pa.schema([f for f in BOOK_SCHEMA if f.name in row])
    path = store.path("BTC", day)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist([row], schema=old), path)
    return path


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_a_rally_is_not_a_profit(tmp_path: Path) -> None:
    """Scenario: a rally is not a profit. Given the 2026-12-19 book (0.49868 BTC, 22,790 USD) and
    no trade, when BTC rises to 47,054 and the USD balance to 23,465, then the day's P&L is 0 BTC
    and the daily target is not reached."""
    store = BooksStore(tmp_path)
    write_old_book(store, SATURDAY)  # the live book of that day: written before #168
    now = at(SATURDAY, 2, 10)
    rally = reading(now, COIN, 47_054.0)
    assert rally.balance_usd == pytest.approx(23_465.0, abs=1.0)  # +675 USD, no BTC earned
    inputs = books_state(store, "BTC", now, rally)
    assert inputs.day_pnl_btc == 0.0
    assert check_order(state(inputs), ENTRY, now, CFG) == Allowed()  # C4 not reached
    data = account_data(rally, inputs, now, CFG)
    assert data.day_pnl_btc == 0.0 and data.day_pnl == 0.0 and data.day_pnl_pct == 0.0
    assert data.to_day_target_btc == data.day_target_btc and data.day_limit_reached is False
    # In USD the same morning was +675 of a +737.55 target: 92 % of it, with no trade.
    assert rally.balance_usd - COLLATERAL > 0.9 * day_limits(B, CFG, places=2).daily_target


def test_the_limits_in_btc() -> None:
    """Scenario: the limits in BTC. Given B = 73,755 USD and the index 45,700 at the book, then
    B_btc ≈ 1.6139 BTC, the daily target +0.016139 BTC, the drawdown -0.008070 BTC, the weekly
    goal +0.048418 BTC and the weekly drawdown -0.024209 BTC."""
    book = new_book(SATURDAY, COIN, INDEX)
    assert book.b_usd == B and book.index_usd == INDEX
    assert book.b_btc == pytest.approx(1.6139, abs=1e-4)
    assert book.b_btc == b_in_btc(B, INDEX) == 1.61389497  # to the satoshi
    assert book.daily_target_btc == pytest.approx(0.016139, abs=1e-6)
    assert book.daily_drawdown_btc == pytest.approx(-0.008070, abs=1e-6)
    # The issue's +0.048418 is 3 % of B_btc rounded to 1.6139 first and then up: 0.04841685.
    assert book.weekly_goal_btc == pytest.approx(0.048418, abs=2e-6)
    assert book.weekly_drawdown_btc == pytest.approx(-0.024209, abs=1e-6)
    assert book.limits == day_limits(book.b_btc, CFG)  # what the constitution compares
    assert (book.daily_target_btc, book.daily_drawdown_btc) == (0.01613895, -0.00806947)
    assert (book.weekly_goal_btc, book.weekly_drawdown_btc) == (0.04841685, -0.02420842)
    # USD kept as the reference, as the book wrote it before
    assert book.limits_usd == day_limits(B, CFG, places=2)
    assert book.daily_target_usd == 737.55 and book.day_start_equity_btc == COIN


def test_the_cap_in_btc() -> None:
    """Scenario: the cap in BTC. Given a sell of 14,750 USD at 45,806 with the stop at 46,230,
    then its loss at the stop is 14,750 x (1/45,806 - 1/46,230) BTC plus fees and a tick."""
    amount, entry, stop = SLICE, 45_806.0, 46_230.0
    fee, tick = CFG.taker_fee, CFG.tick
    at_stop = amount * (1 / entry - 1 / stop)  # 0.00295333 BTC
    fees = amount * fee / stop + amount * fee / entry  # the stop's, and the slice's own entry's
    slippage = amount * tick / (stop * (stop - tick))
    loss = worst_case_loss([], Leg(amount, entry), stop, CFG)
    assert loss == pytest.approx(at_stop + fees + slippage, rel=1e-12)
    assert at_stop == pytest.approx(0.00295333, abs=1e-8)
    # filled already: its entry fee is in the day's P&L, so only the stop's fee
    filled = worst_case_loss([Leg(amount, entry)], None, stop, CFG)
    assert filled == pytest.approx(at_stop + amount * fee / stop + slippage, rel=1e-12)


# --- a book written before #168 -----------------------------------------------------------------


def test_an_old_book_gets_its_btc_fields_at_read_time(tmp_path: Path) -> None:
    """2026-12-19's live book has no BTC field: they are derived on read from its own figures,
    the index being its USD balance over its coin balance, and the file is never rewritten."""
    store = BooksStore(tmp_path)
    path = write_old_book(store, SATURDAY)
    written = path.stat().st_mtime_ns
    book = store.read("BTC", SATURDAY)
    assert book is not None
    index = COLLATERAL / COIN  # 45,700.65: the index the recorder valued the balance at
    assert book.index_usd == pytest.approx(index)
    assert book.day_start_equity_btc == COIN
    assert book.b_btc == b_in_btc(B, index) == pytest.approx(1.6139, abs=1e-4)
    assert book.daily_target_btc == round(737.55 / index, 8)
    assert book.daily_drawdown_btc == round(-368.78 / index, 8)
    assert book.weekly_goal_btc == round(2_212.65 / index, 8)
    assert book.weekly_drawdown_btc == round(-1_106.33 / index, 8)
    assert book.limits is not None and book.limits.daily_drawdown == pytest.approx(-0.00807, 1e-3)
    assert path.stat().st_mtime_ns == written  # read only
    # and the day works: B, the limits, the P&L in BTC
    now = at(SATURDAY, 9)
    inputs = books_state(store, "BTC", now, reading(now, COIN - 0.001, 47_000.0))
    assert inputs.b == B and inputs.b_btc == book.b_btc and inputs.limits == book.limits
    assert inputs.day_pnl_btc == -0.001
    assert not any("No book" in m or "before the margin bands" in m for m in inputs.missing or ())


def test_a_book_written_with_btc_fields_reads_them_back(tmp_path: Path) -> None:
    store = BooksStore(tmp_path)
    book = new_book(SATURDAY, COIN, INDEX)
    store.write(book)
    assert store.read("BTC", SATURDAY) == book  # nothing derived over what was written


# --- the week across days -----------------------------------------------------------------------


def test_the_week_across_days_in_btc_with_a_deposit(tmp_path: Path) -> None:
    """Each day from its own book, in BTC, whatever the index did; a deposit (no position open)
    is kept out of both the day and the week. The weekly limit is the current day's book's."""
    store = BooksStore(tmp_path)
    store.write(new_book(MONDAY, 0.50, 45_000.0))
    tuesday = new_book(TUESDAY, 0.51, 47_000.0)  # Monday earned 0.01 BTC
    store.write(tuesday)
    store.add_transfer("BTC", Transfer(at(TUESDAY, 10), "BTC", 0.1, 4_000.0))
    now = at(TUESDAY, 12)
    inputs = books_state(store, "BTC", now, reading(now, 0.615, 40_000.0))  # BTC fell 15 %
    assert inputs.day_pnl_btc == pytest.approx(0.005)  # 0.615 - 0.51 - 0.1
    assert inputs.week_pnl_btc == pytest.approx(0.015)  # 0.615 - 0.50 - 0.1: 0.01 + 0.005
    assert inputs.limits == tuesday.limits and inputs.b_btc == tuesday.b_btc
    assert any("Deposit of +0.100000 BTC" in f for f in inputs.flags)
    # the week's P&L against Tuesday's weekly drawdown in BTC: a loss of it is C5
    assert tuesday.weekly_drawdown_btc is not None
    coin = 0.6 + tuesday.weekly_drawdown_btc  # Monday's 0.5 + the deposit, less the drawdown
    lost = books_state(store, "BTC", now, reading(now, coin, 40_000.0))
    assert lost.week_pnl_btc == pytest.approx(tuesday.weekly_drawdown_btc)
    refused = check_order(state(lost), ENTRY, now, CFG)
    assert isinstance(refused, Refused) and refused.rule in ("C3", "C5")
    week_only = replace(state(lost), day_pnl_btc=0.0)
    refused = check_order(week_only, ENTRY, now, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C5"


# --- C3, C4 and C5 in BTC, not USD ---------------------------------------------------------------


@pytest.mark.parametrize("index", [52_000.0, 40_000.0])  # a 14 % rally, a 12 % fall
def test_the_index_alone_triggers_no_limit(tmp_path: Path, index: float) -> None:
    """Flat, the BTC balance unchanged: a rally does not reach the target (C4), a fall does not
    reach the drawdown (C3) or the weekly drawdown (C5), however far the USD balance moved."""
    store = BooksStore(tmp_path)
    store.write(new_book(MONDAY, COIN, INDEX))
    now = at(MONDAY, 15)
    flat = reading(now, COIN, index)
    usd_move = (flat.balance_usd or 0.0) - COIN * INDEX
    usd = day_limits(B, CFG, places=2)
    assert usd_move > usd.weekly_goal or usd_move < usd.weekly_drawdown  # USD says "limit"
    inputs = books_state(store, "BTC", now, flat)
    assert inputs.day_pnl_btc == 0.0 and inputs.week_pnl_btc == 0.0
    assert check_order(state(inputs), ENTRY, now, CFG) == Allowed()
    assert close_all_due(state(inputs), now, CFG) is None
    assert account_data(flat, inputs, now, CFG).day_limit_reached is False


def test_btc_earned_reaches_the_target_and_btc_lost_the_drawdown(tmp_path: Path) -> None:
    """The other way round: the limits are reached by BTC, even when the USD balance moved the
    other way (BTC earned in a fall, lost in a rally)."""
    store = BooksStore(tmp_path)
    book = new_book(MONDAY, COIN, INDEX)
    store.write(book)
    assert book.limits is not None
    now = at(MONDAY, 15)
    target = book.limits.daily_target
    earned = reading(now, COIN + target, 44_000.0)  # +0.01613895 BTC, but the USD balance fell
    assert (earned.balance_usd or 0.0) < COIN * INDEX
    refused = check_order(state(books_state(store, "BTC", now, earned)), ENTRY, now, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C4"
    drawdown = book.limits.daily_drawdown
    lost = reading(now, COIN + drawdown, 47_000.0)  # -0.00806947 BTC, but the USD balance rose
    assert (lost.balance_usd or 0.0) > COIN * INDEX
    inputs = books_state(store, "BTC", now, lost)
    assert close_all_due(state(inputs), now, CFG) == C3_DRAWDOWN
    refused = check_order(state(inputs), ENTRY, now, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C3"
    assert "BTC" in refused.detail and "USD" not in refused.detail
    assert account_data(lost, inputs, now, CFG).day_limit_reached is True


# --- the cap in BTC, a buy and a sell -----------------------------------------------------------


@pytest.mark.parametrize(
    ("side", "fill", "new", "stop"),
    [("sell", 45_806.0, 45_900.0, 46_230.0), ("buy", 45_806.0, 45_700.0, 45_380.0)],
)
def test_the_cap_in_btc_for_a_buy_and_a_sell(side: str, fill: float, new: float, stop: float):
    """Two slices filled, a third asked for: it is made the largest that keeps the trade's loss
    in BTC at the stop within the drawdown left in BTC, and one contract more would not fit."""
    b_btc = b_in_btc(B, INDEX)
    account = AccountState(
        b=B, b_btc=b_btc, day_pnl_btc=0.0, week_pnl_btc=0.0, open_slices=2, data_age=FRESH
    )
    room = -day_limits(b_btc, CFG).daily_drawdown  # 0.00806947 BTC
    filled = [Leg(SLICE, fill), Leg(SLICE, fill)]
    cap = cap_slice(account, filled, Leg(SLICE, new), stop, CFG)
    assert cap.room == room and cap.capped and 0 < cap.amount < SLICE
    assert worst_case_loss(filled, Leg(cap.amount, new), stop, CFG) <= room
    more = Leg(cap.amount + CFG.contract_usd, new)
    assert worst_case_loss(filled, more, stop, CFG) > room
    assert f"room {room:.8f} BTC" in cap.reason()
    # each leg is the inverse contract's loss, exact for the side
    one = worst_case_loss([Leg(SLICE, fill)], None, stop, CFG)
    gap = 1 / fill - 1 / stop if side == "sell" else 1 / stop - 1 / fill
    assert gap > 0
    assert one == pytest.approx(
        SLICE * (gap + CFG.taker_fee / stop + CFG.tick / (stop * (stop - CFG.tick))), rel=1e-12
    )
    # a day already down eats the room: less fits
    down = replace(account, day_pnl_btc=-0.001)
    assert cap_slice(down, filled, Leg(SLICE, new), stop, CFG).amount < cap.amount
