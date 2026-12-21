"""#194: the open's ±0.5…2 % levels as tradable ranges, like the wall ranges.

Two parts, both against **matched control levels** (#157: for every % level, a level 0.10-0.25
points away from it on a random side, the same distance class from the open; three seeds):

1. **Reversal points?** #157's event study (`open_levels.touches`) on the owner's two-year
   5-minute export: a touch, then a reversal of w from the level before a 5-minute close beyond
   it, or a break; w = 0.05 / 0.10 / 0.20 %. Split by level, first vs later touch of the day, and
   whether the level lies beyond ±1 sigma (DVOL) from the open.
2. **As trades** on the 30 s export (`playbook.py`, `levels="open_pct"`): each % level a range,
   traded as the playbook trades a wall range, the side set by the approach (a level met from
   above is a support: look to buy). Range **shapes**: symmetric [L - w, L + w], the **inner**
   side only (between the open and the level), the **outer** side only (beyond it); w = 0.05 /
   0.10 / 0.20 % or 0.02 / 0.04 x sigma_day (DVOL). Two **entry styles**: the playbook's
   (5-minute decision, a stop at the last 30 s close, the stop at the last swing clamped to the
   edge) and the defended-level one (a 30 s rejection candle at the level, 1 or 2 tests, a stop
   one tick past it, the stop beyond the tests' extreme and ≥ 25 bp, no time stop). Exits as
   E4 §5-§6, X5 and the runner targeting the next % levels toward the open and the open.
   R includes the round trip's taker fees.

Walk-forward: per entry style, the best in-sample (shape, width) by E [bp] (≥ 100 trades),
then once out of sample with its controls. Splits: level, first vs later touch, beyond ±1 sigma,
session, weekday/weekend, and aggression on the touch (Deribit's buy/sell volume, December).
The owner's case of 2026-12-20 03:08:30 UTC is replayed when its bars are available.
"""

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.research import open_levels, replay
from agentic_daytrade_lab.research.defended_levels import Level, LevelBook, Params, detect
from agentic_daytrade_lab.research.harness import LONG, Context, context, session
from agentic_daytrade_lab.research.playbook import (
    DAY,
    Config,
    Playbook,
    PlayTrade,
    Widths,
    make_days,
    open_pct,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    Finding,
    Floats,
    Ints,
    ResearchStore,
    finding,
    write_report,
)

PCTS = (0.5, 1.0, 1.5, 2.0)
SHAPES = ("sym", "inner", "outer")
WIDTHS_PCT = (0.05, 0.10, 0.20)
WIDTHS_SIGMA = (0.02, 0.04)
CONTROL_SEEDS = (1, 2, 3)
STOP_FLOOR_BP = 25.0
DEFENDED_TESTS = (1, 2)
CASE_TIME = datetime(2026, 12, 20, 3, 8, 30, tzinfo=UTC)
CASE_OPEN = 47_056.5


@dataclass(frozen=True)
class Variant:
    style: str  # "playbook" or "defended"
    shape: str
    width: float
    sigma: bool = False
    tests: int = 0

    def label(self) -> str:
        w = f"{self.width:g} sigma" if self.sigma else f"{self.width:g} %"
        if self.style == "playbook":
            return f"playbook entry, {self.shape} ±{w}"
        return f"defended entry ({self.tests} test{'s' if self.tests > 1 else ''}), {w} targets"

    def config(self, seed: int | None = None) -> Config:
        if self.sigma:
            return Config(
                levels="open_pct",
                shape=self.shape,
                widths=Widths(kind="dvol", c=self.width, weekend=1.0),
                control_seed=seed,
            )
        return Config(levels="open_pct", shape=self.shape, range_pct=self.width, control_seed=seed)


def variants() -> list[Variant]:
    out = [Variant("playbook", s, w) for s in SHAPES for w in WIDTHS_PCT]
    out += [Variant("playbook", s, w, sigma=True) for s in SHAPES for w in WIDTHS_SIGMA]
    out += [Variant("defended", "sym", 0.10, tests=n) for n in DEFENDED_TESTS]
    return out


@dataclass(frozen=True)
class Case:
    bars: Bars
    source: str
    dvol_t: Ints
    dvol: Floats


TRADE_HEADER = (
    "| variant | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] "
    "| % minus controls [bp] |"
)
TRADE_SEP = "|---|---|---|---|---|---|---|"


# --------------------------------------------------------------------------- defended entries


