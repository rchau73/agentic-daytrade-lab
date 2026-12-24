"""The top bar's data (#30): the Deribit account, read only, and the cards beside it.

`WS /ws/account` sends two messages every 5 s (ADR 0008):

- `account`: the balance from Deribit (`private/get_account_summary`), and B, the P&L in % of B
  and the limits computed ONLY by `trading/constitution.py` (`AccountState`, `limits_of`,
  `close_all_due`, `ConstitutionConfig`). B, its margin band, the limits, the balance at
  00:00 UTC and the day and week P&L come from the books (`monitor/books.py`, #106); what is
  not there yet (before the first 00:00 UTC, or a missed one) is sent as None, with the reason
  in `missing`: nothing here makes one up. The books count in BTC (#168): the P&L, the limits
  and the distances to them are in BTC, each with a USD reference at the current index (the
  BTC figure x the index now) that nothing is compared with.
- `regime`: the gamma regime and flip of the latest 0DTE wall row (the walls recorder's), with
  the distance from the row's own spot to the flip, computed here so the browser does none.
  The day's sigma range is #28's `sigma` message on `/ws/market`.

The Deribit key is read only, testnet only for now: any other `DERIBIT_ENV` is refused. Only
`public/auth`, `private/get_account_summary`, `private/get_position` (the open position's
floating P&L, #136), `private/get_margins` (the initial-margin rate the books size B from, #152)
and `public/get_index_price` can be called (`ALLOWED_METHODS`); the client
refuses any other method before it reaches the network, so it can never place, edit or cancel
an order. The access token stays in this process: never logged, never sent to the browser.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from agentic_daytrade_lab.bot.trading_mode import TradingMode
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.monitor.schema import (
    AccountData,
    AccountMessage,
    Regime,
    RegimeData,
    RegimeMessage,
)
from agentic_daytrade_lab.trading.constitution import (
    C3_DRAWDOWN,
    AccountState,
    ConstitutionConfig,
    Limits,
    close_all_due,
    im_rate,
    limits_of,
)
from agentic_daytrade_lab.trading.quiet_days import SizeReason

log = logging.getLogger(__name__)

TESTNET = "https://test.deribit.com/api/v2"
TESTNET_ENV = "testnet"
ALLOWED_METHODS = frozenset(
    {
        "public/auth",
        "private/get_account_summary",
        "private/get_position",  # #136: the open position's floating P&L, read only
        "private/get_margins",  # #152: the initial-margin rate B is sized from, read only
        "public/get_index_price",
    }
)
"""Every Deribit method this module may call: read only. No order endpoint, ever."""

NOT_CONNECTED = "account not connected"
NO_KEY = (
    f"{NOT_CONNECTED}: no read-only Deribit key "
    "(DERIBIT_READ_CLIENT_ID and DERIBIT_READ_CLIENT_SECRET)"
)
NOT_TESTNET = (
    f"{NOT_CONNECTED}: DERIBIT_ENV is not testnet; this monitor reads the testnet account only"
)
CAN_TRADE = f"{NOT_CONNECTED}: read-only key needed"
"""What the bar says when the key's token has a read_write scope; the scopes are not sent."""

POLL_EVERY = 5.0  # seconds (ADR 0008)
MAX_BACKOFF = 60.0
REAUTH_BEFORE = timedelta(seconds=60)  # get a new token this long before the old one expires

# The constitution's inputs when no books are wired in: sent as None, with why. With the books
# (`monitor/books.py`) the reasons are theirs, naming the missing day.
MISSING_BAND = "B: no books read: no margin band or initial-margin rate to size it from (C1)"
MISSING_DAY_START = "Balance at 00:00 UTC: no books read, so B is unavailable (C1, C8)"
MISSING_DAY_PNL = "Day P&L: no books read: no balance at 00:00 UTC to measure from (C8)"
MISSING_WEEK_PNL = "Week P&L: no books read: no balance at Monday 00:00 UTC to measure from (C5)"
MISSING_OPEN_PNL = (
    "Open P&L: the position was not read from Deribit, so the day P&L is not split into "
    "realized and open"
)

NO_WALLS = "No walls yet: the first walls are computed at the next full minute"

Clock = Callable[[], datetime]


class DeribitError(Exception):
    """Deribit answered with an error, or not with JSON. The text never holds a credential."""

    def __init__(self, method: str, detail: str, code: int | None = None) -> None:
        super().__init__(f"{method}: {detail}" + ("" if code is None else f" (code {code})"))
        self.method = method
        self.code = code


