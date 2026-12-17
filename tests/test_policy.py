import pytest

from agentic_daytrade_lab.orchestrator.policy import conflict_hunks, policy_hits
from agentic_daytrade_lab.orchestrator.review import check_plan
from agentic_daytrade_lab.orchestrator.state import Plan


def conflict(ours: str, theirs: str) -> str:
    return f"<<<<<<< HEAD\n{ours}\n=======\n{theirs}\n>>>>>>> feat/x"


@pytest.mark.parametrize(
    ("ours", "theirs", "hit"),
    [
        ("STOP_MULTIPLE = 2.0", "STOP_MULTIPLE = 2.5", "STOP_MULTIPLE: 2.0 vs 2.5"),
        (
            "delta_exit_threshold: 0.30",
            "delta_exit_threshold: 0.35",
            "delta_exit_threshold: 0.30 vs 0.35",
        ),
        ("cfg.max_leg_size = 2", "", "cfg.max_leg_size: 2 vs (absent)"),
    ],
)
def test_a_policy_parameter_set_differently_is_a_hit(ours, theirs, hit):
    assert policy_hits(conflict(ours, theirs)) == [hit]


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ("STOP_MULTIPLE = 2.0", "STOP_MULTIPLE = 2.0"),  # both sides agree
        ("LOG_LEVEL = 'info'", "LOG_LEVEL = 'debug'"),  # not a policy name
        ("print('a')", "print('b')"),  # not an assignment
    ],
)
def test_other_conflicts_are_not_hits(ours, theirs):
    assert policy_hits(conflict(ours, theirs)) == []


def test_text_without_conflict_markers_has_no_hunks():
    assert conflict_hunks("STOP_MULTIPLE = 2.0") == []
    assert policy_hits("STOP_MULTIPLE = 2.0\n=======\nSTOP_MULTIPLE = 3") == []


def test_several_hunks_are_all_read():
    text = conflict("A = 1", "A = 2") + "\n" + conflict("RISK_LIMIT = 1", "RISK_LIMIT = 2")
    assert len(conflict_hunks(text)) == 2
    assert policy_hits(text) == ["RISK_LIMIT: 1 vs 2"]


def plan(*steps: str) -> Plan:
    return Plan(steps=list(steps), confidence=0.9)


def test_check_plan_passes_a_concrete_tested_plan():
    check = check_plan(
        plan("guard the stop on MarkLive in exits.py", "add a pytest for a stale mark")
    )
    assert check.defers == [] and check.problems == []


def test_check_plan_finds_deferrals_scope_and_missing_tests():
    check = check_plan(plan("Decide whether to keep 2.0", "Deploy the changes to production"))
    assert check.defers == ["Decide whether to keep 2.0"]
    assert check.problems == [
        "out of scope (a person ships): 'Deploy the changes to production'",
        "no step adds or runs a test",
    ]
