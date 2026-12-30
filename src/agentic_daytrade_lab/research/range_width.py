"""The wall ranges' width, replayed (E5 M2; the owner, 2026-12-30). Research only, no rule change
(tier: none); the widths are tier 3 parameters, and the owner decides.

The owner: "Another simulation we haven't done is the size of the call/put wall ranges. What
happens if we widen or narrow the ranges? By how much? Steps of 0.05 %?" Today (PRD E4 §1) each
range is the wall ± a share of its price by the UTC day's type: 0.10 % on weekends and holidays
(`quiet`), 0.20 % on normal days, 0.30 % on high-volatility days (Friday, the month's last
business day, the monthly expiry: `high`). They are starting values, never measured. E5 M2 asks
"Which width around each wall catches the reversals and still stops out the breaks? A grid of
widths in sigma of M1, per session → choose by expectancy".

Pre-registered (written and committed before any replay was read)
---------------------------------------------------------------

**The variants (27, every one counted and reported).** Half-widths in % of the wall:
- `BASE`: today's 0.10 / 0.20 / 0.30 %;
- one day type at a time, in steps of 0.05 %, the other two at today's values: quiet 0.05 to
  0.25 % (`Q05`... `Q25`), normal 0.10 to 0.40 % (`N10`... `N40`), high 0.15 to 0.50 %
  (`H15`... `H50`); the grid point equal to today's is `BASE` (run once);
- a global scale of all three: x 0.5, 0.75, 1.25, 1.5 (`S050`... `S150`);
- a sigma width: ± k x the day's 0DTE sigma (in % of the 00:00 open: the 0DTE at-the-money IV
  / √365, rebuilt from the copied chains as `direction_filters.sigma_backtest`, PRD v3.48's
  sigma), k in {0.10, 0.15, 0.20, 0.25, 0.30} (`K10`... `K30`), the same for every day type. A
  day without a
  sigma (no chain snapshot within 5 minutes of 00:00, or no open bar) keeps today's width; those
  days are counted in the report.

**Each variant is the full replay** (`playbook_replay`, the live rules `first_exit_target.LIVE`:
the pullback slices live, DCA both ways, the wall ladder, the first exit at the averages; C3-C5
out of the way, as every variant study), 2026-10-07 → 2026-12-19, the walls repriced at each
5-minute close from the copied chains (`RepricedWalls` with the variant's rule per day). The
width moves everything downstream (the decisions, the entries' zone and edge, the stops capped
at the edge, the exits at the next ranges' edges): nothing is relabelled.

**Per variant**, in sample (before `playbook_study.OOS_FROM`, 2026-11-26) and out of sample:
- trades (a trade belongs to the day its first slice filled) and decisions (the 5-minute
  look-to decisions the replay recorded, every rule);
- the direction hit rate with study 1's barrier (`direction.barrier`: one range width, high -
  low, in the decided direction before one against, 30 s bars, 60 minutes) at a **fixed
  reference width**: today's range width for the decision's day type (2 x 0.10 / 0.20 / 0.30 %
  of the wall), so the rates compare across widths; and with the variant's own range width, a
  second column. right / (right + wrong), a day-clustered bootstrap interval;
- reversal against break: of the decisions, the first 30 s close within 60 minutes beyond the
  decision range's edge on the decided side (a reversal: above the top for a buy) or beyond the
  other edge (a break); else neither. A rejection's close is already beyond its decided edge,
  so its reversal is nearly automatic and its break is the informative share;
- the first exit filled; stopped at break-even (a stop after the first exit); stopped at full
  risk (a stop, no exit taken) (`first_exit_target`'s definitions);
- bp per trade net of fees, with a 95 % by-day bootstrap interval (days resampled, 2,000
  draws); the same before fees (the same trades' gross, "no fees");
- weekly B: 7 x the mean daily P&L in B (every replayed day, 0 with no trade), its by-day
  bootstrap interval; the max drawdown in B (trades in close order); fees per trade in bp.

**Against BASE**, paired by day: Δ bp per trade (the days resampled together, each run's mean
over its trades on those days) and Δ weekly B (the daily differences resampled), 95 % by-day
bootstrap. A per-type family (Q, N, H) is judged on the trades and days of **its day type**
(the other days run today's widths, so their difference is noise); S and K on all days.

**Splits:** by session (`harness.session`) and gamma regime, for BASE and each family's leading
variant (the in-sample pick below); a cell with n < 30 is flagged thin.

**The pick.** Per family, the variant with the best in-sample bp per trade on the family's scope,
with at least 30 in-sample trades, is the leading variant; the held-out days then judge it. The
held-out results of every variant are reported too, never used to choose.

**Decision rule** (per variant, out of sample, on the family's scope):
- **CHALLENGER IN PAPER** when all hold: it beats BASE out of sample, and the by-day interval of
  the difference in bp per trade or in weekly B excludes 0 (above it); n >= 30 trades out of
  sample; and its grid neighbours (the adjacent grid points other than BASE) point the same way
  (their out-of-sample difference, on the metric that cleared, above 0). A variant whose only
  neighbour is BASE (Q05) cannot show a smooth optimum: at most ITERATE;
- **ITERATE** when the point estimate (bp per trade or weekly B) is better but the interval
  includes 0, or n < 30, or the neighbours disagree;
- **REJECT** otherwise.

**Live testnet** (2026-12-19 →), relabelled only, labelled live and thin, never mixed with the
backtest: for each live close-inside or rejection decision (study 3's cached live rows, the 5-minute
candle's high and low, its sigma), would it still be a decision at each variant's width around the
same wall? (Close inside the new range, or the candle reached it and closed beyond it on the
decided side.) A wider range would also add decisions the live rows cannot show. The continuation
rules do not depend on the width and are left out.

**Running.** One replay a call (`--variant`), each cached under `<cache>/<vid>-<first>-<last>.json`
(git-ignored): an interrupted grid goes on, and `--report-only` writes the report from the cache.
A replay stops (`TooBusy`) when the 5-minute load is 9 or more: the live bot runs here.
Backtest figures are a replay on rebuilt walls, net of fees (taker entries, maker exits, the
entries' 20-tick slip).
"""

