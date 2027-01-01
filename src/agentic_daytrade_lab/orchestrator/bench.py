"""`adl-bench`: the ADR 0005 benchmark. Replay closed issues through each coding option.

    adl-bench --issue 20 --issue 22 ... --dry-run          # the tasks it found, nothing run
    adl-bench --issue 20 --issue 22 ...                    # Aider on Gemini and Ollama
    adl-bench --issue 20 ... --option claude-code          # Claude Code too (the subscription)
    adl-bench --issue 20 ... --skip-done                   # only the pairs not in runs.jsonl yet

For each closed issue: the pull request that closed it, and the commit `main` was at just before
that merge. For each option, in a fresh worktree at that commit, the coder gets the issue (no
orchestrator plan: this measures the coder alone) and the same coding step as `adl-develop`
(`orchestrator/coding.py`). Then:
- **passed**: a non-empty change and the repo's checks (ruff, mypy, pytest) pass;
- **reference tests**: the merged PR's own test files are put over the change and the checks run
  again, as a stricter second column (the agent may name things differently and still be right).

Each run is appended to `runs.jsonl` as it ends, so a long benchmark can be stopped and read;
`results.md` holds the summary per option (pass rate, attempts, tokens, time) and every run, for
all the runs in the folder: options run on different days add up. `--skip-done` leaves out the
(issue, option) pairs `runs.jsonl` already holds, so a benchmark stopped at dawn
(`scripts/bench-night.sh`, #124) resumes the next night where it stopped.
The Claude Code option runs only when named, and is not counted in the premium daily cap.

`--guides` (#425, repeat it to run several) says what the coder gets of the repo's guidelines,
so rounds can be compared:
- `none`: the brief alone, without the checklist: what round 1's brief was;
- `checklist`: the compact checklist that ends every brief (`AGENT_CHECKLIST`), nothing else;
- `agents` (the default): the checklist, plus today's AGENTS.md (from `origin/main`) committed in
  the worktree before the coder starts, read by Aider (`--read`) and named in the brief. An old
  base commit has no AGENTS.md, so without this the coder would never see it. Being committed,
  it is not the coder's change: "no file changed" still fails a run that only has it.
The full `docs/engineering/` guides (~23k tokens) do not fit a local 7B model's context, so the
benchmark gives AGENTS.md, which points to them.
Rows recorded before `--guides` existed (round 1, 18 Dec 2026) read as `none`: no guidelines.
Aider's chat transcript of each run is kept in `logs/` (`<issue>-<option>-<guides>.md`).

Free tiers only (ADR 0011): `aider-groq` was removed on 2026-12-31. It can no longer run, but its
round 1 rows in `runs.jsonl` stay in `results.md` as history, labelled as removed.
"""

import argparse
import json
import logging
import sys
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import REPO, Card, Shell, run
from agentic_daytrade_lab.orchestrator.coding import (
    DEFAULT_CLAUDE,
    RATE_LIMITED,
    AiderCoder,
    ClaudeCoder,
    Coder,
    run_checks,
)
from agentic_daytrade_lab.orchestrator.develop import DEFAULT_AIDER, aider_env, brief

log = logging.getLogger(__name__)

# Flash-Lite: 15 requests a minute and 500 a day on the free tier, against Flash's 5 and 20.
# Ollama left the coding chain on 2027-01-01 (ADR 0011): it runs only when named, for its history.
FREE_OPTIONS = ("aider-gemini", "aider-gemini-lite")
OPTIONS = (*FREE_OPTIONS, "aider-ollama", "claude-code")
# Options that can no longer run, and the day they went (ADR 0011). Their old rows are history.
REMOVED_OPTIONS = {"aider-groq": "2026-12-31"}
GUIDES = ("none", "checklist", "agents")
GUIDE_FILES = ("AGENTS.md",)  # what `--guides agents` puts in the worktree and Aider's context
GUIDES_NOTE = (
    "AGENTS.md, at the repository root, holds the rules for coding agents on this repository and "
    "points to the engineering guides in docs/engineering/: read it before you change anything."
)


@dataclass(frozen=True)
class Task:
    """A closed issue, and the merged pull request that solved it."""

    number: int
    title: str
    body: str
    pr: int
    base: str  # main just before the merge: where the coder starts
    merge: str  # the merge commit: where the reference tests come from
    tests: tuple[str, ...]  # test files the PR added or changed


@dataclass(frozen=True)
class Row:
    issue: int
    option: str
    agent: str
    passed: bool
    reference_passed: bool | None  # None: not run (the change failed, or the PR had no tests)
    rounds: int
    tokens: int
    seconds: float
    note: str = ""
    guides: str = "none"  # none (round 1, before #425), checklist or agents: see --guides


