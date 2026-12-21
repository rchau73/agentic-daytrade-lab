"""#231: #194 redone on a 1 % grid: the open (0 %) and its ±1 / ±2 / ±3 % levels.

The levels are a parameter (`adl-research open-ranges --levels 0,1,2,3`: a symmetric grid in %,
0 = the 00:00 UTC open itself). Each level is a **trade zone of ± 0.30 % of the level's price**
(the wall ranges' convention: [L - 0.30 % x L, L + 0.30 % x L]; the owner, 2026-12-21). One
sensitivity, declared before the run: ± 0.15 % (in case "0.3 %" meant the total width). Nothing
else is varied and nothing is chosen: both are read once, in and out of sample.

**Controls** (#157/#194, scaled to the grid): every level moved 0.10-0.50 points from it on a
random side (so never closer than half the grid, 0.5 points, to the next level); the open's
controls fall on both sides. Three seeds.

1. **Reversal points?** #157's event study (`open_levels.touches`) on the two-year 5-minute
   export: a 5-minute candle reaches the level from the close before it; a **reversal** is the
   price coming back w (the zone's half-width, 0.30 % or 0.15 % of the level) from the level
   before a 5-minute close beyond it; such a close is a **break**. Per level and pooled, by
   session, by whether the level lies beyond ±1 sigma (DVOL at 00:00) from the open and by first
   vs later touch of the day; with how often each level is **reached** at all.
2. **As trades:** the bot's own playbook (`playbook_replay.Replay`: E4's decision, the slices'
   stop entries with the flow gate where the perpetual's aggression is on disk, one exit per
   slice with the break-even that pays its fees, the breakout add, the constitution's B and
   C2-C5, taker fees on every taker fill) on **% walls** (`PctWalls`): at each 5-minute close,
   the levels below the previous 5-minute close are the put walls (support: look to buy) and
   those above it the call walls (resistance: look to sell), the nearest three of each ranked
   1-3, each its zone. So X5 is the next level toward the open, then the open (the next range
   in the trade's direction, then the one after for the runner). A research floor: the trade's
   stop at least **25 bp** from the decision's close (`ReplayConfig.min_stop_bp`). Per trade
   with C3-C5 out of the way (the edge, with controls), and the account with them.

Walk-forward: in sample before 2026-10-20, out of sample from it (#194's split), read once.
"""

import itertools
import json
import math
import random
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import open_levels
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook import open_pct
from agentic_daytrade_lab.research.playbook_replay import (
    Replay,
    ReplayConfig,
    ReplayTrade,
    Run,
    Series,
    build_series,
    dvol_at_midnight,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    Finding,
    ResearchStore,
    finding,
)

DAY = 86400
GRID = (0.0, 1.0, 2.0, 3.0)
ZONES = (0.30, 0.15)
"""The zone's half-width in % of the level: the main configuration first, then the sensitivity."""
MAIN_ZONE = ZONES[0]
CONTROL_RANGE = (0.10, 0.50)
CONTROL_SEEDS = (1, 2, 3)
EVENT_SEED = 231
EVENT_CONTROLS = 3
MIN_STOP_BP = 25.0
OOS = date(2026, 10, 20)
FIRST = date(2026, 5, 20)  # the first complete day of the 30 s Binance export
LAST = date(2026, 12, 19)
RANKS = 3
START = "<!-- open-1pct-grid:start -->"
END = "<!-- open-1pct-grid:end -->"
SIDECAR = "open-pct-ranges-1pct-grid.json"


def parse_levels(text: str) -> tuple[float, ...]:
    """ "0,1,2,3" → (0.0, 1.0, 2.0, 3.0): the grid's magnitudes, sorted, each once."""
    out = sorted({abs(float(x)) for x in text.split(",") if x.strip()})
    if not out:
        raise ValueError("no levels")
    return tuple(out)


def level_name(pct: float) -> str:
    return "0 % (the open)" if abs(pct) < 1e-9 else f"{pct:+g} %"


# --------------------------------------------------------------------------- % walls


