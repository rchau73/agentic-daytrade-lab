"""The coding step (#31, ADR 0005): who writes the change in a worktree, and when Claude may.

Two coders share one interface (`Coder.attempt(tree, message) -> Attempt`), so `adl-develop`
and the benchmark (`adl-bench`) run exactly the same code:

- `AiderCoder`, the free tier: Aider on one free model, up to `rounds` rounds
  (`ADL_MAX_ATTEMPTS`). After a round whose change fails the repo's checks, the next round gets
  the test output as feedback and fixes the same tree. Out of rounds: the tree is reset for the
  next model.
- `ClaudeCoder`, the premium tier: Claude Code headless (`claude -p`), one run capped by
  `--max-turns`, a smaller model (`ADL_PREMIUM_MODEL`), and tools limited to the worktree.

`Premium` is the gate in front of `ClaudeCoder`: off unless `ADL_PREMIUM_ENABLED=true`, and at
most `ADL_PREMIUM_RUNS_PER_DAY` runs a UTC day, counted in the `.adl` ledger. Above the cap it
returns the reason and Claude is never called.
"""

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import Shell
from agentic_daytrade_lab.orchestrator.budget import Ledger, utc_day, utc_now

log = logging.getLogger(__name__)

Tier = Literal["free", "premium"]

# What CI runs, in the worktree's own environment. The install comes first so a story that adds
# a dependency (sentence-transformers, nautilus_trader…) is checked with it.
CHECKS = (
    ".venv/bin/pip install -q -e '.[dev]' && .venv/bin/ruff check . && "
    ".venv/bin/ruff format --check . && .venv/bin/mypy src && .venv/bin/pytest -q -x"
)
FEEDBACK_CHARS = 3_000  # the tail of a failed check fed back to the next round

# The compact engineering checklist (docs/engineering/checklist.md), sent in every coder's brief
# so a small local model has the repository's rules in its context. A test keeps it identical to
# the doc's compact block: change both together. About 750 tokens: Groq's free tier allows 8,000
# a minute, so keep it short.
AGENT_CHECKLIST = """\
ENGINEERING CHECKLIST (docs/engineering/). Every item must hold before you finish.
SCOPE
- One issue, the smallest change that solves it. No refactor, rename or reformat of code the
  issue does not need.
- Never change src/agentic_daytrade_lab/trading/ (the rules; constitution.py is tier 1) or
  docs/product/ without the owner's merged decision. Stop and say so.
- Never read, print or commit .env, keys or tokens. Never run docker, deploy, restart the bot,
  merge or push to main.
ARCHITECTURE
- trading/ is pure: no files, network, env, randomness or clock. The caller passes now (aware
  UTC datetime); never datetime.now() in a rule.
- I/O lives in the shell: bot/, execution/, data/ stores and recorders, monitor/, the CLIs.
- The bot never imports research/. The monitor never places orders or holds the trading key.
- Depend on a small Protocol (like Shell in orchestrator/board.py) when a test needs a fake.
CODE
- Type every function; mypy --strict src passes. No Any outside a JSON boundary, and no
  type-ignore comment without its error code and a reason.
- Small functions that return values. Frozen dataclasses inside; pydantic models at boundaries
  (settings, HTTP, files, LLM replies).
- No module-level mutable state, no metaprogramming, no new dependency without a reason in the
  PR.
- Names carry units: amount_usd, pnl_btc, age_s. Docstrings say why, with the issue number.
- Errors: raise with a clear message at a boundary. Never except: pass. A loop that must go on
  uses log.exception and continues.
TESTS
- A bug fix starts with a test that fails on main. Test the pure core directly.
- No network, real keys or sleep-based waits. Use tests/fake_deribit.py, the fakes in
  tests/conftest.py, tmp_path and fixed times: datetime(2026, 12, 18, 12, 0, tzinfo=UTC).
- Never delete, skip or weaken a test to go green. Fix the code, not the checks.
PERFORMANCE AND RELIABILITY
- Nothing per tick grows with history: read only the window you need. Cache immutable reads,
  bounded.
- Never block the event loop: long sync work goes to asyncio.to_thread or is bounded per tick.
  Cap thread pools.
- Retries are bounded and journaled. Write intent to the journal before an order, so a restart
  never repeats it.
- Missing data stays missing: never fill gaps with invented values.
SECURITY
- Secrets only via config.Settings (SecretStr); never in logs, errors, prompts or URLs.
- Servers bind 127.0.0.1. A writing endpoint checks the token and Origin as monitor/manual.py
  does.
- No personal data, balances or account ids in requests to outside services.
OBSERVABILITY
- Store times in UTC. Write times for the owner in BRT.
- A new bot behaviour writes a journal event and is added to the table in bot/journal.py.
- log = logging.getLogger(__name__); info for state changes, warning when degraded, exception
  for caught errors.
FINISH: run and pass
ruff check . && ruff format --check . && mypy src && pytest -q
Frontend changed: npm run typecheck && npm run lint && npm test (in frontend/).
monitor/schema.py changed: python -m agentic_daytrade_lab.monitor.schema_ts and commit
  frontend/src/schema.ts; never edit it by hand.
"""


@dataclass(frozen=True)
class Attempt:
    """One coder's try at a card: what the PR body, the block comment and the benchmark read."""

    agent: str  # `aider gemini/gemini-flash-latest`, `claude-code sonnet`
    tier: Tier
    passed: bool  # the checks pass on a non-empty change
    rounds: int  # Aider rounds used (1 for Claude Code: its own turns are capped instead)
    tokens: int  # as the tool reports them; 0 when it reports none
    seconds: float
    feedback: str = ""  # why it failed: the checks' output tail, or the tool's error


class Coder(Protocol):
    name: str
    tier: Tier

    def attempt(self, tree: Path, message: str) -> Attempt: ...


# --- the worktree ------------------------------------------------------------------------------


def changed_files(sh: Shell, tree: Path) -> list[str]:
    """Files the change touches: tracked edits plus new files, never Aider's own."""
    changed = sh(["git", "diff", "--name-only", "HEAD"], cwd=tree).split()
    changed += sh(["git", "ls-files", "--others", "--exclude-standard"], cwd=tree).split()
    return [f for f in changed if not f.startswith(".aider")]


def run_checks(sh: Shell, tree: Path) -> str | None:
    """None when the repo's checks pass; else their output's tail (stderr folded into stdout)."""
    try:
        sh(["bash", "-c", f"{{ {CHECKS}; }} 2>&1"], cwd=tree)
    except RuntimeError as err:
        return str(err)[-FEEDBACK_CHARS:]
    return None


def reset(sh: Shell, tree: Path) -> None:
    """Back to the base commit, so the next coder starts clean."""
    sh(["git", "reset", "-q", "--hard"], cwd=tree)
    sh(["git", "clean", "-qfd"], cwd=tree)


def with_feedback(message: str, failure: str) -> str:
    return (
        f"{message}\n\nYour previous change is in the working tree, but the repository checks "
        "failed. Fix the code (not the checks) so they pass. The checks' output, last lines:\n\n"
        f"{failure}"
    )


# --- the free tier: Aider ----------------------------------------------------------------------

_AIDER_TOKENS = re.compile(r"Tokens: ([\d.,]+)([kM]?) sent, ([\d.,]+)([kM]?) received")
_SCALE = {"": 1, "k": 1_000, "M": 1_000_000}


def aider_tokens(output: str) -> int:
    """Tokens from Aider's report lines (`Tokens: 4.2k sent, 312 received.`), summed."""
    total = 0.0
    for sent, s_unit, received, r_unit in _AIDER_TOKENS.findall(output):
        total += float(sent.replace(",", "")) * _SCALE[s_unit]
        total += float(received.replace(",", "")) * _SCALE[r_unit]
    return round(total)


class AiderCoder:
    """Aider on one free model, up to `rounds` rounds with the test output as feedback."""

    tier: Tier = "free"

    def __init__(
        self,
        aider: Path,
        model: str,
        env: dict[str, str],
        shell: Shell,
        rounds: int = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.aider, self.model, self.env, self.sh = aider, model, env, shell
        self.rounds, self.clock = rounds, clock
        self.name = f"aider {model}"

    def attempt(self, tree: Path, message: str) -> Attempt:
        start, tokens, feedback, prompt = self.clock(), 0, "", message
        used = 0
        for used in range(1, self.rounds + 1):
            log.info("%s: round %d of %d", self.name, used, self.rounds)
            try:
                tokens += aider_tokens(self.sh(self.command(prompt), cwd=tree, env=self.env))
            except RuntimeError as err:  # Aider itself failed: a rate limit, a crash
                feedback = str(err)[-FEEDBACK_CHARS:]
                break
            if not changed_files(self.sh, tree):  # a refusal or a rate limit writes nothing
                feedback = "no file changed"
                break
            failure = run_checks(self.sh, tree)
            if failure is None:
                return Attempt(self.name, "free", True, used, tokens, self.clock() - start)
            feedback = failure
            prompt = with_feedback(message, failure)
        log.warning("%s did not pass: %s", self.name, feedback[-400:])
        reset(self.sh, tree)
        return Attempt(self.name, "free", False, used, tokens, self.clock() - start, feedback)

    def command(self, message: str) -> list[str]:
        return [
            str(self.aider),
            "--model",
            self.model,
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
            "1024" if self.model.startswith("groq/") else "4096",
            "--message",
            message,
        ]


# --- the premium tier: Claude Code -------------------------------------------------------------

# The only shell commands Claude may run: the repo's checks and reading git. No push, no gh,
# no network: the orchestrator commits, pushes and opens the PR itself. pip may install only the
# repo's own package as it stands (a new dependency is a change to pyproject.toml the reviewer
# sees), never an arbitrary package, because installing a package runs its code.
ALLOWED_COMMANDS = (
    ".venv/bin/pip install -q -e '.[dev]'",
    ".venv/bin/ruff *",
    ".venv/bin/mypy *",
    ".venv/bin/pytest *",
    "git status *",
    "git diff *",
)
DENIED_TOOLS = ("WebFetch", "WebSearch", "Task", "NotebookEdit")


def allowed_tools(tree: Path) -> list[str]:
    """Claude Code permission rules that keep it inside the worktree.

    `//` starts an absolute path in a rule (a single `/` would be relative to the working
    directory); an `Edit` rule also covers `Write`. Anything not listed is denied in `-p` mode
    with `--permission-mode dontAsk`, so there is no prompt to hang on and no way out.
    """
    root = "/" + str(tree.resolve()).rstrip("/")
    return [
        f"Read({root}/**)",
        f"Edit({root}/**)",
        "Glob",
        "Grep",
        *(f"Bash({c})" for c in ALLOWED_COMMANDS),
    ]


class ClaudeCoder:
    """Claude Code headless: one run in the worktree, capped by `--max-turns`."""

    tier: Tier = "premium"

    def __init__(
        self,
        claude: Path,
        model: str,
        max_turns: int,
        shell: Shell,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.claude, self.model, self.max_turns, self.sh, self.clock = (
            claude,
            model,
            max_turns,
            shell,
            clock,
        )
        self.name = f"claude-code {model}"

    def command(self, tree: Path, message: str) -> list[str]:
        return [
            str(self.claude),
            "-p",
            message,
            "--model",
            self.model,
            "--max-turns",
            str(self.max_turns),
            "--output-format",
            "json",
            "--permission-mode",
            "dontAsk",
            "--allowedTools",
            ",".join(allowed_tools(tree)),
            "--disallowedTools",
            ",".join(DENIED_TOOLS),
            "--strict-mcp-config",  # no MCP server: nothing outside the worktree
            "--no-session-persistence",
        ]

    def attempt(self, tree: Path, message: str) -> Attempt:
        start = self.clock()
        try:
            out = self.sh(self.command(tree, message), cwd=tree)
        except RuntimeError as err:
            reset(self.sh, tree)
            return Attempt(
                self.name, "premium", False, 1, 0, self.clock() - start, str(err)[-FEEDBACK_CHARS:]
            )
        tokens, error = claude_report(out)
        if error is None and not changed_files(self.sh, tree):
            error = "no file changed"
        failure = error or run_checks(self.sh, tree)
        if failure is None:
            return Attempt(self.name, "premium", True, 1, tokens, self.clock() - start)
        reset(self.sh, tree)
        return Attempt(self.name, "premium", False, 1, tokens, self.clock() - start, failure)


def claude_report(output: str) -> tuple[int, str | None]:
    """(tokens, error) from `claude -p --output-format json`: an error ends the run early."""
    try:
        report = json.loads(output)
    except ValueError:
        return 0, None  # no report to read: the checks decide
    usage = report.get("usage") or {}
    tokens = sum(
        int(usage.get(k) or 0)
        for k in (
            "input_tokens",
            "output_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    )
    if report.get("is_error"):
        return tokens, f"Claude Code stopped: {str(report.get('result', ''))[-500:]}"
    return tokens, None


# --- the premium gate --------------------------------------------------------------------------


class Premium:
    """At most `runs_per_day` Claude Code runs a UTC day, counted in the ledger.

    A run is counted before the call, so a crash mid-run still uses the slot.
    """

    def __init__(
        self,
        coder: Coder,
        ledger: Ledger,
        runs_per_day: int,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.coder, self.ledger, self.runs_per_day, self.clock = coder, ledger, runs_per_day, clock

    def take(self, run_id: str) -> str | None:
        """Record a run and return None, or return why the cap stops it (nothing recorded)."""
        now = self.clock()
        day = utc_day(now)
        used = self.ledger.premium_runs(day)
        if used >= self.runs_per_day:
            return (
                f"the premium cap is reached: {used} of {self.runs_per_day} Claude Code runs "
                f"on {day} (UTC, `ADL_PREMIUM_RUNS_PER_DAY`). No Claude call was made."
            )
        self.ledger.record_premium(run_id, now)
        return None


DEFAULT_CLAUDE = Path("claude")  # on PATH, signed in with the owner's subscription


def premium_for(
    settings: Settings, ledger: Ledger, shell: Shell, claude: Path = DEFAULT_CLAUDE
) -> Premium | None:
    """The premium step, or None while the owner has not turned it on (the default)."""
    if not settings.premium_enabled:
        return None
    coder = ClaudeCoder(claude, settings.premium_model, settings.premium_max_turns, shell)
    return Premium(coder, ledger, settings.premium_runs_per_day)
