"""Half size on quiet days (#214, PRD v3.25 C2): weekends, NYSE holidays, 24 Dec - 1 Jan.

On a quiet day (UTC) a slice is B / 10 instead of B / 5; the limits C3-C5 stay on the full B.
The books recorder writes the factor and its reason in the day's book; the bot, the monitor and
the replay read it from there.
"""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.bot.sizing import slice_size
from agentic_daytrade_lab.config import NYSE_HOLIDAYS, Settings
from agentic_daytrade_lab.monitor.account import account_data
from agentic_daytrade_lab.monitor.books import BooksStore, books_state, quiet_days
from agentic_daytrade_lab.research.playbook_replay import (
    QUIET_DAYS,
    HourlyWalls,
    Replay,
    ReplayConfig,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.trading.constitution import (
    Allowed,
    ConstitutionConfig,
    Intent,
    Order,
    Refused,
    check_order,
    day_limits,
    slice_amount,
)
from agentic_daytrade_lab.trading.entries import (
    SLICE,
    Context,
    EntrySettings,
    PlaceSlice,
    SliceSize,
    on_close,
    on_flow,
)
from agentic_daytrade_lab.trading.quiet_days import (
    DEFAULT_YEAR_END,
    DaySize,
    QuietDays,
    SizeReason,
    YearEndWindow,
    day_size,
    quiet_reason,
)
from tests import test_books as books
from tests import test_bot as tb
from tests import test_entries as te
from tests import test_research_playbook_replay as rp

CFG = ConstitutionConfig()
QUIET = QuietDays(NYSE_HOLIDAYS)
B = 75_000.0


# --- which days are quiet -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "reason"),
    [
        (date(2026, 12, 21), None),  # Monday
        (date(2026, 12, 23), None),  # Wednesday, the day before the window
        (date(2026, 12, 19), "weekend"),  # Saturday
        (date(2026, 12, 20), "weekend"),  # Sunday
        (date(2026, 11, 26), "holiday"),  # Thanksgiving, a Thursday
        (date(2026, 12, 24), "year-end"),  # Thursday, the window's first day
        (date(2026, 12, 25), "year-end"),  # Christmas: a holiday, the window wins
        (date(2026, 12, 26), "year-end"),  # Saturday in the window
        (date(2026, 12, 31), "year-end"),
        (date(2027, 1, 1), "year-end"),  # the window's last day
        (date(2027, 1, 2), "weekend"),  # Saturday, after the window
        (date(2027, 1, 4), None),  # Monday: full size again
        (date(2027, 1, 18), "holiday"),  # Martin Luther King, Jr. Day
    ],
)
def test_the_quiet_days(day: date, reason: SizeReason | None) -> None:
    assert quiet_reason(day, QUIET) == reason
    size = day_size(day, QUIET, CFG.quiet_day_size)
    assert size == (DaySize() if reason is None else DaySize(0.5, reason))


def test_the_year_end_window_is_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().year_end_window == "12-24..01-01"
    assert YearEndWindow.parse("12-24..01-01") == DEFAULT_YEAR_END
    monkeypatch.setenv("ADL_YEAR_END_WINDOW", "12-20..1-5")
    settings = Settings()
    assert settings.year_end_window == "12-20..01-05"
    quiet = quiet_days(settings)
    assert quiet_reason(date(2026, 12, 21), quiet) == "year-end"
    assert quiet_reason(date(2027, 1, 5), quiet) == "year-end"
    assert quiet_reason(date(2027, 1, 6), quiet) is None
    # a window inside one year does not wrap
    inside = YearEndWindow.parse("07-01..07-03")
    assert inside.contains(date(2027, 7, 2)) and not inside.contains(date(2027, 12, 31))
    for bad in ("12-24", "12-24..13-01", "02-30..03-01", "Dec 24..Jan 1"):
        with pytest.raises(ValueError):
            YearEndWindow.parse(bad)
    monkeypatch.setenv("ADL_YEAR_END_WINDOW", "12-32..01-01")
    with pytest.raises(ValueError):
        Settings()


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_saturday_26_december_slices_are_7500_and_c3_is_on_the_full_b(tmp_path: Path) -> None:
    """Given Saturday 2026-12-26 and B = 75,000 USD, when a slice is placed, then its amount is
    7,500 USD and C3 is -0.5 % of 75,000."""
    saturday = date(2026, 12, 26)
    clock = books.Clock(books.at(saturday, 0, 0, 5))
    recorder = books.recorder(tmp_path, books.FakeAccount(coin=0.75), clock)  # 75,000 USD
    asyncio.run(recorder.step())
    book = BooksStore(tmp_path).read("BTC", saturday)
    assert book is not None
    assert book.b_usd == B
    assert (book.size_factor, book.size_reason) == (0.5, "year-end")
    assert book.daily_drawdown_usd == -375.0  # -0.5 % of the full 75,000
    assert book.daily_drawdown_btc == day_limits(0.75, CFG).daily_drawdown
    # the bot's inputs: B in full, the factor beside it
    now = books.at(saturday, 9)
    inputs = books_state(BooksStore(tmp_path), "BTC", now, books.reading(now, 0.75))
    assert inputs.b == B and inputs.size_factor == 0.5 and inputs.size_reason == "year-end"
    size = slice_size(inputs.b, CFG, 0.5, "year-end")
    assert size == SliceSize(7_500.0, 0.5, "year-end")
    # the top bar
    data = account_data(None, inputs, now, CFG)
    assert data.b == B and (data.size_factor, data.size_reason) == (0.5, "year-end")


