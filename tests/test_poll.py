"""adl-poll with a fake shell and a fake graph: no network, no LLM."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from agentic_daytrade_lab.orchestrator.poll import (
    give_up_comment,
    owner_reply,
    poll_once,
    read_failed,
    read_last_poll,
)
from agentic_daytrade_lab.orchestrator.state import Plan, Triage

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
OWNER = "rchau73"  # the repo owner, who answers
BOT = OWNER  # agents post with the owner's account too
REPO = "rchau73/agentic-daytrade-lab"


class FakeShell:
    """Answers `gh issue list` and `gh issue view`, and records every command."""

    def __init__(self, numbers: list[int]) -> None:
        self.numbers = numbers
        self.calls: list[list[str]] = []

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        self.calls.append(list(cmd))
        if cmd[2] == "list":
            created = (NOW - timedelta(minutes=10)).isoformat()
            return json.dumps([{"number": n, "createdAt": created} for n in self.numbers])
        if cmd[2] == "view":
            return json.dumps(
                {"number": int(cmd[3]), "title": "t", "body": None, "labels": [{"name": "story"}]}
            )
        return ""

    def posted(self, verb: str) -> list[list[str]]:
        return [c for c in self.calls if c[:3] == ["gh", "issue", verb]]


class FakeGraph:
    """Plans every issue; issue `fail_on` raises its first `failures` times (default: always)."""

    def __init__(
        self, result: dict[str, Any], fail_on: int | None = None, failures: int | None = None
    ) -> None:
        self.result = result
        self.fail_on = fail_on
        self.failures = failures
        self.threads: list[str] = []

    def invoke(self, payload: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        self.threads.append(config["configurable"]["thread_id"])
        if payload["event"]["number"] == self.fail_on and self.failures != 0:
            if self.failures is not None:
                self.failures -= 1
            raise RuntimeError("rate limit\nretry after 30s")
        return self.result


PLANNED = {
    "triage": Triage(work="feature", priority="P1", summary="do it", needs_human=False),
    "plan": Plan(steps=["write the test"], confidence=0.9),
}
PAUSED = {"__interrupt__": [SimpleNamespace(value={"reason": "policy decision"})]}


def test_a_new_story_is_triaged(tmp_path: Path):
    shell, graph = FakeShell([7]), FakeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 1
    comments = shell.posted("comment")
    assert len(comments) == 1
    assert "write the test" in comments[0][-1]
    assert graph.threads == ["issue-7"]
    assert not shell.posted("edit")


def test_an_escalation_is_labelled(tmp_path: Path):
    shell = FakeShell([8])
    poll_once(FakeGraph(PAUSED), shell, tmp_path / "poll.json", NOW)
    assert "Needs the owner" in shell.posted("comment")[0][-1]
    edit = shell.posted("edit")[0]
    assert edit[3] == "8" and edit[-2:] == ["--add-label", "needs-human"]


def test_one_failing_issue_does_not_stop_the_others(tmp_path: Path):
    shell, graph = FakeShell([1, 2]), FakeGraph(PLANNED, fail_on=1)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 1
    assert graph.threads == ["issue-1", "issue-2"]
    assert [c[3] for c in shell.posted("comment")] == ["2"]


def test_the_poll_time_is_kept_and_first_run_looks_back_an_hour(tmp_path: Path):
    state = tmp_path / ".adl" / "poll.json"
    assert read_last_poll(state, NOW) == NOW - timedelta(hours=1)
    poll_once(FakeGraph(PLANNED), FakeShell([]), state, NOW)
    assert read_last_poll(state, NOW + timedelta(days=1)) == NOW


class ReplyShell(FakeShell):
    """A `needs-human` issue #9 whose comments are given; no new issues."""

    def __init__(self, comments: list[tuple[str, str]]) -> None:
        super().__init__([])
        self.comments = comments

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        if cmd[2] == "list" and "--label" in cmd:
            self.calls.append(list(cmd))
            return json.dumps([{"number": 9}])
        if cmd[2] == "view":
            self.calls.append(list(cmd))
            return json.dumps(
                {"comments": [{"body": b, "author": {"login": who}} for who, b in self.comments]}
            )
        return super().__call__(cmd, cwd, env)


class ResumeGraph:
    def __init__(self, result: dict[str, Any], paused: bool = True) -> None:
        self.result = result
        self.paused = paused
        self.resumed: list[tuple[Any, str]] = []

    def get_state(self, config: dict[str, Any]) -> Any:
        return SimpleNamespace(next=("plan",) if self.paused else ())

    def invoke(self, payload: Any, config: dict[str, Any]) -> dict[str, Any]:
        self.resumed.append((payload.resume, config["configurable"]["thread_id"]))
        return self.result


def test_the_owner_answers(tmp_path: Path):
    shell = ReplyShell([(BOT, "🤖 **Orchestrator**\nNeeds the owner"), (OWNER, "Use 10 minutes")])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 1
    assert graph.resumed == [("Use 10 minutes", "issue-9")]
    assert "write the test" in shell.posted("comment")[0][-1]
    assert shell.posted("edit")[0][-2:] == ["--remove-label", "needs-human"]


