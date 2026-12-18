"""Turn what `gh` returns about an issue into the orchestrator's own types."""

from typing import Any

from agentic_daytrade_lab.orchestrator.state import Event


def event_from_issue(issue: dict[str, Any], repo: str) -> Event:
    """The `issue_opened` event for `gh issue view --json number,title,body,labels` output.

    `gh` sends labels as objects and a body as null when it is empty; the agents read plain
    label names and a string body, so both are normalised here and nowhere else.
    """
    return {
        "kind": "issue_opened",
        "repo": repo,
        "number": issue["number"],
        "title": issue["title"],
        "body": issue.get("body") or "",
        "labels": [label["name"] for label in issue.get("labels") or []],
    }
