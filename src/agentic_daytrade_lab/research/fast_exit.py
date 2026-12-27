"""#309: the fast exit for slices that don't move (the owner's 0.8-minute stop), E5.

The owner's stopped slices last 0.8 min (-53.5 points), the bot's 6 min (-60.5 points). This
study asks whether a slice that has not moved its way within seconds of its fill, or meets strong
opposing flow, ends at its stop often enough that closing it early (taker, a tick of slippage)
loses less than waiting, without cutting enough winners to cancel the gain. Not #284/#285's time
stop (every slice closed on the clock, rejected): only no progress or opposing flow.

**Step 1, the event study (no rule).** Every slice the baseline replay filled (07/10-19/12, the
bot's rules, C3-C5 out of the way), its path over the first 30 / 60 / 90 / 120 s from the end of
its fill's second on the 1 s bars (`second_flow`): the MFE and MAE in bp, the decayed net flow
(the meter's 15 s half-life). For each (N, x) and flow bucket: the share ended at a stop, the share
lost, the slice's net bp, with 95 % CIs. A slice with a second missing is read on the 30 s bars
(counted, never filled in).

**Step 2, the replay variants** (`ReplayConfig.fast_*`): A (no progress, N x x = 4 x 3), B
(opposing flow, 2), C (a tight stop until progress, 2 x 2), D (the in-sample best A with the
in-sample best B). Each runs on the in-sample half (07/10-25/11); the best in-sample E [bp]
(n >= 100) is then run **once** out of sample (26/11-19/12), with the baseline.

Each replay is one CLI call (`adl-research fast-exit run --variant <id> --sample in|out`) whose
trades are kept under `<root>/fast-exit/` (git-ignored), so the heavy runs go one at a time with
the load guard between them; `adl-research fast-exit report` reads them and writes the report.
"""

import json
import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import (
    DayBook,
    Fill,
    ReplayConfig,
    ReplayTrade,
    Run,
    Series,
)
from agentic_daytrade_lab.research.second_flow import (
    SecondFlow,
    SlicePath,
    bar_path,
    fill_second,
    second_path,
)
from agentic_daytrade_lab.research.slice_building import drawdown_b
from agentic_daytrade_lab.research.store import ResearchStore
from agentic_daytrade_lab.research.wall_magnet import wilson

IN_FIRST, IN_LAST = ps.FIRST, ps.OOS_FROM - timedelta(days=1)
OUT_FIRST, OUT_LAST = ps.OOS_FROM, ps.LAST
SAMPLES = {"in": (IN_FIRST, IN_LAST), "out": (OUT_FIRST, OUT_LAST)}
HORIZONS_S = (30, 60, 90, 120)
MFE_BP = (3.0, 5.0, 10.0)
FLOW_USD = (150_000.0, 250_000.0)
TIGHT = ((8.0, 5.0), (8.0, 10.0), (12.0, 5.0), (12.0, 10.0))
"""C's (y, z): the issue gives y in {8, 12}; z, the MFE that releases the stop, is 5 or 10 bp."""
OWNER = {"stopped_points": -53.5, "stopped_minutes": 0.8, "win_points": 149.0,
         "win_minutes": 5.6, "payoff": 4.85}  # fmt: skip
"""The owner's manual slices of 2026-12-24 (the issue's table)."""
STOP_KINDS = ("stop", "time stop", "fast exit")


# --------------------------------------------------------------------------- the variants


