"""#313: volatility-scaled stops for the unified pullback rule (A) and the US-open window (B).

**The base** is the unified pullback rule U1 of 2026-12-27 (`playbook_replay.U1`): the EMA 9 RSI
band 50-60 (a sell 40-50) for the re-entries and the pullback slices, the SMA 20 band 40-60, no
re-entry time stop, each re-entry's stop at least 25 bp from its trigger (the pullback slice's
already is), the pullback slices live.

**A.** The variants replace the 25 bp minimum (of the re-entries and the pullback slices) with the
farther of one tick beyond the 5-minute touch candle and k x ATR 14 (`playbook_replay.atr_stops`):
on 5 m, k in {0.5, 0.75, 1}; on 30 s, k in {2, 3}. The ATR is the one known when the stop is set.
**k is picked on the in-sample half only** (07/10-25/11), by the pre-registered measure: the net
bp per slice of the re-entries and the pullback slices pooled (the slices the stop changes). The
chosen variant, and U1 beside it, then run once on the out-of-sample half (26/11-19/12).

**B.** `us_open` (the event study), then the replay's trades entered in the first 15 minutes after
the NYSE open against the rest (U1 and the bot's rules), and U1 trading only that window ("no new
trades outside") or skipping it.

Every replay: C3-C5 out of the way (`playbook_study.replay(limits=False)`), the walls repriced at
each 5-minute close. **Load:** one process; it stops (exit 3) when the 1-minute load average
passes 8, checked before each replay and each day of the event study.
"""

import json
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import us_open
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.market_hours import in_open_window
from agentic_daytrade_lab.research.playbook_replay import (
    U1,
    V3_37_REENTRIES,
    ReplayConfig,
    ReplayTrade,
    atr_stops,
)
from agentic_daytrade_lab.research.slice_building import SlicePnl, slice_kind, slice_pnls
from agentic_daytrade_lab.research.stable_walls_study import TooBusy, check_load
from agentic_daytrade_lab.research.store import ResearchStore

LOAD = 8.0
IS_LAST = ps.OOS_FROM - timedelta(days=1)
SIDECAR = "vol-stops-and-us-open.json"
MARKS = ("<!-- vol-stops-us-open:start -->", "<!-- vol-stops-us-open:end -->")
KINDS = ("build", "re-entry", "pullback slice")
CHANGED = ("re-entry", "pullback slice")
"""The slice kinds the stop rule changes: the selection measure pools them."""
QUICK_S = 120
US_WINDOW_MIN = 15


def base() -> ReplayConfig:
    """U1 of 2026-12-27 as options."""
    return replace(ReplayConfig(**U1), name="U1")


def variants() -> list[ReplayConfig]:
    """The issue's ATR variants, on U1 (the grid A picks from)."""
    out = []
    for frame, ks in GRID:
        for k in ks:
            cfg = atr_stops(base(), frame, k)
            out.append(replace(cfg, name=f"U1, stop ≥ {k:g} x ATR 14 {frame}"))
    return out


def explore() -> list[ReplayConfig]:
    """Beyond the issue's grid, added after it (exploratory, in sample first): every k of the
    grid gave a stop nearer than 25 bp, so a wider k, and the 25 bp kept with the ATR beyond
    it. One run out of sample only if the best of them beats U1 in sample (a second look)."""
    out = [
        replace(atr_stops(base(), "5m", k), name=f"U1, stop ≥ {k:g} x ATR 14 5m (exploratory)")
        for k in (1.5, 2.0)
    ]
    keep = replace(base(), stop_atr="5m", stop_atr_k=1.0)
    out.append(replace(keep, name="U1, stop ≥ 25 bp and ≥ 1 x ATR 14 5m (exploratory)"))
    return out


GRID: tuple[tuple[Literal["5m", "30s"], tuple[float, ...]], ...] = (
    ("5m", (0.5, 0.75, 1.0)),
    ("30s", (2.0, 3.0)),
)
"""The issue's grid: k on the 5-minute ATR 14, k on the 30-second one."""


# --------------------------------------------------------------------------- the measures


def changed_bp(trades: Sequence[ReplayTrade]) -> tuple[float, int]:
    """The selection measure: the mean net bp of the re-entries and pullback slices, and n."""
    xs = [x.bp for x in slice_pnls(trades, ps._midnight(ps.OOS_FROM)) if x.kind in CHANGED]
    return (statistics.fmean(xs) if xs else float("-inf")), len(xs)


def _kind_cell(xs: Sequence[SlicePnl]) -> str:
    if not xs:
        return "0"
    bps = [x.bp for x in xs]
    lo, hi = ps.ci95(bps)
    win = sum(x.pnl_btc > 0 for x in xs) / len(xs) * 100
    return f"{statistics.fmean(bps):+.1f} [{lo:+.1f}, {hi:+.1f}], {win:.0f} % (n {len(xs)})"