import json
import math
import os
import statistics
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np

from agentic_daytrade_lab.config import (
    DEFAULT_WALL_HALF_WIDTH_PCT_HIGH,
    DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL,
    DEFAULT_WALL_HALF_WIDTH_PCT_QUIET,
    NYSE_HOLIDAYS,
)
from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.wall_range import DayType, RangeRule, day_type
from agentic_daytrade_lab.research import first_exit_target as fe
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.direction import RIGHT, WRONG, Prices, barrier, hit_of
from agentic_daytrade_lab.research.fast_exit import trade_json, trade_of
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook_replay import (
    DAY,
    DayBook,
    Replay,
    ReplayConfig,
    ReplayTrade,
    RepricedWalls,
    first_bar_at,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.stable_walls_study import TooBusy
from agentic_daytrade_lab.research.store import BINANCE_SPOT, Bars, ResearchStore
from agentic_daytrade_lab.trading.playbook import Action, Decision

KEY = "range-width"
TODAY: dict[DayType, float] = {
    "quiet": DEFAULT_WALL_HALF_WIDTH_PCT_QUIET,
    "normal": DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL,
    "high": DEFAULT_WALL_HALF_WIDTH_PCT_HIGH,
}
TYPES: tuple[DayType, ...] = ("quiet", "normal", "high")
STEP = 0.05
GRID: dict[DayType, tuple[float, ...]] = {
    "quiet": (0.05, 0.10, 0.15, 0.20, 0.25),
    "normal": (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40),
    "high": (0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50),
}
SCALES = (0.5, 0.75, 1.25, 1.5)
SIGMA_K = (0.10, 0.15, 0.20, 0.25, 0.30)
HORIZON = 60  # minutes: study 1's primary
MIN_N = 30
BOOT = 2000
SEED = 2026_12_30
MAX_LOAD_5M = 9.0
"""A replay starts only while the 5-minute load average is under this (the live bot runs here)."""
LIVE_RULES = ("close inside", "rejection")

Family = Literal["base", "quiet", "normal", "high", "scale", "sigma"]
FAMILIES: tuple[Family, ...] = ("quiet", "normal", "high", "scale", "sigma")
ALL_FAMILIES: tuple[Family, ...] = ("base", *FAMILIES)
Sample = Literal["in", "out", "all"]
HALVES: tuple[Sample, ...] = ("in", "out")


# --------------------------------------------------------------------------- the variants


@dataclass(frozen=True)
class Variant:
    vid: str
    family: Family
    value: float
    """The grid coordinate: the family's half-width (Q, N, H), the scale (S), k (K)."""
    widths: tuple[float, float, float]
    """Half-widths in % for quiet, normal, high (K: the fallback on a day without sigma)."""
    k: float | None = None

    @property
    def label(self) -> str:
        if self.family == "base":
            return "today (0.10 / 0.20 / 0.30 %)"
        if self.family == "scale":
            return f"all x {self.value:g}"
        if self.family == "sigma":
            return f"± {self.value:.2f} sigma"
        return f"{self.family} {self.value:.2f} %"


def _w(x: float) -> float:
    return round(x, 4)


def _variants() -> tuple[Variant, ...]:
    base = (TODAY["quiet"], TODAY["normal"], TODAY["high"])
    out = [Variant("BASE", "base", 1.0, base)]
    for i, t in enumerate(TYPES):
        for w in GRID[t]:
            if math.isclose(w, TODAY[t]):
                continue
            ws = [_w(w) if j == i else x for j, x in enumerate(base)]
            vid = f"{t[0].upper()}{round(w * 100):02d}"
            out.append(Variant(vid, t, _w(w), (ws[0], ws[1], ws[2])))
    for s in SCALES:
        q, n, h = (_w(x * s) for x in base)
        out.append(Variant(f"S{round(s * 100):03d}", "scale", s, (q, n, h)))
    for k in SIGMA_K:
        out.append(Variant(f"K{round(k * 100):02d}", "sigma", k, base, k))
    return tuple(out)


VARIANTS = _variants()
BY_ID = {v.vid: v for v in VARIANTS}


def _scope(family: Family) -> DayType | None:
    """The day type a family's verdict reads (None: every day)."""
    if family == "quiet" or family == "normal" or family == "high":
        return family
    return None


def base_coordinate(family: Family) -> float | None:
    """Where BASE sits on a family's grid (None: the sigma family has no BASE point)."""
    t = _scope(family)
    if t is not None:
        return TODAY[t]
    return 1.0 if family == "scale" else None


def family_grid(family: Family) -> list[Variant]:
    """The family's variants in grid order (BASE in place where it is a grid point)."""
    vs = [v for v in VARIANTS if v.family == family]
    at = base_coordinate(family)
    if at is not None:
        vs.append(replace(BY_ID["BASE"], value=at))
    return sorted(vs, key=lambda v: v.value)


def neighbours(vid: str) -> list[str]:
    """The adjacent grid points of a variant, BASE left out (its difference is 0 by definition)."""
    v = BY_ID[vid]
    if v.family == "base":
        return []
    grid = family_grid(v.family)
    i = next(j for j, g in enumerate(grid) if g.vid == vid)
    near = [grid[j].vid for j in (i - 1, i + 1) if 0 <= j < len(grid)]
    return [n for n in near if n != "BASE"]


def kind_of(d: date) -> DayType:
    """The day's range type (`data.wall_range.day_type`, the bot's holidays)."""
    return day_type(d, NYSE_HOLIDAYS)


def rules_of(v: Variant, sigma: Mapping[date, float]) -> Callable[[date], RangeRule]:
    """The range rule of each UTC day: the variant's widths, or k x that day's sigma (in % of the
    open) on every day type, today's widths on a day without sigma."""
    fixed = RangeRule(*v.widths)
    if v.k is None:
        return lambda _d: fixed
    k = v.k
    made: dict[date, RangeRule] = {}

    def rule(d: date) -> RangeRule:
        if d not in made:
            s = sigma.get(d)
            hw = k * s if s is not None and s > 0 else None
            made[d] = fixed if hw is None else RangeRule(hw, hw, hw)
        return made[d]

    return rule


def half_width(v: Variant, d: date, sigma_pct: float | None) -> float:
    """The variant's half-width (%) on day `d` (the live relabel's)."""
    if v.k is not None and sigma_pct is not None and sigma_pct > 0:
        return v.k * sigma_pct
    return v.widths[TYPES.index(kind_of(d))]


def config() -> ReplayConfig:
    """The live rules as the replay models them (`first_exit_target.LIVE`)."""
    return fe.LIVE


# --------------------------------------------------------------------------- the replay


@dataclass(frozen=True)
class Dec:
    """One look-to decision of a variant's replay, measured from its close."""

    time: datetime
    direction: str
    rule: str | None
    regime: str | None
    close: float
    low: float | None  # the decision's range (None: no range, a continuation without one)
    high: float | None
    opened: bool
    hit_ref: str | None  # study 1's outcome at today's width for the day type
    hit_own: str | None  # ... at the variant's own range width
    exit: str | None  # "reversal", "break", "neither"; None: the window lacks its bars

    @property
    def day(self) -> date:
        return self.time.date()


class CaptureReplay(Replay):
    """The replay, unchanged, keeping what each look-to decision saw."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.caught: list[tuple[Decision, bool]] = []

    def _record(self, d: Decision, opened: bool) -> None:
        super()._record(d, opened)
        self.caught.append((d, opened))


def leave(p: Prices, start: int, low: float, high: float, minutes: int = HORIZON) -> str | None:
    """Which edge the 30 s closes from `start` cross first within `minutes`: "up" (a close above
    `high`), "down" (below `low`), "neither"; None when the window lacks its bars."""
    i0, i1, enough = p.window(start, minutes)
    if not enough:
        return None
    ok = p.ok[i0:i1]
    c = p.c[i0:i1]
    up = (c > high) & ok
    dn = (c < low) & ok
    iu = int(np.argmax(up)) if up.any() else None
    idn = int(np.argmax(dn)) if dn.any() else None
    if iu is None and idn is None:
        return "neither"
    if idn is None or (iu is not None and iu < idn):
        return "up"
    return "down"


def measure(p: Prices, d: Decision, opened: bool) -> Dec:
    snap = d.snapshot
    direction = "buy" if d.action is Action.LOOK_TO_BUY else "sell"
    wall = snap.wall
    bounds = (
        wall.bounds
        if wall is not None
        else (snap.put_range if direction == "buy" else snap.call_range)
    )
    start = int(d.time.timestamp())
    mid = (bounds[0] + bounds[1]) / 2 if bounds is not None else snap.close
    ref = 2 * TODAY[kind_of(d.time.date())] / 100 * mid
    hit_ref = hit_of(barrier(p, start, snap.close, ref, HORIZON), direction)
    hit_own = exit_ = None
    if bounds is not None:
        hit_own = hit_of(barrier(p, start, snap.close, bounds[1] - bounds[0], HORIZON), direction)
        side = leave(p, start, bounds[0], bounds[1])
        if side is not None:
            exit_ = (
                "neither"
                if side == "neither"
                else ("reversal" if (side == "up") == (direction == "buy") else "break")
            )
    return Dec(
        d.time,
        direction,
        d.rule.value if d.rule else None,
        snap.regime,
        snap.close,
        bounds[0] if bounds else None,
        bounds[1] if bounds else None,
        opened,
        hit_ref,
        hit_own,
        exit_,
    )


def day_sigma(store: ResearchStore, bars: Bars, first: date, last: date) -> dict[date, float]:
    """The day's 0DTE sigma in % of the 00:00 open (`direction_filters.sigma_backtest`)."""
    from agentic_daytrade_lab.research import direction_filters as dfl

    return {d: s.sd / s.open * 100 for d, s in dfl.sigma_backtest(store, bars, first, last).items()}


def check_load(limit: float = MAX_LOAD_5M) -> None:
    load = os.getloadavg()[1]
    if load >= limit:
        raise TooBusy(f"5-minute load {load:.1f} >= {limit:.0f}: stopped (the live bot runs here)")


@dataclass
class Result:
    """A variant's run: its trades and days (the replay's), its decisions, sigma days missed."""

    vid: str
    run: ReplayRun
    decisions: list[Dec]
    seconds: float
    sigma_missing: list[str]


def replay_variant(
    inputs: ps.Inputs,
    v: Variant,
    sigma: Mapping[date, float],
    first: date,
    last: date,
) -> Result:
    t0 = time.monotonic()
    series, used = inputs.series(True)
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    walls = RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE, rules=rules_of(v, sigma))
    rep = CaptureReplay(series, walls, inputs.dvol_t, inputs.dvol, config(), ps.NO_LIMITS)
    start = first_bar_at(series, ps._midnight(first))
    end = first_bar_at(series, ps._midnight(last) + timedelta(days=1))
    run = rep.run(start, end)
    p = Prices.of(series.bars)
    decs = [measure(p, d, o) for d, o in rep.caught]
    missing = []
    if v.k is not None:
        missing = [str(d) for d in _days(first, last) if d not in sigma]
    return Result(v.vid, run, decs, time.monotonic() - t0, missing)


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


