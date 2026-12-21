"""#232: what changes with the halving cycle's phase and the ETF era, on 72 months of candles.

The label is `cycle_label` (the halving clock, the ETF era, the market phase and its rule). This
study, run once (`run`), measures on the Binance spot 5-minute candles, per complete UTC day (288
candles; the incomplete days, the 2021 and 2023 maintenance gaps and the first and last partial
days, are left out and listed), by the phase known at the day's open and before / in the ETF
era:

- the high-low range and the realised volatility (sqrt of the summed squared 5-minute log moves);
- the weekend and holiday split (the 2026-12-20 method: weekday, weekend, holiday weekday,
  holiday weekend; a holiday is an NYSE holiday or 24 Dec - 1 Jan);
- the stop-hunt rate: a **breakout** is a 5-minute close beyond the last 2 hours' high (low), a
  new one only after an hour without one on that side; a **stop hunt** is a breakout with a
  close back past the broken level within 30 minutes (a documented proxy);
- trend persistence: EMA 9 / SMA 20 crossings per day and the **lateral share** (the share of
  the day's candles where the owner's lateral test, 2+ crossings in the last 12 candles, #222,
  holds);
- the reaction at the open's 0 / ±1 / ±2 / ±3 % levels (#231's grid and event study, ± 0.30 %
  zones, 3 controls a level 0.10-0.50 points away), and how often ±1 / ±2 / ±3 % is reached;
- BTC's daily correlation with the Nasdaq-100 and the S&P 500 (US close to US close).

Then the cycle question on daily closes from 2016: each cycle year of the 2016, 2020 and 2024
cycles (return, deepest drawdown from the cycle's high, volatility against the Nasdaq-100's,
weekly correlation with it), and the timing of each cycle's high and the low after it.

    adl-research --root research-data cycle --report docs/research/halving-cycle.md

Light: one process, `nice -n 19`; it pauses while the 1-minute load is above 10 (`breathe`).
"""

import logging
import math
import os
import random
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.research import open_levels
from agentic_daytrade_lab.research.cross_asset import Closes, Fetch, btc_closes, moves, trading_days
from agentic_daytrade_lab.research.cycle_label import (
    BTC_HISTORY,
    DAY_S,
    EQUITIES,
    ETF_START,
    HALVINGS,
    PHASES,
    CycleLabel,
    CycleStore,
    changes,
    cycle_year,
    daily_closes,
    fetch_history,
    known_at,
    labels,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    Bars,
    Finding,
    ResearchStore,
    finding,
    write_report,
)

log = logging.getLogger(__name__)

BARS_PER_DAY = 288
FIVE_S = 300
BREAK_LOOKBACK = 24
"""A breakout: a 5-minute close beyond the last 2 hours' high or low."""
HUNT_BARS = 6
"""A stop hunt: a close back inside, past the broken level, within 30 minutes."""
BREAK_COOLDOWN = 12
"""A breakout on the same side within the hour before is the same move, not a new one."""
LATERAL_WINDOW = 12
LATERAL_CROSSES = 2
"""The owner's lateral test (#222): 2 or more EMA 9 / SMA 20 crossings in the last hour."""
YEAR_END = ((12, 24), (1, 1))
"""The bot's year-end window (`ADL_YEAR_END_WINDOW`, 24 Dec - 1 Jan), quiet like a holiday."""
GRID = (0.0, 1.0, 2.0, 3.0)
ZONE = 0.30
CONTROLS = 3
CONTROL_RANGE = (0.10, 0.50)
SEED = 232
BOOT = 2000
BLOCK_DAYS = 20
MIN_DAYS = 30
MAX_LOAD = 10.0
Z95 = 1.959964

OWNER_READING = {
    2021: "bull",
    2022: "bear",
    2023: "recovery",
    2024: "bull",
    2025: "half bull, then bear by December",
    2026: "bear",
}


# --------------------------------------------------------------------------- per-day measures


@dataclass(frozen=True)
class DayStats:
    day: date
    open: float
    range_pct: float
    rv_pct: float
    crossings: int
    lateral_share: float
    breakouts: int
    hunts: int
    day_type: str
    label: CycleLabel | None

    @property
    def phase(self) -> str:
        return self.label.phase if self.label and self.label.phase else "unknown"

    @property
    def era(self) -> str:
        return "ETF era" if self.day >= ETF_START else "before the ETFs"


def day_type(day: date, holidays: set[date]) -> str:
    """The 2026-12-20 split: weekday or weekend, and whether it is a holiday (an NYSE holiday or
    the year-end window)."""
    (m1, d1), (m2, d2) = YEAR_END
    year_end = (day.month, day.day) >= (m1, d1) or (day.month, day.day) <= (m2, d2)
    holiday = day in holidays or year_end
    weekend = day.weekday() >= 5
    return ("holiday " if holiday else "") + ("weekend" if weekend else "weekday")


def us_holidays(equities: Mapping[str, Closes]) -> set[date]:
    """NYSE holidays: weekdays inside the fetched span with neither an S&P 500 nor a Nasdaq-100
    close, and the config's list."""
    days = set(trading_days(equities))
    out = set(NYSE_HOLIDAYS)
    if not days:
        return out
    d, last = min(days), max(days)
    while d <= last:
        if d.weekday() < 5 and d not in days:
            out.add(d)
        d += timedelta(days=1)
    return out


