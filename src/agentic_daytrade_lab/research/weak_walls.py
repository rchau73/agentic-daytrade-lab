"""#280: a weak wall range with a much larger wall beyond it, a pass-through rather than a
reversal? An event study of every touch of a ranked range, by the ratio of the next wall beyond.

**The owner, 2026-12-24:** no trade inside the 48,000 call range (GEX 181M) with Call 2 at
50,000 (GEX 1,849M) above it: "the price would seek it", most of all at the monthly close. The
hypothesis (tier 2, E4): when the next wall beyond the range, in the direction of a
pass-through, is k x the range's, a reversal at that range fails more often and the price
reaches the big wall more often.

**The walls** are the #198 walls repriced at each 5-minute close (`playbook_replay.RepricedWalls`:
the last hourly snapshot's 0DTE chain read at the price of the close, in the bars' terms), so a
range's GEX is the one the monitor showed at that minute and moves with the price; its OI is the
snapshot's. The row known at a touch candle's open is the one repriced at the previous close
(fresh while its snapshot is at most 90 minutes old, the replay's limit).

**A touch** is #145's (`wall_magnet.touched`): a 5-minute candle reaches the near border of a
ranked range (ranks 1-3) from outside it, the close before it outside the range. The next touch
of the same strike is looked for after the outcome.

**The next wall beyond** is the nearest ranked wall of the same side further out, in the
direction of a pass-through (a call range: the next call wall above it; a put range: the next
put wall below it). Its ratio to the range, by GEX and by OI, each read in the same row. A
range with no ranked wall beyond it is in the bucket "none".

**Outcomes** (a 4-hour horizon from the touch candle):
- *pass-through*: a 5-minute close beyond the range's far border (a call range's high); the
  touch candle's own close counts;
- *reversal to X1 / X2*: the bot's X1 (EMA 9) or X2 (SMA 20) of the 5-minute close before a
  candle is reached by that candle, as a target of a reversal trade by the bot's rules: beyond
  the range's other edge (#246: a call range's low, for the short) and on the target side of
  the close (#262), before any pass-through. A candle's high and low come before its close (as
  #145), so a candle that reaches X1 and closes beyond the far border counts as X1 reached;
- *unresolved*: neither X1 nor a pass-through in 4 h.
- *the big wall reached*: a candle from the touch on reaches the next wall's range (its near
  border) within 4 h, and before the walls' expiry.

**Splits:** the monthly's expiry day (Deribit's last-Friday contract: 30/10, 27/11; the day the
0DTE walls are the monthly's) vs the other days; days from the walls' expiry to the monthly's;
the kind of expiry (monthly, weekly Friday, daily); the gamma regime. Days before the monthly's,
its own walls are measured as targets too (the monthly's chain as of the last hourly snapshot,
ranked by the bot's code, in the bars' terms by the 0DTE's basis), and the monthly's open
interest is reported as a multiple of the median daily expiry's.

**Walk-forward:** in sample 2026-10-07 -> 2026-11-25, out of sample 2026-11-26 -> 2026-12-19
(#198's split): k and the ratio are chosen in sample and read once out of sample.

**Load:** the live bot runs on this machine. One process; the study stops (exit 3) when the
1-minute load average passes 10 (checked each day of candles).
"""

import bisect
import json
import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.data.walls import WallRow, snapshot
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import walls_history
from agentic_daytrade_lab.research.playbook_replay import RepricedWalls
from agentic_daytrade_lab.research.stable_walls_study import TooBusy, check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, ResearchStore
from agentic_daytrade_lab.research.wall_magnet import WallAt, side_walls, touched, wilson
from agentic_daytrade_lab.research.walls_history import shifted

FIVE = timedelta(minutes=5)
HORIZON = timedelta(hours=4)
EXPIRY_HOUR = 8  # Deribit's expiries settle at 08:00 UTC
FRIDAY = 4
MAX_AGE = timedelta(minutes=90)
PASS, REVERSAL, UNRESOLVED = "pass-through", "reversal", "unresolved"
NONE = "none"
BUCKETS = (NONE, "< 1", "1-2", "2-5", "> 5")
KS = (1.5, 2.0, 3.0, 5.0)
MIN_CASES = 30
BOOT = 2000
SEED = 280
SIDECAR = "weak-vs-strong-walls.json"
MARK_START, MARK_END = "<!-- weak-walls:start -->", "<!-- weak-walls:end -->"


# --------------------------------------------------------------------------- the monthly