def kinds_rows(name: str, trades: Sequence[ReplayTrade]) -> str:
    """One row: net bp per slice by kind, the selection's pool, and per trade."""
    xs = slice_pnls(trades, ps._midnight(ps.OOS_FROM))
    cells = [_kind_cell([x for x in xs if x.kind == k]) for k in KINDS]
    pool = _kind_cell([x for x in xs if x.kind in CHANGED])
    s = ps.stats(trades)
    total = (
        "0"
        if s is None
        else f"{s.bp:+.1f} [{s.bp_ci[0]:+.1f}, {s.bp_ci[1]:+.1f}], {s.win * 100:.0f} % (n {s.n})"
    )
    return f"| {name} | {' | '.join(cells)} | {pool} | {total} |"


KINDS_HEADER = [
    "| run | build: net bp per slice [95 % CI], win % (n) | re-entry | pullback slice "
    "| re-entry + pullback (the selection) | per trade: net bp [95 % CI], win % (n) |",
    "|---|---|---|---|---|---|",
]


@dataclass(frozen=True)
class OwnStop:
    """A re-entry's or pullback slice's own stop at its fill, and whether it fired soon."""

    kind: str
    time: datetime
    distance_bp: float
    stopped: bool
    quick: bool  # stopped within 2 minutes of the fill


def own_stops(trades: Sequence[ReplayTrade]) -> list[OwnStop]:
    out = []
    for t in trades:
        stops = {**t.re_stops, **t.pb_stops}
        for e in t.entries:
            stop = stops.get(e.label)
            if stop is None:
                continue
            hit = [x for x in t.fills if x.label == e.label and x.kind == "stop"]
            quick = any((x.time - e.time).total_seconds() <= QUICK_S for x in hit)
            out.append(
                OwnStop(
                    slice_kind(e.label), e.time, abs(e.price - stop) / e.price * 1e4, bool(hit),
                    quick,
                )
            )  # fmt: skip
    return out


SESSION_BRT = {
    "Asia 00-08": "Asia, 21:00-05:00 BRT",
    "Europe 08-13": "Europe, 05:00-10:00 BRT",
    "US 13-21": "US, 10:00-18:00 BRT",
    "late US 21-24": "late US, 18:00-21:00 BRT",
}
"""`harness.session`'s UTC-hour sessions in the owner's clock (BRT = UTC - 3, all year)."""
OPEN_BUCKET = "US open, its first 15 min (10:30 or 11:30 BRT)"


def bucket(t: datetime) -> str:
    """The session of a time (`harness.session`, in BRT), the US open's 15 minutes apart."""
    return OPEN_BUCKET if in_open_window(t, US_WINDOW_MIN) else SESSION_BRT[session(t)]


BUCKETS = (OPEN_BUCKET, *SESSION_BRT.values())


def stop_rows(name: str, trades: Sequence[ReplayTrade]) -> str:
    """One row: the own stops' median distance in bp by session, and the share stopped in 2 min."""
    xs = own_stops(trades)
    cells = []
    for b in BUCKETS:
        ds = [x.distance_bp for x in xs if bucket(x.time) == b]
        cells.append("-" if not ds else f"{statistics.median(ds):.1f} (n {len(ds)})")
    quick = sum(x.quick for x in xs)
    stopped = sum(x.stopped for x in xs)
    share = "-" if not xs else f"{quick / len(xs) * 100:.0f} % ({quick}/{len(xs)})"
    of_stopped = "-" if not stopped else f"{quick / stopped * 100:.0f} % ({quick}/{stopped})"
    return f"| {name} | {' | '.join(cells)} | {share} | {of_stopped} |"


STOP_HEADER = [
    "| run | "
    + " | ".join(f"{b}: median stop bp (n)" for b in BUCKETS)
    + " | stopped within 2 min, of all | of the stopped |",
    "|---|" + "---|" * (len(BUCKETS) + 2),
]


def opened_in_window(t: ReplayTrade) -> bool:
    """The trade's first fill within 15 minutes after the NYSE open."""
    return in_open_window(t.entry_time, US_WINDOW_MIN)


def window_rows(name: str, trades: Sequence[ReplayTrade]) -> list[tuple[str, list[ReplayTrade]]]:
    filled = [t for t in trades if t.entries]
    inside = [t for t in filled if opened_in_window(t)]
    rest = [t for t in filled if not opened_in_window(t)]
    return [
        (f"{name}: entered 0-15 min after the open", inside),
        (f"{name}: entered 0-15 min after the open, out of sample", ps.out_of_sample(inside)),
        (f"{name}: the rest", rest),
        (f"{name}: the rest, out of sample", ps.out_of_sample(rest)),
    ]


