"""#204: a sweep beyond an extreme and a fast reclaim, the shadow's own definition on the research
store (walk-forward, out of sample once).

**The same definition.** Every 30 s bar goes through the shadow's pure code: `shadow/sweep.py`
detects (the extremes, the sweep, the reclaim), `simulator.on_close_pending` fills the entry (a
30 s close beyond the stop above the reclaim candle, at that close), `shadow/ladder.py` runs the
trade (the E4 §5-§6 ladder, break-even after exits 1-2, the runner on a confirmed breakout, no
clock time stop) with `DefendedSettings`' sweep fields. R includes the round trip's taker fees
(`sweep_fees_in_r`); the bp column is the result per unit, after 0.05 % taker fees on every fill.
One trade at a time per run: a signal while a trade is open or its entry waits is not traded.

**The data, as known at each bar.** The day's open: its 00:00 bar's open (a day without one is
skipped). Its sigma: open x DVOL / 100 / sqrt(365), the DVOL of the last hourly candle closed by
00:00 (`volatility-and-sigma.md`). The previous UTC day's high and low. The ranked walls: the
research store's hourly rows (2026-10-07 on), the newest stamped before the bar; none before.
The 5-minute candles (EMA 9, SMA 20, VWAP, ATR, swings) once closed.

**Two sources.** Binance spot 30 s (2026-05-19 on) has **no aggressor side**: there the reclaim's
aggression is not read (the condition is off) and the runner's breakout cannot see the flow (it
never confirms: step 4 closes the trade). Deribit's perpetual (rebuilt from trades, 2026-11-11 on)
has buys and sells per bar: the full definition runs there.

**Walk-forward.** A small grid (the day-extreme %, the sweep's minimum depth, the reclaim's close
position) is chosen on Binance before 2026-10-20; the chosen cell and the defaults are reported
from 2026-10-20 once, and on Deribit (inside those months) as a second look, never to choose.
Baseline: for each trade, 3 random bars of the same UTC day, same side, the same entry stop one
tick beyond the bar and the same stop distance, the same ladder.

    adl-research --root research-data sweep-reclaim --report docs/research/sweep-reclaim.md
"""

import bisect
import csv
import itertools
import json
import math
import random
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import Swing, swings
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research.harness import (
    Context,
    context,
    session,
    split_tables,
    summarize,
    summary_header,
    summary_row,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Finding,
    ResearchStore,
    finding,
    write_report,
)
from agentic_daytrade_lab.shadow import ladder, simulator, sweep
from agentic_daytrade_lab.shadow.ladder import LadderTrade
from agentic_daytrade_lab.shadow.settings import DEFAULT_SETTINGS, DefendedSettings
from agentic_daytrade_lab.shadow.sweep import DayContext, SweepSignal

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
OOS_START = datetime(2026, 10, 20, tzinfo=UTC)
MIN_TRADES = 30
RANDOM_PER_TRADE = 3
WINDOW = 5  # the reclaim candle, up to 2 before it, the sweep's "before" candle and one more
HISTORY_5M = 320  # the 5-minute candles the ladder reads: a whole UTC day, SMA 20 and ATR 14
CASE_START = datetime(2026, 12, 20, 2, 30, tzinfo=UTC)
CASE_END = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)
CASE_SIGMA = SigmaRow(
    day=date(2026, 12, 20),
    time=datetime(2026, 12, 20, tzinfo=UTC),
    asset="BTC",
    open=47_049.5,
    strike=47_000.0,
    iv=0.4994,
    sd=1_229.8640822646585,
    iv_at=datetime(2026, 12, 20, tzinfo=UTC),
)
"""The monitor's `sigma` message of 2026-12-20 (the recorder's, at 00:00 UTC)."""
GRID_PCT = (1.5, 2.0)
GRID_MIN_BP = (3.0, 8.0)
GRID_FRACTION = (0.6, 0.8)


# --------------------------------------------------------------------------- the bars, as known


@dataclass(frozen=True)
class Day:
    open: float
    sd: float | None
    prev_high: float | None
    prev_low: float | None


