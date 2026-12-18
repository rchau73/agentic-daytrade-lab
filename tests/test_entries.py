"""Entries (#107, PRD E4 §3-§4, C2-C5): one test per Gherkin scenario, named after it, then the
rules around them. The pure rule is `entries.on_close`; the order-client tests run the adapter
against `FakeDeribit` (no network, made-up credentials)."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.execution.client import DeribitOrderClient
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.constitution import AccountState
from agentic_daytrade_lab.trading.entries import (
    CANCELLED,
    ENDED,
    FILLED,
    NO_SLICE,
    REFUSED,
    SLICE,
    STOP,
    Build,
    CancelSlice,
    EntrySettings,
    MoveStops,
    PlaceSlice,
    SliceSize,
    Step,
    end_build,
    flow_confirmation,
    on_close,
    start_build,
)
from agentic_daytrade_lab.trading.entry_orders import EntryOrders
from agentic_daytrade_lab.trading.playbook import Action, Decision, decide
from tests.fake_deribit import CLIENT_ID, INSTRUMENT, NOW_MS, SECRET, FakeDeribit

DECIDED = datetime(2026, 12, 18, 14, 5, tzinfo=UTC)  # the 5-minute close
THIRTY = timedelta(seconds=30)
PUT_RANGE = (43_282.0, 43_718.0)  # the issue's put range
CALL_RANGE = (44_780.0, 45_220.0)
SIZE = SliceSize(amount=100.0, margin=40.0)  # B = 1,000 x 20 % = 200; B ÷ 5 = 40


# --- builders -----------------------------------------------------------------------------------


def walls() -> WallRow:
    return WallRow(
        time=DECIDED - timedelta(minutes=1),
        asset="BTC",
        spot=43_600.0,
        expiry=datetime(2026, 12, 19, 8, 0, tzinfo=UTC),
        call_wall=45_000.0,
        put_wall=43_500.0,
        call_low=CALL_RANGE[0],
        call_high=CALL_RANGE[1],
        put_low=PUT_RANGE[0],
        put_high=PUT_RANGE[1],
        flip=44_000.0,
        regime=POSITIVE,
        score=1.0,
    )


def decision(close: float) -> Decision:
    five = Candle(
        start=DECIDED - timedelta(minutes=5),
        interval=timedelta(minutes=5),
        open=close,
        high=close + 20,
        low=close - 20,
        close=close,
        buy_volume=5.0,
        sell_volume=5.0,
        trades=10,
    )
    return decide(five, walls(), [], DECIDED)


def buy_build(close: float = 43_600.0) -> Build:
    made = decision(close)
    assert made.action is Action.LOOK_TO_BUY
    return start_build(made, trade=1)


def sell_build(close: float = 45_000.0) -> Build:
    made = decision(close)
    assert made.action is Action.LOOK_TO_SELL
    return start_build(made, trade=1)


def candle(n: int, close: float, low: float | None = None, high: float | None = None) -> Candle:
    """The n-th 30-second candle after the decision (n = 1 closes 30 s after it)."""
    return Candle(
        start=DECIDED + (n - 1) * THIRTY,
        interval=THIRTY,
        open=close,
        high=close + 5 if high is None else high,
        low=close - 5 if low is None else low,
        close=close,
        buy_volume=1.0,
        sell_volume=1.0,
        trades=4,
    )


def flow(
    now: datetime,
    buy: float = 2.0,
    sell: float = 1.0,
    *,
    bid_added: float = 5.0,
    bid_pulled: float = 1.0,
    ask_added: float = 5.0,
    ask_pulled: float = 1.0,
    seconds: int = 30,
) -> list[FlowRow]:
    """`seconds` one-second rows ending at `now`, each with these volumes and book changes."""
    return [
        FlowRow(
            time=now - timedelta(seconds=s),
            buy_volume=buy,
            sell_volume=sell,
            delta=buy - sell,
            cvd=0.0,
            trades=2,
            slope_5s=0.0,
            slope_15s=0.0,
            slope_30s=0.0,
            large_threshold=None,
            large_prints=0,
            large_volume=0.0,
            book_ok=True,
            best_bid=None,
            best_ask=None,
            bid_prices=(),
            bid_sizes=(),
            ask_prices=(),
            ask_sizes=(),
            bid_added=bid_added,
            bid_pulled=bid_pulled,
            ask_added=ask_added,
            ask_pulled=ask_pulled,
            bid_absorption=0.0,
            ask_absorption=0.0,
        )
        for s in range(seconds, 0, -1)
    ]


def account(**changes: Any) -> AccountState:
    state = AccountState(
        day_start_balance=1_000.0,
        band_pct=0.20,
        day_pnl=0.0,
        week_pnl=0.0,
        open_slices=0,
        data_age={
            "candles_30s": timedelta(seconds=1),
            "walls": timedelta(seconds=30),
            "flow": timedelta(milliseconds=500),
        },
    )
    return replace(state, **changes)


def close(
    build: Build,
    bar: Candle,
    *,
    filled: float = 0.0,
    rows: Sequence[FlowRow] | None = None,
    state: AccountState | None = None,
    settings: EntrySettings = entries.DEFAULT_SETTINGS,
) -> Step:
    """`on_close` at the candle's end; the active candle has just opened at its close."""
    now = bar.end
    return on_close(
        build,
        bar,
        active_high=bar.close,
        active_low=bar.close,
        flow=flow(now) if rows is None else rows,
        account=state or account(open_slices=len(build.slices), building_trade=bool(build.slices)),
        size=SIZE,
        now=now,
        pending_filled=filled,
        settings=settings,
    )


