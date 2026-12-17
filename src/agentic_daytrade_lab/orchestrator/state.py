"""The orchestrator's state and the structured replies it expects from models."""

import operator
from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, Field, field_validator

EventKind = Literal["issue_opened", "ci_failed", "merge_conflict"]
Outcome = Literal["planned", "escalated", "resolved_by_human"]


class Event(TypedDict):
    """A GitHub event, reduced to what the agents read."""

    kind: EventKind
    repo: str
    number: int
    title: str
    body: str
    labels: NotRequired[list[str]]  # `rules-decided`: the body holds the owner's rule values


class Triage(BaseModel):
    work: Literal["bug", "feature", "chore", "question"]
    priority: Literal["P0", "P1", "P2", "P3"]
    summary: str = Field(min_length=1)
    needs_human: bool = Field(
        description="True when it changes a policy or a trading rule: a person decides."
    )


class Plan(BaseModel):
    steps: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)

    @field_validator("steps", mode="before")
    @classmethod
    def _steps_as_text(cls, value: object) -> object:
        """Accept `{"description": "..."}` steps: models send them, and a retry costs a call."""
        if not isinstance(value, list):
            return value
        return [_step_text(step) for step in value]


def _step_text(step: object) -> object:
    if isinstance(step, dict):
        for key in ("description", "step", "text", "action", "title"):
            if isinstance(step.get(key), str):
                return step[key]
    return step


class Review(BaseModel):
    approved: bool
    needs_human: bool = Field(
        description="True when the plan needs a decision only a person can make."
    )
    problems: list[str] = Field(default_factory=list)


class OrchestratorState(TypedDict, total=False):
    event: Event
    triage: Triage
    plan: Plan
    plan_ok: bool  # the latest plan attempt parsed and was confident enough
    review: Review
    attempts: int
    last_error: str
    escalation_reason: str
    human_answer: str
    outcome: Outcome
    log: Annotated[list[str], operator.add]  # appended by every node, never overwritten
