"""#304: how a replayed trade builds its slices, for the slice-building study.

The owner (2026-12-26): "All the trades since yesterday have only one or two slices. Why? We have
to evaluate the entry strategy. We should have 3 on average." These figures read one replay
(`playbook_replay.Run`) and go into its block of the report (`playbook_study.render_single`):

- the slice-count distribution of every trade the decisions opened (0 = no slice filled) and
  why each build ended (`ReplayTrade.build_ended`, its first reason);
- the P&L of each slice by its number in the trade (E1, E2, E3... in the order they filled) and
  by its kind (the build's, the breakout add, a pullback slice, a re-entry, a favour add);
- the size on winning and losing trades: does the DCA put the size on the losers?
- the fees' share of the gross P&L and the max drawdown in B (each trade's P&L over the B of
  the day its first slice filled, summed in the order the trades closed).

Pure: it reads the run, nothing else.
"""

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from agentic_daytrade_lab.research.playbook_replay import DAY, ReplayTrade, Run
from agentic_daytrade_lab.research.replay import ci95
from agentic_daytrade_lab.trading.playbook import BETWEEN, NO_WALLS, OUTSIDE

KINDS = (
    ("-add", "breakout add"),
    ("-pb", "pullback slice"),
    ("-re", "re-entry"),
    ("-fa", "favour add"),
)


def slice_kind(label: str) -> str:
    """The kind of a slice from its label: "<trade>-<n>" is the build's, "-add" the breakout
    add, "-pb<n>" a pullback slice, "-re<n>" a re-entry, "-fa<n>" a favour add."""
    for mark, name in KINDS:
        if mark in label:
            return name
    tail = label.rsplit("-", 1)[-1]
    return "build" if tail.isdigit() else "other"


@dataclass(frozen=True)
class SlicePnl:
    """One entered slice: its number in the trade (1 = the first to fill), kind, size and net
    P&L (its entry fee and every exit of it, fees included)."""

    number: int
    kind: str
    usd: float
    pnl_btc: float
    bp: float
    trade_won: bool
    oos: bool


def slice_pnls(trades: Sequence[ReplayTrade], oos_from: datetime) -> list[SlicePnl]:
    out: list[SlicePnl] = []
    for t in trades:
        entries = t.entries
        if not entries:
            continue
        won = t.pnl_btc > 0
        oos = t.entry_time >= oos_from
        for n, e in enumerate(entries, start=1):
            pnl = e.pnl_btc + sum(
                x.pnl_btc for x in t.fills if x.label == e.label and x.kind != "entry"
            )
            notional = e.usd / e.price
            out.append(SlicePnl(n, slice_kind(e.label), e.usd, pnl, pnl / notional * 1e4, won, oos))
    return out


def counts(trades: Sequence[ReplayTrade]) -> dict[int, int]:
    """Trades by slices entered, 0 included (a decision whose slice never filled)."""
    out: dict[int, int] = {}
    for t in trades:
        n = len(t.entries)
        out[n] = out.get(n, 0) + 1
    return dict(sorted(out.items()))


def end_reason(text: str) -> str:
    """A build's end reason without its detail ("5-minute decision: ..." -> "5-minute
    decision")."""
    if not text:
        return "not ended (the trade closed first)"
    return text.split(":", 1)[0]


def end_reasons(trades: Sequence[ReplayTrade]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in trades:
        if t.entries:
            key = end_reason(t.build_ended)
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _f(x: float, d: int = 1) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.{d}f}"


def _group_row(name: str, xs: Sequence[SlicePnl]) -> str:
    if not xs:
        return f"| {name} | 0 | | | | |"
    bps = [x.bp for x in xs]
    lo, hi = ci95(bps)
    win = sum(x.pnl_btc > 0 for x in xs) / len(xs) * 100
    usd = statistics.fmean(x.usd for x in xs)
    return (
        f"| {name} | {len(xs):,} | {win:.0f} | {_f(statistics.fmean(bps))} ({_f(lo)}, {_f(hi)}) "
        f"| {sum(x.pnl_btc for x in xs):+.5f} | {usd:,.0f} |"
    )


GROUP_HEADER = [
    "| slice | n | win % | net bp of its notional (95 % CI) | net BTC | mean USD |",
    "|---|---|---|---|---|---|",
]


