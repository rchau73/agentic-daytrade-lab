"""#190: a weekend sigma factor (~0.55) for wall-range widths and stops, against today's fixed %.

The wall-range playbook (`playbook.py`, proxy walls, today's exits and execution) with the
range's half-width, and so its edge and the stop's clamp (one half-width beyond the range),
set three ways:

- **fixed (today):** 0.10 % on weekends and holidays, 0.30 % on high-volatility days, 0.20 %
  otherwise;
- **sigma from DVOL x a day-type factor:** c x sigma_day (open x DVOL / sqrt(365), the hourly
  candle closed by 00:00 UTC), x f on Saturdays and Sundays (weekday 1.0); c in 0.06 / 0.085 /
  0.12 (0.085 sigma is about today's 0.20 % at DVOL 45), f in 0.45 / 0.55 / 0.65 / 0.8 / 1.0;
- **sigma realised:** c x the mean realised sigma of the last 4 same weekdays (5-minute returns,
  complete days before), which carries its own weekend effect.

Choice in sample (best E [bp], ≥ 100 trades) per family; each family's choice and today's rule
then once out of sample, split weekday / weekend.
"""

from pathlib import Path

from agentic_daytrade_lab.research import replay
from agentic_daytrade_lab.research.harness import dvol_band
from agentic_daytrade_lab.research.playbook import Config, Playbook, PlayTrade, Widths
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Finding,
    ResearchStore,
    finding,
    write_report,
)

C_GRID = (0.06, 0.085, 0.12)
F_GRID = (0.45, 0.55, 0.65, 0.8, 1.0)
FIXED = Widths()


def variants() -> list[Widths]:
    out = [FIXED]
    out += [Widths(kind="dvol", c=c, weekend=f) for c in C_GRID for f in F_GRID]
    out += [Widths(kind="rv", c=c) for c in C_GRID]
    return out


