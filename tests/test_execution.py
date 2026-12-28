"""The bot's own Deribit order client (#100): one test per Gherkin scenario, named after it,
then the failures it exists to prevent.

No network: Deribit is `FakeDeribit`, a fake WebSocket that answers JSON-RPC and lets a test
trigger and fill orders. The credentials are made up.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.execution import client as client_module
from agentic_daytrade_lab.execution.client import (
    ALLOWED_METHODS,
    NO_KEY,
    NOT_TESTNET,
    ORDER_METHODS,
    DeribitError,
    DeribitOrderClient,
    MethodNotAllowed,
    NotTestnet,
    StartupRefused,
    TradingHalted,
    order_client,
)
from agentic_daytrade_lab.execution.state import (
    Adoption,
    CancelStop,
    EditStop,
    EntryRequest,
    ExecutionState,
    PlaceStop,
    found_at_start,
    position_size,
)
from tests.fake_deribit import (
    CLIENT_ID,
    INSTRUMENT,
    NOW_MS,
    REFRESH,
    SECRET,
    TOKEN,
    Error,
    FakeDeribit,
)

ORDERS = f"user.orders.{INSTRUMENT}.raw"
TRADES = f"user.trades.{INSTRUMENT}.raw"
RUN = "1218120000"


def make_client(fake: FakeDeribit, **options: Any) -> DeribitOrderClient:
    return DeribitOrderClient(
        SecretStr(CLIENT_ID),
        SecretStr(SECRET),
        "testnet",
        INSTRUMENT,
        connect=fake.connect,
        run=RUN,
        request_timeout=1.0,
        now_ms=lambda: NOW_MS + 150,
        **options,
    )


def run(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=5))


async def until(condition: Callable[[], bool], within: float = 1.0) -> None:
    """Wait until `condition` holds, failing after `within` seconds (the scenario's 1 s)."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"not within {within} s")
        await asyncio.sleep(0.005)


def buy_stop(trade: int = 1, amount: float = 10.0, stop: float = 43_500.0) -> EntryRequest:
    return EntryRequest(
        trade=trade,
        slice=1,
        direction="buy",
        amount=amount,
        price=44_012.0,
        trigger_price=44_010.0,
        stop_price=stop,
    )


def settings(**env: str) -> Settings:
    return Settings(_env_file=None, **env)  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def no_real_trading_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV"):
        monkeypatch.delenv(name, raising=False)


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_a_stop_limit_entry_fills_and_is_protected() -> None:
    """Given a buy stop-limit entry resting on testnet, when it triggers and fills, then the bot
    sees the fill within 1 s and a reduce-only stop-market is resting for the filled size."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        [sent] = fake.called("private/buy")
        assert sent["type"] == "stop_limit" and sent["trigger_price"] == 44_010.0
        assert sent["label"] == f"adl-{RUN}-1-1" and sent["trigger"] == "last_price"
        assert entry.state == "untriggered"

        new = fake.trigger(entry.order_ids[0])
        fake.fill(new["order_id"], 10.0)
        await until(lambda: entry.protected and bool(fake.stops()))  # within 1 s

        [stop] = fake.stops()
        assert stop["direction"] == "sell" and stop["reduce_only"] is True
        assert stop["amount"] == 10.0 and stop["trigger_price"] == 43_500.0
        assert stop["label"] == f"adl-{RUN}-1-1-stop"
        assert entry.filled == 10.0 and entry.protected
        assert bot.state.position == fake.position == 10.0
        assert bot.state.unprotected() == []
        await bot.close()

    run(scenario)


def test_the_account_is_not_flat_at_startup(caplog: pytest.LogCaptureFixture) -> None:
    """Given a position the bot did not open, when the bot starts, then it does not trade and
    says why. Since #393 the start no longer raises: the client keeps what it found (`found`)
    and stays not ready, sending nothing, until the bot adopts it (`adopt_found`)."""

    async def scenario() -> None:
        fake = FakeDeribit(position=-11_600.0)
        bot = make_client(fake)
        await bot.start()
        assert bot.found is not None and bot.found.position == -11_600.0
        assert not bot.ready.is_set()
        assert fake.order_calls() == []
        with pytest.raises(TradingHalted, match="not connected and reconciled"):
            await bot.place_entry(buy_stop())
        assert fake.order_calls() == []
        await bot.close()

    caplog.set_level(logging.INFO)
    run(scenario)
    assert "found on the exchange" in caplog.text and "11600" in caplog.text


def test_the_account_is_not_flat_at_startup_with_an_order_it_did_not_open() -> None:
    """Since #393 the order is `found`, nothing is sent, until the bot cancels or adopts it."""

    async def scenario() -> None:
        fake = FakeDeribit()
        fake.open["SLTS-1"] = {
            "order_id": "SLTS-1",
            "order_type": "stop_limit",
            "label": "optionsbot",
            "instrument_name": INSTRUMENT,
        }
        bot = make_client(fake)
        await bot.start()
        assert bot.found is not None
        assert [o["order_id"] for o in bot.found.orders] == ["SLTS-1"]
        assert not bot.ready.is_set()
        assert fake.order_calls() == []
        await bot.adopt_found(None, bot.found.orders)  # a flat account: it does not fit
        assert fake.called("private/cancel") == [{"order_id": "SLTS-1"}]
        assert bot.ready.is_set() and "SLTS-1" not in fake.open
        await bot.close()

    run(scenario)


def test_a_partial_fill() -> None:
    """Given an entry fills 6 of 10 USD, then the resting stop covers 6, and grows to 10 if the
    rest fills."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop(amount=10.0))
        new = fake.trigger(entry.order_ids[0])

        fake.fill(new["order_id"], 6.0)
        await until(lambda: entry.protected and bool(fake.stops()))
        [stop] = fake.stops()
        assert stop["amount"] == 6.0 and entry.protected

        fake.fill(new["order_id"], 4.0)
        await until(lambda: fake.stops()[0]["amount"] == 10.0 and entry.protected)
        [edit] = fake.called("private/edit")
        assert edit == {"order_id": stop["order_id"], "amount": 10.0, "trigger_price": 43_500.0}
        assert len(fake.stops()) == 1 and entry.filled == 10.0 and entry.protected
        assert fake.called("private/sell")[0]["amount"] == 6.0  # one stop, enlarged
        await bot.close()

    run(scenario)


def test_not_testnet() -> None:
    """Given DERIBIT_ENV is not testnet, then no order endpoint is ever called."""
    fake = FakeDeribit()
    for env in ("live", "mainnet", "prod", ""):
        made = order_client(
            settings(DERIBIT_ENV=env, DERIBIT_CLIENT_ID=CLIENT_ID, DERIBIT_CLIENT_SECRET=SECRET),
            connect=fake.connect,
        )
        assert made == NOT_TESTNET
        with pytest.raises(NotTestnet):
            DeribitOrderClient(SecretStr(CLIENT_ID), SecretStr(SECRET), env, connect=fake.connect)
    with pytest.raises(NotTestnet):
        DeribitOrderClient(SecretStr(CLIENT_ID), SecretStr(SECRET), None, connect=fake.connect)
    # testnet named, but the URL is mainnet's: refused as well
    with pytest.raises(NotTestnet, match="not Deribit testnet"):
        DeribitOrderClient(
            SecretStr(CLIENT_ID),
            SecretStr(SECRET),
            "testnet",
            url="wss://www.deribit.com/ws/api/v2",
            connect=fake.connect,
        )
    assert fake.urls == [] and fake.requests == []


# --- the failures it exists to prevent ----------------------------------------------------------


def test_a_triggered_stop_limit_under_a_new_order_id_is_linked_to_its_entry() -> None:
    """NautilusTrader 1.231 lost these fills on testnet (#12): Deribit replaced the stop-limit
    with a new order id, and the trades carry that new id. Here the trade arrives FIRST, before
    any order update names the new id: the label alone links it back to the entry."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        stop_limit_id = entry.order_ids[0]
        assert stop_limit_id.startswith("SLTB-")

        stop = fake.open.pop(stop_limit_id)
        new_id = "88001"
        fake.open[new_id] = dict(
            stop,
            order_id=new_id,
            order_type="limit",
            order_state="open",
            trigger_order_id=stop_limit_id,
        )
        fake.fill(new_id, 10.0, push_order=False)  # the trade only, under the new id
        await until(lambda: bool(fake.stops()))

        assert entry.order_ids == [stop_limit_id, new_id]
        assert entry.filled == 10.0 and entry.protected
        assert bot.halted is None  # the new id was not taken for a stranger's order
        # the order updates arriving late change nothing
        fake.push(ORDERS, dict(stop, order_state="triggered"))
        fake.push(
            ORDERS,
            dict(
                fake.history[-1],
                order_id=new_id,
                order_type="limit",
                order_state="filled",
                filled_amount=10.0,
                amount=10.0,
                label="",
                trigger_order_id=stop_limit_id,
            ),
        )
        await asyncio.sleep(0.05)
        assert entry.filled == 10.0 and entry.state == "filled" and len(fake.stops()) == 1
        assert bot.halted is None
        await bot.close()

    run(scenario)


def test_the_new_order_id_is_linked_by_trigger_order_id_without_a_label() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    state.on_order(
        {
            "order_id": "SLTB-1",
            "order_state": "untriggered",
            "label": entry.label,
            "instrument_name": INSTRUMENT,
        }
    )
    actions = state.on_order(
        {
            "order_id": "77",
            "order_state": "filled",
            "filled_amount": 10.0,
            "trigger_order_id": "SLTB-1",
            "instrument_name": INSTRUMENT,
        }
    )
    assert actions == [PlaceStop(f"{entry.label}-stop", "sell", 10.0, 43_500.0)]
    assert (
        state.on_trade(
            {
                "trade_id": "T1",
                "order_id": "77",
                "amount": 10.0,
                "price": 1.0,
                "direction": "buy",
                "instrument_name": INSTRUMENT,
            }
        )
        == []
    )
    assert entry.filled == 10.0 and state.halted is None


def test_the_trading_key_never_appears_in_logs_or_urls(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeDeribit()

    async def scenario() -> None:
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.fill(entry.order_ids[0], 10.0)
        await until(lambda: bool(fake.stops()))
        fake.refuse["private/edit"] = Error("invalid_params", 11050)  # an error is logged too
        await bot.move_stop(entry.label, 43_600.0)
        fake.drop()
        await until(lambda: bot.reconnects == 1)
        assert SECRET not in repr(bot) and CLIENT_ID not in repr(bot)
        await bot.close()

    run(scenario)
    secrets = (CLIENT_ID, SECRET, TOKEN, REFRESH)
    for url in fake.urls:
        assert url == "wss://test.deribit.com/ws/api/v2"
        assert not any(s in url for s in secrets)
    assert "invalid_params" in caplog.text  # the refused edit was logged...
    assert not any(s in caplog.text for s in secrets)  # ...and nothing secret ever was
    # the key went out only inside the two auth messages, never anywhere else
    carrying = [r.method for r in fake.requests if SECRET in r.raw]
    assert carrying == ["public/auth", "public/auth"]


def test_deribit_errors_never_carry_the_request() -> None:
    error = DeribitError("public/auth", "invalid_credentials", 13004)
    assert str(error) == "public/auth: invalid_credentials (code 13004)"


def test_a_fill_after_cancel_is_still_protected() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        new = fake.trigger(entry.order_ids[0])
        await until(lambda: new["order_id"] in entry.order_ids)
        # the fill races the cancel: Deribit fills, then answers the cancel with order_not_found
        fake.fill(new["order_id"], 10.0)
        await bot.cancel_entry(entry.label)
        assert fake.called("private/cancel") == [{"order_id": new["order_id"]}]
        await until(lambda: entry.protected and bool(fake.stops()))
        assert entry.cancel_requested and entry.filled == 10.0 and entry.protected
        await bot.close()

    run(scenario)


def test_a_fill_after_the_cancel_was_accepted_is_still_protected() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    state.on_order({"order_id": "5", "order_state": "open", "label": entry.label})
    assert state.request_cancel(entry.label) == "5"
    state.on_order({"order_id": "5", "order_state": "cancelled", "label": entry.label})
    assert state.request_cancel(entry.label) is None  # nothing left to cancel
    actions = state.on_trade(
        {
            "trade_id": "T9",
            "order_id": "5",
            "label": entry.label,
            "amount": 10.0,
            "price": 44_011.0,
            "direction": "buy",
        }
    )
    assert actions == [PlaceStop(f"{entry.label}-stop", "sell", 10.0, 43_500.0)]


def test_reconnect_resubscribes_and_reconciles() -> None:
    """A fill during the gap is found by replaying the account's trades, and protected."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        new = fake.trigger(entry.order_ids[0])  # pushed to a dead connection: never seen
        fake.connections[-1].inbox = asyncio.Queue()
        fake.fill(new["order_id"], 10.0, push_order=False, push_trade=False)

        await until(lambda: bot.reconnects == 1 and entry.protected and bool(fake.stops()))
        assert fake.methods().count("private/subscribe") == 2
        assert fake.methods().count("public/auth") == 2
        [replay] = fake.called("private/get_user_trades_by_instrument")
        assert replay["start_timestamp"] <= NOW_MS
        assert fake.methods().count("private/get_position") >= 3  # start, entry, reconnect
        assert entry.filled == 10.0 and entry.protected and bot.halted is None
        assert bot.ready.is_set()
        await bot.close()

    run(scenario)


def test_a_fill_during_the_gap_gets_one_stop_not_two() -> None:
    """#406: the replayed fill asked for its stop, and the retry of stops with no order asked
    for it again: two stops for one fill. One now."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        new = fake.trigger(entry.order_ids[0])
        fake.connections[-1].inbox = asyncio.Queue()
        fake.fill(new["order_id"], 10.0, push_order=False, push_trade=False)
        await until(lambda: bot.reconnects == 1 and entry.protected)
        await asyncio.sleep(0.05)
        assert [s["amount"] for s in fake.stops()] == [10.0]
        await bot.close()

    run(scenario)


def test_an_order_gone_during_the_gap_is_not_open_after_the_reconnect() -> None:
    """An entry the exchange cancelled while the connection was down sent its update to no
    one: the reconnect, which no longer finds it among the open orders, marks it gone (#175),
    or the bot would wait on it forever."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        assert entry.state == "untriggered"
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        fake.connections[-1].inbox = asyncio.Queue()
        fake.open.pop(entry.order_ids[0])  # cancelled on the exchange; the update is lost

        await until(lambda: bot.reconnects == 1 and bot.ready.is_set())
        assert entry.state == "cancelled"
        assert bot.halted is None
        await bot.close()

    run(scenario)


def test_reconnect_cancels_an_order_it_did_not_open() -> None:
    """Since #393 (decision 2026-12-28: at every reconnect, orders the journal does not name are
    adopted when they fit, cancelled otherwise): a foreign limit found at the reconnect is
    cancelled, not a halt; a foreign fill or position still halts (the next test)."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        fake.drop()
        await until(lambda: not bot.ready.is_set())
        fake.open["999"] = {
            "order_id": "999",
            "order_type": "limit",
            "order_state": "open",
            "label": "",
            "instrument_name": INSTRUMENT,
        }
        await until(lambda: bot.reconnects == 1)
        assert bot.halted is None
        assert fake.called("private/cancel") == [{"order_id": "999"}] and "999" not in fake.open
        assert bot.reconciliation is not None and bot.reconciliation.sent == ("cancel 999",)
        assert bot.gap is not None and bot.gap[0] <= bot.gap[1]
        await bot.close()

    run(scenario)


def test_pre_entry_reconciliation_refuses_when_the_position_moved() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        fake.position = 50.0  # someone traded the sub-account by hand
        with pytest.raises(TradingHalted, match="exchange position is 50 USD"):
            await bot.place_entry(buy_stop())
        assert fake.called("private/buy") == []
        await bot.close()

    run(scenario)


def test_an_order_it_did_not_open_on_the_stream_halts_new_entries() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        fake.push(
            ORDERS,
            {
                "order_id": "4242",
                "order_type": "limit",
                "order_state": "open",
                "label": "manual",
                "instrument_name": INSTRUMENT,
            },
        )
        await until(lambda: bot.halted is not None)
        assert "4242" in (bot.halted or "")
        with pytest.raises(TradingHalted):
            await bot.place_entry(buy_stop())
        await bot.close()

    run(scenario)


def test_a_refused_protective_stop_halts_trading() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.refuse["private/sell"] = Error("not_enough_funds", 10009)
        fake.fill(entry.order_ids[0], 10.0)
        await until(lambda: bot.halted is not None)
        assert "protective stop" in (bot.halted or "")
        assert bot.state.unprotected() == [entry.label]
        await bot.close()

    run(scenario)


def test_moving_a_stop_edits_it_on_the_exchange() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.fill(entry.order_ids[0], 10.0)
        await until(lambda: bool(fake.stops()))
        await bot.move_stop(entry.label, 44_011.0)  # break-even
        assert fake.stops()[0]["trigger_price"] == 44_011.0
        assert fake.called("private/edit")[-1]["amount"] == 10.0
        await bot.close()

    run(scenario)


def test_close_position_closes_only_the_bots_own_position() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        entry = await bot.place_entry(buy_stop())
        fake.fill(entry.order_ids[0], 10.0)
        await until(lambda: bool(fake.stops()))
        await bot.cancel_all()
        assert await bot.close_position() == 10.0
        close = fake.called("private/sell")[-1]
        assert close["type"] == "market" and close["reduce_only"] is True
        assert close["label"] == f"adl-{RUN}-close-1"
        assert fake.position == 0.0 and bot.state.position == 0.0 and bot.halted is None
        await bot.close()

    run(scenario)


def test_only_allowed_methods_are_ever_sent() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        for method in ("private/withdraw", "private/submit_transfer_to_user", "private/buyy"):
            with pytest.raises(MethodNotAllowed):
                await bot._call(method, {})
        assert set(fake.methods()) <= ALLOWED_METHODS
        await bot.close()

    run(scenario)
    assert {"private/withdraw", "private/submit_transfer_to_user"}.isdisjoint(ALLOWED_METHODS)
    assert ORDER_METHODS <= ALLOWED_METHODS


def test_heartbeats_are_answered() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        assert fake.called("public/set_heartbeat") == [{"interval": 15}]
        fake.connections[-1].inbox.put_nowait(
            {"jsonrpc": "2.0", "method": "heartbeat", "params": {"type": "test_request"}}
        )
        await until(lambda: "public/test" in fake.methods())
        await bot.close()

    run(scenario)


def test_settings_give_no_client_without_the_key() -> None:
    assert order_client(settings(DERIBIT_ENV="testnet")) == NO_KEY
    assert (
        order_client(
            settings(DERIBIT_ENV="testnet", DERIBIT_CLIENT_ID="", DERIBIT_CLIENT_SECRET="")
        )
        == NO_KEY
    )
    made = order_client(
        settings(DERIBIT_ENV="testnet", DERIBIT_CLIENT_ID=CLIENT_ID, DERIBIT_CLIENT_SECRET=SECRET)
    )
    assert isinstance(made, DeribitOrderClient)
    found = settings(DERIBIT_CLIENT_ID=CLIENT_ID, DERIBIT_CLIENT_SECRET=SECRET)
    assert SECRET not in repr(found) and SECRET not in str(found.model_dump())


def test_the_client_never_imports_the_trading_rules_module() -> None:
    """Execution places orders; the rules stay in trading/ (unchanged by this story)."""
    source = client_module.__file__
    assert source is not None
    with open(source) as file:
        assert "agentic_daytrade_lab.trading" not in file.read()


# --- the state machine alone --------------------------------------------------------------------


def test_found_at_start_names_what_it_found() -> None:
    assert found_at_start(INSTRUMENT, 0.0, []) is None
    text = found_at_start(INSTRUMENT, 30.0, [{"order_id": "1", "order_type": "limit"}])
    assert text is not None and "long position of 30 USD" in text and "1 open order" in text


def test_position_size_is_signed_whatever_deribit_sends() -> None:
    assert position_size({"size": -11_600.0, "direction": "sell"}) == -11_600.0
    assert position_size({"size": 11_600.0, "direction": "sell"}) == -11_600.0
    assert position_size({"size": 50.0, "direction": "buy"}) == 50.0
    assert position_size({}) == 0.0


def test_a_repeated_trade_is_counted_once() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    trade = {
        "trade_id": "T1",
        "order_id": "5",
        "label": entry.label,
        "amount": 10.0,
        "price": 1.0,
        "direction": "buy",
    }
    assert len(state.on_trade(trade)) == 1
    assert state.on_trade(trade) == []
    assert entry.filled == 10.0 and state.position == 10.0


def test_a_fill_keeps_the_exchange_s_fee() -> None:
    """#215: Deribit's trade carries its fee (in the coin) and liquidity; a trade without them
    leaves them None."""
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    base = {"order_id": "5", "label": entry.label, "price": 1.0, "direction": "buy"}
    fee = {"fee": 0.003, "fee_currency": "BTC", "liquidity": "T"}
    state.on_trade(base | {"trade_id": "T1", "amount": 6.0} | fee)
    state.on_trade(base | {"trade_id": "T2", "amount": 4.0})
    first, second = state.fills
    assert (first.fee, first.fee_currency, first.liquidity) == (0.003, "BTC", "T")
    assert (second.fee, second.fee_currency, second.liquidity) == (None, None, None)


def test_a_stop_placed_before_its_answer_is_resized_when_the_answer_comes() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    first = state.on_trade(
        {
            "trade_id": "T1",
            "order_id": "5",
            "label": entry.label,
            "amount": 6.0,
            "price": 1.0,
            "direction": "buy",
        }
    )
    assert first == [PlaceStop(f"{entry.label}-stop", "sell", 6.0, 43_500.0)]
    # more fills before the stop's answer: no second stop
    assert (
        state.on_trade(
            {
                "trade_id": "T2",
                "order_id": "5",
                "label": entry.label,
                "amount": 4.0,
                "price": 1.0,
                "direction": "buy",
            }
        )
        == []
    )
    assert not entry.protected
    answer = state.on_order(
        {
            "order_id": "SSLS-1",
            "order_state": "untriggered",
            "amount": 6.0,
            "trigger_price": 43_500.0,
            "label": f"{entry.label}-stop",
        }
    )
    assert answer == [EditStop("SSLS-1", f"{entry.label}-stop", 10.0, 43_500.0)]


def test_a_fired_stop_closes_the_position_and_is_not_edited() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    state.on_trade(
        {
            "trade_id": "T1",
            "order_id": "5",
            "label": entry.label,
            "amount": 10.0,
            "price": 1.0,
            "direction": "buy",
        }
    )
    state.on_order(
        {
            "order_id": "SSLS-1",
            "order_state": "untriggered",
            "amount": 10.0,
            "trigger_price": 43_500.0,
            "label": f"{entry.label}-stop",
        }
    )
    state.on_order(
        {"order_id": "SSLS-1", "order_state": "triggered", "label": f"{entry.label}-stop"}
    )
    state.on_trade(
        {
            "trade_id": "T2",
            "order_id": "66",
            "label": f"{entry.label}-stop",
            "amount": 10.0,
            "price": 43_490.0,
            "direction": "sell",
        }
    )
    assert state.position == 0.0 and entry.protected
    assert state.move_stop(entry.label, 44_000.0) == []
    assert state.halted is None


def test_a_stop_on_the_wrong_side_is_refused() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    with pytest.raises(ValueError, match="below its trigger"):
        state.register_entry(buy_stop(stop=44_100.0))
    with pytest.raises(ValueError, match="already exists"):
        state.register_entry(buy_stop())
        state.register_entry(buy_stop())


# --- exits (#108): a partial exit shrinks the stops it frees -----------------------------------


def test_an_exit_shrinks_and_cancels_the_stops_of_the_slices_it_closes() -> None:
    """Two slices of 100 USD; an exit of 150 closes slice 2 and half of slice 1: slice 2's stop
    is cancelled, slice 1's shrinks to 50, and the position and the stops agree."""

    async def scenario() -> None:
        fake = FakeDeribit()
        bot = make_client(fake)
        await bot.start()
        one = await bot.place_entry(buy_stop(amount=100.0))
        two = await bot.place_entry(
            EntryRequest(1, 2, "buy", 100.0, 44_012.0, 43_500.0, trigger_price=44_010.0)
        )
        fake.fill(one.order_ids[0], 100.0)
        fake.fill(two.order_ids[0], 100.0)
        await until(lambda: len(fake.stops()) == 2)

        label = await bot.reduce_position({two.label: 100.0, one.label: 50.0})
        [sent] = [c for c in fake.called("private/sell") if c["type"] == "market"]
        assert sent == {
            "instrument_name": INSTRUMENT,
            "amount": 150.0,
            "type": "market",
            "reduce_only": True,
            "label": label,
        }
        [stop] = fake.stops()
        assert stop["label"] == f"{one.label}-stop" and stop["amount"] == 50.0
        assert fake.called("private/cancel")  # slice 2's stop
        assert fake.position == bot.state.position == 50.0
        assert bot.state.unprotected() == [] and bot.halted is None
        assert one.open_amount == 50.0 and two.open_amount == 0.0

        await bot.move_stop(one.label, 44_011.0)  # break-even after the exit
        assert fake.stops()[0]["trigger_price"] == 44_011.0
        assert fake.stops()[0]["amount"] == 50.0  # not enlarged back to the filled 100
        await bot.close()

    run(scenario)


def test_an_exit_is_registered_only_for_the_bots_open_slices() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    state.on_trade(
        {
            "trade_id": "T1",
            "order_id": "5",
            "label": entry.label,
            "amount": 10.0,
            "price": 1.0,
            "direction": "buy",
        }
    )
    with pytest.raises(ValueError, match="no such entry"):
        state.register_exit({"adl-x-9-9": 10.0})
    with pytest.raises(ValueError, match="cannot exit 20"):
        state.register_exit({entry.label: 20.0})
    with pytest.raises(ValueError, match="at least one"):
        state.register_exit({})
    label, direction, amount = state.register_exit({entry.label: 10.0})
    assert (direction, amount) == ("sell", 10.0) and label in state.closes


def test_a_stop_still_placing_when_its_slice_is_exited_is_cancelled_on_its_answer() -> None:
    state = ExecutionState(INSTRUMENT, RUN)
    entry = state.register_entry(buy_stop())
    state.on_trade(
        {
            "trade_id": "T1",
            "order_id": "5",
            "label": entry.label,
            "amount": 10.0,
            "price": 1.0,
            "direction": "buy",
        }
    )
    label, _, _ = state.register_exit({entry.label: 10.0})
    exit_fill = {
        "trade_id": "T2",
        "order_id": "77",
        "label": label,
        "amount": 10.0,
        "price": 1.0,
        "direction": "sell",
    }
    assert state.on_trade(exit_fill) == []  # the stop has no id yet: nothing to cancel
    answer = state.on_order(
        {
            "order_id": "SSLS-1",
            "order_state": "untriggered",
            "amount": 10.0,
            "trigger_price": 43_500.0,
            "label": f"{entry.label}-stop",
        }
    )
    assert answer == [CancelStop("SSLS-1", f"{entry.label}-stop")]
    assert state.position == 0.0 and entry.protected


# --- a restart with an open trade (#109) --------------------------------------------------------


async def open_with_break_even(fake: FakeDeribit) -> tuple[str, str]:
    """A filled, protected slice whose stop was moved up (to break-even); the client dies."""
    first = make_client(fake)
    await first.start()
    entry = await first.place_entry(buy_stop())
    fake.fill(fake.trigger(entry.order_ids[0])["order_id"], 10.0, 43_800.0)
    await until(lambda: entry.protected and bool(fake.stops()))
    await first.move_stop(entry.label, 43_800.0)
    [stop] = fake.stops()
    await first.close()
    return entry.label, stop["order_id"]


def adoption(label: str) -> Adoption:
    return Adoption(entries=((label, buy_stop()),), exits=(), since_ms=NOW_MS - 60_000)


def test_a_restart_resumes_the_journaled_slice_and_keeps_its_break_even_stop() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        label, stop_id = await open_with_break_even(fake)
        sent = len(fake.requests)
        again = make_client(fake)
        await again.resume(adoption(label))
        later = [r.method for r in fake.requests[sent:]]
        assert not set(later) & {"private/buy", "private/sell", "private/edit"}
        entry = again.state.entries[label]
        assert entry.filled == 10.0 and entry.protected
        assert again.state.position == 10.0
        [stop] = fake.stops()
        assert stop["order_id"] == stop_id and stop["trigger_price"] == 43_800.0
        await again.close()

    run(scenario)


def test_a_restart_cancels_an_order_the_journal_does_not_name() -> None:
    """Since #393 (decision 2026-12-28): a foreign order beside the adopted trade is cancelled,
    after the trade's stops are placed; its later updates are not foreign."""

    async def scenario() -> None:
        fake = FakeDeribit()
        label, _ = await open_with_break_even(fake)
        fake.open["999"] = {
            "order_id": "999", "instrument_name": INSTRUMENT, "direction": "sell",
            "amount": 10.0, "filled_amount": 0.0, "order_type": "limit",
            "order_state": "open", "price": 50_000.0, "label": "manual",
        }  # fmt: skip
        again = make_client(fake)
        await again.resume(adoption(label))
        assert again.state.halted is None and "999" not in fake.open
        assert fake.called("private/cancel")[-1] == {"order_id": "999"}
        assert again.reconciliation is not None
        assert again.reconciliation.sent[-1] == "cancel manual"
        assert again.state.on_order({"order_id": "999", "order_state": "cancelled"}) == []
        assert again.state.halted is None
        await again.close()

    run(scenario)


def test_a_restart_refuses_a_label_of_another_run() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        label, _ = await open_with_break_even(fake)
        other = Adoption(
            entries=((label.replace(RUN, "1218000000"), buy_stop()),), exits=(), since_ms=NOW_MS
        )
        with pytest.raises(StartupRefused):
            await make_client(fake).resume(other)

    run(scenario)


def test_a_restart_skips_the_fills_of_the_runs_earlier_closed_trade() -> None:
    """2026-12-23 14:36: the previous trade's exit filled at 14:34:30, the next trade was decided
    at 14:35:00, and a restart replays from 14:34:00. That exit is the bot's, not foreign."""

    async def scenario() -> None:
        fake = FakeDeribit()
        fake.trade("E-1", f"adl-{RUN}-7-1", "sell", 10.0, 44_000.0)  # an earlier trade, opened
        fake.trade("X-1", f"adl-{RUN}-7-x3", "buy", 10.0, 43_900.0)  # and closed by its exit
        label, _ = await open_with_break_even(fake)
        again = make_client(fake)
        await again.resume(adoption(label))
        assert again.state.halted is None and again.state.position == 10.0
        assert all(f.label == label for f in again.state.fills)
        await again.close()

    run(scenario)


def test_a_restart_still_refuses_a_foreign_fill_in_the_window() -> None:
    async def scenario() -> None:
        fake = FakeDeribit()
        label, _ = await open_with_break_even(fake)
        fake.trade("M-1", "manual", "buy", 5.0, 43_000.0)
        with pytest.raises(StartupRefused, match="was not the bot's"):
            await make_client(fake).resume(adoption(label))

    run(scenario)
