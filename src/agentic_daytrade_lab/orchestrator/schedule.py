"""`adl-schedule`: start the top Ready card when a slot is free, and the weekly token summary.

    adl-schedule once [--dry-run]   # one pass: at most one card started (cron, every 30 minutes)
    adl-schedule summary [--days 7] # Markdown for the weekly comment on epic #7 (printed only)

GitHub events (`adl-poll`, #14) are the main trigger; the scheduler is the safety net that
keeps the slots busy. One pass starts nothing when:
- the free agents already hold `ADL_WIP_LIMIT` cards In progress (the board column is the lock);
- today's token budget is spent (`ADL_DAY_TOKEN_BUDGET`, UTC day);
- no Ready card is left for the free agents;
- the machine is busy (the owner, 2026-12-28: no load at the walls): the 5-minute load average
  is over `ADL_SCHEDULE_MAX_LOAD` (8), or `scripts/deploy.sh guard` says busy (the bot has a
  trade open, or the price is at a wall) or cannot answer. A card waits for the next pass.

A run it starts is niced (`os.nice(19)`), so Aider, the models and the checks it runs never
compete with the live bot.

Cron, every 30 minutes, from the clone (not installed by the repository; the owner adds it
with `crontab -e`, one line):

    */30 * * * * cd ~/dev/python/agentic-daytrade-lab &&
        .venv/bin/adl-schedule once >> .adl/schedule.log 2>&1
"""

import argparse
import logging
import os
import sqlite3
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import BoardPort, Card, busy, next_cards
from agentic_daytrade_lab.orchestrator.budget import Ledger, Meter, utc_day, utc_now
from agentic_daytrade_lab.orchestrator.comment import HEADER, ORCHESTRATOR_TAG

log = logging.getLogger(__name__)

EPIC = 7  # E7, the epic the weekly summary is written for
GUARD = ("scripts/deploy.sh", "guard")  # exit 0 quiet, 1 busy (a wall, a trade); run from the clone
GUARD_TIMEOUT_S = 60


def machine_busy(
    max_load: float,
    guard: Callable[[], tuple[int, str]],
    loadavg: Callable[[], tuple[float, float, float]] = os.getloadavg,
) -> str | None:
    """Why the machine is too busy to start a card, or None when it is quiet.

    The load is checked first (cheap), then the bot's guard. A guard that fails or answers
    anything but 0 or 1 counts as busy: the scheduler fails closed, never onto a live trade.
    """
    load = loadavg()[1]
    if load > max_load:
        return f"machine busy: load {load:.1f} over {max_load:g}"
    try:
        code, out = guard()
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("the guard could not run: %s", e)
        return f"machine busy: the guard could not run ({e})"
    if code == 0:
        return None
    first = out.strip().splitlines()[0] if out.strip() else ""
    if code == 1:
        return f"machine busy: {first or 'the guard says busy'}"
    return f"machine busy: the guard answered {code}" + (f" ({first})" if first else "")


def run_guard() -> tuple[int, str]:
    """`scripts/deploy.sh guard`, its exit code and output (stdout and stderr)."""
    done = subprocess.run(
        list(GUARD), capture_output=True, text=True, timeout=GUARD_TIMEOUT_S, check=False
    )
    return done.returncode, done.stdout + done.stderr


@dataclass(frozen=True)
class Decision:
    card: Card | None  # the card started, or None
    reason: str


