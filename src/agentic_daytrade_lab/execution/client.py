"""The bot's Deribit order client (#100): JSON-RPC over one WebSocket, testnet only.

It replaces NautilusTrader's Deribit execution adapter (#12, option a). The orders, fills and
stops live in the pure `ExecutionState`; this module only talks to Deribit:

- **Testnet only.** `DERIBIT_ENV` must be `testnet` and the URL must be test.deribit.com, or the
  constructor refuses: no connection is opened and no order endpoint can be called.
- **The key** (`DERIBIT_CLIENT_ID`, `DERIBIT_CLIENT_SECRET`: the bot's own sub-account) goes out
  once per connection inside the `public/auth` message. It is never in a URL, never logged; the
  log names methods only, never their parameters, and Deribit's errors are logged as their
  message and code only.
- **Fills** arrive on `user.orders.{instrument}.raw` and `user.trades.{instrument}.raw`; the state
  machine links them to the bot's entries and answers with the protective stop, which this
  client sends at once (a reduce-only `stop_market`).
- **Exits on touch** (#130) rest as reduce-only limits (`post_only` false), one per exit step,
  labelled `adl-<run>-<trade>-x<step>`: `rest_exit` places one or moves it (`private/edit`),
  `cancel_exit` cancels it. No new method: the same allow-list.
- **A stop entry the price has already passed** (#216). Before a stop-limit entry is sent or
  moved, its trigger is checked against Deribit's last price (`public/ticker`, the trigger's
  own price): Deribit refuses a sell stop at or above it (`trigger_price_too_high`, code 10034)
  and a buy stop at or below it (`trigger_price_too_low`). A passed trigger with the last price
  still within the slice's allowed slip (not past its limit, the trigger plus or minus
  `limit_offset_ticks`) goes out as a plain limit at that limit: what the stop-limit would have
  become had it triggered. Past the limit, the slice is skipped (`TriggerPassed`, journaled by
  the caller as refused), never retried unchanged. A move to a passed trigger is skipped: the
  working stop stays where it is. A refusal for a passed trigger leads to the same rule, once.
- **Reconciliation.** At startup: `private/get_position` and
  `private/get_open_orders_by_instrument`; anything there was not opened by this run, so the
  client refuses to trade and says why. A restart with an open trade (#109) starts with `resume`
  instead: the journal's entries and exits are adopted, the account's trades since the trade
  began are replayed, the resting orders are linked, and anything the journal does not name, or
  a position its fills do not explain, is refused the same way. Before
  each entry: the exchange position must equal the bot's own fills. After a reconnect: subscribe
  again, replay the account's trades since the connection was lost, re-read the open orders and
  the position, and halt on anything that does not match.
- **One reconnect, never given up** (#242). A loss while a reconnect runs starts no second one
  and keeps the earliest loss time, so the replay reaches back to the first gap; any error of a
  reconnect attempt (an HTTP 502 at the handshake included) is retried with the backoff until
  the client is closed.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from itertools import count
from typing import Any, Protocol, cast
from urllib.parse import urlsplit

import websockets
from pydantic import SecretStr

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.deribit import TESTNET_WS, TLS
from agentic_daytrade_lab.execution.state import (
    EPSILON,
    Action,
    Adoption,
    CancelStop,
    EditExit,
    EditStop,
    Entry,
    EntryRequest,
    ExecutionState,
    Fill,
    Found,
    PlaceExit,
    PlaceStop,
    Reconciliation,
    action_names,
    found_at_start,
    order_names,
    position_size,
)

log = logging.getLogger(__name__)

TESTNET_ENV = "testnet"
TESTNET_HOST = "test.deribit.com"
DEFAULT_INSTRUMENT = "BTC-PERPETUAL"
TRIGGER = "last_price"  # the spike strategy's trigger (Nautilus TriggerType.LAST_PRICE)

ORDER_METHODS = frozenset(
    {
        "private/buy",
        "private/sell",
        "private/edit",
        "private/cancel",
        "private/cancel_all_by_instrument",
    }
)
"""The methods that place, change or cancel an order."""

ALLOWED_METHODS = ORDER_METHODS | frozenset(
    {
        "public/auth",
        "public/set_heartbeat",
        "public/test",
        "private/subscribe",
        "private/get_position",
        "private/get_open_orders_by_instrument",
        "private/get_user_trades_by_instrument",
        "private/get_account_summary",  # the bot's balance for the day's P&L (#109), read only
        "public/get_index_price",  # to value a coin balance in USD
        "public/ticker",  # the last price, before a stop entry is sent or moved (#216)
    }
)
"""Every Deribit method this client may call. No withdrawal, no transfer, nothing else."""

NO_KEY = "no trading key: set DERIBIT_CLIENT_ID and DERIBIT_CLIENT_SECRET (the bot's sub-account)"
NOT_TESTNET = "DERIBIT_ENV is not testnet: the order client trades on Deribit testnet only"

TRIGGER_PASSED_CODE = 10034
"""Deribit's `trigger_price_too_high`: a sell stop at or above the last price (#216)."""
TRIGGER_PASSED_MESSAGES = ("trigger_price_too_high", "trigger_price_too_low")
"""Deribit's refusals of a trigger the price has already passed (a sell stop; a buy stop)."""

NOT_AT_RESTART = "not on the exchange at restart"
"""#398: why `resume` closes an adopted entry with no order and no fill."""
REAUTH_BEFORE = 60.0  # seconds before the token expires
REPLAY_MARGIN_MS = 10_000  # trades replayed from this long before a connection was lost


class NotTestnet(ValueError):
    """Asked for an environment or a host other than Deribit testnet."""


class MethodNotAllowed(Exception):
    """A method outside `ALLOWED_METHODS`: refused before anything is sent."""


class StartupRefused(RuntimeError):
    """The start cannot be made to agree with the exchange. Since #393 (decision 2026-12-28) a
    position or an order the journal does not name no longer refuses: the bot adopts it. What
    still refuses: an exchange position the journaled fills do not explain, a foreign fill in a
    journaled trade's replay window, a journal of another run, a found position with no
    average price from the exchange."""