def placed(step: Step) -> list[PlaceSlice]:
    return [c for c in step.commands if isinstance(c, PlaceSlice)]


def kinds(step: Step) -> list[str]:
    return [e.kind for e in step.events]


# --- the order client ---------------------------------------------------------------------------

RUN = "1218140500"


def make_client(fake: FakeDeribit) -> DeribitOrderClient:
    return DeribitOrderClient(
        SecretStr(CLIENT_ID),
        SecretStr(SECRET),
        "testnet",
        INSTRUMENT,
        connect=fake.connect,
        run=RUN,
        request_timeout=1.0,
        now_ms=lambda: NOW_MS + 150,
    )


def run(test: Any) -> None:
    asyncio.run(asyncio.wait_for(test(), timeout=5))


async def until(condition: Any, within: float = 1.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"not within {within} s")
        await asyncio.sleep(0.005)


def lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_five_slices_at_most() -> None:
    """Given a look-to-buy and six falling 30-second closes, each with flow confirmation, then
    five buy stops are placed, one slice each, and no sixth."""
    build = buy_build(43_600.0)
    closes = [43_580.0, 43_560.0, 43_540.0, 43_520.0, 43_500.0, 43_480.0]
    sent: list[PlaceSlice] = []
    for n, price in enumerate(closes, start=1):
        # each slice's stop-limit fills on the small pullback inside the next candle
        step = close(build, candle(n, price), filled=SIZE.amount if build.pending else 0.0)
        sent += placed(step)
        build = step.build

    assert len(sent) == 5
    assert [s.slice for s in sent] == [1, 2, 3, 4, 5]
    assert all(s.direction == "buy" and s.amount == SIZE.amount for s in sent)
    assert [s.trigger for s in sent] == [p + 0.5 for p in closes[:5]]  # one tick above
    assert len(build.slices) == 5 and build.ended == "5 slices filled"
    assert ENDED in kinds(step) and not placed(step)


