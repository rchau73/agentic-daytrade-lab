"""#303: the retest of the anchored volume node with the 5-minute SMA 20, the flow decides.

**The owner, 26/12 (18:57-19:05 BRT, on the 5-minute chart):** "A pullback, possibly up to the
SMA 20 at the exit of the volume node. It would be a retest of the node confirming the fall."
"An important point is the flow. It is the king. If a lot of buying comes in out of nowhere, it
will break upward." And on the live case of 19:00-19:10 BRT: "I would have been stopped, but I
would sell again."

**The node** is the bot's own (`data/volume_profile.py`, #247), rebuilt **as of every 5-minute
close**: the anchor (`volume_profile.anchor`, the swing where the move started, from the 5/5
swings known by then and the wall ranges of the row repriced at that close), the profile of the
30 s candles from the anchor to the close (the same even spread per candle, built once per
5-minute candle on a 0.5 USD grid and rebinned: exactly `volume_profile.profile`'s bins; the
running sum moves on with the closes and is rebuilt only when the anchor changes), the value
area and the node nearest the entry range (`volume_profile.value_area`, `volume_profile.node`).
Nothing after a close is read for that close.

**The events** (pre-registered; every parameter below is fixed before the run):

- *the exit:* a 5-minute close outside its node (below: a fall, the trade a **sell**; above: a
  rise, a **buy**) after a close inside the previous close's node;
- *the leg:* the price must then trade at least `MIN_LEG_PCT` (0.10 %) beyond the edge (the
  node's edge as of the close before each candle) before a retest counts;
- *the retest:* the first 30 s bar after that which comes back within `TOUCH_PCT` (0.04 %, about
  two profile bins) of the edge, at most `MAX_WAIT` (24) 5-minute candles after the exit. The
  decision is that 30 s bar's close; the node, POC, value area, SMA 20, RSI 14 and volumes are
  those of the 5-minute close before the retest candle, the flow and the walls those of the
  decision;
- a leg ends without a retest when the price leaves the node's side at a close (the node moved
  under it), when a 5-minute candle is missing, or after `MAX_WAIT` candles (*no retest*).

**The POC** is the node's own: its bin with the most volume. It is the profile's POC when that
lies in the node (the owner's case); when the node nearest the range is not the POC's, its own
peak stands in (counted in the report). **R** runs from the edge to one bin beyond it.

**Outcomes** at 30, 60 and 120 minutes from the decision, on the 30 s bars after it:
*continued* (1R, or 2R, reached from the edge before a 5-minute close back past the POC),
*broke* (a 5-minute close past the POC first; in the same bar: broke) or neither.

**The bracket** gives each retest a result after costs: a taker entry at the decision bar's
close plus a tick, the target 2R from the edge (a maker exit, no fee), the stop checked before
the target in each bar (a tick of slippage, taker), else a taker exit at 120 minutes; the fees
of `playbook_replay`. **Three stops** with the same entry and target (the owner's live case):
one bin beyond the POC, one bin beyond the node's far edge, one bin beyond the value area's far
edge (none when that edge is not beyond the entry edge). Compared in bp of the price and in R of
the POC stop.

**The re-entry after the stop** (the owner: "I would have been stopped, but I would sell
again"): after the POC stop is touched, the first 5-minute candle (the stop's own candle
included, up to `REENTRY_WAIT` (6) candles on) whose close is back on the trade's side of the
POC and either beyond the SMA 20 (below it for a sell) or within `SMA_BAND_BP` of the node edge
or beyond it, with its own delta for the trade (sell aggression for a sell): a taker entry at
that close plus a tick, its stop a tick beyond the candle's extreme, its target 2R of that risk;
else out at 120 minutes. Deribit's days only (the delta needs the aggressor side).

**The flow's persistence** (the owner: a single candle of strong flow against that does not
continue on the next one "is a trap rather than a break"): the raw delta against the trade of
the retest's 5-minute candle (`STRONG_CANDLE`, 150K USD, the owner's live meter reads such
deltas) and of the next one: *strong, persists* (the next one still against), *strong, fades*
(the next one for the trade) or *not strong*. Known only at the next candle's close, so its
outcome is measured from that close: 1R from the edge before a 5-minute close past the POC, in
60 minutes.

**Features:** the SMA 20's distance from the edge in bp (positive: on the node's side); the
pullback's mean 5-minute volume (the candles after the leg's extreme up to the retest) vs the
median of the day before and vs the leg's (the exit candle to the extreme); the RSI 14; the flow
gate's net against the trade at the decision (`htf_confluence.gate_net`, the meter's scale,
Deribit's perpetual only) and the raw net against it over the retest candle's 30 s bars to the
decision; the gamma regime and the next ranked wall range in the trade's direction (distance in
bp, rank 1 = "a strong wall").

**Missing data stays missing.** A 5-minute candle with no volume or a flat OHLC (the recorder's
outage fillers, #294) is dropped, never filled: the indicators skip it, a leg across it ends,
and a swing whose window holds the gap is not a swing. 30 s bars with no volume are in no
profile. Both are counted in the report.

**Baselines:** every retest; and the move without a retest, the same outcomes from each exit's
own close (its edge, POC and R).

**Load:** the live bot runs on this machine; one process, and the study stops (exit 3) when the
1-minute load average passes 8 (checked each day).
"""

import bisect
import json
import math
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data import volume_profile as vp
from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet, Swing, SwingKind, indicator_set
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import weak_walls as ww
from agentic_daytrade_lab.research.htf_confluence import gate_net
from agentic_daytrade_lab.research.open_levels import TOO_FEW
from agentic_daytrade_lab.research.playbook_replay import RepricedWalls, Series
from agentic_daytrade_lab.research.stable_walls_study import TooBusy, check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, Floats, ResearchStore
from agentic_daytrade_lab.research.wall_magnet import wilson
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.playbook import ranked_walls

FIVE = timedelta(minutes=5)
BAR_S = 30
BARS_5M = 10
TICK = vp.TICK
PAD = 256
"""Spare grid cells on each side: more than one bin's cells at any price."""
MIN_LEG_PCT = 0.10
TOUCH_PCT = 0.04
SMA_BAND_BP = 10.0
MAX_WAIT = 24
REENTRY_WAIT = 6
HORIZONS = (30, 60, 120)
MAIN_H = 60
MAX_H = max(HORIZONS)
DAY_CANDLES = 288
TAKER_FEE = 0.0005
AGAINST = 150_000.0
STRONG_AGAINST = 250_000.0
WITH = 100_000.0
STRONG_CANDLE = 150_000.0
BREAK_RULE = 0.60
EDGE_PP = 0.10
MIN_CASES = 30
BOOT = 2000
SEED = 303
LOAD = ww.MINUTE_LOAD  # 8
OOS_FROM = ps.OOS_FROM
SIDECAR = "node-retest.json"
MARKS = ("<!-- node-retest:start -->", "<!-- node-retest:end -->")

FLOW_UNKNOWN = "flow unknown"
FLOW_BUCKETS = (
    "with the trade (≥ 100K for it)",
    "neutral",
    "150-250K against",
    "≥ 250K against",
)
PERSISTS, FADES, NOT_STRONG = (
    "strong against, persists on the next candle",
    "strong against, fades on the next candle (a trap?)",
    "not strong against",
)
STOPS = ("POC", "node far edge", "value area far edge")
EXITS = (
    "2R target (the bracket)",
    "averages: the first close beyond the EMA 9 or the SMA 20",
    "averages: the first close beyond both",
)
AVG_MAX_H = 240
"""The averages' exit holds at most this many minutes, then exits at the close."""
GROWING_FALLING, GROWING_RISING, NOT_GROWING = (
    "bodies growing for the trade on falling volume",
    "bodies growing for the trade on rising volume",
    "bodies not growing for the trade",
)

WallsAt = Callable[[int, datetime, float], WallRow | None]
"""The walls row known at a 30 s bar's close: (bar index, its close time, its close price)."""


def flow_bucket(against: float | None) -> str:
    if against is None or not math.isfinite(against):
        return FLOW_UNKNOWN
    if against <= -WITH:
        return FLOW_BUCKETS[0]
    if against < AGAINST:
        return FLOW_BUCKETS[1]
    if against < STRONG_AGAINST:
        return FLOW_BUCKETS[2]
    return FLOW_BUCKETS[3]


def persistence(first: float | None, second: float | None) -> str | None:
    """The retest candle's delta against the trade and the next candle's (raw USD)."""
    if first is None or second is None:
        return None
    if first < STRONG_CANDLE:
        return NOT_STRONG
    return PERSISTS if second > 0 else FADES


