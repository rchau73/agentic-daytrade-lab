"""Study A: defended levels, a short stop behind a price the market keeps defending.

**Candidate levels, from closed data only** (each carries the 30 s bar from whose close it is
known):
- 5-minute swing highs and lows (5/5 fractal), known when the 5th bar after the pivot closes,
  kept for 24 hours;
- the prior UTC day's high and low, and the day's open with its ±0.5/1/1.5/2 % levels, known
  from the day's first bar;
- round numbers, every 500 USD.

**A test** is a 30 s bar that reaches within `near_bp` of a level and is **rejected**: it closes
back on the side it came from, with a wick toward the level of at least `wick` x the bar's range,
on a volume of at least `volume` x the median of the 60 bars (30 minutes) before it (the
absorption proxy on spot data). On data with the aggressor side (Deribit's trades), `absorption`
adds: at a support, the sellers' share of the test bar's volume ≥ that value (heavy aggressive
selling that did not break the level), mirrored at a resistance.

**Defended**: the test is at least the `min_tests`-th within `window_min` minutes, the price left
the level by at least `away_bp` between two tests (a re-test, not the same touch), and no 30 s bar
closed beyond the level by more than `near_bp` since the first (a break forgets the tests).

**The trade** (decided at the defended test's close): a buy-stop one tick above the rejection
bar's high (a sell-stop below its low for a resistance), working for `expires` bars and cancelled
if the stop is hit first; the stop just beyond the tests' extreme (+ `buffer_bp`). The exits are
the harness's: time stop, break-even, half at a target, the runner trailed after a breakout.

The tests in `tests/test_research_defended_levels.py` cut the bars after every signal and get the
same signals (no look-ahead).
"""

import itertools
import math
import random
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.research.harness import (
    FIXED_2R,
    LONG,
    SHORT,
    Context,
    Costs,
    ExitPlan,
    Harness,
    Signal,
    Trade,
    context,
    rolling_median_before,
    split_tables,
    splits,
    summarize,
    summary_header,
    summary_row,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    Finding,
    ResearchStore,
    finding,
    write_report,
)

THIRTY_S = timedelta(seconds=30)
DAY = 86400
OPEN_PCTS = (0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5, 2.0, -2.0)
ROUND_STEP = 500.0
SWING_LIFE_BARS = 2880  # 24 h of 30 s bars
VOLUME_LOOKBACK = 60  # 30 minutes of 30 s bars
OOS_START = datetime(2026, 10, 20, tzinfo=UTC)
"""The last two months of the 30 s export are out of sample: chosen nothing, seen once."""
MIN_TRADES = 100


@dataclass(frozen=True)
class Params:
    near_bp: float = 5.0
    wick: float = 0.5
    volume: float = 2.0
    window_min: int = 120
    min_tests: int = 2
    away_bp: float = 10.0
    buffer_bp: float = 2.0
    expires: int = 6
    absorption: float | None = None
    min_stop_bp: float = 0.0
    """The stop at least this far from the entry (0 = the structure's stop as it is)."""


@dataclass(frozen=True)
class Level:
    kind: str
    price: float


# --------------------------------------------------------------------------- the levels


class LevelBook:
    """The candidate levels known at each 30 s bar (closed data only)."""

    def __init__(self, bars: Bars, ctx: Context) -> None:
        self.t = bars.t
        day = bars.t // DAY
        starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
        ends = np.r_[starts[1:], len(bars)]
        self.day_start = np.repeat(starts, ends - starts)
        self.day_levels: dict[int, list[Level]] = {}
        prev: tuple[float, float] | None = None
        prev_day: int | None = None
        for a, b in zip(starts, ends, strict=True):
            d = int(day[a])
            opened = float(bars.o[a])
            levels = [
                Level("open" if p == 0 else "open %", round(opened * (1 + p / 100), 2))
                for p in OPEN_PCTS
            ]
            if prev is not None and prev_day == d - 1:
                levels += [Level("prior day high", prev[0]), Level("prior day low", prev[1])]
            self.day_levels[int(a)] = levels
            complete = (b - a) * bars.seconds == DAY
            prev = (float(bars.h[a:b].max()), float(bars.low[a:b].min())) if complete else None
            prev_day = d
        self.swings = sorted(
            [(k, p, "swing high") for k, p in ctx.swing_highs]
            + [(k, p, "swing low") for k, p in ctx.swing_lows]
        )
        self._known = [k for k, _, _ in self.swings]

    def at(self, i: int, low: float, high: float) -> list[Level]:
        """Levels known at the close of bar i - 1 (so before bar i), near [low, high]."""
        out: list[Level] = []
        start = int(self.day_start[i])
        if i > start:
            out += self.day_levels[start]
        a = np.searchsorted(self._known, i - SWING_LIFE_BARS, side="left")
        b = np.searchsorted(self._known, i - 1, side="right")
        out += [Level("swing", p) for _, p, _ in self.swings[a:b]]
        for k in range(math.floor(low / ROUND_STEP), math.ceil(high / ROUND_STEP) + 1):
            out.append(Level("round 500", k * ROUND_STEP))
        return out


# --------------------------------------------------------------------------- the detector


@dataclass
class _Test:
    bar: int
    extreme: float


def detect(bars: Bars, ctx: Context, p: Params, book: LevelBook | None = None) -> list[Signal]:
    """Every defended-level signal, oldest first, each decided at a closed 30 s bar."""
    book = book or LevelBook(bars, ctx)
    o, h, lo, c, v = bars.o, bars.h, bars.low, bars.c, bars.v
    rng = h - lo
    with np.errstate(invalid="ignore", divide="ignore"):
        lower = (np.minimum(o, c) - lo) / rng
        upper = (h - np.maximum(o, c)) / rng
        vol_ratio = v / rolling_median_before(v, VOLUME_LOOKBACK)
        sell_share = bars.sell / (bars.buy + bars.sell)
    heavy = vol_ratio >= p.volume
    support = heavy & (rng > 0) & (lower >= p.wick)
    resist = heavy & (rng > 0) & (upper >= p.wick)
    if p.absorption is not None:
        support &= sell_share >= p.absorption
        resist &= (1 - sell_share) >= p.absorption
    window = p.window_min * 2
    near, away = p.near_bp / 1e4, p.away_bp / 1e4
    state: dict[tuple[int, str, float], list[_Test]] = {}
    signals: list[Signal] = []
    tick = 0.5
    for i in (int(x) for x in np.flatnonzero(support | resist)):
        best: tuple[int, float, Signal] | None = None
        for side, ok in ((LONG, support[i]), (SHORT, resist[i])):
            if not ok:
                continue
            touch = float(lo[i]) if side == LONG else float(h[i])
            close = float(c[i])
            for level in book.at(i, touch, touch):
                lv = level.price
                if abs(touch - lv) > lv * near or side * (close - lv) <= 0:
                    continue
                key = (side, level.kind, lv)
                hist = state.setdefault(key, [])
                if hist:
                    seg = c[hist[-1].bar + 1 : i]
                    if seg.size == 0:
                        broke, left = False, False
                    elif side == LONG:
                        broke = bool(seg.min() < lv * (1 - near))
                        left = bool(seg.max() >= lv * (1 + away))
                    else:
                        broke = bool(seg.max() > lv * (1 + near))
                        left = bool(seg.min() <= lv * (1 - away))
                    if broke:
                        hist.clear()
                    elif not left:  # the same touch, still at the level
                        last = hist[-1]
                        last.extreme = (
                            min(last.extreme, touch) if side == LONG else max(last.extreme, touch)
                        )
                        continue
                hist[:] = [t for t in hist if i - t.bar <= window]
                hist.append(_Test(i, touch))
                if len(hist) < p.min_tests:
                    continue
                extreme = (
                    min(t.extreme for t in hist) if side == LONG else max(t.extreme for t in hist)
                )
                buffer = max(tick, lv * p.buffer_bp / 1e4)
                sig = Signal(
                    bar=i,
                    side=side,
                    entry=(float(h[i]) + tick) if side == LONG else (float(lo[i]) - tick),
                    stop=extreme - side * buffer,
                    expires=p.expires,
                    tag=level.kind,
                    level=lv,
                )
                rank = (len(hist), -abs(touch - lv))
                if best is None or rank > (best[0], best[1]):
                    best = (rank[0], rank[1], sig)
        if best is not None:
            signals.append(best[2])
    return widen(signals, p.min_stop_bp)


def widen(signals: Sequence[Signal], min_stop_bp: float) -> list[Signal]:
    """Stops moved out to at least `min_stop_bp` from the entry (the structure's stop if wider)."""
    if min_stop_bp <= 0:
        return list(signals)
    out = []
    for s in signals:
        assert s.entry is not None
        need = s.entry * min_stop_bp / 1e4
        if abs(s.entry - s.stop) < need:
            s = replace(s, stop=s.entry - s.side * need)
        out.append(s)
    return out


# --------------------------------------------------------------------------- baselines


def random_entries(trades: Sequence[Trade], bars: Bars, seed: int, copies: int = 5) -> list[Signal]:
    """Baseline (b): for each trade, `copies` market entries at random bars of the same UTC day,
    same side, the same stop distance."""
    rng = random.Random(seed)
    day = bars.t // DAY
    out: list[Signal] = []
    for t in trades:
        d = day[t.entry_bar]
        a = int(np.searchsorted(day, d, side="left"))
        b = int(np.searchsorted(day, d, side="right")) - 2
        for _ in range(copies):
            bar = rng.randint(a, max(a, b))
            out.append(Signal(bar, t.side, None, 0.0, 1, "random", stop_distance=t.risk))
    return out


def random_stop_entries(
    trades: Sequence[Trade], bars: Bars, seed: int, copies: int = 5
) -> list[Signal]:
    """Baseline (c): the same *order type* at random bars of the same UTC day: a stop entry as
    far from that bar's close as the real one was from its signal bar's close, the same side and
    stop distance. It separates what the level adds from what a stop entry adds by itself (a
    buy-stop fills only when the price is already moving up)."""
    rng = random.Random(seed)
    day = bars.t // DAY
    out: list[Signal] = []
    for t in trades:
        s = t.signal
        if s.entry is None:
            continue
        offset = s.entry - float(bars.c[s.bar])
        dist = abs(s.entry - s.stop)
        d = day[s.bar]
        a = int(np.searchsorted(day, d, side="left"))
        b = int(np.searchsorted(day, d, side="right")) - 2
        for _ in range(copies):
            k = rng.randint(a, max(a, b))
            entry = float(bars.c[k]) + offset
            out.append(Signal(k, s.side, entry, entry - s.side * dist, s.expires, "random stop"))
    return out


def run_random(h: Harness, sigs: Sequence[Signal], plan: ExitPlan) -> list[Trade]:
    """Each random signal on its own (they overlap by design; one trade each)."""
    out = []
    for s in sigs:
        trade, _ = h.simulate(s, plan)
        if trade is not None:
            out.append(trade)
    return out


# --------------------------------------------------------------------------- the grid


GRID: dict[str, tuple[float, ...]] = {
    "near_bp": (3.0, 6.0),
    "wick": (0.4, 0.6),
    "volume": (1.5, 2.5),
    "window_min": (60, 240),
}
STOP_GRID = (0.0, 20.0, 40.0)
"""min_stop_bp: the structure's stop, or at least 20 / 40 bp (the fees' share of R)."""
EXIT_GRID: dict[str, tuple[object, ...]] = {
    "time_stop_bars": (10, 20),
    "trail": ("swing", "impulse"),
}
PLAN = ExitPlan()


def grid_params(base: Params) -> list[Params]:
    keys = list(GRID)
    return [
        replace(base, **dict(zip(keys, values, strict=True)))  # type: ignore[arg-type]
        for values in itertools.product(*(GRID[k] for k in keys))
    ]


def grid_plans(base: ExitPlan) -> list[ExitPlan]:
    keys = list(EXIT_GRID)
    return [
        replace(base, **dict(zip(keys, values, strict=True)))  # type: ignore[arg-type]
        for values in itertools.product(*(EXIT_GRID[k] for k in keys))
    ]


def describe(p: Params, plan: ExitPlan) -> str:
    stop = "structure" if p.min_stop_bp <= 0 else f"≥ {p.min_stop_bp:g} bp"
    return (
        f"near {p.near_bp:g} bp, wick {p.wick:g}, vol {p.volume:g}x, {p.window_min} min, "
        f"stop {stop}, time stop {plan.time_stop_bars} bars, trail {plan.trail}"
    )


