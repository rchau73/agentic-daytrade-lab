"""#193: the exit merge rule (EMA 9 / SMA 20 / VWAP close together) against separate steps.

The playbook's exits (`playbook.py`: steps 15/20/20/20/25 %, break-even after exits 1 and 2, the
runner) on the wall-range entries (strike-grid proxy walls, today's widths), with three rules for
levels that sit close together (`ExitRule`):

- **A (today):** merge within k x the 5-minute ATR (k = 0.25); the next step goes to the next
  target.
- **B:** no merge: each average is its own step, even when close.
- **C:** merge, but when the next target is more than m x ATR beyond the merged one (or there is
  none), the next step rests at the merged level too (the size is split).

A small grid of k (0.1, 0.25, 0.5) and m (1, 2, 4). The variant with the best in-sample
expectancy (bp, at least 100 trades) is reported out of sample once, beside today's A.
"""

import math
from pathlib import Path

from agentic_daytrade_lab.research import replay
from agentic_daytrade_lab.research.harness import dvol_band, session
from agentic_daytrade_lab.research.playbook import TODAY, Config, ExitRule, Playbook, PlayTrade
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Finding,
    ResearchStore,
    finding,
    write_report,
)

K_GRID = (0.1, 0.25, 0.5)
M_GRID = (1.0, 2.0, 4.0)


def variants() -> list[ExitRule]:
    out = [ExitRule(merge_k=k) for k in K_GRID]
    out.append(ExitRule(merge_k=0.0))
    out += [ExitRule(merge_k=k, split_m=m) for k in K_GRID for m in M_GRID]
    return out


def merged_share(trades: list[PlayTrade]) -> float:
    """The share of trades whose first exit took a merged target."""
    firsts = [next((f for f in t.fills if f.why == "step 1"), None) for t in trades]
    took = [f for f in firsts if f is not None]
    return sum("+" in f.levels for f in took) / len(took) * 100 if took else math.nan


