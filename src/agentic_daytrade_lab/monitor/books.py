"""The books at 00:00 UTC (#106, #152; PRD C1, C3-C5, C8): the collateral, the DVOL margin band,
the initial-margin rate, B and the day's limits, and the day and week P&L; a late book when
00:00 UTC was missed (#123).

`adl-books` (the `books` compose service) runs once a minute:

- **00:00 UTC** (retried each minute up to `BOOKS_GRACE`): it reads the margin balance in USD,
  open P&L included (the collateral), with the monitor's read-only key (`monitor/account.py`:
  testnet only, read only); the asset's DVOL daily closes from Deribit's public
  `get_volatility_index_data` (mainnet, no key); and the perpetual's initial-margin rate from
  `private/get_margins` (`DeribitAccount.margin_rate`). The constitution gives the band from the
  last close (`margin_band`: <= 45 -> 5 %, (45, 70] -> 10 %, > 70 -> 15 %), B = band x
  collateral / rate (`day_budget`) and the limits in % of B (`day_limits`); all of them are
  written in the day's book, `<root>/books/<ASSET>/<day>.parquet`, so a restart reads back what
  the day was sized with. If `get_margins` fails, the last rate an earlier book recorded is used
  and the book says so (`im_rate_source`). Monday's book starts the week. The book also records
  the day's slice size (#214, PRD v3.25 C2, `trading/quiet_days.py`): `size_factor` 0.5 on a
  quiet day (a weekend, a holiday in `settings.holidays`, the year-end window
  `ADL_YEAR_END_WINDOW`, 24 Dec - 1 Jan by default), so a slice is B / 10, with `size_reason`;
  1 otherwise. A book from before #214 has neither and is read as full size.
- **A late book** (#123, C8): past the grace with no book for the day (the service restarted
  after 00:00, or could not read the account in time), the book is taken at the first run that
  day, on start and then each minute until it is written: the balance read then, open P&L
  included, and the band and B from the last completed DVOL daily close, as at 00:00. It is
  marked `late`, with `taken_at`. The day P&L counts from it: what happened between 00:00 and
  `taken_at` is not in the day's P&L, and that gap is written to the books log
  (`<root>/books/<ASSET>/log/<day>.jsonl`). A Monday late book starts the week. A book taken on
  time is never replaced, and no book is ever rewritten.
- **Every minute**: the coin balance is compared with the minute before. A jump with no position
  open at either reading is a deposit or a withdrawal, not P&L. It is written to
  `<root>/books/<ASSET>/transfers/<day>.parquet` and flagged on the monitor's top bar. The same
  reading is stored as the minute's equity snapshot (#155: equity and balance in the coin, the
  index, the open P&L) under `<root>/account/<ASSET>/date=<day>/`, for the Performance page:
  no extra call to Deribit, and the monitor, which mounts the data read only, cannot write it.

**The books count in BTC** (#168, `docs/product/decisions/2026-12-19-targets-in-btc.md`): the
goal is to accumulate BTC, so a rally with no BTC earned is not a profit and a fall with the bot
flat is not a loss. A book fixes B in BTC at its index (`b_btc` = `b_usd` / `index_usd`), keeps
the day's start in BTC (`day_start_equity_btc`: the margin balance in the coin, open P&L
included) and writes the four limits in BTC beside the USD ones, which stay as a reference.

The monitor and the bot read the books (`books_state`) with their own live balance: day P&L =
the equity in BTC now - the day's start in BTC, week P&L = the equity now - Monday's start, both
less the deposits (in BTC) seen since. Each day's start is the day before's end, so the week's P&L
is the sum of its days in BTC (C5); its limit is the current day's book's.
A withdrawal is flagged but stays counted: with no journal yet (E4) the books cannot tell it from
a quick losing round trip, and counting it can only bring the loss limits closer, never hide a
loss from them.

**A book written before #168** has no BTC fields. `BooksStore.read` derives them at read time,
never writing the file back (`with_btc`): the book's index is `day_start_balance` /
`balance_coin`, the USD balance over the coin balance of the same reading (the recorder valued
the coin balance at the Deribit index, so this is that index); `day_start_equity_btc` is
`balance_coin`; `b_btc` = `b_usd` / that index; and each limit in BTC is the USD limit the book
wrote / that index, so the day keeps the limits it was sized with.
"""

import argparse
import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa

from agentic_daytrade_lab.bot.journal import TEST_MODE, default_roots
from agentic_daytrade_lab.bot.trading_mode import read_mode
from agentic_daytrade_lab.config import NYSE_HOLIDAYS, Settings
from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.deribit import MAINNET, from_ms, to_ms
from agentic_daytrade_lab.data.store import AccountStore, EquitySnapshot
from agentic_daytrade_lab.monitor.account import (
    AccountInputs,
    AccountReading,
    DeribitAccount,
    DeribitError,
    Inputs,
    KeyCanTrade,
    account_reader,
)
from agentic_daytrade_lab.monitor.mode_ledger import MANUAL_MODE, LedgerReader, ModeLedger
from agentic_daytrade_lab.trading.constitution import (
    BTC_PLACES,
    USD_PLACES,
    ConstitutionConfig,
    Limits,
    b_in_btc,
    day_budget,
    day_limits,
    margin_band,
)
from agentic_daytrade_lab.trading.quiet_days import (
    FULL_SIZE,
    DaySize,
    QuietDays,
    SizeReason,
    YearEndWindow,
    day_size,
)

