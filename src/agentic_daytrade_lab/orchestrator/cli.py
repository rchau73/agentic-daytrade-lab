"""Run the orchestrator on one event file: `adl-orchestrate examples/issue_opened.json`.

State is checkpointed in SQLite, so a run paused for a person survives a restart:
run again with the same --thread and the answer.
Running an event again starts a new run (`<kind>-<number>-2`, `-3`…): a finished run's state
(its outcome, attempts and log) never carries into the next one.
"""

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import build_models
from agentic_daytrade_lab.orchestrator.budget import Budget, BudgetExceeded, Ledger, Meter
from agentic_daytrade_lab.orchestrator.graph import build_graph
from agentic_daytrade_lab.orchestrator.state import Plan, Review, Triage
from agentic_daytrade_lab.orchestrator.tracing import Tracing, tracing

# The state's own types, allowed back out of the checkpoint (LangGraph will block others).
SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[(cls.__module__, cls.__name__) for cls in (Triage, Plan, Review)]
)


def budget_of(settings: Settings) -> Budget:
    return Budget(
        run_tokens=settings.run_token_budget,
        day_tokens=settings.day_token_budget,
        provider_day_tokens={str(p): n for p, n in settings.provider_day_tokens.items()},
    )


def open_graph(settings: Settings, conn: sqlite3.Connection) -> tuple[Any, Meter, Tracing]:
    """The graph every entry point runs: checkpointed, metered (#32) and, when on, traced.

    The checkpoints and the token ledger share one SQLite database under `.adl/`.
    """
    meter = Meter(Ledger(conn), budget_of(settings))
    graph = build_graph(
        build_models(settings, meter),
        max_attempts=settings.max_attempts,
        checkpointer=SqliteSaver(conn, serde=SERDE),
    )
    trace = tracing(settings)
    return trace.bind(graph), meter, trace


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path, help="JSON file with the GitHub event")
    parser.add_argument("--thread", help="run id; defaults to <kind>-<number>")
    parser.add_argument("--answer", help="resume a paused run with this decision")
    parser.add_argument("--db", type=Path, default=Path(".adl/checkpoints.sqlite"))
    args = parser.parse_args(argv)

    settings = Settings()
    event = json.loads(args.event.read_text())
    base = args.thread or f"{event['kind']}-{event['number']}"
    args.db.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(args.db, check_same_thread=False) as conn:
        graph, _, trace = open_graph(settings, conn)
        thread = base if args.answer else next_thread(graph, base)
        if thread is None:
            print(f"{base} is paused for a person: answer with --thread {base} --answer '...'")
            return
        config: RunnableConfig = {"configurable": {"thread_id": thread}}
        payload: Any = Command(resume=args.answer) if args.answer else {"event": event}
        try:
            result = graph.invoke(payload, config)
        except BudgetExceeded as stop:
            print(f"stopped: token budget reached: {stop.reason}")
            return
        finally:
            trace.flush()

    if paused := result.get("__interrupt__"):
        print(json.dumps(paused[0].value, indent=2))
        print(f"\npaused: answer with --thread {thread} --answer '<decision>'")
        return
    for line in result.get("log", []):
        print(f"log: {line}")
    plan = result.get("plan")
    confidence = f" (confidence {plan.confidence:.2f})" if plan else ""
    print(f"outcome: {result.get('outcome')}{confidence}")
    for step in plan.steps if plan else []:
        print(f"  - {step}")


def next_thread(graph: Any, base: str) -> str | None:
    """The thread for a new run of this event: `base` if unused, else the next free `base-N`.

    None when the latest run is still paused for a person: answer it, don't start another.
    """
    latest, n = None, 1
    while True:
        thread = base if n == 1 else f"{base}-{n}"
        state = graph.get_state({"configurable": {"thread_id": thread}})
        if not state.values:
            return None if latest is not None and latest.next else thread
        latest, n = state, n + 1


if __name__ == "__main__":
    main()
