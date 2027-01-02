"""Story #31: the coding step, the capped premium step (Claude Code) and the ADR 0005 benchmark.

No network, no real Aider or Claude: a fake shell answers git, gh, Aider, `claude` and the
checks, and records every command with its working directory.
"""

import json
import re
import sqlite3
import subprocess
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.bench import (
    FREE_OPTIONS,
    GUIDES_NOTE,
    OPTIONS,
    REMOVED_OPTIONS,
    Bench,
    Row,
    Task,
    coder_for,
    done_pairs,
    load_rows,
    resolve,
    results_table,
)
from agentic_daytrade_lab.orchestrator.board import Board, Card, run
from agentic_daytrade_lab.orchestrator.budget import Ledger
from agentic_daytrade_lab.orchestrator.coding import (
    AGENT_CHECKLIST,
    ALLOWED_COMMANDS,
    CHECKS,
    CLAUDE_SHELL,
    FORMAT_HINT,
    FRONTEND_CHECK,
    NO_MENTIONS,
    SCHEMA_CHECK,
    TEST_TIMEOUT_S,
    THREE_BACKTICKS,
    AiderCoder,
    ClaudeCoder,
    Premium,
    aider_python,
    aider_tokens,
    allowed_tools,
    asks_for_files,
    changed_files,
    claude_report,
    launcher,
    premium_for,
    rate_limited,
    requested_files,
    timed,
)
from agentic_daytrade_lab.orchestrator.develop import Developer, Setup, brief
from agentic_daytrade_lab.orchestrator.state import Plan

NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
PR_URL = "https://github.com/rchau73/agentic-daytrade-lab/pull/99"
CLAUDE_OK = json.dumps(
    {"is_error": False, "result": "done", "usage": {"input_tokens": 900, "output_tokens": 100}}
)


class FakeShell:
    """Answers the commands the agents run; `checks` says how each run of the checks ends.

    `checks`: one entry per run of the checks, in order: None passes, a string fails with it
    as the output. When the list runs out, the checks pass.
    """

    def __init__(
        self,
        checks: Sequence[str | None] = (),
        changed: str = "src/x.py\n",
        claude_changed: str | None = None,
        claude_out: str = CLAUDE_OK,
    ) -> None:
        self.calls: list[tuple[list[str], Path | None, dict[str, str] | None]] = []
        self.checks = list(checks)
        self.changed = changed
        self.claude_changed = claude_changed
        self.claude_out = claude_out

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        cmd = list(cmd)
        self.calls.append((cmd, cwd, env))
        if cmd[:2] == ["bash", "-c"]:
            result = self.checks.pop(0) if self.checks else None
            if result is not None:
                raise RuntimeError(f"bash -c failed: {result}")
            return ""
        if cmd[0].endswith("claude"):
            if self.claude_changed is not None:
                self.changed = self.claude_changed
            return self.claude_out
        if cmd[0].endswith("aider") or cmd[1:3] == [
            "-c",
            THREE_BACKTICKS,
        ]:  # Aider, or its launcher
            return "Tokens: 4.2k sent, 300 received. Cost: $0.00 message\n"
        if cmd[:3] == ["git", "diff", "--name-only"]:
            return self.changed
        if cmd[:3] == ["gh", "pr", "create"]:
            return PR_URL + "\n"
        if cmd[:3] == ["gh", "issue", "view"]:
            return "the story body"
        return ""

    def ran(self, *words: str) -> list[list[str]]:
        return [c for c, _, _ in self.calls if all(w in " ".join(c) for w in words)]

    def claude_calls(self) -> list[tuple[list[str], Path | None]]:
        return [(c, cwd) for c, cwd, _ in self.calls if c[0].endswith("claude")]


class FakeGraph:
    def invoke(self, payload: Any, config: Any) -> dict[str, Any]:
        return {"plan": Plan(steps=["add the function", "add a test"], confidence=0.9)}


MODELS = ("gemini/gemini-flash-latest", "ollama_chat/qwen2.5-coder:7b")
FAIL = "E   assert 1 == 2\nFAILED tests/test_x.py::test_x"


def settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def ledger() -> Ledger:
    return Ledger(sqlite3.connect(":memory:"))


def premium(shell: FakeShell, store: Ledger, cap: int = 2, now: datetime = NOON) -> Premium:
    coder = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell)
    return Premium(coder, store, cap, clock=lambda: now)


def developer(shell: FakeShell, premium: Premium | None = None, rounds: int = 2) -> Developer:
    setup = Setup(Path("/r/main"), Path("/py"), Path("/aider"), MODELS, {}, rounds)
    return Developer(setup, Board(shell), FakeGraph(), shell, premium)


def statuses(shell: FakeShell) -> list[str]:
    return [c[-1] for c in shell.ran("item-edit", "Status")]


def pr_body(shell: FakeShell) -> str:
    (create,) = shell.ran("gh", "pr", "create")
    return create[create.index("--body") + 1]


def story(n: int = 31) -> Card:
    return Card(n, "[E7] Coding node", "Ready", "P1", ("story",))


def all_fail() -> list[str | None]:
    """Every free round fails the checks (2 models x 2 rounds)."""
    return [FAIL] * 4


# --- the issue's scenarios ---------------------------------------------------------------------


def test_a_free_model_builds_a_story():
    # Given a Ready story with a plan
    shell = FakeShell()
    # When the code node runs on the free tier
    result = developer(shell).build(story())
    # Then a PR is opened with the tests passing and the tier recorded in its body
    assert result.status == "In review" and result.detail == PR_URL
    assert shell.ran("bash", "-c", CHECKS)
    body = pr_body(shell)
    assert "**Tier:** free" in body and "`aider gemini/gemini-flash-latest`" in body
    assert not shell.claude_calls()


