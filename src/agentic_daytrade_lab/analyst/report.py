"""The report (#180): `<reports root>/reports/analyst/<id>.json` and `<id>.md`.

`<id>` is the period's last UTC day, `2026-12-19` for a day's report and `2026-12-19-week` for
the 7 days ending that day. The JSON is the whole report (`AnalystReport`: the statistics and
the narrative with its check), what the monitor's Research page reads; the Markdown is the same
for people. A narrative that failed its number check is not printed: the report is then the
statistics only, and says why.

`ReportStore` is the one place that knows the layout; it writes only inside its folder (a
temporary file, then a rename: `data.atomic`, so a reader never sees half a report).
"""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.monitor.schema import (
    AnalystCases,
    AnalystGroup,
    AnalystMarkets,
    AnalystNarrative,
    AnalystPeriod,
    AnalystReport,
    AnalystReportList,
    AnalystReportSummary,
    AnalystStatistics,
    AnalystTables,
    AnalystTakeover,
    AnalystTakeoverGroup,
    AnalystTakeovers,
    CaseResult,
    CaseStudy,
)

REPORTS_ROOT_ENV = "ADL_REPORTS_ROOT"
REPORT_ID = re.compile(r"^(\d{4}-\d{2}-\d{2})(-week)?$")
BRT = timedelta(hours=-3)
"""Brasília time, UTC-3 all year: times written for the owner."""
PROPOSAL_NOTE = "proposal — needs the owner's approval"


def report_id(period: AnalystPeriod, day: date) -> str:
    return day.isoformat() if period == "day" else f"{day.isoformat()}-week"


def build_report(
    statistics: AnalystStatistics,
    narrative: AnalystNarrative,
    now: datetime,
    cases: AnalystCases | None = None,
    markets: AnalystMarkets | None = None,
    takeovers: AnalystTakeovers | None = None,
) -> AnalystReport:
    day = date.fromisoformat(statistics.last_day)
    return AnalystReport(
        id=report_id(statistics.period, day),
        period=statistics.period,
        day=statistics.last_day,
        generated_at=now,
        statistics=statistics,
        narrative=narrative,
        cases=cases,
        markets=markets,
        takeovers=takeovers,
    )


