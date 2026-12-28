"""#374: shake-outs around the Tokyo, Europe and US cash opens (E5, tier 2 evidence).

**The owner (2026-12-28):** "every US market has a shake out moment on the first 5-10 minutes. Be
careful on the stops. Best practice: do not open trades close to a market start due to shake out.
This happens on USA open market, Japan, Europe. Also usually 10 minutes before the market opens,
bots start and might create traps to catch liquidity."

**The opens** (`market_hours.EXCHANGES`), each on its own clock (`zoneinfo`, so daylight time moves
them by itself): Tokyo 09:00 Asia/Tokyo, Europe 08:00 Europe/London (Frankfurt's 09:00 is the same
instant), US 09:30 America/New_York. An exchange trades on its weekdays that are not in its
holiday table; on the other local dates the same local clock minute is the **closed-day control**.

**An event** is one exchange's open minute A on one local date. Minute m (m = -30 ... +29) is the
minute [A + m, A + m + 1): two 30 s bars. For each minute, from the 30 s bars only:

- *range in ATR:* the minute's high - low over the event's ATR, the mean 1-minute true range of
  the 120 minutes [A - 150, A - 30) (at least `ATR_MIN` complete ones; known before the window);
- *wick against the prior trend:* the trend is the sign of the minute's first price (the close
  of minute m - 1) minus the close of minute m - 31 (the 30 minutes before it, no look-ahead); the
  wick against it is the lower wick in an up trend (min(open, close) - low), the upper one in a
  down trend, in ATR;
- *stop-and-return:* a long and a short entered at the minute's open, each with a stop at the
  playbook's median entry stop distance (bp; from the base replay's trades, or `--stop-bp`): the
  stop is hit and, in a later 30 s bar, the price comes back to the entry, all within 15 minutes.
  `sr_any`: either side; `sr_trend`: the side of the prior trend; `stop_hit`: either stop hit;
- *flow reversal* (the perpetual's bars, which have the aggressor side): the minute's net
  aggression (buy - sell) has the sign opposite to the 5 minutes before it.

**Missing data is missing.** A 30 s bar with no volume is the recorder's or the exchange's flat
filler of an outage (#294): it is dropped, never read as a quiet bar; a minute without both its
bars has no value, a stop-and-return without its 30 bars has none, an event without its ATR is
dropped (counted).

**Controls:** the same local clock minutes on the local dates the exchange is closed (weekends
and its holidays; the weekday holidays are counted apart) and random minutes: `RANDOM_PER_DAY` a
UTC day, at least `RANDOM_CLEAR` from any of the three opens' clock minutes. Both controls see the
daily events that do not depend on an exchange (the 00:00 UTC candle and funding, Deribit's 08:00
UTC expiry): only the open is different.

**Intervals:** the event (a day) is the unit; each mean's 95 % interval and each open - control
difference's are bootstraps over the events (`BOOT` resamples, seeded). Splits: weekday, the
DVOL band at 00:00 UTC (C1's bands), the gamma regime of the hourly walls row known at A - 30
(where one is fresh) and the exchange's daylight time.

**The replay variant:** the live rules (`first_exit_target.LIVE`) against the same with no new
trade within `--blackout` minutes either side of each open (`ReplayConfig.open_blackout_minutes`),
day by day net of fees, as `first-exit-target` does; each run cached (resumable).
"""

import json
import math
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import first_exit_target as fe
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import walls_history
from agentic_daytrade_lab.research.fast_exit import trade_json, trade_of
from agentic_daytrade_lab.research.market_hours import EXCHANGES, Exchange, brt, near_an_open
from agentic_daytrade_lab.research.playbook_replay import DayBook, ReplayConfig, ReplayTrade
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.replay import ci95
from agentic_daytrade_lab.research.stable_walls_study import check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, DERIBIT_PERP, Bars, ResearchStore

KEY = "market-open-shakeout"
SOURCES = {"perp": DERIBIT_PERP, "spot": BINANCE_SPOT}
THIRTY = timedelta(seconds=30)
SLOT_S = 30
MINUTES = tuple(range(-30, 30))
"""Minute m is [open + m, open + m + 1): -30 ... +29 cover [open - 30 min, open + 30 min)."""
ATR_FROM, ATR_TO, ATR_MIN = -150, -30, 100
TREND_MINUTES = 30
SR_SLOTS = 30  # 15 minutes of 30 s bars
FLOW_PRIOR = 5
CORE = (-10, 10)
WINDOWS: tuple[tuple[str, int, int], ...] = (
    ("-30 to -11", -30, -10),
    ("-10 to -1", -10, 0),
    ("0 to +9", 0, 10),
    ("+10 to +29", 10, 30),
)
RANDOM_PER_DAY = 3
RANDOM_CLEAR = timedelta(minutes=90)
SEED = 374
BOOT = 2000
BOOT_MINUTE = 500
LOAD = 8.0
MIN_OPEN, MIN_CLOSED = 30, 15
BLACKOUT = 10
MEASURES = ("range_atr", "wick_atr", "sr_any", "sr_trend", "stop_hit", "flow_rev")
LABELS = {
    "range_atr": "range (ATR)",
    "wick_atr": "wick against the trend (ATR)",
    "sr_any": "stop-and-return, either side",
    "sr_trend": "stop-and-return, the trend's side",
    "stop_hit": "stop hit, either side",
    "flow_rev": "flow reversal",
}
RATES = frozenset({"sr_any", "sr_trend", "stop_hit", "flow_rev"})
KINDS = ("open", "closed", "random")
SECONDS_PER_DAY = fe.SECONDS_PER_DAY
LOAD_SECONDS = fe.LOAD_SECONDS
EVENT_SECONDS = 15.0
"""The event study of one source, about (the bars' read and ~2,000 events, both bootstraps)."""


