"""The open % levels event study (#157) on a synthetic fixture: the control matching, the
outcomes, no look-ahead, and the report's honesty about small samples. No recorded data."""

import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.sigma import SigmaRow, open_pct_levels
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import open_levels as ol

DAY = date(2026, 12, 18)
MIDNIGHT = datetime(2026, 12, 18, tzinfo=UTC)
OPEN = 100_000.0
LEVEL = 100_500.0  # +0.5 %
WIDTH = 0.2  # the range half-width, %: a reversal is 201 USD at 100,500


def bar(i: int, o: float, h: float, low: float, c: float, step: timedelta = ol.FIVE_MIN) -> Candle:
    return Candle(MIDNIGHT + i * step, step, o, h, low, c, 1.0, 1.0, 2)


def walls_at(at: datetime, call: float, regime: str = POSITIVE, width: float = WIDTH) -> WallRow:
    return WallRow(
        time=at,
        asset="BTC",
        spot=OPEN,
        expiry=MIDNIGHT + timedelta(hours=8),
        call_wall=call,
        put_wall=None,
        call_low=None,
        call_high=None,
        put_low=None,
        put_high=None,
        flip=None,
        regime=regime,
        score=1.0,
        call_walls=[RankedWall(1, call, call - 100, call + 100)],
        half_width_pct=width,
    )


def day_of(candles: list[Candle], walls: list[WallRow] | None = None, sigma=None) -> ol.DayData:  # type: ignore[no-untyped-def]
    return ol.DayData(DAY, candles, walls or [], sigma, OPEN)


TOUCH = [
    bar(0, 100_000, 100_100, 99_950, 100_050),
    bar(1, 100_050, 100_510, 100_040, 100_450),  # reaches 100,500 from below, closes under it
]
REAL = ol.Level(0.5, LEVEL, 0.5, control=False)


# --- the control --------------------------------------------------------------------------------


def test_scenario_the_study_has_a_control_matched_for_the_distance() -> None:
    """Every % level gets its controls on the same side of the open, 0.10-0.25 % away from it:
    the same distance band, never the level itself."""
    levels = ol.day_levels(OPEN, random.Random(157), controls=50)
    real = [lv for lv in levels if not lv.control]
    assert {lv.pct: lv.price for lv in real} == open_pct_levels(OPEN)
    controls = [lv for lv in levels if lv.control]
    assert len(controls) == 8 * 50
    for c in controls:
        assert c.pct * c.band > 0  # the same side of the open
        assert ol.CONTROL_MIN_PCT <= abs(c.pct - c.band) <= ol.CONTROL_MAX_PCT
        assert c.price == pytest.approx(OPEN * (1 + c.pct / 100))
    # both sides of each level are drawn, so the controls are centred on its distance
    for band in open_pct_levels(OPEN):
        mine = [c.pct - band for c in controls if c.band == band]
        assert min(mine) < 0 < max(mine)


def test_the_controls_are_seeded() -> None:
    again = ol.day_levels(OPEN, random.Random(157), controls=4)
    assert again == ol.day_levels(OPEN, random.Random(157), controls=4)
    assert again != ol.day_levels(OPEN, random.Random(158), controls=4)


# --- the outcomes -------------------------------------------------------------------------------


def outcome(after: list[Candle]) -> str:
    walls = [walls_at(MIDNIGHT - timedelta(minutes=1), call=110_000)]
    (touch,) = ol.touches(day_of(TOUCH + after, walls), [REAL])
    return touch.outcome


def test_a_reversal_of_one_half_width_before_a_break() -> None:
    # back to 100,250: 250 USD under the level, more than 0.2 % of it (201)
    assert outcome([bar(2, 100_450, 100_480, 100_250, 100_300)]) == "reversal"


def test_a_five_minute_close_beyond_is_a_break() -> None:
    assert outcome([bar(2, 100_450, 100_560, 100_400, 100_520)]) == "break"
    touch_closes_above = [TOUCH[0], bar(1, 100_050, 100_600, 100_040, 100_550)]
    walls = [walls_at(MIDNIGHT - timedelta(minutes=1), call=110_000)]
    (touch,) = ol.touches(day_of(touch_closes_above, walls), [REAL])
    assert (touch.outcome, touch.resolved_at) == ("break", touch_closes_above[1].start)


def test_the_extremes_come_before_the_close() -> None:
    """A candle that falls 250 and then closes above the level reversed first."""
    assert outcome([bar(2, 100_450, 100_560, 100_250, 100_520)]) == "reversal"