# --------------------------------------------------------------------------- the cache


def cache_path(cache: Path, vid: str, first: date, last: date) -> Path:
    return cache / f"{vid}-{first}-{last}.json"


def _dec_json(d: Dec) -> dict[str, Any]:
    out = asdict(d)
    out["time"] = d.time.isoformat()
    return out


def _dec_of(raw: Mapping[str, Any]) -> Dec:
    return Dec(**{**raw, "time": datetime.fromisoformat(raw["time"])})


def save(res: Result, path: Path) -> None:
    body = {
        "variant": res.vid,
        "seconds": res.seconds,
        "sigma_missing": res.sigma_missing,
        "trades": [trade_json(t) for t in res.run.trades],
        "days": [[d.day, d.b_usd, d.b_btc, d.dvol, d.start_equity] for d in res.run.days],
        "counts": res.run.counts,
        "decisions": [_dec_json(d) for d in res.decisions],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(body))


def load(path: Path) -> Result:
    body = json.loads(path.read_text())
    days = [DayBook(int(d[0]), d[1], d[2], d[3], d[4]) for d in body["days"]]
    trades = [trade_of(t) for t in body["trades"]]
    run = ReplayRun(config(), trades, days, [], dict(body["counts"]))
    decs = [_dec_of(d) for d in body["decisions"]]
    return Result(body["variant"], run, decs, float(body["seconds"]), list(body["sigma_missing"]))


