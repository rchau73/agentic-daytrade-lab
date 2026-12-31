"""The walls from the 1DTE chain instead of the 0DTE chain, replayed (the owner, 2026-12-31).
Research only, no rule change (tier: none). Which expiry the walls come from is the core of the
playbook (PRD E4: the 0DTE put/call walls), so a change would be the owner's decision.

The owner: "Can you run the simulation for wall ranges and entries for DTE1 instead DTE0. Make a
comparison, just like the others."

Pre-registered (written and committed before any replay was read)
---------------------------------------------------------------

**The two runs** (both counted and reported):
- `BASE`: today's walls, from the nearest expiry after each chain snapshot. This is the
  range-width study's `BASE` run (the same code and period, 757 trades); its cached run is read
  when it exists, else it is replayed.
- `DTE1`: the same replay with every chain snapshot cut to the **live bot's 0DTE expiry + 1
  day** (`walls_history.next_expiry(at) + 1 day`, 08:00 UTC): from 08:00 UTC to midnight, the
  expiry after the one the bot trades today; a snapshot without that expiry is skipped (the walls
  then age as for a missing snapshot, `playbook_study.MAX_AGE`). Gamma uses the real time to that
  expiry (`data.gex`), so the 1DTE walls weigh open interest by its own, flatter gamma.

**What the history allows** (stated in the report): the copied snapshots never hold the expiry of
their own UTC day (`walls_history`). Before 08:00 UTC, `BASE` already reads the next day's expiry,
which is exactly the live bot's 1DTE. So both runs read the same chain before 08:00 UTC, and the
comparison measures 08:00-24:00 UTC. The session split shows it: Asia 00-08 should differ only
through trades carried over from the previous day.

**Each run is the full replay** (`playbook_replay` with the live rules `first_exit_target.LIVE`:
the pullback slices live, DCA both ways, the wall ladder, the first exit at the averages; C3-C5
out of the way), 2026-10-07 → 2026-12-19, the walls repriced at each 5-minute close from the
chain (`RepricedWalls`), today's range widths by day type. The expiry moves everything
downstream: the walls, the regime and flip, the ranges, the decisions, the entries' zone, the
stops capped at the range's edge, the exits at the next ranges' edges. Nothing is relabelled.

**Per run**, in sample (before `playbook_study.OOS_FROM`, 2026-11-26) and out of sample, the
range-width study's figures (`range_width.figures`): trades, decisions, the direction hit rate
with study 1's barrier at today's width, reversal against break, the first exit filled, stopped at
break-even and at full risk, bp per trade net of fees and before fees with a 95 % by-day bootstrap
interval, weekly B with its interval, the max drawdown in B, fees per trade.

**Against BASE**, paired by day (`range_width.paired`): Δ bp per trade and Δ weekly B, 95 % by-day
bootstrap (2,000 draws), all days.

**The walls themselves**, at every hourly snapshot that both chains have (each read at its own
underlying, today's widths): how often the top call wall, the top put wall and the gamma regime
are the same; the median distance between the two runs' top walls and from the price, in % of the
price; the median hours to expiry. Split before and after 08:00 UTC.

**Splits:** by session (`harness.session`) and gamma regime, both runs, n < 30 flagged thin.

**Decision rule** (out of sample, all days; there is one alternative, so no grid neighbours):
- **CHALLENGER IN PAPER** when all hold: DTE1 beats BASE out of sample and the by-day interval of
  the difference in bp per trade or in weekly B excludes 0 (above it); n >= 30 DTE1 trades out of
  sample; and DTE1 is also better in sample on the same metric (point estimate), so it is not a
  one-period win;
- **ITERATE** when the point estimate (bp per trade or weekly B) is better out of sample but the
  interval includes 0, or n < 30, or the in-sample difference points the other way;
- **REJECT** otherwise.

**Live testnet:** none. The live recorder stores only the 0DTE walls, so there is nothing to
relabel.

**Running.** One replay a call (`--variant`), cached under `<cache>/<vid>-<first>-<last>.json`
(git-ignored); `--report-only` writes the report from the cache. A replay stops (`TooBusy`) when
the 5-minute load is 9 or more: the live bot runs here. Backtest figures are a replay on rebuilt
walls, net of fees (taker entries, maker exits, the entries' 20-tick slip).
"""

import json
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import range_width as rw
from agentic_daytrade_lab.research import walls_history
from agentic_daytrade_lab.research.store import ResearchStore
from agentic_daytrade_lab.research.walls_history import Chain, reprice

KEY = "dte1-walls"
VIDS = ("BASE", "DTE1")
MIN_N = rw.MIN_N


# --------------------------------------------------------------------------- the decision rule