def sign(direction: Direction) -> float:
    return 1.0 if direction == "buy" else -1.0


def to_time(t: int) -> datetime:
    return datetime.fromtimestamp(t, tz=UTC)


# --------------------------------------------------------------------------- the market


@dataclass(frozen=True)
class Market:
    """30 s bars as arrays (buy and sell are halves of the volume where the bar has no aggressor
    side) and the clean 5-minute candles with each one's last 30 s bar."""

    t: np.ndarray
    o: Floats
    h: Floats
    low: Floats
    c: Floats
    v: Floats
    buy: Floats
    sell: Floats
    aggressor: np.ndarray
    c5: list[Candle]
    last: list[int]
    five_close: np.ndarray
    """Per 30 s bar: it closes a clean 5-minute candle."""

    @staticmethod
    def of(series: Series) -> "Market":
        """The market of a replay series, the filler 5-minute candles dropped."""
        b = series.bars
        agg = series.aggressor
        buy = np.where(agg, np.nan_to_num(b.buy), b.v / 2)
        sell = np.where(agg, np.nan_to_num(b.sell), b.v / 2)
        c5: list[Candle] = []
        last: list[int] = []
        for c, k in zip(series.c5, series.five_last, strict=True):
            if not is_filler(c):
                c5.append(c)
                last.append(k)
        closes = np.zeros(len(b), dtype=bool)
        closes[np.asarray(last, dtype=np.int64)] = True
        return Market(b.t, b.o, b.h, b.low, b.c, b.v, buy, sell, agg, c5, last, closes)

    def delta_against(self, i: int, direction: Direction) -> float | None:
        """Clean 5-minute candle i's raw delta against the trade (None: no aggressor side)."""
        k = self.last[i]
        a = k - BARS_5M + 1
        if not bool(np.all(self.aggressor[a : k + 1])):
            return None
        return float(-sign(direction) * np.sum(self.buy[a : k + 1] - self.sell[a : k + 1]))


def is_filler(c: Candle) -> bool:
    """No volume, or a flat OHLC: an outage's filler (#294), missing rather than a candle."""
    return c.volume <= 0 or c.open == c.high == c.low == c.close


# --------------------------------------------------------------------------- the profile


def candle_cells(
    low: Floats, high: Floats, buy: Floats, sell: Floats, tick: float = TICK
) -> tuple[int, Floats, Floats]:
    """30 s bars (with volume) spread on a grid of `tick` cells as `volume_profile.profile`
    spreads a candle across its bins: the first cell (floor(price / tick)) and the buy and sell
    volume per cell."""
    if len(low) == 0:
        return 0, np.zeros(0), np.zeros(0)
    lo = np.floor(low / tick).astype(np.int64)
    hi = np.floor(high / tick).astype(np.int64)
    first = int(lo.min())
    size = int(hi.max()) - first + 1
    b = np.zeros(size)
    s = np.zeros(size)
    for i in range(len(low)):
        idx = np.arange(lo[i], hi[i] + 1)
        span = float(high[i] - low[i])
        if span <= 0:
            share = np.ones(len(idx))
        else:
            top = np.minimum(high[i], (idx + 1) * tick)
            bottom = np.maximum(low[i], idx * tick)
            share = np.clip(top - bottom, 0.0, None) / span
        b[idx - first] += buy[i] * share
        s[idx - first] += sell[i] * share
    return first, b, s


@dataclass(frozen=True)
class Grid:
    """Each clean 5-minute candle's volume per 0.5 USD cell, built once (the per-candle cache)."""

    base: int
    """The absolute cell (floor(price / tick)) of array index 0."""
    size: int
    first: list[int]
    """Per candle: its first cell, relative to `base` (-1: no volume)."""
    buy: list[Floats]
    sell: list[Floats]

    @staticmethod
    def of(m: Market) -> "Grid":
        cells: list[tuple[int, Floats, Floats]] = []
        for k in m.last:
            a, b = k - BARS_5M + 1, k + 1
            use = m.v[a:b] > 0
            cells.append(
                candle_cells(m.low[a:b][use], m.h[a:b][use], m.buy[a:b][use], m.sell[a:b][use])
            )
        full = [c for c in cells if len(c[1])]
        if not full:
            return Grid(0, 0, [-1] * len(cells), [c[1] for c in cells], [c[2] for c in cells])
        base = min(c[0] for c in full) - PAD
        size = max(c[0] + len(c[1]) for c in full) - base + PAD
        first = [c[0] - base if len(c[1]) else -1 for c in cells]
        return Grid(base, size, first, [c[1] for c in cells], [c[2] for c in cells])


class Running:
    """The profile from one candle to the last added: candles are added as the closes move on;
    rebuilt only when its first candle (the anchor) changes."""

    def __init__(self, grid: Grid) -> None:
        self.grid = grid
        self.buy = np.zeros(grid.size)
        self.sell = np.zeros(grid.size)
        self.i0 = -1
        self.j = -1
        self.a: int | None = None
        self.b: int | None = None

    def _add(self, i: int) -> None:
        g = self.grid
        f = g.first[i]
        if f < 0:
            return
        n = len(g.buy[i])
        self.buy[f : f + n] += g.buy[i]
        self.sell[f : f + n] += g.sell[i]
        self.a = f if self.a is None else min(self.a, f)
        self.b = f + n - 1 if self.b is None else max(self.b, f + n - 1)

    def to(self, i0: int, j: int) -> None:
        """Candles i0..j (inclusive)."""
        if i0 != self.i0 or j < self.j:
            if self.a is not None and self.b is not None:
                self.buy[self.a : self.b + 1] = 0.0
                self.sell[self.a : self.b + 1] = 0.0
            self.a = self.b = None
            self.i0, self.j = i0, i0 - 1
        for i in range(self.j + 1, j + 1):
            self._add(i)
        self.j = j

    def profile(self, width: float, start: datetime, end: datetime) -> vp.Profile:
        """The bins of `width` (a whole number of ticks), as `volume_profile.profile`."""
        if self.a is None or self.b is None:
            return vp.Profile(start, start, width, ())
        n = round(width / TICK)
        base = self.grid.base
        fb = (base + self.a) // n
        lb = (base + self.b) // n
        lo, hi = fb * n - base, (lb + 1) * n - base
        sb = self.buy[lo:hi].reshape(-1, n).sum(axis=1)
        ss = self.sell[lo:hi].reshape(-1, n).sum(axis=1)
        bins = tuple(
            vp.Bin((fb + k) * width, (fb + k + 1) * width, float(sb[k]), float(ss[k]))
            for k in range(len(sb))
        )
        return vp.Profile(start, end, width, bins)


# --------------------------------------------------------------------------- the node per close


@dataclass(frozen=True)
class NodeAt:
    """The anchored profile as of one 5-minute close."""

    close: float
    anchor: vp.Anchor
    poc: float | None
    """The node's own POC: its bin with the most volume (the profile's POC when inside it)."""
    value_area: tuple[float, float] | None
    node: tuple[float, float] | None
    width: float
    global_poc: float | None = None
    """The profile's POC, wherever it is."""

    @property
    def position(self) -> vp.Position | None:
        return vp.position(self.close, self.node)


def broken_at(c5: Sequence[Candle], swing: Swing, pivot: int) -> datetime | None:
    """The close of the first candle after the pivot that traded beyond the swing (no longer
    the move's top or bottom), within the anchor's history; None: not by then."""
    limit = swing.time + vp.HISTORY + FIVE
    high = swing.kind == SwingKind.HIGH
    for c in c5[pivot + 1 :]:
        if c.start > limit:
            return None
        if (c.high > swing.price) if high else (c.low < swing.price):
            return c.end
    return None


def node_poc(p: vp.Profile, band: tuple[float, float] | None) -> float | None:
    """The middle of the node's bin with the most volume (the lowest of equal ones)."""
    if band is None:
        return None
    inside = [b for b in p.bins if b.low >= band[0] - 1e-9 and b.high <= band[1] + 1e-9]
    if not inside:
        return None
    best = max(inside, key=lambda b: (b.volume, -b.low))
    return best.mid


