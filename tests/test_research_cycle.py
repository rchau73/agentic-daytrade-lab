"""#232: the halving-cycle label (the clock, the ETF era, the phase rule), the fetch (fixtures,
never the network), the per-day measures on hand-made candles, the study on a synthetic world,
and the weekly report's line."""

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.analyst import cli as analyst_cli
from agentic_daytrade_lab.analyst.narrative import statistics_only
from agentic_daytrade_lab.analyst.report import build_report, markdown
from agentic_daytrade_lab.research import cycle
from agentic_daytrade_lab.research import cycle_label as cl
from agentic_daytrade_lab.research.cli import main as research_main
from agentic_daytrade_lab.research.cross_asset import (
    BTC_UTC,
    NEW_YORK,
    CrossAssetStore,
    parse_chart,
)
from agentic_daytrade_lab.research.store import BINANCE_SPOT, ResearchStore
from tests.research_bars import bars, flat
from tests.test_analyst import fixture_week
from tests.test_analyst import week as analyst_week
from tests.test_cross_asset import NOW, stored_world

# --- the halving clock and the ETF era ----------------------------------------------------------


def test_the_halving_clock() -> None:
    assert cl.halving_of(date(2024, 4, 19)) == date(2020, 5, 11)
    assert cl.halving_of(date(2024, 4, 20)) == date(2024, 4, 20)
    assert cl.months_since(date(2024, 4, 20), date(2026, 12, 21)) == 32
    assert cl.months_since(date(2024, 4, 20), date(2024, 5, 19)) == 0
    assert cl.cycle_year(date(2024, 4, 20)) == 1
    assert cl.cycle_year(date(2025, 4, 20)) == 1  # 365 days: still the first 365.25
    assert cl.cycle_year(date(2025, 4, 21)) == 2
    assert cl.cycle_year(date(2026, 12, 21)) == 3
    assert cl.cycle_year(date(2020, 5, 10)) == 4  # the 2016 cycle's last days
    with pytest.raises(ValueError):
        cl.halving_of(date(2012, 1, 1))


# --- the phase rule -----------------------------------------------------------------------------


def test_the_raw_phase() -> None:
    assert cl.raw_phase(100, None, 0) is None
    assert cl.raw_phase(100, 90, -10) == "bull"
    assert cl.raw_phase(100, 90, -35, "bear") == "recovery"
    assert cl.raw_phase(100, 90, -35, "recovery") == "recovery"
    assert cl.raw_phase(100, 90, -35, "bull") == "correction"  # a fast fall from the top
    assert cl.raw_phase(80, 90, -20) == "bear"
    assert cl.raw_phase(80, 90, -19.9) == "correction"


def path(segments: list[tuple[int, float]], start: float = 100.0) -> dict[date, float]:
    """Daily closes from 2015-01-01: (days, daily % move) segments."""
    out: dict[date, float] = {}
    d, price = date(2015, 1, 1), start
    for days, pct in segments:
        for _ in range(days):
            price *= 1 + pct / 100
            out[d] = price
            d += timedelta(days=1)
    return out


def test_a_bear_is_confirmed_after_14_days_and_a_short_dip_does_not_flip_the_phase() -> None:
    closes = path([(700, 0.3), (5, -8.0), (10, 4.5), (300, 0.3), (120, -1.0), (60, 0.0)])
    by_day = cl.labels(closes)
    days = sorted(by_day)
    assert days[0] == date(2015, 1, 1)
    # the first 199 closes: no average, no phase
    assert by_day[date(2015, 7, 18)].phase is None
    assert by_day[date(2015, 7, 19)].phase == "bull"
    # the 5-day dip (-34 %) is a raw bear or correction for a few days, never confirmed
    dip_start = date(2015, 1, 1) + timedelta(days=700)
    dip = [by_day[dip_start + timedelta(days=k)] for k in range(15)]
    assert any(lab.raw in ("bear", "correction") for lab in dip)
    assert all(lab.phase == "bull" for lab in dip)
    ch = cl.changes(by_day)
    assert [p for _, p in ch] == ["bull", "bear"]
    fall = dip_start + timedelta(days=15 + 300)
    raw_first = min(d for d, lab in by_day.items() if d >= fall and lab.raw == "bear")
    assert ch[1][0] == raw_first + timedelta(days=cl.CONFIRM_DAYS - 1)
    last = by_day[days[-1]]
    assert last.phase == "bear" and last.drawdown_pct < -60 and not last.etf


def test_the_phase_is_causal_a_later_close_changes_nothing_before_it() -> None:
    closes = path([(500, 0.2), (100, -1.0), (100, 0.8)])
    full = cl.labels(closes)
    cut = date(2016, 3, 1)
    partial = cl.labels({d: v for d, v in closes.items() if d <= cut})
    assert all(partial[d] == full[d] for d in partial)
    assert cl.known_at(full, cut) == full[cut - timedelta(days=1)]


