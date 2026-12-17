# 0003. LangGraph for agent orchestration

- Status: Accepted
- Date: 2026-12-16

## Context

The orchestrator reacts to GitHub events (issue opened, CI failed, merge conflict) and must:
retry transient failures with backoff; retry a bad answer with feedback; stop and wait for a person when it cannot decide, for hours or days, surviving restarts; and leave a trace of every step.

## Options

| Option | Strengths | Weaknesses for this project |
|--------|-----------|-----------------------------|
| **LangGraph** | Explicit state machine; per-node `RetryPolicy`; `interrupt()` for human-in-the-loop; checkpointers (SQLite, Postgres) for durable runs; model-agnostic; LangSmith/Langfuse tracing | More code than a role-based framework; graph design is on us |
| CrewAI | Fast to start: roles, goals, tasks; popular | Control flow is implicit; retries and pauses are harder to reason about |
| Microsoft Agent Framework (AutoGen) | Conversational multi-agent patterns; strong .NET/Azure story | Agents talking freely is the opposite of the predictable flow an SDLC needs |
| PydanticAI | Typed, small, good structured output | Orchestration and durable pauses are left to us |
| Temporal | The strongest durable execution | A server to run; heavy for a single-person project |
| The current shell/Python scripts | Already working | Retries, pauses and state are hand-made in each script |

## Decision

LangGraph 1.x, with the graph as the single place where control flow lives.
Two kinds of retry stay separate: a node's `RetryPolicy` retries **transient** errors (network, provider down) with backoff;
the graph retries **bad answers** (invalid JSON, low confidence) by looping with the rejection as feedback, up to `max_attempts`, then escalates to a person through `interrupt()`.
State is checkpointed in SQLite locally (Postgres when deployed).

## Consequences

- Every path, including "give up and ask a person", is an edge that a test can drive with fake models.
- A paused run is resumed with `Command(resume=…)` on the same thread id, after any restart.
- A later ADR may add CrewAI or PydanticAI for one node, to compare them on the same task.