def node_states(
    m: Market,
    swings: Sequence[Swing],
    walls: WallsAt,
    j_from: int,
    j_to: int,
    on_day: Callable[[], None] = lambda: None,
) -> list[NodeAt | None]:
    """The anchored node as of each clean 5-minute close j_from..j_to-1 (None elsewhere, and
    where no walls row was known: the anchor needs the wall ranges). The swings passed to
    `volume_profile.anchor` are pre-filtered to those it could pick (known, in its 2-day window,
    not yet traded through): the same anchor, without rescanning history per close."""
    c5 = m.c5
    starts = [c.start for c in c5]
    index = {c.start: i for i, c in enumerate(c5)}
    live = [(s, broken_at(c5, s, index[s.time])) for s in swings if s.time in index]
    run = Running(Grid.of(m))
    out: list[NodeAt | None] = [None] * len(c5)
    day: date | None = None
    for j in range(max(j_from, 0), min(j_to, len(c5))):
        c = c5[j]
        if c.start.date() != day:
            day = c.start.date()
            on_day()
        now = c.end
        row = walls(m.last[j], now, c.close)
        if row is None:
            continue
        lo = bisect.bisect_left(starts, now - vp.HISTORY)
        window = c5[lo : j + 1]
        first = window[0].start
        found = [
            s
            for s, broken in live
            if s.time >= first and s.known_at <= now and (broken is None or broken > now)
        ]
        at = vp.anchor(window, found, row, now)
        i0 = bisect.bisect_left(starts, at.time)
        if i0 > j:
            continue
        run.to(i0, j)
        width = vp.bin_width(c.close)
        p = run.profile(width, at.time, now)
        near = vp.entry_range(row, c.close)
        band = vp.node(p, near)
        out[j] = NodeAt(c.close, at, node_poc(p, band), vp.value_area(p), band, width, vp.poc(p))
    return out


# --------------------------------------------------------------------------- the outcomes


@dataclass(frozen=True)
class Outcome:
    """Seconds from the decision to the first 1R, 2R, 5-minute close past the POC and touch of
    the POC stop (None: not within `MAX_H`)."""

    t1: float | None
    t2: float | None
    broke: float | None
    stop: float | None

    def result(self, horizon_min: int, target: int = 1) -> str:
        """continued (the target first), broke (a close past the POC first or in the same bar)
        or open, within the horizon."""
        h = horizon_min * 60
        tx = self.t1 if target == 1 else self.t2
        tb = self.broke
        if tb is not None and tb <= h and (tx is None or tb <= tx):
            return "broke"
        if tx is not None and tx <= h:
            return "continued"
        return "open"


def _first(mask: np.ndarray, times: np.ndarray) -> float | None:
    if not mask.any():
        return None
    return float(times[int(np.argmax(mask))])


def _end(m: Market, k: int) -> int:
    """The first bar past `MAX_H` minutes after bar k's close."""
    t0 = int(m.t[k]) + BAR_S
    return int(np.searchsorted(m.t, t0 + MAX_H * 60 - BAR_S, side="right"))


def outcome(
    m: Market, k: int, direction: Direction, edge: float, poc: float, stop: float
) -> Outcome:
    """The path after the close of 30 s bar k: targets and the stop from bar k+1 (bar k's own
    range came before the decision), 5-minute closes past the POC from bar k's own close."""
    d = sign(direction)
    r = abs(stop - edge)
    t0 = int(m.t[k]) + BAR_S
    sl = slice(k, max(_end(m, k), k + 1))
    times = (m.t[sl] + BAR_S - t0).astype(np.float64)
    hi, lo, cl, five = m.h[sl], m.low[sl], m.c[sl], m.five_close[sl]
    after = np.arange(len(times)) > 0
    t1, t2 = edge + d * r, edge + 2 * d * r
    if d > 0:
        hit1, hit2, hit_stop, past = hi >= t1, hi >= t2, lo <= stop, cl < poc
    else:
        hit1, hit2, hit_stop, past = lo <= t1, lo <= t2, hi >= stop, cl > poc
    return Outcome(
        _first(hit1 & after, times),
        _first(hit2 & after, times),
        _first(past & five, times),
        _first(hit_stop & after, times),
    )


@dataclass(frozen=True)
class Trade:
    """A bracket's result after costs."""

    r: float
    """In R of its own risk (entry to stop)."""
    bp: float
    """In bp of the entry."""
    exit: str
    """target, stop or time."""
    stop_bar: int | None
    """The bar whose range reached the stop."""


def bracket(
    m: Market,
    k: int,
    direction: Direction,
    stop: float,
    target: float,
    fee: float = TAKER_FEE,
) -> Trade | None:
    """A taker entry at bar k's close plus a tick; the stop (a tick of slippage, taker) checked
    before the target (maker) in each bar from k+1; else a taker exit at the close `MAX_H`
    minutes on. None when the close is already past the stop or the target."""
    d = sign(direction)
    entry = float(m.c[k]) + d * TICK
    risk = d * (entry - stop)
    if risk <= 0 or d * (target - entry) <= 0:
        return None
    end = _end(m, k)
    if end - 1 <= k:
        return None
    exit_price, taker, kind, at = float(m.c[end - 1]) - d * TICK, True, "time", None
    for i in range(k + 1, end):
        if (m.low[i] <= stop) if d > 0 else (m.h[i] >= stop):
            exit_price, kind, at = stop - d * TICK, "stop", i
            break
        if (m.h[i] >= target) if d > 0 else (m.low[i] <= target):
            exit_price, taker, kind = target, False, "target"
            break
    pnl = d * (exit_price - entry) - fee * entry - (fee * exit_price if taker else 0.0)
    return Trade(pnl / risk, pnl / entry * 1e4, kind, at)


# --------------------------------------------------------------------------- the events


@dataclass(frozen=True)
class Reentry:
    """The re-entry on the rejection after the POC stop."""

    time: datetime
    waited: int
    """5-minute candles from the stop's candle (0: the stop's own candle)."""
    trade: Trade | None
    """Its stop beyond the candle's extreme, its target 2R."""
    averages: Trade | None = None
    """The same entry and stop, out at the first close back beyond the EMA 9 or the SMA 20."""


@dataclass(frozen=True)
class Retest:
    time: datetime
    """The decision: the close of the 30 s bar that came back to the edge."""
    direction: Direction
    edge: float
    poc: float
    stop: float
    width: float
    sma_bp: float | None
    rsi: float | None
    pb_vs_median: float | None
    pb_vs_leg: float | None
    leg_bp: float
    against: float | None
    raw_against: float | None
    regime: str | None
    wall_bp: float | None
    wall_strong: bool | None
    outcome: Outcome
    trades: dict[str, Trade | None]
    """The bracket per stop placement (`STOPS`), the same entry and target."""
    persistence: str | None
    strength: str | None
    """The retest candle and the next one: bodies growing on falling or rising volume."""
    after_next: Outcome | None
    """The outcome from the next candle's close (when the persistence and strength are known)."""
    exits: dict[str, Trade | None]
    """The POC stop with the 2R target vs the averages as the exit (`EXITS`)."""
    reentry: Reentry | None
    poc_is_global: bool = True
    """The node's POC is the profile's (else the node's own peak stands in)."""

    @property
    def day(self) -> date:
        return self.time.date()

    @property
    def oos(self) -> bool:
        return self.day >= OOS_FROM

    @property
    def sma_near(self) -> bool | None:
        return None if self.sma_bp is None else abs(self.sma_bp) <= SMA_BAND_BP

    @property
    def flow(self) -> str:
        return flow_bucket(self.against)

    @property
    def low_volume(self) -> bool | None:
        return None if self.pb_vs_median is None else self.pb_vs_median < 1.0

    @property
    def r(self) -> float | None:
        t = self.trades.get(STOPS[0])
        return None if t is None else t.r


@dataclass(frozen=True)
class Leg:
    exit_time: datetime
    direction: Direction
    end: str
    """retest, no retest, node moved, gap, no node POC."""
    outcome: Outcome | None
    """The move from the exit's own close (the baseline without a retest)."""
    retest: Retest | None

    @property
    def day(self) -> date:
        return self.exit_time.date()

    @property
    def oos(self) -> bool:
        return self.day >= OOS_FROM


RETEST, NO_RETEST, MOVED, GAP, NO_POC = (
    "retest",
    "no retest",
    "node moved",
    "gap",
    "no node POC",
)


def stop_of(state: NodeAt, direction: Direction) -> float | None:
    """One bin beyond the POC, when the POC is inside the node; else None."""
    if state.poc is None or state.node is None:
        return None
    if not state.node[0] <= state.poc <= state.node[1]:
        return None
    return state.poc - sign(direction) * state.width


