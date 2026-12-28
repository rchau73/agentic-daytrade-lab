"""`adl-analyst` (#180): the analyst's report, now or on its schedule.

    adl-analyst run --period day [--date 2026-12-19]  # one report (default: yesterday, UTC)
    adl-analyst --no-llm run --period week            # the 7 days to yesterday, statistics only
    adl-analyst schedule                              # the loop the compose service runs

The schedule runs only at night, 01:00-06:00 BRT (04:00-09:00 UTC), when the market is quiet and
a local model may load the machine: each night the day's report for the UTC day before, and on
Saturday's night also the week's (the 7 days ending Friday). A report already written is not
written again; `run` always writes (it replaces the report).

Roots, as the other commands: `--root` (the books; default `ADL_DATA_ROOT`, else `data`),
`--journal-root` (the bot's journal; `ADL_JOURNAL_ROOT`, else the root), `--reports-root` (where
`reports/analyst/` goes; `ADL_REPORTS_ROOT`, else the root) and `--studies` (the studies' JSON
summaries; `ADL_RESEARCH_DIR`, else `docs/research`).

The owner's cases (#203, "I'd take this" on the monitor) are read from `--cases` (`cases.json`;
`ADL_CASES_DIR`, else `<root>/cases`), read only, and studied against the research store
(`--research-store`; `ADL_RESEARCH_STORE`, else `research-data`): each report carries them
(`case_study.py`). No cases: the report has none.

Each report also has the period's takeovers (PRD E9, `takeovers.py`): per taken-over bot trade,
the owner's path beside the bot's own (its shadow from the takeover on), grouped by reason and
setup; none in the period, no section.

The week's report also has "BTC and markets" (#217): the regime and the flags of the week, from
the summary `adl-research markets` keeps in the same research store (`cross_asset/`), read only,
and the halving-cycle label (#232: the phase, the halving clock, the ETF era) from `cycle/`.

The model is the light tier (ADR 0004: Ollama first, local and free, then Groq with a key), read
from the usual settings. No model reachable: the report is the statistics only.
"""

import argparse
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.analyst import case_study
from agentic_daytrade_lab.analyst.narrative import statistics_only, write_narrative
from agentic_daytrade_lab.analyst.report import (
    REPORTS_ROOT_ENV,
    ReportStore,
    build_report,
    report_id,
)
from agentic_daytrade_lab.analyst.stats import period_days, statistics
from agentic_daytrade_lab.analyst.takeovers import read_takeovers
from agentic_daytrade_lab.bot.journal import default_roots
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.case_store import CASES_DIR_ENV, CaseStore
from agentic_daytrade_lab.monitor.schema import (
    AnalystCases,
    AnalystMarkets,
    AnalystNarrative,
    AnalystPeriod,
    AnalystReport,
)
from agentic_daytrade_lab.research.cross_asset import CrossAssetStore, week_section
from agentic_daytrade_lab.research.cycle_label import week_line

log = logging.getLogger(__name__)

RESEARCH_DIR_ENV = "ADL_RESEARCH_DIR"
RESEARCH_STORE_ENV = "ADL_RESEARCH_STORE"
BRT = timedelta(hours=-3)
"""Brasília time, UTC-3 all year (no summer time since 2019)."""
NIGHT_START_HOUR, NIGHT_END_HOUR = 1, 6
"""The window in BRT hours: [01:00, 06:00)."""
SATURDAY = 5
CHECK_EVERY_S = 300.0


@dataclass(frozen=True)
class Roots:
    data: Path
    journal: Path
    reports: Path
    studies: Path
    cases: Path | None = None
    """The cases journal's folder (#203); None: no cases studied."""
    research: Path = Path("research-data")
    """The research store the cases are matched against."""


def run_report(
    period: AnalystPeriod,
    day: date,
    roots: Roots,
    asset: str,
    now: datetime,
    narrate: Callable[..., AnalystNarrative] | None,
) -> AnalystReport:
    """Compute, narrate (unless `narrate` is None), check and write one report."""
    stats = statistics(
        asset, period, day, roots.journal, BooksStore(roots.data), studies_dir=roots.studies
    )
    narrative = narrate(stats) if narrate is not None else statistics_only("no model asked")
    report = build_report(
        stats,
        narrative,
        now,
        cases=study_cases(roots, asset),
        markets=markets(period, day, roots, now),
        takeovers=read_takeovers(
            roots.journal, asset, *period_days(period, day), BooksStore(roots.data)
        ),
    )
    json_path, md_path = ReportStore(roots.reports).write(report)
    log.info("analyst: wrote %s and %s (check %s)", json_path, md_path, narrative.check)
    return report


def markets(period: AnalystPeriod, day: date, roots: Roots, now: datetime) -> AnalystMarkets | None:
    """The week's "BTC and markets" (#217); None in a day's report."""
    if period != "week":
        return None
    section = week_section(CrossAssetStore(roots.research), day - timedelta(days=6), day, now)
    return section.model_copy(update={"cycle": week_line(roots.research, day)})