log = logging.getLogger(__name__)

BOOKS_GRACE = timedelta(minutes=10)
"""How long after 00:00 UTC the day's book is still taken on time (a failed read is retried each
minute). Later than that the balance is no longer the day's start: the book is taken late."""
POLL_EVERY = 60.0  # seconds
DVOL_DAYS = 30  # daily closes read: the last one sets the band
RATE_LOOKBACK = 30  # days searched back for the last recorded initial-margin rate
TRANSFER_MIN_SHARE = 0.001
"""A coin-balance move above this share of the balance, with no position open, is a transfer."""
ONE_DAY = timedelta(days=1)

LATE_BOOK = "late book"
"""The books log's event for a late book (#123)."""

Clock = Callable[[], datetime]
DvolSource = Callable[[datetime], Awaitable[list[float]]]
"""The DVOL daily closes completed by `now`, oldest first."""


class DvolError(Exception):
    """Deribit's DVOL answer was an error or not the expected shape."""


@dataclass(frozen=True)
class DayBook:
    """One UTC day's book, written once at 00:00 UTC, or late (#123) (C8).

    Since #152 B comes from the DVOL margin band: `b_usd` = `margin_band_pct` x the collateral
    (`day_start_balance`) / `im_rate`, and the day's four limits are written with it, so a
    restart reads back what the day was sized with. Since #168 the books count in BTC: B is fixed
    in BTC at the book's index (`b_btc`), the day starts from `day_start_equity_btc`, and the
    limits the constitution compares are the `*_btc` ones; the USD ones are a reference. A book
    from before #168 gets its BTC fields at read time (`with_btc`). `band_pct` and `b` are the
    books before #152 (B = 20-50 % of the balance): kept for history, None in new books, nothing
    sizes from them.
    """

    asset: str
    day: date
    recorded_at: datetime
    currency: str
    balance_coin: float
    day_start_balance: float  # USD margin balance at 00:00 (late: at `taken_at`), open P&L in it
    dvol: float  # the last completed DVOL daily close
    week_start: date  # the Monday whose book starts this day's week (C5)
    config_version: str
    late: bool = False  # the service missed 00:00 UTC: the balance is the one at `taken_at`
    taken_at: datetime | None = None  # UTC, when the book was taken; None in books before #123
    margin_band_pct: float | None = None  # C1: the initial margin's share of the collateral
    im_rate: float | None = None  # the exchange's initial-margin rate, e.g. 0.0309
    im_rate_source: str | None = None
    """`get_margins`, or the book the rate was taken from when the call failed (#152)."""
    b_usd: float | None = None  # B: the full trade's notional (C1)
    daily_target_usd: float | None = None  # C4: +1 % of B
    daily_drawdown_usd: float | None = None  # C3: -0.5 % of B (negative)
    weekly_goal_usd: float | None = None  # C5: +3 % of B
    weekly_drawdown_usd: float | None = None  # C5: -1.5 % of B (negative)
    band_pct: float | None = None  # before #152: B's share of the balance (history only)
    b: float | None = None  # before #152: B in margin USD (history only)
    # #168: the books in BTC. None in a file from before #168: `with_btc` derives them on read.
    index_usd: float | None = None  # the coin's index at the book
    day_start_equity_btc: float | None = None  # the margin balance in the coin, open P&L in it
    b_btc: float | None = None  # B fixed in BTC: b_usd / index_usd
    daily_target_btc: float | None = None  # C4: +1 % of B_btc
    daily_drawdown_btc: float | None = None  # C3: -0.5 % of B_btc (negative)
    weekly_goal_btc: float | None = None  # C5: +3 % of B_btc
    weekly_drawdown_btc: float | None = None  # C5: -1.5 % of B_btc (negative)
    # #214: the day's slice size: 1 (B / 5), or 0.5 on a quiet day (B / 10), and why ("weekend",
    # "holiday", "year-end"; None at full size). None in a book from before #214: full size.
    size_factor: float | None = None
    size_reason: SizeReason | None = None
    # #227 (C12): the test trades' net P&L since the book before (fees in, an open test trade's
    # floating P&L at this reading in): it is in this book's collateral, so in its B, though no
    # metric counts it. USD at this book's index. None: no journal read (a book before #227).
    test_pnl_btc: float | None = None
    test_pnl_usd: float | None = None

    @property
    def limits(self) -> Limits | None:
        """The day's limits in BTC (#168), what the constitution compares; None in a book with no
        B (from before #152)."""
        return _limits(
            self.daily_target_btc,
            self.daily_drawdown_btc,
            self.weekly_goal_btc,
            self.weekly_drawdown_btc,
        )

    @property
    def limits_usd(self) -> Limits | None:
        """The day's limits in USD as written (#152): a reference since #168."""
        return _limits(
            self.daily_target_usd,
            self.daily_drawdown_usd,
            self.weekly_goal_usd,
            self.weekly_drawdown_usd,
        )


