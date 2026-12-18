"""Where `WS /ws/flow` reads Deribit (#102): every trade and book change as it happens (the raw
channels), or the public 100 ms channels.

Deribit sends `trades.{instrument}.raw` and `book.{instrument}.raw` only to an authorized
connection (error 13778 otherwise). The data must be **mainnet**'s: the bot trades on the real
market's walls and prices, and testnet is for orders only. A Deribit key exists in one
environment only (testnet and mainnet are separate exchanges with separate accounts), so the
monitor's testnet key (`DERIBIT_READ_CLIENT_ID`, #30) cannot authorize a mainnet connection:
Deribit would answer "invalid_credentials". The raw feed therefore takes its own mainnet
read-only key, `DERIBIT_MAINNET_READ_CLIENT_ID` / `DERIBIT_MAINNET_READ_CLIENT_SECRET`, and
`ADL_FLOW_RAW=true`.

- Without them, or when the key is the testnet key, the flow reads the public 100 ms channels and
  the data-age card says "flow: 100 ms". Testnet market data is never used for the page.
- A key Deribit refuses, or one with a `read_write` scope (it could trade real money), is
  dropped for the rest of the run, logged with Deribit's reason only, and the flow goes on at
  100 ms.
- The key is sent only inside `public/auth` on the WebSocket, never in a URL. The access token in
  Deribit's answer is not kept: the connection itself is authorized. Nothing here logs a message
  body, so neither the secret nor the token can reach a log or the browser.
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any

import websockets
from pydantic import SecretStr

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.deribit import (
    MAINNET_WS,
    SubscriptionRefused,
    book_channel,
    live_messages,
    trades_channel,
)
from agentic_daytrade_lab.monitor.schema import FlowFeed

log = logging.getLogger(__name__)

RAW_OFF = "ADL_FLOW_RAW is off"
NO_MAINNET_KEY = (
    "no mainnet read-only key "
    "(DERIBIT_MAINNET_READ_CLIENT_ID and DERIBIT_MAINNET_READ_CLIENT_SECRET)"
)
TESTNET_KEY = (
    "DERIBIT_MAINNET_READ_CLIENT_ID is the testnet key (DERIBIT_READ_CLIENT_ID): a Deribit key "
    "works only in its own environment, so it is never sent to mainnet"
)
CAN_TRADE = "the mainnet key has a read_write scope: the flow takes a read-only key only"

AUTH_ID = 1
SUBSCRIBE_ID = 2
REAUTH_BEFORE = 60.0
"""Authorize again on the same connection this many seconds before the session expires."""
MIN_REAUTH = 5.0

Connect = Callable[[str], AbstractAsyncContextManager[Any]]
"""Opens a WebSocket: an object with `send(str)` and `recv()` (websockets' client)."""
PublicFeed = Callable[[Sequence[str], str], AsyncGenerator[tuple[str, Any], None]]


def _connect(url: str) -> AbstractAsyncContextManager[Any]:
    return websockets.connect(url, ping_interval=20)


def _public(channels: Sequence[str], url: str) -> AsyncGenerator[tuple[str, Any], None]:
    return live_messages(channels, url)


@dataclass(frozen=True)
class MainnetKey:
    """The monitor's mainnet read-only key. Its repr shows nothing of it."""

    client_id: SecretStr
    client_secret: SecretStr

    def __repr__(self) -> str:
        return "MainnetKey(**********)"


class AuthRefused(Exception):
    """Deribit refused the key, or it can trade. The text never holds a credential."""


def mainnet_key(settings: Settings) -> MainnetKey | str:
    """The key the raw feed may use, or why there is none (logged; the page says 100 ms)."""
    if not settings.flow_raw:
        return RAW_OFF
    client_id = settings.deribit_mainnet_read_client_id
    secret = settings.deribit_mainnet_read_client_secret
    if client_id is None or secret is None:
        return NO_MAINNET_KEY
    if not client_id.get_secret_value() or not secret.get_secret_value():
        return NO_MAINNET_KEY
    testnet = settings.deribit_read_client_id
    if testnet is not None and testnet.get_secret_value() == client_id.get_secret_value():
        return TESTNET_KEY
    return MainnetKey(client_id, secret)


def raw_channels(instrument: str) -> list[str]:
    """Every trade and every book change, as Deribit has them (authorized connections only)."""
    return [f"trades.{instrument}.raw", f"book.{instrument}.raw"]


def public_channels(instrument: str) -> list[str]:
    """The same trades and book, grouped every 100 ms: open to anyone (`data/deribit.py`)."""
    return [trades_channel(instrument), book_channel(instrument)]


def _auth_request(key: MainnetKey) -> str:
    return json.dumps(
        {
            "jsonrpc": "2.0",
            "id": AUTH_ID,
            "method": "public/auth",
            "params": {
                "grant_type": "client_credentials",
                "client_id": key.client_id.get_secret_value(),
                "client_secret": key.client_secret.get_secret_value(),
            },
        }
    )


def _subscribe_request(channels: Sequence[str]) -> str:
    return json.dumps(
        {
            "jsonrpc": "2.0",
            "id": SUBSCRIBE_ID,
            "method": "public/subscribe",
            "params": {"channels": list(channels)},
        }
    )


def _auth_answer(body: dict[str, Any]) -> float:
    """Seconds until the session expires; AuthRefused on an error or a key that can trade.
    Only Deribit's error message and code are kept: never the token in the result."""
    error = body.get("error")
    if error is not None:
        message = error.get("message", "error") if isinstance(error, dict) else "error"
        code = error.get("code") if isinstance(error, dict) else None
        raise AuthRefused(f"Deribit refused the mainnet key: {message} (code {code})")
    result = body.get("result") or {}
    scopes = str(result.get("scope", "")).split()
    if any(scope.endswith(":read_write") for scope in scopes):
        raise AuthRefused(CAN_TRADE)
    return float(result.get("expires_in", 0) or 0)


def _reauth_in(expires_in: float) -> float:
    return max(MIN_REAUTH, expires_in - REAUTH_BEFORE)


async def raw_messages(
    channels: Sequence[str],
    key: MainnetKey,
    url: str = MAINNET_WS,
    connect: Connect = _connect,
) -> AsyncGenerator[tuple[str, Any], None]:
    """(channel, data) for each message on `channels` over one authorized connection.

    Authorizes, subscribes, and authorizes again on the same connection before the session
    expires. Reconnects with backoff when the connection is lost (each reconnect subscribes
    again, so the book starts with a new snapshot). AuthRefused when Deribit refuses the key.
    """
    wanted = set(channels)
    wait = 1.0
    loop = asyncio.get_running_loop()
    while True:
        try:
            async with connect(url) as ws:
                await ws.send(_auth_request(key))
                while True:  # the auth answer, skipping anything before it
                    body = json.loads(await ws.recv())
                    if body.get("id") == AUTH_ID:
                        break
                reauth_at = loop.time() + _reauth_in(_auth_answer(body))
                await ws.send(_subscribe_request(channels))
                wait = 1.0
                while True:
                    try:
                        message = await asyncio.wait_for(
                            ws.recv(), timeout=max(0.0, reauth_at - loop.time())
                        )
                    except TimeoutError:
                        await ws.send(_auth_request(key))
                        reauth_at = loop.time() + MIN_REAUTH  # until the answer comes
                        continue
                    body = json.loads(message)
                    if body.get("id") == AUTH_ID:
                        reauth_at = loop.time() + _reauth_in(_auth_answer(body))
                        continue
                    if "error" in body:
                        raise SubscriptionRefused(f"{list(channels)}: {body['error']}")
                    params = body.get("params") or {}
                    if body.get("method") == "subscription" and params.get("channel") in wanted:
                        yield params["channel"], params["data"]
        except (OSError, websockets.WebSocketException) as error:
            log.warning("raw flow stream lost (%s); reconnecting in %.0f s", error, wait)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60.0)


