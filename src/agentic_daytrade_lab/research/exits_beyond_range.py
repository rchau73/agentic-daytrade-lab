"""#246: no exit inside the entry range (PRD v3.28 E4 §5) against the exits before it.

The #198 replay (`playbook_replay`, the walls repriced at each 5-minute close, the perpetual's
flow where it is on disk) twice in one process, C3-C5 out of the way (the per-trade edge): the
bot's exits with the filter (`ReplayConfig.beyond_range`, the rule as `trading/exits.py` applies
it) and without it. The window is a command-line choice: the quick sample is the last two weeks,
the full history is #198's 2026-10-07 → 2026-12-19.

Reported per run: trades, net bp per trade, gross bp, fees bp, the fee share (Σ fees / Σ gross
gains: the gross P&L of the trades that grossed a gain), E[R] with its 95 % CI, win rate, how
many trades took an exit and how many were stopped.
And the first exits the filter moved: the trades both runs opened at the same decision whose
first exit (the level or its price) differs, and the trades with a level skipped before their
first exit.
"""

import json
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, ReplayTrade, Run
from agentic_daytrade_lab.research.store import ResearchStore

WITH = ReplayConfig(name="with the filter (v3.28)", exits="per_slice", beyond_range=True)
WITHOUT = replace(WITH, name="without it (v3.27)", beyond_range=False)


def run(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    inputs = ps.load(store, first, last)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    runs: dict[str, Run] = {}
    for cfg in (WITH, WITHOUT):
        runs[cfg.name], _ = ps.replay(inputs, cfg, limits=False, first=first, last=last)
    text, sidecar = render(runs[WITH.name], runs[WITHOUT.name], first, last)
    print(text)
    if report is not None:
        write_block(report, text, first, last)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        name = f"exits-beyond-range-{first}-{last}.json"
        write_text(report.with_name(name), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def markers(first: date, last: date) -> tuple[str, str]:
    """One block per window, so the sample and the full history sit side by side."""
    key = f"exits-beyond-range:{first}:{last}"
    return f"<!-- {key}:start -->", f"<!-- {key}:end -->"


def write_block(report: Path, text: str, first: date, last: date) -> None:
    """The window's result between its own markers in `report` (added at the end the first
    time): the prose around it is kept."""
    start, end = markers(first, last)
    doc = report.read_text() if report.exists() else ""
    if start not in doc:
        doc = f"{doc.rstrip()}\n\n{start}\n{end}\n".lstrip()
    head, rest = doc.split(start, 1)
    tail = rest.split(end, 1)[1]
    write_text(report, f"{head}{start}\n{text}\n{end}{tail}")


# --------------------------------------------------------------------------- the numbers


@dataclass(frozen=True)
class Summary:
    n: int
    bp: float
    gross_bp: float
    fees_bp: float
    fee_share: float  # Σ fees / Σ gross P&L of the trades that grossed a gain (nan: none)
    r: float
    r_ci: tuple[float, float]
    win: float
    exited: int  # trades with at least one exit step
    stopped: int  # trades with a slice stopped


def summary(trades: Sequence[ReplayTrade]) -> Summary | None:
    ts = [t for t in trades if t.entries]
    if not ts:
        return None
    notional = [sum(f.usd / f.price for f in t.entries) for t in ts]
    gross = sum(max(t.gross_btc, 0.0) for t in ts)
    fees = sum(t.fees_btc for t in ts)
    rs = [t.r(ps.CONST) for t in ts]
    return Summary(
        n=len(ts),
        bp=statistics.fmean(t.bp for t in ts),
        gross_bp=statistics.fmean(t.gross_btc / x * 1e4 for t, x in zip(ts, notional, strict=True)),
        fees_bp=statistics.fmean(t.fees_btc / x * 1e4 for t, x in zip(ts, notional, strict=True)),
        fee_share=fees / gross if gross > 0 else math.nan,
        r=statistics.fmean(rs),
        r_ci=ps.ci95(rs),
        win=sum(r > 0 for r in rs) / len(ts),
        exited=sum(bool(t.steps) for t in ts),
        stopped=sum(any(f.kind == "stop" for f in t.fills) for t in ts),
    )


def first_exit(t: ReplayTrade) -> tuple[str, float] | None:
    """The trade's first exit fill: its levels and price; None when it took none."""
    for f in t.fills:
        if f.kind.startswith("step"):
            return f.levels, f.price
    return None


def moved(with_: Sequence[ReplayTrade], without: Sequence[ReplayTrade]) -> tuple[int, int]:
    """(trades both runs opened at the same decision, those whose first exit differs)."""
    other = {(t.decided_at, t.direction): t for t in without if t.entries}
    both = differ = 0
    for t in with_:
        u = other.get((t.decided_at, t.direction))
        if not t.entries or u is None:
            continue
        both += 1
        a, b = first_exit(t), first_exit(u)
        if (a is None) != (b is None) or (
            a is not None and b is not None and (a[0] != b[0] or abs(a[1] - b[1]) > 1e-9)
        ):
            differ += 1
    return both, differ


def _f(x: float, d: int = 1) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.{d}f}"


def _row(name: str, s: Summary | None) -> str:
    if s is None:
        return f"| {name} | 0 | | | | | | | | |"
    share = "-" if not math.isfinite(s.fee_share) else f"{s.fee_share * 100:.0f} %"
    return (
        f"| {name} | {s.n} | {_f(s.bp)} | {_f(s.gross_bp)} | {s.fees_bp:.1f} | {share} "
        f"| {_f(s.r, 2)} ({_f(s.r_ci[0], 2)}, {_f(s.r_ci[1], 2)}) | {s.win * 100:.0f} % "
        f"| {s.exited} | {s.stopped} |"
    )


def render(with_: Run, without: Run, first: date, last: date) -> tuple[str, dict[str, Any]]:
    a, b = summary(with_.trades), summary(without.trades)
    both, differ = moved(with_.trades, without.trades)
    touched = sum(1 for t in with_.filled if t.skipped_closes > 0)
    lines = [
        f"### No exit inside the entry range (#246), {first} → {last}",
        "",
        "The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the "
        "bot's exits with the filter of PRD v3.28 E4 §5 and without it. bp and R net of fees; "
        "fee share = Σ fees / Σ gross P&L of the trades that grossed a gain.",
        "",
        "| exits | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) "
        "| win | took an exit | a slice stopped |",
        "|---|---|---|---|---|---|---|---|---|---|",
        _row(WITH.name, a),
        _row(WITHOUT.name, b),
        "",
        f"**First exits moved:** {differ} of the {both} trades both runs opened at the same "
        f"decision have a different first exit (its level or its price). {touched} trades of "
        "the filtered run had a level skipped (`inside the entry range`) before their first "
        "exit.",
    ]
    sidecar = {
        "window": [first.isoformat(), last.isoformat()],
        "with": None if a is None else _asdict(a),
        "without": None if b is None else _asdict(b),
        "matched": both,
        "first_exit_moved": differ,
        "skipped_before_first_exit": touched,
    }
    return "\n".join(lines), sidecar


def _asdict(s: Summary) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in s.__dict__.items():
        if isinstance(v, float) and not math.isfinite(v):
            out[k] = None
        elif isinstance(v, tuple):
            out[k] = [None if not math.isfinite(x) else x for x in v]
        else:
            out[k] = v
    return out