def variant(vid: str) -> ReplayConfig:
    """A variant by its id: "baseline", "A-<N>-<x>", "B-<usd>", "C-<y>-<z>", or "D-<N>-<x>-<usd>"
    (A and B together)."""
    parts = vid.split("-")
    kind = parts[0]
    if vid == "baseline":
        cfg = ReplayConfig()
    elif kind == "A" and len(parts) == 3:
        cfg = ReplayConfig(fast_no_progress_s=int(parts[1]), fast_no_progress_bp=float(parts[2]))
    elif kind == "B" and len(parts) == 2:
        cfg = ReplayConfig(fast_flow_usd=float(parts[1]))
    elif kind == "C" and len(parts) == 3:
        cfg = ReplayConfig(fast_tight_bp=float(parts[1]), fast_release_bp=float(parts[2]))
    elif kind == "D" and len(parts) == 4:
        cfg = ReplayConfig(
            fast_no_progress_s=int(parts[1]),
            fast_no_progress_bp=float(parts[2]),
            fast_flow_usd=float(parts[3]),
        )
    else:
        raise ValueError(f"unknown variant {vid!r}")
    return replace(cfg, name=ps.config_name(cfg))


def grid() -> list[str]:
    """A, B and C's ids, in the order they run (D follows from their in-sample results)."""
    a = [f"A-{n}-{x:g}" for n in HORIZONS_S for x in MFE_BP]
    b = [f"B-{u:.0f}" for u in FLOW_USD]
    c = [f"C-{y:g}-{z:g}" for y, z in TIGHT]
    return [*a, *b, *c]


# --------------------------------------------------------------------------- the cache


def cache_path(root: Path, vid: str, sample: str) -> Path:
    return root / "fast-exit" / f"{vid}-{sample}.json"


def _fill_json(f: Fill) -> dict[str, Any]:
    out = asdict(f)
    out["time"] = f.time.isoformat()
    return out


def _time(x: str | None) -> datetime | None:
    return None if x is None else datetime.fromisoformat(x)


TIMES = ("decided_at", "walls_time", "closed_at")


def trade_json(t: ReplayTrade) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for fld in fields(t):
        value = getattr(t, fld.name)
        if fld.name == "fills":
            value = [_fill_json(f) for f in value]
        elif fld.name in TIMES:
            value = None if value is None else value.isoformat()
        out[fld.name] = value
    return out


def trade_of(raw: dict[str, Any]) -> ReplayTrade:
    raw = dict(raw)
    raw["fills"] = [Fill(**{**f, "time": datetime.fromisoformat(f["time"])}) for f in raw["fills"]]
    for name in TIMES:
        raw[name] = _time(raw[name])
    return ReplayTrade(**raw)


def save_run(run: Run, vid: str, path: Path) -> None:
    """The run's trades, its days' B and tallies as JSON (not committed)."""
    body = {
        "variant": vid,
        "trades": [trade_json(t) for t in run.trades],
        "days": [[d.day, d.b_usd, d.b_btc, d.dvol, d.start_equity] for d in run.days],
        "counts": run.counts,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(body))


def load_run(path: Path) -> Run:
    body = json.loads(path.read_text())
    days = [DayBook(int(d[0]), d[1], d[2], d[3], d[4]) for d in body["days"]]
    trades = [trade_of(t) for t in body["trades"]]
    return Run(variant(body["variant"]), trades, days, [], dict(body["counts"]))


def run_variant(store: ResearchStore, vid: str, sample: str) -> Path:
    """One replay of a variant on one half, C3-C5 out of the way; its trades cached."""
    first, last = SAMPLES[sample]
    cfg = variant(vid)
    inputs = ps.load(store, first, last, flow1s=cfg.fast_rule.on)
    if not inputs.chains:
        raise ValueError("no option chains: run `adl-history import` first")
    run, _ = ps.replay(inputs, cfg, limits=False, first=first, last=last)
    path = cache_path(store.root, vid, sample)
    save_run(run, vid, path)
    return path


def cached(root: Path, sample: str) -> dict[str, Run]:
    """Every cached run of one half, by variant id."""
    out: dict[str, Run] = {}
    for path in sorted((root / "fast-exit").glob(f"*-{sample}.json")):
        vid = path.name.removesuffix(f"-{sample}.json")
        out[vid] = load_run(path)
    return out


