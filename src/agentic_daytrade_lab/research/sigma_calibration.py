"""Is the day's sigma calibrated by day type? (the owner, 2026-12-30)

The owner: "Is sigma calculated considering the weekday, seasons like Xmas and other holidays
that drop volatility? On those days the Gauss curve should be tighter [...]. That would also
improve the already strong candidate for a reversion rule" (study 3's B3: a wall within one
range width of a ±1/±2 sigma level is defended). **Research only, no rule change (tier:
none).** Changing how sigma is computed is tier 2 or 3: the owner decides.

**How sigma is computed today** (`data/sigma.py`): sd = open x IV / sqrt(365), fixed at 00:00
UTC, the IV the 0DTE at-the-money mark IV (the nearest expiry strictly after 00:00, which is
08:00 UTC the same day: an option with 8 hours left). Nothing in the formula depends on the day
type; only the IV can.

Pre-registered (written and committed before any held-out figure was read)
--------------------------------------------------------------------------

**The days.** Three sets, kept apart:
- `0dte`: the 0DTE ATM IV sigma. Backtest days 2026-10-07 -> 2026-12-19: rebuilt as study 3
  does it (`direction_filters.sigma_backtest`: the copied chains' snapshot within 5 min after
  00:00, the open the first 30 s bar at 00:00 of the study's series, the Deribit perpetual,
  Binance spot where the perpetual is not whole). Live days after 2026-12-19: the live
  recorder's rows (`data/sigma/BTC/<day>.parquet`, a read-only copy) with the monitor's 30 s
  perpetual candles (study 3's cached copies). A late row (#119) whose IV was taken more than
  1 hour after 00:00 is left out (its IV is not the open's). Where both exist (2026-12-18/19),
  the rebuilt one is used, and the two are compared.
- `dvol` (a **proxy**, labelled): the long history. Binance spot 5-minute candles, complete
  UTC days (288 bars), sigma = open x DVOL / sqrt(365), the DVOL of the hourly candle closed by
  00:00 UTC (`volatility.known_value`). Days after the store's last candle use the monitor's
  cached 30 s perpetual candles. DVOL is a 30-day implied volatility: it cannot price one
  weekend or one holiday, so this set measures the formula, not the 0DTE IV.
- A day is complete when it has at least 95 % of its bars (2,736 of 2,880 at 30 s; 288 of 288 at
  5 minutes, as `volatility.days_from`) and its open bar starts in [00:00, 00:01).

**Day types** (a day can be in several; all computed from the date, pure):
- `business day` (Mon-Fri, not a US or UK holiday, not in the Christmas window), `Saturday`,
  `Sunday`;
- `US holiday`: NYSE full closures, computed by rule (New Year, MLK, Presidents, Good Friday,
  Memorial, Juneteenth from 2022, Independence, Labor, Thanksgiving, Christmas, with the NYSE's
  observance: Saturday -> Friday except 31 Dec, Sunday -> Monday) plus `config.NYSE_HOLIDAYS`
  and the 2025-01-09 closure; `UK bank holiday` (England and Wales: New Year, Good Friday,
  Easter Monday, early May, spring, summer, Christmas, Boxing Day, with substitutes, and the
  2022/2023 one-off days);
- `Christmas-New Year`: 24 Dec - 2 Jan inclusive;
- `expiry Friday` (Deribit's monthly expiry, the month's last Friday), `month-end` (the month's
  last business day, `data/wall_range.last_business_day`);
- `FOMC day`: the Fed's rate decision days, hard-coded from the Fed's published calendars
  (2021-2026). CPI and payrolls are not included: the repo has no macro calendar yet (E1).
- the repo's range-width types (`data/wall_range.day_type`, PRD E4 §1): `quiet` (weekend,
  holiday; 0.10 %), `normal` (0.20 %), `high` (Friday, the month's last business day, the
  monthly expiry; 0.30 %), with the US holidays above.

**1. Calibration.** Per day: z = (close - open) / sd and the range ratio r = (high - low) /
(K x sd), K = 2 x sqrt(2 / pi) ~ 1.596, the expected high-low of a driftless Brownian day with
that sd (r is 1 on average when sd is right). Per day type and set: n; the mean r with a
2,000-draw bootstrap of the days (the **calibration ratio**); the close's ratio sqrt(mean(z^2))
(1 if right) with its bootstrap; the share of closes within ±1 / ±2 sd (normal: 68.3 / 95.4 %);
the share of days touching ±1 / ±2 sd intraday (a driftless Brownian day:
`volatility.touch_either`); and the mean IV (annual %) and the realised range volatility (mean of
(high - low) / open / K x sqrt(365), annual %). **Does the IV already adjust?** For each type,
the IV's ratio to the business days' IV against the realised volatility's ratio to the business
days' (bootstrap intervals). The IV adjusts fully when the two ratios agree; the calibration
ratio then is the same for every type.

**2. The calibrated sigma** (fitted on the in-sample days only, before 2026-11-26, separately for
the `0dte` and the `dvol` sets; each set's own multipliers calibrate its own sigma):
- `C1` (primary): a multiplier per repo type (quiet, normal, high): the in-sample mean r of the
  type. A type with fewer than 5 in-sample days takes the mean r of all in-sample days.
- `C2`: per business day, Saturday, Sunday, holiday weekday (a US or UK holiday or a Christmas-
  window day on Mon-Fri); the same fallback.
- `C3`: the model r = a + b_quiet + b_high + c x t, ordinary least squares on the in-sample days,
  t = the trailing realised range ratio: the mean (high - low) / open of the 7 days before
  (all 7 needed, else no C3 for the day) divided by K x sd / open. The multiplier is the fitted
  r, at least 0.2.
- The calibrated sd is the multiplier x sd; the open is unchanged.

**3. The payoff test.** Study 3's B3 variant `B3-near-sigma-defence` on its own cached rows
(`<root>/direction-filters/rows-*.parquet`): universe `wall` (decisions and blocked buys), the
defence direction (buy at a put range, sell at a call range) when the nearest ±1 / ±2 sigma
level is within one range width of the wall range; the same outcome (study 1's `first_60`), the
same held-out days, the playbook's one-slice net bp (study 1's `pb_bp` / `pb_opp_bp`). Raw sigma
against each calibrated sigma (the backtest rows' ATM-IV sigma with the `0dte` multipliers; the
live rows' DVOL sigma with the `dvol` multipliers). Reported per sample: the hit rate (Wilson,
by-day bootstrap), n, the share of the universe near sigma, the playbook mean net bp, and the
calibrated minus the raw hit rate with a paired by-day bootstrap interval (and the same for the
playbook bp). Also the **touch-and-reverse rate** per level k (1, 2) and set: of the days whose
price touches open ± k sd, the share whose 30 s (5 min for the proxy) close 30 and 60 minutes
after the touching bar is back inside the level (the same UTC day only; past the day's end it is
missing), raw against C1, by repo type, Saturday / Sunday and the Christmas window.

**Decision rule.** A calibration is a **candidate** when (a) its B3 hit rate beats the raw
sigma's held out with the paired by-day interval of the difference above 0 and n >= 30 held out,
and (b) the in-sample calibration ratio of at least one of the day types it scales has a
bootstrap interval that excludes 1. Otherwise **watch** (B3 better held out without (a)'s
interval, or (b) alone) or **no**. Every count under 30 is flagged thin; the Christmas window
is small and is said so. The number of comparisons is printed.
"""

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.wall_range import day_type as repo_day_type
from agentic_daytrade_lab.data.wall_range import last_business_day, monthly_expiry
from agentic_daytrade_lab.research import direction_filters as dfl
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.store import BINANCE_SPOT, DERIBIT_PERP, Bars, ResearchStore
from agentic_daytrade_lab.research.volatility import known_value, touch_either