def last_friday(year: int, month: int) -> date:
    """The month's last Friday: Deribit's monthly expiry."""
    nxt = date(year + month // 12, month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - FRIDAY) % 7)


def _at_expiry(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, EXPIRY_HOUR, tzinfo=UTC)


def monthly_after(now: datetime) -> datetime:
    """The first monthly expiry (last Friday, 08:00 UTC) strictly after `now`. The dailies and
    weeklies listed after it in the month never count: it is the contract, not the calendar's
    last expiry."""
    now = now.astimezone(UTC)
    e = _at_expiry(last_friday(now.year, now.month))
    if e > now:
        return e
    y, m = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return _at_expiry(last_friday(y, m))


def is_monthly(expiry: datetime) -> bool:
    e = expiry.astimezone(UTC)
    return e == _at_expiry(last_friday(e.year, e.month))


def expiry_kind(expiry: datetime) -> str:
    """monthly (last Friday), weekly (another Friday) or daily."""
    if is_monthly(expiry):
        return "monthly"
    return "weekly" if expiry.astimezone(UTC).weekday() == FRIDAY else "daily"


def days_to_monthly(expiry: datetime) -> int:
    """Days from the walls' expiry to the monthly's: 0 when the 0DTE walls are the monthly's."""
    m = monthly_after(expiry - timedelta(seconds=1))
    return (m.date() - expiry.astimezone(UTC).date()).days


def dte_bucket(n: int) -> str:
    return "0 (expiry day)" if n == 0 else "1-2" if n <= 2 else "3-7" if n <= 7 else "8+"


def ratio_bucket(r: float | None) -> str:
    if r is None:
        return NONE
    return "< 1" if r < 1 else "1-2" if r < 2 else "2-5" if r <= 5 else "> 5"


# --------------------------------------------------------------------------- the touches


@dataclass(frozen=True)
class Target:
    """A wall beyond the touched range, and whether the price reached its range."""

    wall: WallAt
    in_4h: bool | None  # None: not reached, and the candles end before the 4 h do
    by_expiry: bool | None  # None: not reached, and the candles end before the expiry


@dataclass(frozen=True)
class Touch:
    time: datetime  # the touch candle's start, UTC
    side: str  # "call" or "put"
    wall: WallAt
    next: Target | None  # the next ranked wall beyond, in the same row
    regime: str | None
    expiry: datetime
    outcome: str  # PASS, REVERSAL (X1 before a pass-through) or UNRESOLVED
    x1: bool  # X1 reached before a pass-through, within the horizon
    x2: bool
    monthly: Target | None = None  # the monthly's nearest ranked wall beyond (days before it)

    @property
    def day(self) -> date:
        return self.time.date()

    @property
    def gex_ratio(self) -> float | None:
        return _ratio(self.next.wall.gex if self.next else None, self.wall.gex)

    @property
    def oi_ratio(self) -> float | None:
        return _ratio(self.next.wall.oi_btc if self.next else None, self.wall.oi_btc)

    @property
    def monthly_oi_ratio(self) -> float | None:
        return _ratio(self.monthly.wall.oi_btc if self.monthly else None, self.wall.oi_btc)

    @property
    def days_to_monthly(self) -> int:
        return days_to_monthly(self.expiry)

    @property
    def kind(self) -> str:
        return expiry_kind(self.expiry)


def _ratio(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b <= 0 else a / b


def beyond(walls: Sequence[WallAt], wall: WallAt, side: str) -> WallAt | None:
    """The nearest wall of `walls` (one side, as `side_walls` gives them) further out than
    `wall` in the direction of a pass-through."""
    out = [
        w for w in walls if (w.strike > wall.strike if side == "call" else w.strike < wall.strike)
    ]
    return min(out, key=lambda w: abs(w.strike - wall.strike)) if out else None


def resolve(
    candles: Sequence[Candle],
    i: int,
    side: str,
    wall: WallAt,
    ema9: Sequence[float | None],
    sma20: Sequence[float | None],
    horizon: timedelta = HORIZON,
) -> tuple[str, bool, bool, int]:
    """(outcome, X1 reached, X2 reached, the index the touch ends at) for a touch at candle i.

    `ema9[j]`/`sma20[j]` are the levels at candle j's close: candle j + 1 may reach them."""
    call = side == "call"
    far = wall.high if call else wall.low  # a close past it is a pass-through
    edge = wall.low if call else wall.high  # a reversal's target lies past it (#246)
    end = candles[i].start + horizon

    def passed(x: float) -> bool:
        return x > far if call else x < far

    if passed(candles[i].close):
        return PASS, False, False, i
    hit = [False, False]
    last = i
    for j in range(i + 1, len(candles)):
        c = candles[j]
        if c.start >= end or c.start - candles[j - 1].start != FIVE:
            break
        last = j
        prev = candles[j - 1].close
        for k, lv in enumerate((ema9[j - 1], sma20[j - 1])):
            if hit[k] or lv is None:
                continue
            target = lv < edge and lv < prev if call else lv > edge and lv > prev
            if target and (c.low <= lv if call else c.high >= lv):
                hit[k] = True
        if passed(c.close):
            return (REVERSAL if hit[0] else PASS), hit[0], hit[1], j
        if all(hit):
            return REVERSAL, True, True, j
    return (REVERSAL if hit[0] else UNRESOLVED), hit[0], hit[1], last


def reached(
    candles: Sequence[Candle], i: int, side: str, wall: WallAt, until: datetime
) -> bool | None:
    """A candle from i on, starting before `until` (contiguous), reaches `wall`'s range; None
    when it does not and the candles stop (the data's end, a gap) before `until`."""
    for j in range(i, len(candles)):
        c = candles[j]
        if c.start >= until:
            return False
        if j > i and c.start - candles[j - 1].start != FIVE:
            return None
        if (c.high >= wall.low) if side == "call" else (c.low <= wall.high):
            return True
    return None if candles[-1].end < until else False


def target(
    candles: Sequence[Candle], i: int, side: str, wall: WallAt | None, expiry: datetime
) -> Target | None:
    if wall is None:
        return None
    start = candles[i].start
    return Target(
        wall,
        reached(candles, i, side, wall, start + HORIZON),
        reached(candles, i, side, wall, expiry),
    )


def touches(
    candles: Sequence[Candle],
    rows: Sequence[WallRow | None],
    ema9: Sequence[float | None],
    sma20: Sequence[float | None],
    monthly: Sequence[WallRow | None] | None = None,
) -> list[Touch]:
    """Every touch of a ranked range. `rows[i]` is the walls row known at candle i's open (None:
    none fresh); `monthly[i]` the monthly's walls then (None: the walls are the monthly's, or
    no snapshot)."""
    busy: dict[tuple[str, float], int] = {}
    out: list[Touch] = []
    for i in range(1, len(candles)):
        row = rows[i]
        if row is None or row.reason is not None or row.expiry is None:
            continue
        mrow = monthly[i] if monthly is not None else None
        for side in ("call", "put"):
            walls = side_walls(row, side)
            for w in walls:
                key = (side, w.strike)
                if i <= busy.get(key, -1) or not touched(candles, i, side, w):
                    continue
                outcome, x1, x2, j = resolve(candles, i, side, w, ema9, sma20)
                busy[key] = j
                m = None
                if mrow is not None and mrow.expiry is not None:
                    m = target(
                        candles, i, side, beyond(side_walls(mrow, side), w, side), mrow.expiry
                    )
                out.append(
                    Touch(
                        time=candles[i].start,
                        side=side,
                        wall=w,
                        next=target(candles, i, side, beyond(walls, w, side), row.expiry),
                        regime=row.regime,
                        expiry=row.expiry,
                        outcome=outcome,
                        x1=x1,
                        x2=x2,
                        monthly=m,
                    )
                )
    return out


# --------------------------------------------------------------------------- the data


@dataclass(frozen=True)
class Monthly:
    """Per hourly snapshot: the monthly's walls (as of the snapshot) and the open interest of
    each listed expiry."""

    times: list[datetime]
    rows: list[WallRow]
    oi: list[dict[datetime, float]]


def load_monthly(root: Path, first: datetime, last: datetime, asset: str = "BTC") -> Monthly:
    times: list[datetime] = []
    rows: list[WallRow] = []
    ois: list[dict[datetime, float]] = []
    for day in walls_history.chain_days(root, asset):
        if not first.date() - timedelta(days=1) <= day <= last.date():
            continue
        check_load()
        raw = walls_history.read_chain(walls_history.chain_path(root, asset, day))
        for at, snap in walls_history.snapshots(raw).items():
            oi: dict[datetime, float] = {}
            for r in snap:
                if r.get("open_interest") is not None:
                    oi[r["expiry"]] = oi.get(r["expiry"], 0.0) + float(r["open_interest"])
            m = monthly_after(at)
            payload = walls_history.book_summary([r for r in snap if r["expiry"] == m])
            if not payload["result"]:
                continue
            times.append(at)
            rows.append(_snapshot_of(asset, at, payload))
            ois.append(oi)
    return Monthly(times, rows, ois)


def _snapshot_of(asset: str, at: datetime, payload: dict[str, Any]) -> WallRow:
    """The walls of `payload` (one expiry's rows) at `at`, by the recorder's code."""

    def get(_url: str) -> dict[str, Any]:
        return payload

    return snapshot(asset, at, get)


def study(store: ResearchStore, first: date, last: date) -> tuple[list[Touch], Monthly, int]:
    """(touches, the monthly's snapshots, 5-minute candles read)."""
    inputs = ps.load(store, first, last)
    series, used = inputs.series()
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    rw = RepricedWalls(inputs.chains, series, spot_days, MAX_AGE)
    a = ps._midnight(first)
    b = ps._midnight(last) + timedelta(days=1)
    monthly = load_monthly(store.root, a, b)
    c5 = series.c5
    ind = indicator_set(c5)
    lo = bisect.bisect_left([c.start for c in c5], a)
    hi = bisect.bisect_left([c.start for c in c5], b)
    rows: list[WallRow | None] = [None] * len(c5)
    mrows: list[WallRow | None] = [None] * len(c5)
    day = None
    for j in range(max(lo - 1, 0), hi - 1):
        c = c5[j]
        if c.start.date() != day:
            day = c.start.date()
            check_load()
        if c5[j + 1].start != c.end:
            continue
        row, fresh = rw.row(series.five_last[j], c.end, c.close, True)
        if row is None or not fresh:
            continue
        rows[j + 1] = row
        mrows[j + 1] = monthly_row(rw, monthly, row, c.end, spot_days)
    found = touches(c5[lo:hi], rows[lo:hi], ind.ema9[lo:hi], ind.sma20[lo:hi], mrows[lo:hi])
    return found, monthly, hi - lo


def monthly_row(
    rw: RepricedWalls, monthly: Monthly, row: WallRow, now: datetime, spot_days: set[int]
) -> WallRow | None:
    """The monthly's walls known at `now` in the bars' terms (the 0DTE chain's basis on a spot
    day), unless the 0DTE walls are the monthly's."""
    if row.expiry is None or is_monthly(row.expiry):
        return None
    k = bisect.bisect_right(monthly.times, now) - 1
    if k < 0 or now - monthly.times[k] > MAX_AGE:
        return None
    m = monthly.rows[k]
    if m.reason is not None:
        return None
    if (int(now.timestamp()) - 1) // 86400 in spot_days:
        i = bisect.bisect_right(rw.times, now) - 1
        basis = rw.basis(rw.chains[i]) if i >= 0 else None
        if basis is None:
            return None
        m = shifted(m, -basis)
    return m


# --------------------------------------------------------------------------- the numbers


@dataclass(frozen=True)
class Share:
    k: int
    n: int

    @property
    def p(self) -> float | None:
        return self.k / self.n if self.n else None

    def text(self) -> str:
        if not self.n:
            return "-"
        ci = wilson(self.k, self.n)
        assert ci is not None
        return f"{self.k / self.n * 100:.0f} % [{ci[0] * 100:.0f}, {ci[1] * 100:.0f}]"

    def json(self) -> dict[str, Any]:
        ci = wilson(self.k, self.n)
        return {"k": self.k, "n": self.n, "p": self.p, "ci95": list(ci) if ci else None}


@dataclass(frozen=True)
class Outcomes:
    n: int
    passed: Share  # pass-throughs / resolved
    x1: Share  # X1 reached / all touches
    x2: Share
    unresolved: int
    next_4h: Share  # of the touches with a next wall
    next_expiry: Share


def known(xs: Iterable[bool | None]) -> Share:
    """The share of True among the known (not None)."""
    ys = [x for x in xs if x is not None]
    return Share(sum(ys), len(ys))


def outcomes(ts: Sequence[Touch]) -> Outcomes:
    resolved = [t for t in ts if t.outcome != UNRESOLVED]
    nexts = [t.next for t in ts if t.next is not None]
    return Outcomes(
        n=len(ts),
        passed=Share(sum(t.outcome == PASS for t in resolved), len(resolved)),
        x1=Share(sum(t.x1 for t in ts), len(ts)),
        x2=Share(sum(t.x2 for t in ts), len(ts)),
        unresolved=len(ts) - len(resolved),
        next_4h=known(x.in_4h for x in nexts),
        next_expiry=known(x.by_expiry for x in nexts),
    )


HEADER = [
    "| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved "
    "| next wall in 4 h | next wall by expiry |",
    "|---|---|---|---|---|---|---|---|",
]


def row_text(name: str, ts: Sequence[Touch]) -> str:
    o = outcomes(ts)
    flag = " ⚠ small" if 0 < o.passed.n < MIN_CASES else ""
    return (
        f"| {name}{flag} | {o.n} | {o.passed.text()} | {o.x1.text()} | {o.x2.text()} "
        f"| {o.unresolved} | {o.next_4h.text()} | {o.next_expiry.text()} |"
    )


def grouped(
    ts: Sequence[Touch], key: Callable[[Touch], str], order: Sequence[str] | None = None
) -> list[tuple[str, list[Touch]]]:
    groups: dict[str, list[Touch]] = {}
    for t in ts:
        groups.setdefault(key(t), []).append(t)
    names = [n for n in order if n in groups] if order else sorted(groups)
    return [(n, groups[n]) for n in names]


def table(ts: Sequence[Touch], key: Callable[[Touch], str], order: Sequence[str] | None = None,
          total: bool = True) -> list[str]:  # fmt: skip
    lines = [*HEADER, *(row_text(n, g) for n, g in grouped(ts, key, order))]
    return [*lines, row_text("**all (today's ranking)**", ts)] if total else lines


def ratio_of(t: Touch, ratio: str) -> float | None:
    """The touch's GEX or OI ratio of the next wall beyond."""
    return t.gex_ratio if ratio == "GEX" else t.oi_ratio


def regime_of(t: Touch) -> str:
    return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
        t.regime or "", (t.regime or "unknown").lower()
    )


# --- the decision: no reversal entry at a ratio >= k


def _day_index(ts: Sequence[Touch]) -> tuple[list[date], np.ndarray]:
    days = sorted({t.day for t in ts})
    pos = {d: i for i, d in enumerate(days)}
    return days, np.array([pos[t.day] for t in ts], dtype=np.int64)


def _boot_days(n_days: int, rng: np.random.Generator) -> np.ndarray:
    """BOOT x n_days: how many times each day is drawn (a day-clustered bootstrap)."""
    draws = rng.integers(0, n_days, size=(BOOT, n_days))
    out = np.zeros((BOOT, n_days), dtype=np.int64)
    np.add.at(out, (np.repeat(np.arange(BOOT), n_days), draws.ravel()), 1)
    return out


@dataclass(frozen=True)
class Split:
    ratio: str
    k: float
    hi: Share  # pass-throughs / resolved at a ratio >= k
    lo: Share  # the touches with a next wall below k
    diff: float | None
    ci: tuple[float, float] | None  # day-clustered bootstrap, 95 %
    lost_x1: int  # reversals to X1 the rule would skip


def split(ts: Sequence[Touch], ratio: str, k: float, seed: int = SEED) -> Split:
    def get(t: Touch) -> float | None:
        return ratio_of(t, ratio)

    res = [t for t in ts if t.outcome != UNRESOLVED and get(t) is not None]
    hi_m = np.array([(get(t) or 0.0) >= k for t in res], dtype=bool)
    passed = np.array([t.outcome == PASS for t in res], dtype=bool)
    hi = Share(int((hi_m & passed).sum()), int(hi_m.sum()))
    lo = Share(int((~hi_m & passed).sum()), int((~hi_m).sum()))
    lost = sum(t.x1 for t in ts if (get(t) or 0.0) >= k and get(t) is not None)
    if hi.p is None or lo.p is None:
        return Split(ratio, k, hi, lo, None, None, lost)
    days, idx = _day_index(res)
    per = np.zeros((4, len(days)))
    for m, row in ((hi_m & passed, 0), (hi_m, 1), (~hi_m & passed, 2), (~hi_m, 3)):
        np.add.at(per[row], idx[m], 1)
    w = _boot_days(len(days), np.random.default_rng(seed))
    s = w @ per.T  # BOOT x 4
    ok = (s[:, 1] > 0) & (s[:, 3] > 0)
    d = s[ok, 0] / s[ok, 1] - s[ok, 2] / s[ok, 3]
    ci = (float(np.quantile(d, 0.025)), float(np.quantile(d, 0.975))) if len(d) else None
    return Split(ratio, k, hi, lo, hi.p - lo.p, ci, lost)


def auc(xs: Sequence[float], ys: Sequence[bool]) -> float | None:
    """P(the ratio of a pass-through > that of a reversal), ties half (Mann-Whitney)."""
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=bool)
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 == 0 or n0 == 0:
        return None
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    sx = x[order]
    i = 0
    while i < len(sx):  # average ranks for ties
        j = i
        while j + 1 < len(sx) and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