def best(runs: dict[str, Run], prefix: str) -> str | None:
    """The best in-sample E [bp] (at least `MIN_TRADES` trades) among the ids with `prefix`."""
    scored = []
    for vid, run in runs.items():
        if not vid.startswith(prefix):
            continue
        s = ps.stats(run.filled)
        if s is not None and s.n >= ps.MIN_TRADES:
            scored.append((s.bp, vid))
    return max(scored)[1] if scored else None


def d_variant(runs: dict[str, Run]) -> str | None:
    """D: the in-sample best A with the in-sample best B."""
    a, b = best(runs, "A-"), best(runs, "B-")
    if a is None or b is None:
        return None
    _, n, x = a.split("-")
    return f"D-{n}-{x}-{b.split('-')[1]}"


def chosen(runs: dict[str, Run]) -> str | None:
    """The variant that goes out of sample: the best in-sample E [bp] of A, B, C and D."""
    return best({k: v for k, v in runs.items() if k != "baseline"}, "")


# --------------------------------------------------------------------------- step 1


@dataclass(frozen=True)
class SliceEvent:
    label: str
    side: int
    entered: datetime
    price: float
    outcome: str
    """"stop" (a stop or time stop closed any of it), "target" (an exit step), "other"."""
    net_bp: float
    """Its net P&L (both fees) over its notional, bp."""
    seconds: bool
    """Read on the 1 s bars (False: the 30 s bars, a second missing)."""
    mfe: dict[int, float]
    mae: dict[int, float]
    flow: dict[int, float]
    """The decayed net flow at N s for the slice (USD, the meter's scale; NaN: unknown)."""
    worst_flow: float
    """The most flow against it in its first 120 s (USD; NaN: unknown)."""
    tight: dict[tuple[float, float], bool]
    """C's (y, z): MAE y reached before MFE z, within 120 s."""

    @property
    def lost(self) -> bool:
        return self.net_bp <= 0

    @property
    def oos(self) -> bool:
        return self.entered.date() >= ps.OOS_FROM


def outcome(closes: Sequence[Fill]) -> str:
    if any(x.kind in ("stop", "time stop") for x in closes):
        return "stop"
    if any(x.kind.startswith("step") for x in closes):
        return "target"
    return "other"


def path_figures(path: SlicePath, origin: int, side: int, price: float) -> tuple[
    dict[int, float], dict[int, float], dict[int, float], float, dict[tuple[float, float], bool]
]:  # fmt: skip
    """MFE, MAE (bp, both >= 0 when reached), the flow for the slice at each horizon, the most
    flow against in 120 s, and C's tight-stop events, from the bars of `path`."""
    age = path.end - origin
    fav = (path.h if side == 1 else path.low) - price
    adv = (path.low if side == 1 else path.h) - price
    mfe_s = np.maximum.accumulate(side * fav / price * 1e4) if len(path) else np.zeros(0)
    mae_s = np.maximum.accumulate(-side * adv / price * 1e4) if len(path) else np.zeros(0)
    mfe: dict[int, float] = {}
    mae: dict[int, float] = {}
    flow: dict[int, float] = {}
    for n in HORIZONS_S:
        idx = np.nonzero(age <= n)[0]
        if not len(idx):
            mfe[n] = mae[n] = flow[n] = math.nan
            continue
        i = int(idx[-1])
        mfe[n], mae[n] = float(mfe_s[i]), float(mae_s[i])
        flow[n] = float(side * path.net_buy[i])
    within = age <= HORIZONS_S[-1]
    against = -side * path.net_buy[within]
    worst = float(np.nanmax(against)) if np.isfinite(against).any() else math.nan
    tight: dict[tuple[float, float], bool] = {}
    for y, z in TIGHT:
        before = np.concatenate(([-math.inf], mfe_s[:-1]))[within]
        hit = (mae_s[within] >= y) & (before < z)
        tight[(y, z)] = bool(hit.any())
    return mfe, mae, flow, worst, tight


