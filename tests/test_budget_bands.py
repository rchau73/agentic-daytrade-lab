"""B from the DVOL margin bands; targets and drawdowns in % of B; every slice capped by the
drawdown left (#152; PRD v3.20 C1-C5, `decisions/2026-12-19-budget-from-margin-bands.md`).

One test per Gherkin scenario, named after it, with the issue's numbers; then the get_margins
fallback, the week's P&L across days, the cap on a working stop's move, and a restart reading B
and the limits back from the book. Since #168 the limits, the P&L and the cap are in BTC (B fixed
in BTC at the book's index): the scenarios keep #152's USD figures as the reference beside them.
No network: the account is `tests/test_books.FakeAccount` behind an `httpx.MockTransport`, the
exchange `tests/fake_deribit.FakeDeribit`.
"""

import asyncio
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.bot.trader import perpetual_taker_fee
from agentic_daytrade_lab.monitor.account import (
    ALLOWED_METHODS,
    KeyCanTrade,
    account_data,
)
from agentic_daytrade_lab.monitor.books import BooksRecorder, BooksStore, books_state
from agentic_daytrade_lab.trading.constitution import (
    C3_DRAWDOWN,
    AccountState,
    Allowed,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    b_in_btc,
    cap_slice,
    check_order,
    close_all_due,
    day_budget,
    day_limits,
    margin_band,
    slice_amount,
    worst_case_loss,
)
from agentic_daytrade_lab.trading.entries import (
    CANCELLED,
    REFUSED,
    SLICE,
    Build,
    CancelSlice,
    Context,
    MoveSlice,
    PlaceSlice,
    Slice,
    SliceSize,
    Step,
    on_close,
)
from tests import test_bot as tb
from tests.test_books import PRICE, Clock, FakeAccount, at, dvol, reader, reading
from tests.test_entries import DECIDED, SELLERS, candle, flow

CFG = ConstitutionConfig()
COLLATERAL = 22_979.0  # USD, 2026-12-19's simulation
RATE = 0.0309  # the initial-margin rate get_margins quoted that day
B = 74_366.0
INDEX = 45_700.0  # the index at the book (#168)
B_BTC = b_in_btc(B, INDEX)  # 1.62726477 BTC
ROOM = 0.00813632  # -0.5 % of B_btc: the daily drawdown in BTC (371.83 USD at 45,700)
FULL = 14_870.0  # B / 5, rounded down to the 10 USD contract
FILL = 45_806.0  # the sell's first two slices
STOP = 46_230.0  # its one stop
FRIDAY = date(2026, 12, 18)
SATURDAY = date(2026, 12, 19)
MONDAY = date(2026, 12, 21)
TUESDAY = date(2026, 12, 22)
WEDNESDAY = date(2026, 12, 23)
FRESH = {
    "candles_30s": timedelta(seconds=1),
    "walls": timedelta(seconds=30),
    "flow": timedelta(milliseconds=500),
}