def test_the_touch_candles_own_low_is_not_a_reversal() -> None:
    """It may have come before the touch: the touch candle's far extreme never counts."""
    deep = [TOUCH[0], bar(1, 100_050, 100_510, 99_900, 100_450)]
    (touch,) = ol.touches(day_of(deep), [REAL], fallback_half_width=WIDTH)
    assert touch.outcome == "unresolved"


def test_too_small_a_pullback_and_no_close_beyond_is_unresolved() -> None:
    assert outcome([bar(2, 100_450, 100_490, 100_350, 100_400)]) == "unresolved"


def test_after_the_outcome_the_next_touch_counts_again() -> None:
    candles = [
        *TOUCH,
        bar(2, 100_450, 100_480, 100_250, 100_300),  # reversal
        bar(3, 100_300, 100_520, 100_290, 100_510),  # a new touch, closing above: break
    ]
    found = ol.touches(day_of(candles), [REAL], fallback_half_width=WIDTH)
    assert [(t.time.minute, t.outcome) for t in found] == [(5, "reversal"), (15, "break")]


def test_a_touch_from_above() -> None:
    below = ol.Level(-0.5, 99_500, -0.5, control=False)
    candles = [
        bar(0, 100_000, 100_050, 99_900, 99_950),
        bar(1, 99_950, 99_960, 99_490, 99_600),  # down to 99,500
        bar(2, 99_600, 99_750, 99_550, 99_700),  # back up 250: more than 199
    ]
    (touch,) = ol.touches(day_of(candles), [below], fallback_half_width=WIDTH)
    assert (touch.side, touch.outcome) == ("above", "reversal")


# --- no look-ahead ------------------------------------------------------------------------------


def test_no_look_ahead_the_walls_known_before_the_touch_candle_opened() -> None:
    """A row stamped at the touch candle's start (or later) was fetched after it opened."""
    early = walls_at(MIDNIGHT + timedelta(minutes=4), call=100_600, regime=POSITIVE, width=0.2)
    late = walls_at(TOUCH[1].start, call=100_500, regime=NEGATIVE, width=0.5)
    (touch,) = ol.touches(day_of(TOUCH, [early, late]), [REAL])
    assert touch.regime == POSITIVE
    assert touch.half_width_pct == 0.2
    assert touch.wall_distance_pct == pytest.approx(100 / LEVEL * 100)


def test_no_look_ahead_a_late_sigma_is_unknown_before_its_iv() -> None:
    sigma = SigmaRow(DAY, MIDNIGHT, "BTC", OPEN, OPEN, 0.4, 2_000.0)
    late = SigmaRow(
        DAY,
        MIDNIGHT,
        "BTC",
        OPEN,
        OPEN,
        0.4,
        2_000.0,
        late=True,
        iv_at=MIDNIGHT + timedelta(hours=14),
    )
    (on_time,) = ol.touches(day_of(TOUCH, sigma=sigma), [REAL], fallback_half_width=WIDTH)
    assert on_time.sigma_position == pytest.approx(0.25)
    (before_iv,) = ol.touches(day_of(TOUCH, sigma=late), [REAL], fallback_half_width=WIDTH)
    assert before_iv.sigma_position is None


def test_no_look_ahead_the_future_changes_only_the_outcome() -> None:
    walls = [walls_at(MIDNIGHT + timedelta(minutes=1), call=100_600)]
    later = walls_at(MIDNIGHT + timedelta(minutes=10), call=100_500, regime=NEGATIVE, width=0.5)
    up = ol.touches(day_of([*TOUCH, bar(2, 100_450, 100_560, 100_400, 100_520)], walls), [REAL])
    down = ol.touches(
        day_of([*TOUCH, bar(2, 100_450, 100_480, 100_250, 100_300)], [*walls, later]), [REAL]
    )
    assert (up[0].outcome, down[0].outcome) == ("break", "reversal")
    context = ("wall_distance_pct", "regime", "half_width_pct", "sigma_position", "side", "time")
    for name in context:
        assert getattr(up[0], name) == getattr(down[0], name)


# --- the report ---------------------------------------------------------------------------------


def cases(n_real: int, n_ctrl: int, real_rate: float, ctrl_rate: float) -> list[ol.Touch]:
    def make(n: int, r: float, control: bool) -> list[ol.Touch]:
        lv = ol.Level(1.0, 101_000, 1.0, control)
        k = round(n * r)
        return [
            ol.Touch(
                DAY,
                TOUCH[1].start,
                lv,
                "below",
                "reversal" if i < k else "break",
                None,
                WIDTH,
                None,
                None,
                None,
            )
            for i in range(n)
        ]

    return make(n_real, real_rate, False) + make(n_ctrl, ctrl_rate, True)


