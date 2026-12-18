"""The project board and the issues, through the `gh` CLI (docs/process.md).

Everything goes through one `Shell`, so tests replace it with a fake and nothing touches GitHub.
"""

import json
import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

OWNER = "rchau73"
REPO = f"{OWNER}/agentic-daytrade-lab"
PROJECT = 2
FREE_AGENT = "agent:free"  # a card a free-model developer agent holds
NO_FREE_AGENT = "no-free-agent"  # design work or anything the free agents must leave alone
PRIORITIES = ("P0", "P1", "P2", "P3")


class Shell(Protocol):
    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str: ...


def run(cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    """Run a command; raise with its output when it fails.

    `env` adds variables (API keys) through the process environment, never the command line,
    so they don't show in `ps` or in an error message.
    """
    done = subprocess.run(
        list(cmd),
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env} if env else None,
    )
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:2])} failed: {(done.stderr or done.stdout)[-2000:]}")
    return done.stdout


@dataclass(frozen=True)
class Card:
    number: int
    title: str
    status: str
    priority: str
    labels: tuple[str, ...]


class BoardPort(Protocol):
    """What the agents need from the board; `Board` is the real one, tests pass a fake.

    The Status column is the lock: a card In progress is held, so it is never picked twice.
    """

    def cards(self) -> list[Card]: ...
    def body(self, number: int) -> str: ...
    def move(self, number: int, status: str) -> None: ...
    def comment(self, number: int, text: str) -> None: ...
    def label(self, number: int, name: str) -> None: ...


class Board:
    """Project 2 through `gh`."""

    def __init__(self, shell: Shell = run) -> None:
        self.sh = shell

    def cards(self) -> list[Card]:
        out = self.sh(
            [
                "gh",
                "project",
                "item-list",
                str(PROJECT),
                "--owner",
                OWNER,
                "--format",
                "json",
                "--limit",
                "200",
            ]
        )
        cards = []
        for item in json.loads(out)["items"]:
            content = item.get("content") or {}
            if "number" not in content:
                continue
            cards.append(
                Card(
                    number=content["number"],
                    title=content.get("title", ""),
                    status=item.get("status", ""),
                    priority=item.get("priority") or "P3",
                    labels=tuple(item.get("labels") or ()),
                )
            )
        return cards

    def body(self, number: int) -> str:
        return self.sh(
            ["gh", "issue", "view", str(number), "-R", REPO, "--json", "body", "--jq", ".body"]
        )

    def move(self, number: int, status: str) -> None:
        self.sh(
            [
                "gh",
                "project",
                "item-edit",
                str(PROJECT),
                "--owner",
                OWNER,
                "--url",
                self.url(number),
                "--field",
                "Status",
                "--value",
                status,
            ]
        )

    def comment(self, number: int, text: str) -> None:
        self.sh(["gh", "issue", "comment", str(number), "-R", REPO, "--body", text])

    def label(self, number: int, name: str) -> None:
        self.sh(["gh", "issue", "edit", str(number), "-R", REPO, "--add-label", name])

    @staticmethod
    def url(number: int) -> str:
        return f"https://github.com/{REPO}/issues/{number}"


def next_cards(cards: list[Card], slots: int) -> list[Card]:
    """The Ready cards a free agent may take, top priority first, at most `slots`.

    A card holding `no-free-agent` (design work, a prototype) or not labelled `story` is left.
    """
    if slots <= 0:
        return []
    ready = [
        c
        for c in cards
        if c.status == "Ready" and "story" in c.labels and NO_FREE_AGENT not in c.labels
    ]
    ready.sort(key=lambda c: (PRIORITIES.index(c.priority), c.number))
    return ready[:slots]


def busy(cards: list[Card]) -> int:
    """Cards the free agents are building now: the WIP limit counts these."""
    return sum(1 for c in cards if c.status == "In progress" and FREE_AGENT in c.labels)