def slice_events(trades: Sequence[ReplayTrade], series: Series,
                 flow: SecondFlow | None, tick: float = 0.5) -> list[SliceEvent]:  # fmt: skip
    """Every filled slice's first 120 s (step 1), as the replay reads a fast exit's path."""
    b = series.bars
    t = [int(x) for x in b.t]
    out: list[SliceEvent] = []
    for trade in trades:
        side = trade.side
        for e in trade.entries:
            closes = [x for x in trade.fills if x.label == e.label and x.kind != "entry"]
            if not closes:
                continue
            start = int(e.time.timestamp()) - 30
            k = int(np.searchsorted(b.t, start))
            path: SlicePath | None = None
            origin = start + 30
            if flow is not None and k < len(t) and t[k] == start and series.aggressor[k]:
                secs = flow.candle(start)
                if secs is not None:
                    origin = start + fill_second(secs[1], secs[2], side, e.price, tick) + 1
                    path = second_path(flow, origin, HORIZONS_S[-1], HORIZONS_S[-1])
            if path is None:
                origin = start + 30
                path = bar_path(b.t, b.o, b.h, b.low, b.c, b.buy, b.sell, series.aggressor,
                                k + 1, HORIZONS_S[-1])  # fmt: skip
            mfe, mae, fl, worst, tight = path_figures(path, origin, side, e.price)
            pnl = e.pnl_btc + sum(x.pnl_btc for x in closes)
            out.append(
                SliceEvent(
                    e.label, side, e.time, e.price, outcome(closes),
                    pnl / (e.usd / e.price) * 1e4, path.seconds, mfe, mae, fl, worst, tight,
                )
            )  # fmt: skip
    return out


def _pct(k: int, n: int) -> str:
    ci = wilson(k, n)
    if ci is None:
        return "-"
    return f"{k / n:.0%} ({ci[0]:.0%}-{ci[1]:.0%})"


def _mean_ci(xs: Sequence[float]) -> str:
    if not xs:
        return "-"
    lo, hi = ps.ci95(xs)
    return f"{statistics.fmean(xs):+.1f} ({ps.f(lo, 1)}, {ps.f(hi, 1)})"


def group_cells(events: Sequence[SliceEvent]) -> str:
    n = len(events)
    stop = sum(e.outcome == "stop" for e in events)
    target = sum(e.outcome == "target" for e in events)
    lost = sum(e.lost for e in events)
    return (
        f"{n:,} | {_pct(stop, n)} | {_pct(target, n)} | {_pct(lost, n)} "
        f"| {_mean_ci([e.net_bp for e in events])}"
    )


GROUP_HEAD = "n | at a stop (95 % CI) | at a target | lost (net <= 0) | net bp (95 % CI)"