def edge_of(state: NodeAt, direction: Direction) -> float:
    assert state.node is not None
    return state.node[1] if direction == "buy" else state.node[0]


def stops(state: NodeAt, direction: Direction, edge: float) -> dict[str, float | None]:
    """One bin beyond the POC, the node's far edge and the value area's far edge; None where
    that level is not beyond the entry edge."""
    d = sign(direction)
    w = state.width
    far = None
    if state.node is not None:
        far = state.node[0] if direction == "buy" else state.node[1]
    va = state.value_area
    va_far = None if va is None else (va[0] if direction == "buy" else va[1])
    out: dict[str, float | None] = {}
    for name, level in zip(STOPS, (state.poc, far, va_far), strict=True):
        ok = level is not None and d * (edge - level) > 0
        out[name] = level - d * w if ok and level is not None else None
    return out


def next_wall(row: WallRow | None, edge: float, direction: Direction) -> tuple[float, bool] | None:
    """The nearest ranked wall range wholly beyond the edge in the trade's direction: its
    distance in bp and whether it is a rank 1 wall."""
    if row is None:
        return None
    found: list[tuple[float, bool]] = []
    for side in ("call", "put"):
        for w in ranked_walls(row, side):
            if direction == "sell" and w.high < edge:
                found.append(((edge - w.high) / edge * 1e4, w.rank == 1))
            elif direction == "buy" and w.low > edge:
                found.append(((w.low - edge) / edge * 1e4, w.rank == 1))
    return min(found) if found else None


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def features(
    m: Market,
    j_exit: int,
    mi: int,
    k: int,
    direction: Direction,
    edge: float,
    sma: Sequence[float | None],
    rsi: Sequence[float | None],
    walls: WallsAt,
) -> dict[str, Any]:
    """What was known at the retest's decision (bar k, in 5-minute candle mi)."""
    c5 = m.c5
    d = sign(direction)
    leg = c5[j_exit:mi]
    x = max(range(len(leg)), key=lambda i: leg[i].high if d > 0 else -leg[i].low)
    leg_vol = _mean([c.volume for c in leg[: x + 1]])
    pb_vol = _mean([c.volume for c in leg[x + 1 :]])
    before = [c.volume for c in c5[max(0, j_exit - DAY_CANDLES) : j_exit]]
    median = statistics.median(before) if before else None
    extreme = leg[x].high if d > 0 else leg[x].low
    s = sma[mi - 1]
    move: Direction = "sell" if direction == "buy" else "buy"
    against = gate_net(m.t, m.buy, m.sell, m.aggressor, k, move)
    a = m.last[mi] - BARS_5M + 1
    raw = None
    if bool(np.all(m.aggressor[a : k + 1])):
        raw = float(-d * np.sum(m.buy[a : k + 1] - m.sell[a : k + 1]))
    row = walls(k, to_time(int(m.t[k]) + BAR_S), float(m.c[k]))
    wall = next_wall(row, edge, direction)
    return {
        "sma_bp": None if s is None else -d * (s - edge) / edge * 1e4,
        "rsi": rsi[mi - 1],
        "pb_vs_median": None if pb_vol is None or not median else pb_vol / median,
        "pb_vs_leg": None if pb_vol is None or not leg_vol else pb_vol / leg_vol,
        "leg_bp": d * (extreme - edge) / edge * 1e4,
        "against": against,
        "raw_against": raw,
        "regime": None if row is None else row.regime,
        "wall_bp": None if wall is None else wall[0],
        "wall_strong": None if wall is None else wall[1],
    }


def candle_of(m: Market, k: int) -> int | None:
    """The clean 5-minute candle holding 30 s bar k (None: a dropped one)."""
    i = bisect.bisect_left(m.last, k)
    if i < len(m.last) and m.last[i] - BARS_5M < k <= m.last[i]:
        return i
    return None


def reentry(
    m: Market,
    stop_bar: int,
    direction: Direction,
    edge: float,
    poc: float,
    ind: IndicatorSet,
) -> Reentry | None:
    """The first rejection candle from the stop's own candle (`REENTRY_WAIT` more at most): its
    close back on the trade's side of the POC and beyond the SMA 20 or within `SMA_BAND_BP` of
    the edge (or beyond it), with its delta for the trade; the entry at its close."""
    i0 = candle_of(m, stop_bar)
    if i0 is None:
        return None
    d = sign(direction)
    band = edge * (1 - d * SMA_BAND_BP / 1e4)
    for i in range(i0, min(i0 + REENTRY_WAIT + 1, len(m.c5))):
        if i > i0 and m.c5[i - 1].end != m.c5[i].start:
            return None
        c = m.c5[i]
        s = ind.sma20[i]
        back = d * (c.close - poc) > 0
        beyond_sma = s is not None and d * (c.close - s) > 0
        at_edge = d * (c.close - band) >= 0
        delta = m.delta_against(i, direction)
        if back and (beyond_sma or at_edge) and delta is not None and delta < 0:
            k = m.last[i]
            extreme = c.low if d > 0 else c.high
            stop = extreme - d * TICK
            entry = float(m.c[k]) + d * TICK
            target = entry + 2 * (entry - stop)
            return Reentry(
                c.end,
                i - i0,
                bracket(m, k, direction, stop, target),
                averages_exit(m, k, direction, stop, ind, both=False),
            )
    return None


def body_volume(first: Candle, second: Candle, direction: Direction) -> str:
    """Two 5-minute candles: both bodies for the trade and the second larger (growing), on
    falling or rising volume (the owner, 26/12 19:15 BRT)."""
    d = sign(direction)
    b1, b2 = d * (first.close - first.open), d * (second.close - second.open)
    if not (b1 > 0 and b2 > b1):
        return NOT_GROWING
    return GROWING_FALLING if second.volume < first.volume else GROWING_RISING


def averages_exit(
    m: Market,
    k: int,
    direction: Direction,
    stop: float,
    ind: IndicatorSet,
    both: bool,
    fee: float = TAKER_FEE,
) -> Trade | None:
    """The averages as resistance: a taker entry at bar k's close plus a tick, the POC stop
    (taker, a tick of slippage) and the exit at the first 5-minute close back beyond the EMA 9
    or the SMA 20 (`both`: beyond both), a taker at that close less a tick; else out after
    `AVG_MAX_H` minutes."""
    d = sign(direction)
    entry = float(m.c[k]) + d * TICK
    risk = d * (entry - stop)
    if risk <= 0:
        return None
    t0 = int(m.t[k]) + BAR_S
    end = int(np.searchsorted(m.t, t0 + AVG_MAX_H * 60 - BAR_S, side="right"))
    if end - 1 <= k:
        return None
    exit_price, kind, at = float(m.c[end - 1]) - d * TICK, "time", None
    for i in range(k + 1, end):
        if (m.low[i] <= stop) if d > 0 else (m.h[i] >= stop):
            exit_price, kind, at = stop - d * TICK, "stop", i
            break
        if not m.five_close[i]:
            continue
        ci = candle_of(m, i)
        if ci is None:
            continue
        close = float(m.c[i])
        levels = [x for x in (ind.ema9[ci], ind.sma20[ci]) if x is not None]
        if not levels:
            continue
        beyond = [d * (close - x) < 0 for x in levels]
        if all(beyond) if both else any(beyond):
            exit_price, kind = close - d * TICK, "averages"
            break
    pnl = d * (exit_price - entry) - fee * entry - fee * exit_price
    return Trade(pnl / risk, pnl / entry * 1e4, kind, at)


def legs(
    m: Market, states: Sequence[NodeAt | None], walls: WallsAt, j_from: int, j_to: int
) -> list[Leg]:
    """Every exit from the node at a close j_from..j_to-1 and how its leg ended."""
    ind = indicator_set(m.c5)
    out: list[Leg] = []
    for j in range(max(j_from, 1), min(j_to, len(m.c5))):
        st, prev = states[j], states[j - 1]
        if (
            st is None
            or prev is None
            or m.c5[j - 1].end != m.c5[j].start
            or prev.position != "inside"
            or st.position not in ("above", "below")
        ):
            continue
        direction: Direction = "buy" if st.position == "above" else "sell"
        out.append(follow(m, states, walls, j, direction, ind))
    return out


