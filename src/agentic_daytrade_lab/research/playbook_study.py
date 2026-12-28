"""#198: does the real wall-range playbook have an edge? The bot's rules on 74 days of walls
rebuilt from the copied option chains (`walls_history`), replayed by `playbook_replay`.

**Walk-forward.** The chains cover 2026-10-07 → 2026-12-19 (74 days). The first 50 days (to
2026-11-25) are in sample: every table and every variant is read there, and at most one
variant is chosen. The last 24 days (2026-11-26 → 2026-12-19) are out of sample, reported once
for today's playbook and the chosen variant. A trade belongs to the day its first slice filled.

**Runs.**
- *The bot* (the main run): the walls repriced at each 5-minute close, the Deribit perpetual with
  its flow gate and the trend continuation where the 30 s trades are on disk, Binance spot
  elsewhere (walls moved by the basis at each snapshot, no gate, no continuation), and the
  constitution (B from the DVOL band, C2's cap, C3-C5). Its days are what the account would
  have done.
- *The rules without the day's limits:* the same with C3-C5 out of the way (B and slices as
  above), so a losing morning does not stop the afternoon's trades: the per-trade edge, with
  more trades. The variants and the splits are read on it.
- *Checks:* the hourly rows as stored (no repricing), spot bars everywhere, the flow gate off.

**One configuration** (`run_single`, `--single`): one replay of a `ReplayConfig` (C3-C5 out of
the way) from `--first` to `--last`, its config block (every option away from its default) and
its trades and slices, written in its own block of the report: the owner's 2026-12-24 variants
(negative-gamma buys on flow, a floor on the re-entries' stop, the last exit to the next range)
side by side with the baseline.
"""

import json
import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import slice_building, walls_history
from agentic_daytrade_lab.research.downloads import date_range
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.live_candle import SecondBars
from agentic_daytrade_lab.research.playbook_replay import (
    V3_34,
    V3_35_FIELDS,
    Fill,
    HourlyWalls,
    Replay,
    ReplayConfig,
    ReplayTrade,
    RepricedWalls,
    Run,
    Series,
    build_series,
    first_bar_at,
    walls_for,
)
from agentic_daytrade_lab.research.second_flow import SecondFlow
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    DERIBIT_PERP_1S,
    ONE_S,
    Bars,
    Finding,
    ResearchStore,
    finding,
    write_report,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig
from agentic_daytrade_lab.trading.playbook import Rule

THIRTY = timedelta(seconds=30)
FIRST = date(2026, 10, 7)
LAST = date(2026, 12, 19)
OOS_FROM = date(2026, 11, 26)
WARM_DAYS = 3
MAX_AGE = timedelta(minutes=90)
MIN_TRADES = 100
NO_LIMITS = ConstitutionConfig(
    daily_target_pct=100.0, daily_drawdown_pct=100.0, weekly_drawdown_pct=100.0
)
"""C3-C5 out of the way (100 x B): the per-trade edge without the day's limits."""
JOURNAL_URL = "http://127.0.0.1:8000/api/journal"
CHECK_DAYS = (date(2026, 12, 18), date(2026, 12, 19))


# --------------------------------------------------------------------------- inputs


@dataclass(frozen=True)
class Inputs:
    spot: Bars
    perp: Bars
    dvol_t: np.ndarray
    dvol: np.ndarray
    chains: list[walls_history.Chain]
    hourly: list[Any]
    days: list[date]
    sec: SecondBars | None = None
    """The perpetual's 1 s bars from `first` to `last` (`entry_model="live_candle"`)."""
    flow1s: SecondFlow | None = None
    """The 1 s bars with their aggression, read a day at a time (#309's fast exit)."""

    def series(self, perp: bool = True) -> tuple[Series, dict[date, str]]:
        return build_series(self.spot, self.perp if perp else None, self.days, sec=self.sec,
                            flow1s=self.flow1s)  # fmt: skip


def load(
    store: ResearchStore,
    first: date = FIRST,
    last: date = LAST,
    seconds: bool = False,
    flow1s: bool = False,
) -> Inputs:
    a = datetime(first.year, first.month, first.day, tzinfo=UTC) - timedelta(days=WARM_DAYS)
    b = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    spot = store.load(BINANCE_SPOT, THIRTY, a, b)
    perp = store.load(DERIBIT_PERP, THIRTY, a, b)
    dvol_t, dvol = store.load_dvol()
    chains = [c for c in walls_history.load_chains(store.root) if a <= c.time < b]
    hourly = walls_history.load(store.root)
    days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
    sec = store.load_seconds(DERIBIT_PERP_1S, _midnight(first), b) if seconds else None
    flow = SecondFlow.of_store(store.root) if flow1s else None
    return Inputs(spot, perp, dvol_t, dvol, chains, hourly, days, sec, flow)


def replay(
    inputs: Inputs,
    config: ReplayConfig | None = None,
    *,
    repriced: bool = True,
    perp: bool = True,
    limits: bool = True,
    first: date = FIRST,
    last: date = LAST,
) -> tuple[Run, dict[date, str]]:
    series, used = inputs.series(perp)
    if repriced:
        spot_days = {_epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
        walls: HourlyWalls | RepricedWalls = RepricedWalls(
            inputs.chains, series, spot_days, MAX_AGE
        )
    else:
        walls = HourlyWalls(walls_for(inputs.hourly, inputs.spot, used), MAX_AGE)
    rep = Replay(
        series,
        walls,
        inputs.dvol_t,
        inputs.dvol,
        config,
        None if limits else NO_LIMITS,
    )
    start = first_bar_at(series, _midnight(first))
    end = first_bar_at(series, _midnight(last) + timedelta(days=1))
    return rep.run(start, end), used


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def _epoch_day(d: date) -> int:
    return int(_midnight(d).timestamp()) // 86400


# --------------------------------------------------------------------------- statistics


CONST = ConstitutionConfig()


@dataclass(frozen=True)
class Stats:
    n: int
    win: float
    r: float
    r_ci: tuple[float, float]
    bp: float
    bp_ci: tuple[float, float]
    gross_bp: float  # before fees
    total_r: float
    pf: float
    full_loss: float  # share of trades at about -1 R or worse
    step1: float  # share that took exit step 1
    slices: float  # mean slices filled


def stats(trades: Sequence[ReplayTrade]) -> Stats | None:
    ts = [t for t in trades if t.entries]
    if not ts:
        return None
    rs = [t.r(CONST) for t in ts]
    bps = [t.bp for t in ts]
    gains = sum(r for r in rs if r > 0)
    losses = -sum(r for r in rs if r <= 0)
    return Stats(
        n=len(ts),
        win=sum(r > 0 for r in rs) / len(ts),
        r=statistics.fmean(rs),
        r_ci=ci95(rs),
        bp=statistics.fmean(bps),
        bp_ci=ci95(bps),
        gross_bp=statistics.fmean(_gross_bp(t) for t in ts),
        total_r=sum(rs),
        pf=gains / losses if losses > 0 else math.inf,
        full_loss=sum(r <= -0.95 for r in rs) / len(ts),
        step1=sum(1 in t.steps for t in ts) / len(ts),
        slices=statistics.fmean(len(t.entries) for t in ts),
    )


def _gross_bp(t: ReplayTrade) -> float:
    notional = sum(x.usd / x.price for x in t.entries)
    return t.gross_btc / notional * 1e4


def ci95(xs: Sequence[float]) -> tuple[float, float]:
    if len(xs) < 2:
        return (math.nan, math.nan)
    m, sd = statistics.fmean(xs), statistics.stdev(xs)
    h = 1.959964 * sd / math.sqrt(len(xs))
    return (m - h, m + h)


def f(x: float, d: int = 2) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.{d}f}"


