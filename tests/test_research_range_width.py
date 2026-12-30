"""The range-width study (E5 M2, the owner, 2026-12-30): the pre-registered grid, the range rule
per day reaching the repriced walls, the decisions measured from their close, the verdict rule,
the cache and the live relabel. Hand-made bars and walls only: no network, no real exports."""

import itertools
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.config import (
    DEFAULT_WALL_HALF_WIDTH_PCT_HIGH,
    DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL,
    DEFAULT_WALL_HALF_WIDTH_PCT_QUIET,
)
from agentic_daytrade_lab.data.wall_range import half_width_pct
from agentic_daytrade_lab.research import range_width as rw
from agentic_daytrade_lab.research.direction import RIGHT, WRONG, Prices
from agentic_daytrade_lab.research.playbook_replay import (
    DayBook,
    Fill,
    HourlyWalls,
    Replay,
    ReplayTrade,
    RepricedWalls,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import ResearchStore
from agentic_daytrade_lab.research.walls_history import Chain
from tests.research_bars import START
from tests.test_research_playbook_replay import DVOL, DVOL_T, scenario, series_of, walls_row

MONDAY, FRIDAY, SATURDAY = date(2026, 12, 14), date(2026, 12, 18), date(2026, 12, 19)


# --- the grid -------------------------------------------------------------------------------------


def test_base_is_today_and_the_grid_is_the_pre_registered_one() -> None:
    base = rw.BY_ID["BASE"]
    assert base.widths == (
        DEFAULT_WALL_HALF_WIDTH_PCT_QUIET,
        DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL,
        DEFAULT_WALL_HALF_WIDTH_PCT_HIGH,
    ) == (0.10, 0.20, 0.30)  # fmt: skip
    for t, (lo, hi) in {
        "quiet": (0.05, 0.25),
        "normal": (0.10, 0.40),
        "high": (0.15, 0.50),
    }.items():
        g = rw.GRID[t]  # type: ignore[index]
        assert (g[0], g[-1]) == (lo, hi)
        assert all(math.isclose(b - a, rw.STEP) for a, b in itertools.pairwise(g))
    assert len(rw.VARIANTS) == 1 + 4 + 6 + 7 + 4 + 5 == 27
    assert len(rw.BY_ID) == 27


def test_one_day_type_moves_at_a_time() -> None:
    assert rw.BY_ID["N25"].widths == (0.10, 0.25, 0.30)
    assert rw.BY_ID["Q05"].widths == (0.05, 0.20, 0.30)
    assert rw.BY_ID["H50"].widths == (0.10, 0.20, 0.50)
    assert rw.BY_ID["S150"].widths == (0.15, 0.30, 0.45)


def test_neighbours_leave_base_out() -> None:
    assert rw.neighbours("N25") == ["N30"]  # N20 is BASE
    assert rw.neighbours("N30") == ["N25", "N35"]
    assert rw.neighbours("Q05") == []  # only BASE beside it
    assert rw.neighbours("K10") == ["K15"]
    assert rw.neighbours("S075") == ["S050"]


def test_the_rule_per_day_follows_the_day_type_or_sigma() -> None:
    rule = rw.rules_of(rw.BY_ID["N30"], {})
    assert half_width_pct(MONDAY, rule(MONDAY)) == 0.30
    assert half_width_pct(FRIDAY, rule(FRIDAY)) == 0.30  # high stays today's
    assert half_width_pct(SATURDAY, rule(SATURDAY)) == 0.10
    sig = rw.rules_of(rw.BY_ID["K20"], {MONDAY: 2.0})
    assert math.isclose(half_width_pct(MONDAY, sig(MONDAY)), 0.40)
    assert half_width_pct(FRIDAY, sig(FRIDAY)) == 0.30  # no sigma that day: today's width
    assert math.isclose(rw.half_width(rw.BY_ID["K20"], MONDAY, 2.0), 0.40)
    assert rw.half_width(rw.BY_ID["K20"], SATURDAY, None) == 0.10


def test_the_repriced_walls_use_the_rule_of_the_day() -> None:
    b = scenario()
    s = series_of(b)
    rows = tuple(
        {"instrument_name": f"BTC-15DEC26-{k}-{'P' if k < 45_700 else 'C'}",
         "open_interest": 100.0, "mark_iv": 50.0, "underlying_price": 45_700.0}
        for k in (44_000, 45_000, 45_500, 46_000, 46_500)
    )  # fmt: skip
    chain = Chain(
        START + timedelta(minutes=10), datetime(2026, 12, 15, 8, tzinfo=UTC), rows, 45_700.0
    )
    now = START + timedelta(minutes=30)
    k = int(np.searchsorted(b.t, int(now.timestamp()))) - 1
    widths = {}
    for vid in ("BASE", "N30", "N10"):
        src = RepricedWalls(
            [chain], s, set(), timedelta(minutes=90), rw.rules_of(rw.BY_ID[vid], {})
        )
        row, _ = src.row(k, now, float(b.c[k]), True)
        assert row is not None and row.put_wall is not None and row.put_high is not None
        widths[vid] = (row.put_high - row.put_wall) / row.put_wall * 100
        assert math.isclose(row.half_width_pct or 0, widths[vid], rel_tol=1e-9)
    assert math.isclose(widths["BASE"], 0.20)
    assert math.isclose(widths["N30"], 0.30) and math.isclose(widths["N10"], 0.10)
    default = RepricedWalls([chain], s, set(), timedelta(minutes=90))
    row, _ = default.row(k, now, float(b.c[k]), True)
    assert row is not None and math.isclose(row.half_width_pct or 0, 0.20)


# --- the decisions measured from their close ------------------------------------------------------


def prices(closes: list[float], start: int = 0) -> Prices:
    c = np.array(closes, dtype=np.float64)
    t = np.arange(len(c), dtype=np.int64) * 30 + start
    return Prices(t, c, c + 1, c - 1, c, np.ones(len(c), dtype=bool))


def test_leave_names_the_edge_the_closes_cross_first() -> None:
    p = prices([100.0] * 10 + [111.0] + [80.0] * 109)
    assert rw.leave(p, 0, 90.0, 110.0) == "up"
    p = prices([100.0] * 10 + [89.0] + [120.0] * 109)
    assert rw.leave(p, 0, 90.0, 110.0) == "down"
    assert rw.leave(prices([100.0] * 120), 0, 90.0, 110.0) == "neither"
    assert rw.leave(prices([100.0] * 20), 0, 90.0, 110.0) is None  # the window lacks its bars


def test_the_capture_changes_nothing_and_measures_each_decision() -> None:
    b = scenario()
    source = HourlyWalls([walls_row(START)], timedelta(hours=6))
    plain = Replay(series_of(b), source, DVOL_T, DVOL, rw.config()).run()
    cap = rw.CaptureReplay(series_of(b), source, DVOL_T, DVOL, rw.config())
    caught = cap.run()
    assert [(t.decided_at, t.bp) for t in caught.filled] == [
        (t.decided_at, t.bp) for t in plain.filled
    ]
    assert len(cap.caught) == len(caught.decisions) > 0
    p = Prices.of(b)
    decs = [rw.measure(p, d, o) for d, o in cap.caught]
    first = decs[0]
    assert first.direction == "buy" and first.low is not None and first.high is not None
    assert first.hit_ref in (RIGHT, WRONG, "neither", "both", None)
    assert first.exit in ("reversal", "break", "neither", None)


# --- the statistics and the verdict ---------------------------------------------------------------


def test_the_paired_interval_of_a_run_against_itself_is_zero() -> None:
    a = {MONDAY: [1.0, 3.0], FRIDAY: [-2.0], SATURDAY: [4.0]}
    assert rw.boot_diff(a, a) == (0.0, 0.0)
    lo, hi = rw.boot_mean(a) or (math.nan, math.nan)
    assert lo <= 1.5 <= hi
    assert rw.boot_mean({MONDAY: [1.0]}) is None


def paired(bp: float, lo: float, n: int = 40, week: float = 0.0) -> rw.Paired:
    return rw.Paired(bp, (lo, bp + 1), week, (week - 1, week + 1), n)


def test_the_verdict_rule() -> None:
    good = paired(5.0, 1.0)
    assert rw.verdict(good, {"N30": paired(2.0, -1.0)}) == "CHALLENGER IN PAPER"
    assert rw.verdict(good, {"N30": paired(-2.0, -5.0)}).startswith("ITERATE: its grid")
    assert rw.verdict(paired(5.0, -1.0), {"N30": paired(2.0, 1.0)}).startswith("ITERATE: better")
    assert rw.verdict(paired(5.0, 1.0, n=20), {"N30": good}).startswith("ITERATE: 20 trades")
    assert rw.verdict(good, {}).startswith("ITERATE: no grid neighbour")
    assert rw.verdict(paired(-1.0, -3.0, week=-0.1), {"N30": good}) == "REJECT"


def test_a_live_decision_is_kept_when_the_candle_still_decides() -> None:
    put = rw.LiveDec(
        START, "buy", "close inside", 40_000.0, 39_950.0, 40_010.0, 39_940.0, 2.0, RIGHT
    )
    assert rw.still_decided(put, 0.20)  # 39,920-40,080: inside
    assert not rw.still_decided(put, 0.10)  # 39,960-40,040: the close is below, not a rejection
    rej = rw.LiveDec(START, "buy", "rejection", 40_000.0, 40_100.0, 40_120.0, 40_060.0, None, WRONG)
    assert rw.still_decided(rej, 0.20)  # the low reached 40,080, the close above it
    assert not rw.still_decided(rej, 0.10)  # the low stayed above 40,040
    assert rw.still_decided(rej, 0.30)  # 40,100 is inside 39,880-40,120
    sell = rw.LiveDec(
        START, "sell", "rejection", 40_000.0, 39_900.0, 39_930.0, 39_880.0, None, None
    )
    assert rw.still_decided(sell, 0.20) and not rw.still_decided(sell, 0.15)


# --- the cache and the report ---------------------------------------------------------------------


def a_result(vid: str, bp_shift: float) -> rw.Result:
    trades, decs = [], []
    for i in range(70):
        day = date(2026, 10, 7) + timedelta(days=i)
        at = datetime(day.year, day.month, day.day, 10, tzinfo=UTC)
        t = ReplayTrade(i, "buy", at, "close inside", "r", "POSITIVE/PINNING", 1, 40_000.0,
                        "normal", 39_920.0, 40_080.0, 39_800.0, "swing", True, at)  # fmt: skip
        pnl = (1e-4 * (1 if i % 3 else -1)) + bp_shift * 1e-6
        t.fills = [
            Fill(at, "entry", 40_000.0, 10_000.0, -1e-5, 1e-5),
            Fill(at + timedelta(minutes=30), "step 1", 40_100.0, 10_000.0, pnl, 0.0),
        ]
        t.closed_at = at + timedelta(minutes=30)
        trades.append(t)
        hit = RIGHT if i % 2 else WRONG
        decs.append(rw.Dec(at, "buy", "close inside", "POSITIVE/PINNING", 40_000.0, 39_920.0,
                           40_080.0, True, hit, RIGHT, "reversal"))  # fmt: skip
    days = [
        DayBook(int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) // 86400,
                50_000.0, 0.5, 50.0, 1.0)
        for d in (date(2026, 10, 7) + timedelta(days=i) for i in range(70))
    ]  # fmt: skip
    return rw.Result(vid, ReplayRun(rw.config(), trades, days, [], {}), decs, 1.0, [])


