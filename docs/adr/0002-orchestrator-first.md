# 0002. Build the SDLC orchestrator before the trading bot

- Status: Accepted (product amended 2026-12-17)
- Date: 2026-12-16

> **Amended 2026-12-17:** the product the orchestrator builds is now the day-trading system in `docs/product/PRD.md`, not the small strangle bot described below. The decision itself, orchestrator first, stands.

## Context

The project has two parts: a small Python options-trading bot (a distilled version of a production Go bot on Deribit, with FastAPI, a PyTorch volatility model and RAG over its journal and docs), and an agentic SDLC platform that develops it.
The Go bot is already developed by agents, through shell and Python scripts: an SME agent files issues, a PM agent triages, a Dev agent opens PRs, a Reviewer agent reviews, a gate merges.
Those scripts work but are hard to extend: retries, merge conflicts and blocked tickets are handled ad hoc, state lives in files and labels, and there is no trace of what each agent did or cost.

## Decision

Build the orchestrator first, and let it build the bot.
Every feature of the bot then starts as an issue that the orchestrator triages, plans and (from ADR 0005) implements, so the bot's history is also the orchestrator's track record.

## Consequences

- The first milestone has no trading code; it is proven on example events and on this repository's own issues.
- The bot arrives more slowly, but each piece of it is evidence that the orchestrator works.
- The orchestrator must be safe to point at its own repository: it proposes and opens pull requests, and a person (or a later, explicit gate) merges.