def test_the_premium_cap():
    # Given the day's premium runs are used up
    store = ledger()
    store.record_premium("dev-1", NOON - timedelta(hours=3))
    store.record_premium("dev-2", NOON - timedelta(hours=1))
    shell = FakeShell(checks=all_fail())
    # When the free attempts fail
    result = developer(shell, premium(shell, store, cap=2)).build(story())
    # Then the card moves to Blocked with the reason, and no Claude call is made
    assert result.status == "Blocked"
    assert statuses(shell) == ["In progress", "Blocked"]
    assert "premium cap is reached: 2 of 2" in result.detail
    assert "No Claude call was made" in result.detail
    assert not shell.claude_calls()
    assert not shell.ran("gh", "pr", "create")
    assert store.premium_runs(NOON.date()) == 2  # a refused run is not counted


# --- the premium step --------------------------------------------------------------------------


def test_premium_is_on_by_default_with_a_daily_cap(monkeypatch):
    # The third coding step after Gemini Flash and Flash-Lite (the owner, 2027-01-01).
    monkeypatch.delenv("ADL_PREMIUM_ENABLED", raising=False)
    s = settings()
    assert s.premium_enabled is True and s.premium_runs_per_day == 2
    on = premium_for(s, ledger(), FakeShell(), Path("/c"))
    assert on is not None and on.runs_per_day == 2


def test_premium_turned_off_never_calls_claude():
    s = settings(premium_enabled=False)
    shell = FakeShell(checks=all_fail())
    off = premium_for(s, ledger(), shell)
    assert off is None
    result = developer(shell, off).build(story())
    assert result.status == "Blocked"
    assert "premium step is off" in result.detail and "ADL_PREMIUM_ENABLED" in result.detail
    assert not shell.claude_calls()


def test_no_google_key_goes_straight_to_the_premium_step_and_says_why():
    shell = FakeShell(checks=all_fail())
    setup = Setup(Path("/r/main"), Path("/py"), Path("/aider"), (), {}, 2)
    result = Developer(setup, Board(shell), FakeGraph(), shell, None).build(story())
    assert result.status == "Blocked"
    assert "No free model is configured" in result.detail and "GOOGLE_API_KEY" in result.detail
    assert not shell.ran("/aider", "--model")


def test_the_owner_turns_premium_on_with_a_setting():
    shell = FakeShell()
    on = premium_for(
        settings(premium_enabled=True, premium_runs_per_day=5), ledger(), shell, Path("/c")
    )
    assert on is not None and on.runs_per_day == 5
    assert on.coder.name == "claude-code sonnet"  # a smaller model than the default


def test_premium_builds_the_story_when_the_free_models_fail():
    store = ledger()
    shell = FakeShell(checks=all_fail())
    result = developer(shell, premium(shell, store)).build(story())
    assert result.status == "In review"
    assert len(shell.claude_calls()) == 1
    body = pr_body(shell)
    assert "**Tier:** premium" in body and "`claude-code sonnet`" in body
    assert "1,000 tokens" in body
    assert store.premium_runs(NOON.date()) == 1


def test_premium_failing_too_blocks_with_both_reasons():
    shell = FakeShell(checks=[*all_fail(), "mypy: error"])
    result = developer(shell, premium(shell, ledger())).build(story())
    assert result.status == "Blocked"
    assert "No free model" in result.detail and "did not pass either" in result.detail
    assert "mypy: error" in result.detail


def test_the_cap_counts_by_utc_day():
    store = ledger()
    shell = FakeShell()
    late = datetime(2026, 12, 18, 23, 50, tzinfo=UTC)
    assert premium(shell, store, cap=1, now=late).take("dev-1") is None
    assert premium(shell, store, cap=1, now=late).take("dev-2") is not None  # same UTC day
    # 21:30 in São Paulo (UTC-3) on the 18th is 00:30 UTC on the 19th: a new day, a new slot.
    brt = datetime(2026, 12, 18, 21, 30, tzinfo=timezone(timedelta(hours=-3)))
    assert premium(shell, store, cap=1, now=brt).take("dev-3") is None
    assert store.premium_runs(late.date()) == 1
    assert store.premium_runs(late.date() + timedelta(days=1)) == 1


def test_claude_tools_are_limited_to_the_worktree(tmp_path):
    shell = FakeShell()
    tree = tmp_path / "adl-dev-31"
    tree.mkdir()
    attempt = ClaudeCoder(Path("/bin/claude"), "sonnet", 25, shell).attempt(tree, "the brief")
    assert attempt.passed and attempt.tier == "premium" and attempt.tokens == 1_000
    ((cmd, cwd),) = shell.claude_calls()
    assert cwd == tree  # runs inside the worktree
    root = "/" + str(tree.resolve())
    allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
    assert f"Read({root}/**)" in allowed and f"Edit({root}/**)" in allowed
    # No tool is allowed everywhere: files only under the worktree, shell only the checks.
    assert not {"Read", "Edit", "Write", "Bash", "Bash(*)"} & set(allowed)
    for rule in allowed:
        if rule.startswith(("Read(", "Edit(")):
            assert rule.startswith(f"{rule[:5]}{root}/")
        if rule.startswith("Bash("):
            assert rule.startswith(("Bash(.venv/bin/", "Bash(git status", "Bash(git diff"))
    assert not any(
        r.startswith("Bash(.venv/bin/pip") and r != "Bash(.venv/bin/pip install -q -e '.[dev]')"
        for r in allowed
    )
    assert allowed == allowed_tools(tree)
    denied = cmd[cmd.index("--disallowedTools") + 1].split(",")
    assert {"WebFetch", "WebSearch"} <= set(denied)
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    assert cmd[cmd.index("--max-turns") + 1] == "25"
    assert cmd[cmd.index("--model") + 1] == "sonnet"
    assert cmd[1:3] == ["-p", "the brief"]