def _limits(*values: float | None) -> Limits | None:
    if any(v is None for v in values):
        return None
    target, drawdown, goal, weekly = (float(v) for v in values if v is not None)
    return Limits(target, drawdown, goal, weekly)


def book_index(book: DayBook) -> float | None:
    """The coin's index at the book: the one it recorded, else (a book from before #168) its USD
    balance over its coin balance, which the recorder valued at that index."""
    if book.index_usd is not None and book.index_usd > 0:
        return book.index_usd
    if book.balance_coin > 0 and book.day_start_balance > 0:
        return book.day_start_balance / book.balance_coin
    return None


def with_btc(book: DayBook) -> DayBook:
    """The book with its BTC fields (#168). A book written with them is returned as it is; one
    from before gets them derived from its own figures (see the module's doc), never written."""
    if book.b_btc is not None and book.day_start_equity_btc is not None:
        return book
    index = book_index(book)
    if index is None:
        return replace(book, day_start_equity_btc=book.balance_coin)

    def btc(usd: float | None) -> float | None:
        return None if usd is None else round(usd / index, BTC_PLACES)

    return replace(
        book,
        index_usd=index,
        day_start_equity_btc=book.balance_coin,
        b_btc=None if book.b_usd is None else b_in_btc(book.b_usd, index),
        daily_target_btc=btc(book.daily_target_usd),
        daily_drawdown_btc=btc(book.daily_drawdown_usd),
        weekly_goal_btc=btc(book.weekly_goal_usd),
        weekly_drawdown_btc=btc(book.weekly_drawdown_usd),
    )


@dataclass(frozen=True)
class Transfer:
    """A balance jump with no position open: a deposit (> 0) or a withdrawal (< 0)."""

    time: datetime
    currency: str
    amount_coin: float
    amount_usd: float | None  # valued at the reading's own coin price; None when unknown

    @property
    def excluded(self) -> bool:
        """Kept out of the P&L: a deposit. The books count in BTC (#168), so its coin amount is
        all they need; a withdrawal stays counted (see the module's doc)."""
        return self.amount_coin > 0


BOOK_SCHEMA = pa.schema(
    [
        ("asset", pa.string()),
        ("day", pa.date32()),
        ("recorded_at", pa.timestamp("ms", tz="UTC")),
        ("currency", pa.string()),
        ("balance_coin", pa.float64()),
        ("day_start_balance", pa.float64()),
        ("dvol", pa.float64()),
        ("week_start", pa.date32()),
        ("config_version", pa.string()),
        ("late", pa.bool_()),
        ("taken_at", pa.timestamp("ms", tz="UTC")),
        ("margin_band_pct", pa.float64()),
        ("im_rate", pa.float64()),
        ("im_rate_source", pa.string()),
        ("b_usd", pa.float64()),
        ("daily_target_usd", pa.float64()),
        ("daily_drawdown_usd", pa.float64()),
        ("weekly_goal_usd", pa.float64()),
        ("weekly_drawdown_usd", pa.float64()),
        ("band_pct", pa.float64()),
        ("b", pa.float64()),
        ("index_usd", pa.float64()),
        ("day_start_equity_btc", pa.float64()),
        ("b_btc", pa.float64()),
        ("daily_target_btc", pa.float64()),
        ("daily_drawdown_btc", pa.float64()),
        ("weekly_goal_btc", pa.float64()),
        ("weekly_drawdown_btc", pa.float64()),
        ("size_factor", pa.float64()),
        ("size_reason", pa.string()),
        ("test_pnl_btc", pa.float64()),
        ("test_pnl_usd", pa.float64()),
    ]
)
TRANSFER_SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("currency", pa.string()),
        ("amount_coin", pa.float64()),
        ("amount_usd", pa.float64()),
    ]
)


