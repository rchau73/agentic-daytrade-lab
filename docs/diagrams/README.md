# Diagrams

Mermaid sources (`.mmd`) rendered to high-resolution PNG (4×, for zooming) and SVG (zooms without limit).
Every change that alters a flow, a state or a component updates its diagram in the same pull request; `tests/test_diagrams.py` fails in CI when a source changed without its renders, or when the generated orchestrator graph no longer matches the code.

```bash
python scripts/diagrams.py           # regenerate and render all (needs the Mermaid CLI: npm i -g @mermaid-js/mermaid-cli)
python scripts/diagrams.py --check   # what is out of date
```

Legend for the system design: green = built, dashed = planned, blue = external, orange = the owner.

| Diagram | Shows | Code |
|---|---|---|
| [system-design.mmd](system-design.mmd) · [PNG](system-design.png) · [SVG](system-design.svg) | The whole system: agentic SDLC, trading system, research and improvement, monitor | `src/agentic_daytrade_lab/`, PRD §9 |
| [orchestrator-states.mmd](orchestrator-states.mmd) · [PNG](orchestrator-states.png) · [SVG](orchestrator-states.svg) | One orchestrator run: triage, gate, plan, review, retries, escalation and resume | `orchestrator/graph.py`, `nodes.py` |
| [orchestrator-graph.mmd](orchestrator-graph.mmd) · [PNG](orchestrator-graph.png) · [SVG](orchestrator-graph.svg) | The LangGraph graph, **generated from the code** (`graph.draw_mermaid()`) | `orchestrator/graph.py` |
| [order-constitution-states.mmd](order-constitution-states.mmd) · [PNG](order-constitution-states.png) · [SVG](order-constitution-states.svg) | An order through the constitution C1–C11, and the close-all check | `trading/constitution.py` |
| [trade-lifecycle-states.mmd](trade-lifecycle-states.mmd) · [PNG](trade-lifecycle-states.png) · [SVG](trade-lifecycle-states.svg) | One trade: decision, building in slices, 5-step exits with re-entries and the runner, stops and close-all (decision #21, building #107, exits #108 on touch #130 and the live loop #109 built; re-entries planned, E4) | PRD §9 E4 |

## System design

![System design](system-design.png)

## Orchestrator run

![Orchestrator states](orchestrator-states.png)

## An order through the constitution

![Order through the constitution](order-constitution-states.png)

## Trade lifecycle

![Trade lifecycle](trade-lifecycle-states.png)
