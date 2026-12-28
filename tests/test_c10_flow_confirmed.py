"""PRD v3.47 (decisions/2026-12-28-c10-flow-age.md): C10's flow age is the time since the
recorder last confirmed it was up to date with the exchange.

"1. The limit goes from 1 s to 1.5 s. 2. The age becomes the time since the recorder last
confirmed it is up to date with the exchange. The confirmation is written several times a
second, while the stream is connected and its messages are current. 3. A stalled stream still
goes stale within the limit (1.5 s). That covers a lost connection, the recorder behind, or a
gap in the book's sequence. A quiet market with no trades is a fresh reading, as today. 4. The
per-second rows are unchanged."

The recorder runs on a fake stream and a fake clock; its waits only yield, so the test moves
the clock and lets the ticker and the confirmation run. No network, no real waits.
"""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.cli import record_flow
from agentic_daytrade_lab.data.deribit import book_channel, to_ms
from agentic_daytrade_lab.data.flow import SECOND, confirmation
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    World,
    no_real_trading_key,
)

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
INSTRUMENT = "BTC-PERPETUAL"
LIMIT = ConstitutionConfig().max_data_age["flow"]  # C10's flow limit (1.5 s, 2026-12-28)
BEHIND = LIMIT + timedelta(milliseconds=200)  # a recorder this far behind the exchange
LAG = timedelta(milliseconds=150)  # the exchange's timestamp to our receipt: network + batching


def at(second: float) -> datetime:
    return T0 + timedelta(seconds=second)


def book(second: float, change_id: int, prev: int | None) -> tuple[str, Any]:
    """A book message as Deribit sends it; `prev` None is a snapshot."""
    data: dict[str, Any] = {
        "type": "snapshot" if prev is None else "change",
        "timestamp": to_ms(at(second)),
        "change_id": change_id,
        "bids": [["new" if prev is None else "change", 100.0, float(change_id)]],
        "asks": [["new" if prev is None else "change", 101.0, 1.0]],
    }
    if prev is not None:
        data["prev_change_id"] = prev
    return book_channel(INSTRUMENT), data


def quiet_book(first: float, last: float, change_id: int = 1) -> list[tuple[str, Any]]:
    """A snapshot, then a change every 100 ms and no trade at all: a quiet market."""
    out = [book(first, change_id, None)]
    steps = round((last - first) * 10)
    for k in range(1, steps + 1):
        out.append(book(first + k / 10, change_id + k, change_id + k - 1))
    return out


async def no_wait(_: float) -> None:
    await asyncio.sleep(0)


class Run:
    """Drives `record_flow`: each message arrives `LAG` after its exchange timestamp."""

    def __init__(self, tmp_path: Path) -> None:
        self.store = FlowStore(tmp_path)
        self.root = tmp_path
        self.now = at(0)
        self.ages: list[tuple[datetime, timedelta, timedelta]] = []  # now, C10 age, end-based

    async def settle(self) -> None:
        """Let the ticker and the confirmation run at the current clock."""
        for _ in range(10):
            await asyncio.sleep(0)

    async def deliver(
        self, messages: list[tuple[str, Any]], lag: timedelta = LAG
    ) -> AsyncGenerator[tuple[str, Any], None]:
        for channel, data in messages:
            sent = datetime.fromtimestamp(data["timestamp"] / 1000, UTC)
            self.now = max(self.now, sent + lag)
            yield channel, data
            await self.settle()
            self.sample()

    async def wait_until(self, second: float) -> None:
        """Move the clock in 10 ms steps with no message, sampling the age."""
        while self.now < at(second):
            self.now += timedelta(milliseconds=10)
            await self.settle()
            self.sample()

    def sample(self) -> None:
        age = self.store.age(INSTRUMENT, self.now)
        end = health.flow_last_end(self.root, INSTRUMENT)
        if age is not None and end is not None:
            self.ages.append((self.now, age, self.now - end))

    def age(self) -> timedelta | None:
        return self.store.age(INSTRUMENT, self.now)

    def record(self, *streams: Callable[[], AsyncGenerator[tuple[str, Any], None]]) -> None:
        calls = iter(streams)

        def stream() -> AsyncGenerator[tuple[str, Any], None]:
            return next(calls)()

        asyncio.run(
            record_flow(self.store, INSTRUMENT, stream, clock=lambda: self.now, sleep=no_wait)
        )


