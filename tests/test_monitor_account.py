"""The top bar (#30): the Deribit account (read only, testnet only), B and the P&L by the
constitution, and the gamma regime, on `WS /ws/account`.

No network: Deribit is an `httpx.MockTransport` that records every request. The credentials
here are made up.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.deribit import StreamState
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.monitor.account import (
    ALLOWED_METHODS,
    CAN_TRADE,
    MISSING_OPEN_PNL,
    NO_KEY,
    NOT_TESTNET,
    AccountInputs,
    AccountReading,
    AccountService,
    DeribitAccount,
    MethodNotAllowed,
    NotTestnet,
    account_data,
    account_reader,
    regime_data,
    wall_source,
)
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, b_in_btc

T0 = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)
CFG = ConstitutionConfig()
CLIENT_ID = "fake-client-id-7f3a"
SECRET = "fake-client-secret-9c1e"
TOKEN = "fake-access-token-5b2d"
READ_KEY = ("DERIBIT_READ_CLIENT_ID", "DERIBIT_READ_CLIENT_SECRET")
TRADING_KEY = ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET")
ORDER_WORDS = ("buy", "sell", "edit", "cancel", "close_position", "withdraw", "transfer")


def settings(**env: str | None) -> Settings:
    """Settings from these variables only: never the developer's `.env`."""
    values = {k: v for k, v in env.items() if v is not None}
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def no_deribit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*READ_KEY, *TRADING_KEY, "DERIBIT_ENV"):
        monkeypatch.delenv(name, raising=False)


class FakeDeribit:
    """Deribit's JSON-RPC over HTTP, recording each request. `fail` errors that many reads."""

    def __init__(
        self,
        scope: str = "account:read trade:read wallet:read",
        fail: int = 0,
        usd: bool = True,
        size: float = 0.0,
        floating: float = 0.0,
        position_fails: bool = False,
    ) -> None:
        self.requests: list[httpx.Request] = []
        self.scope = scope
        self.fail = fail
        self.usd = usd
        self.size = size  # the perpetual's position in USD, negative short (#136)
        self.floating = floating  # its floating P&L in BTC
        self.position_fails = position_fails

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        method = request.url.path.removeprefix("/api/v2/")
        assert body["method"] == method
        if method == "public/auth":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "access_token": TOKEN,
                        "expires_in": 900,
                        "refresh_token": "fake-refresh",
                        "scope": self.scope,
                        "token_type": "bearer",
                    },
                },
            )
        if method == "private/get_account_summary":
            assert request.headers["Authorization"] == f"Bearer {TOKEN}"
            if self.fail > 0:
                self.fail -= 1
                return httpx.Response(
                    400,
                    json={
                        "jsonrpc": "2.0",
                        "id": body["id"],
                        "error": {"code": 13009, "message": "unauthorized"},
                    },
                )
            result: dict[str, Any] = {"currency": "BTC", "margin_balance": 0.0105, "equity": 0.0105}
            if self.usd:
                result["total_margin_balance_usd"] = 1_034.5
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})
        if method == "private/get_position":
            assert request.headers["Authorization"] == f"Bearer {TOKEN}"
            assert body["params"] == {"instrument_name": "BTC-PERPETUAL"}
            if self.position_fails:
                error = {"code": 10000, "message": "internal error"}
                return httpx.Response(
                    400, json={"jsonrpc": "2.0", "id": body["id"], "error": error}
                )
            direction = "zero" if self.size == 0 else "buy" if self.size > 0 else "sell"
            position = {
                "instrument_name": "BTC-PERPETUAL",
                "size": self.size,
                "direction": direction,
                "floating_profit_loss": self.floating,
                "total_profit_loss": self.floating,
            }
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": position}
            )
        if method == "public/get_index_price":
            assert "Authorization" not in request.headers  # a public price, no account access
            assert body["params"] == {"index_name": "btc_usd"}
            index = {"index_price": 98_000.0, "estimated_delivery_price": 98_000.0}
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": index})
        return httpx.Response(400, json={"error": {"code": -32601, "message": "not found"}})

    @property
    def methods(self) -> list[str]:
        return [r.url.path.removeprefix("/api/v2/") for r in self.requests]


class Clock:
    def __init__(self, at: datetime = T0) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def client(fake: FakeDeribit, clock: Clock | None = None) -> DeribitAccount:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return DeribitAccount(
        SecretStr(CLIENT_ID), SecretStr(SECRET), "testnet", http, clock=clock or Clock()
    )