# --------------------------------------------------------------------------- the figures


def _in(d: date, sample: Sample) -> bool:
    return sample == "all" or (d >= ps.OOS_FROM) == (sample == "out")


def _keep(d: date, sample: Sample, scope: DayType | None) -> bool:
    return _in(d, sample) and (scope is None or kind_of(d) == scope)


def trades_of(res: Result, sample: Sample, scope: DayType | None = None) -> list[ReplayTrade]:
    return [t for t in res.run.filled if _keep(t.entry_time.date(), sample, scope)]


def decisions_of(res: Result, sample: Sample, scope: DayType | None = None) -> list[Dec]:
    return [d for d in res.decisions if _keep(d.day, sample, scope)]


def _gross_bp(t: ReplayTrade) -> float:
    notional = sum(f.usd / f.price for f in t.entries)
    return t.gross_btc / notional * 1e4 if notional > 0 else math.nan


def _fee_bp(t: ReplayTrade) -> float:
    notional = sum(f.usd / f.price for f in t.entries)
    return t.fees_btc / notional * 1e4 if notional > 0 else math.nan


def _day_arrays(
    groups: Mapping[date, Sequence[float]], days: Sequence[date]
) -> tuple[np.ndarray, np.ndarray]:
    s = np.array([sum(groups.get(d, ())) for d in days], dtype=np.float64)
    c = np.array([len(groups.get(d, ())) for d in days], dtype=np.float64)
    return s, c


def _by_day(values: Iterable[tuple[date, float]]) -> dict[date, list[float]]:
    out: dict[date, list[float]] = {}
    for d, x in values:
        if math.isfinite(x):
            out.setdefault(d, []).append(x)
    return out


def _draws(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, n, size=(BOOT, n))


def boot_mean(
    groups: Mapping[date, Sequence[float]], seed: int = SEED
) -> tuple[float, float] | None:
    """The 95 % interval of the mean per item, resampling whole days."""
    days = sorted(d for d, xs in groups.items() if xs)
    if len(days) < 2:
        return None
    s, c = _day_arrays(groups, days)
    idx = _draws(len(days), seed)
    tot = c[idx].sum(axis=1)
    means = s[idx].sum(axis=1)[tot > 0] / tot[tot > 0]
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def boot_diff(
    a: Mapping[date, Sequence[float]], b: Mapping[date, Sequence[float]], seed: int = SEED
) -> tuple[float, float] | None:
    """The 95 % interval of mean(a) - mean(b) per item, the same days resampled for both."""
    days = sorted({d for d, xs in a.items() if xs} | {d for d, xs in b.items() if xs})
    if len(days) < 2:
        return None
    sa, ca = _day_arrays(a, days)
    sb, cb = _day_arrays(b, days)
    idx = _draws(len(days), seed)
    na, nb = ca[idx].sum(axis=1), cb[idx].sum(axis=1)
    ok = (na > 0) & (nb > 0)
    if not ok.any():
        return None
    diff = sa[idx].sum(axis=1)[ok] / na[ok] - sb[idx].sum(axis=1)[ok] / nb[ok]
    return float(np.percentile(diff, 2.5)), float(np.percentile(diff, 97.5))