def test_a_premium_change_to_owner_only_files_still_goes_to_the_owner():
    shell = FakeShell(
        checks=all_fail(),
        claude_changed="src/agentic_daytrade_lab/trading/constitution.py\ntests/test_c.py\n",
    )
    result = developer(shell, premium(shell, ledger())).build(story())
    assert result.status == "Blocked"
    assert statuses(shell) == ["In progress", "Blocked"]
    assert "constitution.py" in result.detail and "Review and merge it yourself" in result.detail
    assert shell.ran("gh", "pr", "create")  # the PR exists for the owner to review


# --- #382: a second premium round, and the runs' records outside the worktree -------------------


def test_a_premium_change_failing_the_checks_gets_a_second_round_with_their_output():
    shell = FakeShell(checks=["E501 Line too long (101 > 100)"], claude_changed="src/x.py\n")
    coder = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell, rounds=2)
    attempt = coder.attempt(Path("/t"), "the brief")
    assert attempt.passed and attempt.rounds == 2 and attempt.tokens == 2_000
    first, second = (c[c.index("-p") + 1] for c, _ in shell.claude_calls())
    assert first == "the brief"
    assert second.startswith("the brief") and "E501 Line too long (101 > 100)" in second
    assert "previous change is in the working tree" in second
    assert not shell.ran("git", "reset", "--hard")  # the change stays for the second round


def test_the_premium_rounds_end_failing_after_the_last_one():
    shell = FakeShell(checks=["E501 one", "E501 two"], claude_changed="src/x.py\n")
    attempt = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell, rounds=2).attempt(
        Path("/t"), "b"
    )
    assert not attempt.passed and attempt.rounds == 2 and "E501 two" in attempt.feedback
    assert len(shell.claude_calls()) == 2 and shell.ran("git", "reset", "--hard")


def test_the_benchmark_keeps_one_claude_round_and_the_developer_gets_two():
    shell = FakeShell()
    assert ClaudeCoder(Path("/c"), "sonnet", 30, shell).rounds == 1
    on = premium_for(settings(), ledger(), shell, Path("/c"))
    assert on is not None and isinstance(on.coder, ClaudeCoder) and on.coder.rounds == 2


def test_both_premium_rounds_are_one_run_of_the_daily_cap():
    shell = FakeShell(checks=[*all_fail(), "E501 once"], claude_changed="src/x.py\n")
    store = ledger()
    coder = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell, rounds=2)
    result = developer(shell, Premium(coder, store, 2, lambda: NOON)).build(story())
    assert result.status == "In review" and len(shell.claude_calls()) == 2
    assert store.premium_runs(NOON.date()) == 1


def test_claude_reports_are_kept_one_line_a_round(tmp_path):
    shell = FakeShell(checks=["E501 once"], claude_changed="src/x.py\n")
    report = tmp_path / "logs" / "382-claude-code.jsonl"
    coder = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell, rounds=2, report=report)
    assert coder.attempt(Path("/t"), "b").passed
    lines = report.read_text().splitlines()
    assert len(lines) == 2 and all(json.loads(line)["result"] == "done" for line in lines)


def test_the_developer_keeps_aider_transcripts_outside_the_worktree(tmp_path):
    shell = FakeShell()
    setup = Setup(Path("/r/main"), Path("/py"), Path("/aider"), MODELS, {}, 2, logs=tmp_path)
    Developer(setup, Board(shell), FakeGraph(), shell).build(story())
    (cmd,) = shell.ran("/aider", "--model")
    history = cmd[cmd.index("--chat-history-file") + 1]
    assert history == str(tmp_path / "31-gemini-gemini-flash-latest.md")


def test_claude_reporting_an_error_fails_the_attempt():
    shell = FakeShell(claude_out=json.dumps({"is_error": True, "result": "max turns reached"}))
    attempt = ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell).attempt(Path("/t"), "m")
    assert not attempt.passed and "max turns reached" in attempt.feedback
    assert not shell.ran("bash", "-c")  # the checks are not run on a broken run
    assert shell.ran("git", "reset", "--hard")
    assert claude_report("not json") == (0, None)


# --- the free tier: rounds with feedback ---------------------------------------------------------


def test_the_test_output_is_fed_back_to_the_next_round():
    shell = FakeShell(checks=[FAIL])
    coder = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=3)
    attempt = coder.attempt(Path("/t"), "the brief")
    assert attempt.passed and attempt.rounds == 2
    first, second = (c[c.index("--message") + 1] for c in shell.ran("/aider"))
    assert first == "the brief"
    assert second.startswith("the brief") and FAIL in second
    assert not shell.ran("git", "reset")  # the second round fixes the same tree
    assert attempt.tokens == 2 * 4_500


def test_each_model_gets_max_attempts_rounds_then_the_tree_is_reset():
    shell = FakeShell(checks=[FAIL, FAIL])
    result = developer(shell, rounds=2).build(story())
    assert result.status == "In review"  # the second model's first round passes
    models = [c[2] for c in shell.ran("/aider", "--model")]
    assert models == [MODELS[0], MODELS[0], MODELS[1]]
    assert len(shell.ran("git", "reset", "--hard")) == 1
    assert f"`aider {MODELS[1]}`, 1 round(s)" in pr_body(shell)


def test_aider_token_report():
    assert aider_tokens("Tokens: 4.2k sent, 312 received.\nTokens: 1,024 sent, 1.5k received.") == (
        4_200 + 312 + 1_024 + 1_500
    )
    assert aider_tokens("no report") == 0