class Market:
    """A source's 30 s bars as `Candle`s with what the shadow reads at each one."""

    def __init__(self, source: str, walls: Sequence[WallRow], ctx: Context) -> None:
        bars = ctx.bars
        self.source = source
        self.aggressor = bars.has_aggressor
        self.candles: list[Candle] = []
        for k in range(len(bars)):
            v = float(bars.v[k])
            buy, sell = (
                (float(bars.buy[k]), float(bars.sell[k])) if self.aggressor else (v / 2, v / 2)
            )
            self.candles.append(
                Candle(
                    datetime.fromtimestamp(int(bars.t[k]), tz=UTC),
                    THIRTY_S,
                    float(bars.o[k]),
                    float(bars.h[k]),
                    float(bars.low[k]),
                    float(bars.c[k]),
                    buy,
                    sell,
                    0,
                )
            )
        self.five = aggregate(self.candles, FIVE_MIN)
        self.five_ends = [c.end for c in self.five]
        fractal = DEFAULT_SETTINGS.swing_fractal
        self.swings = sorted(swings(self.five, fractal, fractal), key=lambda s: s.known_at)
        self.swing_known = [s.known_at for s in self.swings]
        self.walls = sorted(walls, key=lambda w: w.time)
        self.wall_times = [w.time for w in self.walls]
        self.days = self._days(ctx)
        self.day_low: list[float] = []
        self.day_high: list[float] = []
        low = high = math.nan
        for k, c in enumerate(self.candles):
            if k == 0 or c.start.date() != self.candles[k - 1].start.date():
                low, high = c.low, c.high
            low, high = min(low, c.low), max(high, c.high)
            self.day_low.append(low)
            self.day_high.append(high)

    def _days(self, ctx: Context) -> dict[date, Day]:
        by_day: dict[date, list[Candle]] = {}
        for c in self.candles:
            by_day.setdefault(c.start.date(), []).append(c)
        out: dict[date, Day] = {}
        for d, day_candles in by_day.items():
            first = day_candles[0]
            if first.start.hour or first.start.minute:
                continue  # no 00:00 bar: no open
            midnight = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
            dvol = ctx.dvol_at(int(midnight.timestamp()))
            sd = first.open * dvol / 100 / math.sqrt(365) if dvol else None
            prev = by_day.get(d - timedelta(days=1))
            out[d] = Day(
                open=first.open,
                sd=sd,
                prev_high=max(c.high for c in prev) if prev else None,
                prev_low=min(c.low for c in prev) if prev else None,
            )
        return out

    def walls_at(self, time: datetime) -> WallRow | None:
        k = bisect.bisect_right(self.wall_times, time) - 1
        if k < 0 or time - self.walls[k].time > timedelta(hours=2):
            return None
        return self.walls[k]

    def five_upto(self, time: datetime) -> list[Candle]:
        k = bisect.bisect_right(self.five_ends, time)
        return self.five[max(0, k - HISTORY_5M) : k]

    def swings_upto(self, time: datetime) -> list[Swing]:
        k = bisect.bisect_right(self.swing_known, time)
        return self.swings[max(0, k - 50) : k]

    def context_at(self, i: int) -> DayContext | None:
        """The day as known before the window of the reclaim candle `i` opened."""
        first = i - WINDOW + 1
        reclaim = self.candles[i]
        day = self.days.get(reclaim.start.date())
        if day is None or first < 1:
            return None
        before = first - 1
        same = self.candles[before].start.date() == reclaim.start.date()
        return DayContext(
            day_open=day.open,
            sd=day.sd,
            prev_high=day.prev_high,
            prev_low=day.prev_low,
            low=self.day_low[before] if same else None,
            high=self.day_high[before] if same else None,
            until=self.candles[first].start,
            walls=self.walls_at(self.candles[first].start),
        )

    def window(self, i: int) -> list[Candle] | None:
        w = self.candles[i - WINDOW + 1 : i + 1]
        if len(w) < WINDOW or any(a.end != b.start for a, b in itertools.pairwise(w)):
            return None
        return w


# --------------------------------------------------------------------------- signals and trades


@dataclass(frozen=True)
class Found:
    i: int
    signal: SweepSignal