def wall_row(flip: float | None, spot: float, regime: str | None = "NEGATIVE") -> WallRow:
    return WallRow(
        time=T0,
        asset="BTC",
        spot=spot,
        expiry=T0.replace(hour=8) + timedelta(days=1),
        call_wall=100_000.0,
        put_wall=97_000.0,
        call_low=98_750.0,
        call_high=101_250.0,
        put_low=95_787.5,
        put_high=98_212.5,
        flip=flip,
        regime=regime,
        score=-1.0,
    )


# --- the Gherkin scenarios ----------------------------------------------------------------------


INDEX = 45_700.0
B_BTC = b_in_btc(74_366.0, INDEX)  # 1.62726477 BTC


def at_index(coin: float = 0.5, index: float = INDEX) -> AccountReading:
    """A flat account read at `index`, the USD references' rate."""
    return AccountReading(T0, "BTC", coin, coin * index, 0.0, 0.0, 0.0, index)


def test_the_day_against_its_limits() -> None:
    """Scenario: the day against its limits (#152, in BTC since #168). Given B = 74,366 USD fixed
    at 1.62726477 BTC and a day P&L of -0.0061023 BTC, then the bar shows -0.0061023 BTC
    (-278.88 USD at the index), -0.375 % of B, amber (75 % of the -0.5 % drawdown), 0.00203402
    BTC (92.95 USD) left to the drawdown and 0.02237495 BTC (1,022.54 USD) to the target."""
    inputs = AccountInputs(
        day_start_balance=22_979.0, b=74_366.0, b_btc=B_BTC, margin_band_pct=0.10,
        im_rate=0.0309, day_pnl_btc=-0.0061023, week_pnl_btc=-0.0061023,
    )  # fmt: skip
    data = account_data(at_index(), inputs, T0, CFG)
    assert data.b == 74_366.0 and data.margin_band_pct == 0.10 and data.im_rate == 0.0309
    assert data.b_btc == 1.62726477 and data.index_usd == INDEX
    assert data.day_pnl_btc == -0.0061023 and data.day_pnl == -278.88
    assert data.day_pnl_pct == pytest.approx(-0.375, abs=1e-4)
    assert data.day_limit == 0.5 and data.day_limit_btc == -0.00813632  # C3: -0.5 % of B
    assert data.day_target == 1.0 and data.day_target_btc == 0.01627265  # C4
    assert data.week_limit == 1.5 and data.week_limit_btc == -0.02440897  # C5
    assert data.week_goal == 3.0 and data.week_goal_btc == 0.04881794
    # the USD references, at the index now
    assert data.day_limit_usd == -371.83 and data.day_target_usd == 743.66
    assert data.week_limit_usd == -1_115.49 and data.week_goal_usd == 2_230.98
    assert data.to_day_limit_btc == 0.00203402 and data.to_day_target_btc == 0.02237495
    assert data.to_week_limit_btc == 0.01830667 and data.to_week_goal_btc == 0.05492024
    assert data.to_day_limit == 92.95 and data.to_day_target == 1_022.54
    assert data.to_week_limit == 836.61 and data.to_week_goal == 2_509.85
    assert data.day_pnl_btc is not None and data.day_limit_btc is not None
    assert data.day_pnl_btc / data.day_limit_btc >= 0.75  # the amber threshold the page applies
    assert data.day_limit_reached is False
    reached = account_data(
        None,
        AccountInputs(
            22_979.0, b=74_366.0, b_btc=B_BTC, day_pnl_btc=-0.00813632, week_pnl_btc=-0.00813632
        ),
        T0,
        CFG,
    )
    assert reached.day_limit_reached is True  # the constitution's C3 (close_all_due)
    assert reached.to_day_limit_btc == 0.0
    assert reached.day_pnl is None  # no reading, no index: no USD reference


def test_no_key() -> None:
    """Scenario: no key. Given no API key, then the bar says "account not connected" and the rest
    of the page works."""
    reader = account_reader(settings(), httpx.AsyncClient())
    assert reader == NO_KEY and reader.startswith("account not connected")
    clock = Clock()

    async def quiet(on_state: StreamState) -> AsyncIterator[Trade]:
        on_state(True)
        await asyncio.sleep(3600)
        yield  # type: ignore[misc]  # never reached

    market = Market("BTC", [], started=T0)
    account = AccountService("BTC", reader, clock=clock, poll_every=0.05)
    app = create_app(MarketService(market, quiet, clock=clock), None, account=account)
    with TestClient(app) as http:
        with http.websocket_connect("/ws/account") as ws:
            seen = {}
            while len(seen) < 2:
                message = ws.receive_json()
                seen[message["type"]] = message["data"]
        assert seen["account"]["connected"] is False
        assert seen["account"]["status"].startswith("account not connected")
        assert seen["account"]["balance"] is None and seen["account"]["b"] is None
        assert seen["regime"]["regime"] is None  # unknown: no walls
        with http.websocket_connect("/ws/market") as ws:  # the rest of the page works
            assert ws.receive_json()["type"] == "freshness"
        assert http.get("/api/candles?tf=5m").status_code == 200


