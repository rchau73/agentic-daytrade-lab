"""Separate wall-range widths for the call and put ranges (#166): the file, recorder and CLI.

The fixture chain and a fake clock, as in test_range_widths; the file in a temporary data root.
Nothing here touches Deribit or Docker.
"""

import json
from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.cli import walls_main
from agentic_daytrade_lab.data.range_widths import (
    RuntimeRanges,
    SideWidths,
    Widths,
    active_rule,
    change,
    history,
    history_path,
    migrate_legacy,
    problems,
    read_file,
    settings_path,
    write_file,
)
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.wall_range import RangeRule, wall_range
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, snapshot

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
THURSDAY = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)  # the fixture's chain
QUIET = RangeRule(holidays=[THURSDAY.date()])  # the defaults, with the fixture's day a holiday
DEFAULTS = Widths(0.10, 0.20, 0.30)


def fake_get(url: str) -> Any:
    return json.loads(FIXTURE.read_text())


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    for name in ("QUIET", "NORMAL", "HIGH"):
        monkeypatch.delenv(f"ADL_WALL_HALF_WIDTH_PCT_{name}", raising=False)
    for name in ("ADL_HOLIDAYS", "ADL_SETTINGS_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADL_ASSET", "BTC")
    monkeypatch.chdir(tmp_path)
    yield


def write_raw(root: Path, body: Any) -> None:
    path = settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))


# --- the issue's scenarios at the data layer -------------------------------------------------


def test_the_put_quiet_width_applies_to_the_next_rows_put_ranges_only(tmp_path: Path) -> None:
    """Given a quiet day, when the owner sets put quiet to 0.15 %, then the next minute's put
    ranges are the walls ± 0.15 % and the call ranges keep 0.10 %; put wall 46,000 gives
    45,931 - 46,069."""
    ranges = RuntimeRanges(tmp_path, QUIET)
    before = snapshot("BTC", THURSDAY, fake_get, ranges.current())
    put_quiet = Widths(0.15, 0.20, 0.30)
    change(tmp_path, QUIET, SideWidths(DEFAULTS, put_quiet), THURSDAY, by="Settings page")
    after = snapshot("BTC", THURSDAY, fake_get, ranges.current())

    assert (before.day_type, before.half_width_pct) == ("quiet", 0.10)
    assert (after.day_type, after.call_half_width_pct, after.put_half_width_pct) == (
        "quiet",
        0.10,
        0.15,
    )
    assert after.half_width_pct is None  # the sides differ: no one width
    assert after.put_wall is not None and after.call_wall is not None
    assert (after.put_low, after.put_high) == pytest.approx(wall_range(after.put_wall, 0.15))
    assert (after.call_low, after.call_high) == pytest.approx(wall_range(after.call_wall, 0.10))
    assert all(
        (w.low, w.high) == pytest.approx(wall_range(w.strike, 0.15)) for w in after.put_walls
    )
    assert all(
        (w.low, w.high) == pytest.approx(wall_range(w.strike, 0.10)) for w in after.call_walls
    )
    assert wall_range(46_000, 0.15) == pytest.approx((45_931.0, 46_069.0))


def test_the_old_flat_file_still_works_for_both_sides(tmp_path: Path) -> None:
    """Given a file {"quiet": 0.1, "normal": 0.2, "high": 0.3}, then both sides use those."""
    write_raw(tmp_path, {"quiet": 0.1, "normal": 0.2, "high": 0.3})
    rule = active_rule(tmp_path, RangeRule(0.05, 0.06, 0.07))
    assert rule.source == "file"
    assert rule.call == rule.put == Widths(0.1, 0.2, 0.3)
    row = snapshot("BTC", THURSDAY, fake_get, rule)
    assert (row.call_half_width_pct, row.put_half_width_pct, row.half_width_pct) == (0.2, 0.2, 0.2)


# --- the file's per-side form, validated per side --------------------------------------------