class MethodNotAllowed(Exception):
    """A method outside `ALLOWED_METHODS`: refused before any request is made."""


class NotTestnet(ValueError):
    """The account client was asked for an environment other than testnet."""


class KeyCanTrade(Exception):
    """The key's token has a read_write scope: the monitor refuses it."""


@dataclass(frozen=True)
class AccountReading:
    """What Deribit's account summary says, at `as_of`."""

    as_of: datetime
    currency: str
    balance_coin: float  # margin balance in the coin, open P&L included
    balance_usd: float | None  # the account's total margin balance in USD, when Deribit sends it
    initial_margin: float | None = None  # in the coin; 0 when no position is open
    open_pnl_usd: float | None = None
    """The open position's floating P&L (#136): Deribit's `floating_profit_loss` (in the coin
    for the inverse perpetual) valued at the index; 0.0 with no position, None when not read."""
    open_pnl_coin: float | None = None  # the same floating P&L in the coin (#155)
    index_usd: float | None = None  # the coin's Deribit index, when it was read (#155)


class DeribitAccount:
    """The testnet account, read only, over Deribit's JSON-RPC HTTP API."""

    def __init__(
        self,
        client_id: SecretStr,
        client_secret: SecretStr,
        environment: str,
        http: httpx.AsyncClient,
        currency: str = "BTC",
        clock: Clock = lambda: datetime.now(UTC),
        base_url: str = TESTNET,
    ) -> None:
        if environment != TESTNET_ENV:
            raise NotTestnet(NOT_TESTNET)
        self.environment = environment
        self._id = client_id
        self._secret = client_secret
        self._http = http
        self._currency = currency
        self._clock = clock
        self._base = base_url
        self._token: SecretStr | None = None
        self._expires: datetime | None = None
        self._ids = count(1)

    def __repr__(self) -> str:
        return f"DeribitAccount(environment={self.environment!r}, currency={self._currency!r})"

    async def read(self) -> AccountReading:
        token = await self._valid_token()
        try:
            result = await self._call(
                "private/get_account_summary",
                {"currency": self._currency, "extended": True},
                token=token,
            )
        except DeribitError:
            self._token = None  # an expired or revoked token: authenticate again next time
            raise
        currency = str(result.get("currency", self._currency))
        coin = float(result["margin_balance"])
        floating = await self._floating_pnl(currency, token)
        usd = result.get("total_margin_balance_usd")
        price: float | None = None
        if usd is None or floating:
            # Deribit's account summary carries no USD figure for a coin account (checked on
            # testnet, 2026-12-18): value the margin balance, and the open position's floating
            # P&L, at the coin's Deribit index.
            index = await self._call(
                "public/get_index_price", {"index_name": f"{currency.lower()}_usd"}
            )
            price = float(index["index_price"])
        if usd is None:
            usd = coin * (price or 0.0)
        margin = result.get("initial_margin")
        return AccountReading(
            as_of=self._clock(),
            currency=currency,
            balance_coin=coin,
            balance_usd=float(usd),
            initial_margin=None if margin is None else float(margin),
            open_pnl_usd=None if floating is None else floating * (price or 0.0),
            open_pnl_coin=floating,
            index_usd=price,
        )

    async def margin_rate(self, amount_usd: float) -> float:
        """The perpetual's initial-margin rate (#152, C1): `private/get_margins` for `amount_usd`
        at the index, the larger of the buy and sell margins (in the coin) valued at the index,
        over the amount. Raises `DeribitError` (or a KeyError/ValueError on a bad answer)."""
        token = await self._valid_token()
        index = await self._call(
            "public/get_index_price", {"index_name": f"{self._currency.lower()}_usd"}
        )
        price = float(index["index_price"])
        margins = await self._call(
            "private/get_margins",
            {
                "instrument_name": f"{self._currency}-PERPETUAL",
                "amount": amount_usd,
                "price": price,
            },
            token=token,
        )
        margin = max(float(margins["buy"]), float(margins["sell"]))
        if margin <= 0 or price <= 0:
            raise ValueError(f"get_margins: no initial margin ({margin}) at {price}")
        return im_rate(margin, price, amount_usd)

    async def _floating_pnl(self, currency: str, token: SecretStr) -> float | None:
        """The perpetual's open position's floating P&L in the coin (0.0 when flat), or None
        when Deribit does not answer: the balance is still shown, the split is not (#136)."""
        try:
            position = await self._call(
                "private/get_position", {"instrument_name": f"{currency}-PERPETUAL"}, token=token
            )
        except DeribitError as error:
            log.warning("Deribit position read failed (%s); the open P&L is unknown", error)
            return None
        if not float(position.get("size") or 0.0):
            return 0.0
        return float(position.get("floating_profit_loss") or 0.0)

    async def _valid_token(self) -> SecretStr:
        now = self._clock()
        if self._token is None or self._expires is None or now >= self._expires - REAUTH_BEFORE:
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
            self._token = SecretStr(str(result["access_token"]))
            self._expires = now + timedelta(seconds=float(result.get("expires_in", 0)))
        return self._token

    async def _call(
        self, method: str, params: dict[str, Any], token: SecretStr | None = None
    ) -> dict[str, Any]:
        """One JSON-RPC call, POSTed so no credential is ever in a URL (which servers and
        proxies log). Only `ALLOWED_METHODS` pass."""
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowed(f"{method} is not a read-only method this monitor may call")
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