def _write(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> None:
    atomic.write_parquet(path, pa.Table.from_pylist(rows, schema=schema))  # #176


class BooksStore:
    """Layout: `<root>/books/BTC/2026-12-18.parquet` (one row) and
    `<root>/books/BTC/transfers/2026-12-18.parquet` (a row per transfer), and the books log
    `<root>/books/BTC/log/2026-12-18.jsonl` (a late book's gap, #123). A day with no book has no
    file."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "books" / asset / f"{day.isoformat()}.parquet"

    def transfers_path(self, asset: str, day: date) -> Path:
        return self.root / "books" / asset / "transfers" / f"{day.isoformat()}.parquet"

    def days(self, asset: str) -> list[date]:
        """The UTC days with a book, oldest first."""
        found = (self.root / "books" / asset).glob("*.parquet")
        return sorted(date.fromisoformat(p.stem) for p in found)

    def log_path(self, asset: str, day: date) -> Path:
        return self.root / "books" / asset / "log" / f"{day.isoformat()}.jsonl"

    def write(self, book: DayBook) -> Path:
        """Write the day's book (writing it again replaces it), via a temporary name. The recorder
        writes a day's book once: it never calls this for a day that has one."""
        path = self.path(book.asset, book.day)
        _write(path, [asdict(book)], BOOK_SCHEMA)
        return path

    def read(self, asset: str, day: date) -> DayBook | None:
        path = self.path(asset, day)
        if not path.exists():
            return None
        raw = atomic.read_parquet(path).to_pylist()[0]
        taken_at = raw.get("taken_at")  # books before #123 have neither `late` nor `taken_at`
        known = {f.name for f in fields(DayBook)}
        book = DayBook(
            **{
                **{k: v for k, v in raw.items() if k in known},
                "recorded_at": raw["recorded_at"].astimezone(UTC),
                "late": bool(raw.get("late") or False),
                "taken_at": taken_at.astimezone(UTC) if taken_at is not None else None,
            }
        )
        return with_btc(book)  # books before #168 have no BTC fields

    def add_log(self, asset: str, when: datetime, event: str, **fields: Any) -> Path:
        """One JSON line in the day's books log."""
        path = self.log_path(asset, when.astimezone(UTC).date())
        record = {"time": when.astimezone(UTC).isoformat(), "asset": asset, "event": event}
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps({**record, **fields}, separators=(",", ":")) + "\n")
        return path

    def log(self, asset: str, day: date) -> list[dict[str, Any]]:
        path = self.log_path(asset, day)
        if not path.exists():
            return []
        lines = (raw.strip() for raw in path.read_text(encoding="utf-8").splitlines())
        return [json.loads(raw) for raw in lines if raw]

    def add_transfer(self, asset: str, transfer: Transfer) -> Path:
        day = transfer.time.astimezone(UTC).date()
        rows = [asdict(t) for t in self.transfers(asset, day)] + [asdict(transfer)]
        path = self.transfers_path(asset, day)
        _write(path, rows, TRANSFER_SCHEMA)
        return path

    def transfers(self, asset: str, day: date) -> list[Transfer]:
        path = self.transfers_path(asset, day)
        if not path.exists():
            return []
        return [
            Transfer(**{**raw, "time": raw["time"].astimezone(UTC)})
            for raw in atomic.read_parquet(path).to_pylist()
        ]


# --- the pure parts --------------------------------------------------------------------------


def week_start(day: date) -> date:
    """The Monday of `day`'s week: the week's books start at its 00:00 UTC (C5)."""
    return day - timedelta(days=day.weekday())


def midnight(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC)


def dvol_closes(result: Mapping[str, Any], now: datetime) -> list[float]:
    """The daily closes of `public/get_volatility_index_data` (rows `[ms, open, high, low,
    close]`) whose day has ended by `now`, oldest first: today's forming candle is left out."""
    rows = result.get("data")
    if not isinstance(rows, list):
        raise DvolError("no data in the DVOL answer")
    done = [row for row in rows if from_ms(int(row[0])) + ONE_DAY <= now]
    return [float(row[4]) for row in sorted(done, key=lambda row: int(row[0]))]


@dataclass(frozen=True)
class Rate:
    """The initial-margin rate a book sizes B with, and where it came from."""

    value: float
    source: str


GET_MARGINS = "get_margins"