HEADER = [
    "| | n | win % | E [R] (95 % CI) | E [bp] (95 % CI) | gross bp | total R | PF | at -1 R "
    "| exit 1 | slices |",
    "|---|---|---|---|---|---|---|---|---|---|---|",
]


def row(name: str, s: Stats | None) -> str:
    if s is None:
        return f"| {name} | 0 | | | | | | | | | |"
    pf = "∞" if math.isinf(s.pf) else f"{s.pf:.2f}"
    return (
        f"| {name} | {s.n:,} | {s.win * 100:.0f} | {f(s.r)} ({f(s.r_ci[0])}, {f(s.r_ci[1])}) "
        f"| {f(s.bp, 1)} ({f(s.bp_ci[0], 1)}, {f(s.bp_ci[1], 1)}) | {f(s.gross_bp, 1)} "
        f"| {s.total_r:+.1f} | {pf} "
        f"| {s.full_loss * 100:.0f} % | {s.step1 * 100:.0f} % | {s.slices:.1f} |"
    )


def table(rows: Sequence[tuple[str, Sequence[ReplayTrade]]]) -> list[str]:
    return [*HEADER, *(row(name, stats(ts)) for name, ts in rows)]


def entered(t: ReplayTrade) -> date:
    return t.entry_time.date()


def in_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in trades if t.entries and entered(t) < OOS_FROM]


def out_of_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in trades if t.entries and entered(t) >= OOS_FROM]


def regime(t: ReplayTrade) -> str:
    return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
        t.regime or "", (t.regime or "unknown").lower()
    )


SPLITS: list[tuple[str, Callable[[ReplayTrade], str]]] = [
    ("Gamma regime at the decision", regime),
    ("Wall rank (#164)", lambda t: f"rank {t.rank}" if t.rank else "continuation"),
    ("Rule that fired", lambda t: t.rule),
    ("Side", lambda t: t.direction),
    ("Type of day (range width)", lambda t: t.day_type or "unknown"),
    ("Session (UTC)", lambda t: session(t.entry_time)),
    (
        "Bars (flow)",
        lambda t: "Deribit perp, flow gate" if t.aggressor else "Binance spot, no gate",
    ),
]


def split_tables(trades: Sequence[ReplayTrade]) -> list[str]:
    lines: list[str] = []
    for title, key in SPLITS:
        groups: dict[str, list[ReplayTrade]] = {}
        for t in trades:
            groups.setdefault(key(t), []).append(t)
        lines += ["", f"**{title}**", "", *table(sorted(groups.items()))]
    return lines


# --------------------------------------------------------------------------- variants


VARIANTS: list[ReplayConfig] = [
    ReplayConfig(name="rank 1 only", ranks=(1,)),
    ReplayConfig(name="ranks 1-2", ranks=(1, 2)),
    ReplayConfig(
        name="close inside only (no rejections)", rules=(Rule.CLOSE_INSIDE, Rule.PULLBACK)
    ),
    ReplayConfig(name="rejections only", rules=(Rule.REJECTION, Rule.PULLBACK)),
    ReplayConfig(name="buys only", sides=("buy",)),
    ReplayConfig(name="sells only", sides=("sell",)),
    ReplayConfig(name="no trend continuation", continuation=False),
]
"""Read in sample only; the best by E [bp] (at least `MIN_TRADES` trades) goes out of sample."""


def choose(runs: Sequence[tuple[ReplayConfig, Run]]) -> ReplayConfig | None:
    scored = []
    for cfg, run in runs:
        s = stats(in_sample(run.trades))
        if s is not None and s.n >= MIN_TRADES:
            scored.append((s.bp, cfg))
    return max(scored, key=lambda x: x[0])[1] if scored else None


# --------------------------------------------------------------------------- the real trades


def fetch_journal(days: Sequence[date], url: str = JOURNAL_URL) -> dict[str, Any] | None:
    """The monitor's read-only journal (GET only) for the days and the day after (a trade decided
    late is filed under the next day); None when the monitor is not reachable."""
    trades: dict[str, Any] = {}
    signals: dict[str, Any] = {}
    try:
        for day in [*days, days[-1] + timedelta(days=1)]:
            body = httpx.get(url, params={"date": day.isoformat()}, timeout=10).json()
            for t in body.get("trades") or []:
                trades[str(t["trade_id"])] = t
            for e in body.get("events") or []:
                if e.get("kind") == "signal":
                    signals[e["time"]] = e
    except (httpx.HTTPError, ValueError):
        return None
    return {"trades": list(trades.values()), "signals": list(signals.values())}


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def sanity(
    run: Run, journal: dict[str, Any], days: Sequence[date]
) -> tuple[list[str], dict[str, Any]]:
    """The replay's decisions and trades next to the bot's on the same days."""
    first, last = days[0], days[-1]

    def inside(t: datetime) -> bool:
        return first <= t.date() <= last

    real = {
        _parse(e["time"]): "buy" if e.get("side") == "buy" else "sell"
        for e in journal["signals"]
        if inside(_parse(e["time"]))
    }
    ours = {
        d.time: "buy" if d.action == "look to buy" else "sell"
        for d in run.decisions
        if inside(d.time)
    }
    both = set(real) & set(ours)
    same = sum(1 for k in both if real[k] == ours[k])
    real_trades = sorted(
        (t for t in journal["trades"] if inside(_parse(t["decided_at"]))),
        key=lambda t: t["decided_at"],
    )
    our_trades = {t.decided_at: t for t in run.trades if inside(t.decided_at)}
    lines = [
        f"Look-to decisions (5-minute closes): the bot journaled **{len(real)}**, the replay made "
        f"**{len(ours)}**; **{len(both)}** at the same close ({_pct(len(both), len(real))} of the "
        f"bot's), **{same}** of them on the same side.",
        "",
        "| decided (UTC) | bot: side, rule, range | bot: slices, avg entry, P&L USD | replay "
        "at that close | replay: slices, avg entry, R, P&L USD |",
        "|---|---|---|---|---|",
    ]
    for t in real_trades:
        at = _parse(t["decided_at"])
        o = our_trades.get(at)
        avg = t.get("average_entry")
        pnl = t.get("pnl_usd")
        decided = ours.get(at)
        mine = "no decision" if decided is None else decided
        if o is not None:
            mine = f"{o.direction} {o.rule}, {o.range_low:,.1f}-{o.range_high:,.1f}"
        res = "-"
        if o is not None and o.entries:
            usd = o.pnl_btc * (o.average_entry or 0.0)
            res = f"{len(o.entries)}, {o.average_entry:,.1f}, {o.r(CONST):+.2f} R, {usd:+,.1f}"
        elif o is not None:
            res = "no fill"
        elif decided is not None:
            res = "a trade was already open"
        lines.append(
            f"| {at:%m-%d %H:%M} | {t['side']} {t.get('rule') or 'close inside'}, "
            f"{t['range_low']:,.1f}-{t['range_high']:,.1f} | {t.get('slices', 0)}, "
            f"{'-' if avg is None else f'{avg:,.1f}'}, {'-' if pnl is None else f'{pnl:+,.1f}'} "
            f"| {mine} | {res} |"
        )
    filled_real = [t for t in real_trades if (t.get("slices") or 0) > 0]
    filled_ours = [t for t in run.trades if inside(t.decided_at) and t.entries]
    real_pnl = sum(t.get("pnl_usd") or 0.0 for t in filled_real)
    our_pnl = sum(t.pnl_btc * (t.average_entry or 0.0) for t in filled_ours)
    lines += [
        "",
        f"Trades with a fill: the bot **{len(filled_real)}** ({real_pnl:+,.0f} USD), the replay "
        f"**{len(filled_ours)}** ({our_pnl:+,.0f} USD).",
    ]
    summary = {
        "bot_decisions": len(real),
        "replay_decisions": len(ours),
        "same_close": len(both),
        "same_side": same,
        "bot_trades": len(filled_real),
        "replay_trades": len(filled_ours),
        "bot_pnl_usd": real_pnl,
        "replay_pnl_usd": our_pnl,
    }
    return lines, summary


