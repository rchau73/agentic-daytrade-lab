"""The wall magnet study (#145) on fixtures: the 2026-12-18 case from the owner's numbers, the
outcomes, no look-ahead, and the report's honesty about small samples. No recorded data."""

import random
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.wall_range import wall_range
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import open_levels as ol
from agentic_daytrade_lab.research import wall_magnet as wm

DAY = date(2026, 12, 18)  # a Friday: a "high" day, ranges of +/-0.30 %
MIDNIGHT = datetime(2026, 12, 18, tzinfo=UTC)
FIVE = timedelta(minutes=5)
HALF = 0.30
FIRST, NEXT, PUT = 45_500.0, 46_000.0, 44_000.0
FIRST_OI_USD, NEXT_OI_USD = 75e6, 257e6  # the owner's numbers
SD = 938.0  # 44,800 x 0.4 x sqrt(1/365)


def utc(h: int, m: int) -> datetime:
    return MIDNIGHT + timedelta(hours=h, minutes=m)


def bar(i: int, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(MIDNIGHT + i * FIVE, FIVE, o, h, low, c, 1.0, 1.0, 2)


def ranked(rank: int, strike: float, oi_usd: float, gex: float, spot: float) -> RankedWall:
    return RankedWall(rank, strike, *wall_range(strike, HALF), gex=gex, oi=oi_usd / spot)


def row(
    at: datetime,
    spot: float,
    next_oi_usd: float = NEXT_OI_USD,
    regime: str = POSITIVE,
    calls: tuple[float, ...] = (FIRST, NEXT),
) -> WallRow:
    oi = {FIRST: FIRST_OI_USD, NEXT: next_oi_usd}
    gex = {FIRST: 3.0e6, NEXT: 1.5e6}
    call_walls = [ranked(r, s, oi[s], gex[s], spot) for r, s in enumerate(calls, 1)]
    put = ranked(1, PUT, 40e6, 1.0e6, spot)
    return WallRow(
        time=at,
        asset="BTC",
        spot=spot,
        expiry=datetime(2026, 12, 19, 8, tzinfo=UTC),
        call_wall=calls[0],
        put_wall=PUT,
        call_low=call_walls[0].low,
        call_high=call_walls[0].high,
        put_low=put.low,
        put_high=put.high,
        flip=44_500.0,
        regime=regime,
        score=1.0,
        call_walls=call_walls,
        put_walls=[put],
        day_type="high",
        half_width_pct=HALF,
    )


def dec18_candles() -> list[Candle]:
    """The day as the owner told it: up from the open to the 45,500 call range (touched at
    15:00 UTC), through it (a close above its top at 16:25 UTC = 13:25 BRT), to a high of 45,965
    at 18:30 UTC (15:30 BRT), inside the 46,000 wall's range, then down a little."""
    out: list[Candle] = []
    close = 44_800.0
    for i in range(288):
        o = close
        if i < 180:  # a slow climb, never reaching the range (45,363.5)
            close = 44_800 + i * 500 / 180
            h, low = max(o, close) + 20, min(o, close) - 20
        elif i == 180:  # 15:00 UTC: the touch
            close, h, low = 45_380, 45_400, o - 10
        elif i < 197:  # grinding up inside the range, never back 273 (one range width)
            close = 45_380 + (i - 180) * 15
            h, low = close + 10, o - 10
        elif i == 197:  # 16:25 UTC: the close above 45,636.5 breaks it
            close, h, low = 45_700, 45_720, 45_610
        elif i < 222:
            close = 45_700 + (i - 197) * 10
            h, low = close + 10, o - 10
        elif i == 222:  # 18:30 UTC: the day's high
            close, h, low = 45_950, 45_965, 45_930
        else:
            close = o - 4
            h, low = o + 10, close - 10
        out.append(bar(i, o, h, low, close))
    return out


def dec18(rows: list[WallRow] | None = None) -> wm.DayData:
    candles = dec18_candles()
    if rows is None:
        rows = []
        for k in range(48):
            at = MIDNIGHT + k * timedelta(minutes=30)
            before = [c for c in candles if c.end <= at]
            rows.append(row(at, before[-1].close if before else 44_800.0))
    sigma = SigmaRow(DAY, MIDNIGHT, "BTC", 44_800, 44_750, 0.4, SD)
    return wm.DayData(DAY, candles, rows, sigma)


def the_case(cases: list[wm.Case]) -> wm.Case:
    (case,) = [c for c in cases if c.side == "call" and c.first.strike == FIRST]
    return case


# --- the 2026-12-18 case ------------------------------------------------------------------------


def test_scenario_the_2026_12_18_case_is_in_the_table() -> None:
    case = the_case(wm.cases_of_day(dec18()))
    assert case.time == utc(15, 0)  # 12:00 BRT
    assert (case.first.strike, case.first.rank) == (FIRST, 1)
    assert case.next is not None and (case.next.strike, case.next.rank) == (NEXT, 2)
    assert case.first.oi_usd == pytest.approx(FIRST_OI_USD)
    assert case.next.oi_usd == pytest.approx(NEXT_OI_USD)
    assert case.oi_ratio == pytest.approx(3.4, abs=0.05)
    assert case.gex_ratio == pytest.approx(0.5)  # illustrative: the owner gave no gamma
    assert case.distance_usd == 500
    assert case.distance_pct == pytest.approx(500 / 45_500 * 100)
    assert case.distance_sigma == pytest.approx(500 / SD)
    assert case.regime == POSITIVE and case.flip == 44_500
    assert case.hours_to_expiry == pytest.approx(17.0)
    assert case.day_type == "high"
    assert case.trend.toward is True  # EMA 9 above SMA 20 by more than the mean body
    assert case.outcome == wm.BROKEN
    assert case.resolved_at == utc(16, 25)  # 13:25 BRT
    assert case.next_reached and case.next_reached_at is not None
    assert case.next_reached_at <= utc(18, 30)
    assert case.furthest == 45_965  # 15:30 BRT
    assert wm.outcome_text(case) == "broken, next wall reached"

    text = wm.report(wm.cases_of_day(dec18()), [DAY])
    (line,) = [x for x in text.splitlines() if x.startswith("| 2026-12-18 15:00 | call | 45,500")]
    assert "| 46,000 (#2) | 257M | 3.4x |" in line
    assert "| POSITIVE/PINNING |" in line and line.endswith("| broken, next wall reached |")


def test_the_next_wall_touched_itself_is_a_case_without_a_next_wall() -> None:
    cases = wm.cases_of_day(dec18())
    (top,) = [c for c in cases if c.first.strike == NEXT]
    assert top.next is None and top.oi_ratio is None
    assert wm.outcome_text(top) == top.outcome
    assert not [c for c in cases if c.side == "put"]


# --- the outcomes -------------------------------------------------------------------------------

# a call range 45,363.5-45,636.5 (width 273)
WALL = wm.WallAt(1, FIRST, *wall_range(FIRST, HALF), None, None, None)
UP = [bar(0, 45_200, 45_300, 45_190, 45_290), bar(1, 45_290, 45_450, 45_280, 45_420)]


def outcome(after: list[Candle], touch: list[Candle] = UP) -> tuple[str, int | None]:
    candles = touch + after
    assert wm.touched(candles, 1, "call", WALL)
    return wm.resolve(candles, 1, "call", WALL)


def test_defended_is_one_range_width_back_from_the_extreme_before_a_break() -> None:
    climb = bar(2, 45_420, 45_600, 45_410, 45_580)  # the extreme: 45,600
    assert outcome([climb, bar(3, 45_580, 45_590, 45_327, 45_350)]) == (wm.DEFENDED, 3)
    assert outcome([climb, bar(3, 45_580, 45_590, 45_330, 45_350)]) == (wm.UNRESOLVED, None)


def test_broken_is_a_five_minute_close_beyond_the_far_border() -> None:
    assert outcome([bar(2, 45_420, 45_700, 45_410, 45_640)]) == (wm.BROKEN, 2)
    # a wick past the top that closes back inside is not a break
    assert outcome([bar(2, 45_420, 45_700, 45_410, 45_630)]) == (wm.UNRESOLVED, None)
    # the touch candle's own close counts
    through = [UP[0], bar(1, 45_290, 45_700, 45_280, 45_650)]
    assert outcome([], through) == (wm.BROKEN, 1)


def test_a_candle_reverses_before_it_closes_beyond() -> None:
    climb = bar(2, 45_420, 45_600, 45_410, 45_580)
    assert outcome([climb, bar(3, 45_580, 45_700, 45_300, 45_650)]) == (wm.DEFENDED, 3)


def test_one_candles_own_high_and_low_are_not_a_reversal() -> None:
    """Their order is unknown: the reversal is from the extreme before the candle."""
    wide = bar(2, 45_420, 45_700, 45_200, 45_500)  # 500 high-low, but from 45,450 only 250
    assert outcome([wide]) == (wm.UNRESOLVED, None)


def test_a_put_range_mirrors() -> None:
    low, high = wall_range(PUT, HALF)  # 43,868-44,132
    put = wm.WallAt(1, PUT, low, high, None, None, None)
    down = [
        bar(0, 44_300, 44_310, 44_200, 44_210),
        bar(1, 44_210, 44_220, 44_100, 44_120),  # touches 44,132 from above
        bar(2, 44_120, 44_400, 44_110, 44_390),  # back up 300 >= 264 from 44,100
    ]
    assert wm.touched(down, 1, "put", put)
    assert wm.resolve(down, 1, "put", put) == (wm.DEFENDED, 2)
    broke = [*down[:2], bar(2, 44_120, 44_130, 43_800, 43_850)]
    assert wm.resolve(broke, 1, "put", put) == (wm.BROKEN, 2)


def test_after_the_outcome_the_next_touch_counts_again() -> None:
    candles = [
        *UP,
        bar(2, 45_420, 45_440, 45_100, 45_120),  # back 350 from 45,450: defended
        bar(3, 45_120, 45_400, 45_110, 45_380),  # a new touch
        bar(4, 45_380, 45_700, 45_370, 45_680),  # broken
    ]
    rows = [row(MIDNIGHT - timedelta(minutes=1), 45_200, calls=(FIRST,))]
    cases = wm.cases_of_day(wm.DayData(DAY, candles, rows, None))
    assert [(c.time, c.outcome) for c in cases] == [
        (candles[1].start, wm.DEFENDED),
        (candles[3].start, wm.BROKEN),
    ]


def test_a_row_before_84_gives_its_main_walls() -> None:
    old = replace(row(MIDNIGHT, 45_000), call_walls=[], put_walls=[])
    (call,) = wm.side_walls(old, "call")
    assert (call.strike, call.oi_btc, call.gex) == (FIRST, None, None)
    assert [w.strike for w in wm.side_walls(row(MIDNIGHT, 45_000), "call")] == [FIRST, NEXT]
    no_chain = replace(old, call_wall=None, call_low=None, call_high=None)
    assert wm.side_walls(no_chain, "call") == []


# --- no look-ahead ------------------------------------------------------------------------------


def test_scenario_no_look_ahead_each_case_uses_the_row_computed_before_the_touch() -> None:
    """The row stamped at 15:00 was fetched after the touch candle opened: it is not used."""
    day = dec18()
    rows = [
        replace(r, regime=NEGATIVE, call_walls=[r.call_walls[0]]) if r.time >= utc(15, 0) else r
        for r in day.walls
    ]
    case = the_case(wm.cases_of_day(replace(day, walls=rows)))
    assert case.regime == POSITIVE
    assert case.next is not None and case.oi_ratio == pytest.approx(257 / 75)
    # with the 14:30 row changed too, the case changes
    earlier = [replace(r, regime=NEGATIVE) if r.time >= utc(14, 30) else r for r in day.walls]
    assert the_case(wm.cases_of_day(replace(day, walls=earlier))).regime == NEGATIVE


def test_no_look_ahead_the_future_changes_only_the_outcome() -> None:
    day = dec18()
    broken = the_case(wm.cases_of_day(day))
    fell = [*day.candles[:181], bar(181, 45_380, 45_390, 45_000, 45_050)]  # back 400: defended
    defended = the_case(wm.cases_of_day(replace(day, candles=fell)))
    assert (broken.outcome, defended.outcome) == (wm.BROKEN, wm.DEFENDED)
    for name in ("time", "first", "next", "spot", "regime", "flip", "sd", "trend", "day_type"):
        assert getattr(broken, name) == getattr(defended, name)


def test_no_look_ahead_the_trend_uses_only_closed_candles() -> None:
    """Changing the touch candle (which had not closed at the touch) leaves the trend as it was."""
    day = dec18()
    candles = list(day.candles)
    candles[180] = bar(180, candles[179].close, 45_420, 44_000, 45_380)
    changed = the_case(wm.cases_of_day(replace(day, candles=candles)))
    assert changed.trend == the_case(wm.cases_of_day(day)).trend


def test_no_look_ahead_a_late_sigma_is_unknown_before_its_iv() -> None:
    late = SigmaRow(DAY, MIDNIGHT, "BTC", 44_800, 44_750, 0.4, SD, late=True, iv_at=utc(16, 0))
    case = the_case(wm.cases_of_day(replace(dec18(), sigma=late)))
    assert case.sd is None and case.distance_sigma is None
    assert wm.known_sd(late, utc(16, 5)) == SD


# --- the analysis and the report -----------------------------------------------------------------


def synthetic(n: int, broken_share: float, ratio: float, day: date = DAY) -> list[wm.Case]:
    base = the_case(wm.cases_of_day(dec18()))
    assert base.next is not None
    nxt = replace(base.next, oi_btc=base.first.oi_btc * ratio)  # type: ignore[operator]
    k = round(n * broken_share)
    return [
        replace(base, day=day, next=nxt, outcome=wm.BROKEN if i < k else wm.DEFENDED)
        for i in range(n)
    ]


def test_scenario_an_honest_sample_size() -> None:
    """Fewer than 30 resolved cases in a bucket: "too few cases to conclude"."""
    cases = synthetic(29, 0.9, 3.4) + synthetic(40, 0.2, 0.5)
    text = wm.report(cases, [DAY])
    lines = text.splitlines()
    (two_four,) = [x for x in lines if x.startswith("| 2-4 |")]
    assert two_four.endswith(f"| {wm.TOO_FEW} |")
    under_one = next(x for x in lines if x.startswith("| < 1 |"))  # the OI table comes first
    assert under_one.endswith("| enough cases |")
    assert f"**{wm.TOO_FEW}.**" in wm.magnet_verdict(cases)
    assert "Logistic model" in text and "Not fitted: 69 usable resolved cases" in text


def test_the_magnet_verdict_with_enough_cases() -> None:
    cases = synthetic(60, 0.8, 3.4) + synthetic(60, 0.3, 1.5)
    assert "supports the magnet" in wm.magnet_verdict(cases)
    assert "No difference shown" in wm.magnet_verdict(
        synthetic(60, 0.5, 3.4) + synthetic(60, 0.5, 1.5)
    )


def test_the_buckets() -> None:
    assert [wm.ratio_bucket(r) for r in (None, 0.5, 1, 2, 3.9, 4, 5)] == [
        "no next wall / no data",
        "< 1",
        "1-2",
        "2-4",
        "2-4",
        "> 4",
        "> 4",
    ]
    case = the_case(wm.cases_of_day(dec18()))
    assert wm.distance_pct_bucket(case) == "1-2 %"
    assert wm.distance_sigma_bucket(case) == "0.5-1 sigma"
    assert wm.expiry_bucket(case) == "≥ 12 h"


def test_the_wilson_interval() -> None:
    low, high = wm.wilson(8, 10)  # type: ignore[misc]
    assert (low, high) == pytest.approx((0.4902, 0.9433), abs=1e-4)
    assert wm.wilson(0, 0) is None


def test_the_logistic_model_runs_only_when_the_sample_allows() -> None:
    few = wm.model(synthetic(80, 0.5, 3.4))
    assert not few.fitted and "80 usable resolved cases" in few.reason

    rng = random.Random(145)
    cases: list[wm.Case] = []
    for d in range(30):
        for _ in range(12):
            ratio = rng.choice((0.5, 1.5, 3.0, 6.0))
            p_broken = 0.15 if ratio < 2 else 0.75
            cases += synthetic(
                1, 1.0 if rng.random() < p_broken else 0.0, ratio, DAY + timedelta(d)
            )
    result = wm.model(cases)
    assert result.fitted and result.usable == 360
    assert result.predicted > 0 and result.log_loss is not None
    assert result.base_log_loss is not None and result.log_loss < result.base_log_loss
    assert result.weights["log2 OI ratio"] > 0  # a bigger next wall, more breaks
    assert "beats" in "\n".join(wm.model_text(result))


def test_the_logistic_fit_recovers_a_known_slope() -> None:
    rng = random.Random(1)
    xs = [[rng.gauss(0, 1)] for _ in range(2_000)]
    ys = [int(rng.random() < 1 / (1 + pow(2.718281828, -(0.5 + 2 * x[0])))) for x in xs]
    fit = wm.fit_logit(xs, ys, ridge=0.0)
    assert fit.predict([0.0]) == pytest.approx(1 / (1 + pow(2.718281828, -0.5)), abs=0.05)
    assert fit.weights[1] / fit.scale[0] == pytest.approx(2.0, abs=0.25)


# --- the stores, read-only, and the command ----------------------------------------------------


def test_the_study_reads_the_stores_and_fills_the_report(tmp_path: Path) -> None:
    root = tmp_path / "data"
    day = dec18()
    CandleStore(root).write("BTC-PERPETUAL", day.candles)
    for r in day.walls:
        WallStore(root).append(r)
    assert day.sigma is not None
    SigmaStore(root).write(day.sigma)
    before = sorted(p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file())

    (loaded,) = wm.load_days(root, "BTC", "BTC-PERPETUAL")
    assert len(loaded.candles) == 288 and len(loaded.walls) == 48
    assert the_case(wm.study([loaded])).outcome == wm.BROKEN

    doc = tmp_path / "wall-magnet.md"
    doc.write_text(f"# Study\n\n{ol.RESULTS_START}\nold\n{ol.RESULTS_END}\n\nCaveats.\n")
    assert wm.main(["--root", str(root), "--report", str(doc)]) == 0
    text = doc.read_text()
    assert "old" not in text and "Days studied: **1** (2026-12-18 to 2026-12-18)" in text
    assert "broken, next wall reached" in text
    assert text.endswith(f"{ol.RESULTS_END}\n\nCaveats.\n")
    assert sorted(p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()) == before


def test_the_day_before_warms_the_indicators_up(tmp_path: Path) -> None:
    prev = [
        Candle(MIDNIGHT - (30 - i) * FIVE, FIVE, 44_000, 44_010, 43_990, 44_000, 1, 1, 2)
        for i in range(30)
    ]
    CandleStore(tmp_path).write("BTC-PERPETUAL", [*prev, *dec18_candles()[:3]])
    days = wm.load_days(tmp_path, "BTC", "BTC-PERPETUAL")
    assert [d.day for d in days] == [DAY - timedelta(1), DAY]
    assert days[1].warmup == prev and days[0].warmup == []
