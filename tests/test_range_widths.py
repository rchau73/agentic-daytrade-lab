"""The wall ranges' half-widths at runtime (#139): a file the walls recorder rereads each minute.

The fixture chain and a fake clock, as in test_walls; the file in a temporary data root. Nothing
here touches Deribit or Docker.
"""

import json
import logging
import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab import guard
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data import range_widths
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.cli import record_walls, show_ranges, walls_main
from agentic_daytrade_lab.data.range_widths import (
    RuntimeRanges,
    SideWidths,
    Widths,
    active_rule,
    read_file,
    settings_path,
    write_file,
)
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.touches import wall_touches
from agentic_daytrade_lab.data.wall_range import RangeRule, half_width_pct, wall_range
from agentic_daytrade_lab.data.walls import WallRow, snapshot
from agentic_daytrade_lab.monitor.levels import walls_data
from agentic_daytrade_lab.trading.entries import start_build
from agentic_daytrade_lab.trading.playbook import Action, decide

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
THURSDAY = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)  # a normal day; the fixture's chain
FRIDAY = date(2026, 12, 18)
ENV = RangeRule()  # the defaults: 0.10 / 0.20 / 0.30 %
FIVE = timedelta(minutes=5)
THIRTY_S = timedelta(seconds=30)


def fake_get(url: str) -> Any:
    return json.loads(FIXTURE.read_text())


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """No ADL_WALL_HALF_WIDTH_PCT_* and no .env: the defaults are the env widths."""
    for name in ("QUIET", "NORMAL", "HIGH"):
        monkeypatch.delenv(f"ADL_WALL_HALF_WIDTH_PCT_{name}", raising=False)
    monkeypatch.delenv("ADL_HOLIDAYS", raising=False)
    monkeypatch.delenv("ADL_SETTINGS_DIR", raising=False)
    monkeypatch.setenv("ADL_ASSET", "BTC")
    monkeypatch.chdir(tmp_path)
    yield


class Clock:
    """A fake clock that moves a minute each time the loop sleeps; `on_sleep` runs in between."""

    def __init__(self, on_sleep: Any = None) -> None:
        self.now = THURSDAY + timedelta(seconds=17)
        self.on_sleep = on_sleep

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        if self.on_sleep is not None:
            self.on_sleep()
        self.now += timedelta(seconds=seconds)


# --- the issue's scenarios, one test each ---------------------------------------------------


def test_change_the_widths_without_a_deploy(tmp_path: Path, clean_env: None) -> None:
    """Given the walls recorder running with normal 0.20 %, when the owner runs
    `deploy.sh ranges set --normal 0.15` (in the walls container: `adl-walls ranges set`), then
    the next minute's wall rows use 0.15 % on a normal day, with no restart."""
    root = tmp_path / "data"
    owner = ["ranges", "set", "--normal", "0.15", "--root", str(root)]
    clock = Clock(on_sleep=lambda: walls_main(owner))  # between the first minute and the next
    store = WallStore(root)
    record_walls(store, "BTC", RuntimeRanges(root, Settings()), fake_get, clock, clock.sleep, 2)
    before, after = store.read("BTC", THURSDAY.date())  # one recorder run: no restart
    assert (before.day_type, before.half_width_pct) == ("normal", 0.20)
    assert (after.day_type, after.half_width_pct) == ("normal", 0.15)
    assert after.call_wall is not None and after.put_wall is not None
    assert (after.call_low, after.call_high) == pytest.approx(wall_range(after.call_wall, 0.15))
    assert (after.put_low, after.put_high) == pytest.approx(wall_range(after.put_wall, 0.15))
    assert all(
        (w.low, w.high) == pytest.approx(wall_range(w.strike, 0.15))
        for w in after.call_walls + after.put_walls
    )
    # the stored row of the minute before keeps the width it used
    assert before.call_low == pytest.approx(before.call_wall * (1 - 0.0020))  # type: ignore[operator]