@dataclass
class Cell:
    params: Params
    plan: ExitPlan
    n: int
    exp_r: float
    exp_bp: float
    pf: float
    score: float = math.nan


def neighbours(a: Cell, cells: Sequence[Cell]) -> list[Cell]:
    """Cells that differ from `a` in exactly one grid value."""
    fields = [*GRID, "min_stop_bp"]
    out = []
    for b in cells:
        diff = sum(getattr(a.params, k) != getattr(b.params, k) for k in fields) + sum(
            getattr(a.plan, k) != getattr(b.plan, k) for k in EXIT_GRID
        )
        if diff == 1:
            out.append(b)
    return out


def choose(cells: list[Cell]) -> Cell:
    """The best neighbourhood score among cells with enough trades (a stable region)."""
    for cell in cells:
        cell.score = statistics.fmean(x.exp_r for x in [cell, *neighbours(cell, cells)])
    cells.sort(key=lambda x: -x.score)
    eligible = [x for x in cells if x.n >= MIN_TRADES] or cells
    return eligible[0]


# --------------------------------------------------------------------------- the study


def _before(trades: Sequence[Trade], when: datetime) -> list[Trade]:
    return [t for t in trades if t.entry_time < when]


def _after(trades: Sequence[Trade], when: datetime) -> list[Trade]:
    return [t for t in trades if t.entry_time >= when]


