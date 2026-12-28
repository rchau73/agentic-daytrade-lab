"""The first exit's target, replayed (E5, tier 2 evidence; the owner decides the rule).

The owner (2026-12-28): on a pullback or re-entry, EMA 9, SMA 20 and VWAP are often behind the
entry (on the trend side, skipped as exits by #262) or too close to pay the fees, so the first
exit goes to the next wall range (v3.42's wall ladder: X5-edge...), too far for a first target
while the stop is big. "For the first slice the goal is to reduce the risk and bring the stops
to the financial break-even safety." Trade 5994751 (a sell at 48,639.4, stop 48,776.5, entry
range 48,354.5-48,645.5): the exits rested at 48,144 / 48,000 / 47,856, the price reached
48,414.5 and no exit filled.

**The variants** (`ExitSettings.first_exit_target`, `first_exit_scope`, `first_exit_front_atr`;
`trading/exits.first_exit_alternative`), each on the live rules (`LIVE`):

- **BASE**: today's first exit (the ladder; `ExitSettings` defaults);
- **EDGE**: the entry range's far edge on the target side, when it pays the slice's fees;
- **BAND**: the nearest VWAP sigma band (±1, ±2, ±3 sigma) beyond the entry and the close that pays
  the fees, re-planned at each 5-minute close as the other levels are;
- **EDGE-F, BAND-F**: the same aimed 0.25 x the 5-minute ATR earlier, toward the entry;
- each in two scopes: only when the ladder would send the first exit past X1-X3 (to X4, the wall
  ladder, X5, or nowhere: the default ids) and for every first exit (the ids ending "-all").

An alternative is used only when it is nearer than the ladder's first exit. After the first
exit everything is the bot's: the break-even stop that pays the fees, the wall ladder, the
runner.

**Resumable.** Each variant's replay is cached under `<cache>/<id>-<first>-<last>.json`
(git-ignored, under the research store): an interrupted study goes on from the next uncached
variant, and `--report-only` rewrites the report from the cache. Results are a backtest
(replay) on rebuilt walls, C3-C5 out of the way, net of fees (taker entries, maker exits, the
entries' 20-tick slip as the bot's `limit_offset_ticks`).
"""

import json
import math
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.fast_exit import trade_json, trade_of
from agentic_daytrade_lab.research.flow_state_gate import max_drawdown, payoff
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook_replay import DAY, DayBook, ReplayConfig, ReplayTrade
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.replay import ci95
from agentic_daytrade_lab.research.store import ResearchStore
from agentic_daytrade_lab.research.wall_magnet import wilson
from agentic_daytrade_lab.trading.exits import BAND_SIGMAS, EDGE, band_name

KEY = "first-exit-target"
FRONT_ATR = 0.25
LIVE = ReplayConfig(
    name="the live rules (PRD v3.40-v3.42)", pullback=True, dca="both", wall_ladder=True
)
"""The bot's rules as the replay models them: pullback slices, DCA both ways (v3.40), the wall
ladder (v3.42); the gate at 1.2 (v3.41) and the 20-tick slip (v3.41) are the defaults."""
SECONDS_PER_DAY = 0.6
"""One variant's replay costs about this per replayed day (measured 2026-12-28 on 2 days, 0.55 s;
#327's runs with the 1 s bars took ~1.1 s)."""
LOAD_SECONDS = 10.0
"""Loading the bars and every chain (`walls_history.load_chains` reads them all), once a study:
~7 s measured, ~270 MB resident."""
ALTERNATIVE_LEVELS = frozenset({EDGE, *(band_name(j) for k in BAND_SIGMAS for j in (k, -k))})


@dataclass(frozen=True)
class Variant:
    vid: str
    target: Literal["ladder", "edge", "band"]
    front_atr: float = 0.0
    scope: Literal["far", "all"] = "far"


VARIANTS: tuple[Variant, ...] = (
    Variant("BASE", "ladder"),
    Variant("EDGE", "edge"),
    Variant("BAND", "band"),
    Variant("EDGE-F", "edge", FRONT_ATR),
    Variant("BAND-F", "band", FRONT_ATR),
    Variant("EDGE-all", "edge", scope="all"),
    Variant("BAND-all", "band", scope="all"),
    Variant("EDGE-F-all", "edge", FRONT_ATR, "all"),
    Variant("BAND-F-all", "band", FRONT_ATR, "all"),
)
BY_ID = {v.vid: v for v in VARIANTS}