def test_wednesday_23_is_full_size_and_thursday_24_half(tmp_path: Path) -> None:
    """Given Wednesday 2026-12-23, then slices are 15,000 USD; given 2026-12-24, 7,500."""
    cases = ((date(2026, 12, 23), 1.0, 15_000.0), (date(2026, 12, 24), 0.5, 7_500.0))
    for day, factor, amount in cases:
        clock = books.Clock(books.at(day, 0, 0, 5))
        asyncio.run(books.recorder(tmp_path, books.FakeAccount(coin=0.75), clock).step())
        book = BooksStore(tmp_path).read("BTC", day)
        assert book is not None and book.size_factor == factor
        assert book.size_reason == (None if factor == 1.0 else "year-end")
        assert slice_amount(B, CFG, factor) == amount


def test_a_slice_above_b_over_10_is_refused_on_a_quiet_day() -> None:
    """C2's own check: on a quiet day an order of B / 5 is above its slice."""
    state = te.account(b=B, size_factor=0.5, size_reason="weekend")
    now = te.DECIDED
    full = check_order(state, Order(Intent.ENTRY, amount=15_000.0), now, CFG)
    assert isinstance(full, Refused) and full.rule == "C2"
    assert "7,575.00" in full.detail  # 7,500 and the 1 % rounding tolerance
    assert isinstance(check_order(state, Order(Intent.ENTRY, amount=7_500.0), now, CFG), Allowed)
    assert isinstance(
        check_order(
            replace(state, size_factor=1.0), Order(Intent.ENTRY, amount=15_000.0), now, CFG
        ),
        Allowed,
    )


def test_a_trade_carried_over_00_00_keeps_its_slices_and_adds_at_the_new_size() -> None:
    """Given a trade opened Friday 23:50 with 2 slices of 15,000, when Saturday's slice 3 is
    placed, then it is 7,500.

    The entries size each slice from the context of the moment it is placed: Friday's (B / 5)
    for slices 1 and 2, Saturday's book (B / 10) for slice 3. The filled slices keep their size."""

    def context(slices: int, size: SliceSize) -> Context:
        state = te.account(
            b=B,
            open_slices=slices,
            building_trade=slices > 0,
            size_factor=size.factor,
            size_reason=size.reason,
        )
        return Context(state, size, EntrySettings())

    friday = slice_size(B, CFG)
    saturday = slice_size(B, CFG, 0.5, "weekend")
    build = te.sell_build(45_500.0)
    first = on_flow(build, flow=te.flow(te.DECIDED), context=context(0, friday), now=te.DECIDED)
    sent = [c for c in first.commands if isinstance(c, PlaceSlice)]
    bar = te.candle(1, 45_520.0)
    second = on_close(first.build, bar, flow=te.flow(bar.end), context=context(0, friday),
                      now=bar.end, pending_filled=friday.amount)  # fmt: skip
    sent += [c for c in second.commands if isinstance(c, PlaceSlice)]
    bar = te.candle(2, 45_540.0)  # past 00:00: Saturday's book
    third = on_close(second.build, bar, flow=te.flow(bar.end), context=context(1, saturday),
                     now=bar.end, pending_filled=friday.amount)  # fmt: skip
    sent += [c for c in third.commands if isinstance(c, PlaceSlice)]
    assert [(p.slice, p.amount) for p in sent] == [(1, 15_000.0), (2, 15_000.0), (3, 7_500.0)]
    assert [s.filled for s in third.build.slices] == [15_000.0, 15_000.0]
    # the journal's slice event carries the size
    [line] = [e for e in third.events if e.kind == SLICE]
    assert (line.data["size_factor"], line.data["size_reason"]) == (0.5, "weekend")
    [line] = [e for e in second.events if e.kind == SLICE]
    assert (line.data["size_factor"], line.data["size_reason"]) == (1.0, None)