@dataclass(frozen=True)
class Outcome:
    """One shadow trade as the harness's metrics read it (`harness.Result`)."""

    signal: SweepSignal
    trade: LadderTrade
    source: str
    bars: int
    random: bool = False
    r_value: float | None = None
    """A cost variant's result in R (None: the shadow's, taker fees in R)."""
    bp_value: float | None = None

    @property
    def r(self) -> float:
        return self.trade.result_r if self.r_value is None else self.r_value

    @property
    def r_gross(self) -> float:
        return sum(leg.fraction * self.trade.r_at(leg.price) for leg in self.trade.legs)

    @property
    def r_maker_steps(self) -> float:
        """The same with the ladder's steps 1-4 as maker fills (0 % fee on those exits)."""
        t = self.trade
        out = 0.0
        for leg in t.legs:
            fee = t.fee * t.entry + (0.0 if leg.label.startswith("exit") else t.fee * leg.price)
            out += leg.fraction * (t.r_at(leg.price) - fee / t.risk)
        return out

    @property
    def moved_bp(self) -> float:
        """The result per unit before fees, in bp of the entry."""
        t = self.trade
        return sum(leg.fraction * t.sign * (leg.price - t.entry) / t.entry for leg in t.legs) * 1e4

    @property
    def bp(self) -> float:
        if self.bp_value is not None:
            return self.bp_value
        return self.moved_bp - 2 * DEFAULT_SETTINGS.taker_fee * 1e4

    @property
    def maker_steps_bp(self) -> float:
        fee = DEFAULT_SETTINGS.taker_fee * 1e4
        steps = sum(leg.fraction for leg in self.trade.legs if leg.label.startswith("exit"))
        return self.moved_bp - fee - (1 - steps) * fee

    @property
    def mfe_r(self) -> float:
        return self.trade.best_r

    @property
    def mae_r(self) -> float:
        return self.trade.worst_r

    @property
    def entry_time(self) -> datetime:
        return self.trade.entry_time

    @property
    def side(self) -> int:
        return 1 if self.trade.side == "buy" else -1

    @property
    def stop_bp(self) -> float:
        return abs(self.trade.entry - self.trade.initial_stop) / self.trade.entry * 1e4


def detect_all(m: Market, s: DefendedSettings) -> list[Found]:
    """Every sweep reclaim the shadow detector finds, bar by bar (no trade blocks a signal)."""
    out: list[Found] = []
    for i in range(WINDOW, len(m.candles)):
        w = m.window(i)
        if w is None:
            continue
        ctx = m.context_at(i)
        if ctx is None or not sweep.candidates(w, ctx, s):
            continue
        found = sweep.detect(w, ctx, _no_rows, s)
        if found is not None:
            out.append(Found(i, found))
    return out


def _no_rows() -> list[FlowRow]:
    return []  # the research store has no per-second flow


def keep(found: Iterable[Found], fraction: float, aggression: float | None) -> list[Found]:
    """The signals a stricter reclaim keeps: its close position, and its aggression ratio (None:
    not read, a source with no aggressor side)."""
    out = []
    for f in found:
        sig = f.signal
        if sig.close_fraction < fraction:
            continue
        if aggression is not None and not (sig.ours > 0 and sig.ours >= aggression * sig.theirs):
            continue
        out.append(f)
    return out


def simulate(
    m: Market, s: DefendedSettings, i: int, p: simulator.Pending
) -> tuple[LadderTrade | None, int]:
    """The shadow trade of a waiting entry placed at bar `i`'s close: (the closed trade or None,
    the bar where it ended)."""
    n = len(m.candles)
    j = i + 1
    while j < n:
        c = m.candles[j]
        p, outcome = simulator.on_close_pending(p, c, s)
        if outcome == "wait":
            j += 1
            continue
        if outcome != "enter":
            return None, j
        break
    if j >= n:
        return None, n
    entry = m.candles[j]
    rungs = ladder.ladder_levels(
        p.side,
        entry.close,
        m.five_upto(entry.end),
        m.swings_upto(entry.end),
        m.walls_at(entry.end),
        s,
    )
    t = ladder.enter(p, entry, 0.0, "", rungs, s)
    k = j + 1
    while k < n:
        c = m.candles[k]
        five = ladder.is_five_minute_close(c)
        trail = (
            ladder.impulse_open(t.side, m.five_upto(c.end), t.entry_time, s)
            if five and t.runner
            else None
        )
        t, _, _ = ladder.on_close(t, c, m.candles[max(0, k - 10) : k], [], s, trail_to=trail)
        if t.closed:
            return t, k
        if five:
            t = ladder.refresh(
                t,
                ladder.ladder_levels(
                    t.side,
                    t.entry,
                    m.five_upto(c.end),
                    m.swings_upto(c.end),
                    m.walls_at(c.end),
                    s,
                ),
            )
        k += 1
    return None, n  # still open at the end of the data


def run_trades(m: Market, s: DefendedSettings, found: Sequence[Found]) -> list[Outcome]:
    """One trade at a time: a signal while one is open or waiting is not traded."""
    out: list[Outcome] = []
    busy = -1
    for f in found:
        if f.i <= busy:
            continue
        trade, end = simulate(m, s, f.i, sweep.pending(f.signal, s))
        busy = end
        if trade is not None:
            out.append(Outcome(f.signal, trade, m.source, trade.candles))
    return out