# --- the benchmark -----------------------------------------------------------------------------


class BenchShell(FakeShell):
    """Adds the closed issue and its merged pull request to the fake shell."""

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        cmd = list(cmd)
        if cmd[:3] == ["gh", "issue", "view"]:
            self.calls.append((cmd, cwd, env))
            return json.dumps(
                {
                    "title": "[E1] Walls",
                    "body": "build walls",
                    "closedByPullRequestsReferences": [{"number": 81}],
                }
            )
        if cmd[:3] == ["gh", "pr", "view"]:
            self.calls.append((cmd, cwd, env))
            files = [{"path": "src/w.py"}, {"path": "tests/test_w.py"}]
            return json.dumps({"mergeCommit": {"oid": "m3rge"}, "files": files})
        if cmd[:2] == ["git", "rev-parse"]:
            self.calls.append((cmd, cwd, env))
            return "ba5e\n"
        return super().__call__(cmd, cwd, env)


def test_the_benchmark_resolves_a_closed_issue_to_its_pr_and_base():
    task = resolve(BenchShell(), Path("/r"), 20)
    assert task == Task(20, "[E1] Walls", "build walls", 81, "ba5e", "m3rge", ("tests/test_w.py",))


def test_the_benchmark_replays_issues_per_option_and_writes_the_table(tmp_path):
    shell = BenchShell(checks=[None, None, None, FAIL, FAIL, FAIL, FAIL])
    tasks = [resolve(shell, Path("/r"), n) for n in (20, 22)]
    s = settings()
    coders = {
        o: coder_for(o, s, shell, Path("/aider"), Path("/bin/claude")) for o in FREE_OPTIONS[:1]
    }
    coders["claude-code"] = coder_for("claude-code", s, shell, Path("/aider"), Path("/bin/claude"))
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path)
    rows = bench.run(tasks, coders)

    assert [(r.issue, r.option) for r in rows] == [
        (20, "aider-gemini"),
        (20, "claude-code"),
        (22, "aider-gemini"),
        (22, "claude-code"),
    ]
    # #20 with Aider: the change passes, then the PR's own tests over it pass too.
    assert rows[0].passed and rows[0].reference_passed is True and rows[0].tokens == 4_500
    assert shell.ran("git", "checkout", "m3rge", "--", "tests/test_w.py")
    # #20 with Claude: passes, but fails the reference tests.
    assert rows[1].passed and rows[1].reference_passed is False and rows[1].tokens == 1_000
    # #22 with Aider: three rounds (ADL_MAX_ATTEMPTS) all fail; the reference tests never run.
    assert not rows[2].passed and rows[2].rounds == 3 and rows[2].reference_passed is None
    # Every run starts at the base commit and its worktree is removed.
    assert len(shell.ran("git", "worktree", "add", "--detach", "ba5e")) == 4
    assert len(shell.ran("git", "worktree", "remove")) == 4

    table = (tmp_path / "results.md").read_text()
    assert "| aider-gemini | checklist | 2 | 1/2 (50%) | 1/1 | 2.0 | 18,000 |" in table
    assert "| claude-code | checklist | 2 | 2/2 (100%) | 1/2 | 1.0 | 2,000 |" in table
    lines = (tmp_path / "runs.jsonl").read_text().splitlines()
    assert len(lines) == 4 and json.loads(lines[0])["option"] == "aider-gemini"

    # Another option on another day: the table adds it to the runs already in the folder.
    aider = tmp_path / "aider"  # Ollama's launcher reads Aider's #! line
    aider.write_text("#!/opt/aider/bin/python\n")
    more = {"aider-ollama": coder_for("aider-ollama", s, shell, aider, Path("/c"))}
    bench.run(tasks[:1], more)
    table = (tmp_path / "results.md").read_text()
    assert "| aider-gemini | checklist | 2 |" in table
    assert "| aider-ollama | checklist | 1 | 1/1 (100%) |" in table


def test_the_benchmark_runs_claude_code_only_when_named(tmp_path, monkeypatch, capsys):
    from agentic_daytrade_lab.orchestrator import bench

    monkeypatch.chdir(tmp_path)
    shell = BenchShell()
    bench.main(["--issue", "20", "--dry-run"], sh=shell)
    out = capsys.readouterr().out
    assert "#20 ← PR #81" in out and "claude-code" not in out
    assert not shell.claude_calls() and not shell.ran("/aider")
    assert "claude-code" not in FREE_OPTIONS


def test_the_results_table_escapes_notes():
    row = Row(1, "aider-gemini", "aider x", False, None, 3, 0, 12.0, "a | b")
    assert "a \\| b" in results_table([row])


def test_skip_done_leaves_out_the_pairs_already_in_runs_jsonl(tmp_path):
    """#124: a benchmark stopped at 06:00 BRT resumes the next night from runs.jsonl."""
    shell = BenchShell()
    tasks = [resolve(shell, Path("/r"), n) for n in (20, 22)]
    s = settings()
    coders = {
        o: coder_for(o, s, shell, Path("/aider"), Path("/bin/claude"))
        for o in ("aider-gemini", "aider-ollama")
    }
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path)
    bench.run(tasks[:1], {"aider-gemini": coders["aider-gemini"]})
    assert done_pairs(tmp_path / "runs.jsonl") == {(20, "aider-gemini", "checklist")}

    rows = bench.run(tasks, coders, done_pairs(tmp_path / "runs.jsonl"))
    assert [(r.issue, r.option) for r in rows] == [
        (20, "aider-ollama"),
        (22, "aider-gemini"),
        (22, "aider-ollama"),
    ]
    assert len((tmp_path / "runs.jsonl").read_text().splitlines()) == 4
    assert done_pairs(tmp_path / "nothing.jsonl") == set()


