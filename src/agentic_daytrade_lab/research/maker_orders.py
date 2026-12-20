"""#189: maker (limit) entries and exits against taker, on the replay harness.

A resting limit fills only when the price trades **through** it (one tick, plus a queue penalty
of `queue_bp`), at its own price, with the maker fee (Deribit BTC-PERPETUAL: 0.00 %, a
parameter); `harness.Costs.maker_filled`. Two entry sets:

1. **Defended levels**, the chosen cell of `docs/research/defended-levels.md` (near 6 bp, wick
   0.4, volume 2.5x, 2 tests in 60 min, stop ≥ 40 bp, time stop 20 bars, half at 2R, the runner
   trailed by swings): taker/taker (a buy-stop past the rejection bar, as studied); a maker
   entry at the rejection bar's close or at the level itself (a resting bid at the support),
   with the stop ≥ 40 bp from that limit; and maker/maker (the 2R target a resting maker too).
2. **Wall-range entries** (`playbook.py`, proxy walls, today's widths and exits): the buy-stop
   at the last 30 s close (taker) or a buy limit at the same closes (maker); steps 1-3 as
   touch-filled takers or resting makers.

Per signal, each order type is also simulated on its own (no one-trade-at-a-time), to measure
the **fill rate** and **adverse selection**: of the signals whose taker trade won, how many the
maker order missed, and how the taker trades did when the maker filled and when it did not.
The order types are chosen in sample (best E [bp], queue 1 bp), and the choice reported once out
of sample at queue 0, 1 and 3 bp.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from agentic_daytrade_lab.research import replay
from agentic_daytrade_lab.research.defended_levels import PLAN, LevelBook, Params, detect, widen
from agentic_daytrade_lab.research.harness import (
    Context,
    Costs,
    Harness,
    Result,
    Signal,
    Trade,
    splits,
)
from agentic_daytrade_lab.research.playbook import Config, Playbook, PlayTrade
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Finding,
    ResearchStore,
    finding,
    write_report,
)

CHOSEN = Params(near_bp=6.0, wick=0.4, volume=2.5, window_min=60, min_stop_bp=0.0)
STOP_FLOOR_BP = 40.0
QUEUES = (0.0, 1.0, 3.0)
CHOICE_QUEUE = 1.0


@dataclass(frozen=True)
class Order:
    name: str
    entry: str  # "stop", "close" or "level"
    maker_target: bool


DEFENDED_ORDERS = (
    Order("taker entry / taker target", "stop", False),
    Order("taker entry / maker target", "stop", True),
    Order("maker entry at the close / taker target", "close", False),
    Order("maker entry at the close / maker target", "close", True),
    Order("maker entry at the level / taker target", "level", False),
    Order("maker entry at the level / maker target", "level", True),
)


@dataclass(frozen=True)
class WallOrder:
    name: str
    maker_entry: bool
    maker_exits: bool


WALL_ORDERS = (
    WallOrder("taker entry / taker steps 1-3", False, False),
    WallOrder("taker entry / maker steps 1-3 (today)", False, True),
    WallOrder("maker entry / taker steps 1-3", True, False),
    WallOrder("maker entry / maker steps 1-3", True, True),
)


def costs(queue_bp: float) -> Costs:
    return Costs(queue_bp=queue_bp)


def defended_signals(raw: Sequence[Signal], bars_close: Sequence[float], how: str) -> list[Signal]:
    """The structure signals (no stop floor) as `how` orders, then the 40 bp floor from the
    order's own price."""
    out: list[Signal] = []
    for s in raw:
        if how == "stop":
            out.append(s)
        elif how == "close":
            out.append(replace(s, entry=float(bars_close[s.bar]), order="limit"))
        elif s.level is not None:
            out.append(replace(s, entry=s.level, order="limit"))
    return widen(out, STOP_FLOOR_BP)


def _cfg(o: WallOrder) -> Config:
    return Config(maker_entry=o.maker_entry, maker_exits=o.maker_exits)