def test_the_bot_sizes_from_the_day_book_across_00_00(tmp_path: Path) -> None:
    """The bot reads the factor from the book of the day it places in: Friday's full, then
    Saturday's half; a book from before #214 (no factor) is full size."""

    async def scenario() -> None:
        late = datetime(2026, 12, 18, 23, 50, tzinfo=UTC)
        world = tb.World.at_noon(tmp_path, end=late)
        half = replace(tb.book(date(2026, 12, 19)), size_factor=0.5, size_reason="weekend")
        BooksStore(tmp_path).write(half)
        bot = await world.start(late - timedelta(seconds=10))
        before = bot._context(late)
        after = bot._context(datetime(2026, 12, 19, 0, 1, tzinfo=UTC))
        assert (before.size.amount, before.size.factor, before.size.reason) == (tb.SLICE, 1.0, None)
        assert (after.size.amount, after.size.factor, after.size.reason) == (
            tb.SLICE / 2,
            0.5,
            "weekend",
        )
        assert after.account.b == tb.B  # B itself is whole: the limits are on it
        await world.client.close()  # type: ignore[union-attr]

    tb.run(scenario)


def test_the_bot_journals_half_slices_on_a_quiet_day(tmp_path: Path) -> None:
    """A trade on a quiet day: each entry order is B / 10 at most, and its slice line says so."""

    async def scenario() -> None:
        world = tb.World.at_noon(tmp_path)
        store = BooksStore(tmp_path)
        today = store.read("BTC", tb.DAY)
        assert today is not None
        store.write(replace(today, size_factor=0.5, size_reason="holiday"))
        await tb.open_trade(world)
        amounts = [p["amount"] for p in world.entry_calls()]
        assert amounts[:2] == [tb.SLICE / 2, tb.SLICE / 2]
        assert all(a <= tb.SLICE / 2 for a in amounts)
        lines = world.events("slice")
        assert lines and all(
            (x["size_factor"], x["size_reason"]) == (0.5, "holiday") for x in lines
        )
        await world.client.close()  # type: ignore[union-attr]

    tb.run(scenario)


# --- the research replay ------------------------------------------------------------------------


def replay_on(start: datetime, config: ReplayConfig | None = None) -> ReplayRun:
    """The replay test's dip into the put range (`test_research_playbook_replay.scenario`),
    played from `start`."""
    rows = rp.scenario()
    shifted = replace(rows, t=rows.t - rows.t[0] + int(start.timestamp()))
    source = HourlyWalls([rp.walls_row(start)], timedelta(hours=6))
    dvol_t = np.array([int(start.timestamp()) - 3600], dtype=np.int64)
    return Replay(rp.series_of(shifted), source, dvol_t, rp.DVOL, config).run()


def test_the_replay_honours_the_factor() -> None:
    """The same trade on Monday 14 Dec (B / 5) and Saturday 19 Dec (B / 10); the variant with
    the rule off sizes Saturday at B / 5."""
    monday = replay_on(datetime(2026, 12, 14, tzinfo=UTC))
    saturday = replay_on(datetime(2026, 12, 19, tzinfo=UTC))
    full = replay_on(datetime(2026, 12, 19, tzinfo=UTC), ReplayConfig(quiet_size=False))
    b = monday.days[0].b_usd
    assert saturday.days[0].b_usd == b  # B itself is whole
    assert (monday.days[0].size_factor, monday.days[0].size_reason) == (1.0, None)
    assert (saturday.days[0].size_factor, saturday.days[0].size_reason) == (0.5, "weekend")
    assert (full.days[0].size_factor, full.days[0].size_reason) == (1.0, None)
    assert monday.filled[0].entries[0].usd == slice_amount(b, CFG)
    assert saturday.filled[0].entries[0].usd == slice_amount(b, CFG, 0.5)
    assert full.filled[0].entries[0].usd == slice_amount(b, CFG)
    assert QUIET_DAYS == QUIET