def follow(
    m: Market,
    states: Sequence[NodeAt | None],
    walls: WallsAt,
    j: int,
    direction: Direction,
    ind: IndicatorSet,
) -> Leg:
    """The leg after the exit at close j: confirmed `MIN_LEG_PCT` beyond the edge, then the
    first 30 s bar back within `TOUCH_PCT` of it."""
    st = states[j]
    assert st is not None
    d = sign(direction)
    base: Outcome | None = None
    s0 = stop_of(st, direction)
    if s0 is not None and st.poc is not None:
        base = outcome(m, m.last[j], direction, edge_of(st, direction), st.poc, s0)
    when = m.c5[j].end
    confirmed = False
    for mi in range(j + 1, min(j + 1 + MAX_WAIT, len(m.c5))):
        if m.c5[mi - 1].end != m.c5[mi].start:
            return Leg(when, direction, GAP, base, None)
        prev = states[mi - 1]
        if prev is None or prev.node is None or prev.position != st.position:
            return Leg(when, direction, MOVED, base, None)
        edge = edge_of(prev, direction)
        far = edge * (1 + d * MIN_LEG_PCT / 100)
        near = edge * (1 + d * TOUCH_PCT / 100)
        for k in range(m.last[mi] - BARS_5M + 1, m.last[mi] + 1):
            if m.v[k] <= 0:
                continue
            if not confirmed:
                confirmed = bool(m.h[k] >= far) if d > 0 else bool(m.low[k] <= far)
                continue
            touched = bool(m.low[k] <= near) if d > 0 else bool(m.h[k] >= near)
            if not touched:
                continue
            stop = stop_of(prev, direction)
            if stop is None or prev.poc is None:
                return Leg(when, direction, NO_POC, base, None)
            return Leg(
                when,
                direction,
                RETEST,
                base,
                retest(m, j, mi, k, direction, prev, edge, stop, ind, walls),
            )
    return Leg(when, direction, NO_RETEST, base, None)


def retest(
    m: Market,
    j: int,
    mi: int,
    k: int,
    direction: Direction,
    prev: NodeAt,
    edge: float,
    stop: float,
    ind: IndicatorSet,
    walls: WallsAt,
) -> Retest:
    """The retest at bar k (candle mi) of the leg out at close j, with the node `prev`."""
    assert prev.poc is not None
    d = sign(direction)
    target = edge + 2 * d * abs(stop - edge)
    trades = {
        name: None if level is None else bracket(m, k, direction, level, target)
        for name, level in stops(prev, direction, edge).items()
    }
    first = m.delta_against(mi, direction)
    nxt = (
        m.delta_against(mi + 1, direction)
        if mi + 1 < len(m.c5) and m.c5[mi].end == m.c5[mi + 1].start
        else None
    )
    kind = persistence(first, nxt)
    has_next = nxt is not None or (mi + 1 < len(m.c5) and m.c5[mi].end == m.c5[mi + 1].start)
    after = outcome(m, m.last[mi + 1], direction, edge, prev.poc, stop) if has_next else None
    strength = body_volume(m.c5[mi], m.c5[mi + 1], direction) if has_next else None
    poc_trade = trades[STOPS[0]]
    again = None
    if poc_trade is not None and poc_trade.stop_bar is not None:
        again = reentry(m, poc_trade.stop_bar, direction, edge, prev.poc, ind)
    exits = {
        EXITS[0]: poc_trade,
        EXITS[1]: averages_exit(m, k, direction, stop, ind, both=False),
        EXITS[2]: averages_exit(m, k, direction, stop, ind, both=True),
    }
    return Retest(
        time=to_time(int(m.t[k]) + BAR_S),
        direction=direction,
        edge=edge,
        poc=prev.poc,
        stop=stop,
        width=prev.width,
        outcome=outcome(m, k, direction, edge, prev.poc, stop),
        trades=trades,
        persistence=kind,
        strength=strength,
        after_next=after,
        reentry=again,
        exits=exits,
        poc_is_global=prev.global_poc is None or abs(prev.global_poc - prev.poc) < 1e-9,
        **features(m, j, mi, k, direction, edge, ind.sma20, ind.rsi14, walls),
    )


# --------------------------------------------------------------------------- the numbers


def too_few(n: int) -> str:
    return f", {TOO_FEW}" if n < MIN_CASES else ""


def share(xs: Sequence[bool]) -> str:
    n = len(xs)
    if not n:
        return "-"
    k = sum(xs)
    ci = wilson(k, n)
    assert ci is not None
    lo, hi = max(0.0, ci[0]) * 100, min(1.0, ci[1]) * 100
    return f"{k / n * 100:.0f} % [{lo:.0f}, {hi:.0f}] (n = {n}{too_few(n)})"


def share_json(xs: Sequence[bool]) -> dict[str, Any]:
    n, k = len(xs), sum(xs)
    ci = wilson(k, n)
    return {"n": n, "k": k, "share": k / n if n else None, "ci95": list(ci) if ci else None}


def mean_text(xs: Sequence[float], unit: str = " R", digits: int = 2) -> str:
    n = len(xs)
    if not n:
        return "-"
    lo, hi = ps.ci95(xs)
    ci = "" if math.isnan(lo) else f" [{lo:+.{digits}f}, {hi:+.{digits}f}]"
    return f"{statistics.fmean(xs):+.{digits}f}{unit}{ci} (n = {n}{too_few(n)})"


def mean_json(xs: Sequence[float]) -> dict[str, Any]:
    if not xs:
        return {"n": 0, "mean": None, "ci95": None}
    lo, hi = ps.ci95(xs)
    return {
        "n": len(xs),
        "mean": statistics.fmean(xs),
        "ci95": None if math.isnan(lo) else [lo, hi],
    }


Pick = Callable[[Retest], bool]
Flag = Callable[[Any], bool | None]


def continued(e: Retest | Leg, h: int = MAIN_H, target: int = 1) -> bool | None:
    o = e.outcome
    return None if o is None else o.result(h, target) == "continued"


def broke(e: Retest | Leg, h: int = MAIN_H) -> bool | None:
    o = e.outcome
    return None if o is None else o.result(h) == "broke"


def flags(evs: Iterable[Any], f: Flag) -> list[bool]:
    return [x for e in evs if (x := f(e)) is not None]


def dated(evs: Iterable[Any], f: Flag) -> list[tuple[date, bool]]:
    return [(e.day, x) for e in evs if (x := f(e)) is not None]


@dataclass(frozen=True)
class Diff:
    n_a: int
    n_b: int
    diff: float | None
    low: float | None
    high: float | None
    boot: tuple[float, float] | None

    @property
    def enough(self) -> bool:
        return self.n_a >= MIN_CASES and self.n_b >= MIN_CASES

    def text(self) -> str:
        if self.diff is None or self.low is None or self.high is None:
            return f"n = {self.n_a} vs {self.n_b}: -"
        boot = ""
        if self.boot is not None:
            boot = f"; by day {self.boot[0] * 100:+.1f}, {self.boot[1] * 100:+.1f}"
        return (
            f"{self.diff * 100:+.1f} pp [{self.low * 100:+.1f}, {self.high * 100:+.1f}{boot}]"
            f" (n = {self.n_a} vs {self.n_b}{too_few(min(self.n_a, self.n_b))})"
        )

    def json(self) -> dict[str, Any]:
        return {
            "n_a": self.n_a,
            "n_b": self.n_b,
            "diff": self.diff,
            "ci95": None if self.low is None else [self.low, self.high],
            "ci95_by_day": None if self.boot is None else list(self.boot),
        }


def diff_shares(
    a: Sequence[tuple[date, bool]],
    b: Sequence[tuple[date, bool]],
    nested: bool = False,
    seed: int = SEED,
) -> Diff:
    """share(a) - share(b), its normal 95 % interval and a by-day bootstrap 95 % interval (the
    days resampled, both groups together). `nested` (a is a subset of b): the interval is the
    bootstrap's, which keeps the pairing."""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return Diff(na, nb, None, None, None, None)
    pa = sum(x for _, x in a) / na
    pb = sum(x for _, x in b) / nb
    se = math.sqrt(pa * (1 - pa) / na + pb * (1 - pb) / nb)
    d = pa - pb
    days = sorted({dd for dd, _ in [*a, *b]})
    at = {dd: i for i, dd in enumerate(days)}
    sums = np.zeros((len(days), 4))
    for col, group in ((0, a), (2, b)):
        for dd, x in group:
            sums[at[dd], col] += float(x)
            sums[at[dd], col + 1] += 1
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(days), size=(BOOT, len(days)))
    tot = sums[picks].sum(axis=1)
    ok = (tot[:, 1] > 0) & (tot[:, 3] > 0)
    boot = None
    if ok.any():
        ds = tot[ok, 0] / tot[ok, 1] - tot[ok, 2] / tot[ok, 3]
        lo, hi = np.percentile(ds, [2.5, 97.5])
        boot = (float(lo), float(hi))
    if nested:
        lo_b, hi_b = boot if boot is not None else (None, None)
        return Diff(na, nb, d, lo_b, hi_b, boot)
    return Diff(na, nb, d, d - 1.959964 * se, d + 1.959964 * se, boot)


