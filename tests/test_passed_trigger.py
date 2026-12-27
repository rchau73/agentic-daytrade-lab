"""A stop entry whose trigger the price has already passed (#216).

Deribit refuses a sell stop at or above the last price (`trigger_price_too_high`, code 10034)
and a buy stop at or below it (`trigger_price_too_low`). The rule: check the trigger against the
last price before sending or moving; passed but within the slice's allowed slip (not past its
limit), send a limit at that limit; past it, skip the slice once with a journal line. A refusal
leads to the same rule, and the refused order is never sent again unchanged.

No network: Deribit is `FakeDeribit`; its `last_price` makes it refuse a passed trigger.
"""

from datetime import timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.execution.client import (
    DeribitError,
    TriggerPassed,
    late_entry,
    trigger_passed,
    trigger_refusal,
)
from agentic_daytrade_lab.execution.state import EntryRequest
from agentic_daytrade_lab.trading.entries import GATE, MOVED, REFUSED, SLICE
from agentic_daytrade_lab.trading.entry_orders import EntryOrders
from tests.fake_deribit import FakeDeribit
from tests.test_bot import NOON, World
from tests.test_entries import (
    DECIDED,
    candle,
    close,
    lines,
    make_client,
    run,
    second,
    sell_build,
)

# sell_build(): a sell stop at 45,400, its limit 45,398 (4 ticks of 0.5), its stop 45,955


def sell_stop(trigger: float = 45_400.0, limit: float = 45_398.0) -> EntryRequest:
    return EntryRequest(
        trade=1,
        slice=1,
        direction="sell",
        amount=100.0,
        price=limit,
        stop_price=45_955.0,
        trigger_price=trigger,
    )


def buy_stop() -> EntryRequest:
    return EntryRequest(
        trade=1,
        slice=1,
        direction="buy",
        amount=100.0,
        price=44_012.0,
        stop_price=43_500.0,
        trigger_price=44_010.0,
    )


def entry_sends(fake: FakeDeribit) -> list[dict[str, object]]:
    return [p for p in fake.called("private/buy") + fake.called("private/sell")
            if not p.get("reduce_only")]  # fmt: skip


# --- the rule, pure -----------------------------------------------------------------------------


def test_a_trigger_is_passed_at_or_beyond_the_last_price() -> None:
    assert trigger_passed(sell_stop(), 45_400.0)  # a sell stop at the last price: refused
    assert trigger_passed(sell_stop(), 45_399.0)
    assert not trigger_passed(sell_stop(), 45_400.5)
    assert trigger_passed(buy_stop(), 44_010.0)
    assert not trigger_passed(buy_stop(), 44_009.5)
    assert not trigger_passed(sell_stop(), None)  # no last price: the exchange decides


def test_within_the_slip_a_limit_at_the_slices_limit_beyond_it_a_skip() -> None:
    late = late_entry(sell_stop(), 45_398.0)
    assert (late.order_type, late.price, late.amount, late.stop_price) == (
        "limit",
        45_398.0,
        100.0,
        45_955.0,
    )
    assert late_entry(buy_stop(), 44_012.0).price == 44_012.0
    with pytest.raises(TriggerPassed, match="slice skipped: price passed the trigger 45400"):
        late_entry(sell_stop(), 45_397.5)
    with pytest.raises(TriggerPassed):
        late_entry(buy_stop(), 44_012.5)


def test_both_of_deribits_refusals_of_a_passed_trigger_are_known() -> None:
    assert trigger_refusal(DeribitError("private/sell", "trigger_price_too_high", 10034))
    assert trigger_refusal(DeribitError("private/buy", "trigger_price_too_low", 10035))
    assert not trigger_refusal(DeribitError("private/buy", "not_enough_funds", 10009))


# --- the order client ---------------------------------------------------------------------------


def test_a_passed_trigger_within_the_slip_goes_out_as_a_limit() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_399.0)
        client = make_client(fake)
        await client.start()
        entry = await client.place_entry(sell_stop())
        [sent] = entry_sends(fake)
        assert (sent["type"], sent["price"], "trigger_price" in sent) == ("limit", 45_398.0, False)
        assert entry.request.stop_price == 45_955.0  # its stop on a fill is the trade's
        assert entry.late is not None and "passed the trigger 45400 (last 45399)" in entry.late
        await client.close()

    run(scenario)


def test_a_passed_buy_trigger_within_the_slip_goes_out_as_a_limit() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=44_011.0)
        client = make_client(fake)
        await client.start()
        await client.place_entry(buy_stop())
        [sent] = entry_sends(fake)
        assert (sent["type"], sent["price"]) == ("limit", 44_012.0)
        await client.close()

    run(scenario)


def test_a_trigger_passed_beyond_the_slip_sends_nothing() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_390.0)
        client = make_client(fake)
        await client.start()
        with pytest.raises(TriggerPassed, match="beyond the allowed slip to 45398"):
            await client.place_entry(sell_stop())
        assert entry_sends(fake) == [] and client.state.entries == {}
        await client.close()

    run(scenario)