# --------------------------------------------------------------------------- the bars


@dataclass(frozen=True)
class Grid:
    """30 s bars on a dense grid from a UTC midnight, the missing and filler bars NaN; and the
    same as 1-minute candles (a minute with both its bars)."""

    t0: int
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    ok: np.ndarray
    mo: np.ndarray
    mh: np.ndarray
    ml: np.ndarray
    mc: np.ndarray
    mok: np.ndarray
    mnet: np.ndarray  # the minute's buy - sell; NaN where a bar has no aggressor side
    bars: int  # real bars read
    fillers: int  # bars dropped as fillers (no volume)

    @staticmethod
    def of(bars: Bars) -> "Grid":
        if len(bars) == 0:
            raise ValueError("no bars")
        t0 = int(bars.t[0]) // 86400 * 86400
        n = (int(bars.t[-1]) - t0) // SLOT_S + 1
        n += n % 2
        aligned = (bars.t - t0) % SLOT_S == 0
        real = aligned & (bars.v > 0) & np.isfinite(bars.c) & np.isfinite(bars.h)
        real &= np.isfinite(bars.low) & np.isfinite(bars.o)
        fillers = int(np.sum(aligned & ~(bars.v > 0)))
        idx = ((bars.t[real] - t0) // SLOT_S).astype(np.int64)

        def put(x: np.ndarray) -> np.ndarray:
            out = np.full(n, np.nan)
            out[idx] = x[real]
            return out

        o, h, low, c = put(bars.o), put(bars.h), put(bars.low), put(bars.c)
        net = put(bars.buy - bars.sell)
        ok = np.isfinite(c)
        mok = ok[0::2] & ok[1::2]
        nan = np.where(mok, 0.0, np.nan)
        return Grid(
            t0=t0,
            o=o,
            h=h,
            low=low,
            c=c,
            ok=ok,
            mo=o[0::2] + nan,
            mh=np.maximum(h[0::2], h[1::2]) + nan,
            ml=np.minimum(low[0::2], low[1::2]) + nan,
            mc=c[1::2] + nan,
            mok=mok,
            mnet=net[0::2] + net[1::2],
            bars=int(np.sum(real)),
            fillers=fillers,
        )

    def minute(self, at: datetime) -> int:
        return (int(at.timestamp()) - self.t0) // 60


def atr(g: Grid, j0: int) -> float | None:
    """The mean 1-minute true range of minutes [j0 + ATR_FROM, j0 + ATR_TO); None with fewer
    than `ATR_MIN` complete minutes."""
    a, b = j0 + ATR_FROM, j0 + ATR_TO
    if a < 1 or b > len(g.mok):
        return None
    h, low, prev = g.mh[a:b], g.ml[a:b], g.mc[a - 1 : b - 1]
    hl = h - low
    tr = np.where(np.isfinite(prev), np.fmax(hl, np.fmax(np.abs(h - prev), np.abs(low - prev))), hl)
    good = tr[np.isfinite(tr)]
    if len(good) < ATR_MIN:
        return None
    value = float(np.mean(good))
    return value if value > 0 else None


def stop_and_return(g: Grid, s0: int, stop_bp: float) -> tuple[bool, bool, bool, bool] | None:
    """(long stopped, long returned, short stopped, short returned) for entries at slot s0's open
    with stops `stop_bp` away, over the 30 bars from s0; None when one of them is missing."""
    b = s0 + SR_SLOTS
    if s0 < 0 or b > len(g.ok) or not bool(np.all(g.ok[s0:b])):
        return None
    p = float(g.o[s0])
    d = p * stop_bp / 1e4
    lows, highs = g.low[s0:b], g.h[s0:b]
    out: list[bool] = []
    for hit, back in ((lows <= p - d, highs >= p), (highs >= p + d, lows <= p)):
        k = int(np.argmax(hit)) if bool(np.any(hit)) else -1
        out += [k >= 0, k >= 0 and bool(np.any(back[k + 1 :]))]
    return out[0], out[1], out[2], out[3]


def minute_values(g: Grid, j: int, scale: float, stop_bp: float) -> dict[str, float]:
    """Minute j's measures (NaN: missing)."""
    v = dict.fromkeys(MEASURES, math.nan)
    if j < TREND_MINUTES + 1 or j >= len(g.mok):
        return v
    if g.mok[j]:
        v["range_atr"] = float(g.mh[j] - g.ml[j]) / scale
    move = float(g.mc[j - 1] - g.mc[j - 1 - TREND_MINUTES])
    trend = 0 if not math.isfinite(move) or move == 0 else (1 if move > 0 else -1)
    if g.mok[j] and trend:
        o, c, h, low = float(g.mo[j]), float(g.mc[j]), float(g.mh[j]), float(g.ml[j])
        wick = min(o, c) - low if trend > 0 else h - max(o, c)
        v["wick_atr"] = wick / scale
    sr = stop_and_return(g, 2 * j, stop_bp)
    if sr is not None:
        long_hit, long_back, short_hit, short_back = sr
        v["sr_any"] = float(long_back or short_back)
        v["stop_hit"] = float(long_hit or short_hit)
        if trend:
            v["sr_trend"] = float(long_back if trend > 0 else short_back)
    if j >= FLOW_PRIOR:
        now, prior = float(g.mnet[j]), float(np.sum(g.mnet[j - FLOW_PRIOR : j]))
        if math.isfinite(now) and math.isfinite(prior) and now != 0 and prior != 0:
            v["flow_rev"] = float(now * prior < 0)
    return v


# --------------------------------------------------------------------------- the events


@dataclass(frozen=True)
class Event:
    exchange: str  # Exchange.key
    kind: str  # "open", "closed" or "random"
    at: datetime  # the open's minute (a closed day's: the same local clock minute), UTC
    day: date  # the exchange's local date (random: the UTC date)
    holiday: bool  # a weekday the exchange is closed
    summer: bool  # the exchange's daylight time is on
    dvol: str
    regime: str
    values: dict[str, np.ndarray]  # measure -> one value a minute of MINUTES (NaN: missing)

    def window(self, measure: str, a: int, b: int) -> float:
        """The event's mean of `measure` over minutes [a, b) (NaN: none known)."""
        x = self.values[measure][a - MINUTES[0] : b - MINUTES[0]]
        x = x[np.isfinite(x)]
        return float(np.mean(x)) if len(x) else math.nan


@dataclass(frozen=True)
class Context:
    """What is known at an event besides the bars: DVOL and the hourly walls rows."""

    dvol_t: np.ndarray
    dvol: np.ndarray
    walls: walls_history.WallsAt | None

    def dvol_band(self, at: datetime) -> str:
        midnight = int(datetime(at.year, at.month, at.day, tzinfo=UTC).timestamp())
        k = int(np.searchsorted(self.dvol_t, midnight, side="right")) - 1
        if k < 0 or midnight - int(self.dvol_t[k]) > 7200 or not math.isfinite(self.dvol[k]):
            return "unknown"
        d = float(self.dvol[k])
        return "low (<= 45)" if d <= 45 else "mid (45-70)" if d <= 70 else "high (> 70)"

    def regime(self, at: datetime) -> str:
        if self.walls is None:
            return "unknown"
        known = at - timedelta(minutes=30)
        row: WallRow | None = self.walls.at(known)
        if row is None or not self.walls.fresh(row, known) or not row.regime:
            return "unknown"
        return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
            row.regime, row.regime.lower()
        )


