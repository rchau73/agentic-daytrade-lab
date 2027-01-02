"""Story #31: the free-model developer agents. A fake shell stands in for gh, git and Aider."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.orchestrator.board import FREE_AGENT, Board, Card, busy, next_cards
from agentic_daytrade_lab.orchestrator.coding import CHECKS, AiderCoder
from agentic_daytrade_lab.orchestrator.develop import (
    Developer,
    Setup,
    aider_env,
    aider_models,
    slug,
    tick,
)
from agentic_daytrade_lab.orchestrator.state import Plan


def card(n: int, status: str = "Ready", priority: str = "P1", *labels: str) -> Card:
    return Card(n, f"[E1] Story {n}", status, priority, ("story", *labels))


# --- picking cards: priority and the WIP limit -------------------------------------------------


def test_top_priority_first_then_oldest():
    cards = [card(5, priority="P2"), card(7, priority="P0"), card(3), card(4)]
    assert [c.number for c in next_cards(cards, 2)] == [7, 3]


def test_the_wip_limit_counts_cards_the_free_agents_hold():
    cards = [card(1, "In progress", "P1", FREE_AGENT), card(2, "In progress"), card(3), card(4)]
    assert busy(cards) == 1  # #2 is someone else's
    assert [c.number for c in next_cards(cards, 2 - busy(cards))] == [3]
    assert next_cards(cards, 0) == []


def test_design_work_epics_and_other_columns_are_left_alone():
    cards = [
        card(1, "Ready", "P0", "no-free-agent"),
        Card(2, "[E9] Monitor", "Ready", "P0", ("epic",)),
        card(3, "Backlog"),
        card(4),
    ]
    assert [c.number for c in next_cards(cards, 2)] == [4]


def test_board_reads_the_project_items():
    items = {
        "items": [
            {
                "content": {"number": 22, "title": "RAG"},
                "status": "Ready",
                "priority": "P1",
                "labels": ["story", "E6"],
            },
            {"content": {"title": "a draft"}, "status": "Ready"},  # a draft note has no number
            {"content": {"number": 9, "title": "Monitor"}, "status": "Backlog", "labels": ["epic"]},
        ]
    }
    board = Board(lambda cmd, cwd=None, env=None: json.dumps(items))
    assert board.cards() == [
        Card(22, "RAG", "Ready", "P1", ("story", "E6")),
        Card(9, "Monitor", "Backlog", "P3", ("epic",)),
    ]


# --- the free models -------------------------------------------------------------------------


def settings(**keys: str) -> Settings:
    return Settings(_env_file=None, **{k: SecretStr(v) for k, v in keys.items()})  # type: ignore[arg-type]


def test_the_free_coders_are_gemini_flash_then_flash_lite(monkeypatch):
    # Ollama left the coding chain (the owner, 2027-01-01; ADR 0011): light work only.
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    s = settings(google_api_key="k")
    assert aider_models(s) == ("gemini/gemini-flash-latest", "gemini/gemini-flash-lite-latest")
    assert aider_models(settings()) == ()  # no Google key: no free coder
    env = aider_env(s)
    # Free tiers only (ADR 0011): Ollama's address and the Gemini key, nothing else.
    assert env == {"OLLAMA_API_BASE": s.ollama_base_url, "GEMINI_API_KEY": "k"}


def test_slug():
    assert (
        slug("[E1] Flow features every second: T&T aggression")
        == "flow-features-every-second-t-t-aggressio"
    )


# --- one card, end to end ------------------------------------------------------------------


class FakeShell:
    """Records commands; answers the ones the agent reads; fails what a test says."""

    def __init__(self, fail: Sequence[str] = (), changed: str = "src/x.py\n") -> None:
        self.calls: list[tuple[list[str], dict[str, str] | None]] = []
        self.fail = list(fail)
        self.changed = changed

    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str:
        cmd = list(cmd)
        self.calls.append((cmd, env))
        text = " ".join(cmd)
        for i, pattern in enumerate(self.fail):
            if pattern in text:
                del self.fail[i]  # fail once
                raise RuntimeError(f"{pattern} failed")
        if cmd[:3] == ["git", "diff", "--name-only"]:
            return self.changed
        if cmd[:2] == ["git", "ls-files"]:
            return ""
        if cmd[:3] == ["gh", "pr", "create"]:
            return "https://github.com/rchau73/agentic-daytrade-lab/pull/99\n"
        if cmd[:3] == ["gh", "issue", "view"]:
            return "the story body"
        return ""

    def ran(self, *words: str) -> list[list[str]]:
        return [c for c, _ in self.calls if all(w in " ".join(c) for w in words)]


class FakeGraph:
    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result

    def invoke(self, payload: Any, config: Any) -> dict[str, Any]:
        return self.result


PLANNED = {"plan": Plan(steps=["add the function", "add a test"], confidence=0.9)}
MODELS = ("gemini/gemini-flash-latest", "gemini/gemini-flash-lite-latest")


def developer(shell: FakeShell, result: dict[str, Any] = PLANNED, rounds: int = 1) -> Developer:
    setup = Setup(
        Path("/r/main"), Path("/py"), Path("/aider"), MODELS, {"GEMINI_API_KEY": "s3"}, rounds
    )
    return Developer(setup, Board(shell), FakeGraph(result), shell)


def statuses(shell: FakeShell) -> list[str]:
    return [c[-1] for c in shell.ran("item-edit", "Status")]


def test_a_planned_card_is_built_pushed_and_put_in_review():
    shell = FakeShell()
    result = developer(shell).build(card(20))
    assert result.status == "In review"
    assert result.detail.endswith("/pull/99")
    assert statuses(shell) == ["In progress", "In review"]
    assert shell.ran("--add-label", FREE_AGENT)
    assert shell.ran("git", "worktree", "add", "agent/20-story-20", "origin/main")
    assert shell.ran("bash", "-c", CHECKS)
    assert shell.ran("gh", "pr", "create", "--label", FREE_AGENT)
    assert shell.ran("git", "worktree", "remove")  # always cleaned up


def test_api_keys_go_through_the_environment_never_the_command_line():
    shell = FakeShell()
    developer(shell).build(card(20))
    aider_calls = [(c, env) for c, env in shell.calls if c[0] == "/aider"]
    # The key, and BROWSER=true so a quota error never opens a browser tab (#425).
    expected = {"GEMINI_API_KEY": "s3", "BROWSER": "true"}
    assert aider_calls and all(env == expected for _, env in aider_calls)
    assert not any("s3" in " ".join(c) for c, _ in shell.calls)


def test_the_next_model_tries_after_a_failure_from_a_clean_tree():
    shell = FakeShell(fail=["bash -c"])  # the first model's change fails the checks
    result = developer(shell).build(card(20))
    assert result.status == "In review"
    models = [c[2] for c in shell.ran("/aider", "--model")]
    assert models == list(MODELS)
    assert shell.ran("git", "reset", "--hard") and shell.ran("git", "clean")


def test_no_model_passing_blocks_the_card_with_the_reason():
    shell = FakeShell(fail=["bash -c", "bash -c"])
    result = developer(shell).build(card(20))
    assert result.status == "Blocked"
    assert statuses(shell) == ["In progress", "Blocked"]
    assert not shell.ran("gh", "pr", "create")
    assert shell.ran("git", "worktree", "remove")


def test_an_escalation_becomes_a_question_and_the_card_is_blocked():
    paused = {"__interrupt__": [type("I", (), {"value": {"reason": "tier 2 rule change"}})()]}
    shell = FakeShell()
    result = developer(shell, paused).build(card(21))
    assert result.status == "Blocked"
    assert "tier 2 rule change" in result.detail
    assert not shell.ran("git", "worktree", "add")  # no code written


def test_a_triage_escalation_says_how_the_pm_clears_a_false_alarm():
    reason = "policy decision: a shadow"
    paused = {"__interrupt__": [type("I", (), {"value": {"reason": reason}})()]}
    result = developer(FakeShell(), paused).build(card(21))
    assert result.status == "Blocked"
    assert "`rules-decided`" in result.detail  # #460 stopped here on 2027-01-01
    assert "docs/product/decisions/" in result.detail


def test_other_escalations_carry_no_hint():
    paused = {"__interrupt__": [type("I", (), {"value": {"reason": "tier 2 rule change"}})()]}
    result = developer(FakeShell(), paused).build(card(21))
    assert "rules-decided" not in result.detail


def test_a_change_to_owner_only_files_goes_to_the_owner():
    shell = FakeShell(changed="src/agentic_daytrade_lab/trading/constitution.py\ntests/t.py\n")
    result = developer(shell).build(card(20))
    assert result.status == "Blocked"
    assert "constitution.py" in result.detail
    assert shell.ran("gh", "pr", "create")  # the PR exists for the owner to review


@pytest.mark.parametrize(
    "path",
    [
        "docs/product/epics/e4.md",
        "src/agentic_daytrade_lab/orchestrator/develop.py",
        "src/agentic_daytrade_lab/orchestrator/coding.py",
        "src/agentic_daytrade_lab/execution/client.py",
        ".github/workflows/ci.yml",
        "pyproject.toml",
        "AGENTS.md",
        "docs/engineering/checklist.md",
        ".claude/skills/developer/SKILL.md",
    ],
)
def test_the_sandbox_ci_guard_and_guidelines_are_owner_only_too(path):
    """The owner, 2026-12-28: an agent may not loosen its own rules or CI in its own PR."""
    result = developer(FakeShell(changed=f"{path}\ntests/t.py\n")).build(card(20))
    assert result.status == "Blocked"
    assert path in result.detail


def test_an_ordinary_change_goes_to_review():
    shell = FakeShell(changed="src/agentic_daytrade_lab/monitor/macro.py\ntests/t.py\n")
    assert developer(shell).build(card(20)).status == "In review"


def test_no_change_blocks():
    shell = FakeShell(changed="")
    assert developer(shell).build(card(20)).status == "Blocked"


@pytest.mark.parametrize(("held", "started"), [(0, [3, 4]), (1, [3]), (2, [])])
def test_tick_fills_only_the_free_slots(held, started):
    cards = [card(n, "In progress", "P1", FREE_AGENT) for n in range(1, held + 1)]
    cards += [card(3), card(4), card(5)]

    class FakeBoard:
        def cards(self) -> list[Card]:
            return cards

    built: list[int] = []

    class FakeDeveloper:
        def build(self, c: Card) -> Any:
            built.append(c.number)
            return None

    tick(FakeBoard(), FakeDeveloper(), parallel=2)  # type: ignore[arg-type]
    assert sorted(built) == started


def test_aider_files_alone_are_no_change_and_the_next_model_tries():
    # The first real run: the model was rate-limited, Aider wrote only its history, and a PR opened.
    shell = FakeShell(changed=".aider.chat.history.md\n.aider.input.history\n")
    result = developer(shell).build(card(14))
    assert result.status == "Blocked"
    assert [c[2] for c in shell.ran("/aider", "--model")] == list(MODELS)
    assert not shell.ran("gh", "pr", "create")


def test_every_model_gets_the_default_repo_map():
    shell = FakeShell()
    for model in ("gemini/gemini-flash-latest", "ollama_chat/qwen2.5-coder:7b"):
        command = AiderCoder(Path("/aider"), model, {}, shell).command("m")
        assert command[command.index("--map-tokens") + 1] == "4096"