def test_the_label_s_line_names_the_phase_the_clock_and_the_era() -> None:
    closes = {date(2024, 4, 20) + timedelta(days=k): 100.0 + k for k in range(300)}
    lab = cl.labels(closes)[max(closes)]
    assert lab.etf and lab.cycle_year == 1 and lab.phase == "bull"
    line = lab.line()
    assert line.startswith("Cycle phase: bull since 2024-11-05")
    assert "halving 2024-04-20 + 9 months, cycle year 1 of 4 · ETF era" in line
    early = cl.labels({date(2016, 8, 1): 600.0})[date(2016, 8, 1)]
    assert "unknown" in early.line() and "before the spot ETFs" in early.line()


# --- the fetch ----------------------------------------------------------------------------------


def chart(days: list[date], closes: list[float | None], utc: bool) -> str:
    zone = UTC if utc else NEW_YORK
    times = [int(datetime(d.year, d.month, d.day, tzinfo=zone).timestamp()) for d in days]
    return json.dumps(
        {"chart": {"result": [{"timestamp": times, "indicators": {"quote": [{"close": closes}]}}]}}
    )


def test_yahoo_s_bars_are_their_day_and_today_s_is_left_out() -> None:
    days = [date(2026, 12, 18), date(2026, 12, 19), date(2026, 12, 20), date(2026, 12, 21)]
    text = chart(days, [1.0, None, 3.0, 4.0], utc=True)
    assert parse_chart(text, date(2026, 12, 21), utc_days=True) == {
        date(2026, 12, 18): 1.0,
        date(2026, 12, 20): 3.0,
    }
    with pytest.raises(ValueError):
        parse_chart('{"chart": {"result": []}}', date(2026, 12, 21), utc_days=False)


def test_the_fetch_asks_fred_first_then_yahoo_once_each_and_only_for_what_is_missing(
    tmp_path: Path,
) -> None:
    store = cl.CycleStore(tmp_path)
    asked: list[str] = []
    pauses: list[float] = []

    def fetch(url: str, query: object) -> str:
        assert isinstance(query, dict)
        asked.append(query.get("id") or url.rsplit("/", 1)[-1])
        if "id" in query:
            if query["id"] == "CBBTCUSD":
                raise RuntimeError("FRED: gave up after 3 attempts")
            return f"observation_date,{query['id']}\n2020-01-02,10\n2020-01-03,11\n"
        return chart([date(2020, 1, 2)], [7000.0], utc=True)

    missing = cl.fetch_history(store, fetch, date(2026, 12, 21), pause=pauses.append)
    assert missing == []
    assert asked == ["NASDAQ100", "SP500", "CBBTCUSD", "BTC-USD"]
    assert pauses == [cl.FETCH_PAUSE_S] * 3
    assert store.read("NASDAQ100") == {date(2020, 1, 2): 10.0, date(2020, 1, 3): 11.0}
    assert set(store.sources(cl.BTC_HISTORY).values()) == {"Yahoo Finance BTC-USD (unofficial)"}
    assert store.path("SP500").is_relative_to(tmp_path / "cycle")
    asked.clear()
    assert cl.fetch_history(store, fetch, date(2026, 12, 21), pause=pauses.append) == []
    assert asked == []  # all stored: no request

    def down(url: str, query: object) -> str:
        raise RuntimeError("down")

    missing = cl.fetch_history(cl.CycleStore(tmp_path / "other"), down, date(2026, 12, 21),
                               pause=lambda s: None)  # fmt: skip
    assert len(missing) == 3 and "FRED NASDAQ100: down" in missing[0]


def test_binance_s_close_wins_over_the_history_and_newer_live_closes_extend_it(
    tmp_path: Path,
) -> None:
    store = cl.CycleStore(tmp_path)
    store.merge(cl.BTC_HISTORY, {date(2020, 1, 1): 1.0, date(2020, 1, 2): 2.0}, "FRED", True)
    merged = cl.daily_closes(store, {date(2020, 1, 2): 2.5, date(2020, 1, 3): 3.0})
    assert merged == {date(2020, 1, 1): 1.0, date(2020, 1, 2): 2.5, date(2020, 1, 3): 3.0}
    CrossAssetStore(tmp_path).merge(
        BTC_UTC, {date(2020, 1, 3): 9.0, date(2020, 1, 4): 4.0}, "live", replace=False
    )
    by_day = cl.load_labels(tmp_path)
    assert by_day[date(2020, 1, 3)].close == 3.0 and by_day[date(2020, 1, 4)].close == 4.0


# --- the per-day measures -----------------------------------------------------------------------