def verdict(out: rw.Paired, inside: rw.Paired) -> str:
    """The pre-registered rule (module docstring): `out` and `inside` are DTE1 - BASE."""
    better = [m for m, x in (("bp", out.bp), ("week", out.week)) if x is not None and x > 0]
    if not better:
        return "REJECT"
    cleared = [
        m
        for m in better
        if (ci := (out.bp_ci if m == "bp" else out.week_ci)) is not None and ci[0] > 0
    ]
    if not cleared:
        return "ITERATE: better, but the interval includes 0"
    if out.n < MIN_N:
        return f"ITERATE: {out.n} trades out of sample (< {MIN_N})"
    for m in cleared:
        x = inside.bp if m == "bp" else inside.week
        if x is not None and x > 0:
            return "CHALLENGER IN PAPER"
    return "ITERATE: in sample the difference points the other way"


# --------------------------------------------------------------------------- the walls


@dataclass(frozen=True)
class WallPair:
    """One hourly snapshot read from both chains."""

    time: datetime
    spot: float
    hours0: float
    hours1: float
    call0: float | None
    call1: float | None
    put0: float | None
    put1: float | None
    regime0: str | None
    regime1: str | None


def _row(chain: Chain) -> WallRow:
    return reprice(chain, chain.time, chain.underlying)


def wall_pairs(base: Sequence[Chain], dte1: Sequence[Chain]) -> list[WallPair]:
    """Every snapshot time both chains have, each read at its own underlying."""
    one = {c.time: c for c in dte1}
    out = []
    for c0 in base:
        c1 = one.get(c0.time)
        if c1 is None:
            continue
        r0, r1 = _row(c0), _row(c1)
        out.append(
            WallPair(
                c0.time,
                c0.underlying,
                (c0.expiry - c0.time).total_seconds() / 3600,
                (c1.expiry - c1.time).total_seconds() / 3600,
                r0.call_wall,
                r1.call_wall,
                r0.put_wall,
                r1.put_wall,
                r0.regime,
                r1.regime,
            )
        )
    return out


def _median(xs: Sequence[float]) -> float | None:
    return statistics.median(xs) if xs else None


def _same(pairs: Sequence[WallPair], a: str, b: str) -> float | None:
    both = [(getattr(p, a), getattr(p, b)) for p in pairs]
    known = [(x, y) for x, y in both if x is not None and y is not None]
    return sum(x == y for x, y in known) / len(known) if known else None


def _gap_pct(pairs: Sequence[WallPair], a: str, b: str) -> float | None:
    gaps = [
        abs(x - y) / p.spot * 100
        for p in pairs
        if (x := getattr(p, a)) is not None and (y := getattr(p, b)) is not None and p.spot > 0
    ]
    return _median(gaps)


def _from_price_pct(pairs: Sequence[WallPair], a: str) -> float | None:
    return _median(
        [
            abs(x - p.spot) / p.spot * 100
            for p in pairs
            if (x := getattr(p, a)) is not None and p.spot > 0
        ]
    )


def wall_figures(pairs: Sequence[WallPair]) -> dict[str, Any]:
    return {
        "snapshots": len(pairs),
        "same_call": _same(pairs, "call0", "call1"),
        "same_put": _same(pairs, "put0", "put1"),
        "same_regime": _same(pairs, "regime0", "regime1"),
        "call_gap_pct": _gap_pct(pairs, "call0", "call1"),
        "put_gap_pct": _gap_pct(pairs, "put0", "put1"),
        "call_from_price_pct": [
            _from_price_pct(pairs, "call0"),
            _from_price_pct(pairs, "call1"),
        ],
        "put_from_price_pct": [_from_price_pct(pairs, "put0"), _from_price_pct(pairs, "put1")],
        "hours_to_expiry": [
            _median([p.hours0 for p in pairs]),
            _median([p.hours1 for p in pairs]),
        ],
    }


def wall_split(pairs: Sequence[WallPair]) -> dict[str, dict[str, Any]]:
    return {
        "before 08:00 UTC": wall_figures([p for p in pairs if p.time.astimezone(UTC).hour < 8]),
        "08:00-24:00 UTC": wall_figures([p for p in pairs if p.time.astimezone(UTC).hour >= 8]),
        "all": wall_figures(pairs),
    }


# --------------------------------------------------------------------------- the report


def _p(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.0f} %"


def _f(x: float | None, d: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{d}f}"


def _pair_cells(p: rw.Paired) -> str:
    return f"{_f(p.bp, 1)} {rw._ci(p.bp_ci)} | {_f(p.week, 3)} {rw._ci(p.week_ci, 3)} | {p.n}"