def anchors(ex: Exchange, first: date, last: date) -> list[tuple[str, date, datetime]]:
    """(kind, local date, UTC minute) of every local date whose open's clock minute falls on a UTC
    date in [first, last]: "open" on a trading day, "closed" on the others."""
    out = []
    day = first - timedelta(days=1)
    while day <= last + timedelta(days=1):
        at = ex.clock(day)
        if first <= at.date() <= last:
            out.append(("open" if ex.trades(day) else "closed", day, at))
        day += timedelta(days=1)
    return out


def random_minutes(
    first: date, last: date, per_day: int = RANDOM_PER_DAY, seed: int = SEED
) -> list[datetime]:
    """`per_day` random whole minutes each UTC day, each at least `RANDOM_CLEAR` from every
    exchange's open clock minute (open or closed days alike). Seeded: the same every run."""
    rng = np.random.default_rng(seed)
    out: list[datetime] = []
    day = first
    while day <= last:
        midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
        clocks = [ex.clock(day + timedelta(days=k)) for ex in EXCHANGES for k in (-1, 0, 1)]
        free = [
            m
            for m in range(1440)
            if all(abs(midnight + timedelta(minutes=m) - c) >= RANDOM_CLEAR for c in clocks)
        ]
        for m in sorted(rng.choice(free, size=per_day, replace=False).tolist()):
            out.append(midnight + timedelta(minutes=int(m)))
        day += timedelta(days=1)
    return out


@dataclass(frozen=True)
class Dropped:
    no_atr: int = 0
    outside: int = 0