def test_the_day_type_is_the_2026_12_20_split() -> None:
    holidays = {date(2026, 11, 26)}
    assert cycle.day_type(date(2026, 11, 26), holidays) == "holiday weekday"
    assert cycle.day_type(date(2026, 11, 28), holidays) == "weekend"
    assert cycle.day_type(date(2026, 12, 26), holidays) == "holiday weekend"
    assert cycle.day_type(date(2027, 1, 1), holidays) == "holiday weekday"
    assert cycle.day_type(date(2027, 1, 4), holidays) == "weekday"
    assert cycle.day_type(date(2026, 12, 23), holidays) == "weekday"


def test_us_holidays_are_the_weekdays_without_a_close() -> None:
    days = [date(2025, 11, 24) + timedelta(days=k) for k in range(5)]
    closes = {d: 1.0 for d in days if d != date(2025, 11, 27)}
    assert date(2025, 11, 27) in cycle.us_holidays({"NASDAQ100": closes})


def test_crossings_match_the_bot_s_count() -> None:
    from agentic_daytrade_lab.data.indicators import ema, sma

    rng = np.random.default_rng(3)
    closes = 100 + np.cumsum(rng.normal(0, 1, 400))
    assert np.allclose(cycle.ema(closes, 9)[8:], np.array(ema(list(closes), 9)[8:], float))
    assert np.allclose(cycle.sma(closes, 20)[19:], np.array(sma(list(closes), 20)[19:], float))
    flags = cycle.crossing_flags(closes)
    diff = cycle.ema(closes, 9) - cycle.sma(closes, 20)
    signs = np.sign(diff[19:])
    assert flags.sum() == int(np.sum(signs[1:] != signs[:-1]))


def test_a_failed_breakout_is_a_stop_hunt_and_a_held_one_is_not() -> None:
    rows = flat(100.0, 30)
    rows += [(100.0, 101.0, 100.0, 101.0, 1.0)]  # breakout up (close above 100)
    rows += [(101.0, 101.0, 99.5, 99.5, 1.0)]  # back below within 30 minutes: a hunt
    rows += flat(99.5, 40)
    rows += [(99.5, 99.5, 98.0, 98.0, 1.0)]  # breakout down (close below 99.5)
    rows += flat(98.0, 10)  # held
    b = bars(rows, seconds=300)
    at, hunt = cycle.breakouts(b)
    # 31: the close back to 99.5 is itself below the last 2 hours' low (100): a down breakout,
    # which held; 72 is not the same move as 31 (41 candles later)
    assert list(at) == [30, 31, 72] and list(hunt) == [True, False, False]


def two_days() -> list[tuple[float, float, float, float, float]]:
    rows = flat(100.0, 288)
    rows[100] = (100.0, 102.0, 99.0, 100.0, 1.0)
    return rows + flat(100.0, 200)  # the second day is incomplete


def test_day_stats_measure_complete_days_and_list_the_incomplete() -> None:
    start = datetime(2026, 12, 14, tzinfo=UTC)
    labels = cl.labels({date(2026, 12, 13): 1.0})
    stats, incomplete = cycle.day_stats(bars(two_days(), start, 300), labels, set())
    assert incomplete == [date(2026, 12, 15)]
    (day,) = stats
    assert day.day == date(2026, 12, 14) and day.day_type == "weekday"
    assert math.isclose(day.range_pct, 3.0)
    assert day.rv_pct == 0.0 and day.crossings == 0
    assert day.label is not None and day.label.day == date(2026, 12, 13)
    assert day.era == "ETF era" and day.phase == "unknown"


# --- statistics ---------------------------------------------------------------------------------


def test_the_block_bootstrap_ratio_and_the_correlation_interval() -> None:
    rng = np.random.default_rng(1)
    a = rng.normal(2.0, 0.1, 200)
    b = rng.normal(1.0, 0.1, 200)
    ci = cycle.block_ci(list(a), list(b), lambda v: float(np.median(v)))
    assert ci is not None and abs(ci[0] - 2) < 0.05 and ci[1] < ci[0] < ci[2]
    assert cycle.block_ci([1.0] * 10, list(b), lambda v: float(np.median(v))) is None
    x = rng.normal(0, 1, 500)
    r = cycle.corr_ci(x, x + rng.normal(0, 1, 500))
    assert r is not None and r[1] < 1 / math.sqrt(2) < r[2] and r[3] == 500


# --- the study on a synthetic world and the command ---------------------------------------------