def open_book(
    asset: str,
    now: datetime,
    reading: AccountReading,
    closes: list[float],
    rate: Rate | None,
    config: ConstitutionConfig,
    late: bool = False,
    size: DaySize | None = None,
    test_pnl_btc: float | None = None,
) -> DayBook | str:
    """The day's book from the balance read now, the DVOL closes and the initial-margin rate,
    or why there is none.

    On time (within the grace) the balance is the 00:00 one; `late` (#123) it is the balance at
    `now`. Either way the band is the last DVOL daily close completed by `now` (past 00:00 the
    same as at 00:00: today's candle is still forming), and B and the limits are computed as at
    00:00 (#152): B = band x collateral / rate, the limits in % of B. B is fixed in BTC at the
    index read with the balance (#168; else the balance's own USD / coin price), and the limits
    are written in BTC, what the constitution compares, and in USD, the reference. `size` is the
    day's slice size (#214: half on a quiet day); None: full size. `test_pnl_btc` (#227): the test
    trades' net P&L since the book before, recorded with its USD at the index."""
    if reading.balance_usd is None:
        return "no USD margin balance in the account reading"
    if not closes:
        return "no completed DVOL daily close"
    if rate is None:
        return "no initial-margin rate: get_margins failed and no earlier book has one"
    band = margin_band(closes[-1], config)
    b = day_budget(band, reading.balance_usd, rate.value)
    if b <= 0:
        return f"no B from a balance of {reading.balance_usd:.2f} USD"
    index = reading.index_usd if reading.index_usd else _coin_price(reading)
    if index is None or index <= 0:
        return "no index to fix B in BTC: the coin balance is 0"
    b_btc = b_in_btc(b, index)
    limits = day_limits(b, config, places=USD_PLACES)
    limits_btc = day_limits(b_btc, config)
    return DayBook(
        asset=asset,
        day=now.date(),
        recorded_at=reading.as_of,
        currency=reading.currency,
        balance_coin=reading.balance_coin,
        day_start_balance=reading.balance_usd,
        dvol=closes[-1],
        week_start=week_start(now.date()),
        config_version=config.version,
        late=late,
        taken_at=now,
        margin_band_pct=band,
        im_rate=rate.value,
        im_rate_source=rate.source,
        b_usd=b,
        daily_target_usd=limits.daily_target,
        daily_drawdown_usd=limits.daily_drawdown,
        weekly_goal_usd=limits.weekly_goal,
        weekly_drawdown_usd=limits.weekly_drawdown,
        index_usd=index,
        day_start_equity_btc=reading.balance_coin,
        b_btc=b_btc,
        daily_target_btc=limits_btc.daily_target,
        daily_drawdown_btc=limits_btc.daily_drawdown,
        weekly_goal_btc=limits_btc.weekly_goal,
        weekly_drawdown_btc=limits_btc.weekly_drawdown,
        size_factor=(size or DaySize()).factor,
        size_reason=(size or DaySize()).reason,
        test_pnl_btc=test_pnl_btc,
        test_pnl_usd=None if test_pnl_btc is None else round(test_pnl_btc * index, USD_PLACES),
    )


def last_rate(store: "BooksStore", asset: str, day: date, days: int = RATE_LOOKBACK) -> Rate | None:
    """The fallback when `get_margins` fails (#152): the newest initial-margin rate an earlier
    book recorded, within `days`, marked with that book's day."""
    for back in range(1, days + 1):
        earlier = store.read(asset, day - back * ONE_DAY)
        if earlier is not None and earlier.im_rate is not None and earlier.im_rate > 0:
            return Rate(
                earlier.im_rate, f"last book {earlier.day.isoformat()} (get_margins failed)"
            )
    return None


def snapshot_of(reading: AccountReading) -> EquitySnapshot:
    """The minute's equity snapshot (#155) from an account reading: the balance is the equity
    less the open position's floating P&L; the index is the one read, else the USD balance's own
    price."""
    open_coin = reading.open_pnl_coin
    index = reading.index_usd if reading.index_usd else _coin_price(reading)
    return EquitySnapshot(
        time=reading.as_of,
        currency=reading.currency,
        equity_coin=reading.balance_coin,
        balance_coin=round(reading.balance_coin - (open_coin or 0.0), 10),
        index_usd=index,
        open_pnl_coin=open_coin,
        open_pnl_usd=reading.open_pnl_usd,
    )


def _coin_price(*readings: AccountReading) -> float | None:
    for reading in readings:
        if reading.balance_usd is not None and reading.balance_coin != 0:
            return reading.balance_usd / reading.balance_coin
    return None


def transfer_between(
    before: AccountReading | None,
    after: AccountReading,
    min_share: float = TRANSFER_MIN_SHARE,
) -> Transfer | None:
    """A deposit or withdrawal between two readings, or None.

    Only with no position open at either reading (initial margin 0): then nothing but a transfer
    moves the coin balance. With a position open the balance moves with its P&L, so no jump is
    read as a transfer.
    """
    if before is None or before.initial_margin is None or after.initial_margin is None:
        return None
    if before.initial_margin > 0 or after.initial_margin > 0:
        return None
    delta = after.balance_coin - before.balance_coin
    if abs(delta) <= min_share * abs(before.balance_coin):
        return None
    price = _coin_price(after, before)
    return Transfer(
        time=after.as_of,
        currency=after.currency,
        amount_coin=delta,
        amount_usd=None if price is None else delta * price,
    )


def transfer_flag(transfer: Transfer) -> str:
    kind = "Deposit" if transfer.amount_coin > 0 else "Withdrawal"
    usd = "" if transfer.amount_usd is None else f" ({transfer.amount_usd:+,.2f} USD)"
    if transfer.excluded:
        effect = "kept out of the P&L"
    else:
        effect = "counted in the P&L: the books cannot tell it from a losing trade"
    return (
        f"{kind} of {transfer.amount_coin:+.6f} {transfer.currency}{usd} at "
        f"{transfer.time:%Y-%m-%d %H:%M} UTC with no position open: {effect}"
    )