def boot_week(daily: Sequence[float], seed: int = SEED) -> tuple[float, float] | None:
    """7 x the mean daily value's 95 % interval, the days resampled."""
    if len(daily) < 2:
        return None
    x = np.asarray(daily, dtype=np.float64)
    m = x[_draws(len(x), seed)].mean(axis=1) * 7
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def daily_b(res: Result, sample: Sample, scope: DayType | None = None) -> dict[date, float]:
    """Each replayed day's P&L in B (0 with no trade), the sample's and scope's days only."""
    raw = fe.daily_b(res.run)
    out = {}
    for day, pnl in raw.items():
        d = date(1970, 1, 1) + timedelta(days=day)
        if _keep(d, sample, scope):
            out[d] = pnl
    return out


def hit_boot(decs: Sequence[Dec], attr: str, seed: int = SEED) -> tuple[float, float] | None:
    groups: dict[date, list[float]] = {}
    for d in decs:
        h = getattr(d, attr)
        if h in (RIGHT, WRONG):
            groups.setdefault(d.day, []).append(1.0 if h == RIGHT else 0.0)
    return boot_mean(groups, seed)


def _rate(decs: Sequence[Dec], attr: str) -> tuple[float | None, int]:
    hs = [getattr(d, attr) for d in decs]
    right, wrong = hs.count(RIGHT), hs.count(WRONG)
    return (right / (right + wrong) if right + wrong else None), right + wrong