def test_the_per_side_form_is_read(tmp_path: Path) -> None:
    write_raw(
        tmp_path,
        {
            "call": {"quiet": 0.1, "normal": 0.2, "high": 0.3},
            "put": {"quiet": 0.15, "normal": 0.25, "high": 0.35},
            "changed_at": THURSDAY.isoformat(),
            "by": "owner",
        },
    )
    widths, problem = read_file(tmp_path)
    assert problem is None
    assert widths == SideWidths(Widths(0.1, 0.2, 0.3), Widths(0.15, 0.25, 0.35))


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (
            {"call": asdict(DEFAULTS), "put": {"quiet": 0.25, "normal": 0.2, "high": 0.3}},
            "put: not quiet <= normal <= high",
        ),
        (
            {"call": {"quiet": 0.1, "normal": 3, "high": 0.3}, "put": asdict(DEFAULTS)},
            "call normal 3 % is not above 0 and at most 2 %",
        ),
        ({"call": asdict(DEFAULTS)}, "put: is not a JSON object"),
        ({"call": asdict(DEFAULTS), "put": {"quiet": 0.1}}, "put: normal is missing"),
        ({"call": asdict(DEFAULTS), "put": asdict(DEFAULTS), "quiet": 0.1}, "keep one"),
    ],
)
def test_each_side_is_validated(tmp_path: Path, body: Any, why: str) -> None:
    write_raw(tmp_path, body)
    widths, problem = read_file(tmp_path)
    assert widths is None and problem is not None and why in problem
    assert active_rule(tmp_path, RangeRule()).source == "env"


def test_problems_name_the_side_and_the_day_type() -> None:
    bad = SideWidths(Widths(0.1, 3.0, 0.3), Widths(0.3, 0.2, 0.25))
    found = [(p.side, p.field) for p in problems(bad)]
    assert found == [("call", "normal"), ("put", "order")]
    assert "at most 2 %" in problems(bad)[0].message
    assert problems(SideWidths.both(DEFAULTS)) == []


def test_a_refused_change_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="call normal 3 % is not above 0 and at most 2 %"):
        change(tmp_path, RangeRule(), SideWidths(Widths(0.1, 3.0, 0.3), DEFAULTS), THURSDAY)
    assert not settings_path(tmp_path).exists()
    assert not history_path(tmp_path).exists()


# --- the history of changes ------------------------------------------------------------------


def test_each_change_is_kept_newest_first(tmp_path: Path) -> None:
    narrow_put = SideWidths(DEFAULTS, Widths(0.15, 0.20, 0.30))
    change(tmp_path, RangeRule(), narrow_put, THURSDAY, by="Settings page")
    later = THURSDAY.replace(minute=45)
    change(tmp_path, RangeRule(), None, later, by="owner")
    first, second = history(tmp_path)[::-1]
    assert (first.by, first.old_source) == ("Settings page", "env")
    assert first.old == SideWidths.both(DEFAULTS)
    assert (first.new, first.new_source) == (narrow_put, "file")
    assert (second.at, second.old, second.new_source) == (later, narrow_put, "env")
    assert len(history(tmp_path, limit=1)) == 1
    history_path(tmp_path).write_text(history_path(tmp_path).read_text() + "not json\n")
    assert len(history(tmp_path)) == 2  # a broken line is skipped


# --- the wall row records each side's width; old rows stay readable --------------------------


def test_a_row_written_before_166_reads_with_one_width(tmp_path: Path) -> None:
    store = WallStore(tmp_path)
    row = snapshot("BTC", THURSDAY, fake_get)
    path = store.path("BTC", THURSDAY.date())
    path.parent.mkdir(parents=True)
    old = pa.Table.from_pylist([asdict(row)], schema=WALL_SCHEMA).drop_columns(
        ["call_half_width_pct", "put_half_width_pct"]
    )
    pq.write_table(old, path)
    (read,) = store.read("BTC", THURSDAY.date())
    assert (read.call_half_width_pct, read.put_half_width_pct) == (None, None)
    assert read.width_pct("call") == read.width_pct("put") == read.half_width_pct == 0.20
    # a new row appended to that day's file keeps both
    store.append(snapshot("BTC", THURSDAY.replace(minute=41), fake_get))
    old_row, new_row = store.read("BTC", THURSDAY.date())
    assert old_row.call_half_width_pct is None and new_row.put_half_width_pct == 0.20


