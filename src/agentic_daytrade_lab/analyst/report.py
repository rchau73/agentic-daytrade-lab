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
from datetime import date, datetime
from pathlib import Path

from pydantic import ValidationError

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.monitor.schema import (
    AnalystGroup,
    AnalystNarrative,
    AnalystPeriod,
    AnalystReport,
    AnalystReportList,
    AnalystReportSummary,
    AnalystStatistics,
    AnalystTables,
)

REPORTS_ROOT_ENV = "ADL_REPORTS_ROOT"
REPORT_ID = re.compile(r"^(\d{4}-\d{2}-\d{2})(-week)?$")
PROPOSAL_NOTE = "proposal — needs the owner's approval"


def report_id(period: AnalystPeriod, day: date) -> str:
    return day.isoformat() if period == "day" else f"{day.isoformat()}-week"


def build_report(
    statistics: AnalystStatistics, narrative: AnalystNarrative, now: datetime
) -> AnalystReport:
    day = date.fromisoformat(statistics.last_day)
    return AnalystReport(
        id=report_id(statistics.period, day),
        period=statistics.period,
        day=statistics.last_day,
        generated_at=now,
        statistics=statistics,
        narrative=narrative,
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
        f"{_cell(books.live_pnl_btc)} BTC ({_cell(books.live_pnl_b_pct)} % of B). "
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
            f"{t.day_type}): {_cell(t.pnl_btc)} BTC, {_cell(t.r)} R, exit {t.exit}"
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
    if stats.missing:
        out += ["", "## Missing", "", *_bullets(stats.missing)]
    return "\n".join(out).rstrip() + "\n"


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