def account_reader(
    settings: Settings, http: httpx.AsyncClient, currency: str = "BTC"
) -> DeribitAccount | str:
    """The account client the settings allow, or why there is none (shown on the bar)."""
    """The monitor's own read-only key only: never the trading key (DERIBIT_CLIENT_ID/SECRET)."""
    client_id, secret = settings.deribit_read_client_id, settings.deribit_read_client_secret
    if client_id is None or secret is None:
        return NO_KEY
    if not client_id.get_secret_value() or not secret.get_secret_value():
        return NO_KEY
    if settings.deribit_env != TESTNET_ENV:
        return NOT_TESTNET
    return DeribitAccount(
        client_id,
        secret,
        settings.deribit_env,
        http,
        currency=currency,
    )


# --- the money, by the constitution ------------------------------------------------------------


@dataclass(frozen=True)
class AccountInputs:
    """The constitution's `AccountState` inputs from the books (`monitor/books.py`, #106, #152).

    None: not available. `missing` holds the source's own reasons for its None values; left None,
    the generic ones are used. `flags` are what the owner should look at (a deposit or a
    withdrawal seen in the balance, B from a fallback rate), shown on the bar. `book_late`
    (#123): the day's book was taken late, at `book_taken_at`, so B and the day P&L count from
    then, not from 00:00 UTC. `b`, `b_btc`, `margin_band_pct`, `im_rate` and `limits` are the
    book's (#152, #168): what the day was sized with, read back as written. The P&L and the
    limits are in BTC (#168).
    """

    day_start_balance: float | None = None  # USD, a reference
    day_start_equity_btc: float | None = None
    b: float | None = None  # USD notional: sizes the slices (C1, C2)
    b_btc: float | None = None  # B fixed in BTC at the book: the limits' base (C3-C5, #168)
    margin_band_pct: float | None = None
    im_rate: float | None = None
    limits: Limits | None = None  # in BTC (#168)
    day_pnl_btc: float | None = None
    week_pnl_btc: float | None = None
    missing: tuple[str, ...] | None = None
    flags: tuple[str, ...] = ()
    book_late: bool = False
    book_taken_at: datetime | None = None
    size_factor: float | None = None  # the day's slice size (#214): 1, or 0.5 on a quiet day
    size_reason: SizeReason | None = None  # "weekend", "holiday", "year-end"; None at full size
    # #227 (C12): `day_pnl_btc` and `week_pnl_btc` are the COUNTED P&L, the account's change less
    # the test trades' net P&L; these are the parts. 0.0 test with no test trade.
    account_day_pnl_btc: float | None = None  # the account's change since the day's book
    account_week_pnl_btc: float | None = None  # ... since Monday's
    test_day_pnl_btc: float | None = None  # the test trades' net P&L since the day's book
    test_week_pnl_btc: float | None = None  # ... since Monday's
    test_open_pnl_btc: float = 0.0  # the open test trade's floating P&L (in the test day's)
    # #269 (C13): the manual trades' net P&L, out of the counted P&L as the test trades'.
    manual_day_pnl_btc: float | None = None  # since the day's book
    manual_week_pnl_btc: float | None = None  # ... since Monday's
    trading_mode: TradingMode | None = None  # the owner's switch, as the settings file says