def event_at(
    g: Grid,
    ex_key: str,
    kind: str,
    day: date,
    at: datetime,
    holiday: bool,
    summer: bool,
    ctx: Context,
    stop_bp: float,
) -> Event | str:
    """The event, or why it is dropped ("outside" the bars, "no ATR")."""
    j0 = g.minute(at)
    if j0 + ATR_FROM < 1 or 2 * (j0 + MINUTES[-1]) + SR_SLOTS > len(g.ok):
        return "outside"
    scale = atr(g, j0)
    if scale is None:
        return "no ATR"
    rows = [minute_values(g, j0 + m, scale, stop_bp) for m in MINUTES]
    values = {k: np.array([r[k] for r in rows]) for k in MEASURES}
    return Event(ex_key, kind, at, day, holiday, summer, ctx.dvol_band(at), ctx.regime(at), values)


def events(
    g: Grid,
    first: date,
    last: date,
    ctx: Context,
    stop_bp: float,
    exchanges: Sequence[Exchange] = EXCHANGES,
    randoms: Sequence[datetime] | None = None,
) -> tuple[list[Event], dict[str, int]]:
    """Every open, closed-day and random event in [first, last] (UTC dates), and the dropped."""
    out: list[Event] = []
    dropped: dict[str, int] = {}
    for ex in exchanges:
        check_load(LOAD)
        for kind, day, at in anchors(ex, first, last):
            holiday = kind == "closed" and day.weekday() < 5
            e = event_at(g, ex.key, kind, day, at, holiday, ex.summer(day), ctx, stop_bp)
            if isinstance(e, str):
                dropped[f"{ex.key} {kind}: {e}"] = dropped.get(f"{ex.key} {kind}: {e}", 0) + 1
            else:
                out.append(e)
    for at in random_minutes(first, last) if randoms is None else randoms:
        e = event_at(g, "random", "random", at.date(), at, False, False, ctx, stop_bp)
        if isinstance(e, str):
            dropped[f"random: {e}"] = dropped.get(f"random: {e}", 0) + 1
        else:
            out.append(e)
    return out, dropped


# --------------------------------------------------------------------------- the statistics


@dataclass(frozen=True)
class Mean:
    n: int
    mean: float
    lo: float
    hi: float


@dataclass(frozen=True)
class Diff:
    diff: float
    lo: float
    hi: float


def _finite(xs: Sequence[float] | np.ndarray) -> np.ndarray:
    x = np.asarray(xs, dtype=np.float64)
    return x[np.isfinite(x)]


def boot_mean(xs: Sequence[float] | np.ndarray, n_boot: int = BOOT, seed: int = SEED) -> Mean:
    """The mean and its bootstrap 95 % interval (NaN under 2 values)."""
    x = _finite(xs)
    if len(x) < 2:
        return Mean(len(x), float(x[0]) if len(x) else math.nan, math.nan, math.nan)
    rng = np.random.default_rng(seed)
    m = x[rng.integers(0, len(x), (n_boot, len(x)))].mean(axis=1)
    return Mean(
        len(x), float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))
    )


def boot_diff(
    xs: Sequence[float] | np.ndarray,
    ys: Sequence[float] | np.ndarray,
    n_boot: int = BOOT,
    seed: int = SEED,
) -> Diff:
    """mean(x) - mean(y) and its 95 % interval, each group resampled on its own."""
    x, y = _finite(xs), _finite(ys)
    if len(x) < 2 or len(y) < 2:
        return Diff(math.nan, math.nan, math.nan)
    rng = np.random.default_rng(seed)
    mx = x[rng.integers(0, len(x), (n_boot, len(x)))].mean(axis=1)
    my = y[rng.integers(0, len(y), (n_boot, len(y)))].mean(axis=1)
    d = mx - my
    return Diff(
        float(x.mean() - y.mean()), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))
    )


def _of(evs: Sequence[Event], ex: str, kind: str) -> list[Event]:
    if kind == "random":
        return [e for e in evs if e.kind == "random"]
    return [e for e in evs if e.exchange == ex and e.kind == kind]


def windowed(evs: Sequence[Event], measure: str, a: int, b: int) -> list[float]:
    return [e.window(measure, a, b) for e in evs]


def excess_minutes(
    opens: Sequence[Event], closed: Sequence[Event], measure: str, n_boot: int = BOOT_MINUTE
) -> list[tuple[int, Diff]]:
    """Per minute, open - closed-day control of `measure` with its interval."""
    out = []
    for i, m in enumerate(MINUTES):
        d = boot_diff(
            [e.values[measure][i] for e in opens],
            [e.values[measure][i] for e in closed],
            n_boot,
            SEED + i,
        )
        out.append((m, d))
    return out


def above(rows: Sequence[tuple[int, Diff]]) -> list[int]:
    """The minutes whose interval is above 0."""
    return [m for m, d in rows if math.isfinite(d.lo) and d.lo > 0]