def test_no_flow_no_slice() -> None:
    """Given a falling 30-second close with sell aggression dominating, then no buy stop is
    placed and the journal says why."""
    bar = candle(1, 43_580.0)
    step = close(buy_build(), bar, rows=flow(bar.end, buy=1.0, sell=3.0))

    assert not placed(step) and step.build.pending is None
    [event] = step.events
    assert event.kind == NO_SLICE
    assert "sell aggression dominates" in event.reason
    assert event.data["our_volume"] == 30.0 and event.data["their_volume"] == 90.0
    line = json.loads(entries.journal_line(event))
    assert line["event"] == "no slice" and "sell aggression dominates" in line["reason"]


def test_the_initial_stop(tmp_path: Path) -> None:
    """Given a buy filled at 43,520 inside the put range 43,282-43,718, the lowest 30 s low being
    43,490, then the resting stop is at 43,282."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        orders = EntryOrders(client, tmp_path / "journal.jsonl")
        bar = candle(1, 43_515.0, low=43_490.0)
        build = await orders.run(close(buy_build(), bar), bar.end)
        assert build.pending is not None and build.pending.stop == 43_282.0

        [entry] = client.state.entries.values()
        new = fake.trigger(entry.order_ids[0])
        fake.fill(new["order_id"], SIZE.amount, price=43_520.0)
        await until(lambda: entry.protected and bool(fake.stops()))

        [stop] = fake.stops()
        assert stop["trigger_price"] == 43_282.0
        assert stop["direction"] == "sell" and stop["reduce_only"] is True
        assert stop["amount"] == SIZE.amount
        await client.close()

    run(scenario)


def test_the_constitution_refuses(tmp_path: Path) -> None:
    """Given the daily loss limit is reached, then no entry order is sent."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        orders = EntryOrders(client, tmp_path / "journal.jsonl")
        bar = candle(1, 43_580.0)
        step = close(buy_build(), bar, state=account(day_pnl=-200.0))  # -1 B, B = 200
        build = await orders.run(step, bar.end)

        assert fake.order_calls() == []
        assert build.pending is None and not placed(step)
        [line] = lines(tmp_path / "journal.jsonl")
        assert line["event"] == "refused" and line["rule"] == "C3"
        await client.close()

    run(scenario)


# --- the rules around them ----------------------------------------------------------------------


def test_sells_mirror_buys() -> None:
    """A look-to-sell: a higher 30 s close with sell aggression and no ask pulling places a sell
    stop one tick below the active candle's low; the stop is the higher of the highest high and
    the call range's top."""
    build = sell_build(45_000.0)
    bar = candle(1, 45_020.0, high=45_300.0)  # a wick above the call range's top
    rows = flow(bar.end, buy=1.0, sell=2.0, bid_pulled=50.0)  # bids pulled: not our side
    step = close(build, bar, rows=rows)

    [slice_] = placed(step)
    assert slice_.direction == "sell"
    assert slice_.trigger == 45_019.5 and slice_.limit == 45_017.5
    assert slice_.stop == 45_300.0  # higher than the range's top, 45,220

    lower = candle(1, 44_990.0)  # a lower close is no sell signal
    assert not placed(close(build, lower, rows=flow(lower.end, buy=1.0, sell=2.0)))
    blocked = close(build, bar, rows=flow(bar.end, buy=1.0, sell=2.0, ask_pulled=9.0))
    assert not placed(blocked) and "asks pulled" in blocked.events[0].reason
    buyers = close(build, bar, rows=flow(bar.end, buy=3.0, sell=1.0))
    assert "buy aggression dominates" in buyers.events[0].reason


