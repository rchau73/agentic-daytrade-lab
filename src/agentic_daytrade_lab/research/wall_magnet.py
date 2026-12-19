"""Does a bigger wall nearby pull the price through the first wall? (#145, E5).

The owner's hypothesis (2026-12-18): at a wall's range, defence fails more often when the next
wall on the same side is much bigger (open interest, gamma) and close. A case study, in four steps:

1. **Touches.** A 5-minute candle touches a wall's range when the close before it is outside the
   range on the near side and the candle reaches the near border: for a call range, the close
   below the range's low and the high at or above it; a put range mirrors it. Every ranked wall
   of the walls row known at the touch (ranks 1-3, `call_walls`/`put_walls`; a row written
   before #84 gives its main walls) is watched. The next touch of the same strike is looked for
   after the outcome.
2. **Outcome**, candle by candle from the touch:
   - **defended**: the price comes back at least **one range width** (high - low of the range
     at the touch) from the furthest point it reached since the touch, before a break;
   - **broken**: a 5-minute close beyond the **far border** (a call range's high, a put range's
     low); the touch candle's own close counts;
   - the end of the UTC day: **unresolved**, counted but left out of the rates.
   A candle's high and low come before its close (as in #157): a candle that reverses one width
   and then closes beyond the far border counts as defended. The reversal is measured from the
   extreme of the candles *before* it, so a candle's own high and low (whose order is unknown)
   are never one reversal. Separately, **next wall reached**: a candle from the touch on, the
   same UTC day, reaches the next wall's range (its near border).
3. **Context, known at the touch only (no look-ahead):** the walls row stamped before the touch
   candle opened gives both walls (strike, open interest in BTC and in USD at the row's spot,
   gamma exposure), the regime, the flip, the expiry and the day type; the day's sigma only if
   its IV was taken before the touch candle opened (#119); the #143 trend state from the
   5-minute candles closed before the touch candle opened (EMA 9 - SMA 20 against the mean body
   of the last 5, RSI 14, the last 5/5 swing known by then). Flow, the fourth #143 condition,
   is not in the candles and is left out.
4. **Report.** The defence rate (defended / resolved) per bucket of the next/first OI ratio, gex
   ratio, distance (% and sigma), regime, time to expiry, day type and trend, with a 95 % Wilson
   interval and "too few cases to conclude" below 30 resolved touches; a small logistic model,
   walk-forward by day, only when the sample allows it (the size is always stated).

Run it read-only against a data root (nothing is written there):

    python -m agentic_daytrade_lab.research.wall_magnet --root /app/data \\
        --report docs/research/wall-magnet.md
"""

import argparse
import math
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, indicator_set
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE, day_type
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research.open_levels import (
    FIVE_MIN,
    MIN_CASES,
    THIRTY_S,
    TOO_FEW,
    Z95,
    Rate,
    difference_ci,
    five_minute,
    known_walls,
    replace_results,
)
from agentic_daytrade_lab.trading.continuation import DEFAULT_CONTINUATION

DEFENDED = "defended"
BROKEN = "broken"
UNRESOLVED = "unresolved"
MIN_MODEL_CASES = 100
"""The logistic model is fitted only with at least this many usable resolved cases..."""
EVENTS_PER_FEATURE = 10
"""...and at least this many of each outcome per feature (the usual 10 events per variable)."""
MIN_TRAIN_CASES = 50
"""Walk-forward: a day is predicted only from at least this many earlier cases."""
RIDGE = 1.0
"""The L2 penalty on the (standardised) slopes: keeps a small model from running away."""
MAX_TABLE_ROWS = 200


@dataclass(frozen=True)
class WallAt:
    """One wall of a side as the row known at the touch had it."""

    rank: int
    strike: float
    low: float
    high: float
    oi_btc: float | None  # the side's open interest at the strike, BTC
    oi_usd: float | None  # oi_btc x the row's spot
    gex: float | None  # the side's gamma exposure at the strike, USD


@dataclass(frozen=True)
class Trend:
    """The #143 conditions at the last 5-minute close before the touch, for a move toward the
    wall (up into a call range, down into a put range). None while the indicators warm up."""

    gap: float | None  # EMA 9 - SMA 20
    body: float | None  # mean |close - open| of the last 5 candles
    toward: bool | None  # the gap points at the wall and is at least min_gap_bodies x body
    rsi: float | None
    rsi_ok: bool | None  # within #143's band for that direction (a buy 50-70, a sell 30-50)
    swing: float | None  # the last swing high (call) / low (put) known before the touch
    beyond_swing: bool | None  # the close before the touch is past that swing