def no_inputs(now: datetime, reading: AccountReading | None) -> AccountInputs:
    return AccountInputs()


def _pct(value: float | None, b: float | None) -> float | None:
    """`value` in percent of B, both in BTC: -0.00807 of B 1.614 BTC is -0.5. To 1e-6 %, so the
    float noise of a satoshi division (-0.37499999999999994) does not move a 75 % threshold."""
    if value is None or b is None or b <= 0:
        return None
    return round(value / b * 100, 6)


def index_now(reading: AccountReading | None) -> float | None:
    """The coin's index now, the USD references' rate: the one read, else the reading's own USD
    balance over its coin balance."""
    if reading is None:
        return None
    if reading.index_usd:
        return reading.index_usd
    if reading.balance_usd is not None and reading.balance_coin:
        return reading.balance_usd / reading.balance_coin
    return None


def _usd(btc: float | None, index: float | None) -> float | None:
    """A BTC figure's USD reference at the index now, to the cent."""
    return None if btc is None or index is None else round(btc * index, 2)


def _btc(value: float | None) -> float | None:
    return None if value is None else round(value, 8)


def account_data(
    reading: AccountReading | None,
    inputs: AccountInputs,
    now: datetime,
    config: ConstitutionConfig,
    status: str | None = None,
    environment: str | None = None,
    currency: str = "BTC",
) -> AccountData:
    """The `account` message: B, the P&L in % of B and the limits, only through the
    constitution and the day's book; in BTC (#168), with USD references at the index now."""
    missing = [] if inputs.missing is None else list(inputs.missing)
    if inputs.missing is None:
        if inputs.b is None:
            missing.append(MISSING_BAND)
        if inputs.day_start_balance is None:
            missing.append(MISSING_DAY_START)
        if inputs.day_pnl_btc is None:
            missing.append(MISSING_DAY_PNL)
        if inputs.week_pnl_btc is None:
            missing.append(MISSING_WEEK_PNL)

    # The day P&L split (#136), in BTC (#168): open is the position's floating P&L in the coin;
    # realized = day - open. Counted in BTC, a rally on the balance is in neither.
    index = index_now(reading)
    day_btc, week_btc = inputs.day_pnl_btc, inputs.week_pnl_btc
    open_btc = None
    if reading is not None and reading.open_pnl_coin is not None:
        open_btc = round(reading.open_pnl_coin, 8)
    elif reading is not None and reading.open_pnl_usd is not None and index:
        open_btc = round(reading.open_pnl_usd / index, 8)
    elif reading is not None:
        missing.append(MISSING_OPEN_PNL)
    if open_btc is not None and inputs.test_open_pnl_btc:
        open_btc = round(open_btc - inputs.test_open_pnl_btc, 8)  # #227: a test trade's is not
    realized_btc = None
    if day_btc is not None and open_btc is not None:
        realized_btc = round(day_btc - open_btc, 8)

    b = inputs.b if inputs.b is not None and inputs.b > 0 else None
    b_btc = None
    if b is not None and inputs.b_btc is not None and inputs.b_btc > 0:
        b_btc = inputs.b_btc
    limits = None
    limit_reached = None
    if b is not None and b_btc is not None:
        state = AccountState(
            b=b,
            b_btc=b_btc,
            day_pnl_btc=day_btc or 0.0,
            week_pnl_btc=week_btc or 0.0,
            open_slices=0,
            data_age={},
            limits=inputs.limits,
        )
        limits = limits_of(state, config)
        if day_btc is not None:
            limit_reached = close_all_due(state, now, config) == C3_DRAWDOWN

    day_target = None if limits is None else limits.daily_target
    day_limit = None if limits is None else limits.daily_drawdown
    week_goal = None if limits is None else limits.weekly_goal
    week_limit = None if limits is None else limits.weekly_drawdown
    to_day_target = None if day_target is None else _to(day_target, day_btc)
    to_day_limit = None if day_limit is None else _from(day_limit, day_btc)
    to_week_goal = None if week_goal is None else _to(week_goal, week_btc)
    to_week_limit = None if week_limit is None else _from(week_limit, week_btc)
    return AccountData(
        connected=reading is not None,
        status=status,
        environment=environment,
        balance=None if reading is None else reading.balance_usd,
        balance_coin=None if reading is None else reading.balance_coin,
        currency=currency if reading is None else reading.currency,
        b=b,
        b_btc=b_btc,
        index_usd=index,
        margin_band_pct=inputs.margin_band_pct,
        im_rate=inputs.im_rate,
        day_pnl_btc=day_btc,
        week_pnl_btc=week_btc,
        day_pnl=_usd(day_btc, index),
        week_pnl=_usd(week_btc, index),
        day_pnl_pct=_pct(day_btc, b_btc),
        week_pnl_pct=_pct(week_btc, b_btc),
        open_pnl_btc=open_btc,
        realized_pnl_btc=realized_btc,
        open_pnl_usd=_usd(open_btc, index),
        realized_pnl_usd=_usd(realized_btc, index),
        open_pnl_pct=_pct(open_btc, b_btc),
        realized_pnl_pct=_pct(realized_btc, b_btc),
        day_limit=config.daily_drawdown_pct * 100,
        day_target=config.daily_target_pct * 100,
        week_limit=config.weekly_drawdown_pct * 100,
        week_goal=config.weekly_goal_pct * 100,
        day_limit_btc=day_limit,
        day_target_btc=day_target,
        week_limit_btc=week_limit,
        week_goal_btc=week_goal,
        day_limit_usd=_usd(day_limit, index),
        day_target_usd=_usd(day_target, index),
        week_limit_usd=_usd(week_limit, index),
        week_goal_usd=_usd(week_goal, index),
        to_day_target_btc=to_day_target,
        to_day_limit_btc=to_day_limit,
        to_week_goal_btc=to_week_goal,
        to_week_limit_btc=to_week_limit,
        to_day_target=_usd(to_day_target, index),
        to_day_limit=_usd(to_day_limit, index),
        to_week_goal=_usd(to_week_goal, index),
        to_week_limit=_usd(to_week_limit, index),
        day_limit_reached=limit_reached,
        missing=missing,
        flags=list(inputs.flags),
        book_late=inputs.book_late,
        book_taken_at=inputs.book_taken_at,
        as_of=None if reading is None else reading.as_of,
        size_factor=inputs.size_factor if b is not None else None,
        size_reason=inputs.size_reason if b is not None else None,
        trading_mode=inputs.trading_mode,
        account_day_pnl_btc=inputs.account_day_pnl_btc,
        account_day_pnl=_usd(inputs.account_day_pnl_btc, index),
        test_day_pnl_btc=inputs.test_day_pnl_btc,
        test_day_pnl=_usd(inputs.test_day_pnl_btc, index),
        test_week_pnl_btc=inputs.test_week_pnl_btc,
        test_week_pnl=_usd(inputs.test_week_pnl_btc, index),
    )


