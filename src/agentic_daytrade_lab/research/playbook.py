"""The wall-range playbook (PRD E4 §1-§6) replayed on 30 s bars (E5 studies #189, #190, #193).

**The walls are a proxy.** The walls the live stack recorded sit in its docker volume, which the
research code cannot read, and the research store holds no options chain. So each UTC day gets
**strike-grid proxy walls**: the `per_side` strikes on a `step` USD grid nearest the day's open
but at least `offset_pct` away from it, above (call walls, rank 1 nearest) and below (put walls),
fixed for the day. The live walls on the recorded fixtures of 2026-12-18 sat on 500-USD strikes
1.5-5 % from the price; the proxy puts them on round thousands 0.5-4 % away. Every result built
on them says "proxy walls": they test the playbook's mechanics at round strikes, not the options
market's real walls, gamma regime or wall ranking.

**What is replayed** (a long; a short mirrors it):
- *Ranges (§1):* wall ± a half-width from `Widths`: today's fixed % by type of day (0.10 % on
  weekends and holidays, 0.30 % on Fridays, the month's last business day and expiry, 0.20 %
  otherwise), or a multiple of the day's sigma (DVOL or realised) x a weekend factor (#190).
- *Decision (§2), at a 5-minute close:* the close inside a put range, or a rejection (the low
  reached it and the close is above) → look to buy; mirrored at a call range → look to sell. A
  buy and a sell on the same close → nothing. The gamma regime is unknown on history: the
  positive-gamma rules apply (buys and sells both). No trend continuation, no flow gate.
- *Entry (§3):* a buy-stop at the close of the last 30 s bar, moved to each new 30 s close in the
  zone ([range bottom, top + half-width]), working until the next 5-minute close; a close outside
  the zone cancels it until a close comes back. With `maker_entry`, a buy **limit** at the same
  closes instead: it fills only when the price trades through it (`Costs.maker_filled`). One fill
  is the whole position (the DCA slices E2-E5 are not replayed).
- *Stop (§4):* the last 5-minute swing low confirmed at the decision and below its close, never
  below the range's bottom minus one half-width (no swing: that edge). R = |entry - stop|.
- *Exits (§5-§6):* EMA 9 (X1), SMA 20 (X2), the session VWAP (X3) and the latest known swing high
  above the entry (X4) are re-read at each 5-minute close; steps 1-3 (15/20/20 %) rest as limits
  at the nearest targets, merged by `ExitRule` (#193). Step 4 (20 %) is X5, the next call range
  above: inside it, a 30 s bar that closed higher than the one before and then a bar trading
  below its low sells every step not yet taken up to 4 at that low (a stop, taker). The runner
  (25 %) then targets the range after X5's (a 5-minute close at or past it sells the rest) and its
  stops trail to the open of the latest impulsive 5-minute candle (body ≥ 0.75 x ATR, volume ≥
  1.5 x the mean of the 20 before). Break-even: two of the five slices' stops after exit 1, all
  after exit 2; exits close the slices with the farthest stop first. 24 h at most.
- *Inside a 30 s bar the worse order is assumed:* a bar that reaches a stop takes no target.
  Resting exits fill at their level on a touch (taker fee), or, with `maker_exits`, only on a
  trade-through (maker fee).

Nothing here reads a value before the bar at whose close it is known: levels and swings from the
5-minute bar that closed (`Context.known`), DVOL from the hourly candle closed by 00:00 UTC, the
realised sigma from complete days before. The tests cut the bars after a decision and replay it.
"""

import math
import random
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime

import numpy as np

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.wall_range import day_type
from agentic_daytrade_lab.research.harness import LONG, SHORT, Context, Costs, Signal
from agentic_daytrade_lab.research.store import Bars, Floats

DAY = 86400
X1, X2, X3, X4 = "X1", "X2", "X3", "X4"
LADDER = (X1, X2, X3, X4)
MERGEABLE = (X1, X2, X3)
STEP_SHARES = (0.15, 0.20, 0.20, 0.20, 0.25)
BREAK_EVEN_AFTER_EXIT_1 = 0.40
"""Two of five equal slices: their stops go to break-even after exit 1."""
EPS = 1e-9
RV_WEEKS = 4


# --------------------------------------------------------------------------- the rules