def random_trades(
    m: Market, s: DefendedSettings, real: Sequence[Outcome], seed: int = 7
) -> list[Outcome]:
    """For each real trade, `RANDOM_PER_TRADE` bars of the same UTC day at random: the same side,
    an entry stop one tick beyond the bar, the real stop distance, the same ladder."""
    rng = random.Random(seed)
    by_day: dict[date, list[int]] = {}
    for k, c in enumerate(m.candles):
        by_day.setdefault(c.start.date(), []).append(k)
    out: list[Outcome] = []
    for o in real:
        bars = by_day.get(o.trade.entry_time.date(), [])
        distance = abs(o.trade.entry - o.trade.initial_stop) / o.trade.entry
        for _ in range(RANDOM_PER_TRADE):
            if len(bars) < 10:
                break
            k = rng.choice(bars[:-5])
            c = m.candles[k]
            trigger = c.high + s.tick if o.side > 0 else c.low - s.tick
            stop = trigger * (1 - distance) if o.side > 0 else trigger * (1 + distance)
            p = simulator.Pending(
                id=f"R-{k}",
                side=o.trade.side,
                signal_time=c.end,
                level=trigger,
                trigger=trigger,
                stop=stop,
                extreme=stop,
                score=0.0,
                inside_wall_range=False,
                against_gamma=False,
                target=None,
                setup=sweep.SETUP,
            )
            trade, _ = simulate(m, s, k, p)
            if trade is not None:
                out.append(Outcome(o.signal, trade, m.source, trade.candles, random=True))
    return out


# --------------------------------------------------------------------------- the report


@dataclass(frozen=True)
class Cell:
    pct: float
    min_bp: float
    fraction: float
    n: int
    exp_r: float
    exp_bp: float

    @property
    def name(self) -> str:
        return f"day ≥{self.pct:g} %, sweep ≥{self.min_bp:g} bp, close ≥{self.fraction:g}"


def settings_of(pct: float, min_bp: float, aggression: float = 0.0) -> DefendedSettings:
    return DEFAULT_SETTINGS.model_copy(
        update={
            "sweep_extreme_pct": pct,
            "sweep_min_bp": min_bp,
            "sweep_close_fraction": 0.0,
            "sweep_aggression_ratio": aggression,
        }
    )


def before(xs: Sequence[Outcome], when: datetime = OOS_START) -> list[Outcome]:
    return [x for x in xs if x.entry_time < when]


def after(xs: Sequence[Outcome], when: datetime = OOS_START) -> list[Outcome]:
    return [x for x in xs if x.entry_time >= when]


def sigma_band(o: Outcome) -> str:
    beyond = o.signal.beyond_one_sigma
    if beyond is None:
        return "no sigma known"
    return "beyond ±1 sigma" if beyond else "inside ±1 sigma"


def type_table(trades: Sequence[Outcome]) -> list[str]:
    """One row per extreme type: the trades whose signal swept it (a signal that swept two kinds
    of level counts in both rows)."""
    lines = ["", "**Extreme type (a trade counts in each type its signal swept)**", ""]
    lines += summary_header()
    for t in sweep.EXTREME_TYPES:
        lines.append(summary_row(t, summarize([o for o in trades if t in o.signal.types])))
    several = [o for o in trades if len(o.signal.types) > 1]
    lines.append(summary_row("(of them: more than one type)", summarize(several)))
    return lines


def splits_of(trades: Sequence[Outcome]) -> list[str]:
    return [*type_table(trades), *split_tables(trades, KEYS)]


KEYS: list[tuple[str, Callable[[Outcome], str]]] = [
    ("Day beyond ±1 sigma at the sweep's extreme", sigma_band),
    ("Side", lambda o: "long" if o.side > 0 else "short"),
    ("Session (UTC)", lambda o: session(o.entry_time)),
]


def count_table(found: Sequence[Found], title: str) -> list[str]:
    """Signals (traded or not) by extreme type and by ±1 sigma."""
    lines = [
        "",
        f"**{title}**",
        "",
        "| extreme type | signals | of them beyond ±1 sigma | no sigma |",
    ]
    lines.append("|---|---|---|---|")
    for t in sweep.EXTREME_TYPES:
        mine = [f for f in found if t in f.signal.types]
        beyond = sum(1 for f in mine if f.signal.beyond_one_sigma)
        unknown = sum(1 for f in mine if f.signal.beyond_one_sigma is None)
        lines.append(f"| {t} | {len(mine)} | {beyond} | {unknown} |")
    lines.append(
        f"| **all** | {len(found)} | {sum(1 for f in found if f.signal.beyond_one_sigma)} | "
        f"{sum(1 for f in found if f.signal.beyond_one_sigma is None)} |"
    )
    return lines