def test_skip_done_with_nothing_left_resolves_nothing(tmp_path, monkeypatch, capsys):
    from agentic_daytrade_lab.orchestrator import bench

    monkeypatch.chdir(tmp_path)
    out = tmp_path / ".adl" / "bench"
    out.mkdir(parents=True)
    row = Row(20, "aider-gemini", "aider x", True, None, 1, 0, 1.0, guides="agents")
    (out / "runs.jsonl").write_text(json.dumps(asdict(row)) + "\n")
    shell = BenchShell()
    argv = ["--issue", "20", "--option", "aider-gemini", "--skip-done", "--out", str(out)]
    bench.main(argv, sh=shell)
    assert "nothing left" in capsys.readouterr().out
    assert shell.calls == []  # no fetch, no gh


def test_a_worktree_left_by_a_stopped_run_is_removed_first(tmp_path):
    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    repo = tmp_path / "main"
    (tmp_path / "adl-bench-20-aider-gemini").mkdir(parents=True)
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"))
    Bench(repo, Path("/py"), shell, tmp_path / "out").run([task], {"aider-gemini": coder})
    # Only git's own worktree commands: Aider's transcript path holds this test's name.
    worktree = [c[2] for c, _, _ in shell.calls if c[:2] == ["git", "worktree"]]
    assert worktree == ["remove", "add", "remove"]  # the leftover first, then a clean run


# --- #425: the guidelines in the benchmark ------------------------------------------------------


def test_guides_agents_commits_agents_md_and_names_it_to_the_coder(tmp_path):
    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"), ("AGENTS.md",))
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path, "agents", "c0ffee")
    [row] = bench.run([task], {"aider-gemini": coder})

    assert row.guides == "agents"
    order = [" ".join(c) for c, _, _ in shell.calls]
    checkout = order.index("git checkout c0ffee -- AGENTS.md")
    commit = next(i for i, c in enumerate(order) if " commit " in c)
    aider = next(i for i, c in enumerate(order) if c.startswith("/aider"))
    assert checkout < commit < aider  # committed before the coder starts
    [command] = shell.ran("/aider", "--model")
    assert command[command.index("--read") + 1] == "AGENTS.md"
    assert GUIDES_NOTE in command[command.index("--message") + 1]


def test_guides_checklist_adds_nothing(tmp_path):
    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"))
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path)
    [row] = bench.run([task], {"aider-gemini": coder})
    assert row.guides == "checklist"
    assert not shell.ran("git", "checkout", "AGENTS.md") and not shell.ran("--read")
    [command] = shell.ran("/aider", "--model")
    assert GUIDES_NOTE not in command[command.index("--message") + 1]


def test_unknown_guides_are_refused(tmp_path):
    with pytest.raises(ValueError, match="unknown guides"):
        Bench(Path("/r"), Path("/py"), BenchShell(), tmp_path, "everything")


def git(cwd: Path, *args: str) -> str:
    return run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=cwd)