def _to(target: float, pnl: float | None) -> float | None:
    """BTC the P&L still needs to reach a target (0 once reached)."""
    return None if pnl is None else round(max(0.0, target - pnl), 8)


def _from(drawdown: float, pnl: float | None) -> float | None:
    """BTC the P&L may still lose before a drawdown (0 once reached)."""
    return None if pnl is None else round(max(0.0, pnl - drawdown), 8)


# --- the gamma regime -------------------------------------------------------

_REGIMES: dict[str, Regime] = {
    "POSITIVE": "positive",
    "NEGATIVE": "negative",
    "NEUTRAL": "neutral",
}


def regime_data(row: WallRow | None) -> RegimeData:
    """The gamma card from the latest wall row; unknown when there are no walls."""
    regime = None if row is None or row.regime is None else _REGIMES.get(row.regime.upper())
    if row is None or regime is None or (row.call_wall is None and row.put_wall is None):
        reason = NO_WALLS if row is None or row.reason is None else f"No walls: {row.reason}"
        return RegimeData(
            regime=None,
            flip=None,
            spot=None,
            distance=None,
            distance_pct=None,
            computed_at=None if row is None else row.time,
            expiry=None if row is None else row.expiry,
            reason=reason,
        )
    distance = pct = None
    if row.flip is not None and row.spot is not None and row.flip > 0:
        distance = row.spot - row.flip
        pct = distance / row.flip * 100
    return RegimeData(
        regime=regime,
        flip=row.flip,
        spot=row.spot,
        distance=distance,
        distance_pct=pct,
        computed_at=row.time,
        expiry=row.expiry,
        reason=None,
    )


def latest_wall_row(store: WallStore, asset: str, now: datetime) -> WallRow | None:
    """The newest wall row of today, else of yesterday (just after 00:00 UTC)."""
    for day in (now.date(), now.date() - timedelta(days=1)):
        rows = store.read(asset, day)
        if rows:
            return rows[-1]
    return None


