"""adl-poll with a fake shell and a fake graph: no network, no LLM."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from agentic_daytrade_lab.orchestrator.poll import poll_once, read_last_poll
from agentic_daytrade_lab.orchestrator.state import Plan, Triage

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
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
    def __init__(self, result: dict[str, Any], fail_on: int | None = None) -> None:
        self.result = result
        self.fail_on = fail_on
        self.threads: list[str] = []

    def invoke(self, payload: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        self.threads.append(config["configurable"]["thread_id"])
        if payload["event"]["number"] == self.fail_on:
            raise RuntimeError("model down")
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

    def __init__(self, comments: list[str]) -> None:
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
            return json.dumps({"comments": [{"body": b} for b in self.comments]})
        return super().__call__(cmd, cwd, env)


class ResumeGraph:
    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result
        self.resumed: list[tuple[Any, str]] = []

    def invoke(self, payload: Any, config: dict[str, Any]) -> dict[str, Any]:
        self.resumed.append((payload.resume, config["configurable"]["thread_id"]))
        return self.result


def test_the_owner_answers(tmp_path: Path):
    shell = ReplyShell(["🤖 **Orchestrator**\nNeeds the owner", "Use 10 minutes"])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 1
    assert graph.resumed == [("Use 10 minutes", "issue-9")]
    assert "write the test" in shell.posted("comment")[0][-1]
    assert shell.posted("edit")[0][-2:] == ["--remove-label", "needs-human"]


def test_no_reply_yet_runs_nothing(tmp_path: Path):
    shell = ReplyShell(["Earlier note", "🤖 **Orchestrator**\nNeeds the owner"])
    graph = ResumeGraph(PLANNED)
    assert poll_once(graph, shell, tmp_path / "poll.json", NOW) == 0
    assert graph.resumed == [] and not shell.posted("comment") and not shell.posted("edit")


def test_a_run_that_pauses_again_keeps_the_label(tmp_path: Path):
    shell = ReplyShell(["🤖 first", "maybe"])
    poll_once(ResumeGraph(PAUSED), shell, tmp_path / "poll.json", NOW)
    assert "Needs the owner" in shell.posted("comment")[0][-1]
    assert not shell.posted("edit")