def test_committed_guides_are_not_the_coders_change(tmp_path):
    """A real git repository: AGENTS.md from a later commit lands in an old worktree, committed."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base: no AGENTS.md yet")
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / "AGENTS.md").write_text("# rules\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "the guidelines")
    today = git(repo, "rev-parse", "HEAD").strip()
    tree = tmp_path / "tree"
    git(repo, "worktree", "add", "-q", "--detach", str(tree), base)

    Bench(repo, Path("/py"), run, tmp_path / "out", "agents", today).add_guides(tree)

    assert (tree / "AGENTS.md").read_text() == "# rules\n"
    assert changed_files(run, tree) == []  # only the guides: still "no file changed"
    (tree / "a.py").write_text("x = 2\n")
    assert changed_files(run, tree) == ["a.py"]
    # Again on a base that already has the same AGENTS.md: an empty commit, not an error.
    tree2 = tmp_path / "tree2"
    git(repo, "worktree", "add", "-q", "--detach", str(tree2), today)
    Bench(repo, Path("/py"), run, tmp_path / "out", "agents", today).add_guides(tree2)


def test_round_one_rows_read_as_none_and_sit_beside_round_two(tmp_path):
    # The history row: round 1 ran aider-groq, removed on 2026-12-31 (ADR 0011). Its rows still
    # load and show in the table, labelled as removed.
    old = {
        k: v for k, v in asdict(Row(20, "aider-groq", "aider x", False, None, 1, 0, 6.0)).items()
    }
    del old["guides"]  # runs.jsonl as written on 18 Dec 2026, before #425
    (tmp_path / "runs.jsonl").write_text(json.dumps(old) + "\n")
    assert done_pairs(tmp_path / "runs.jsonl") == {(20, "aider-groq", "none")}

    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"), ("AGENTS.md",))
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path, "agents", "c0ffee")
    rows = bench.run([task], {"aider-gemini": coder}, done_pairs(tmp_path / "runs.jsonl"))
    assert len(rows) == 1  # round 1's row does not skip the run with the guidelines

    table = (tmp_path / "results.md").read_text()
    assert "| aider-groq (removed 2026-12-31) | none | 1 | 0/1 (0%) |" in table
    assert "| aider-gemini | agents | 1 | 1/1 (100%) |" in table
    assert "| #20 | aider-groq (removed 2026-12-31) | none | `aider x` | no |" in table


def test_a_removed_option_is_refused_with_the_reason(tmp_path, monkeypatch, capsys):
    from agentic_daytrade_lab.orchestrator import bench

    monkeypatch.chdir(tmp_path)
    shell = BenchShell()
    with pytest.raises(SystemExit) as stop:
        bench.main(["--issue", "20", "--option", "aider-groq", "--dry-run"], sh=shell)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "aider-groq was removed on 2026-12-31 (ADR 0011: free tiers only)" in err
    assert shell.calls == []  # refused before any fetch or gh call
    assert "aider-groq" in REMOVED_OPTIONS and "aider-groq" not in OPTIONS
    with pytest.raises(ValueError, match="aider-groq was removed on 2026-12-31"):
        coder_for("aider-groq", settings(), shell, Path("/aider"), Path("/c"))


def test_the_free_options_are_free_tiers_only():
    assert FREE_OPTIONS == ("aider-gemini", "aider-gemini-lite")
    assert "aider-ollama" in OPTIONS  # still runs when named, for its history


def test_the_cli_defaults_to_the_guidelines(tmp_path, monkeypatch, capsys):
    from agentic_daytrade_lab.orchestrator import bench

    monkeypatch.chdir(tmp_path)
    bench.main(["--issue", "20", "--dry-run"], sh=BenchShell())
    assert "guides: agents" in capsys.readouterr().out


# --- the engineering checklist in the brief ----------------------------------------------------

CHECKLIST_DOC = Path(__file__).resolve().parent.parent / "docs" / "engineering" / "checklist.md"
COMPACT = re.compile(
    r"<!-- compact-checklist:start -->\n```text\n(.*?)\n```\n<!-- compact-checklist:end -->", re.S
)


def test_every_brief_ends_with_the_compact_checklist():
    card = Card(31, "[E7] A story", "Ready", "P1", ())
    for steps in (["add a test", "fix the bug"], []):  # adl-develop's brief and the benchmark's
        message = brief(card, "the issue's body", steps)
        assert message.endswith(AGENT_CHECKLIST)
        assert "Never change src/agentic_daytrade_lab/trading/" in message
        assert "ruff check . && ruff format --check . && mypy src && pytest -q" in message


def test_the_checklist_in_the_brief_is_the_one_in_the_engineering_guide():
    """One text in two places: the doc agents read and the prompt they get. Change both."""
    found = COMPACT.search(CHECKLIST_DOC.read_text())
    assert found is not None, "docs/engineering/checklist.md lost its compact-checklist block"
    assert found.group(1) + "\n" == AGENT_CHECKLIST


def test_the_checklist_stays_small_enough_for_a_local_model():
    # ~4 characters a token: under ~1,200 tokens, with room in a local 7B model's context.
    assert len(AGENT_CHECKLIST) <= 4_800


# --- #425: the checks on an old commit -----------------------------------------------------------


def _bash(script: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True, text=True)


def test_a_tree_without_frontend_or_the_schema_generator_skips_those_checks(tmp_path):
    """The benchmark replays from commits older than frontend/ and schema_ts.py: nothing to check
    there, so those steps pass instead of failing every run on `cd frontend`."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for script in (FRONTEND_CHECK, SCHEMA_CHECK):
        done = _bash(script, tmp_path)
        assert done.returncode == 0, done.stderr
        assert "frontend" not in done.stderr and "No module" not in done.stderr


def test_with_frontend_or_the_schema_generator_the_checks_still_run(tmp_path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "src/agentic_daytrade_lab/monitor").mkdir(parents=True)
    (tmp_path / "src/agentic_daytrade_lab/monitor/schema_ts.py").write_text("")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    # No origin/main here: the diff fails, so the frontend step runs (and npm ci fails: no
    # package.json); the schema step runs the generator (no .venv here: it fails).
    assert _bash(FRONTEND_CHECK, tmp_path).returncode != 0
    assert _bash(SCHEMA_CHECK, tmp_path).returncode != 0


# --- #425: a test that never ends -----------------------------------------------------------


def test_the_tests_in_the_checks_have_a_time_limit():
    assert timed(".venv/bin/pytest -q -x", TEST_TIMEOUT_S) in CHECKS


def test_a_command_past_its_time_limit_fails_and_says_so(tmp_path):
    """A coder's edit that makes a test loop forever is a failed check, not a stalled bench."""
    done = _bash(timed("sleep 30", 1), tmp_path)
    assert done.returncode == 124
    assert done.stdout.strip().splitlines()[-1] == "timed out after 1 s: sleep 30"


def test_a_command_within_its_time_limit_keeps_its_exit_code(tmp_path):
    assert _bash(timed("true", 5), tmp_path).returncode == 0
    failed = _bash(timed("false", 5), tmp_path)
    assert failed.returncode == 1
    assert "timed out" not in failed.stdout


# --- rate limits (#425: Gemini's free tier, 20 requests a day) ---------------------------------

RATE_LIMIT_OUT = (
    "litellm.RateLimitError: GeminiException - RESOURCE_EXHAUSTED, see https://ai.dev/rate-limit\n"
    "The API provider has rate limited you. Try again later or check your quotas.\n"
)


class LimitedShell(BenchShell):
    """Aider answers with the provider's quota refusal and writes nothing."""

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        if cmd[0].endswith("aider"):
            self.calls.append((list(cmd), cwd, env))
            self.changed = ""
            return RATE_LIMIT_OUT
        return super().__call__(cmd, cwd, env)


def test_aider_never_opens_a_browser():
    shell = FakeShell()
    AiderCoder(Path("/aider"), MODELS[0], {"GEMINI_API_KEY": "k"}, shell).attempt(Path("/t"), "b")
    [(_, _, env)] = [c for c in shell.calls if c[0][0] == "/aider"]
    assert env == {"GEMINI_API_KEY": "k", "BROWSER": "true"}


def test_a_quota_refusal_is_rate_limited_not_no_file_changed():
    assert rate_limited(RATE_LIMIT_OUT)
    assert not rate_limited("Tokens: 4.2k sent, 300 received.")
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, LimitedShell()).attempt(Path("/t"), "b")
    assert not attempt.passed and attempt.feedback.startswith("rate limited")