def render(
    results: Mapping[str, rw.Result],
    walls: Mapping[str, Mapping[str, Any]],
    first: date,
    last: date,
) -> tuple[str, dict[str, Any]]:
    base, d1 = results["BASE"], results["DTE1"]
    p_in = rw.paired(d1, base, "in", None)
    p_out = rw.paired(d1, base, "out", None)
    decided = verdict(p_out, p_in)
    lines = [
        f"### {first} → {last}: 1DTE against 0DTE walls (held out from {ps.OOS_FROM})",
        "",
        f"**Verdict: {decided}.**",
        "",
        "DTE1 - BASE, paired by day (95 % by-day bootstrap):",
        "",
        "| sample | Δ bp per trade | Δ weekly B | DTE1 trades |",
        "|---|---|---|---:|",
        f"| in sample | {_pair_cells(p_in)} |",
        f"| out of sample | {_pair_cells(p_out)} |",
    ]
    samples: tuple[tuple[rw.Sample, str], ...] = (
        ("in", "In sample"),
        ("out", "Out of sample"),
        ("all", "All days"),
    )
    for sample, title in samples:
        lines += ["", f"**{title}:**", "", *rw.MAIN_HEAD]
        for vid in VIDS:
            lines.append(rw.main_row(vid, rw.figures(results[vid], sample)))
    lines += [
        "",
        "**The walls**, at the hourly snapshots both chains have, each read at its own price:",
        "",
        "| hours (UTC) | snapshots | same top call wall | same top put wall | same regime | "
        "median gap, call walls | median gap, put walls | call wall from price 0DTE / 1DTE | "
        "put wall from price 0DTE / 1DTE | hours to expiry 0DTE / 1DTE |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for name, w in walls.items():
        c, pu, h = w["call_from_price_pct"], w["put_from_price_pct"], w["hours_to_expiry"]
        lines.append(
            f"| {name} | {w['snapshots']} | {_p(w['same_call'])} | {_p(w['same_put'])} | "
            f"{_p(w['same_regime'])} | {_f(w['call_gap_pct'])} % | {_f(w['put_gap_pct'])} % | "
            f"{_f(c[0])} / {_f(c[1])} % | {_f(pu[0])} / {_f(pu[1])} % | "
            f"{_f(h[0], 0)} / {_f(h[1], 0)} |"
        )
    for sample, title in samples[:2]:
        lines += ["", f"**Splits, {title}:**"]
        lines += rw.split_lines(results, list(VIDS), sample, None)
    lines += [
        "",
        "Backtest: a replay on walls rebuilt from the copied hourly chains, repriced at each "
        "5-minute close, net of fees (taker entries, maker exits, the entries' 20-tick slip). "
        "Before 08:00 UTC both runs read the same chain (no same-day expiry in the copied data).",
    ]
    side = {
        "verdict": decided,
        "paired": {"in": p_in.__dict__, "out": p_out.__dict__},
        "walls": walls,
        "runs": {
            vid: {s: rw.figures(results[vid], s).__dict__ for s in ("in", "out", "all")}
            for vid in VIDS
        },
    }
    return "\n".join(lines), rw._finite(side)


# --------------------------------------------------------------------------- the study


def dte1_chains(store: ResearchStore, first: date, last: date) -> list[Chain]:
    """The 1DTE chains over the window `playbook_study.load` reads (its warm-up days included)."""
    a = datetime(first.year, first.month, first.day, tzinfo=UTC) - timedelta(days=ps.WARM_DAYS)
    b = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    return [c for c in walls_history.load_chains(store.root, dte=1) if a <= c.time < b]


def study(
    store: ResearchStore,
    first: date,
    last: date,
    report: Path | None,
    cache: Path,
    base_cache: Path,
    vids: Sequence[str] | None = None,
    report_only: bool = False,
    say: Callable[[str], None] = print,
) -> int:
    """Replay each run asked for (default: both) not cached yet, then write the report."""
    path = {v: rw.cache_path(cache, v, first, last) for v in VIDS}
    shared = rw.cache_path(base_cache, "BASE", first, last)
    if not path["BASE"].exists() and shared.exists():
        rw.save(rw.load(shared), path["BASE"])  # the range-width study's BASE: the same run
        say(f"BASE from {shared}")
    todo = [] if report_only else [v for v in (vids or VIDS) if not path[v].exists()]
    say(f"{len(todo)} run(s) to replay over {(last - first).days + 1} days; cache {cache}")
    if todo:
        rw.check_load()
        inputs = ps.load(store, first, last)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        base_v = rw.BY_ID["BASE"]
        for vid in todo:
            rw.check_load()
            ins = (
                inputs if vid == "BASE" else replace(inputs, chains=dte1_chains(store, first, last))
            )
            res = rw.replay_variant(ins, base_v, {}, first, last)
            res.vid = vid
            rw.save(res, path[vid])
            say(f"{vid}: {len(res.run.filled)} trades, {len(res.decisions)} decisions "
                f"in {res.seconds:.0f} s")  # fmt: skip
    if not all(p.exists() for p in path.values()):
        say("both runs are needed for the report: run without --report-only")
        return 1
    results = {v: rw.load(path[v]) for v in VIDS}
    base_chains = [
        c for c in walls_history.load_chains(store.root) if first <= c.time.date() <= last
    ]
    one = [c for c in dte1_chains(store, first, last) if first <= c.time.date() <= last]
    walls = wall_split(wall_pairs(base_chains, one))
    text, side = render(results, walls, first, last)
    say(text)
    if report is not None:
        ps.write_single(report, text, f"{KEY}:{first}:{last}")
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        write_text(
            report.with_suffix(".json"), json.dumps(body, indent=2, ensure_ascii=False) + "\n"
        )
    return 0