class TradingHalted(RuntimeError):
    """The bot found something it cannot explain and sends no new entry."""


class ConnectionLost(ConnectionError):
    """The WebSocket closed before Deribit answered."""


class DeribitError(Exception):
    """Deribit answered with an error. The text is Deribit's message and code: never params."""

    def __init__(self, method: str, message: str, code: int | None = None) -> None:
        super().__init__(f"{method}: {message}" + ("" if code is None else f" (code {code})"))
        self.method = method
        self.code = code


class TriggerPassed(DeribitError):
    """The price had already passed a stop entry's trigger (#216): the slice is skipped this
    time (or its move), not sent unchanged again. The text says why, for the journal."""

    def __init__(self, message: str) -> None:
        Exception.__init__(self, message)
        self.method = "entry"
        self.code = None


def trigger_refusal(error: DeribitError) -> bool:
    """Deribit refused an order because the price had passed its trigger."""
    text = str(error)
    return error.code == TRIGGER_PASSED_CODE or any(m in text for m in TRIGGER_PASSED_MESSAGES)


def trigger_passed(request: EntryRequest, last: float | None) -> bool:
    """A stop entry whose trigger the last price has reached or passed: Deribit refuses it."""
    trigger = request.trigger_price
    if trigger is None or last is None:
        return False
    return trigger <= last if request.direction == "buy" else trigger >= last


def late_entry(request: EntryRequest, last: float) -> EntryRequest:
    """The rule for a stop entry whose trigger the price has passed (#216): within the slice's
    allowed slip (the last price not past its limit) a plain limit at that limit, what the
    stop-limit would have become on its trigger; past it, `TriggerPassed` (skip the slice)."""
    trigger, limit = request.trigger_price, request.price
    within = last <= limit if request.direction == "buy" else last >= limit
    if not within:
        raise TriggerPassed(
            f"slice skipped: price passed the trigger {trigger:g} (last {last:g}), beyond the "
            f"allowed slip to {limit:g}"
        )
    return replace(request, trigger_price=None)


class Connection(Protocol):
    """The part of a WebSocket the client uses; tests pass a fake."""

    async def send(self, message: str) -> None: ...

    async def recv(self) -> str | bytes: ...

    async def close(self) -> None: ...


Connect = Callable[[str], Awaitable[Connection]]
OnFill = Callable[[Fill], None]


async def websocket_connect(url: str) -> Connection:
    return cast(Connection, await websockets.connect(url, ping_interval=20, ssl=TLS))


def default_run() -> str:
    """A run id for the labels: the start time, so two runs never share a label."""
    return datetime.now(UTC).strftime("%m%d%H%M%S")


def label_prefixes(labels: Iterable[str]) -> tuple[str, ...]:
    """The trades' label prefixes, `adl-<run>-<trade>-`, of these labels."""
    prefixes: set[str] = set()
    for label in labels:
        parts = label.split("-")
        if len(parts) >= 3:
            prefixes.add("-".join(parts[:3]) + "-")
    return tuple(sorted(prefixes))


def adopted_prefixes(adoption: Adoption) -> tuple[str, ...]:
    """The label prefixes of the adopted trade, `adl-<run>-<trade>-`, from its entries and exits.

    A restart replays the account's trades from a minute before the trade was decided; an exit
    of the run's previous trade can fall in that minute. Its label is the bot's (`is_ours`) but
    not the adopted trade's, and it must not refuse the start."""
    return label_prefixes(
        [label for label, _ in adoption.entries] + [label for label, _ in adoption.exits]
    )


