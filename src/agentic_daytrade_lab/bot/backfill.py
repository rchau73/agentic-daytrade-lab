"""`adl-bot backfill-fill` (#256): journal a fill a restart replayed but never wrote.

Before #256 a restart that found the journal's open trade closed on the exchange (a stop that
filled while the bot was down) wrote `trade closed` with no `fill` line for that stop, so the
trade's P&L and fees were missing (trade 5993455, 2026-12-23). This one-off command reads the
order's fills from the exchange and writes the `fill` lines the journal lacks:

    adl-bot --journal-root /app/bot backfill-fill --day 2026-12-23 \
        --label adl-1223121906-5993455-1-stop            # prints the lines it would write
    ... backfill-fill ... --write                         # appends them

- **Read-only key only.** It reads `DERIBIT_READ_CLIENT_ID` / `DERIBIT_READ_CLIENT_SECRET`
  (`DERIBIT_ENV=testnet`), never the trading key, and refuses a token with a `read_write`
  scope. It calls `public/auth` and `private/get_user_trades_by_instrument`, nothing else.
- **The same fields as a live fill** (`Bot._journal_fill`): `fill_time` (the exchange's), `label`,
  `kind`, `direction`, `amount`, `price`, `trade_id`, `fee`, `fee_currency`, `liquidity`, plus
  `backfilled: "#256"`. Its `time` is the trade's `trade closed` line's: when the fixed bot would
  have written it. It is appended (the file is never rewritten, so a running bot's lines are
  never lost); the readers (the monitor, the analyst, the open-trade fold) go by the trade's
  number, not by the line's place, and a closed trade stays closed.
- **Never twice.** A fill whose `trade_id` the journal already holds is skipped; run again, it
  writes nothing.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import count
from typing import Any, Literal

import httpx
from pydantic import SecretStr

from agentic_daytrade_lab.bot.journal import (
    FILL,
    STOP_SUFFIX,
    TRADE_CLOSED,
    BotJournal,
    dumps,
    parse_time,
)
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.monitor.account import (
    TESTNET,
    TESTNET_ENV,
    DeribitError,
    KeyCanTrade,
    MethodNotAllowed,
)

log = logging.getLogger(__name__)

ALLOWED_METHODS = frozenset({"public/auth", "private/get_user_trades_by_instrument"})
"""Every Deribit method this module may call: read only. No order endpoint, ever."""

BACKFILLED = "#256"
LOOK_BACK_DAYS = 7  # the journal days read for the trade's fills already journaled (C8)

NO_KEY = "no read-only Deribit key (DERIBIT_READ_CLIENT_ID and DERIBIT_READ_CLIENT_SECRET)"
NOT_TESTNET = "DERIBIT_ENV is not testnet: only the testnet account is read"
CAN_TRADE = "the read key's token has a read_write scope: a read-only key is needed"


class TradesReader:
    """The account's trades on one instrument, read only, over Deribit's JSON-RPC HTTP API."""

    def __init__(
        self,
        client_id: SecretStr,
        client_secret: SecretStr,
        http: httpx.AsyncClient,
        base_url: str = TESTNET,
    ) -> None:
        self._id = client_id
        self._secret = client_secret
        self._http = http
        self._base = base_url
        self._ids = count(1)

    def __repr__(self) -> str:
        return "TradesReader()"

    async def trades(self, instrument: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        """The account's trades on `instrument` from `start_ms` to `end_ms`, oldest first."""
        token = await self._token()
        out: dict[str, dict[str, Any]] = {}
        start = start_ms
        while True:
            result = await self._call(
                "private/get_user_trades_by_instrument",
                {
                    "instrument_name": instrument,
                    "start_timestamp": start,
                    "end_timestamp": end_ms,
                    "count": 1000,
                    "sorting": "asc",
                },
                token,
            )
            batch = result.get("trades", [])
            for trade in batch:
                out.setdefault(str(trade["trade_id"]), trade)
            if not batch or not result.get("has_more"):
                return list(out.values())
            start = int(batch[-1]["timestamp"])

    async def _token(self) -> SecretStr:
        result = await self._call(
            "public/auth",
            {
                "grant_type": "client_credentials",
                "client_id": self._id.get_secret_value(),
                "client_secret": self._secret.get_secret_value(),
            },
        )
        scopes = str(result.get("scope", "")).split()
        if any(scope.endswith(":read_write") for scope in scopes):
            raise KeyCanTrade(CAN_TRADE)
        return SecretStr(str(result["access_token"]))

    async def _call(
        self, method: str, params: dict[str, Any], token: SecretStr | None = None
    ) -> dict[str, Any]:
        """One JSON-RPC call, POSTed so no credential is ever in a URL. Only
        `ALLOWED_METHODS` pass."""
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowed(f"{method} is not a read-only method the backfill may call")
        headers = {} if token is None else {"Authorization": f"Bearer {token.get_secret_value()}"}
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        response = await self._http.post(f"{self._base}/{method}", json=body, headers=headers)
        try:
            payload = response.json()
        except ValueError:
            raise DeribitError(method, f"HTTP {response.status_code}, not JSON") from None
        if not isinstance(payload, dict):
            raise DeribitError(method, f"HTTP {response.status_code}, not a JSON-RPC answer")
        error = payload.get("error")
        if error is not None:
            code = error.get("code") if isinstance(error, dict) else None
            text = error.get("message", "error") if isinstance(error, dict) else "error"
            raise DeribitError(method, str(text), code if isinstance(code, int) else None)
        result = payload.get("result")
        if not isinstance(result, dict):
            raise DeribitError(method, f"HTTP {response.status_code}, no result")
        return result


