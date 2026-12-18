"""The comment text for an orchestrator result."""

from types import SimpleNamespace

from agentic_daytrade_lab.orchestrator.comment import comment_for
from agentic_daytrade_lab.orchestrator.state import Plan, Triage


def test_a_planned_run():
    result = {
        "triage": Triage(
            work="bug",
            priority="P2",
            summary="Backfill crashes on a day with no trades",
            needs_human=False,
        ),
        "plan": Plan(
            steps=["Return an empty list when a day has no trades", "Add a test for that day"],
            confidence=0.95,
        ),
        "outcome": "planned",
        "log": [],
    }
    assert comment_for(result) == (
        "🤖 **Orchestrator**\n"
        "Triage: bug · P2 · Backfill crashes on a day with no trades\n"
        "Plan:\n"
        "1. Return an empty list when a day has no trades\n"
        "2. Add a test for that day\n"
        "Confidence: 0.95"
    )


def test_a_paused_run():
    value = {"question": "q", "reason": "tier 2 rule change (stop-loss)", "event": {}}
    text = comment_for({"__interrupt__": [SimpleNamespace(value=value)]})
    assert text.startswith("🤖 **Orchestrator**")
    assert "Needs the owner: tier 2 rule change (stop-loss)" in text
    assert text.endswith("Reply on this issue with your decision.")
