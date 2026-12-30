"""Sigma calibration by day type (the owner, 2026-12-30). No network: hand-made days and rows."""

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.sigma import SIGMA_SCHEMA
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import direction as di
from agentic_daytrade_lab.research import direction_filters as dfl
from agentic_daytrade_lab.research import sigma_calibration as sc
from tests.research_bars import bars, flat

K = sc.K_RANGE


def cday(
    d: date,
    r: float = 1.0,
    z: float = 0.0,
    sd: float = 100.0,
    op: float = 10_000.0,
    set_: str = "0dte",
) -> sc.CalDay:
    """A day whose range ratio is `r` and close z is `z` (two bars: the high, then the low)."""
    rng = r * K * sd
    hi, lo = op + rng / 2, op - rng / 2
    t0 = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())
    return sc.CalDay(
        d, set_, "test", op, hi, lo, op + z * sd, sd,
        np.array([t0, t0 + 30]), np.array([hi, op]), np.array([op, lo]),
        np.array([op, op + z * sd]), 30,
    )  # fmt: skip


# --- the calendar ------------------------------------------------------------------------------


def test_the_nyse_rules_give_the_config_s_published_holidays() -> None:
    for y in (2026, 2027):
        assert sc.us_holidays(y) == {d for d in NYSE_HOLIDAYS if d.year == y}


def test_nyse_observance_saturday_new_year_is_not_moved_to_friday() -> None:
    hs = sc.us_holidays(2022)
    assert date(2021, 12, 31) not in hs and date(2022, 1, 1) not in hs
    assert date(2022, 12, 26) in hs  # Christmas on a Sunday -> Monday
    assert date(2022, 6, 20) in hs  # Juneteenth on a Sunday -> Monday
    assert date(2021, 6, 18) not in sc.us_holidays(2021)  # before Juneteenth was a holiday
    assert date(2025, 1, 9) in sc.us_holidays(2025)


def test_easter_and_the_uk_bank_holidays_with_substitutes() -> None:
    assert sc.easter(2026) == date(2026, 4, 5)
    assert sc.easter(2024) == date(2024, 3, 31)
    uk = sc.uk_holidays(2026)
    assert {date(2026, 4, 3), date(2026, 4, 6), date(2026, 5, 4), date(2026, 5, 25)} <= uk
    assert {date(2026, 8, 31), date(2026, 12, 25), date(2026, 12, 28)} <= uk  # Boxing Day on Sat
    assert {date(2027, 12, 27), date(2027, 12, 28)} <= sc.uk_holidays(2027)  # both on a weekend
    assert date(2022, 9, 19) in sc.uk_holidays(2022)


def test_a_day_s_labels() -> None:
    cal = sc.Calendar.of([2026])
    xmas = cal.labels(date(2026, 12, 25))
    assert {"US holiday", "UK bank holiday", sc.XMAS, "repo: quiet"} <= set(xmas)
    assert "business day" not in xmas
    assert "Saturday" in cal.labels(date(2026, 12, 26))
    oct30 = cal.labels(date(2026, 10, 30))  # the last Friday and the last business day
    assert {"expiry Friday", "month-end", "repo: high", "business day"} <= set(oct30)
    assert "FOMC day" in cal.labels(date(2026, 10, 28))
    assert cal.labels(date(2026, 10, 14)) == ["all", "business day", "repo: normal"]
    assert cal.c2_type(date(2026, 12, 24)) == "holiday weekday"
    assert cal.c2_type(date(2027, 1, 2)) == "Saturday"


# --- the days ----------------------------------------------------------------------------------


def test_a_day_is_complete_with_95_percent_of_its_bars_and_the_open_at_midnight() -> None:
    whole = bars(flat(100.0, 2880))
    assert list(sc.day_slices(whole).values()) == [(0, 2880)]
    short = whole.slice(0, 2700)  # under 95 % of 2,880
    assert sc.day_slices(short) == {}
    late = whole.slice(4, 2880)  # the first bar at 00:02: no open
    assert sc.day_slices(late) == {}


def test_the_range_ratio_and_the_close_ratio() -> None:
    d = cday(date(2026, 10, 14), r=0.5, z=-2.0)
    assert math.isclose(d.r, 0.5) and math.isclose(d.z, -2.0)
    assert math.isclose(d.iv, 100 / 10_000 * math.sqrt(365))