def config(vid: str) -> ReplayConfig:
    """The replay's config of a variant id (`VARIANTS`)."""
    if vid not in BY_ID:
        raise ValueError(f"unknown variant {vid!r}; one of {', '.join(BY_ID)}")
    v = BY_ID[vid]
    cfg = replace(
        LIVE,
        first_exit_target=v.target,
        first_exit_scope=v.scope,
        first_exit_front_atr=v.front_atr,
    )
    return replace(cfg, name=f"{vid}: {ps.config_name(cfg)}")


def estimate_s(runs: int, days: int) -> float:
    """The study's expected seconds: the load, then `runs` replays of `days` days each."""
    return (LOAD_SECONDS if runs else 0.0) + runs * days * SECONDS_PER_DAY


# --------------------------------------------------------------------------- the cache


def cache_path(cache: Path, vid: str, first: date, last: date) -> Path:
    return cache / f"{vid}-{first}-{last}.json"


def save_run(run: ReplayRun, vid: str, path: Path, seconds: float) -> None:
    body = {
        "variant": vid,
        "seconds": seconds,
        "trades": [trade_json(t) for t in run.trades],
        "days": [[d.day, d.b_usd, d.b_btc, d.dvol, d.start_equity] for d in run.days],
        "counts": run.counts,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(body))


def load_run(path: Path) -> tuple[ReplayRun, float]:
    body = json.loads(path.read_text())
    days = [DayBook(int(d[0]), d[1], d[2], d[3], d[4]) for d in body["days"]]
    trades = [trade_of(t) for t in body["trades"]]
    run = ReplayRun(config(body["variant"]), trades, days, [], dict(body["counts"]))
    return run, float(body.get("seconds", math.nan))


# --------------------------------------------------------------------------- the figures


def first_exit(t: ReplayTrade) -> str | None:
    """The levels of the trade's first exit fill ("X5-edge", "EDGE", "VWAP2sd-down"...), or None."""
    steps = [f for f in t.fills if f.kind.startswith("step")]
    return min(steps, key=lambda f: f.time).levels if steps else None


def moved(t: ReplayTrade) -> bool:
    """The first exit filled at the variant's alternative (the edge or a band)."""
    levels = first_exit(t)
    return levels is not None and bool(set(levels.split("+")) & ALTERNATIVE_LEVELS)


def stopped_at_break_even(t: ReplayTrade) -> bool:
    """A stop filled after the first exit: the stops were at the break-even that pays fees."""
    steps = [f.time for f in t.fills if f.kind.startswith("step")]
    return bool(steps) and any(f.kind == "stop" and f.time >= min(steps) for f in t.fills)


def stopped_at_full_risk(t: ReplayTrade) -> bool:
    """Stopped with no exit taken: the trade's (or the slice's own) stop, the full risk."""
    return not any(f.kind.startswith("step") for f in t.fills) and any(
        f.kind == "stop" for f in t.fills
    )


def _day(t: ReplayTrade) -> int:
    return int(t.entry_time.timestamp()) // DAY


def daily_b(run: ReplayRun) -> dict[int, float]:
    """Each replayed day's P&L in B (its trades over that day's B), 0 on a day with no trade."""
    books = {d.day: d.b_btc for d in run.days}
    out = dict.fromkeys(books, 0.0)
    for t in run.filled:
        b = books.get(_day(t), 0.0)
        if b > 0:
            out[_day(t)] = out.get(_day(t), 0.0) + t.pnl_btc / b
    return out


def weekly_b(run: ReplayRun) -> list[float]:
    """The P&L in B of each ISO week replayed (a week with no trade is 0)."""
    weeks: dict[tuple[int, int], float] = {}
    for day, pnl in daily_b(run).items():
        iso = (date(1970, 1, 1) + timedelta(days=day)).isocalendar()
        key = (iso.year, iso.week)
        weeks[key] = weeks.get(key, 0.0) + pnl
    return [weeks[k] for k in sorted(weeks)]


