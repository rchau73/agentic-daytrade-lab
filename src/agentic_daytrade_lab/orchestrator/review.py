"""Checks on a plan, before a model reviews it (ADR 0006).

A small model's self-reported confidence is not evidence: on a stop-multiple conflict,
qwen2.5-coder:7b wrote "discuss with the team" and scored itself 0.80.
These rules read what the plan *says* instead.
"""

import re

from pydantic import BaseModel

from agentic_daytrade_lab.orchestrator.state import Plan

# The plan hands the decision back to people: escalate instead of executing it.
_DEFERS = re.compile(
    r"\b(discuss|consult|ask (the )?(team|user|owner)|decide whether|stakeholder|get approval)",
    re.IGNORECASE,
)
# Steps the orchestrator never does on its own: shipping is a person's call.
_OUT_OF_SCOPE = re.compile(r"\b(deploy|release|production)\b", re.IGNORECASE)
_TEST = re.compile(r"\btests?\b|\btesting\b|\bpytest\b", re.IGNORECASE)


class PlanCheck(BaseModel):
    defers: list[str]  # steps that ask a person: route to escalate
    problems: list[str]  # fixable by the planner: retry with these as feedback


def check_plan(plan: Plan) -> PlanCheck:
    defers = [s for s in plan.steps if _DEFERS.search(s)]
    problems = [
        f"out of scope (a person ships): {s!r}" for s in plan.steps if _OUT_OF_SCOPE.search(s)
    ]
    if not any(_TEST.search(s) for s in plan.steps):
        problems.append("no step adds or runs a test")
    return PlanCheck(defers=defers, problems=problems)
