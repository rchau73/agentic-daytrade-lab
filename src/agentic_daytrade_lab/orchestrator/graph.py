"""The orchestrator graph.

    START ─┬─ issue_opened ─► triage ─┐
           └─ ci_failed / merge_conflict ─► gate ─┬─ policy decision ─► escalate ─► END
                                                  └─► plan
    plan ──┬─ valid & confident ─► review ─┬─ approved ──────────► END
           │                               ├─ needs a person ────► escalate
           │                               └─ rejected ─┐
           └─ bad answer ───────────────────────────────┴─► plan again, or escalate

Two kinds of retry, kept apart on purpose (ADR 0003):
- transient errors (network, provider outage) are retried by LangGraph's RetryPolicy, with backoff;
- bad answers (invalid JSON, low confidence, a rejected review) are retried by the graph itself,
  with the rejection as feedback, and escalated to a person after `max_attempts`.
Policy decisions never reach a model's judgement alone: the rule-based gate and review (ADR 0006).
"""

from typing import Any, Literal

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from agentic_daytrade_lab.llm import Models
from agentic_daytrade_lab.orchestrator.nodes import (
    escalate,
    gate,
    make_plan,
    make_review,
    make_triage,
)
from agentic_daytrade_lab.orchestrator.state import OrchestratorState

TRANSIENT_ERRORS: tuple[type[Exception], ...] = (ConnectionError, TimeoutError)


def route_event(state: OrchestratorState) -> Literal["triage", "gate"]:
    return "triage" if state["event"]["kind"] == "issue_opened" else "gate"


def after_gate(state: OrchestratorState) -> Literal["escalate", "plan"]:
    return "escalate" if state.get("escalation_reason") else "plan"


def build_graph(
    models: Models,
    *,
    max_attempts: int = 3,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    retry_policy: RetryPolicy | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    retry = retry_policy or RetryPolicy(max_attempts=3, retry_on=TRANSIENT_ERRORS)

    def retry_or_escalate(state: OrchestratorState) -> Literal["plan", "escalate"]:
        return "plan" if state.get("attempts", 0) < max_attempts else "escalate"

    def after_plan(state: OrchestratorState) -> Literal["review", "plan", "escalate"]:
        return "review" if state.get("plan_ok") else retry_or_escalate(state)

    def after_review(state: OrchestratorState) -> Literal["done", "plan", "escalate"]:
        # Escalation first: a person's decision is never skipped (a rerun on an old thread
        # once carried "planned" over and bypassed one).
        if state.get("escalation_reason"):
            return "escalate"
        if state.get("outcome") == "planned":
            return "done"
        return retry_or_escalate(state)

    graph = StateGraph(OrchestratorState)
    graph.add_node("triage", make_triage(models), retry_policy=retry)
    graph.add_node("gate", gate)
    graph.add_node("plan", make_plan(models), retry_policy=retry)
    graph.add_node("review", make_review(models), retry_policy=retry)
    graph.add_node("escalate", escalate)

    graph.add_conditional_edges(START, route_event)
    graph.add_edge("triage", "gate")
    graph.add_conditional_edges("gate", after_gate)
    graph.add_conditional_edges("plan", after_plan)
    graph.add_conditional_edges(
        "review", after_review, {"done": END, "plan": "plan", "escalate": "escalate"}
    )
    graph.add_edge("escalate", END)
    return graph.compile(checkpointer=checkpointer)


def draw_mermaid() -> str:
    """The graph's shape as Mermaid, for docs/diagrams/orchestrator-graph.mmd.

    Generated from the code, so the diagram cannot drift (a test compares them).
    """
    idle = FakeListChatModel(responses=[""])
    return build_graph(Models(light=idle, heavy=idle)).get_graph().draw_mermaid()