def test_dvol_days_take_the_dvol_closed_by_midnight() -> None:
    b = bars(flat(100.0, 288), seconds=300)
    t0 = int(b.t[0])
    # the candle opening at 23:00 closes at 00:00: known; the one opening at 00:00 is not
    dt, dv = np.array([t0 - 3600, t0]), np.array([50.0, 99.0])
    (d,) = sc.dvol_days(b, dt, dv)
    assert math.isclose(d.sd, 100 * 0.5 / math.sqrt(365))
    assert sc.dvol_days(b, np.array([t0]), np.array([99.0])) == []


def test_the_recorder_s_late_rows_count_only_within_an_hour() -> None:
    day = date(2026, 12, 28)
    mid = datetime(2026, 12, 28, tzinfo=UTC)
    assert sc.usable(sc.Recorded(day, 1, 0.5, 1, True, mid + timedelta(minutes=12)))
    assert not sc.usable(sc.Recorded(day, 1, 0.5, 1, True, mid + timedelta(hours=16)))
    assert not sc.usable(sc.Recorded(day, 1, 0.5, 1, True, None))
    assert sc.usable(sc.Recorded(day, 1, 0.5, 1, False, None))


def test_the_recorder_rows_and_the_monitor_candles_are_read(tmp_path: Path) -> None:
    mid = datetime(2026, 12, 14, tzinfo=UTC)
    row = {"day": mid.date(), "time": mid, "asset": "BTC", "open": 100.0, "strike": 100.0,
           "iv": 0.5, "sd": 2.0, "late": False, "iv_at": None}  # fmt: skip
    table = pa.Table.from_pylist([row], schema=SIGMA_SCHEMA)
    pq.write_table(table, tmp_path / "2026-12-14.parquet")
    (rec,) = sc.read_recorded(tmp_path)
    assert rec.sd == 2.0 and not rec.late
    start = datetime(2026, 12, 14, tzinfo=UTC)
    cs = [
        {"tf": "30s", "start": (start + timedelta(seconds=30 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "open": 100.0, "high": 101.0 if i == 5 else 100.0, "low": 99.5 if i == 9 else 100.0,
         "close": 100.0, "volume": 1.0, "closed": True}
        for i in range(2880)
    ]  # fmt: skip
    cs.append({**cs[0], "start": "2026-12-15T00:00:00Z", "closed": False})
    b = sc.candles_json_bars(cs)
    assert len(b) == 2880
    (d,) = sc.recorded_days([rec], b)
    assert (d.high, d.low, d.sd, d.source) == (101.0, 99.5, 2.0, "recorder")


def test_the_trailing_range_needs_all_seven_days() -> None:
    d = date(2026, 11, 10)
    table = {d - timedelta(days=j): 0.02 for j in range(1, 8)}
    assert math.isclose(sc.trailing(table, d, 0.01) or 0, 0.02 / (K * 0.01))
    del table[d - timedelta(days=3)]
    assert sc.trailing(table, d, 0.01) is None


# --- calibration and the fits ------------------------------------------------------------------


def _days() -> list[sc.CalDay]:
    """Oct-Nov 2026: weekends realise half the sigma, business days 0.9, Fridays 1.2."""
    out = []
    d = date(2026, 10, 5)
    while d < date(2026, 12, 20):
        r = 0.5 if d.weekday() >= 5 else 1.2 if d.weekday() == 4 else 0.9
        out.append(cday(d, r=r, z=0.5))
        d += timedelta(days=1)
    return out


def test_calibration_rows_by_day_type() -> None:
    cal = sc.Calendar.of([2026])
    rows = {x.label: x for x in sc.calibration(_days(), cal)}
    assert math.isclose(rows["Saturday"].ratio or 0, 0.5)
    assert np.allclose(rows["Saturday"].ratio_ci or (0, 0), (0.5, 0.5))
    assert math.isclose(rows["Sunday"].close_rms or 0, 0.5)
    assert rows["Sunday"].in1 == 1.0
    assert rows[sc.XMAS].n == 0 and rows[sc.XMAS].ratio is None
    assert math.isclose(rows["Saturday"].iv_rel or 0, 1.0)  # the IV does not adjust here
    assert (rows["Saturday"].rv_rel or 1) < 0.6  # but the realised volatility does


def test_the_type_multipliers_are_fitted_in_sample_with_a_fallback() -> None:
    cal = sc.Calendar.of([2026])
    days = _days()
    c1, c2, _ = sc.fits_of(days, cal, {})
    assert math.isclose(c1.params["quiet"], 0.5)
    assert c1.params["high"] > 1.0  # Fridays and the month's last business day
    assert sc.excludes_one(c1) == ["quiet", "normal", "high"]
    assert "holiday weekday" in c2.fallback  # no holiday weekday before 2026-11-26
    ins = [d.r for d in days if not d.oos]
    assert math.isclose(c2.params["holiday weekday"], float(np.mean(ins)))
    assert c1.m(date(2026, 12, 26), 0.01, {}) == c1.params["quiet"]


def test_the_model_recovers_a_linear_rule() -> None:
    cal = sc.Calendar.of([2026])
    sd_frac = 0.01
    table: dict[date, float] = {}
    days = []
    d = date(2026, 9, 1)
    g = np.random.default_rng(1)
    while d < date(2026, 11, 20):
        table[d] = float(g.uniform(0.005, 0.03))
        d += timedelta(days=1)
    for d in sorted(table):
        t = sc.trailing(table, d, sd_frac)
        if t is None:
            continue
        ty = cal.repo_type(d)
        r = 0.3 + 0.2 * (ty == "high") - 0.1 * (ty == "quiet") + 0.5 * t
        days.append(cday(d, r=r, sd=sd_frac * 10_000))
    fit = sc.fit_model(days, cal, table)
    assert math.isclose(fit.params["c_trailing"], 0.5, abs_tol=1e-9)
    assert math.isclose(fit.params["b_quiet"], -0.1, abs_tol=1e-9)
    m = fit.m(date(2026, 11, 18), sd_frac, table)
    assert m is not None and m >= sc.FLOOR
    assert fit.m(date(2027, 3, 1), sd_frac, table) is None  # no trailing days


# --- touch and reverse -------------------------------------------------------------------------


def _path_day(path: list[float], sd: float = 1.0) -> sc.CalDay:
    b = bars([(p, p, p, p, 1.0) for p in path])
    return sc.CalDay(date(2026, 12, 14), "0dte", "t", path[0], max(path), min(path), path[-1],
                     sd, b.t, b.h, b.low, b.c, 30)  # fmt: skip


def test_touch_then_back_inside_30_minutes_later() -> None:
    # +1 sigma = 101: touched at bar 10, back at 100.5 from bar 20 on (the 30-min mark is bar 70)
    path = [100.0] * 10 + [101.0] * 10 + [100.5] * 2860
    d = _path_day(path)
    assert sc.touch_reverse(d, 1, 30) == [True, None]
    stay = _path_day([100.0] * 10 + [101.5] * 2870)
    assert sc.touch_reverse(stay, 1, 30) == [False, None]
    assert sc.touch_reverse(stay, 1, 30, sd=0.5) == [False, None]  # +1 sigma at 100.5
    assert sc.touch_reverse(stay, 2, 30) == [None, None]  # 102 never touched


def test_a_mark_past_the_day_s_end_is_missing() -> None:
    d = _path_day([100.0] * 2870 + [101.0] * 10)
    assert sc.touch_reverse(d, 1, 30) == [None, None]


def test_the_reverse_table_counts_raw_and_calibrated() -> None:
    cal = sc.Calendar.of([2026])
    d = _path_day([100.0] * 10 + [101.0] * 10 + [100.5] * 2860)
    fit = sc.fit_types("C1", "t", [d], cal.repo_type, ("quiet", "normal", "high"))
    rev = sc.reverse_table([d], cal, fit, {})
    assert rev[("all", 1, 30, "raw")].p == 1.0
    assert ("repo: normal", 1, 60, "calibrated") in rev


# --- the payoff --------------------------------------------------------------------------------


def drow(**kw: Any) -> di.DecisionRow:
    base: dict[str, Any] = {c: None for c in di.COLUMNS}
    base.update(
        source="backtest", kind=di.DECISION, time="2026-11-02T00:05:00+00:00",
        day="2026-11-02", oos=False, direction="sell", rule="close inside", reason="",
        episode_start=True, regime="positive", session="Asia 00-08", close=109.5, width=1.0,
        where="in a range", wall_side="call", schema=di.ROWS_SCHEMA, range_low=109.0,
        range_high=110.0, first_60="down", hit_60=di.RIGHT, pb_bp=5.0, pb_opp_bp=-7.0,
    )  # fmt: skip
    base.update(kw)
    return di.DecisionRow(**base)


def frow(**kw: Any) -> dfl.Row:
    d = drow(**kw)
    f = dfl.Features(sigma_open=100.0, sigma_sd=10.0, sigma_source="atm-iv")
    f.sigma_k, f.sigma_widths, f.sigma_mid_bp = dfl.sigma_place(
        dfl.SigmaDay(100.0, 10.0, "atm-iv"), d.range_low, d.range_high, d.close
    )
    return dfl.Row(d, f)


def _fixed(m: float) -> sc.Fit:
    return sc.Fit("C1", "t", {"x": m}, {"x": 9}, [], {"x": None}, lambda *_: m)


def test_the_calibrated_sd_moves_the_sigma_place() -> None:
    r = frow()
    assert r.f.sigma_widths == 0.0  # +1 sigma = 110 is inside 109-110
    (c,) = sc.calibrate_rows([r], {"atm-iv": _fixed(0.8)}, {})
    assert c.f.sigma_sd == 8.0 and c.f.sigma_k == 1
    assert math.isclose(c.f.sigma_widths or 0, 1.0)  # 108 is one width below 109: not near
    assert sc.b3_pick(r) == "sell" and sc.b3_pick(c) is None
    (n,) = sc.calibrate_rows([r], {}, {})  # no fit for the source: no sigma
    assert n.f.sigma_widths is None and n.f.sigma_sd == 10.0


def test_paired_same_rows_give_zero_and_the_verdict() -> None:
    rows = [frow(day=f"2026-11-{d:02d}", time=f"2026-11-{d:02d}T00:05:00+00:00") for d in (2, 3)]
    rows.append(frow(day="2026-11-04", time="2026-11-04T00:05:00+00:00", first_60="up",
                     hit_60=di.WRONG))  # fmt: skip
    x = sc.paired(rows, rows)
    assert x.diff == 0 and x.diff_ci == (0.0, 0.0) and x.pb_diff == 0
    assert math.isclose(x.raw.p or 0, 2 / 3)
    assert sc.verdict(_fixed(0.8), x) == "no"
    worse = sc.calibrate_rows(rows, {"atm-iv": _fixed(0.8)}, {})
    y = sc.paired(rows, worse)
    assert y.cal.resolved == 0 and y.diff is None


def test_analyse_and_render_end_to_end() -> None:
    sets = {"0dte": _days(), "dvol": [replace_set(d) for d in _days()]}
    rows = [frow(day=f"2026-11-{d:02d}", time=f"2026-11-{d:02d}T00:05:00+00:00") for d in (2, 3)]
    rows += [frow(day="2026-12-01", time="2026-12-01T00:05:00+00:00", oos=True)]
    res = sc.analyse(sets, rows, {}, [("2026-12-19", 1.0, 0.37, 1.0, 0.48)], ["a note"])
    text = sc.render(res, date(2026, 10, 7), date(2026, 12, 19))
    assert "### 1. Calibration" in text and "### 3. The payoff" in text and "a note" in text
    assert set(res.verdicts) == {"C1", "C2", "C3"}
    assert res.comparisons > 0
    json.dumps(dfl._json(sc.to_json(res, date(2026, 10, 7), date(2026, 12, 19))))


def replace_set(d: sc.CalDay) -> sc.CalDay:
    from dataclasses import replace

    return replace(d, set="dvol")


def test_the_cli_parses_the_command() -> None:
    a = cli._parser().parse_args(["sigma-calibration", "--no-report", "--no-dvol-fetch"])
    assert a.command == "sigma-calibration" and a.no_dvol_fetch and a.sigma_dir == sc.SIGMA_COPY


def test_the_study_says_when_study_3_s_rows_are_missing(tmp_path: Path) -> None:
    from agentic_daytrade_lab.research.store import ResearchStore

    said: list[str] = []
    code = sc.study(ResearchStore(tmp_path), None, tmp_path, tmp_path, say=said.append)
    assert code == 1 and "direction-filters" in said[0]
