"""What the playbook studies (#189, #190, #193, #194) share: loading, the walk-forward split, the
execution they assume, and their tables.

**Walk-forward:** the 30 s Binance spot export (2026-05-19 → 2026-12-19) is split as in the
defended-levels study: choose on the trades entered before 2026-10-20 (5 months), report the
chosen variant on the last 2 months once. The Deribit perpetual set (December, still downloading)
lies inside the out-of-sample months: it is a second look, never used to choose.

**Execution as today (the baseline every study keeps unless it is the thing tested):** the entry
a taker stop at the last 30 s close; steps 1-3 resting reduce-only limits, filled as makers only
when the price trades one tick through them (no queue penalty beyond that); stops, X5's signal,
the runner's exit and time exits taker plus one tick. Deribit BTC-PERPETUAL fees: taker 0.05 %,
maker 0.00 % (parameters). **R includes the round trip's taker fees** (risk = |entry - stop| +
2 x 0.05 % x entry), the shadow's `fees_in_r` convention, so a stop of a few bp cannot turn a
small loss into -10 R; the bp column is the same with or without it.
"""

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np

from agentic_daytrade_lab.research.harness import (
    Context,
    Costs,
    Result,
    context,
    summarize,
    summary_header,
    summary_row,
)
from agentic_daytrade_lab.research.playbook import Days, PlayTrade, make_days
from agentic_daytrade_lab.research.store import BINANCE_SPOT, Bars, ResearchStore

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
OOS_START = datetime(2026, 10, 20, tzinfo=UTC)
MIN_TRADES = 100
COSTS = Costs()
"""Taker 0.05 %, maker 0.00 %, one tick on stops and market fills, a trade-through by one tick."""


@dataclass(frozen=True)
class Data:
    bars: Bars
    ctx: Context
    days: Days
    source: str

    def coverage(self) -> str:
        if len(self.bars) == 0:
            return f"no {self.source} 30 s bars"
        a = datetime.fromtimestamp(int(self.bars.t[0]), tz=UTC)
        b = datetime.fromtimestamp(int(self.bars.t[-1]) + 30, tz=UTC)
        span = f"{a:%Y-%m-%d %H:%M} → {b:%Y-%m-%d %H:%M} UTC"
        return f"{len(self.bars):,} bars of 30 s ({self.source}), {span}"


def load(store: ResearchStore, source: str) -> Data:
    bars = store.load(source, THIRTY_S)
    dvol_t, dvol = store.load_dvol()
    ctx = context(bars, dvol_t, dvol)
    five_rv = store.load(BINANCE_SPOT, FIVE_MIN)  # two years: the realised sigma's history
    return Data(bars, ctx, make_days(bars, ctx, five_rv), source)


def before[T: Result](trades: Sequence[T], when: datetime = OOS_START) -> list[T]:
    return [t for t in trades if t.entry_time < when]


def after[T: Result](trades: Sequence[T], when: datetime = OOS_START) -> list[T]:
    return [t for t in trades if t.entry_time >= when]


def mean(xs: Sequence[float]) -> float:
    return statistics.fmean(xs) if xs else math.nan


def exp_bp(trades: Sequence[Result]) -> float:
    return mean([t.bp for t in trades])


def exp_r(trades: Sequence[Result]) -> float:
    return mean([t.r for t in trades])


def ci95(xs: Sequence[float]) -> tuple[float, float]:
    if len(xs) < 2:
        return (math.nan, math.nan)
    m, sd = statistics.fmean(xs), statistics.stdev(xs)
    h = 1.959964 * sd / math.sqrt(len(xs))
    return (m - h, m + h)


def table(rows: Sequence[tuple[str, Sequence[Result]]]) -> list[str]:
    return [*summary_header(), *(summary_row(name, summarize(ts)) for name, ts in rows)]


def ladder_header() -> list[str]:
    return [
        "| | n | step 1 / 2 / 3 / 4 / 5 filled | step 2 never | gross R per trade: all / runner "
        "| MFE given away [R] | exits at a stop |",
        "|---|---|---|---|---|---|---|",
    ]


def ladder_row(name: str, trades: Sequence[PlayTrade]) -> str:
    """How the exit ladder worked: the share of trades in which each step filled, how often step
    2 never did, the gross R per trade and the runner's part of it (step 5, its stop included),
    and MFE - the gross R kept."""
    if not trades:
        return f"| {name} | 0 | | | | | |"
    n = len(trades)
    filled = [sum(1 for t in trades if s in t.steps) / n * 100 for s in range(1, 6)]
    never2 = sum(1 for t in trades if 2 not in t.steps) / n * 100
    gross = mean([t.r_gross for t in trades])
    runner = mean([t.runner_r for t in trades])
    given = mean([t.mfe_r - t.r_gross for t in trades])
    stops = sum(1 for t in trades for f in t.fills if f.why == "stop") / n
    steps = " / ".join(f"{x:.0f}" for x in filled)
    return (
        f"| {name} | {n:,} | {steps} % | {never2:.0f} % | {gross:+.2f} / {runner:+.2f} "
        f"| {given:.2f} | {stops:.2f} per trade |"
    )


def by[T: Result](trades: Sequence[T], key: Callable[[T], str]) -> dict[str, list[T]]:
    out: dict[str, list[T]] = {}
    for t in trades:
        out.setdefault(key(t), []).append(t)
    return dict(sorted(out.items()))


def weekpart(t: Result) -> str:
    return "weekend" if t.entry_time.weekday() >= 5 else "weekday"


def fmt(x: float, digits: int = 2) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.{digits}f}"


def median(xs: Sequence[float]) -> float:
    return float(np.median(xs)) if len(xs) else math.nan
