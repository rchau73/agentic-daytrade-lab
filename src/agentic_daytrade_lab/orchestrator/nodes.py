"""The graph's nodes. Each takes the state and returns only the keys it changes."""

import json
import re
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.types import interrupt
from pydantic import BaseModel, ValidationError

from agentic_daytrade_lab.llm import ChatRunnable, Models
from agentic_daytrade_lab.orchestrator.policy import policy_hits
from agentic_daytrade_lab.orchestrator.review import check_plan
from agentic_daytrade_lab.orchestrator.state import (
    Event,
    OrchestratorState,
    Plan,
    Review,
    Triage,
)

MIN_CONFIDENCE = 0.5
RULES_DECIDED = "rules-decided"  # set by the PM on stories that implement decided rule values
# The owner's merged decision a rules-decided story must cite for the label to count.
DECISION_FILE = re.compile(r"docs/product/decisions/\d{4}-\d{2}-\d{2}-[\w-]+\.md")

_OUTER_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def parse_reply[T: BaseModel](message: BaseMessage, model: type[T]) -> T:
    """Read a JSON object from a model's reply: bare, wrapped in one code fence, or in prose.

    The reply is tried as it is first: a plan's own steps may hold a fenced code block
    (```python … ```), and taking that inner fence for the answer lost valid plans.
    Raises ValueError when no reading gives a valid object, which the graph counts as a
    failed attempt.
    """
    text = str(message.text)  # joins the text blocks: Gemini 3 replies with a list of blocks
    text = text.strip()
    candidates = [text]
    if outer := _OUTER_FENCE.match(text):
        candidates.append(outer.group(1))
    candidates.append(text[text.find("{") : text.rfind("}") + 1])
    error: Exception | None = None
    for candidate in candidates:
        try:
            return model.model_validate(json.loads(candidate))
        except (json.JSONDecodeError, ValidationError) as err:
            error = error or err
    raise ValueError(f"reply is not a valid {model.__name__}: {error}")


def _ask(model: ChatRunnable, system: str, user: str) -> BaseMessage:
    return model.invoke([SystemMessage(content=system), HumanMessage(content=user)])


def _describe(state: OrchestratorState) -> str:
    event = state["event"]
    return f"{event['title']}\n\n{event['body']}"


TRIAGE_PROMPT = (
    "You triage GitHub issues for a crypto day-trading bot. Reply with JSON only: "
    '{"work": "bug|feature|chore|question", "priority": "P0|P1|P2|P3", '
    '"summary": "one sentence", "needs_human": true|false}. '
    "needs_human is true when the issue changes a trading rule, a risk limit or a policy."
)

PLAN_PROMPTS = {
    "issue_opened": "Plan the code change that closes this issue.",
    "ci_failed": "Read this CI failure and plan the fix.",
    "merge_conflict": "Plan how to resolve this merge conflict, keeping both sides' intent.",
}
PLAN_FORMAT = (
    'Reply with JSON only: {"steps": ["..."], "confidence": 0.0-1.0}. '
    "Steps are concrete code changes and must include adding or running a test. "
    "Do not deploy or release: a person does that. "
    "Never choose or change a trading rule or its value (a stop-loss, an exit, an entry, a "
    "limit, a threshold): the owner decides those, so say what needs deciding instead. "
    "Lower the confidence when the right fix needs a decision you cannot make."
)

REVIEW_PROMPT = (
    "You review a plan written by another engineer for a crypto day-trading bot. "
    "Approve it only if every step is a concrete code or test change that addresses the request. "
    'Reply with JSON only: {"approved": true|false, "needs_human": true|false, '
    '"problems": ["..."]}. needs_human is true when the plan picks a trading-rule value, '
    "a risk limit or a policy without a person having decided it."
)


def make_triage(models: Models) -> Any:
    def triage(state: OrchestratorState) -> OrchestratorState:
        try:
            result = parse_reply(_ask(models.light, TRIAGE_PROMPT, _describe(state)), Triage)
        except ValueError as err:  # unknown priority and policy impact: a person triages it
            reason = f"triage failed: {err}"
            return {"escalation_reason": reason, "log": [reason]}
        return {"triage": result, "log": [f"triage: {result.work} {result.priority}"]}

    return triage


def decided_story(event: Event) -> bool:
    """A story the owner already decided: label `rules-decided` and a cited decision file.

    The PM sets the label only on stories that implement a merged decision (docs/process.md).
    The label alone is not enough: the body must name the decision file too.
    """
    return RULES_DECIDED in event.get("labels", []) and bool(DECISION_FILE.search(event["body"]))