def test_a_trigger_not_passed_is_sent_as_a_stop_limit() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_401.0)
        client = make_client(fake)
        await client.start()
        entry = await client.place_entry(sell_stop())
        [sent] = entry_sends(fake)
        assert (sent["type"], sent["trigger_price"]) == ("stop_limit", 45_400.0)
        assert entry.late is None
        await client.close()

    run(scenario)


def test_a_10034_refusal_leads_to_the_same_rule_once() -> None:
    """The last price read says not passed (stale); Deribit refuses with 10034; the price read
    again is within the slip: one limit, never the same stop-limit again."""

    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_399.0, ticker_last=45_401.0)
        client = make_client(fake)
        await client.start()
        reads = iter([45_401.0, 45_399.0])

        async def last_price() -> float | None:
            return next(reads)

        client.last_price = last_price  # type: ignore[method-assign]
        entry = await client.place_entry(sell_stop())
        assert [(p["type"], p["price"]) for p in entry_sends(fake)] == [
            ("stop_limit", 45_398.0),  # refused: trigger_price_too_high (code 10034)
            ("limit", 45_398.0),
        ]
        assert entry.late is not None and entry.state == "open"
        assert list(client.state.entries) == [entry.label]
        await client.close()

    run(scenario)


def test_a_10034_refusal_with_no_fresh_price_skips_the_slice() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_399.0, ticker_last=45_401.0)
        client = make_client(fake)
        await client.start()
        with pytest.raises(TriggerPassed, match=r"refused the trigger 45400.*code 10034"):
            await client.place_entry(sell_stop())
        assert [p["type"] for p in entry_sends(fake)] == ["stop_limit"]  # not sent again
        await client.close()

    run(scenario)


def test_a_move_to_a_passed_trigger_keeps_the_working_stop() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_401.0)
        client = make_client(fake)
        await client.start()
        entry = await client.place_entry(sell_stop())
        fake.last_price = 45_420.0  # the next close, 45,430, is already passed
        with pytest.raises(TriggerPassed, match="the working stop stays at 45400"):
            await client.move_entry(entry.label, 45_430.0, 45_428.0, 45_955.0)
        assert fake.called("private/edit") == []
        assert entry.request.trigger_price == 45_400.0
        await client.close()

    run(scenario)


def test_a_10034_on_a_move_is_not_retried() -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_401.0)
        client = make_client(fake)
        await client.start()
        entry = await client.place_entry(sell_stop())
        fake.last_price, fake.ticker_last = 45_420.0, 45_440.0  # a stale read: not passed
        with pytest.raises(TriggerPassed, match="code 10034"):
            await client.move_entry(entry.label, 45_430.0, 45_428.0, 45_955.0)
        assert len(fake.called("private/edit")) == 1
        assert entry.request.trigger_price == 45_400.0
        await client.close()

    run(scenario)


# --- the entries' adapter: the journal ----------------------------------------------------------


def test_a_skipped_slice_is_journaled_once_and_not_sent_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        # past the sell stop 45,400 by more than the 10-point slip (PRD v3.41)
        fake = FakeDeribit(last_price=45_385.0)
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = await orders.run(second(sell_build(), DECIDED), DECIDED)
        assert build.pending is None and build.last_close is None
        assert entry_sends(fake) == []
        assert [x["event"] for x in lines(path)] == [GATE, SLICE, REFUSED]
        assert "slice skipped: price passed the trigger 45400" in lines(path)[-1]["reason"]
        # the close is used up: the next flow second sends nothing
        assert second(build, DECIDED + timedelta(seconds=1)).commands == ()
        await client.close()

    run(scenario)


def test_a_skipped_move_is_journaled(tmp_path: Path) -> None:
    async def scenario() -> None:
        fake = FakeDeribit(last_price=45_401.0)
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = await orders.run(second(sell_build(), DECIDED), DECIDED)
        fake.last_price = 45_370.0  # the 30 s close 45,380 is passed by the time it is sent
        bar = candle(1, 45_380.0)
        await orders.run(close(build, bar), bar.end)
        assert fake.called("private/edit") == []
        assert [x["event"] for x in lines(path)] == [GATE, SLICE, MOVED, REFUSED]
        assert "slice move skipped: price passed the trigger 45380" in lines(path)[-1]["reason"]
        await client.close()

    run(scenario)


# --- the bot: the late entry's journal line -----------------------------------------------------


def test_the_bot_journals_a_slice_sent_as_a_limit(tmp_path: Path) -> None:
    """12:00: a buy stop at the close 43,607.5 (limit 43,617.5, the 10-point slip), the price
    already at 43,608.5: a limit at 43,617.5 goes out, and the journal says why, once."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        world.fake.last_price = 43_608.5
        await world.start(NOON - timedelta(seconds=10))
        await world.tick(NOON + timedelta(milliseconds=200))
        [sent] = world.entry_calls()
        assert (sent["type"], sent["price"]) == ("limit", 43_617.5)
        [late] = world.events("late entry")
        assert late["slice"] == 1 and late["limit"] == 43_617.5
        assert "passed the trigger 43607.5 (last 43608.5)" in late["reason"]
        await world.tick(NOON + timedelta(seconds=1, milliseconds=200))
        assert len(world.events("late entry")) == 1
        assert world.client is not None
        await world.client.close()

    run(scenario)