def study_tables(events: Sequence[SliceEvent]) -> tuple[list[str], dict[str, Any]]:
    """Step 1's tables: A's (N, x) buckets, the flow buckets, C's tight-stop events."""
    known = [e for e in events if math.isfinite(e.mfe[HORIZONS_S[-1]])]
    lines = [
        f"Slices: {len(events):,} filled and closed; on the 1 s bars "
        f"{sum(e.seconds for e in events):,}, on the 30 s bars (a second missing, or a spot "
        f"day) {sum(not e.seconds for e in events):,}. All: "
        f"{group_cells(events).replace(' | ', ', ')} (n, at a stop, at a target, lost, net bp).",
        "",
        "**A, no progress: the MFE by N s after the fill, below x bp or not**",
        "",
        f"| N | MFE | {GROUP_HEAD} |",
        "|---|---|---|---|---|---|---|",
    ]
    sidecar: dict[str, Any] = {"slices": len(events),
                               "on_1s": sum(e.seconds for e in events), "a": {}}  # fmt: skip
    for n in HORIZONS_S:
        for x in MFE_BP:
            low = [e for e in known if e.mfe[n] < x]
            high = [e for e in known if e.mfe[n] >= x]
            lines.append(f"| {n} s | < {x:g} bp | {group_cells(low)} |")
            lines.append(f"| {n} s | >= {x:g} bp | {group_cells(high)} |")
            sidecar["a"][f"{n}-{x:g}"] = {
                "below": _summary(low),
                "above": _summary(high),
            }
    head = [e for e in known if e.mfe[60] < 5]
    rest = [e for e in known if e.mfe[60] >= 5]
    sidecar["headline"] = {"below": _summary(head), "above": _summary(rest)}
    lines += [
        "",
        f"**The issue's question, after 60 s with MFE < 5 bp:** {len(head):,} slices, lost "
        f"{_pct(sum(e.lost for e in head), len(head))}, at a stop "
        f"{_pct(sum(e.outcome == 'stop' for e in head), len(head))}, net "
        f"{_mean_ci([e.net_bp for e in head])} bp; the others ({len(rest):,}) lost "
        f"{_pct(sum(e.lost for e in rest), len(rest))}, at a stop "
        f"{_pct(sum(e.outcome == 'stop' for e in rest), len(rest))}, net "
        f"{_mean_ci([e.net_bp for e in rest])} bp.",
        "",
        "**B, opposing flow: the most decayed net flow against the slice in its first 120 s "
        "(the meter's scale)**",
        "",
        f"| flow against | {GROUP_HEAD} |",
        "|---|---|---|---|---|---|",
    ]
    flows = [e for e in events if math.isfinite(e.worst_flow)]
    bands: list[tuple[str, Callable[[float], bool]]] = [
        ("< 150 K USD", lambda w: w < 150_000),
        ("150-250 K USD", lambda w: 150_000 <= w < 250_000),
        (">= 250 K USD", lambda w: w >= 250_000),
    ]
    sidecar["b"] = {}
    for name, test in bands:
        group = [e for e in flows if test(e.worst_flow)]
        lines.append(f"| {name} | {group_cells(group)} |")
        sidecar["b"][name] = _summary(group)
    lines += [
        "",
        f"Flow unknown (spot days): {len(events) - len(flows):,} slices.",
        "",
        "**C, a tight stop until progress: MAE y bp reached before MFE z bp, in the first 120 s**",
        "",
        f"| y, z | reached | {GROUP_HEAD} |",
        "|---|---|---|---|---|---|---|",
    ]
    sidecar["c"] = {}
    for y, z in TIGHT:
        yes = [e for e in events if e.tight[(y, z)]]
        no = [e for e in events if not e.tight[(y, z)]]
        lines.append(f"| {y:g}, {z:g} | yes | {group_cells(yes)} |")
        lines.append(f"| {y:g}, {z:g} | no | {group_cells(no)} |")
        sidecar["c"][f"{y:g}-{z:g}"] = {"yes": _summary(yes), "no": _summary(no)}
    return lines, sidecar


def _summary(events: Sequence[SliceEvent]) -> dict[str, Any]:
    n = len(events)
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "stop": sum(e.outcome == "stop" for e in events) / n,
        "lost": sum(e.lost for e in events) / n,
        "net_bp": statistics.fmean(e.net_bp for e in events),
    }


# --------------------------------------------------------------------------- step 2


@dataclass(frozen=True)
class Diff:
    welch: tuple[float, float, float]
    """E [bp] variant - baseline over each run's own trades, and its 95 % CI (Welch)."""
    paired: tuple[float, float, float, int]
    """The same over the trades both runs opened (by decision), paired, and their number."""