def exits(trades: Sequence[Outcome]) -> str:
    counts: dict[str, int] = {}
    for o in trades:
        last = o.trade.legs[-1].label if o.trade.legs else "none"
        counts[last] = counts.get(last, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))


def steps_reached(trades: Sequence[Outcome]) -> str:
    n = len(trades) or 1
    parts = []
    for step in range(1, 5):
        k = sum(1 for o in trades if o.trade.steps_done >= step)
        parts.append(f"exit {step} {k / n * 100:.0f} %")
    runners = sum(1 for o in trades if o.trade.runner)
    return ", ".join(parts) + f", runner {runners / n * 100:.0f} %"


def study(store: ResearchStore, case_dir: Path | None) -> tuple[str, list[Finding], str, str]:
    dvol_t, dvol = store.load_dvol()
    walls = load_walls(store.root)
    spot_bars = store.load(BINANCE_SPOT, THIRTY_S)
    spot = Market(BINANCE_SPOT, walls, context(spot_bars, dvol_t, dvol))
    perp_bars = store.load(DERIBIT_PERP, THIRTY_S)
    perp = Market(DERIBIT_PERP, walls, context(perp_bars, dvol_t, dvol)) if len(perp_bars) else None
    findings: list[Finding] = []
    lines = [
        f"Data: Binance spot {len(spot.candles):,} bars of 30 s "
        f"({spot.candles[0].start:%Y-%m-%d} → {spot.candles[-1].end:%Y-%m-%d %H:%M} UTC, no "
        f"aggressor side), {len(spot.days)} days with a 00:00 bar; Deribit BTC-PERPETUAL "
        + (
            f"{len(perp.candles):,} bars ({perp.candles[0].start:%Y-%m-%d} → "
            f"{perp.candles[-1].end:%Y-%m-%d %H:%M} UTC, buys and sells per bar)"
            if perp
            else "none"
        )
        + f"; walls {len(walls):,} hourly rows from "
        + (f"{walls[0].time:%Y-%m-%d}" if walls else "nowhere")
        + f". In sample: before {OOS_START:%Y-%m-%d}; out of sample: from it, run once.",
        "",
        "### In sample (Binance spot): the grid",
        "",
        "The defaults (day ≥1.5 %, sweep ≥3 bp, close ≥0.6) are one of the cells. The aggression "
        "condition is off on Binance (no aggressor side). Score = in-sample expectancy in R; cells "
        f"with fewer than {MIN_TRADES} in-sample trades are not chosen.",
        "",
        "| cell | signals | trades | E [R] | E [bp] |",
        "|---|---|---|---|---|",
    ]
    found_spot: dict[tuple[float, float], list[Found]] = {}
    cells: list[Cell] = []
    for pct in GRID_PCT:
        for min_bp in GRID_MIN_BP:
            found_spot[(pct, min_bp)] = detect_all(spot, settings_of(pct, min_bp))
            for fraction in GRID_FRACTION:
                kept = keep(found_spot[(pct, min_bp)], fraction, None)
                trades = before(run_trades(spot, settings_of(pct, min_bp), kept))
                s = summarize(trades)
                n_sig = len([f for f in kept if f.signal.time < OOS_START])
                if s is None:
                    lines.append(
                        f"| day ≥{pct:g} %, sweep ≥{min_bp:g} bp, close ≥{fraction:g} | "
                        f"{n_sig} | 0 | | |"
                    )
                    continue
                cells.append(Cell(pct, min_bp, fraction, s.n, s.expectancy_r, s.expectancy_bp))
                lines.append(
                    f"| {cells[-1].name} | {n_sig} | {s.n} | {s.expectancy_r:+.3f} | "
                    f"{s.expectancy_bp:+.1f} |"
                )
    eligible = [c for c in cells if c.n >= MIN_TRADES] or cells
    chosen = max(eligible, key=lambda c: c.exp_r)
    default = (
        DEFAULT_SETTINGS.sweep_extreme_pct,
        DEFAULT_SETTINGS.sweep_min_bp,
        DEFAULT_SETTINGS.sweep_close_fraction,
    )
    lines += ["", f"**Chosen (in sample):** {chosen.name}.", ""]

    def spot_run(pct: float, min_bp: float, fraction: float) -> list[Outcome]:
        s = settings_of(pct, min_bp)
        return run_trades(spot, s, keep(found_spot[(pct, min_bp)], fraction, None))

    chosen_trades = spot_run(chosen.pct, chosen.min_bp, chosen.fraction)
    default_trades = spot_run(*default)
    rnd = random_trades(spot, settings_of(chosen.pct, chosen.min_bp), chosen_trades)
    rows: list[tuple[str, list[Outcome], str]] = [
        ("chosen cell, in sample", before(chosen_trades), "the grid chose it"),
        ("random stop entries (same stop, same ladder), in sample", before(rnd), "baseline"),
        ("defaults, in sample", before(default_trades), "the shadow's settings"),
        ("**chosen cell, OUT OF SAMPLE**", after(chosen_trades), "run once"),
        ("random stop entries, out of sample", after(rnd), "baseline"),
        ("**defaults, OUT OF SAMPLE**", after(default_trades), "run once"),
    ]
    perp_rows: list[tuple[str, list[Outcome], str]] = []
    perp_found: list[Found] = []
    perp_default: list[Outcome] = []
    if perp is not None:
        agg = DEFAULT_SETTINGS.sweep_aggression_ratio
        for name, (pct, min_bp, fraction) in (
            ("chosen cell", (chosen.pct, chosen.min_bp, chosen.fraction)),
            ("defaults", default),
        ):
            st = settings_of(pct, min_bp)
            raw = detect_all(perp, st)
            if name == "defaults":
                perp_found = keep(raw, fraction, agg)
            with_flow = run_trades(perp, st, keep(raw, fraction, agg))
            no_flow = run_trades(perp, st, keep(raw, fraction, None))
            if name == "defaults":
                perp_default = with_flow
            perp_rows += [
                (
                    f"Deribit, {name}, aggression ≥{agg:g}x (the full definition)",
                    with_flow,
                    "second look",
                ),
                (f"Deribit, {name}, aggression not read", no_flow, "diagnostic"),
            ]
        perp_rows.append(
            (
                "Deribit, random stop entries vs the defaults",
                random_trades(perp, settings_of(*default[:2]), perp_default),
                "baseline",
            )
        )
    lines += ["### The chosen cell and the defaults: in sample, then out of sample (once)", ""]
    lines += [*summary_header()]
    for name, chunk, _ in rows:
        lines.append(summary_row(name, summarize(chunk)))
    if perp_rows:
        lines += ["", "### Deribit BTC-PERPETUAL (all inside the out-of-sample months)", ""]
        lines += [*summary_header()]
        for name, chunk, _ in perp_rows:
            lines.append(summary_row(name, summarize(chunk)))
    all_trades = chosen_trades
    lines += [
        "",
        "Exits (chosen cell, Binance, all months): last exit "
        + exits(all_trades)
        + "; reached "
        + steps_reached(all_trades)
        + ".",
    ]
    if perp_default:
        lines.append(
            "Exits (defaults, Deribit): last exit "
            + exits(perp_default)
            + "; reached "
            + steps_reached(perp_default)
            + "."
        )
    lines += ["", "### Costs (chosen cell, Binance, all months)", "", *summary_header()]
    gross = [replace_r(o, o.r_gross, o.moved_bp) for o in all_trades]
    maker = [replace_r(o, o.r_maker_steps, o.maker_steps_bp) for o in all_trades]
    lines.append(summary_row("no fees", summarize(gross)))
    lines.append(summary_row("taker 0.05 % on every fill (the default)", summarize(all_trades)))
    lines.append(summary_row("maker (0 %) steps 1-4, taker entry and stops", summarize(maker)))
    lines += ["", "### Counts by extreme type and by ±1 sigma (signals, traded or not)"]
    lines += count_table(
        found_spot[(default[0], default[1])],
        "Binance, the defaults' detection (all months, before the close filter)",
    )
    if perp_found:
        lines += count_table(perp_found, "Deribit, the defaults (with the aggression filter)")
    lines += [
        "",
        "### Splits, the defaults, Binance in sample",
        *splits_of(before(default_trades)),
    ]
    lines += [
        "",
        "### Splits, the defaults, Binance out of sample",
        *splits_of(after(default_trades)),
    ]
    if perp_default:
        lines += ["", "### Splits, the defaults, Deribit", *splits_of(perp_default)]
    case_text, case_r = (
        named_case(case_dir) if case_dir is not None else ("No case folder given.", None)
    )
    lines += ["", "### The named case: 2026-12-20 03:08:30 UTC", "", case_text]
    for name, chunk, note in [*rows, *perp_rows]:
        s = summarize(chunk)
        if s is None:
            continue
        clean = name.replace("**", "")
        findings.append(
            finding(f"{clean}: expectancy", s.expectancy_r, "R", s.n, *s.ci_r, f"{note}; 95 % CI")
        )
        findings.append(finding(f"{clean}: expectancy", s.expectancy_bp, "bp", s.n, note=note))
        findings.append(finding(f"{clean}: win rate", s.win_rate, "rate", s.n, note=note))
    if case_r is not None:
        findings.append(
            finding(
                "the named case 2026-12-20 03:08:30 UTC, shadow replay",
                case_r,
                "R",
                1,
                note="the owner's case, replayed by the shadow runner",
            )
        )
    for label, group in (
        ("Binance, defaults", found_spot[(default[0], default[1])]),
        ("Deribit, defaults with aggression", perp_found),
    ):
        for t in sweep.EXTREME_TYPES:
            mine = [f for f in group if t in f.signal.types]
            findings.append(
                finding(
                    f"{label}: signals sweeping a {t}",
                    len(mine),
                    "count",
                    len(mine),
                    note="all months, traded or not",
                )
            )
    for name, chunk in (
        ("defaults, out of sample, day beyond ±1 sigma", after(default_trades)),
        ("Deribit defaults, day beyond ±1 sigma", perp_default),
    ):
        far = summarize([o for o in chunk if o.signal.beyond_one_sigma])
        if far is not None:
            findings.append(
                finding(f"{name}: expectancy", far.expectancy_r, "R", far.n, *far.ci_r, "95 % CI")
            )
    oos = summarize(after(default_trades))
    perp_s = summarize(perp_default)
    verdict = _verdict(oos, perp_s)
    return "\n".join(lines), findings, verdict[0], verdict[1]