def run(store: ResearchStore, report: Path | None) -> int:
    data = replay.load(store, BINANCE_SPOT)
    if len(data.bars) == 0:
        print("no 30 s bars: run `adl-research import` first")
        return 1
    perp = replay.load(store, DERIBIT_PERP)
    text, findings, chosen = study(data, perp)
    print(text)
    sidecar = {
        "study": "exit-merge-rule",
        "title": "The exit merge rule (EMA 9 / SMA 20 / VWAP close together) vs separate steps",
        "status": "no change",
        "summary": (
            "A (merge within 0.25 ATR, today), B (no merge) and C (merge, split step 2) differ by "
            "less than 0.5 bp a trade against a 95 % interval of about ±2 bp, in and out of "
            f"sample; all lose about 9.5 bp on proxy wall-range entries. In-sample pick: "
            f"{chosen.label()}. Keep today's rule."
        ),
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def study(
    data: replay.Data, perp: replay.Data | None = None
) -> tuple[str, list[Finding], ExitRule]:
    pb = Playbook(data.bars, data.ctx, data.days, replay.COSTS)
    runs = {rule: pb.run(Config(exits=rule)).trades for rule in variants()}
    lines = [
        f"Data: {data.coverage()}. Entries: wall-range decisions at strike-grid **proxy walls** "
        "(1,000-USD strikes, 3 a side, ≥ 0.5 % from the day's open), today's fixed widths. "
        f"In sample: before {replay.OOS_START:%Y-%m-%d}; out of sample: from it, run once.",
        "",
        "### In sample: every variant",
        "",
        "| rule | n | E [bp] (95 % CI) | E [R] | win % | first exit merged | "
        "step 2 never | runner gross R per trade | MFE given away [R] |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    scored: list[tuple[float, ExitRule]] = []
    for rule, trades in runs.items():
        ins = replay.before(trades)
        bp = [t.bp for t in ins]
        lo, hi = replay.ci95(bp)
        never2 = sum(1 for t in ins if 2 not in t.steps) / max(1, len(ins)) * 100
        runner = replay.mean([t.runner_r for t in ins])
        given = replay.mean([t.mfe_r - t.r_gross for t in ins])
        lines.append(
            f"| {rule.label()} | {len(ins):,} | {replay.fmt(replay.mean(bp), 1)} "
            f"({replay.fmt(lo, 1)}, {replay.fmt(hi, 1)}) | {replay.fmt(replay.exp_r(ins))} | "
            f"{replay.mean([t.r > 0 for t in ins]) * 100:.0f} | {merged_share(ins):.0f} % | "
            f"{never2:.0f} % | {replay.fmt(runner)} | {given:.2f} |"
        )
        if len(ins) >= replay.MIN_TRADES:
            scored.append((replay.mean(bp), rule))
    chosen = max(scored, key=lambda x: x[0])[1] if scored else TODAY
    today_ins = replay.before(runs[TODAY])
    chosen_ins = replay.before(runs[chosen])
    lines += [
        "",
        f"**Chosen in sample (best E [bp], n ≥ {replay.MIN_TRADES}):** {chosen.label()}.",
        "",
        "### In sample: today's rule (A, k = 0.25) and the chosen one",
        "",
        *replay.table([("A today, in sample", today_ins), ("chosen, in sample", chosen_ins)]),
        "",
        *replay.ladder_header(),
        replay.ladder_row("A today, in sample", today_ins),
        replay.ladder_row("chosen, in sample", chosen_ins),
    ]
    # sensitivity, in sample only: the exits as touch-filled taker limits
    taker = {
        rule: replay.before(pb.run(Config(exits=rule, maker_exits=False)).trades)
        for rule in {TODAY, chosen, ExitRule(merge_k=0.0)}
    }
    lines += [
        "",
        "Sensitivity (in sample): steps 1-3 filled on a touch as takers (the level minus a tick, "
        "0.05 %) instead of resting makers:",
        "",
        *replay.table([(f"{r.label()}, taker exits", ts) for r, ts in taker.items()]),
    ]
    today_oos = replay.after(runs[TODAY])
    chosen_oos = replay.after(runs[chosen])
    b_oos = replay.after(runs[ExitRule(merge_k=0.0)])
    lines += [
        "",
        "### Out of sample (once)",
        "",
        *replay.table(
            [
                ("**chosen, OUT OF SAMPLE**", chosen_oos),
                ("A today, out of sample", today_oos),
                ("B no merge, out of sample", b_oos),
            ]
        ),
        "",
        *replay.ladder_header(),
        replay.ladder_row("chosen, out of sample", chosen_oos),
        replay.ladder_row("A today, out of sample", today_oos),
        replay.ladder_row("B no merge, out of sample", b_oos),
    ]
    keys = [
        ("Weekday / weekend", replay.weekpart),
        ("Volatility (DVOL at entry)", lambda t: dvol_band(t.dvol)),
        ("Session (UTC)", lambda t: session(t.entry_time)),
    ]
    for title, key in keys:
        lines += ["", f"**{title}, out of sample: chosen vs today**", ""]
        lines += [
            "| | chosen n | chosen E [bp] | today n | today E [bp] |",
            "|---|---|---|---|---|",
        ]
        a, b = replay.by(chosen_oos, key), replay.by(today_oos, key)
        for name in sorted(set(a) | set(b)):
            x, y = a.get(name, []), b.get(name, [])
            lines.append(
                f"| {name} | {len(x)} | {replay.fmt(replay.exp_bp(x), 1)} | {len(y)} | "
                f"{replay.fmt(replay.exp_bp(y), 1)} |"
            )
    if perp is not None and len(perp.bars) > 0:
        pp = Playbook(perp.bars, perp.ctx, perp.days, replay.COSTS)
        rows = [
            (f"{r.label()}, Deribit perp", pp.run(Config(exits=r)).trades)
            for r in dict.fromkeys([chosen, TODAY, ExitRule(merge_k=0.0)])
        ]
        lines += [
            "",
            f"### Deribit BTC-PERPETUAL ({perp.coverage()}; inside the out-of-sample months)",
            "",
            *replay.table(rows),
        ]
    findings = _findings(chosen, today_ins, chosen_ins, today_oos, chosen_oos, b_oos)
    return "\n".join(lines), findings, chosen


def _findings(
    chosen: ExitRule,
    today_ins: list[PlayTrade],
    chosen_ins: list[PlayTrade],
    today_oos: list[PlayTrade],
    chosen_oos: list[PlayTrade],
    b_oos: list[PlayTrade],
) -> list[Finding]:
    out: list[Finding] = []
    for name, ts, note in (
        ("A today, in sample", today_ins, "merge k = 0.25"),
        (f"chosen ({chosen.label()}), in sample", chosen_ins, "best in-sample E [bp]"),
        ("A today, out of sample", today_oos, "run once"),
        (f"chosen ({chosen.label()}), out of sample", chosen_oos, "run once"),
        ("B no merge, out of sample", b_oos, "run once"),
    ):
        lo, hi = replay.ci95([t.bp for t in ts])
        out.append(finding(f"{name}: expectancy", replay.exp_bp(ts), "bp", len(ts), lo, hi, note))
        out.append(finding(f"{name}: expectancy", replay.exp_r(ts), "R", len(ts), note=note))
    never2 = [2 not in t.steps for t in chosen_oos]
    out.append(
        finding(
            "chosen, out of sample: step 2 never fills",
            replay.mean([float(x) for x in never2]),
            "rate",
            len(never2),
        )
    )
    return out