def shown(opens: Sequence[Event], closed: Sequence[Event]) -> str:
    """The event study's reading of one open over the core window [-10, +10)."""
    a, b = CORE
    if len(opens) < MIN_OPEN or len(closed) < MIN_CLOSED:
        return f"TOO FEW ({len(opens)} open, {len(closed)} closed days)"
    rng = boot_diff(windowed(opens, "range_atr", a, b), windowed(closed, "range_atr", a, b))
    sr = boot_diff(windowed(opens, "sr_any", a, b), windowed(closed, "sr_any", a, b))
    if rng.lo > 0 and sr.lo > 0:
        return "SHOWN (range and stop-and-return above the closed days)"
    if rng.lo > 0:
        return "RANGE ONLY (wider, but no more stop-and-return than the closed days)"
    if sr.lo > 0:
        return "STOPS ONLY (more stop-and-return, the range not wider)"
    return "NOT SHOWN (both intervals include 0, or below)"


# --------------------------------------------------------------------------- the report


def _num(x: float, d: int = 2) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:.{d}f}"


def _val(measure: str, x: float) -> str:
    if not math.isfinite(x):
        return "n/a"
    return f"{x:.1%}" if measure in RATES else f"{x:.2f}"


def _mean(measure: str, m: Mean) -> str:
    return f"{_val(measure, m.mean)} ({_val(measure, m.lo)}-{_val(measure, m.hi)}) n={m.n}"


def _diff(measure: str, d: Diff) -> str:
    if not math.isfinite(d.diff):
        return "n/a"
    if measure in RATES:
        return f"{d.diff * 100:+.1f} pp ({d.lo * 100:+.1f}, {d.hi * 100:+.1f})"
    return f"{d.diff:+.2f} ({d.lo:+.2f}, {d.hi:+.2f})"


def _runs(minutes: Sequence[int]) -> str:
    """[-3, -2, -1, 4] -> "-3 to -1, +4"."""
    if not minutes:
        return "none"
    parts, start, prev = [], minutes[0], minutes[0]
    for m in [*minutes[1:], None]:
        if m is not None and m == prev + 1:
            prev = m
            continue
        parts.append(f"{start:+d}" if start == prev else f"{start:+d} to {prev:+d}")
        if m is not None:
            start = prev = m
    return ", ".join(parts)


SPLITS: tuple[tuple[str, Callable[[Event], str], bool], ...] = (
    ("Weekday (open days; the control: every closed day)", lambda e: e.at.strftime("%a"), False),
    ("DVOL band at 00:00 UTC", lambda e: e.dvol, True),
    ("Gamma regime (hourly walls at -30 min)", lambda e: e.regime, True),
    ("Daylight time on the exchange's clock", lambda e: "summer" if e.summer else "winter", True),
)
"""(title, the group of an event, the control split the same way)."""