@dataclass(frozen=True)
class Auc:
    ratio: str
    n: int
    value: float | None
    ci: tuple[float, float] | None


def ratio_auc(ts: Sequence[Touch], ratio: str, seed: int = SEED) -> Auc:
    def get(t: Touch) -> float | None:
        return ratio_of(t, ratio)

    res = [t for t in ts if t.outcome != UNRESOLVED and get(t) is not None]
    xs = [float(get(t) or 0.0) for t in res]
    ys = [t.outcome == PASS for t in res]
    value = auc(xs, ys)
    if value is None:
        return Auc(ratio, len(res), None, None)
    days, idx = _day_index(res)
    by_day = [np.flatnonzero(idx == d) for d in range(len(days))]
    rng = np.random.default_rng(seed)
    x, y = np.asarray(xs), np.asarray(ys)
    vals = []
    for _ in range(BOOT // 4):
        pick = np.concatenate([by_day[d] for d in rng.integers(0, len(days), len(days))])
        v = auc(list(x[pick]), list(y[pick]))
        if v is not None:
            vals.append(v)
    ci = (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))) if vals else None
    return Auc(ratio, len(res), value, ci)


# --- the monthly's open interest


def oi_multiple(monthly: Monthly) -> list[dict[str, Any]]:
    """Per monthly: its OI over the median daily expiry's (the non-Friday expiries listed in the
    same snapshot), as the median over its snapshots, by days to it."""
    out: dict[datetime, dict[str, list[float]]] = {}
    for at, oi in zip(monthly.times, monthly.oi, strict=True):
        m = monthly_after(at)
        dailies = [v for e, v in oi.items() if expiry_kind(e) == "daily" and v > 0]
        if m not in oi or not dailies:
            continue
        days = (m.date() - at.date()).days
        b = "0-1" if days <= 1 else "2-7" if days <= 7 else "8+"
        mult = oi[m] / statistics.median(dailies)
        g = out.setdefault(m, {})
        g.setdefault(b, []).append(mult)
        g.setdefault("all", []).append(mult)
        g.setdefault("oi", []).append(oi[m])
        g.setdefault("daily", []).append(statistics.median(dailies))
    return [
        {
            "monthly": m.date().isoformat(),
            "snapshots": len(g["all"]),
            "monthly_oi_btc": statistics.median(g["oi"]),
            "median_daily_oi_btc": statistics.median(g["daily"]),
            **{
                f"multiple_{b}": statistics.median(g[b]) if b in g else None
                for b in ("all", "8+", "2-7", "0-1")
            },
        }
        for m, g in sorted(out.items())
    ]