def resolve(sh: Shell, repo: Path, number: int) -> Task:
    """The task for a closed issue: its closing PR, the base commit and the PR's test files."""
    issue = json.loads(
        sh(
            [
                "gh",
                "issue",
                "view",
                str(number),
                "-R",
                REPO,
                "--json",
                "title,body,closedByPullRequestsReferences",
            ]
        )
    )
    refs = issue.get("closedByPullRequestsReferences") or []
    if not refs:
        raise ValueError(f"#{number} was not closed by a pull request")
    pr_number = int(refs[0]["number"])
    pr = json.loads(
        sh(["gh", "pr", "view", str(pr_number), "-R", REPO, "--json", "mergeCommit,files"])
    )
    merge = (pr.get("mergeCommit") or {}).get("oid")
    if not merge:
        raise ValueError(f"#{number}: pull request #{pr_number} is not merged")
    base = sh(["git", "rev-parse", f"{merge}^1"], cwd=repo).strip()
    tests = tuple(
        f["path"] for f in pr.get("files") or [] if str(f.get("path", "")).startswith("tests/")
    )
    return Task(number, issue["title"], issue.get("body") or "", pr_number, base, merge, tests)


def coder_for(
    option: str,
    settings: Settings,
    sh: Shell,
    aider: Path,
    claude: Path,
    read: Sequence[str] = (),
) -> Coder:
    """The coder one option names; the same classes `adl-develop` uses. `read`: Aider's files."""
    rounds, env = settings.max_attempts, aider_env(settings)
    models = {
        "aider-gemini": f"gemini/{settings.gemini_model}",
        "aider-gemini-lite": f"gemini/{settings.gemini_lite_model}",
        "aider-ollama": f"ollama_chat/{settings.ollama_model}",
    }
    if option in models:
        # Ollama's 7B answers in ``` fences whatever Aider asks (#425): see THREE_BACKTICKS.
        three = option == "aider-ollama"
        return AiderCoder(aider, models[option], env, sh, rounds, read=read, three_backticks=three)
    if option == "claude-code":
        return ClaudeCoder(claude, settings.premium_model, settings.premium_max_turns, sh)
    if option in REMOVED_OPTIONS:
        raise ValueError(removed_message(option))
    raise ValueError(f"unknown option {option!r}; one of {', '.join(OPTIONS)}")


class Bench:
    """Replays tasks through coders, one worktree per (task, option), and records each run."""

    def __init__(
        self,
        repo: Path,
        python: Path,
        sh: Shell,
        out: Path,
        guides: str = "checklist",
        guides_ref: str = "origin/main",
    ) -> None:
        if guides not in GUIDES:
            raise ValueError(f"unknown guides {guides!r}; one of {', '.join(GUIDES)}")
        self.repo, self.python, self.sh, self.out = repo, python, sh, out
        self.guides, self.guides_ref = guides, guides_ref

    def add_guides(self, tree: Path) -> None:
        """Today's AGENTS.md, committed in the worktree: there for the coder, not its change."""
        self.sh(["git", "checkout", self.guides_ref, "--", *GUIDE_FILES], cwd=tree)
        self.sh(
            [
                "git",
                "-c",
                "user.name=adl-bench",
                "-c",
                "user.email=adl-bench@localhost",
                "commit",
                "-q",
                "--no-verify",
                "--allow-empty",  # a recent base commit may hold the same AGENTS.md already
                "-m",
                f"adl-bench: the guidelines of {self.guides_ref}",
            ],
            cwd=tree,
        )

    def run_one(self, task: Task, option: str, coder: Coder) -> Row:
        tree = self.repo.parent / f"adl-bench-{task.number}-{option}"
        if tree.exists():  # left by a run that was stopped (the night ended): start it clean
            self.sh(["git", "worktree", "remove", "--force", str(tree)], cwd=self.repo)
        self.sh(["git", "worktree", "add", "-q", "--detach", str(tree), task.base], cwd=self.repo)
        try:
            self.sh([str(self.python), "-m", "venv", ".venv"], cwd=tree)
            body = task.body
            if self.guides == "agents":
                self.add_guides(tree)
                body = f"{body}\n\n{GUIDES_NOTE}"
            card = Card(task.number, task.title, "Done", "P1", ())
            if isinstance(coder, AiderCoder):  # the transcript, kept after the worktree goes
                logs = self.out / "logs"
                logs.mkdir(parents=True, exist_ok=True)
                coder.history = (logs / f"{task.number}-{option}-{self.guides}.md").absolute()
            message = brief(card, body, [], checklist=self.guides != "none")
            attempt = coder.attempt(tree, message)
            reference = None
            if attempt.passed and task.tests:
                self.sh(["git", "checkout", task.merge, "--", *task.tests], cwd=tree)
                reference = run_checks(self.sh, tree) is None
            return Row(
                task.number,
                option,
                attempt.agent,
                attempt.passed,
                reference,
                attempt.rounds,
                attempt.tokens,
                round(attempt.seconds, 1),
                "" if attempt.passed else note_for(attempt.feedback),
                self.guides,
            )
        finally:
            self.sh(["git", "worktree", "remove", "--force", str(tree)], cwd=self.repo)

    def run(
        self,
        tasks: Sequence[Task],
        coders: dict[str, Coder],
        done: Collection[tuple[int, str, str]] = (),
    ) -> list[Row]:
        """Each task with each coder, except the (issue, option, guides) runs in `done`."""
        self.out.mkdir(parents=True, exist_ok=True)
        rows = []
        limited: set[str] = set()  # options the provider refused for quota in this run
        for task in tasks:
            for option, coder in coders.items():
                if (task.number, option, self.guides) in done:
                    log.info("#%d with %s: already in runs.jsonl", task.number, option)
                    continue
                if option in limited:  # the quota is spent: the next night runs it
                    log.info(
                        "#%d with %s: skipped, %s earlier in this run",
                        task.number,
                        option,
                        RATE_LIMITED,
                    )
                    continue
                log.info("#%d with %s", task.number, option)
                try:
                    row = self.run_one(task, option, coder)
                except RuntimeError as err:  # the worktree or the venv failed: not the coder
                    row = Row(
                        task.number,
                        option,
                        coder.name,
                        False,
                        None,
                        0,
                        0,
                        0.0,
                        str(err),
                        self.guides,
                    )
                if is_rate_limited(row):
                    limited.add(option)
                rows.append(row)
                with (self.out / "runs.jsonl").open("a") as f:
                    f.write(json.dumps(asdict(row)) + "\n")
        # The table covers every run in this folder, so options run on different days add up.
        (self.out / "results.md").write_text(results_table(load_rows(self.out / "runs.jsonl")))
        return rows