def test_a_bad_file_is_ignored(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Given a file with normal 5.0, then the recorder keeps the env widths and logs why."""
    path = settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"quiet": 0.10, "normal": 5.0, "high": 0.30}))
    store = WallStore(tmp_path)
    clock = Clock()
    with caplog.at_level(logging.WARNING):
        record_walls(store, "BTC", RuntimeRanges(tmp_path, ENV), fake_get, clock, clock.sleep, 1)
    [row] = store.read("BTC", THURSDAY.date())
    assert row.half_width_pct == 0.20  # the env's normal width
    assert "file ignored, using the env widths" in caplog.text
    assert "normal 5 % is not above 0 and at most 2 %" in caplog.text


def test_the_new_defaults(tmp_path: Path, clean_env: None) -> None:
    """Given no file and no env override, then a Friday range is the wall ± 0.30 %:
    45,363.5 - 45,636.5 for 45,500."""
    rule = active_rule(tmp_path, Settings())
    assert rule.source == "env"
    assert rule.widths == SideWidths.both(Widths(0.10, 0.20, 0.30))
    assert wall_range(45_500, half_width_pct(FRIDAY, rule.for_side("put"))) == pytest.approx(
        (45_363.5, 45_636.5)
    )


# --- the file: read, validated, written atomically, deleted ---------------------------------


def test_a_missing_file_means_the_env_widths(tmp_path: Path) -> None:
    env = RangeRule(wall_half_width_pct_normal=0.22)
    rule = active_rule(tmp_path, env)
    assert (rule.source, rule.problem) == ("env", None)
    assert rule.widths == SideWidths.both(Widths(0.10, 0.22, 0.30))


def test_a_valid_file_overrides_the_env(tmp_path: Path) -> None:
    env = RangeRule(wall_half_width_pct_normal=0.22, holidays=[date(2026, 12, 16)])
    write_file(tmp_path, Widths(0.05, 0.15, 0.25), THURSDAY)
    rule = active_rule(tmp_path, env)
    assert rule.source == "file"
    assert rule.widths == SideWidths.both(Widths(0.05, 0.15, 0.25))
    assert rule.holidays == [date(2026, 12, 16)]  # the holidays still come from the settings
    assert half_width_pct(date(2026, 12, 16), rule.for_side("call")) == 0.05  # a holiday: quiet


def test_the_file_overrides_the_env_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_env: None
) -> None:
    monkeypatch.setenv("ADL_WALL_HALF_WIDTH_PCT_NORMAL", "0.25")
    assert active_rule(tmp_path, Settings()).call.normal == 0.25
    write_file(tmp_path, Widths(0.10, 0.15, 0.30), THURSDAY)
    assert active_rule(tmp_path, Settings()).call.normal == 0.15


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"quiet": 0.10, "normal": 0.20, "high": 0.0}, "high 0 % is not above 0"),
        ({"quiet": -0.1, "normal": 0.20, "high": 0.30}, "quiet -0.1 % is not above 0"),
        ({"quiet": 0.10, "normal": 0.20, "high": 2.01}, "high 2.01 % is not above 0 and at most 2"),
        ({"quiet": 0.30, "normal": 0.20, "high": 0.30}, "not quiet <= normal <= high"),
        ({"quiet": 0.10, "normal": 0.40, "high": 0.30}, "not quiet <= normal <= high"),
        ({"quiet": 0.10, "high": 0.30}, "normal is missing or not a number"),
        ({"quiet": 0.10, "normal": "0.2", "high": 0.30}, "normal is missing or not a number"),
        ({"quiet": 0.10, "normal": True, "high": 0.30}, "normal is missing or not a number"),
        ([0.1, 0.2, 0.3], "not a JSON object"),
    ],
)
def test_a_bad_file_is_refused_with_its_reason(tmp_path: Path, body: Any, why: str) -> None:
    path = settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(body))
    widths, problem = read_file(tmp_path)
    assert widths is None and problem is not None and why in problem
    rule = active_rule(tmp_path, ENV)
    assert (rule.source, rule.widths) == ("env", SideWidths.both(Widths(0.10, 0.20, 0.30)))


def test_an_unparsable_file_is_refused(tmp_path: Path) -> None:
    path = settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text('{"quiet": 0.1, "normal": ')
    widths, problem = read_file(tmp_path)
    assert widths is None and problem is not None and "unreadable" in problem


def test_two_percent_is_the_largest_width_accepted(tmp_path: Path) -> None:
    write_file(tmp_path, Widths(2.0, 2.0, 2.0), THURSDAY)
    assert read_file(tmp_path) == (SideWidths.both(Widths(2.0, 2.0, 2.0)), None)


@pytest.mark.parametrize(
    "widths", [Widths(0, 0.2, 0.3), Widths(0.1, 0.2, 2.5), Widths(0.1, 0.3, 0.2)]
)
def test_write_refuses_bad_widths_and_writes_nothing(tmp_path: Path, widths: Widths) -> None:
    with pytest.raises(ValueError):
        write_file(tmp_path, widths, THURSDAY)
    assert not settings_path(tmp_path).exists()


def test_the_file_is_written_atomically(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A temporary file in the same folder, then one rename: a reader never sees half a file,
    and a write that fails leaves the old file and no temporary behind."""
    write_file(tmp_path, Widths(0.10, 0.20, 0.30), THURSDAY)
    renames: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src: str, dst: str) -> None:
        renames.append((src, str(dst)))
        assert json.loads(Path(src).read_text())["put"]["normal"] == 0.15  # complete, then renamed
        real_replace(src, dst)

    monkeypatch.setattr(range_widths.os, "replace", spy)
    path = write_file(tmp_path, Widths(0.10, 0.15, 0.30), THURSDAY)
    [(src, dst)] = renames
    assert Path(src).parent == path.parent and dst == str(path)
    saved = json.loads(path.read_text())
    assert saved == {
        "call": {"quiet": 0.10, "normal": 0.15, "high": 0.30},
        "put": {"quiet": 0.10, "normal": 0.15, "high": 0.30},
        "changed_at": THURSDAY.isoformat(),
        "by": "owner",
    }

    def broken(src: str, dst: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(range_widths.os, "replace", broken)
    with pytest.raises(OSError):
        write_file(tmp_path, Widths(0.10, 0.12, 0.30), THURSDAY)
    assert json.loads(path.read_text())["call"]["normal"] == 0.15  # the old file stands
    assert [p.name for p in path.parent.iterdir()] == ["wall_ranges.json"]


def test_a_change_is_logged_once(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ranges = RuntimeRanges(tmp_path, ENV)
    with caplog.at_level(logging.INFO):
        ranges.current()
        write_file(tmp_path, Widths(0.10, 0.15, 0.30), THURSDAY)
        for _ in range(3):
            ranges.current()
    changes = [r.getMessage() for r in caplog.records if "changed" in r.getMessage()]
    assert changes == [
        "wall ranges changed: quiet 0.10 %, normal 0.20 %, high 0.30 % (env) -> "
        "quiet 0.10 %, normal 0.15 %, high 0.30 % (file)"
    ]


def test_a_bad_file_is_warned_about_once(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    ranges = RuntimeRanges(tmp_path, ENV)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            assert ranges.current().source == "env"
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


# --- adl-walls ranges show | set | reset --------------------------------------------------


def test_ranges_show_with_no_file(
    tmp_path: Path, clean_env: None, capsys: pytest.CaptureFixture[str]
) -> None:
    friday_noon = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    store = WallStore(tmp_path)
    row = snapshot("BTC", friday_noon.replace(hour=7), fake_get)
    store.append(row)
    text = show_ranges(tmp_path, "BTC", Settings(), friday_noon)
    assert text.splitlines()[:3] == [
        "wall ranges: quiet 0.10 %, normal 0.20 %, high 0.30 %",
        "source: env (ADL_WALL_HALF_WIDTH_PCT_*, else the defaults)",
        "today 2026-12-18 (UTC): high day, ± 0.30 %",
    ]
    assert row.call_wall is not None
    low, high = wall_range(row.call_wall, 0.30)
    assert f"  call wall {row.call_wall:,.1f}: {low:,.1f} - {high:,.1f}" in text
    assert "  put wall " in text


def test_ranges_set_show_and_reset(
    tmp_path: Path, clean_env: None, capsys: pytest.CaptureFixture[str]
) -> None:
    root = ["--root", str(tmp_path)]
    assert walls_main(["ranges", "set", "--normal", "0.15", *root]) == 0
    out = capsys.readouterr().out
    assert (
        "wall ranges: quiet 0.10 %, normal 0.20 %, high 0.30 % (env) -> "
        "quiet 0.10 %, normal 0.15 %, high 0.30 % (file)"
    ) in out
    assert "from its next minute" in out

    assert walls_main(["ranges", "show", *root]) == 0
    out = capsys.readouterr().out
    assert "wall ranges: quiet 0.10 %, normal 0.15 %, high 0.30 %" in out
    assert f"source: file {settings_path(tmp_path)}, changed " in out and "by owner" in out
    assert "no BTC wall row today yet" in out

    assert walls_main(["ranges", "set", "--high", "0.25", *root]) == 0  # keeps normal 0.15
    assert read_file(tmp_path) == (SideWidths.both(Widths(0.10, 0.15, 0.25)), None)
    capsys.readouterr()

    assert walls_main(["ranges", "reset", *root]) == 0
    assert "back to the env widths: quiet 0.10 %" in capsys.readouterr().out
    assert not settings_path(tmp_path).exists()
    assert walls_main(["ranges", "reset", *root]) == 0  # nothing to remove: still fine


def test_ranges_set_refuses_bad_widths(
    tmp_path: Path, clean_env: None, capsys: pytest.CaptureFixture[str]
) -> None:
    root = ["--root", str(tmp_path)]
    assert walls_main(["ranges", "set", "--normal", "5.0", *root]) == 2
    assert "refused, nothing written: call normal 5 %" in capsys.readouterr().err
    assert walls_main(["ranges", "set", "--quiet", "0.25", *root]) == 2  # above normal 0.20
    assert "not quiet <= normal <= high" in capsys.readouterr().err
    assert not settings_path(tmp_path).exists()


def test_ranges_show_names_a_bad_file(
    tmp_path: Path, clean_env: None, capsys: pytest.CaptureFixture[str]
) -> None:
    path = settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"quiet": 0.10, "normal": 5.0, "high": 0.30}))
    assert walls_main(["ranges", "--root", str(tmp_path)]) == 0  # show is the default
    out = capsys.readouterr().out
    assert "source: env" in out and "file ignored:" in out and "normal 5 %" in out


