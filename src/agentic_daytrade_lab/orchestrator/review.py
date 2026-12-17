"""Checks on a plan, before a model reviews it (ADR 0006).

A small model's self-reported confidence is not evidence: on a stop-multiple conflict,
qwen2.5-coder:7b wrote "discuss with the team" and scored itself 0.80.
These rules read what the plan *says* instead.
"""

import re

from pydantic import BaseModel

from agentic_daytrade_lab.orchestrator.state import Plan

# The plan hands the decision back to people: escalate instead of executing it.
# "Decide whether" counts only as an order at the start of a step: inside a step it usually
# describes the code ("where the mark is used to decide whether to close a position").
_DEFERS = re.compile(
    r"\b(discuss|consult|ask (the )?(team|user|owner)|stakeholder|get approval)|^\W*decide whether",
    re.IGNORECASE,
)
# Models write hyphens as U+2010 to U+2015 or U+2212 (a non-breaking "stop-loss" is U+2011):
# read them all as "-".
_HYPHENS = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"})
# Steps the orchestrator never does on its own: shipping is a person's call.
_OUT_OF_SCOPE = re.compile(r"\b(deploy|release|production)\b", re.IGNORECASE)
_TEST = re.compile(r"\btests?\b|\btesting\b|\bpytest\b", re.IGNORECASE)

# Trading rules a plan may not change on its own (PRD §2): tier 1 is the constitution (E3),
# tier 2 the playbook (E4). Both belong to the owner. The words are specific on purpose:
# "stop-loss", not "stop"; "exit rule", not "exit", so ordinary code steps don't match.
_RULE_AREAS: list[tuple[int, str, re.Pattern[str]]] = [
    (tier, name, re.compile(pattern, re.IGNORECASE))
    for tier, name, pattern in [
        (1, "day budget", r"\bday(ly)? budget\b"),
        (1, "loss or profit limit", r"\b(daily|weekly) (loss|target|limit)s?\b|\bloss limits?\b"),
        (1, "data age limit", r"\bdata age\b|\bfresh(ness)?\b|\bstale(ness)?\b|max\w*age"),
        (1, "macro release window", r"\bmacro (release|event)s?\b"),
        (1, "kill switch", r"\bkill[- ]?switch\b"),
        (1, "constitution", r"\bconstitution\b"),
        (
            2,
            "stop-loss",
            r"\bstop[- ]?loss(es)?\b|\bstop (level|price|order)s?\b|\btrailing stops?\b",
        ),
        (
            2,
            "exits",
            r"\bexit (rules?|steps?|levels?|targets?|sizes?)\b|\btake[- ]?profit\b|\brunner\b",
        ),
        (2, "entries", r"\bentry (rules?|signals?|prices?|conditions?)\b|\bre-?entr(y|ies)\b"),
        (2, "position building", r"\btranches?\b|\bslices?\b|\bbreak-?even\b"),
        (2, "wall ranges", r"\bwall ranges?\b|\bgamma regime\b"),
        (2, "flow confirmation", r"\bflow confirmation\b"),
    ]
]
# A step changes a rule when it alters its behaviour or puts a number on it.
_CHANGES = re.compile(
    r"\b(modify|change|alter|replace|tighten|widen|raise|lower|increase|decrease|disable|"
    r"remove|skip|allow|forbid|prevent|threshold|instead of|"
    r"only (act|execute|fire|trigger|exit|enter|at|when|if|on))\b|\d",
    re.IGNORECASE,
)


class PlanCheck(BaseModel):
    rule_changes: list[str]  # tier 1/2 rule changes: route to escalate, the owner decides
    defers: list[str]  # steps that ask a person: route to escalate
    problems: list[str]  # fixable by the planner: retry with these as feedback


# A number, not digits inside a name (M2, C10, 0DTE, ADR 0005's id stays a number).
_NUMBER = re.compile(r"(?<![A-Za-z_\d.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![A-Za-z_\d])")


def numbers(text: str) -> set[float]:
    """Every number in a text, with its percentage forms (1.25 % is also 0.0125, and back)."""
    found = set()
    for match in _NUMBER.findall(text):
        value = float(match.replace(",", ""))
        found |= {value, value / 100, value * 100}
    return found


# Arithmetic, not rule values: `wall * (1 - pct)`, `pct / 100`, `x > 0`.
_ARITHMETIC = {0.0, 1.0, 100.0}


def _decided(step: str, decided: str) -> bool:
    """True when every number in the step is one the owner's decided text already holds."""
    allowed = numbers(decided) | _ARITHMETIC
    return all(
        any(abs(v - a) <= 1e-9 * max(1.0, abs(a)) for a in allowed)
        for v in (float(m.replace(",", "")) for m in _NUMBER.findall(step))
    )


def rule_changes(steps: list[str], decided: str | None = None) -> list[str]:
    """Steps that change a tier 1 or tier 2 rule: `tier 2 rule change (stop-loss): <step>`.

    A test step is not a change: testing a rule's behaviour is always allowed.
    `decided` is the text of a story whose rule values the owner already decided (label
    `rules-decided`): a step that uses only those numbers implements the decision, so it
    passes; a step with any other number is still the owner's call.
    """
    found = []
    for step in steps:
        step = step.translate(_HYPHENS)
        if _TEST.search(step) or not _CHANGES.search(step):
            continue
        if decided is not None and _decided(step, decided):
            continue
        for tier, name, pattern in _RULE_AREAS:
            if pattern.search(step):
                found.append(f"tier {tier} rule change ({name}): {step}")
                break
    return found


def check_plan(plan: Plan, decided: str | None = None) -> PlanCheck:
    defers = [s for s in plan.steps if _DEFERS.search(s.translate(_HYPHENS))]
    problems = [
        f"out of scope (a person ships): {s!r}" for s in plan.steps if _OUT_OF_SCOPE.search(s)
    ]
    if not any(_TEST.search(s) for s in plan.steps):
        problems.append("no step adds or runs a test")
    return PlanCheck(
        rule_changes=rule_changes(plan.steps, decided), defers=defers, problems=problems
    )
