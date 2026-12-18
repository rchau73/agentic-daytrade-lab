"""The books at 00:00 UTC (#106; PRD C1, C3-C5, C8): the DVOL band, the day-start balance and B,
and the day and week P&L.

`adl-books` (the `books` compose service) runs once a minute:

- **00:00 UTC** (retried each minute up to `BOOKS_GRACE`): it reads the margin balance in USD,
  open P&L included, with the monitor's read-only key (`monitor/account.py`: testnet only, read
  only), and the asset's DVOL daily closes from Deribit's public `get_volatility_index_data`
  (mainnet, no key). The constitution confirms the band (`confirmed_band`) and computes B
  (`day_budget`); the day's book is written to `<root>/books/<ASSET>/<day>.parquet`. Monday's book
  starts the week. Later than the grace the balance is no longer the 00:00 one, so the day gets
  no book: nothing here makes one up.
- **Every minute**: the coin balance is compared with the minute before. A jump with no position
  open at either reading is a deposit or a withdrawal, not P&L. It is written to
  `<root>/books/<ASSET>/transfers/<day>.parquet` and flagged on the monitor's top bar.

The monitor reads the books (`books_inputs`) with its own live balance: day P&L = balance now -
the day's start, week P&L = balance now - Monday's start, both less the deposits seen since.
A withdrawal is flagged but stays counted: with no journal yet (E4) the books cannot tell it from
a quick losing round trip, and counting it can only bring the loss limits closer, never hide a
loss from them.
"""

import argparse
import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.deribit import MAINNET, from_ms, to_ms
from agentic_daytrade_lab.monitor.account import (
    AccountInputs,
    AccountReading,
    DeribitAccount,
    DeribitError,
    Inputs,
    KeyCanTrade,
    account_reader,
)
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    confirmed_band,
    day_budget,
)

log = logging.getLogger(__name__)

BOOKS_GRACE = timedelta(minutes=10)
"""How long after 00:00 UTC the day's book may still be written (a failed read is retried each
minute). Later than that the balance is no longer the day's start."""
POLL_EVERY = 60.0  # seconds
DVOL_DAYS = 30  # daily closes read to confirm the band
TRANSFER_MIN_SHARE = 0.001
"""A coin-balance move above this share of the balance, with no position open, is a transfer."""
ONE_DAY = timedelta(days=1)

MISSED = "the books service was not running, or could not read the account, at 00:00 UTC"

Clock = Callable[[], datetime]
DvolSource = Callable[[datetime], Awaitable[list[float]]]
"""The DVOL daily closes completed by `now`, oldest first."""


class DvolError(Exception):
    """Deribit's DVOL answer was an error or not the expected shape."""


@dataclass(frozen=True)
class DayBook:
    """One UTC day's book, written once at 00:00 UTC (C8). Money in USD."""

    asset: str
    day: date
    recorded_at: datetime
    currency: str
    balance_coin: float
    day_start_balance: float  # the margin balance in USD at 00:00, open P&L included
    dvol: float  # the last completed DVOL daily close
    band_pct: float  # the confirmed band (C1)
    b: float  # day_budget: the band's share of the day-start balance
    week_start: date  # the Monday whose book starts this day's week (C5)
    config_version: str


@dataclass(frozen=True)
class Transfer:
    """A balance jump with no position open: a deposit (> 0) or a withdrawal (< 0)."""

    time: datetime
    currency: str
    amount_coin: float
    amount_usd: float | None  # valued at the reading's own coin price; None when unknown

    @property
    def excluded(self) -> bool:
        """Kept out of the P&L: a deposit with a known USD value."""
        return self.amount_coin > 0 and self.amount_usd is not None


BOOK_SCHEMA = pa.schema(
    [
        ("asset", pa.string()),
        ("day", pa.date32()),
        ("recorded_at", pa.timestamp("ms", tz="UTC")),
        ("currency", pa.string()),
        ("balance_coin", pa.float64()),
        ("day_start_balance", pa.float64()),
        ("dvol", pa.float64()),
        ("band_pct", pa.float64()),
        ("b", pa.float64()),
        ("week_start", pa.date32()),
        ("config_version", pa.string()),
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
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), tmp)
    os.replace(tmp, path)


class BooksStore:
    """Layout: `<root>/books/BTC/2026-12-18.parquet` (one row) and
    `<root>/books/BTC/transfers/2026-12-18.parquet` (a row per transfer). A day with no book has
    no file."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "books" / asset / f"{day.isoformat()}.parquet"

    def transfers_path(self, asset: str, day: date) -> Path:
        return self.root / "books" / asset / "transfers" / f"{day.isoformat()}.parquet"

    def write(self, book: DayBook) -> Path:
        """Write the day's book (writing it again replaces it), via a temporary name."""
        path = self.path(book.asset, book.day)
        _write(path, [asdict(book)], BOOK_SCHEMA)
        return path

    def read(self, asset: str, day: date) -> DayBook | None:
        path = self.path(asset, day)
        if not path.exists():
            return None
        raw = pq.read_table(path).to_pylist()[0]
        return DayBook(**{**raw, "recorded_at": raw["recorded_at"].astimezone(UTC)})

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
            for raw in pq.read_table(path).to_pylist()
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