@pytest.mark.parametrize(
    "argv",
    [
        ["ranges", "set"],  # nothing to set
        ["ranges", "show", "--normal", "0.2"],
        ["age", "show"],
        ["ranges", "set", "--normal", "abc"],
    ],
)
def test_ranges_bad_arguments_exit_2(argv: list[str], tmp_path: Path, clean_env: None) -> None:
    with pytest.raises(SystemExit) as stop:
        walls_main([*argv, "--root", str(tmp_path)])
    assert stop.value.code == 2


# --- everything downstream takes the width from the wall row -------------------------------


@pytest.fixture
def narrow_row(tmp_path: Path) -> WallRow:
    """A Thursday row recorded after `ranges set --normal 0.15` (the env says 0.20)."""
    write_file(tmp_path, Widths(0.10, 0.15, 0.30), THURSDAY)
    row = snapshot("BTC", THURSDAY, fake_get, RuntimeRanges(tmp_path, ENV).current())
    assert row.half_width_pct == 0.15
    return row


def test_the_bots_zone_and_stop_follow_the_rows_range(narrow_row: WallRow) -> None:
    """The playbook decides on the row's call range; the build's zone (range plus one
    half-width) and its initial stop (the range's far border) come from that range."""
    wall, low, high = narrow_row.call_wall, narrow_row.call_low, narrow_row.call_high
    assert wall is not None and low is not None and high is not None
    close = wall * (1 - 0.0014)  # inside ± 0.15 %
    start = THURSDAY - FIVE
    candle = Candle(start, FIVE, close, close, close, close, 1.0, 1.0, 2)
    decision = decide(candle, narrow_row, [], THURSDAY)
    assert decision.action is Action.LOOK_TO_SELL
    assert decision.snapshot.call_range == (low, high)
    build = start_build(decision, trade=1, swings=())
    assert (build.range_low, build.range_high) == (low, high)
    half = wall * 0.0015
    assert build.half_width == pytest.approx(half)
    assert build.zone == pytest.approx((wall - 2 * half, wall + half))
    # the sell's stop is at least the range's top: the far border of the 0.15 % range
    assert build.range_high == pytest.approx(wall * 1.0015)


