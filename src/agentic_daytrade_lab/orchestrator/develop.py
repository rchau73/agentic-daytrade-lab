"""`adl-develop`: free-model developer agents that build Ready stories (story #31, ADR 0005).

One card, start to finish:
1. the card moves to In progress with the `agent:free` label;
2. the LangGraph orchestrator triages, gates, plans and reviews it on the free tiers;
   an escalation becomes a question on the issue and the card goes to Blocked;
3. Aider writes the change in its own git worktree from the plan, trying each free model in
   turn (Groq, then Gemini, then local Ollama) until the repo's checks pass;
4. a change to a trading rule or the PRD goes to Blocked for the owner (tier 1/2, ADR 0006);
5. otherwise the branch is pushed, a pull request opened and the card moves to In review.

At most `ADL_WIP_LIMIT` cards (default 2; `--parallel` overrides it) are held by the free
agents at once: the WIP limit. A run that reaches its token budget stops before its next model
call and the card goes to Blocked with the spend (#32, `orchestrator/budget.py`).
"""

import argparse
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import (
    FREE_AGENT,
    REPO,
    Board,
    BoardPort,
    Card,
    Shell,
    busy,
    next_cards,
    run,
)
from agentic_daytrade_lab.orchestrator.budget import BudgetExceeded, budget_comment

log = logging.getLogger(__name__)

# Files only the owner changes: the constitution, the playbook's rules, the product contract.
PROTECTED = ("src/agentic_daytrade_lab/trading/", "docs/product/PRD.md", "docs/product/decisions/")


# What CI runs, in the worktree's own environment. The install comes first so a story that adds
# a dependency (sentence-transformers, nautilus_trader…) is checked with it.
CHECKS = (
    ".venv/bin/pip install -q -e '.[dev]' && .venv/bin/ruff check . && "
    ".venv/bin/ruff format --check . && .venv/bin/mypy src && .venv/bin/pytest -q -x"
)


@dataclass(frozen=True)
class Setup:
    repo: Path  # the clone the agents run from: worktrees are created beside it
    python: Path  # a base interpreter (3.12+) for each worktree's environment
    aider: Path
    models: tuple[str, ...]  # Aider model names, tried in order
    env: dict[str, str] = field(default_factory=dict)  # API keys for Aider, never logged


# Coding sends the repo map and whole files: Gemini's free tier takes that in one request,
# Groq's free tier caps a minute at 8,000 tokens (a first run asked for ~9,000 and wrote nothing),
# and the local model is the last resort. So Aider's order differs from the planning tier's.
CODING_ORDER = ("gemini", "gemini-lite", "groq", "ollama")


def aider_models(settings: Settings) -> tuple[str, ...]:
    """The free models Aider tries, in CODING_ORDER, skipping providers without a key."""
    names = {
        "groq": f"groq/{settings.groq_model}",
        "gemini": f"gemini/{settings.gemini_model}",
        "gemini-lite": f"gemini/{settings.gemini_lite_model}",
        "ollama": f"ollama_chat/{settings.ollama_model}",
    }
    usable = []
    for provider in CODING_ORDER:
        if provider == "groq" and settings.groq_api_key is None:
            continue
        if provider.startswith("gemini") and settings.google_api_key is None:
            continue
        usable.append(names[provider])
    return tuple(usable)


def aider_env(settings: Settings) -> dict[str, str]:
    env = {"OLLAMA_API_BASE": settings.ollama_base_url}
    if settings.groq_api_key:
        env["GROQ_API_KEY"] = settings.groq_api_key.get_secret_value()
    if settings.google_api_key:
        env["GEMINI_API_KEY"] = settings.google_api_key.get_secret_value()
    return env


@dataclass
class Result:
    number: int
    status: str  # In review | Blocked
    detail: str