def run(store: ResearchStore, report: Path | None) -> int:
    data = replay.load(store, BINANCE_SPOT)
    if len(data.bars) == 0:
        print("no 30 s bars: run `adl-research import` first")
        return 1
    perp = replay.load(store, DERIBIT_PERP)
    text, findings = study(data, perp)
    print(text)
    sidecar = {
        "study": "maker-orders",
        "title": "Maker (limit) entries and exits vs taker",
        "status": "rejected",
        "summary": (
            "Maker orders cut the fee but fill on the bars that go against the trade: no order "
            "type turns the defended levels or the proxy wall ranges positive after costs."
        ),
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def _selection(
    taker: Sequence[Trade | PlayTrade | None], maker: Sequence[Trade | PlayTrade | None]
) -> tuple[int, int, float, int, int, float, float, float]:
    """(signals, maker fills, fill rate, taker winners, of them missed by the maker, missed %,
    taker E [bp] where the maker filled, where it did not)."""
    n = len(taker)
    filled = [m is not None for m in maker]
    winners = [t is not None and t.r > 0 for t in taker]
    missed = sum(1 for w, f in zip(winners, filled, strict=True) if w and not f)
    when_f = [t.bp for t, f in zip(taker, filled, strict=True) if t is not None and f]
    when_not = [t.bp for t, f in zip(taker, filled, strict=True) if t is not None and not f]
    nw = sum(winners)
    return (
        n,
        sum(filled),
        sum(filled) / n * 100 if n else 0.0,
        nw,
        missed,
        missed / nw * 100 if nw else 0.0,
        replay.mean(when_f),
        replay.mean(when_not),
    )


SEL_HEADER = [
    "| order | signals | maker fills | fill rate | taker winners | missed by the maker "
    "| taker E [bp] when the maker filled / did not |",
    "|---|---|---|---|---|---|---|",
]


def _sel_row(name: str, sel: tuple[int, int, float, int, int, float, float, float]) -> str:
    n, nf, rate, nw, miss, miss_pct, ef, en = sel
    return (
        f"| {name} | {n:,} | {nf:,} | {rate:.0f} % | {nw:,} | {miss:,} ({miss_pct:.0f} %) "
        f"| {replay.fmt(ef, 1)} / {replay.fmt(en, 1)} |"
    )


def study(data: replay.Data, perp: replay.Data | None = None) -> tuple[str, list[Finding]]:
    bars, ctx = data.bars, data.ctx
    lines = [
        f"Data: {data.coverage()}. In sample: before {replay.OOS_START:%Y-%m-%d}; out of sample: "
        "from it, run once for the chosen order types. Fees: taker 0.05 %, maker 0.00 %; one "
        "tick on taker stop and market fills; a maker fill needs a trade-through of one tick "
        "plus the queue penalty.",
    ]
    findings: list[Finding] = []
    # ---------------------------------------------------------------- 1. defended levels
    raw = detect(bars, ctx, CHOSEN, LevelBook(bars, ctx))
    close = bars.c.tolist()
    sigs = {o.entry: defended_signals(raw, close, o.entry) for o in DEFENDED_ORDERS}
    lines += [
        "",
        "## 1. Defended levels (the chosen cell of the defended-levels study)",
        "",
        f"{len(raw):,} signals, all 7 months. Expectancy, one trade at a time:",
        "",
        "### In sample: every order type and queue",
        "",
        "| order | queue [bp] | n | E [R] (95 % CI) | E [bp] | win % |",
        "|---|---|---|---|---|---|",
    ]
    results: dict[tuple[str, float], list[Trade]] = {}
    for o in DEFENDED_ORDERS:
        for q in QUEUES if o.entry != "stop" or o.maker_target else (0.0,):
            c = replace(costs(q), maker_targets=o.maker_target)
            trades = Harness(ctx, c).run(sigs[o.entry], PLAN)
            results[(o.name, q)] = trades
            ins = replay.before(trades)
            lo, hi = replay.ci95([t.r for t in ins])
            lines.append(
                f"| {o.name} | {q:g} | {len(ins):,} | {replay.fmt(replay.exp_r(ins))} "
                f"({replay.fmt(lo)}, {replay.fmt(hi)}) | {replay.fmt(replay.exp_bp(ins), 1)} | "
                f"{replay.mean([t.r > 0 for t in ins]) * 100:.0f} |"
            )
    candidates = [
        (replay.exp_bp(replay.before(results[(o.name, q)])), o)
        for o in DEFENDED_ORDERS
        for q in ((CHOICE_QUEUE,) if o.entry != "stop" or o.maker_target else (0.0,))
        if len(replay.before(results[(o.name, q)])) >= replay.MIN_TRADES
    ]
    d_choice = max(candidates, key=lambda x: x[0])[1]
    # selection, per signal on its own, all months
    lines += ["", "### Fill rate and adverse selection (each signal on its own, in sample)", ""]
    lines += SEL_HEADER
    h_t = Harness(ctx, costs(0.0))
    taker_each = [h_t.simulate(s, PLAN)[0] for s in sigs["stop"]]
    t_ins_mask = [
        t is None or t.entry_time < replay.OOS_START for t in taker_each
    ]  # unfilled taker signals: by signal bar
    for how in ("close", "level"):
        by_bar = {s.bar: s for s in sigs[how]}
        for q in QUEUES:
            h_m = Harness(ctx, costs(q))
            maker_each = [
                h_m.simulate(by_bar[s.bar], PLAN)[0] if s.bar in by_bar else None
                for s in sigs["stop"]
            ]
            keep = [
                i
                for i, s in enumerate(sigs["stop"])
                if int(bars.t[s.bar]) < replay.OOS_START.timestamp() and t_ins_mask[i]
            ]
            sel = _selection([taker_each[i] for i in keep], [maker_each[i] for i in keep])
            lines.append(_sel_row(f"maker at the {how}, queue {q:g} bp", sel))
    lines += [
        "",
        f"**Chosen in sample (best E [bp], queue {CHOICE_QUEUE:g} bp):** {d_choice.name}.",
        "",
        "### Out of sample (once): the chosen order type and the taker baseline",
        "",
    ]
    rows: list[tuple[str, Sequence[Trade]]] = []
    base = replay.after(results[(DEFENDED_ORDERS[0].name, 0.0)])
    rows.append(("taker / taker (the study's), out of sample", base))
    qs = QUEUES if d_choice.entry != "stop" or d_choice.maker_target else (0.0,)
    for q in qs:
        rows.append(
            (
                f"**{d_choice.name}, queue {q:g} bp, OUT OF SAMPLE**",
                replay.after(results[(d_choice.name, q)]),
            )
        )
    lines += replay.table(rows)
    chosen_oos = replay.after(results[(d_choice.name, qs[min(1, len(qs) - 1)])])
    lines += split_lines(chosen_oos, ctx, "chosen, out of sample")
    for name, ts in rows:
        lo, hi = replay.ci95([t.r for t in ts])
        findings.append(
            finding(
                f"defended levels, {name.strip('*')}: expectancy",
                replay.exp_r(ts),
                "R",
                len(ts),
                lo,
                hi,
            )
        )
    lines += _walls(data, perp, findings)
    return "\n".join(lines), findings


def _walls(data: replay.Data, perp: replay.Data | None, findings: list[Finding]) -> list[str]:
    bars, ctx = data.bars, data.ctx
    lines: list[str] = []
    # ---------------------------------------------------------------- 2. wall ranges
    lines += [
        "",
        "## 2. Wall-range entries (proxy walls, today's widths and exits)",
        "",
        "### In sample: every order type and queue",
        "",
        "| order | queue [bp] | decisions | fill rate | n | E [R] (95 % CI) | E [bp] | win % |",
        "|---|---|---|---|---|---|---|---|",
    ]
    w_results: dict[tuple[str, float], list[PlayTrade]] = {}
    for o in WALL_ORDERS:
        for q in QUEUES if (o.maker_entry or o.maker_exits) else (0.0,):
            pb = Playbook(bars, ctx, data.days, costs(q))
            r = pb.run(_cfg(o))
            w_results[(o.name, q)] = r.trades
            ins = replay.before(r.trades)
            dec_in = [j for j in r.decisions if int(bars.t[j]) < replay.OOS_START.timestamp()]
            unf_in = [j for j in r.unfilled if int(bars.t[j]) < replay.OOS_START.timestamp()]
            rate = (1 - len(unf_in) / len(dec_in)) * 100 if dec_in else 0.0
            lo, hi = replay.ci95([t.r for t in ins])
            lines.append(
                f"| {o.name} | {q:g} | {len(dec_in):,} | {rate:.0f} % | {len(ins):,} | "
                f"{replay.fmt(replay.exp_r(ins))} ({replay.fmt(lo)}, {replay.fmt(hi)}) | "
                f"{replay.fmt(replay.exp_bp(ins), 1)} | "
                f"{replay.mean([t.r > 0 for t in ins]) * 100:.0f} |"
            )
    w_cands = [
        (replay.exp_bp(replay.before(w_results[(o.name, q)])), o)
        for o in WALL_ORDERS
        for q in ((CHOICE_QUEUE,) if (o.maker_entry or o.maker_exits) else (0.0,))
        if len(replay.before(w_results[(o.name, q)])) >= replay.MIN_TRADES
    ]
    w_choice = max(w_cands, key=lambda x: x[0])[1]
    # selection: every taker decision, each on its own, maker entry at the same decision
    lines += ["", "### Fill rate and adverse selection (each decision on its own, in sample)", ""]
    lines += SEL_HEADER
    pb_t = Playbook(bars, ctx, data.days, costs(0.0))
    cfg_t = _cfg(WALL_ORDERS[1])
    decisions = pb_t.run(cfg_t).decisions
    in_dec = [j for j in decisions if int(bars.t[j]) < replay.OOS_START.timestamp()]
    taker_d = [_one(pb_t, j, cfg_t) for j in in_dec]
    for q in QUEUES:
        pb_m = Playbook(bars, ctx, data.days, costs(q))
        maker_d = [_one(pb_m, j, _cfg(WALL_ORDERS[3])) for j in in_dec]
        lines.append(_sel_row(f"maker entry, queue {q:g} bp", _selection(taker_d, maker_d)))
    lines += [
        "",
        f"**Chosen in sample (best E [bp], queue {CHOICE_QUEUE:g} bp):** {w_choice.name}.",
        "",
        "### Out of sample (once)",
        "",
    ]
    w_rows: list[tuple[str, Sequence[PlayTrade]]] = [
        ("taker / taker, out of sample", replay.after(w_results[(WALL_ORDERS[0].name, 0.0)])),
    ]
    wq = QUEUES if (w_choice.maker_entry or w_choice.maker_exits) else (0.0,)
    for q in wq:
        w_rows.append(
            (
                f"**{w_choice.name}, queue {q:g} bp, OUT OF SAMPLE**",
                replay.after(w_results[(w_choice.name, q)]),
            )
        )
    lines += replay.table(w_rows)
    w_oos = replay.after(w_results[(w_choice.name, wq[min(1, len(wq) - 1)])])
    lines += split_lines(w_oos, ctx, "chosen, out of sample")
    for name, ts in w_rows:
        lo, hi = replay.ci95([t.bp for t in ts])
        findings.append(
            finding(
                f"wall ranges, {name.strip('*')}: expectancy",
                replay.exp_bp(ts),
                "bp",
                len(ts),
                lo,
                hi,
            )
        )
    if perp is not None and len(perp.bars) > 0:
        lines += [
            "",
            f"### Deribit BTC-PERPETUAL ({perp.coverage()}; inside the out-of-sample months)",
            "",
        ]
        p_rows = []
        for o in dict.fromkeys([WALL_ORDERS[0], WALL_ORDERS[1], w_choice]):
            pp = Playbook(perp.bars, perp.ctx, perp.days, costs(CHOICE_QUEUE))
            p_rows.append(
                (f"wall ranges, {o.name}, queue {CHOICE_QUEUE:g} bp", pp.run(_cfg(o)).trades)
            )
        lines += replay.table(p_rows)
    return lines


def _one(pb: Playbook, j: int, cfg: Config) -> PlayTrade | None:
    """The decision at 30 s bar `j` (a 5-minute close) traded on its own."""
    f = pb.ctx.closing[j]
    dec = pb.decide(f, cfg)
    if dec is None:
        return None
    nxt = pb.ctx.known[f + 1] if f + 1 < len(pb.ctx.known) else len(pb.c) - 1
    return pb.trade(f, dec, cfg, nxt, len(pb.c) - 1)


def split_lines(trades: Sequence[Result], ctx: Context, name: str) -> list[str]:
    """Session, weekday/weekend and DVOL band of the chosen type, n and E [bp]."""
    out: list[str] = []
    for title, key in splits(ctx)[2:]:
        out += ["", f"**{title}, {name}**", "", "| | n | E [R] | E [bp] |", "|---|---|---|---|"]
        for k, ts in replay.by(list(trades), key).items():
            out.append(
                f"| {k} | {len(ts)} | {replay.fmt(replay.exp_r(ts))} | "
                f"{replay.fmt(replay.exp_bp(ts), 1)} |"
            )
    return out