def state(**changes: object) -> AccountState:
    base = AccountState(
        b=B, b_btc=B_BTC, day_pnl_btc=0.0, week_pnl_btc=0.0, open_slices=0, data_age=FRESH
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def sell_build(filled: int = 2, pending: Slice | None = None) -> Build:
    """A sell at a call range (45,700-46,100: zone 45,500-46,100), its stop at 46,230, with
    `filled` slices of 14,870 USD filled at 45,806."""
    slices = tuple(
        Slice(n, FILL, FILL - 2, STOP, FULL, DECIDED, filled=FULL, price=FILL)
        for n in range(1, filled + 1)
    )
    return Build(
        trade=1,
        direction="sell",
        decided_at=DECIDED,
        range_low=45_700.0,
        range_high=46_100.0,
        last_close=None,
        slices=slices,
        pending=pending,
        stop=STOP,
        orders=filled + (pending is not None),
        gate=True,
        fixed_stop=STOP,
    )


def close_at(build: Build, price: float, account: AccountState | None = None) -> Step:
    """`on_close` at the next 30 s close, sellers in the flow, B = 74,366."""
    bar = candle(1, price)
    account = account or state(open_slices=len(build.slices), building_trade=True)
    context = Context(account, SliceSize(FULL), constitution=CFG)
    return on_close(build, bar, flow=flow(bar.end, **SELLERS), context=context, now=bar.end)


def recorder(
    store: BooksStore, fake: FakeAccount, clock: Clock, closes: list[float]
) -> BooksRecorder:
    return BooksRecorder(store, "BTC", reader(fake, clock), dvol(closes), clock=clock)


def book_on(store: BooksStore, day: date, collateral: float, dvol_close: float) -> None:
    """The day's book as the recorder writes it at 00:00 UTC, at RATE, from a DVOL close."""
    fake = FakeAccount(coin=collateral / PRICE, rate=RATE)
    asyncio.run(recorder(store, fake, Clock(at(day, 0, 0, 5)), [dvol_close]).step())


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_b_from_the_band(tmp_path: Path) -> None:
    """Scenario: B from the band. Given collateral 22,979 USD, DVOL 65.6 and an initial-margin
    rate of 3.09 %, then the band is 10 % and B is 74,366 USD (± rounding), a slice 14,873 USD
    rounded down to 14,870."""
    assert margin_band(65.6, CFG) == 0.10
    assert day_budget(0.10, COLLATERAL, RATE) == B  # 74,365.69, to the dollar
    assert pytest.approx(14_873.2) == B / 5
    assert slice_amount(B, CFG) == FULL
    # the books recorder, at 00:00 UTC: the rate from get_margins, all of it in the book
    store = BooksStore(tmp_path)
    fake = FakeAccount(coin=COLLATERAL / PRICE, rate=RATE)
    clock = Clock(at(SATURDAY, 0, 0, 5))
    asyncio.run(recorder(store, fake, clock, [70.2, 65.6]).step())
    written = store.read("BTC", SATURDAY)
    assert written is not None
    assert written.dvol == 65.6 and written.margin_band_pct == 0.10
    assert written.im_rate == pytest.approx(RATE) and written.im_rate_source == "get_margins"
    assert written.day_start_balance == pytest.approx(COLLATERAL) and written.b_usd == B
    methods = [json.loads(r.content)["method"] for r in fake.requests]
    assert "private/get_margins" in methods
    margins = next(json.loads(r.content) for r in fake.requests if b"get_margins" in r.content)
    assert margins["params"] == {
        "instrument_name": "BTC-PERPETUAL",
        "amount": CFG.im_reference_usd,
        "price": PRICE,
    }


@pytest.mark.parametrize(
    ("dvol_close", "band"), [(45.0, 0.05), (45.01, 0.10), (70.0, 0.10), (70.01, 0.15)]
)
def test_the_bands_edges(dvol_close: float, band: float) -> None:
    """Scenario: the bands' edges. Then DVOL 45.0 → 5 %, 45.01 → 10 %, 70.0 → 10 %,
    70.01 → 15 %."""
    assert margin_band(dvol_close, CFG) == band


def test_the_limits() -> None:
    """Scenario: the limits. Given B = 74,366, then the daily target is +743.66, the daily
    drawdown -371.83, the weekly goal +2,230.98 and the weekly drawdown -1,115.49 (USD, the
    reference since #168); in BTC at the index 45,700 the same shares of B_btc."""
    limits = day_limits(B, CFG, places=2)
    assert limits.daily_target == 743.66
    assert limits.daily_drawdown == -371.83
    assert limits.weekly_goal == 2_230.98
    assert limits.weekly_drawdown == -1_115.49
    in_btc = day_limits(B_BTC, CFG)
    assert in_btc.daily_target == 0.01627265 and in_btc.daily_drawdown == -ROOM
    assert in_btc.weekly_goal == 0.04881794 and in_btc.weekly_drawdown == -0.02440897


def test_the_cap_shrinks_a_slice() -> None:
    """Scenario: the cap shrinks a slice. Given a sell with 2 slices of 14,870 filled at 45,806
    and the stop at 46,230, the day's P&L 0, when slice 3 would fill at 45,900, then the slice
    is made smaller so that the loss of the whole trade at the stop (fees and one tick
    included) is ≤ the daily drawdown: in BTC since #168, 0.00813632 BTC."""
    filled = [Leg(FULL, FILL), Leg(FULL, FILL)]
    cap = cap_slice(state(open_slices=2), filled, Leg(FULL, 45_900.0), STOP, CFG)
    assert cap.room == ROOM
    assert cap.capped and 0 < cap.amount < FULL
    assert cap.amount == 10_440.0
    assert worst_case_loss(filled, Leg(cap.amount, 45_900.0), STOP, CFG) <= ROOM
    one_more = Leg(cap.amount + CFG.contract_usd, 45_900.0)
    assert worst_case_loss(filled, one_more, STOP, CFG) > ROOM  # the largest that fits
    # through the entries: a stop-limit of 10,440 USD, journaled as capped
    step = close_at(sell_build(), 45_900.0)
    [place] = [c for c in step.commands if isinstance(c, PlaceSlice)]
    assert (place.amount, place.trigger, place.stop) == (10_440.0, 45_900.0, STOP)
    [event] = [e for e in step.events if e.kind == SLICE]
    assert "capped by the drawdown left: room 0.00813632 BTC, needs 0.00892214 BTC" in (
        event.reason
    )
    assert event.data["capped"] is True and event.data["amount"] == 10_440.0
    assert event.data["room"] == ROOM and event.data["needs"] == 0.00892214


def test_the_cap_refuses_a_slice() -> None:
    """Scenario: the cap refuses a slice. Given the drawdown left is already used by the filled
    slices, then no slice is placed and the journal says "capped by the drawdown left"."""
    build = sell_build(filled=3)  # 3 x 14,870 at the stop: 0.00942498 BTC > 0.00813632
    assert worst_case_loss([Leg(FULL, FILL)] * 3, None, STOP, CFG) > ROOM
    step = close_at(build, 45_900.0)
    assert not [c for c in step.commands if isinstance(c, PlaceSlice)]
    [refused] = [e for e in step.events if e.kind == REFUSED]
    assert refused.data["rule"] == "C2"
    assert refused.data["detail"] == (
        "capped by the drawdown left: room 0.00813632 BTC, needs 0.01206380 BTC"
    )
    assert "capped by the drawdown left" in refused.reason
    assert step.build.last_close is None  # this close is used up; the next one tries again


def test_the_daily_drawdown_is_hit(tmp_path: Path) -> None:
    """Scenario: the daily drawdown is hit. Given the day's realized plus open P&L reaches
    -0.5 % of B (in BTC since #168: the books at the fake's index 100,000, B_btc 0.74366, the
    drawdown -0.0037183 BTC, 371.83 USD), then the bot goes flat and places no entry until
    00:00 UTC."""
    store = BooksStore(tmp_path)
    book_on(store, FRIDAY, COLLATERAL, 65.6)
    now = at(FRIDAY, 15)
    inputs = books_state(store, "BTC", now, reading(now, (COLLATERAL - 371.83) / PRICE))
    assert inputs.b == B and inputs.b_btc == 0.74366 and inputs.day_pnl_btc == -0.0037183
    assert inputs.limits is not None and inputs.limits.daily_drawdown == -0.0037183
    hit = state(
        b_btc=inputs.b_btc, day_pnl_btc=inputs.day_pnl_btc,
        week_pnl_btc=inputs.week_pnl_btc or 0.0, limits=inputs.limits,
    )  # fmt: skip
    assert close_all_due(hit, now, CFG) == C3_DRAWDOWN  # flat
    entry = Order(Intent.ENTRY, amount=FULL)
    for later in (now, at(FRIDAY, 23, 59, 59)):  # no entry for the rest of the day
        refused = check_order(hit, entry, later, CFG)
        assert isinstance(refused, Refused) and refused.rule == "C3"
    assert check_order(replace(hit, day_pnl_btc=-0.00371829), entry, now, CFG) == Allowed()
    # 00:00 UTC: Saturday's book, the day's P&L from 0 again
    book_on(store, SATURDAY, COLLATERAL - 371.83, 65.6)
    midnight = at(SATURDAY, 0, 0, 6)
    inputs = books_state(store, "BTC", midnight, reading(midnight, (COLLATERAL - 371.83) / PRICE))
    fresh = state(
        b=inputs.b or 0.0, b_btc=inputs.b_btc or 0.0, day_pnl_btc=inputs.day_pnl_btc or 0.0,
        limits=inputs.limits,
    )  # fmt: skip
    assert inputs.day_pnl_btc == 0.0 and inputs.b == 73_162.0  # B from the new collateral
    entry = Order(Intent.ENTRY, amount=slice_amount(fresh.b, CFG))
    assert check_order(fresh, entry, midnight, CFG) == Allowed()


# --- the rest of the issue ----------------------------------------------------------------------


def test_get_margins_failing_uses_the_last_recorded_rate_and_marks_the_book(
    tmp_path: Path,
) -> None:
    store = BooksStore(tmp_path)
    book_on(store, FRIDAY, COLLATERAL, 65.6)  # the rate of 3.09 % recorded on Friday
    fake = FakeAccount(coin=COLLATERAL / PRICE, rate=0.05, margins_fail=True)
    clock = Clock(at(SATURDAY, 0, 0, 5))
    asyncio.run(recorder(store, fake, clock, [65.6]).step())
    saturday = store.read("BTC", SATURDAY)
    assert saturday is not None
    assert saturday.im_rate == pytest.approx(RATE) and saturday.b_usd == B
    assert saturday.im_rate_source == "last book 2026-12-18 (get_margins failed)"
    now = at(SATURDAY, 9)
    inputs = books_state(store, "BTC", now, reading(now, COLLATERAL / PRICE))
    data = account_data(None, inputs, now, CFG)
    assert data.b == B
    assert "B sized with the initial-margin rate 3.09% of the last book 2026-12-18 " in (
        " ".join(data.flags)
    )


def test_get_margins_failing_with_no_earlier_rate_writes_no_book_and_retries(
    tmp_path: Path,
) -> None:
    store = BooksStore(tmp_path)
    fake = FakeAccount(coin=COLLATERAL / PRICE, rate=RATE, margins_fail=True)
    clock = Clock(at(SATURDAY, 0, 0, 5))
    books = recorder(store, fake, clock, [65.6])
    asyncio.run(books.step())
    assert store.read("BTC", SATURDAY) is None  # no rate, no B: no made-up book
    fake.margins_fail = False
    clock.now = at(SATURDAY, 0, 1, 5)
    asyncio.run(books.step())
    written = store.read("BTC", SATURDAY)
    assert written is not None and written.b_usd == B and not written.late


def test_the_reader_may_call_get_margins_and_stays_read_only() -> None:
    assert "private/get_margins" in ALLOWED_METHODS
    fake = FakeAccount(scope="account:read trade:read_write")  # a key that can trade
    clock = Clock(at(SATURDAY))
    with pytest.raises(KeyCanTrade):
        asyncio.run(reader(fake, clock).margin_rate(10_000.0))
    assert [json.loads(r.content)["method"] for r in fake.requests] == ["public/auth"]
    rate = asyncio.run(reader(FakeAccount(rate=RATE), clock).margin_rate(10_000.0))
    assert rate == pytest.approx(RATE)  # the larger of the buy and the sell margins


def test_the_weeks_pnl_across_days(tmp_path: Path) -> None:
    """The week's P&L is the sum of its days in BTC (#168; each day from its own book), and its
    limit is the current day's B: Monday at the 15 % band, Wednesday at the 5 % band. The books
    at the fake's index 100,000: 0.00479 BTC is 479 USD."""
    store = BooksStore(tmp_path)
    book_on(store, MONDAY, 22_979.0, 75.0)  # B 111,549: weekly drawdown -0.01673235 BTC
    book_on(store, TUESDAY, 22_500.0, 60.0)  # Monday lost 0.00479
    book_on(store, WEDNESDAY, 22_000.0, 40.0)  # Tuesday lost 0.005; B 35,599
    now = at(WEDNESDAY, 12)
    inputs = books_state(store, "BTC", now, reading(now, 21_980.0 / PRICE))  # Wednesday -0.0002
    days = [-0.00479, -0.005, -0.0002]
    assert inputs.day_pnl_btc == pytest.approx(-0.0002)
    assert inputs.week_pnl_btc == pytest.approx(sum(days))  # -0.00999
    wednesday = store.read("BTC", WEDNESDAY)
    assert wednesday is not None and wednesday.b_usd == 35_599.0 and wednesday.b_btc == 0.35599
    assert inputs.b == 35_599.0 and inputs.limits == wednesday.limits
    assert wednesday.weekly_drawdown_usd == -533.99
    assert wednesday.weekly_drawdown_btc == -0.00533985
    week = state(
        b=inputs.b, b_btc=inputs.b_btc, day_pnl_btc=inputs.day_pnl_btc or 0.0,
        week_pnl_btc=inputs.week_pnl_btc or 0.0, limits=inputs.limits,
    )  # fmt: skip
    refused = check_order(week, Order(Intent.ENTRY, amount=7_110.0), now, CFG)
    # -0.00999 is past -1.5 % of Wednesday's B_btc, though not of Monday's (-0.01673235)
    assert isinstance(refused, Refused) and refused.rule == "C5"
    assert "no entries until Monday 00:00 UTC" in refused.detail
    data = account_data(None, inputs, now, CFG)
    assert data.week_pnl_btc == pytest.approx(-0.00999)
    assert data.week_limit_btc == -0.00533985


def test_the_cap_is_rechecked_when_a_working_stop_moves() -> None:
    working = Slice(3, 45_900.0, 45_898.0, STOP, 10_440.0, DECIDED)
    build = sell_build(pending=working)
    # closer to the stop: the 10,440 still fit, the stop-limit moves
    step = close_at(build, 45_950.0)
    assert [type(c) for c in step.commands] == [MoveSlice]
    # farther from it: 10,440 no longer fit; cancelled, and a smaller slice placed in its place
    step = close_at(build, 45_850.0)
    cancel, place = step.commands
    assert cancel == CancelSlice(1, 3)
    assert isinstance(place, PlaceSlice) and (place.slice, place.amount) == (4, 9_200.0)
    [cancelled] = [e for e in step.events if e.kind == CANCELLED]
    assert "capped by the drawdown left" in cancelled.reason
    # the day turned against it meanwhile (-0.002 BTC): nothing fits, the working stop goes
    losing = state(day_pnl_btc=-0.002, open_slices=2, building_trade=True)
    step = close_at(build, 45_950.0, losing)
    assert step.commands == (CancelSlice(1, 3),) and step.build.pending is None
    assert [e.kind for e in step.events][-2:] == [CANCELLED, REFUSED]


def test_a_restart_reads_b_and_the_limits_back_from_the_book(tmp_path: Path) -> None:
    """The bot's B and limits are the book's as written, through a restart, even when the
    constitution's percentages have changed since."""

    async def scenario() -> None:
        world = tb.World.at_noon(tmp_path)
        written = tb.book(tb.DAY, b=B)
        store = BooksStore(tmp_path)
        store.write(written)
        bot = await world.start(tb.NOON - timedelta(seconds=10))
        first = bot.account_state(tb.NOON)
        assert first.b == B and first.limits == written.limits
        assert first.b_btc == written.b_btc == b_in_btc(B, 44_000.0)  # the fake's index
        assert first.limits is not None
        assert first.limits.daily_drawdown == written.daily_drawdown_btc == -0.00845068
        assert world.client is not None
        await world.client.close()
        # a restart under a config with other percentages: the day stays as the book says
        world.client = world.new_client()
        other = ConstitutionConfig(daily_drawdown_pct=0.01, daily_target_pct=0.02)
        again = tb.Bot(
            world.client,
            tb.Stores(tmp_path, "BTC", tb.INSTRUMENT),
            tb.BotJournal(tmp_path, "BTC"),
            tb.Control(tmp_path, "BTC"),
            constitution=other,
        )
        world.fake.now_ms = tb.ms(tb.NOON)
        await again.start(tb.NOON)
        after = again.account_state(tb.NOON + timedelta(seconds=1))
        assert after.b == B and after.limits == written.limits
        context = again._context(tb.NOON + timedelta(seconds=1))
        assert context.size.amount == FULL
        await world.client.close()

    tb.run(scenario)


def test_the_bot_reads_the_exchanges_taker_fee() -> None:
    summary = {
        "fees": [
            {"instrument_type": "future", "taker_fee": 0.0005},
            {"instrument_type": "perpetual", "taker_fee": 0.00045, "maker_fee": -0.0001},
        ]
    }
    assert perpetual_taker_fee(summary) == 0.00045
    assert perpetual_taker_fee({}) is None  # the cap then uses the constitution's 0.05 %
    assert perpetual_taker_fee({"fees": [{"instrument_type": "perpetual"}]}) is None
    assert CFG.taker_fee == 0.0005


def test_an_old_book_sizes_nothing(tmp_path: Path) -> None:
    """A book from before #152 (B = 20 % of the balance in margin) has no B under the bands: no
    slice that day, and the bar says why."""
    store = BooksStore(tmp_path)
    old = replace(
        tb.book(FRIDAY), b_usd=None, daily_target_usd=None, daily_drawdown_usd=None,
        weekly_goal_usd=None, weekly_drawdown_usd=None, margin_band_pct=None, im_rate=None,
        band_pct=0.20, b=200.0, index_usd=None, day_start_equity_btc=None, b_btc=None,
        daily_target_btc=None, daily_drawdown_btc=None, weekly_goal_btc=None,
        weekly_drawdown_btc=None,
    )  # fmt: skip
    store.write(old)
    now = at(FRIDAY, 9)
    inputs = books_state(store, "BTC", now, reading(now, 0.01))
    assert inputs.b is None and inputs.limits is None
    assert any("before the margin bands (#152)" in m for m in inputs.missing or ())
    refused = check_order(state(b=0.0), Order(Intent.ENTRY, amount=10.0), now, CFG)
    assert isinstance(refused, Refused) and refused.rule == "C1"
