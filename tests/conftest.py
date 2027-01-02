"""Fake models: the tests never reach a network or need a key."""

from collections.abc import Callable
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import RetryPolicy

from agentic_daytrade_lab.llm import Models
from agentic_daytrade_lab.orchestrator.graph import build_graph
from agentic_daytrade_lab.orchestrator.state import Event

TRIAGE_BUG = '{"work": "bug", "priority": "P1", "summary": "stale mark", "needs_human": false}'
TRIAGE_ASK = '{"work": "feature", "priority": "P2", "summary": "widen stop", "needs_human": true}'
GOOD_PLAN = '```json\n{"steps": ["guard on MarkLive", "add a test"], "confidence": 0.8}\n```'
LOW_PLAN = '{"steps": ["guess"], "confidence": 0.2}'
APPROVE = '{"approved": true, "needs_human": false, "problems": []}'
CONFLICT = "<<<<<<< HEAD\nSTOP_MULTIPLE = 2.0\n=======\nSTOP_MULTIPLE = 2.5\n>>>>>>> feat/x"


@pytest.fixture(autouse=True)
def idle_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The machine's real load never decides a test: the studies' load guards see an idle one.

    On the owner's machine the live bot and the agents' own checks run beside the tests; a
    load of 8.4 failed a research test in the dev agent's run of #463 (2027-01-02). A test of
    the guard itself sets the load it needs (`test_research_range_width`) or the limit.
    """
    import os

    monkeypatch.setattr(os, "getloadavg", lambda: (0.0, 0.0, 0.0))


def event(kind: str = "issue_opened", body: str = "b") -> Event:
    return {"kind": kind, "repo": "o/r", "number": 1, "title": "t", "body": body}  # type: ignore[typeddict-item]


def fake(*replies: str) -> FakeListChatModel:
    return FakeListChatModel(responses=list(replies))


def flaky(errors: int, *replies: str) -> RunnableLambda[Any, BaseMessage]:
    """Raises ConnectionError `errors` times, then gives `replies` in order."""
    calls = {"n": 0}

    def call(_: Any) -> BaseMessage:
        calls["n"] += 1
        if calls["n"] <= errors:
            raise ConnectionError("provider unreachable")
        return AIMessage(content=replies[calls["n"] - errors - 1])

    return RunnableLambda(call)


GraphFactory = Callable[..., Any]


@pytest.fixture
def make_graph() -> GraphFactory:
    def factory(light: Any, heavy: Any, max_attempts: int = 3) -> Any:
        return build_graph(
            Models(light=light, heavy=heavy),
            max_attempts=max_attempts,
            checkpointer=InMemorySaver(),
            retry_policy=RetryPolicy(
                max_attempts=3, initial_interval=0.0, jitter=False, retry_on=ConnectionError
            ),
        )

    return factory


def thread(name: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": name}}
