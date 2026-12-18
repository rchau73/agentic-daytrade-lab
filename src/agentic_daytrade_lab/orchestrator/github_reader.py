"""Read issues from GitHub through `gh`: which are new, and one issue with its comments."""

import json
from datetime import datetime
from typing import Any

from agentic_daytrade_lab.orchestrator.board import Shell


def opened_since(shell: Shell, repo: str, since: datetime) -> list[int]:
    """Numbers of open issues created at or after `since`, oldest first.

    `since` is passed in (never read from the clock) and must carry a timezone, as `gh` dates do.
    """
    out = shell(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            "50",
            "--json",
            "number,createdAt",
        ]
    )
    created = [(datetime.fromisoformat(i["createdAt"]), i["number"]) for i in json.loads(out)]
    return [number for when, number in sorted(created) if when >= since]


def with_label(shell: Shell, repo: str, label: str) -> list[int]:
    """Numbers of open issues carrying `label`, oldest first."""
    out = shell(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--label",
            label,
            "--limit",
            "50",
            "--json",
            "number",
        ]
    )
    return sorted(i["number"] for i in json.loads(out))


def view(shell: Shell, repo: str, number: int) -> dict[str, Any]:
    """One issue with its comments, as `gh issue view --json` prints it."""
    out = shell(
        [
            "gh",
            "issue",
            "view",
            str(number),
            "--repo",
            repo,
            "--json",
            "number,title,body,labels,comments,author,createdAt",
        ]
    )
    issue: dict[str, Any] = json.loads(out)
    return issue