def test_the_gamma_regime() -> None:
    """Scenario: the gamma regime (handoff). Given the flip is 99,100 and the price 98,620, then
    the regime card shows "▼ NEGATIVE", "flip 99,100" and "spot 480 below the flip (-0.48 %)"."""
    data = regime_data(wall_row(flip=99_100.0, spot=98_620.0))
    assert data.regime == "negative"
    assert data.flip == 99_100.0
    assert data.distance == pytest.approx(-480.0)
    assert round(data.distance_pct or 0, 2) == -0.48
    above = regime_data(wall_row(flip=99_100.0, spot=99_600.0, regime="POSITIVE"))
    assert above.regime == "positive" and above.distance == pytest.approx(500.0)


# --- the gamma card and the range card ----------------------------------------------------------


def test_the_regime_is_unknown_without_walls() -> None:
    assert regime_data(None).regime is None
    assert regime_data(None).reason is not None
    empty = WallRow(
        T0, "BTC", None, None, None, None, None, None, None, None, None, None, None, "no 0DTE chain"
    )
    unknown = regime_data(empty)
    assert unknown.regime is None and unknown.reason == "No walls: no 0DTE chain"


def test_the_latest_wall_row_comes_from_the_wall_store(tmp_path: Any) -> None:
    store = WallStore(tmp_path)
    store.append(wall_row(flip=99_000.0, spot=98_000.0))
    later = wall_row(flip=99_100.0, spot=98_620.0)
    store.append(WallRow(**{**later.__dict__, "time": T0 + timedelta(minutes=1)}))
    walls = wall_source(tmp_path, "BTC")
    row = walls(T0 + timedelta(minutes=2))
    assert row is not None and row.flip == 99_100.0
    assert walls(T0 + timedelta(days=2)) is None  # neither that day nor the day before


# --- the key: testnet only, read only, never shown ------------------------------------------------


@pytest.mark.parametrize("env", [None, "", "live", "mainnet", "prod", "TESTNET "])
def test_refuses_when_not_testnet(env: str | None) -> None:
    fake = FakeDeribit()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    key = {"DERIBIT_READ_CLIENT_ID": CLIENT_ID, "DERIBIT_READ_CLIENT_SECRET": SECRET}
    found = account_reader(settings(**key, DERIBIT_ENV=env), http)
    assert found == NOT_TESTNET
    with pytest.raises(NotTestnet):
        DeribitAccount(SecretStr(CLIENT_ID), SecretStr(SECRET), env or "", http)
    assert fake.requests == []


def test_settings_read_exactly_the_read_only_key_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DERIBIT_READ_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("DERIBIT_READ_CLIENT_SECRET", SECRET)
    monkeypatch.setenv("DERIBIT_ENV", "testnet")
    found = Settings(_env_file=None)  # type: ignore[call-arg]
    assert found.deribit_read_client_id is not None
    assert found.deribit_read_client_secret is not None
    assert found.deribit_read_client_secret.get_secret_value() == SECRET
    assert found.deribit_env == "testnet"
    assert SECRET not in repr(found) and SECRET not in str(found.model_dump())
    assert isinstance(account_reader(found, httpx.AsyncClient()), DeribitAccount)


