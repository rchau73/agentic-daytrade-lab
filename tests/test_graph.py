from langgraph.types import Command

from tests.conftest import (
    APPROVE,
    CONFLICT,
    GOOD_PLAN,
    LOW_PLAN,
    TRIAGE_ASK,
    TRIAGE_BUG,
    event,
    fake,
    flaky,
    thread,
)

NO_TEST_PLAN = '{"steps": ["guard on MarkLive"], "confidence": 0.9}'
DECISION = "Decision: docs/product/decisions/2026-12-17-wall-ranges.md"
DEFERRING_PLAN = '{"steps": ["discuss with the team", "add a test"], "confidence": 0.8}'


def test_issue_is_triaged_planned_and_reviewed(make_graph):
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake(GOOD_PLAN))
    result = graph.invoke({"event": event()}, thread("a"))
    assert result["outcome"] == "planned"
    assert result["triage"].priority == "P1"
    assert result["plan"].steps == ["guard on MarkLive", "add a test"]
    assert result["review"].approved
    assert result["attempts"] == 1


def test_ci_failure_and_conflict_skip_triage(make_graph):
    for kind in ("ci_failed", "merge_conflict"):
        graph = make_graph(fake(APPROVE), fake(GOOD_PLAN))
        result = graph.invoke({"event": event(kind)}, thread(kind))
        assert result["outcome"] == "planned"
        assert "triage" not in result


def test_bad_answers_are_retried_with_feedback(make_graph):
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake("no json here", LOW_PLAN, GOOD_PLAN))
    result = graph.invoke({"event": event()}, thread("b"))
    assert result["outcome"] == "planned"
    assert result["attempts"] == 3
    assert any("not a valid Plan" in line for line in result["log"])
    assert any("confidence 0.20" in line for line in result["log"])


def test_out_of_attempts_pauses_for_a_person_then_resumes(make_graph):
    graph = make_graph(fake(TRIAGE_BUG), fake(LOW_PLAN), max_attempts=2)
    paused = graph.invoke({"event": event()}, thread("c"))
    assert "outcome" not in paused
    assert "confidence" in paused["__interrupt__"][0].value["reason"]

    resumed = graph.invoke(Command(resume="split the issue in two"), thread("c"))
    assert resumed["outcome"] == "resolved_by_human"
    assert resumed["human_answer"] == "split the issue in two"
    assert resumed["attempts"] == 2


def test_policy_issue_goes_straight_to_a_person(make_graph):
    graph = make_graph(fake(TRIAGE_ASK), fake("not called"))
    paused = graph.invoke({"event": event()}, thread("d"))
    assert paused["__interrupt__"][0].value["reason"] == "policy decision: widen stop"
    assert "plan" not in paused


def test_conflict_on_a_trading_parameter_goes_to_a_person_without_a_model(make_graph):
    graph = make_graph(fake("not called"), fake("not called"))
    paused = graph.invoke({"event": event("merge_conflict", CONFLICT)}, thread("g"))
    reason = paused["__interrupt__"][0].value["reason"]
    assert reason == "trading parameters differ: STOP_MULTIPLE: 2.0 vs 2.5"
    assert "attempts" not in paused


def test_unreadable_triage_goes_to_a_person(make_graph):
    graph = make_graph(fake("I think it's a bug"), fake("not called"))
    paused = graph.invoke({"event": event()}, thread("h"))
    assert paused["__interrupt__"][0].value["reason"].startswith("triage failed")


def test_a_plan_without_a_test_is_sent_back(make_graph):
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake(NO_TEST_PLAN, GOOD_PLAN))
    result = graph.invoke({"event": event()}, thread("i"))
    assert result["outcome"] == "planned"
    assert result["attempts"] == 2
    assert "review (rules): no step adds or runs a test" in result["log"]


def test_a_plan_that_defers_to_people_escalates_whatever_its_confidence(make_graph):
    graph = make_graph(fake(TRIAGE_BUG), fake(DEFERRING_PLAN))
    paused = graph.invoke({"event": event()}, thread("j"))
    reason = paused["__interrupt__"][0].value["reason"]
    assert reason == "the plan defers to people: discuss with the team"


def test_reviewer_rejection_is_fed_back_and_needs_human_escalates(make_graph):
    reject = '{"approved": false, "needs_human": false, "problems": ["guard the wrong mark"]}'
    graph = make_graph(fake(TRIAGE_BUG, reject, APPROVE), fake(GOOD_PLAN))
    result = graph.invoke({"event": event()}, thread("k"))
    assert result["outcome"] == "planned"
    assert result["attempts"] == 2
    assert "review (model): guard the wrong mark" in result["log"]

    ask = '{"approved": false, "needs_human": true, "problems": ["picks a new stop"]}'
    graph = make_graph(fake(TRIAGE_BUG, ask), fake(GOOD_PLAN))
    paused = graph.invoke({"event": event()}, thread("l"))
    assert paused["__interrupt__"][0].value["reason"] == "reviewer: picks a new stop"


def test_transient_provider_errors_are_retried_by_the_retry_policy(make_graph):
    graph = make_graph(flaky(2, TRIAGE_BUG, APPROVE), fake(GOOD_PLAN))
    result = graph.invoke({"event": event()}, thread("e"))
    assert result["outcome"] == "planned"


