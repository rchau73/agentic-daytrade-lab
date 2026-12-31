"""Run controls (#32): the WIP limit, token budgets, the scheduler and optional Langfuse.

Fakes only: a fake board, fake models that report token usage, an in-memory ledger.
"""

import builtins
import socket
import sqlite3
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import Models
from agentic_daytrade_lab.orchestrator.board import FREE_AGENT, Card
from agentic_daytrade_lab.orchestrator.budget import (
    Budget,
    BudgetExceeded,
    Ledger,
    Meter,
    QuotaExhausted,
)
from agentic_daytrade_lab.orchestrator.comment import ORCHESTRATOR_TAG
from agentic_daytrade_lab.orchestrator.develop import Developer, Setup
from agentic_daytrade_lab.orchestrator.graph import build_graph
from agentic_daytrade_lab.orchestrator.poll import AGENT_MARKS, owner_reply
from agentic_daytrade_lab.orchestrator.schedule import machine_busy, schedule_once, weekly_summary
from agentic_daytrade_lab.orchestrator.tracing import tracing

TRIAGE = '{"work": "bug", "priority": "P1", "summary": "s", "needs_human": false}'
PLAN = '{"steps": ["add the function", "add a test"], "confidence": 0.9}'
APPROVE = '{"approved": true, "needs_human": false, "problems": []}'
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


class FakeBoard:
    """The board as the agents see it (BoardPort), recording every move and comment."""

    def __init__(self, cards: list[Card]) -> None:
        self._cards = cards
        self.moves: list[tuple[int, str]] = []
        self.comments: list[tuple[int, str]] = []

    def cards(self) -> list[Card]:
        return self._cards

    def body(self, number: int) -> str:
        return "the story body"

    def move(self, number: int, status: str) -> None:
        self.moves.append((number, status))

    def comment(self, number: int, text: str) -> None:
        self.comments.append((number, text))

    def label(self, number: int, name: str) -> None:
        pass


def card(number: int, status: str = "Ready", *labels: str) -> Card:
    return Card(number, f"story {number}", status, "P1", ("story", *labels))


class Model:
    """A fake provider: answers in order and reports `tokens` per reply; counts its calls."""

    def __init__(self, *replies: str, tokens: int = 1_000) -> None:
        self.replies = list(replies)
        self.tokens = tokens
        self.calls = 0

    def runnable(self) -> RunnableLambda[Any, BaseMessage]:
        def call(_: Any) -> BaseMessage:
            self.calls += 1
            usage = {"input_tokens": self.tokens - 1, "output_tokens": 1}
            return AIMessage(
                content=self.replies.pop(0),
                usage_metadata={**usage, "total_tokens": self.tokens},  # type: ignore[typeddict-item]
            )

        return RunnableLambda(call)


def meter(
    run: int = 50_000,
    day: int = 1_000_000,
    quotas: dict[str, int] | None = None,
    now: list[datetime] | None = None,
) -> Meter:
    """A meter on an in-memory ledger; `now[0]` is the clock, so a test can move it."""
    clock = now if now is not None else [NOON]
    budget = Budget(run_tokens=run, day_tokens=day, provider_day_tokens=quotas or {})
    return Meter(Ledger(sqlite3.connect(":memory:")), budget, clock=lambda: clock[0])


# --- the issue's scenarios ------------------------------------------------------------------


def test_the_wip_limit():
    # Given 2 cards In progress
    board = FakeBoard(
        [card(1, "In progress", FREE_AGENT), card(2, "In progress", FREE_AGENT), card(3)]
    )
    started: list[Card] = []
    # When the scheduler runs
    decision = schedule_once(board, started.append, wip_limit=2, day_tokens_left=10_000)
    # Then no new card is started
    assert started == [] and board.moves == []
    assert decision.card is None and "WIP limit: 2 of 2" in decision.reason


def test_a_run_over_budget():
    # Given a per-run budget of 50k tokens
    light = Model(TRIAGE, APPROVE, tokens=30_000)
    heavy = Model(PLAN, tokens=30_000)
    m = meter(run=50_000)
    models = Models(
        light=m.tier([("gemini", light.runnable())]), heavy=m.tier([("gemini", heavy.runnable())])
    )
    graph = build_graph(models, checkpointer=InMemorySaver())
    board = FakeBoard([card(31)])
    shell_calls: list[list[str]] = []

    def shell(cmd: Sequence[str], cwd: Path | None = None, env: Any = None) -> str:
        shell_calls.append(list(cmd))
        return ""

    setup = Setup(Path("/r/main"), Path("/py"), Path("/aider"), ("gemini/x",))
    # When a run reaches it (triage 30k + plan 30k = 60k, before the review's call)
    result = Developer(setup, board, graph, shell).build(card(31))
    # Then it stops, the card goes to Blocked with the spend, and no further call is made
    assert result.status == "Blocked"
    assert board.moves == [(31, "In progress"), (31, "Blocked")]
    stop = board.comments[-1][1]
    assert "60,000 tokens" in stop and "50,000 budget" in stop
    assert stop.startswith(AGENT_MARKS) and stop.endswith(ORCHESTRATOR_TAG)
    assert owner_reply([{"author": {"login": "rchau73"}, "body": stop}], "rchau73") is None
    assert light.calls + heavy.calls == 2  # triage and plan; the review was never asked
    assert shell_calls == []  # no worktree, no Aider


