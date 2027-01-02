# 0006. Rules before model judgement: a policy gate and a plan review

- Status: Accepted
- Date: 2026-12-16

## Context

The first run on a local model (`qwen2.5-coder:7b`, ADR 0004) planned a merge conflict between `STOP_MULTIPLE = 2.0` and `2.5`.
Its own plan said "decide whether to keep 2.0 or 2.5… consider discussing with the team", yet it scored itself **0.80** confidence, above the 0.5 bar, so the graph accepted it.
Its plan for an issue also ended with "deploy to production and monitor", which the orchestrator must never do on its own.
A model's self-reported confidence is not evidence, least of all from a small model.

## Decision

Two checks, each rule-based before any model is asked:

1. **Policy gate** (`orchestrator/policy.py`, before planning): a conflict whose two sides set a trading or risk parameter (names matching stop, delta, DTE, margin, limit, threshold, multiple, size, risk…) to different values goes to a person.
   No model is called. The triage's `needs_human` (a model's opinion on an issue) also routes here.
   Except on a story the owner already decided (label `rules-decided` and a cited decision file, 2027-01-02): there the triage's opinion is logged, not obeyed, because the plan review below still checks every value against the story. A parameter conflict always stops.
2. **Plan review** (`orchestrator/review.py` and the `review` node, after planning):
   - rules first: a step that defers to people ("discuss", "decide whether", "consult") escalates; a step that deploys or releases, or a plan with no test step, is sent back with the reason;
   - then a reviewer model (the light tier) approves, rejects with problems (fed back to the planner), or flags a decision only a person can make.

## Consequences

- The STOP_MULTIPLE conflict now pauses for a person in 2 s, with no model call, instead of being "resolved" by a guess.
- A rejected plan costs one attempt and comes back with the reason; in the second real run the planner's first reply was malformed, the second passed rules and review, with a named function and a test step.
- The rules are regular expressions: cheap and testable, but a parameter named outside the list slips past the gate. The list grows from escalations that should have happened; a later ADR may read the names from the bot's config schema instead.
- An unreadable triage escalates; an unreadable review counts as a rejection. Neither crashes the run.
