# Coding chain: Gemini Flash, Flash-Lite, then Claude Code; Ollama for light work only

- **Date:** 2027-01-01
- **Decided by:** the owner
- **Epics:** E7 (agentic SDLC)
- **Tier:** none (no trading rule)

## Decision
1. **Ollama leaves the coding chain and the heavy tier.** It stays for the light tier only (triage, labels, summaries).
2. **The coding chain is Gemini Flash → Gemini Flash-Lite → Claude Code.** Claude Code, the premium step, officially takes the third slot: on by default, capped at `ADL_PREMIUM_RUNS_PER_DAY` (2) runs a day.
3. The heavy tier (plans, reviews) is Gemini Flash → Flash-Lite.
4. **No other free provider is tried.** The project's aim is to study LangChain, LangGraph, Langfuse and the other AI tools, and to prepare for interviews, not to rank free models.
5. Benchmark round 2 is closed with the two Google models, with and without the guidelines. The AI SDLC (the orchestrator on real stories) starts next.

## Options
- Keep Ollama as the last coding step: it passed none of its 5 round-2 runs, and each run held about 5 GB of the 16 GB machine and most of its CPU for 15–100 minutes.
- Try another free hosted tier (OpenRouter's free models, 50 requests a day): more time on model comparisons, which is not the goal.

## Reason (the owner's words)
"Stop running Ollama tests. It is clear it doesn't fit for coding. let's keep it only for light task."
"I think we have no more time to try out other free models. My goal is to use Langchain, Langgraph, Langfuse and other AI tools for study purposes and prepare myself for interviews. So let's stick on what we already have the two Google models and the third slot is now officially taken by Claude Code."
