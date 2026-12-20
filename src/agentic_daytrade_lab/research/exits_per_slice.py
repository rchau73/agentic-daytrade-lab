"""#210: one exit per slice, the break-even that pays its fees and the breakout add (PRD v3.24),
against today's rules (v3.23), on the #198 replay's 74 days, in one process, run once.

The same replay (`playbook_replay`, the walls repriced at each 5-minute close, the perpetual's
flow where it is on disk) four times: today's exits (`research/exits_v3_23.py`) and the new ones
(`trading/exits.py`), each with C3-C5 out of the way (the per-trade edge) and with them (the
account). The walk-forward split is #198's: in sample to 2026-11-25, out of sample after; nothing
is chosen here, both halves are read once.

Reported: per-trade R and bp net of fees with counts, the account's days under C3-C5, how often
each exit fills (by exit number and by level), the stop-outs, and the breakout add (how often it
fires, fills, is stopped, and the trades it was in).
"""

import json
import math
import statistics
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, ReplayTrade, Run
from agentic_daytrade_lab.research.store import ResearchStore, finding

START = "<!-- exits-per-slice:start -->"
END = "<!-- exits-per-slice:end -->"
SIDECAR = "playbook-replay-exits-per-slice.json"

TODAY = ReplayConfig(name="today's exits (v3.23)", exits="steps_v3_23")
PER_SLICE = ReplayConfig(name="one exit per slice (v3.24)", exits="per_slice")


def run(store: ResearchStore, report: Path | None) -> int:
    inputs = ps.load(store)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    runs: dict[str, tuple[Run, Run]] = {}
    used: dict[date, str] = {}
    for cfg in (TODAY, PER_SLICE):
        edge, used = ps.replay(inputs, cfg, limits=False)
        bot, _ = ps.replay(inputs, cfg)
        runs[cfg.exits] = (edge, bot)
    text, sidecar = render(runs, used)
    print(text)
    if report is not None:
        write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def write_block(report: Path, text: str) -> None:
    """The comparison between its own markers in `report` (added at the end the first time)."""
    doc = report.read_text() if report.exists() else ""
    if START not in doc:
        doc = f"{doc.rstrip()}\n\n{START}\n{END}\n"
    head, rest = doc.split(START, 1)
    tail = rest.split(END, 1)[1]
    write_text(report, f"{head}{START}\n{text}\n{END}{tail}")


# --------------------------------------------------------------------------- the numbers


def exit_counts(trades: Sequence[ReplayTrade]) -> tuple[Counter[str], Counter[str]]:
    """Per trade, each exit number and each level that filled at least once."""
    by_step: Counter[str] = Counter()
    by_level: Counter[str] = Counter()
    for t in trades:
        steps = {f.kind for f in t.fills if f.kind.startswith("step")}
        by_step.update(steps)
        levels = set()
        for f in t.fills:
            if not f.kind.startswith("step"):
                continue
            name = f.levels or "?"
            if name == "X5":
                name = "X5 (resting limit)" if f.fee_btc == 0 else "X5 (30 s signal)"
            levels.add(name)
        by_level.update(levels)
        if any(f.kind == "stop" for f in t.fills):
            by_level["stopped (any slice)"] += 1
        if any(f.kind == "close" for f in t.fills):
            by_level["closed (C3, the data's end, a continuation)"] += 1
    return by_step, by_level


def be_stops(trades: Sequence[ReplayTrade]) -> tuple[int, int]:
    """Trades with a stop fill after an exit, and how many of those stop fills netted >= 0."""
    n = wins = 0
    for t in trades:
        first = next((i for i, f in enumerate(t.fills) if f.kind.startswith("step")), None)
        if first is None:
            continue
        after = [f for f in t.fills[first:] if f.kind == "stop"]
        if after:
            n += 1
            wins += all(f.pnl_btc >= 0 for f in after)
    return n, wins


def adds(trades: Sequence[ReplayTrade]) -> dict[str, Any]:
    fired = [t for t in trades if t.add]
    out: dict[str, Any] = {"fired": len(fired), **Counter(t.add for t in fired)}
    filled = [t for t in fired if t.add in ("filled", "stopped")]
    if filled:
        out["trades_with_the_add_r"] = statistics.fmean(t.r(ps.CONST) for t in filled)
        out["trades_with_the_add_bp"] = statistics.fmean(t.bp for t in filled)
        out["n_with_the_add"] = len(filled)
    return out


def _share(n: int, total: int) -> str:
    return f"{n} ({n / total * 100:.0f} %)" if total else "0"


