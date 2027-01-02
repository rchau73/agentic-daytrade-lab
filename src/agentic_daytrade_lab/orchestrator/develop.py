"""`adl-develop`: free-model developer agents that build Ready stories (story #31, ADR 0005).

One card, start to finish:
1. the card moves to In progress with the `agent:free` label;
2. the LangGraph orchestrator triages, gates, plans and reviews it on the free tiers;
   an escalation becomes a question on the issue and the card goes to Blocked;
3. the coding step (`orchestrator/coding.py`): Aider writes the change in its own git worktree
   from the plan, trying each free model in turn (Gemini Flash, then Flash-Lite), up to
   `ADL_MAX_ATTEMPTS` rounds each with the test output as feedback, until the repo's checks pass;
   both failing: the premium step, Claude Code headless (on unless `ADL_PREMIUM_ENABLED=false`),
   if today's cap (`ADL_PREMIUM_RUNS_PER_DAY`) is not used up; else
   Blocked with the reason, and no Claude call;
4. a change to a trading rule or the PRD goes to Blocked for the owner (tier 1/2, ADR 0006);
5. otherwise the branch is pushed, a pull request opened (the tier in its body) and the card
   moves to In review.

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
from datetime import UTC, datetime, timedelta, timezone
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
from agentic_daytrade_lab.orchestrator.budget import (
    BudgetExceeded,
    Clock,
    Ledger,
    budget_comment,
    quota_skip_until,
    utc_now,
)
from agentic_daytrade_lab.orchestrator.coding import (
    AGENT_CHECKLIST,
    DEFAULT_CLAUDE,
    AiderCoder,
    Attempt,
    ClaudeCoder,
    Premium,
    changed_files,
    premium_for,
)
from agentic_daytrade_lab.orchestrator.nodes import RULES_DECIDED

log = logging.getLogger(__name__)
BRT = timezone(timedelta(hours=-3))

# Added to a triage escalation on a story without the label: how the PM clears a false alarm.
DECIDED_HINT = (
    "\n\nIf this story implements the owner's merged decision, the PM cites the decision "
    f"file (`docs/product/decisions/….md`) in the body, adds the `{RULES_DECIDED}` label "
    "and starts it again (docs/process.md)."
)

# Files a free agent's PR may not change without the owner or the PM: the rules (trading/), the
# product contract (all of docs/product/), the agents' own sandbox and this list, the testnet
# guard, CI and the dependencies, and the guidelines the agents read (the owner, 2026-12-28).
# A PR touching one goes to Blocked, not In review. Only ever add to it (AGENTS.md rule 14).
PROTECTED = (
    "src/agentic_daytrade_lab/trading/",
    "docs/product/",
    "src/agentic_daytrade_lab/orchestrator/coding.py",
    "src/agentic_daytrade_lab/orchestrator/develop.py",
    "src/agentic_daytrade_lab/orchestrator/policy.py",
    "src/agentic_daytrade_lab/orchestrator/nodes.py",  # the gate (2027-01-02)
    "src/agentic_daytrade_lab/orchestrator/review.py",  # the plan's rule checks (2027-01-02)
    "src/agentic_daytrade_lab/execution/client.py",
    ".github/",
    "pyproject.toml",
    "AGENTS.md",
    "docs/engineering/",
    ".claude/",
)


@dataclass(frozen=True)
class Setup:
    repo: Path  # the clone the agents run from: worktrees are created beside it
    python: Path  # a base interpreter (3.12+) for each worktree's environment
    aider: Path
    models: tuple[str, ...]  # Aider model names, tried in order
    env: dict[str, str] = field(default_factory=dict)  # API keys for Aider, never logged
    rounds: int = 3  # Aider rounds per model, the test output fed back (ADL_MAX_ATTEMPTS)
    # Aider's transcripts and Claude Code's reports, one file per card and coder, kept outside
    # the worktree (which is reset after a failure); None: not kept.
    logs: Path | None = None


# Coding sends the repo map and whole files: Gemini's free tier takes that in one request.
# Google only, then Claude Code (the premium step): the local 7B model passed none of its
# benchmark runs and held the machine for up to 100 minutes each, so Ollama stays for the light
# tier only (the owner, 2027-01-01; ADR 0011). Groq was removed on 2026-12-31.
CODING_ORDER = ("gemini", "gemini-lite")


def aider_models(settings: Settings) -> tuple[str, ...]:
    """The free models Aider tries, in CODING_ORDER, skipping providers without a key."""
    names = {
        "gemini": f"gemini/{settings.gemini_model}",
        "gemini-lite": f"gemini/{settings.gemini_lite_model}",
    }
    usable = []
    for provider in CODING_ORDER:
        if settings.google_api_key is None:
            continue
        usable.append(names[provider])
    return tuple(usable)


def aider_env(settings: Settings) -> dict[str, str]:
    env = {"OLLAMA_API_BASE": settings.ollama_base_url}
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

    def __init__(
        self,
        setup: Setup,
        board: BoardPort,
        graph: Any,
        shell: Shell = run,
        premium: Premium | None = None,
        ledger: Ledger | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self.setup, self.board, self.graph, self.sh = setup, board, graph, shell
        self.premium = premium  # None: the premium step is off (the default)
        # The daily-quota skips (the owner, 2027-01-02): None keeps none, as in the tests.
        self.ledger, self.clock = ledger, clock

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
            reason = f"The orchestrator escalated: {plan_or_reason}"
            if plan_or_reason.startswith("policy decision:") and RULES_DECIDED not in card.labels:
                reason += DECIDED_HINT
            return self.block(n, reason)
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
            done = self.code(tree, card, body, steps)
            if isinstance(done, str):
                return self.block(n, done)
            changed = changed_files(self.sh, tree)
            self.commit_and_push(tree, branch, card, done)
            pr = self.open_pr(tree, branch, card, steps, done, changed)
            touched = [f for f in changed if f.startswith(PROTECTED)]
            if touched:
                return self.block(
                    n,
                    f"{pr} changes owner-only files ({', '.join(touched)}): "
                    "a rule, the PRD, the sandbox, the testnet guard, CI or the guidelines. "
                    "Review and merge it yourself.",
                )
            self.board.move(n, "In review")
            self.board.comment(
                n,
                f"🤖 **Free dev agent**: {pr} is open, built on the {done.tier} tier by "
                f"`{done.agent}`; "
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

    def log_file(self, card: Card, coder: str, suffix: str) -> Path | None:
        """`logs/<issue>-<coder>.<suffix>`; Aider appends each run, with its date."""
        if self.setup.logs is None:
            return None
        name = re.sub(r"[^\w.-]+", "-", coder).strip("-")
        return (self.setup.logs / f"{card.number}-{name}{suffix}").absolute()

    def code(self, tree: Path, card: Card, body: str, steps: list[str]) -> Attempt | str:
        """The passing attempt: the free models first, then the premium step; or the reason."""
        message = brief(card, body, steps)
        failed: list[Attempt] = []
        skipped: list[str] = []
        for model in self.setup.models:
            if self.ledger and (until := self.ledger.skipped_until(model, self.clock())):
                log.info("#%d: %s skipped: daily quota until %s", card.number, model, until)
                skipped.append(f"`{model}` (daily quota, until {brt(until)} BRT)")
                continue
            log.info("#%d: %s is coding", card.number, model)
            coder = AiderCoder(
                self.setup.aider,
                model,
                self.setup.env,
                self.sh,
                self.setup.rounds,
                history=self.log_file(card, model, ".md"),
            )
            attempt = coder.attempt(tree, message)
            if attempt.passed:
                return attempt
            failed.append(attempt)
            now = self.clock()
            if self.ledger and (until := quota_skip_until(attempt.feedback, now)):
                self.ledger.record_skip(model, until, now)
                log.info("#%d: %s at its daily quota: skipped until %s", card.number, model, until)
        if failed:
            reason = (
                "No free model produced a change that passes the checks ("
                + ", ".join(f"`{a.agent}` {a.rounds} round(s)" for a in failed)
                + ")."
            )
        elif skipped:
            reason = "No free model ran: all are at their daily quota."
        else:
            reason = "No free model is configured: the free models are Gemini's (`GOOGLE_API_KEY`)."
        if skipped:
            reason += " Skipped: " + ", ".join(skipped) + "."
        if failed:
            reason += f"\n\nLast failure:\n```\n{failed[-1].feedback[-800:]}\n```"
        if self.premium is None:
            return reason + "\n\nThe premium step is off (`ADL_PREMIUM_ENABLED`): needs a person."
        if stop := self.premium.take(f"dev-{card.number}"):
            return f"{reason}\n\nThe premium step did not run: {stop}"
        log.info("#%d: premium step, %s", card.number, self.premium.coder.name)
        if isinstance(self.premium.coder, ClaudeCoder):  # its reports, beside Aider's transcripts
            self.premium.coder.report = self.log_file(card, "claude-code", ".jsonl")
        attempt = self.premium.coder.attempt(tree, message)
        if attempt.passed:
            return attempt
        return (
            f"{reason}\n\nThe premium step (`{attempt.agent}`) did not pass either:\n"
            f"```\n{attempt.feedback[-800:]}\n```"
        )

    def commit_and_push(self, tree: Path, branch: str, card: Card, done: Attempt) -> None:
        self.sh(["git", "add", "-A"], cwd=tree)
        self.sh(
            [
                "git",
                "commit",
                "-q",
                "-m",
                f"{card.title} (#{card.number})\n\n"
                f"Built by the dev agent (adl-develop), {done.tier} tier: {done.agent}.",
            ],
            cwd=tree,
        )
        self.sh(["git", "push", "-q", "-u", "origin", branch], cwd=tree)

    def open_pr(
        self,
        tree: Path,
        branch: str,
        card: Card,
        steps: list[str],
        done: Attempt,
        changed: list[str],
    ) -> str:
        plan = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        files = "\n".join(f"- `{f}`" for f in changed)
        body = (
            f"Closes #{card.number}\n\n**Tier:** {done.tier} — `{done.agent}`, "
            f"{done.rounds} round(s), {done.tokens:,} tokens reported.\n\n"
            "Built by the dev agent (`adl-develop`); ruff, mypy and pytest passed in its "
            f"worktree.\n\n## Plan (orchestrator, reviewed)\n{plan}\n\n## Files\n{files}\n\n"
            "An agent's change: a reviewer reads it before the merge."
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


def brief(card: Card, body: str, steps: list[str], checklist: bool = True) -> str:
    """The coder's message, ending with the compact engineering checklist (`AGENT_CHECKLIST`,
    docs/engineering/checklist.md). The benchmark passes no steps: it measures the coder alone,
    and `checklist=False` for its `--guides none` (the brief round 1 had, before the guides)."""
    plan = "Reviewed plan:\n" + "\n".join(f"- {s}" for s in steps) + "\n\n" if steps else ""
    return (
        f"Implement GitHub issue #{card.number}: {card.title}\n\n{body}\n\n"
        f"{plan}"
        "Repository rules: Python 3.12+, ruff (line length 100), mypy strict on src/, tests in "
        "tests/ with pytest and no network (use fakes). Pure functions take `now` instead of "
        "calling the clock. Never change files under src/agentic_daytrade_lab/trading/ or "
        "docs/product/. Code a junior developer can read, with docstrings that say why. "
        "Write the change now: create a new file by replying with its whole listing, and never "
        "ask for a file to be added to the chat." + (f"\n\n{AGENT_CHECKLIST}" if checklist else "")
    )


def brt(when: datetime) -> str:
    """`05:00`: a time for the owner, in BRT (UTC-3)."""
    return when.astimezone(BRT).strftime("%H:%M")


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
        rounds=settings.max_attempts,
        logs=Path.cwd() / ".adl" / "develop" / "logs",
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
    parser.add_argument(
        "--claude", type=Path, default=DEFAULT_CLAUDE, help="Claude Code, for the premium step"
    )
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
        graph, meter, trace = open_graph(settings, conn)
        premium = premium_for(settings, meter.ledger, run, args.claude)
        developer = Developer(
            setup_for(settings, args.aider), board, graph, run, premium, ledger=meter.ledger
        )
        while True:
            for result in tick(board, developer, parallel, args.issue):
                print(f"#{result.number} → {result.status}: {result.detail}")
            trace.flush()
            if not args.watch or args.issue:
                return
            time.sleep(args.watch * 60)


if __name__ == "__main__":
    main()
