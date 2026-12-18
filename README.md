# agentic-daytrade-lab

[![ci](https://github.com/rchau73/agentic-daytrade-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/rchau73/agentic-daytrade-lab/actions/workflows/ci.yml)

An **agentic AI SDLC** — LangGraph agents that triage, plan, review and escalate — building a **rules-and-evidence crypto day-trading system** for Deribit, whose parameters are learned from data (**PyTorch**, **MLflow**) and improved by an agent loop grounded in **RAG** over its own trade journal.

> Status: **orchestrator milestone 1 + product requirements.** The trading system is specified in [docs/product/PRD.md](docs/product/PRD.md); the agents build it story by story.

## The trading system (PRD v3)

- Trades the **0DTE options put/call wall ranges**: wall to wall in positive gamma, conservative on buys in negative gamma.
- Decides on **5-minute** candle closes, enters on **30-second** candles in up to five tranches, every tranche confirmed by **order flow**; exits in five steps, the last a trailing runner.
- Three tiers of rules: a **constitution** that never breaks (day budget, loss limits, out of macro releases, a daily close for the books but not the positions), the owner's **playbook**, and **parameters** that models calibrate and an agent loop improves — champion vs challenger, the owner approving.

## The agentic SDLC

```mermaid
flowchart LR
    E[GitHub event] --> R{kind}
    R -- issue opened --> T[Triage<br/>light tier]
    R -- CI failed / merge conflict --> G
    T --> G[Policy gate<br/>rules, no model]
    G -- trading parameter / policy --> H[Escalate to a person<br/>interrupt]
    G --> P[Plan<br/>heavy tier]
    P -- valid & confident --> V[Review<br/>rules, then light tier]
    P -- bad answer --> P
    V -- approved --> D[Done]
    V -- rejected, with reasons --> P
    V -- defers to people --> H
    P -- out of attempts --> H
    H -- answer --> D
```

- **Free LLMs routed by tier** ([ADR 0004](docs/adr/0004-llm-providers-ollama-groq-gemini.md)): local Ollama for frequent light work, Groq and Gemini free tiers for heavy work, with fallbacks.
- **Two kinds of retry** and **human-in-the-loop** pauses with durable SQLite checkpoints ([ADR 0003](docs/adr/0003-langgraph-for-orchestration.md)).
- **Rules before model judgement** ([ADR 0006](docs/adr/0006-rules-before-model-judgement.md)): a change to a trading parameter goes to a person, whatever a model's confidence.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
brew install ollama && ollama serve &
ollama pull qwen2.5-coder:7b
cp .env.example .env            # optional: free GROQ_API_KEY / GOOGLE_API_KEY

.venv/bin/adl-orchestrate examples/issue_opened.json         # a bug: triaged, planned, reviewed
.venv/bin/adl-orchestrate examples/rule_change.json          # pauses if the plan changes a stop-loss rule
.venv/bin/adl-orchestrate examples/merge_conflict.json        # pauses: a trading parameter
.venv/bin/adl-orchestrate examples/merge_conflict.json --answer "keep 2.0"
.venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/mypy src

# Free developer agents (E7, #31): the top 2 Ready stories, planned by the orchestrator and
# coded by Aider on Groq → Gemini → Ollama; needs Aider (https://aider.chat/docs/install.html)
.venv/bin/adl-develop --dry-run            # what would start
.venv/bin/adl-develop --parallel 2         # build the top 2 Ready cards, once
.venv/bin/adl-develop --watch 30           # keep 2 slots busy, checking every 30 minutes

# Data platform (E1): 30-second candles from Deribit trades, public data, no key
.venv/bin/adl-candles backfill --start 2026-12-16 --end 2026-12-17   # Parquet under data/
.venv/bin/adl-candles check --hours 6      # our 5 m (from 30 s) vs Deribit's own candles
.venv/bin/adl-candles record               # live, from the trades WebSocket
.venv/bin/adl-candles retain               # daily: roll old candles up, raw flow kept 5 days
.venv/bin/adl-flow record                  # flow every second for ADL_ASSET: trades + DOM, raw too
.venv/bin/adl-flow age                     # age of the last flow row (C10 allows at most 1 s)

# RAG corpus (E6, #22): the PRD, ADRs and decisions, answered with citations (ADR 0009)
.venv/bin/pip install -e ".[dev,rag,rag-embed]"   # + rag-eval for Ragas
.venv/bin/adl-rag index                    # local embeddings into Qdrant under data/rag/
.venv/bin/adl-rag ask "what happens at 00:00 UTC to open positions?"
.venv/bin/adl-rag serve                    # POST /ask, POST /reindex on 127.0.0.1:8000
.venv/bin/adl-rag eval [--ragas]           # golden-set hit rate (+ Ragas, judged by the light tier)
.venv/bin/pytest -m embeddings             # opt-in: hit rate on the real model (cached, offline)
.venv/bin/pytest -m ragas                  # opt-in: Ragas, needs Ollama or a key; never in CI
```

## Agent skills

The repository ships its own [Claude Code skills](.claude/skills/), so any agent session opened here works with the same roles and rules:

| Skill | Role |
|---|---|
| [product-manager](.claude/skills/product-manager/SKILL.md) | Owns the PRD, records the owner's decisions, writes buildable stories under their epics |
| [daytrade-specialist](.claude/skills/daytrade-specialist/SKILL.md) | The trading brain: turns the owner's method into hypotheses, research requests and verdicts, and keeps the three tiers of rules straight |
| [ux-designer](.claude/skills/ux-designer/SKILL.md) | Designs the monitor: prototypes for the owner's approval, then handoff specs |

## Documentation

- [How the agents work](docs/process.md): who does what, what waits for the owner, the board.
- [Product requirements](docs/product/PRD.md) and [decisions](docs/product/decisions/)
- [Architecture decision records](docs/adr/README.md)
- [Diagrams](docs/diagrams/README.md): the system design and a state diagram per main workflow, as Mermaid with high-resolution PNG and SVG, checked in CI against their sources and the code

## Tech stack

Python 3.12 · LangGraph · LangChain · Ollama · Groq · Gemini · Pydantic · DuckDB · sentence-transformers · Qdrant · Ragas · FastAPI · pytest · ruff · mypy · GitHub Actions — planned: NautilusTrader · PyTorch models · MLflow · Evidently · Prefect · Langfuse · MCP

## License

MIT