def diff(variant_trades: Sequence[ReplayTrade], base_trades: Sequence[ReplayTrade]) -> Diff:
    a = [t.bp for t in variant_trades if t.entries]
    b = [t.bp for t in base_trades if t.entries]
    if len(a) < 2 or len(b) < 2:
        nan = math.nan
        return Diff((nan, nan, nan), (nan, nan, nan, 0))
    d = statistics.fmean(a) - statistics.fmean(b)
    h = 1.959964 * math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    by_number = {t.number: t for t in base_trades if t.entries}
    pairs = [t.bp - by_number[t.number].bp for t in variant_trades
             if t.entries and t.number in by_number]  # fmt: skip
    if len(pairs) < 2:
        return Diff((d, d - h, d + h), (math.nan, math.nan, math.nan, len(pairs)))
    lo, hi = ps.ci95(pairs)
    return Diff((d, d - h, d + h), (statistics.fmean(pairs), lo, hi, len(pairs)))


def slice_bp(trades: Sequence[ReplayTrade]) -> dict[str, float]:
    """Each closed slice's net bp, by label."""
    out: dict[str, float] = {}
    for t in trades:
        for e in t.entries:
            closes = [x for x in t.fills if x.label == e.label and x.kind != "entry"]
            if closes:
                pnl = e.pnl_btc + sum(x.pnl_btc for x in closes)
                out[e.label] = pnl / (e.usd / e.price) * 1e4
    return out


@dataclass(frozen=True)
class Cut:
    """The slices a variant's fast exit closed, against the same slices in the baseline."""

    fast: int
    matched: int
    winners: int
    """Of the matched: winners in the baseline (the fast exit cut them)."""
    given_up_bp: float
    """The bp those winners gave up (baseline - variant, summed)."""
    losers: int
    saved_bp: float
    """The bp the matched losers saved (variant - baseline, summed)."""


def cut(variant_trades: Sequence[ReplayTrade], base_trades: Sequence[ReplayTrade]) -> Cut:
    base = slice_bp(base_trades)
    mine = slice_bp(variant_trades)
    labels = [f.label for t in variant_trades for f in t.fills if f.kind == "fast exit"]
    matched = [lb for lb in labels if lb in base and lb in mine]
    winners = [lb for lb in matched if base[lb] > 0]
    losers = [lb for lb in matched if base[lb] <= 0]
    return Cut(
        len(labels), len(matched), len(winners),
        sum(base[lb] - mine[lb] for lb in winners), len(losers),
        sum(mine[lb] - base[lb] for lb in losers),
    )  # fmt: skip


def fast_tally(run: Run) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in run.filled:
        for kind, n in t.fast_exits.items():
            out[kind] = out.get(kind, 0) + n
    return out


def win_rate(trades: Sequence[ReplayTrade]) -> float:
    ts = [t for t in trades if t.entries]
    return sum(t.pnl_btc > 0 for t in ts) / len(ts) if ts else math.nan


GRID_HEAD = [
    "| variant | n | win % | E [bp] (95 % CI) | Δ bp vs baseline (Welch 95 % CI) | Δ bp paired "
    "(95 % CI, n) | fast exits | winners cut (bp given up) | losers cut (bp saved) | payoff "
    "| max DD (B) |",
    "|---|---|---|---|---|---|---|---|---|---|---|",
]


def grid_row(name: str, run: Run, base: Run | None) -> str:
    s = ps.stats(run.filled)
    if s is None:
        return f"| {name} | 0 | | | | | | | | | |"
    _, dd = drawdown_b(run, run.filled)
    cells = [
        name, f"{s.n:,}", f"{s.win * 100:.0f}",
        f"{ps.f(s.bp, 1)} ({ps.f(s.bp_ci[0], 1)}, {ps.f(s.bp_ci[1], 1)})",
    ]  # fmt: skip
    if base is None or run is base:
        cells += ["-", "-", "-", "-", "-"]
    else:
        d = diff(run.filled, base.filled)
        c = cut(run.filled, base.filled)
        w, p = d.welch, d.paired
        cells += [
            f"{ps.f(w[0], 1)} ({ps.f(w[1], 1)}, {ps.f(w[2], 1)})",
            f"{ps.f(p[0], 1)} ({ps.f(p[1], 1)}, {ps.f(p[2], 1)}, {p[3]:,})",
            f"{c.fast:,}",
            f"{c.winners:,} ({c.given_up_bp:+,.0f})",
            f"{c.losers:,} ({c.saved_bp:+,.0f})",
        ]
    cells += [f"{ps.payoff(run.filled):.2f}", f"{dd:.2f}"]
    return "| " + " | ".join(cells) + " |"


