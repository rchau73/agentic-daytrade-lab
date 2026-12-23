"""#249: the stable walls recorded in shadow beside today's walls.

The recorder feeds the `strong` and `safe` rankers every strike of the chain each minute and
writes `stable_<set>_<side>_walls`; every reader of the walls store keeps working with files
written before (no such columns); the bot keeps reading today's `call_walls`/`put_walls`.
"""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.cli import record_walls
from agentic_daytrade_lab.data.gexlevels import StrikeRow, walls
from agentic_daytrade_lab.data.retention import walls_at_close
from agentic_daytrade_lab.data.stable_walls import SAFE, SHADOW_RULES, STRONG, StableShadow
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE
from agentic_daytrade_lab.data.walls import (
    RANKED_KEYS,
    WALL_SCHEMA,
    RankedWall,
    StableWalls,
    WallRow,
    snapshot,
    with_ranges,
)
from agentic_daytrade_lab.research.stable_walls_study import read_live_walls
from tests.test_walls import NOW, fake_get

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
SPOT = 45_000.0
WIDTHS = (0.20, 0.25)  # call, put
STABLE_COLUMNS = [k for k in RANKED_KEYS if k.startswith("stable_")]
SRC = Path(__file__).parent.parent / "src" / "agentic_daytrade_lab"


def without_stable(row: WallRow) -> WallRow:
    """The row as written before #249 (or with no rankers): no stable walls."""
    return replace(
        row,
        stable_strong_call_walls=[],
        stable_strong_put_walls=[],
        stable_safe_call_walls=[],
        stable_safe_put_walls=[],
    )