class ReportStore:
    """`<root>/reports/analyst/`: the analyst writes here, the monitor reads (read only)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def directory(self) -> Path:
        return self.root / "reports" / "analyst"

    def exists(self, report: str) -> bool:
        return (self.directory() / f"{report}.json").exists()

    def write(self, report: AnalystReport) -> tuple[Path, Path]:
        directory = self.directory()
        directory.mkdir(parents=True, exist_ok=True)
        paths = directory / f"{report.id}.json", directory / f"{report.id}.md"
        write_text(paths[0], report.model_dump_json(indent=2) + "\n")
        write_text(paths[1], markdown(report))
        return paths

    def read(self, report: str) -> AnalystReport | None:
        """One report by id; None when there is none. An id that is not a report's is None too:
        never a path outside the folder."""
        if REPORT_ID.match(report) is None:
            return None
        path = self.directory() / f"{report}.json"
        if not path.is_file():
            return None
        return AnalystReport.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> AnalystReportList:
        directory = self.directory()
        if not directory.is_dir():
            return AnalystReportList(reports=[], found=False, unreadable=[])
        rows: list[AnalystReportSummary] = []
        unreadable: list[str] = []
        for path in directory.glob("*.json"):
            if REPORT_ID.match(path.stem) is None:
                continue
            try:
                report = AnalystReport.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, ValidationError):
                unreadable.append(path.name)
                continue
            rows.append(summary(report))
        rows.sort(key=lambda r: (r.day, r.period == "week"), reverse=True)
        return AnalystReportList(reports=rows, found=True, unreadable=sorted(unreadable))


def summary(report: AnalystReport) -> AnalystReportSummary:
    stats = report.statistics
    return AnalystReportSummary(
        id=report.id,
        period=report.period,
        day=report.day,
        generated_at=report.generated_at,
        check=report.narrative.check,
        live_trades=stats.live.all.count,
        shadow_trades=stats.shadow.all.count,
        live_expectancy_r=stats.live.all.expectancy_r,
        shadow_expectancy_r=stats.shadow.all.expectancy_r,
        proposals=len(report.narrative.proposals),
        cases=len(report.cases.studies) if report.cases else 0,
    )


# --- the Markdown ---------------------------------------------------------------------------------

COLUMNS = (
    ("Trades", "count"),
    ("Win %", "win_rate_pct"),
    ("Exp. R", "expectancy_r"),
    ("Exp. BTC", "expectancy_btc"),
    ("Exp. % B", "expectancy_b_pct"),
    ("Total BTC", "total_btc"),
    ("Avg win R", "avg_win_r"),
    ("Avg loss R", "avg_loss_r"),
    ("MAE R", "mae_r"),
    ("MFE R", "mfe_r"),
    ("Stops BTC", "stops_btc"),
    ("Runners BTC", "runners_btc"),
    ("Fees BTC", "fees_btc"),
)


def markdown(report: AnalystReport) -> str:
    stats = report.statistics
    narrative = report.narrative
    span = (
        stats.first_day
        if stats.first_day == stats.last_day
        else f"{stats.first_day} to {stats.last_day}"
    )
    out = [
        f"# Analyst report, {report.period}: {span} ({stats.asset})",
        "",
        f"Generated {report.generated_at:%Y-%m-%d %H:%M} UTC. Statistics computed in code from the "
        "journal, the books and the studies; the analyst changes nothing in the bot.",
        "",
        f"**Narrative check: {_check_words(narrative)}**",
        "",
    ]
    if narrative.check == "passed":
        out += ["## What worked", "", *_bullets(narrative.worked), ""]
        out += ["## What failed", "", *_bullets(narrative.failed), ""]
        out += ["## Proposals", ""]
        if not narrative.proposals:
            out += ["None.", ""]
        for p in narrative.proposals:
            out += [
                f"- **{p.parameter}** ({PROPOSAL_NOTE}): {p.change}",
                f"  - Evidence: {p.evidence}",
            ]
        out.append("")
    for tables in (stats.live, stats.shadow):
        out += _tables(tables)
    out += ["## Against the previous period", "",
            f"{stats.previous_first_day} to {stats.previous_last_day}.", "",
            "| Source | Figure | Now | Before | Change |", "|---|---|---|---|---|"]  # fmt: skip
    for c in stats.changes:
        out.append(
            f"| {c.source} | {c.metric} | {_cell(c.current)} | {_cell(c.previous)} "
            f"| {_cell(c.change)} |"
        )
    books = stats.books
    out += [
        "",
        "## The books",
        "",
        f"Days with a book: {books.days}; mean B {_cell(books.b_btc)} BTC; live result "
        f"{_cell(books.live_pnl_btc)} BTC ({_cell(books.live_pnl_b_pct)} % of B), net of "
        f"{_cell(books.live_fees_btc)} BTC fees. "
        "Shadow trades never count in the books.",
        "",
        "## Trades",
        "",
    ]
    if not stats.trades:
        out += ["No closed trade in the period.", ""]
    for t in stats.trades:
        out.append(
            f"- **{t.source} {t.trade_id}** ({t.setup}, {t.side}, {t.session}, {t.regime}, "
            f"{t.day_type}): {_cell(t.pnl_btc)} BTC net (fees {_cell(t.fees_btc)} BTC), "
            f"{_cell(t.r)} R, exit {t.exit}"
        )
        out += [f"  - `{line}`" for line in t.lines]
    out += ["", "## Studies", ""]
    if not stats.studies:
        out += ["No study summary (`docs/research/<name>.json`) found.", ""]
    for s in stats.studies:
        out.append(f"- **{s.title}** ({s.status}{f', {s.updated}' if s.updated else ''}): "
                   f"{s.summary or ''} [{s.doc}]")  # fmt: skip
        for f in s.findings:
            interval = f" [{_cell(f.low)}, {_cell(f.high)}]" if f.low is not None else ""
            n = f", n = {f.n}" if f.n is not None else ""
            out.append(f"  - {f.name}: {_cell(f.value)} {f.unit or ''}{interval}{n}")
    if report.markets is not None:
        out += ["", *_markets(report.markets)]
    if report.cases is not None:
        out += ["", *_cases(report.cases)]
    if report.takeovers is not None:
        out += ["", *_takeovers(report.takeovers)]
    if stats.missing:
        out += ["", "## Missing", "", *_bullets(stats.missing)]
    return "\n".join(out).rstrip() + "\n"


def _markets(m: AnalystMarkets) -> list[str]:
    """BTC and traditional markets (#217): the cycle label (#232), the regime now, the week's
    flags and large moves."""
    out = ["## BTC and markets", ""]
    if m.cycle:
        out += [m.cycle, ""]
    if m.as_of is None:
        return [*out, *_bullets(m.missing), ""]
    since = f" since {m.regime_since}" if m.regime_since else ""
    out += [
        f"As of the US close of {m.as_of}{' (stale)' if m.stale else ''}: regime **{m.regime}**"
        f"{since}; BTC's correlation with the Nasdaq-100 {_signed(m.corr_30)} (30 d), "
        f"{_signed(m.corr_90)} (90 d); beta {_signed(m.beta_90)} (90 d).",
        "",
        "| Market | 30 d | 90 d | As of | Source |",
        "|---|---|---|---|---|",
    ]
    for s in m.series:
        out.append(f"| {s.label} | {_signed(s.corr_30)} | {_signed(s.corr_90)} | {s.day or '-'} "
                   f"| {s.source} |")  # fmt: skip
    out += ["", "Flags in the week:" if m.flags else "No regime flag in the week."]
    out += [f"- {f.day} ({f.kind}): {f.text}" for f in m.flags]
    if m.big_moves:
        out += ["", "Nasdaq-100 moves over 2 % in the week:"]
        out += [f"- {b.day}: Nasdaq-100 {_signed(b.nasdaq_pct, 1)} %, BTC {_signed(b.btc_pct, 1)} %"
                for b in m.big_moves]  # fmt: skip
    if m.missing:
        out += ["", *_bullets(m.missing)]
    return [*out, ""]


def _signed(value: float | None, digits: int = 2) -> str:
    return "-" if value is None else f"{value:+.{digits}f}"


def _cases(cases: AnalystCases) -> list[str]:
    """The owner's cases (#203): each one's features, its similar moments and its plan's
    replayed results, with their counts; then the shadow hypotheses."""
    out = ['## My cases ("I\'d take this")', "", cases.method, ""]
    out += [f"History: {'; '.join(cases.pools) or 'none'}.", ""]
    for study in cases.studies:
        out += _case(study)
    out += ["### Shadow hypotheses", ""]
    if not cases.hypotheses:
        out += [f"None: no pattern is shared by {cases.min_cases} cases yet.", ""]
    for h in cases.hypotheses:
        out += [
            f"- **{h.pattern}** ({PROPOSAL_NOTE}): {h.proposal}",
            f"  - Cases: {', '.join(h.cases)}; {_result_words(h.result)}",
        ]
    if cases.missing:
        out += ["", *_bullets(cases.missing)]
    return [*out, ""]


TAKEOVER_HEAD = (
    "| | Takeovers | Compared | Owner better | Bot better | Owner BTC | Bot BTC "
    "| Owner - bot BTC | % of B |"
)


def _takeovers(t: AnalystTakeovers) -> list[str]:
    """The owner's takeovers (PRD E9): each one's two paths, the groups, the shadow hypotheses."""
    out = ["## Takeovers: the owner's path and the bot's", "", t.method, ""]
    for c in t.cases:
        out += _takeover(c)
    for title, groups in (("By reason", t.by_reason), ("By setup", t.by_setup)):
        out += [f"### {title}", "", TAKEOVER_HEAD, "|---|---|---|---|---|---|---|---|---|"]
        out += [_group_row(g) for g in groups]
        out.append("")
    out += ["### Shadow hypotheses", ""]
    if not t.proposals:
        out += [
            f"None: no reason and setup has {t.min_cases} compared takeovers the owner won.",
            "",
        ]
    out += [f"- ({PROPOSAL_NOTE}) {p}" for p in t.proposals]
    if t.missing:
        out += ["", *_bullets(t.missing)]
    return [*out, ""]


def _takeover(c: AnalystTakeover) -> list[str]:
    brt = c.taken_over_at + BRT
    price = "an unknown price" if c.takeover_price is None else f"{c.takeover_price:,.1f}"
    note = f" · {c.note}" if c.note else ""
    out = [
        f"- **Trade {c.trade_id}** ({c.setup}, {c.side}) taken over {brt:%Y-%m-%d %H:%M} BRT at "
        f"{price}: {c.reason}{note}",
        f"  - Owner: {_cell(c.owner_pnl_btc)} BTC ({_cell(c.owner_pnl_b_pct)} % of B), MAE "
        f"{_cell(c.owner_mae_pts)} pts, at risk {_cell(c.owner_risk_btc)} BTC, "
        f"{_minutes(c.owner_duration_s)}",
        f"  - Bot path: {_cell(c.bot_pnl_btc)} BTC ({_cell(c.bot_pnl_b_pct)} % of B), MAE "
        f"{_cell(c.bot_mae_pts)} pts, at risk {_cell(c.bot_risk_btc)} BTC, "
        f"{_minutes(c.bot_duration_s)}",
        f"  - Owner - bot: {_cell(c.difference_btc)} BTC; better: {c.better or '-'}",
    ]
    out += [f"  - {m}" for m in c.missing]
    return out


def _group_row(g: AnalystTakeoverGroup) -> str:
    return (
        f"| {g.key} | {g.count} | {g.compared} | {g.owner_better} | {g.bot_better} "
        f"| {_cell(g.owner_pnl_btc)} | {_cell(g.bot_pnl_btc)} | {_cell(g.difference_btc)} "
        f"| {_cell(g.difference_b_pct)} |"
    )


def _minutes(seconds: float | None) -> str:
    return "not ended" if seconds is None else f"{seconds / 60:.0f} min"


def _case(study: CaseStudy) -> list[str]:
    case = study.case
    out = [
        f"### {case.id}: {case.side} on the {case.tf} candle of "
        f"{case.candle:%Y-%m-%d %H:%M:%S} UTC",
        "",
    ]
    if case.note:
        out += [f"> {case.note}", ""]
    f = study.features
    if f is not None:
        sweep = (
            f"a sweep of {f.sweep_kind} ({_cell(f.sweep_level)}) by {_cell(f.sweep_depth_bp)} bp, "
            f"{f.reclaim_bars} bars ago"
            if f.sweep_kind
            else "no sweep"
        )
        out += [
            f"Features at {f.moment:%H:%M:%S} UTC ({f.source}): price {_cell(f.price)}, "
            f"{_cell(f.from_open_pct)} % from the open ({_cell(f.from_open_sigma)} sigma; "
            f"beyond 1 sigma: {f.beyond_1sigma or '-'}); {sweep}; buy share "
            f"{_cell(f.buy_share_pct)} %, delta {_cell(f.delta_btc)} BTC over 5 min, the candle "
            f"{_cell(f.candle_delta_btc)} BTC; volume x{_cell(f.volume_ratio)}; trend {f.trend} "
            f"(EMA 9 {_cell(f.ema9)}, SMA 20 {_cell(f.sma20)}, VWAP {_cell(f.vwap)}); "
            f"{f.session}; gamma {f.regime or 'unknown'}; walls {_cell(f.wall_below)} below, "
            f"{_cell(f.wall_above)} above; DOM: {f.dom or 'not recorded'}; the bot: {f.bot}.",
            "",
        ]
    if study.pattern:
        out += [f"Pattern: {study.pattern}.", ""]
    plan = study.plan
    if plan is not None:
        notes = f" ({'; '.join(plan.notes)})" if plan.notes else ""
        out += [
            f"Plan replayed: {plan.side} from {_cell(plan.entry)}, stop {_cell(plan.stop_bp)} bp, "
            f"target {_cell(plan.target_r)} R{notes}.",
            "",
        ]
    out += [f"Similar moments: {len(study.moments)} (of {study.candidates} candidates).", ""]
    if study.results:
        out += ["| Sample | n | Wins | Win % | Exp. R | Gross R | Fees R | Total R |",
                "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for r in study.results:
            out.append(
                f"| {r.key} | {r.count} | {r.wins} | {_cell(r.win_rate_pct)} "
                f"| {_cell(r.expectancy_r)} | {_cell(r.gross_r)} | {_cell(r.fees_r)} "
                f"| {_cell(r.total_r)} |"
            )
        out.append("")
    if study.moments:
        out += ["| Moment (UTC) | Source | Distance | From open % | Sigma | Sweep bp | Session "
                "| Trend | R | Exit |", "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for m in study.moments:
            out.append(
                f"| {m.time:%Y-%m-%d %H:%M:%S} | {m.source} | {_cell(m.distance)} "
                f"| {_cell(m.from_open_pct)} | {_cell(m.from_open_sigma)} "
                f"| {_cell(m.sweep_depth_bp)} | {m.session} | {m.trend} | {_cell(m.r)} "
                f"| {m.exit or '-'} |"
            )
        out.append("")
    if study.missing:
        out += [*_bullets(study.missing), ""]
    return out


def _result_words(r: CaseResult) -> str:
    return (
        f"n = {r.count}, win {_cell(r.win_rate_pct)} %, expectancy {_cell(r.expectancy_r)} R "
        f"(gross {_cell(r.gross_r)} R, fees {_cell(r.fees_r)} R)"
    )


def _check_words(narrative: AnalystNarrative) -> str:
    if narrative.check == "passed":
        return f"passed (every number is in the statistics; model {narrative.model})"
    if narrative.check == "failed":
        return f"FAILED, statistics only ({narrative.reason})"
    return f"no narrative, statistics only ({narrative.reason})"


def _tables(tables: AnalystTables) -> list[str]:
    title = "Live trades" if tables.source == "live" else "Shadow trades (hypothetical, no orders)"
    out = [f"## {title}", ""]
    if tables.all.count == 0:
        return [*out, "None in the period.", ""]
    rows: list[tuple[str, list[AnalystGroup]]] = [
        ("All", [tables.all]),
        ("Setup", tables.by_setup),
        ("Session (UTC)", tables.by_session),
        ("Gamma regime", tables.by_regime),
        ("Day", tables.by_day_type),
    ]
    head = "| By | Key | " + " | ".join(name for name, _ in COLUMNS) + " |"
    out += [head, "|" + "---|" * (len(COLUMNS) + 2)]
    for name, groups in rows:
        for g in groups:
            cells = " | ".join(_cell(getattr(g, field)) for _, field in COLUMNS)
            out.append(f"| {name} | {g.key} | {cells} |")
    return [*out, ""]


def _bullets(items: list[str]) -> list[str]:
    return [f"- {item}" for item in items] if items else ["None."]


def _cell(value: float | int | None) -> str:
    if value is None:
        return "-"
    if isinstance(value, int):
        return str(value)
    return f"{value:.8f}".rstrip("0").rstrip(".") if value != 0 else "0"
