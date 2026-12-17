"""Run the orchestrator on one event file: `atl-orchestrate examples/issue_opened.json`.

State is checkpointed in SQLite, so a run paused for a person survives a restart:
run again with the same --thread and the answer.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import build_models
from agentic_daytrade_lab.orchestrator.graph import build_graph


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path, help="JSON file with the GitHub event")
    parser.add_argument("--thread", help="run id; defaults to <kind>-<number>")
    parser.add_argument("--answer", help="resume a paused run with this decision")
    parser.add_argument("--db", type=Path, default=Path(".atl/checkpoints.sqlite"))
    args = parser.parse_args(argv)

    settings = Settings()
    event = json.loads(args.event.read_text())
    thread = args.thread or f"{event['kind']}-{event['number']}"
    config: RunnableConfig = {"configurable": {"thread_id": thread}}
    args.db.parent.mkdir(parents=True, exist_ok=True)

    with SqliteSaver.from_conn_string(str(args.db)) as saver:
        graph = build_graph(
            build_models(settings), max_attempts=settings.max_attempts, checkpointer=saver
        )
        payload: Any = Command(resume=args.answer) if args.answer else {"event": event}
        result = graph.invoke(payload, config)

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


if __name__ == "__main__":
    main()