def open_book(
    asset: str,
    now: datetime,
    reading: AccountReading,
    closes: list[float],
    config: ConstitutionConfig,
) -> DayBook | str:
    """The day's book from the 00:00 balance and the DVOL closes, or why there is none."""
    if reading.balance_usd is None:
        return "no USD margin balance in the account reading"
    band = confirmed_band(closes, config)
    if band is None:
        return "no completed DVOL daily close"
    state = AccountState(
        day_start_balance=reading.balance_usd,
        band_pct=band,
        day_pnl=0.0,
        week_pnl=0.0,
        open_slices=0,
        data_age={},
    )
    return DayBook(
        asset=asset,
        day=now.date(),
        recorded_at=reading.as_of,
        currency=reading.currency,
        balance_coin=reading.balance_coin,
        day_start_balance=reading.balance_usd,
        dvol=closes[-1],
        band_pct=band,
        b=day_budget(state, config),
        week_start=week_start(now.date()),
        config_version=config.version,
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
    elif transfer.amount_coin > 0:
        effect = "counted in the P&L: no USD value to take out"
    else:
        effect = "counted in the P&L: the books cannot tell it from a losing trade"
    return (
        f"{kind} of {transfer.amount_coin:+.6f} {transfer.currency}{usd} at "
        f"{transfer.time:%Y-%m-%d %H:%M} UTC with no position open: {effect}"
    )


def no_book(day: date) -> str:
    return (
        f"No book for {day}: the books service records the balance at 00:00 UTC, the DVOL band "
        "and B (C1, C8); until it does, B and the day P&L are unavailable"
    )


def no_week(monday: date) -> str:
    return (
        f"Week P&L: no book for Monday {monday}: the week is measured from Monday 00:00 UTC "
        "(C5, C8)"
    )


NO_BALANCE = "Day and week P&L: no USD balance read from the account"


def books_state(
    store: BooksStore, asset: str, now: datetime, reading: AccountReading | None
) -> AccountInputs:
    """The constitution's inputs from the books and the balance read now."""
    day = now.date()
    monday = week_start(day)
    book = store.read(asset, day)
    week_book = book if monday == day else store.read(asset, monday)
    transfers = [
        t
        for n in range((day - monday).days + 1)
        for t in store.transfers(asset, monday + n * ONE_DAY)
    ]
    balance = None if reading is None else reading.balance_usd

    def less_deposits(start: DayBook) -> float | None:
        if balance is None:
            return None
        deposits = sum(
            t.amount_usd or 0.0 for t in transfers if t.excluded and t.time > start.recorded_at
        )
        # To the cent: a coin balance valued at an index carries float noise (850.0000000000001),
        # and -150.00 USD against B = 200 must read as 75 % of the loss limit, not 74.99... %.
        return round(balance - start.day_start_balance - deposits, 2)

    missing: list[str] = []
    if book is None:
        missing.append(no_book(day))
    if week_book is None:
        missing.append(no_week(monday))
    if balance is None and (book is not None or week_book is not None):
        missing.append(NO_BALANCE)
    return AccountInputs(
        day_start_balance=None if book is None else book.day_start_balance,
        band_pct=None if book is None else book.band_pct,
        day_pnl=None if book is None else less_deposits(book),
        week_pnl=None if week_book is None else less_deposits(week_book),
        missing=tuple(missing),
        flags=tuple(transfer_flag(t) for t in transfers),
    )


def books_inputs(store: BooksStore, asset: str) -> Inputs:
    """The monitor's `AccountService` inputs: the books under `store`'s root."""
    return lambda now, reading: books_state(store, asset, now, reading)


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
    """Each `step` reads the balance, flags a transfer, and writes the day's book at 00:00."""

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
    ) -> None:
        self.store = store
        self.asset = asset
        self._reader = reader
        self._dvol = dvol
        self.clock = clock
        self.config = config or ConstitutionConfig()
        self.grace = grace
        self.poll_every = poll_every
        self._settled: date | None = None  # the day whose book is written, or known missed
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
        await self._settle(now, reading)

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
        if self.store.read(self.asset, day) is not None:
            self._settled = day
            return
        if now - midnight(day) > self.grace:
            log.warning("books %s %s: no book: %s", self.asset, day, MISSED)
            self._settled = day
            return
        try:
            closes = await self._dvol(now)
        except (httpx.HTTPError, DvolError, KeyError, ValueError, TypeError, IndexError) as error:
            log.warning("books %s %s: DVOL read failed (%s); retrying", self.asset, day, error)
            return
        book = open_book(self.asset, now, reading, closes, self.config)
        if isinstance(book, str):
            log.warning("books %s %s: no book yet: %s; retrying", self.asset, day, book)
            return
        self.store.write(book)
        self._settled = day
        log.info(
            "books %s %s: day start %.2f USD, DVOL %.2f, band %.0f %%, B %.2f USD%s",
            self.asset,
            day,
            book.day_start_balance,
            book.dvol,
            book.band_pct * 100,
            book.b,
            "; the week starts" if book.week_start == day else "",
        )

    async def run(self) -> None:
        """A step at the start of every minute (00:00 UTC is a minute's start)."""
        while True:
            try:
                await self.step()
            except Exception:  # a bad file must not stop the books
                log.exception("books: the step failed; trying again")
            now = self.clock().timestamp()
            await asyncio.sleep(self.poll_every - now % self.poll_every)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adl-books",
        description="The books at 00:00 UTC: balance, DVOL band, B; transfers flagged.",
    )
    parser.add_argument("--root", default="data", help="where the books are written (Parquet)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    asset = settings.asset
    http = httpx.AsyncClient(timeout=10)
    reader = account_reader(settings, http, currency=asset)
    if isinstance(reader, str):
        log.error("books: %s; nothing is recorded", reader)
    recorder = BooksRecorder(BooksStore(Path(args.root)), asset, reader, deribit_dvol(http, asset))
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(recorder.run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
