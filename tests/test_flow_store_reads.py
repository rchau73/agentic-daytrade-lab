"""The flow parts the bot's loop reads: only the few that can hold a window, never the whole day.

On 26/12 the shadow runner's fallback (`_stored_flow` -> `FlowStore.read_features`) scanned every
feature part of every day with DuckDB at each 30 s close that `recent.parquet` no longer
covered: about a second and four cores per close. Once the loop fell more than two minutes
behind, every close took that path and it never caught up. These tests pin the bound and that
the rows read are the same as a scan of every part.
"""

import os
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.flow import FLOW_SCHEMA, FlowRow, row_from_dict
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.shadow.runner import replay, shadow_lines
from agentic_daytrade_lab.shadow.settings import FixedDefended
from tests.fake_deribit import INSTRUMENT
from tests.test_shadow import T0, World, row, support_tested_twice

MINUTE = timedelta(minutes=1)


class Reads:
    """Counts the feature parts opened: their data (`atomic.read_parquet`) and their footer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.data: Counter[str] = Counter()
        self.footers: Counter[str] = Counter()
        read_parquet: Callable[..., Any] = atomic.read_parquet
        read_metadata: Callable[..., Any] = pq.read_metadata

        def counted_read(path: Path, *args: Any, **kwargs: Any) -> Any:
            if path.name.startswith("part-"):
                self.data[path.name] += 1
            return read_parquet(path, *args, **kwargs)

        def counted_footer(source: Any, *args: Any, **kwargs: Any) -> Any:
            self.footers[Path(getattr(source, "name", str(source))).name] += 1
            return read_metadata(source, *args, **kwargs)

        monkeypatch.setattr(atomic, "read_parquet", counted_read)
        monkeypatch.setattr(pq, "read_metadata", counted_footer)

    def reset(self) -> None:
        self.data.clear()
        self.footers.clear()


def write_minutes(store: FlowStore, first: datetime, minutes: int) -> None:
    """One part per minute (as the recorder flushes), 60 one-second rows each."""
    for m in range(minutes):
        start = first + m * MINUTE
        store.write_features(INSTRUMENT, [row(start + timedelta(seconds=s)) for s in range(60)])


def scan_every_part(root: Path, start: datetime, end: datetime) -> list[FlowRow]:
    """What `read_features` returned before: DuckDB over every part of every day."""
    pattern = root / "flow" / "features" / f"instrument={INSTRUMENT}" / "date=*" / "*.parquet"
    with duckdb.connect() as db:
        found = db.execute(
            f"SELECT {', '.join(FLOW_SCHEMA.names)} FROM read_parquet($path, "
            "hive_partitioning = false) WHERE time >= $start AND time < $end ORDER BY time",
            {"path": str(pattern), "start": start, "end": end},
        ).fetchall()
    out = []
    for values in found:
        raw = dict(zip(FLOW_SCHEMA.names, values, strict=True))
        raw["time"] = raw["time"].astimezone(UTC)
        out.append(row_from_dict(raw))
    return out


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="root reads mode 000 files")
@pytest.mark.parametrize("parts", [10, 300])
def test_a_30s_read_opens_a_bounded_number_of_parts_however_long_the_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, parts: int
) -> None:
    store = FlowStore(tmp_path)
    day_start = datetime(2026, 12, 26, tzinfo=UTC)
    write_minutes(store, day_start - 30 * MINUTE, 30)  # yesterday's last half hour
    write_minutes(store, day_start, parts)
    reads = Reads(monkeypatch)
    now = day_start + parts * MINUTE
    store.read_features(INSTRUMENT, now - timedelta(seconds=30), now)  # learns today's parts
    assert sum(reads.footers.values()) == parts  # each footer once; yesterday's never opened

    # Any reader that opens an earlier part now fails: a scan of the day (or of every day)
    # cannot pass, whatever it reads them with.
    folder = tmp_path / "flow" / "features" / f"instrument={INSTRUMENT}"
    for old in folder.glob("date=*/part-*.parquet"):
        old.chmod(0)
    write_minutes(store, now, 2)  # the recorder flushes two more minutes
    reads.reset()
    end = now + timedelta(seconds=90)
    rows = store.read_features(INSTRUMENT, end - timedelta(seconds=30), end)
    assert [r.time for r in rows] == [end - timedelta(seconds=30 - s) for s in range(30)]
    assert sum(reads.footers.values()) == 2  # only the new parts
    assert sum(reads.data.values()) == 1  # only the part that holds the window


def test_the_rows_are_those_of_a_scan_of_every_part(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    midnight = datetime(2026, 12, 26, tzinfo=UTC)
    write_minutes(store, midnight - 5 * MINUTE, 10)
    store.write_features(INSTRUMENT, [row(midnight + 20 * MINUTE)])  # a lone row after a gap
    windows = [
        (midnight - timedelta(seconds=15), midnight + timedelta(seconds=15)),  # across midnight
        (midnight + timedelta(seconds=45), midnight + timedelta(seconds=75)),  # across two parts
        (midnight - timedelta(hours=1), midnight + timedelta(hours=1)),  # every row
        (midnight + 6 * MINUTE, midnight + 7 * MINUTE),  # the gap: nothing
        (midnight + 20 * MINUTE, midnight + 20 * MINUTE),  # an empty window
        (midnight + timedelta(days=3), midnight + timedelta(days=3, seconds=30)),  # no such day
    ]
    for start, end in windows:
        assert store.read_features(INSTRUMENT, start, end) == scan_every_part(tmp_path, start, end)


@pytest.mark.parametrize("earlier_parts", [5, 200])
def test_the_shadow_reading_the_parts_reads_each_close_s_part_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, earlier_parts: int
) -> None:
    """No `recent.parquet`: every close falls back to the day's parts (a runner behind by more
    than two minutes). Each close reads at most the two parts its 30 s can span, each footer is
    read once, and the journal is the one the flow given in memory writes."""
    market, flow = support_tested_twice()
    expected = World(tmp_path / "memory", market, flow)
    expected.replay()

    world = World(tmp_path / "stored", market, flow)
    store = FlowStore(world.root)
    write_minutes(store, T0 - earlier_parts * MINUTE, earlier_parts)  # the day so far
    by_minute: dict[datetime, list[FlowRow]] = {}
    for r in flow:
        by_minute.setdefault(r.time.replace(second=0), []).append(r)
    for rows in by_minute.values():
        store.write_features(INSTRUMENT, rows)
    reads = Reads(monkeypatch)
    journal = BotJournal(world.root, "BTC")
    stores = Stores(world.root, "BTC", INSTRUMENT)
    replay(stores, journal, FixedDefended(), market[0].start, market[-1].end)

    closes = len(market)
    assert sum(reads.data.values()) <= 2 * closes
    assert max(reads.footers.values()) == 1  # a part's footer is read once, then remembered
    got = shadow_lines(journal, T0.date())
    assert got and got == shadow_lines(expected.journal, T0.date())