def _pct(a: int, b: int) -> str:
    return f"{a / b * 100:.0f} %" if b else "-"


# --------------------------------------------------------------------------- days


def day_lines(run: Run, used: dict[date, str]) -> tuple[list[str], dict[str, float]]:
    days = [d for d in run.days if FIRST <= d.date <= LAST]
    pnl = [d.pnl_pct_b for d in days if math.isfinite(d.pnl_pct_b)]
    at_c3 = sum(1 for d in days if d.low_pct_b <= -0.45)
    c4 = sum(1 for d in days if d.c4)
    c5 = sum(1 for d in days if d.c5)
    traded = sum(1 for d in days if d.trades)
    win = sum(1 for x in pnl if x > 0)
    btc = sum(d.pnl_btc for d in days)
    lines = [
        f"{len(days)} days ({sum(1 for d in days if used.get(d.date) == DERIBIT_PERP)} on the "
        f"perpetual), {traded} with a trade. Day P&L in % of that day's B (C3: -0.5 %, C4: "
        "+1 %, C5: -1.5 % a week):",
        "",
        "| | days | mean % of B | median | best | worst | days up | at C3 (≤ -0.45 %) | C4 "
        "reached | days under C5's lock | total BTC |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, sel in (
        ("all", days),
        ("in sample", [d for d in days if d.date < OOS_FROM]),
        ("out of sample", [d for d in days if d.date >= OOS_FROM]),
    ):
        xs = [d.pnl_pct_b for d in sel if math.isfinite(d.pnl_pct_b)]
        if not xs:
            continue
        lines.append(
            f"| {name} | {len(sel)} | {statistics.fmean(xs):+.3f} | {statistics.median(xs):+.3f} "
            f"| {max(xs):+.3f} | {min(xs):+.3f} | {sum(x > 0 for x in xs)} "
            f"| {sum(1 for d in sel if d.low_pct_b <= -0.45)} | {sum(1 for d in sel if d.c4)} "
            f"| {sum(1 for d in sel if d.c5 and d.trades == 0)} "
            f"| {sum(d.pnl_btc for d in sel):+.5f} |"
        )
    summary = {
        "days": len(days),
        "mean_pct_b": statistics.fmean(pnl) if pnl else math.nan,
        "days_up": win,
        "at_c3": at_c3,
        "c4": c4,
        "c5": c5,
        "total_btc": btc,
    }
    return lines, summary


# --------------------------------------------------------------------------- the report


def coverage(inputs: Inputs, used: dict[date, str]) -> list[str]:
    span = [d for d in used if FIRST <= d <= LAST]
    perp = sorted(d for d in span if used[d] == DERIBIT_PERP)
    snaps = [c for c in inputs.chains if FIRST <= c.time.date() <= LAST]
    return [
        f"- Option chains: {len({c.time.date() for c in snaps})} days, {len(snaps):,} hourly "
        f"snapshots ({FIRST} → {LAST}; 2026-11-04 has 15 hours).",
        f"- Bars: Deribit BTC-PERPETUAL 30 s with buy/sell aggression on {len(perp)} days "
        f"({perp[0] if perp else '-'} → {perp[-1] if perp else '-'}; the download was still "
        f"adding older days), Binance BTCUSDT spot 30 s on the other {len(span) - len(perp)}.",
        "- DVOL hourly (C1's band at 00:00).",
    ]