NO_TREND = Trend(None, None, None, None, None, None, None)


@dataclass(frozen=True)
class Case:
    """One touch of a wall's range and what came of it; the context is what was known then."""

    day: date
    time: datetime  # the touch candle's start, UTC
    side: str  # "call" or "put"
    first: WallAt
    next: WallAt | None  # the next wall out on the same side, in the same row
    spot: float | None
    regime: str | None
    flip: float | None
    hours_to_expiry: float | None
    day_type: str
    sd: float | None  # the day's sigma (USD), when known before the touch
    trend: Trend
    outcome: str  # DEFENDED, BROKEN or UNRESOLVED
    resolved_at: datetime | None  # the start of the candle that decided it
    next_reached_at: datetime | None  # the first candle that reached the next wall's range
    furthest: float  # the furthest price reached toward the far side that day, from the touch

    @property
    def next_reached(self) -> bool:
        return self.next_reached_at is not None

    @property
    def oi_ratio(self) -> float | None:
        return _ratio(self.next.oi_btc if self.next else None, self.first.oi_btc)

    @property
    def gex_ratio(self) -> float | None:
        return _ratio(self.next.gex if self.next else None, self.first.gex)

    @property
    def distance_usd(self) -> float | None:
        return None if self.next is None else abs(self.next.strike - self.first.strike)

    @property
    def distance_pct(self) -> float | None:
        d = self.distance_usd
        return None if d is None else d / self.first.strike * 100

    @property
    def distance_sigma(self) -> float | None:
        d = self.distance_usd
        return None if d is None or not self.sd else d / self.sd