class DeribitOrderClient:
    """Orders, fills and protective stops on one instrument of the bot's testnet sub-account."""

    def __init__(
        self,
        client_id: SecretStr,
        client_secret: SecretStr,
        environment: str | None,
        instrument: str = DEFAULT_INSTRUMENT,
        *,
        connect: Connect = websocket_connect,
        url: str = TESTNET_WS,
        run: str | None = None,
        request_timeout: float = 10.0,
        heartbeat: int = 15,
        max_backoff: float = 30.0,
        now_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        on_fill: OnFill | None = None,
    ) -> None:
        if environment != TESTNET_ENV:
            raise NotTestnet(NOT_TESTNET)
        if urlsplit(url).hostname != TESTNET_HOST:
            raise NotTestnet(f"{url} is not Deribit testnet ({TESTNET_HOST})")
        self.environment = environment
        self.instrument = instrument
        self.state = ExecutionState(instrument, run or default_run())
        self._id = client_id
        self._secret = client_secret
        self._connect = connect
        self._url = url
        self._timeout = request_timeout
        self._heartbeat = heartbeat
        self._max_backoff = max_backoff
        self._now_ms = now_ms
        self._on_fill = on_fill
        self._ids = count(1)
        self._pending: dict[int, tuple[str, asyncio.Future[Any]]] = {}
        self.orders_in_flight: dict[int, str] = {}
        """#393: the order requests sent and not yet answered (request id -> method): what a
        deploy waits for (`guard.py`, through the bot's `health/<ASSET>-orders.json`)."""
        self.on_in_flight: Callable[[int, int], None] | None = None
        """#393: told (count, now in ms) each time an order request goes out or is answered."""
        self._events: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self._conn: Connection | None = None
        self._reader: asyncio.Task[None] | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self._closing = False
        self._lost_at_ms: int | None = None
        """When the connection was first lost since the last reconcile (#242): replayed from."""
        self._reconnecting: asyncio.Task[None] | None = None
        self.ready = asyncio.Event()
        """Set while connected, authenticated, subscribed and reconciled."""
        self.reconnects = 0
        self.gap: tuple[int, int] | None = None
        """#393: the last outage, (lost, reconciled) in ms, set by the reconnect's reconcile."""
        self.unseen: tuple[str, ...] = ()
        """#398: the adopted entries `resume` closed: not on the exchange, never filled."""
        self.reconciliation: Reconciliation | None = None
        """What the last start or resume read on the exchange and did (#393): the journal's."""
        self.found: Found | None = None
        """#393: what `start` found on an account that was not flat; None once adopted."""

    def __repr__(self) -> str:
        return (
            f"DeribitOrderClient(environment={self.environment!r}, "
            f"instrument={self.instrument!r}, run={self.state.run!r})"
        )

    @property
    def orders_channel(self) -> str:
        return f"user.orders.{self.instrument}.raw"

    @property
    def trades_channel(self) -> str:
        return f"user.trades.{self.instrument}.raw"

    @property
    def halted(self) -> str | None:
        return self.state.halted

    # --- life cycle ---------------------------------------------------------------------------

    async def start(self) -> None:
        """Connect, authenticate, subscribe and read the account. Flat with no order: ready.

        Anything else (#393: the account is the bot's alone, decision 2026-12-28) is `found`
        and the client stays not ready, reading no event yet, until the bot adopts it or
        cancels it (`adopt_found`): nothing is sent before."""
        await self._open()
        size, average = await self.position_details()
        orders = await self.open_orders()
        self.reconciliation = Reconciliation(size, order_names(orders))
        what = found_at_start(self.instrument, size, orders)
        if what is not None:
            self.found = Found(size, average, tuple(orders))
            log.warning("found on the exchange: %s", what)
            return
        self._spawn(self._process())
        self.ready.set()
        log.info(
            "order client ready on Deribit testnet: %s flat, no open orders; labels adl-%s-*",
            self.instrument,
            self.state.run,
        )

    async def adopt_found(
        self, adoption: Adoption | None, cancel: Sequence[Mapping[str, Any]]
    ) -> None:
        """#393: take what `start` found. `adoption`: the position as a trade of the bot's (its
        found slice, the stop and exits adopted under its labels, `Adoption.aliases`), its
        missing stop placed and an adopted stop resized to it; then `cancel`, the orders that do
        not fit, each cancelled. Refuses (`StartupRefused`) when the exchange position is not
        then the bot's."""
        found = self.found
        orders = [] if found is None else list(found.orders)
        gone = {str(o["order_id"]) for o in cancel}
        actions: list[Action] = []
        refusal = None
        try:
            if adoption is not None:
                self.state.adopt(adoption)
                kept = [o for o in orders if str(o["order_id"]) not in gone]
                actions = self.state.adopt_orders(kept)
            refusal = self.state.halted
        except (KeyError, ValueError) as error:
            refusal = str(error)
        if refusal is None:
            await self._run(actions)  # the stop first: protected before anything is cancelled
            for order in cancel:
                await self._cancel_unknown(order)
            refusal = self.state.halted or self.state.check_position(await self.exchange_position())
        self.reconciliation = replace(
            self.reconciliation or Reconciliation(self.state.position),
            sent=action_names(actions) + tuple(f"cancel {n}" for n in order_names(cancel)),
        )
        if refusal is not None:
            reason = f"refusing to trade: {refusal}; what the exchange holds could not be adopted"
            self.state.halted, self.state.halt_cause = reason, "other"
            log.error("%s", reason)
            await self.close()
            raise StartupRefused(reason)
        self.found = None
        self._spawn(self._process())
        self.ready.set()
        log.info(
            "order client ready on Deribit testnet: adopted %g USD found on the exchange",
            self.state.position,
        )

    async def _cancel_unknown(self, order: Mapping[str, Any]) -> None:
        """Cancel an order found on the exchange that does not fit (#393). Already gone (filled
        or cancelled meanwhile): logged; a fill of it shows in the position check."""
        order_id = str(order["order_id"])
        self.state.cancelled(order_id)
        try:
            await self._call("private/cancel", {"order_id": order_id})
        except DeribitError as error:
            log.warning("found order %s not cancelled: %s", order_id, error)
            return
        log.info("found order %s (label %s) cancelled", order_id, order.get("label") or "none")

    async def resume(self, adoption: Adoption) -> None:
        """Connect and take over the open trade the journal names (#109), or refuse.

        Subscribed first, so nothing is missed: the journal's entries and exits are registered,
        the account's trades since the trade began are replayed (fills, stops that fired, exits
        made while the bot was down), and the resting orders are linked. An order the journal
        does not name (#393) is adopted when it is a resting exit of the trade under its own
        label (its line lost), and cancelled otherwise. A trade the journal does not name, or an
        exchange position its fills do not explain, refuses the start. The stops still needed
        are placed; nothing else is sent.
        """
        await self._open()
        size: float | None = None
        orders: list[dict[str, Any]] = []
        unknown: list[dict[str, Any]] = []
        replayed: list[str] = []
        actions: list[Action] = []
        try:
            self.state.adopt(adoption)
            adopted = adopted_prefixes(adoption)
            for trade in await self.trades_since(adoption.since_ms):
                if self.state.is_ours(trade.get("label")) and not str(trade["label"]).startswith(
                    adopted
                ):
                    # The bot's own fill of an earlier trade of this run, closed in the journal
                    # (its exit filled just before the adopted trade was decided): not this
                    # trade's, and not foreign either. The position check still sees the account.
                    log.info("resume: trade %s belongs to an earlier trade", trade["trade_id"])
                    continue
                replayed.append(str(trade["trade_id"]))
                self.state.on_trade(trade)  # replayed: the stops are decided with the orders
            orders = await self.open_orders()
            unknown = self._unknown(orders, adopted, "resume")
            gone = {str(o["order_id"]) for o in unknown}
            actions = self.state.adopt_orders([o for o in orders if str(o["order_id"]) not in gone])
            # #398: an entry neither resting nor filled is closed, not "sending" forever
            self.unseen = tuple(self.state.close_unseen(NOT_AT_RESTART))
            refusal = self.state.halted
            if refusal is None:
                size = await self.exchange_position()
                refusal = self.state.check_position(size)
        except ValueError as error:
            refusal = str(error)
        self.reconciliation = Reconciliation(
            self.state.position if size is None else size,
            order_names(orders),
            tuple(replayed),
            action_names(actions) + tuple(f"cancel {n}" for n in order_names(unknown)),
        )
        if refusal is not None:
            reason = f"refusing to trade: {refusal}; it is not what the bot's journal holds"
            self.state.halted, self.state.halt_cause = reason, "other"
            log.error("%s", reason)
            await self.close()
            raise StartupRefused(reason)
        await self._run(actions)  # the stops first: protected before anything is cancelled
        for order in unknown:
            await self._cancel_unknown(order)
        self._spawn(self._process())
        self.ready.set()
        log.info(
            "order client ready on Deribit testnet: took over %d entries of run %s, %g USD",
            len(self.state.entries),
            self.state.run,
            self.state.position,
        )

    async def close(self) -> None:
        """Stop reading and close the connection (orders on the exchange are left as they are)."""
        self._closing = True
        self.ready.clear()
        for task in [*self._tasks, *([self._reader] if self._reader else [])]:
            task.cancel()
        for task in [*self._tasks, *([self._reader] if self._reader else [])]:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if self._conn is not None:
            with contextlib.suppress(Exception):
                await self._conn.close()
        self._fail_pending(ConnectionLost("client closed"))

    async def _open(self) -> None:
        conn = await self._connect(self._url)
        self._conn = conn
        self._reader = asyncio.create_task(self._read(conn))
        await self._authenticate()
        await self._call("public/set_heartbeat", {"interval": self._heartbeat})
        await self._call(
            "private/subscribe", {"channels": [self.orders_channel, self.trades_channel]}
        )
        log.info("subscribed to %s and %s", self.orders_channel, self.trades_channel)

    async def _authenticate(self) -> None:
        result = await self._call(
            "public/auth",
            {
                "grant_type": "client_credentials",
                "client_id": self._id.get_secret_value(),
                "client_secret": self._secret.get_secret_value(),
            },
        )
        expires = float(result.get("expires_in") or 0)
        refresh = SecretStr(str(result.get("refresh_token", "")))
        if expires > REAUTH_BEFORE and refresh.get_secret_value():
            self._spawn(self._refresh(expires - REAUTH_BEFORE, refresh))
        log.info("authenticated on Deribit testnet")

    async def _refresh(self, wait: float, token: SecretStr) -> None:
        """Renew the session before its token expires (the refresh token, never logged)."""
        while True:
            await asyncio.sleep(wait)
            try:
                result = await self._call(
                    "public/auth",
                    {"grant_type": "refresh_token", "refresh_token": token.get_secret_value()},
                )
            except (DeribitError, ConnectionError, TimeoutError) as error:
                log.warning("token refresh failed (%s); the reconnect will authenticate", error)
                return
            token = SecretStr(str(result.get("refresh_token", "")))
            wait = max(REAUTH_BEFORE, float(result.get("expires_in") or 0) - REAUTH_BEFORE)

    def _spawn(self, coro: Awaitable[Any]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # --- JSON-RPC -----------------------------------------------------------------------------

    async def _call(self, method: str, params: Mapping[str, Any]) -> Any:
        """One request on the WebSocket; its answer's `result`. Only `ALLOWED_METHODS` pass."""
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowed(f"{method} is not a method the order client may call")
        if method in ORDER_METHODS and self.environment != TESTNET_ENV:  # belt and braces
            raise NotTestnet(NOT_TESTNET)
        conn = self._conn
        if conn is None:
            raise ConnectionLost(f"{method}: not connected")
        request_id = next(self._ids)
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = (method, future)
        log.debug("-> %s", method)  # the method only: params can hold the key or a token
        if method in ORDER_METHODS:
            self.orders_in_flight[request_id] = method
            self._tell_in_flight()
        try:
            await conn.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": request_id, "method": method, "params": dict(params)}
                )
            )
            return await asyncio.wait_for(future, self._timeout)
        except (OSError, websockets.WebSocketException) as error:
            raise ConnectionLost(f"{method}: {type(error).__name__}") from None
        finally:
            self._pending.pop(request_id, None)
            if self.orders_in_flight.pop(request_id, None) is not None:
                self._tell_in_flight()

    def _tell_in_flight(self) -> None:
        if self.on_in_flight is None:
            return
        try:
            self.on_in_flight(len(self.orders_in_flight), self._now_ms())
        except Exception:  # a status file must never stop an order
            log.exception("could not report the orders in flight")

    async def _read(self, conn: Connection) -> None:
        try:
            while True:
                self._handle(conn, await conn.recv())
        except asyncio.CancelledError:
            raise
        except (OSError, ConnectionError, websockets.WebSocketException) as error:
            if conn is self._conn and not self._closing:
                log.warning("Deribit connection lost (%s)", type(error).__name__)
                self._lost(conn)

    def _handle(self, conn: Connection, raw: str | bytes) -> None:
        body = json.loads(raw)
        request_id = body.get("id")
        if isinstance(request_id, int) and request_id in self._pending:
            method, future = self._pending.pop(request_id)
            if future.done():
                return
            error = body.get("error")
            if error is not None:
                message = error.get("message", "error") if isinstance(error, dict) else "error"
                code = error.get("code") if isinstance(error, dict) else None
                future.set_exception(
                    DeribitError(method, str(message), code if isinstance(code, int) else None)
                )
            else:
                future.set_result(body.get("result"))
            return
        params = body.get("params") or {}
        if body.get("method") == "subscription":
            self._events.put_nowait((str(params.get("channel")), params.get("data")))
        elif body.get("method") == "heartbeat" and params.get("type") == "test_request":
            self._spawn(self._answer_heartbeat())

    async def _answer_heartbeat(self) -> None:
        with contextlib.suppress(DeribitError, ConnectionError, TimeoutError):
            await self._call("public/test", {})

    def _fail_pending(self, error: Exception) -> None:
        for _, future in self._pending.values():
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    def _lost(self, conn: Connection) -> None:
        """The connection closed: one reconnect, from the earliest loss not yet reconciled (#242).

        A loss while a reconnect already runs (its new connection dropped) starts no second
        one, and the loss time stays the first one's: the replay must reach back to it."""
        self.ready.clear()
        self._conn = None
        if self._lost_at_ms is None:
            self._lost_at_ms = self._now_ms()
        self._fail_pending(ConnectionLost("the connection closed"))
        if self._reconnecting is None or self._reconnecting.done():
            task = asyncio.create_task(self._reconnect())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            self._reconnecting = task

    async def _reconnect(self) -> None:
        """Connect again with backoff, resubscribe, and reconcile what happened meanwhile.

        Any error of an attempt is retried (#242): an HTTP 502 at the handshake
        (`websockets.InvalidStatus`) once ended this task and left the bot offline for hours.
        Only the client's own `close` (or a cancel) ends it before it reconnects."""
        wait = 0.5
        while not self._closing:
            await asyncio.sleep(wait)
            try:
                await self._open()
                await self._reconcile_after_gap()
                if self._conn is None:  # lost again during the reconcile: not reconnected
                    raise ConnectionLost("the connection closed during the reconcile")
            except Exception as error:  # never give up (#242); a CancelledError still ends it
                wait = min(wait * 2, self._max_backoff)
                log.warning(
                    "reconnect failed (%s: %s); retrying in %.1f s",
                    type(error).__name__,
                    error,
                    wait,
                )
                if self._conn is not None:
                    with contextlib.suppress(Exception):
                        await self._conn.close()
                    self._conn = None
                continue
            self._lost_at_ms = None  # reconciled: the next loss starts a new gap
            self.reconnects += 1
            self.ready.set()
            log.info("reconnected (%d) and reconciled", self.reconnects)
            return

    def _unknown(
        self, orders: Iterable[Mapping[str, Any]], prefixes: tuple[str, ...], when: str
    ) -> list[dict[str, Any]]:
        """#393: the open orders the bot does not know. Its own trade's exit whose line was
        lost (its label, the trade's prefix) is adopted, not returned; the rest are, to cancel
        (decision 2026-12-28: adopted when they fit, cancelled otherwise)."""
        unknown: list[dict[str, Any]] = []
        for order in orders:
            label = str(order.get("label") or "")
            if self.state.knows(order):
                continue
            if self.state.is_exit_label(label) and label.startswith(prefixes):
                self.state.adopt_exit(label)
                log.warning("%s: exit %s rests, the journal never named it: kept", when, label)
            else:
                unknown.append(dict(order))
        return unknown

    async def _reconcile_after_gap(self) -> None:
        """#393: as a restart's `resume`, against what the bot holds: the account's trades
        since the loss replayed, the open orders linked (its own exit whose line was lost
        adopted, any other order it does not know cancelled after its stops are placed), the
        orders gone meanwhile marked gone, the position checked. `reconciliation` and `gap`
        say what was read and done, for the bot's `reconnected` line."""
        lost_ms = self._lost_at_ms or self._now_ms()
        since = lost_ms - REPLAY_MARGIN_MS
        result = await self._call(
            "private/get_user_trades_by_instrument",
            {
                "instrument_name": self.instrument,
                "start_timestamp": since,
                "count": 1000,
                "sorting": "asc",
            },
        )
        trades = result.get("trades", []) if isinstance(result, dict) else []
        seen = {f.trade_id for f in self.state.fills}
        actions = self._take_trades(trades)
        replayed = [f.trade_id for f in self.state.fills if f.trade_id not in seen]
        open_orders = await self.open_orders()
        mine = label_prefixes([*self.state.entries, *self.state.exit_orders])
        unknown = self._unknown(open_orders, mine, "reconnect")
        gone = {str(o["order_id"]) for o in unknown}
        actions += self.state.reconcile_orders(
            [o for o in open_orders if str(o["order_id"]) not in gone]
        )
        # An order cancelled or filled while the connection was down sent its update to no one:
        # what is no longer listed is gone (#175), or the bot waits on it forever.
        self.state.mark_gone({str(o["order_id"]) for o in open_orders} - gone)
        # a stop the replayed fill just asked for has no order yet: not asked again (#406: a
        # fill while disconnected got two protective stops)
        asked = {a.label for a in actions}
        actions += [a for a in self.state.retry_unplaced_stops() if a.label not in asked]
        await self._run(actions)  # the stops first: protected before anything is cancelled
        for order in unknown:
            await self._cancel_unknown(order)
        size = await self.exchange_position()
        self.reconciliation = Reconciliation(
            size,
            order_names(open_orders),
            tuple(replayed),
            action_names(actions) + tuple(f"cancel {n}" for n in order_names(unknown)),
        )
        self.gap = (lost_ms, self._now_ms())
        mismatch = self.state.check_position(size)
        if mismatch is not None:
            self.state.halt(f"after a reconnect, {mismatch}")
        if self.halted:
            log.error("trading halted: %s", self.halted)

    # --- the account's events -----------------------------------------------------------------

    async def _process(self) -> None:
        """One event at a time: update the state, then send what it asks for (the stops)."""
        while True:
            channel, data = await self._events.get()
            try:
                items = data if isinstance(data, list) else [data]
                if channel == self.orders_channel:
                    actions: list[Action] = []
                    for order in items:
                        actions += self.state.on_order(order)
                elif channel == self.trades_channel:
                    actions = self._take_trades(items)
                else:
                    continue
                await self._run(actions)
                if self.halted:
                    log.error("trading halted: %s", self.halted)
            except asyncio.CancelledError:
                raise
            except Exception:  # one bad message must not stop the protection of the next fill
                log.exception("could not process a %s message", channel)

    def _take_trades(self, trades: Iterable[Mapping[str, Any]]) -> list[Action]:
        actions: list[Action] = []
        for trade in trades:
            seen = len(self.state.fills)
            actions += self.state.on_trade(trade)
            for fill in self.state.fills[seen:]:
                self._report_fill(fill)
        return actions

    def _report_fill(self, fill: Fill) -> None:
        latency = self._now_ms() - fill.timestamp_ms if fill.timestamp_ms else None
        log.info(
            "fill %s %s: %s %g USD at %g (order %s, trade %s)%s",
            fill.kind,
            fill.label,
            fill.direction,
            fill.amount,
            fill.price,
            fill.order_id,
            fill.trade_id,
            "" if latency is None else f", seen {latency} ms after the trade",
        )
        if self._on_fill is not None:
            self._on_fill(fill)

    def _take_answer(self, result: Any) -> list[Action]:
        """buy/sell/edit answer `{order, trades}`; cancel answers the order alone."""
        if not isinstance(result, dict):
            return []
        actions: list[Action] = []
        order = result.get("order", result if "order_id" in result else None)
        if isinstance(order, dict):
            actions += self.state.on_order(order)
        actions += self._take_trades(result.get("trades") or [])
        return actions

    async def _run(self, actions: list[Action]) -> None:
        """Send the stops the state asked for; their answers may ask for more (a resize)."""
        while actions:
            action = actions.pop(0)
            try:
                if isinstance(action, PlaceStop):
                    result = await self._call(
                        f"private/{action.direction}",
                        {
                            "instrument_name": self.instrument,
                            "amount": action.amount,
                            "type": "stop_market",
                            "trigger_price": action.trigger_price,
                            "trigger": TRIGGER,
                            "reduce_only": True,
                            "label": action.label,
                        },
                    )
                    actions += self._take_answer(result)
                    log.info(
                        "protective stop %s resting: %s %g USD, stop-market at %g, reduce-only",
                        action.label,
                        action.direction,
                        action.amount,
                        action.trigger_price,
                    )
                elif isinstance(action, EditStop):
                    result = await self._call(
                        "private/edit",
                        {
                            "order_id": action.order_id,
                            "amount": action.amount,
                            "trigger_price": action.trigger_price,
                        },
                    )
                    actions += self._take_answer(result)
                    log.info(
                        "protective stop %s now %g USD at %g",
                        action.label,
                        action.amount,
                        action.trigger_price,
                    )
                elif isinstance(action, CancelStop):
                    try:
                        result = await self._call("private/cancel", {"order_id": action.order_id})
                    except DeribitError as error:  # already fired or gone: its fills will say
                        log.warning("cancel of stop %s: %s", action.label, error)
                        continue
                    actions += self._take_answer(result)
                    log.info("protective stop %s cancelled: its slice is closed", action.label)
            except DeribitError as error:
                log.error("protective stop %s refused: %s", action.label, error)
                self.state.stop_failed(action.label, str(error))
            except (ConnectionError, TimeoutError) as error:
                # Maybe placed, maybe not: the reconnect's reconciliation finds out and retries.
                log.error("protective stop %s unanswered: %s", action.label, type(error).__name__)
                if self._conn is not None:  # connected but no answer: stop entering
                    self.state.halt(f"protective stop {action.label} unanswered", stop=action.label)

    # --- what the bot asks for ----------------------------------------------------------------

    async def exchange_position(self) -> float:
        result = await self._call("private/get_position", {"instrument_name": self.instrument})
        return position_size(result if isinstance(result, dict) else {})

    async def position_details(self) -> tuple[float, float | None]:
        """The position's signed size and its average price on the exchange (None when Deribit
        does not say: never guessed, #393)."""
        result = await self._call("private/get_position", {"instrument_name": self.instrument})
        position = result if isinstance(result, dict) else {}
        average = position.get("average_price")
        size = position_size(position)
        if not isinstance(average, int | float) or average <= 0 or abs(size) <= EPSILON:
            return size, None
        return size, float(average)

    async def open_orders(self) -> list[dict[str, Any]]:
        """Every open order, plain and trigger ones, by order id."""
        found: dict[str, dict[str, Any]] = {}
        for kind in ("all", "trigger_all"):
            result = await self._call(
                "private/get_open_orders_by_instrument",
                {"instrument_name": self.instrument, "type": kind},
            )
            for order in result or []:
                found[str(order["order_id"])] = order
        return list(found.values())

    async def trades_since(self, since_ms: int) -> list[dict[str, Any]]:
        """The account's trades on the instrument from `since_ms`, oldest first (paged)."""
        out: list[dict[str, Any]] = []
        start = since_ms
        while True:
            result = await self._call(
                "private/get_user_trades_by_instrument",
                {
                    "instrument_name": self.instrument,
                    "start_timestamp": start,
                    "count": 1000,
                    "sorting": "asc",
                },
            )
            batch = result.get("trades", []) if isinstance(result, dict) else []
            out += batch
            if not batch or not result.get("has_more"):
                return out
            start = int(batch[-1]["timestamp"])

    async def account_summary(self, currency: str) -> dict[str, Any]:
        """`private/get_account_summary` of the bot's own sub-account (read only)."""
        result = await self._call(
            "private/get_account_summary", {"currency": currency, "extended": True}
        )
        return result if isinstance(result, dict) else {}

    async def index_price(self, currency: str) -> float:
        result = await self._call(
            "public/get_index_price", {"index_name": f"{currency.lower()}_usd"}
        )
        return float(result["index_price"])

    async def last_price(self) -> float | None:
        """Deribit's last trade price on the instrument, the stop entries' trigger (`TRIGGER`).
        None when it cannot be read: the exchange's own check then decides."""
        try:
            result = await self._call("public/ticker", {"instrument_name": self.instrument})
        except (DeribitError, TimeoutError) as error:
            log.warning("last price not read: %s", error)
            return None
        value = result.get("last_price") if isinstance(result, dict) else None
        return float(value) if isinstance(value, int | float) else None

    def _require_trading(self) -> None:
        if self.halted:
            raise TradingHalted(self.halted)
        if not self.ready.is_set():
            raise TradingHalted("not connected and reconciled")

    async def place_entry(self, request: EntryRequest) -> Entry:
        """A stop-limit or limit entry, after checking the position matches the bot's fills.

        A stop-limit whose trigger the price has already passed follows #216 (`late_entry`):
        a limit within the allowed slip, else `TriggerPassed`. Deribit refusing the trigger
        leads to the same rule, once: the refused order is never sent again unchanged."""
        self._require_trading()
        mismatch = self.state.check_position(await self.exchange_position())
        if mismatch is not None:
            self.state.halt(f"before an entry, {mismatch}")
            log.error("trading halted: %s", self.halted)
            raise TradingHalted(self.state.halted or mismatch)
        if request.trigger_price is None:
            return await self._send_entry(request, None)
        asked = request
        last = await self.last_price()
        if trigger_passed(asked, last):
            assert last is not None
            return await self._send_entry(late_entry(asked, last), self._late(asked, last))
        try:
            return await self._send_entry(asked, None)
        except DeribitError as error:
            if not trigger_refusal(error):
                raise
            refusal = error
        last = await self.last_price()
        if not trigger_passed(asked, last):
            seen = "unknown" if last is None else f"{last:g}"
            raise TriggerPassed(
                f"slice skipped: Deribit refused the trigger {asked.trigger_price:g} "
                f"({refusal}), and the last price ({seen}) does not say how far it passed"
            ) from refusal
        assert last is not None
        late = late_entry(asked, last)
        self.state.forget_refused(self.state.entry_label(asked))
        return await self._send_entry(late, self._late(asked, last))

    @staticmethod
    def _late(request: EntryRequest, last: float) -> str:
        return (
            f"price passed the trigger {request.trigger_price:g} (last {last:g}), within the "
            f"allowed slip: sent as a limit at {request.price:g}"
        )

    async def _send_entry(self, request: EntryRequest, late: str | None) -> Entry:
        entry = self.state.register_entry(request)
        entry.late = late
        if late is not None:
            log.warning("entry %s: %s", entry.label, late)
        params: dict[str, Any] = {
            "instrument_name": self.instrument,
            "amount": request.amount,
            "type": request.order_type,
            "label": entry.label,
        }
        if not request.market:  # a manual market entry (#269) takes the book's price
            params |= {"price": request.price, "time_in_force": "good_til_cancelled"}
        if request.trigger_price is not None:
            params |= {"trigger_price": request.trigger_price, "trigger": TRIGGER}
        try:
            result = await self._call(f"private/{request.direction}", params)
        except DeribitError as error:
            self.state.entry_failed(entry.label, str(error))
            log.error("entry %s refused: %s", entry.label, error)
            raise
        log.info(
            "entry %s sent: %s %s %g USD%s limit %g, stop %g",
            entry.label,
            request.direction,
            request.order_type,
            request.amount,
            "" if request.trigger_price is None else f" trigger {request.trigger_price:g}",
            request.price,
            request.stop_price,
        )
        await self._run(self._take_answer(result))
        return entry

    async def cancel_entry(self, label: str) -> None:
        """Cancel what is left of an entry. A fill that races the cancel is still protected."""
        order_id = self.state.request_cancel(label)
        if order_id is None:
            return
        try:
            result = await self._call("private/cancel", {"order_id": order_id})
        except DeribitError as error:  # already filled or gone: its fills come on the stream
            log.info("cancel %s: %s", label, error)
            return
        await self._run(self._take_answer(result))
        log.info("entry %s cancelled", label)

    async def move_entry(
        self, label: str, trigger_price: float, price: float, stop_price: float
    ) -> bool:
        """Move a resting, untriggered stop-limit entry (#129, `private/edit`): its trigger, its
        limit, and the stop it gets on a fill. False when it can no longer move (triggered,
        filled, cancelled): its fills come on the stream as usual."""
        self._require_trading()
        order_id = self.state.movable_entry(label, trigger_price, stop_price)
        if order_id is None:
            return False
        working = self.state.entries[label].request
        moved_to = replace(working, trigger_price=trigger_price, price=price)
        last = await self.last_price()
        if trigger_passed(moved_to, last):
            raise TriggerPassed(
                f"slice move skipped: price passed the trigger {trigger_price:g} (last {last:g}); "
                f"the working stop stays at {working.trigger_price:g}"
            )
        amount = working.amount
        try:
            result = await self._call(
                "private/edit",
                {
                    "order_id": order_id,
                    "amount": amount,
                    "price": price,
                    "trigger_price": trigger_price,
                },
            )
        except DeribitError as error:
            log.warning("entry %s not moved: %s", label, error)
            if trigger_refusal(error):
                raise TriggerPassed(
                    f"slice move skipped: Deribit refused the trigger {trigger_price:g} "
                    f"({error}); the working stop stays at {working.trigger_price:g}"
                ) from error
            raise
        self.state.entry_moved(label, trigger_price, price)
        await self._run(self.state.move_stop(label, stop_price) + self._take_answer(result))
        log.info(
            "entry %s moved: trigger %g, limit %g, stop %g", label, trigger_price, price, stop_price
        )
        return True

    async def move_limit_entry(self, label: str, price: float, stop_price: float) -> bool:
        """Move a resting plain limit entry (#269, a manual one, `private/edit`): its price and
        the stop it gets on a fill. False when it can no longer move (filled, cancelled)."""
        self._require_trading()
        order_id = self.state.movable_limit_entry(label)
        if order_id is None:
            return False
        working = self.state.entries[label].request
        result = await self._call(
            "private/edit", {"order_id": order_id, "amount": working.amount, "price": price}
        )
        self.state.entry_moved(label, None, price)
        await self._run(self.state.move_stop(label, stop_price) + self._take_answer(result))
        log.info("entry %s moved: limit %g, stop %g", label, price, stop_price)
        return True

    async def move_stop(self, label: str, trigger_price: float) -> None:
        await self._run(self.state.move_stop(label, trigger_price))

    async def replace_stop(self, label: str) -> bool:
        """Place again a slice's protective stop the exchange refused or dropped (C7, #269's
        desk); True when the slice is protected after it. A refusal is handled as every stop's
        (`stop_failed`: logged, trading halted), so the caller decides what comes next."""
        if self._conn is None:
            raise ConnectionLost("replace_stop: not connected")
        action = self.state.replace_stop(label)
        if action is not None:
            await self._run([action])
        return self.state.entries[label].protected

    async def lift_stop_halt(self) -> str | None:
        """C7 (PRD v3.33): a halt caused by a refused or dropped protective stop ends once the
        exchange, read back now, lists the stop resting and its position matches the bot's own
        fills; entries then resume without a restart. Returns the line to journal, or None (not
        a stop halt, not connected, the exchange not read, or not yet). Any other halt stays."""
        if self._conn is None or not self.state.halt_stops_resting():
            return None
        try:
            size = await self.exchange_position()
            orders = await self.open_orders()
        except (DeribitError, ConnectionError, TimeoutError) as error:
            log.warning("stop halt: the exchange not read: %s", error)
            return None
        lifted = self.state.lift_stop_halt(orders, size)
        if lifted is not None:
            log.warning("%s", lifted)
        elif self.halted:
            log.error("trading halted: %s", self.halted)
        return lifted

    async def reduce_position(self, allocations: Mapping[str, float]) -> str:
        """An exit step (#108): one reduce-only market order for part of the position.

        `allocations` names the slices (entry labels) the exit closes and how many USD of each;
        as it fills, their stops shrink to what stays open (cancelled at zero). Exits reduce risk,
        so a halt (which stops new entries) does not block them; a lost connection does.
        Returns the exit's label.
        """
        if self._conn is None:
            raise ConnectionLost("reduce_position: not connected")
        label, direction, amount = self.state.register_exit(allocations)
        result = await self._call(
            f"private/{direction}",
            {
                "instrument_name": self.instrument,
                "amount": amount,
                "type": "market",
                "reduce_only": True,
                "label": label,
            },
        )
        await self._run(self._take_answer(result))
        log.info("exit %s sent: %s %g USD, reduce-only market", label, direction, amount)
        return label

    async def rest_exit(self, label: str, allocations: Mapping[str, float], price: float) -> None:
        """A resting exit (#130): a reduce-only limit at `price` for the slices' amounts.

        Placed the first time, moved or resized with `private/edit` after (never placed twice
        under its label), nothing sent when it already rests as asked. A limit the price has
        already passed fills at once (`post_only` false): the level was touched. Exits reduce
        risk, so a halt does not block them; a lost connection does.
        """
        if self._conn is None:
            raise ConnectionLost("rest_exit: not connected")
        action = self.state.rest_exit(label, allocations, price)
        if action is None:
            return
        try:
            if isinstance(action, PlaceExit):
                result = await self._call(
                    f"private/{action.direction}",
                    {
                        "instrument_name": self.instrument,
                        "amount": action.amount,
                        "type": "limit",
                        "price": action.price,
                        "reduce_only": True,
                        "post_only": False,
                        "time_in_force": "good_til_cancelled",
                        "label": label,
                    },
                )
            else:
                assert isinstance(action, EditExit)
                result = await self._call(
                    "private/edit",
                    {"order_id": action.order_id, "amount": action.amount, "price": action.price},
                )
        except (DeribitError, ConnectionError, TimeoutError) as error:
            self.state.exit_failed(label)
            log.error("resting exit %s not sent: %s", label, error)
            raise
        await self._run(self._take_answer(result))
        verb = "resting" if isinstance(action, PlaceExit) else "moved"
        log.info("exit %s %s: %g USD, reduce-only limit at %g", label, verb, action.amount, price)

    async def cancel_exit(self, label: str) -> None:
        """Cancel a resting exit (its level is no longer a target). A fill racing it counts."""
        order_id = self.state.request_exit_cancel(label)
        if order_id is None:
            return
        try:
            result = await self._call("private/cancel", {"order_id": order_id})
        except DeribitError as error:  # already filled or gone: its fills come on the stream
            log.info("cancel of exit %s: %s", label, error)
            return
        await self._run(self._take_answer(result))
        log.info("exit %s cancelled", label)

    async def cancel_all(self) -> None:
        """Every order on the instrument, protective stops included: only before a close."""
        await self._call(
            "private/cancel_all_by_instrument", {"instrument_name": self.instrument, "type": "all"}
        )
        # The answer is a count: what is no longer open is cancelled (#109), so the state does
        # not wait for every order's own update to know nothing rests.
        self.state.mark_gone({str(o["order_id"]) for o in await self.open_orders()})
        log.info("all orders on %s cancelled", self.instrument)

    async def close_position(self) -> float:
        """Close the bot's own position with a reduce-only market order; the size closed.

        Refused when the exchange position differs from the bot's own fills: it closes only
        what it opened.
        """
        size = await self.exchange_position()
        mismatch = self.state.check_position(size)
        if mismatch is not None:
            self.state.halt(f"before closing, {mismatch}")
            raise TradingHalted(self.state.halted or mismatch)
        if size == 0:
            return 0.0
        label = self.state.register_close()
        result = await self._call(
            f"private/{'sell' if size > 0 else 'buy'}",
            {
                "instrument_name": self.instrument,
                "amount": abs(size),
                "type": "market",
                "reduce_only": True,
                "label": label,
            },
        )
        await self._run(self._take_answer(result))
        log.info("position of %g USD closed (%s)", size, label)
        return size


def order_client(
    settings: Settings, instrument: str = DEFAULT_INSTRUMENT, **options: Any
) -> DeribitOrderClient | str:
    """The order client the settings allow, or why there is none."""
    if settings.deribit_env != TESTNET_ENV:
        return NOT_TESTNET
    client_id, secret = settings.deribit_client_id, settings.deribit_client_secret
    if client_id is None or secret is None:
        return NO_KEY
    if not client_id.get_secret_value() or not secret.get_secret_value():
        return NO_KEY
    return DeribitOrderClient(client_id, secret, settings.deribit_env, instrument, **options)