def _verdict(oos: Any, perp: Any) -> tuple[str, str]:
    def holds(s: Any) -> bool:
        return s is not None and s.n >= MIN_TRADES and s.ci_r[0] > 0

    def say(s: Any) -> str:
        if s is None:
            return "no trades"
        return f"{s.expectancy_r:+.2f} R ({s.expectancy_bp:+.1f} bp) over {s.n} trades"

    if holds(oos) and (perp is None or perp.expectancy_r > 0):
        status = "supported"
    elif oos is not None and oos.n >= MIN_TRADES and oos.ci_r[1] < 0:
        status = "rejected"
    else:
        status = "inconclusive"
    summary = (
        f"Out of sample (Binance, the defaults): {say(oos)}; Deribit with aggression: {say(perp)}."
        f" Status: {status}."
    )
    return status, summary


def replace_r(o: Outcome, r: float, bp: float) -> Outcome:
    """The same trade with another result (the cost variants)."""
    return replace(o, r_value=r, bp_value=bp)


def load_walls(root: Path) -> list[WallRow]:
    store = WallStore(root)
    folder = root / "walls" / "BTC" / "60m"
    out: list[WallRow] = []
    for path in sorted(folder.glob("*.parquet")):
        out += store.read("BTC", date.fromisoformat(path.stem), timedelta(hours=1))
    return out