def test_the_trading_key_alone_leaves_the_account_not_connected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only DERIBIT_CLIENT_ID/SECRET set (the trading key): the monitor never falls back to it."""
    monkeypatch.setenv("DERIBIT_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("DERIBIT_CLIENT_SECRET", SECRET)
    monkeypatch.setenv("DERIBIT_ENV", "testnet")
    fake = FakeDeribit()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    reader = account_reader(Settings(_env_file=None), http)  # type: ignore[call-arg]
    assert reader == NO_KEY
    service = AccountService("BTC", reader, clock=Clock())
    asyncio.run(service.poll())
    account = service.messages()[0].data
    assert account.connected is False and account.status is not None
    assert account.status.startswith("account not connected")
    assert fake.requests == []
    for name in ("DERIBIT_READ_CLIENT_ID", "DERIBIT_READ_CLIENT_SECRET"):
        monkeypatch.setenv(name, "")
    assert account_reader(Settings(_env_file=None), http) == NO_KEY  # type: ignore[call-arg]


def test_reads_the_balance_with_credentials_in_the_body_not_the_url() -> None:
    fake = FakeDeribit()
    reading = asyncio.run(client(fake).read())
    assert reading.balance_usd == 1_034.5 and reading.balance_coin == 0.0105
    assert fake.methods == [
        "public/auth",
        "private/get_account_summary",
        "private/get_position",
    ]
    assert reading.open_pnl_usd == 0.0  # flat: no index needed
    for request in fake.requests:
        assert request.method == "POST"
        assert SECRET not in str(request.url) and TOKEN not in str(request.url)
    assert json.loads(fake.requests[0].content)["params"]["grant_type"] == "client_credentials"


def test_the_token_never_in_logs_or_messages(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeDeribit(fail=2)
    clock = Clock()
    reader = client(fake, clock)
    service = AccountService("BTC", reader, clock=clock)
    sent: list[str] = []
    for _ in range(4):
        asyncio.run(service.poll())
        sent += [m.model_dump_json() for m in service.messages()]
        clock.at += timedelta(minutes=20)  # past the token's expiry: authenticate again
    assert any('"connected":true' in text for text in sent)
    assert any("did not answer" in text for text in sent)  # the errors were shown
    for secret in (TOKEN, SECRET, CLIENT_ID):
        assert secret not in caplog.text
        assert all(secret not in text for text in sent)
        assert secret not in repr(reader)


def test_no_order_endpoint_is_ever_called() -> None:
    fake = FakeDeribit(fail=1)
    clock = Clock()
    reader = client(fake, clock)
    service = AccountService("BTC", reader, clock=clock)
    for _ in range(6):
        asyncio.run(service.poll())
        clock.at += timedelta(minutes=20)
    assert set(fake.methods) <= ALLOWED_METHODS
    assert not any(word in method for method in fake.methods for word in ORDER_WORDS)
    before = len(fake.requests)
    for method in ("private/buy", "private/sell", "private/cancel_all", "private/edit"):
        with pytest.raises(MethodNotAllowed):
            asyncio.run(reader._call(method, {}))
    assert len(fake.requests) == before  # refused before the network


def test_a_key_that_can_trade_is_refused() -> None:
    fake = FakeDeribit(scope="account:read trade:read_write wallet:read")
    service = AccountService("BTC", client(fake), clock=Clock())
    asyncio.run(service.poll())
    account = service.messages()[0].data
    assert account.connected is False and account.status == CAN_TRADE
    assert account.status.endswith("read-only key needed")
    assert "read_write" not in service.messages()[0].model_dump_json()  # no scope list sent
    assert fake.methods == ["public/auth"]  # no account read with that token
    asyncio.run(service.poll())
    assert fake.methods == ["public/auth"]  # and no further attempt


def test_errors_back_off_and_recover() -> None:
    fake = FakeDeribit(fail=5)
    service = AccountService("BTC", client(fake), clock=Clock(), poll_every=5, max_backoff=60)
    waits = [asyncio.run(service.poll()) for _ in range(6)]
    assert waits == [10, 20, 40, 60, 60, 5]


def test_the_balance_is_read_but_b_and_the_pnl_are_unavailable_without_their_inputs() -> None:
    """With no books wired in, B, the balance at 00:00 UTC and the P&L are unavailable, with
    why; the weekly goal is the constitution's own (C5, +3 % of B)."""
    fake = FakeDeribit()
    service = AccountService("BTC", client(fake), clock=Clock())
    asyncio.run(service.poll())
    account = service.messages()[0].data
    assert account.connected is True and account.environment == "testnet"
    assert account.balance == 1_034.5
    assert account.b is None and account.day_pnl_pct is None and account.week_goal_usd is None
    assert account.week_goal == 3.0
    assert len(account.missing) == 4 and account.flags == []


def test_a_slow_page_never_blocks_the_others() -> None:
    service = AccountService("BTC", NO_KEY, clock=Clock(), queue_size=3)
    queue, first = service.subscribe()
    assert first == []
    service.publish()
    _, welcome = service.subscribe()
    assert [json.loads(t)["type"] for t in welcome] == ["account", "regime"]
    service.publish()  # the first page never read: it is dropped, with a CLOSED at the end
    items: list[str | None] = []
    while not queue.empty():
        items.append(queue.get_nowait())
    assert items[-1] is None


def test_every_account_message_carries_the_version() -> None:
    service = AccountService("BTC", NO_KEY, clock=Clock())
    for message in service.messages():
        raw = json.loads(message.model_dump_json())
        assert raw["v"] == 1 and raw["asset"] == "BTC" and raw["ts"] == "2026-12-18T14:00:00.000Z"


