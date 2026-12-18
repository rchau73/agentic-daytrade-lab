"""Every aggression live (#102): `/ws/flow` on Deribit's raw channels with a mainnet read-only key,
else the public 100 ms channels. `monitor/flow_feed.py` and the server.

No network: Deribit mainnet is a fake WebSocket that knows only its own keys, as the real one
does (a Deribit key exists in one environment only: a testnet key gets "invalid_credentials"
there). The public 100 ms feed is a fake too.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.deribit import MAINNET_WS
from agentic_daytrade_lab.monitor import flow_feed
from agentic_daytrade_lab.monitor.app import FlowService, MarketService, create_app
from agentic_daytrade_lab.monitor.flow import Flow
from agentic_daytrade_lab.monitor.flow_feed import (
    CAN_TRADE,
    NO_MAINNET_KEY,
    RAW_OFF,
    TESTNET_KEY,
    FlowSource,
    MainnetKey,
    mainnet_key,
    raw_messages,
)
from agentic_daytrade_lab.monitor.market import Market
from tests.test_monitor_flow import PRICE, T0, quiet_market, raw_book, raw_trade, receive_until

INSTRUMENT = "BTC-PERPETUAL"
MAINNET_ID = "fake-mainnet-id-41c2"
MAINNET_SECRET = "fake-mainnet-secret-8d0e"
TESTNET_ID = "fake-testnet-id-77aa"
TESTNET_SECRET = "fake-testnet-secret-03bf"
TOKEN = "fake-access-token-e91f"
REFRESH = "fake-refresh-token-1c4d"
KEY_NAMES = (
    "ADL_FLOW_RAW",
    "DERIBIT_MAINNET_READ_CLIENT_ID",
    "DERIBIT_MAINNET_READ_CLIENT_SECRET",
    "DERIBIT_READ_CLIENT_ID",
    "DERIBIT_READ_CLIENT_SECRET",
    "DERIBIT_ENV",
)

Push = Callable[[str, Any], Awaitable[None]]
Script = Callable[[Push], Awaitable[None]]


def settings(**env: str) -> Settings:
    """Settings from these variables only: never the developer's `.env`."""
    if "ADL_FLOW_RAW" in env:  # an ADL_ setting is passed by its field name
        env["flow_raw"] = env.pop("ADL_FLOW_RAW")
    return Settings(_env_file=None, **env)  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def no_deribit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in KEY_NAMES:
        monkeypatch.delenv(name, raising=False)


def key() -> MainnetKey:
    from pydantic import SecretStr

    return MainnetKey(SecretStr(MAINNET_ID), SecretStr(MAINNET_SECRET))


async def no_trades(push: Push) -> None:
    await asyncio.sleep(3600)


class FakeMainnet:
    """Deribit mainnet's WebSocket JSON-RPC: `public/auth` knows only `keys`; raw channels are
    refused to a connection that is not authorized (error 13778, as Deribit does)."""

    def __init__(
        self,
        script: Script = no_trades,
        keys: dict[str, str] | None = None,
        scope: str = "connection mainaccount trade:read wallet:read",
        expires_in: float = 900,
    ) -> None:
        self.script = script
        self.keys = {MAINNET_ID: MAINNET_SECRET} if keys is None else keys
        self.scope = scope
        self.expires_in = expires_in
        self.urls: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.answers: list[str] = []

    def connect(self, url: str) -> "FakeSocket":
        self.urls.append(url)
        return FakeSocket(self)

    def methods(self) -> list[str]:
        return [r["method"] for r in self.requests]

    def client_ids(self) -> list[str]:
        return [r["params"]["client_id"] for r in self.requests if r["method"] == "public/auth"]


class FakeSocket:
    def __init__(self, server: FakeMainnet) -> None:
        self.server = server
        self.inbox: asyncio.Queue[str] = asyncio.Queue()
        self.authorized = False
        self.task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> "FakeSocket":
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self.task is not None:
            self.task.cancel()

    async def _answer(self, body: dict[str, Any]) -> None:
        text = json.dumps({"jsonrpc": "2.0", **body})
        self.server.answers.append(text)
        await self.inbox.put(text)

    async def send(self, text: str) -> None:
        body = json.loads(text)
        self.server.requests.append(body)
        params = body.get("params", {})
        if body["method"] == "public/auth":
            if self.server.keys.get(params.get("client_id")) != params.get("client_secret"):
                error = {"code": 13004, "message": "invalid_credentials"}
                await self._answer({"id": body["id"], "error": error})
                return
            self.authorized = True
            result = {
                "access_token": TOKEN,
                "refresh_token": REFRESH,
                "expires_in": self.server.expires_in,
                "scope": self.server.scope,
                "token_type": "bearer",
            }
            await self._answer({"id": body["id"], "result": result})
        elif body["method"] == "public/subscribe":
            channels = params["channels"]
            if any(c.endswith(".raw") for c in channels) and not self.authorized:
                error = {
                    "code": 13778,
                    "message": "raw_subscriptions_not_available_for_unauthorized",
                }
                await self._answer({"id": body["id"], "error": error})
                return
            await self._answer({"id": body["id"], "result": channels})

            async def push(channel: str, data: Any) -> None:
                params = {"channel": channel, "data": data}
                await self.inbox.put(json.dumps({"method": "subscription", "params": params}))

            self.task = asyncio.create_task(self.server.script(push))

    async def recv(self) -> str:
        return await self.inbox.get()