def is_rate_limited(row: Row) -> bool:
    """The provider refused for quota: no result about the model, so it is run again."""
    return row.note.startswith(RATE_LIMITED)


def note_for(feedback: str) -> str:
    """The table's note: the failure's last line, or "rate limited: …" kept whole and short."""
    if feedback.startswith(RATE_LIMITED):
        return feedback.splitlines()[0][:120]
    return last_line(feedback)


def done_pairs(path: Path) -> set[tuple[int, str, str]]:
    """The (issue, option, guides) runs already recorded; none when there is no runs.jsonl yet.

    Guides is part of the key, so a round with the guidelines runs next to round 1's rows.
    A rate-limited row is not done: the provider refused, the model did no work.
    """
    if not path.exists():
        return set()
    return {(r.issue, r.option, r.guides) for r in load_rows(path) if not is_rate_limited(r)}


def scored(rows: Sequence[Row]) -> list[Row]:
    """The rows the summary counts: the last run per (issue, option, guides), rate limits out.

    A rate-limited run is not the model's result, and a later run of the same pair replaces it.
    """
    last = {(r.issue, r.option, r.guides): r for r in rows if not is_rate_limited(r)}
    return list(last.values())


def load_rows(path: Path) -> list[Row]:
    return [Row(**json.loads(line)) for line in path.read_text().splitlines() if line.strip()]


def last_line(text: str) -> str:
    """The last non-empty line of a failure, short: the table's note."""
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1].strip()[:120] if lines else ""


def removed_message(option: str) -> str:
    return (
        f"{option} was removed on {REMOVED_OPTIONS[option]} (ADR 0011: free tiers only); "
        f"its old rows stay in results.md as history. Options: {', '.join(OPTIONS)}"
    )


def option_label(option: str) -> str:
    """The option as the table shows it: a removed one says so, e.g. `aider-groq (removed …)`."""
    removed = REMOVED_OPTIONS.get(option)
    return f"{option} (removed {removed})" if removed else option


