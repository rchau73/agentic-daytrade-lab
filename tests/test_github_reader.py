"""Reading issues through a fake `gh` shell."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from agentic_daytrade_lab.orchestrator.github_reader import opened_since, view

REPO = "rchau73/agentic-daytrade-lab"
FIXTURES = Path(__file__).parent / "fixtures" / "github"


class FakeShell:
    """Records every command and answers with a fixture file."""

    def __init__(self, fixture: str) -> None:
        self.answer = (FIXTURES / fixture).read_text()
        self.calls: list[list[str]] = []

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        self.calls.append(list(cmd))
        return self.answer


def test_only_new_issues():
    shell = FakeShell("issue_list.json")
    since = datetime.fromisoformat("2026-12-17T23:02:49Z")  # the second issue's createdAt
    assert opened_since(shell, REPO, since) == [36, 39]  # oldest first, #35 is older


def test_a_since_after_every_issue_gives_nothing():
    since = datetime.fromisoformat("2026-12-18T00:00:00Z")
    assert opened_since(FakeShell("issue_list.json"), REPO, since) == []


def test_the_command_asked_for():
    shell = FakeShell("issue_list.json")
    opened_since(shell, REPO, datetime.fromisoformat("2026-12-17T00:00:00Z"))
    assert shell.calls[0][:5] == ["gh", "issue", "list", "--repo", REPO]
    assert "number,createdAt" in shell.calls[0]


def test_view_asks_for_one_issue_and_parses_it():
    shell = FakeShell("issue_view.json")
    issue = view(shell, REPO, 12)
    assert shell.calls[0][:6] == ["gh", "issue", "view", "12", "--repo", REPO]
    assert issue["number"] == 12