def exchange_section(ex: Exchange, evs: Sequence[Event], side: dict[str, Any]) -> list[str]:
    opens, closed, rand = (_of(evs, ex.key, k) for k in KINDS)
    holidays = sum(e.holiday for e in closed)
    a, b = CORE
    local = brt(opens[-1].at if opens else ex.clock(date(2026, 12, 18)))
    lines = [
        f"#### {ex.name}",
        "",
        f"Events: **{len(opens)}** open days, **{len(closed)}** closed days ({holidays} of them "
        f"weekday holidays), **{len(rand)}** random minutes. The open at {local} on the last "
        "day read.",
        "",
        f"Window [{a:+d}, {b:+d}) min, the mean a minute of each event, then across events "
        "(95 % bootstrap intervals):",
        "",
        "| measure | open days | closed days | random minutes | open - closed | open - random |",
        "|---|---|---|---|---|---|",
    ]
    rec: dict[str, Any] = {
        "open": len(opens),
        "closed": len(closed),
        "holidays": holidays,
        "random": len(rand),
        "core": {},
        "windows": {},
        "minutes": {},
        "splits": {},
    }
    for k in MEASURES:
        xo, xc, xr = (windowed(g, k, a, b) for g in (opens, closed, rand))
        mo, mc, mr = boot_mean(xo), boot_mean(xc), boot_mean(xr)
        dc, dr = boot_diff(xo, xc), boot_diff(xo, xr)
        lines.append(
            f"| {LABELS[k]} | {_mean(k, mo)} | {_mean(k, mc)} | {_mean(k, mr)} | "
            f"{_diff(k, dc)} | {_diff(k, dr)} |"
        )
        rec["core"][k] = {
            "open": asdict(mo),
            "closed": asdict(mc),
            "random": asdict(mr),
            "open_minus_closed": asdict(dc),
            "open_minus_random": asdict(dr),
        }
    days_off = [e for e in closed if e.holiday]
    cells = []
    for k in ("range_atr", "sr_any"):
        d = boot_diff(windowed(opens, k, a, b), windowed(days_off, k, a, b))
        cells.append(f"{LABELS[k]} {_diff(k, d)}")
        rec["core"][k]["open_minus_holidays"] = asdict(d)
    lines += [
        "",
        f"Against the weekday holidays alone (n={len(days_off)}; a crypto weekday with the "
        f"exchange shut, so no weekend effect): {'; '.join(cells)}.",
    ]
    lines += [
        "",
        "Open - closed days, by window:",
        "",
        "| window (min) | " + " | ".join(LABELS[k] for k in MEASURES) + " |",
        "|---|" + "---|" * len(MEASURES),
    ]
    for name, wa, wb in WINDOWS:
        cells = []
        for k in MEASURES:
            d = boot_diff(windowed(opens, k, wa, wb), windowed(closed, k, wa, wb))
            cells.append(_diff(k, d))
            rec["windows"].setdefault(name, {})[k] = asdict(d)
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += [""]
    for k in ("range_atr", "sr_any"):
        rows = excess_minutes(opens, closed, k)
        mins = above(rows)
        lines.append(
            f"Minutes whose {LABELS[k]} is above the closed days (interval > 0): **{_runs(mins)}**."
        )
        rec["minutes"][k] = {
            "above": mins,
            "profile": [
                {"minute": m, **asdict(d), "open": _at(opens, k, i), "closed": _at(closed, k, i)}
                for i, (m, d) in enumerate(rows)
            ],
        }
    for title, key, both in SPLITS:
        lines += [
            "",
            f"**{title}**, window [{a:+d}, {b:+d}):",
            "",
            "| group | open n | range open | range closed (n) | range open - closed | "
            "stop-and-return open | stop-and-return closed | open - closed |",
            "|---|---:|---|---|---|---|---|---|",
        ]
        groups = sorted({key(e) for e in opens})
        for g in groups:
            og = [e for e in opens if key(e) == g]
            cg = [e for e in closed if key(e) == g] if both else list(closed)
            r_o, r_c = windowed(og, "range_atr", a, b), windowed(cg, "range_atr", a, b)
            s_o, s_c = windowed(og, "sr_any", a, b), windowed(cg, "sr_any", a, b)
            rd, sd = boot_diff(r_o, r_c), boot_diff(s_o, s_c)
            mo_, mc_ = boot_mean(r_o), boot_mean(r_c)
            so_, sc_ = boot_mean(s_o), boot_mean(s_c)
            lines.append(
                f"| {g} | {len(og)} | {_num(mo_.mean)} | {_num(mc_.mean)} ({len(cg)}) | "
                f"{_diff('range_atr', rd)} | {_val('sr_any', so_.mean)} | "
                f"{_val('sr_any', sc_.mean)} | {_diff('sr_any', sd)} |"
            )
            rec["splits"].setdefault(title, {})[g] = {
                "open": len(og),
                "closed": len(cg),
                "range": asdict(rd),
                "sr_any": asdict(sd),
            }
    reading = shown(opens, closed)
    lines += ["", f"Reading: **{reading}**"]
    rec["reading"] = reading
    side[ex.key] = _jsonable(rec)
    return lines


def _at(evs: Sequence[Event], measure: str, i: int) -> float | None:
    """The events' mean of `measure` at minute index i (None: none known)."""
    x = _finite([e.values[measure][i] for e in evs])
    return float(x.mean()) if len(x) else None


def _jsonable(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_jsonable(v) for v in x]
    return x


def source_section(
    name: str,
    g: Grid,
    evs: Sequence[Event],
    dropped: dict[str, int],
    first: date,
    last: date,
    stop_bp: float,
    side: dict[str, Any],
) -> list[str]:
    flow = any(np.isfinite(g.mnet))
    lines = [
        f"### Event study, {SOURCES[name]} 30 s bars, {first} → {last} (UTC dates)",
        "",
        f"Bars read: {g.bars:,}; dropped as flat fillers (no volume, #294): **{g.fillers:,}**. "
        f"Stop distance: **{stop_bp:.1f} bp**. Flow: "
        f"{'the aggressor side, so the flow reversal is measured' if flow else 'none on these bars (n/a)'}. "  # noqa: E501
        f"Events dropped: {', '.join(f'{k} {v}' for k, v in sorted(dropped.items())) or 'none'}.",
        "",
    ]
    rec: dict[str, Any] = {
        "first": str(first),
        "last": str(last),
        "bars": g.bars,
        "fillers": g.fillers,
        "stop_bp": stop_bp,
        "dropped": dropped,
        "exchanges": {},
    }
    for ex in EXCHANGES:
        lines += [*exchange_section(ex, evs, rec["exchanges"]), ""]
    side[name] = rec
    return lines


# --------------------------------------------------------------------------- the replay


def replay_config(vid: str, blackout: int = BLACKOUT) -> ReplayConfig:
    """BASE: the live rules; BLACKOUT: the same, no new trade within `blackout` minutes of an
    open."""
    if vid == "BASE":
        cfg = fe.LIVE
    elif vid == f"BLACKOUT-{blackout}":
        cfg = replace(fe.LIVE, open_blackout_minutes=blackout)
    else:
        raise ValueError(f"unknown run {vid!r}: BASE or BLACKOUT-{blackout}")
    return replace(cfg, name=f"{vid}: {ps.config_name(cfg)}")


def cache_path(cache: Path, vid: str, first: date, last: date) -> Path:
    return cache / f"{vid}-{first}-{last}.json"


