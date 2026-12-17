import pytest
from pydantic import ValidationError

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


# --- #36: a plan may not change a tier 1 or tier 2 rule on its own ---------------------------

OWNER_RUN = [  # the plan the owner's run approved on 2026-12-17
    "Modify the stop-loss logic to only act on live marks. This involves checking the timestamp "
    "of the last quote and only executing the stop-loss if the quote is within a certain time "
    "frame (e.g., less than 10 minutes old).",
    "Add a new function `is_mark_live(mark)` that checks if the mark is within the acceptable "
    "time frame.",
    "Update the stop-loss function to use `is_mark_live(mark)` before executing the stop-loss.",
    "Write unit tests to ensure that the stop-loss only acts on live marks.",
]


def test_the_owners_run_is_a_tier_2_rule_change():
    check = check_plan(plan(*OWNER_RUN))
    assert check.rule_changes == [f"tier 2 rule change (stop-loss): {OWNER_RUN[0]}"]


@pytest.mark.parametrize(
    ("step", "tier", "area"),
    [
        ("Raise the daily loss limit to 1.5 B", 1, "loss or profit limit"),
        ("Change the data age for flow to 2 s", 1, "data age limit"),
        ("Skip the macro release window on Fridays", 1, "macro release window"),
        ("Widen the trailing stop on the runner", 2, "stop-loss"),
        ("Change exit step sizes to 20/20/20/20/20", 2, "exits"),
        ("Allow re-entries only at VWAP", 2, "entries"),
        ("Increase the tranches from 5 to 6", 2, "position building"),
        ("Widen the wall range to 2 %", 2, "wall ranges"),
    ],
)
def test_rule_changes_are_found_with_their_tier(step, tier, area):
    assert check_plan(plan(step, "add a test")).rule_changes == [
        f"tier {tier} rule change ({area}): {step}"
    ]


@pytest.mark.parametrize(
    "step",
    [
        "Fix the crash in the candle backfill when a day has no trades",  # no rule area
        "Log the stop-loss decision with its snapshot",  # a rule area, no change
        "Add a test that the stop-loss closes at 2 B",  # a test step: testing is allowed
        "Change the exit code of the CLI to 2",  # "exit code" is not an exit rule
        "Stop the recorder after 3 reconnect failures",  # "stop" alone is not a stop-loss
        "Remove the duplicate log entries",  # "entries" alone is not an entry rule
    ],
)
def test_ordinary_code_steps_are_not_rule_changes(step):
    assert check_plan(plan(step, "add a test")).rule_changes == []


def test_steps_sent_as_objects_are_read_as_text():
    parsed = Plan.model_validate(
        {
            "steps": [{"description": "Guard the backfill"}, {"step": "Add a test"}, "Run pytest"],
            "confidence": 0.8,
        }
    )
    assert parsed.steps == ["Guard the backfill", "Add a test", "Run pytest"]


def test_a_step_object_without_text_is_still_invalid():
    with pytest.raises(ValidationError):
        Plan.model_validate({"steps": [{"n": 1}], "confidence": 0.8})


# --- the owner's second run (2026-12-17): what slipped through ------------------------------

NB = chr(0x2011)  # the non-breaking hyphen the model wrote in "stop-loss"

SECOND_RUN = [
    f"Search the repository for the stop{NB}loss execution logic.",
    "In that function, locate where the current market mark/quote is retrieved and used to "
    "decide whether to close a position.",
    "Add a freshness check: compare the timestamp of the incoming mark with the current system "
    "time. Define a constant `MAX_MARK_AGE_MS` (e.g., 5 * 60 * 1000 for 5 minutes).",
    "If `now - mark.timestamp > MAX_MARK_AGE_MS`, treat the mark as stale: log a warning and "
    f"skip the stop{NB}loss evaluation for this tick.",
    "Add a unit test with a mark 10 minutes old.",
]


def test_the_second_run_is_a_data_age_rule_change_and_defers_nothing():
    check = check_plan(plan(*SECOND_RUN))
    assert check.defers == []  # "decide whether" describes the code here
    assert [c.split(":")[0] for c in check.rule_changes] == [
        "tier 1 rule change (data age limit)",
        "tier 1 rule change (data age limit)",
    ]


def test_unicode_hyphens_are_read_as_hyphens():
    step = f"Change the stop{NB}loss to 1.5 B"
    assert check_plan(plan(step, "add a test")).rule_changes == [
        f"tier 2 rule change (stop-loss): {step.replace(NB, '-')}"
    ]


def test_decide_whether_still_defers_as_an_order():
    assert check_plan(plan("Decide whether to keep 2.0", "add a test")).defers == [
        "Decide whether to keep 2.0"
    ]


# --- stories that implement the owner's decided values (label rules-decided) --------------

STORY_11 = (
    "Wall range = wall ± a half-width. Starting rule, until study M1/M2 calibrates it: "
    "half-width = the owner's example ratio (±1.25 %, i.e. 40,000 → 39,500 to 40,500), "
    "as a setting."
)
FREE_RUN_11 = (  # what gpt-oss-120b planned for #11 on 2026-12-17
    "Add a configuration entry `WALL_HALF_WIDTH_PCT` (default 0.0125) in the existing config "
    "system. Document that this is the half-width percentage used to compute wall ranges."
)


def test_a_decided_value_passes_on_a_rules_decided_story():
    assert check_plan(plan(FREE_RUN_11, "add a test"), decided=STORY_11).rule_changes == []


def test_without_the_label_the_same_step_goes_to_the_owner():
    assert check_plan(plan(FREE_RUN_11, "add a test")).rule_changes != []


def test_a_number_the_owner_did_not_decide_still_goes_to_the_owner():
    step = "Change the wall range half-width to 2 % by default"
    assert check_plan(plan(step, "add a test"), decided=STORY_11).rule_changes == [
        f"tier 2 rule change (wall ranges): {step}"
    ]


def test_numbers_are_read_with_thousands_and_percent_forms():
    from agentic_daytrade_lab.orchestrator.review import numbers

    assert {40000.0, 1.25, 0.0125, 125.0} <= numbers("40,000 and 1.25 %")


def test_formula_constants_are_not_rule_values():
    # The free agents' second run: "low = wall * (1 - WALL_HALF_WIDTH_PCT)" was escalated.
    step = "Compute wall ranges: low = wall * (1 - WALL_HALF_WIDTH_PCT), default 0.0125"
    assert check_plan(plan(step, "add a test"), decided=STORY_11).rule_changes == []