# --------------------------------------------------------------------------- the named case


def named_case(folder: Path) -> tuple[str, float | None]:
    """The shadow runner's own replay of the owner's day, from the monitor's recording (the
    research store ends on 2026-12-19): the 30 s and 5-minute candles, the walls rows and the
    day's sigma, in a scratch store."""
    from agentic_daytrade_lab.bot.journal import BotJournal
    from agentic_daytrade_lab.bot.stores import Stores
    from agentic_daytrade_lab.data.store import CandleStore, SigmaStore
    from agentic_daytrade_lab.shadow.runner import replay, shadow_lines
    from agentic_daytrade_lab.shadow.settings import FixedDefended

    c30 = _case_candles(folder / "btc_perpetual_30s_2026-12-20.csv", THIRTY_S)
    c5 = _case_candles(folder / "btc_perpetual_5m_2026-12-19_20.csv", FIVE_MIN)
    walls = _case_walls(folder / "walls_2026-12-20_0300.json")
    if not c30:
        return f"The case's candles are not in {folder}.", None
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        CandleStore(root).write("BTC-PERPETUAL", c30)
        CandleStore(root).write("BTC-PERPETUAL", c5)
        SigmaStore(root).write(CASE_SIGMA)
        WallStore(root).write_day("BTC", CASE_SIGMA.day, walls)
        journal = BotJournal(root, "BTC")
        stores = Stores(root, "BTC", "BTC-PERPETUAL")
        replay(stores, journal, FixedDefended(), CASE_START, CASE_END, flow=lambda a, b: [])
        lines = [r for r in shadow_lines(journal, CASE_SIGMA.day) if str(r["id"]).startswith("W-")]
    if not lines:
        return "The shadow found no sweep reclaim on the case's candles.", None
    first = lines[0]
    mine = [r for r in lines if r["id"] == first["id"]]
    out = [
        "Replayed by the shadow runner itself (`shadow/runner.py`, the default settings) on the "
        "monitor's recording of that morning (the research store ends on 2026-12-19); no "
        "per-second flow was kept, so the reclaim's aggression is the candle's.",
        "",
        f"- **Signal** {first['time'][11:19]} UTC, {first['side']}: {first['reason']}.",
    ]
    for r in mine[1:]:
        when = str(r["time"])[11:19]
        if r["event"] == "shadow entry":
            out.append(
                f"- **Entry** {when}: {r['price']:,.1f}, stop {r['stop']:,.1f}, R {r['risk']:,.1f} "
                f"USD incl. fees. {r['reason']}."
            )
        elif r["event"] == "shadow update":
            out.append(f"- Stop {r['old_stop']:,.1f} → {r['stop']:,.1f} at {when} ({r['reason']}).")
        elif r["event"] == "shadow exit":
            tail = (
                f"; **result {r['result_r']:+.2f} R**, MFE {r['mfe_r']:.2f} R, "
                f"MAE {r['mae_r']:.2f} R"
                if r.get("final")
                else ""
            )
            note = f" ({r['note']})" if r.get("note") else ""
            out.append(
                f"- {r['exit']} {r['fraction'] * 100:.0f} % at {r['price']:,.1f}, {when}: "
                f"{r['r']:+.3f} R{note}{tail}."
            )
    others = sorted({r["id"] for r in lines} - {first["id"]})
    if others:
        out.append(
            f"- Later that morning: {len(others)} other sweep signal(s) ({', '.join(others)})."
        )
    final = [r for r in mine if r["event"] == "shadow exit" and r.get("final")]
    return "\n".join(out), (float(final[-1]["result_r"]) if final else None)