# --- The pure confirmation --------------------------------------------------------------------


def test_the_confirmation_is_the_newest_exchange_time_while_the_book_is_known() -> None:
    newest, end = at(3.25), at(3)
    assert confirmation(newest, end, True, at(3.4)) == newest
    assert confirmation(newest, end, False, at(3.4)) is None  # a book gap: not confirmed
    assert confirmation(None, end, True, at(3.4)) is None  # no message yet
    assert confirmation(newest, None, True, at(3.4)) is None  # no row yet
    assert confirmation(at(5.5), end, True, at(5.6)) == end + SECOND  # the ticker stopped
    assert confirmation(newest, end, True, at(3.2)) == at(3.2)  # never in the future


# --- The recorder -----------------------------------------------------------------------------


def test_a_quiet_market_stays_fresh_and_the_sawtooth_no_longer_crosses_1_s(
    tmp_path: Path,
) -> None:
    """No trade for 6 s, the book moving every 100 ms: the age stays near the network lag,
    while the old measure (now - the last row's end) climbed to ~1 s before every new row."""
    run = Run(tmp_path)

    async def quiet() -> AsyncGenerator[tuple[str, Any], None]:
        async for message in run.deliver(quiet_book(0.05, 6.05)):
            yield message

    run.record(quiet)
    rows = run.store.read_recent(INSTRUMENT)
    assert [r.trades for r in rows] == [0] * len(rows) and len(rows) >= 6  # rows unchanged
    ages = [age for _, age, _ in run.ages]
    end_ages = [end_age for _, _, end_age in run.ages]
    assert max(ages) <= timedelta(milliseconds=300)
    assert max(end_ages) >= timedelta(milliseconds=850)  # the old sawtooth, for contrast


def test_a_stalled_stream_goes_stale_within_the_limit_of_its_last_message(tmp_path: Path) -> None:
    run = Run(tmp_path)
    ages: dict[str, timedelta | None] = {}

    async def stalls() -> AsyncGenerator[tuple[str, Any], None]:
        async for message in run.deliver(quiet_book(0.05, 2.05)):
            yield message
        last = 2.05  # the connection is lost: nothing more arrives
        await run.wait_until(last + (LIMIT - timedelta(milliseconds=10)).total_seconds())
        ages["just under"] = run.age()
        await run.wait_until(last + (LIMIT + timedelta(milliseconds=20)).total_seconds())
        ages["past"] = run.age()

    run.record(stalls)
    assert ages["just under"] is not None and ages["just under"] <= LIMIT
    assert ages["past"] is not None and ages["past"] > LIMIT
    # The ticker still closed the seconds: the old measure called this stalled stream fresh.
    end = health.flow_last_end(tmp_path, INSTRUMENT)
    assert end is not None and run.now - end < LIMIT


def test_a_recorder_behind_the_exchange_is_stale(tmp_path: Path) -> None:
    """From 1.65 s the messages keep coming, but `BEHIND` after the exchange stamped them."""
    run = Run(tmp_path)
    messages = quiet_book(0.05, 4.05)
    on_time, late = messages[:16], messages[16:]

    async def behind() -> AsyncGenerator[tuple[str, Any], None]:
        async for message in run.deliver(on_time):
            yield message
        async for message in run.deliver(late, lag=BEHIND):
            yield message

    run.record(behind)
    after = [age for now, age, _ in run.ages if now >= at(1.55) + BEHIND]
    assert after and all(age > LIMIT for age in after)
    assert all(age <= LIMIT for now, age, _ in run.ages if now < at(1.55) + LIMIT)