def test_the_bots_open_trade_keeps_its_journaled_range(tmp_path: Path) -> None:
    """A restart resumes the trade on the range journaled at the decision, whatever the
    file says now: stored ranges are never rewritten."""
    decided = THURSDAY - timedelta(minutes=10)
    journal = BotJournal(tmp_path / "bot", "BTC")
    journal.write(
        decided,
        "trade",
        trade=1,
        run="r1",
        direction="sell",
        decided_at=decided.isoformat(),
        range=[45_431.75, 45_568.25],  # 45,500 ± 0.15 %
        last_close=45_450.0,
    )
    write_file(tmp_path, Widths(0.10, 0.25, 0.30), THURSDAY)  # the owner widens after the entry
    resumed = journal.open_trade(THURSDAY)
    assert resumed is not None
    assert (resumed.range_low, resumed.range_high) == (45_431.75, 45_568.25)


def test_the_guard_follows_the_rows_range(narrow_row: WallRow) -> None:
    """The guard band is one half-width of the row's range either side of it."""
    wall, high = narrow_row.call_wall, narrow_row.call_high
    assert wall is not None and high is not None
    half = wall * 0.0015
    busy, _ = guard.wall_reasons(high + 0.9 * half, narrow_row)
    assert busy and "within one range width of the call range" in busy[0]
    busy, quiet = guard.wall_reasons(high + 1.1 * half, narrow_row)
    assert not busy and any("from the call range's guard band" in q for q in quiet)
    # at the env's 0.20 % the same price would still be inside the band (0.20 % + 0.20 %)
    assert high + 1.1 * half < wall * (1 + 0.0040)