def _ratio(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b <= 0 else a / b


@dataclass(frozen=True)
class DayData:
    day: date
    candles: list[Candle]  # 5-minute, oldest first
    walls: list[WallRow]  # oldest first
    sigma: SigmaRow | None
    warmup: list[Candle] = field(default_factory=list)
    """The 5-minute candles before the day (the day before), for the indicators only."""


# --- 1. the walls known at a touch ------------------------------------------------------------


def side_walls(row: WallRow, side: str) -> list[WallAt]:
    """The row's walls on one side, nearest the price first (calls up, puts down)."""
    ranked = row.call_walls if side == "call" else row.put_walls
    if not ranked:  # a row written before #84: only the main wall
        main, low, high = (
            (row.call_wall, row.call_low, row.call_high)
            if side == "call"
            else (row.put_wall, row.put_low, row.put_high)
        )
        ranked = (
            [] if main is None or low is None or high is None else [RankedWall(1, main, low, high)]
        )
    out = [
        WallAt(
            w.rank,
            w.strike,
            w.low,
            w.high,
            w.oi,
            None if w.oi is None or row.spot is None else w.oi * row.spot,
            w.gex,
        )
        for w in ranked
    ]
    return sorted(out, key=lambda w: w.strike if side == "call" else -w.strike)


# --- 2. touches and outcomes -------------------------------------------------------------------


def touched(candles: Sequence[Candle], i: int, side: str, wall: WallAt) -> bool:
    """Candle i reaches the range's near border from outside it."""
    c = candles[i]
    contiguous = i > 0 and c.start - candles[i - 1].start == FIVE_MIN
    before = candles[i - 1].close if contiguous else c.open
    if side == "call":
        return before < wall.low <= c.high
    return before > wall.high >= c.low


def resolve(candles: Sequence[Candle], i: int, side: str, wall: WallAt) -> tuple[str, int | None]:
    """(outcome, the index of the candle that decided it) for a touch at candle i."""
    call = side == "call"
    width = wall.high - wall.low
    far = wall.high if call else wall.low

    def beyond(x: float) -> bool:
        return x > far if call else x < far

    if beyond(candles[i].close):
        return BROKEN, i
    extreme = candles[i].high if call else candles[i].low
    for j in range(i + 1, len(candles)):
        c = candles[j]
        back = extreme - c.low if call else c.high - extreme
        if back >= width:
            return DEFENDED, j
        if beyond(c.close):
            return BROKEN, j
        extreme = max(extreme, c.high) if call else min(extreme, c.low)
    return UNRESOLVED, None


def reached(candles: Sequence[Candle], i: int, side: str, wall: WallAt | None) -> datetime | None:
    """The start of the first candle from i on that reaches `wall`'s range, else None."""
    if wall is None:
        return None
    for c in candles[i:]:
        if (side == "call" and c.high >= wall.low) or (side == "put" and c.low <= wall.high):
            return c.start
    return None


def cases_of_day(day: DayData) -> list[Case]:
    """Every touch of every wall range in the day, in time order."""
    candles = day.candles
    ind = indicator_set([*day.warmup, *candles]) if candles else None
    busy: dict[tuple[str, float], int] = {}  # (side, strike) -> the index its last touch ended
    out: list[Case] = []
    for i, c in enumerate(candles):
        row = known_walls(day.walls, c.start)
        if row is None or row.reason is not None:
            continue
        for side in ("call", "put"):
            walls = side_walls(row, side)
            for k, wall in enumerate(walls):
                key = (side, wall.strike)
                if i <= busy.get(key, -1) or not touched(candles, i, side, wall):
                    continue
                outcome, j = resolve(candles, i, side, wall)
                busy[key] = len(candles) if j is None else j
                nxt = walls[k + 1] if k + 1 < len(walls) else None
                rest = candles[i:]
                furthest = max(x.high for x in rest) if side == "call" else min(x.low for x in rest)
                out.append(
                    Case(
                        day=day.day,
                        time=c.start,
                        side=side,
                        first=wall,
                        next=nxt,
                        spot=row.spot,
                        regime=row.regime,
                        flip=row.flip,
                        hours_to_expiry=(
                            None
                            if row.expiry is None
                            else (row.expiry - c.start).total_seconds() / 3600
                        ),
                        day_type=row.day_type or day_type(day.day, DEFAULT_RANGE_RULE.holidays),
                        sd=known_sd(day.sigma, c.start),
                        trend=trend_at(ind, len(day.warmup) + i, side) if ind else NO_TREND,
                        outcome=outcome,
                        resolved_at=None if j is None else candles[j].start,
                        next_reached_at=reached(candles, i, side, nxt),
                        furthest=furthest,
                    )
                )
    return sorted(out, key=lambda x: (x.time, x.side, x.first.strike))


# --- 3. context, known at the touch ---------------------------------------------------------------


def known_sd(sigma: SigmaRow | None, at: datetime) -> float | None:
    """The day's sigma in USD, or None when it was not known at `at` (a late sigma, #119)."""
    if sigma is None or sigma.sd <= 0:
        return None
    taken = sigma.iv_at if sigma.late and sigma.iv_at else sigma.time
    return sigma.sd if taken < at else None


def trend_at(ind: IndicatorSet, touch: int, side: str) -> Trend:
    """The #143 candle conditions at the close before candle `touch` of `ind`, for a move toward
    a call (up) or put (down) wall. Only candles closed before the touch candle opened are used:
    the averages are causal, and the swing must be known by the touch candle's start."""
    k = touch - 1
    if k < 0:
        return NO_TREND
    settings = DEFAULT_CONTINUATION
    sign = 1 if side == "call" else -1
    ema9, sma20, rsi = ind.ema9[k], ind.sma20[k], ind.rsi14[k]
    gap = None if ema9 is None or sma20 is None else ema9 - sma20
    n = settings.body_candles
    body = (
        None
        if k - n + 1 < 0
        else sum(abs(c.close - c.open) for c in ind.candles[k - n + 1 : k + 1]) / n
    )
    toward = (
        None
        if gap is None or body is None
        else sign * gap > 0 and sign * gap >= settings.min_gap_bodies * body
    )
    low, high = settings.buy_rsi if sign > 0 else settings.sell_rsi
    rsi_ok = None if rsi is None else low <= rsi <= high
    at = ind.candles[touch].start
    kind = SwingKind.HIGH if sign > 0 else SwingKind.LOW
    known = [s.price for s in ind.swings if s.kind == kind and s.known_at <= at]
    swing = known[-1] if known else None
    close = ind.candles[k].close
    beyond = None if swing is None else sign * (close - swing) > 0
    return Trend(gap, body, toward, rsi, rsi_ok, swing, beyond)


# --- 4. analysis -----------------------------------------------------------------------------


def rate(cases: Iterable[Case]) -> Rate:
    """Defended / broken / unresolved, as #157's `Rate` (its `reversals` are the defences)."""
    outcomes = [c.outcome for c in cases]
    return Rate(outcomes.count(DEFENDED), outcomes.count(BROKEN), outcomes.count(UNRESOLVED))


def wilson(successes: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """The 95 % Wilson interval of a proportion: honest at small n and near 0 or 1."""
    if n == 0:
        return None
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def ratio_bucket(r: float | None) -> str:
    if r is None:
        return "no next wall / no data"
    return "< 1" if r < 1 else "1-2" if r < 2 else "2-4" if r < 4 else "> 4"


def distance_pct_bucket(c: Case) -> str:
    d = c.distance_pct
    if d is None:
        return "no next wall / no data"
    return "< 0.5 %" if d < 0.5 else "0.5-1 %" if d < 1 else "1-2 %" if d < 2 else "≥ 2 %"


def distance_sigma_bucket(c: Case) -> str:
    d = c.distance_sigma
    if d is None:
        return "no next wall / no sigma"
    return "< 0.5 sigma" if d < 0.5 else "0.5-1 sigma" if d < 1 else "≥ 1 sigma"


def expiry_bucket(c: Case) -> str:
    h = c.hours_to_expiry
    if h is None:
        return "unknown"
    return "< 4 h" if h < 4 else "4-12 h" if h < 12 else "≥ 12 h"


def trend_bucket(c: Case) -> str:
    t = c.trend
    if t.toward is None:
        return "warming up"
    if not t.toward:
        return "no trend toward the wall"
    if t.rsi_ok and t.beyond_swing:
        return "trend + RSI + past the swing"
    return "trend toward the wall, not all"


BUCKETS: list[tuple[str, Callable[[Case], str]]] = [
    ("All touches", lambda c: "all"),
    ("Next/first OI ratio", lambda c: ratio_bucket(c.oi_ratio)),
    ("Next/first gex ratio", lambda c: ratio_bucket(c.gex_ratio)),
    ("Distance to the next wall, % of the first", distance_pct_bucket),
    ("Distance to the next wall, sigma", distance_sigma_bucket),
    ("Side", lambda c: f"{c.side} range"),
    ("Regime", lambda c: c.regime or "unknown"),
    ("Time to expiry", expiry_bucket),
    ("Day type", lambda c: c.day_type),
    ("Trend at the touch (#143, no flow)", trend_bucket),
]

ORDER = [
    "< 1",
    "1-2",
    "2-4",
    "> 4",
    "< 0.5 %",
    "0.5-1 %",
    "1-2 %",
    "≥ 2 %",
    "< 0.5 sigma",
    "0.5-1 sigma",
    "≥ 1 sigma",
    "< 4 h",
    "4-12 h",
    "≥ 12 h",
]


def _order(name: str) -> tuple[int, str]:
    return (ORDER.index(name) if name in ORDER else len(ORDER), name)


# --- the logistic model -------------------------------------------------------------------------

FEATURES = ("log2 OI ratio", "distance %", "hours to expiry", "trend toward the wall")


def features(c: Case) -> list[float] | None:
    """The model's inputs, or None when one is missing. The outcome is 1 for broken."""
    r, d, h = c.oi_ratio, c.distance_pct, c.hours_to_expiry
    if r is None or r <= 0 or d is None or h is None or c.trend.toward is None:
        return None
    return [math.log2(r), d, h, 1.0 if c.trend.toward else 0.0]


@dataclass(frozen=True)
class Logit:
    mean: list[float]
    scale: list[float]
    weights: list[float]  # intercept first, then the standardised slopes

    def predict(self, x: Sequence[float]) -> float:
        z = self.weights[0] + sum(
            w * (v - m) / s
            for w, v, m, s in zip(self.weights[1:], x, self.mean, self.scale, strict=True)
        )
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def fit_logit(xs: Sequence[Sequence[float]], ys: Sequence[int], ridge: float = RIDGE) -> Logit:
    """Logistic regression by Newton's method, features standardised, L2 on the slopes."""
    p = len(xs[0])
    n = len(xs)
    mean = [sum(x[j] for x in xs) / n for j in range(p)]
    scale = [math.sqrt(sum((x[j] - mean[j]) ** 2 for x in xs) / n) or 1.0 for j in range(p)]
    rows = [[1.0, *((x[j] - mean[j]) / scale[j] for j in range(p))] for x in xs]
    w = [0.0] * (p + 1)
    for _ in range(50):
        probs = [1 / (1 + math.exp(-max(-30.0, min(30.0, _dot(w, r))))) for r in rows]
        grad = [
            sum((pr - y) * r[a] for pr, y, r in zip(probs, ys, rows, strict=True))
            + (ridge * w[a] if a else 0.0)
            for a in range(p + 1)
        ]
        hess = [
            [
                sum(pr * (1 - pr) * r[a] * r[b] for pr, r in zip(probs, rows, strict=True))
                + (ridge if a == b and a else 0.0)
                for b in range(p + 1)
            ]
            for a in range(p + 1)
        ]
        step = _solve(hess, grad)
        w = [wi - si for wi, si in zip(w, step, strict=True)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return Logit(mean, scale, w)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """a x = b by Gaussian elimination with partial pivoting (a is small and positive definite)."""
    n = len(b)
    m = [[*row, rhs] for row, rhs in zip(a, b, strict=True)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        if abs(m[col][col]) < 1e-12:
            continue
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            m[r] = [x - f * y for x, y in zip(m[r], m[col], strict=True)]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        if abs(m[r][r]) < 1e-12:
            continue
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


@dataclass(frozen=True)
class ModelResult:
    usable: int
    broken: int
    defended: int
    fitted: bool
    reason: str
    predicted: int = 0  # walk-forward predictions made
    log_loss: float | None = None
    base_log_loss: float | None = None  # predicting the training broken rate
    brier: float | None = None
    base_brier: float | None = None
    weights: dict[str, float] = field(default_factory=dict)  # the full-sample fit, standardised


def model(cases: Sequence[Case]) -> ModelResult:
    """The walk-forward logistic model of P(broken), or why it was not fitted."""
    usable = [(c, x) for c in cases if c.outcome != UNRESOLVED and (x := features(c)) is not None]
    broken = sum(c.outcome == BROKEN for c, _ in usable)
    defended = len(usable) - broken
    need = EVENTS_PER_FEATURE * len(FEATURES)
    if len(usable) < MIN_MODEL_CASES or min(broken, defended) < need:
        return ModelResult(
            len(usable),
            broken,
            defended,
            False,
            f"not fitted: {len(usable)} usable resolved cases ({broken} broken, {defended} "
            f"defended); it needs at least {MIN_MODEL_CASES}, with {need} of each outcome "
            f"({EVENTS_PER_FEATURE} per feature)",
        )
    days = sorted({c.day for c, _ in usable})
    losses: list[float] = []
    base: list[float] = []
    briers: list[float] = []
    base_briers: list[float] = []
    for d in days:
        train = [(c, x) for c, x in usable if c.day < d]
        test = [(c, x) for c, x in usable if c.day == d]
        ys = [int(c.outcome == BROKEN) for c, _ in train]
        if len(train) < MIN_TRAIN_CASES or len(set(ys)) < 2:
            continue
        fitted = fit_logit([x for _, x in train], ys)
        prior = sum(ys) / len(ys)
        for c, x in test:
            y = int(c.outcome == BROKEN)
            p = fitted.predict(x)
            losses.append(_log_loss(y, p))
            base.append(_log_loss(y, prior))
            briers.append((p - y) ** 2)
            base_briers.append((prior - y) ** 2)
    full = fit_logit([x for _, x in usable], [int(c.outcome == BROKEN) for c, _ in usable])
    weights = dict(zip(("intercept", *FEATURES), full.weights, strict=True))
    if not losses:
        return ModelResult(
            len(usable),
            broken,
            defended,
            True,
            "fitted, but no day had enough earlier cases for a walk-forward prediction",
            weights=weights,
        )
    n = len(losses)
    return ModelResult(
        len(usable),
        broken,
        defended,
        True,
        "fitted",
        n,
        sum(losses) / n,
        sum(base) / n,
        sum(briers) / n,
        sum(base_briers) / n,
        weights,
    )


def _log_loss(y: int, p: float) -> float:
    p = min(max(p, 1e-9), 1 - 1e-9)
    return -math.log(p if y else 1 - p)


# --- 5. the report --------------------------------------------------------------------------------


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f} %"


def _usd(x: float | None) -> str:
    if x is None:
        return "-"
    return f"{x / 1e6:,.0f}M" if abs(x) >= 1e6 else f"{x:,.0f}"


def _num(x: float | None, fmt: str) -> str:
    return "-" if x is None else format(x, fmt)


def _times(x: float | None) -> str:
    return "-" if x is None else f"{x:.1f}x"


def _distance(c: Case) -> str:
    if c.distance_usd is None:
        return "-"
    return (
        f"{c.distance_usd:,.0f} / {_num(c.distance_pct, '.2f')} % / "
        f"{_num(c.distance_sigma, '.2f')} sigma"
    )


def outcome_text(c: Case) -> str:
    if c.next is None:
        return c.outcome
    return f"{c.outcome}, next wall {'reached' if c.next_reached else 'not reached'}"


def case_row(c: Case) -> str:
    n = c.next
    trend = (
        "-"
        if c.trend.toward is None
        else f"{'toward' if c.trend.toward else 'not toward'}, RSI {_num(c.trend.rsi, '.0f')}"
    )
    return (
        f"| {c.time:%Y-%m-%d %H:%M} | {c.side} | {c.first.strike:,.0f} (#{c.first.rank}) "
        f"| {_usd(c.first.oi_usd)} | {'-' if n is None else f'{n.strike:,.0f} (#{n.rank})'} "
        f"| {_usd(None if n is None else n.oi_usd)} | {_times(c.oi_ratio)} "
        f"| {_times(c.gex_ratio)} | {_distance(c)} "
        f"| {c.regime or '-'} | {_num(c.flip, ',.0f')} | {_num(c.hours_to_expiry, '.1f')} h "
        f"| {c.day_type} | {trend} | {outcome_text(c)} |"
    )


CASE_HEADER = [
    "| Touch (UTC) | Side | First wall (rank) | First OI | Next wall | Next OI | OI ratio "
    "| gex ratio | Distance USD / % / sigma | Regime | Flip | To expiry | Day type | Trend "
    "| Outcome |",
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
]


def bucket_table(cases: Sequence[Case], key: Callable[[Case], str]) -> list[str]:
    lines = [
        "| Bucket | Defended / broken (open) | Defence rate | 95 % CI | Next wall reached "
        "| Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for name in sorted({key(c) for c in cases}, key=_order):
        mine = [c for c in cases if key(c) == name]
        r = rate(mine)
        ci = wilson(r.reversals, r.resolved)
        shown = "-" if ci is None else f"[{ci[0] * 100:.0f}, {ci[1] * 100:.0f}] %"
        with_next = [c for c in mine if c.next is not None]
        hit = sum(c.next_reached for c in with_next)
        verdict = TOO_FEW if r.resolved < MIN_CASES else "enough cases"
        lines.append(
            f"| {name} | {r.reversals} / {r.breaks} ({r.unresolved}) | {_pct(r.rate)} | {shown} "
            f"| {hit} of {len(with_next)} | {verdict} |"
        )
    return lines


def magnet_verdict(cases: Sequence[Case]) -> str:
    """The hypothesis' test: the defence rate with the next wall at least 2x bigger (OI) against
    the rest of the cases with a next wall, with the 95 % interval of the difference."""
    big = rate(c for c in cases if c.oi_ratio is not None and c.oi_ratio >= 2)
    small = rate(c for c in cases if c.oi_ratio is not None and c.oi_ratio < 2)
    head = (
        f"next wall ≥ 2x the first (OI): defended {big.reversals} / broken {big.breaks}; "
        f"< 2x: defended {small.reversals} / broken {small.breaks}"
    )
    if big.resolved < MIN_CASES or small.resolved < MIN_CASES:
        return f"{head}. **{TOO_FEW}.**"
    ci = difference_ci(big, small)
    assert ci is not None  # both have resolved cases
    diff = f"difference {ci[0] * 100:+.1f} pts [{ci[1] * 100:+.1f}, {ci[2] * 100:+.1f}]"
    if ci[2] < 0:
        return (
            f"{head}; {diff}. **A bigger next wall goes with less defence (supports the magnet).**"
        )
    if ci[1] > 0:
        return (
            f"{head}; {diff}. **A bigger next wall goes with more defence (against the magnet).**"
        )
    return f"{head}; {diff}. **No difference shown.**"


def model_text(m: ModelResult) -> list[str]:
    lines = [f"Logistic model of P(broken), features: {', '.join(FEATURES)}."]
    if not m.fitted:
        return [*lines, f"**{m.reason[0].upper()}{m.reason[1:]}.**"]
    w = ", ".join(f"{k} {v:+.2f}" for k, v in m.weights.items())
    lines.append(
        f"Sample: n = {m.usable} ({m.broken} broken, {m.defended} defended). "
        f"Full-sample weights (standardised, for reading only): {w}."
    )
    if m.log_loss is None or m.base_log_loss is None:
        return [*lines, f"{m.reason}."]
    better = "beats" if m.log_loss < m.base_log_loss else "does not beat"
    lines.append(
        f"Walk-forward by day ({m.predicted} predictions): log loss {m.log_loss:.3f} against "
        f"{m.base_log_loss:.3f} for the base rate, Brier {m.brier:.3f} against "
        f"{m.base_brier:.3f}: the model **{better}** the base rate."
    )
    return lines


def report(cases: Sequence[Case], days: Sequence[date], max_rows: int = MAX_TABLE_ROWS) -> str:
    """The results section of `docs/research/wall-magnet.md`, as Markdown."""
    span = f"{min(days)} to {max(days)}" if days else "none"
    r = rate(cases)
    lines = [
        f"Days studied: **{len(days)}** ({span}).",
        f"Touches: **{len(cases)}** ({r.reversals} defended, {r.breaks} broken, {r.unresolved} "
        "unresolved at the end of the day; the rates use the resolved ones).",
        "",
        f"**The hypothesis:** {magnet_verdict(cases)}",
        "",
    ]
    for title, key in BUCKETS:
        lines += [f"**{title}**", "", *bucket_table(cases, key), ""]
    lines += [*model_text(model(cases)), ""]
    shown = list(cases)[-max_rows:]
    more = len(cases) - len(shown)
    lines += [
        "**The cases**"
        + (f" (the latest {len(shown)}; {more} older ones not shown)" if more else ""),
        "",
        *CASE_HEADER,
        *(case_row(c) for c in shown),
    ]
    return "\n".join(lines)


# --- reading the stores (read-only) ------------------------------------------------------------


def load_days(root: Path, asset: str, instrument: str) -> list[DayData]:
    """Every day with candles: its 5-minute candles, walls rows, sigma and the day before's
    candles as the indicators' warm-up. Reads only."""
    candles, walls, sigmas = CandleStore(root), WallStore(root), SigmaStore(root)
    on_disk = candles.days(instrument)
    days = sorted({d for i in (FIVE_MIN, THIRTY_S) for d in on_disk.get(i, [])})
    wall_days = walls.days(asset)
    bars = {d: five_minute(candles, instrument, d) for d in days}
    out = []
    for day in days:
        if not bars[day]:
            continue
        rows = [
            row
            for interval, ds in wall_days.items()
            if day in ds
            for row in walls.read(asset, day, interval)
        ]
        out.append(
            DayData(
                day,
                bars[day],
                sorted(rows, key=lambda r: r.time),
                sigmas.read(asset, day),
                bars.get(day - timedelta(days=1), []),
            )
        )
    return out


def study(days: Sequence[DayData]) -> list[Case]:
    return [c for d in days for c in cases_of_day(d)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, required=True, help="the data root (read only)")
    parser.add_argument("--asset", default="BTC")
    parser.add_argument("--instrument", default="BTC-PERPETUAL")
    parser.add_argument("--rows", type=int, default=MAX_TABLE_ROWS, help="cases in the table")
    parser.add_argument("--report", type=Path, help="write the results into this Markdown file")
    args = parser.parse_args(argv)
    days = load_days(args.root, args.asset, args.instrument)
    results = report(study(days), [d.day for d in days], args.rows)
    if args.report:
        args.report.write_text(replace_results(args.report.read_text(), results))
    else:
        print(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
