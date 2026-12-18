"""`adl-poll`: triage the new issues and post the orchestrator's comment on each.

One pass lists the issues opened since the last poll, runs the graph on each and comments.
The last poll time lives in `.adl/poll.json` so a restart neither repeats nor skips issues.
"""

import argparse
import json
import logging
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import build_models
from agentic_daytrade_lab.orchestrator.board import REPO, Shell, run
from agentic_daytrade_lab.orchestrator.cli import SERDE
from agentic_daytrade_lab.orchestrator.comment import comment_for
from agentic_daytrade_lab.orchestrator.github import event_from_issue
from agentic_daytrade_lab.orchestrator.github_reader import opened_since, view
from agentic_daytrade_lab.orchestrator.graph import build_graph

log = logging.getLogger(__name__)

NEEDS_HUMAN = "needs-human"
FIRST_RUN_LOOKBACK = timedelta(hours=1)
INTERVAL_SECONDS = 5 * 60


def read_last_poll(path: Path, now: datetime) -> datetime:
    """When the last pass started; on the first run, one hour before `now`."""
    if not path.exists():
        return now - FIRST_RUN_LOOKBACK
    return datetime.fromisoformat(json.loads(path.read_text())["last_poll"])


def write_last_poll(path: Path, when: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last_poll": when.isoformat()}))


def poll_once(graph: Any, shell: Shell, state_file: Path, now: datetime, repo: str = REPO) -> int:
    """One pass: returns how many issues were commented.

    One failing issue is logged and skipped so the others still run. The poll time moves to
    `now` (taken before listing) so an issue opened during the pass is seen by the next one.
    """
    since = read_last_poll(state_file, now)
    done = 0
    for number in opened_since(shell, repo, since):
        try:
            handle_issue(graph, shell, repo, number)
            done += 1
        except Exception:
            log.exception("issue #%s failed; skipped", number)
    write_last_poll(state_file, now)
    return done


def handle_issue(graph: Any, shell: Shell, repo: str, number: int) -> None:
    """Triage one issue: run the graph, comment, and label it when a person must decide."""
    event = event_from_issue(view(shell, repo, number), repo)
    config: RunnableConfig = {"configurable": {"thread_id": f"issue-{number}"}}
    result = graph.invoke({"event": event}, config)
    shell(["gh", "issue", "comment", str(number), "--repo", repo, "--body", comment_for(result)])
    if result.get("__interrupt__"):
        shell(["gh", "issue", "edit", str(number), "--repo", repo, "--add-label", NEEDS_HUMAN])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one pass and exit")
    parser.add_argument("--db", type=Path, default=Path(".adl/checkpoints.sqlite"))
    parser.add_argument("--state", type=Path, default=Path(".adl/poll.json"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    settings = Settings()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.db, check_same_thread=False) as conn:
        saver = SqliteSaver(conn, serde=SERDE)
        graph = build_graph(
            build_models(settings), max_attempts=settings.max_attempts, checkpointer=saver
        )
        while True:
            count = poll_once(graph, run, args.state, datetime.now(UTC))
            log.info("poll: %d issue(s) commented", count)
            if args.once:
                return
            time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