def ema(x: np.ndarray, period: int) -> np.ndarray:
    """`data.indicators.ema` on an array: seeded with the first `period` values' mean."""
    out = np.full(len(x), np.nan)
    if len(x) < period:
        return out
    alpha = 2 / (period + 1)
    current = float(x[:period].mean())
    out[period - 1] = current
    for i in range(period, len(x)):
        current += alpha * (float(x[i]) - current)
        out[i] = current
    return out


def sma(x: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= period:
        out[period - 1 :] = sliding_window_view(x, period).mean(axis=1)
    return out


def crossing_flags(closes: np.ndarray) -> np.ndarray:
    """Per bar, 1 when EMA 9 - SMA 20 changed sign since the bar before (a zero keeps the sign
    before, as `trading.pullback.crossings`)."""
    diff = ema(closes, 9) - sma(closes, 20)
    out = np.zeros(len(closes), np.int64)
    sign = 0
    for i, d in enumerate(diff):
        if not math.isfinite(d):
            continue
        now = 1 if d > 1e-12 else -1 if d < -1e-12 else sign
        if sign and now and now != sign:
            out[i] = 1
        sign = now or sign
    return out


def breakouts(bars: Bars) -> tuple[np.ndarray, np.ndarray]:
    """(the bar of each breakout, whether it was a stop hunt): a 5-minute close beyond the last
    2 hours' high (low), a new one only after an hour without one on that side; a hunt when a
    close within the next 30 minutes is back past the broken level. Only on contiguous candles."""
    n = len(bars)
    at: list[int] = []
    hunt: list[bool] = []
    if n <= BREAK_LOOKBACK + HUNT_BARS:
        return np.zeros(0, np.int64), np.zeros(0, bool)
    hi = sliding_window_view(bars.h, BREAK_LOOKBACK).max(axis=1)
    lo = sliding_window_view(bars.low, BREAK_LOOKBACK).min(axis=1)
    last = {1: -(10**9), -1: -(10**9)}
    for i in range(BREAK_LOOKBACK, n - HUNT_BARS):
        if bars.t[i] - bars.t[i - BREAK_LOOKBACK] != BREAK_LOOKBACK * FIVE_S:
            continue
        if bars.t[i + HUNT_BARS] - bars.t[i] != HUNT_BARS * FIVE_S:
            continue
        level_hi, level_lo = hi[i - BREAK_LOOKBACK], lo[i - BREAK_LOOKBACK]
        nxt = bars.c[i + 1 : i + 1 + HUNT_BARS]
        for side, broken, back in (
            (1, bars.c[i] > level_hi, bool(np.any(nxt < level_hi))),
            (-1, bars.c[i] < level_lo, bool(np.any(nxt > level_lo))),
        ):
            if not broken:
                continue
            if i - last[side] > BREAK_COOLDOWN:
                at.append(i)
                hunt.append(back)
            last[side] = i
    return np.array(at, np.int64), np.array(hunt, bool)


def day_stats(
    bars: Bars,
    by_day: Mapping[date, CycleLabel],
    holidays: set[date],
    breathe: Callable[[], None] = lambda: None,
) -> tuple[list[DayStats], list[date]]:
    """Per complete UTC day, the measures; and the incomplete days left out."""
    breathe()
    flags = crossing_flags(bars.c)
    window = sliding_window_view(np.r_[np.zeros(LATERAL_WINDOW - 1, np.int64), flags], 12)
    lateral = window.sum(axis=1) >= LATERAL_CROSSES
    breathe()
    b_at, b_hunt = breakouts(bars)
    b_day = bars.t[b_at] // DAY_S if len(b_at) else np.zeros(0, np.int64)
    prev = np.r_[bars.o[:1], bars.c[:-1]]
    contiguous = np.r_[False, np.diff(bars.t) == FIVE_S]
    ret = np.log(bars.c / np.where(contiguous, prev, bars.o))
    day_n = bars.t // DAY_S
    starts = np.flatnonzero(np.r_[True, day_n[1:] != day_n[:-1]])
    ends = np.r_[starts[1:], len(bars)]
    out: list[DayStats] = []
    incomplete: list[date] = []
    for k, (a, b) in enumerate(zip(starts, ends, strict=True)):
        if k % 200 == 0:
            breathe()
        day = datetime.fromtimestamp(int(day_n[a]) * DAY_S, UTC).date()
        if b - a != BARS_PER_DAY:
            incomplete.append(day)
            continue
        first, last_b = np.searchsorted(b_day, day_n[a]), np.searchsorted(b_day, day_n[a] + 1)
        o = float(bars.o[a])
        out.append(
            DayStats(
                day=day,
                open=o,
                range_pct=(float(bars.h[a:b].max()) - float(bars.low[a:b].min())) / o * 100,
                rv_pct=math.sqrt(float(np.sum(ret[a:b] ** 2))) * 100,
                crossings=int(flags[a:b].sum()),
                lateral_share=float(lateral[a:b].mean()),
                breakouts=int(last_b - first),
                hunts=int(b_hunt[first:last_b].sum()),
                day_type=day_type(day, holidays),
                label=known_at(by_day, day),
            )
        )
    return out, incomplete


# --------------------------------------------------------------------------- statistics


def block_ci(
    a: Sequence[float],
    b: Sequence[float],
    stat: Callable[[np.ndarray], float],
    seed: int = SEED,
    reps: int | None = None,
) -> tuple[float, float, float] | None:
    """stat(a) / stat(b) and its 95 % interval from a moving-block bootstrap (blocks of 20
    days, in day order), because calm and wild days come in runs."""
    x, y = np.asarray(a, np.float64), np.asarray(b, np.float64)
    if len(x) < MIN_DAYS or len(y) < MIN_DAYS or stat(y) == 0:
        return None
    rng = np.random.default_rng(seed)
    reps = BOOT if reps is None else reps

    def resample(v: np.ndarray) -> np.ndarray:
        block = min(BLOCK_DAYS, len(v))
        count = math.ceil(len(v) / block)
        starts = rng.integers(0, len(v) - block + 1, count)
        return np.concatenate([v[s : s + block] for s in starts])[: len(v)]

    ratios = []
    for _ in range(reps):
        den = stat(resample(y))
        if den:
            ratios.append(stat(resample(x)) / den)
    lo, hi = np.percentile(ratios, [2.5, 97.5])
    return stat(x) / stat(y), float(lo), float(hi)


def median(v: Iterable[float]) -> float:
    arr = np.asarray(list(v), np.float64)
    return float(np.median(arr)) if len(arr) else math.nan


def corr_ci(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float, int] | None:
    """Pearson's r of the days both have, with a Fisher-z 95 % interval."""
    ok = np.isfinite(x) & np.isfinite(y)
    n = int(ok.sum())
    if n < MIN_DAYS:
        return None
    r = float(np.corrcoef(x[ok], y[ok])[0, 1])
    z, se = math.atanh(max(min(r, 0.999999), -0.999999)), 1 / math.sqrt(n - 3)
    return r, math.tanh(z - Z95 * se), math.tanh(z + Z95 * se), n


def fmt(v: float | None, digits: int = 2) -> str:
    return "-" if v is None or not math.isfinite(v) else f"{v:.{digits}f}"


def signed(v: float | None, digits: int = 2) -> str:
    return "-" if v is None or not math.isfinite(v) else f"{v:+.{digits}f}"


# --------------------------------------------------------------------------- the study


@dataclass
class Inputs:
    bars: Bars
    daily: Closes
    btc_ny: Closes
    btc_utc: Closes
    equities: dict[str, Closes]
    missing: list[str] = field(default_factory=list)


def breathe() -> None:
    """Wait while the machine is busy (the live bot runs here): 1-minute load above 10."""
    while os.getloadavg()[0] > MAX_LOAD:
        log.warning("load %.1f > %.0f: pausing 60 s", os.getloadavg()[0], MAX_LOAD)
        time.sleep(60)


def gather(research: ResearchStore, fetch: Fetch | None, refresh: bool = False) -> Inputs:
    cyc = CycleStore(research.root)
    today = datetime.now(UTC).date()
    missing = fetch_history(cyc, fetch, today, refresh) if fetch is not None else []
    bars = research.load(BINANCE_SPOT, timedelta(minutes=5))
    if len(bars) == 0:
        raise ValueError("no 5-minute Binance candles in the research store")
    first = datetime.fromtimestamp(int(bars.t[0]), UTC).date()
    last = datetime.fromtimestamp(int(bars.t[-1]), UTC).date()
    days = [first + timedelta(days=k) for k in range((last - first).days + 1)]
    ny, utc = btc_closes(bars.t, bars.c, FIVE_S, days)
    daily = daily_closes(cyc, utc)
    equities = {s: cyc.read(s) for s in EQUITIES}
    missing += [f"{s}: not in the cycle store" for s, v in equities.items() if not v]
    if not cyc.read(BTC_HISTORY):
        missing.append("BTC's history before the candles: none, so no label before their 200th day")
    return Inputs(bars, daily, ny, utc, equities, missing)


def study(inp: Inputs, pace: Callable[[], None] = lambda: None) -> tuple[str, dict[str, Any]]:
    """The report's results block and the sidecar's details."""
    by_day = labels(inp.daily)
    holidays = us_holidays(inp.equities)
    stats, incomplete = day_stats(inp.bars, by_day, holidays, pace)
    sections: list[list[str]] = []
    extra: dict[str, Any] = {}
    findings: list[Finding] = []

    lines, data = rule_section(by_day, stats)
    sections.append(lines)
    extra["phase_rule"] = data
    lines, data, f = phase_section(stats, incomplete)
    sections.append(lines)
    extra["by_phase"] = data
    findings += f
    lines, data = weekend_section(stats)
    sections.append(lines)
    extra["weekend_holiday"] = data
    pace()
    lines, data = levels_section(inp.bars, stats)
    sections.append(lines)
    extra["open_levels"] = data
    lines, data, f = correlation_section(inp, by_day)
    sections.append(lines)
    extra["correlation"] = data
    findings += f
    lines, data, f = cycle_section(inp, by_day, stats)
    sections.append(lines)
    extra["cycle_years"] = data
    findings += f
    if inp.missing:
        sections.append(["**Missing:** " + "; ".join(inp.missing)])
    last = by_day[max(by_day)]
    extra["now"] = {
        "day": last.day.isoformat(),
        "phase": last.phase,
        "since": last.phase_since.isoformat() if last.phase_since else None,
        "halving": last.halving.isoformat(),
        "months": last.months,
        "cycle_year": last.cycle_year,
        "etf": last.etf,
        "line": last.line(),
    }
    extra["findings"] = findings
    return "\n\n".join("\n".join(s) for s in sections), extra


# --- 1. the rule against the owner's reading -------------------------------------------------


def rule_section(
    by_day: Mapping[date, CycleLabel], stats: Sequence[DayStats]
) -> tuple[list[str], dict[str, Any]]:
    lines = [
        "### 1. The phase rule against the owner's reading",
        "",
        "Share of the year's days in each confirmed phase (labels from the daily closes; 2026 "
        "to the last close).",
        "",
        "| year | bull | correction | bear | recovery | the rule's majority | the owner |",
        "|---|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {"by_year": {}, "changes": []}
    years = sorted({d.year for d in by_day if d.year >= 2016})
    for year in years:
        labs = [lab for d, lab in by_day.items() if d.year == year and lab.phase]
        if not labs:
            continue
        share = {p: sum(lab.phase == p for lab in labs) / len(labs) for p in PHASES}
        top = max(share, key=lambda p: share[p])
        owner = OWNER_READING.get(year, "")
        lines.append(
            f"| {year} | "
            + " | ".join(f"{share[p] * 100:.0f} %" for p in PHASES)
            + f" | {top} | {owner} |"
        )
        data["by_year"][str(year)] = {"share": share, "majority": top, "owner": owner}
    first_change = date(2016, 7, 1)
    ch = [(d, p) for d, p in changes(by_day) if d >= first_change]
    lines += [
        "",
        "**The phase's changes since the 2016 halving** (the day it was confirmed; 14 days "
        "after the raw phase changed):",
        "",
        "| from | phase | BTC close | drawdown from the high |",
        "|---|---|---|---|",
    ]
    for d, p in ch:
        lab = by_day[d]
        lines.append(f"| {d} | {p} | {lab.close:,.0f} | {lab.drawdown_pct:.0f} % |")
        data["changes"].append({"day": d.isoformat(), "phase": p})
    by_month: dict[str, str] = {}
    for d, lab in sorted(by_day.items()):
        if d.year >= 2025 and lab.phase:
            by_month[f"{d:%Y-%m}"] = lab.phase
    lines += [
        "",
        "**2025-2026 month by month** (the phase at each month's last close): "
        + ", ".join(f"{m} {p}" for m, p in by_month.items())
        + ".",
    ]
    data["months_2025_2026"] = by_month
    return lines, data


# --- 2. what changes with the phase -----------------------------------------------------------


def _rate(hunts: int, breaks: int) -> str:
    return f"{hunts / breaks * 100:.0f} % ({breaks:,})" if breaks else "-"


def _group_row(name: str, days: Sequence[DayStats]) -> tuple[str, dict[str, Any]]:
    br = sum(d.breakouts for d in days)
    hu = sum(d.hunts for d in days)
    row = {
        "days": len(days),
        "range_pct": median(d.range_pct for d in days),
        "rv_pct": median(d.rv_pct for d in days),
        "crossings": median(d.crossings for d in days),
        "lateral_share": float(np.mean([d.lateral_share for d in days])) if days else None,
        "hunt_rate": hu / br if br else None,
        "breakouts": br,
    }
    text = (
        f"| {name} | {len(days):,} | {fmt(row['range_pct'])} | {fmt(row['rv_pct'])} | "
        f"{fmt(row['crossings'], 0)} | "
        f"{fmt(None if row['lateral_share'] is None else row['lateral_share'] * 100, 0)} % | "
        f"{_rate(hu, br)} |"
    )
    return text, row


GROUP_HEADER = [
    "| group | days | range p50 [%] | realised vol p50 [%/day] | EMA 9 / SMA 20 crossings "
    "p50 [/day] | lateral share | stop hunts / breakouts |",
    "|---|---|---|---|---|---|---|",
]


def phase_section(
    stats: Sequence[DayStats], incomplete: Sequence[date]
) -> tuple[list[str], dict[str, Any], list[Finding]]:
    first, last = stats[0].day, stats[-1].day
    lines = [
        "### 2. What changes with the phase (5-minute Binance spot candles)",
        "",
        f"{len(stats):,} complete UTC days, {first} → {last}; {len(incomplete)} incomplete days "
        f"left out ({', '.join(str(d) for d in incomplete)}). The phase is the one known at "
        "the day's 00:00 UTC open (the day before's close).",
        "",
        *GROUP_HEADER,
    ]
    data: dict[str, Any] = {}
    findings: list[Finding] = []
    groups: dict[str, list[DayStats]] = {"all": list(stats)}
    for era in ("before the ETFs", "ETF era"):
        groups[era] = [d for d in stats if d.era == era]
    for p in (*PHASES, "unknown"):
        groups[p] = [d for d in stats if d.phase == p]
        for era in ("before the ETFs", "ETF era"):
            groups[f"{p}, {era}"] = [d for d in stats if d.phase == p and d.era == era]
    for name, days in groups.items():
        if not days:
            continue
        text, row = _group_row(name, days)
        lines.append(text)
        data[name] = row
    lines += [
        "",
        "**ETF era / before, same phase** (ratio of medians, 95 % interval from a 20-day block "
        "bootstrap):",
        "",
        "| phase | range | realised vol | crossings |",
        "|---|---|---|---|",
    ]
    ratios: dict[str, Any] = {}
    for p in ("all", *PHASES):
        pick = (lambda d: True) if p == "all" else (lambda d, p=p: d.phase == p)
        post = [d for d in stats if d.era == "ETF era" and pick(d)]
        pre = [d for d in stats if d.era != "ETF era" and pick(d)]
        cells = []
        for key in ("range_pct", "rv_pct", "crossings"):
            ci = block_ci(
                [float(getattr(d, key)) for d in post],
                [float(getattr(d, key)) for d in pre],
                lambda v: float(np.median(v)),
            )
            cells.append("-" if ci is None else f"{ci[0]:.2f} ({ci[1]:.2f}, {ci[2]:.2f})")
            if ci is not None:
                ratios[f"{p}: {key}"] = ci
                if key != "crossings":
                    findings.append(
                        finding(
                            f"{p}: median {key.removesuffix('_pct')} ETF era / before",
                            ci[0],
                            "ratio",
                            len(post) + len(pre),
                            ci[1],
                            ci[2],
                            "20-day block bootstrap, 95 %",
                        )
                    )
        lines.append(f"| {p} | " + " | ".join(cells) + " |")
    data["etf_ratio"] = ratios
    lines += [
        "",
        "**By cycle year, 5-minute measures** (cycle 2020 from 2020-12-21; cycle 2024 to today):",
        "",
        *GROUP_HEADER,
    ]
    for h in HALVINGS[2:]:
        for y in (1, 2, 3, 4):
            days = [
                d for d in stats if d.label and d.label.halving == h and d.label.cycle_year == y
            ]
            if days:
                text, row = _group_row(f"cycle {h.year}, year {y}", days)
                lines.append(text)
                data[f"cycle {h.year}, year {y}"] = row
    return lines, data, findings


# --- the weekend and holiday split -------------------------------------------------------------

DAY_TYPES = ("weekday", "weekend", "holiday weekday", "holiday weekend")


def weekend_section(stats: Sequence[DayStats]) -> tuple[list[str], dict[str, Any]]:
    lines = [
        "### 3. Weekends and holidays (the 2026-12-20 split), by phase and era",
        "",
        "Median high-low range [%] and stop hunts / breakouts (breakouts) per day type. Holiday = "
        "an NYSE holiday (a weekday without an index close) or 24 Dec - 1 Jan.",
        "",
        "| group | " + " | ".join(DAY_TYPES) + " | weekend / weekday range |",
        "|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    groups: list[tuple[str, Callable[[DayStats], bool]]] = [
        ("all", lambda d: True),
        ("before the ETFs", lambda d: d.era == "before the ETFs"),
        ("ETF era", lambda d: d.era == "ETF era"),
        *[(p, lambda d, p=p: d.phase == p) for p in PHASES],
        *[
            (f"{p}, {e}", lambda d, p=p, e=e: d.phase == p and d.era == e)
            for p in ("bull", "bear")
            for e in ("before the ETFs", "ETF era")
        ],
    ]
    for name, pick in groups:
        days = [d for d in stats if pick(d)]
        cells = []
        row: dict[str, Any] = {}
        for t in DAY_TYPES:
            sub = [d for d in days if d.day_type == t]
            br = sum(d.breakouts for d in sub)
            hu = sum(d.hunts for d in sub)
            rng = median(d.range_pct for d in sub)
            row[t] = {"days": len(sub), "range_pct": rng, "hunt_rate": hu / br if br else None}
            cells.append(f"{fmt(rng)} · {_rate(hu, br)} · {len(sub)} d" if sub else "-")
        wd = [d.range_pct for d in days if d.day_type == "weekday"]
        we = [d.range_pct for d in days if d.day_type == "weekend"]
        ci = block_ci(we, wd, lambda v: float(np.median(v)))
        row["weekend_over_weekday"] = ci
        ratio = "-" if ci is None else f"{ci[0]:.2f} ({ci[1]:.2f}, {ci[2]:.2f})"
        lines.append(f"| {name} | " + " | ".join(cells) + f" | {ratio} |")
        data[name] = row
    return lines, data


# --- the open's % levels -----------------------------------------------------------------------


def levels_section(bars: Bars, stats: Sequence[DayStats]) -> tuple[list[str], dict[str, Any]]:
    """#231's event study (the open's 0 / ±1 / ±2 / ±3 %, ± 0.30 % zones, 3 controls a level
    0.10-0.50 points away) on every complete day, split by phase and era."""
    by_day = {d.day: d for d in stats}
    rng = random.Random(SEED)
    cases: list[tuple[DayStats, open_levels.Touch]] = []
    reach: dict[str, dict[float, list[bool]]] = {}
    for k, day in enumerate(open_levels.days_from_bars(bars)):
        if k % 200 == 0:
            breathe()
        st = by_day.get(day.day)
        if st is None:
            continue
        lv = open_levels.day_levels(day.open, rng, CONTROLS, GRID, CONTROL_RANGE)
        cases += [(st, t) for t in open_levels.touches(day, lv, ZONE)]
        hi = max(c.high for c in day.candles)
        lo = min(c.low for c in day.candles)
        for key in ("all", st.phase, st.era, f"{st.phase}, {st.era}"):
            r = reach.setdefault(key, {})
            for pct in (1.0, 2.0, 3.0):
                r.setdefault(pct, []).append(
                    hi >= day.open * (1 + pct / 100) or lo <= day.open * (1 - pct / 100)
                )
    lines = [
        "### 4. The open's % levels (#231's 1 % grid), by phase and era",
        "",
        "Reversal rate = reversals / (reversals + breaks) at the open's 0 / ±1 / ±2 / ±3 % "
        "(a reversal: 0.30 % of the level back from it before a 5-minute close beyond), against "
        f"{CONTROLS} controls per level 0.10-0.50 points away (seed {SEED}). Reached = the day's "
        "high or low reached ±k % (either side).",
        "",
        "| group | % levels (resolved) | controls (resolved) | difference, pts (95 % CI) | "
        "verdict | reached ±1 / ±2 / ±3 % |",
        "|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    names = ["all", "before the ETFs", "ETF era", *PHASES]
    names += [f"{p}, {e}" for p in ("bull", "bear") for e in ("before the ETFs", "ETF era")]
    for name in names:

        def pick(st: DayStats, name: str = name) -> bool:
            if name == "all":
                return True
            if "," in name:
                p, e = name.split(", ")
                return st.phase == p and st.era == e
            return st.era == name if "ETF" in name else st.phase == name

        sub = [t for st, t in cases if pick(st)]
        a = open_levels.rate(t for t in sub if not t.level.control)
        c = open_levels.rate(t for t in sub if t.level.control)
        ci = open_levels.difference_ci(a, c)
        r = reach.get(name, {})
        reached = " / ".join(f"{np.mean(r[p]) * 100:.0f} %" for p in (1.0, 2.0, 3.0)) if r else "-"
        diff = "-" if ci is None else f"{ci[0] * 100:+.1f} ({ci[1] * 100:+.1f}, {ci[2] * 100:+.1f})"
        lines.append(
            f"| {name} | {fmt(None if a.rate is None else a.rate * 100, 1)} % ({a.resolved:,}) | "
            f"{fmt(None if c.rate is None else c.rate * 100, 1)} % ({c.resolved:,}) | {diff} | "
            f"{open_levels.verdict(a, c)} | {reached} |"
        )
        data[name] = {
            "rate": a.rate,
            "controls": c.rate,
            "n": a.resolved,
            "diff": None if ci is None else list(ci),
            "verdict": open_levels.verdict(a, c),
            "reached": {f"{p:g}": float(np.mean(v)) for p, v in r.items()},
        }
    return lines, data


# --- correlation with the Nasdaq-100 and the S&P 500 ------------------------------------------


def correlation_section(
    inp: Inputs, by_day: Mapping[date, CycleLabel]
) -> tuple[list[str], dict[str, Any], list[Finding]]:
    days = [d for d in trading_days(inp.equities) if d >= min(inp.btc_ny, default=date.max)]
    btc = moves(inp.btc_ny, days, "log")
    eq = {s: moves(inp.equities[s], days, "log") for s in EQUITIES}
    lines = [
        "### 5. BTC's daily correlation with the Nasdaq-100 and the S&P 500",
        "",
        "Log moves on US trading days, BTC from US close (16:00 New York) to US close, so a "
        "Monday holds the weekend; Pearson r with a Fisher 95 % interval; beta to the "
        "Nasdaq-100 = cov / var. The phase is the one known at the day's open.",
        "",
        "| group | days | r Nasdaq-100 (95 % CI) | r S&P 500 (95 % CI) | beta to the Nasdaq-100 |",
        "|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    findings: list[Finding] = []

    def phase_of(d: date) -> str:
        lab = known_at(by_day, d)
        return lab.phase if lab and lab.phase else "unknown"

    groups: list[tuple[str, Callable[[date], bool]]] = [
        ("all", lambda d: True),
        ("before the ETFs", lambda d: d < ETF_START),
        ("ETF era", lambda d: d >= ETF_START),
        *[(p, lambda d, p=p: phase_of(d) == p) for p in PHASES],
        *[
            (
                f"{p}, {e}",
                lambda d, p=p, e=e: phase_of(d) == p and (d >= ETF_START) == (e == "ETF era"),
            )
            for p in ("bull", "bear")
            for e in ("before the ETFs", "ETF era")
        ],
        *[(str(y), lambda d, y=y: d.year == y) for y in sorted({d.year for d in days})],
    ]
    for name, pick in groups:
        mask = np.array([pick(d) for d in days], bool)
        cells = []
        row: dict[str, Any] = {}
        for s in EQUITIES:
            ci = corr_ci(btc[mask], eq[s][mask])
            row[s] = None if ci is None else list(ci)
            cells.append("-" if ci is None else f"{ci[0]:+.2f} ({ci[1]:+.2f}, {ci[2]:+.2f})")
            if (
                ci is not None
                and s == "NASDAQ100"
                and name in ("before the ETFs", "ETF era", "bear, before the ETFs", "bear, ETF era")
            ):
                findings.append(
                    finding(
                        f"daily correlation with the Nasdaq-100, {name}",
                        ci[0],
                        "r",
                        ci[3],
                        ci[1],
                        ci[2],
                        "Fisher 95 % CI",
                    )
                )
        x, y = btc[mask], eq["NASDAQ100"][mask]
        ok = np.isfinite(x) & np.isfinite(y)
        enough = ok.sum() >= MIN_DAYS
        beta = float(np.cov(x[ok], y[ok])[0, 1] / np.var(y[ok], ddof=1)) if enough else None
        row["beta"] = beta
        row["days"] = int(ok.sum())
        lines.append(f"| {name} | {int(ok.sum()):,} | " + " | ".join(cells) + f" | {fmt(beta)} |")
        data[name] = row
    return lines, data, findings


# --- the cycle question ------------------------------------------------------------------------


def weekly(closes: Mapping[date, float], days: Sequence[date]) -> dict[date, float]:
    """The last value of each ISO week among `days` (keyed by that day)."""
    out: dict[tuple[int, int], date] = {}
    for d in days:
        if d in closes:
            out[d.isocalendar()[:2]] = d
    return {d: closes[d] for d in sorted(out.values())}


def cycle_section(
    inp: Inputs, by_day: Mapping[date, CycleLabel], stats: Sequence[DayStats]
) -> tuple[list[str], dict[str, Any], list[Finding]]:
    daily = inp.daily
    days = sorted(d for d in daily if d >= HALVINGS[1])
    nasdaq = inp.equities.get("NASDAQ100", {})
    us_days = trading_days(inp.equities)
    lines = [
        "### 6. The cycle question: each cycle year, 2016, 2020 and 2024 cycles (daily closes)",
        "",
        "BTC's 00:00 UTC close (Binance from 2020-12-21, the fetched history before: see the data "
        "check). Drawdown = "
        "the deepest close below the highest close since the halving. Volatility = the daily "
        "log moves' standard deviation x sqrt(365) (the Nasdaq-100's x sqrt(252)). Weekly "
        "correlation: the last US trading day of each week, BTC's close that day against the "
        "Nasdaq-100's.",
        "",
        "| cycle, year | days | BTC return | max drawdown from the cycle high | BTC vol [%/yr] "
        "| Nasdaq-100 vol [%/yr] | BTC / Nasdaq vol | weekly r with the Nasdaq-100 (weeks) "
        "| phases (bull / corr. / bear / rec.) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {"years": {}, "peaks": []}
    findings: list[Finding] = []
    for h_i, h in enumerate(HALVINGS[1:], start=1):
        end = HALVINGS[h_i + 1] if h_i + 1 < len(HALVINGS) else date.max
        cyc_days = [d for d in days if h <= d < end]
        if not cyc_days:
            continue
        high = -math.inf
        dd_by_day: dict[date, float] = {}
        for d in cyc_days:
            high = max(high, daily[d])
            dd_by_day[d] = (daily[d] / high - 1) * 100
        for y in (1, 2, 3, 4):
            yd = [d for d in cyc_days if cycle_year(d) == y]
            if len(yd) < 2:
                continue
            closes = np.array([daily[d] for d in yd])
            prev = daily.get(yd[0] - timedelta(days=1), closes[0])
            ret = (closes[-1] / prev - 1) * 100
            lr = np.diff(np.log(np.r_[prev, closes]))
            vol = float(np.std(lr, ddof=1) * math.sqrt(365) * 100)
            ndx_days = [d for d in us_days if yd[0] <= d <= yd[-1]]
            ndx = moves(nasdaq, ndx_days, "log")
            ndx_vol = (
                float(np.nanstd(ndx, ddof=1) * math.sqrt(252) * 100) if len(ndx) > 20 else math.nan
            )
            wk = weekly(nasdaq, ndx_days)
            wd = [d for d in wk if d in daily]
            ci = corr_ci(moves(daily, wd, "log"), moves(nasdaq, wd, "log")) if len(wd) > 3 else None
            phases = [by_day[d].phase for d in yd if d in by_day and by_day[d].phase]
            share = (
                " / ".join(f"{sum(p == q for p in phases) / len(phases) * 100:.0f}" for q in PHASES)
                if phases
                else "-"
            )
            name = f"{h.year}, year {y}"
            partial = " (to date)" if yd[-1] == days[-1] else ""
            corr = "-" if ci is None else f"{ci[0]:+.2f} ({ci[1]:+.2f}, {ci[2]:+.2f}; {ci[3]})"
            deepest = min(dd_by_day[d] for d in yd)
            ratio = vol / ndx_vol if ndx_vol else math.nan
            lines.append(
                f"| {name}{partial} | {len(yd)} | {ret:+.0f} % | {deepest:.0f} % | {vol:.0f} "
                f"| {fmt(ndx_vol, 0)} | {fmt(ratio, 1)} | {corr} | {share} |"
            )
            data["years"][name] = {
                "days": len(yd),
                "return_pct": ret,
                "max_drawdown_pct": min(dd_by_day[d] for d in yd),
                "btc_vol": vol,
                "nasdaq_vol": ndx_vol,
                "weekly_corr_nasdaq": None if ci is None else list(ci),
                "partial": bool(partial),
            }
            if ci is not None:
                findings.append(
                    finding(
                        f"weekly correlation with the Nasdaq-100, cycle {name}",
                        ci[0],
                        "r",
                        ci[3],
                        ci[1],
                        ci[2],
                        "Fisher 95 % CI",
                    )
                )
        # the cycle's top: the highest close of its first two years (where the past tops were);
        # a higher close later (2024-03, before the halving, in the ETF era) is shown beside it
        early = [d for d in cyc_days if cycle_year(d) <= 2]
        if not early:
            continue
        peak = max(early, key=lambda d: daily[d])
        top = max(cyc_days, key=lambda d: daily[d])
        low = min((d for d in cyc_days if d >= peak), key=lambda d: daily[d])
        data["peaks"].append(
            {
                "halving": h.isoformat(),
                "peak": peak.isoformat(),
                "peak_close": daily[peak],
                "days_after_halving": (peak - h).days,
                "low_after_peak": low.isoformat(),
                "low_close": daily[low],
                "drawdown_pct": (daily[low] / daily[peak] - 1) * 100,
                "days_peak_to_low": (low - peak).days,
                "to_date": end == date.max,
                "last_day": cyc_days[-1].isoformat(),
                "cycle_high": None if top == peak else top.isoformat(),
                "cycle_high_close": None if top == peak else daily[top],
            }
        )
    lines += [
        "",
        "**The cycle's top and the low after it** (daily closes; the top = the highest close of "
        "the cycle's first two years):",
        "",
        "| cycle | top (close) | days after the halving | lowest close after it | drawdown "
        "| days from the top | a higher close later in the cycle |",
        "|---|---|---|---|---|---|---|",
    ]
    for p in data["peaks"]:
        note = f" (to {p['last_day']}, the cycle is not over)" if p["to_date"] else ""
        later = f"{p['cycle_high']} ({p['cycle_high_close']:,.0f})" if p["cycle_high"] else "none"
        lines.append(
            f"| {p['halving'][:4]} | {p['peak']} ({p['peak_close']:,.0f}) "
            f"| {p['days_after_halving']} | {p['low_after_peak']} ({p['low_close']:,.0f}){note} "
            f"| {p['drawdown_pct']:.0f} % | {p['days_peak_to_low']} | {later} |"
        )
    return lines, data, findings


def history_check(store: CycleStore, binance_utc: Closes) -> str:
    """How the fetched history's close compares with Binance's 00:00 UTC close where both
    exist."""
    history = store.read(BTC_HISTORY)
    name = next(iter(store.sources(BTC_HISTORY).values()), "the history")
    both = sorted(set(history) & set(binance_utc))
    if len(both) < MIN_DAYS:
        return f"{name} and Binance share too few days to compare."
    gap = np.array([(history[d] / binance_utc[d] - 1) * 100 for d in both])
    a = moves(history, both, "log")
    b = moves(binance_utc, both, "log")
    ok = np.isfinite(a) & np.isfinite(b)
    r = float(np.corrcoef(a[ok], b[ok])[0, 1])
    within = float(np.percentile(np.abs(gap), 95))
    return (
        f"BTC's history ({name}) against Binance's 00:00 UTC close on {len(both):,} shared "
        f"days: median gap {np.median(gap):+.2f} %, 95 % of days within {within:.2f} %, daily "
        f"moves r = {r:.3f}."
    )


def run(
    research: ResearchStore,
    report: Path | None,
    fetch: Fetch | None,
    refresh: bool = False,
    pace: Callable[[], None] = breathe,
) -> int:
    pace()
    try:
        inp = gather(research, fetch, refresh)
    except ValueError as error:
        print(error)
        return 1
    text, extra = study(inp, pace)
    cyc = CycleStore(research.root)
    check = history_check(cyc, inp.btc_utc)
    sources = "; ".join(
        f"{name}: {', '.join(sorted(set(cyc.sources(name).values()))) or 'none'}"
        for name in (*EQUITIES, BTC_HISTORY)
    )
    text = f"Sources: {sources}.\n\nData check: {check}\n\n{text}"
    print(text)
    findings = extra.pop("findings")
    sidecar = {
        "study": "halving-cycle",
        "title": "The halving cycle and the ETF era",
        "status": "label in use (read only)",
        "summary": summarize(extra),
        "rule": RULE,
        "findings": findings,
        **extra,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


RULE = (
    "Daily close at 00:00 UTC vs its 200-day simple average (S) and the drawdown from the "
    "highest close so far (D; deep = 20 % or more): bull = close >= S, not deep; bear = close < "
    "S, deep; correction = close < S, not deep, or close >= S, deep, after a bull; recovery = "
    "close >= S, deep, after a bear. The phase changes once the new raw phase has held 14 days "
    "in a row. Cycle year k = the k-th 365.25 days after the halving (2016-07-09, 2020-05-11, "
    "2024-04-20). ETF era from 2024-01-11."
)


def summarize(extra: Mapping[str, Any]) -> str:
    """The sidecar's plain summary, from the numbers."""
    now = extra["now"]
    peaks = extra["cycle_years"]["peaks"]
    past = [p for p in peaks if not p["to_date"]]
    cur = next((p for p in peaks if p["to_date"]), None)
    parts = [
        f"Phase at {now['day']}: {now['phase']} since {now['since']}, cycle year "
        f"{now['cycle_year']} ({now['months']} months after the {now['halving'][:4]} halving)."
    ]
    if cur is not None and past:
        timing = ", ".join(f"{p['halving'][:4]}: {p['days_after_halving']}" for p in past)
        falls = ", ".join(f"{p['drawdown_pct']:.0f} % in {p['days_peak_to_low']} d" for p in past)
        parts.append(
            f"The {cur['halving'][:4]} cycle's high came {cur['days_after_halving']} days after "
            f"the halving ({timing}); its fall so far {cur['drawdown_pct']:.0f} % in "
            f"{cur['days_peak_to_low']} days (past cycles: {falls})."
        )
    ratio = extra["by_phase"].get("etf_ratio", {}).get("all: range_pct")
    if ratio:
        parts.append(
            f"ETF era / before, median daily range: x{ratio[0]:.2f} "
            f"({ratio[1]:.2f}-{ratio[2]:.2f})."
        )
    corr = extra["correlation"]
    pre, post = corr.get("before the ETFs", {}), corr.get("ETF era", {})
    if pre.get("NASDAQ100") and post.get("NASDAQ100"):
        parts.append(
            f"Daily correlation with the Nasdaq-100: {pre['NASDAQ100'][0]:+.2f} before the ETFs, "
            f"{post['NASDAQ100'][0]:+.2f} in the ETF era."
        )
    return " ".join(parts)