def run(store: ResearchStore, report: Path | None, fetch: bool = True) -> int:
    inputs = load(store)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    bot, used = replay(inputs)
    edge, _ = replay(inputs, limits=False)
    hourly, _ = replay(inputs, repriced=False, limits=False)
    spot_only, _ = replay(inputs, perp=False, limits=False)
    no_gate, _ = replay(inputs, ReplayConfig(name="no flow gate", gate=False), limits=False)
    optimistic, _ = replay(inputs, ReplayConfig(name="optimistic fills", optimistic=True),
                           limits=False)  # fmt: skip
    check, _ = replay(inputs, first=CHECK_DAYS[0], last=CHECK_DAYS[-1])
    variant_runs = [(cfg, replay(inputs, cfg, limits=False)[0]) for cfg in VARIANTS]
    chosen = choose(variant_runs)
    journal = fetch_journal(CHECK_DAYS) if fetch else None
    text, findings, status, summary = render(
        inputs, used, bot, edge, hourly, spot_only, no_gate, optimistic, variant_runs, chosen,
        journal, check,
    )  # fmt: skip
    print(text)
    sidecar = {
        "study": "playbook-replay",
        "title": "The real wall-range playbook on 74 days of rebuilt walls",
        "status": status,
        "summary": summary,
        "findings": findings,
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def render(
    inputs: Inputs,
    used: dict[date, str],
    bot: Run,
    edge: Run,
    hourly: Run,
    spot_only: Run,
    no_gate: Run,
    optimistic: Run,
    variant_runs: Sequence[tuple[ReplayConfig, Run]],
    chosen: ReplayConfig | None,
    journal: dict[str, Any] | None,
    check: Run,
) -> tuple[str, list[Finding], str, str]:
    e_in, e_out = in_sample(edge.trades), out_of_sample(edge.trades)
    s_in, s_out = stats(e_in), stats(e_out)
    lines = ["### Data", "", *coverage(inputs, used), ""]
    lines += [
        "### Headline: the rules, trade by trade (C3-C5 out of the way)",
        "",
        "R = the loss if every slice were stopped at the trade's initial stop (one tick and the "
        "taker fees of both sides included); bp on the BTC notional filled. Net of fees.",
        "",
        *table(
            [
                ("in sample (2026-10-07 → 11-25)", e_in),
                ("**out of sample (11-26 → 12-19, once)**", e_out),
                ("all 74 days", [t for t in edge.trades if t.entries]),
            ]
        ),
        "",
        "### The account: the bot with its limits (C1-C5)",
        "",
    ]
    dl, dsum = day_lines(bot, used)
    lines += dl
    lines += ["", *table([("trades, all days", bot.filled)])]
    lines += ["", "### In sample: by regime, rank, rule, side, type of day, session, bars", ""]
    lines += split_tables(e_in)
    lines += ["", "### Out of sample: the same splits (read, not chosen on)", ""]
    lines += split_tables(e_out)
    lines += [
        "",
        "### Checks: how much the replay's own choices move the result",
        "",
        *table(
            [
                ("today's run, in sample", e_in),
                ("hourly rows as stored (no repricing), in sample", in_sample(hourly.trades)),
                ("Binance spot bars everywhere, in sample", in_sample(spot_only.trades)),
                ("today's run, out of sample", e_out),
                ("hourly rows as stored, out of sample", out_of_sample(hourly.trades)),
                ("Binance spot everywhere, out of sample", out_of_sample(spot_only.trades)),
                ("optimistic fills (a bound), in sample", in_sample(optimistic.trades)),
                ("optimistic fills (a bound), out of sample", out_of_sample(optimistic.trades)),
            ]
        ),
        "",
        "The flow gate, on the perpetual's days only (its trades and the same days without it):",
        "",
        *table(
            [
                ("gate on (the bot)", [t for t in edge.filled if t.aggressor]),
                ("gate off", [t for t in no_gate.filled if t.aggressor]),
            ]
        ),
        "",
        "### Variants (tier 2), chosen in sample",
        "",
        *table(
            [("today's playbook", e_in)]
            + [(cfg.name, in_sample(run.trades)) for cfg, run in variant_runs]
        ),
    ]
    findings: list[Finding] = []
    if s_in is not None:
        findings.append(
            finding("E [R], in sample", s_in.r, "R", s_in.n, s_in.r_ci[0], s_in.r_ci[1])
        )
        findings.append(
            finding("E [bp], in sample", s_in.bp, "bp", s_in.n, s_in.bp_ci[0], s_in.bp_ci[1])
        )
    if s_out is not None:
        findings.append(
            finding("E [R], out of sample", s_out.r, "R", s_out.n, s_out.r_ci[0], s_out.r_ci[1])
        )
        findings.append(
            finding(
                "E [bp], out of sample", s_out.bp, "bp", s_out.n, s_out.bp_ci[0], s_out.bp_ci[1]
            )
        )
    if chosen is not None:
        run_c = next(run for cfg, run in variant_runs if cfg == chosen)
        c_in, c_out = stats(in_sample(run_c.trades)), stats(out_of_sample(run_c.trades))
        lines += [
            "",
            f"In-sample pick (best E [bp], ≥ {MIN_TRADES} trades): **{chosen.name}**. Out of "
            "sample, once:",
            "",
            *table(
                [
                    (f"{chosen.name}, in sample", in_sample(run_c.trades)),
                    (f"**{chosen.name}, out of sample**", out_of_sample(run_c.trades)),
                    ("**today's playbook, out of sample**", e_out),
                ]
            ),
        ]
        if c_out is not None:
            findings.append(
                finding(
                    f"E [bp], {chosen.name}, out of sample",
                    c_out.bp,
                    "bp",
                    c_out.n,
                    c_out.bp_ci[0],
                    c_out.bp_ci[1],
                    note=f"in sample {c_in.bp:+.1f} bp" if c_in else None,
                )
            )
    n_days = int(dsum["days"])
    findings += [
        finding("mean day P&L, the bot with its limits", dsum["mean_pct_b"], "% of B", n_days),
        finding("days at C3 (≤ -0.45 % of B)", dsum["at_c3"], "days", n_days),
        finding("days up", dsum["days_up"], "days", n_days),
    ]
    if journal is not None:
        sl, ssum = sanity(check, journal, CHECK_DAYS)
        lines += [
            "",
            "### Sanity check: the bot's testnet journal, 2026-12-18 and 12-19",
            "",
            "The replay run on these two days alone, its account fresh on 12-18 00:00 (as the "
            "testnet account's week was), the walls repriced, the perpetual's bars.",
            "",
            *sl,
        ]
        findings.append(
            finding(
                "decisions at the same close as the bot's (12-18/19)",
                ssum["same_close"] / ssum["bot_decisions"] if ssum["bot_decisions"] else None,
                "rate",
                ssum["bot_decisions"],
                note=f"{ssum['same_side']} on the same side",
            )
        )
    no_edge = s_out is None or s_out.r_ci[1] < 0 or (s_in is not None and s_in.r_ci[1] < 0)
    status = "no edge" if no_edge else "inconclusive"
    summary = (
        f"The bot's own rules on rebuilt walls: {s_in.n if s_in else 0} trades in sample at "
        f"{f(s_in.r) if s_in else '-'} R ({f(s_in.bp, 1) if s_in else '-'} bp), "
        f"{s_out.n if s_out else 0} out of sample at {f(s_out.r) if s_out else '-'} R "
        f"({f(s_out.bp, 1) if s_out else '-'} bp); with its limits the account averages "
        f"{dsum['mean_pct_b']:+.2f} % of B a day."
    )
    return "\n".join(lines), findings, status, summary


def dump_trades(run: Run, path: Path) -> None:
    """Every trade of a run as JSON lines (for the analyst or a notebook; not committed)."""
    with path.open("w") as out:
        for t in run.trades:
            out.write(
                json.dumps(
                    {
                        "decided_at": t.decided_at.isoformat(),
                        "direction": t.direction,
                        "rule": t.rule,
                        "regime": t.regime,
                        "rank": t.rank,
                        "wall": t.wall,
                        "day_type": t.day_type,
                        "range": [t.range_low, t.range_high],
                        "stop": t.stop,
                        "slices": len(t.entries),
                        "average_entry": t.average_entry,
                        "r": t.r(CONST) if t.entries else None,
                        "bp": t.bp if t.entries else None,
                        "pnl_btc": t.pnl_btc,
                        "ended": t.ended,
                        "steps": sorted(t.steps),
                        "aggressor": t.aggressor,
                    }
                )
                + "\n"
            )


# --------------------------------------------------------------------------- one configuration

SINGLE_KEY = "playbook-replay-single"


def config_name(config: ReplayConfig) -> str:
    """A run's name from the options it changes: "baseline" when none (v3.35's rules, the
    bot's); v3.34's first exit and breakout add together are named as one option."""
    parts = []
    changed = config.changed()
    if all(getattr(config, n) == getattr(V3_34, n) for n in V3_35_FIELDS):
        parts.append("v3.34 first exit and breakout add")
        changed = {k: v for k, v in changed.items() if k not in V3_35_FIELDS}
    for name, value in changed.items():
        if name == "negative_gamma_buys":
            parts.append(
                f"negative-gamma buys on flow ≥ {config.negative_gamma_min_net_usd:,.0f} USD"
            )
        elif name == "reentry_min_stop_points":
            parts.append(f"re-entry stop ≥ {value:g} points")
        elif name == "runner_to_next_range":
            parts.append("last exit to the next range")
        elif name == "time_stop_all":
            parts.append(f"time stop on every slice at {value} closes")
        elif name == "entry_filter":
            parts.append(
                f"entry filter (trend ≥ {config.trend_min_bp:g} bp, {_pullback(config)}, "
                f"net ≥ {config.filter_min_net_usd:,.0f} USD)"
            )
        elif name == "trend_pullback_setup":
            alone = " alone" if config.only_trend_pullback else ""
            parts.append(
                f"trend pullback setup{alone} (trend ≥ {config.trend_min_bp:g} bp, "
                f"{_pullback(config)}, RSI 30 s ≤ {config.rsi30_max:g}, net ≥ "
                f"{config.setup_min_net_usd:,.0f} USD, stop ≥ {config.min_stop_points:g} points, "
                f"{config.arm_minutes} min)"
            )
        elif name == "entry_model":
            every = ", the first slices too" if config.live_candle_all else ""
            market = (
                f", breakout at market ≥ {config.breakout_min_net_usd:,.0f} USD"
                if config.live_candle_breakout_market
                else ""
            )
            parts.append(
                f"live-candle entry (against ≥ max({config.adverse_frac:g} x last range, "
                f"{config.adverse_vol_frac:g} x median range), {config.arm_candles} "
                f"candle{'s' if config.arm_candles > 1 else ''}{every}{market})"
            )
        elif name == "exit_fee":
            parts.append(f"first exit pays fees with a {value} exit")
        elif name == "fee_scope":
            parts.append(f"first exit pays its {value}'s fees")
        elif name == "first_exit_averages":
            parts.append("first exit at EMA 9 or SMA 20" if value else "first exit on the ladder")
        elif name == "pullback_rsi":
            parts.append(f"pullback slices {'with' if value else 'without'} the RSI table")
        elif name == "breakout_add":
            parts.append("the breakout add" if value else "no breakout add")
        elif name == "first_exit_min_profit":
            parts.append(f"first exit gains {value:.2%} beyond its fees")
        elif name == "min_gap_bp":
            parts.append(f"no trade when the gap to the next range < {value:g} bp")
        elif name == "fast_no_progress_s":
            parts.append(f"fast exit A: MFE < {config.fast_no_progress_bp:g} bp at {value} s")
        elif name == "fast_flow_usd":
            parts.append(
                f"fast exit B: flow against ≥ {value:,.0f} USD in {config.fast_flow_window_s} s"
            )
        elif name == "fast_tight_bp":
            parts.append(
                f"fast exit C: stop {value:g} bp until MFE ≥ {config.fast_release_bp:g} bp"
            )
        elif name == "first_exit_target":  # the owner's question of 2026-12-28
            where = "the entry range's far edge" if value == "edge" else "the nearest VWAP band"
            scope = "every first exit" if config.first_exit_scope == "all" else "past X1-X3"
            front = config.first_exit_front_atr
            early = f", {front:g} x ATR earlier" if front else ""
            parts.append(f"first exit at {where} ({scope}{early})")
        elif name == "open_blackout_minutes":  # #374
            parts.append(f"no new trade within {value} min of the Tokyo, Europe and US opens")
        elif name in VOL_STOP_NAMES:  # #313
            parts.append(VOL_STOP_NAMES[name](config))
        elif name in SLICE_NAMES:  # #304
            parts.append(SLICE_NAMES[name].format(value=value))
        elif name not in ENTRY_OPTIONS:  # named with their rule; alone they do nothing
            parts.append(f"{name}={value}")
    return " + ".join(parts) or "baseline"


SLICE_NAMES = {
    "pullback": "pullback slices live",
    "slice_cap": "slice cap {value}",
    "breakout_ends_build": "the breakout add keeps the build open",
    "favour_adds": "favour adds (EMA 9 / SMA 20 pullbacks, 30 s entry)",
    "dca": "DCA both ways",
    "gate_window": "flow gate over the 30 s close",
    "intra_candle": "touch inside the forming 5-minute candle (#311)",
    "intra_confirm": "the touch confirmed by a 30 s close ({value}, #319)",
    "slip_refusal": "the slip refusal modelled (#327)",
    "slip_latency_s": "the last price {value} s after the close",
    "slip_pct": "slip {value:.2%} (#327 B)",
    "between_keeps_build": "the build survives a close between the ranges (#327 C)",
    "favour_until_x1": "adds in favour until X1 (#327 D)",
}
"""#304's and #327's options, named in a run's title."""


def _band(c: ReplayConfig) -> str:
    lo, hi = c.ema9_rsi_band or (0.0, 0.0)
    return f"EMA 9 RSI {lo:g}-{hi:g} (a sell {100 - hi:g}-{100 - lo:g})"


VOL_STOP_NAMES: dict[str, Callable[[ReplayConfig], str]] = {
    "ema9_rsi_band": _band,
    "reentry_time_stop": lambda c: (
        "the re-entry time stop" if c.reentry_time_stop else "no re-entry time stop"
    ),
    "reentry_min_stop_bp": lambda c: (
        "re-entry stop one tick beyond the 30 s candle"
        if c.reentry_min_stop_bp is None
        else f"re-entry stop ≥ {c.reentry_min_stop_bp:g} bp"
    ),
    "pullback_min_stop_bp": lambda c: f"pullback stop ≥ {c.pullback_min_stop_bp:g} bp",
    "stop_atr": lambda c: f"stop ≥ {c.stop_atr_k:g} x ATR 14 {c.stop_atr} and the touch candle",
    "us_open": lambda c: (
        f"{'only' if c.us_open == 'only' else 'not'} in the first {c.us_open_minutes} min "
        "after the NYSE open"
    ),
}
"""#313's options, named in a run's title (`stop_atr_k`, `us_open_minutes` with their rule)."""

ENTRY_OPTIONS = frozenset(
    {
        "negative_gamma_min_net_usd",
        "trend_min_bp",
        "pullback_sma20",
        "filter_min_net_usd",
        "only_trend_pullback",
        "rsi30_max",
        "setup_min_net_usd",
        "min_stop_points",
        "arm_minutes",
        "adverse_frac",
        "adverse_vol_frac",
        "live_candle_breakout_market",
        "breakout_min_net_usd",
        "arm_candles",
        "live_candle_all",
        "fast_no_progress_bp",
        "fast_flow_window_s",
        "fast_release_bp",
        "fast_horizon_s",
        "stop_atr_k",
        "us_open_minutes",
        "first_exit_scope",
        "first_exit_front_atr",
    }
)
"""Options named with the rule they tune (`config_name`)."""


def _pullback(config: ReplayConfig) -> str:
    return "pullback beyond EMA 9 and SMA 20" if config.pullback_sma20 else "pullback beyond EMA 9"


def config_block(config: ReplayConfig) -> list[str]:
    """Every option of the run, the ones away from their defaults in bold."""
    changed = config.changed()
    lines = [f"Config: **{config.name}**", "", "| option | value |", "|---|---|"]
    for fld in fields(config):
        if fld.name == "name":
            continue
        value = getattr(config, fld.name)
        text = f"`{value}`"
        lines.append(f"| {fld.name} | **{text}** |" if fld.name in changed else
                     f"| {fld.name} | {text} |")  # fmt: skip
    return lines


@dataclass(frozen=True)
class SliceResult:
    """One entered slice: its points (on the trade's side, the USD-weighted exit), net BTC, how
    long it was held and whether a stop (or the time stop) closed any of it."""

    label: str
    points: float
    bp: float
    pnl_btc: float
    minutes: float
    stopped: bool


def slice_results(trades: Sequence[ReplayTrade]) -> list[SliceResult]:
    out: list[SliceResult] = []
    for t in trades:
        for e in t.entries:
            closed = [x for x in t.fills if x.label == e.label and x.kind != "entry"]
            usd = sum(x.usd for x in closed)
            if usd <= 0:
                continue
            exit_price = usd / sum(x.usd / x.price for x in closed)
            points = t.side * (exit_price - e.price)
            out.append(
                SliceResult(
                    e.label, points, points / e.price * 1e4,
                    e.pnl_btc + sum(x.pnl_btc for x in closed),
                    (max(x.time for x in closed) - e.time).total_seconds() / 60,
                    any(x.kind in ("stop", "time stop", "fast exit") for x in closed),
                )
            )  # fmt: skip
    return out


def _median(xs: Sequence[float]) -> float:
    return statistics.median(xs) if xs else math.nan


def slice_summary(results: Sequence[SliceResult]) -> dict[str, float]:
    """The figures the owner's 2026-12-24 manual trades are read against."""
    wins = [x for x in results if x.pnl_btc > 0]
    losses = [x for x in results if x.pnl_btc <= 0]
    stopped = [x for x in results if x.stopped]
    mean_win = statistics.fmean(x.pnl_btc for x in wins) if wins else math.nan
    mean_loss = statistics.fmean(x.pnl_btc for x in losses) if losses else math.nan
    payoff = mean_win / -mean_loss if wins and losses and mean_loss < 0 else math.nan
    return {
        "slices": len(results),
        "wins": len(wins),
        "stopped": len(stopped),
        "stopped_median_points": _median([x.points for x in stopped]),
        "stopped_median_bp": _median([x.bp for x in stopped]),
        "stopped_median_minutes": _median([x.minutes for x in stopped]),
        "win_median_points": _median([x.points for x in wins]),
        "win_median_bp": _median([x.bp for x in wins]),
        "win_median_minutes": _median([x.minutes for x in wins]),
        "payoff": payoff,
    }


def render_single(run: Run, first: date, last: date) -> tuple[str, dict[str, Any]]:
    cfg = run.config
    filled = run.filled
    results = slice_results(filled)
    ss = slice_summary(results)
    ng = [t for t in filled if t.negative_gamma_flow]
    goals = [t for t in filled if t.runner_goal is not None]
    lines = [
        f"### {cfg.name}, {first} → {last} (C3-C5 out of the way)",
        "",
        *config_block(cfg),
        "",
        *table(
            [
                ("in sample (to 11-25)", in_sample(filled)),
                ("out of sample (11-26 on)", out_of_sample(filled)),
                ("all", filled),
            ]
        ),
        "",
        "Slices (the owner's 2026-12-24: stopped median -53.5 points, -11 bp, 0.8 min; winners "
        "+149 points, +31 bp, 5.6 min; payoff 4.85):",
        "",
        "| slices | winners | stopped | stopped: median points (bp), minutes | winners: median "
        "points (bp), minutes | payoff |",
        "|---|---|---|---|---|---|",
        f"| {ss['slices']:,.0f} | {ss['wins']:,.0f} | {ss['stopped']:,.0f} "
        f"| {f(ss['stopped_median_points'], 1)} ({f(ss['stopped_median_bp'], 1)}), "
        f"{ss['stopped_median_minutes']:.1f} "
        f"| {f(ss['win_median_points'], 1)} ({f(ss['win_median_bp'], 1)}), "
        f"{ss['win_median_minutes']:.1f} | {ss['payoff']:.2f} |",
        "",
        f"Negative-gamma buys opened on the flow: {len(ng)} trades "
        f"({sum(t.pnl_btc for t in ng):+.5f} BTC). Re-entries filled: "
        f"{sum(t.re_fills for t in filled)}, their stop moved by the floor: "
        f"{sum(t.re_widened for t in filled)}. Trades whose last exit aimed at the next range: "
        f"{len(goals)}.",
    ]
    if cfg.fast_rule.on:
        kinds: dict[str, int] = {}
        for t in filled:
            for kind, n in t.fast_exits.items():
                kinds[kind] = kinds.get(kind, 0) + n
        tally = ", ".join(f"{k} {v:,}" for k, v in sorted(kinds.items())) or "none"
        lines[-1] += (
            f" Slices closed by the fast exit (#309): {sum(kinds.values()):,} ({tally}; "
            f"{sum(t.fast_exits_btc for t in filled):+.5f} BTC)."
        )
    if cfg.time_stop_all is not None:
        lines[-1] += (
            f" Slices closed by the time stop on every slice ({cfg.time_stop_all} closes): "
            f"{sum(t.all_time_stops for t in filled)} "
            f"({sum(t.all_time_stops_btc for t in filled):+.5f} BTC)."
        )
    lines += ["", fee_line(filled)]
    if cfg.intra_candle:
        lines += ["", intra_line(intra_summary(filled))]
    quartile_lines, edges = gap_quartile_lines(filled)
    lines += quartile_lines
    delays = live_delays(filled)
    if cfg.entry_model == "live_candle":
        lines += ["", live_delay_line(delays)]
    entry_lines, entry_sidecar = entry_context(run, filled)
    lines += entry_lines
    build_lines, build_sidecar = slice_building.report(run, _midnight(OOS_FROM))
    lines += build_lines
    sidecar = {
        "config": {"name": cfg.name, **{k: _jsonable(v) for k, v in cfg.changed().items()}},
        "first": first.isoformat(),
        "last": last.isoformat(),
        "trades": len(filled),
        "pnl_btc": sum(t.pnl_btc for t in filled),
        "mean_bp": statistics.fmean(t.bp for t in filled) if filled else None,
        "slices": {
            k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in ss.items()
        },
        "negative_gamma_trades": len(ng),
        "reentries_widened": sum(t.re_widened for t in filled),
        "runner_goal_trades": len(goals),
        "fees": fee_summary(filled),
        "gap_quartiles_in_sample_bp": edges,
    }
    if cfg.time_stop_all is not None:
        sidecar["time_stop_all_slices"] = sum(t.all_time_stops for t in filled)
        sidecar["time_stop_all_btc"] = sum(t.all_time_stops_btc for t in filled)
    if cfg.entry_model == "live_candle":
        sidecar["live_delays"] = delay_summary(delays)
    if cfg.intra_candle:
        sidecar["intra_candle"] = intra_summary(filled)
    sidecar.update(entry_sidecar)
    sidecar["slice_building"] = build_sidecar
    return "\n".join(lines), sidecar


def intra_summary(trades: Sequence[ReplayTrade]) -> dict[str, Any]:
    """#311: the armings inside the forming candle by kind, the slices they filled, and the
    repaints (the 5-minute close came back across the average against the trade)."""
    armed = {k: sum(t.intra_armed.get(k, 0) for t in trades) for k in ("reentry", "pullback")}
    fills = {k: sum(t.intra_fills.get(k, 0) for t in trades) for k in ("reentry", "pullback")}
    total = sum(armed.values())
    repaint = sum(t.intra_repaint for t in trades)
    return {
        "armed": armed,
        "filled": fills,
        "repaint": repaint,
        "repaint_filled": sum(t.intra_repaint_filled for t in trades),
        "repaint_share": repaint / total if total else None,
        "waited": sum(t.intra_waits for t in trades),
    }


def intra_line(x: dict[str, Any]) -> str:
    share = x["repaint_share"]
    shown = "n/a" if share is None else f"{share:.0%}"
    return (
        f"Inside the forming candle (#311): re-entries armed {x['armed']['reentry']} (filled "
        f"{x['filled']['reentry']}), pullback slices armed {x['armed']['pullback']} (filled "
        f"{x['filled']['pullback']}); repainted (the close back across the average) "
        f"{x['repaint']} ({shown}), {x['repaint_filled']} of them after the fill."
        + (
            f" Touches waiting for a confirming 30 s close (#319): {x['waited']}, armed "
            f"{sum(x['armed'].values())}."
            if x["waited"]
            else ""
        )
    )


def first_exit_bp(t: ReplayTrade) -> float | None:
    """The first exit's distance in bp from the entry of the slice it closed, on the trade's
    side (the maker-exit question, 2026-12-26); None when no exit step 1 filled."""
    entry = {x.label: x.price for x in t.entries}
    for x in t.fills:
        if x.kind == "step 1" and x.label in entry:
            sign = 1 if t.direction == "buy" else -1
            return sign * (x.price - entry[x.label]) / entry[x.label] * 1e4
    return None


def fee_summary(trades: Sequence[ReplayTrade]) -> dict[str, Any]:
    """What the fees take, and how the first exit and the exit fills went (2026-12-26): the
    first exit's fill share and median distance, the fees over the gross P&L, the exit fills
    by fee (a resting limit as maker, a market exit as taker) and the stops."""
    ts = [t for t in trades if t.entries]
    dist = [d for t in ts if (d := first_exit_bp(t)) is not None]
    exits_ = [x for t in ts for x in t.fills if x.kind.startswith("step")]
    gross = sum(t.gross_btc for t in ts)
    fees = sum(t.fees_btc for t in ts)
    before = [t for t in ts if any(_before_range(x) for x in t.fills)]
    plus_1r = [t for t in ts if _best_r(t) >= 1.0]
    gave_back = [t for t in plus_1r if t.pnl_btc <= 0]
    return {
        "trades": len(ts),
        "first_exit_filled": len(dist),
        "first_exit_share": len(dist) / len(ts) if ts else None,
        "first_exit_median_bp": statistics.median(dist) if dist else None,
        "gross_btc": gross,
        "fees_btc": fees,
        "fees_of_gross": fees / gross if gross > 0 else None,
        "fees_mean_bp": statistics.fmean(_gross_bp(t) - t.bp for t in ts) if ts else None,
        "exit_fills_maker": sum(x.fee_btc == 0 for x in exits_),
        "exit_fills_taker": sum(x.fee_btc > 0 for x in exits_),
        "stops": sum(x.kind in ("stop", "time stop") for t in ts for x in t.fills),
        "closes": sum(x.kind == "close" for t in ts for x in t.fills),
        "exit_before_range": len(before),
        "exit_before_range_share": len(before) / len(ts) if ts else None,
        "reached_1r": len(plus_1r),
        "gave_back": len(gave_back),
        "gave_back_share": len(gave_back) / len(plus_1r) if plus_1r else None,
    }


def _before_range(x: Fill) -> bool:
    """An exit that filled before the target range: a step at a ladder level (not X5, not the
    runner)."""
    return (
        x.kind.startswith("step")
        and bool(x.levels)
        and not (set(x.levels.split("+")) & {"X5", "runner"})
    )


def _best_r(t: ReplayTrade) -> float:
    risk = t.risk_btc(CONST)
    return t.best_btc / risk if risk and risk > 0 and math.isfinite(t.best_btc) else math.nan


def gap_quartiles(trades: Sequence[ReplayTrade]) -> list[float]:
    """The gap's quartile edges (Q1, median, Q3) over `trades` with a next range."""
    gaps = [t.gap_bp for t in trades if t.entries and t.gap_bp is not None]
    if len(gaps) < 4:
        return []
    return [float(q) for q in statistics.quantiles(gaps, n=4)]


def quartile_rows(
    trades: Sequence[ReplayTrade], edges: Sequence[float]
) -> list[tuple[str, list[ReplayTrade]]]:
    """`trades` by the gap quartiles `edges` (taken from the in-sample half)."""
    if not edges:
        return []
    bounds = [-math.inf, *edges, math.inf]
    rows = []
    for i in range(4):
        lo, hi = bounds[i], bounds[i + 1]
        span = f"< {hi:.0f}" if i == 0 else f">= {lo:.0f}" if i == 3 else f"{lo:.0f}-{hi:.0f}"
        name = f"Q{i + 1}: {span} bp"
        rows.append((name, [t for t in trades if t.gap_bp is not None and lo <= t.gap_bp < hi]))
    return rows


def fee_line(trades: Sequence[ReplayTrade]) -> str:
    d = fee_summary(trades)
    if not d["trades"]:
        return "Fees and the first exit: no trades."
    share = d["fees_of_gross"]
    of_gross = (
        f"{share:.0%} of the gross P&L" if share is not None else "the gross P&L is not positive"
    )
    median = d["first_exit_median_bp"]
    return (
        f"First exit filled in {d['first_exit_filled']} of {d['trades']} trades "
        f"({d['first_exit_share']:.0%}), median {'-' if median is None else f'{median:+.1f}'} bp "
        f"from its slice's entry. Fees {d['fees_btc']:.5f} BTC on a gross "
        f"{d['gross_btc']:+.5f} BTC ({of_gross}; {d['fees_mean_bp']:.1f} bp a trade). Exit "
        f"fills: {d['exit_fills_maker']} maker (resting limits, no fee), "
        f"{d['exit_fills_taker']} taker (at market); stops {d['stops']}, close-alls {d['closes']}. "
        f"At least one exit before the target range: {d['exit_before_range']} trades "
        f"({_share(d['exit_before_range_share'])}). Giveback: {d['gave_back']} of the "
        f"{d['reached_1r']} trades that were +1 R or more ended <= 0 "
        f"({_share(d['gave_back_share'])})."
    )


def _share(x: float | None) -> str:
    return "-" if x is None else f"{x:.0%}"


def gap_quartile_lines(trades: Sequence[ReplayTrade]) -> tuple[list[str], list[float]]:
    """The results by the gap's quartiles, the edges from the in-sample half."""
    edges = gap_quartiles(in_sample(trades))
    if not edges:
        return [], []
    head = (
        f"**Gap quartiles** (edges from the in-sample half: {', '.join(f'{e:.0f}' for e in edges)}"
        " bp)"
    )
    lines = ["", f"{head}, all days", "", *table(quartile_rows(trades, edges))]
    lines += ["", f"{head}, out of sample", "", *table(quartile_rows(out_of_sample(trades), edges))]
    ins = in_sample(trades)
    kept = [(e, [t for t in ins if t.gap_bp is not None and t.gap_bp >= e]) for e in edges]
    lines += ["", "In sample, the trades a gap filter at each edge would keep (the filter's X):",
              "", *table([(f"gap >= {e:.0f} bp", ts) for e, ts in kept])]  # fmt: skip
    return lines, edges


def live_delays(trades: Sequence[ReplayTrade]) -> list[int]:
    """The seconds from the arming to the fill of every slice entered on the running candle."""
    return [d for t in trades for d in t.live_delays.values()]


def delay_summary(delays: Sequence[int]) -> dict[str, Any]:
    """The owner: "the good ones take at least 2-3 seconds to trigger": the share within 2 s
    are the bad ones."""
    n = len(delays)
    return {
        "fills": n,
        "median_s": statistics.median(delays) if n else None,
        "within_2s": sum(d <= 2 for d in delays),
        "within_2s_share": sum(d <= 2 for d in delays) / n if n else None,
        "histogram": {str(s): delays.count(s) for s in sorted(set(delays))},
    }


def live_delay_line(delays: Sequence[int]) -> str:
    d = delay_summary(delays)
    if not d["fills"]:
        return "Live-candle fills: none."
    hist = ", ".join(f"{s} s: {n}" for s, n in d["histogram"].items())
    return (
        f"Live-candle fills: {d['fills']}; seconds from the arming to the fill: median "
        f"{d['median_s']:g}; within 2 s (the owner's bad ones): {d['within_2s']} "
        f"({d['within_2s_share']:.0%}). By seconds: {hist}."
    )


def payoff(trades: Sequence[ReplayTrade]) -> float:
    """The mean winning trade's bp over the mean losing trade's (a trade, not a slice)."""
    wins = [t.bp for t in trades if t.pnl_btc > 0]
    losses = [t.bp for t in trades if t.pnl_btc <= 0]
    if not wins or not losses or statistics.fmean(losses) >= 0:
        return math.nan
    return statistics.fmean(wins) / -statistics.fmean(losses)


def summary(trades: Sequence[ReplayTrade]) -> dict[str, Any]:
    """A sample's figures for the sidecar (the report's main table reads them)."""
    s = stats(trades)
    if s is None:
        return {"n": 0}
    return {
        "n": s.n,
        "small": s.n < MIN_TRADES,
        "win": s.win,
        "e_bp": s.bp,
        "e_bp_ci": list(s.bp_ci),
        "gross_bp": s.gross_bp,
        "e_r": s.r,
        "pf": None if math.isinf(s.pf) else s.pf,
        "payoff": _finite(payoff(trades)),
        "slices": s.slices,
    }


def _finite(x: float) -> float | None:
    return x if math.isfinite(x) else None


def where(t: ReplayTrade) -> str:
    return t.location or "unknown"


def gap_band(t: ReplayTrade) -> str:
    """The gap to the next wall range at the decision (the owner, 2026-12-26: "on low-volatility
    days the walls are 500 USD apart")."""
    g = t.gap_bp
    if g is None:
        return "no next range"
    return "< 50 bp" if g < 50 else "50-100 bp" if g <= 100 else "> 100 bp"


def dvol_band(t: ReplayTrade) -> str:
    """The day's DVOL at 00:00 in C1's bands: <= 45 low, (45, 70] mid, > 70 high."""
    d = t.dvol
    if d is None:
        return "unknown"
    return "low (<= 45)" if d <= 45 else "mid (45-70)" if d <= 70 else "high (> 70)"


ENTRY_SPLITS: list[tuple[str, Callable[[ReplayTrade], str]]] = [
    ("Session (UTC; Asia 00-08, Europe 08-13, US 13-21)", lambda t: session(t.entry_time)),
    ("Location (the decision's close; a setup trade: its first fill)", where),
    ("Rule", lambda t: t.rule),
    ("Side", lambda t: t.direction),
    ("Gap from the entry range to the next wall range, at the decision", gap_band),
    ("The day's DVOL (C1's bands)", dvol_band),
]


def entry_context(run: Run, filled: Sequence[ReplayTrade]) -> tuple[list[str], dict[str, Any]]:
    """The n warning, the splits by session and location, and the entry options' tallies."""
    samples = {
        "in_sample": in_sample(filled),
        "out_of_sample": out_of_sample(filled),
        "all": list(filled),
    }
    lines: list[str] = []
    small = [name.replace("_", " ") for name, ts in samples.items() if len(ts) < MIN_TRADES]
    if small:
        lines += [
            "",
            f"**n < {MIN_TRADES}** ({', '.join(small)}): too few trades to read an edge; the "
            "CI says how little is known.",
        ]
    lines += ["", f"Trade payoff (mean win / mean loss, bp): in sample "
              f"{payoff(samples['in_sample']):.2f}, out of sample "
              f"{payoff(samples['out_of_sample']):.2f}, all {payoff(filled):.2f}."]  # fmt: skip
    for title, key in ENTRY_SPLITS:
        groups: dict[str, list[ReplayTrade]] = {}
        for t in filled:
            groups.setdefault(key(t), []).append(t)
        lines += ["", f"**{title}**, all days", "", *table(sorted(groups.items()))]
    if run.counts:
        tallies = "; ".join(f"{k}: {v:,}" for k, v in sorted(run.counts.items()))
        lines += ["", f"Entry options: {tallies}."]
    sidecar: dict[str, Any] = {name: summary(ts) for name, ts in samples.items()}
    sidecar["counts"] = dict(run.counts)
    sidecar["splits"] = {
        title: {
            g: summary(ts)
            for g, ts in sorted(
                {key(t): [x for x in filled if key(x) == key(t)] for t in filled}.items()
            )
        }
        for title, key in ENTRY_SPLITS[:2]
    }
    return lines, sidecar


def _jsonable(value: Any) -> Any:
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, tuple):
        return [str(x) for x in value]
    return value