def schedule_once(
    board: BoardPort,
    start: Callable[[Card], Any],
    wip_limit: int,
    day_tokens_left: int,
    busy_now: Callable[[], str | None] = lambda: None,
) -> Decision:
    """One pass: start the top Ready card if a slot is free, today's budget is not spent and the
    machine is quiet (`busy_now` returns None; `machine_busy` in the CLI).

    `start` builds the card (`Developer.build`), which moves it to In progress first.
    """
    cards = board.cards()
    held = busy(cards)
    if held >= wip_limit:
        return Decision(None, f"WIP limit: {held} of {wip_limit} cards In progress")
    if day_tokens_left <= 0:
        return Decision(None, "today's token budget is spent")
    picked = next_cards(cards, 1)
    if not picked:
        return Decision(None, "no Ready card for the free agents")
    why = busy_now()
    if why is not None:
        return Decision(None, why)
    card = picked[0]
    log.info("starting #%d (%d of %d slots busy)", card.number, held, wip_limit)
    start(card)
    return Decision(card, f"#{card.number}: {card.title}")


def weekly_summary(ledger: Ledger, last: date, days: int = 7, budget: int | None = None) -> str:
    """The token spend of the `days` UTC days ending `last`, as a Markdown comment."""
    first = last - timedelta(days=days - 1)
    rows = ledger.daily(first, last)
    stops = ledger.stops(first, last)
    lines = [
        f"{HEADER} — token spend, {first} to {last} (UTC)",
        "",
        "| Day | Provider | Tokens | Runs |",
        "|---|---|---:|---:|",
        *(f"| {d} | {p} | {t:,} | {r} |" for d, p, t, r in rows),
        "",
        f"Total: {sum(t for _, _, t, _ in rows):,} tokens"
        + (f" (daily budget {budget:,})" if budget is not None else "")
        + ".",
        f"Runs stopped by a budget: {len(stops)}.",
        *(f"- {at[:16]} `{run}`: {why}" for at, run, why in stops),
        "",
        ORCHESTRATOR_TAG,
    ]
    if not rows:
        lines[2:4] = ["No model call was recorded."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    once = sub.add_parser("once", help="start the top Ready card if a slot is free")
    once.add_argument("--dry-run", action="store_true", help="say what would start")
    summary = sub.add_parser("summary", help="print the weekly summary for epic #7")
    summary.add_argument("--days", type=int, default=7)
    parser.add_argument("--db", type=Path, default=Path(".adl/checkpoints.sqlite"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = Settings()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.db, check_same_thread=False) as conn:
        if args.command == "summary":
            print(
                weekly_summary(
                    Ledger(conn), utc_day(utc_now()), args.days, settings.day_token_budget
                )
            )
            print(f"\n(post it with: gh issue comment {EPIC} --body-file <this output>)")
            return
        run_once(settings, conn, dry_run=args.dry_run)


def run_once(settings: Settings, conn: sqlite3.Connection, dry_run: bool) -> None:
    from agentic_daytrade_lab.orchestrator.board import Board, run
    from agentic_daytrade_lab.orchestrator.cli import budget_of, open_graph
    from agentic_daytrade_lab.orchestrator.coding import premium_for
    from agentic_daytrade_lab.orchestrator.develop import DEFAULT_AIDER, Developer, setup_for

    board = Board()

    def busy_now() -> str | None:
        return machine_busy(settings.schedule_max_load, run_guard)

    if dry_run:
        left = Meter(Ledger(conn), budget_of(settings)).day_left()
        decision = schedule_once(board, lambda card: None, settings.wip_limit, left, busy_now)
        print(("would start " if decision.card else "dry run: ") + decision.reason)
        return
    why = busy_now()  # before the graph and the models load: a busy machine costs nothing
    if why is not None:
        print("nothing started: " + why)
        return
    os.nice(19)  # this process and every child (Aider, the models, the checks) yield to the bot
    graph, meter, trace = open_graph(settings, conn)
    premium = premium_for(settings, meter.ledger, run)
    developer = Developer(setup_for(settings, DEFAULT_AIDER), board, graph, run, premium)
    try:
        decision = schedule_once(
            board, developer.build, settings.wip_limit, meter.day_left(), busy_now
        )
    finally:
        trace.flush()
    print(("started " if decision.card else "nothing started: ") + decision.reason)


if __name__ == "__main__":
    main()