KEY = "sigma-calibration"
K_RANGE = 2 * math.sqrt(2 / math.pi)
"""E[high - low] of a driftless Brownian day, in units of its sd."""
DAYS_PER_YEAR = 365
MIN_FIT = 5
MIN_N = 30
TRAIL = 7
FLOOR = 0.2
BOOT = 2000
SEED = 2026_12_30
COMPLETE = 0.95
LATE_MAX = timedelta(hours=1)
HORIZONS = (30, 60)  # minutes
LEVELS = (1, 2)
LOAD = 6.0
DAY = 86400
XMAS = "Christmas-New Year"
SIGMA_COPY = Path("/tmp/adl-sigma-cal/sigma/BTC")

# the Fed's published calendars: the second day of each meeting (the decision, 18-19 UTC)
_FOMC = [
    "2021-01-27",
    "2021-03-17",
    "2021-04-28",
    "2021-06-16",
    "2021-07-28",
    "2021-09-22",
    "2021-11-03",
    "2021-12-15",
    "2022-01-26",
    "2022-03-16",
    "2022-05-04",
    "2022-06-15",
    "2022-07-27",
    "2022-09-21",
    "2022-11-02",
    "2022-12-14",
    "2023-02-01",
    "2023-03-22",
    "2023-05-03",
    "2023-06-14",
    "2023-07-26",
    "2023-09-20",
    "2023-11-01",
    "2023-12-13",
    "2024-01-31",
    "2024-03-20",
    "2024-05-01",
    "2024-06-12",
    "2024-07-31",
    "2024-09-18",
    "2024-11-07",
    "2024-12-18",
    "2025-01-29",
    "2025-03-19",
    "2025-05-07",
    "2025-06-18",
    "2025-07-30",
    "2025-09-17",
    "2025-10-29",
    "2025-12-10",
    "2026-01-28",
    "2026-03-18",
    "2026-04-29",
    "2026-06-17",
    "2026-07-29",
    "2026-09-16",
    "2026-10-28",
    "2026-12-09",
]
FOMC: tuple[date, ...] = tuple(date.fromisoformat(d) for d in _FOMC)


# --------------------------------------------------------------------------- the calendar


def easter(year: int) -> date:
    """Western Easter Sunday (the anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    return date(year, month, (h + m - 7 * n + 114) % 31 + 1)


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    """The n-th `weekday` (0 Monday) of the month; n = -1 the last."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    nxt = date(year + month // 12, month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed_us(d: date, new_year: bool = False) -> date | None:
    if d.weekday() == 5:
        return None if new_year else d - timedelta(days=1)  # NYSE: no Friday 31 Dec closure
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def us_holidays(year: int) -> set[date]:
    """NYSE full closures of `year`, by rule, with `config.NYSE_HOLIDAYS` and special closures."""
    fixed = [
        _observed_us(date(year, 1, 1), new_year=True),
        _observed_us(date(year, 7, 4)),
        _observed_us(date(year, 12, 25)),
    ]
    if year >= 2022:
        fixed.append(_observed_us(date(year, 6, 19)))
    rule = [
        _nth(year, 1, 0, 3),
        _nth(year, 2, 0, 3),
        easter(year) - timedelta(days=2),
        _nth(year, 5, 0, -1),
        _nth(year, 9, 0, 1),
        _nth(year, 11, 3, 4),
    ]
    out = {d for d in [*fixed, *rule] if d is not None}
    out |= {d for d in NYSE_HOLIDAYS if d.year == year}
    if year == 2025:
        out.add(date(2025, 1, 9))  # the national day of mourning
    return out


def _substitute(days: Sequence[date]) -> list[date]:
    """UK substitutes: a holiday on a weekend moves to the next free weekday."""
    out: list[date] = []
    for d in days:
        x = d
        while x.weekday() >= 5 or x in out:
            x += timedelta(days=1)
        out.append(x)
    return out


def uk_holidays(year: int) -> set[date]:
    """England and Wales bank holidays of `year`."""
    e = easter(year)
    out = set(_substitute([date(year, 1, 1)]))
    out |= {e - timedelta(days=2), e + timedelta(days=1)}
    early = _nth(year, 5, 0, 1)
    spring = _nth(year, 5, 0, -1)
    if year == 2022:
        spring = date(2022, 6, 2)
        out |= {date(2022, 6, 3), date(2022, 9, 19)}
    if year == 2023:
        out.add(date(2023, 5, 8))
    out |= {early, spring, _nth(year, 8, 0, -1)}
    out |= set(_substitute([date(year, 12, 25), date(year, 12, 26)]))
    return out


def in_xmas(d: date) -> bool:
    return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2)


@dataclass(frozen=True)
class Calendar:
    us: frozenset[date]
    uk: frozenset[date]

    @staticmethod
    def of(years: Iterable[int]) -> "Calendar":
        ys = sorted(set(years))
        us: set[date] = set()
        uk: set[date] = set()
        for y in ys:
            us |= us_holidays(y)
            uk |= uk_holidays(y)
        return Calendar(frozenset(us), frozenset(uk))

    def holiday(self, d: date) -> bool:
        return d in self.us or d in self.uk

    def repo_type(self, d: date) -> str:
        return repo_day_type(d, self.us)

    def c2_type(self, d: date) -> str:
        if d.weekday() == 5:
            return "Saturday"
        if d.weekday() == 6:
            return "Sunday"
        if self.holiday(d) or in_xmas(d):
            return "holiday weekday"
        return "business day"

    def labels(self, d: date) -> list[str]:
        out = ["all"]
        wd = d.weekday()
        if wd < 5 and not self.holiday(d) and not in_xmas(d):
            out.append("business day")
        if wd == 5:
            out.append("Saturday")
        if wd == 6:
            out.append("Sunday")
        if d in self.us:
            out.append("US holiday")
        if d in self.uk:
            out.append("UK bank holiday")
        if in_xmas(d):
            out.append(XMAS)
        if d == monthly_expiry(d):
            out.append("expiry Friday")
        if d == last_business_day(d, self.us):
            out.append("month-end")
        if d in FOMC:
            out.append("FOMC day")
        out.append(f"repo: {self.repo_type(d)}")
        return out


LABELS = (
    "all",
    "business day",
    "Saturday",
    "Sunday",
    "US holiday",
    "UK bank holiday",
    XMAS,
    "expiry Friday",
    "month-end",
    "FOMC day",
    "repo: quiet",
    "repo: normal",
    "repo: high",
)


# --------------------------------------------------------------------------- the days


@dataclass(frozen=True, eq=False)
class CalDay:
    """One UTC day with its implied sd and its intraday bars (epoch s starts)."""

    day: date
    set: str  # "0dte" or "dvol"
    source: str  # where the sigma came from: "atm-iv rebuilt", "recorder", "dvol"
    open: float
    high: float
    low: float
    close: float
    sd: float
    t: np.ndarray
    h: np.ndarray
    low_: np.ndarray
    c: np.ndarray
    bar: int  # the bars' length, s

    @property
    def iv(self) -> float:
        return self.sd / self.open * math.sqrt(DAYS_PER_YEAR)

    @property
    def z(self) -> float:
        return (self.close - self.open) / self.sd

    @property
    def r(self) -> float:
        return (self.high - self.low) / (K_RANGE * self.sd)

    @property
    def oos(self) -> bool:
        return self.day >= ps.OOS_FROM


def day_slices(bars: Bars, need: float = COMPLETE) -> dict[date, tuple[int, int]]:
    """Each complete UTC day's [a, b) in `bars`: enough bars and the open bar in [00:00, 00:01)."""
    if len(bars) == 0:
        return {}
    per = DAY // bars.seconds
    idx = bars.t // DAY
    starts = np.flatnonzero(np.r_[True, idx[1:] != idx[:-1]])
    ends = np.r_[starts[1:], len(bars)]
    out: dict[date, tuple[int, int]] = {}
    for a, b in zip(starts, ends, strict=True):
        d0 = int(idx[a]) * DAY
        if b - a >= math.ceil(need * per) and bars.t[a] < d0 + 60:
            out[datetime.fromtimestamp(d0, UTC).date()] = (int(a), int(b))
    return out


def cal_day(bars: Bars, a: int, b: int, d: date, sd: float, set_: str, source: str) -> CalDay:
    return CalDay(
        day=d,
        set=set_,
        source=source,
        open=float(bars.o[a]),
        high=float(np.max(bars.h[a:b])),
        low=float(np.min(bars.low[a:b])),
        close=float(bars.c[b - 1]),
        sd=sd,
        t=bars.t[a:b],
        h=bars.h[a:b],
        low_=bars.low[a:b],
        c=bars.c[a:b],
        bar=bars.seconds,
    )