def test_the_trade_stays_smaller_when_price_moves_away() -> None:
    """Two slices filled, then price closes above the put range's top: the build ends at two
    slices, the resting stop-limit is cancelled, and later lower closes place nothing."""
    build = buy_build(43_600.0)
    step = close(build, candle(1, 43_580.0))
    step = close(step.build, candle(2, 43_560.0), filled=SIZE.amount)
    step = close(step.build, candle(3, 43_700.0), filled=SIZE.amount)  # rallies, still inside
    assert len(step.build.slices) == 2 and step.build.ended is None
    assert not placed(step)  # a higher close: no slice

    step = close(step.build, candle(4, 43_690.0))  # lower again: slice 3 rests
    [third] = placed(step)
    away = close(step.build, candle(5, 43_750.0))  # above 43,718 before it fills

    assert away.build.ended is not None and "no chasing" in away.build.ended
    assert CancelSlice(1, third.slice) in away.commands
    assert len(away.build.slices) == 2 and away.build.pending is None
    assert kinds(away) == [CANCELLED, ENDED]
    later = close(away.build, candle(6, 43_600.0))
    assert later.commands == () and later.events == ()


def test_a_refusal_is_journaled(tmp_path: Path) -> None:
    """A refusal is written to the trade journal with the rule and its reason."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        bar = candle(1, 43_580.0)
        build = await orders.run(close(buy_build(), bar, state=account(week_pnl=-600.0)), bar.end)
        assert build.pending is None
        [line] = lines(path)
        assert line["event"] == REFUSED and line["rule"] == "C5"
        assert "weekly loss" in line["reason"] and line["time"] == bar.end.isoformat()
        assert line["trade"] == 1 and line["direction"] == "buy"
        await client.close()

    run(scenario)


def test_the_stop_is_resized_as_slices_fill(tmp_path: Path) -> None:
    """Each filled slice has its stop on the exchange at the trade's stop, sized to its fill; a
    partial fill is resized when the rest fills; every change is journaled."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        path = tmp_path / "journal.jsonl"
        orders = EntryOrders(client, path)
        build = buy_build(43_600.0)

        bar = candle(1, 43_580.0)
        build = await orders.run(close(build, bar), bar.end)
        first = client.state.entries[orders.labels[(1, 1)]]
        new = fake.trigger(first.order_ids[0])
        fake.fill(new["order_id"], 40.0, price=43_581.0)  # part of slice 1
        await until(lambda: first.protected and len(fake.stops()) == 1)
        assert fake.stops()[0]["amount"] == 40.0
        orders.journal_stops(build, bar.end + timedelta(seconds=5))  # the live loop, after a fill
        fake.fill(new["order_id"], 60.0, price=43_581.0)  # the rest
        await until(lambda: fake.stops()[0]["amount"] == 100.0)
        orders.journal_stops(build, bar.end + timedelta(seconds=6))

        bar = candle(2, 43_560.0)
        build = await orders.run(close(build, bar, filled=orders.pending_filled(build)), bar.end)
        second = client.state.entries[orders.labels[(1, 2)]]
        new = fake.trigger(second.order_ids[0])
        fake.fill(new["order_id"], 100.0, price=43_561.0)
        await until(lambda: second.protected and len(fake.stops()) == 2)

        bar = candle(3, 43_565.0)
        build = await orders.run(close(build, bar, filled=orders.pending_filled(build)), bar.end)
        assert len(build.slices) == 2 and build.filled == 200.0 and build.stop == 43_282.0
        stops = fake.stops()
        assert sum(s["amount"] for s in stops) == 200.0
        assert {s["trigger_price"] for s in stops} == {43_282.0}

        journaled = lines(path)
        stop_lines = [line for line in journaled if line["event"] == STOP]
        assert [line["amount"] for line in stop_lines] == [40.0, 100.0, 100.0]  # 40 -> 100
        assert "placed" in stop_lines[0]["reason"] and "now" in stop_lines[1]["reason"]
        assert stop_lines[-1]["protected"] == 200.0
        assert [line["slices"] for line in journaled if line["event"] == FILLED] == [1, 2]
        await client.close()

    run(scenario)


def test_no_slice_without_a_decision() -> None:
    """A build comes only from a look-to-buy or look-to-sell decision."""
    nothing = decision(44_200.0)  # between the walls
    assert nothing.action is Action.NOTHING
    with pytest.raises(ValueError, match="no slice without a decision"):
        start_build(nothing, trade=1)