class FakePublic:
    """The public 100 ms feed (`live_messages`), recording what it was asked for."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []

    def __call__(self, channels: Sequence[str], url: str) -> AsyncGenerator[tuple[str, Any], None]:
        self.calls.append((list(channels), url))

        async def messages() -> AsyncGenerator[tuple[str, Any], None]:
            now = datetime.now(UTC)
            yield f"book.{INSTRUMENT}.100ms", snapshot_now(now)
            yield f"trades.{INSTRUMENT}.100ms", [raw_trade(now, 3.0, seq=1)]
            await asyncio.sleep(3600)

        return messages()


def snapshot_now(at: datetime, change_id: int = 1) -> dict[str, Any]:
    return raw_book(at, change_id, [(PRICE - 0.5, 3.0)], [(PRICE + 0.5, 4.0)], snapshot=True)


def app_for(source: FlowSource) -> TestClient:
    market = MarketService(
        Market("BTC", [], started=T0), quiet_market, flow_feed=lambda: source.kind
    )
    flow = FlowService(Flow("BTC"), source.messages, kind=lambda: source.kind)
    return TestClient(create_app(market, None, flow))


def first_freshness(client: TestClient) -> dict[str, Any]:
    with client.websocket_connect("/ws/market") as ws:
        message = receive_until(ws, lambda m: m["type"] == "freshness")
        assert isinstance(message, dict)
        return message


# --- the scenarios -----------------------------------------------------------------------------


def test_every_aggression_live() -> None:
    """Scenario: every aggression, live. Given the read-only key (mainnet's), when a trade prints
    on Deribit, then it is on the tape within 250 ms, one row per trade."""
    sent: dict[str, float] = {}

    async def market(push: Push) -> None:
        await push(f"book.{INSTRUMENT}.raw", snapshot_now(datetime.now(UTC)))
        for seq in range(1, 400):
            await asyncio.sleep(0.03)
            sent[f"T{seq}"] = time.monotonic()
            await push(f"trades.{INSTRUMENT}.raw", [raw_trade(datetime.now(UTC), 0.2, seq=seq)])

    mainnet = FakeMainnet(market)
    source = FlowSource(INSTRUMENT, key(), connect=mainnet.connect, public=FakePublic())
    with app_for(source) as client, client.websocket_connect("/ws/flow") as ws:
        delays: list[float] = []
        ids: list[str] = []
        while len(ids) < 15:
            message = receive_until(ws, lambda m: m["type"] == "trade")
            for trade in message["data"]["trades"]:
                delays.append(time.monotonic() - sent[trade["id"]])
                ids.append(trade["id"])
        assert max(delays) < 0.25
        assert len(ids) == len(set(ids))  # one row per trade, none twice
        assert first_freshness(client)["data"]["flow_feed"] == "raw"
    assert mainnet.urls[0] == MAINNET_WS
    assert mainnet.methods()[:2] == ["public/auth", "public/subscribe"]
    subscribed = mainnet.requests[1]["params"]["channels"]
    assert subscribed == [f"trades.{INSTRUMENT}.raw", f"book.{INSTRUMENT}.raw"]


def test_no_key() -> None:
    """Scenario: no key. Given no read-only key, then the tapes use the 100 ms feed and the
    data-age card says "flow: 100 ms" (the server sends `flow_feed` "100ms")."""
    assert mainnet_key(settings()) == RAW_OFF
    assert mainnet_key(settings(ADL_FLOW_RAW="true")) == NO_MAINNET_KEY
    blank = settings(
        ADL_FLOW_RAW="true",
        DERIBIT_MAINNET_READ_CLIENT_ID="",
        DERIBIT_MAINNET_READ_CLIENT_SECRET="",
    )
    assert mainnet_key(blank) == NO_MAINNET_KEY

    mainnet, public = FakeMainnet(), FakePublic()
    source = FlowSource(INSTRUMENT, mainnet_key(settings()), connect=mainnet.connect, public=public)
    assert source.kind == "100ms"
    with app_for(source) as client:
        with client.websocket_connect("/ws/flow") as ws:
            trade = receive_until(ws, lambda m: m["type"] == "trade")
            assert trade["data"]["trades"][0]["amount_btc"] == 3.0
        assert first_freshness(client)["data"]["flow_feed"] == "100ms"
    assert public.calls == [
        ([f"trades.{INSTRUMENT}.100ms", f"book.{INSTRUMENT}.100ms"], MAINNET_WS)
    ]
    assert mainnet.urls == []  # no authorized connection was even opened


def test_a_testnet_key_is_never_used_for_mainnet() -> None:
    """The monitor's testnet key (#30) never authorizes the mainnet feed: alone it leaves the
    flow on 100 ms, and named as the mainnet key it is refused before any connection."""
    testnet = {
        "DERIBIT_READ_CLIENT_ID": TESTNET_ID,
        "DERIBIT_READ_CLIENT_SECRET": TESTNET_SECRET,
        "DERIBIT_ENV": "testnet",
    }
    assert mainnet_key(settings(ADL_FLOW_RAW="true", **testnet)) == NO_MAINNET_KEY
    copied = settings(
        ADL_FLOW_RAW="true",
        DERIBIT_MAINNET_READ_CLIENT_ID=TESTNET_ID,
        DERIBIT_MAINNET_READ_CLIENT_SECRET=TESTNET_SECRET,
        **testnet,
    )
    assert mainnet_key(copied) == TESTNET_KEY

    mainnet, public = FakeMainnet(), FakePublic()
    for found in (settings(ADL_FLOW_RAW="true", **testnet), copied):
        source = FlowSource(INSTRUMENT, mainnet_key(found), connect=mainnet.connect, public=public)
        with app_for(source) as client, client.websocket_connect("/ws/flow") as ws:
            receive_until(ws, lambda m: m["type"] == "trade")
        assert source.kind == "100ms"
    assert mainnet.urls == [] and TESTNET_ID not in mainnet.client_ids()

    # The mainnet key, set apart from the testnet one, is the only one sent to mainnet.
    both = settings(
        ADL_FLOW_RAW="true",
        DERIBIT_MAINNET_READ_CLIENT_ID=MAINNET_ID,
        DERIBIT_MAINNET_READ_CLIENT_SECRET=MAINNET_SECRET,
        **testnet,
    )
    found_key = mainnet_key(both)
    assert isinstance(found_key, MainnetKey)
    source = FlowSource(INSTRUMENT, found_key, connect=mainnet.connect, public=public)
    with app_for(source) as client, client.websocket_connect("/ws/flow"):
        deadline = time.monotonic() + 2
        while not mainnet.client_ids() and time.monotonic() < deadline:
            time.sleep(0.01)
    assert mainnet.client_ids() == [MAINNET_ID]


def test_a_key_mainnet_does_not_know_falls_back_to_100_ms(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The open question of #102: a testnet key on mainnet. Deribit keys are per environment, so
    mainnet answers "invalid_credentials" (the fake does as Deribit does). The flow then reads
    the 100 ms channels, says so, and logs Deribit's reason, never the key."""
    caplog.set_level(logging.DEBUG)
    mainnet, public = FakeMainnet(keys={MAINNET_ID: MAINNET_SECRET}), FakePublic()
    from pydantic import SecretStr

    stranger = MainnetKey(SecretStr(TESTNET_ID), SecretStr(TESTNET_SECRET))
    source = FlowSource(INSTRUMENT, stranger, connect=mainnet.connect, public=public)
    assert source.kind == "raw"
    with app_for(source) as client:
        with client.websocket_connect("/ws/flow") as ws:
            trade = receive_until(ws, lambda m: m["type"] == "trade")
            assert trade["data"]["trades"][0]["amount_btc"] == 3.0
        assert first_freshness(client)["data"]["flow_feed"] == "100ms"
    assert source.kind == "100ms" and source.reason is not None
    assert "invalid_credentials" in source.reason
    assert mainnet.methods() == ["public/auth"]  # nothing subscribed with a refused key
    assert len(public.calls) == 1 and public.calls[0][0][0].endswith(".100ms")
    assert "invalid_credentials" in caplog.text
    for secret in (TESTNET_ID, TESTNET_SECRET):
        assert secret not in caplog.text


def test_a_mainnet_key_that_can_trade_is_refused() -> None:
    mainnet = FakeMainnet(scope="connection mainaccount trade:read_write wallet:read")
    public = FakePublic()
    source = FlowSource(INSTRUMENT, key(), connect=mainnet.connect, public=public)
    with app_for(source) as client, client.websocket_connect("/ws/flow") as ws:
        receive_until(ws, lambda m: m["type"] == "trade")
    assert source.kind == "100ms" and source.reason == CAN_TRADE
    assert "public/subscribe" not in mainnet.methods()


def test_the_token_never_in_messages_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    async def market(push: Push) -> None:
        await push(f"book.{INSTRUMENT}.raw", snapshot_now(datetime.now(UTC)))
        for seq in range(1, 400):
            await asyncio.sleep(0.02)
            await push(f"trades.{INSTRUMENT}.raw", [raw_trade(datetime.now(UTC), 1.5, seq=seq)])

    mainnet = FakeMainnet(market)
    source = FlowSource(INSTRUMENT, key(), connect=mainnet.connect, public=FakePublic())
    texts: list[str] = []
    with app_for(source) as client:
        with client.websocket_connect("/ws/flow") as ws:
            for _ in range(20):
                texts.append(ws.receive_text())
        with client.websocket_connect("/ws/market") as ws:
            for _ in range(2):
                texts.append(ws.receive_text())
    assert any(TOKEN in answer for answer in mainnet.answers)  # Deribit did send one
    for secret in (TOKEN, REFRESH, MAINNET_ID, MAINNET_SECRET):
        assert secret not in caplog.text
        assert all(secret not in text for text in texts)
        assert secret not in repr(source) and secret not in repr(key())


def test_raw_book_changes_go_out_at_most_every_50_ms() -> None:
    """The raw book changes every few ms: the server forwards what changed at most every 50 ms
    (the page then draws at most one per animation frame)."""

    async def market(push: Push) -> None:
        await push(f"book.{INSTRUMENT}.raw", snapshot_now(datetime.now(UTC)))
        for change in range(2, 100_000):  # a change every 5 ms: 200 a second
            await asyncio.sleep(0.005)
            size = 1.0 + change % 7
            await push(
                f"book.{INSTRUMENT}.raw",
                raw_book(datetime.now(UTC), change, bids=[(PRICE - 1.0, size)]),
            )

    source = FlowSource(INSTRUMENT, key(), connect=FakeMainnet(market).connect)
    with app_for(source) as client, client.websocket_connect("/ws/flow") as ws:
        receive_until(ws, lambda m: m["type"] == "book")
        start = time.monotonic()
        count = 0
        while time.monotonic() - start < 1.0:
            receive_until(ws, lambda m: m["type"] == "book")
            count += 1
        assert 8 <= count <= 21


def test_the_connection_is_authorized_again_before_the_session_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(flow_feed, "REAUTH_BEFORE", 0.25)
    monkeypatch.setattr(flow_feed, "MIN_REAUTH", 0.05)

    async def market(push: Push) -> None:
        for seq in range(1, 1000):
            await asyncio.sleep(0.01)
            await push(f"trades.{INSTRUMENT}.raw", [raw_trade(datetime.now(UTC), 1, seq=seq)])

    mainnet = FakeMainnet(market, expires_in=0.35)  # authorize again every 0.1 s

    received: list[str] = []

    async def run() -> None:
        channels = flow_feed.raw_channels(INSTRUMENT)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.55):
                async for channel, _ in raw_messages(channels, key(), connect=mainnet.connect):
                    received.append(channel)

    asyncio.run(run())
    assert received  # trades kept coming between the authorizations
    assert len(mainnet.urls) == 1  # the same connection
    assert mainnet.methods().count("public/auth") >= 3
    assert mainnet.methods().count("public/subscribe") == 1


def test_settings_read_exactly_the_mainnet_key_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_FLOW_RAW", "true")
    monkeypatch.setenv("DERIBIT_MAINNET_READ_CLIENT_ID", MAINNET_ID)
    monkeypatch.setenv("DERIBIT_MAINNET_READ_CLIENT_SECRET", MAINNET_SECRET)
    found = Settings(_env_file=None)  # type: ignore[call-arg]
    assert found.flow_raw is True
    assert MAINNET_SECRET not in repr(found) and MAINNET_SECRET not in str(found.model_dump())
    found_key = mainnet_key(found)
    assert isinstance(found_key, MainnetKey)
    assert found_key.client_secret.get_secret_value() == MAINNET_SECRET
    assert found.deribit_read_client_id is None  # the testnet names stay unset