def owner_table(base: Sequence[ReplayTrade], best_trades: Sequence[ReplayTrade] | None,
                best_name: str | None) -> list[str]:  # fmt: skip
    """The owner's comparison: stopped and winning slices' medians, payoff."""
    lines = [
        "| | stopped: median points (bp), minutes | winners: median points (bp), minutes "
        "| payoff | slices (stopped, winners) |",
        "|---|---|---|---|---|",
        f"| Owner, 24/12 | {OWNER['stopped_points']:+.1f}, {OWNER['stopped_minutes']} "
        f"| +{OWNER['win_points']:.0f}, {OWNER['win_minutes']} | {OWNER['payoff']} | |",
    ]
    rows = [("Bot, baseline (replay, per slice)", base)]
    if best_trades is not None and best_name is not None:
        rows.append((f"Bot, {best_name}", best_trades))
    for name, trades in rows:
        ss = ps.slice_summary(ps.slice_results(trades))
        lines.append(
            f"| {name} | {ps.f(ss['stopped_median_points'], 1)} "
            f"({ps.f(ss['stopped_median_bp'], 1)}), {ss['stopped_median_minutes']:.1f} "
            f"| {ps.f(ss['win_median_points'], 1)} ({ps.f(ss['win_median_bp'], 1)}), "
            f"{ss['win_median_minutes']:.1f} | {ss['payoff']:.2f} "
            f"| {ss['slices']:,.0f} ({ss['stopped']:,.0f}, {ss['wins']:,.0f}) |"
        )
    return lines


def side_table(runs: Sequence[tuple[str, Run]]) -> list[str]:
    rows = []
    for name, run in runs:
        for side in ("buy", "sell"):
            rows.append((f"{name}, {side}s", [t for t in run.filled if t.direction == side]))
    return ps.table(rows)


# --------------------------------------------------------------------------- the report


KEY = "fast-exit-results"