def drawdown_b(run: ReplayRun) -> float:
    books = {d.day: d.b_btc for d in run.days}
    ordered = sorted(run.filled, key=lambda t: t.closed_at or t.entry_time)
    return max_drawdown([t.pnl_btc / books[_day(t)] for t in ordered if books.get(_day(t), 0) > 0])


@dataclass(frozen=True)
class Figures:
    n: int
    first_exit: float  # share whose first exit filled (the stops then at break-even)
    moved: float  # share whose first exit filled at the alternative
    be_stopped: float  # share stopped at the break-even stop after the first exit
    full_risk: float  # share stopped at full risk, no exit taken
    bp: float  # mean net bp a trade
    bp_ci: tuple[float, float]
    oos_n: int
    oos_bp: float
    net_btc: float
    win: float
    payoff: float
    week_b: float  # mean weekly P&L in B
    week_ci: tuple[float, float]
    dd_b: float
    fee_bp: float  # mean fees a trade, bp of its notional
    fee_share: float  # all the fees over the winning trades' gross P&L (before fees)


def _bp_of(t: ReplayTrade, btc: float) -> float:
    notional = sum(f.usd / f.price for f in t.entries)
    return btc / notional * 1e4 if notional > 0 else math.nan


def figures(run: ReplayRun) -> Figures | None:
    ts = run.filled
    if not ts:
        return None
    n = len(ts)
    bps = [t.bp for t in ts]
    oos = [t.bp for t in ts if t.entry_time.date() >= ps.OOS_FROM]
    weeks = weekly_b(run)
    gross_wins = sum(t.gross_btc for t in ts if t.gross_btc > 0)
    fees = sum(t.fees_btc for t in ts)
    return Figures(
        n=n,
        first_exit=sum(first_exit(t) is not None for t in ts) / n,
        moved=sum(moved(t) for t in ts) / n,
        be_stopped=sum(stopped_at_break_even(t) for t in ts) / n,
        full_risk=sum(stopped_at_full_risk(t) for t in ts) / n,
        bp=statistics.fmean(bps),
        bp_ci=ci95(bps),
        oos_n=len(oos),
        oos_bp=statistics.fmean(oos) if oos else math.nan,
        net_btc=sum(t.pnl_btc for t in ts),
        win=sum(t.pnl_btc > 0 for t in ts) / n,
        payoff=payoff(ts),
        week_b=statistics.fmean(weeks) if weeks else math.nan,
        week_ci=ci95(weeks),
        dd_b=drawdown_b(run),
        fee_bp=statistics.fmean(_bp_of(t, t.fees_btc) for t in ts),
        fee_share=fees / gross_wins if gross_wins > 0 else math.nan,
    )


@dataclass(frozen=True)
class Paired:
    """A variant against BASE, day by day (the same days, so a paired interval)."""

    days: int
    mean_b: float  # mean daily P&L difference, in B
    ci: tuple[float, float]
    week_b: float  # the same, over a 7-day week


def paired(run: ReplayRun, base: ReplayRun) -> Paired:
    a, b = daily_b(run), daily_b(base)
    diffs = [a.get(d, 0.0) - b.get(d, 0.0) for d in sorted(set(a) | set(b))]
    if not diffs:
        return Paired(0, math.nan, (math.nan, math.nan), math.nan)
    m = statistics.fmean(diffs)
    return Paired(len(diffs), m, ci95(diffs), 7 * m)


