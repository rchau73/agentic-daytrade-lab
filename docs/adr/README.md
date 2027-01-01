# Architecture Decision Records

Each significant decision is one short file in [MADR](https://adr.github.io/madr/) form: context, options, the decision and its consequences.
A decision is never edited away: a later ADR supersedes it and both stay.

| # | Decision | Status |
|---|----------|--------|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions as ADRs | Accepted |
| [0002](0002-orchestrator-first.md) | Build the SDLC orchestrator before the trading bot | Accepted |
| [0003](0003-langgraph-for-orchestration.md) | LangGraph for agent orchestration | Accepted |
| [0004](0004-llm-providers-ollama-groq-gemini.md) | Free LLMs: local Ollama, Groq and Gemini free tiers, routed by tier | Accepted; superseded in part by 0011 (Groq) |
| [0005](0005-coding-agent.md) | Which agent writes the code | Accepted; Groq and Ollama parts superseded by 0011 |
| [0006](0006-rules-before-model-judgement.md) | Rules before model judgement: a policy gate and a plan review | Accepted |
| [0007](0007-nautilustrader-as-engine.md) | NautilusTrader for backtests; live orders through our own Deribit client | Accepted (amended 2026-12-18) |
| [0008](0008-monitor-frontend-and-stream-schema.md) | Monitor frontend (React, Vite, TypeScript, Tailwind, Lightweight Charts) and one WebSocket schema | Accepted |
| [0009](0009-rag-stack-local-embeddings-qdrant.md) | RAG stack: local embeddings, Qdrant local mode behind an interface, a fake embedder in CI | Accepted |
| [0010](0010-tradingview-webhook-for-macro-bars.md) | Macro bars from TradingView webhook alerts, through a Cloudflare tunnel | Accepted |
| [0011](0011-free-tier-providers-only.md) | Free-tier providers only: Groq removed (Ollama and Gemini free, Claude Code capped premium) | Accepted |