def results_table(rows: Sequence[Row]) -> str:
    """The summary per option, then every run, as Markdown for ADR 0005."""
    lines = [
        "# ADR 0005 benchmark",
        "",
        "| Option | Guides | Issues | Pass rate | Reference tests | Mean attempts | Tokens "
        "| Mean time (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    counted = scored(rows)
    groups = list(dict.fromkeys((r.option, r.guides) for r in counted))
    for option, guides in groups:
        mine = [r for r in counted if (r.option, r.guides) == (option, guides)]
        n = len(mine)
        passed = sum(r.passed for r in mine)
        checked = [r for r in mine if r.reference_passed is not None]
        reference = (
            f"{sum(bool(r.reference_passed) for r in checked)}/{len(checked)}" if checked else "n/a"
        )
        lines.append(
            f"| {option_label(option)} | {guides} | {n} | {passed}/{n} ({passed / n:.0%}) | "
            f"{reference} | "
            f"{sum(r.rounds for r in mine) / n:.1f} | {sum(r.tokens for r in mine):,} | "
            f"{sum(r.seconds for r in mine) / n:.0f} |"
        )
    lines += [
        "",
        "## Runs",
        "",
        "| Issue | Option | Guides | Agent | Passed | Reference tests | Attempts | Tokens "
        "| Time (s) | Note |",
        "|---|---|---|---|---|---|---:|---:|---:|---|",
    ]
    for r in rows:
        ref = "n/a" if r.reference_passed is None else ("yes" if r.reference_passed else "no")
        note = r.note.replace("|", "\\|")
        lines.append(
            f"| #{r.issue} | {option_label(r.option)} | {r.guides} | `{r.agent}` | "
            f"{'yes' if r.passed else 'no'} | {ref} | "
            f"{r.rounds} | {r.tokens:,} | {r.seconds:.0f} | {note} |"
        )
    lines += [
        "",
        "Passed: a non-empty change and ruff, mypy and pytest pass. Reference tests: the merged "
        "PR's own test files over the change, checked again. Tokens as each tool reports them. "
        "Guides: none (no guidelines: the brief alone), checklist (the compact checklist in the "
        "brief), agents "
        '(the checklist and AGENTS.md). A "rate limited" run (the provider refused for its '
        "free quota) is listed but not counted, and the next night runs that pair again.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, sh: Shell = run) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--issue", type=int, action="append", default=[], required=True, help="a closed issue"
    )
    parser.add_argument(
        "--option",
        action="append",
        choices=(*OPTIONS, *REMOVED_OPTIONS),  # a removed one is refused below, with the reason
        help=f"repeat for several (default: {', '.join(FREE_OPTIONS)}; claude-code only if named)",
    )
    parser.add_argument("--out", type=Path, default=Path(".adl/bench"))
    parser.add_argument("--aider", type=Path, default=DEFAULT_AIDER)
    parser.add_argument("--claude", type=Path, default=DEFAULT_CLAUDE)
    parser.add_argument(
        "--guides",
        action="append",
        choices=GUIDES,
        help="repeat for several, run in turn. none: the brief alone; checklist: plus the "
        "compact checklist; agents (default): plus today's AGENTS.md",
    )
    parser.add_argument("--dry-run", action="store_true", help="resolve the tasks, run nothing")
    parser.add_argument(
        "--skip-done",
        action="store_true",
        help="leave out the (issue, option) pairs runs.jsonl already holds (resume)",
    )
    args = parser.parse_args(argv)
    for option in args.option or ():
        if option in REMOVED_OPTIONS:
            parser.error(removed_message(option))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    settings = Settings()
    repo = Path.cwd()
    options = args.option or list(FREE_OPTIONS)
    guides_list = list(dict.fromkeys(args.guides or ["agents"]))
    done = done_pairs(args.out / "runs.jsonl") if args.skip_done else set()
    left = {
        g: [n for n in args.issue if any((n, o, g) not in done for o in options)]
        for g in guides_list
    }
    if not any(left.values()):
        print("nothing left: every (issue, option) pair is in runs.jsonl")
        return
    sh(["git", "fetch", "-q", "origin"], cwd=repo)
    resolved: dict[int, Task] = {}
    for n in dict.fromkeys(n for issues in left.values() for n in issues):
        resolved[n] = t = resolve(sh, repo, n)
        print(f"#{t.number} ← PR #{t.pr}, base {t.base[:9]}, {len(t.tests)} test file(s)")
    if args.dry_run:
        print(f"options: {', '.join(options)}; guides: {', '.join(guides_list)}; nothing run")
        return
    # The guidelines as main has them now, pinned for the whole run (main may move overnight).
    guides_ref = sh(["git", "rev-parse", "origin/main"], cwd=repo).strip()
    for guides in guides_list:
        if not left[guides]:
            continue
        read = GUIDE_FILES if guides == "agents" else ()
        coders = {o: coder_for(o, settings, sh, args.aider, args.claude, read) for o in options}
        bench = Bench(repo, Path(sys.executable), sh, args.out, guides, guides_ref)
        bench.run([resolved[n] for n in left[guides]], coders, done)
    print(f"results: {args.out / 'results.md'}")


if __name__ == "__main__":
    main()