# --------------------------------------------------------------------------- the report


def _pp(x: float | None) -> str:
    return "-" if x is None or not math.isfinite(x) else f"{x * 100:+.0f} pp"


def split_rows(ts: Sequence[Touch]) -> list[str]:
    lines = [
        "| ratio | k | touches ≥ k (resolved) | pass-through ≥ k | pass-through < k "
        "| difference [95 % CI, by day] | X1 reversals skipped |",
        "|---|---|---|---|---|---|---|",
    ]
    for ratio in ("GEX", "OI"):
        for k in KS:
            s = split(ts, ratio, k)
            ci = "-" if s.ci is None else f"[{_pp(s.ci[0])}, {_pp(s.ci[1])}]"
            flag = " ⚠" if s.hi.n < MIN_CASES else ""
            lines.append(
                f"| {ratio} | {k:g} | {s.hi.n}{flag} | {s.hi.text()} | {s.lo.text()} "
                f"| {_pp(s.diff)} {ci} | {s.lost_x1} |"
            )
    return lines


def auc_rows(samples: Sequence[tuple[str, Sequence[Touch]]]) -> list[str]:
    lines = [
        "| sample | ratio | resolved touches with a next wall | AUC (pass-through vs reversal) "
        "[95 % CI, by day] |",
        "|---|---|---|---|",
    ]
    for name, ts in samples:
        for ratio in ("GEX", "OI"):
            a = ratio_auc(ts, ratio)
            v = "-" if a.value is None else f"{a.value:.2f}"
            ci = "" if a.ci is None else f" [{a.ci[0]:.2f}, {a.ci[1]:.2f}]"
            lines.append(f"| {name} | {ratio} | {a.n} | {v}{ci} |")
    return lines