# --- budgets and quotas ---------------------------------------------------------------------


def test_a_provider_over_its_daily_quota_is_skipped():
    m = meter(quotas={"gemini": 5_000})
    m.ledger.record("earlier-run", "gemini", 5_000, NOON)
    gemini, ollama = Model("from gemini"), Model("from ollama")
    tier = m.tier([("gemini", gemini.runnable()), ("ollama", ollama.runnable())])
    reply = tier.invoke("hi", {"configurable": {"thread_id": "run-1"}})
    assert reply.content == "from ollama"
    assert gemini.calls == 0  # skipped before the call, not after an error
    assert m.ledger.run_spend("run-1") == {"ollama": 1_000}  # Ollama has no quota


def test_every_provider_over_its_quota_fails_the_call():
    m = meter(quotas={"gemini": 1})
    m.ledger.record("earlier-run", "gemini", 1, NOON)
    with pytest.raises(QuotaExhausted):
        m.tier([("gemini", Model("x").runnable())]).invoke("hi")


def test_the_day_rolls_over_at_midnight_utc():
    now = [datetime(2026, 12, 18, 23, 59, tzinfo=UTC)]
    m = meter(quotas={"gemini": 5_000}, day=5_000, now=now)
    m.ledger.record("late-run", "gemini", 5_000, now[0])
    with pytest.raises(QuotaExhausted):
        m.check_provider("gemini")
    assert m.day_left() == 0

    # 19:30 in New York on the 18th is 00:30 UTC on the 19th: a new day.
    now[0] = datetime(2026, 12, 18, 19, 30, tzinfo=timezone(timedelta(hours=-5)))
    m.check_provider("gemini")
    m.check_run("next-run")
    assert m.day_left() == 5_000
    assert m.ledger.day_spend(date(2026, 12, 18)) == {"gemini": 5_000}


def test_the_day_budget_stops_a_run_that_has_spent_nothing():
    m = meter(day=10_000)
    m.ledger.record("other-run", "gemini", 10_000, NOON)
    with pytest.raises(BudgetExceeded, match="daily 10,000 budget"):
        m.check_run("fresh-run")


def test_tokens_are_counted_per_run_from_the_graph_thread(make_graph):
    m = meter()
    light, heavy = Model(TRIAGE, APPROVE, tokens=700), Model(PLAN, tokens=2_000)
    graph = make_graph(
        m.tier([("ollama", light.runnable())]), m.tier([("gemini", heavy.runnable())])
    )
    graph.invoke(
        {"event": {"kind": "issue_opened", "repo": "o/r", "number": 1, "title": "t", "body": "b"}},
        {"configurable": {"thread_id": "issue-1"}},
    )
    assert m.ledger.run_spend("issue-1") == {"gemini": 2_000, "ollama": 1_400}
    assert m.ledger.day_spend(NOON.date()) == {"gemini": 2_000, "ollama": 1_400}


def test_the_scheduler_starts_only_the_top_ready_card_in_a_free_slot():
    board = FakeBoard(
        [card(1, "In progress", FREE_AGENT), card(9), Card(4, "s", "Ready", "P0", ("story",))]
    )
    started: list[Card] = []
    decision = schedule_once(board, started.append, wip_limit=2, day_tokens_left=1)
    assert [c.number for c in started] == [4] and decision.card == started[0]


def test_the_scheduler_starts_nothing_when_the_day_budget_is_spent():
    started: list[Card] = []
    decision = schedule_once(FakeBoard([card(3)]), started.append, 2, day_tokens_left=0)
    assert started == [] and "budget is spent" in decision.reason


def test_the_scheduler_starts_nothing_while_the_machine_is_busy():
    """The owner, 2026-12-28: no agent load while the bot has a trade or is at a wall."""
    started: list[Card] = []
    board = FakeBoard([card(3)])
    decision = schedule_once(
        board, started.append, 2, 10_000, lambda: "machine busy: the bot has trade 5 open"
    )
    assert started == [] and board.moves == []
    assert decision.card is None and "trade 5 open" in decision.reason


def quiet_load() -> tuple[float, float, float]:
    return (3.0, 4.0, 5.0)