def test_a_book_gap_is_stale_until_a_new_snapshot(tmp_path: Path) -> None:
    run = Run(tmp_path)
    ages: dict[str, timedelta | None] = {}

    async def first() -> AsyncGenerator[tuple[str, Any], None]:
        async for message in run.deliver(quiet_book(0.05, 1.55)):
            yield message
        async for message in run.deliver([book(1.65, 99, 50)]):  # changes 17 to 49 missed
            yield message

    async def second() -> AsyncGenerator[tuple[str, Any], None]:
        # The new subscription: changes still flow, but the book is unknown until a snapshot.
        async for message in run.deliver(quiet_book(1.75, 3.45, change_id=200)[1:]):
            yield message
        ages["gap"] = run.age()
        async for message in run.deliver([book(3.55, 300, None)]):
            yield message
        ages["snapshot"] = run.age()

    run.record(first, second)
    assert ages["gap"] is not None and ages["gap"] > LIMIT
    assert ages["snapshot"] is not None and ages["snapshot"] <= timedelta(milliseconds=300)


# --- The readers -------------------------------------------------------------------------------


def latest(tmp_path: Path, payload: dict[str, Any]) -> None:
    path = tmp_path / "flow" / "features" / f"instrument={INSTRUMENT}" / "latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def test_the_readers_count_from_the_confirmation_and_fall_back_to_the_end(
    tmp_path: Path,
) -> None:
    store = FlowStore(tmp_path)
    store.write_latest(INSTRUMENT, at(10), at(8.9))
    assert store.age(INSTRUMENT, at(10.5)) == timedelta(seconds=1.6)  # over the limit
    assert health.check("flow", tmp_path, INSTRUMENT, at(10.3)) == 0
    assert health.check("flow", tmp_path, INSTRUMENT, at(10.5)) == 1  # the container's check
    store.write_latest(INSTRUMENT, at(10), None)  # not confirmed yet: no age, not the end's
    assert store.age(INSTRUMENT, at(10.5)) is None
    latest(tmp_path, {"end": at(10).isoformat()})  # a file from before v3.47
    assert store.age(INSTRUMENT, at(10.5)) == timedelta(seconds=0.5)
    assert health.flow_confirmed(tmp_path, INSTRUMENT) == at(10)


def test_the_container_check_uses_c10s_flow_limit() -> None:
    assert timedelta(seconds=health.MAX_AGE_S["flow"]) == LIMIT


def test_the_bot_reads_c10_from_the_confirmation(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        start = world.candles[-1].end + timedelta(seconds=1)
        bot = await world.start(start)
        FlowStore(tmp_path).write_latest(INSTRUMENT, start, start - timedelta(seconds=2))
        assert bot.account_state(start).data_age["flow"] == timedelta(seconds=2)
        FlowStore(tmp_path).write_latest(INSTRUMENT, start, start - timedelta(milliseconds=200))
        assert bot.account_state(start).data_age["flow"] == timedelta(milliseconds=200)

    asyncio.run(scenario())


def test_no_confirmation_yet_is_no_flow_age_for_the_bot(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        start = world.candles[-1].end + timedelta(seconds=1)
        bot = await world.start(start)
        FlowStore(tmp_path).write_latest(INSTRUMENT, start, None)
        assert "flow" not in bot.account_state(start).data_age  # C10 refuses a missing age

    asyncio.run(scenario())


def test_a_file_from_before_v3_47_gives_the_bot_the_end_based_age(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        start = world.candles[-1].end + timedelta(seconds=1)
        bot = await world.start(start)
        latest(tmp_path, {"end": (start - timedelta(seconds=3)).isoformat()})
        assert bot.account_state(start).data_age["flow"] == timedelta(seconds=3)

    asyncio.run(scenario())
