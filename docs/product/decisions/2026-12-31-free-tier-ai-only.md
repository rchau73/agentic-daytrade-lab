# Free-tier AI only: Groq removed; Langfuse on its Cloud free tier

- **Date:** 2026-12-31
- **Decided by:** the owner
- **Epics:** E7 (agentic SDLC)
- **Tier:** none (no trading rule)

## Decision
1. The project's AI (the orchestrator, the coding agents, the RAG corpus and the analyst) runs on **free tiers only**: Ollama (local) and Gemini's free tier. Claude Code stays as the capped premium step (off unless enabled) and as the coding benchmark's reference.
2. **Groq is removed** from the solution (PR #436, ADR 0011).
3. The agents' traces go to **Langfuse Cloud's free tier**, not a self-hosted Langfuse.

## Options
- Keep Groq: its free tier now sends us to buy a plan, so it doesn't meet the free-tier goal. Round 1 of the benchmark (2026-12-18) had it passing 1 of 10 issues.
- Self-host Langfuse: no prompt leaves the machine, but it adds about six containers and several GB of memory on the machine that runs the bot.

## Reason (the owner's words)
"Também remova a Groq da solução. Não funciona no modelo free. Ele está direcionando para o site deles pedindo para comprar um plano. A ideia é fazer AI com tier free."
In English: "Also remove Groq from the solution. It doesn't work on the free model: it redirects to their site asking to buy a plan. The idea is to do AI on the free tier."