def test_the_monitor_shows_the_rows_ranges(narrow_row: WallRow) -> None:
    data = walls_data(narrow_row)
    recorded_walls = narrow_row.call_walls + narrow_row.put_walls
    assert recorded_walls
    for shown, recorded in zip(data.call + data.put, recorded_walls, strict=True):
        assert (shown.low, shown.high) == (recorded.low, recorded.high)
        assert (shown.low, shown.high) == pytest.approx(wall_range(recorded.strike, 0.15))


def test_touch_statistics_follow_the_rows_ranges(narrow_row: WallRow) -> None:
    """A close at the wall + 0.16 % is outside the 0.15 % range (it was inside at 0.20 %)."""
    wall = narrow_row.call_wall
    assert wall is not None
    start = THURSDAY + timedelta(seconds=30)

    def candle(at: datetime, close: float) -> Candle:
        return Candle(at, THIRTY_S, close, close, close, close, 0.0, 0.0, 0)

    candles = [candle(start, wall * 1.0014), candle(start + THIRTY_S, wall * 1.0016)]
    touches = wall_touches("BTC", THURSDAY.date(), candles, [narrow_row])
    [main] = [t for t in touches if t.side == "call" and t.rank == 1]
    assert main.minutes_listed == 1.0
    assert main.minutes_inside == 0.5  # only the first candle