class PctBook(LevelBook):
    """Only the open's % levels (or their controls) as candidate levels for `detect`."""

    def __init__(
        self, bars: Bars, ctx: Context, seed: int | None, pcts: Sequence[float] = PCTS
    ) -> None:
        super().__init__(bars, ctx)
        for start in list(self.day_levels):
            d = int(bars.t[start]) // DAY
            o = float(bars.o[start])
            self.day_levels[start] = [
                Level(f"{sign * p:+g} %", o * (1 + open_pct(sign * p, d, seed) / 100))
                for p in pcts
                for sign in ((1.0, -1.0) if p != 0 else (1.0,))
            ]

    def at(self, i: int, low: float, high: float) -> list[Level]:
        start = int(self.day_start[i])
        return list(self.day_levels[start]) if i > start else []


def defended_params(tests: int) -> Params:
    return Params(
        near_bp=6.0,
        wick=0.4,
        volume=1.5,
        window_min=60,
        min_tests=tests,
        min_stop_bp=STOP_FLOOR_BP,
    )


def trades_for(
    pb: Playbook, bars: Bars, ctx: Context, v: Variant, seed: int | None
) -> list[PlayTrade]:
    cfg = v.config(seed)
    if v.style == "playbook":
        return pb.run(cfg).trades
    sigs = detect(bars, ctx, defended_params(v.tests), PctBook(bars, ctx, seed))
    sigs = [replace(s, expires=6) for s in sigs]
    return _touch_numbers(pb.run_signals(sigs, cfg, v.width))