def minute(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def chain(calls: dict[float, float], puts: dict[float, float] | None = None) -> list[StrikeRow]:
    """Strikes with these call (above the price) and put (below) GEX; OI 100 BTC each."""
    puts = puts if puts is not None else {44_000.0: 80.0, 43_000.0: 40.0}
    return [StrikeRow(k, 100.0, 0.0, g, gex_call=g, gex_put=0.0) for k, g in calls.items()] + [
        StrikeRow(k, 0.0, 100.0, -g, gex_call=0.0, gex_put=g) for k, g in puts.items()
    ]


def step(
    shadow: StableShadow,
    i: int,
    strikes: list[StrikeRow],
    spot: float = SPOT,
    expiry: datetime = EXPIRY,
) -> tuple[list[RankedWall], dict[str, StableWalls]]:
    """One minute: today's call walls, and the shadow's sets."""
    ranked = walls(strikes, spot)
    today = (with_ranges(ranked.call, WIDTHS[0]), with_ranges(ranked.put, WIDTHS[1]))
    return today[0], shadow.update(minute(i), expiry, spot, strikes, today, WIDTHS)


FIRST = {46_000.0: 100.0, 47_000.0: 50.0, 48_000.0: 40.0, 49_000.0: 30.0, 50_000.0: 20.0}
# 47,000 takes the lead by 50 %, and 48-50,000 grow past 46,000: it drops to 5th, out of the top 3
LATER = {46_000.0: 100.0, 47_000.0: 150.0, 48_000.0: 120.0, 49_000.0: 110.0, 50_000.0: 105.0}


# --------------------------------------------------------------------------- the rules


def test_the_two_rules_are_the_studys() -> None:
    assert set(SHADOW_RULES) == {"strong", "safe"}
    assert (STRONG.cross_buffer_pct, STRONG.hysteresis_pct, STRONG.min_hold_min) == (0.25, 20, 5)
    assert (SAFE.cross_buffer_pct, SAFE.hysteresis_pct, SAFE.min_hold_min) == (0.25, 0, 3)


def test_the_first_minute_takes_the_leader_at_once() -> None:
    today, sets = step(StableShadow(), 0, chain(FIRST))
    for name in ("strong", "safe"):
        assert sets[name].call == today  # the same walls, the same ranges
        assert [w.strike for w in sets[name].put] == [44_000.0, 43_000.0]


def test_every_strike_competes_and_the_holder_keeps_its_chain_numbers() -> None:
    """The holder dropped out of today's top three: the shadow keeps it as rank 1 until the
    challenger has led long enough, with its GEX and OI from the chain and today's width."""
    shadow = StableShadow()
    step(shadow, 0, chain(FIRST))
    held: dict[str, list[float]] = {"strong": [], "safe": []}
    for i in range(1, 7):
        today, sets = step(shadow, i, chain(LATER))
        assert 46_000.0 not in [w.strike for w in today]
        for name in held:
            held[name].append(sets[name].call[0].strike)
            if sets[name].call[0].strike == 46_000.0:
                first = sets[name].call[0]
                assert (first.rank, first.gex, first.oi) == (1, 100.0, 100.0)
                assert first.low == pytest.approx(46_000 * (1 - 0.002))
                assert [w.strike for w in sets[name].call] == [46_000.0, 47_000.0, 48_000.0]
    assert held["safe"] == [46_000.0] * 2 + [47_000.0] * 4  # held 3: the lead's 3rd minute
    assert held["strong"] == [46_000.0] * 4 + [47_000.0] * 2  # held 5: the lead's 5th minute


def test_a_near_tie_does_not_move_the_strong_walls() -> None:
    shadow = StableShadow()
    step(shadow, 0, chain({46_000.0: 100.0, 47_000.0: 94.0}))
    for i in range(1, 30):
        tie = {46_000.0: 100.0, 47_000.0: 94.0} if i % 2 else {46_000.0: 94.0, 47_000.0: 100.0}
        _, sets = step(shadow, i, chain(tie))
        assert sets["strong"].call[0].strike == 46_000.0


def test_the_crossing_buffer_keeps_a_wall_the_price_just_crossed() -> None:
    shadow = StableShadow()
    step(shadow, 0, chain(FIRST))
    today, sets = step(shadow, 1, chain(FIRST), spot=46_050.0)  # 0.11 % past 46,000
    assert today[0].strike == 47_000.0
    assert sets["strong"].call[0].strike == 46_000.0
    assert sets["safe"].call[0].strike == 46_000.0


def test_the_expiry_roll_resets_the_rankers() -> None:
    shadow = StableShadow()
    step(shadow, 0, chain(FIRST))
    _, sets = step(shadow, 1, chain(LATER), expiry=EXPIRY + timedelta(days=1))
    assert sets["strong"].call[0].strike == 47_000.0  # the new chain's leader, at once
    assert sets["safe"].call[0].strike == 47_000.0


def test_a_restart_starts_fresh_and_takes_the_leader() -> None:
    running = StableShadow()
    step(running, 0, chain(FIRST))
    _, kept = step(running, 1, chain(LATER))
    _, fresh = step(StableShadow(), 1, chain(LATER))  # the recorder restarted
    assert kept["strong"].call[0].strike == 46_000.0
    assert fresh["strong"].call[0].strike == 47_000.0


def test_a_side_with_no_wall_is_empty() -> None:
    _, sets = step(StableShadow(), 0, chain(FIRST, puts={}))
    assert sets["strong"].put == [] and sets["safe"].put == []


# --------------------------------------------------------------------------- the recorder


def test_the_snapshot_without_rankers_has_empty_stable_columns() -> None:
    row = snapshot("BTC", NOW, fake_get())
    assert row.call_walls
    assert all(getattr(row, key) == [] for key in STABLE_COLUMNS)


def test_todays_walls_are_the_same_with_or_without_the_shadow() -> None:
    plain = snapshot("BTC", NOW, fake_get())
    shadowed = snapshot("BTC", NOW, fake_get(), DEFAULT_RANGE_RULE, StableShadow())
    assert without_stable(shadowed) == plain


def test_the_recorder_writes_the_four_columns(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    clock = iter([NOW, NOW, NOW + timedelta(minutes=1), NOW + timedelta(minutes=1)])
    record_walls(
        store, "BTC", DEFAULT_RANGE_RULE, fake_get(), lambda: next(clock), lambda _s: None, 2
    )
    names = pq.read_schema(store.path("BTC", NOW.date())).names
    assert set(STABLE_COLUMNS) <= set(names)
    rows = store.read("BTC", NOW.date())
    assert len(rows) == 2
    for row in rows:
        for name in ("strong", "safe"):
            stable = row.stable(name)
            assert stable.call and stable.put
            # the same chain every minute: the stable walls are today's
            assert stable.call == row.call_walls and stable.put == row.put_walls


# --------------------------------------------------------------------------- the readers


def shadow_row(at: datetime) -> WallRow:
    """Today's rank 1 at 44,000 / 40,000; the stable walls elsewhere (47,000 / 38,000)."""

    def wall(rank: int, strike: float) -> RankedWall:
        return RankedWall(rank, strike, strike - 100, strike + 100, gex=1e6, oi=100.0)

    stable_call, stable_put = [wall(1, 47_000.0)], [wall(1, 38_000.0)]
    return WallRow(
        time=at,
        asset="BTC",
        spot=42_000.0,
        expiry=EXPIRY,
        call_wall=44_000.0,
        put_wall=40_000.0,
        call_low=43_900.0,
        call_high=44_100.0,
        put_low=39_900.0,
        put_high=40_100.0,
        flip=42_000.0,
        regime="positive",
        score=1.0,
        call_walls=[wall(1, 44_000.0), wall(2, 45_000.0)],
        put_walls=[wall(1, 40_000.0), wall(2, 39_000.0)],
        stable_strong_call_walls=stable_call,
        stable_strong_put_walls=stable_put,
        stable_safe_call_walls=stable_call,
        stable_safe_put_walls=stable_put,
    )


def write_old_file(root: Path, rows: list[WallRow]) -> Path:
    """A day file as written before #249: no stable columns."""
    path: Path = WallStore(root).path("BTC", rows[0].time.date())
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist([asdict(r) for r in rows], schema=WALL_SCHEMA)
    pq.write_table(table.drop_columns(STABLE_COLUMNS), path)
    return path


def test_every_reader_reads_a_file_written_before_249(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from agentic_daytrade_lab.monitor.levels import Levels

    row = shadow_row(T0)
    path = write_old_file(tmp_path, [row])
    assert not set(STABLE_COLUMNS) & set(pq.read_schema(path).names)

    (read,) = WallStore(tmp_path).read("BTC", T0.date())
    assert read.call_walls == row.call_walls and read.put_walls == row.put_walls
    assert read.stable("strong") == StableWalls([], []) == read.stable("safe")

    bot = Stores(tmp_path, "BTC", "BTC-PERPETUAL").walls_at(T0 + timedelta(minutes=1))
    assert bot is not None and bot.call_walls == row.call_walls

    (data,) = Levels(tmp_path, "BTC").history(T0, T0 + timedelta(minutes=1))
    assert [w.wall for w in data.call] == [44_000.0, 45_000.0]
    assert data.stable_strong is None and data.stable_safe is None

    assert health.walls_last_time(tmp_path, "BTC", T0 + timedelta(minutes=1)) == T0
    assert [r.call_walls for r in read_live_walls(path.parent)] == [row.call_walls]

    # retention rolls an old day up into the new schema
    store = WallStore(tmp_path)
    five = timedelta(minutes=5)
    store.write_day("BTC", T0.date(), walls_at_close([read], five), five)
    (rolled,) = store.read("BTC", T0.date(), five)
    assert rolled.call_walls == row.call_walls and rolled.stable_strong_call_walls == []


def test_a_new_file_appended_after_an_old_one_keeps_both(tmp_path: Path) -> None:
    """The recorder's first minute after the deploy rewrites the day with the new columns."""
    old = without_stable(shadow_row(T0))
    write_old_file(tmp_path, [old])
    store = WallStore(tmp_path)
    store.append(shadow_row(T0 + timedelta(minutes=1)))
    first, second = store.read("BTC", T0.date())
    assert first == old
    assert second.stable_strong_call_walls[0].strike == 47_000.0


def test_the_bot_reads_todays_walls_not_the_stable_ones(tmp_path: Path) -> None:
    row = shadow_row(T0)
    WallStore(tmp_path).append(row)
    read = Stores(tmp_path, "BTC", "BTC-PERPETUAL").walls_at(T0 + timedelta(seconds=30))
    assert read is not None
    assert (read.call_wall, read.put_wall) == (44_000.0, 40_000.0)
    assert [w.strike for w in read.call_walls] == [44_000.0, 45_000.0]
    assert [w.strike for w in read.put_walls] == [40_000.0, 39_000.0]
    assert read.stable_strong_call_walls[0].strike == 47_000.0  # recorded, beside


@pytest.mark.parametrize("package", ["trading", "bot"])
def test_nothing_the_bot_trades_reads_the_stable_walls(package: str) -> None:
    for path in (SRC / package).rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "stable_" not in text and ".stable(" not in text, path


def test_the_monitor_serves_the_stable_walls(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from tests.test_monitor import Clock
    from tests.test_monitor_levels import client_for

    store = WallStore(tmp_path)
    store.append(without_stable(shadow_row(T0)))
    store.append(shadow_row(T0 + timedelta(minutes=1)))
    with client_for(tmp_path, Clock(T0 + timedelta(minutes=2))) as client:
        old, new = client.get("/api/walls").json()["walls"]
    assert old["stable_strong"] is None and old["stable_safe"] is None
    assert [w["wall"] for w in new["call"]] == [44_000.0, 45_000.0]  # today's, unchanged
    for name in ("stable_strong", "stable_safe"):
        assert [w["wall"] for w in new[name]["call"]] == [47_000.0]
        assert [w["wall"] for w in new[name]["put"]] == [38_000.0]


def test_a_failing_stable_ranker_never_stops_todays_walls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shadow only: an error in the stable walls leaves the row with today's walls (C10)."""

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("boom")

    shadow = StableShadow()
    monkeypatch.setattr(shadow, "update", boom)
    plain = snapshot("BTC", NOW, fake_get())
    row = snapshot("BTC", NOW, fake_get(), DEFAULT_RANGE_RULE, shadow)
    assert row.call_walls == plain.call_walls and row.put_walls == plain.put_walls
    assert row.call_walls
    assert row.stable_strong_call_walls == [] and row.stable_safe_put_walls == []