def render(runs: dict[str, tuple[Run, Run]], used: dict[date, str]) -> tuple[str, dict[str, Any]]:
    (t_edge, t_bot), (n_edge, n_bot) = runs["steps_v3_23"], runs["per_slice"]
    lines = [
        "### One exit per slice vs today's exits (#210, PRD v3.24), the same 74 days, once",
        "",
        "The replay of #198 four times in one process: today's exits (v3.23, frozen in "
        "`research/exits_v3_23.py`) and one exit per slice with the break-even that pays its "
        "fees and the breakout add (v3.24, `trading/exits.py`), each without and with C3-C5. "
        "R and bp as above, net of fees.",
        "",
        "**Per trade (C3-C5 out of the way)**",
        "",
        *ps.table(
            [
                ("today, in sample", ps.in_sample(t_edge.trades)),
                ("**per slice, in sample**", ps.in_sample(n_edge.trades)),
                ("today, out of sample", ps.out_of_sample(t_edge.trades)),
                ("**per slice, out of sample**", ps.out_of_sample(n_edge.trades)),
                ("today, all 74 days", t_edge.filled),
                ("**per slice, all 74 days**", n_edge.filled),
            ]
        ),
        "",
        "**The account with C3-C5: today's exits**",
        "",
    ]
    t_days, t_sum = ps.day_lines(t_bot, used)
    n_days, n_sum = ps.day_lines(n_bot, used)
    lines += t_days[2:]
    lines += ["", "**The account with C3-C5: one exit per slice**", "", *n_days[2:]]
    lines += [
        "",
        *ps.table(
            [
                ("today, trades with C3-C5", t_bot.filled),
                ("per slice, trades with C3-C5", n_bot.filled),
            ]
        ),
        "",
    ]
    lines += ["**How often each exit fills** (share of filled trades, C3-C5 out of the way)", ""]
    sidecar_exits: dict[str, Any] = {}
    for name, edge in (("today", t_edge), ("per slice", n_edge)):
        trades = edge.filled
        by_step, by_level = exit_counts(trades)
        n, wins = be_stops(trades)
        steps = ", ".join(
            f"{k.replace('step ', 'exit ')} {_share(v, len(trades))}"
            for k, v in sorted(by_step.items())
        )
        levels = ", ".join(f"{k} {_share(v, len(trades))}" for k, v in sorted(by_level.items()))
        lines += [
            f"- **{name}** ({len(trades)} trades): {steps}.",
            f"  By level: {levels}.",
            f"  Stopped after an exit: {n} trades, every stop fill net ≥ 0 in {wins}.",
        ]
        sidecar_exits[name] = {
            "trades": len(trades),
            "by_exit": dict(by_step),
            "by_level": dict(by_level),
            "stopped_after_an_exit": n,
            "stopped_after_an_exit_net_win": wins,
        }
    a = adds(n_edge.filled)
    a_bot = adds(n_bot.filled)
    lines += [
        "",
        "**The breakout add** (per slice, C3-C5 out of the way): "
        f"fired on {a['fired']} trades of {len(n_edge.filled)}: filled on "
        f"{a.get('filled', 0) + a.get('stopped', 0)} (stopped on {a.get('stopped', 0)} of them, "
        f"kept on {a.get('filled', 0)}), unfilled in its bar {a.get('unfilled', 0)}, refused by "
        f"C2-C5 {a.get('refused', 0)}."
        + (
            f" The {a['n_with_the_add']} trades with the add filled: "
            f"{a['trades_with_the_add_r']:+.2f} R, {a['trades_with_the_add_bp']:+.1f} bp a trade."
            if "n_with_the_add" in a
            else ""
        )
        + f" With C3-C5: fired {a_bot['fired']}, filled "
        f"{a_bot.get('filled', 0) + a_bot.get('stopped', 0)}, stopped {a_bot.get('stopped', 0)}.",
    ]
    findings = []
    for label, half, trades in (
        ("today", "in sample", ps.in_sample(t_edge.trades)),
        ("per slice", "in sample", ps.in_sample(n_edge.trades)),
        ("today", "out of sample", ps.out_of_sample(t_edge.trades)),
        ("per slice", "out of sample", ps.out_of_sample(n_edge.trades)),
    ):
        s = ps.stats(trades)
        if s is not None:
            findings.append(
                finding(f"E [bp], {label}, {half}", s.bp, "bp", s.n, s.bp_ci[0], s.bp_ci[1])
            )
            findings.append(finding(f"E [R], {label}, {half}", s.r, "R", s.n, s.r_ci[0], s.r_ci[1]))
    for label, summ in (("today", t_sum), ("per slice", n_sum)):
        findings.append(
            finding(
                f"mean day P&L with C3-C5, {label}", summ["mean_pct_b"], "% of B", int(summ["days"])
            )
        )
    s_out = ps.stats(ps.out_of_sample(n_edge.trades))
    t_out = ps.stats(ps.out_of_sample(t_edge.trades))
    edge_now = s_out is not None and s_out.r_ci[0] > 0
    status = "edge" if edge_now else "no edge"

    def g(x: float | None) -> str:
        return "-" if x is None or not math.isfinite(x) else f"{x:+.1f}"

    summary = (
        f"One exit per slice (v3.24) vs today's exits: out of sample "
        f"{g(s_out.bp if s_out else None)} bp a trade (n {s_out.n if s_out else 0}) vs "
        f"{g(t_out.bp if t_out else None)} bp (n {t_out.n if t_out else 0}); with C3-C5 the "
        f"account averages {n_sum['mean_pct_b']:+.3f} % of B a day vs {t_sum['mean_pct_b']:+.3f}."
    )
    sidecar = {
        "study": "playbook-replay-exits-per-slice",
        "title": "One exit per slice and the breakout add vs today's exits (#210)",
        "status": status,
        "summary": summary,
        "findings": findings,
        "exits": sidecar_exits,
        "breakout_add": {"no_limits": a, "with_limits": a_bot},
        "days": {"today": t_sum, "per_slice": n_sum},
    }
    return "\n".join(lines), sidecar