class Developer:
    """One free-model developer agent. Two of them share the board through the WIP limit."""

    git_lock = threading.Lock()  # two agents share one repository: git takes turns

    def __init__(self, setup: Setup, board: BoardPort, graph: Any, shell: Shell = run) -> None:
        self.setup, self.board, self.graph, self.sh = setup, board, graph, shell

    def build(self, card: Card) -> Result:
        n = card.number
        self.board.move(n, "In progress")
        self.board.label(n, FREE_AGENT)
        self.board.comment(
            n, f"🤖 **Free dev agent** started: models {', '.join(self.setup.models)}."
        )
        body = self.board.body(n)

        try:
            plan_or_reason = self.plan(card, body)
        except BudgetExceeded as stop:
            self.board.comment(n, budget_comment(stop, "🤖 **Free dev agent**"))
            self.board.move(n, "Blocked")
            return Result(n, "Blocked", stop.reason)
        if isinstance(plan_or_reason, str):
            return self.block(n, f"The orchestrator escalated: {plan_or_reason}")
        steps = plan_or_reason

        tree = self.setup.repo.parent / f"adl-dev-{n}"
        branch = f"agent/{n}-{slug(card.title)}"
        with self.git_lock:
            self.sh(["git", "fetch", "-q", "origin"], cwd=self.setup.repo)
            self.sh(
                ["git", "worktree", "add", "-q", "-B", branch, str(tree), "origin/main"],
                cwd=self.setup.repo,
            )
        try:
            self.sh([str(self.setup.python), "-m", "venv", ".venv"], cwd=tree)
            model = self.code(tree, card, body, steps)
            if model is None:
                return self.block(
                    n,
                    "No free model produced a change that passes the checks "
                    f"({', '.join(self.setup.models)}). Needs a person or the "
                    "premium step.",
                )
            changed = self.changed_files(tree)
            self.commit_and_push(tree, branch, card, model)
            pr = self.open_pr(tree, branch, card, steps, model, changed)
            touched = [f for f in changed if f.startswith(PROTECTED)]
            if touched:
                return self.block(
                    n,
                    f"{pr} changes owner-only files ({', '.join(touched)}): "
                    "a tier 1/2 rule or the PRD. Review and merge it yourself.",
                )
            self.board.move(n, "In review")
            self.board.comment(
                n,
                f"🤖 **Free dev agent**: {pr} is open, built by `{model}`; "
                "the checks pass locally. Waiting for CI and review.",
            )
            return Result(n, "In review", pr)
        finally:
            with self.git_lock:
                self.sh(["git", "worktree", "remove", "--force", str(tree)], cwd=self.setup.repo)

    def plan(self, card: Card, body: str) -> list[str] | str:
        """The reviewed plan's steps, or the escalation reason."""
        event = {
            "kind": "issue_opened",
            "repo": REPO,
            "number": card.number,
            "title": card.title,
            "body": body,
            "labels": list(card.labels),
        }
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        config: RunnableConfig = {"configurable": {"thread_id": f"dev-{card.number}-{stamp}"}}
        result = self.graph.invoke({"event": event}, config)
        if paused := result.get("__interrupt__"):
            return str(paused[0].value.get("reason", "a decision is needed"))
        return list(result["plan"].steps)

    def code(self, tree: Path, card: Card, body: str, steps: list[str]) -> str | None:
        """Run Aider with each model until the checks pass; the model that made it, or None."""
        message = brief(card, body, steps)
        for model in self.setup.models:
            log.info("#%d: %s is coding", card.number, model)
            try:
                self.sh(self.aider(model, message), cwd=tree, env=self.setup.env)
                if not self.changed_files(tree):  # a rate limit or a refusal writes nothing
                    raise RuntimeError("no file changed")
                self.sh(["bash", "-c", CHECKS], cwd=tree)
                return model
            except RuntimeError as err:
                log.warning("#%d: %s did not pass: %s", card.number, model, str(err)[-400:])
                self.sh(["git", "reset", "-q", "--hard"], cwd=tree)
                self.sh(["git", "clean", "-qfd"], cwd=tree)
        return None

    def changed_files(self, tree: Path) -> list[str]:
        """Files the change touches: tracked edits plus new files, never Aider's own."""
        changed = self.sh(["git", "diff", "--name-only", "HEAD"], cwd=tree).split()
        changed += self.sh(["git", "ls-files", "--others", "--exclude-standard"], cwd=tree).split()
        return [f for f in changed if not f.startswith(".aider")]

    def aider(self, model: str, message: str) -> list[str]:
        return [
            str(self.setup.aider),
            "--model",
            model,
            "--yes-always",
            "--no-auto-commits",
            "--no-show-model-warnings",
            "--no-check-update",
            "--no-analytics",
            "--no-gitignore",
            "--auto-test",
            "--test-cmd",
            CHECKS,
            # Groq's free tier: 8,000 tokens a minute, so a smaller repo map than the default 4k.
            "--map-tokens",
            "1024" if model.startswith("groq/") else "4096",
            "--message",
            message,
        ]

    def commit_and_push(self, tree: Path, branch: str, card: Card, model: str) -> None:
        self.sh(["git", "add", "-A"], cwd=tree)
        self.sh(
            [
                "git",
                "commit",
                "-q",
                "-m",
                f"{card.title} (#{card.number})\n\n"
                f"Built by the free dev agent (adl-develop) with {model}.",
            ],
            cwd=tree,
        )
        self.sh(["git", "push", "-q", "-u", "origin", branch], cwd=tree)

    def open_pr(
        self, tree: Path, branch: str, card: Card, steps: list[str], model: str, changed: list[str]
    ) -> str:
        plan = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        files = "\n".join(f"- `{f}`" for f in changed)
        body = (
            f"Closes #{card.number}\n\nBuilt by the **free dev agent** (`adl-develop`) with "
            f"`{model}`; ruff, mypy and pytest passed in its worktree.\n\n## Plan (orchestrator, "
            f"reviewed)\n{plan}\n\n## Files\n{files}\n\n"
            "A free-model change: a reviewer reads it before the merge."
        )
        out = self.sh(
            [
                "gh",
                "pr",
                "create",
                "-R",
                REPO,
                "--head",
                branch,
                "--title",
                f"{card.title} (#{card.number})",
                "--body",
                body,
                "--label",
                FREE_AGENT,
            ],
            cwd=tree,
        )
        return out.strip().splitlines()[-1]

    def block(self, number: int, reason: str) -> Result:
        self.board.comment(number, f"🤖 **Free dev agent** — needs the owner.\n\n{reason}")
        self.board.move(number, "Blocked")
        return Result(number, "Blocked", reason)