def test_a_rate_limited_option_stops_for_the_night_and_runs_again(tmp_path):
    shell = LimitedShell()
    tasks = [resolve(shell, Path("/r"), n) for n in (20, 22)]
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"))
    bench = Bench(Path("/r/main"), Path("/py"), shell, tmp_path)
    rows = bench.run(tasks, {"aider-gemini": coder})
    assert [(r.issue, r.note[:12]) for r in rows] == [(20, "rate limited")]  # #22 not tried
    assert done_pairs(tmp_path / "runs.jsonl") == set()  # the next night runs #20 again
    table = (tmp_path / "results.md").read_text()
    summary = table.split("## Runs")[0]
    assert "aider-gemini" not in summary  # listed in the runs, not counted
    assert "| #20 | aider-gemini |" in table


def test_a_later_run_replaces_the_rate_limited_one_in_the_summary():
    limited = Row(20, "aider-gemini", "aider x", False, None, 1, 0, 90.0, "rate limited: quota")
    real = Row(20, "aider-gemini", "aider x", True, True, 1, 9_000, 300.0)
    assert "| aider-gemini | none | 1 | 1/1 (100%) |" in results_table([limited, real])


# --- #425: Ollama's fences, the transcripts, the brief without guidelines -----------------------


class FencedShell(BenchShell):
    """Aider's first reply holds code in ``` fences Aider could not read: no file changes."""

    def __init__(self) -> None:
        super().__init__(changed="")
        self.aider_runs = 0

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        if cmd[0].endswith("aider"):
            self.calls.append((list(cmd), cwd, env))
            self.aider_runs += 1
            self.changed = "" if self.aider_runs == 1 else "src/x.py\n"
            return "src/x.py\n```python\nx = 1\n```\nTokens: 1k sent, 100 received.\n"
        return super().__call__(cmd, cwd, env)


def test_code_aider_could_not_read_gets_a_second_round_that_says_why():
    shell = FencedShell()
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=3).attempt(Path("/t"), "b")
    assert attempt.passed and attempt.rounds == 2
    first, second = (c[c.index("--message") + 1] for c in shell.ran("/aider"))
    assert first == "b" and second == f"b\n\n{FORMAT_HINT}"


# --- #425/#382: a reply that asks for files instead of writing them ----------------------------

ASKS_NEW = (
    "The following new files need to be created:\n"
    "1. `src/agentic_daytrade_lab/orchestrator/comment.py`\n"
    "2. `tests/test_github_comment.py`\n"
    "Please add these files to the chat if you'd like me to implement them.\n"
    "Tokens: 8.3k sent, 64 received.\n"
)
ASKS_EXISTING = (
    "src/agentic_daytrade_lab/data/walls.py\n"
    "Add file to the chat? (Y)es/(N)o/(D)on't ask again [Yes]: y\n"
    "src/agentic_daytrade_lab/trading/constitution.py\n"
    "Add file to the chat? (Y)es/(N)o/(D)on't ask again [Yes]: y\n"
    "Only 3 reflections allowed, stopping.\n"
)


class AsksShell(BenchShell):
    """Aider's first reply asks for files and changes none; the second writes the change."""

    def __init__(self, first: str) -> None:
        super().__init__(changed="")
        self.first, self.aider_runs = first, 0

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        if cmd[0].endswith("aider"):
            self.calls.append((list(cmd), cwd, env))
            self.aider_runs += 1
            self.changed = "" if self.aider_runs == 1 else "src/x.py\n"
            return self.first if self.aider_runs == 1 else "Tokens: 1k sent, 100 received.\n"
        return super().__call__(cmd, cwd, env)


def tree_with(tmp_path: Path, *files: str) -> Path:
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("")
    return tmp_path


def test_a_reply_asking_for_new_files_gets_a_round_that_says_to_create_them(tmp_path):
    shell = AsksShell(ASKS_NEW)
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=3).attempt(tmp_path, "b")
    assert attempt.passed and attempt.rounds == 2
    second = shell.ran("/aider")[1]
    hint = second[second.index("--message") + 1]
    assert "do not exist yet" in hint and "src/agentic_daytrade_lab/orchestrator/comment.py" in hint
    assert "tests/test_github_comment.py" in hint and "--file" not in second


def test_a_reply_asking_for_existing_files_gets_them_in_the_next_round(tmp_path):
    tree = tree_with(
        tmp_path,
        "src/agentic_daytrade_lab/data/walls.py",
        "src/agentic_daytrade_lab/trading/constitution.py",
    )
    shell = AsksShell(ASKS_EXISTING)
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=3).attempt(tree, "b")
    assert attempt.passed and attempt.rounds == 2
    first, second = shell.ran("/aider")
    assert "--file" not in first
    assert second[second.index("--file") + 1] == "src/agentic_daytrade_lab/data/walls.py"
    # A trading rule stays read-only: the coder may read it, never edit it.
    assert "src/agentic_daytrade_lab/trading/constitution.py" in second
    i = second.index("src/agentic_daytrade_lab/trading/constitution.py")
    assert second[i - 1] == "--read"


def test_asking_for_files_on_the_last_round_ends_the_attempt(tmp_path):
    shell = AsksShell(ASKS_NEW)
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=1).attempt(tmp_path, "b")
    assert not attempt.passed and attempt.rounds == 1 and attempt.feedback == "no file changed"


def test_what_counts_as_asking_for_files(tmp_path):
    assert asks_for_files(ASKS_NEW) and asks_for_files(ASKS_EXISTING)
    assert not asks_for_files("I changed nothing: the story is already done.")
    tree = tree_with(tmp_path, "src/a.py")
    assert requested_files("see src/a.py and make src/b.py, then README", tree) == (
        ["src/a.py"],
        ["src/b.py"],
    )