def verdict(f: Figures | None, p: Paired, base: Figures | None) -> str:
    """The daytrade-specialist's verdict, mechanically and conservatively: REJECT when the
    variant does no better than BASE; ITERATE when the sample is small or the difference is
    not clear of zero, or out of sample disagrees; CHALLENGER IN PAPER when it beats BASE
    clearly but its own expectancy is not shown above zero; PROPOSE TO THE OWNER only when it
    beats BASE clearly, out of sample too, its own expectancy's interval is above zero and its
    drawdown is inside the -1 B day limit."""
    if f is None or base is None:
        return "ITERATE: no trades"
    if f.n < ps.MIN_TRADES:
        return f"ITERATE: {f.n} trades, under the {ps.MIN_TRADES} a verdict needs"
    lo, hi = p.ci
    if not math.isfinite(lo) or p.mean_b <= 0 or hi < 0:
        return "REJECT: no better than BASE, day by day"
    if lo <= 0:
        return "ITERATE: better than BASE on average, but the daily interval includes 0"
    oos_better = math.isfinite(f.oos_bp) and f.oos_bp > base.oos_bp
    if not oos_better:
        return "ITERATE: better in the whole sample, not out of sample"
    if f.bp_ci[0] > 0 and f.dd_b < 1.0:
        return "PROPOSE TO THE OWNER: beats BASE in and out of sample, expectancy above 0"
    return "CHALLENGER IN PAPER: beats BASE, but its own expectancy is not shown above 0"


# --------------------------------------------------------------------------- the report


def _f(x: float, d: int = 1) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:+.{d}f}"


def _pct(x: float) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:.0%}"


def _ci(c: tuple[float, float], d: int = 1) -> str:
    return f"({_f(c[0], d)}, {_f(c[1], d)})"


MAIN_HEAD = [
    "| variant | trades | first exit filled (95 % CI) | at the alternative | stopped at BE | "
    "stopped at full risk | bp/trade net (95 % CI) | OOS bp (n) | net BTC | win | payoff | "
    "weekly B (95 % CI) | max DD (B) | fees bp/trade | fees / gross wins |",
    "|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---:|---:|",
]


def _rate_ci(rate: float, n: int) -> str:
    ci = wilson(round(rate * n), n)
    return "" if ci is None else f"({ci[0]:.0%}-{ci[1]:.0%})"


def main_row(vid: str, f: Figures | None) -> str:
    if f is None:
        return f"| {vid} | 0 |" + " |" * 14
    pay = "n/a" if not math.isfinite(f.payoff) else f"{f.payoff:.2f}"
    return (
        f"| {vid} | {f.n:,} | {_pct(f.first_exit)} {_rate_ci(f.first_exit, f.n)} | "
        f"{_pct(f.moved)} | {_pct(f.be_stopped)} | "
        f"{_pct(f.full_risk)} | {_f(f.bp)} {_ci(f.bp_ci)} | {_f(f.oos_bp)} ({f.oos_n}) | "
        f"{f.net_btc:+.4f} | {_pct(f.win)} | {pay} | {_f(f.week_b, 3)} {_ci(f.week_ci, 3)} | "
        f"{f.dd_b:.3f} | {f.fee_bp:.1f} | {_pct(f.fee_share)} |"
    )


SPLITS: tuple[tuple[str, Callable[[ReplayTrade], str]], ...] = (
    ("Entry type (the rule that fired)", lambda t: t.rule or "unknown"),
    ("Session (UTC)", lambda t: session(t.entry_time)),
    ("Gamma regime at the decision", ps.regime),
)


def split_table(title: str, key: Callable[[ReplayTrade], str],
                runs: Sequence[tuple[str, ReplayRun]]) -> list[str]:  # fmt: skip
    """One row a group, one cell a variant: n / net bp a trade / first exit filled."""
    groups = sorted({key(t) for _, r in runs for t in r.filled})
    head = "| " + title + " (n / bp / first exit) | " + " | ".join(v for v, _ in runs) + " |"
    lines = [head, "|---|" + "---|" * len(runs)]
    for g in groups:
        cells = []
        for _, r in runs:
            ts = [t for t in r.filled if key(t) == g]
            if not ts:
                cells.append("0")
                continue
            bp = statistics.fmean(t.bp for t in ts)
            filled = sum(first_exit(t) is not None for t in ts) / len(ts)
            cells.append(f"{len(ts)} / {_f(bp)} / {_pct(filled)}")
        lines.append(f"| {g} | " + " | ".join(cells) + " |")
    return lines