def test_the_cache_round_trips_and_the_report_reads_it(tmp_path: Path) -> None:
    first, last = date(2026, 10, 7), date(2026, 12, 15)
    for vid, shift in (("BASE", 0.0), ("N25", 5.0), ("N30", 3.0)):
        rw.save(a_result(vid, shift), rw.cache_path(tmp_path, vid, first, last))
    back = rw.load(rw.cache_path(tmp_path, "N25", first, last))
    assert len(back.run.filled) == 70 and back.decisions[0].exit == "reversal"
    report = tmp_path / "range-width.md"
    report.write_text("# head\n\nprose kept\n")
    code = rw.study(ResearchStore(tmp_path / "store"), first, last, report, tmp_path, None,
                    report_only=True, say=lambda _s: None)  # fmt: skip
    assert code == 0
    text = report.read_text()
    assert text.startswith("# head\n\nprose kept")
    assert "N25 normal 0.25 %" in text and "not run yet" in text
    assert report.with_suffix(".json").exists()


def test_report_only_with_nothing_cached_says_so(tmp_path: Path) -> None:
    said: list[str] = []
    code = rw.study(ResearchStore(tmp_path / "store"), date(2026, 10, 7), date(2026, 12, 19),
                    None, tmp_path, None, report_only=True, say=said.append)  # fmt: skip
    assert code == 1 and "nothing cached" in said[-1]


def test_a_busy_machine_stops_the_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rw.os, "getloadavg", lambda: (1.0, 9.5, 1.0))
    with pytest.raises(rw.TooBusy):
        rw.check_load()