def test_a_coin_account_is_valued_at_the_deribit_index() -> None:
    """Deribit sends no USD figure for a BTC account: the balance is valued at the BTC index."""
    fake = FakeDeribit(usd=False)
    reading = asyncio.run(client(fake).read())
    assert reading.balance_coin == 0.0105
    assert reading.balance_usd == 0.0105 * 98_000.0
    assert fake.methods == [
        "public/auth",
        "private/get_account_summary",
        "private/get_position",
        "public/get_index_price",
    ]


# --- #136: the day P&L split into realized and open ---------------------------------------------

SPLIT_INPUTS = AccountInputs(
    day_start_balance=1_000.0, b=1_000.0, b_btc=0.01, day_pnl_btc=0.000207, week_pnl_btc=0.000207
)


def reading_with(open_btc: float | None) -> AccountReading:
    """At the index 100,000; the open P&L in BTC (#168) and at the index."""
    open_usd = None if open_btc is None else open_btc * 100_000.0
    return AccountReading(
        T0, "BTC", 0.0105, 1_050.0, 0.001, open_usd, open_pnl_coin=open_btc, index_usd=100_000.0
    )


def test_the_split() -> None:
    """Scenario: the split (in BTC since #168). Given Day P&L +0.000207 BTC (+20.70 USD) and an
    open short with +0.000331 BTC (+33.10 USD) unrealized, then the top bar shows Realized
    -0.000124 BTC (-12.40 USD) · Open +0.000331 BTC (+33.10 USD)."""
    data = account_data(reading_with(0.000331), SPLIT_INPUTS, T0, CFG)
    assert data.day_pnl_btc == 0.000207 and data.day_pnl == 20.70
    assert data.open_pnl_btc == 0.000331 and data.open_pnl_usd == 33.10
    assert data.realized_pnl_btc == -0.000124 and data.realized_pnl_usd == -12.40
    assert data.b == 1_000.0
    assert data.open_pnl_pct == pytest.approx(3.31)  # % of B
    assert data.realized_pnl_pct == pytest.approx(-1.24)


def test_flat() -> None:
    """Scenario: flat. Given no open position, then Open shows 0.00 USD and Realized equals
    Day P&L."""
    data = account_data(reading_with(0.0), SPLIT_INPUTS, T0, CFG)
    assert data.open_pnl_usd == 0.0 and data.open_pnl_btc == 0.0
    assert data.realized_pnl_btc == data.day_pnl_btc == 0.000207
    assert data.realized_pnl_usd == data.day_pnl == 20.70


def test_the_open_pnl_is_the_floating_pnl_valued_at_the_index() -> None:
    """An open short on the inverse perpetual: Deribit's floating P&L in BTC, at the BTC index."""
    fake = FakeDeribit(size=-500.0, floating=33.10 / 98_000.0)
    reading = asyncio.run(client(fake).read())
    assert reading.open_pnl_usd == pytest.approx(33.10)
    assert reading.balance_usd == 1_034.5  # Deribit's own USD figure: kept
    assert fake.methods == [
        "public/auth",
        "private/get_account_summary",
        "private/get_position",
        "public/get_index_price",
    ]
    data = account_data(reading, SPLIT_INPUTS, T0, CFG)
    assert data.open_pnl_btc == pytest.approx(33.10 / 98_000.0, abs=1e-8)
    assert data.open_pnl_usd == 33.10 and data.index_usd == 98_000.0
    assert data.realized_pnl_btc == round(0.000207 - round(33.10 / 98_000.0, 8), 8)


def test_the_position_read_is_allowed_and_still_read_only() -> None:
    assert "private/get_position" in ALLOWED_METHODS
    assert not any(word in m for m in ALLOWED_METHODS for word in ORDER_WORDS)
    fake = FakeDeribit(scope="account:read trade:read_write wallet:read", size=-500.0)
    service = AccountService("BTC", client(fake), clock=Clock())
    asyncio.run(service.poll())
    assert service.messages()[0].data.status == CAN_TRADE
    assert fake.methods == ["public/auth"]  # a read_write key never reaches the position


def test_without_the_position_the_balance_shows_and_the_split_is_unknown() -> None:
    fake = FakeDeribit(position_fails=True)
    service = AccountService("BTC", client(fake), clock=Clock())
    asyncio.run(service.poll())
    account = service.messages()[0].data
    assert account.connected is True and account.balance == 1_034.5
    assert account.open_pnl_usd is None and account.realized_pnl_usd is None
    assert MISSING_OPEN_PNL in account.missing