def test_the_trade_stop_moves_with_a_new_low_below_the_range() -> None:
    """Below the range's bottom the lowest 30 s low is the stop: the filled slices follow it."""
    build = buy_build(43_300.0)
    step = close(build, candle(1, 43_290.0, low=43_250.0))
    assert placed(step)[0].stop == 43_250.0
    step = close(step.build, candle(2, 43_280.0, low=43_240.5), filled=SIZE.amount)
    assert MoveStops(1, (1,), 43_240.5) in step.commands
    assert placed(step)[0].stop == 43_240.5
    assert step.build.stop == 43_240.5


def test_an_unfilled_slice_lives_one_candle() -> None:
    step = close(buy_build(), candle(1, 43_580.0))
    [first] = placed(step)
    step = close(step.build, candle(2, 43_570.0))  # not filled; lower again
    assert step.commands[0] == CancelSlice(1, first.slice)
    [second] = placed(step)
    assert second.slice == 2 and step.build.slices == ()  # a new order number, no slice yet
    assert kinds(step) == [CANCELLED, SLICE]


def test_a_higher_close_places_nothing_and_journals_nothing() -> None:
    step = close(buy_build(43_600.0), candle(1, 43_610.0))
    assert step.commands == () and step.events == ()


def test_flow_confirmation_needs_the_whole_window() -> None:
    now = DECIDED + THIRTY
    short = flow_confirmation(flow(now, seconds=29), "buy", now)
    assert not short.confirmed and "29 of 30" in short.reason
    rows = flow(now)
    rows[3] = replace(rows[3], book_ok=False)
    assert not flow_confirmation(rows, "buy", now).confirmed
    pulled = flow_confirmation(flow(now, bid_added=1.0, bid_pulled=2.0), "buy", now)
    assert not pulled.confirmed and "bids pulled" in pulled.reason
    quiet = flow_confirmation(flow(now, buy=0.0, sell=0.0), "buy", now)
    assert not quiet.confirmed
    future = flow(now + timedelta(seconds=5))  # rows from after now are never read
    assert not flow_confirmation(future, "buy", now).confirmed
    assert flow_confirmation(flow(now, buy=1.0, sell=1.0), "buy", now).confirmed  # buy >= sell


def test_the_flow_thresholds_are_settings() -> None:
    now = DECIDED + THIRTY
    strict = EntrySettings(min_aggression_ratio=2.5)
    assert not flow_confirmation(flow(now, buy=2.0, sell=1.0), "buy", now, strict).confirmed
    loose = EntrySettings(max_pull_ratio=3.0)
    rows = flow(now, bid_added=1.0, bid_pulled=2.0)
    assert flow_confirmation(rows, "buy", now, loose).confirmed


def test_the_daily_target_lets_the_trade_being_built_finish() -> None:
    """C4: after +2 B a new trade is refused, but the trade being built finishes its slices."""
    target = account(day_pnl=400.0)
    first = close(buy_build(), candle(1, 43_580.0), state=target)
    assert not placed(first) and first.events[0].data["rule"] == "C4"
    step = close(buy_build(), candle(1, 43_580.0))
    building = replace(target, open_slices=1, building_trade=True)
    step = close(step.build, candle(2, 43_560.0), filled=SIZE.amount, state=building)
    assert placed(step)


def test_end_build_cancels_the_resting_slice() -> None:
    step = close(buy_build(), candle(1, 43_580.0))
    ended = end_build(step.build, "exit 1 taken", DECIDED + timedelta(minutes=1))
    assert ended.commands == (CancelSlice(1, 1),) and ended.build.ended == "exit 1 taken"
    assert end_build(ended.build, "again", DECIDED).events == ()