def monthly_target_rows(ts: Sequence[Touch]) -> list[str]:
    lines = [
        "| monthly OI / range OI | touches | monthly wall in 4 h | monthly wall by its expiry "
        "| pass-through (of resolved) |",
        "|---|---|---|---|---|",
    ]
    with_m = [t for t in ts if t.days_to_monthly > 0]
    for name, g in grouped(with_m, lambda t: ratio_bucket(t.monthly_oi_ratio), BUCKETS):
        ms = [t.monthly for t in g if t.monthly is not None]
        o = outcomes(g)
        lines.append(
            f"| {name} | {len(g)} | {known(m.in_4h for m in ms).text()} "
            f"| {known(m.by_expiry for m in ms).text()} | {o.passed.text()} |"
        )
    return lines


def oi_rows(mult: Sequence[Mapping[str, Any]]) -> list[str]:
    def x(v: Any) -> str:
        return "-" if v is None else f"{v:.0f}\u00d7"

    lines = [
        "| monthly | snapshots | its OI (BTC, median) | median daily expiry's OI (BTC) "
        "| multiple | 8+ days before | 2-7 days | 0-1 day |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for m in mult:
        lines.append(
            f"| {m['monthly']} | {m['snapshots']} | {m['monthly_oi_btc']:,.0f} "
            f"| {m['median_daily_oi_btc']:,.0f} | {x(m['multiple_all'])} | {x(m['multiple_8+'])} "
            f"| {x(m['multiple_2-7'])} | {x(m['multiple_0-1'])} |"
        )
    return lines


def main_rows(samples: Sequence[tuple[str, Sequence[Touch]]]) -> list[str]:
    """Pass-through share (of resolved) per ratio bucket: GEX and OI, in and out of sample."""
    cols = [(r, name) for r in ("GEX", "OI") for name, _ in samples]
    lines = [
        "| next wall / range | " + " | ".join(f"{r}, {n.split(' (')[0]}" for r, n in cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    for b in BUCKETS:
        cells = []
        for r, name in cols:
            g = dict(samples)[name]
            o = outcomes([t for t in g if ratio_bucket(ratio_of(t, r)) == b])
            flag = " ⚠" if 0 < o.passed.n < MIN_CASES else ""
            cells.append(f"{o.passed.text()} (n {o.passed.n}){flag}" if o.passed.n else "-")
        lines.append(f"| {b} | " + " | ".join(cells) + " |")
    total = [outcomes(dict(samples)[name]).passed for _, name in cols]
    lines.append("| **all** | " + " | ".join(f"{x.text()} (n {x.n})" for x in total) + " |")
    return lines


def samples_of(ts: Sequence[Touch]) -> list[tuple[str, list[Touch]]]:
    return [
        ("in sample (10-07 → 11-25)", [t for t in ts if t.day < ps.OOS_FROM]),
        ("out of sample (11-26 → 12-19)", [t for t in ts if t.day >= ps.OOS_FROM]),
    ]


def render(
    ts: Sequence[Touch], monthly: Monthly, first: date, last: date, candles: int
) -> tuple[str, dict[str, Any]]:
    samples = samples_of(ts)
    mult = oi_multiple(monthly)
    lines = [
        f"_Generated by `adl-research weak-walls`, {first} → {last}: {candles:,} 5-minute "
        f"candles, {len(ts):,} touches of ranked ranges._",
        "",
        "Pass-through = a 5-minute close past the range's far border before X1, of the resolved "
        "touches (pass-through or X1 within 4 h). Reversal to X1 / X2 = the bot's EMA 9 / SMA 20, "
        "as a reversal's target (beyond the range's other edge, #246, on the target side, #262), "
        "reached before a pass-through, of all touches. Next wall = the next ranked wall beyond "
        "the range in the pass-through's direction (of the touches that have one). 95 % Wilson "
        f"intervals; ⚠ small = fewer than {MIN_CASES} resolved touches.",
        "",
    ]
    lines += [
        "#### Main table: pass-through share of the resolved touches, by the ratio of the next "
        "wall beyond",
        "",
        *main_rows(samples),
        "",
    ]
    for name, g in samples:
        for ratio, get in (
            ("GEX", lambda t: ratio_bucket(t.gex_ratio)),
            ("OI", lambda t: ratio_bucket(t.oi_ratio)),
        ):
            lines += [f"#### By the {ratio} ratio of the next wall beyond, {name}", ""]
            lines += [*table(g, get, BUCKETS), ""]
    lines += ["#### The rule's split: ratio ≥ k against < k (touches with a next wall)", ""]
    for name, g in samples:
        lines += [f"**{name}**", "", *split_rows(g), ""]
    lines += ["#### Which ratio separates the pass-throughs better", "", *auc_rows(samples), ""]
    for name, g in samples:
        lines += [f"#### Splits, {name}", "", "The monthly's expiry day (the 0DTE walls are the "
                  "monthly's) against the other days:", ""]  # fmt: skip
        lines += table(
            g,
            lambda t: "monthly expiry day" if t.days_to_monthly == 0 else "other days",
            ["monthly expiry day", "other days"],
            total=False,
        )
        lines += ["", "The kind of the walls' expiry:", ""]
        lines += table(g, lambda t: t.kind, ["monthly", "weekly", "daily"], total=False)
        lines += ["", "Days from the walls' expiry to the monthly's:", ""]
        lines += table(g, lambda t: dte_bucket(t.days_to_monthly),
                       ["0 (expiry day)", "1-2", "3-7", "8+"], total=False)  # fmt: skip
        lines += ["", "The gamma regime:", ""]
        lines += table(g, regime_of, ["positive", "negative"], total=False)
        lines += ["", "The gamma regime x the GEX ratio ≥ 2:", ""]
        lines += table(
            g,
            lambda t: f"{regime_of(t)}, GEX ratio {'≥ 2' if (t.gex_ratio or 0) >= 2 else '< 2'}",
            [f"{r}, GEX ratio {b}" for r in ("positive", "negative") for b in ("≥ 2", "< 2")],
            total=False,
        )
        lines += [""]
    lines += [
        "#### The monthly's own walls as targets, the days before its expiry",
        "",
        "The monthly's nearest ranked wall beyond the touched range (its chain as of the last "
        "hourly snapshot), by its OI over the range's OI; both samples.",
        "",
        *monthly_target_rows(ts),
        "",
        "#### The monthly's open interest against the daily expiries'",
        "",
        "Per snapshot: the monthly's OI over the median OI of the daily (non-Friday) expiries "
        "listed then; the median over the snapshots.",
        "",
        *oi_rows(mult),
    ]
    sidecar = {
        "window": [first.isoformat(), last.isoformat()],
        "oos_from": ps.OOS_FROM.isoformat(),
        "candles_5m": candles,
        "touches": len(ts),
        "samples": {
            name: {
                "all": _outcomes_json(outcomes(g)),
                "by_gex_ratio": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: ratio_bucket(t.gex_ratio), BUCKETS)
                },
                "by_oi_ratio": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: ratio_bucket(t.oi_ratio), BUCKETS)
                },
                "monthly_expiry_day": _outcomes_json(
                    outcomes([t for t in g if t.days_to_monthly == 0])
                ),
                "other_days": _outcomes_json(outcomes([t for t in g if t.days_to_monthly > 0])),
                "by_days_to_monthly": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: dte_bucket(t.days_to_monthly))
                },
                "by_kind": {
                    n: _outcomes_json(outcomes(x)) for n, x in grouped(g, lambda t: t.kind)
                },
                "by_regime": {n: _outcomes_json(outcomes(x)) for n, x in grouped(g, regime_of)},
                "splits": [_split_json(split(g, r, k)) for r in ("GEX", "OI") for k in KS],
                "auc": [_auc_json(ratio_auc(g, r)) for r in ("GEX", "OI")],
            }
            for name, g in samples
        },
        "oi_multiple": mult,
    }
    return "\n".join(lines), sidecar