@dataclass(frozen=True)
class Widths:
    """The wall range's half-width for a UTC day (#190).

    `fixed`: today's rule, a % of the wall by type of day. `dvol`: `c` x the day's sigma from DVOL
    (open x DVOL / √365, the hourly candle closed by 00:00 UTC), x `weekend` on Saturdays and
    Sundays. `rv`: `c` x the mean realised sigma of the last 4 same weekdays (complete days before).
    """

    kind: str = "fixed"
    quiet_pct: float = 0.10
    normal_pct: float = 0.20
    high_pct: float = 0.30
    c: float = 0.085
    weekend: float = 1.0

    def label(self) -> str:
        if self.kind == "fixed":
            return f"fixed {self.quiet_pct:g}/{self.normal_pct:g}/{self.high_pct:g} %"
        if self.kind == "dvol":
            return f"{self.c:g} sigma(DVOL), weekend x{self.weekend:g}"
        return f"{self.c:g} sigma(realised, same weekday)"


@dataclass(frozen=True)
class ExitRule:
    """How close levels merge (#193, PRD E4 §5).

    A (today): EMA 9, SMA 20 and VWAP within `merge_k` x the 5-minute ATR of the next one are one
    target, and the next step goes to the following target. B: `merge_k` = 0, every level its
    own step. C: as A, but when a merged target's next target is more than `split_m` x ATR beyond
    it (or there is none), the next step rests at the merged level too (the size is split).
    """

    merge_k: float = 0.25
    split_m: float | None = None

    def label(self) -> str:
        if self.merge_k <= 0:
            return "B: no merge"
        if self.split_m is None:
            return f"A: merge k={self.merge_k:g}"
        return f"C: merge k={self.merge_k:g}, split if next > {self.split_m:g} ATR"


TODAY = ExitRule()


@dataclass(frozen=True)
class Config:
    widths: Widths = field(default_factory=Widths)
    exits: ExitRule = TODAY
    maker_entry: bool = False
    maker_exits: bool = True
    """Steps 1-3 rest as maker limits (a trade-through fills them, maker fee), as the bot's
    reduce-only limits do; False: a touch fills them as a taker (the level minus one tick)."""
    wall_step: float = 1000.0
    wall_offset_pct: float = 0.5
    walls_per_side: int = 3
    max_hold_bars: int = 2880
    levels: str = "walls"
    """"walls" (the strike-grid proxy) or "open_pct" (the open's ± % levels, #194)."""
    pct_levels: tuple[float, ...] = (0.5, 1.0, 1.5, 2.0)
    """For "open_pct": the symmetric grid in % (each ± p; 0 = the open itself, once). The
    default is #194's ±0.5…2 %."""
    shape: str = "sym"
    """For "open_pct": "sym" = [L - w, L + w]; "inner" = only the side toward the open
    ([L, L + w] below the open); "outer" = only the side away from it ([L - w, L])."""
    range_pct: float | None = None
    """For "open_pct": w in % of the level; None = `widths`' half-width."""
    control_seed: int | None = None
    """For "open_pct": each % level moved to a matched control, 0.10-0.25 points away from it
    on a random side (as #157), seeded per day and level."""
    control_range: tuple[float, float] = (0.10, 0.25)
    """For "open_pct" with `control_seed`: how far (points) a control lies from its level; #194's
    0.10-0.25 by default, #231's 1 % grid uses 0.10-0.50."""
    fees_in_r: bool = True
    """R includes the round trip's taker fees: risk = |entry - stop| + 2 x fee x entry."""


# --------------------------------------------------------------------------- the exit ladder


def merge_groups(prices: dict[str, float], atr: float | None, k: float) -> list[tuple[str, ...]]:
    """EMA 9, SMA 20 and VWAP within k x ATR of the next one (a chain) form one group: the bot's
    `trading.exits._merge`. k = 0: no merge at all."""
    ordered = sorted(prices, key=lambda n: prices[n])
    if not ordered:
        return []
    if atr is None or not math.isfinite(atr) or k <= 0:
        return [(n,) for n in ordered]
    limit = k * atr
    groups: list[list[str]] = [[ordered[0]]]
    for name in ordered[1:]:
        if prices[name] - prices[groups[-1][-1]] <= limit + EPS:
            groups[-1].append(name)
        else:
            groups.append([name])
    return [tuple(sorted(g, key=LADDER.index)) for g in groups]