def save_run(run: ReplayRun, vid: str, path: Path, seconds: float, fillers: int) -> None:
    body = {
        "run": vid,
        "seconds": seconds,
        "fillers": fillers,
        "trades": [trade_json(t) for t in run.trades],
        "days": [[d.day, d.b_usd, d.b_btc, d.dvol, d.start_equity] for d in run.days],
        "counts": run.counts,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(body))


def load_run(path: Path, blackout: int) -> tuple[ReplayRun, float, int]:
    body = json.loads(path.read_text())
    days = [DayBook(int(d[0]), d[1], d[2], d[3], d[4]) for d in body["days"]]
    trades = [trade_of(t) for t in body["trades"]]
    run = ReplayRun(replay_config(body["run"], blackout), trades, days, [], dict(body["counts"]))
    return run, float(body.get("seconds", math.nan)), int(body.get("fillers", 0))


def stop_bp_of(trades: Sequence[ReplayTrade]) -> float | None:
    """The median entry stop distance: the first entry's price to the trade's stop, in bp."""
    xs = [
        abs(t.entries[0].price - t.stop) / t.entries[0].price * 1e4
        for t in trades
        if t.entries and t.entries[0].price > 0
    ]
    return statistics.median(xs) if xs else None


def near(t: ReplayTrade, blackout: int) -> bool:
    return near_an_open(t.decided_at, blackout, blackout)


def replay_section(
    base: ReplayRun,
    alt: ReplayRun,
    vid: str,
    first: date,
    last: date,
    blackout: int,
    fillers: int,
    side: dict[str, Any],
) -> tuple[list[str], str]:
    fb, fa = fe.figures(base), fe.figures(alt)
    p = fe.paired(alt, base)
    v = fe.verdict(fa, p, fb)
    inside = [t for t in base.filled if near(t, blackout)]
    bps = [t.bp for t in inside]
    skipped = sum(n for k, n in alt.counts.items() if "of an open (#374)" in k)
    lines = [
        f"### Replay, {first} → {last} (backtest, rebuilt walls, C3-C5 out of the way, net of fees)",  # noqa: E501
        "",
        f"{base.config.name}. {vid}: no new trade decided within {blackout} min either "
        f"side of the three opens ({skipped} decisions skipped). The perpetual's flat filler "
        f"bars in the replayed span: {fillers:,} (the same bars in both runs).",
        "",
        *fe.MAIN_HEAD,
        fe.main_row("BASE", fb),
        fe.main_row(vid, fa),
        "",
        "| run | days | mean daily Δ B (95 % CI) | weekly Δ B | verdict |",
        "|---|---:|---|---:|---|",
        f"| {vid} | {p.days} | {p.mean_b:+.4f} ({p.ci[0]:+.4f}, {p.ci[1]:+.4f}) | "
        f"{p.week_b:+.3f} | {v} |",
        "",
        f"BASE's trades decided inside the window: **{len(inside)}**, "
        f"{_num(statistics.fmean(bps), 1) if bps else 'n/a'} bp a trade net "
        f"(95 % CI {_num(ci95(bps)[0], 1)}, {_num(ci95(bps)[1], 1)}), "
        f"{_val('sr_any', sum(b > 0 for b in bps) / len(bps)) if bps else 'n/a'} won.",
    ]
    side["replay"] = _jsonable(
        {
            "first": str(first),
            "last": str(last),
            "blackout": blackout,
            "fillers": fillers,
            "skipped": skipped,
            "base": None if fb is None else asdict(fb),
            "variant": None if fa is None else asdict(fa),
            "paired": asdict(p),
            "verdict": v,
            "inside": {
                "n": len(inside),
                "bp": statistics.fmean(bps) if bps else None,
                "ci": list(ci95(bps)),
            },
        }
    )
    return lines, v


def overall(readings: Sequence[str], replay_verdict: str | None) -> str:
    """REJECT / ITERATE / PROPOSE TO THE OWNER, conservatively."""
    if not readings:
        return "ITERATE: no event study was read (no bars for that span)"
    if all(r.startswith("TOO FEW") for r in readings):
        return "ITERATE: too few open and closed days for a reading (a longer span)"
    any_shown = any(r.startswith("SHOWN") for r in readings)
    partial = any(r.startswith(("RANGE ONLY", "STOPS ONLY")) for r in readings)
    pays = replay_verdict is not None and replay_verdict.startswith("PROPOSE")
    if any_shown and pays:
        return "PROPOSE TO THE OWNER: a shake-out above the closed days, and the blackout pays"
    if any_shown or partial:
        return (
            "ITERATE: a shake-out is measured, but the blackout does not pay in the replay "
            "(next: a wider stop or a smaller size near the open)"
            if replay_verdict
            else "ITERATE: a shake-out is measured; the replay was not run"
        )
    if replay_verdict is not None and not replay_verdict.startswith("REJECT"):
        return "ITERATE: no shake-out above the closed days, but the replay is not a clear no"
    return "REJECT: no shake-out above the closed-day control"


# --------------------------------------------------------------------------- the study