def _outcomes_json(o: Outcomes) -> dict[str, Any]:
    return {
        "n": o.n,
        "pass_through_of_resolved": o.passed.json(),
        "x1": o.x1.json(),
        "x2": o.x2.json(),
        "unresolved": o.unresolved,
        "next_wall_4h": o.next_4h.json(),
        "next_wall_by_expiry": o.next_expiry.json(),
        "small": 0 < o.passed.n < MIN_CASES,
    }


def _split_json(s: Split) -> dict[str, Any]:
    return {
        "ratio": s.ratio,
        "k": s.k,
        "at_or_above": s.hi.json(),
        "below": s.lo.json(),
        "difference": s.diff,
        "ci95_by_day": list(s.ci) if s.ci else None,
        "x1_reversals_skipped": s.lost_x1,
    }


def _auc_json(a: Auc) -> dict[str, Any]:
    return {"ratio": a.ratio, "n": a.n, "auc": a.value, "ci95_by_day": list(a.ci) if a.ci else None}


def write_block(report: Path, text: str) -> None:
    """The results between their markers in `report` (added at the end the first time)."""
    doc = report.read_text() if report.exists() else ""
    if MARK_START not in doc:
        doc = f"{doc.rstrip()}\n\n{MARK_START}\n{MARK_END}\n".lstrip()
    head, rest = doc.split(MARK_START, 1)
    tail = rest.split(MARK_END, 1)[1]
    write_text(report, f"{head}{MARK_START}\n{text}\n{MARK_END}{tail}")


def run(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    try:
        found, monthly, candles = study(store, first, last)
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render(found, monthly, first, last, candles)
    print(text)
    if report is not None:
        write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