def test_a_plan_that_changes_a_trading_rule_goes_to_the_owner(make_graph):
    # The owner's run of 2026-12-17: the plan invented "10 minutes" for the stop-loss.
    rule_plan = (
        '{"steps": [{"description": "Modify the stop-loss to act only on marks under 10 minutes'
        ' old"}, "add a test"], "confidence": 0.9}'
    )
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake(rule_plan))
    paused = graph.invoke({"event": event()}, thread("rule"))
    reason = paused["__interrupt__"][0].value["reason"]
    assert reason == (
        "tier 2 rule change (stop-loss): "
        "Modify the stop-loss to act only on marks under 10 minutes old"
    )
    assert "plan #1: 2 steps, confidence 0.90" in paused["log"]  # parsed on the first try


def test_an_escalation_wins_over_a_leftover_planned_outcome(make_graph):
    # The owner's rerun: the old thread's "planned" made the router skip an escalation.
    rule_plan = (
        '{"steps": ["Skip the stop-loss when data is stale", "add a test"], "confidence": 0.9}'
    )
    graph = make_graph(fake(TRIAGE_BUG, APPROVE, TRIAGE_BUG), fake(GOOD_PLAN, rule_plan))
    first = graph.invoke({"event": event()}, thread("rerun"))
    assert first["outcome"] == "planned"
    again = graph.invoke({"event": event()}, thread("rerun"))  # same thread, by mistake
    assert "__interrupt__" in again


def test_a_new_run_of_an_event_gets_a_new_thread(make_graph):
    from agentic_daytrade_lab.orchestrator.cli import next_thread

    graph = make_graph(fake(TRIAGE_BUG, APPROVE, TRIAGE_BUG), fake(GOOD_PLAN, DEFERRING_PLAN))
    assert next_thread(graph, "issue_opened-1") == "issue_opened-1"
    graph.invoke({"event": event()}, thread("issue_opened-1"))  # finished: planned
    assert next_thread(graph, "issue_opened-1") == "issue_opened-1-2"
    graph.invoke({"event": event()}, thread("issue_opened-1-2"))  # paused for a person
    assert next_thread(graph, "issue_opened-1") is None


def test_a_rules_decided_story_implements_the_decided_value(make_graph):
    plan_11 = (
        '{"steps": ["Add a setting WALL_HALF_WIDTH_PCT, default 0.0125, for the wall ranges",'
        ' "add a test"], "confidence": 0.9}'
    )
    decided = event(body="half-width = 1.25 % (the owner's starting rule). " + DECISION)
    decided["labels"] = ["story", "rules-decided"]
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake(plan_11))
    assert graph.invoke({"event": decided}, thread("dec"))["outcome"] == "planned"

    undecided = event(body="half-width = 1.25 % (the owner's starting rule)")
    graph = make_graph(fake(TRIAGE_BUG, APPROVE), fake(plan_11))
    assert "__interrupt__" in graph.invoke({"event": undecided}, thread("undec"))


# --- the gate on a decided story (#460: a shadow the owner decided, stopped by triage) ----


def decided_event(body: str = "A shadow, no orders. " + DECISION):
    e = event(body=body)
    e["labels"] = ["story", "rules-decided"]
    return e


def test_a_decided_story_passes_the_triage_flag_and_is_planned(make_graph):
    graph = make_graph(fake(TRIAGE_ASK, APPROVE), fake(GOOD_PLAN))
    result = graph.invoke({"event": decided_event()}, thread("dec-gate"))
    assert result["outcome"] == "planned"
    assert any("triage flag cleared by rules-decided" in line for line in result["log"])


def test_the_label_without_a_cited_decision_still_stops(make_graph):
    graph = make_graph(fake(TRIAGE_ASK), fake("not called"))
    paused = graph.invoke({"event": decided_event("A shadow, no orders.")}, thread("no-file"))
    assert paused["__interrupt__"][0].value["reason"] == "policy decision: widen stop"


def test_a_decided_story_still_stops_on_an_undecided_value(make_graph):
    plan = '{"steps": ["Change the stop-loss to 3 %", "add a test"], "confidence": 0.9}'
    graph = make_graph(fake(TRIAGE_ASK), fake(plan))
    paused = graph.invoke({"event": decided_event()}, thread("dec-value"))
    assert "rule change" in paused["__interrupt__"][0].value["reason"]


def test_a_decided_story_still_stops_when_the_reviewer_asks_for_a_person(make_graph):
    ask = '{"approved": false, "needs_human": true, "problems": ["picks a new limit"]}'
    graph = make_graph(fake(TRIAGE_ASK, ask), fake(GOOD_PLAN))
    paused = graph.invoke({"event": decided_event()}, thread("dec-review"))
    assert paused["__interrupt__"][0].value["reason"] == "reviewer: picks a new limit"


def test_a_parameter_conflict_stops_even_on_a_decided_story(make_graph):
    e = event("merge_conflict", CONFLICT + "\n" + DECISION)
    e["labels"] = ["rules-decided"]
    graph = make_graph(fake("not called"), fake("not called"))
    paused = graph.invoke({"event": e}, thread("dec-conflict"))
    assert paused["__interrupt__"][0].value["reason"].startswith("trading parameters differ")