def render(
    events: Sequence[SliceEvent],
    ins: dict[str, Run],
    outs: dict[str, Run],
) -> tuple[str, dict[str, Any]]:
    """The results block: step 1's tables, the in-sample grid, the chosen variant out of
    sample, the owner's table."""
    study, study_side = study_tables(events)
    base_in = ins.get("baseline")
    pick = chosen(ins)
    tried = [v for v in ins if v != "baseline"]
    lines = ["### Step 1: the event study (the baseline's slices, 07/10-19/12)", "", *study]
    lines += [
        "",
        f"### Step 2: the variants in sample ({IN_FIRST} → {IN_LAST}), {len(tried)} tried",
        "",
        *GRID_HEAD,
    ]
    order = ["baseline", *[v for v in grid() if v in ins],
             *sorted(v for v in ins if v.startswith("D-"))]  # fmt: skip
    for vid in order:
        if vid in ins:
            lines.append(grid_row(_label(vid), ins[vid], base_in))
    side: dict[str, Any] = {"step1": study_side, "tried": len(tried), "chosen": pick}
    side["in_sample"] = {vid: ps.summary(r.filled) for vid, r in ins.items()}
    base_out = outs.get("baseline")
    lines += ["", f"Chosen in sample (the best E [bp], n >= {ps.MIN_TRADES}): **{pick}**.", ""]
    if pick is not None and pick in outs and base_out is not None:
        lines += [
            f"### The chosen variant out of sample ({OUT_FIRST} → {OUT_LAST}), run once",
            "",
            *GRID_HEAD,
            grid_row(_label("baseline"), base_out, base_out),
            grid_row(_label(pick), outs[pick], base_out),
            "",
            "By side, out of sample:",
            "",
            *side_table([("baseline", base_out), (pick, outs[pick])]),
        ]
        side["out_of_sample"] = {
            "baseline": ps.summary(base_out.filled),
            pick: ps.summary(outs[pick].filled),
            "diff": asdict(diff(outs[pick].filled, base_out.filled)),
            "cut": asdict(cut(outs[pick].filled, base_out.filled)),
        }
    if base_in is not None and base_out is not None:
        base_all = [*base_in.filled, *base_out.filled]
        best_all = None
        if pick is not None and pick in outs and pick in ins:
            best_all = [*ins[pick].filled, *outs[pick].filled]
        lines += [
            "",
            "### The owner's comparison (per slice, both halves)",
            "",
            *owner_table(base_all, best_all, pick),
        ]
        lines += ["", "By side, in sample:", "",
                  *side_table([("baseline", base_in)] + ([(pick, ins[pick])] if pick in ins
                                                         else []))]  # fmt: skip
    paths = {
        vid: (r.counts.get("fast exit: slices on the 1 s path", 0),
              r.counts.get("fast exit: slices on the 30 s path (a second missing)", 0))
        for vid, r in {**ins, **{f"{k} (out)": v for k, v in outs.items()}}.items()
        if not vid.startswith("baseline")
    }  # fmt: skip
    if paths:
        text = "; ".join(f"{vid} {a:,} / {b:,}" for vid, (a, b) in paths.items())
        lines += ["", f"Slices read on the 1 s / the 30 s bars, by run: {text}."]
        side["paths"] = paths
    return "\n".join(lines), side


def _label(vid: str) -> str:
    return vid if vid == "baseline" else f"{vid}: {variant(vid).name}"


def report(store: ResearchStore, path: Path) -> int:
    """Read the cached runs, run step 1 on the baseline's slices, write the results block."""
    ins, outs = cached(store.root, "in"), cached(store.root, "out")
    if "baseline" not in ins or "baseline" not in outs:
        print("run `adl-research fast-exit run --variant baseline --sample in` (and out) first")
        return 1
    inputs = ps.load(store, IN_FIRST, OUT_LAST, flow1s=True)
    series, _ = inputs.series()
    trades = [*ins["baseline"].filled, *outs["baseline"].filled]
    events = slice_events(trades, series, inputs.flow1s)
    text, side = render(events, ins, outs)
    print(text)
    ps.write_single(path, text, KEY)
    body = {"updated": date.today().isoformat(), "doc": str(path), **side}
    write_text(
        path.with_name("fast-exit.json"),
        json.dumps(_finite(body), indent=2, ensure_ascii=False) + "\n",
    )
    return 0


def _finite(x: Any) -> Any:
    """NaN and infinities as null, for strict JSON readers."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_finite(v) for v in x]
    return x


def pending(root: Path) -> tuple[str, str] | None:
    """The next run the study needs, (variant, sample), in order: the baseline on both halves,
    A, B and C in sample, D in sample, the chosen variant out of sample; None when all are
    cached."""
    have = {(p.name.rsplit("-", 1)[0], p.stem.rsplit("-", 1)[1])
            for p in (root / "fast-exit").glob("*.json")}  # fmt: skip
    for vid, sample in (("baseline", "in"), ("baseline", "out"), *((v, "in") for v in grid())):
        if (vid, sample) not in have:
            return vid, sample
    ins = cached(root, "in")
    d = d_variant(ins)
    if d is not None and (d, "in") not in have:
        return d, "in"
    pick = chosen(cached(root, "in"))
    if pick is not None and (pick, "out") not in have:
        return pick, "out"
    return None