@dataclass
class PctWalls:
    """The open's % levels (or, with a seed, their controls) as the replay's walls row.

    At each 5-minute close (and at the first bar of a day), the levels below the previous
    5-minute close are the put walls and those above it the call walls, nearest first, ranked
    1-`RANKS`; each range is the level ± `zone` % of its price. The regime is positive (buys and
    sells both, as #194's proxy). The day's open is the open of its 00:00 30 s bar; a day without
    one has no row.
    """

    series: Series
    levels: Sequence[float]
    zone: float
    seed: int | None = None
    control_range: tuple[float, float] = CONTROL_RANGE
    name: str = "the open's % levels"
    band: dict[tuple[int, float], float] = field(default_factory=dict)
    """(day, a wall's price rounded to 0.01) → the % level it stands for (a control: its own)."""

    def __post_init__(self) -> None:
        t = self.series.bars.t
        o = self.series.bars.o
        midnight = np.flatnonzero(t % DAY == 0)
        self.opens: dict[int, float] = {int(t[k]) // DAY: float(o[k]) for k in midnight}
        self.signed = open_levels.grid_pcts(self.levels)
        self.reset()

    def reset(self) -> None:
        self.current: WallRow | None = None
        self.day = -1
        self.approach: float | None = None

    def prices(self, d: int) -> list[tuple[float, float]]:
        """(the % level it stands for, price) of day `d`'s levels or controls."""
        o = self.opens[d]
        out = []
        for pct in self.signed:
            moved = open_pct(pct, d, self.seed, self.control_range)
            price = o * (1 + moved / 100)
            self.band[(d, round(price, 2))] = pct
            out.append((pct, price))
        return out

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        d = int(self.series.bars.t[k]) // DAY
        if five or d != self.day:
            self.day = d
            self.current = self._build(d, now) if self.approach is not None else None
            if five:
                self.approach = close
        return self.current, self.current is not None

    def _build(self, d: int, now: datetime) -> WallRow | None:
        if d not in self.opens or self.approach is None:
            return None
        ref = self.approach
        levels = [p for _, p in self.prices(d)]
        below = sorted((p for p in levels if p < ref), reverse=True)[:RANKS]
        above = sorted(p for p in levels if p > ref)[:RANKS]

        def ranked(ps_: list[float]) -> list[RankedWall]:
            w = self.zone / 100
            return [RankedWall(i + 1, p, p * (1 - w), p * (1 + w)) for i, p in enumerate(ps_)]

        calls, puts = ranked(above), ranked(below)
        return WallRow(
            time=now,
            asset="BTC",
            spot=None,
            expiry=None,
            call_wall=calls[0].strike if calls else None,
            put_wall=puts[0].strike if puts else None,
            call_low=calls[0].low if calls else None,
            call_high=calls[0].high if calls else None,
            put_low=puts[0].low if puts else None,
            put_high=puts[0].high if puts else None,
            flip=None,
            regime=POSITIVE,
            score=None,
            call_walls=calls,
            put_walls=puts,
            day_type="open % levels",
            half_width_pct=self.zone,
        )

    def level_of(self, t: ReplayTrade) -> str:
        if t.wall is None:
            return "continuation"
        d = int(t.decided_at.timestamp() - 1) // DAY
        pct = self.band.get((d, round(t.wall, 2)))
        return "unknown" if pct is None else level_name(pct)


# --------------------------------------------------------------------------- 1. the event study


@dataclass(frozen=True)
class EventResult:
    lines: list[str]
    findings: list[Finding]
    reach: dict[str, float]
    summary: dict[str, Any]


def _sigma_by_day(
    days: Sequence[open_levels.DayData], dvol_t: Any, dvol: Any
) -> dict[date, float | None]:
    out: dict[date, float | None] = {}
    for d in days:
        n = int(datetime(d.day.year, d.day.month, d.day.day, tzinfo=UTC).timestamp()) // DAY
        dv = dvol_at_midnight(dvol_t, dvol, n)
        out[d.day] = None if dv is None else d.open * dv / 100 / math.sqrt(365)
    return out


def reached(days: Sequence[open_levels.DayData], levels: Sequence[float]) -> dict[str, float]:
    """Per level, the share of days the price reached it: the day's high at or above a level
    above the open (its low at or below one below it); the open itself only when the price came
    back to it after the first 5-minute candle (a candle, or the gap from the close before it,
    spanning it)."""
    out: dict[str, float] = {}
    if not days:
        return out
    for pct in open_levels.grid_pcts(levels):
        hit = 0
        for d in days:
            price = d.open * (1 + pct / 100)
            cs = d.candles
            if pct > 0:
                hit += max(c.high for c in cs) >= price
            elif pct < 0:
                hit += min(c.low for c in cs) <= price
            else:
                hit += any(
                    min(c.low, p.close) <= price <= max(c.high, p.close)
                    for p, c in itertools.pairwise(cs[1:])
                ) or (len(cs) > 1 and cs[1].low <= price <= cs[1].high)
        out[level_name(pct)] = hit / len(days)
    return out


def _labels(
    t: open_levels.Touch,
    first: dict[tuple[object, float], datetime],
    sigma: dict[date, float | None],
) -> dict[str, str]:
    s = sigma.get(t.day)
    o = t.level.price / (1 + t.level.pct / 100)
    beyond = (
        "sigma unknown"
        if s is None
        else "level beyond ±1 sigma"
        if abs(t.level.price - o) > s
        else "level inside ±1 sigma"
    )
    is_first = first[(t.day, t.level.price)] == t.time
    return {
        "all": "all",
        "level": level_name(t.level.band),
        "touch": "first touch of the day" if is_first else "later touch",
        "sigma": beyond,
        "session": session(t.time),
    }


GROUPS = ("all", "level", "touch", "sigma", "session")


def _cell(a: open_levels.Rate, b: open_levels.Rate) -> str:
    ci = open_levels.difference_ci(a, b)

    def rate(r: open_levels.Rate) -> str:
        return "-" if r.rate is None else f"{r.rate * 100:.1f} %"

    diff = "-" if ci is None else f"{ci[0] * 100:+.1f} ({ci[1] * 100:+.1f}, {ci[2] * 100:+.1f})"
    return (
        f"{rate(a)} ({a.resolved:,}) | {rate(b)} ({b.resolved:,}) | {diff} | "
        f"{open_levels.verdict(a, b)}"
    )


def event_study(five: Bars, dvol_t: Any, dvol: Any, levels: Sequence[float] = GRID) -> EventResult:
    days = open_levels.days_from_bars(five)
    sigma = _sigma_by_day(days, dvol_t, dvol)
    reach = reached(days, levels)
    n_in = sum(1 for d in days if d.day < OOS)
    lines = [
        f"{len(days)} complete UTC days of 5-minute Binance spot candles ({days[0].day} → "
        f"{days[-1].day}; in sample {n_in} days before {OOS}, out of sample {len(days) - n_in}). "
        f"{EVENT_CONTROLS} controls per level, {CONTROL_RANGE[0]:.2f}-{CONTROL_RANGE[1]:.2f} "
        f"points from it on a random side, seed {EVENT_SEED}.",
        "",
        "**How often each level is reached** (share of days: the day's high or low reached it; the "
        "open, the price came back to it after 00:05):",
        "",
        "| level | days reached | share |",
        "|---|---|---|",
    ]
    for name, share in reach.items():
        hit = round(share * len(days))
        lines.append(f"| {name} | {hit:,} of {len(days)} | {share * 100:.0f} % |")
    lines.append("")
    findings: list[Finding] = []
    summary: dict[str, Any] = {"reached": reach, "reversal": {}}
    for w in ZONES:
        rng = random.Random(EVENT_SEED)
        cases: list[open_levels.Touch] = []
        for day in days:
            lv = open_levels.day_levels(day.open, rng, EVENT_CONTROLS, levels, CONTROL_RANGE)
            cases += open_levels.touches(day, lv, w)
        first: dict[tuple[object, float], datetime] = {}
        for t in sorted(cases, key=lambda t: t.time):
            first.setdefault((t.day, t.level.price), t.time)
        labels = [_labels(t, first, sigma) for t in cases]
        role = (
            "main: the zone ± 0.30 % of the level's price"
            if w == MAIN_ZONE
            else ("secondary sensitivity: ± 0.15 %")
        )
        lines += [
            f"**Reversal = {w:.2f} % of the level back from it ({role})**",
            "",
            "| split | in: % levels (resolved) | in: controls (resolved) | in: difference, pts "
            "(95 % CI) | in: verdict | out: % levels (resolved) | out: controls (resolved) "
            "| out: difference, pts (95 % CI) | out: verdict |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        per_w: dict[str, Any] = {}
        for g in GROUPS:
            buckets: dict[str, dict[str, list[list[open_levels.Touch]]]] = {}
            for t, lab in zip(cases, labels, strict=True):
                b = buckets.setdefault(lab[g], {"in": [[], []], "out": [[], []]})
                side = b["in" if t.day < OOS else "out"]
                side[1 if t.level.control else 0].append(t)
            for name in sorted(buckets, key=_order):
                cells = []
                for half in ("in", "out"):
                    a = open_levels.rate(buckets[name][half][0])
                    c = open_levels.rate(buckets[name][half][1])
                    cells.append(_cell(a, c))
                    ci = open_levels.difference_ci(a, c)
                    if g in ("all", "level") and ci is not None:
                        key = f"{name}, {'in' if half == 'in' else 'out of'} sample"
                        per_w[key] = {
                            "rate": a.rate,
                            "controls": c.rate,
                            "diff": ci[0],
                            "low": ci[1],
                            "high": ci[2],
                            "n": a.resolved,
                            "verdict": open_levels.verdict(a, c),
                        }
                        if g == "all":
                            findings.append(
                                finding(
                                    f"reversal rate minus controls, ±{w:.2f} % zone, {key}",
                                    ci[0],
                                    "rate",
                                    a.resolved,
                                    ci[1],
                                    ci[2],
                                    "5-minute touches; 95 % CI",
                                )
                            )
                lines.append(f"| {name} | {cells[0]} | {cells[1]} |")
        summary["reversal"][f"{w:.2f}"] = per_w
        lines.append("")
    return EventResult(lines, findings, reach, summary)


def _order(name: str) -> tuple[int, float, str]:
    if name == "all":
        return (0, 0.0, name)
    if name.endswith("%") or name.startswith("0 %"):
        try:
            return (1, -float(name.split()[0]), name)
        except ValueError:
            pass
    return (2, 0.0, name)


# --------------------------------------------------------------------------- 2. the trades


@dataclass(frozen=True)
class TradeRuns:
    zone: float
    real: Run
    controls: list[Run]
    account: Run
    level_of: Callable[[ReplayTrade], str]
    control_level_of: Sequence[Callable[[ReplayTrade], str]]


def replay_config(zone: float) -> ReplayConfig:
    return ReplayConfig(name=f"the open's % levels ±{zone:.2f} %", min_stop_bp=MIN_STOP_BP)


def run_trades(
    series: Series,
    dvol_t: Any,
    dvol: Any,
    levels: Sequence[float],
    zone: float,
    first: date = FIRST,
    last: date = LAST,
) -> TradeRuns:
    start = first_bar_at(series, datetime(first.year, first.month, first.day, tzinfo=UTC))
    after = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    end = first_bar_at(series, after)
    cfg = replay_config(zone)

    def one(seed: int | None, limits: bool) -> tuple[Run, PctWalls]:
        walls = PctWalls(series, levels, zone, seed)
        rep = Replay(series, walls, dvol_t, dvol, cfg, None if limits else ps.NO_LIMITS)
        return rep.run(start, end), walls

    real, rw = one(None, False)
    controls = [one(s, False) for s in CONTROL_SEEDS]
    account, _ = one(None, True)
    runs, walls = [c for c, _ in controls], [w.level_of for _, w in controls]
    return TradeRuns(zone, real, runs, account, rw.level_of, walls)


def in_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in trades if t.entries and t.entry_time.date() < OOS]


def out_of_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in trades if t.entries and t.entry_time.date() >= OOS]