def dvol_days(bars: Bars, dvol_t: np.ndarray, dvol: np.ndarray, need: float = 1.0) -> list[CalDay]:
    """The proxy set: complete days with open x DVOL / sqrt(365), the DVOL closed by 00:00."""
    out = []
    for d, (a, b) in sorted(day_slices(bars, need).items()):
        dv = known_value(dvol_t, dvol, int(bars.t[a]) // DAY * DAY)
        if dv is None or not math.isfinite(dv) or dv <= 0:
            continue
        sd = float(bars.o[a]) * dv / 100 / math.sqrt(DAYS_PER_YEAR)
        out.append(cal_day(bars, a, b, d, sd, "dvol", "dvol"))
    return out


def candles_json_bars(candles: Sequence[Mapping[str, Any]]) -> Bars:
    """The monitor's closed 30 s candles (`/api/candles`) as `Bars`, oldest first."""
    rows = sorted(
        (int(datetime.fromisoformat(c["start"].replace("Z", "+00:00")).timestamp()), c)
        for c in candles
        if c.get("closed", True) and c.get("tf", "30s") == "30s"
    )
    seen: dict[int, Mapping[str, Any]] = dict(rows)
    ts = sorted(seen)

    def col(k: str) -> np.ndarray:
        return np.array([float(seen[t][k]) for t in ts], dtype=np.float64)

    nan = np.full(len(ts), np.nan)
    return Bars(
        dfl.THIRTY,
        np.array(ts, dtype=np.int64),
        col("open"),
        col("high"),
        col("low"),
        col("close"),
        col("volume") if ts else nan,
        nan,
        nan,
    )


@dataclass(frozen=True)
class Recorded:
    day: date
    open: float
    iv: float
    sd: float
    late: bool
    iv_at: datetime | None


def read_recorded(folder: Path) -> list[Recorded]:
    """The live recorder's sigma rows (a read-only copy of `data/sigma/BTC`)."""
    import pyarrow.parquet as pq

    out = []
    for p in sorted(folder.glob("*.parquet")):
        for x in pq.read_table(p).to_pylist():
            out.append(
                Recorded(x["day"], x["open"], x["iv"], x["sd"], bool(x.get("late")), x.get("iv_at"))
            )
    return out


def usable(r: Recorded) -> bool:
    """A late row counts only when its IV was taken within `LATE_MAX` of 00:00."""
    if not r.late:
        return True
    if r.iv_at is None:
        return False
    return r.iv_at - datetime(r.day.year, r.day.month, r.day.day, tzinfo=UTC) <= LATE_MAX


def recorded_days(rec: Sequence[Recorded], bars: Bars) -> list[CalDay]:
    sl = day_slices(bars)
    out = []
    for r in rec:
        if r.day not in sl or not usable(r) or r.sd <= 0:
            continue
        a, b = sl[r.day]
        cd = cal_day(bars, a, b, r.day, r.sd, "0dte", "recorder")
        out.append(replace(cd, open=r.open))  # the recorder's open: its levels are drawn from it
    return out


def daily_table(*sets: Iterable[CalDay]) -> dict[date, float]:
    """(high - low) / open per day; a later set overrides an earlier one."""
    out: dict[date, float] = {}
    for s in sets:
        for d in s:
            out[d.day] = (d.high - d.low) / d.open
    return out


def ranges_of(bars: Bars) -> dict[date, float]:
    out = {}
    for d, (a, b) in day_slices(bars).items():
        out[d] = (float(np.max(bars.h[a:b])) - float(np.min(bars.low[a:b]))) / float(bars.o[a])
    return out


def trailing(table: Mapping[date, float], d: date, sd_frac: float) -> float | None:
    """C3's t: the mean range / open of the 7 days before `d`, over K x sd / open."""
    xs = [table.get(d - timedelta(days=j)) for j in range(1, TRAIL + 1)]
    if any(x is None for x in xs) or sd_frac <= 0:
        return None
    return float(np.mean([x for x in xs if x is not None])) / (K_RANGE * sd_frac)


# --------------------------------------------------------------------------- 1: calibration


def boot_mean(
    xs: Sequence[float], seed: int = SEED, rms: bool = False
) -> tuple[float, float] | None:
    if len(xs) < 2:
        return None
    a = np.asarray(xs, dtype=np.float64)
    idx = np.random.default_rng(seed + len(a)).integers(0, len(a), size=(BOOT, len(a)))
    m = np.sqrt(np.mean(a[idx] ** 2, axis=1)) if rms else np.mean(a[idx], axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def boot_ratio(
    xs: Sequence[float], ys: Sequence[float], seed: int = SEED
) -> tuple[float, float] | None:
    """mean(xs) / mean(ys), each resampled on its own."""
    if len(xs) < 2 or len(ys) < 2:
        return None
    a, b = np.asarray(xs), np.asarray(ys)
    g = np.random.default_rng(seed + len(a) * 7 + len(b))
    ma = np.mean(a[g.integers(0, len(a), size=(BOOT, len(a)))], axis=1)
    mb = np.mean(b[g.integers(0, len(b), size=(BOOT, len(b)))], axis=1)
    q = ma / mb
    return float(np.percentile(q, 2.5)), float(np.percentile(q, 97.5))


def realised_vol(d: CalDay) -> float:
    """The day's range volatility, annualised: (high - low) / open / K x sqrt(365)."""
    return (d.high - d.low) / d.open / K_RANGE * math.sqrt(DAYS_PER_YEAR)


@dataclass
class CalRow:
    label: str
    n: int
    ratio: float | None
    ratio_ci: tuple[float, float] | None
    close_rms: float | None
    close_ci: tuple[float, float] | None
    in1: float | None
    in2: float | None
    touch1: float | None
    touch2: float | None
    iv: float | None
    rv: float | None
    iv_rel: float | None
    iv_rel_ci: tuple[float, float] | None
    rv_rel: float | None
    rv_rel_ci: tuple[float, float] | None


def touched(d: CalDay, k: float, sd: float | None = None) -> bool:
    s = d.sd if sd is None else sd
    return d.high >= d.open + k * s or d.low <= d.open - k * s


def calibration(days: Sequence[CalDay], cal: Calendar) -> list[CalRow]:
    base = [d for d in days if "business day" in cal.labels(d.day)]
    out = []
    for lab in LABELS:
        xs = [d for d in days if lab in cal.labels(d.day)]
        n = len(xs)
        if not n:
            out.append(
                CalRow(
                    lab,
                    0,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                )
            )
            continue
        rs = [d.r for d in xs]
        zs = [d.z for d in xs]
        ivs, rvs = [d.iv for d in xs], [realised_vol(d) for d in xs]
        biv, brv = [d.iv for d in base], [realised_vol(d) for d in base]
        out.append(
            CalRow(
                lab,
                n,
                float(np.mean(rs)),
                boot_mean(rs),
                float(math.sqrt(np.mean(np.square(zs)))),
                boot_mean(zs, rms=True),
                float(np.mean([abs(z) < 1 for z in zs])),
                float(np.mean([abs(z) < 2 for z in zs])),
                float(np.mean([touched(d, 1) for d in xs])),
                float(np.mean([touched(d, 2) for d in xs])),
                float(np.mean(ivs)),
                float(np.mean(rvs)),
                float(np.mean(ivs) / np.mean(biv)) if biv else None,
                boot_ratio(ivs, biv) if lab != "business day" else None,
                float(np.mean(rvs) / np.mean(brv)) if brv else None,
                boot_ratio(rvs, brv) if lab != "business day" else None,
            )
        )
    return out


# --------------------------------------------------------------------------- 2: the calibrations


Multiplier = Callable[[date, float, Mapping[date, float]], float | None]
"""(the day, sd / open, the daily range table) -> the multiplier, or None (no calibration)."""


@dataclass
class Fit:
    name: str
    text: str
    params: dict[str, float]
    n: dict[str, int]
    fallback: list[str]
    ci: dict[str, tuple[float, float] | None]
    m: Multiplier = field(repr=False)


def fit_types(
    name: str, text: str, days: Sequence[CalDay], key: Callable[[date], str], keys: Sequence[str]
) -> Fit:
    ins = [d for d in days if not d.oos]
    allm = float(np.mean([d.r for d in ins])) if ins else 1.0
    params: dict[str, float] = {}
    n: dict[str, int] = {}
    ci: dict[str, tuple[float, float] | None] = {}
    fb: list[str] = []
    for k in keys:
        rs = [d.r for d in ins if key(d.day) == k]
        n[k] = len(rs)
        ci[k] = boot_mean(rs)
        if len(rs) >= MIN_FIT:
            params[k] = float(np.mean(rs))
        else:
            params[k] = allm
            fb.append(k)

    def m(d: date, sd_frac: float, table: Mapping[date, float]) -> float | None:
        return params.get(key(d))

    return Fit(name, text, params, n, fb, ci, m)


def fit_model(days: Sequence[CalDay], cal: Calendar, table: Mapping[date, float]) -> Fit:
    """C3: r = a + b_quiet + b_high + c x trailing, OLS on the in-sample days."""
    xs, ys = [], []
    for d in days:
        if d.oos:
            continue
        t = trailing(table, d.day, d.sd / d.open)
        if t is None:
            continue
        ty = cal.repo_type(d.day)
        xs.append([1.0, float(ty == "quiet"), float(ty == "high"), t])
        ys.append(d.r)
    names = ["a", "b_quiet", "b_high", "c_trailing"]
    if len(ys) < len(names) + 2:
        return Fit("C3", "model (too few days)", {}, {"days": len(ys)}, names, {}, lambda *_: None)
    x, y = np.asarray(xs), np.asarray(ys)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    g = np.random.default_rng(SEED)
    draws = []
    for _ in range(BOOT // 4):
        i = g.integers(0, len(y), len(y))
        b, *_ = np.linalg.lstsq(x[i], y[i], rcond=None)
        draws.append(b)
    dr = np.asarray(draws)
    ci: dict[str, tuple[float, float] | None] = {
        nm: (float(np.percentile(dr[:, j], 2.5)), float(np.percentile(dr[:, j], 97.5)))
        for j, nm in enumerate(names)
    }
    params = {nm: float(beta[j]) for j, nm in enumerate(names)}

    def m(d: date, sd_frac: float, tab: Mapping[date, float]) -> float | None:
        t = trailing(tab, d, sd_frac)
        if t is None:
            return None
        ty = cal.repo_type(d)
        v = (
            params["a"]
            + params["b_quiet"] * (ty == "quiet")
            + params["b_high"] * (ty == "high")
            + params["c_trailing"] * t
        )
        return max(FLOOR, v)

    return Fit(
        "C3",
        "r on the repo type and the trailing 7-day range",
        params,
        {"days": len(ys)},
        [],
        ci,
        m,
    )


def fits_of(days: Sequence[CalDay], cal: Calendar, table: Mapping[date, float]) -> list[Fit]:
    return [
        fit_types(
            "C1",
            "per repo type (quiet, normal, high)",
            days,
            cal.repo_type,
            ("quiet", "normal", "high"),
        ),
        fit_types(
            "C2",
            "per business day, Saturday, Sunday, holiday weekday",
            days,
            cal.c2_type,
            ("business day", "Saturday", "Sunday", "holiday weekday"),
        ),
        fit_model(days, cal, table),
    ]


def excludes_one(fit: Fit) -> list[str]:
    """The fitted types whose in-sample ratio interval excludes 1 (C3: none, it has no types)."""
    if fit.name == "C3":
        return []
    return [
        k
        for k, ci in fit.ci.items()
        if ci is not None and k not in fit.fallback and (ci[0] > 1 or ci[1] < 1)
    ]


# --------------------------------------------------------------------------- 3: the payoff


def calibrate_rows(
    rows: Sequence[dfl.Row], m_of: Mapping[str, Fit], table: Mapping[date, float]
) -> list[dfl.Row]:
    """The rows with the sigma place recomputed from the calibrated sd (the open unchanged).
    `m_of`: the sigma source ("atm-iv", "dvol") -> its set's fit. No multiplier: no sigma."""
    out = []
    for r in rows:
        f = r.f
        nf = replace(f, sigma_k=None, sigma_widths=None, sigma_mid_bp=None)
        fit = m_of.get(f.sigma_source or "")
        if f.sigma_open is not None and f.sigma_sd is not None and fit is not None:
            d = date.fromisoformat(r.d.day)
            m = fit.m(d, f.sigma_sd / f.sigma_open, table)
            if m is not None:
                sg = dfl.SigmaDay(f.sigma_open, m * f.sigma_sd, f.sigma_source or "")
                k, w, bp = dfl.sigma_place(sg, r.d.range_low, r.d.range_high, r.d.close)
                nf = replace(
                    nf, sigma_sd=m * f.sigma_sd, sigma_k=k, sigma_widths=w, sigma_mid_bp=bp
                )
        out.append(dfl.Row(r.d, nf))
    return out


def b3_pick(r: dfl.Row) -> str | None:
    return dfl.defence(r) if dfl.near_sigma(r) else None


@dataclass
class Paired:
    raw: dfl.Stat
    cal: dfl.Stat
    diff: float | None
    diff_ci: tuple[float, float] | None
    pb_diff: float | None
    pb_diff_ci: tuple[float, float] | None


def _kept(rows: Sequence[dfl.Row]) -> list[tuple[str, str | None, float | None]]:
    out = []
    for r in dfl.universe(rows, "wall"):
        d = b3_pick(r)
        if d is not None:
            h, pb = dfl.outcome(r, d)
            out.append((r.d.day, h, pb))
    return out


def paired(raw: Sequence[dfl.Row], cal: Sequence[dfl.Row], seed: int = SEED) -> Paired:
    """B3 on the raw and the calibrated rows of one sample; the paired by-day differences."""
    plain = dfl.universe(raw, "dec")
    s_raw = dfl.evaluate("raw", dfl.universe(raw, "wall"), b3_pick, plain)
    s_cal = dfl.evaluate("calibrated", dfl.universe(cal, "wall"), b3_pick, plain)
    kr, kc = _kept(raw), _kept(cal)
    br = dfl._day_counts((d, h) for d, h, _ in kr)
    bc = dfl._day_counts((d, h) for d, h, _ in kc)
    days = sorted({r.d.day for r in dfl.universe(raw, "wall")})
    diff = None if s_raw.p is None or s_cal.p is None else s_cal.p - s_raw.p
    diff_ci = pb_ci = None
    pr = [pb for _, _, pb in kr if pb is not None]
    pc = [pb for _, _, pb in kc if pb is not None]
    pb_diff = float(np.mean(pc) - np.mean(pr)) if pr and pc else None
    if len(days) >= 2:
        idx = np.random.default_rng(seed).integers(0, len(days), size=(BOOT, len(days)))
        dd = dfl._boot_p(bc, days, idx) - dfl._boot_p(br, days, idx)
        dd = dd[np.isfinite(dd)]
        if len(dd):
            diff_ci = (float(np.percentile(dd, 2.5)), float(np.percentile(dd, 97.5)))
        sums: dict[str, np.ndarray] = {}
        for name, k in (("r", kr), ("c", kc)):
            s = np.zeros((len(days), 2))
            pos = {d: i for i, d in enumerate(days)}
            for d, _, pb in k:
                if pb is not None and d in pos:
                    s[pos[d]] += (pb, 1)
            sums[name] = s
        with np.errstate(invalid="ignore", divide="ignore"):
            mc = sums["c"][idx, 0].sum(1) / sums["c"][idx, 1].sum(1)
            mr = sums["r"][idx, 0].sum(1) / sums["r"][idx, 1].sum(1)
        q = (mc - mr)[np.isfinite(mc - mr)]
        if len(q):
            pb_ci = (float(np.percentile(q, 2.5)), float(np.percentile(q, 97.5)))
    return Paired(s_raw, s_cal, diff, diff_ci, pb_diff, pb_ci)


def touch_reverse(d: CalDay, k: float, minutes: int, sd: float | None = None) -> list[bool | None]:
    """Per side (+, -): None when not touched or the mark is past the day's end; else whether
    the close `minutes` after the touching bar's end is back inside the level."""
    s = d.sd if sd is None else sd
    out: list[bool | None] = []
    day_end = int(d.t[0]) // DAY * DAY + DAY
    for side in (1, -1):
        lv = d.open + side * k * s
        hit = d.h >= lv if side > 0 else d.low_ <= lv
        if not bool(np.any(hit)):
            out.append(None)
            continue
        i = int(np.argmax(hit))
        mark = int(d.t[i]) + d.bar + minutes * 60  # the end of the bar `minutes` later
        if mark > day_end:
            out.append(None)
            continue
        j = int(np.searchsorted(d.t, mark - d.bar, side="right")) - 1  # the last bar closed by then
        c = float(d.c[j])
        out.append(c < lv if side > 0 else c > lv)
    return out


@dataclass
class Reverse:
    touched: int
    back: int

    @property
    def p(self) -> float | None:
        return self.back / self.touched if self.touched else None


def reverse_table(
    days: Sequence[CalDay], cal: Calendar, fit: Fit, table: Mapping[date, float]
) -> dict[tuple[str, int, int, str], Reverse]:
    """(label, k, minutes, "raw" | "calibrated") -> the touch-and-reverse counts."""
    labs = ("all", "repo: quiet", "repo: normal", "repo: high", "Saturday", "Sunday", XMAS)
    out: dict[tuple[str, int, int, str], Reverse] = {}
    for d in days:
        m = fit.m(d.day, d.sd / d.open, table)
        ls = [lab for lab in labs if lab in cal.labels(d.day)]
        for k in LEVELS:
            for mins in HORIZONS:
                for kind, sd in (("raw", d.sd), ("calibrated", None if m is None else m * d.sd)):
                    if sd is None:
                        continue
                    res = [x for x in touch_reverse(d, k, mins, sd) if x is not None]
                    for lab in ls:
                        rv = out.setdefault((lab, k, mins, kind), Reverse(0, 0))
                        rv.touched += len(res)
                        rv.back += sum(res)
    return out


# --------------------------------------------------------------------------- the verdict


def verdict(fit: Fit, oos: Paired) -> str:
    a = oos.cal.resolved >= MIN_N and oos.diff_ci is not None and oos.diff_ci[0] > 0
    b = bool(excludes_one(fit))
    if a and b:
        return "candidate"
    if (oos.diff or -1) > 0 or b:
        return "watch"
    return "no"


# --------------------------------------------------------------------------- the report


def _p(x: float | None, d: int = 0) -> str:
    return "-" if x is None else f"{100 * x:.{d}f} %"


def _x(x: float | None, d: int = 2) -> str:
    return "-" if x is None else f"{x:.{d}f}"


def _ci(ci: tuple[float, float] | None, d: int = 2) -> str:
    return "-" if ci is None else f"{ci[0]:.{d}f}-{ci[1]:.{d}f}"


def _pci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{100 * ci[0]:.0f}-{100 * ci[1]:.0f} %"


def _pp(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:+.1f} pp"


def _ppci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{100 * ci[0]:+.1f} to {100 * ci[1]:+.1f}"


def _bp(x: float | None) -> str:
    return "-" if x is None else f"{x:+.1f}"


def _thin(n: int) -> str:
    return " **thin**" if n < MIN_N else ""


def cal_table(rows: Sequence[CalRow]) -> list[str]:
    out = [
        "| day type | n | range ratio (95 %) | close ratio (95 %) | close in ±1 / ±2 sigma "
        "| touch ±1 / ±2 sigma | IV (annual) | realised | IV vs business days | realised vs "
        "business days |",
        "|---|---|---|---|---|---|---|---|---|---|",
        f"| *normal / Brownian* | | 1.00 | 1.00 | 68 % / 95 % | {_p(touch_either(1))} / "
        f"{_p(touch_either(2))} | | | 1.00 | 1.00 |",
    ]
    for x in rows:
        if not x.n:
            out.append(f"| {x.label} | 0 | - | - | - | - | - | - | - | - |")
            continue
        out.append(
            f"| {x.label} | {x.n}{_thin(x.n)} | **{_x(x.ratio)}** ({_ci(x.ratio_ci)}) | "
            f"{_x(x.close_rms)} ({_ci(x.close_ci)}) | {_p(x.in1)} / {_p(x.in2)} | "
            f"{_p(x.touch1)} / {_p(x.touch2)} | {_p(x.iv)} | {_p(x.rv)} | "
            f"{_x(x.iv_rel)} ({_ci(x.iv_rel_ci)}) | {_x(x.rv_rel)} ({_ci(x.rv_rel_ci)}) |"
        )
    return out


def fit_lines(fit: Fit) -> list[str]:
    if fit.name == "C3":
        if not fit.params:
            return [f"- **C3** {fit.text}: not fitted ({fit.n})."]
        ps_ = ", ".join(f"{k} {v:+.3f} ({_ci(fit.ci.get(k), 3)})" for k, v in fit.params.items())
        return [f"- **C3** {fit.text}, {fit.n['days']} in-sample days: {ps_}."]
    parts = []
    for k, v in fit.params.items():
        fb = " (fallback: all days)" if k in fit.fallback else ""
        parts.append(f"{k} **{v:.2f}** (n {fit.n[k]}, {_ci(fit.ci.get(k))}){fb}")
    ex = excludes_one(fit)
    return [
        f"- **{fit.name}** {fit.text}: "
        + "; ".join(parts)
        + ". Interval excludes 1: "
        + (", ".join(ex) if ex else "none")
        + "."
    ]


def b3_head() -> list[str]:
    return [
        "| calibration | sample | raw: hit (by day) n, near sigma, pb | calibrated: hit (by day) "
        "n, near sigma, pb | Δ hit (paired by day 95 %) | Δ pb bp (95 %) | verdict |",
        "|---|---|---|---|---|---|---|",
    ]


def _stat(s: dfl.Stat) -> str:
    return (
        f"{_p(s.p)} ({_pci(s.day_ci)}) n {s.resolved}{_thin(s.resolved)}, "
        f"{_p(s.share)}, {_bp(s.pb_bp)}"
    )


def b3_row(fit: str, sample: str, x: Paired, v: str) -> str:
    return (
        f"| {fit} | {sample} | {_stat(x.raw)} | {_stat(x.cal)} | {_pp(x.diff)} "
        f"({_ppci(x.diff_ci)}) | {_bp(x.pb_diff)} ({_ci(x.pb_diff_ci, 1)}) | {v} |"
    )


def reverse_lines(rev: Mapping[tuple[str, int, int, str], Reverse], title: str) -> list[str]:
    labs = sorted({k[0] for k in rev}, key=lambda s: LABELS.index(s) if s in LABELS else 99)
    out = [
        f"#### {title}",
        "",
        "| day type | level | raw: back in 30 / 60 min (touches) | calibrated (C1): back in "
        "30 / 60 min (touches) |",
        "|---|---|---|---|",
    ]
    for lab in labs:
        for k in LEVELS:
            cells = []
            for kind in ("raw", "calibrated"):
                a, b = rev.get((lab, k, 30, kind)), rev.get((lab, k, 60, kind))
                if a is None or b is None:
                    cells.append("-")
                    continue
                cells.append(f"{_p(a.p)} / {_p(b.p)} ({a.touched}/{b.touched}{_thin(a.touched)})")
            out.append(f"| {lab} | ±{k} sigma | {cells[0]} | {cells[1]} |")
    return out


@dataclass
class Result:
    sets: dict[str, list[CalDay]]
    cal: dict[str, list[CalRow]]
    cal_ins: dict[str, list[CalRow]]
    fits: dict[str, list[Fit]]
    b3: dict[str, dict[str, Paired]]  # fit name -> sample -> paired
    verdicts: dict[str, str]
    reverse: dict[str, dict[tuple[str, int, int, str], Reverse]]
    overlap: list[tuple[str, float, float, float, float]]
    notes: list[str]
    comparisons: int = 0


def analyse(
    sets: Mapping[str, list[CalDay]],
    rows: Sequence[dfl.Row],
    table: Mapping[date, float],
    overlap: Sequence[tuple[str, float, float, float, float]] = (),
    notes: Sequence[str] = (),
) -> Result:
    years = {d.day.year for s in sets.values() for d in s} | {d.year for d in table}
    years |= {date.fromisoformat(r.d.day).year for r in rows}
    cal = Calendar.of(years or {2026})
    calrows = {k: calibration(v, cal) for k, v in sets.items()}
    ins = {k: calibration([d for d in v if not d.oos], cal) for k, v in sets.items()}
    fits = {k: fits_of(v, cal, table) for k, v in sets.items()}
    parts_raw = dfl.split(rows)
    b3: dict[str, dict[str, Paired]] = {}
    verdicts: dict[str, str] = {}
    for j, name in enumerate(("C1", "C2", "C3")):
        m_of = {}
        if "0dte" in fits:
            m_of["atm-iv"] = fits["0dte"][j]
        if "dvol" in fits:
            m_of["dvol"] = fits["dvol"][j]
        parts_cal = dfl.split(calibrate_rows(rows, m_of, table))
        b3[name] = {s: paired(parts_raw[s], parts_cal[s]) for s in dfl.SAMPLES}
        if "0dte" in fits:
            verdicts[name] = verdict(fits["0dte"][j], b3[name]["held out"])
    reverse = {k: reverse_table(v, cal, fits[k][0], table) for k, v in sets.items()}
    looked = sum(sum(x.n > 0 for x in v) * 6 for v in calrows.values())
    looked += sum(len(f) for f in fits.values())
    looked += 3 * len(dfl.SAMPLES) * 2
    looked += sum(len(v) for v in reverse.values())
    return Result(
        dict(sets), calrows, ins, fits, b3, verdicts, reverse, list(overlap), list(notes), looked
    )


def render(res: Result, first: date, last: date) -> str:
    lines = [
        f"## Sigma calibration by day type ({first} → {last}, the live days, and the DVOL proxy)",
        "",
        f"Held out from {ps.OOS_FROM}. Bootstrap intervals: {BOOT} draws of the days. "
        f"Counts under {MIN_N} are **thin**. Comparisons made: **{res.comparisons}** (about "
        f"{res.comparisons // 20} would look significant at 5 % by chance alone).",
        "",
    ]
    names = {
        "0dte": "the 0DTE ATM IV sigma (what the bot uses)",
        "dvol": "the DVOL proxy (open x DVOL / sqrt 365; a 30-day IV, labelled proxy)",
    }
    for k, rows in res.cal.items():
        days = res.sets[k]
        span = f"{days[0].day} → {days[-1].day}" if days else "none"
        srcs = sorted({d.source for d in days})
        lines += [
            f"### 1. Calibration: {names.get(k, k)}",
            "",
            f"{len(days)} days, {span} (sources: {', '.join(srcs)}). Range ratio: "
            f"(high - low) / ({K_RANGE:.3f} x sigma), 1 when sigma is right. Close ratio: "
            "sqrt(mean(((close - open) / sigma)²)), 1 when sigma is right. IV and realised: "
            "annual %, realised = (high - low) / open / 1.596 x sqrt(365).",
            "",
            *cal_table(rows),
            "",
            "In sample only (the days the multipliers are fitted on):",
            "",
            *cal_table(res.cal_ins[k]),
            "",
            "**The fitted multipliers** (in sample):",
            "",
            *[ln for f in res.fits[k] for ln in fit_lines(f)],
            "",
        ]
    if res.overlap:
        lines += [
            "### The recorder against the rebuilt 0DTE sigma (the days both exist)",
            "",
            "| day | rebuilt open | rebuilt IV | recorder open | recorder IV |",
            "|---|---|---|---|---|",
            *[
                f"| {d} | {a:,.1f} | {_p(b, 1)} | {c:,.1f} | {_p(e, 1)} |"
                for d, a, b, c, e in res.overlap
            ],
            "",
        ]
    lines += [
        "### 3. The payoff: study 3's B3 (a wall within one width of ±1/±2 sigma, defended)",
        "",
        "Backtest rows: the 0DTE ATM-IV sigma with the `0dte` multipliers. Live rows: the DVOL "
        "sigma with the `dvol` multipliers. hit = right / (right + wrong); near sigma = the share "
        "of the `wall` universe the variant keeps; pb = the one-slice playbook mean, net bp.",
        "",
        *b3_head(),
    ]
    for name, by in res.b3.items():
        for s, x in by.items():
            v = res.verdicts.get(name, "-") if s == "held out" else ""
            lines.append(b3_row(name, s, x, f"**{v}**" if v else ""))
    lines += ["", "### 3b. Touch and reverse at the sigma levels (raw against C1)", ""]
    for k, rev in res.reverse.items():
        lines += [*reverse_lines(rev, names.get(k, k)), ""]
    if res.notes:
        lines += ["### Data notes", "", *[f"- {n}" for n in res.notes], ""]
    return "\n".join(lines).rstrip() + "\n"


def _stat_json(s: dfl.Stat) -> dict[str, Any]:
    return {
        "p": s.p,
        "day_ci": s.day_ci,
        "n": s.resolved,
        "kept": s.kept,
        "universe": s.universe_n,
        "share": s.share,
        "pb_bp": s.pb_bp,
    }


def to_json(res: Result, first: date, last: date) -> dict[str, Any]:
    return {
        "updated": date.today().isoformat(),
        "first": str(first),
        "last": str(last),
        "oos_from": str(ps.OOS_FROM),
        "comparisons": res.comparisons,
        "days": {k: len(v) for k, v in res.sets.items()},
        "calibration": {k: [vars(x) for x in v] for k, v in res.cal.items()},
        "calibration_in_sample": {k: [vars(x) for x in v] for k, v in res.cal_ins.items()},
        "fits": {
            k: [
                {
                    "name": f.name,
                    "text": f.text,
                    "params": f.params,
                    "n": f.n,
                    "fallback": f.fallback,
                    "ci": f.ci,
                    "excludes_1": excludes_one(f),
                }
                for f in v
            ]
            for k, v in res.fits.items()
        },
        "b3": {
            name: {
                s: {
                    "raw": _stat_json(x.raw),
                    "calibrated": _stat_json(x.cal),
                    "diff": x.diff,
                    "diff_ci": x.diff_ci,
                    "pb_diff": x.pb_diff,
                    "pb_diff_ci": x.pb_diff_ci,
                }
                for s, x in by.items()
            }
            for name, by in res.b3.items()
        },
        "verdicts": res.verdicts,
        "touch_reverse": {
            k: [
                {"label": a, "k": b, "minutes": c, "kind": e, "touched": r.touched, "back": r.back}
                for (a, b, c, e), r in sorted(v.items())
            ]
            for k, v in res.reverse.items()
        },
        "overlap": res.overlap,
        "notes": res.notes,
    }


# --------------------------------------------------------------------------- loading


def load_live_candles(folder: Path) -> Bars:
    cs: list[dict[str, Any]] = []
    for p in sorted(folder.glob("candles-*.json")):
        cs += json.loads(p.read_text())
    return candles_json_bars(cs)


def load_sets(
    store: ResearchStore,
    live_dir: Path,
    sigma_dir: Path,
    first: date,
    last: date,
    say: Callable[[str], None] = print,
    extend: bool = True,
) -> tuple[dict[str, list[CalDay]], dict[date, float], list[Any], list[str]]:
    """The two sets, the daily range table, the overlap rows and the data notes."""
    from agentic_daytrade_lab.research.playbook_replay import build_series
    from agentic_daytrade_lab.research.stable_walls_study import check_load

    check_load(LOAD)
    notes: list[str] = []
    a = ps._midnight(first) - timedelta(days=TRAIL + 1)
    b = ps._midnight(last) + timedelta(days=1)
    spot = store.load(BINANCE_SPOT, dfl.THIRTY, a, b)
    perp = store.load(DERIBIT_PERP, dfl.THIRTY, a, b)
    days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
    series, used = build_series(spot, perp, days)
    sig = dfl.sigma_backtest(store, series.bars, first, last)
    sl = day_slices(series.bars)
    back = [
        cal_day(series.bars, *sl[d], d, s.sd, "0dte", f"atm-iv rebuilt ({used.get(d, '?')})")
        for d, s in sorted(sig.items())
        if d in sl
    ]
    notes.append(
        f"0DTE backtest: {len(sig)} days with a rebuilt sigma, {len(back)} of them complete; "
        f"perpetual days {sum(v == DERIBIT_PERP for v in used.values())}, Binance spot "
        f"{sum(v == BINANCE_SPOT for v in used.values())} (of the {len(used)} loaded)."
    )
    live = load_live_candles(live_dir)
    rec = read_recorded(sigma_dir) if sigma_dir.exists() else []
    if not rec:
        notes.append(f"no recorder rows at {sigma_dir}: the live 0DTE days are missing")
    have = {d.day for d in back}
    rdays = [d for d in recorded_days(rec, live) if d.day not in have]
    skipped = [str(r.day) for r in rec if not usable(r)]
    notes.append(
        f"0DTE live (the recorder): {len(rec)} rows, {len(rdays)} used after the backtest; "
        f"late beyond {LATE_MAX} left out: {', '.join(skipped) or 'none'}; days without a "
        f"complete 30 s day of candles: "
        f"{', '.join(str(r.day) for r in rec if r.day not in day_slices(live)) or 'none'}."
    )
    overlap = []
    for r in rec:
        if r.day in sig:
            s = sig[r.day]
            overlap.append(
                (str(r.day), s.open, s.sd / s.open * math.sqrt(DAYS_PER_YEAR), r.open, r.iv)
            )
    spot5 = store.load(BINANCE_SPOT, timedelta(minutes=5))
    dvol_t, dvol = store.load_dvol()
    if extend:
        dvol_t, dvol = dfl.extend_dvol(dvol_t, dvol, say)
    proxy = dvol_days(spot5, dvol_t, dvol)
    last5 = proxy[-1].day if proxy else None
    more = [d for d in dvol_days(live, dvol_t, dvol, COMPLETE) if last5 is None or d.day > last5]
    proxy += [replace(d, source="dvol (perp live candles)") for d in more]
    notes.append(
        f"DVOL proxy: {len(proxy)} days ({proxy[0].day if proxy else '-'} → "
        f"{proxy[-1].day if proxy else '-'}), {len(more)} of them from the monitor's candles."
    )
    table = daily_table(proxy, back, rdays)
    table.update(ranges_of(series.bars))
    table.update({d: v for d, v in ranges_of(live).items() if d not in table})
    return {"0dte": back + rdays, "dvol": proxy}, table, overlap, notes


def study(
    store: ResearchStore,
    report: Path | None,
    filters_cache: Path,
    live_dir: Path,
    sigma_dir: Path = SIGMA_COPY,
    first: date = ps.FIRST,
    last: date = ps.LAST,
    extend: bool = True,
    say: Callable[[str], None] = print,
) -> int:
    bp = filters_cache / f"rows-backtest-{first}-{last}.parquet"
    lp = filters_cache / "rows-live.parquet"
    if not bp.exists():
        say(f"{bp}: run `adl-research direction-filters` first (study 3's rows)")
        return 1
    rows = dfl.load(bp) + (dfl.load(lp) if lp.exists() else [])
    sets, table, overlap, notes = load_sets(store, live_dir, sigma_dir, first, last, say, extend)
    res = analyse(sets, rows, table, overlap, notes)
    text = render(res, first, last)
    say(text)
    if report is not None:
        ps.write_single(report, text, KEY)
        write_text(
            report.with_suffix(".json"),
            json.dumps(dfl._json(to_json(res, first, last)), indent=2, ensure_ascii=False) + "\n",
        )
    return 0