def _case_candles(path: Path, interval: timedelta) -> list[Candle]:
    if not path.exists():
        return []
    with path.open() as rows:
        return [
            Candle(
                datetime.fromisoformat(raw["start"]),
                interval,
                float(raw["open"]),
                float(raw["high"]),
                float(raw["low"]),
                float(raw["close"]),
                float(raw["buy_volume"]),
                float(raw["sell_volume"]),
                100,
            )
            for raw in csv.DictReader(rows)
        ]


def _case_walls(path: Path) -> list[WallRow]:
    if not path.exists():
        return []
    out = []
    for raw in json.loads(path.read_text()):

        def ranked(side: str, raw: dict[str, Any] = raw) -> list[RankedWall]:
            return [
                RankedWall(w["rank"], w["wall"], w["low"], w["high"], w["gex"], w["oi"])
                for w in raw[side]
            ]

        calls, puts = ranked("call"), ranked("put")
        out.append(
            WallRow(
                time=datetime.fromisoformat(raw["computed_at"].replace("Z", "+00:00")),
                asset="BTC",
                spot=None,
                expiry=None,
                call_wall=calls[0].strike if calls else None,
                put_wall=puts[0].strike if puts else None,
                call_low=calls[0].low if calls else None,
                call_high=calls[0].high if calls else None,
                put_low=puts[0].low if puts else None,
                put_high=puts[0].high if puts else None,
                flip=raw.get("flip"),
                regime=raw.get("regime"),
                score=None,
                call_walls=calls,
                put_walls=puts,
            )
        )
    return out


def run(store: ResearchStore, report: Path | None, case_dir: Path | None) -> int:
    if not store.days(BINANCE_SPOT, THIRTY_S):
        print("no 30 s bars: run `adl-research import` first")
        return 1
    text, findings, status, summary = study(store, case_dir)
    print(text)
    sidecar = {
        "study": "sweep-reclaim",
        "title": "Sweep beyond an extreme and a fast reclaim (#204)",
        "status": status,
        "summary": summary,
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0