def test_scenario_every_result_compares_with_the_control() -> None:
    text = ol.report(cases(10, 40, 0.6, 0.5), [DAY], seed=157, controls=4)
    rows = [line for line in text.splitlines() if line.startswith("| ") and "Bucket" not in line]
    assert rows
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert len(cells) == 7  # % levels, their rate, the control, its rate, the difference
    assert "| all | 6 / 4 (0) | 60 % | 20 / 20 (0) | 50 % |" in text


def test_an_honest_sample_size_below_30() -> None:
    few = cases(29, 200, 0.9, 0.1)
    assert (
        ol.verdict(
            ol.rate(t for t in few if not t.level.control),
            ol.rate(t for t in few if t.level.control),
        )
        == ol.TOO_FEW
    )
    assert ol.TOO_FEW in ol.report(few, [DAY], 157, 4)


def test_the_difference_and_its_interval() -> None:
    a, b = ol.Rate(60, 40, 3), ol.Rate(200, 200, 0)
    diff, low, high = ol.difference_ci(a, b)  # type: ignore[misc]
    se = (0.6 * 0.4 / 100 + 0.5 * 0.5 / 400) ** 0.5
    assert diff == pytest.approx(0.1)
    assert (low, high) == pytest.approx((0.1 - 1.959964 * se, 0.1 + 1.959964 * se))
    assert ol.verdict(a, b) == "no difference shown"  # the interval holds 0
    assert ol.verdict(ol.Rate(80, 20, 0), b) == "the % levels react more"
    assert ol.difference_ci(ol.Rate(0, 0, 5), b) is None


# --- the stores, read-only, and the command ----------------------------------------------------


def test_the_study_reads_the_stores_and_fills_the_report(tmp_path: Path) -> None:
    root = tmp_path / "data"
    thirty = [
        bar(
            i,
            100_000 + 10 * i,
            100_000 + 10 * i + 30,
            100_000 + 10 * i - 30,
            100_000 + 10 * (i + 1),
            ol.THIRTY_S,
        )
        for i in range(120)  # one hour, up 1,200 USD: crosses +0.5 % and +1 %
    ]
    CandleStore(root).write("BTC-PERPETUAL", thirty)
    WallStore(root).append(walls_at(MIDNIGHT + timedelta(minutes=1), 101_000))
    before = sorted(p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file())

    (day,) = ol.load_days(root, "BTC", "BTC-PERPETUAL")
    assert day.open == 100_000  # no sigma: the open of the candle at 00:00 UTC
    assert len(day.candles) == 12 and day.candles[0].interval == ol.FIVE_MIN
    found = ol.study([day], seed=157, controls=4)
    assert {t.level.band for t in found if not t.level.control} == {0.5, 1.0}

    doc = tmp_path / "open-percent-levels.md"
    doc.write_text(f"# Study\n\n{ol.RESULTS_START}\nold\n{ol.RESULTS_END}\n\nCaveats.\n")
    assert ol.main(["--root", str(root), "--report", str(doc)]) == 0
    text = doc.read_text()
    assert "old" not in text and "Days studied: **1** (2026-12-18 to 2026-12-18)" in text
    assert text.endswith(f"{ol.RESULTS_END}\n\nCaveats.\n")
    # nothing under the data root was written
    assert sorted(p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()) == before


def test_the_sigma_stores_open_comes_first(tmp_path: Path) -> None:
    root = tmp_path
    CandleStore(root).write(
        "BTC-PERPETUAL", [bar(i, 99_000, 99_010, 98_990, 99_000) for i in range(3)]
    )
    SigmaStore(root).write(SigmaRow(DAY, MIDNIGHT, "BTC", 99_001.5, 99_000, 0.4, 2_000.0))
    (day,) = ol.load_days(root, "BTC", "BTC-PERPETUAL")
    assert day.open == 99_001.5


def test_a_day_without_an_open_is_skipped(tmp_path: Path) -> None:
    CandleStore(tmp_path).write(
        "BTC-PERPETUAL", [bar(i, 99_000, 99_010, 98_990, 99_000) for i in range(1, 4)]
    )
    assert ol.load_days(tmp_path, "BTC", "BTC-PERPETUAL") == []