def render(runs: Sequence[tuple[str, ReplayRun]], first: date, last: date,
           seconds: dict[str, float]) -> tuple[str, dict[str, Any]]:  # fmt: skip
    by_id = dict(runs)
    base = by_id.get("BASE")
    base_f = figures(base) if base is not None else None
    lines = [
        f"### Results, {first} → {last} (backtest / replay, rebuilt walls, C3-C5 out of the way)",
        "",
        f"Variants tried: **{len(runs)}** (BASE included). Out of sample: from {ps.OOS_FROM}. "
        "Net of fees: taker entries, maker exits, the entries' 20-tick slip.",
        "",
        *MAIN_HEAD,
    ]
    side: dict[str, Any] = {"first": str(first), "last": str(last), "variants": {}}
    for vid, run in runs:
        f = figures(run)
        lines.append(main_row(vid, f))
        side["variants"][vid] = {
            "name": run.config.name,
            "seconds": seconds.get(vid),
            "figures": None if f is None else _finite(asdict(f)),
        }
    lines += [
        "",
        "Against BASE, day by day (paired: the same replayed days; P&L in B):",
        "",
        "| variant | days | mean daily Δ B (95 % CI) | weekly Δ B | verdict |",
        "|---|---:|---|---:|---|",
    ]
    for vid, run in runs:
        if vid == "BASE" or base is None:
            continue
        p = paired(run, base)
        v = verdict(figures(run), p, base_f)
        lines.append(f"| {vid} | {p.days} | {_f(p.mean_b, 4)} {_ci(p.ci, 4)} | "
                     f"{_f(p.week_b, 3)} | {v} |")  # fmt: skip
        side["variants"][vid]["paired"] = _finite(asdict(p))
        side["variants"][vid]["verdict"] = v
    for title, key in SPLITS:
        lines += ["", *split_table(title, key, runs)]
    total = sum(x for x in seconds.values() if math.isfinite(x))
    lines += ["", f"Replay time: {total:.0f} s over {len(runs)} runs."]
    return "\n".join(lines), side


def _finite(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_finite(v) for v in x]
    return x


# --------------------------------------------------------------------------- the study


def pending(cache: Path, vids: Sequence[str], first: date, last: date) -> list[str]:
    return [v for v in vids if not cache_path(cache, v, first, last).exists()]


def study(
    store: ResearchStore,
    first: date,
    last: date,
    report: Path | None,
    cache: Path,
    vids: Sequence[str] = tuple(BY_ID),
    report_only: bool = False,
    say: Callable[[str], None] = print,
) -> int:
    """Run every variant not cached yet (one load, one replay each), then write the report."""
    vids = list(vids)
    if "BASE" not in vids:
        vids.insert(0, "BASE")
    todo = [] if report_only else pending(cache, vids, first, last)
    days = (last - first).days + 1
    eta = estimate_s(len(todo), days)
    say(f"{len(todo)} of {len(vids)} variants to replay over {days} days: about "
        f"{eta / 60:.1f} min ({SECONDS_PER_DAY:g} s a day a run); cache {cache}")  # fmt: skip
    if todo:
        t0 = time.monotonic()
        inputs = ps.load(store, first, last)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        say(f"loaded in {time.monotonic() - t0:.0f} s")
        for i, vid in enumerate(todo, start=1):
            t1 = time.monotonic()
            run, _ = ps.replay(inputs, config(vid), limits=False, first=first, last=last)
            took = time.monotonic() - t1
            save_run(run, vid, cache_path(cache, vid, first, last), took)
            left = (len(todo) - i) * took
            say(f"[{i}/{len(todo)}] {vid}: {len(run.filled)} trades in {took:.0f} s; "
                f"about {left / 60:.1f} min left")  # fmt: skip
    runs: list[tuple[str, ReplayRun]] = []
    seconds: dict[str, float] = {}
    for vid in vids:
        path = cache_path(cache, vid, first, last)
        if not path.exists():
            say(f"{vid} is not cached for {first} → {last}: run without --report-only")
            return 1
        run, took = load_run(path)
        runs.append((vid, run))
        seconds[vid] = took
    text, side = render(runs, first, last, seconds)
    say(text)
    if report is not None:
        ps.write_single(report, text, f"{KEY}:{first}:{last}")
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        sidecar = report.with_name(f"{KEY}-{first}-{last}.json")
        write_text(sidecar, json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