def brief(card: Card, body: str, steps: list[str]) -> str:
    plan = "\n".join(f"- {s}" for s in steps)
    return (
        f"Implement GitHub issue #{card.number}: {card.title}\n\n{body}\n\n"
        f"Reviewed plan:\n{plan}\n\n"
        "Repository rules: Python 3.12+, ruff (line length 100), mypy strict on src/, tests in "
        "tests/ with pytest and no network (use fakes). Pure functions take `now` instead of "
        "calling the clock. Never change files under src/agentic_daytrade_lab/trading/ or "
        "docs/product/. Code a junior developer can read, with docstrings that say why."
    )


def slug(title: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", re.sub(r"^\[E\d+\]\s*", "", title).lower()).strip("-")
    return words[:40].rstrip("-") or "story"


def tick(
    board: BoardPort, developer: Developer, parallel: int, only: Sequence[int] = ()
) -> list[Result]:
    """Fill the free slots with the top Ready cards and build them side by side."""
    cards = board.cards()
    if only:
        picked = [c for c in cards if c.number in only][:parallel]
    else:
        picked = next_cards(cards, parallel - busy(cards))
    if not picked:
        log.info("nothing to start: %d of %d slots busy", busy(cards), parallel)
        return []
    log.info("starting %s", ", ".join(f"#{c.number}" for c in picked))
    with ThreadPoolExecutor(max_workers=len(picked)) as pool:
        return list(pool.map(developer.build, picked))


def setup_for(settings: Settings, aider: Path) -> Setup:
    """The agents' setup for the clone in the current directory."""
    return Setup(
        repo=Path.cwd(),
        python=Path(sys.executable),
        aider=aider,
        models=aider_models(settings),
        env=aider_env(settings),
    )


DEFAULT_AIDER = Path(os.path.expanduser("~/.local/bin/aider"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--parallel", type=int, help="WIP limit (default: ADL_WIP_LIMIT, which defaults to 2)"
    )
    parser.add_argument(
        "--issue",
        type=int,
        action="append",
        default=[],
        help="build this card instead of the top Ready ones",
    )
    parser.add_argument(
        "--watch",
        type=int,
        default=0,
        metavar="MINUTES",
        help="keep filling free slots every MINUTES (0: once)",
    )
    parser.add_argument("--dry-run", action="store_true", help="show what would start")
    parser.add_argument("--aider", type=Path, default=DEFAULT_AIDER)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = Settings()
    parallel = settings.wip_limit if args.parallel is None else args.parallel
    board = Board()
    if args.dry_run:
        cards = board.cards()
        print(
            f"busy {busy(cards)}/{parallel}; next: "
            + (
                ", ".join(
                    f"#{c.number} {c.priority} {c.title}"
                    for c in next_cards(cards, parallel - busy(cards))
                )
                or "none"
            )
        )
        return

    import sqlite3

    from agentic_daytrade_lab.orchestrator.cli import open_graph

    Path(".adl").mkdir(exist_ok=True)
    with sqlite3.connect(".adl/checkpoints.sqlite", check_same_thread=False) as conn:
        graph, _, trace = open_graph(settings, conn)
        developer = Developer(setup_for(settings, args.aider), board, graph)
        while True:
            for result in tick(board, developer, parallel, args.issue):
                print(f"#{result.number} → {result.status}: {result.detail}")
            trace.flush()
            if not args.watch or args.issue:
                return
            time.sleep(args.watch * 60)


if __name__ == "__main__":
    main()