def _ctrl(r: TradeRuns) -> list[ReplayTrade]:
    return [t for run in r.controls for t in run.filled]


def account_lines(
    run: Run, first: date = FIRST, last: date = LAST
) -> tuple[list[str], dict[str, Any]]:
    days = [d for d in run.days if first <= d.date <= last]
    lines = [
        "| | days | with a trade | mean % of B | median | days up | at C3 (≤ -0.45 %) | C4 "
        "reached | days under C5's lock | total BTC |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    out: dict[str, Any] = {}
    for name, sel in (
        ("in sample", [d for d in days if d.date < OOS]),
        ("out of sample", [d for d in days if d.date >= OOS]),
    ):
        xs = [d.pnl_pct_b for d in sel if math.isfinite(d.pnl_pct_b)]
        if not xs:
            continue
        row = {
            "days": len(sel),
            "traded": sum(1 for d in sel if d.trades),
            "mean_pct_b": statistics.fmean(xs),
            "median_pct_b": statistics.median(xs),
            "days_up": sum(x > 0 for x in xs),
            "at_c3": sum(1 for d in sel if d.low_pct_b <= -0.45),
            "c4": sum(1 for d in sel if d.c4),
            "c5_lock": sum(1 for d in sel if d.c5 and d.trades == 0),
            "total_btc": sum(d.pnl_btc for d in sel),
        }
        out[name] = row
        lines.append(
            f"| {name} | {row['days']} | {row['traded']} | {row['mean_pct_b']:+.3f} "
            f"| {row['median_pct_b']:+.3f} | {row['days_up']} | {row['at_c3']} | {row['c4']} "
            f"| {row['c5_lock']} | {row['total_btc']:+.5f} |"
        )
    return lines, out


def _bp(ts: Sequence[ReplayTrade]) -> str:
    s = ps.stats(ts)
    return "-" if s is None else f"{s.bp:+.1f}"


def trade_lines(r: TradeRuns) -> tuple[list[str], list[Finding], dict[str, Any]]:
    role = "main" if r.zone == MAIN_ZONE else "secondary sensitivity"
    real, ctrl = r.real.filled, _ctrl(r)
    lines = [
        f"#### Zone ± {r.zone:.2f} % of the level's price ({role})",
        "",
        "**Per trade, C3-C5 out of the way** (R and bp net of every fill's fee; controls: 3 seeds "
        "pooled)",
        "",
        *ps.table(
            [
                ("% levels, in sample", in_sample(real)),
                ("controls, in sample", in_sample(ctrl)),
                ("**% levels, out of sample**", out_of_sample(real)),
                ("controls, out of sample", out_of_sample(ctrl)),
            ]
        ),
        "",
        "**By level** (E [bp] per trade, n in brackets)",
        "",
        "| level | in: % levels | in: controls | out: % levels | out: controls |",
        "|---|---|---|---|---|",
    ]
    by_real: dict[str, list[ReplayTrade]] = {}
    for t in real:
        by_real.setdefault(r.level_of(t), []).append(t)
    by_ctrl: dict[str, list[ReplayTrade]] = {}
    for run, lo in zip(r.controls, r.control_level_of, strict=True):
        for t in run.filled:
            by_ctrl.setdefault(lo(t), []).append(t)
    for name in sorted(set(by_real) | set(by_ctrl), key=_order):
        a, c = by_real.get(name, []), by_ctrl.get(name, [])
        cells = [f"{_bp(f(x))} ({len(f(x)):,})" for f in (in_sample, out_of_sample) for x in (a, c)]
        lines.append(f"| {name} | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} |")
    lines += [
        "",
        "**By session** (E [bp], n)",
        "",
        "| session | in: % levels | in: controls | out: % levels | out: controls |",
        "|---|---|---|---|---|",
    ]
    for name in sorted({session(t.entry_time) for t in real + ctrl}):
        cells = []
        for sample in (in_sample, out_of_sample):
            for x in (real, ctrl):
                ts = sample([t for t in x if session(t.entry_time) == name])
                cells.append(f"{_bp(ts)} ({len(ts):,})")
        lines.append(f"| {name} | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} |")
    acc, acc_sum = account_lines(r.account)
    lines += [
        "",
        "**The account with C3-C5** (the % levels; day P&L in % of that day's B; C3 -0.5 %, C4 "
        "+1 %, C5 -1.5 % a week)",
        "",
        *acc,
        "",
    ]
    findings: list[Finding] = []
    summary: dict[str, Any] = {"account": acc_sum}
    for part, sel in (("in sample", in_sample), ("out of sample", out_of_sample)):
        for who, ts in (("% levels", real), ("controls", ctrl)):
            s = ps.stats(sel(ts))
            if s is None:
                continue
            summary[f"{who}, {part}"] = {
                "n": s.n,
                "win": s.win,
                "r": s.r,
                "bp": s.bp,
                "bp_low": s.bp_ci[0],
                "bp_high": s.bp_ci[1],
                "gross_bp": s.gross_bp,
            }
            findings.append(
                finding(
                    f"±{r.zone:.2f} % zone, {who}, {part}: expectancy",
                    s.bp,
                    "bp",
                    s.n,
                    s.bp_ci[0],
                    s.bp_ci[1],
                    f"net of fees; E [R] {s.r:+.2f}; win {s.win * 100:.0f} %; 95 % CI",
                )
            )
    return lines, findings, summary


# --------------------------------------------------------------------------- the run


def run(store: ResearchStore, report: Path | None, levels: Sequence[float] = GRID) -> int:
    five = store.load(BINANCE_SPOT, timedelta(minutes=5))
    dvol_t, dvol = store.load_dvol()
    a = datetime(FIRST.year, FIRST.month, FIRST.day, tzinfo=UTC) - timedelta(days=1)
    b = datetime(LAST.year, LAST.month, LAST.day, tzinfo=UTC) + timedelta(days=1)
    spot = store.load(BINANCE_SPOT, timedelta(seconds=30), a, b)
    perp = store.load(DERIBIT_PERP, timedelta(seconds=30), a, b)
    if len(spot) == 0 or len(five) == 0:
        print("no bars: run `adl-research import` first")
        return 1
    days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
    series, used = build_series(spot, perp, days)
    ev = event_study(five, dvol_t, dvol, levels)
    trades = [run_trades(series, dvol_t, dvol, levels, z) for z in ZONES]
    text, sidecar = render(ev, trades, used, levels)
    print(text)
    if report is not None:
        write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def write_block(report: Path, text: str) -> None:
    """The section between its own markers in `report` (added at the end the first time)."""
    doc = report.read_text() if report.exists() else ""
    if START not in doc:
        doc = f"{doc.rstrip()}\n\n{START}\n{END}\n"
    head, rest = doc.split(START, 1)
    tail = rest.split(END, 1)[1]
    write_text(report, f"{head}{START}\n{text}\n{END}{tail}")


def render(
    ev: EventResult, trades: Sequence[TradeRuns], used: dict[date, str], levels: Sequence[float]
) -> tuple[str, dict[str, Any]]:
    perp_days = sum(1 for d, s in used.items() if FIRST <= d <= LAST and s == DERIBIT_PERP)
    all_days = sum(1 for d in used if FIRST <= d <= LAST)
    grid = ", ".join(level_name(p) for p in open_levels.grid_pcts(levels))
    lines = [
        f"### #231 results: the 1 % grid ({grid})",
        "",
        "Convention: each level's zone is **± 0.30 % of the level's price** (main); ± 0.15 % is "
        "the one secondary sensitivity, declared before the run. Run once.",
        "",
        "#### 1. Reversal points? (event study)",
        "",
        *ev.lines,
        "#### 2. As trades (the bot's playbook on % walls)",
        "",
        f"30 s bars {FIRST} → {LAST} ({all_days} days, {perp_days} on the Deribit perpetual with "
        f"its flow gate, Binance spot elsewhere). In sample before {OOS}, out of sample from it. "
        f"Stop at least {MIN_STOP_BP:g} bp from the decision's close. A trade belongs to the day "
        "its first slice filled.",
        "",
    ]
    findings = list(ev.findings)
    summary_trades: dict[str, Any] = {}
    for r in trades:
        tl, tf, ts = trade_lines(r)
        lines += tl
        findings += tf
        summary_trades[f"{r.zone:.2f}"] = ts
    main = next(r for r in trades if r.zone == MAIN_ZONE)
    oos = ps.stats(out_of_sample(main.real.filled))
    status = "supported" if oos is not None and oos.bp_ci[0] > 0 else "rejected"
    summary = (
        "On the 1 % grid (0, ±1, ±2, ±3 %) the open's levels are no better reversal points than "
        "matched controls and, traded as ± 0.30 % zones by the bot's playbook, lose after fees in "
        "and out of sample."
        if status == "rejected"
        else "A ± 0.30 % zone on the 1 % grid is positive out of sample with its interval above 0."
    )
    sidecar = {
        "study": "open-pct-ranges-1pct-grid",
        "title": "The open's 0 / ±1 / ±2 / ±3 % levels as support and resistance (#231)",
        "status": status,
        "summary": summary,
        "convention": "zone = ± 0.30 % of the level's price (main); ± 0.15 % secondary",
        "levels": list(open_levels.grid_pcts(levels)),
        "events": ev.summary,
        "trades": summary_trades,
        "findings": findings,
    }
    return "\n".join(lines), sidecar
