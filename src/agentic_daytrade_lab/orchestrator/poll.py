"""`adl-poll`: triage the new issues and post the orchestrator's comment on each.

One pass lists the issues opened since the last poll, runs the graph on each and comments.
The last poll time lives in `.adl/poll.json` so a restart neither repeats nor skips issues.
An issue whose run failed is kept there too (`failed`) and retried, up to `MAX_ATTEMPTS`.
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
from langgraph.types import Command

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import build_models
from agentic_daytrade_lab.orchestrator.board import REPO, Shell, run
from agentic_daytrade_lab.orchestrator.cli import SERDE
from agentic_daytrade_lab.orchestrator.comment import HEADER, comment_for
from agentic_daytrade_lab.orchestrator.github import event_from_issue
from agentic_daytrade_lab.orchestrator.github_reader import opened_since, view, with_label
from agentic_daytrade_lab.orchestrator.graph import build_graph

log = logging.getLogger(__name__)

NEEDS_HUMAN = "needs-human"
FIRST_RUN_LOOKBACK = timedelta(hours=1)
# Agents post with the owner's account, so a comment of the owner is an answer only when no
# agent wrote it: the orchestrator's start with 🤖 (comment.HEADER), the PM's with 🧭 and
# carry an `<!-- agent:... -->` mark.
AGENT_MARKS = ("🤖", "🧭")
AGENT_TAG = "<!-- agent:"
INTERVAL_SECONDS = 5 * 60
MAX_ATTEMPTS = 3
GIVE_UP_TAG = "<!-- agent:orchestrator -->"


def read_last_poll(path: Path, now: datetime) -> datetime:
    """When the last pass started; on the first run, one hour before `now`."""
    if not path.exists():
        return now - FIRST_RUN_LOOKBACK
    return datetime.fromisoformat(json.loads(path.read_text())["last_poll"])


def read_failed(path: Path) -> dict[int, int]:
    """Issue number -> failed attempts so far; empty on the first run or for an older file."""
    if not path.exists():
        return {}
    failed = json.loads(path.read_text()).get("failed") or {}
    return {int(number): int(attempts) for number, attempts in failed.items()}


def write_state(path: Path, when: datetime, failed: dict[int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state = {"last_poll": when.isoformat(), "failed": {str(n): a for n, a in failed.items()}}
    path.write_text(json.dumps(state))


def give_up_comment(error: Exception) -> str:
    """The one comment posted when an issue failed `MAX_ATTEMPTS` times.

    It starts with the agent mark and carries an agent tag, so `owner_reply` never reads it as
    the owner's answer even though it is posted with the owner's account.

    Only the error's type is posted, never its message: the repository is public, and an LLM
    client's error can carry a request URL with an API key in it (Gemini sends `?key=`). The
    full error is in the poller's log.
    """
    return (
        f"{HEADER} could not triage this issue after {MAX_ATTEMPTS} attempts "
        f"({type(error).__name__}; the details are in the poller's log)."
        f"\n\n{GIVE_UP_TAG}"
    )


def poll_once(graph: Any, shell: Shell, state_file: Path, now: datetime, repo: str = REPO) -> int:
    """One pass: returns how many issues were commented.

    The issues that failed before are retried first, then the new ones. A failing issue is
    logged and counted in `failed` so the others still run; on success it leaves `failed`, and
    after `MAX_ATTEMPTS` failures one comment says so and it is not retried again. The poll time
    moves to `now` (taken before listing) so an issue opened during the pass is seen by the
    next one.
    """
    since = read_last_poll(state_file, now)
    failed = read_failed(state_file)
    retries = list(failed)
    new = [n for n in opened_since(shell, repo, since) if n not in failed]
    done = 0
    for number in retries + new:
        try:
            handle_issue(graph, shell, repo, number)
            failed.pop(number, None)
            done += 1
        except Exception as error:
            attempts = failed.get(number, 0) + 1
            log.exception("issue #%s failed (attempt %d of %d)", number, attempts, MAX_ATTEMPTS)
            if attempts < MAX_ATTEMPTS:
                failed[number] = attempts
                continue
            failed.pop(number, None)
            try:
                comment = give_up_comment(error)
                shell(["gh", "issue", "comment", str(number), "--repo", repo, "--body", comment])
            except Exception:
                log.exception("issue #%s: the give-up comment could not be posted", number)
    for number in with_label(shell, repo, NEEDS_HUMAN):
        try:
            done += resume_if_answered(graph, shell, repo, number)
        except Exception:
            log.exception("issue #%s could not be resumed; skipped", number)
    write_state(state_file, now, failed)
    return done


def owner_reply(comments: list[dict[str, Any]], owner: str) -> str | None:
    """The owner's answer: the newest comment, when the owner wrote it and no agent did.

    The repo is public: anyone can comment, so only the owner's comment resumes a paused
    decision. Comments come oldest first, so if the newest one is the owner's, it came after
    the orchestrator's question.
    """
    if not comments:
        return None
    newest = comments[-1]
    body: str = newest.get("body") or ""
    author = (newest.get("author") or {}).get("login")
    if author != owner or body.startswith(AGENT_MARKS) or AGENT_TAG in body:
        return None
    return body


def is_paused(graph: Any, config: RunnableConfig) -> bool:
    """True when the issue's run is waiting at an interrupt for the owner.

    A `needs-human` issue the orchestrator never paused (a PM question, say) has nothing to
    resume, so it is left alone instead of failing on every poll.
    """
    return bool(graph.get_state(config).next)


def resume_if_answered(graph: Any, shell: Shell, repo: str, number: int) -> int:
    """Resume a paused run when the owner has replied; returns 1 if it did, else 0.

    The reply goes back into the paused graph, the result is commented and `needs-human` is
    removed. If the run pauses again, the new question is posted and the label stays.
    """
    config: RunnableConfig = {"configurable": {"thread_id": f"issue-{number}"}}
    if not is_paused(graph, config):
        return 0
    owner = repo.split("/")[0]
    reply = owner_reply(view(shell, repo, number).get("comments") or [], owner)
    if reply is None:
        return 0
    result = graph.invoke(Command(resume=reply), config)
    shell(["gh", "issue", "comment", str(number), "--repo", repo, "--body", comment_for(result)])
    if not result.get("__interrupt__"):
        shell(["gh", "issue", "edit", str(number), "--repo", repo, "--remove-label", NEEDS_HUMAN])
    return 1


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