# --------------------------------------------------------------------------- the report


def samples(evs: Sequence[Any]) -> list[tuple[str, list[Any]]]:
    return [
        ("all", list(evs)),
        (f"in sample (to {OOS_FROM - timedelta(days=1):%d/%m})", [e for e in evs if not e.oos]),
        (f"out of sample (from {OOS_FROM:%d/%m})", [e for e in evs if e.oos]),
    ]


def main_pick(e: Retest) -> bool:
    """The owner's case: the SMA 20 at the edge and no opposing flow (known, < 150K against)."""
    return bool(e.sma_near) and e.against is not None and e.against < AGAINST


def _against(t: float) -> Pick:
    return lambda e: e.against is not None and e.against >= t


GROUPS: list[tuple[str, Pick]] = [
    ("every retest", lambda e: True),
    (f"SMA 20 within {SMA_BAND_BP:g} bp of the edge", lambda e: e.sma_near is True),
    ("SMA 20 farther", lambda e: e.sma_near is False),
    ("**SMA 20 at the edge, no opposing flow (< 150K)**", main_pick),
    (
        "SMA 20 at the edge, low-volume pullback, no opposing flow",
        lambda e: main_pick(e) and e.low_volume is True,
    ),
    ("flow ≥ 150K against (any SMA)", _against(AGAINST)),
    ("flow ≥ 250K against (any SMA)", _against(STRONG_AGAINST)),
]

COLS: list[tuple[str, Flag]] = [
    ("1R in 30 min", lambda e: continued(e, 30)),
    ("1R in 60 min", lambda e: continued(e, 60)),
    ("1R in 120 min", lambda e: continued(e, 120)),
    ("2R in 120 min", lambda e: continued(e, 120, 2)),
    ("broke in 60 min", lambda e: broke(e, 60)),
    ("broke in 120 min", lambda e: broke(e, 120)),
]


def table(
    rows: Sequence[tuple[str, Sequence[Any]]], cols: Sequence[tuple[str, Flag]]
) -> tuple[list[str], dict[str, Any]]:
    lines = ["| group | " + " | ".join(c for c, _ in cols) + " |", "|---|" + "---|" * len(cols)]
    data: dict[str, Any] = {}
    for name, evs in rows:
        cells = []
        data[name] = {}
        for col, f in cols:
            xs = flags(evs, f)
            cells.append(share(xs))
            data[name][col] = share_json(xs)
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return lines, data


def main_table(retests: Sequence[Retest], legs_: Sequence[Leg]) -> tuple[list[str], dict[str, Any]]:
    rows: list[tuple[str, Sequence[Any]]] = [
        (name, [e for e in retests if pick(e)]) for name, pick in GROUPS
    ]
    rows.append(("baseline: every exit, from its close", list(legs_)))
    rows.append(("baseline: exits never retested", [lg for lg in legs_ if lg.end != RETEST]))
    return table(rows, COLS)