# --- the service --------------------------------------------------------------------------------

Inputs = Callable[[datetime, AccountReading | None], AccountInputs]
"""The books' inputs at `now`, given the latest balance read (None: not connected)."""
Walls = Callable[[datetime], WallRow | None]
CLOSED = None


def no_walls(now: datetime) -> WallRow | None:
    return None


def wall_source(root: Path, asset: str) -> Walls:
    """The latest wall row the walls recorder writes under `root`."""
    walls = WallStore(root)
    return lambda now: latest_wall_row(walls, asset, now)


class AccountService:
    """Polls the account every 5 s (backing off on errors) and sends the top bar's messages."""

    def __init__(
        self,
        asset: str,
        reader: DeribitAccount | str,
        inputs: Inputs = no_inputs,
        walls: Walls = no_walls,
        clock: Clock = lambda: datetime.now(UTC),
        config: ConstitutionConfig | None = None,
        poll_every: float = POLL_EVERY,
        max_backoff: float = MAX_BACKOFF,
        queue_size: int = 100,
    ) -> None:
        self.asset = asset
        self._reader = reader
        self._inputs = inputs
        self._walls = walls
        self.clock = clock
        self.config = config or ConstitutionConfig()
        self.poll_every = poll_every
        self.max_backoff = max_backoff
        self.queue_size = queue_size
        self._reading: AccountReading | None = None
        self._errors = 0
        self._status: str | None = reader if isinstance(reader, str) else "connecting to Deribit"
        self._latest: list[str] = []
        self._pages: set[asyncio.Queue[str | None]] = set()

    async def poll(self) -> float:
        """Read the account once; the seconds to wait before the next read (backoff on errors)."""
        if isinstance(self._reader, str):
            return self.poll_every
        try:
            self._reading = await self._reader.read()
        except KeyCanTrade as refused:
            self._reader = str(refused)
            self._reading = None
            self._status = str(refused)
            log.error("Deribit account: %s", refused)
            return self.poll_every
        except (httpx.HTTPError, DeribitError, KeyError, ValueError, TypeError) as error:
            self._errors += 1
            wait = min(self.max_backoff, self.poll_every * 2**self._errors)
            # The class and Deribit's message only: never the request, which holds the token.
            log.warning(
                "Deribit account read failed (%s: %s); retrying in %.0f s",
                type(error).__name__,
                error,
                wait,
            )
            shown = (
                ""
                if self._reading is None
                else f" Showing the balance read at {self._reading.as_of:%H:%M:%S} UTC."
            )
            self._status = (
                f"Deribit did not answer the account read; retrying in {wait:.0f} s.{shown}"
            )
            return wait
        self._errors = 0
        self._status = None
        return self.poll_every

    def messages(self) -> list[AccountMessage | RegimeMessage]:
        now = self.clock()
        environment = None if isinstance(self._reader, str) else self._reader.environment
        account = account_data(
            self._reading,
            self._inputs(now, self._reading),
            now,
            self.config,
            status=self._status,
            environment=environment,
            currency=self.asset,
        )
        return [
            AccountMessage(asset=self.asset, ts=now, data=account),
            RegimeMessage(asset=self.asset, ts=now, data=regime_data(self._walls(now))),
        ]

    def subscribe(self) -> tuple[asyncio.Queue[str | None], list[str]]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(self.queue_size)
        self._pages.add(queue)
        return queue, list(self._latest)

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        self._pages.discard(queue)

    def publish(self) -> None:
        self._latest = [m.model_dump_json() for m in self.messages()]
        for queue in list(self._pages):
            for text in self._latest:
                try:
                    queue.put_nowait(text)
                except asyncio.QueueFull:
                    log.warning("an account page fell behind; dropping it")
                    self._pages.discard(queue)
                    with contextlib.suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                    queue.put_nowait(CLOSED)
                    break

    async def run(self) -> None:
        """Every `poll_every` seconds: read the account when due, then send both messages."""
        loop = asyncio.get_running_loop()
        next_read = loop.time()
        while True:
            if loop.time() >= next_read:
                next_read = loop.time() + await self.poll()
            try:
                self.publish()
            except Exception:  # a bad wall file must not stop the account stream
                log.exception("the top bar's messages failed; trying again")
            await asyncio.sleep(self.poll_every)
