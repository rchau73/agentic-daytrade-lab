"""The DOM's level memory (#348): flow events kept at their price, and what the price did there
since, from the 30 s candles (`monitor/level_memory.py`)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore
from agentic_daytrade_lab.monitor.level_memory import (
    MAX_LEVELS,
    MAX_PER_LEVEL,
    LevelMemory,
    LevelMemoryReader,
    journal_events,
    level_of,
)
from agentic_daytrade_lab.monitor.schema import LevelMemoryLevel, ShadowLiveMark

INSTRUMENT = "BTC-PERPETUAL"
THIRTY_S = timedelta(seconds=30)
# 23:31 BRT on 2026-12-28 is 02:31 UTC on 2026-12-29
ABSORBED_AT = datetime(2026, 12, 29, 2, 31, 7, tzinfo=UTC)


def absorption(
    at: datetime = ABSORBED_AT, price: float = 48_700.0, mark_id: str = "A-b-1"
) -> ShadowLiveMark:
    return ShadowLiveMark(
        id=mark_id,
        mark="absorption",
        time=at,
        since=at,
        kind="support",
        price=price,
        low=price - 5,
        high=price + 5,
        direction=None,
        refills=None,
        tests=None,
        sizes=[],
        volume=1_210_000.0,
        absorbed=540_000.0,
        ratio=2.1,
        level_names=[],
        text="absorption: 1.21M USD sold into 48,700.0 in 5 s (2.1x the average), 540k absorbed",
    )


def candle(start: datetime, low: float, high: float) -> Candle:
    return Candle(start, THIRTY_S, low, high, low, high, 1000.0, 1000.0, 10)


def path(start: datetime, ranges: list[tuple[float, float]]) -> list[Candle]:
    """One 30 s candle per (low, high), from `start` on."""
    return [candle(start + i * THIRTY_S, lo, hi) for i, (lo, hi) in enumerate(ranges)]


def first_event(levels: list[LevelMemoryLevel], price: float) -> Any:
    found = [lv for lv in levels if lv.price == level_of(price)]
    assert found, f"no level at {price}"
    return found[0].events[0]


AT = (48_695.0, 48_705.0)
ABOVE = (48_790.0, 48_820.0)
BELOW = (48_600.0, 48_640.0)


def test_a_level_remembers_and_a_revisit_that_leaves_up_held() -> None:
    # Given absorption at 48,700 at 23:31 BRT and the price back at 48,700 at 23:50
    memory = LevelMemory(ABSORBED_AT - timedelta(hours=1))
    memory.on_live([absorption()])
    start = ABSORBED_AT.replace(second=30)
    away = path(start, [AT, ABOVE] + [ABOVE] * 36)  # up and away until 23:50
    back_at = away[-1].end
    assert back_at == datetime(2026, 12, 29, 2, 50, 30, tzinfo=UTC)
    candles = [*away, candle(back_at, *AT)]
    event = first_event(memory.read(back_at + THIRTY_S, candles), 48_700)
    # Then the level shows the absorption with its figures and "revisited once since", testing
    assert event.kind == "absorbed" and event.side == "support"
    assert event.text == "1.21M USD sold, 540k absorbed, 2.1x the average, bids held"
    assert event.revisit_count == 1
    assert [(r.at, r.outcome) for r in event.revisits] == [(back_at, "testing")]
    # When the price leaves up again, it held
    candles.append(candle(back_at + THIRTY_S, *ABOVE))
    event = first_event(memory.read(back_at + 2 * THIRTY_S, candles), 48_700)
    assert [r.outcome for r in event.revisits] == ["held"]
    assert event.checked_until == back_at + 2 * THIRTY_S


def test_a_revisit_that_trades_through_broke_and_the_level_turns() -> None:
    memory = LevelMemory(ABSORBED_AT)
    memory.on_live([absorption()])
    start = ABSORBED_AT.replace(second=30)
    candles = path(start, [ABOVE, AT, BELOW, BELOW, AT, BELOW])
    event = first_event(memory.read(candles[-1].end, candles), 48_700)
    # back at it, then through it: broke; from below (a resistance now) it came back and held
    assert [r.outcome for r in event.revisits] == ["broke", "held"]
    assert event.revisit_count == 2


def test_a_level_never_revisited_says_so_and_an_unread_one_has_no_check() -> None:
    memory = LevelMemory(ABSORBED_AT)
    memory.on_live([absorption()])
    # no candle after it: nothing is known, not even "not revisited"
    event = first_event(memory.read(ABSORBED_AT, []), 48_700)
    assert event.revisits == [] and event.checked_until is None
    candles = path(ABSORBED_AT.replace(second=30), [ABOVE] * 4)
    event = first_event(memory.read(candles[-1].end, candles), 48_700)
    assert event.revisits == [] and event.revisit_count == 0
    assert event.checked_until == candles[-1].end


def test_the_candle_of_the_event_and_the_ones_read_before_are_not_read_again() -> None:
    memory = LevelMemory(ABSORBED_AT)
    memory.on_live([absorption()])
    # the candle the event is in (02:31:00) touched the level: it is not a revisit
    own = candle(ABSORBED_AT.replace(second=0), *AT)
    candles = [own, *path(ABSORBED_AT.replace(second=30), [ABOVE, AT])]
    first = first_event(memory.read(candles[-1].end, candles), 48_700)
    again = first_event(memory.read(candles[-1].end, candles), 48_700)
    assert first.revisit_count == again.revisit_count == 1


def test_a_live_mark_that_goes_on_is_one_event() -> None:
    memory = LevelMemory(ABSORBED_AT)
    memory.on_live([absorption()])
    later = absorption(ABSORBED_AT + timedelta(seconds=3))
    memory.on_live([later.model_copy(update={"since": ABSORBED_AT})])
    [level] = memory.read(ABSORBED_AT + timedelta(seconds=4), [])
    assert len(level.events) == 1
    assert level.events[0].last == ABSORBED_AT + timedelta(seconds=3)


def test_an_iceberg_keeps_its_refills_and_sizes() -> None:
    memory = LevelMemory(ABSORBED_AT)
    mark = absorption().model_copy(
        update={
            "mark": "iceberg",
            "kind": "resistance",
            "refills": 3,
            "sizes": [182_000.0, 64_000.0, 171_000.0],
        }
    )
    memory.on_live([mark])
    event = first_event(memory.read(ABSORBED_AT, []), 48_700)
    assert event.kind == "iceberg" and event.side == "resistance"
    assert event.text == "asks hit and refilled 3 times: 182k -> 64k -> 171k USD"


def test_pulls_near_the_price_add_up_and_far_ones_are_not_kept() -> None:
    memory = LevelMemory(ABSORBED_AT)
    mid = 48_700.0
    memory.on_pulled(ABSORBED_AT, [(48_690.0, 6.0), (48_710.0, 5.5), (49_500.0, 50.0)], mid)
    memory.on_pulled(ABSORBED_AT + timedelta(seconds=20), [(48_690.5, 7.0)], mid)
    # a minute later at the same level: a new event
    memory.on_pulled(ABSORBED_AT + timedelta(seconds=100), [(48_691.0, 5.0)], mid)
    memory.on_pulled(ABSORBED_AT, [(48_650.0, 5.0)], None)  # no mid: no side, not kept
    levels = memory.read(ABSORBED_AT + timedelta(seconds=101), [])
    assert [lv.price for lv in levels] == [48_710.0, 48_690.0]
    bids = levels[1].events
    assert [e.text for e in bids] == [
        "5.0 BTC pulled from the bids",
        "13.0 BTC pulled from the bids (2 pulls)",
    ]
    assert all(e.kind == "pulled" and e.side == "support" and e.source == "book" for e in bids)
    assert levels[0].events[0].text == "5.5 BTC pulled from the asks"
    assert levels[0].events[0].side == "resistance"


def test_bounded_per_level_and_in_levels_and_kept_for_5_utc_days() -> None:
    memory = LevelMemory(ABSORBED_AT)
    for i in range(MAX_PER_LEVEL + 3):
        memory.on_live([absorption(ABSORBED_AT + timedelta(seconds=i), mark_id=f"a{i}")])
    [level] = memory.read(ABSORBED_AT + timedelta(seconds=10), [])
    assert len(level.events) == MAX_PER_LEVEL
    assert level.events[0].id == f"live:a{MAX_PER_LEVEL + 2}"  # the newest kept, newest first
    for i in range(MAX_LEVELS + 5):
        memory.on_live(
            [absorption(ABSORBED_AT + timedelta(minutes=1, seconds=i), 40_000.0 + 10 * i, f"x{i}")]
        )
    levels = memory.read(ABSORBED_AT + timedelta(minutes=20), [])
    assert len(levels) == MAX_LEVELS
    assert level_of(48_700.0) not in {lv.price for lv in levels}  # the oldest level went first
    # four days later (UTC) they are still kept; five days later they are gone (owner,
    # 2026-12-28: 5 days)
    assert len(memory.read(ABSORBED_AT + timedelta(days=4), [])) == MAX_LEVELS
    assert memory.read(ABSORBED_AT + timedelta(days=5), []) == []


def signal(sid: str, **over: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "event": "shadow signal",
        "shadow": True,
        "id": sid,
        "time": "2026-12-29T02:31:00.000Z",
        "status": "new",
        "kind": "support",
        "level": 48_702.5,
        "tests": 2,
        "score": 80,
        "signs": [
            {"name": "absorption", "text": "1.21M sold into the bids, 540k absorbed", "points": 20},
            {"name": "dom refill", "text": "refill 182k -> 64k -> 171k", "points": 10},
            {"name": "delta turning", "text": "sellers 96k, then buyers 41k", "points": 10},
        ],
    }
    return {**record, **over}


def test_the_journal_s_defended_levels_and_their_signs() -> None:
    events = journal_events(
        [
            signal("d1"),
            signal("d1", status="entered"),  # the same signal again: kept once
            signal("d2", setup="sweep reclaim"),  # not a level the owner keeps
            signal("d3", status="expired"),
            {"event": "shadow signal", "id": "bad"},  # unreadable: skipped
        ]
    )
    assert [(e.id, e.kind) for e in events] == [
        ("journal:d1", "defended"),
        ("journal:d1:absorption", "absorbed"),
        ("journal:d1:delta turning", "delta turned"),
    ]
    assert events[0].text == "S 48,702.5, 2 tests, score 80"
    assert events[1].text == "1.21M sold into the bids, 540k absorbed"


def write_candles(root: Path, candles: list[Candle]) -> None:
    CandleStore(root).write(INSTRUMENT, candles)


def test_the_reader_reads_the_journal_and_the_candles_once_and_then_only_what_is_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = BotJournal(tmp_path, "BTC")
    journal.write(
        datetime(2026, 12, 29, 2, 31, tzinfo=UTC),
        "shadow signal",
        **{k: v for k, v in signal("d1").items() if k not in ("event", "time")},
    )
    start = datetime(2026, 12, 29, 2, 31, tzinfo=UTC)
    first = path(start, [AT, ABOVE, ABOVE])
    write_candles(tmp_path, first)
    stores = Stores(tmp_path, "BTC", INSTRUMENT)
    reader = LevelMemoryReader(stores, journal, LevelMemory(start))
    now = first[-1].end + timedelta(seconds=1)
    data = reader.read(now)
    assert data.since == datetime(2026, 12, 25, tzinfo=UTC)  # 5 UTC days
    assert data.live_since == start and data.candles_until == first[-1].end
    [level] = data.levels
    assert [e.kind for e in level.events] == ["defended", "absorbed", "delta turned"]
    assert all(e.revisit_count == 0 for e in level.events)
    # the next read asks the store only for the candles after the last one it has
    asked: list[datetime] = []
    closed = stores.closed

    def spy(interval: timedelta, since: datetime, until: datetime) -> list[Candle]:
        asked.append(since)
        return closed(interval, since, until)

    monkeypatch.setattr(stores, "closed", spy)
    write_candles(tmp_path, [candle(first[-1].end, *AT)])
    data = reader.read(now + THIRTY_S)
    assert asked == [first[-1].end]
    assert all(e.revisit_count == 1 for e in data.levels[0].events)


def test_the_endpoint_serves_the_memory_and_none_without_a_reader(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from agentic_daytrade_lab.monitor.app import create_app
    from tests.test_monitor_trade_review import NOW, service

    with TestClient(create_app(service(tmp_path))) as client:
        body = client.get("/api/level-memory").json()
        assert body["levels"] == [] and body["live_since"] is None
        assert body["since"] == "2026-12-16T00:00:00.000Z"
    memory = LevelMemory(NOW)
    memory.on_live([absorption(NOW - timedelta(minutes=5), 98_600.0)])
    reader = LevelMemoryReader(
        Stores(tmp_path, "BTC", INSTRUMENT), BotJournal(tmp_path, "BTC"), memory
    )
    with TestClient(create_app(service(tmp_path), level_memory=reader)) as client:
        body = client.get("/api/level-memory").json()
        [level] = body["levels"]
        assert level["price"] == 98_600.0
        assert level["events"][0]["kind"] == "absorbed"
        assert level["events"][0]["checked_until"] is None
        assert body["near_bp"] == 3.0 and body["candles_until"] is None


def test_the_flow_s_mid_gives_the_pulled_levels_their_side() -> None:
    from agentic_daytrade_lab.monitor.flow import Flow
    from tests.test_monitor_flow import PRICE, parse_book, snapshot

    flow = Flow("BTC")
    assert flow.mid() is None
    flow.add_book(parse_book(snapshot()))
    assert flow.mid() == PRICE