def study_cases(roots: Roots, asset: str) -> AnalystCases | None:
    """The owner's cases studied (#203), or None when there is no cases journal or no case.
    An unreadable journal is said in the report, never fatal."""
    if roots.cases is None:
        return None
    try:
        cases = CaseStore(roots.cases).read()
    except ValueError as error:
        log.warning("analyst: %s", error)
        return AnalystCases(
            method=case_study.METHOD,
            pools=[],
            min_cases=case_study.MIN_CASES,
            studies=[],
            hypotheses=[],
            missing=[str(error)],
        )
    if not cases:
        return None
    where = case_study.Roots(data=roots.data, journal=roots.journal, research=roots.research)
    return case_study.study_cases(cases, where, asset)


def llm_narrator(settings: Settings) -> Callable[..., AnalystNarrative]:
    """The light tier's narrator; without a configured provider, statistics only."""
    from agentic_daytrade_lab.llm import build_tier, is_configured

    providers = [p for p in settings.light_providers if is_configured(p, settings)]
    names = {
        "ollama": settings.ollama_model,
        "groq": settings.groq_model,
        "gemini": settings.gemini_model,
    }
    name = ", ".join(f"{p} {names[p]}" for p in providers) or None
    try:
        model = build_tier(settings.light_providers, settings)
    except (ValueError, ImportError) as error:
        reason = f"no model configured ({error})"
        return lambda stats: statistics_only(reason)
    return lambda stats: write_narrative(stats, model, name)


def due(now: datetime, store: ReportStore) -> list[tuple[AnalystPeriod, date]]:
    """The reports to write now: none outside the night window; in it, yesterday's (UTC) day
    report, and on Saturday's night (BRT) the week's, each unless it is written already."""
    local = now.astimezone(UTC) + BRT
    if not NIGHT_START_HOUR <= local.hour < NIGHT_END_HOUR:
        return []
    yesterday = now.astimezone(UTC).date() - timedelta(days=1)
    out: list[tuple[AnalystPeriod, date]] = []
    if not store.exists(report_id("day", yesterday)):
        out.append(("day", yesterday))
    if local.weekday() == SATURDAY and not store.exists(report_id("week", yesterday)):
        out.append(("week", yesterday))
    return out


def main(argv: list[str] | None = None) -> int:
    data_default, journal_default = default_roots()
    parser = argparse.ArgumentParser(
        prog="adl-analyst", description="The AI analyst's report on live and shadow trades."
    )
    parser.add_argument("--root", default=data_default, help="the books (recorders' data)")
    parser.add_argument("--journal-root", default=journal_default, help="default: --root")
    parser.add_argument("--reports-root", default=os.environ.get(REPORTS_ROOT_ENV) or None,
                        help="where reports/analyst/ is written; default: --root")  # fmt: skip
    parser.add_argument(
        "--studies",
        default=os.environ.get(RESEARCH_DIR_ENV) or "docs/research",
        help="the studies' JSON summaries",
    )
    parser.add_argument(
        "--cases",
        default=os.environ.get(CASES_DIR_ENV) or None,
        help="the owner's cases journal folder (cases.json, #203); default: --root/cases",
    )
    parser.add_argument(
        "--research-store",
        default=os.environ.get(RESEARCH_STORE_ENV) or "research-data",
        help="the research store the cases are matched against",
    )
    parser.add_argument("--no-llm", action="store_true", help="statistics only, no model call")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="write one report now")
    run.add_argument("--period", choices=("day", "week"), default="day")
    run.add_argument("--date", type=date.fromisoformat, default=None,
                     help="the period's last UTC day (default: yesterday)")  # fmt: skip
    commands.add_parser("schedule", help="write the reports each night (01:00-06:00 BRT)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    data = Path(args.root)
    roots = Roots(
        data=data,
        journal=Path(args.journal_root) if args.journal_root else data,
        reports=Path(args.reports_root) if args.reports_root else data,
        studies=Path(args.studies),
        cases=Path(args.cases) if args.cases else data / "cases",
        research=Path(args.research_store),
    )
    settings = Settings()
    narrate = None if args.no_llm else llm_narrator(settings)
    if args.command == "run":
        now = datetime.now(UTC)
        day = args.date or now.date() - timedelta(days=1)
        report = run_report(args.period, day, roots, settings.asset, now, narrate)
        print(f"{report.id}: narrative check {report.narrative.check}")
        return 0
    store = ReportStore(roots.reports)
    try:
        while True:
            now = datetime.now(UTC)
            for period, day in due(now, store):
                try:
                    run_report(period, day, roots, settings.asset, now, narrate)
                except Exception:  # one bad night must not stop the next
                    log.exception("analyst: the %s report of %s failed", period, day)
            time.sleep(CHECK_EVERY_S)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