def tests_lines(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    """The owner's case vs every retest with the flow known (nested: by day), vs the other
    retests, and the SMA alone; 1R in 60 minutes."""
    f = continued
    lines = [
        "| sample | owner's case minus every retest (by day) | "
        "owner's case minus the other retests | SMA at the edge minus farther |",
        "|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    for name, evs in samples(retests):
        known = [e for e in evs if e.against is not None]
        main = [e for e in known if main_pick(e)]
        rest = [e for e in known if not main_pick(e)]
        d1 = diff_shares(dated(main, f), dated(known, f), nested=True)
        d2 = diff_shares(dated(main, f), dated(rest, f))
        d3 = diff_shares(
            dated([e for e in evs if e.sma_near is True], f),
            dated([e for e in evs if e.sma_near is False], f),
        )
        lines.append(f"| {name} | {d1.text()} | {d2.text()} | {d3.text()} |")
        data[name] = {"main_vs_all": d1.json(), "main_vs_rest": d2.json(), "sma": d3.json()}
    return lines, data


def grouped(
    retests: Sequence[Retest], key: Callable[[Retest], str | None], order: Sequence[str]
) -> tuple[list[str], dict[str, Any]]:
    """Per bucket: 1R in 60 min and broke in 60 min, all days and out of sample."""
    lines = [
        "| bucket | 1R in 60 min | broke in 60 min | out of sample: 1R in 60 | "
        "out of sample: broke in 60 |",
        "|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    names = [*order, *sorted({k for e in retests if (k := key(e)) is not None} - set(order))]
    for name in names:
        evs = [e for e in retests if key(e) == name]
        if not evs:
            continue
        oos = [e for e in evs if e.oos]
        c, b = flags(evs, continued), flags(evs, broke)
        co, bo = flags(oos, continued), flags(oos, broke)
        lines.append(f"| {name} | {share(c)} | {share(b)} | {share(co)} | {share(bo)} |")
        data[name] = {
            "continued_60": share_json(c),
            "broke_60": share_json(b),
            "oos_continued_60": share_json(co),
            "oos_broke_60": share_json(bo),
        }
    return lines, data


def sma_bucket(e: Retest) -> str | None:
    s = e.sma_bp
    if s is None:
        return None
    a = abs(s)
    side = "node side" if s >= 0 else "away side"
    if a <= 5:
        return "0-5 bp"
    for top in (10, 20, 40):
        if a <= top:
            low = {10: 5, 20: 10, 40: 20}[top]
            return f"{low}-{top} bp ({side})"
    return f"> 40 bp ({side})"


SMA_ORDER = (
    "0-5 bp",
    "5-10 bp (node side)",
    "5-10 bp (away side)",
    "10-20 bp (node side)",
    "10-20 bp (away side)",
    "20-40 bp (node side)",
    "20-40 bp (away side)",
    "> 40 bp (node side)",
    "> 40 bp (away side)",
)
VOLUME_ORDER = ("< 0.75 x median", "0.75-1 x", "1-1.5 x", "≥ 1.5 x")
LEG_VOLUME_ORDER = ("pullback < 0.5 x the leg", "0.5-1 x the leg", "≥ the leg")
RSI_ORDER = ("< 30", "30-45", "45-55", "55-70", "> 70")
LEG_ORDER = ("10-20 bp", "20-40 bp", "40-80 bp", "≥ 80 bp")


def volume_bucket(e: Retest) -> str:
    v = e.pb_vs_median
    if v is None:
        return "no pullback candle (the retest came at once)"
    if v < 0.75:
        return VOLUME_ORDER[0]
    return VOLUME_ORDER[1] if v < 1 else VOLUME_ORDER[2] if v < 1.5 else VOLUME_ORDER[3]


def leg_volume_bucket(e: Retest) -> str | None:
    v = e.pb_vs_leg
    if v is None:
        return None
    return LEG_VOLUME_ORDER[0] if v < 0.5 else LEG_VOLUME_ORDER[1] if v < 1 else LEG_VOLUME_ORDER[2]


def rsi_bucket(e: Retest) -> str | None:
    r = e.rsi
    if r is None:
        return None
    if r < 30:
        return RSI_ORDER[0]
    if r < 45:
        return RSI_ORDER[1]
    return RSI_ORDER[2] if r <= 55 else RSI_ORDER[3] if r <= 70 else RSI_ORDER[4]


def leg_bucket(e: Retest) -> str:
    v = e.leg_bp
    return (
        LEG_ORDER[0]
        if v < 20
        else LEG_ORDER[1]
        if v < 40
        else (LEG_ORDER[2] if v < 80 else LEG_ORDER[3])
    )


def wall_bucket(e: Retest) -> str:
    if e.wall_bp is None:
        return "no ranked range beyond"
    risk_bp = abs(e.stop - e.edge) / e.edge * 1e4
    where = "within 2R" if e.wall_bp <= 2 * risk_bp else "beyond 2R"
    return f"{'rank 1 (strong)' if e.wall_strong else 'rank 2-3'}, {where}"


def r_table(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    lines = ["| group | all | in sample | out of sample |", "|---|---|---|---|"]
    data: dict[str, Any] = {}
    for name, pick in GROUPS:
        cells = []
        data[name] = {}
        for sname, evs in samples(retests):
            xs = [r for e in evs if pick(e) and (r := e.r) is not None]
            cells.append(mean_text(xs))
            data[name][sname] = mean_json(xs)
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return lines, data


def stops_table(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    """The three stops on the retests where all three exist: the stop's distance, the share
    stopped, the result in bp and in R of the POC stop; all days and out of sample."""
    both = [e for e in retests if all(e.trades.get(s) is not None for s in STOPS)]
    lines = [
        "| stop one bin beyond | sample | risk (bp, median) | stopped | target 2R | result (bp) | "
        "result (R of the POC stop) |",
        "|---|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {"n": len(both)}
    for s in STOPS:
        data[s] = {}
        for sname, evs in samples(both):
            ts: list[tuple[Retest, Trade]] = []
            for e in evs:
                t = e.trades[s]
                if t is not None:
                    ts.append((e, t))
            risks = [t.bp / t.r for _, t in ts if t.r != 0]
            poc_r = []
            for e, t in ts:
                base = e.trades[STOPS[0]]
                if base is not None and base.r != 0:
                    poc_r.append(t.bp / (base.bp / base.r))
            stopped = [t.exit == "stop" for _, t in ts]
            won = [t.exit == "target" for _, t in ts]
            bp = [t.bp for _, t in ts]
            risk = f"{statistics.median(risks):.0f}" if risks else "-"
            lines.append(
                f"| {s} | {sname} | {risk} | {share(stopped)} | {share(won)} | "
                f"{mean_text(bp, ' bp', 1)} | {mean_text(poc_r)} |"
            )
            data[s][sname] = {
                "stopped": share_json(stopped),
                "target": share_json(won),
                "bp": mean_json(bp),
                "r_of_poc_stop": mean_json(poc_r),
            }
    return lines, data


def reentry_lines(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    stopped = [e for e in retests if (t := e.trades.get(STOPS[0])) is not None and t.exit == "stop"]
    lines = [
        "| sample | POC stops | re-entries | target 2R first | stopped again | result (R) | "
        "result (bp) | with the averages' exit (R) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    for sname, evs in samples(stopped):
        rs = [t for e in evs if e.reentry is not None and (t := e.reentry.trade) is not None]
        n_re = sum(1 for e in evs if e.reentry is not None)
        won = [t.exit == "target" for t in rs]
        again = [t.exit == "stop" for t in rs]
        avg = [t.r for e in evs if e.reentry is not None and (t := e.reentry.averages) is not None]
        lines.append(
            f"| {sname} | {len(evs)} | {n_re} | {share(won)} | {share(again)} | "
            f"{mean_text([t.r for t in rs])} | {mean_text([t.bp for t in rs], ' bp', 1)} | "
            f"{mean_text(avg)} |"
        )
        data[sname] = {
            "stops": len(evs),
            "reentries": n_re,
            "target": share_json(won),
            "stopped_again": share_json(again),
            "r": mean_json([t.r for t in rs]),
            "bp": mean_json([t.bp for t in rs]),
            "averages_r": mean_json(avg),
        }
    return lines, data


def persistence_lines(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    def cont(e: Retest) -> bool | None:
        o = e.after_next
        return None if o is None else o.result(MAIN_H) == "continued"

    def brk(e: Retest) -> bool | None:
        o = e.after_next
        return None if o is None else o.result(MAIN_H) == "broke"

    lines = [
        "| the retest candle's delta against, then the next one's | sample | 1R in 60 min "
        "(from the next close) | broke in 60 min |",
        "|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    for kind in (PERSISTS, FADES, NOT_STRONG):
        data[kind] = {}
        for sname, evs in samples([e for e in retests if e.persistence == kind]):
            c, b = flags(evs, cont), flags(evs, brk)
            lines.append(f"| {kind} | {sname} | {share(c)} | {share(b)} |")
            data[kind][sname] = {"continued_60": share_json(c), "broke_60": share_json(b)}
    p = [e for e in retests if e.persistence == PERSISTS]
    f = [e for e in retests if e.persistence == FADES]
    d = diff_shares(dated(f, brk), dated(p, brk))
    lines += ["", f"Broke in 60 min, fades minus persists: {d.text()}."]
    data["fades_minus_persists_broke"] = d.json()
    return lines, data


def exits_table(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    """The averages as the exit vs the 2R bracket, the same entry and POC stop, on the retests
    where all three exist."""
    both = [e for e in retests if all(e.exits.get(x) is not None for x in EXITS)]
    lines = [
        "| exit | sample | stopped | result (R) | result (bp) |",
        "|---|---|---|---|---|",
    ]
    data: dict[str, Any] = {"n": len(both)}
    for x in EXITS:
        data[x] = {}
        for sname, evs in samples(both):
            ts = [t for e in evs if (t := e.exits[x]) is not None]
            stopped = [t.exit == "stop" for t in ts]
            r, bp = [t.r for t in ts], [t.bp for t in ts]
            lines.append(
                f"| {x} | {sname} | {share(stopped)} | {mean_text(r)} | {mean_text(bp, ' bp', 1)} |"
            )
            data[x][sname] = {
                "stopped": share_json(stopped),
                "r": mean_json(r),
                "bp": mean_json(bp),
            }
    return lines, data


def strength_lines(retests: Sequence[Retest]) -> tuple[list[str], dict[str, Any]]:
    def cont(e: Retest) -> bool | None:
        o = e.after_next
        return None if o is None else o.result(MAIN_H) == "continued"

    def brk(e: Retest) -> bool | None:
        o = e.after_next
        return None if o is None else o.result(MAIN_H) == "broke"

    lines = [
        "| the retest candle and the next one | sample | 1R in 60 min (from the next close) | "
        "broke in 60 min |",
        "|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    for kind in (GROWING_FALLING, GROWING_RISING, NOT_GROWING):
        data[kind] = {}
        for sname, evs in samples([e for e in retests if e.strength == kind]):
            c, b = flags(evs, cont), flags(evs, brk)
            lines.append(f"| {kind} | {sname} | {share(c)} | {share(b)} |")
            data[kind][sname] = {"continued_60": share_json(c), "broke_60": share_json(b)}
    f = [e for e in retests if e.strength == GROWING_FALLING]
    r = [e for e in retests if e.strength == GROWING_RISING]
    d = diff_shares(dated(f, cont), dated(r, cont))
    lines += ["", f"1R in 60 min, falling minus rising volume: {d.text()}."]
    data["falling_minus_rising_continued"] = d.json()
    return lines, data


@dataclass(frozen=True)
class Counts:
    days: int
    flow_days: int
    fillers_5m: int
    empty_30s: int
    flat_30s: int
    closes: int
    no_walls: int


def verdict(retests: Sequence[Retest]) -> tuple[str, dict[str, Any]]:
    """The issue's decision rule, read mechanically."""
    known = [e for e in retests if e.against is not None]
    out: dict[str, Any] = {}
    words = []
    for name, evs in (("all days", known), ("out of sample", [e for e in known if e.oos])):
        main = [e for e in evs if main_pick(e)]
        d = diff_shares(dated(main, continued), dated(evs, continued), nested=True)
        ok = bool(
            d.enough
            and d.diff is not None
            and d.diff >= EDGE_PP
            and d.low is not None
            and d.low > 0
        )
        out[name] = {"edge": ok, **d.json()}
        words.append(f"{name}: {d.text()} → {'meets' if ok else 'does not meet'} the rule")
    opp = flags([e for e in retests if e.against is not None and e.against >= AGAINST], broke)
    ci = wilson(sum(opp), len(opp))
    flow_rule = len(opp) >= MIN_CASES and ci is not None and ci[0] > BREAK_RULE
    out["flow_override"] = {"rule": flow_rule, **share_json(opp)}
    text = (
        "**The decision rule, read mechanically.** The owner's case (SMA 20 at the edge, flow "
        f"known and < 150K against) continues ≥ {EDGE_PP * 100:.0f} pp more often than every "
        "retest with the flow known (1R in 60 min, the by-day interval above 0): "
        + "; ".join(words)
        + f". The flow ≥ 150K against breaks the node in 60 min: {share(opp)} → "
        + ("above 60 % (the interval wholly above)" if flow_rule else "not shown above 60 %")
        + "."
    )
    return text, out


def render(
    legs_: Sequence[Leg], first: date, last: date, counts: Counts
) -> tuple[str, dict[str, Any]]:
    retests = [lg.retest for lg in legs_ if lg.retest is not None]
    ends: dict[str, int] = {}
    for lg in legs_:
        ends[lg.end] = ends.get(lg.end, 0) + 1
    data: dict[str, Any] = {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "oos_from": OOS_FROM.isoformat(),
        "parameters": {
            "min_leg_pct": MIN_LEG_PCT,
            "touch_pct": TOUCH_PCT,
            "sma_band_bp": SMA_BAND_BP,
            "max_wait_candles": MAX_WAIT,
            "reentry_wait_candles": REENTRY_WAIT,
            "against_usd": AGAINST,
            "strong_against_usd": STRONG_AGAINST,
            "with_usd": WITH,
            "strong_candle_usd": STRONG_CANDLE,
            "bin_pct": vp.BIN_PCT,
        },
        "counts": asdict(counts),
        "legs": len(legs_),
        "leg_ends": ends,
        "retests": len(retests),
    }
    end_text = ", ".join(f"{n} {k}" for k, n in sorted(ends.items(), key=lambda x: -x[1]))
    sells = sum(1 for e in retests if e.direction == "sell")
    lines = [
        f"Generated by `adl-research node-retest` ({first} → {last}; {counts.days} days, "
        f"{counts.flow_days} with the flow, Deribit's perpetual). In sample to "
        f"{OOS_FROM - timedelta(days=1)}, out of sample from {OOS_FROM}.",
        "",
        f"- **Data:** {counts.closes:,} clean 5-minute closes; {counts.fillers_5m} filler "
        f"5-minute candles dropped (no volume or a flat OHLC, #294); {counts.empty_30s:,} 30 s "
        f"bars with no volume left out of the profiles; {counts.flat_30s:,} flat 30 s bars with "
        f"volume (one price traded) kept as trades; {counts.no_walls:,} closes with no fresh "
        "walls row (no node).",
        f"- **Exits from the node:** {len(legs_)}; their legs ended: {end_text}.",
        f"- **Retests:** {len(retests)} ({sells} sells after a fall, {len(retests) - sells} buys "
        f"after a rise); in {sum(1 for e in retests if not e.poc_is_global)} the profile's POC "
        "lay outside the node, so the node's own peak stood in.",
        "- Cells: the share with its Wilson 95 % interval and n; below 30, *too few cases to "
        "conclude*. *1R*: the edge ∓ R reached before a 5-minute close past the POC; *broke*: "
        "that close first.",
        "",
    ]
    block: dict[str, Any] = {}
    leg_samples = dict(samples(legs_))
    for name, evs in samples(retests):
        t, d = main_table(evs, leg_samples[name])
        lines += [f"**The outcomes, {name}**", "", *t, ""]
        block[name] = d
    data["main"] = block
    t, d = tests_lines(retests)
    lines += [
        "**The tests, 1R in 60 min** (difference in pp, normal 95 % CI; by day: a day-clustered "
        "bootstrap; the owner's case against every retest is nested, so its interval is the "
        "bootstrap's)",
        "",
        *t,
        "",
    ]
    data["tests"] = d
    v, vd = verdict(retests)
    lines += [v, ""]
    data["verdict"] = vd
    splits: list[tuple[str, Callable[[Retest], str | None], Sequence[str]]] = [
        (
            "The flow at the retest (the gate's net against the trade)",
            lambda e: e.flow,
            (*FLOW_BUCKETS, FLOW_UNKNOWN),
        ),
        (
            "The side",
            lambda e: "sell (after a fall)" if e.direction == "sell" else "buy (after a rise)",
            (),
        ),
        ("The SMA 20's distance from the edge", sma_bucket, SMA_ORDER),
        ("The pullback's volume vs the day's median", volume_bucket, VOLUME_ORDER),
        ("The pullback's volume vs the leg's", leg_volume_bucket, LEG_VOLUME_ORDER),
        ("The next ranked wall range in the trade's direction", wall_bucket, ()),
        ("The gamma regime", lambda e: e.regime or "unknown", ()),
        ("The RSI 14 (5 min)", rsi_bucket, RSI_ORDER),
        ("The leg beyond the edge before the retest", leg_bucket, LEG_ORDER),
    ]
    sd: dict[str, Any] = {}
    for title, key, order in splits:
        t, d = grouped(retests, key, order)
        lines += [f"**{title}**", "", *t, ""]
        sd[title] = d
    t, d = grouped(
        [e for e in retests if e.sma_near is True], lambda e: e.flow, (*FLOW_BUCKETS, FLOW_UNKNOWN)
    )
    lines += ["**The flow, among the retests with the SMA 20 at the edge**", "", *t, ""]
    sd["flow with the SMA at the edge"] = d
    data["splits"] = sd
    t, d = persistence_lines(retests)
    lines += [
        f"**The opposing flow's persistence** (the raw delta against the trade of the retest's "
        f"5-minute candle, strong at ≥ {STRONG_CANDLE / 1000:g}K, then the next candle's; the "
        "outcome from the next candle's close)",
        "",
        *t,
        "",
    ]
    data["persistence"] = d
    t, d = r_table(retests)
    lines += [
        "**The bracket after costs, in R, the POC stop** (taker entry at the decision close + a "
        "tick, the stop one bin beyond the POC, the target 2R from the edge, else out at 120 "
        "min; mean with its normal 95 % CI)",
        "",
        *t,
        "",
    ]
    data["bracket_r"] = d
    t, d = stops_table(retests)
    lines += [
        f"**The stop's place** (the same entry and target; the {d['n']} retests where the three "
        "stops exist)",
        "",
        *t,
        "",
    ]
    data["stops"] = d
    t, d = reentry_lines(retests)
    lines += [
        "**The re-entry after the POC stop** (the rejection candle: its close back past the POC "
        f"and beyond the SMA 20 or within {SMA_BAND_BP:g} bp of the edge, its delta for the "
        "trade; entry at its close, stop beyond its extreme, target 2R; Deribit's days)",
        "",
        *t,
    ]
    data["reentry"] = d
    t, d = exits_table(retests)
    lines += [
        "",
        f"**The averages as the exit** (the same entry and POC stop; hold while the 5-minute "
        f"closes stay on the trade's side of the EMA 9 and the SMA 20, out at the first close "
        f"back beyond them, at most {AVG_MAX_H} min; vs the 2R bracket; the {d['n']} retests "
        "where all exist)",
        "",
        *t,
    ]
    data["averages_exit"] = d
    t, d = strength_lines(retests)
    lines += [
        "",
        "**Strength: bodies growing on falling vs rising volume** (the retest candle and the "
        "next one, both bodies for the trade and the second larger; the outcome from the next "
        "candle's close)",
        "",
        *t,
    ]
    data["strength"] = d
    return "\n".join(lines), data


# --------------------------------------------------------------------------- the data


@dataclass(frozen=True)
class Study:
    legs: list[Leg]
    counts: Counts


def study(store: ResearchStore, first: date, last: date) -> Study:
    inputs = ps.load(store, first, last)
    series, used = inputs.series()
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    rw = RepricedWalls(inputs.chains, series, spot_days, ww.MAX_AGE)
    m = Market.of(series)

    def walls(k: int, now: datetime, close: float) -> WallRow | None:
        row, fresh = rw.row(k, now, close, True)
        return row if row is not None and fresh else None

    a, b = ps._midnight(first), ps._midnight(last) + timedelta(days=1)
    starts = [c.start for c in m.c5]
    lo, hi = bisect.bisect_left(starts, a), bisect.bisect_left(starts, b)
    ind = indicator_set(m.c5)
    states = node_states(m, ind.swings, walls, lo - 1, hi, lambda: check_load(LOAD))
    found = legs(m, states, walls, lo, hi)
    in_range = (m.t >= int(a.timestamp())) & (m.t < int(b.timestamp()))
    flat = (m.o == m.h) & (m.h == m.low) & (m.low == m.c)
    counts = Counts(
        days=(last - first).days + 1,
        flow_days=sum(1 for d, s in used.items() if s != BINANCE_SPOT and first <= d <= last),
        fillers_5m=sum(1 for c in series.c5 if a <= c.start < b and is_filler(c)),
        empty_30s=int(np.sum(in_range & (m.v <= 0))),
        flat_30s=int(np.sum(in_range & flat & (m.v > 0))),
        closes=hi - lo,
        no_walls=sum(1 for j in range(lo, hi) if states[j] is None),
    )
    return Study(found, counts)


def run(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    try:
        s = study(store, first, last)
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render(s.legs, first, last, s.counts)
    print(text)
    if report is not None:
        ww.write_block(report, text, MARKS)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