# --- adl-walls ranges --side call|put --------------------------------------------------------


def test_ranges_set_one_side(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ["--root", str(tmp_path)]
    assert walls_main(["ranges", "set", "--side", "put", "--quiet", "0.15", *root]) == 0
    assert read_file(tmp_path) == (SideWidths(DEFAULTS, Widths(0.15, 0.20, 0.30)), None)
    out = capsys.readouterr().out
    assert "-> call quiet 0.10 %, normal 0.20 %, high 0.30 %; put quiet 0.15 %" in out

    assert walls_main(["ranges", "set", "--normal", "0.25", *root]) == 0  # both sides
    assert read_file(tmp_path) == (
        SideWidths(Widths(0.10, 0.25, 0.30), Widths(0.15, 0.25, 0.30)),
        None,
    )
    capsys.readouterr()

    assert walls_main(["ranges", "show", "--side", "put", *root]) == 0
    out = capsys.readouterr().out
    assert out.startswith("wall ranges, put: quiet 0.15 %, normal 0.25 %, high 0.30 %")
    assert "put ± " in out and "call ±" not in out  # today's day type: whatever today is

    assert walls_main(["ranges", "reset", "--side", "put", *root]) == 0  # put back to the env
    assert read_file(tmp_path) == (SideWidths(Widths(0.10, 0.25, 0.30), DEFAULTS), None)
    assert walls_main(["ranges", "reset", *root]) == 0
    assert not settings_path(tmp_path).exists()
    assert len(history(tmp_path)) == 4


def test_ranges_set_one_side_is_validated_on_that_side(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = ["--root", str(tmp_path)]
    assert walls_main(["ranges", "set", "--side", "call", "--quiet", "0.25", *root]) == 2
    err = capsys.readouterr().err
    assert "refused, nothing written: call: not quiet <= normal <= high" in err
    assert "put" not in err
    assert not settings_path(tmp_path).exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["ranges", "set", "--side", "both", "--quiet", "0.1"],
        ["age", "--side", "put"],
    ],
)
def test_side_bad_arguments_exit_2(argv: list[str], tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        walls_main([*argv, "--root", str(tmp_path)])
    assert stop.value.code == 2


# --- the settings folder of its own (the monitor's only writable mount) ----------------------


def test_the_settings_folder_can_live_outside_the_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ADL_SETTINGS_DIR (the stack's settings volume), the file and its history live there,
    and a #139 file left under <root>/settings moves there once."""
    root, folder = tmp_path / "data", tmp_path / "settings"
    write_file(root, Widths(0.05, 0.15, 0.25), THURSDAY)  # the #139 place
    monkeypatch.setenv("ADL_SETTINGS_DIR", str(folder))
    assert settings_path(root) == folder / "wall_ranges.json"
    assert active_rule(root, RangeRule()).source == "env"  # not moved yet
    assert migrate_legacy(root) == folder / "wall_ranges.json"
    assert not (root / "settings" / "wall_ranges.json").exists()
    assert active_rule(root, RangeRule()).call == Widths(0.05, 0.15, 0.25)
    assert migrate_legacy(root) is None  # once
    change(root, RangeRule(), None, THURSDAY)
    assert history_path(root).parent == folder


def test_the_recorder_moves_a_139_file_at_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, folder = tmp_path / "data", tmp_path / "settings"
    write_file(root, Widths(0.05, 0.15, 0.25), THURSDAY)
    monkeypatch.setenv("ADL_SETTINGS_DIR", str(folder))
    assert walls_main(["ranges", "show", "--root", str(root)]) == 0
    assert "quiet 0.05 %" in capsys.readouterr().out
    assert (folder / "wall_ranges.json").exists()


def test_a_holiday_is_quiet_on_both_sides() -> None:
    rule = active_rule(Path("/nonexistent"), QUIET)
    assert rule.for_side("call").holidays == rule.for_side("put").holidays == [date(2026, 12, 17)]