def gate(state: OrchestratorState) -> OrchestratorState:
    """Hand policy decisions to a person before any plan is written (ADR 0006).

    On a decided story the triage model's "needs a person" is no reason to stop: the owner
    decided, and the plan review still checks every value against the story's text. A
    conflict on a trading parameter always stops, with or without the label.
    """
    reasons = []
    log = []
    if (triage := state.get("triage")) and triage.needs_human:
        if decided_story(state["event"]):
            log.append(f"gate: triage flag cleared by {RULES_DECIDED} ({triage.summary})")
        else:
            reasons.append(f"policy decision: {triage.summary}")
    if hits := policy_hits(state["event"]["body"]):
        reasons.append("trading parameters differ: " + "; ".join(hits))
    if reasons:
        reason = " | ".join(reasons)
        return {"escalation_reason": reason, "log": [*log, f"gate: {reason}"]}
    return {"log": [*log, "gate: clear"]}


def make_plan(models: Models) -> Any:
    def plan(state: OrchestratorState) -> OrchestratorState:
        event = state["event"]
        attempt = state.get("attempts", 0) + 1
        user = _describe(state)
        if error := state.get("last_error"):
            user += f"\n\nYour previous plan was rejected: {error}"
        failed: OrchestratorState = {"attempts": attempt, "plan_ok": False}
        try:
            reply = _ask(models.heavy, f"{PLAN_PROMPTS[event['kind']]} {PLAN_FORMAT}", user)
            result = parse_reply(reply, Plan)
        except ValueError as err:
            return failed | {"last_error": str(err), "log": [f"plan #{attempt}: {err}"]}
        if result.confidence < MIN_CONFIDENCE:
            error = f"confidence {result.confidence:.2f} under {MIN_CONFIDENCE}"
            return failed | {"last_error": error, "log": [f"plan #{attempt}: {error}"]}
        return {
            "plan": result,
            "plan_ok": True,
            "attempts": attempt,
            "log": [
                f"plan #{attempt}: {len(result.steps)} steps, confidence {result.confidence:.2f}"
            ],
        }

    return plan


def make_review(models: Models) -> Any:
    def review(state: OrchestratorState) -> OrchestratorState:
        plan = state["plan"]
        event = state["event"]
        decided = event["body"] if decided_story(event) else None
        check = check_plan(plan, decided)
        if check.rule_changes:  # the owner's call, whatever the plan's confidence (ADR 0006)
            reason = " | ".join(check.rule_changes)
            return {"escalation_reason": reason, "log": [f"review: {reason}"]}
        if check.defers:
            reason = "the plan defers to people: " + "; ".join(check.defers)
            return {"escalation_reason": reason, "log": [f"review: {reason}"]}
        if check.problems:
            error = "; ".join(check.problems)
            return {"last_error": error, "log": [f"review (rules): {error}"]}

        steps = "\n".join(f"- {s}" for s in plan.steps)
        user = f"Request:\n{_describe(state)}\n\nPlan:\n{steps}"
        if decided is not None:
            user += (
                "\n\nThe rule values written in the request are the owner's decisions: a plan "
                "that uses exactly those values does not need a person."
            )
        try:
            result = parse_reply(_ask(models.light, REVIEW_PROMPT, user), Review)
        except ValueError as err:  # an unreadable review approves nothing
            error = f"review failed: {err}"
            return {"last_error": error, "log": [error]}
        if result.needs_human:
            reason = "reviewer: " + ("; ".join(result.problems) or "needs a person's decision")
            return {"review": result, "escalation_reason": reason, "log": [reason]}
        if not result.approved:
            error = "; ".join(result.problems) or "rejected without a reason"
            return {"review": result, "last_error": error, "log": [f"review (model): {error}"]}
        return {"review": result, "outcome": "planned", "log": ["review: approved"]}

    return review


def escalate(state: OrchestratorState) -> OrchestratorState:
    """Pause until a person answers (LangGraph interrupt; the checkpointer keeps the state)."""
    reason = state.get("escalation_reason") or state.get("last_error", "unknown")
    answer = interrupt(
        {"question": "The agents need a decision.", "reason": reason, "event": state["event"]}
    )
    return {
        "human_answer": str(answer),
        "outcome": "resolved_by_human",
        "log": [f"escalated: {reason}"],
    }