def _slug(name: str) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in name.lower())
    return "-".join(x for x in keep.split("-") if x)


def write_single(report: Path, text: str, key: str) -> None:
    """The run's text between its own markers in `report` (added at the end the first time):
    the prose and the other runs' blocks are kept."""
    start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
    doc = report.read_text() if report.exists() else ""
    if start not in doc:
        doc = f"{doc.rstrip()}\n\n{start}\n{end}\n".lstrip()
    head, rest = doc.split(start, 1)
    tail = rest.split(end, 1)[1]
    write_text(report, f"{head}{start}\n{text}\n{end}{tail}")


def run_single(
    store: ResearchStore, report: Path | None, config: ReplayConfig, first: date, last: date
) -> int:
    """One replay of `config` from `first` to `last`, C3-C5 out of the way."""
    live = config.entry_model == "live_candle"
    # #311 reads the touch on the 1 s bars, #327's slip refusal the last price after the close
    seconds = live or config.intra_candle or config.slip_refusal
    inputs = load(store, first, last, seconds=seconds, flow1s=config.fast_rule.on)
    if not inputs.chains:
        print("no option chains: run `adl-history import` first")
        return 1
    if seconds:
        have = set(store.days(DERIBIT_PERP_1S, ONE_S))
        missing = [d for d in date_range(first, last) if d not in have]
        print(f"1 s bars: {len(have & set(date_range(first, last)))} days of "
              f"{len(date_range(first, last))}; without them a candle enters as closed_bar"
              + (f" (missing {missing[0]} … {missing[-1]})" if missing else ""))  # fmt: skip
    run_, _ = replay(inputs, config, limits=False, first=first, last=last)
    text, sidecar = render_single(run_, first, last)
    print(text)
    if report is not None:
        key = f"{SINGLE_KEY}:{_slug(config.name)}:{first}:{last}"
        write_single(report, text, key)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        name = f"{SINGLE_KEY}-{_slug(config.name)}-{first}-{last}.json"
        write_text(report.with_name(name), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