def test_no_reply_yet_runs_nothing(tmp_path: Path):
    shell = ReplyShell([(OWNER, "Earlier note"), (BOT, "🤖 **Orchestrator**\nNeeds the owner")])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == [] and not shell.posted("comment") and not shell.posted("edit")


def test_a_run_that_pauses_again_keeps_the_label(tmp_path: Path):
    shell = ReplyShell([(BOT, "🤖 first"), (OWNER, "maybe")])
    poll_once(ResumeGraph(PAUSED), shell, tmp_path / "poll.json", NOW)
    assert "Needs the owner" in shell.posted("comment")[0][-1]
    assert not shell.posted("edit")


def test_a_stranger_cannot_answer(tmp_path: Path):
    shell = ReplyShell([(BOT, "🤖 **Orchestrator**\nNeeds the owner"), ("someone", "keep 2.0")])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == [] and not shell.posted("comment")


def test_an_agent_comment_is_not_an_answer(tmp_path: Path):
    pm = "🧭 **PM** — which option?\n\n<!-- agent:pm -->"
    shell = ReplyShell([(OWNER, pm)])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == []


def test_an_issue_with_no_paused_run_is_left_alone(tmp_path: Path):
    shell = ReplyShell([(OWNER, "Option (a) is fine.")])
    graph = ResumeGraph(PLANNED, paused=False)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == [] and not shell.posted("comment")


class OncePerIssueShell(FakeShell):
    """Lists issue 90 only on the first pass, like `opened_since` after the poll time moves."""

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        out = super().__call__(cmd, cwd, env)
        if cmd[2] == "list" and "--label" not in cmd:
            self.numbers = []
        return out


def test_a_failed_issue_is_retried(tmp_path: Path):
    state = tmp_path / "poll.json"
    shell, graph = OncePerIssueShell([90]), FakeGraph(PLANNED, fail_on=90, failures=1)
    assert poll_once(graph, shell, state, NOW) == 0
    assert read_failed(state) == {90: 1}
    assert not shell.posted("comment")
    assert poll_once(graph, shell, state, NOW + timedelta(minutes=5)) == 1
    assert [c[3] for c in shell.posted("comment")] == ["90"]
    assert "write the test" in shell.posted("comment")[0][-1]
    assert read_failed(state) == {}


def test_give_up_after_3_attempts(tmp_path: Path):
    state = tmp_path / "poll.json"
    shell, graph = OncePerIssueShell([90]), FakeGraph(PLANNED, fail_on=90)
    for n in range(4):
        poll_once(graph, shell, state, NOW + timedelta(minutes=5 * n))
    assert graph.threads == ["issue-90"] * 3
    comments = shell.posted("comment")
    assert len(comments) == 1 and comments[0][3] == "90"
    body = comments[0][-1]
    assert body.startswith("🤖 **Orchestrator** could not triage this issue after 3 attempts")
    assert "RuntimeError" in body
    assert read_failed(state) == {}


def test_the_give_up_comment_never_posts_the_error_message():
    body = give_up_comment(RuntimeError("POST https://x.googleapis.com/v1?key=AIzaSECRET failed"))
    assert "AIza" not in body and "key=" not in body and "RuntimeError" in body


def test_failed_issues_are_retried_before_the_new_ones(tmp_path: Path):
    state = tmp_path / "poll.json"
    state.write_text(
        json.dumps({"last_poll": (NOW - timedelta(hours=1)).isoformat(), "failed": {"90": 1}})
    )
    graph = FakeGraph(PLANNED)
    assert poll_once(graph, FakeShell([91, 90]), state, NOW) == 2
    assert graph.threads == ["issue-90", "issue-91"]


def test_an_old_poll_file_without_failed_still_loads(tmp_path: Path):
    state = tmp_path / "poll.json"
    state.write_text(json.dumps({"last_poll": (NOW - timedelta(hours=1)).isoformat()}))
    assert read_failed(state) == {}
    assert poll_once(FakeGraph(PLANNED), FakeShell([7]), state, NOW) == 1
    assert json.loads(state.read_text()) == {"last_poll": NOW.isoformat(), "failed": {}}


def test_the_give_up_comment_is_not_an_owner_answer():
    body = give_up_comment(RuntimeError("rate limit"))
    assert owner_reply([{"body": body, "author": {"login": OWNER}}], OWNER) is None
    assert owner_reply([{"body": "Use 10 minutes", "author": {"login": OWNER}}], OWNER)


def test_a_give_up_comment_on_a_paused_issue_does_not_resume_it(tmp_path: Path):
    shell = ReplyShell(
        [(BOT, "🤖 **Orchestrator**\nNeeds the owner"), (BOT, give_up_comment(RuntimeError("x")))]
    )
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == []
