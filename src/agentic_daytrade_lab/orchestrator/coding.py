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
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import Shell
from agentic_daytrade_lab.orchestrator.budget import Ledger, quota_note, utc_day, utc_now

log = logging.getLogger(__name__)

Tier = Literal["free", "premium"]

# What CI's check and frontend jobs run, in the agent's own copy and environment. The install
# comes first (CI's extras) so a story that adds a dependency is checked with it. The frontend
# checks run when frontend/ differs from main; Playwright (e2e) and the ml job stay CI-only.
# A tree without frontend/ or without the schema generator (an old commit the benchmark replays
# from, #425) skips that check: it has nothing to check, and `cd frontend` would fail every run.
SCHEMA_CHECK = (
    "{ [ ! -f src/agentic_daytrade_lab/monitor/schema_ts.py ] || "
    ".venv/bin/python -m agentic_daytrade_lab.monitor.schema_ts --check; }"
)
FRONTEND_CHECK = (
    "{ [ ! -d frontend ] || "
    '{ [ -z "$(git status --porcelain -- frontend/)" ] && '
    "git diff --quiet origin/main -- frontend/; } || "
    "(cd frontend && npm ci --no-audit --no-fund && npm run typecheck && npm run lint && "
    "npm test); }"
)
# A coder's edit can make a test wait forever (#425: a loop that never ends held the benchmark
# for over an hour). The tests get a time limit; a timeout is a failed check whose last line says
# so, and `timeout` exits 124 for it. The whole suite takes a few minutes even on a busy machine.
TEST_TIMEOUT_S = 900


def timed(cmd: str, seconds: int) -> str:
    """`cmd` stopped after `seconds`, failing with a last line that names the timeout."""
    return (
        f"( timeout {seconds} {cmd} || {{ s=$?; [ $s -ne 124 ] || "
        f"echo 'timed out after {seconds} s: {cmd}'; exit $s; }} )"
    )


CHECKS = (
    ".venv/bin/pip install -q -e '.[dev,rag,monitor]' && .venv/bin/ruff check . && "
    ".venv/bin/ruff format --check . && .venv/bin/mypy src && "
    f"{timed('.venv/bin/pytest -q -x', TEST_TIMEOUT_S)} && "
    f"{SCHEMA_CHECK} && {FRONTEND_CHECK}"
)
FEEDBACK_CHARS = 3_000  # the tail of a failed check fed back to the next round

# The compact engineering checklist (docs/engineering/checklist.md), sent in every coder's brief
# so a small local model has the repository's rules in its context. A test keeps it identical to
# the doc's compact block: change both together. About 800 tokens (~40 lines): a local 7B
# model's context is small, so keep it short.
AGENT_CHECKLIST = """\
ENGINEERING CHECKLIST (AGENTS.md, docs/engineering/). Most important first. All must hold.
STOP: write the question on the issue and change nothing more when the change needs a new
  rule, a rule's value or a rule behaving differently (tier 1/2); the issue and the PRD
  disagree; two readings give different code; or a secret, a deploy or a migration is needed.
NEVER
- Never change src/agentic_daytrade_lab/trading/ (the rules; constitution.py is tier 1) or
  docs/product/ without the owner's merged decision, linked in the issue.
- Never read, print or commit .env, keys or tokens. Never run docker or scripts/deploy.sh,
  start or stop the bot, merge or push to main. Testnet only.
- Never delete, skip or weaken a test, or widen ALLOWED_COMMANDS, DENIED_TOOLS or PROTECTED,
  to go green. Fix the code.
- Never except: pass. Raise with a clear message; a loop that must go on uses log.exception.
- Never invent data: missing stays missing (None, no row), never 0 or the last value.
- Never hand-edit frontend/src/schema.ts: change monitor/schema.py and regenerate it.
SCOPE: one issue, the smallest change. No refactor, rename or reformat the issue does not need.
ARCHITECTURE
- trading/ is pure: no files, network, env, randomness or clock. The caller passes now (aware
  UTC datetime). I/O lives in the shell: bot/, execution/, data/ stores, monitor/, the CLIs.
- The bot never imports research/. The monitor and shadow/ never place orders.
- Nothing per tick grows with history: read only the window. Never block the event loop
  (asyncio.to_thread). Bounded retries. Journal the intent before an order; a new bot event
  goes in the bot/journal.py table.
A MERGED RULE DECISION (the issue links it)
- The new behaviour is a settings field whose default is the decision. Old scenario tests
  pin the old value with an autouse fixture naming the decision; a new test file covers the
  new rule; research replay configs keep the old default until a study replays the new one.
CODE AND TESTS
- Type every function (mypy --strict). Frozen dataclasses inside, pydantic at boundaries.
  No module-level mutable state; no new dependency without a reason in the PR.
- Names carry units (amount_usd, age_s) and use the PRD's words (B, slice, wall, C1-C13, X1-X6).
- A bug fix starts with a test that fails on main. No network, real keys or sleeps: use
  tests/fake_deribit.py, tests/conftest.py fakes, tmp_path, datetime(2026, 12, 18, tzinfo=UTC).
- Secrets only via config.Settings (SecretStr). Servers bind 127.0.0.1; a writing endpoint
  checks the token and Origin as monitor/manual.py does. No personal data to outside services.
- UI size thresholds are the owner's parameters (a select), not constants. Data in UTC;
  times written for the owner in BRT.
FINISH: run and pass (under nice -n 19 on the owner's machine)
ruff check . && ruff format --check . && mypy src && pytest -q
Frontend changed: npm run typecheck && npm run lint && npm test (in frontend/).
monitor/schema.py changed: python -m agentic_daytrade_lab.monitor.schema_ts, commit
  frontend/src/schema.ts, then the same command with --check.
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


# Aider's words when the provider refuses for quota (`aider/exceptions.py`, RateLimitError) and
# the provider's own: Gemini's RESOURCE_EXHAUSTED, an HTTP 429. Aider retries for about a minute,
# then gives up and writes nothing: that is the free quota, not the model's work.
RATE_LIMITED = "rate limited"
_RATE_LIMIT = re.compile(
    r"rate limited you|RateLimitError|RESOURCE_EXHAUSTED|\b429\b|exceeded your current quota",
    re.IGNORECASE,
)


def rate_limited(output: str) -> bool:
    """True when Aider's output says the provider refused for its rate limit or quota."""
    return bool(_RATE_LIMIT.search(output))


# Aider's "whole" format fences each file listing with the first fence no file in the chat holds:
# a file with a ``` line in it (AGENTS.md, a docstring with an example) makes it ````. A 7B model
# often answers with ``` anyway; Aider then finds no listing, applies nothing and says nothing
# (#425: every Ollama run "no file changed"). Such a reply holds code, so the next round says why.
_FENCED = re.compile(r"^```", re.MULTILINE)
FORMAT_HINT = (
    "Your previous reply changed no file: Aider could not read its file listings. Reply again "
    "with every file you change as a file listing exactly as the instructions say: the file's "
    "path alone on one line, then the opening fence the instructions name (four backticks "
    "```` when they say so, three are then not read), the entire file, and the closing fence."
)


def with_format_hint(message: str) -> str:
    return f"{message}\n\n{FORMAT_HINT}"


# A reply that asks for files instead of writing code (#425, #382: "Please add these files to
# the chat"). Each round is a new Aider process, so a file Aider added in one round is gone in the
# next, and a file that does not exist yet cannot be added at all: the model waits, nothing
# changes. The next round starts with the existing files in the chat (owner-only ones read-only)
# and says the new ones are created by writing them.
_ASKS_FOR_FILES = re.compile(
    r"add (?:these|the following|those|them|the|this|that)?\s*files? to the chat"
    r"|Add file to the chat\?|Only \d+ reflections allowed",
    re.IGNORECASE,
)
_PATH = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.(?:py|pyi|md|ts|tsx|js|json|toml|ya?ml|sh|txt|css))\b"
)
MAX_ADDED_FILES = 10  # the repo map plus whole files: keep the context a free model can take
# Files the coder may read but not edit: the owner's (`develop.PROTECTED` blocks a pull request
# that changes them anyway). Kept here too so this module does not import the developer.
READ_ONLY = ("src/agentic_daytrade_lab/trading/", "docs/product/", ".github/", "AGENTS.md")


def asks_for_files(output: str) -> bool:
    """True when Aider's output shows the model asked for files instead of changing them."""
    return bool(_ASKS_FOR_FILES.search(output))


def requested_files(output: str, tree: Path) -> tuple[list[str], list[str]]:
    """The paths the reply names: those in the tree (to add to the chat) and the new ones."""
    names = list(dict.fromkeys(m.lstrip("./") for m in _PATH.findall(output)))
    existing = [n for n in names if (tree / n).is_file()][:MAX_ADDED_FILES]
    new = [n for n in names if "/" in n and not (tree / n).exists()][:MAX_ADDED_FILES]
    return existing, new


def with_files_hint(message: str, existing: Sequence[str], new: Sequence[str]) -> str:
    hint = "Your previous reply changed no file: it asked for files instead of writing them."
    if existing:
        hint += f" These files are now in the chat: {', '.join(existing)}."
    if new:
        hint += (
            f" These do not exist yet and cannot be added: {', '.join(new)}. Create each one "
            "by replying with its complete file listing."
        )
    hint += " Do not ask for files to be added again: write the change now."
    return f"{message}\n\n{hint}"


# The hint is not enough for a 7B model (#56: three rounds, ``` every time), so for Ollama Aider
# runs through this launcher, which keeps the ``` fence whatever the chat files hold. The cost: a
# file whose own lines start with ``` cannot be rewritten whole; its listing ends early, and the
# checks fail on it, visibly. Aider's own code is unchanged; only its fence choice is.


# Aider adds every file a message names to the chat, and `--yes-always` accepts: on #463 the brief
# (the story, the plan and the checklist) named 9 files, `trading/constitution.py` and
# `scripts/deploy.sh` among them, about 82k tokens a request, which spent Gemini's free quota and
# distracted the model. Aider now starts with the files the story names (`story_files`) and adds
# nothing for a mention; a file the model asks for comes in the next round (`requested_files`).
NO_MENTIONS = "Coder.check_for_file_mentions = lambda self, content: None\n"


def launcher(three_backticks: bool) -> str:
    """The `-c` script Aider runs through: no files added for a mention, and for a small
    local model the ``` fence (THREE_BACKTICKS)."""
    fence = "Coder.choose_fence = lambda self: setattr(self, 'fence', ('```', '```'))\n"
    return (
        "import sys\n"
        "from aider.coders.base_coder import Coder\n"
        + NO_MENTIONS
        + (fence if three_backticks else "")
        + "from aider.main import main\n"
        "sys.exit(main(sys.argv[1:]))\n"
    )


THREE_BACKTICKS = launcher(three_backticks=True)


# The parts of the brief that are not the story: their file names are rules, not work.
_NOT_WORK = re.compile(r"^\W*(?:what must not change|repository rules)", re.IGNORECASE)
PACKAGE = "src/agentic_daytrade_lab/"


def story_files(message: str, tree: Path) -> list[str]:
    """The existing files the brief's story and plan name, in order, at most MAX_ADDED_FILES.

    The compact checklist and the "What must not change" and "Repository rules" lines are left
    out: the files they name are rules to follow, not files to change. A path written from the
    package (`shadow/direction.py`) is found under `src/agentic_daytrade_lab/`.
    """
    text = message.split(AGENT_CHECKLIST)[0]
    found: list[str] = []
    for line in text.splitlines():
        if _NOT_WORK.match(line):
            continue
        for name in _PATH.findall(line):
            name = name.lstrip("./")
            for path in (name, PACKAGE + name):
                if (tree / path).is_file() and path not in found:
                    found.append(path)
                    break
    return found[:MAX_ADDED_FILES]


def aider_python(aider: Path) -> str:
    """The interpreter of Aider's own install (its script's #! line), for the launcher."""
    first = aider.read_text().splitlines()[0] if aider.exists() else ""
    if not first.startswith("#!") or " " in first.strip():
        raise RuntimeError(f"{aider}: not a script with a plain #! interpreter line")
    return first[2:].strip()


# On an error with a URL in it (a quota page asking to pay), Aider offers to open the URL, and
# `--yes-always` accepts: a browser tab per error. Python's `webbrowser` runs $BROWSER instead,
# and `true` opens nothing.
NO_BROWSER = {"BROWSER": "true"}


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
        read: Sequence[str] = (),
        history: Path | None = None,
        three_backticks: bool = False,
    ) -> None:
        self.aider, self.model, self.env, self.sh = aider, model, env, shell
        self.rounds, self.clock = rounds, clock
        self.read = tuple(read)  # files in Aider's context, read-only (`--read`), e.g. AGENTS.md
        # Aider's chat transcript, kept outside the worktree (the benchmark sets one per run);
        # None: Aider's default, inside the tree.
        self.history = history
        self.three_backticks = three_backticks  # THREE_BACKTICKS: for a small local model
        self.name = f"aider {model}"

    def attempt(self, tree: Path, message: str) -> Attempt:
        start, tokens, feedback, prompt = self.clock(), 0, "", message
        # The story's files, then any the model asks for (owner-only ones read-only).
        files: list[str] = story_files(message, tree)
        used = 0
        for used in range(1, self.rounds + 1):
            log.info("%s: round %d of %d", self.name, used, self.rounds)
            try:
                output = self.sh(
                    self.command(prompt, files), cwd=tree, env={**self.env, **NO_BROWSER}
                )
            except RuntimeError as err:  # Aider itself failed: a rate limit, a crash
                feedback = str(err)[-FEEDBACK_CHARS:]
                if rate_limited(feedback):
                    feedback = f"{RATE_LIMITED} ({quota_note(feedback)}): {feedback}"
                break
            tokens += aider_tokens(output)
            if rate_limited(output) and (note := quota_note(output)):
                # The day's quota is spent: further rounds cannot reach the model (#463: rounds
                # 2 and 3 re-ran the checks on round 1's change, unchanged).
                feedback = f"{RATE_LIMITED} ({note}): the provider's quota"
                break
            if not changed_files(self.sh, tree):  # a refusal or a rate limit writes nothing
                if rate_limited(output):
                    feedback = f"{RATE_LIMITED}: the provider's quota, no file changed"
                    break
                feedback = "no file changed"
                if used == self.rounds:
                    break
                if asks_for_files(output):
                    existing, new = requested_files(output, tree)
                    if existing or new:
                        files = list(dict.fromkeys([*files, *existing]))
                        prompt = with_files_hint(message, existing, new)
                        continue
                if not _FENCED.search(output):
                    break  # a refusal or an empty reply: another round would say the same
                prompt = with_format_hint(message)  # code it wrote but Aider could not read
                continue
            failure = run_checks(self.sh, tree)
            if failure is None:
                return Attempt(self.name, "free", True, used, tokens, self.clock() - start)
            feedback = failure
            prompt = with_feedback(message, failure)
        log.warning("%s did not pass: %s", self.name, feedback[-400:])
        reset(self.sh, tree)
        return Attempt(self.name, "free", False, used, tokens, self.clock() - start, feedback)

    def start(self) -> list[str]:
        """Aider through `launcher` in its own interpreter. Without one (not a uv or pip script),
        plain Aider, with a warning: mentions then add files again. The ``` fence needs it."""
        try:
            return [aider_python(self.aider), "-c", launcher(self.three_backticks)]
        except (OSError, RuntimeError) as err:
            if self.three_backticks:
                raise
            log.warning("%s: no launcher (%s); Aider adds files a message names", self.name, err)
            return [str(self.aider)]

    def command(self, message: str, files: Sequence[str] = ()) -> list[str]:
        start = self.start()
        return [
            *start,
            "--model",
            self.model,
            "--yes-always",
            "--no-auto-commits",
            "--no-show-model-warnings",
            "--no-check-update",
            "--no-analytics",
            "--no-gitignore",
            "--no-pretty",  # plain output: the fences stay visible to the check above
            "--chat-language",
            "English",  # else Aider follows the machine's locale (pt-BR here)
            *(("--chat-history-file", str(self.history)) if self.history else ()),
            "--auto-test",
            "--test-cmd",
            CHECKS,
            "--map-tokens",
            "4096",
            *(arg for path in self.read for arg in ("--read", path)),
            *(
                arg
                for path in files
                for arg in (("--read" if path.startswith(READ_ONLY) else "--file"), path)
            ),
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

# Claude Code reads AGENTS.md, which says to run the checks as `nice -n 19 …` with
# `PYTHONPATH=src`: here those forms are denied, so on #463 (2027-01-02) every check Claude
# tried was refused and it finished without running one. This note, sent as Claude's system
# prompt, names the forms the sandbox allows. It narrows nothing and widens nothing.
CLAUDE_SHELL = (
    "SHELL IN THIS SANDBOX: only these commands run, exactly in these forms, one at a time, "
    "from the worktree's root: "
    + "; ".join(f"`{c}`" for c in ALLOWED_COMMANDS)
    + ". The worktree has its own .venv and this process already runs under nice, so do not "
    "prefix `nice`, `PYTHONPATH=…`, `export` or `sh -c`, and do not pipe (`| tail`, `| grep`): "
    "those are denied. Use `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` (or "
    "`.venv/bin/ruff format <file>`), `.venv/bin/mypy src` and `.venv/bin/pytest -q -x`. "
    "Edit files with the Edit tool, not a `python -` script. Run the checks before you finish."
)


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
    """Claude Code headless in the worktree, each round capped by `--max-turns`.

    `rounds` > 1: a change that fails the repo's checks gets another round with their output,
    the change still in the tree, as Aider's rounds do (#382: a change blocked by one line 101
    characters long). All rounds are one premium run. The benchmark keeps one round.
    """

    tier: Tier = "premium"

    def __init__(
        self,
        claude: Path,
        model: str,
        max_turns: int,
        shell: Shell,
        clock: Callable[[], float] = time.monotonic,
        rounds: int = 1,
        report: Path | None = None,
    ) -> None:
        self.claude, self.model, self.max_turns, self.sh, self.clock = (
            claude,
            model,
            max_turns,
            shell,
            clock,
        )
        self.rounds = rounds
        self.report = (
            report  # Claude's JSON reports appended here, one line a round; None: kept nowhere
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
            "--append-system-prompt",
            CLAUDE_SHELL,
            "--strict-mcp-config",  # no MCP server: nothing outside the worktree
            "--no-session-persistence",
        ]

    def attempt(self, tree: Path, message: str) -> Attempt:
        start, tokens, prompt, failure, used = self.clock(), 0, message, "", 0
        for used in range(1, self.rounds + 1):
            log.info("%s: round %d of %d", self.name, used, self.rounds)
            try:
                out = self.sh(self.command(tree, prompt), cwd=tree)
            except RuntimeError as err:
                failure = str(err)[-FEEDBACK_CHARS:]
                break
            self.keep(out)
            spent, error = claude_report(out)
            tokens += spent
            if error is None and not changed_files(self.sh, tree):
                error = "no file changed"
            if error is not None:  # Claude stopped, or wrote nothing: another round would too
                failure = error
                break
            checks = run_checks(self.sh, tree)
            if checks is None:
                return Attempt(self.name, "premium", True, used, tokens, self.clock() - start)
            failure = checks
            prompt = with_feedback(message, checks)
        reset(self.sh, tree)
        return Attempt(self.name, "premium", False, used, tokens, self.clock() - start, failure)

    def keep(self, out: str) -> None:
        """Append Claude's report to the report file: the run's record outside the worktree."""
        if self.report is None:
            return
        self.report.parent.mkdir(parents=True, exist_ok=True)
        with self.report.open("a") as f:
            f.write(out.strip().replace("\n", " ") + "\n")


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
    coder = ClaudeCoder(
        claude,
        settings.premium_model,
        settings.premium_max_turns,
        shell,
        rounds=settings.premium_rounds,
    )
    return Premium(coder, ledger, settings.premium_runs_per_day)