def test_the_brief_says_to_write_new_files_not_ask_for_them():
    message = brief(Card(1, "t", "Ready", "P1", ()), "body", [])
    assert "never ask for a file to be added to the chat" in message


def test_an_empty_reply_ends_at_once():
    shell = FakeShell(changed="")
    attempt = AiderCoder(Path("/aider"), MODELS[0], {}, shell, rounds=3).attempt(Path("/t"), "b")
    assert not attempt.passed and attempt.rounds == 1 and attempt.feedback == "no file changed"


def test_aider_answers_in_english_in_plain_output():
    cmd = AiderCoder(Path("/aider"), MODELS[0], {}, FakeShell()).command("b")
    assert "--no-pretty" in cmd and cmd[cmd.index("--chat-language") + 1] == "English"
    assert "--chat-history-file" not in cmd


def test_the_bench_keeps_each_runs_transcript(tmp_path):
    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    coder = coder_for("aider-gemini-lite", settings(), shell, Path("/aider"), Path("/c"))
    Bench(Path("/r/main"), Path("/py"), shell, tmp_path, "none").run([task], {"x": coder})
    [cmd] = shell.ran("/aider")
    assert cmd[cmd.index("--model") + 1] == "gemini/gemini-flash-lite-latest"
    history = cmd[cmd.index("--chat-history-file") + 1]
    assert history == str((tmp_path / "logs" / "20-x-none.md").absolute())


def test_guides_none_is_the_brief_without_the_checklist(tmp_path):
    card = Card(20, "t", "Done", "P1", ())
    assert AGENT_CHECKLIST in brief(card, "body", [])
    assert AGENT_CHECKLIST not in brief(card, "body", [], checklist=False)
    shell = BenchShell()
    task = resolve(shell, Path("/r"), 20)
    coder = coder_for("aider-gemini", settings(), shell, Path("/aider"), Path("/c"))
    [row] = Bench(Path("/r/main"), Path("/py"), shell, tmp_path, "none").run([task], {"g": coder})
    [cmd] = shell.ran("/aider")
    assert row.guides == "none" and AGENT_CHECKLIST not in cmd[cmd.index("--message") + 1]


def test_repeated_guides_run_in_turn(tmp_path, monkeypatch, capsys):
    from agentic_daytrade_lab.orchestrator import bench

    monkeypatch.chdir(tmp_path)
    shell = BenchShell()
    argv = ["--issue", "20", "--option", "aider-gemini-lite", "--guides", "agents"]
    bench.main([*argv, "--guides", "none", "--out", str(tmp_path / "o")], sh=shell)
    rows = load_rows(tmp_path / "o" / "runs.jsonl")
    assert [(r.option, r.guides) for r in rows] == [
        ("aider-gemini-lite", "agents"),
        ("aider-gemini-lite", "none"),
    ]


def test_ollama_runs_aider_with_the_three_backtick_fence(tmp_path):
    aider = tmp_path / "aider"
    aider.write_text("#!/opt/aider/bin/python\nimport aider\n")
    shell = BenchShell()
    coder = coder_for("aider-ollama", settings(), shell, aider, Path("/c"))
    cmd = coder.command("b")
    assert cmd[:3] == ["/opt/aider/bin/python", "-c", THREE_BACKTICKS]
    assert cmd[cmd.index("--model") + 1].startswith("ollama_chat/")
    gemini = coder_for("aider-gemini-lite", settings(), shell, aider, Path("/c"))
    # Gemini reads Aider's fences: its launcher only stops files being added for a mention.
    assert gemini.command("b")[:3] == ["/opt/aider/bin/python", "-c", launcher(False)]
    assert "choose_fence" not in launcher(False) and NO_MENTIONS in launcher(False)


def test_the_launcher_forces_the_fence_and_needs_a_plain_interpreter(tmp_path):
    assert "('```', '```')" in THREE_BACKTICKS and "main(sys.argv[1:])" in THREE_BACKTICKS
    odd = tmp_path / "aider"
    odd.write_text("#!/usr/bin/env python3\n")
    with pytest.raises(RuntimeError, match="plain #! interpreter"):
        aider_python(odd)


# --- #463: Claude is told which shell commands the sandbox allows ---------------------------


def test_claude_is_told_the_exact_check_commands_it_may_run():
    shell = FakeShell()
    ClaudeCoder(Path("/bin/claude"), "sonnet", 30, shell).attempt(Path("/t"), "the brief")
    ((cmd, _),) = shell.claude_calls()
    assert cmd[cmd.index("--append-system-prompt") + 1] == CLAUDE_SHELL
    assert cmd[cmd.index("-p") + 1] == "the brief"  # the brief itself is unchanged
    for allowed in ALLOWED_COMMANDS:
        assert f"`{allowed}`" in CLAUDE_SHELL
    # The forms AGENTS.md uses on the owner's machine, which the sandbox denies.
    assert "do not prefix `nice`, `PYTHONPATH=…`" in CLAUDE_SHELL


def test_every_check_command_named_is_allowed_by_the_sandbox():
    import re

    def allows(rule: str, command: str) -> bool:  # Claude Code's rule: only `*` is a wildcard
        return re.fullmatch(re.escape(rule).replace(r"\*", ".*"), command) is not None

    named = re.findall(r"`(\.venv/bin/[^`]*)`", CLAUDE_SHELL)
    assert len(named) >= len(ALLOWED_COMMANDS) - 2  # the git ones are not .venv commands
    for command in named:
        assert any(allows(rule, command) for rule in ALLOWED_COMMANDS), command
