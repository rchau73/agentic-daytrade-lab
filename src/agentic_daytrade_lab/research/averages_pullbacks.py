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

**#267 (`run_v331`, `--reentry-v331`):** three runs, the same way: the v3.31 re-entries (armed
at the 5-minute close, entered on 30 s with a 30 s stop, the time stop, the strong trend, none
after or beyond X5, no VWAP in the first UTC hour), the v3.30 ones (`reentries="v3.30"`), and
none (`"off"`: the live config, the exits filter and the guard on). Besides the columns below:
the re-entries by how they ended (stop, time stop, exits), their median stop in bp, and their own
net bp and win rate. Its block has its own markers (`reentry-v331:<first>:<last>`).

Reported per run: trades, net bp per trade, gross bp, fees bp, the fee share, E[R] with its
95 % CI, win rate, the trades that took an exit, the exits skipped on the trend side (one per
level per 5-minute close, and the trades with one), the exits the guard kept, the re-entries
(signalled, filled, refused, unfilled) and the taker exits (resting exits that filled at once on
the wrong side of the market).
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
from agentic_daytrade_lab.research.exits_beyond_range import Summary, summary
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, ReplayTrade, Run
from agentic_daytrade_lab.research.store import ResearchStore

WITH = ReplayConfig(
    name="with #262 (v3.30)", exits="per_slice", averages_pullbacks=True, reentries="v3.30"
)
WITHOUT = replace(WITH, name="without it (v3.29)", averages_pullbacks=False)
KEY = "averages-pullbacks"
V331 = replace(WITH, name="v3.31 re-entries (#267)", reentries="v3.31")
V330 = replace(WITH, name="v3.30 re-entries (#262)", reentries="v3.30")
NO_REENTRIES = replace(WITH, name="no re-entries (live)", reentries="off")
KEY_V331 = "reentry-v331"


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


def run_v331(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    """#267: v3.31 re-entries, v3.30 re-entries and none, in one process, C3-C5 off."""
    inputs = ps.load(store, first, last)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    runs: list[Run] = []
    for cfg in (V331, V330, NO_REENTRIES):
        run_, _ = ps.replay(inputs, cfg, limits=False, first=first, last=last)
        runs.append(run_)
    text, sidecar = render_v331(runs, first, last)
    print(text)
    if report is not None:
        write_block(report, text, first, last, KEY_V331)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        name = f"{KEY_V331}-{first}-{last}.json"
        write_text(report.with_name(name), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def markers(first: date, last: date, key: str = KEY) -> tuple[str, str]:
    """One block per window, so the sample and the full history sit side by side."""
    key = f"{key}:{first}:{last}"
    return f"<!-- {key}:start -->", f"<!-- {key}:end -->"


def write_block(report: Path, text: str, first: date, last: date, key: str = KEY) -> None:
    """The window's result between its own markers in `report` (added at the end the first
    time): the prose around it is kept."""
    start, end = markers(first, last, key)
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


@dataclass(frozen=True)
class Reentries:
    """The filled re-entries' own results (#267), from each one's fills."""

    filled: int
    stopped: int  # ended by their own stop
    time_stopped: int  # ended by the time stop
    exited: int  # ended by an exit (or a close-all, the end of the data)
    median_stop_bp: float  # |entry - its stop| / entry at the fill
    net_bp: float  # mean net bp of their own fills
    win: float  # share with their own fills net > 0


def reentries(trades: Sequence[ReplayTrade]) -> Reentries:
    nets: list[float] = []
    stops: list[float] = []
    ended = {"stop": 0, "time stop": 0, "exits": 0}
    for t in trades:
        for label, stop in t.re_stops.items():
            fills = [f for f in t.fills if f.label == label]
            entry = next((f for f in fills if f.kind == "entry"), None)
            if entry is None:
                continue
            nets.append(sum(f.pnl_btc for f in fills) / (entry.usd / entry.price) * 1e4)
            stops.append(abs(entry.price - stop) / entry.price * 1e4)
            last = fills[-1].kind
            ended[last if last in ("stop", "time stop") else "exits"] += 1
    return Reentries(
        filled=len(nets),
        stopped=ended["stop"],
        time_stopped=ended["time stop"],
        exited=ended["exits"],
        median_stop_bp=statistics.median(stops) if stops else math.nan,
        net_bp=statistics.fmean(nets) if nets else math.nan,
        win=sum(x > 0 for x in nets) / len(nets) if nets else math.nan,
    )


def _row_v331(name: str, s: Summary | None, c: Counts, r: Reentries) -> str:
    if s is None:
        return f"| {name} | 0 |" + " |" * 15
    share = "-" if not math.isfinite(s.fee_share) else f"{s.fee_share * 100:.0f} %"
    stop = "-" if not math.isfinite(r.median_stop_bp) else f"{r.median_stop_bp:.1f}"
    win = "-" if not math.isfinite(r.win) else f"{r.win * 100:.0f} %"
    return (
        f"| {name} | {s.n} | {_f(s.bp)} | {_f(s.gross_bp)} | {s.fees_bp:.1f} | {share} "
        f"| {_f(s.r, 2)} ({_f(s.r_ci[0], 2)}, {_f(s.r_ci[1], 2)}) | {s.win * 100:.0f} % "
        f"| {s.exited} | {c.guarded} | {c.re_fills} / {c.re_signals} "
        f"| {r.stopped} / {r.time_stopped} / {r.exited} | {stop} | {_f(r.net_bp)} | {win} "
        f"| {c.taker_exits} |"
    )


def render_v331(runs: Sequence[Run], first: date, last: date) -> tuple[str, dict[str, Any]]:
    """The three runs' table (v3.31, v3.30, none) and the sidecar."""
    rows = []
    side: dict[str, Any] = {"window": [first.isoformat(), last.isoformat()], "runs": {}}
    for r in runs:
        s, c, re_ = summary(r.trades), counts(r.trades), reentries(r.filled)
        rows.append(_row_v331(r.config.name, s, c, re_))
        side["runs"][r.config.name] = {
            "summary": None if s is None else _asdict(s),
            "counts": c.__dict__,
            "reentries": {
                k: _num(v) if isinstance(v, float) else v for k, v in re_.__dict__.items()
            },
        }
    lines = [
        f"### Re-entries v3.31 (#267) against v3.30 and none, {first} → {last}",
        "",
        "The #198 replay three times in one process, C3-C5 out of the way (the per-trade edge), "
        "all with the trend-side exit filter and the guard of v3.30: the v3.31 re-entries "
        "(armed at the 5-minute close with a strong trend, none after or beyond X5, no VWAP in "
        "the first UTC hour; a stop at each 30 s close with its stop one tick beyond that bar; "
        "the time stop at the 3rd 30 s close), the v3.30 ones (the entry at the 5-minute close, "
        "the stop beyond the touch candle) and none (the live config). bp and R net of fees. "
        "Re-entries: filled / signalled; ended by: their own stop / the time stop / an exit (a "
        "close-all or the end of the data counts as an exit); stop bp: the median distance from "
        "the fill to the slice's stop; own bp and win: the re-entered slices' own fills.",
        "",
        "| rules | trades | net bp / trade | gross bp | fees bp | fee share | E[R] (95 % CI) "
        "| win | took an exit | guarded | re-entries | ended by stop / time stop / exit "
        "| stop bp (median) | re-entry own bp | re-entry win | taker exits |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        *rows,
    ]
    return "\n".join(lines), side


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