def exit_plan(
    side: int,
    entry: float,
    levels: dict[str, float],
    atr: float | None,
    used: frozenset[str],
    steps_taken: int,
    rule: ExitRule,
) -> list[tuple[int, tuple[str, ...], float]]:
    """(step, levels, price) of the resting exits for steps 1-3, nearest first.

    `levels` holds X1-X3 where known and X4 (the swing beyond the entry). Mirrors the bot's
    `targets` + `resting_exits`: groups in the ladder's order, used ones skipped, only beyond the
    entry, the first price the market meets, then the nearest takes the next step.
    """
    mergeable = {n: p for n, p in levels.items() if n in MERGEABLE}
    groups = merge_groups(mergeable, atr, rule.merge_k)
    groups += [(n,) for n in levels if n not in MERGEABLE]
    found: list[tuple[tuple[str, ...], float]] = []
    for group in sorted(groups, key=lambda g: LADDER.index(g[0])):
        if any(n in used for n in group):
            continue
        prices = [levels[n] for n in group]
        price = min(prices) if side == LONG else max(prices)
        if side * (price - entry) > 0:
            found.append((group, price))
    found.sort(key=lambda t: (side * t[1], LADDER.index(t[0][0])))
    out: list[tuple[int, tuple[str, ...], float]] = []
    step = steps_taken + 1
    for i, (group, price) in enumerate(found):
        if step > 3:
            break
        out.append((step, group, price))
        step += 1
        if rule.split_m is not None and len(group) > 1 and step <= 3 and atr and atr > 0:
            nxt = found[i + 1][1] if i + 1 < len(found) else None
            if nxt is None or abs(nxt - price) > rule.split_m * atr + EPS:
                out.append((step, group, price))
                step += 1
    return out


# --------------------------------------------------------------------------- days and walls


def open_pct(
    pct: float,
    d: int,
    control_seed: int | None,
    control_range: tuple[float, float] = (0.10, 0.25),
) -> float:
    """The % level `pct` of day `d`, or, with a seed, its matched control: `control_range` points
    away (0.10-0.25 by default) on a random side (as #157), the same for a given seed, day and
    level."""
    if control_seed is None:
        return pct
    rng = random.Random(control_seed * 1_000_003 + d * 101 + round(pct * 10))
    return pct + rng.choice((-1.0, 1.0)) * rng.uniform(*control_range)


def proxy_walls(
    day_open: float, step: float, offset_pct: float, per_side: int
) -> tuple[list[float], list[float]]:
    """(call walls nearest first, put walls nearest first) on the strike grid."""
    up = day_open * (1 + offset_pct / 100)
    down = day_open * (1 - offset_pct / 100)
    first_call = math.ceil(up / step) * step
    first_put = math.floor(down / step) * step
    calls = [first_call + i * step for i in range(per_side)]
    puts = [first_put - i * step for i in range(per_side)]
    return calls, puts


@dataclass(frozen=True)
class Days:
    """Per UTC day (epoch day number): the open, sigma from DVOL, sigma realised (same weekday)."""

    open: dict[int, float]
    sigma_dvol: dict[int, float]
    sigma_rv: dict[int, float]
    kind: dict[int, str]


def realised_by_day(five: Bars) -> dict[int, float]:
    """open x √(Σ squared 5-minute log returns), complete UTC days of 288 bars only."""
    day = five.t // DAY
    out: dict[int, float] = {}
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(five)]
    for a, b in zip(starts, ends, strict=True):
        if b - a != 288:
            continue
        closes = np.r_[five.o[a], five.c[a:b]]
        r = np.diff(np.log(closes))
        out[int(day[a])] = float(five.o[a] * math.sqrt(float(np.sum(r * r))))
    return out


def same_weekday_sigma(realised: dict[int, float], d: int, weeks: int = RV_WEEKS) -> float | None:
    """The mean realised sigma of the last `weeks` same weekdays before day `d` (all of them known),
    in the same units (USD); None if any is missing."""
    xs = [realised.get(d - 7 * w) for w in range(1, weeks + 1)]
    if any(x is None for x in xs):
        return None
    return float(np.mean([x for x in xs if x is not None]))


def make_days(bars: Bars, ctx: Context, five_rv: Bars | None = None) -> Days:
    """The per-day inputs, each known by the day's 00:00 UTC."""
    day = bars.t // DAY
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    realised = realised_by_day(five_rv) if five_rv is not None and len(five_rv) else {}
    opens: dict[int, float] = {}
    sd: dict[int, float] = {}
    srv: dict[int, float] = {}
    kind: dict[int, str] = {}
    for a in starts:
        d = int(day[a])
        o = float(bars.o[a])
        opens[d] = o
        dv = ctx.dvol_at(d * DAY)
        if dv is not None:
            sd[d] = o * dv / 100 / math.sqrt(365)
        rv = same_weekday_sigma(realised, d)
        if rv is not None:
            srv[d] = rv
        kind[d] = day_type(_date(d), NYSE_HOLIDAYS)
    return Days(opens, sd, srv, kind)


def _date(d: int) -> date:
    return datetime.fromtimestamp(d * DAY, tz=UTC).date()


def half_width(widths: Widths, days: Days, d: int, wall: float) -> float | None:
    """The half-width in USD on day `d` (None: the sigma it needs is unknown that day)."""
    if widths.kind == "fixed":
        pct = {"quiet": widths.quiet_pct, "high": widths.high_pct}.get(
            days.kind[d], widths.normal_pct
        )
        return wall * pct / 100
    weekend = _date(d).weekday() >= 5
    if widths.kind == "dvol":
        s = days.sigma_dvol.get(d)
        return None if s is None else widths.c * s * (widths.weekend if weekend else 1.0)
    s = days.sigma_rv.get(d)
    return None if s is None else widths.c * s


