"""The Markdown comment posted on an issue for an orchestrator result."""

from typing import Any

HEADER = "🤖 **Orchestrator**"
# Ends every comment an agent posts with the owner's account, so it is never read as the owner's
# answer (poll.owner_reply).
ORCHESTRATOR_TAG = "<!-- agent:orchestrator -->"


def comment_for(result: dict[str, Any]) -> str:
    """The comment for a finished run (triage and plan) or a run paused for the owner.

    A paused run carries `__interrupt__`; its first value holds the reason a person must decide.
    """
    if paused := result.get("__interrupt__"):
        reason = paused[0].value["reason"]
        return f"{HEADER}\nNeeds the owner: {reason}\nReply on this issue with your decision."
    triage, plan = result["triage"], result["plan"]
    steps = [f"{n}. {step}" for n, step in enumerate(plan.steps, start=1)]
    lines = [
        HEADER,
        f"Triage: {triage.work} · {triage.priority} · {triage.summary}",
        "Plan:",
        *steps,
        f"Confidence: {plan.confidence:.2f}",
    ]
    return "\n".join(lines)