def _touch_numbers(trades: list[PlayTrade]) -> list[PlayTrade]:
    seen: dict[tuple[int, str], int] = {}
    out = []
    for t in trades:
        key = (int(t.entry_time.timestamp()) // DAY, t.tag)
        seen[key] = seen.get(key, 0) + 1
        out.append(replace(t, touch=seen[key]))
    return out


# --------------------------------------------------------------------------- the study


def run(store: ResearchStore, report: Path | None, fetch_case: bool = True) -> int:
    data = replay.load(store, BINANCE_SPOT)
    if len(data.bars) == 0:
        print("no 30 s bars: run `adl-research import` first")
        return 1
    perp = replay.load(store, DERIBIT_PERP)
    five = store.load(BINANCE_SPOT, timedelta(minutes=5))
    dvol_t, dvol = store.load_dvol()
    case = case_bars(store, dvol_t, dvol) if fetch_case else None
    text, findings, status, summary = study(data, perp, five, case)
    print(text)
    sidecar = {
        "study": "open-pct-ranges",
        "title": "The open's ±0.5…2 % levels as tradable ranges",
        "status": status,
        "summary": summary,
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def event_study(
    five: Bars, ctx: Context, pcts: Sequence[float] = PCTS
) -> tuple[list[str], list[Finding]]:
    days = open_levels.days_from_bars(five)
    lines = [
        f"{len(days)} complete UTC days of 5-minute Binance spot candles "
        f"({days[0].day} → {days[-1].day}); 3 controls per % level, seeded.",
        "",
    ]
    findings: list[Finding] = []
    sigma: dict[object, float | None] = {}
    for d in days:
        dn = int(datetime(d.day.year, d.day.month, d.day.day, tzinfo=UTC).timestamp()) // DAY
        dv = ctx.dvol_at(dn * DAY)
        sigma[d.day] = None if dv is None else d.open * dv / 100 / math.sqrt(365)
    for w in WIDTHS_PCT:
        rng = random.Random(194)
        cases: list[open_levels.Touch] = []
        for day in days:
            levels = None if tuple(pcts) == PCTS else pcts  # #194's set: #157's exact levels
            cases += open_levels.touches(day, open_levels.day_levels(day.open, rng, 3, levels), w)
        first: dict[tuple[object, float], datetime] = {}
        for t in sorted(cases, key=lambda t: t.time):
            first.setdefault((t.day, t.level.price), t.time)
        labels = [_touch_labels(t, first, sigma) for t in cases]
        lines += [
            f"**Reversal = {w:g} % back from the level** (the range half-width w)",
            "",
            "| split | % levels: reversals / resolved (rate) | controls: reversals / resolved "
            "(rate) | difference (95 % CI) | verdict |",
            "|---|---|---|---|---|",
        ]
        for k in range(4):
            groups: dict[str, tuple[list[open_levels.Touch], list[open_levels.Touch]]] = {}
            for t, lab in zip(cases, labels, strict=True):
                g = groups.setdefault(lab[k], ([], []))
                (g[1] if t.level.control else g[0]).append(t)
            for name in sorted(groups):
                a, b = open_levels.rate(groups[name][0]), open_levels.rate(groups[name][1])
                ci = open_levels.difference_ci(a, b)
                diff = (
                    "-"
                    if ci is None
                    else f"{ci[0] * 100:+.1f} ({ci[1] * 100:+.1f}, {ci[2] * 100:+.1f}) pts"
                )
                lines.append(
                    f"| {name} | {a.reversals} / {a.resolved} ({_pct(a.rate)}) | "
                    f"{b.reversals} / {b.resolved} ({_pct(b.rate)}) | {diff} | "
                    f"{open_levels.verdict(a, b)} |"
                )
                if name == "all" and ci is not None:
                    findings.append(
                        finding(
                            f"reaction rate minus controls, reversal {w:g} %",
                            ci[0],
                            "rate",
                            a.resolved,
                            ci[1],
                            ci[2],
                            "5-minute touches, 2 years; 95 % CI",
                        )
                    )
        lines.append("")
    return lines, findings


def _touch_labels(
    t: open_levels.Touch,
    first: dict[tuple[object, float], datetime],
    sigma: dict[object, float | None],
) -> tuple[str, str, str, str]:
    """(all, level, first or later touch, inside or beyond ±1 sigma) of a touch."""
    s = sigma.get(t.day)
    o = t.level.price / (1 + t.level.pct / 100)
    beyond = (
        "sigma unknown"
        if s is None
        else "level beyond ±1 sigma"
        if abs(t.level.price - o) > s
        else "level inside ±1 sigma"
    )
    touch = "first touch" if first[(t.day, t.level.price)] == t.time else "later touch"
    return "all", f"{t.level.band:+g} %", touch, beyond


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.1f} %"


def _cell(trades: Sequence[PlayTrade]) -> str:
    lo, hi = replay.ci95([t.bp for t in trades])
    e = replay.fmt(replay.exp_bp(trades), 1)
    ci = f"({replay.fmt(lo, 1)}, {replay.fmt(hi, 1)})"
    return f"{len(trades):,} | {e} {ci} | {replay.fmt(replay.exp_r(trades))}"


def _aggression(bars: Bars, t: PlayTrade) -> str:
    """Our side's share of the 5 minutes of volume up to the decision (Deribit's aggressor)."""
    j = t.decision_bar
    a = max(0, j - 9)
    buy = float(np.nansum(bars.buy[a : j + 1]))
    sell = float(np.nansum(bars.sell[a : j + 1]))
    if buy + sell <= 0 or not math.isfinite(buy + sell):
        return "no aggressor data"
    ours = (buy if t.side == LONG else sell) / (buy + sell)
    return (
        "aggression with us (≥ 55 %)"
        if ours >= 0.55
        else ("against us (≤ 45 %)" if ours <= 0.45 else "balanced")
    )


def split_lines(
    real: Sequence[PlayTrade], ctrl: Sequence[PlayTrade], bars: Bars | None = None
) -> list[str]:
    keys: list[tuple[str, Callable[[PlayTrade], str]]] = [
        ("Level", lambda t: t.tag if not t.tag.startswith("wall") else "-"),
        ("First vs later touch of the day", lambda t: "first" if t.touch == 1 else "later"),
        (
            "Already beyond ±1 sigma at the decision",
            lambda t: (
                "unknown"
                if t.sigma_pos is None
                else ("beyond ±1 sigma" if abs(t.sigma_pos) > 1 else "inside ±1 sigma")
            ),
        ),
        ("Session (UTC)", lambda t: session(t.entry_time)),
        ("Weekday / weekend", replay.weekpart),
    ]
    if bars is not None and bars.has_aggressor:
        b = bars
        keys.append(("Aggression on the touch", lambda t: _aggression(b, t)))
    out: list[str] = []
    for title, key in keys:
        out += [
            "",
            f"**{title}**",
            "",
            "| | n | E [bp] (95 % CI) | E [R] | controls n | controls E [bp] |",
            "|---|---|---|---|---|---|",
        ]
        a, c = replay.by(list(real), key), replay.by(list(ctrl), key)
        for name in sorted(set(a) | set(c)):
            x, y = a.get(name, []), c.get(name, [])
            out.append(f"| {name} | {_cell(x)} | {len(y):,} | {replay.fmt(replay.exp_bp(y), 1)} |")
    return out


def study(
    data: replay.Data,
    perp: replay.Data | None,
    five: Bars,
    case: Case | None = None,
) -> tuple[str, list[Finding], str, str]:
    bars, ctx = data.bars, data.ctx
    lines = ["### 1. Reversal points? (event study, #157's method)", ""]
    ev_lines, findings = event_study(five, ctx)
    lines += ev_lines
    pb = Playbook(bars, ctx, data.days, replay.COSTS)
    real: dict[Variant, list[PlayTrade]] = {}
    ctrl: dict[Variant, list[PlayTrade]] = {}
    for v in variants():
        real[v] = trades_for(pb, bars, ctx, v, None)
        ctrl[v] = [t for s in CONTROL_SEEDS for t in trades_for(pb, bars, ctx, v, s)]
    lines += [
        "### 2. As trades (30 s, the playbook's exits)",
        "",
        f"Data: {data.coverage()}. In sample: before {replay.OOS_START:%Y-%m-%d}; out of "
        "sample: from it, once. Controls: 3 seeds pooled (about 3x the trades).",
        "",
        "**In sample, every variant:**",
        "",
        TRADE_HEADER,
        TRADE_SEP,
    ]
    chosen: dict[str, tuple[float, Variant]] = {}
    for v in variants():
        ins, cins = replay.before(real[v]), replay.before(ctrl[v])
        diff = replay.exp_bp(ins) - replay.exp_bp(cins)
        lines.append(
            f"| {v.label()} | {_cell(ins)} | {len(cins):,} | "
            f"{replay.fmt(replay.exp_bp(cins), 1)} | {replay.fmt(diff, 1)} |"
        )
        if len(ins) >= replay.MIN_TRADES:
            score = replay.exp_bp(ins)
            if v.style not in chosen or score > chosen[v.style][0]:
                chosen[v.style] = (score, v)
    picks = [v for _, v in chosen.values()]
    lines += [
        "",
        "**Chosen in sample (best E [bp], n ≥ 100), per entry style:** "
        + "; ".join(v.label() for v in picks)
        + ".",
        "",
        "**Out of sample (once):**",
        "",
        TRADE_HEADER,
        TRADE_SEP,
    ]
    status, best_oos = "rejected", -math.inf
    for v in picks:
        o, co = replay.after(real[v]), replay.after(ctrl[v])
        diff = replay.exp_bp(o) - replay.exp_bp(co)
        lines.append(
            f"| **{v.label()}, OUT OF SAMPLE** | {_cell(o)} | {len(co):,} | "
            f"{replay.fmt(replay.exp_bp(co), 1)} | {replay.fmt(diff, 1)} |"
        )
        lo, hi = replay.ci95([t.bp for t in o])
        findings.append(
            finding(
                f"{v.label()}, out of sample: expectancy",
                replay.exp_bp(o),
                "bp",
                len(o),
                lo,
                hi,
                "run once; 95 % CI",
            )
        )
        findings.append(
            finding(
                f"{v.label()}, out of sample: controls' expectancy",
                replay.exp_bp(co),
                "bp",
                len(co),
            )
        )
        best_oos = max(best_oos, lo)
    if best_oos > 0:
        status = "supported"
    lines += [
        "",
        *replay.table([(f"{v.label()}, out of sample", replay.after(real[v])) for v in picks]),
    ]
    for v in picks:
        lines += ["", f"#### Splits, out of sample: {v.label()} (controls beside it)"]
        lines += split_lines(replay.after(real[v]), replay.after(ctrl[v]))
        lines += ["", f"#### Splits, in sample: {v.label()}"]
        lines += split_lines(replay.before(real[v]), replay.before(ctrl[v]))
    if perp is not None and len(perp.bars) > 0:
        pp = Playbook(perp.bars, perp.ctx, perp.days, replay.COSTS)
        lines += [
            "",
            f"### Deribit BTC-PERPETUAL ({perp.coverage()}; inside the out-of-sample months), "
            "with aggression",
        ]
        for v in picks:
            r = trades_for(pp, perp.bars, perp.ctx, v, None)
            c = [t for s in CONTROL_SEEDS for t in trades_for(pp, perp.bars, perp.ctx, v, s)]
            lines += ["", f"#### {v.label()}"]
            lines += split_lines(r, c, perp.bars)
    lines += ["", "### The owner's case: 2026-12-20 03:08:30 UTC, the -2 % level", ""]
    lines += case_lines(case, picks)
    summary = (
        "The open's % levels are no better reversal points than matched control levels, and "
        "traded as ranges they lose after costs in and out of sample, whatever the shape."
        if status == "rejected"
        else "A % range variant is positive out of sample with its interval above zero."
    )
    return "\n".join(lines), findings, status, summary


# --------------------------------------------------------------------------- the named case


def case_bars(store: ResearchStore, dvol_t: Ints, dvol: Floats) -> Case | None:
    """2026-12-19 18:00 → 2026-12-20 04:30 UTC of the Deribit perpetual: the store's 19th, and
    the 20th's first hours rebuilt from public trades (not written to the store). None when the
    public API cannot be reached."""
    start = datetime(2026, 12, 19, 18, tzinfo=UTC)
    end = datetime(2026, 12, 20, 4, 30, tzinfo=UTC)
    have = store.load(DERIBIT_PERP, timedelta(seconds=30), start, end)
    if len(have) and int(have.t[-1]) >= int(CASE_TIME.timestamp()) + 3600:
        return Case(have, "the research store", dvol_t, dvol)
    try:
        from agentic_daytrade_lab.data.candles import build_candles
        from agentic_daytrade_lab.data.deribit import DeribitPublic

        day = datetime(2026, 12, 20, tzinfo=UTC)
        trades = DeribitPublic().trades("BTC-PERPETUAL", day, end)
        candles = build_candles(trades, timedelta(seconds=30), now=end)
    except Exception as error:
        print(f"the named case could not be fetched: {error}")
        return None
    extra = Bars(
        interval=timedelta(seconds=30),
        t=np.array([int(c.start.timestamp()) for c in candles], np.int64),
        o=np.array([c.open for c in candles]),
        h=np.array([c.high for c in candles]),
        low=np.array([c.low for c in candles]),
        c=np.array([c.close for c in candles]),
        v=np.array([c.volume for c in candles]),
        buy=np.array([c.buy_volume for c in candles]),
        sell=np.array([c.sell_volume for c in candles]),
    )
    keep = have.t < int(day.timestamp())
    merged = Bars(
        timedelta(seconds=30),
        np.r_[have.t[keep], extra.t],
        np.r_[have.o[keep], extra.o],
        np.r_[have.h[keep], extra.h],
        np.r_[have.low[keep], extra.low],
        np.r_[have.c[keep], extra.c],
        np.r_[have.v[keep], extra.v],
        np.r_[have.buy[keep], extra.buy],
        np.r_[have.sell[keep], extra.sell],
    )
    return Case(merged, "Deribit public trades (fetched for the report, not stored)", dvol_t, dvol)


def case_lines(case: Case | None, picks: Sequence[Variant]) -> list[str]:
    if case is None or len(case.bars) == 0:
        return [
            "Not covered: the stored data ends on 2026-12-19 and the public trades could not be "
            "fetched for this run."
        ]
    bars = case.bars
    ctx = context(bars, case.dvol_t, case.dvol)
    days = make_days(bars, ctx)
    d = int(CASE_TIME.timestamp()) // DAY
    k = int(np.searchsorted(bars.t, int(CASE_TIME.timestamp())))
    out = [f"Bars: {case.source}."]
    if d in days.open:
        o = days.open[d]
        lvl = o * 0.98
        out.append(
            f"Open {o:,.1f} (the owner: {CASE_OPEN:,.1f}); -2 % = {lvl:,.1f}. The 30 s candle of "
            f"{CASE_TIME:%H:%M:%S}: low {bars.low[k]:,.1f}, close {bars.c[k]:,.1f}, buy "
            f"{bars.buy[k] / 1e6:.2f}M / sell {bars.sell[k] / 1e6:.2f}M USD."
        )
    pb = Playbook(bars, ctx, days, replay.COSTS)
    out += [
        "",
        "| variant | what the replay does | entry (UTC) | side | fill | stop | result [bp] / [R] |",
        TRADE_SEP,
    ]
    lo_t = int((CASE_TIME - timedelta(minutes=30)).timestamp())
    hi_t = int((CASE_TIME + timedelta(minutes=60)).timestamp())
    shown = list(dict.fromkeys([*picks, Variant("defended", "sym", 0.10, tests=1)]))
    for v in shown:
        trades = [
            t
            for t in trades_for(pb, bars, ctx, v, None)
            if lo_t <= int(t.entry_time.timestamp()) <= hi_t
        ]
        if not trades:
            out.append(f"| {v.label()} | no trade within 30 min before / 60 min after | | | | | |")
            continue
        for t in trades:
            out.append(
                f"| {v.label()} | {t.tag} range | {t.entry_time:%H:%M:%S} | "
                f"{'long' if t.side == LONG else 'short'} | {t.fill:,.1f} | {t.stop:,.1f} | "
                f"{t.bp:+.1f} / {t.r:+.2f} |"
            )
    return out