def run(store: ResearchStore, report: Path | None, source: str = BINANCE_SPOT) -> int:
    bars = store.load(source, THIRTY_S)
    if len(bars) == 0:
        print(f"no 30 s bars for {source}: run `adl-research import` first")
        return 1
    dvol_t, dvol = store.load_dvol()
    ctx = context(bars, dvol_t, dvol)
    text, chosen, plan, findings = study(bars, ctx)
    perp = store.load(DERIBIT_PERP, THIRTY_S)
    if len(perp) > 0:
        text += "\n\n" + perp_check(perp, context(perp, dvol_t, dvol), chosen, plan)
    print(text)
    sidecar = {
        "study": "defended-levels",
        "title": "Defended levels: a short stop behind a price the market keeps defending",
        "status": "rejected",
        "summary": (
            "No edge after Deribit taker costs, in or out of sample: every in-sample cell loses, "
            "the chosen cell loses about 0.2 R (8 bp) a trade out of sample; the gross edge "
            "(~2 bp) is mostly the stop entry's own momentum, smaller than the ~10 bp round trip."
        ),
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def study(bars: Bars, ctx: Context) -> tuple[str, Params, ExitPlan, list[Finding]]:
    book = LevelBook(bars, ctx)
    h = Harness(ctx, Costs())
    first = datetime.fromtimestamp(int(bars.t[0]), tz=UTC)
    last = datetime.fromtimestamp(int(bars.t[-1]), tz=UTC)
    cells: list[Cell] = []
    raw: dict[Params, list[Signal]] = {}
    plans = grid_plans(PLAN)
    for base in grid_params(Params()):
        raw[base] = detect(bars, ctx, base, book)
        for min_stop in STOP_GRID:
            p = replace(base, min_stop_bp=min_stop)
            sigs = widen(raw[base], min_stop)
            for plan in plans:
                s = summarize(_before(h.run(sigs, plan), OOS_START))
                if s is not None:
                    cells.append(
                        Cell(p, plan, s.n, s.expectancy_r, s.expectancy_bp, s.profit_factor)
                    )
    best = choose(cells)
    p, plan = best.params, best.plan
    sigs = widen(raw[replace(p, min_stop_bp=0.0)], p.min_stop_bp)
    trades = h.run(sigs, plan)
    fixed = h.run(sigs, FIXED_2R)
    no_time = h.run(sigs, replace(plan, time_stop_bars=None))
    structure = h.run(raw[replace(p, min_stop_bp=0.0)], plan)
    rnd = run_random(h, random_entries(trades, bars, seed=7), plan)
    rnd_stop = run_random(h, random_stop_entries(trades, bars, seed=7), plan)
    rnd_structure = run_random(h, random_stop_entries(structure, bars, seed=7), plan)
    ins, oos = _before(trades, OOS_START), _after(trades, OOS_START)
    n_cells = len(cells)
    lines = [
        f"Data: {len(bars):,} bars of 30 s (Binance spot), {first:%Y-%m-%d %H:%M} → "
        f"{last:%Y-%m-%d %H:%M} UTC. In sample: before {OOS_START:%Y-%m-%d}; out of sample: "
        f"from {OOS_START:%Y-%m-%d}, run once for the chosen cell only.",
        "",
        "### In sample: the grid",
        "",
        f"{n_cells} cells ({len(raw)} detection x {len(STOP_GRID)} stop floors x {len(plans)} "
        f"exits). Score = the mean in-sample expectancy of the cell and its one-step neighbours "
        f"(a stable region, not a lucky cell); cells with fewer than {MIN_TRADES} in-sample trades "
        "are not chosen. The 15 best and the 5 worst:",
        "",
        "| cell | n | E [R] | E [bp] | PF | neighbourhood E [R] |",
        "|---|---|---|---|---|---|",
    ]
    shown = [*cells[:15], None, *cells[-5:]] if len(cells) > 20 else list(cells)
    for cell in shown:
        if cell is None:
            lines.append("| … | | | | | |")
            continue
        lines.append(
            f"| {describe(cell.params, cell.plan)} | {cell.n:,} | {cell.exp_r:+.3f} | "
            f"{cell.exp_bp:+.1f} | {cell.pf:.2f} | {cell.score:+.3f} |"
        )
    lines += ["", "In-sample expectancy [R] by stop floor (mean over the other cells):", ""]
    lines += ["| stop | cells | mean E [R] | mean E [bp] | best E [R] |", "|---|---|---|---|---|"]
    for min_stop in STOP_GRID:
        group = [c for c in cells if c.params.min_stop_bp == min_stop]
        lines.append(
            f"| {'structure' if min_stop == 0 else f'≥ {min_stop:g} bp'} | {len(group)} | "
            f"{statistics.fmean(c.exp_r for c in group):+.3f} | "
            f"{statistics.fmean(c.exp_bp for c in group):+.1f} | "
            f"{max(c.exp_r for c in group):+.3f} |"
        )
    lines += [
        "",
        f"**Chosen (in sample):** {describe(p, plan)}. Fixed: {p.min_tests} tests, away "
        f"{p.away_bp:g} bp, stop buffer {p.buffer_bp:g} bp, entry works {p.expires} bars; "
        f"break-even at +{plan.breakeven_r:g}R, half at +{plan.target_r:g}R, the time stop needs "
        f"+{plan.time_stop_r:g}R, breakout = range ≥ {plan.breakout_atr:g} ATR and volume ≥ "
        f"{plan.breakout_volume:g}x median, max hold {plan.max_hold_bars // 120} h.",
        "",
        "### The chosen cell: in sample, then out of sample (once)",
        "",
        *summary_header(),
        summary_row("defended levels, in sample", summarize(ins)),
        summary_row("(a) same entries, fixed 2R, in sample", summarize(_before(fixed, OOS_START))),
        summary_row("(b) random entries, same stop, in sample", summarize(_before(rnd, OOS_START))),
        summary_row(
            "(c) random stop entries, same stop, in sample",
            summarize(_before(rnd_stop, OOS_START)),
        ),
        summary_row("same, no time stop, in sample", summarize(_before(no_time, OOS_START))),
        summary_row("same, structure stop, in sample", summarize(_before(structure, OOS_START))),
        summary_row("**defended levels, OUT OF SAMPLE**", summarize(oos)),
        summary_row("(a) fixed 2R, out of sample", summarize(_after(fixed, OOS_START))),
        summary_row("(b) random, out of sample", summarize(_after(rnd, OOS_START))),
        summary_row(
            "(c) random stop entries, out of sample", summarize(_after(rnd_stop, OOS_START))
        ),
        summary_row("same, no time stop, out of sample", summarize(_after(no_time, OOS_START))),
        summary_row("same, structure stop, out of sample", summarize(_after(structure, OOS_START))),
        "",
        "Random entries (b): 5 per trade, at random 30 s bars of the same UTC day, same side, "
        "same stop distance, market entry, same exits. (c): the same, but a stop entry as far "
        "from the random bar's close as the real entry was from its signal bar's close.",
        "",
        "**With the structure's own stop** (median ~8 bp), against random stop entries with the "
        "same stops, all 7 months:",
        "",
        *summary_header(),
        summary_row("defended levels, structure stop", summarize(structure)),
        summary_row("(c) random stop entries, same stops", summarize(rnd_structure)),
        "",
        "Exit reasons (chosen cell, all 7 months): "
        + ", ".join(
            f"{k} {v}"
            for k, v in sorted(_count(t.reason for t in trades).items(), key=lambda kv: -kv[1])
        ),
        "",
        "### Costs (chosen cell, all 7 months)",
        "",
        *summary_header(),
    ]
    for name, costs in (
        ("no fees, no slippage", Costs(fee=0.0, tick=0.0)),
        ("taker 0.05 % per side + 1 tick (the default)", Costs()),
        ("same + 1 bp slippage", Costs(slippage_bp=1.0)),
        ("same + 2 bp slippage", Costs(slippage_bp=2.0)),
        ("taker entry and stops, maker (0 %) targets", Costs(target_fee=0.0)),
    ):
        lines.append(summary_row(name, summarize(Harness(ctx, costs).run(sigs, plan))))
    keys = [("Level kind", lambda t: t.signal.tag), *splits(ctx)]
    lines += ["", "### Splits, in sample", *split_tables(ins, keys)]
    lines += ["", "### Splits, out of sample", *split_tables(oos, keys)]
    lines += [
        "",
        "### By stop distance (structure stops, all 7 months)",
        *split_tables(structure, [("Stop distance", _stop_bucket)]),
    ]
    rows = [
        ("chosen cell, in sample", ins, "the grid chose it"),
        ("chosen cell, out of sample", oos, "run once"),
        ("(a) fixed 2R, out of sample", _after(fixed, OOS_START), "baseline"),
        ("(b) random market entries, out of sample", _after(rnd, OOS_START), "baseline"),
        ("(c) random stop entries, out of sample", _after(rnd_stop, OOS_START), "baseline"),
        ("no time stop, out of sample", _after(no_time, OOS_START), "diagnostic"),
        ("structure stop (~8 bp), in sample", _before(structure, OOS_START), "diagnostic"),
        ("structure stop (~8 bp), out of sample", _after(structure, OOS_START), "diagnostic"),
    ]
    findings: list[Finding] = []
    for name, chunk, note in rows:
        s = summarize(chunk)
        if s is None:
            continue
        findings.append(
            finding(f"{name}: expectancy", s.expectancy_r, "R", s.n, *s.ci_r, f"{note}; 95 % CI")
        )
        findings.append(finding(f"{name}: expectancy", s.expectancy_bp, "bp", s.n, note=note))
        findings.append(finding(f"{name}: expectancy before costs", s.gross_r, "R", s.n, note=note))
    return "\n".join(lines), p, plan, findings


def _stop_bucket(t: Trade) -> str:
    bp = t.stop_bp
    for edge in (10, 20, 40, 80):
        if bp < edge:
            return f"< {edge} bp"
    return "≥ 80 bp"


def _count(values: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


def perp_check(perp: Bars, ctx: Context, chosen: Params, plan: ExitPlan) -> str:
    """The chosen cell on Deribit's perpetual (rebuilt from trades), with and without the
    aggressor (absorption) filter. A check, not a second fit: nothing is chosen here."""
    h = Harness(ctx, Costs())
    first = datetime.fromtimestamp(int(perp.t[0]), tz=UTC)
    last = datetime.fromtimestamp(int(perp.t[-1]), tz=UTC)
    lines = [
        "### Deribit BTC-PERPETUAL (30 s rebuilt from trades, buy/sell aggression)",
        "",
        f"{len(perp):,} bars, {first:%Y-%m-%d} → {last:%Y-%m-%d} (the days downloaded so far). "
        "The chosen cell as is, then with the absorption filter (at a support, sellers' share of "
        "the test bar's volume ≥ 60 %, mirrored at a resistance).",
        "",
        *summary_header(),
    ]
    for name, q in (
        ("chosen cell", chosen),
        ("chosen cell + absorption ≥ 60 %", replace(chosen, absorption=0.6)),
        ("chosen cell + absorption ≥ 55 %", replace(chosen, absorption=0.55)),
    ):
        lines.append(summary_row(name, summarize(h.run(detect(perp, ctx, q), plan))))
    return "\n".join(lines)