def estimate_s(runs: int, days: int, sources: int) -> float:
    return (LOAD_SECONDS if runs else 0.0) + runs * days * SECONDS_PER_DAY + sources * EVENT_SECONDS


def load_grid(store: ResearchStore, name: str, first: date, last: date) -> Grid | None:
    a = ps._midnight(first) - timedelta(days=1)
    b = ps._midnight(last) + timedelta(days=2)
    bars = store.load(SOURCES[name], THIRTY, a, b)
    return Grid.of(bars) if len(bars) else None


def context(store: ResearchStore) -> Context:
    dvol_t, dvol = store.load_dvol()
    rows = walls_history.load(store.root)
    return Context(dvol_t, dvol, walls_history.WallsAt(rows) if rows else None)


def span(
    store: ResearchStore, name: str, first: date | None, last: date | None
) -> tuple[date, date] | None:
    days = store.days(SOURCES[name], THIRTY)
    if not days:
        return None
    a = max(first, days[0]) if first else days[0]
    b = min(last, days[-1]) if last else days[-1]
    return (a, b) if a <= b else None


def study(
    store: ResearchStore,
    report: Path | None,
    cache: Path,
    first: date | None = None,
    last: date | None = None,
    replay_first: date = ps.FIRST,
    replay_last: date = ps.LAST,
    sources: Sequence[str] = ("perp", "spot"),
    stop_bp: float | None = None,
    blackout: int = BLACKOUT,
    replay: bool = True,
    report_only: bool = False,
    say: Callable[[str], None] = print,
) -> int:
    """The replay's two runs (cached), the stop distance from BASE, then the event study of each
    source, then the report and its JSON."""
    vid = f"BLACKOUT-{blackout}"
    vids = ("BASE", vid) if replay else ()
    todo = [
        v
        for v in vids
        if not report_only and not cache_path(cache, v, replay_first, replay_last).exists()
    ]
    days = (replay_last - replay_first).days + 1
    say(
        f"{len(todo)} of {len(vids)} replays to run over {days} days and {len(sources)} event "
        f"studies: about {estimate_s(len(todo), days, len(sources)) / 60:.1f} min; cache {cache}"
    )
    if todo:
        check_load(LOAD)
        t0 = time.monotonic()
        inputs = ps.load(store, replay_first, replay_last)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        fillers = int(np.sum(~(inputs.perp.v > 0)))
        say(f"loaded in {time.monotonic() - t0:.0f} s")
        for v in todo:
            check_load(LOAD)
            t1 = time.monotonic()
            run, _ = ps.replay(
                inputs,
                replay_config(v, blackout),
                limits=False,
                first=replay_first,
                last=replay_last,
            )
            took = time.monotonic() - t1
            save_run(run, v, cache_path(cache, v, replay_first, replay_last), took, fillers)
            say(f"{v}: {len(run.filled)} trades in {took:.0f} s")
        del inputs
    runs: dict[str, tuple[ReplayRun, int]] = {}
    for v in vids:
        path = cache_path(cache, v, replay_first, replay_last)
        if not path.exists():
            say(f"{v} is not cached for {replay_first} → {replay_last}: run without --report-only")
            return 1
        run, _, fillers = load_run(path, blackout)
        runs[v] = (run, fillers)
    if stop_bp is None:
        stop_bp = stop_bp_of(runs["BASE"][0].filled) if "BASE" in runs else None
        if stop_bp is None:
            say("no stop distance: give --stop-bp or run the replay")
            return 2
        say(f"the median entry stop distance of BASE's trades: {stop_bp:.1f} bp")
    side: dict[str, Any] = {"stop_bp": stop_bp, "sources": {}}
    lines: list[str] = []
    readings: list[str] = []
    ctx = context(store)
    for name in sources:
        got = span(store, name, first, last)
        if got is None:
            say(f"{name}: no bars in the store for that span")
            continue
        a, b = got
        check_load(LOAD)
        g = load_grid(store, name, a, b)
        if g is None:
            continue
        evs, dropped = events(g, a, b, ctx, stop_bp)
        lines += source_section(name, g, evs, dropped, a, b, stop_bp, side["sources"])
        if name == sources[0]:
            readings = [side["sources"][name]["exchanges"][ex.key]["reading"] for ex in EXCHANGES]
    replay_verdict = None
    if replay:
        (base, fillers), (alt, _) = runs["BASE"], runs[vid]
        more, replay_verdict = replay_section(
            base, alt, vid, replay_first, replay_last, blackout, fillers, side
        )
        lines += more
    verdict = overall(readings, replay_verdict)
    side["verdict"] = verdict
    lines += [
        "",
        f"**Verdict: {verdict}** (the readings of the first source, {sources[0]}, and the replay).",
    ]
    text = "\n".join(lines)
    say(text)
    if report is not None:
        ps.write_single(report, text, KEY)
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        write_text(
            report.with_suffix(".json"),
            json.dumps(_jsonable(body), indent=2, ensure_ascii=False) + "\n",
        )
    return 0