def by_number(xs: Sequence[SlicePnl]) -> list[str]:
    numbers = sorted({x.number for x in xs})
    return [*GROUP_HEADER, *(_group_row(f"E{n}", [x for x in xs if x.number == n])
                             for n in numbers)]  # fmt: skip


def by_kind(xs: Sequence[SlicePnl]) -> list[str]:
    kinds = sorted({x.kind for x in xs})
    return [*GROUP_HEADER, *(_group_row(k, [x for x in xs if x.kind == k]) for k in kinds)]


@dataclass(frozen=True)
class SizeSplit:
    n: int
    slices: float
    usd: float
    usd_share: float
    """Of all the USD entered in the sample."""


def size_split(trades: Sequence[ReplayTrade]) -> dict[str, SizeSplit]:
    """Winning trades (net P&L > 0) and losing ones: their slices and the size entered."""
    filled = [t for t in trades if t.entries]
    total = sum(t.filled_usd for t in filled)
    out: dict[str, SizeSplit] = {}
    for name, group in (
        ("winners", [t for t in filled if t.pnl_btc > 0]),
        ("losers", [t for t in filled if t.pnl_btc <= 0]),
    ):
        if not group:
            out[name] = SizeSplit(0, math.nan, math.nan, math.nan)
            continue
        usd = sum(t.filled_usd for t in group)
        out[name] = SizeSplit(
            len(group),
            statistics.fmean(len(t.entries) for t in group),
            usd / len(group),
            usd / total if total > 0 else math.nan,
        )
    return out


def fee_share(trades: Sequence[ReplayTrade]) -> float:
    """The fees over the gross P&L (before fees) of the sample; NaN when the gross is not
    positive (the fees then exceed nothing to share)."""
    gross = sum(t.gross_btc for t in trades if t.entries)
    fees = sum(t.fees_btc for t in trades if t.entries)
    return fees / gross if gross > 0 else math.nan


