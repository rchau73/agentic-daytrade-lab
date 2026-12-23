"""`adl-bot backfill-fill` (#256): the missing stop fill of trade 5993455, read with the read key.

No network: Deribit is an `httpx.MockTransport` that records every request. The keys are fakes.
"""

import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot import backfill as bf
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.config import Settings

DAY = date(2026, 12, 23)
RUN = "1223121906"
NUMBER = 5993455
LABEL = f"adl-{RUN}-{NUMBER}-1-stop"
ENTRY_FEE = round(0.0005 * 14_600 / 46_308.5, 8)
STOP_FILL = {
    "trade_id": "TEST-STOP-1",
    "order_id": "ORDER-STOP",
    "label": LABEL,
    "instrument_name": "BTC-PERPETUAL",
    "direction": "buy",
    "amount": 14_600.0,
    "price": 46_786.5,
    "timestamp": int(datetime(2026, 12, 23, 15, 0, 44, tzinfo=UTC).timestamp() * 1000),
    "fee": 0.00015606,
    "fee_currency": "BTC",
    "liquidity": "T",
}
CLOSED_AT = datetime(2026, 12, 23, 16, 22, 5, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_deribit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DERIBIT_READ_CLIENT_ID", "DERIBIT_READ_CLIENT_SECRET", "DERIBIT_CLIENT_ID",
                 "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)


def journal_of_the_day(root: Path) -> BotJournal:
    """The day as the bot left it: the trade, its entry fill, `trade closed`, no stop fill."""
    journal = BotJournal(root, "BTC")
    decided = datetime(2026, 12, 23, 12, 19, 6, tzinfo=UTC)
    journal.write(decided, "trade", trade=NUMBER, run=RUN, direction="sell", rule="close inside",
                  decided_at=decided, stop=46_786.0, range=[45_000.0, 46_500.0],
                  last_close=46_308.0)  # fmt: skip
    entry = f"adl-{RUN}-{NUMBER}-1"
    journal.write(decided, "fill", trade=NUMBER, fill_time=decided, label=entry, kind="entry",
                  direction="sell", amount=14_600.0, price=46_308.5, trade_id="TEST-ENTRY-1",
                  fee=ENTRY_FEE, fee_currency="BTC", liquidity="T")  # fmt: skip
    journal.write(CLOSED_AT, "trade closed", trade=NUMBER,
                  reason="closed on the exchange, reconciled")  # fmt: skip
    return journal


class FakeDeribit:
    def __init__(self, scope: str = "account:read trade:read") -> None:
        self.scope = scope
        self.requests: list[tuple[str, dict[str, Any], str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        method = body["method"]
        self.requests.append((method, body["params"], request.headers.get("Authorization")))
        if method == "public/auth":
            result: dict[str, Any] = {"access_token": "tok", "expires_in": 900, "scope": self.scope}
        else:
            result = {"trades": [STOP_FILL], "has_more": False}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


def settings(**keys: str) -> Settings:
    """Settings from these variables only: never the developer's `.env`."""
    return Settings(_env_file=None, DERIBIT_ENV="testnet", **keys)  # type: ignore[call-arg]


def go(root: Path, fake: FakeDeribit, write: bool, **keys: str) -> int:
    journal = BotJournal(root, "BTC")
    transport = httpx.MockTransport(fake)
    return asyncio.run(bf.run_backfill(settings(**keys), journal, DAY, LABEL, write, transport))


READ_KEY = {"DERIBIT_READ_CLIENT_ID": "read-id", "DERIBIT_READ_CLIENT_SECRET": "read-secret"}


def fills(root: Path) -> list[dict[str, Any]]:
    return [r for r in BotJournal(root, "BTC").lines(DAY) if r.get("event") == "fill"]


def test_the_backfill_appends_the_stop_fill_with_the_exchange_facts(tmp_path: Path) -> None:
    journal_of_the_day(tmp_path)
    fake = FakeDeribit()
    assert go(tmp_path, fake, write=False, **READ_KEY) == 0
    assert len(fills(tmp_path)) == 1, "a dry run writes nothing"

    assert go(tmp_path, fake, write=True, **READ_KEY) == 0
    [_, stop] = fills(tmp_path)
    assert stop["trade"] == NUMBER and stop["label"] == LABEL and stop["kind"] == "stop"
    assert stop["trade_id"] == "TEST-STOP-1"
    assert (stop["direction"], stop["amount"], stop["price"]) == ("buy", 14_600.0, 46_786.5)
    assert (stop["fee"], stop["fee_currency"], stop["liquidity"]) == (0.00015606, "BTC", "T")
    assert stop["fill_time"] == "2026-12-23T15:00:44+00:00"
    assert stop["time"] == CLOSED_AT.isoformat(), "when the fixed bot would have written it"
    assert stop["backfilled"] == "#256"

    # only the read-only methods, the trades of that UTC day
    methods = [m for m, _, _ in fake.requests]
    assert set(methods) == {"public/auth", "private/get_user_trades_by_instrument"}
    params = [p for m, p, _ in fake.requests if m == "private/get_user_trades_by_instrument"][-1]
    assert params["instrument_name"] == "BTC-PERPETUAL"
    assert params["end_timestamp"] - params["start_timestamp"] == 86_400_000

    # the trade's net P&L counts the stop and both fees (a sell stopped above its entry)
    [trade] = read_trades(tmp_path, "BTC", DAY, DAY)
    gross = -14_600.0 * (1 / 46_308.5 - 1 / 46_786.5)
    assert abs(trade.fees_btc - (ENTRY_FEE + 0.00015606)) < 1e-12
    assert abs(trade.pnl_btc - (gross - ENTRY_FEE - 0.00015606)) < 1e-12
    assert trade.exit == "stop"
    assert -152 < gross * 46_786.5 < -150, "the issue's ≈ -151 USD before fees"
    assert 7.2 < 0.00015606 * 46_786.5 < 7.4, "and the stop's ≈ 7 USD fee"

    # the trade stays closed, and a second run writes nothing
    assert BotJournal(tmp_path, "BTC").open_trade(CLOSED_AT) is None
    assert go(tmp_path, fake, write=True, **READ_KEY) == 0
    assert len(fills(tmp_path)) == 2


def test_the_backfill_never_uses_the_trading_key(tmp_path: Path) -> None:
    journal_of_the_day(tmp_path)
    fake = FakeDeribit()
    trading = {"DERIBIT_CLIENT_ID": "trade-id", "DERIBIT_CLIENT_SECRET": "trade-secret"}
    assert go(tmp_path, fake, write=True, **trading) == 2
    assert fake.requests == []
    assert len(fills(tmp_path)) == 1


def test_a_key_that_can_trade_is_refused(tmp_path: Path) -> None:
    journal_of_the_day(tmp_path)
    fake = FakeDeribit(scope="account:read trade:read_write")
    assert go(tmp_path, fake, write=True, **READ_KEY) == 2
    assert [m for m, _, _ in fake.requests] == ["public/auth"]
    assert len(fills(tmp_path)) == 1


def test_a_trade_without_trade_closed_is_left_to_the_bot(tmp_path: Path) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.write(CLOSED_AT, "bot", status="started")
    assert go(tmp_path, FakeDeribit(), write=True, **READ_KEY) == 1
    assert fills(tmp_path) == []


def test_labels_name_the_trade_and_the_kind() -> None:
    assert bf.trade_of(LABEL) == NUMBER
    assert bf.kind_of(LABEL) == "stop"
    assert bf.kind_of(f"adl-{RUN}-{NUMBER}-x2") == "close"
    assert bf.kind_of(f"adl-{RUN}-{NUMBER}-3") == "entry"
    reader = bf.TradesReader(SecretStr("read-id"), SecretStr("read-secret"), httpx.AsyncClient())
    assert "read-" not in repr(reader)
