"""The next 0DTE walls (#84): the 2nd and 3rd wall a side, each with its range."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.gexlevels import (
    MIN_NEXT_WALL_SHARE,
    StrikeRow,
    Wall,
    levels,
    walls,
)
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, RankedWall, snapshot, with_ranges

NOW = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)
SPOT = 100_000.0
FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"


def fixture_get(url: str) -> Any:
    return json.loads(FIXTURE.read_text())


def test_three_walls_a_side() -> None:
    rows = [  # all above spot; ranked by call gamma exposure, the OI rides along
        StrikeRow(101_000, 1_280, 100, 0, gex_call=1_180),
        StrikeRow(102_000, 2_240, 100, 0, gex_call=2_140),
        StrikeRow(103_000, 860, 100, 0, gex_call=760),
    ]
    ranked = walls(rows, SPOT)
    assert ranked.call == [
        Wall(1, 102_000, 2_140, 2_240),
        Wall(2, 101_000, 1_180, 1_280),
        Wall(3, 103_000, 760, 860),
    ]
    with_range = with_ranges(ranked.call, 1.25)  # any width: the ranked walls share it
    assert [(w.rank, w.strike) for w in with_range] == [(1, 102_000), (2, 101_000), (3, 103_000)]
    assert (with_range[0].low, with_range[0].high) == (100_725.0, 103_275.0)
    assert (with_range[0].gex, with_range[0].oi) == (2_140, 2_240)
    assert levels(rows, SPOT).call_wall == ranked.call[0].strike  # rank 1 is the main wall


def test_weak_strikes_are_not_walls() -> None:
    top = 1_000.0
    rows = [
        StrikeRow(98_000, 0, 1, 0, gex_put=top),
        StrikeRow(97_000, 0, 1, 0, gex_put=top * 0.5),
        StrikeRow(96_000, 0, 1, 0, gex_put=top * MIN_NEXT_WALL_SHARE - 1),  # under the minimum
    ]
    assert [w.strike for w in walls(rows, SPOT).put] == [98_000, 97_000]


def test_a_strike_with_no_gamma_on_its_side_is_never_a_wall() -> None:
    rows = [StrikeRow(101_000, 0, 500, 0, gex_put=9), StrikeRow(99_000, 0, 3, 0, gex_put=3)]
    ranked = walls(rows, SPOT)
    assert ranked.call == []
    assert ranked.put == [Wall(1, 99_000, 3, 3)]


def test_at_most_n_walls_and_ties_go_to_the_lowest_strike() -> None:
    rows = [StrikeRow(float(k), 10, 0, 0, gex_call=10) for k in (104, 103, 102, 101, 100)]
    assert [w.strike for w in walls(rows, 99, n=3).call] == [100, 101, 102]
    assert walls([], SPOT) == walls([], SPOT, n=1)


def _option(name: str, oi: float) -> dict[str, Any]:
    return {"instrument_name": name, "open_interest": oi, "mark_iv": 50.0, "underlying_price": SPOT}


def test_only_0dte() -> None:
    today = [
        _option("BTC-18DEC26-101000-C", 500),
        _option("BTC-18DEC26-99000-P", 400),
    ]
    tomorrow = [
        _option("BTC-19DEC26-105000-C", 50_000),
        _option("BTC-19DEC26-95000-P", 50_000),
    ]

    def get(url: str) -> Any:
        return {"result": today + tomorrow}

    row = snapshot("BTC", NOW, get)
    assert row.expiry == datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
    assert [w.strike for w in row.call_walls] == [101_000]
    assert [w.strike for w in row.put_walls] == [99_000]
    assert row.call_walls[0].strike == row.call_wall
    assert row.put_walls[0].strike == row.put_wall


def test_old_files_still_read(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    old_schema = pa.schema([f for f in WALL_SCHEMA if f.name not in ("call_walls", "put_walls")])
    old_row = {name: None for name in old_schema.names} | {
        "time": NOW,
        "asset": "BTC",
        "call_wall": 100_000.0,
        "put_wall": 99_000.0,
    }
    path = store.path("BTC", NOW.date())
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([old_row], schema=old_schema), path)

    [row] = store.read("BTC", NOW.date())
    assert row.call_wall == 100_000.0
    assert row.call_walls == [] and row.put_walls == []


def test_the_ranked_walls_round_trip(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    row = snapshot("BTC", NOW, fixture_get)
    assert row.call_walls and all(isinstance(w, RankedWall) for w in row.call_walls)
    store.append(row)
    assert store.read("BTC", NOW.date()) == [row]


@pytest.mark.parametrize("side", ["call", "put"])
def test_rank_1_is_the_main_wall_on_the_fixture(side: str) -> None:
    row = snapshot("BTC", NOW, fixture_get)
    ranked = row.call_walls if side == "call" else row.put_walls
    main = row.call_wall if side == "call" else row.put_wall
    assert ranked[0].rank == 1 and ranked[0].strike == main
