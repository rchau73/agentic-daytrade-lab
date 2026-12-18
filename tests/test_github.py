"""The mapping from a `gh issue view` result to an orchestrator event."""

import json
from pathlib import Path

from agentic_daytrade_lab.orchestrator.github import event_from_issue

REPO = "rchau73/agentic-daytrade-lab"
FIXTURE = Path(__file__).parent / "fixtures" / "github" / "issue_view.json"


def test_the_fixture_maps():
    issue = json.loads(FIXTURE.read_text())
    event = event_from_issue(issue, REPO)
    assert event["number"] == 12
    assert event["kind"] == "issue_opened"
    assert event["repo"] == REPO
    assert event["title"] == issue["title"]
    assert event["body"] == issue["body"]
    assert event["labels"] == [label["name"] for label in issue["labels"]]
    assert all(isinstance(label, str) for label in event["labels"])


def test_no_body():
    issue = {"number": 3, "title": "t", "body": None, "labels": []}
    assert event_from_issue(issue, REPO)["body"] == ""
