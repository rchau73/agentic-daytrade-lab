"""Study B: the day's sigma from DVOL against what BTC actually did (E5 M1, M9).

For every complete UTC day of the 5-minute history:
- **sigma_day** = open x DVOL / sqrt(365), with the DVOL of the last hourly candle closed by
  00:00 UTC (known at the open, no look-ahead). The alternative, **sigma_rv**, is the open x the
  standard deviation of the 20 previous days' close-to-close log returns.
- **Realised**: the day's realised volatility (the root of the summed squared 5-minute log
  returns) and the close-to-open move, both in sigma_day.
- **Touches**: how often the high reaches open + 1 sigma / + 2 sigma, the low open - 1 / - 2 sigma,
  either, and how often the day *closes* beyond; next to what a driftless random walk with
  exactly that sigma would give (reflection principle).
- **Profiles**: realised volatility by hour (UTC) and by weekday.
- **Trend-day persistence**: of the days already beyond +1 sigma (or below -1 sigma) at 08, 12 or
  16 UTC, how many end beyond it, against the base rate.
"""

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    Floats,
    Ints,
    ResearchStore,
    finding,
    write_report,
)

FIVE_MIN = timedelta(minutes=5)
BARS_PER_DAY = 288
DAYS_PER_YEAR = 365
RV_DAYS = 20
CHECKPOINTS = (8, 12, 16)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def known_value(times: Ints, values: Floats, at: int, period: int = 3600) -> float | None:
    """The value of the last candle (start `times`, length `period` s) closed by epoch `at`."""
    if len(times) == 0:
        return None
    k = int(np.searchsorted(times + period, at, side="right")) - 1
    if k < 0 or at - int(times[k]) > 6 * period:
        return None
    return float(values[k])


@dataclass(frozen=True)
class Day:
    day: date
    open: float
    high: float
    low: float
    close: float
    dvol: float | None
    sigma: float | None
    """open x DVOL / sqrt(365) (USD), None without DVOL."""
    sigma_rv: float | None
    rv: float
    """The day's realised volatility in USD: open x sqrt(sum of squared 5-minute log returns)."""
    at: dict[int, float]
    """The close at each checkpoint hour (UTC)."""
    hour_rv: list[float]
    """Per hour, sqrt(sum of squared 5-minute log returns) in bp."""
    after: dict[int, tuple[float, float]]
    """The high and low after each checkpoint hour, to the day's close."""
    before: dict[int, tuple[float, float]]
    """The high and low from the open to each checkpoint hour."""

    @property
    def weekday(self) -> int:
        return self.day.weekday()


def days_from(
    t: Ints, o: Floats, h: Floats, low: Floats, c: Floats, dvol_t: Ints, dvol: Floats
) -> list[Day]:
    """Complete UTC days (288 five-minute bars) as `Day`s, oldest first."""
    out: list[Day] = []
    day_idx = t // 86400
    starts = np.flatnonzero(np.r_[True, day_idx[1:] != day_idx[:-1]])
    ends = np.r_[starts[1:], len(t)]
    closes: list[float] = []
    for a, b in zip(starts, ends, strict=True):
        if b - a != BARS_PER_DAY:
            closes = []  # a hole breaks the trailing window
            continue
        op = float(o[a])
        prices = np.r_[op, c[a:b]]
        r = np.diff(np.log(prices))
        dv = known_value(dvol_t, dvol, int(t[a]))
        sigma = op * dv / 100 / math.sqrt(DAYS_PER_YEAR) if dv else None
        sigma_rv = None
        if len(closes) > RV_DAYS:
            rets = np.diff(np.log(np.array(closes[-RV_DAYS - 1 :])))
            sigma_rv = op * float(np.std(rets, ddof=1))
        hour_rv = [float(math.sqrt(np.sum(r[k * 12 : (k + 1) * 12] ** 2)) * 1e4) for k in range(24)]
        out.append(
            Day(
                day=datetime.fromtimestamp(int(t[a]), tz=UTC).date(),
                open=op,
                high=float(h[a:b].max()),
                low=float(low[a:b].min()),
                close=float(c[b - 1]),
                dvol=dv,
                sigma=sigma,
                sigma_rv=sigma_rv,
                rv=op * float(math.sqrt(np.sum(r**2))),
                at={hr: float(c[a + hr * 12 - 1]) for hr in CHECKPOINTS},
                hour_rv=hour_rv,
                after={
                    hr: (float(h[a + hr * 12 : b].max()), float(low[a + hr * 12 : b].min()))
                    for hr in CHECKPOINTS
                },
                before={
                    hr: (float(h[a : a + hr * 12].max()), float(low[a : a + hr * 12].min()))
                    for hr in CHECKPOINTS
                },
            )
        )
        closes.append(float(c[b - 1]))
    return out


# --------------------------------------------------------------------------- theory


def norm_sf(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2))


def touch_one_side(k: float) -> float:
    """P(the max of a driftless Brownian motion over the day reaches +k sigma)."""
    return 2 * norm_sf(k)


def touch_either(k: float, terms: int = 50) -> float:
    """P(it leaves [-k, +k] sigma during the day): 1 - P(staying inside)."""
    inside = sum(
        (-1) ** n / (2 * n + 1) * math.exp(-((2 * n + 1) ** 2) * math.pi**2 / (8 * k**2))
        for n in range(terms)
    )
    return 1 - 4 / math.pi * inside


def close_beyond(k: float) -> float:
    """P(|Z| > k): the day closes beyond ±k sigma."""
    return 2 * norm_sf(k)


# --------------------------------------------------------------------------- tables

Sigma = Callable[[Day], float | None]


def _sig(d: Day) -> float | None:
    return d.sigma


def _sig_rv(d: Day) -> float | None:
    return d.sigma_rv


def touch_rows(days: Sequence[Day], sigma: Sigma) -> list[tuple[str, float, float, int]]:
    """(event, observed share, random-walk share, n)."""
    ds = [(d, x) for d in days if (x := sigma(d))]
    n = len(ds)
    if n == 0:
        return []
    o = np.array([d.open for d, _ in ds])
    h = np.array([d.high for d, _ in ds])
    lo = np.array([d.low for d, _ in ds])
    c = np.array([d.close for d, _ in ds])
    sg = np.array([x for _, x in ds])
    rows: list[tuple[str, float, float, int]] = []
    for k in (1, 2):
        up, down = h >= o + k * sg, lo <= o - k * sg
        events = [
            (f"high ≥ open + {k} sigma", up, touch_one_side(k)),
            (f"low ≤ open - {k} sigma", down, touch_one_side(k)),
            (f"either touched ±{k} sigma", up | down, touch_either(k)),
            (f"both touched ±{k} sigma", up & down, math.nan),
            (f"close beyond ±{k} sigma", abs(c - o) >= k * sg, close_beyond(k)),
            (f"close ≥ open + {k} sigma", c >= o + k * sg, norm_sf(k)),
            (f"close ≤ open - {k} sigma", c <= o - k * sg, norm_sf(k)),
        ]
        rows += [(name, float(np.mean(mask)), theory, n) for name, mask, theory in events]
    return rows


def _pct(x: float) -> str:
    return "-" if not math.isfinite(x) else f"{x * 100:.1f} %"


def touch_table(days: Sequence[Day], sigma: Sigma) -> list[str]:
    rows = touch_rows(days, sigma)
    if not rows:
        return ["(no days)"]
    lines = [
        f"n = {rows[0][3]} days",
        "",
        "| event | observed | random walk with that sigma |",
        "|---|---|---|",
    ]
    lines += [f"| {a} | {_pct(b)} | {_pct(c)} |" for a, b, c, _ in rows]
    return lines


def ratio_stats(days: Sequence[Day]) -> list[str]:
    ds = [d for d in days if d.sigma]
    rv = [d.rv / d.sigma for d in ds if d.sigma]
    move = [abs(d.close - d.open) / d.sigma for d in ds if d.sigma]
    rng = [(d.high - d.low) / d.sigma for d in ds if d.sigma]
    rv_alt = [d.rv / d.sigma_rv for d in days if d.sigma_rv]
    return [
        "| measure (in sigma_day) | median | mean | p10 | p90 | random walk |",
        "|---|---|---|---|---|---|",
        _qrow("realised vol / sigma_day (DVOL)", rv, "1.00"),
        _qrow("realised vol / sigma_rv (20-day)", rv_alt, "1.00"),
        _qrow("abs(close - open) / sigma_day", move, "median 0.67, mean 0.80"),
        _qrow("(high - low) / sigma_day", rng, "median ≈ 1.5, mean 1.60"),
    ]


def _qrow(name: str, xs: Sequence[float], theory: str) -> str:
    if not xs:
        return f"| {name} | - | - | - | - | {theory} |"
    p10, p90 = np.percentile(xs, [10, 90])
    return (
        f"| {name} | {statistics.median(xs):.2f} | {statistics.fmean(xs):.2f} | "
        f"{p10:.2f} | {p90:.2f} | {theory} |"
    )


def dvol_band(d: Day) -> str:
    if d.dvol is None:
        return "unknown"
    if d.dvol <= 45:
        return "DVOL ≤45"
    if d.dvol <= 70:
        return "DVOL 45-70"
    return "DVOL >70"


def split_touch(days: Sequence[Day], key: Callable[[Day], str]) -> list[str]:
    groups: dict[str, list[Day]] = {}
    for d in days:
        groups.setdefault(key(d), []).append(d)
    lines = [
        "| group | days | realised / sigma (median) | touch ±1 sigma | close beyond ±1 sigma "
        "| touch ±2 sigma | close beyond ±2 sigma |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, g in sorted(groups.items()):
        ds = [d for d in g if d.sigma]
        if not ds:
            continue
        rows = {r[0]: r[1] for r in touch_rows(ds, _sig)}
        med = statistics.median(d.rv / d.sigma for d in ds if d.sigma)
        lines.append(
            f"| {name} | {len(ds)} | {med:.2f} | {_pct(rows['either touched ±1 sigma'])} | "
            f"{_pct(rows['close beyond ±1 sigma'])} | {_pct(rows['either touched ±2 sigma'])} | "
            f"{_pct(rows['close beyond ±2 sigma'])} |"
        )
    return lines


def hour_profile(days: Sequence[Day]) -> list[str]:
    wk = [d for d in days if d.weekday < 5]
    we = [d for d in days if d.weekday >= 5]

    def mean_rv(ds: Sequence[Day], hr: int) -> float:
        # the root of the mean variance: averaging variances, then the root
        return math.sqrt(statistics.fmean(d.hour_rv[hr] ** 2 for d in ds)) if ds else math.nan

    overall = math.sqrt(statistics.fmean(x**2 for d in days for x in d.hour_rv))
    lines = [
        "Realised volatility of the hour, bp (root of the mean of the hour's summed squared "
        "5-minute log returns); index = vs the average hour of all days.",
        "",
        "| hour UTC | all days [bp] | index | median day [bp] | weekdays [bp] | weekends [bp] "
        "| bar |",
        "|---|---|---|---|---|---|---|",
    ]
    for hr in range(24):
        a = mean_rv(days, hr)
        idx = a / overall
        lines.append(
            f"| {hr:02d} | {a:.1f} | {idx:.2f} | "
            f"{statistics.median(d.hour_rv[hr] for d in days):.1f} | "
            f"{mean_rv(wk, hr):.1f} | {mean_rv(we, hr):.1f} | "
            f"{'█' * round(idx * 10)} |"
        )
    return lines


def weekday_profile(days: Sequence[Day]) -> list[str]:
    lines = [
        "| weekday | days | realised vol [bp] | high-low [bp] | realised / sigma_day | "
        "touch ±1 sigma | close beyond ±1 sigma |",
        "|---|---|---|---|---|---|---|",
    ]
    for wd in range(7):
        ds = [d for d in days if d.weekday == wd and d.sigma]
        if not ds:
            continue
        rows = {r[0]: r[1] for r in touch_rows(ds, _sig)}
        lines.append(
            f"| {WEEKDAYS[wd]} | {len(ds)} | "
            f"{statistics.fmean(d.rv / d.open for d in ds) * 1e4:.0f} | "
            f"{statistics.fmean((d.high - d.low) / d.open for d in ds) * 1e4:.0f} | "
            f"{statistics.median(d.rv / d.sigma for d in ds if d.sigma):.2f} | "
            f"{_pct(rows['either touched ±1 sigma'])} | {_pct(rows['close beyond ±1 sigma'])} |"
        )
    return lines


@dataclass(frozen=True)
class Persistence:
    n: int
    end_beyond_1: float
    end_beyond_open: float
    end_beyond_2: float
    back_to_open: float


def persistence(days: Sequence[Day], hour: int, side: int, touched: bool = False) -> Persistence:
    """Days beyond `side` x 1 sigma at `hour` UTC (or, with `touched`, that reached it at any time
    before `hour`): how they end. `side` 0 pools both sides, each mirrored."""
    sides = (1, -1) if side == 0 else (side,)
    sel: list[tuple[Day, int]] = []
    for d in days:
        if not d.sigma:
            continue
        for sd in sides:
            if touched:
                hi, lo = d.before[hour]
                reached = (hi - d.open if sd > 0 else d.open - lo) >= d.sigma
            else:
                reached = sd * (d.at[hour] - d.open) >= d.sigma
            if reached:
                sel.append((d, sd))
    n = len(sel)

    def share(f: Callable[[Day, int], bool]) -> float:
        return sum(f(d, sd) for d, sd in sel) / n if n else math.nan

    def back(d: Day, sd: int) -> bool:
        hi, lo = d.after[hour]
        return lo <= d.open if sd > 0 else hi >= d.open

    return Persistence(
        n=n,
        end_beyond_1=share(lambda d, sd: sd * (d.close - d.open) >= (d.sigma or 0)),
        end_beyond_open=share(lambda d, sd: sd * (d.close - d.open) > 0),
        end_beyond_2=share(lambda d, sd: sd * (d.close - d.open) >= 2 * (d.sigma or 0)),
        back_to_open=share(back),
    )


def wilson(p: float, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0 or not math.isfinite(p):
        return (math.nan, math.nan)
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def _ci(p: float, n: int) -> str:
    lo, hi = wilson(p, n)
    return f"{_pct(p)} [{lo * 100:.0f}-{hi * 100:.0f}]" if n else "-"


def persistence_table(days: Sequence[Day]) -> list[str]:
    lines = [
        "| condition | days | end beyond that 1 sigma [95 % CI] | random walk | end beyond the "
        "open (same side) | random walk | end beyond 2 sigma | came back to the open after | "
        "random walk |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    names = {1: "at ≥ +1 sigma", -1: "at ≤ -1 sigma", 0: "beyond ±1 sigma (both, pooled)"}
    for hour in CHECKPOINTS:
        rw = random_walk_persistence(hour)
        for side in (1, -1, 0):
            p = persistence(days, hour, side)
            lines.append(
                f"| {hour:02d}:00 {names[side]} | {p.n} | {_ci(p.end_beyond_1, p.n)} | "
                f"{_pct(rw[0])} | {_pct(p.end_beyond_open)} | {_pct(rw[1])} | "
                f"{_pct(p.end_beyond_2)} | {_pct(p.back_to_open)} | {_pct(rw[2])} |"
            )
        p = persistence(days, hour, 0, touched=True)
        lines.append(
            f"| touched ±1 sigma before {hour:02d}:00 (pooled) | {p.n} | "
            f"{_ci(p.end_beyond_1, p.n)} | | {_pct(p.end_beyond_open)} | | "
            f"{_pct(p.end_beyond_2)} | {_pct(p.back_to_open)} | |"
        )
    base = sum(abs(d.close - d.open) >= (d.sigma or math.inf) for d in days) / len(days)
    lines += ["", f"Base rate: any day closes beyond ±1 sigma in {_pct(base)} of days."]
    return lines


def random_walk_persistence(hour: int) -> tuple[float, float, float]:
    """A driftless walk with the day's sigma, beyond +1 sigma at `hour`: P(end ≥ +1 sigma),
    P(end above the open), P(touch the open again before the close)."""
    f = hour / 24
    rest = math.sqrt(1 - f)
    xs = np.linspace(1, 8, 4001)
    dens = np.exp(-(xs**2) / (2 * f))
    total = float(np.trapezoid(dens, xs))
    end1 = np.array([norm_sf((1 - x) / rest) for x in xs])
    end0 = np.array([norm_sf(-x / rest) for x in xs])
    touch0 = np.array([2 * norm_sf(x / rest) for x in xs])
    return (
        float(np.trapezoid(dens * end1, xs)) / total,
        float(np.trapezoid(dens * end0, xs)) / total,
        float(np.trapezoid(dens * touch0, xs)) / total,
    )


# --------------------------------------------------------------------------- the study


def study(days: Sequence[Day]) -> str:
    first, last = days[0].day, days[-1].day
    with_dvol = [d for d in days if d.sigma]
    lines = [
        f"Data: {len(days)} complete UTC days of 5-minute Binance spot candles, {first} → {last}; "
        f"{len(with_dvol)} with a DVOL known at 00:00 UTC.",
        "",
        "### Implied vs realised",
        "",
        *ratio_stats(days),
        "",
        "### Touches and closes beyond ±1 sigma / ±2 sigma (sigma_day from DVOL)",
        "",
        *touch_table(days, _sig),
        "",
        "Same with sigma from the 20-day realised volatility (sigma_rv):",
        "",
        *touch_table(days, _sig_rv),
        "",
        "### By volatility regime (DVOL at 00:00)",
        "",
        *split_touch(days, dvol_band),
        "",
        "### Weekdays and weekends",
        "",
        *split_touch(days, lambda d: "weekend" if d.weekday >= 5 else "weekday"),
        "",
        *weekday_profile(days),
        "",
        "### By year",
        "",
        *split_touch(days, lambda d: str(d.day.year)),
        "",
        "### Intraday realised volatility by hour (UTC)",
        "",
        *hour_profile(days),
        "",
        "### Trend-day persistence: beyond 1 sigma by a checkpoint, where does the day end?",
        "",
        *persistence_table(days),
    ]
    return "\n".join(lines)


def run(store: ResearchStore, report: Path | None, source: str = BINANCE_SPOT) -> int:
    bars = store.load(source, FIVE_MIN)
    if len(bars) == 0:
        print("no 5-minute bars: run `adl-research import` first")
        return 1
    dvol_t, dvol = store.load_dvol()
    days = days_from(bars.t, bars.o, bars.h, bars.low, bars.c, dvol_t, dvol)
    text = study(days)
    print(text)
    if report is not None:
        write_report(report, text, summary(days))
    return 0


def summary(days: Sequence[Day]) -> dict[str, object]:
    """The headline numbers for the analyst (#180)."""
    ds = [d for d in days if d.sigma]
    rows = {r[0]: (r[1], r[2], r[3]) for r in touch_rows(ds, _sig)}
    wkend = [d for d in ds if d.weekday >= 5]
    findings = [
        finding(
            "realised vol / sigma_day (DVOL), median",
            statistics.median(d.rv / (d.sigma or 1) for d in ds),
            "ratio",
            len(ds),
            note="random walk 1.00",
        ),
        finding(
            "realised vol / sigma_day on weekends, median",
            statistics.median(d.rv / (d.sigma or 1) for d in wkend) if wkend else None,
            "ratio",
            len(wkend),
        ),
    ]
    for event in (
        "either touched ±1 sigma",
        "close beyond ±1 sigma",
        "either touched ±2 sigma",
        "close beyond ±2 sigma",
        "both touched ±1 sigma",
    ):
        obs, theory, n = rows[event]
        lo, hi = wilson(obs, n)
        note = "95 % Wilson interval" + (
            f"; random walk {theory:.3f}" if math.isfinite(theory) else ""
        )
        findings.append(finding(event, obs, "rate", n, lo, hi, note))
    for hour in (12, 16):
        rw = random_walk_persistence(hour)[0]
        for side, label in ((1, "beyond +1 sigma"), (0, "beyond ±1 sigma (pooled)")):
            p = persistence(days, hour, side)
            lo, hi = wilson(p.end_beyond_1, p.n)
            findings.append(
                finding(
                    f"{label} at {hour:02d}:00 UTC: ends beyond it",
                    p.end_beyond_1,
                    "rate",
                    p.n,
                    lo,
                    hi,
                    f"95 % Wilson interval; random walk {rw:.3f}",
                )
            )
    return {
        "study": "volatility-and-sigma",
        "title": "The day's sigma from DVOL against what BTC did",
        "status": "descriptive",
        "summary": (
            "DVOL's sigma overstates realised volatility (median 0.88, weekends 0.55); ±1 sigma is "
            "touched less often than a random walk, ±2 sigma as often (fat tails); a day beyond "
            "1 sigma at noon ends beyond it about as often as a random walk would."
        ),
        "findings": findings,
    }