def test_look_ahead_is_refused() -> None:
    bar = candle(1, 43_580.0)
    with pytest.raises(ValueError, match="not closed"):
        on_close(
            buy_build(),
            bar,
            active_high=bar.close,
            active_low=bar.close,
            flow=[],
            account=account(),
            size=SIZE,
            now=bar.end - timedelta(seconds=1),
        )
    with pytest.raises(ValueError, match="before the decision"):
        close(buy_build(), candle(0, 43_580.0))


def test_an_order_client_refusal_is_journaled(tmp_path: Path) -> None:
    """A halted client sends nothing; the journal says the slice was not sent and why."""

    async def scenario() -> None:
        fake = FakeDeribit()
        client = make_client(fake)
        await client.start()
        client.state.halt("test halt")
        path = tmp_path / "journal.jsonl"
        bar = candle(1, 43_580.0)
        build = await EntryOrders(client, path).run(close(buy_build(), bar), bar.end)
        assert build.pending is None and fake.order_calls() == []
        assert [line["event"] for line in lines(path)] == [SLICE, REFUSED]
        assert "test halt" in lines(path)[-1]["reason"]
        await client.close()

    run(scenario)


# --- a rejection at the range (#122) ------------------------------------------------------------


def rejection(close: float, *, high: float, low: float) -> Decision:
    """The 5-minute decision on a candle that reached a range and closed outside it."""
    five = Candle(
        DECIDED - timedelta(minutes=5), timedelta(minutes=5), close, high, low, close, 5, 5, 10
    )
    made = decide(five, walls(), [], DECIDED)
    assert made.rule is not None and made.rule.value == "rejection"
    return made


def test_a_rejection_builds_like_a_close_inside() -> None:
    """Rejected at the call range (high 44,900, close 44,700 below 44,780): the build is a sell
    on the call range, and a higher 30 s close below the range places a slice."""
    build = start_build(rejection(44_700.0, high=44_900.0, low=44_650.0), trade=1)
    assert (build.direction, build.range_low, build.range_high) == ("sell", *CALL_RANGE)
    assert build.rejection

    bar = candle(1, 44_720.0)  # higher than 44,700, still below the range: no chasing yet
    step = close(build, bar, rows=flow(bar.end, buy=1.0, sell=2.0))
    [slice_] = placed(step)
    assert slice_.direction == "sell" and step.build.ended is None
    assert slice_.stop == CALL_RANGE[1]  # the higher of the highest high and the range's top


def test_no_chasing_from_the_range_for_a_rejected_sell() -> None:
    """A 30 s close above the call range's top (45,220) ends a rejection's build; a close far
    below the range does not."""
    build = start_build(rejection(44_700.0, high=44_900.0, low=44_650.0), trade=1)
    lower = close(build, candle(1, 44_400.0))
    assert lower.build.ended is None
    through = close(lower.build, candle(2, 45_230.0))
    assert through.build.ended is not None
    assert "above the call range's top: no chasing" in through.build.ended
    assert kinds(through) == [ENDED]


def test_no_chasing_from_the_range_for_a_rejected_buy() -> None:
    """The mirror: rejected at the put range (low 43,650, close 43,800 above 43,718); a close
    far above the range goes on, a close below the put range's bottom (43,282) ends it."""
    build = start_build(rejection(43_800.0, high=43_850.0, low=43_650.0), trade=1)
    assert (build.direction, build.range_low, build.range_high) == ("buy", *PUT_RANGE)
    higher = close(build, candle(1, 44_100.0))
    assert higher.build.ended is None
    through = close(higher.build, candle(2, 43_270.0))
    assert through.build.ended is not None
    assert "below the put range's bottom: no chasing" in through.build.ended


def test_a_close_inside_build_keeps_its_no_chasing() -> None:
    """A close-inside sell still ends on a close below the call range's bottom."""
    build = sell_build(45_000.0)
    assert not build.rejection
    away = close(build, candle(1, 44_770.0))
    assert away.build.ended is not None and "below the call range's bottom" in away.build.ended