def no_book(day: date) -> str:
    return (
        f"No book for {day}: the books service records the balance at 00:00 UTC, the margin band "
        "and B (C1, C8), or a late book at its first run that day; until it does, B and the day "
        "P&L are unavailable"
    )


def late_gap(book: DayBook) -> str:
    """The books log's line for a late book (#123): what the day's P&L leaves out."""
    at = book.taken_at or book.recorded_at
    return f"day book late at {at:%H:%M} UTC; 00:00 → {at:%H:%M} not in the day's P&L"


def old_book(day: date) -> str:
    return (
        f"The book for {day} is from before the margin bands (#152): it has no B or limits to "
        "size from; the next 00:00 UTC book has them"
    )


def fallback_flag(book: DayBook) -> str:
    rate = "?" if book.im_rate is None else f"{book.im_rate:.2%}"
    return f"B sized with the initial-margin rate {rate} of the {book.im_rate_source}"


def no_week(monday: date) -> str:
    return (
        f"Week P&L: no book for Monday {monday}: the week is measured from Monday 00:00 UTC "
        "(C5, C8)"
    )


NO_BALANCE = "Day and week P&L: no balance read from the account"


def books_state(
    store: BooksStore,
    asset: str,
    now: datetime,
    reading: AccountReading | None,
    test: ModeLedger | None = None,
    test_open_btc: float | None = None,
    manual_open_btc: float | None = None,
) -> AccountInputs:
    """The constitution's inputs from the books and the balance read now, in BTC (#168): the
    equity in the coin now less the day's (Monday's) start in the coin and the deposits since.

    The day's and the week's P&L are the **counted** ones (#227, C12): that change less the test
    trades' net P&L since the same start (`test`, from the journal; None: no test trade), the
    open test trade's floating P&L included (`test_open_btc`, else the reading's).

    The manual trades (#269, C13) are in the same ledger (`mode` "manual"): the counted P&L
    leaves them out too, and `manual_day_pnl_btc` / `manual_week_pnl_btc` are theirs, the open
    manual trade's floating P&L included (`manual_open_btc`, else the reading's)."""
    day = now.date()
    monday = week_start(day)
    book = store.read(asset, day)
    week_book = book if monday == day else store.read(asset, monday)
    transfers = [
        t
        for n in range((day - monday).days + 1)
        for t in store.transfers(asset, monday + n * ONE_DAY)
    ]
    equity = None if reading is None else reading.balance_coin

    def less_deposits(start: DayBook) -> float | None:
        if equity is None or start.day_start_equity_btc is None:
            return None
        deposits = sum(
            t.amount_coin for t in transfers if t.excluded and t.time > start.recorded_at
        )
        # To the satoshi: float noise (0.00807000000001) must not move a limit's edge.
        return round(equity - start.day_start_equity_btc - deposits, BTC_PLACES)

    reading_open = None if reading is None else reading.open_pnl_coin
    floating = test_open_btc if test_open_btc is not None else reading_open
    manual_floating = manual_open_btc if manual_open_btc is not None else reading_open
    manual = None if test is None else test.only(MANUAL_MODE)
    test = None if test is None else test.only(TEST_MODE)
    open_test = test is not None and test.open_now()

    def tested(start: DayBook | None) -> float | None:
        if start is None:
            return None
        return 0.0 if test is None else test.window_btc(start.recorded_at, now, floating)

    def manually(start: DayBook | None) -> float | None:
        if start is None:
            return None
        if manual is None:
            return 0.0
        return manual.window_btc(start.recorded_at, now, manual_floating)

    def counted(
        account: float | None, of_test: float | None, of_manual: float | None
    ) -> float | None:
        if account is None:
            return None
        return round(account - (of_test or 0.0) - (of_manual or 0.0), BTC_PLACES)

    day_account = None if book is None else less_deposits(book)
    week_account = None if week_book is None else less_deposits(week_book)
    day_test, week_test = tested(book), tested(week_book)
    day_manual, week_manual = manually(book), manually(week_book)

    missing: list[str] = []
    flags = [transfer_flag(t) for t in transfers]
    if book is None:
        missing.append(no_book(day))
    elif book.b_usd is None:
        missing.append(old_book(day))
    elif book.im_rate_source not in (None, GET_MARGINS):
        flags.append(fallback_flag(book))
    if week_book is None:
        missing.append(no_week(monday))
    if equity is None and (book is not None or week_book is not None):
        missing.append(NO_BALANCE)
    sized = book is not None and book.b_usd is not None
    return AccountInputs(
        day_start_balance=None if book is None else book.day_start_balance,
        day_start_equity_btc=None if book is None else book.day_start_equity_btc,
        b=book.b_usd if sized and book is not None else None,
        b_btc=book.b_btc if sized and book is not None else None,
        margin_band_pct=None if book is None else book.margin_band_pct,
        im_rate=None if book is None else book.im_rate,
        limits=None if book is None else book.limits,
        day_pnl_btc=counted(day_account, day_test, day_manual),
        week_pnl_btc=counted(week_account, week_test, week_manual),
        account_day_pnl_btc=day_account,
        account_week_pnl_btc=week_account,
        test_day_pnl_btc=day_test,
        test_week_pnl_btc=week_test,
        test_open_pnl_btc=round(floating or 0.0, BTC_PLACES) if open_test else 0.0,
        manual_day_pnl_btc=day_manual,
        manual_week_pnl_btc=week_manual,
        missing=tuple(missing),
        flags=tuple(flags),
        book_late=book is not None and book.late,
        book_taken_at=None if book is None else book.taken_at,
        size_factor=size_factor(book) if sized and book is not None else None,
        size_reason=book.size_reason if sized and book is not None else None,
    )