class FlowSource:
    """The channels `/ws/flow` reads, and which kind they are (`kind`, shown on the page).

    Raw with a mainnet key; else, or once Deribit refuses the key, the public 100 ms channels
    for the rest of the run. `messages` is the flow's feed: called again after a book sequence
    gap, it subscribes again.
    """

    def __init__(
        self,
        instrument: str,
        key: MainnetKey | str,
        url: str = MAINNET_WS,
        connect: Connect = _connect,
        public: PublicFeed = _public,
    ) -> None:
        self.instrument = instrument
        self._key = key
        self._url = url
        self._connect = connect
        self._public = public
        self.kind: FlowFeed = "raw" if isinstance(key, MainnetKey) else "100ms"
        self.reason: str | None = key if isinstance(key, str) else None

    def __repr__(self) -> str:
        return f"FlowSource({self.instrument!r}, kind={self.kind!r})"

    async def messages(self) -> AsyncGenerator[tuple[str, Any], None]:
        if isinstance(self._key, MainnetKey):
            try:
                async for item in raw_messages(
                    raw_channels(self.instrument), self._key, self._url, self._connect
                ):
                    yield item
                return
            except AuthRefused as refused:
                log.warning("flow: %s; reading the public 100 ms channels instead", refused)
                self._key = str(refused)
                self.kind, self.reason = "100ms", str(refused)
        async for item in self._public(public_channels(self.instrument), self._url):
            yield item
