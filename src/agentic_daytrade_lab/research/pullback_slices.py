"""#222: pullback slices (PRD v3.25 E4 §3) against today's rules (v3.24: one exit per slice, the
breakout add), on the #198 replay's 74 days, in one process, run once.

The same replay (`playbook_replay`, the walls repriced at each 5-minute close, the perpetual's
flow where it is on disk) four times: today's rules and today's rules with pullback slices placed
as live mode would place them (`ReplayConfig.pullback`), each with C3-C5 out of the way (the
per-trade edge) and with them (the account). The walk-forward split is #198's: in sample to
2026-11-25, out of sample after; nothing is chosen here, both halves are read once.

Reported: per-trade R and bp net of fees with counts, how often a pullback slice fires and what
came of it, each pullback slice's own result (in R of its own stop and in bp), the exits that
filled, and the account under C3-C5.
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
from agentic_daytrade_lab.research.exits_per_slice import _share, exit_counts
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, ReplayTrade, Run
from agentic_daytrade_lab.research.store import ResearchStore, finding
from agentic_daytrade_lab.trading.constitution import Leg, worst_case_loss

START = "<!-- pullback-slices:start -->"
END = "<!-- pullback-slices:end -->"
SIDECAR = "playbook-replay-pullback-slices.json"

TODAY = ReplayConfig(name="today's rules (v3.24)", exits="per_slice")
PULLBACK = replace(TODAY, name="with pullback slices (v3.25)", pullback=True)


def run(store: ResearchStore, report: Path | None) -> int:
    inputs = ps.load(store)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    runs: dict[str, tuple[Run, Run]] = {}
    used: dict[date, str] = {}
    for name, cfg in (("today", TODAY), ("pullback", PULLBACK)):
        edge, used = ps.replay(inputs, cfg, limits=False)
        bot, _ = ps.replay(inputs, cfg)
        runs[name] = (edge, bot)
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


@dataclass(frozen=True)
class PullbackResult:
    """One filled pullback slice: its fills, netted, against its own stop."""

    trade: int
    label: str
    entered: date
    pnl_btc: float
    risk_btc: float
    notional_btc: float
    stopped: bool

    @property
    def r(self) -> float:
        return self.pnl_btc / self.risk_btc if self.risk_btc > 0 else math.nan

    @property
    def bp(self) -> float:
        return self.pnl_btc / self.notional_btc * 1e4 if self.notional_btc > 0 else math.nan


def pullback_results(trades: Sequence[ReplayTrade]) -> list[PullbackResult]:
    """Every filled pullback slice's own result: its entry and its exits or stop, net of fees;
    1 R is its loss at its own stop, one tick and the taker fees included."""
    out = []
    for t in trades:
        for label, stop in t.pb_stops.items():
            fills = [f for f in t.fills if f.label == label]
            entry = next((f for f in fills if f.kind == "entry"), None)
            if entry is None:
                continue
            leg = Leg(entry.usd, entry.price)
            fee = ps.CONST.taker_fee
            risk = worst_case_loss([leg], None, stop, ps.CONST) + leg.amount * fee / leg.price
            out.append(
                PullbackResult(
                    trade=t.number,
                    label=label,
                    entered=entry.time.date(),
                    pnl_btc=sum(f.pnl_btc for f in fills),
                    risk_btc=risk,
                    notional_btc=entry.usd / entry.price,
                    stopped=any(f.kind == "stop" for f in fills),
                )
            )
    return out


def result_line(name: str, xs: Sequence[PullbackResult]) -> str:
    if not xs:
        return f"| {name} | 0 | | | | |"
    rs = [x.r for x in xs]
    bps = [x.bp for x in xs]
    lo, hi = ps.ci95(rs)
    blo, bhi = ps.ci95(bps)
    return (
        f"| {name} | {len(xs)} | {sum(r > 0 for r in rs) / len(xs) * 100:.0f} "
        f"| {ps.f(statistics.fmean(rs))} ({ps.f(lo)}, {ps.f(hi)}) "
        f"| {ps.f(statistics.fmean(bps), 1)} ({ps.f(blo, 1)}, {ps.f(bhi, 1)}) "
        f"| {sum(x.stopped for x in xs) / len(xs) * 100:.0f} % |"
    )


def frequency(trades: Sequence[ReplayTrade]) -> dict[str, Any]:
    with_pb = [t for t in trades if t.pb_stops]
    return {
        "trades": len(trades),
        "signals": sum(t.pb_signals for t in trades),
        "trades_with_a_signal": sum(1 for t in trades if t.pb_signals),
        "filled": sum(len(t.pb_stops) for t in trades),
        "trades_with_a_pullback_slice": len(with_pb),
        "refused": sum(t.pb_refused for t in trades),
        "unfilled_by_the_next_5m_close": sum(t.pb_unfilled for t in trades),
        "setups_ended_by_sma20": sum(1 for t in trades if t.pb_ended),
    }


def render(runs: dict[str, tuple[Run, Run]], used: dict[date, str]) -> tuple[str, dict[str, Any]]:
    (t_edge, t_bot), (p_edge, p_bot) = runs["today"], runs["pullback"]
    lines = [
        "### Pullback slices vs today's rules (#222, PRD v3.25), the same 74 days, once",
        "",
        "The replay of #198 four times in one process: today's rules (v3.24: one exit per slice, "
        "the breakout add) and the same with pullback slices placed as the bot's live mode would "
        "(`trading/pullback.py`: the trend test, the touch of EMA 9 with an open and a close "
        "above it, the lateral test between the walls, the close across SMA 20 ending the "
        "setup, the flow gate; its own stop; C2 with every slice to its own stop), each without "
        "and with C3-C5. R and bp as above, net of fees; a trade's R counts each pullback slice "
        "to its own stop.",
        "",
        "**Per trade (C3-C5 out of the way)**",
        "",
        *ps.table(
            [
                ("today, in sample", ps.in_sample(t_edge.trades)),
                ("**with pullbacks, in sample**", ps.in_sample(p_edge.trades)),
                ("today, out of sample", ps.out_of_sample(t_edge.trades)),
                ("**with pullbacks, out of sample**", ps.out_of_sample(p_edge.trades)),
                ("today, all 74 days", t_edge.filled),
                ("**with pullbacks, all 74 days**", p_edge.filled),
            ]
        ),
        "",
    ]
    freq = frequency(p_edge.filled)
    freq_bot = frequency(p_bot.filled)
    lines += [
        "**How often a pullback slice fires** (C3-C5 out of the way): "
        f"{freq['signals']} signals in {freq['trades_with_a_signal']} of {freq['trades']} trades; "
        f"{freq['filled']} pullback slices filled, in {freq['trades_with_a_pullback_slice']} "
        f"trades; {freq['unfilled_by_the_next_5m_close']} entries unfilled by the next 5-minute "
        f"close, {freq['refused']} refused by C2-C5; the setup ended by a close across SMA 20 in "
        f"{freq['setups_ended_by_sma20']} trades. With C3-C5: {freq_bot['signals']} signals, "
        f"{freq_bot['filled']} filled.",
        "",
        "**Each pullback slice's own result** (its fills net of fees; R of its own stop)",
        "",
        "| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | stopped |",
        "|---|---|---|---|---|---|",
    ]
    own = pullback_results(p_edge.filled)
    own_in = [x for x in own if x.entered < ps.OOS_FROM]
    own_out = [x for x in own if x.entered >= ps.OOS_FROM]
    lines += [
        result_line("in sample", own_in),
        result_line("out of sample", own_out),
        result_line("all 74 days", own),
        result_line("with C3-C5, all", pullback_results(p_bot.filled)),
        "",
    ]
    with_pb = [t for t in p_edge.filled if t.pb_stops]
    same = {t.number for t in with_pb}
    lines += [
        "**The trades a pullback slice joined**, against the same trades without it (today):",
        "",
        *ps.table(
            [
                ("today, those trades", [t for t in t_edge.filled if t.number in same]),
                ("with their pullback slices", with_pb),
            ]
        ),
        "",
        "**The account with C3-C5: today's rules**",
        "",
    ]
    t_days, t_sum = ps.day_lines(t_bot, used)
    p_days, p_sum = ps.day_lines(p_bot, used)
    lines += t_days[2:]
    lines += ["", "**The account with C3-C5: with pullback slices**", "", *p_days[2:]]
    lines += [
        "",
        *ps.table(
            [
                ("today, trades with C3-C5", t_bot.filled),
                ("with pullbacks, trades with C3-C5", p_bot.filled),
            ]
        ),
        "",
        "**Exits filled** (share of filled trades, C3-C5 out of the way)",
        "",
    ]
    sidecar_exits: dict[str, Any] = {}
    for name, edge in (("today", t_edge), ("with pullbacks", p_edge)):
        trades = edge.filled
        by_step, by_level = exit_counts(trades)
        steps = ", ".join(
            f"{k.replace('step ', 'exit ')} {_share(v, len(trades))}"
            for k, v in sorted(by_step.items())
        )
        levels = ", ".join(f"{k} {_share(v, len(trades))}" for k, v in sorted(by_level.items()))
        lines += [f"- **{name}** ({len(trades)} trades): {steps}.", f"  By level: {levels}."]
        sidecar_exits[name] = {
            "trades": len(trades),
            "by_exit": dict(by_step),
            "by_level": dict(by_level),
        }

    findings = []
    for label, half, trades in (
        ("today", "in sample", ps.in_sample(t_edge.trades)),
        ("with pullbacks", "in sample", ps.in_sample(p_edge.trades)),
        ("today", "out of sample", ps.out_of_sample(t_edge.trades)),
        ("with pullbacks", "out of sample", ps.out_of_sample(p_edge.trades)),
    ):
        s = ps.stats(trades)
        if s is not None:
            findings.append(
                finding(f"E [bp], {label}, {half}", s.bp, "bp", s.n, s.bp_ci[0], s.bp_ci[1])
            )
            findings.append(finding(f"E [R], {label}, {half}", s.r, "R", s.n, s.r_ci[0], s.r_ci[1]))
    for half, xs in (("in sample", own_in), ("out of sample", own_out)):
        if xs:
            rs = [x.r for x in xs]
            lo, hi = ps.ci95(rs)
            findings.append(
                finding(
                    f"pullback slice's own E [R], {half}",
                    statistics.fmean(rs),
                    "R",
                    len(xs),
                    lo,
                    hi,
                )
            )
    for label, summ in (("today", t_sum), ("with pullbacks", p_sum)):
        findings.append(
            finding(
                f"mean day P&L with C3-C5, {label}", summ["mean_pct_b"], "% of B", int(summ["days"])
            )
        )
    s_out = ps.stats(ps.out_of_sample(p_edge.trades))
    t_out = ps.stats(ps.out_of_sample(t_edge.trades))
    edge_now = s_out is not None and s_out.r_ci[0] > 0
    status = "edge" if edge_now else "no edge"

    def g(x: float | None) -> str:
        return "-" if x is None or not math.isfinite(x) else f"{x:+.1f}"

    summary = (
        f"Pullback slices (v3.25) vs today's rules: out of sample "
        f"{g(s_out.bp if s_out else None)} bp a trade (n {s_out.n if s_out else 0}) vs "
        f"{g(t_out.bp if t_out else None)} bp (n {t_out.n if t_out else 0}); "
        f"{freq['filled']} pullback slices filled in {freq['trades']} trades; with C3-C5 the "
        f"account averages {p_sum['mean_pct_b']:+.3f} % of B a day vs {t_sum['mean_pct_b']:+.3f}."
    )
    sidecar = {
        "study": "playbook-replay-pullback-slices",
        "title": "Pullback slices vs today's rules (#222)",
        "status": status,
        "summary": summary,
        "findings": findings,
        "frequency": {"no_limits": freq, "with_limits": freq_bot},
        "own_result": {
            "n": len(own),
            "in_sample_n": len(own_in),
            "out_of_sample_n": len(own_out),
            "stopped": sum(x.stopped for x in own),
            "pnl_btc": sum(x.pnl_btc for x in own),
        },
        "exits": sidecar_exits,
        "days": {"today": t_sum, "with_pullbacks": p_sum},
    }
    return "\n".join(lines), sidecar