# --------------------------------------------------------------------------- the indicators


@dataclass(frozen=True)
class Levels5m:
    ema9: list[float]
    sma20: list[float]
    vwap: list[float]
    impulsive_up: list[bool]
    impulsive_down: list[bool]


def _ema(x: Floats, n: int) -> Floats:
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    a = 2 / (n + 1)
    cur = float(np.mean(x[:n]))
    out[n - 1] = cur
    for i in range(n, len(x)):
        cur += a * (float(x[i]) - cur)
        out[i] = cur
    return out


def levels_5m(ctx: Context) -> Levels5m:
    f = ctx.five
    c = f.c
    sma = np.full(len(c), np.nan)
    if len(c) >= 20:
        cs = np.cumsum(np.r_[0.0, c])
        sma[19:] = (cs[20:] - cs[:-20]) / 20
    tp = (f.h + f.low + f.c) / 3
    day = f.t // DAY
    vwap = np.empty(len(c))
    pv = vol = 0.0
    prev = -1
    for i in range(len(c)):
        if day[i] != prev:
            pv = vol = 0.0
            prev = int(day[i])
        pv += float(tp[i] * f.v[i])
        vol += float(f.v[i])
        vwap[i] = pv / vol if vol > 0 else float(tp[i])
    atr_before = np.r_[np.nan, np.asarray(ctx.atr[:-1])] if len(c) else np.zeros(0)
    vmean = np.full(len(c), np.nan)
    if len(c) > 20:
        cv = np.cumsum(np.r_[0.0, f.v])
        vmean[20:] = (cv[20:-1] - cv[:-21]) / 20
    body = f.c - f.o
    with np.errstate(invalid="ignore"):
        big = np.abs(body) >= 0.75 * atr_before
        loud = (f.v >= 1.5 * vmean) & (f.v > 0)
    up = (body > 0) & big & loud
    down = (body < 0) & big & loud
    return Levels5m(
        ema9=_ema(c, 9).tolist(),
        sma20=sma.tolist(),
        vwap=vwap.tolist(),
        impulsive_up=[bool(x) for x in up],
        impulsive_down=[bool(x) for x in down],
    )


# --------------------------------------------------------------------------- results


@dataclass(frozen=True)
class Fill:
    bar: int
    price: float
    fraction: float
    why: str  # "step 1".."step 5", "stop", "time"
    maker: bool
    levels: str = ""
    """The target a step 1-3 took: "X1", or merged "X1+X2"."""


@dataclass(frozen=True)
class PlayTrade:
    decision_bar: int
    """The 30 s bar whose close is the 5-minute close that decided it."""
    side: int
    wall: float
    entry_bar: int
    exit_bar: int
    entry_time: datetime
    fill: float
    stop: float
    risk: float
    r: float
    r_gross: float
    bp: float
    mfe_r: float
    entry_maker: bool
    fills: tuple[Fill, ...]
    dvol: float | None
    half_width: float
    mae_r: float = 0.0
    tag: str = ""
    """What was traded: "wall", or the % level ("-2 %")."""
    touch: int = 1
    """The how-many-th decision at this level this UTC day (1 = the first touch)."""
    sigma_pos: float | None = None
    """(the decision's close - the day's open) / sigma_day (DVOL), known at the decision."""

    @property
    def steps(self) -> set[int]:
        return {int(f.why.split()[1]) for f in self.fills if f.why.startswith("step")}

    @property
    def runner_r(self) -> float:
        """The gross R the runner (step 5 and what was left when stopped after step 4) earned."""
        return sum(
            f.fraction * self.side * (f.price - self.fill) / self.risk
            for f in self.fills
            if f.why == "step 5"
        )

    @property
    def stop_bp(self) -> float:
        return self.risk / self.fill * 1e4

    @property
    def bars(self) -> int:
        return self.exit_bar - self.entry_bar + 1


@dataclass
class Run:
    trades: list[PlayTrade]
    decisions: list[int]
    """The 30 s bars of every decision that got an entry order (filled or not)."""
    unfilled: list[int]
    """The decisions whose entry never filled."""


# --------------------------------------------------------------------------- the replay