@pytest.mark.parametrize(
    ("load", "guard", "expected"),
    [
        ((1.0, 4.0, 5.0), (0, "quiet: no open trade"), None),
        ((20.0, 9.5, 5.0), (0, "quiet"), "load 9.5 over 8"),
        (
            (1.0, 4.0, 5.0),
            (1, "busy: price 48,423.0 inside the call range\nbusy: trade"),
            "busy: price 48,423.0 inside the call range",
        ),
        ((1.0, 4.0, 5.0), (127, ""), "the guard answered 127"),
        ((1.0, 4.0, 5.0), (2, "no such service"), "the guard answered 2 (no such service)"),
    ],
)
def test_machine_busy_reads_the_load_then_the_guard(load, guard, expected):
    why = machine_busy(8, lambda: guard, loadavg=lambda: load)
    if expected is None:
        assert why is None
    else:
        assert why is not None and expected in why


def test_machine_busy_fails_closed_when_the_guard_cannot_run():
    def broken() -> tuple[int, str]:
        raise OSError("scripts/deploy.sh: not found")

    why = machine_busy(8, broken, loadavg=quiet_load)
    assert why is not None and "could not run" in why


def test_a_busy_load_skips_the_guard():
    asked: list[int] = []

    def guard() -> tuple[int, str]:
        asked.append(1)
        return 0, ""

    assert machine_busy(8, guard, loadavg=lambda: (9.0, 9.0, 9.0)) is not None
    assert asked == []


def test_the_weekly_summary_adds_up_the_spend_and_the_stops():
    m = meter(run=1)
    m.ledger.record("dev-31-1", "gemini", 30_000, NOON)
    m.ledger.record("dev-31-1", "ollama", 2_000, NOON)
    m.ledger.record("too-old", "gemini", 99_000, NOON - timedelta(days=8))
    with pytest.raises(BudgetExceeded):
        m.check_run("dev-31-1")
    text = weekly_summary(m.ledger, NOON.date(), budget=1_000_000)
    assert "| 2026-12-18 | gemini | 30,000 | 1 |" in text
    assert "Total: 32,000 tokens" in text and "Runs stopped by a budget: 1." in text
    assert text.startswith(AGENT_MARKS) and text.endswith(ORCHESTRATOR_TAG)


# --- Langfuse -------------------------------------------------------------------------------


@pytest.fixture
def no_langfuse_env(monkeypatch):
    for name in ("ADL_LANGFUSE_PUBLIC_KEY", "ADL_LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_langfuse_off_sends_nothing(no_langfuse_env, monkeypatch, make_graph):
    imported: list[str] = []
    real_import = builtins.__import__

    def watch(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("langfuse"):
            imported.append(name)
        return real_import(name, *args, **kwargs)

    def no_network(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(builtins, "__import__", watch)
    monkeypatch.setattr(socket.socket, "connect", no_network)

    trace = tracing(Settings(_env_file=None))  # type: ignore[call-arg]
    graph = make_graph(
        Model(TRIAGE, APPROVE).runnable(), Model(PLAN).runnable()
    )  # the same graph back: no callback added
    assert trace.bind(graph) is graph and trace.callbacks == [] and not trace.on
    event = {"kind": "issue_opened", "repo": "o/r", "number": 1, "title": "t", "body": "b"}
    result = trace.bind(graph).invoke({"event": event}, {"configurable": {"thread_id": "t"}})
    trace.flush()
    assert result["outcome"] == "planned"
    assert imported == []


def test_langfuse_keys_without_the_extra_turn_tracing_off(no_langfuse_env, monkeypatch, caplog):
    monkeypatch.setitem(__import__("sys").modules, "langfuse", None)  # not installed
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        langfuse_public_key="pk-test",  # type: ignore[arg-type]
        langfuse_secret_key="sk-test",  # type: ignore[arg-type]
    )
    trace = tracing(settings)
    assert not trace.on
    assert "extra is not installed" in caplog.text


def test_the_summary_command_only_prints(tmp_path, capsys, monkeypatch):
    from agentic_daytrade_lab.orchestrator import schedule

    def no_shell(*args: Any, **kwargs: Any) -> str:
        raise AssertionError("the summary must not call gh")

    monkeypatch.setattr("agentic_daytrade_lab.orchestrator.board.run", no_shell)
    schedule.main(["--db", str(tmp_path / "c.sqlite"), "summary"])
    out = capsys.readouterr().out
    assert "No model call was recorded." in out and "gh issue comment 7" in out


def test_empty_langfuse_keys_from_the_example_env_are_off(no_langfuse_env, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "langfuse", None)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        langfuse_public_key="",  # type: ignore[arg-type]
        langfuse_secret_key="",  # type: ignore[arg-type]
    )
    assert not tracing(settings).on