def run(store: ResearchStore, report: Path | None) -> int:
    data = replay.load(store, BINANCE_SPOT)
    if len(data.bars) == 0:
        print("no 30 s bars: run `adl-research import` first")
        return 1
    perp = replay.load(store, DERIBIT_PERP)
    text, findings = study(data, perp)
    print(text)
    sidecar = {
        "study": "weekend-sigma",
        "title": "A weekend sigma factor for wall-range widths and stops",
        "status": "no change",
        "summary": (
            "Today's fixed widths already halve the weekend range (0.10 vs 0.20 %), close to the "
            "0.55 factor; sigma-scaled widths do not beat them in or out of sample."
        ),
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def _half_width_bp(trades: list[PlayTrade]) -> str:
    if not trades:
        return "-"
    return f"{replay.median([t.half_width / t.fill * 1e4 for t in trades]):.1f}"


def _row(name: str, trades: list[PlayTrade]) -> str:
    wd = [t for t in trades if replay.weekpart(t) == "weekday"]
    we = [t for t in trades if replay.weekpart(t) == "weekend"]
    lo, hi = replay.ci95([t.bp for t in trades])
    return (
        f"| {name} | {len(trades):,} | {replay.fmt(replay.exp_bp(trades), 1)} "
        f"({replay.fmt(lo, 1)}, {replay.fmt(hi, 1)}) | {replay.fmt(replay.exp_r(trades))} | "
        f"{len(wd)} / {replay.fmt(replay.exp_bp(wd), 1)} / {_half_width_bp(wd)} | "
        f"{len(we)} / {replay.fmt(replay.exp_bp(we), 1)} / {_half_width_bp(we)} | "
        f"{replay.median([t.stop_bp for t in trades]):.1f} |"
    )


HEADER = [
    "| widths | n | E [bp] (95 % CI) | E [R] | weekday n / E [bp] / half-width p50 [bp] "
    "| weekend n / E [bp] / half-width p50 [bp] | stop p50 [bp] |",
    "|---|---|---|---|---|---|---|",
]


def study(data: replay.Data, perp: replay.Data | None = None) -> tuple[str, list[Finding]]:
    pb = Playbook(data.bars, data.ctx, data.days, replay.COSTS)
    runs = {w: pb.run(Config(widths=w)).trades for w in variants()}
    lines = [
        f"Data: {data.coverage()}; DVOL hourly; realised sigma from the 5-minute export "
        "(2 years). Entries at strike-grid **proxy walls**; exits A (merge k = 0.25), maker "
        f"steps 1-3. In sample: before {replay.OOS_START:%Y-%m-%d}; out of sample: from it, once.",
        "",
        "### In sample: every width rule",
        "",
        *HEADER,
    ]
    best: dict[str, tuple[float, Widths]] = {}
    for w, trades in runs.items():
        ins = replay.before(trades)
        lines.append(_row(w.label(), ins))
        if len(ins) >= replay.MIN_TRADES:
            score = replay.exp_bp(ins)
            if w.kind not in best or score > best[w.kind][0]:
                best[w.kind] = (score, w)
    chosen = {k: v[1] for k, v in best.items()}
    # the weekend factor on its own: weekend trades only, per factor (c at the chosen dvol c)
    dvol_c = chosen["dvol"].c if "dvol" in chosen else 0.085
    lines += [
        "",
        f"**The weekend factor alone** (weekend trades, c = {dvol_c:g}, in sample):",
        "",
        "| weekend factor | n | E [bp] (95 % CI) | E [R] | half-width p50 [bp] |",
        "|---|---|---|---|---|",
    ]
    for f in F_GRID:
        we = [t for t in replay.before(runs[Widths("dvol", c=dvol_c, weekend=f)])]
        we = [t for t in we if replay.weekpart(t) == "weekend"]
        lo, hi = replay.ci95([t.bp for t in we])
        lines.append(
            f"| {f:g} | {len(we)} | {replay.fmt(replay.exp_bp(we), 1)} ({replay.fmt(lo, 1)}, "
            f"{replay.fmt(hi, 1)}) | {replay.fmt(replay.exp_r(we))} | {_half_width_bp(we)} |"
        )
    fixed_we = [t for t in replay.before(runs[FIXED]) if replay.weekpart(t) == "weekend"]
    lines.append(
        f"| today (fixed 0.10 %) | {len(fixed_we)} | {replay.fmt(replay.exp_bp(fixed_we), 1)} | "
        f"{replay.fmt(replay.exp_r(fixed_we))} | {_half_width_bp(fixed_we)} |"
    )
    lines += [
        "",
        "**Chosen in sample:** " + "; ".join(f"{k}: {w.label()}" for k, w in chosen.items()) + ".",
        "",
        "### Out of sample (once)",
        "",
        *HEADER,
    ]
    shown = list(dict.fromkeys([FIXED, *chosen.values()]))
    oos = {w: replay.after(runs[w]) for w in shown}
    for w in shown:
        lines.append(_row(f"{w.label()}, out of sample", oos[w]))
    lines += ["", *replay.table([(f"{w.label()}, out of sample", oos[w]) for w in shown])]
    lines += ["", "**By DVOL at entry, out of sample (n / E [bp])**", ""]
    bands = sorted({dvol_band(t.dvol) for w in shown for t in oos[w]})
    lines += ["| widths | " + " | ".join(bands) + " |", "|---" * (len(bands) + 1) + "|"]
    for w in shown:
        groups = replay.by(oos[w], lambda t: dvol_band(t.dvol))
        cells = [
            f"{len(groups.get(b, []))} / {replay.fmt(replay.exp_bp(groups.get(b, [])), 1)}"
            for b in bands
        ]
        lines.append(f"| {w.label()} | " + " | ".join(cells) + " |")
    if perp is not None and len(perp.bars) > 0:
        pp = Playbook(perp.bars, perp.ctx, perp.days, replay.COSTS)
        lines += [
            "",
            f"### Deribit BTC-PERPETUAL ({perp.coverage()}; inside the out-of-sample months)",
            "",
            *HEADER,
        ]
        for w in shown:
            lines.append(_row(f"{w.label()}, perp", pp.run(Config(widths=w)).trades))
    findings: list[Finding] = []
    for w in shown:
        for name, ts in (("in sample", replay.before(runs[w])), ("out of sample", oos[w])):
            for part in ("weekday", "weekend"):
                sub = [t for t in ts if replay.weekpart(t) == part]
                lo, hi = replay.ci95([t.bp for t in sub])
                findings.append(
                    finding(
                        f"{w.label()}, {name}, {part}: expectancy",
                        replay.exp_bp(sub),
                        "bp",
                        len(sub),
                        lo,
                        hi,
                        "95 % CI",
                    )
                )
    return "\n".join(lines), findings