class Playbook:
    def __init__(self, bars: Bars, ctx: Context, days: Days, costs: Costs | None = None) -> None:
        self.bars = bars
        self.ctx = ctx
        self.days = days
        self.costs = costs or Costs()
        self.t = [int(x) for x in bars.t]
        self.o = bars.o.tolist()
        self.h = bars.h.tolist()
        self.lo = bars.low.tolist()
        self.c = bars.c.tolist()
        self.lv = levels_5m(ctx)
        self.five_o = ctx.five.o.tolist()
        self.five_c = ctx.five.c.tolist()
        self._sw_hi_k = [k for k, _ in ctx.swing_highs]
        self._sw_lo_k = [k for k, _ in ctx.swing_lows]

    # -- helpers
    def day_of(self, i: int) -> int:
        return self.t[i] // DAY

    def walls(self, d: int, cfg: Config) -> tuple[list[float], list[float]]:
        return proxy_walls(
            self.days.open[d], cfg.wall_step, cfg.wall_offset_pct, cfg.walls_per_side
        )

    def swing_beyond(self, kind: str, at: int, side: int, price: float) -> float | None:
        """The latest swing of `kind` known at bar `at` that lies beyond `price` for `side`
        (a swing high above it for side = LONG; a swing low below it for SHORT)."""
        rows = self.ctx.swing_highs if kind == "high" else self.ctx.swing_lows
        keys = self._sw_hi_k if kind == "high" else self._sw_lo_k
        k = bisect_right(keys, at) - 1
        stop_at = max(-1, k - 200)
        while k > stop_at:
            p = rows[k][1]
            if side * (p - price) > 0:
                return p
            k -= 1
        return None

    def candidates(self, d: int, cfg: Config) -> list[tuple[float, float, float, int, str]] | None:
        """(center, range low, range high, side or 0 = by approach, tag) of the day's ranges;
        None when a width it needs is unknown that day."""
        out: list[tuple[float, float, float, int, str]] = []
        if cfg.levels == "walls":
            calls, puts = self.walls(d, cfg)
            for side, walls in ((LONG, puts), (SHORT, calls)):
                for w in walls:
                    hw = half_width(cfg.widths, self.days, d, w)
                    if hw is None or hw <= 0:
                        return None
                    out.append((w, w - hw, w + hw, side, "wall"))
            return out
        day_open = self.days.open[d]
        for p in cfg.pct_levels:
            for sign in (1.0, -1.0) if p != 0 else (1.0,):
                pct = open_pct(sign * p, d, cfg.control_seed, cfg.control_range)
                level = day_open * (1 + pct / 100)
                if cfg.range_pct is not None:
                    w = level * cfg.range_pct / 100
                else:
                    hw = half_width(cfg.widths, self.days, d, level)
                    if hw is None or hw <= 0:
                        return None
                    w = hw
                toward_open = -1.0 if pct > 0 else 1.0  # the inner side's direction
                if cfg.shape == "sym":
                    lo, hi = level - w, level + w
                elif cfg.shape == "inner":
                    lo, hi = sorted((level, level + toward_open * w))
                else:
                    lo, hi = sorted((level, level - toward_open * w))
                out.append((level, lo, hi, 0, f"{sign * p:+g} %"))
        return out

    def decide(self, f: int, cfg: Config) -> tuple[int, float, float, float, float, str] | None:
        """At 5-minute close `f`: (side, center, range low, range high, half-width, tag)."""
        j = self.ctx.known[f]
        d = self.day_of(j)
        if d not in self.days.open or f < 1:
            return None
        five = self.ctx.five
        c5, h5, l5 = float(five.c[f]), float(five.h[f]), float(five.low[f])
        before = float(five.c[f - 1])
        cands = self.candidates(d, cfg)
        if cands is None:
            return None
        found: list[tuple[float, int, float, float, float, str]] = []
        for center, lo, hi, fixed, tag in cands:
            side = fixed or (LONG if before > center else SHORT)
            inside = lo <= c5 <= hi
            reject = (l5 <= hi and c5 > hi) if side == LONG else (h5 >= lo and c5 < lo)
            if inside or reject:
                found.append((abs(c5 - center), side, center, lo, hi, tag))
        sides = {x[1] for x in found}
        if len(sides) != 1:
            return None  # nothing, or overlapping buy and sell
        _, side, center, lo, hi, tag = min(found)
        return side, center, lo, hi, (hi - lo) / 2, tag

    def ahead(
        self, d: int, cfg: Config, side: int, own: tuple[float, float]
    ) -> list[tuple[float, float]]:
        """The target ranges beyond the trade's own range in its direction, nearest first: the
        next walls (X5, then the runner's), or the next % levels and the open."""
        if d not in self.days.open:
            return []
        if cfg.levels == "walls":
            calls, puts = self.walls(d, cfg)
            ranges = []
            for w in calls if side == LONG else puts:
                hw = half_width(cfg.widths, self.days, d, w) or 0.0
                ranges.append((w - hw, w + hw))
        else:
            cands = self.candidates(d, cfg) or []
            ranges = [(lo, hi) for _, lo, hi, _, _ in cands]
            o = self.days.open[d]
            w = (cands[0][2] - cands[0][1]) / 2 if cands else 0.0
            if (o - w, o + w) not in ranges:
                ranges.append((o - w, o + w))
        beyond = [r for r in ranges if (r[0] > own[1] if side == LONG else r[1] < own[0])]
        return sorted(beyond, key=lambda r: side * r[0])

    def run(self, cfg: Config, start: int = 0, end: int | None = None) -> Run:
        ctx = self.ctx
        stop_at = len(self.c) - 1 if end is None else min(end, len(self.c) - 1)
        out = Run([], [], [])
        touches: dict[tuple[int, str, float], int] = {}
        busy = start
        for f in range(len(ctx.known)):
            j = ctx.known[f]
            if j < busy or j >= stop_at:
                continue
            dec = self.decide(f, cfg)
            if dec is None:
                continue
            key = (self.day_of(j), dec[5], round(dec[1], 2))
            touches[key] = touches.get(key, 0) + 1
            nxt = ctx.known[f + 1] if f + 1 < len(ctx.known) else stop_at
            result = self.trade(f, dec, cfg, min(nxt, stop_at), stop_at, touches[key])
            out.decisions.append(j)
            if result is None:
                out.unfilled.append(j)
                busy = nxt
                continue
            out.trades.append(result)
            busy = result.exit_bar + 1
        return out

    def trade(
        self,
        f: int,
        dec: tuple[int, float, float, float, float, str],
        cfg: Config,
        entry_until: int,
        last: int,
        touch: int = 1,
    ) -> PlayTrade | None:
        """One decision: its entry (None if it never fills) and the managed trade."""
        side, wall, lo, hi, hw, tag = dec
        j = self.ctx.known[f]
        costs = self.costs
        # the zone: the range plus one half-width on the side the trade goes
        z_lo, z_hi = (lo, hi + hw) if side == LONG else (lo - hw, hi)
        edge = lo - hw if side == LONG else hi + hw
        sw = self.swing_beyond("low" if side == LONG else "high", j, -side, self.c[j])
        stop = edge if sw is None or side * (sw - edge) < 0 else sw

        def usable(price: float) -> bool:
            return z_lo <= price <= z_hi and side * (price - stop) > 0

        working = self.c[j] if usable(self.c[j]) else None
        fill: float | None = None
        planned = 0.0
        k = j + 1
        maker = cfg.maker_entry
        while k <= entry_until:
            if working is not None:
                if maker:
                    adverse = self.lo[k] if side == LONG else self.h[k]
                    if costs.maker_filled(side, working, adverse):
                        planned, fill = working, working
                        break
                else:
                    fav = self.h[k] if side == LONG else self.lo[k]
                    if side * (self.o[k] - working) >= 0:
                        planned, fill = working, self.o[k] + side * costs.slip(self.o[k])
                        break
                    if side * (fav - working) >= 0:
                        planned, fill = working, working + side * costs.slip(working)
                        break
            working = self.c[k] if usable(self.c[k]) else None
            k += 1
        if fill is None:
            return None
        risk = abs(planned - stop)
        if risk <= 0 or side * (fill - stop) <= 0:
            return None
        trade = self._manage(f, side, wall, k, fill, stop, risk, maker, cfg, (lo, hi), last)
        return replace(trade, tag=tag, touch=touch, sigma_pos=self.sigma_pos(j))

    def sigma_pos(self, j: int) -> float | None:
        d = self.day_of(j)
        s = self.days.sigma_dvol.get(d)
        if s is None or s <= 0 or d not in self.days.open:
            return None
        return float((self.c[j] - self.days.open[d]) / s)

    def run_signals(
        self, signals: Sequence[Signal], cfg: Config, own_width: float, end: int | None = None
    ) -> list[PlayTrade]:
        """Stop-entry signals (the defended-level way: a buy-stop beyond the rejection candle,
        working `expires` bars, cancelled if the stop trades first) managed with the playbook's
        exits. The signal's `level` is its range's center, `own_width` x level its half-width.
        One trade at a time."""
        ctx, costs = self.ctx, self.costs
        last = len(self.c) - 1 if end is None else min(end, len(self.c) - 1)
        out: list[PlayTrade] = []
        busy = -1
        five_keys = ctx.known
        for sig in sorted(signals, key=lambda x: x.bar):
            if sig.bar < busy or sig.bar >= last or sig.entry is None:
                continue
            side = sig.side
            k = sig.bar + 1
            until = min(last, sig.bar + max(1, sig.expires))
            fill: float | None = None
            while k <= until:
                if side * (self.o[k] - sig.entry) >= 0:
                    fill = self.o[k] + side * costs.slip(self.o[k])
                    break
                fav = self.h[k] if side == LONG else self.lo[k]
                if side * (fav - sig.entry) >= 0:
                    fill = sig.entry + side * costs.slip(sig.entry)
                    break
                adverse = self.lo[k] if side == LONG else self.h[k]
                if side * (adverse - sig.stop) <= 0:
                    break
                k += 1
            if fill is None or side * (fill - sig.stop) <= 0:
                busy = k
                continue
            f0 = bisect_right(five_keys, sig.bar) - 1
            if f0 < 0:
                continue
            level = sig.level if sig.level is not None else sig.entry
            hw = level * own_width / 100
            risk = abs(sig.entry - sig.stop)
            trade = self._manage(
                f0, side, level, k, fill, sig.stop, risk, False, cfg, (level - hw, level + hw), last
            )
            out.append(replace(trade, tag=sig.tag, sigma_pos=self.sigma_pos(sig.bar)))
            busy = trade.exit_bar + 1
        return out

    def _plan(
        self, f: int, side: int, entry: float, used: frozenset[str], taken: int, cfg: Config
    ) -> list[tuple[int, tuple[str, ...], float]]:
        lv = self.lv
        levels: dict[str, float] = {}
        for name, arr in ((X1, lv.ema9), (X2, lv.sma20), (X3, lv.vwap)):
            v = arr[f]
            if math.isfinite(v):
                levels[name] = v
        j = self.ctx.known[f]
        x4 = self.swing_beyond("high" if side == LONG else "low", j, side, entry)
        if x4 is not None:
            levels[X4] = x4
        atr = self.ctx.atr[f]
        return exit_plan(
            side, entry, levels, atr if math.isfinite(atr) else None, used, taken, cfg.exits
        )

    def _manage(
        self,
        f0: int,
        side: int,
        wall: float,
        k: int,
        fill: float,
        stop0: float,
        risk: float,
        maker_entry: bool,
        cfg: Config,
        own: tuple[float, float],
        last: int,
    ) -> PlayTrade:
        costs, ctx = self.costs, self.ctx
        o, h, lo, c = self.o, self.h, self.lo, self.c
        pieces: list[list[float]] = [[1.0, stop0]]  # [fraction, stop]
        fills: list[Fill] = []
        taken = 0
        used: frozenset[str] = frozenset()
        plan = self._plan(f0, side, fill, used, taken, cfg)
        if cfg.fees_in_r:
            risk += 2 * costs.fee * fill
        beyond = self.ahead(self.day_of(k), cfg, side, own)
        x5 = beyond[0] if beyond else None
        runner_target = beyond[1] if len(beyond) > 1 else None
        mfe = mae = 0.0
        j = k
        end = min(last, k + cfg.max_hold_bars)
        while True:
            hi_, lo_ = h[j], lo[j]
            fav, adv = (hi_, lo_) if side == LONG else (lo_, hi_)
            stopped = False
            for piece in pieces:
                if piece[0] <= EPS:
                    continue
                st = piece[1]
                if j > k and side * (o[j] - st) <= 0:
                    fills.append(Fill(j, o[j] - side * costs.slip(o[j]), piece[0], "stop", False))
                    piece[0], stopped = 0.0, True
                elif side * (adv - st) <= 0:
                    fills.append(Fill(j, st - side * costs.slip(st), piece[0], "stop", False))
                    piece[0], stopped = 0.0, True
            pieces = [p for p in pieces if p[0] > EPS]
            if not stopped and j > k and taken < 4:
                # steps 1-3: resting limits at the plan's levels
                for step, group, price in plan:
                    if step <= taken:
                        continue
                    if cfg.maker_exits:
                        hit = side * (fav - price) >= costs.through(price) - EPS
                    else:
                        hit = side * (fav - price) >= 0
                    if not hit:
                        break
                    px = price if cfg.maker_exits else price - side * costs.slip(price)
                    taken = self._take(
                        pieces, fills, j, px, step, step, cfg.maker_exits, side, "+".join(group)
                    )
                    used = used | set(group)
                    self._break_even(pieces, taken, fill, side)
                # step 4: X5's 30 s signal inside the next wall range
                if taken < 4 and x5 is not None and j >= k + 2 and pieces:
                    prev, prev2 = c[j - 1], c[j - 2]
                    inside = x5[0] <= prev <= x5[1]
                    turned = side * (prev - prev2) > 0
                    trig = lo[j - 1] if side == LONG else h[j - 1]
                    if inside and turned and side * (adv - trig) < 0:
                        px = min(o[j], trig) if side == LONG else max(o[j], trig)
                        taken = self._take(
                            pieces, fills, j, px - side * costs.slip(px), taken + 1, 4, False, side
                        )
                        self._break_even(pieces, taken, fill, side)
            pieces = [p for p in pieces if p[0] > EPS]
            mfe = max(mfe, side * ((fav if j > k else c[j]) - fill))
            mae = max(mae, side * (fill - adv))
            if not pieces:
                break
            five = ctx.closing.get(j)
            if five is not None:
                if taken >= 4:
                    near = (
                        None
                        if runner_target is None
                        else (runner_target[0] if side == LONG else runner_target[1])
                    )
                    if near is not None and side * (c[j] - near) >= 0:
                        px = c[j] - side * costs.slip(c[j])
                        for p in pieces:
                            fills.append(Fill(j, px, p[0], "step 5", False))
                        pieces = []
                        break
                    trail = self._impulsive_open(five, side)
                    if trail is not None and side * (c[j] - trail) > 0:
                        for p in pieces:
                            if side * (trail - p[1]) > 0:
                                p[1] = trail
                else:
                    plan = self._plan(five, side, fill, used, taken, cfg)
            if j >= end:
                px = c[j] - side * costs.slip(c[j])
                for p in pieces:
                    fills.append(Fill(j, px, p[0], "time", False))
                pieces = []
                break
            j += 1
        # a stop after step 4 is the runner's exit
        if taken >= 4:
            fills = [replace(x, why="step 5") if x.why == "stop" else x for x in fills]
        gross = sum(x.fraction * side * (x.price - fill) for x in fills)
        fees = (costs.maker_fee if maker_entry else costs.fee) * fill + sum(
            (costs.maker_fee if x.maker else costs.fee) * x.fraction * x.price for x in fills
        )
        dv = ctx.dvol_at(self.t[k])
        return PlayTrade(
            decision_bar=ctx.known[f0],
            side=side,
            wall=wall,
            entry_bar=k,
            exit_bar=j,
            entry_time=datetime.fromtimestamp(self.t[k], tz=UTC),
            fill=fill,
            stop=stop0,
            risk=risk,
            r=(gross - fees) / risk,
            r_gross=gross / risk,
            bp=(gross - fees) / fill * 1e4,
            mfe_r=mfe / risk,
            mae_r=mae / risk,
            entry_maker=maker_entry,
            fills=tuple(fills),
            dvol=dv,
            half_width=(own[1] - own[0]) / 2,
        )

    @staticmethod
    def _take(
        pieces: list[list[float]],
        fills: list[Fill],
        j: int,
        price: float,
        first: int,
        last_step: int,
        maker: bool,
        side: int,
        levels: str = "",
    ) -> int:
        """Steps `first`..`last_step` at `price`: their shares of the position, the pieces with
        the farthest stop first. Returns the steps taken."""
        want = sum(STEP_SHARES[s - 1] for s in range(first, last_step + 1))
        got = 0.0
        for p in sorted(pieces, key=lambda p: side * p[1]):
            if got >= want - EPS:
                break
            part = min(p[0], want - got)
            p[0] -= part
            got += part
        if got > EPS:
            fills.append(Fill(j, price, got, f"step {last_step}", maker, levels))
        return last_step

    @staticmethod
    def _break_even(pieces: list[list[float]], taken: int, entry: float, side: int) -> None:
        """After exit 1: two slices (40 % of the position) to break-even; after exit 2: all."""
        if taken >= 2:
            for p in pieces:
                if side * (entry - p[1]) > 0:
                    p[1] = entry
            return
        if taken == 1:
            at_be = sum(p[0] for p in pieces if p[1] == entry)
            need = BREAK_EVEN_AFTER_EXIT_1 - at_be
            for p in sorted(pieces, key=lambda p: side * p[1]):
                if need <= EPS:
                    break
                if p[1] == entry:
                    continue
                part = min(p[0], need)
                if part >= p[0] - EPS:
                    p[1] = entry
                else:
                    p[0] -= part
                    pieces.append([part, entry])
                need -= part

    def _impulsive_open(self, five: int, side: int) -> float | None:
        flags = self.lv.impulsive_up if side == LONG else self.lv.impulsive_down
        for i in range(five, max(-1, five - 288), -1):
            if flags[i]:
                return float(self.five_o[i])
        return None


def trades_summary(trades: Sequence[PlayTrade]) -> dict[str, float]:
    """Counts and means for the studies' tables (n, E [R], E [bp], gross, win %)."""
    if not trades:
        return {"n": 0}
    rs = [t.r for t in trades]
    return {
        "n": len(rs),
        "exp_r": float(np.mean(rs)),
        "exp_bp": float(np.mean([t.bp for t in trades])),
        "gross_r": float(np.mean([t.r_gross for t in trades])),
        "win": float(np.mean([r > 0 for r in rs])),
    }