def drawdown_b(res: Result, trades: Sequence[ReplayTrade]) -> float:
    books = {d.day: d.b_btc for d in res.run.days}
    ordered = sorted(trades, key=lambda t: t.closed_at or t.entry_time)
    pnl = [
        t.pnl_btc / books[int(t.entry_time.timestamp()) // DAY]
        for t in ordered
        if books.get(int(t.entry_time.timestamp()) // DAY, 0) > 0
    ]
    peak = total = worst = 0.0
    for x in pnl:
        total += x
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


@dataclass(frozen=True)
class Figures:
    trades: int
    decisions: int
    hit_ref: float | None
    hit_ref_n: int
    hit_ref_ci: tuple[float, float] | None
    hit_own: float | None
    hit_own_n: int
    hit_own_ci: tuple[float, float] | None
    reversal: float | None  # share of the decisions with a range, the window whole
    broke: float | None
    first_exit: float | None
    be_stopped: float | None
    full_risk: float | None
    bp: float | None
    bp_ci: tuple[float, float] | None
    gross_bp: float | None
    gross_ci: tuple[float, float] | None
    week_b: float | None
    week_ci: tuple[float, float] | None
    dd_b: float
    fee_bp: float | None


def _mean(xs: Sequence[float]) -> float | None:
    ys = [x for x in xs if math.isfinite(x)]
    return statistics.fmean(ys) if ys else None


def _share(xs: Sequence[bool]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def figures(res: Result, sample: Sample, scope: DayType | None = None) -> Figures:
    ts = trades_of(res, sample, scope)
    decs = decisions_of(res, sample, scope)
    exits_ = [d.exit for d in decs if d.exit is not None]
    hr, hrn = _rate(decs, "hit_ref")
    ho, hon = _rate(decs, "hit_own")
    net = _by_day((t.entry_time.date(), t.bp) for t in ts)
    gross = _by_day((t.entry_time.date(), _gross_bp(t)) for t in ts)
    daily = list(daily_b(res, sample, scope).values())
    return Figures(
        trades=len(ts),
        decisions=len(decs),
        hit_ref=hr,
        hit_ref_n=hrn,
        hit_ref_ci=hit_boot(decs, "hit_ref"),
        hit_own=ho,
        hit_own_n=hon,
        hit_own_ci=hit_boot(decs, "hit_own"),
        reversal=_share([e == "reversal" for e in exits_]),
        broke=_share([e == "break" for e in exits_]),
        first_exit=_share([fe.first_exit(t) is not None for t in ts]),
        be_stopped=_share([fe.stopped_at_break_even(t) for t in ts]),
        full_risk=_share([fe.stopped_at_full_risk(t) for t in ts]),
        bp=_mean([t.bp for t in ts]),
        bp_ci=boot_mean(net),
        gross_bp=_mean([_gross_bp(t) for t in ts]),
        gross_ci=boot_mean(gross),
        week_b=statistics.fmean(daily) * 7 if daily else None,
        week_ci=boot_week(daily),
        dd_b=drawdown_b(res, ts),
        fee_bp=_mean([_fee_bp(t) for t in ts]),
    )


@dataclass(frozen=True)
class Paired:
    bp: float | None  # Δ bp per trade, variant - BASE
    bp_ci: tuple[float, float] | None
    week: float | None  # Δ weekly B
    week_ci: tuple[float, float] | None
    n: int  # the variant's trades


def paired(res: Result, base: Result, sample: Sample, scope: DayType | None) -> Paired:
    ta, tb = trades_of(res, sample, scope), trades_of(base, sample, scope)
    a = _by_day((t.entry_time.date(), t.bp) for t in ta)
    b = _by_day((t.entry_time.date(), t.bp) for t in tb)
    ma, mb = _mean([t.bp for t in ta]), _mean([t.bp for t in tb])
    da, db = daily_b(res, sample, scope), daily_b(base, sample, scope)
    days = sorted(set(da) | set(db))
    diffs = [da.get(d, 0.0) - db.get(d, 0.0) for d in days]
    return Paired(
        bp=None if ma is None or mb is None else ma - mb,
        bp_ci=boot_diff(a, b),
        week=statistics.fmean(diffs) * 7 if diffs else None,
        week_ci=boot_week(diffs),
        n=len(ta),
    )


def verdict(p: Paired, near: Mapping[str, Paired]) -> str:
    """The pre-registered rule (module docstring), on the out-of-sample paired figures."""
    better = [m for m, x in (("bp", p.bp), ("week", p.week)) if x is not None and x > 0]
    if not better:
        return "REJECT"
    cleared = [
        m for m in better if (ci := (p.bp_ci if m == "bp" else p.week_ci)) is not None and ci[0] > 0
    ]
    if not cleared:
        return "ITERATE: better, but the interval includes 0"
    if p.n < MIN_N:
        return f"ITERATE: {p.n} trades out of sample (< {MIN_N})"
    if not near:
        return "ITERATE: no grid neighbour but BASE to show a smooth optimum"
    for m in cleared:
        vals = [x.bp if m == "bp" else x.week for x in near.values()]
        if all(v is not None and v > 0 for v in vals):
            return "CHALLENGER IN PAPER"
    return "ITERATE: its grid neighbours do not point the same way"


def leading(results: Mapping[str, Result], family: Family) -> str | None:
    """The family's in-sample pick: the best bp per trade on its scope, >= 30 trades."""
    scored = []
    for v in family_grid(family):
        res = results.get(v.vid)
        if res is None:
            continue
        ts = trades_of(res, "in", _scope(family))
        m = _mean([t.bp for t in ts])
        if m is not None and len(ts) >= MIN_N:
            scored.append((m, v.vid))
    return max(scored)[1] if scored else None


# --------------------------------------------------------------------------- the live relabel


@dataclass(frozen=True)
class LiveDec:
    time: datetime
    direction: str
    rule: str
    wall: float
    close: float
    high: float
    low: float
    sigma_pct: float | None
    hit: str | None  # study 1's hit at 60 minutes, at the live width
    live_hw: float | None = None  # the half-width (%) the bot's row used

    @property
    def day(self) -> date:
        return self.time.date()


def still_decided(d: LiveDec, hw_pct: float) -> bool:
    """Would the 5-minute candle still decide at this wall with a half-width of `hw_pct`?"""
    lo, hi = d.wall * (1 - hw_pct / 100), d.wall * (1 + hw_pct / 100)
    if lo <= d.close <= hi:
        return True
    if d.direction == "buy":
        return d.low <= hi and d.close > hi
    return d.high >= lo and d.close < lo


def live_decisions(path: Path) -> list[LiveDec]:
    """Study 3's cached live rows (`direction-filters/rows-live.parquet`): close-inside and
    rejection decisions with their wall range and their 5-minute candle."""
    import pyarrow.parquet as pq

    if not path.exists():
        return []
    cols = ["kind", "time", "direction", "rule", "close", "range_low", "range_high",
            "f_c5_high", "f_c5_low", "f_sigma_open", "f_sigma_sd", "hit_60"]  # fmt: skip
    out = []
    for r in pq.read_table(path, columns=cols).to_pylist():
        if r["kind"] != "decision" or r["rule"] not in LIVE_RULES:
            continue
        if None in (r["range_low"], r["range_high"], r["f_c5_high"], r["f_c5_low"]):
            continue
        so, sd = r["f_sigma_open"], r["f_sigma_sd"]
        out.append(
            LiveDec(
                datetime.fromisoformat(r["time"]),
                r["direction"],
                r["rule"],
                (r["range_low"] + r["range_high"]) / 2,
                r["close"],
                r["f_c5_high"],
                r["f_c5_low"],
                sd / so * 100 if so and sd else None,
                r["hit_60"],
                (r["range_high"] - r["range_low"]) / (r["range_low"] + r["range_high"]) * 100,
            )
        )
    return out


def live_widths(decs: Sequence[LiveDec]) -> dict[str, dict[str, int]]:
    """The half-widths the live rows used, by day type: {type: {"0.30 %": n decisions}}."""
    out: dict[str, dict[str, int]] = {}
    for d in decs:
        if d.live_hw is None:
            continue
        key = f"{d.live_hw:.2f} %"
        by = out.setdefault(kind_of(d.day), {})
        by[key] = by.get(key, 0) + 1
    return out


def live_table(decs: Sequence[LiveDec]) -> tuple[list[str], dict[str, Any]]:
    head = [
        "| variant | live decisions kept | of | kept: hit at 60 min (right / resolved) | thin |",
        "|---|---:|---:|---|---|",
    ]
    side: dict[str, Any] = {}
    for v in VARIANTS:
        kept = [d for d in decs if still_decided(d, half_width(v, d.day, d.sigma_pct))]
        right = sum(d.hit == RIGHT for d in kept)
        res = right + sum(d.hit == WRONG for d in kept)
        hit = f"{right / res:.0%} ({right} / {res})" if res else "n/a"
        thin = "thin" if res < MIN_N else ""
        head.append(f"| {v.vid} {v.label} | {len(kept)} | {len(decs)} | {hit} | {thin} |")
        side[v.vid] = {"kept": len(kept), "of": len(decs), "right": right, "resolved": res}
    return head, side


# --------------------------------------------------------------------------- the report


def _p(x: float | None) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.0%}"


def _pci(ci: tuple[float, float] | None) -> str:
    return "" if ci is None else f" ({ci[0]:.0%}-{ci[1]:.0%})"


def _f(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:+.{d}f}"


def _ci(ci: tuple[float, float] | None, d: int = 1) -> str:
    return "" if ci is None else f" ({_f(ci[0], d)}, {_f(ci[1], d)})"


MAIN_HEAD = [
    "| variant | trades | decisions | hit, today's width (by day) | hit, own width | "
    "reversal / break | first exit | stop at BE | stop at full risk | bp/trade net (by day) | "
    "bp before fees | weekly B (by day) | max DD B | fees bp |",
    "|---|---:|---:|---|---|---|---:|---:|---:|---|---|---|---:|---:|",
]


def main_row(name: str, f: Figures) -> str:
    thin = " (thin)" if f.trades < MIN_N else ""
    return (
        f"| {name} | {f.trades}{thin} | {f.decisions} | {_p(f.hit_ref)}{_pci(f.hit_ref_ci)} "
        f"n {f.hit_ref_n} | {_p(f.hit_own)}{_pci(f.hit_own_ci)} | "
        f"{_p(f.reversal)} / {_p(f.broke)} | {_p(f.first_exit)} | {_p(f.be_stopped)} | "
        f"{_p(f.full_risk)} | {_f(f.bp)}{_ci(f.bp_ci)} | {_f(f.gross_bp)} | "
        f"{_f(f.week_b, 3)}{_ci(f.week_ci, 3)} | {f.dd_b:.2f} | {_f(f.fee_bp)} |"
    )


SPLITS: tuple[tuple[str, Callable[[ReplayTrade], str], Callable[[Dec], str]], ...] = (
    ("Session (UTC)", lambda t: session(t.entry_time), lambda d: session(d.time)),
    ("Gamma regime", ps.regime, lambda d: _regime(d.regime)),
)


def _regime(r: str | None) -> str:
    return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
        r or "", (r or "unknown").lower()
    )


def split_lines(
    results: Mapping[str, Result], vids: Sequence[str], sample: Sample, scope: DayType | None
) -> list[str]:
    lines: list[str] = []
    for title, tkey, dkey in SPLITS:
        groups = sorted(
            {tkey(t) for v in vids if v in results for t in trades_of(results[v], sample, scope)}
        )
        lines += [
            "",
            f"*{title}*, n / bp per trade net / hit at today's width (thin: n < {MIN_N}):",
            "",
            "| group | " + " | ".join(vids) + " |",
            "|---|" + "---|" * len(vids),
        ]
        for g in groups:
            cells = []
            for v in vids:
                if v not in results:
                    cells.append("not run")
                    continue
                ts = [t for t in trades_of(results[v], sample, scope) if tkey(t) == g]
                ds = [d for d in decisions_of(results[v], sample, scope) if dkey(d) == g]
                hr, _ = _rate(ds, "hit_ref")
                thin = " thin" if len(ts) < MIN_N else ""
                cells.append(f"{len(ts)} / {_f(_mean([t.bp for t in ts]))} / {_p(hr)}{thin}")
            lines.append(f"| {g} | " + " | ".join(cells) + " |")
    return lines


def _finite(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_finite(v) for v in x]
    return x


def render(
    results: Mapping[str, Result], live: Sequence[LiveDec], first: date, last: date
) -> tuple[str, dict[str, Any]]:
    base = results.get("BASE")
    side: dict[str, Any] = {
        "first": str(first),
        "last": str(last),
        "oos_from": str(ps.OOS_FROM),
        "variants_tried": len(VARIANTS),
        "variants_run": len(results),
        "variants": {},
        "leading": {},
    }
    missing = [v.vid for v in VARIANTS if v.vid not in results]
    lines = [
        f"### Results, {first} → {last} (backtest: replay on rebuilt walls, C3-C5 out of the way)",
        "",
        f"Variants pre-registered: **{len(VARIANTS)}** (BASE included); run: {len(results)}"
        + (f"; not run yet: {', '.join(missing)}" if missing else "")
        + f". Out of sample from {ps.OOS_FROM}. Net of fees: taker entries, maker exits, the "
        "entries' 20-tick slip. Intervals: 95 %, the days resampled (2,000 draws).",
    ]
    if base is None:
        return "\n".join([*lines, "", "BASE is not run yet."]), side
    for fam in ALL_FAMILIES:
        vs = [BY_ID["BASE"]] if fam == "base" else family_grid(fam)
        scope = _scope(fam)
        title = {
            "base": "Today's widths, every day",
            "quiet": "Quiet days (weekends, holidays): their trades and days only",
            "normal": "Normal days: their trades and days only",
            "high": "High-volatility days (Friday, month-end, expiry): their trades and days only",
            "scale": "All three scaled, every day",
            "sigma": "± k x the day's 0DTE sigma, every day",
        }[fam]
        lead = leading(results, fam) if fam != "base" else None
        if fam != "base":
            side["leading"][fam] = lead
        for sample in HALVES:
            lines += [
                "",
                f"#### {title}, {'in sample' if sample == 'in' else 'out of sample'}",
                "",
                *MAIN_HEAD,
            ]
            for v in vs:
                res = results.get(v.vid)
                name = f"{v.vid} {BY_ID[v.vid].label if v.vid != 'BASE' else 'today'}"
                if v.vid == lead:
                    name += " **(in-sample pick)**"
                if res is None:
                    lines.append(f"| {name} | not run |" + " |" * 12)
                    continue
                f = figures(res, sample, scope)
                lines.append(main_row(name, f))
                side["variants"].setdefault(v.vid, {"label": BY_ID[v.vid].label})[sample] = _finite(
                    {**asdict(f), "scope": scope}
                )
        if fam == "base":
            continue
        lines += [
            "",
            "Against BASE, out of sample, paired by day (Δ = variant - BASE):",
            "",
            "| variant | trades | Δ bp/trade (by day) | Δ weekly B (by day) | in sample: Δ bp "
            "| verdict |",
            "|---|---:|---|---|---|---|",
        ]
        for v in vs:
            if v.vid == "BASE" or v.vid not in results:
                continue
            p = paired(results[v.vid], base, "out", scope)
            pin = paired(results[v.vid], base, "in", scope)
            near = {
                n: paired(results[n], base, "out", scope) for n in neighbours(v.vid) if n in results
            }
            if len(near) < len(neighbours(v.vid)):
                verdict_ = "pending: a neighbour is not run"
            else:
                verdict_ = verdict(p, near)
            lines.append(
                f"| {v.vid} {BY_ID[v.vid].label} | {p.n} | {_f(p.bp)}{_ci(p.bp_ci)} | "
                f"{_f(p.week, 3)}{_ci(p.week_ci, 3)} | {_f(pin.bp)}{_ci(pin.bp_ci)} | {verdict_} |"
            )
            side["variants"][v.vid]["paired_out"] = _finite(asdict(p))
            side["variants"][v.vid]["paired_in"] = _finite(asdict(pin))
            side["variants"][v.vid]["verdict"] = verdict_
    leads = [v for v in side["leading"].values() if v and v != "BASE"]
    better = [
        k
        for k, x in side["variants"].items()
        if str(x.get("verdict", "")).startswith(("ITER", "CHAL"))
    ]
    vids = ["BASE", *dict.fromkeys([*leads, *better])]
    for sample in HALVES:
        lines += [
            "",
            f"#### Splits, every day, {'in sample' if sample == 'in' else 'out of sample'}: "
            "BASE, the in-sample picks and the variants not rejected",
            *split_lines(results, vids, sample, None),
        ]
    sig = next((r.sigma_missing for k, r in results.items() if BY_ID[k].k is not None), None)
    if sig is not None:
        lines += [
            "",
            f"sigma variants: {len(sig)} replayed day(s) without a 0DTE sigma kept today's widths"
            + (f" ({', '.join(sig)})" if sig else "")
            + ".",
        ]
        side["sigma_missing"] = sig
    if live:
        tab, lside = live_table(live)
        widths = live_widths(live)
        lside["live_half_widths"] = widths
        used = "; ".join(
            f"{t}: " + ", ".join(f"{w} ({n})" for w, n in sorted(ws.items()))
            for t, ws in sorted(widths.items())
        )
        days = sorted({d.day for d in live})
        lines += [
            "",
            f"#### Live testnet, relabelled only ({days[0]} → {days[-1]}, live, thin; never "
            "mixed with the backtest)",
            "",
            f"{len(live)} close-inside and rejection decisions the bot journaled. Kept: the same "
            "5-minute candle still decides at the variant's width around the same wall. The hit "
            "is study 1's at the live width. A wider range would also add decisions these rows "
            "cannot show.",
            "",
            f"The half-widths the live rows used (decisions): {used}. The bot's runtime widths "
            "(`settings/wall_ranges.json`) were not the PRD's 0.10 / 0.20 / 0.30 % on these days. "
            "The K rows use study 3's live sigma, the DVOL proxy (wider than the backtest's 0DTE "
            "sigma; a day without it keeps today's widths): not comparable with the backtest's K.",
            "",
            *tab,
        ]
        side["live"] = lside
    total = sum(r.seconds for r in results.values())
    lines += ["", f"Replay time: {total / 60:.0f} min over {len(results)} runs."]
    return "\n".join(lines), side


# --------------------------------------------------------------------------- the study


def study(
    store: ResearchStore,
    first: date,
    last: date,
    report: Path | None,
    cache: Path,
    live_rows: Path | None,
    vids: Sequence[str] | None = None,
    report_only: bool = False,
    say: Callable[[str], None] = print,
) -> int:
    """Replay each variant asked for (default: every one) not cached yet, one at a time, then
    write the report from every cached variant."""
    todo = [] if report_only else [
        v for v in (vids or BY_ID) if not cache_path(cache, v, first, last).exists()
    ]  # fmt: skip
    say(f"{len(todo)} variant(s) to replay over {(last - first).days + 1} days; cache {cache}")
    if todo:
        check_load()
        t0 = time.monotonic()
        inputs = ps.load(store, first, last)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        sigma: dict[date, float] = {}
        if any(BY_ID[v].k is not None for v in todo):
            series, _ = inputs.series(True)
            sigma = day_sigma(store, series.bars, inputs.days[0], last)
        say(f"loaded in {time.monotonic() - t0:.0f} s")
        for i, vid in enumerate(todo, start=1):
            check_load()
            res = replay_variant(inputs, BY_ID[vid], sigma, first, last)
            save(res, cache_path(cache, vid, first, last))
            say(f"[{i}/{len(todo)}] {vid}: {len(res.run.filled)} trades, "
                f"{len(res.decisions)} decisions in {res.seconds:.0f} s")  # fmt: skip
        if vids is not None and report is None:
            return 0
    results = {
        v.vid: load(cache_path(cache, v.vid, first, last))
        for v in VARIANTS
        if cache_path(cache, v.vid, first, last).exists()
    }
    if not results:
        say("nothing cached: run without --report-only")
        return 1
    live = live_decisions(live_rows) if live_rows is not None else []
    text, side = render(results, live, first, last)
    say(text)
    if report is not None:
        ps.write_single(report, text, f"{KEY}:{first}:{last}")
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        write_text(
            report.with_suffix(".json"), json.dumps(body, indent=2, ensure_ascii=False) + "\n"
        )
    return 0