def size_factor(book: DayBook) -> float:
    """The book's slice size factor (#214); a book from before #214 is full size."""
    return FULL_SIZE if book.size_factor is None else book.size_factor


def books_inputs(
    store: BooksStore,
    asset: str,
    ledger: LedgerReader | None = None,
    settings_root: Path | None = None,
) -> Inputs:
    """The monitor's `AccountService` inputs: the books under `store`'s root, the counted P&L
    less the test trades of the journal `ledger` reads (#227), and the owner's switch read from
    `settings_root`'s settings folder (None: not read)."""

    def inputs(now: datetime, reading: AccountReading | None) -> AccountInputs:
        day = now.date()
        test = None if ledger is None else ledger.read(week_start(day), day)
        found = books_state(store, asset, now, reading, test)
        if settings_root is None:
            return found
        return replace(found, trading_mode=read_mode(settings_root).mode)

    return inputs


# --- the job ---------------------------------------------------------------------------------


def deribit_dvol(http: httpx.AsyncClient, currency: str, base_url: str = MAINNET) -> DvolSource:
    """The asset's DVOL daily closes from Deribit's public API (mainnet, no key)."""

    async def closes(now: datetime) -> list[float]:
        response = await http.get(
            f"{base_url}/public/get_volatility_index_data",
            params={
                "currency": currency,
                "start_timestamp": to_ms(now - DVOL_DAYS * ONE_DAY),
                "end_timestamp": to_ms(now),
                "resolution": "1D",
            },
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or "error" in body or "result" not in body:
            raise DvolError(f"DVOL: {body.get('error') if isinstance(body, dict) else body}")
        return dvol_closes(body["result"], now)

    return closes


class BooksRecorder:
    """Each `step` reads the balance, flags a transfer, and writes the day's book: at 00:00, or
    late at the first run past the grace (#123)."""

    def __init__(
        self,
        store: BooksStore,
        asset: str,
        reader: DeribitAccount | str,
        dvol: DvolSource,
        clock: Clock = lambda: datetime.now(UTC),
        config: ConstitutionConfig | None = None,
        grace: timedelta = BOOKS_GRACE,
        poll_every: float = POLL_EVERY,
        snapshots: AccountStore | None = None,
        quiet: QuietDays | None = None,
        ledger: LedgerReader | None = None,
    ) -> None:
        self.store = store
        self.ledger = ledger
        """The bot's journal, for the test trades' P&L a book records (#227); None: not read."""
        self.snapshots = snapshots
        self.asset = asset
        self._reader = reader
        self._dvol = dvol
        self.clock = clock
        self.config = config or ConstitutionConfig()
        self.grace = grace
        self.poll_every = poll_every
        self.quiet = quiet or QuietDays(NYSE_HOLIDAYS)
        self._settled: date | None = None  # the day whose book is written
        self._last: AccountReading | None = None

    async def step(self) -> None:
        now = self.clock()
        if isinstance(self._reader, str):
            return
        try:
            reading = await self._reader.read()
        except KeyCanTrade as refused:
            self._reader = str(refused)
            log.error("books: %s; nothing is recorded", refused)
            return
        except (httpx.HTTPError, DeribitError, KeyError, ValueError, TypeError) as error:
            # The class and Deribit's message only: never the request, which holds the token.
            log.warning("books: account read failed (%s: %s)", type(error).__name__, error)
            return
        self._watch(reading)
        self._snapshot(reading)
        await self._settle(now, reading)

    def _snapshot(self, reading: AccountReading) -> None:
        """Store the minute's equity snapshot (#155); a failed write never stops the books."""
        if self.snapshots is None:
            return
        try:
            self.snapshots.append(self.asset, snapshot_of(reading))
        except (OSError, ValueError) as error:
            log.warning("books %s: equity snapshot not written (%s)", self.asset, error)

    def _watch(self, reading: AccountReading) -> None:
        transfer = transfer_between(self._last, reading)
        self._last = reading
        if transfer is not None:
            self.store.add_transfer(self.asset, transfer)
            log.warning("books %s: %s", self.asset, transfer_flag(transfer))

    async def _settle(self, now: datetime, reading: AccountReading) -> None:
        day = now.date()
        if self._settled == day:
            return
        if self.store.read(self.asset, day) is not None:  # on time or late: never replaced
            self._settled = day
            return
        late = now - midnight(day) > self.grace
        try:
            closes = await self._dvol(now)
        except (httpx.HTTPError, DvolError, KeyError, ValueError, TypeError, IndexError) as error:
            log.warning("books %s %s: DVOL read failed (%s); retrying", self.asset, day, error)
            return
        rate = await self._rate(day)
        size = day_size(day, self.quiet, self.config.quiet_day_size)
        book = open_book(
            self.asset,
            now,
            reading,
            closes,
            rate,
            self.config,
            late=late,
            size=size,
            test_pnl_btc=self._test_pnl(day, reading),
        )
        if isinstance(book, str):
            log.warning("books %s %s: no book yet: %s; retrying", self.asset, day, book)
            return
        self.store.write(book)
        self._settled = day
        log.info(
            "books %s %s: collateral %.2f USD, DVOL %.2f, band %.0f %%, rate %.4f (%s), "
            "B %.0f USD (%.8f BTC at %.2f), size x%g%s%s%s",
            self.asset,
            day,
            book.day_start_balance,
            book.dvol,
            (book.margin_band_pct or 0.0) * 100,
            book.im_rate or 0.0,
            book.im_rate_source,
            book.b_usd or 0.0,
            book.b_btc or 0.0,
            book.index_usd or 0.0,
            size.factor,
            f" ({size.reason})" if size.reason else "",
            " (late)" if late else "",
            "; the week starts" if book.week_start == day else "",
        )
        if late:
            gap = late_gap(book)
            self.store.add_log(
                self.asset,
                now,
                LATE_BOOK,
                taken_at=now.isoformat(),
                gap_from=midnight(day).isoformat(),
                gap_to=now.isoformat(),
                text=gap,
            )
            log.warning("books %s %s: %s", self.asset, day, gap)

    def _test_pnl(self, day: date, reading: AccountReading) -> float | None:
        """The test trades' net P&L since the book before (its reading; else 00:00 the day
        before) to this reading, the open test trade's floating P&L in (#227). None without a
        journal, or when it cannot be read."""
        if self.ledger is None:
            return None
        try:
            before = self.store.read(self.asset, day - ONE_DAY)
            start = before.recorded_at if before is not None else midnight(day - ONE_DAY)
            ledger = self.ledger.read(start.date(), day)
        except (OSError, ValueError) as error:
            log.warning("books %s %s: test trades not read (%s)", self.asset, day, error)
            return None
        return ledger.window_btc(start, reading.as_of, reading.open_pnl_coin)

    async def _rate(self, day: date) -> Rate | None:
        """The initial-margin rate from `get_margins`, else the last one a book recorded."""
        assert not isinstance(self._reader, str)
        try:
            value = await self._reader.margin_rate(self.config.im_reference_usd)
        except (httpx.HTTPError, DeribitError, KeyError, ValueError, TypeError) as error:
            fallback = last_rate(self.store, self.asset, day)
            log.warning(
                "books %s %s: get_margins failed (%s: %s); %s",
                self.asset,
                day,
                type(error).__name__,
                error,
                "no earlier rate" if fallback is None else f"using the {fallback.source}",
            )
            return fallback
        return Rate(value, GET_MARGINS)

    async def run(self) -> None:
        """A step at the start of every minute (00:00 UTC is a minute's start)."""
        while True:
            try:
                await self.step()
            except Exception:  # a bad file must not stop the books
                log.exception("books: the step failed; trying again")
            now = self.clock().timestamp()
            await asyncio.sleep(self.poll_every - now % self.poll_every)


def quiet_days(settings: Settings) -> QuietDays:
    """The quiet days from the settings (#214): the holidays and `ADL_YEAR_END_WINDOW`."""
    return QuietDays(settings.holidays, YearEndWindow.parse(settings.year_end_window))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adl-books",
        description=(
            "The books at 00:00 UTC (or late): balance, DVOL band, B; transfers flagged; "
            "the equity snapshot every minute."
        ),
    )
    parser.add_argument("--root", default="data", help="where the books are written (Parquet)")
    parser.add_argument(
        "--journal-root",
        default=default_roots()[1],
        help="the bot's journal, for the test trades' P&L a book records (#227); default: --root",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    asset = settings.asset
    http = httpx.AsyncClient(timeout=10)
    reader = account_reader(settings, http, currency=asset)
    if isinstance(reader, str):
        log.error("books: %s; nothing is recorded", reader)
    root = Path(args.root)
    recorder = BooksRecorder(
        BooksStore(root),
        asset,
        reader,
        deribit_dvol(http, asset),
        snapshots=AccountStore(root),
        quiet=quiet_days(settings),
        ledger=LedgerReader(Path(args.journal_root) if args.journal_root else root, asset),
    )
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(recorder.run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