def drawdown_b(run: Run, trades: Sequence[ReplayTrade]) -> tuple[float, float]:
    """(the net P&L, the max drawdown) in B: each trade's P&L over the B (BTC) of the day its
    first slice filled, summed in the order the trades closed."""
    b = {d.day: d.b_btc for d in run.days}
    ordered = sorted((t for t in trades if t.entries), key=lambda t: t.closed_at or t.entry_time)
    total = peak = worst = 0.0
    for t in ordered:
        day_b = b.get(int(t.entry_time.timestamp()) // DAY, 0.0)
        if day_b <= 0:
            continue
        total += t.pnl_btc / day_b
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return total, worst


# --- #327: what blocked the next slice -------------------------------------------------------


def end_detail(text: str) -> str:
    """#327: a build's end reason, a 5-minute decision by its kind ("close between the wall
    ranges", the other side's signal...), the rest as `end_reason`."""
    head, _, rest = text.partition(": ")
    if head != "5-minute decision":
        return end_reason(text)
    for mark, name in DECISION_KINDS:
        if mark in rest:
            return f"{head}: {name}"
    return f"{head}: the other side's signal" if rest.startswith(SIGNALS) else f"{head}: other"


DECISION_KINDS = (
    (BETWEEN, BETWEEN),
    (OUTSIDE, OUTSIDE),
    ("negative gamma: no buys", "negative gamma, no buys"),
    (NO_WALLS, NO_WALLS),
    ("both a put and a call", "inside or rejected at both sides"),
    ("overlaps a range of the other side", "a rejection at overlapping ranges"),
)
SIGNALS = ("close inside", "rejected at")


def end_details(trades: Sequence[ReplayTrade]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in trades:
        if t.entries:
            key = end_detail(t.build_ended)
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def block_totals(trades: Sequence[ReplayTrade], after_e1: bool) -> dict[str, int]:
    """The closes that placed no slice, by what blocked them, before E1 or after it."""
    out: dict[str, int] = {}
    for t in trades:
        for k, v in (t.blocks_next if after_e1 else t.blocks_first).items():
            out[k] = out.get(k, 0) + v
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def builds_blocked(trades: Sequence[ReplayTrade]) -> dict[str, tuple[int, int]]:
    """Per blocker, over the builds with E1 filled: (the builds it blocked the next slice in at
    least once, the builds where it blocked most often). "nothing" counts the builds no close
    blocked after E1 (they ended first)."""
    seen: dict[str, int] = {}
    most: dict[str, int] = {}
    for t in trades:
        if not t.entries:
            continue
        b = t.blocks_next
        if not b:
            most["nothing"] = most.get("nothing", 0) + 1
            continue
        for k in b:
            seen[k] = seen.get(k, 0) + 1
        top = max(b.items(), key=lambda kv: kv[1])[0]
        most[top] = most.get(top, 0) + 1
    keys = sorted(set(seen) | set(most), key=lambda k: -seen.get(k, 0))
    return {k: (seen.get(k, 0), most.get(k, 0)) for k in keys}


def blocker_lines(trades: Sequence[ReplayTrade]) -> tuple[list[str], dict[str, object]]:
    """#327's lines: what blocked the next slice, how the builds ended in detail, the share of
    trades reaching 5 slices and the slip refusal's tallies."""
    filled = [t for t in trades if t.entries]
    first, nxt = block_totals(filled, False), block_totals(trades, True)
    per_build = builds_blocked(filled)
    details = end_details(trades)
    five = sum(len(t.entries) >= 5 for t in filled)
    five_build = sum(sum(slice_kind(e.label) == "build" for e in t.entries) >= 5 for t in filled)
    n = len(filled)
    share = five / n * 100 if n else math.nan
    late = sum(t.slip_late for t in trades)
    moves = sum(t.slip_moves for t in trades)
    lines = [
        "",
        "**What blocked the next slice (#327)**",
        "",
        f"Trades reaching 5 slices: {five} of {n} ({share:.0f} %); 5 of the build's own: "
        f"{five_build}.",
        "",
        'Closes that placed no slice (one per 30 s close, as the journal\'s "no slice" lines):',
        "",
        "| blocker | before E1 | after E1 | builds blocked at least once | builds where it "
        "blocked most |",
        "|---|---|---|---|---|",
    ]
    for k in sorted(set(first) | set(nxt) | set(per_build), key=lambda k: -nxt.get(k, 0)):
        seen, most = per_build.get(k, (0, 0))
        lines.append(f"| {k} | {first.get(k, 0):,} | {nxt.get(k, 0):,} | {seen:,} | {most:,} |")
    lines += [
        "",
        "How the builds ended, in detail: "
        + "; ".join(f"{k}: {v}" for k, v in details.items())
        + ".",
        "",
        f"Slip (#216): slices sent late within the slip {late:,}, moves skipped {moves:,} (only "
        "with the slip refusal modelled).",
    ]
    sidecar: dict[str, object] = {
        "five_slices": five,
        "five_build_slices": five_build,
        "five_share": _num(share),
        "blocks_first": first,
        "blocks_next": nxt,
        "builds_blocked": {k: list(v) for k, v in per_build.items()},
        "build_end_details": details,
        "slip_late": late,
        "slip_moves": moves,
    }
    return lines, sidecar


def report(run: Run, oos_from: datetime) -> tuple[list[str], dict[str, object]]:
    """The study's lines for a run's block, and its sidecar figures."""
    trades = run.trades
    filled = run.filled
    oos = [t for t in filled if t.entry_time >= oos_from]
    c = counts(trades)
    n_all = sum(c.values())
    dist = ", ".join(f"{k}: {v}" for k, v in c.items())
    mean_all = sum(k * v for k, v in c.items()) / n_all if n_all else math.nan
    mean_filled = statistics.fmean(len(t.entries) for t in filled) if filled else math.nan
    mean_oos = statistics.fmean(len(t.entries) for t in oos) if oos else math.nan
    ends = end_reasons(trades)
    xs = slice_pnls(filled, oos_from)
    sizes = size_split(filled)
    sizes_oos = size_split(oos)
    net_b, dd_b = drawdown_b(run, filled)
    oos_net_b, oos_dd_b = drawdown_b(run, oos)
    lines = [
        "",
        "**Slice building (#304)**",
        "",
        f"Trades by slices entered (0 = no slice filled): {dist}. Mean "
        f"{mean_all:.2f} over every trade opened, {mean_filled:.2f} over the trades with a "
        f"slice ({mean_oos:.2f} out of sample).",
        "",
        "How the builds ended: " + "; ".join(f"{k}: {v}" for k, v in ends.items()) + ".",
        "",
        f"Favour adds (#304 A): {sum(t.fa_signals for t in filled)} signals, "
        f"{sum(t.fa_fills for t in filled)} filled, {sum(t.fa_refused for t in filled)} "
        f"refused, {sum(t.fa_unfilled for t in filled)} unfilled. Breakout adds filled: "
        f"{sum(t.add in ('filled', 'stopped') for t in filled)}. Pullback slices filled: "
        f"{sum(len(t.pb_stops) for t in filled)}. Re-entries filled: "
        f"{sum(t.re_fills for t in filled)}.",
        "",
        "P&L by slice number, all days:",
        "",
        *by_number(xs),
        "",
        "P&L by slice number, out of sample (11-26 on):",
        "",
        *by_number([x for x in xs if x.oos]),
        "",
        "P&L by slice kind, all days:",
        "",
        *by_kind(xs),
        "",
        "P&L by slice kind, out of sample (11-26 on):",
        "",
        *by_kind([x for x in xs if x.oos]),
        "",
        "Size on winning and losing trades:",
        "",
        "| sample | trades | mean slices | mean USD entered | share of the USD entered |",
        "|---|---|---|---|---|",
    ]
    for sample, split in (("all", sizes), ("out of sample", sizes_oos)):
        for name, s in split.items():
            lines.append(
                f"| {sample}, {name} | {s.n:,} | {s.slices:.2f} | {s.usd:,.0f} "
                f"| {s.usd_share * 100:.0f} % |"
            )
    fs, fs_oos = fee_share(filled), fee_share(oos)
    lines += [
        "",
        f"Fees: {_pct(fs)} of the gross P&L ({_pct(fs_oos)} out of sample). Net "
        f"{net_b:+.2f} B, max drawdown {dd_b:.2f} B (out of sample: net {oos_net_b:+.2f} B, "
        f"max drawdown {oos_dd_b:.2f} B).",
    ]
    more, more_sidecar = blocker_lines(trades)
    lines += more
    sidecar: dict[str, object] = {
        **more_sidecar,
        "slice_counts": {str(k): v for k, v in c.items()},
        "mean_slices_opened": _num(mean_all),
        "mean_slices_filled": _num(mean_filled),
        "mean_slices_oos": _num(mean_oos),
        "build_ends": ends,
        "by_number": _groups(xs, lambda x: f"E{x.number}"),
        "by_number_oos": _groups([x for x in xs if x.oos], lambda x: f"E{x.number}"),
        "by_kind": _groups(xs, lambda x: x.kind),
        "by_kind_oos": _groups([x for x in xs if x.oos], lambda x: x.kind),
        "size": {k: vars(v) for k, v in sizes.items()},
        "size_oos": {k: vars(v) for k, v in sizes_oos.items()},
        "fee_share": _num(fs),
        "fee_share_oos": _num(fs_oos),
        "net_b": net_b,
        "max_drawdown_b": dd_b,
        "net_b_oos": oos_net_b,
        "max_drawdown_b_oos": oos_dd_b,
    }
    return lines, sidecar


def _groups(xs: Sequence[SlicePnl], key: Callable[[SlicePnl], str]) -> dict[str, object]:
    """The slices grouped by `key`, in the key's order (E1, E2... sort as their numbers)."""
    groups: dict[str, list[SlicePnl]] = {}
    for x in sorted(xs, key=lambda x: (x.number, x.kind)):
        groups.setdefault(key(x), []).append(x)
    return {k: _group(v) for k, v in sorted(groups.items(), key=lambda kv: kv[1][0].number)}


def _group(xs: Sequence[SlicePnl]) -> dict[str, object]:
    bps = [x.bp for x in xs]
    lo, hi = ci95(bps)
    return {
        "n": len(xs),
        "mean_bp": _num(statistics.fmean(bps)) if bps else None,
        "bp_ci": [_num(lo), _num(hi)],
        "pnl_btc": sum(x.pnl_btc for x in xs),
    }


def _num(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _pct(x: float) -> str:
    return "-" if not math.isfinite(x) else f"{x * 100:.0f} %"