def trades_reader(settings: Settings, http: httpx.AsyncClient) -> TradesReader | str:
    """The reader the settings allow, or why there is none. The read key only: never the
    trading key (DERIBIT_CLIENT_ID/SECRET), which this module does not read."""
    client_id, secret = settings.deribit_read_client_id, settings.deribit_read_client_secret
    if client_id is None or secret is None:
        return NO_KEY
    if not client_id.get_secret_value() or not secret.get_secret_value():
        return NO_KEY
    if settings.deribit_env != TESTNET_ENV:
        return NOT_TESTNET
    return TradesReader(client_id, secret, http)


def trade_of(label: str) -> int:
    """The bot's trade number in an order's label, `adl-<run>-<trade>-<slice or step>[-stop]`."""
    parts = label.split("-")
    if len(parts) < 4 or parts[0] != "adl" or not parts[2].isdigit():
        raise ValueError(f"{label} is not a label of one of the bot's trades")
    return int(parts[2])


def kind_of(label: str) -> Literal["entry", "stop", "close"]:
    """As the order client names it: a protective stop, a resting exit (`-x<step>`), an entry."""
    if label.endswith(STOP_SUFFIX):
        return "stop"
    tail = label.rsplit("-", 1)[-1]
    if tail.startswith("x") and tail[1:].isdigit():
        return "close"
    return "entry"


@dataclass(frozen=True)
class Plan:
    """What the backfill would write: the lines, and the trade's `trade closed` time."""

    trade: int
    closed_at: datetime
    lines: list[dict[str, Any]]
    skipped: list[str]
    """The trade ids of the label's fills the journal already holds."""


def plan(
    journal: BotJournal, day: date, label: str, exchange_trades: Iterable[dict[str, Any]]
) -> Plan:
    """The `fill` lines `day`'s journal lacks for `label`'s fills on the exchange.

    Raises ValueError when the trade has no `trade closed` line on `day` (a trade still open
    gets its fills from the running bot, not from here)."""
    number = trade_of(label)
    closed: dict[str, Any] | None = None
    for line in journal.lines(day):
        if line.get("event") == TRADE_CLOSED and line.get("trade") == number:
            closed = line
    if closed is None:
        raise ValueError(f"trade {number} has no `trade closed` line on {day.isoformat()}")
    closed_at = parse_time(str(closed["time"]))
    held = {
        str(line.get("trade_id"))
        for back in range(LOOK_BACK_DAYS, -1, -1)
        for line in journal.lines(day - timedelta(days=back))
        if line.get("event") == FILL and line.get("trade") == number
    }
    lines: list[dict[str, Any]] = []
    skipped: list[str] = []
    for trade in sorted(exchange_trades, key=lambda t: int(t.get("timestamp", 0))):
        if trade.get("label") != label:
            continue
        trade_id = str(trade["trade_id"])
        if trade_id in held:
            skipped.append(trade_id)
            continue
        held.add(trade_id)
        record: dict[str, Any] = {
            "time": closed_at,
            "asset": journal.asset,
            "event": FILL,
            "trade": number,
            "fill_time": datetime.fromtimestamp(int(trade["timestamp"]) / 1000, UTC),
            "label": label,
            "kind": kind_of(label),
            "direction": str(trade["direction"]),
            "amount": float(trade["amount"]),
            "price": float(trade["price"]),
            "trade_id": trade_id,
            "fee": None if trade.get("fee") is None else float(trade["fee"]),
            "fee_currency": None if trade.get("fee_currency") is None else trade["fee_currency"],
            "liquidity": None if trade.get("liquidity") is None else str(trade["liquidity"]),
            "backfilled": BACKFILLED,
        }
        if closed.get("mode") is not None:
            record["mode"] = closed["mode"]  # a test trade's line stays a test trade's (#227)
        lines.append(record)
    return Plan(number, closed_at, lines, skipped)


def day_window_ms(day: date) -> tuple[int, int]:
    start = datetime.combine(day, time(), UTC)
    return int(start.timestamp() * 1000), int((start + timedelta(days=1)).timestamp() * 1000)


async def backfill(
    reader: TradesReader,
    journal: BotJournal,
    instrument: str,
    day: date,
    label: str,
    write: bool,
) -> Plan:
    """Read `label`'s fills of `day` from the exchange; with `write`, append the missing lines."""
    start, end = day_window_ms(day)
    found = await reader.trades(instrument, start, end)
    result = plan(journal, day, label, found)
    if write:
        for record in result.lines:
            journal.write_line(result.closed_at, dumps(record))
    return result


async def run_backfill(
    settings: Settings,
    journal: BotJournal,
    day: date,
    label: str,
    write: bool,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """The command: 0 done (or nothing to do), 1 refused by the journal, 2 no usable key or
    the exchange not read. `transport` is the tests' fake exchange."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as http:
        reader = trades_reader(settings, http)
        if isinstance(reader, str):
            print(f"backfill: {reader}")
            return 2
        try:
            result = await backfill(
                reader, journal, f"{settings.asset}-PERPETUAL", day, label, write
            )
        except KeyCanTrade as refused:
            print(f"backfill: {refused}")
            return 2
        except (DeribitError, httpx.HTTPError) as error:
            print(f"backfill: the exchange was not read: {error}")
            return 2
        except ValueError as refused:
            print(f"backfill: {refused}")
            return 1
    for trade_id in result.skipped:
        print(f"already journaled: {trade_id}")
    if not result.lines:
        print(f"trade {result.trade}: no fill of {label} to add")
        return 0
    for record in result.lines:
        print(dumps(record))
    where = journal.path(result.closed_at)
    if write:
        print(f"trade {result.trade}: {len(result.lines)} fill line(s) appended to {where}")
    else:
        print(f"trade {result.trade}: dry run; add --write to append to {where}")
    return 0
