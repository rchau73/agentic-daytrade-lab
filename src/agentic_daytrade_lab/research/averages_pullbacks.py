"""#262: the averages on the trend side are pullbacks, not exits (PRD v3.30 E4 §5, §7), against
the rules before it.

The #198 replay (`playbook_replay`, the walls repriced at each 5-minute close, the perpetual's
flow where it is on disk) twice in one process, C3-C5 out of the way (the per-trade edge):

- **with** (`ReplayConfig.averages_pullbacks=True`, the bot's code): X1-X3 only on the target
  side of the 5-minute close (`ExitSettings.trend_side`), the guard (no exit placed on the wrong
  side of the market) and the §7 re-entries (`trading/reentry.py`: the trend-following RSI, the
  VWAP retest, before the first exit too, the stop one tick beyond the touch candle);
- **without** (False): the exits as before. A resting exit placed on the wrong side of the
  market fills at once at the last close less a tick, taker, in both runs (the exchange's
  behaviour, the bug of 2026-12-23); with the guard there is none.

The continuation's corrected RSI table is in both runs. The window is a command-line choice: the
quick sample is the last two weeks of rebuilt walls, the full history is #198's.

Reported per run: trades, net bp per trade, gross bp, fees bp, the fee share, E[R] with its
95 % CI, win rate, the trades that took an exit, the exits skipped on the trend side (one per
level per 5-minute close, and the trades with one), the exits the guard kept, the re-entries
(signalled, filled, refused, unfilled) and the taker exits (resting exits that filled at once on
the wrong side of the market).
"""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.exits_beyond_range import Summary, summary
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, ReplayTrade, Run
from agentic_daytrade_lab.research.store import ResearchStore

WITH = ReplayConfig(name="with #262 (v3.30)", exits="per_slice", averages_pullbacks=True)
WITHOUT = replace(WITH, name="without it (v3.29)", averages_pullbacks=False)
KEY = "averages-pullbacks"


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
        name = f"{KEY}-{first}-{last}.json"
        write_text(report.with_name(name), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def markers(first: date, last: date) -> tuple[str, str]:
    """One block per window, so the sample and the full history sit side by side."""
    key = f"{KEY}:{first}:{last}"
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
class Counts:
    """What #262 changed, summed over a run's filled trades."""

    trend_skipped: int  # X1-X3 skipped on the trend side, one per level per 5-minute close
    trades_skipped: int  # trades with at least one
    guarded: int  # resting exits the guard did not place
    taker_exits: int  # resting exits filled at once on the wrong side of the market
    re_signals: int
    re_fills: int
    re_refused: int
    re_unfilled: int
    trades_reentered: int  # trades with a re-entry filled


def counts(trades: Sequence[ReplayTrade]) -> Counts:
    ts = [t for t in trades if t.entries]
    return Counts(
        trend_skipped=sum(t.trend_skipped for t in ts),
        trades_skipped=sum(t.trend_skipped > 0 for t in ts),
        guarded=sum(t.guarded for t in ts),
        taker_exits=sum(t.taker_exits for t in ts),
        re_signals=sum(t.re_signals for t in ts),
        re_fills=sum(t.re_fills for t in ts),
        re_refused=sum(t.re_refused for t in ts),
        re_unfilled=sum(t.re_unfilled for t in ts),
        trades_reentered=sum(t.re_fills > 0 for t in ts),
    )


def reentry_results(trades: Sequence[ReplayTrade]) -> tuple[int, int, float]:
    """The filled re-entries' own result: (count, stopped, mean net bp of their own fills)."""
    out: list[float] = []
    stopped = 0
    for t in trades:
        for label in t.re_stops:
            fills = [f for f in t.fills if f.label == label]
            entry = next((f for f in fills if f.kind == "entry"), None)
            if entry is None:
                continue
            stopped += any(f.kind == "stop" for f in fills)
            out.append(sum(f.pnl_btc for f in fills) / (entry.usd / entry.price) * 1e4)
    mean = sum(out) / len(out) if out else math.nan
    return len(out), stopped, mean


def _f(x: float, d: int = 1) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.{d}f}"


def _row(name: str, s: Summary | None, c: Counts) -> str:
    if s is None:
        return f"| {name} | 0 | | | | | | | | | | | |"
    share = "-" if not math.isfinite(s.fee_share) else f"{s.fee_share * 100:.0f} %"
    return (
        f"| {name} | {s.n} | {_f(s.bp)} | {_f(s.gross_bp)} | {s.fees_bp:.1f} | {share} "
        f"| {_f(s.r, 2)} ({_f(s.r_ci[0], 2)}, {_f(s.r_ci[1], 2)}) | {s.win * 100:.0f} % "
        f"| {s.exited} | {c.trend_skipped} ({c.trades_skipped}) | {c.guarded} "
        f"| {c.re_fills} / {c.re_signals} | {c.taker_exits} |"
    )


def render(with_: Run, without: Run, first: date, last: date) -> tuple[str, dict[str, Any]]:
    a, b = summary(with_.trades), summary(without.trades)
    ca, cb = counts(with_.trades), counts(without.trades)
    n, stopped, own_bp = reentry_results(with_.filled)
    lines = [
        f"### The averages as pullbacks (#262), {first} → {last}",
        "",
        "The #198 replay twice in one process, C3-C5 out of the way (the per-trade edge): the "
        "bot's rules of PRD v3.30 (X1-X3 only on the target side of the close, the guard, the "
        "§7 re-entries) and the rules before them. bp and R net of fees; fee share = Σ fees / "
        "Σ gross P&L of the trades that grossed a gain. Exits skipped: X1-X3 on the trend side, "
        "one per level per 5-minute close (the trades with one). Re-entries: filled / "
        "signalled. Taker exits: resting exits placed on the wrong side of the market, filled at "
        "once as takers.",
        "",
        "| rules | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) "
        "| win | took an exit | exits skipped | guarded | re-entries | taker exits |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        _row(WITH.name, a, ca),
        _row(WITHOUT.name, b, cb),
        "",
        f"**The re-entries:** {ca.re_fills} filled of {ca.re_signals} signalled "
        f"({ca.re_refused} refused by the constitution, {ca.re_unfilled} not filled by the next "
        f"5-minute close), in {ca.trades_reentered} trades; {stopped} of the {n} filled were "
        f"stopped, and their own fills net {_f(own_bp)} bp each on average.",
    ]
    sidecar = {
        "window": [first.isoformat(), last.isoformat()],
        "with": None if a is None else _asdict(a),
        "without": None if b is None else _asdict(b),
        "counts_with": ca.__dict__,
        "counts_without": cb.__dict__,
        "reentries": {"filled": n, "stopped": stopped, "own_bp": _num(own_bp)},
    }
    return "\n".join(lines), sidecar


def _num(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _asdict(s: Summary) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in s.__dict__.items():
        if isinstance(v, float):
            out[k] = _num(v)
        elif isinstance(v, tuple):
            out[k] = [_num(x) for x in v]
        else:
            out[k] = v
    return out