def synthetic_store(root: Path) -> None:
    """2 years of 5-minute candles from 2024-01-01 (a rise, then a fall), and the history."""
    rng = np.random.default_rng(232)
    start = datetime(2024, 1, 1, tzinfo=UTC)
    n = 288 * 300
    drift = np.where(np.arange(n) < n // 2, 1.2e-5, -1.5e-5)
    closes = 40_000 * np.exp(np.cumsum(drift + rng.normal(0, 1.5e-3, n)))
    opens = np.r_[40_000, closes[:-1]]
    spread = np.abs(rng.normal(0, 5e-4, n)) * closes
    rows = [
        (float(o), float(max(o, c) + s), float(min(o, c) - s), float(c), 1.0)
        for o, c, s in zip(opens, closes, spread, strict=True)
    ]
    del rows[288 * 100 + 5]  # a maintenance gap: that day is incomplete
    b = bars(rows[: 288 * 100 + 5], start, 300)
    tail = bars(rows[288 * 100 + 5 :], start + timedelta(minutes=5 * (288 * 100 + 6)), 300)
    store = ResearchStore(root)
    for part in (b, tail):
        import pyarrow as pa

        from agentic_daytrade_lab.research.store import SCHEMA

        table = pa.table(
            {
                "start": pa.array(part.t * 1000, pa.timestamp("ms", tz="UTC")),
                "open": part.o,
                "high": part.h,
                "low": part.low,
                "close": part.c,
                "volume": part.v,
                "buy_volume": pa.nulls(len(part), pa.float64()),
                "sell_volume": pa.nulls(len(part), pa.float64()),
                "trades": pa.nulls(len(part), pa.int64()),
            },
            schema=SCHEMA,
        )
        store.write_table(BINANCE_SPOT, timedelta(minutes=5), table)
    cyc = cl.CycleStore(root)
    history = {date(2023, 1, 1) + timedelta(days=k): 20_000 * 1.0015**k for k in range(365)}
    cyc.merge(cl.BTC_HISTORY, history, "synthetic", replace=True)
    days = [date(2023, 1, 2) + timedelta(days=k) for k in range(300 + 365)]
    us = [d for d in days if d.weekday() < 5 and d != date(2024, 7, 4)]
    ndx = np.exp(np.cumsum(rng.normal(0, 0.01, len(us)))) * 16_000
    cyc.merge("NASDAQ100", dict(zip(us, map(float, ndx), strict=True)), "synthetic", True)
    cyc.merge("SP500", dict(zip(us, map(float, ndx / 3), strict=True)), "synthetic", True)


def test_the_cycle_command_writes_the_report_and_only_its_own_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cycle, "BOOT", 200)
    synthetic_store(tmp_path / "rs")
    report = tmp_path / "halving-cycle.md"
    before = {p for p in (tmp_path / "rs").rglob("*") if p.is_file()}
    argv = ["--root", str(tmp_path / "rs"), "cycle", "--no-fetch", "--report", str(report)]
    assert research_main(argv) == 0
    out = capsys.readouterr().out
    assert "### 1. The phase rule against the owner's reading" in out
    assert "1 incomplete days left out (2024-04-10)" in out
    for heading in ("### 2.", "### 3.", "### 4.", "### 5.", "### 6."):
        assert heading in out
    written = {p for p in (tmp_path / "rs").rglob("*") if p.is_file()} - before
    assert written and all(p.is_relative_to(tmp_path / "rs" / "cycle") for p in written)
    body = json.loads(report.with_suffix(".json").read_text())
    assert body["study"] == "halving-cycle" and body["findings"]
    assert {"phase_rule", "by_phase", "weekend_holiday", "open_levels", "correlation"} <= set(body)
    assert "2024, year 1" in body["cycle_years"]["years"]


# --- the weekly report ---------------------------------------------------------------------------


def test_the_week_s_report_carries_the_cycle_line(tmp_path: Path) -> None:
    research = tmp_path / "research"
    stored_world(research)
    closes = {date(2024, 4, 20) + timedelta(days=k): 60_000.0 + 10 * k for k in range(900)}
    cl.CycleStore(research).merge(cl.BTC_DAILY, closes, "synthetic", replace=True)
    roots = analyst_cli.Roots(tmp_path, tmp_path, tmp_path, tmp_path, research=research)
    week = analyst_cli.markets("week", date(2026, 12, 20), roots, NOW)
    assert week is not None and week.cycle is not None
    assert "cycle year 3 of 4 · ETF era (as of the close of 2026-10-06)" in week.cycle
    fixture_week(tmp_path)
    stats = analyst_week(tmp_path, tmp_path / "studies")
    text = markdown(build_report(stats, statistics_only("no model asked"), NOW, markets=week))
    assert "## BTC and markets\n\nCycle phase: bull since" in text


def test_without_closes_the_line_says_how_to_get_them(tmp_path: Path) -> None:
    assert "run `adl-research cycle`" in cl.week_line(tmp_path, date(2026, 12, 20))