# --------------------------------------------------------------------------- the runs


@dataclass(frozen=True)
class Halves:
    """A config's trades in sample and, when it was run there, out of sample."""

    config: ReplayConfig
    ins: list[ReplayTrade]
    oos: list[ReplayTrade] | None

    @property
    def all(self) -> list[ReplayTrade]:
        return [*self.ins, *(self.oos or [])]


Runner = Callable[[ReplayConfig, date, date], list[ReplayTrade]]


def runner(inputs: ps.Inputs) -> Runner:
    def run(config: ReplayConfig, first: date, last: date) -> list[ReplayTrade]:
        check_load(LOAD)
        print(f"replay: {config.name}, {first} → {last}", flush=True)
        r, _ = ps.replay(inputs, config, limits=False, first=first, last=last)
        return r.filled

    return run


def halves(run: Runner, config: ReplayConfig, oos: bool = True) -> Halves:
    ins = run(config, ps.FIRST, IS_LAST)
    return Halves(config, ins, run(config, ps.OOS_FROM, ps.LAST) if oos else None)


@dataclass(frozen=True)
class Results:
    u1: Halves
    bot: Halves
    grid: list[Halves]  # in sample only, but the chosen one
    chosen: Halves
    explored: list[Halves]  # in sample only, but the best one when it beats U1 in sample
    only: Halves
    skip: Halves
    windows: list[us_open.Window]


def study(inputs: ps.Inputs, run: Runner) -> Results:
    u1 = halves(run, base())
    grid = [halves(run, c, oos=False) for c in variants()]
    best = max(grid, key=lambda h: changed_bp(h.ins)[0])
    chosen = Halves(best.config, best.ins, run(best.config, ps.OOS_FROM, ps.LAST))
    grid = [chosen if h is best else h for h in grid]
    explored = [halves(run, c, oos=False) for c in explore()]
    top = max(explored, key=lambda h: changed_bp(h.ins)[0])
    if changed_bp(top.ins)[0] > changed_bp(u1.ins)[0]:
        second = Halves(top.config, top.ins, run(top.config, ps.OOS_FROM, ps.LAST))
        explored = [second if h is top else h for h in explored]
    before = ReplayConfig(pullback=True, **V3_37_REENTRIES)  # PRD v3.38 made U1 the default
    bot = halves(run, replace(before, name="the bot's rules (v3.36)"))
    only = halves(run, replace(base(), us_open="only", name="U1, only the US open's 15 min"))
    skip = halves(run, replace(base(), us_open="skip", name="U1, never the US open's 15 min"))
    windows = us_open.study(inputs, ps.FIRST, ps.LAST)
    return Results(u1, bot, grid, chosen, explored, only, skip, windows)


# --------------------------------------------------------------------------- the report


def render(r: Results) -> tuple[str, dict[str, Any]]:
    grid_rows = [kinds_rows("U1 (25 bp), in sample", r.u1.ins)]
    grid_rows += [kinds_rows(f"{h.config.name}, in sample", h.ins) for h in r.grid]
    oos_rows = [
        kinds_rows("U1 (25 bp), out of sample", r.u1.oos or []),
        kinds_rows(f"{r.chosen.config.name}, out of sample", r.chosen.oos or []),
    ]
    all_rows = [
        kinds_rows("U1 (25 bp), all", r.u1.all),
        kinds_rows(f"{r.chosen.config.name}, all", r.chosen.all),
    ]
    explored_rows = [kinds_rows(f"{h.config.name}, in sample", h.ins) for h in r.explored]
    explored_rows += [
        kinds_rows(f"{h.config.name}, out of sample (second look)", h.oos)
        for h in r.explored
        if h.oos is not None
    ]
    stops = [
        stop_rows("U1 (25 bp), all", r.u1.all),
        *(stop_rows(f"{h.config.name}, in sample", h.ins) for h in [*r.grid, *r.explored]),
        stop_rows(f"{r.chosen.config.name}, all", r.chosen.all),
    ]
    split = ps.table([*window_rows("U1", r.u1.all), *window_rows("the bot", r.bot.all)])
    win = ps.table(
        [
            ("U1, all trades, in sample", ps.in_sample(r.u1.all)),
            ("U1, all trades, out of sample", ps.out_of_sample(r.u1.all)),
            ("U1, all trades", r.u1.all),
            ("U1, only the US open's 15 min, in sample", ps.in_sample(r.only.all)),
            ("U1, only the US open's 15 min, out of sample", ps.out_of_sample(r.only.all)),
            ("U1, only the US open's 15 min", r.only.all),
            ("U1, never the US open's 15 min, in sample", ps.in_sample(r.skip.all)),
            ("U1, never the US open's 15 min, out of sample", ps.out_of_sample(r.skip.all)),
            ("U1, never the US open's 15 min", r.skip.all),
        ]
    )
    pick, n = changed_bp(r.chosen.ins)
    lines = [
        f"### A. The stop variants (generated, {ps.FIRST} → {ps.LAST}, split at {ps.OOS_FROM})",
        "",
        f"Variants tried: {len(r.grid)} (in sample only). Chosen on the in-sample half by the "
        f"re-entries' and pullback slices' pooled net bp: **{r.chosen.config.name}** "
        f"({pick:+.1f} bp over {n} slices).",
        "",
        "In sample (07/10-25/11):",
        "",
        *KINDS_HEADER,
        *grid_rows,
        "",
        "Out of sample (26/11-19/12), run once:",
        "",
        *KINDS_HEADER,
        *oos_rows,
        "",
        "Both halves:",
        "",
        *KINDS_HEADER,
        *all_rows,
        "",
        f"Exploratory, beyond the issue's grid ({len(r.explored)} more variants, in sample; out "
        "of sample only when the best beats U1 in sample):",
        "",
        *KINDS_HEADER,
        *explored_rows,
        "",
        "The re-entries' and pullback slices' own stops: median distance from the fill in bp by "
        "session (BRT; the US open's 15 minutes apart), and the share stopped within "
        "2 minutes of the fill:",
        "",
        *STOP_HEADER,
        *stops,
        "",
        "### B. The US open (generated)",
        "",
        "The event study, every US trading day (walls: the hourly chains repriced at the "
        "anchor's 5-minute close):",
        "",
        *us_open.table(r.windows),
        "",
        "The reversal without the touch candle's yardstick (the US open's candles are larger, so "
        "1 R there is a larger move):",
        "",
        *us_open.move_table(r.windows),
        "",
        "The ranges reached, by side and rank:",
        "",
        *us_open.which_table(r.windows),
        "",
        "The flow at the touch (the perpetual's days only):",
        "",
        *us_open.flow_table(r.windows),
        "",
        "Every US-open touch (times in BRT):",
        "",
        *us_open.us_open_cases(r.windows),
        "",
        "The replay's trades by their first fill, the first 15 minutes after the NYSE open "
        "against the rest:",
        "",
        *split,
        "",
        "U1 trading only the US open's 15 minutes (no new trade outside), or never in them:",
        "",
        *win,
    ]
    sidecar: dict[str, Any] = {
        "first": ps.FIRST.isoformat(),
        "split": ps.OOS_FROM.isoformat(),
        "last": ps.LAST.isoformat(),
        "variants_tried": len(r.grid),
        "explored": {h.config.name: changed_bp(h.ins) for h in r.explored},
        "explored_second_look": {
            h.config.name: _summary(h) for h in r.explored if h.oos is not None
        },
        "chosen": r.chosen.config.name,
        "chosen_in_sample_bp": pick,
        "grid_in_sample": {h.config.name: changed_bp(h.ins) for h in r.grid},
        "u1_in_sample": changed_bp(r.u1.ins),
        "u1": _summary(r.u1),
        "chosen_run": _summary(r.chosen),
        "bot": _summary(r.bot),
        "only_us_open": _summary(r.only),
        "skip_us_open": _summary(r.skip),
        "event_study": us_open.sidecar(r.windows),
    }
    return "\n".join(lines), sidecar


def _summary(h: Halves) -> dict[str, Any]:
    def one(ts: Sequence[ReplayTrade]) -> dict[str, Any] | None:
        s = ps.stats(ts)
        return None if s is None else {"n": s.n, "bp": s.bp, "bp_ci": list(s.bp_ci)}

    return {
        "in_sample": one(h.ins),
        "out_of_sample": None if h.oos is None else one(h.oos),
    }


def run(store: ResearchStore, report: Path | None) -> int:
    try:
        check_load(LOAD)
        inputs = ps.load(store, ps.FIRST, ps.LAST)
        if not inputs.chains:
            print("no option chains: run `adl-history import` first")
            return 1
        results = study(inputs, runner(inputs))
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render(results)
    print(text)
    if report is not None:
        _write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def _write_block(report: Path, text: str) -> None:
    start, end = MARKS
    doc = report.read_text() if report.exists() else ""
    if start not in doc:
        doc = f"{doc.rstrip()}\n\n{start}\n{end}\n".lstrip()
    head, rest = doc.split(start, 1)
    tail = rest.split(end, 1)[1]
    write_text(report, f"{head}{start}\n{text}\n{end}{tail}")
