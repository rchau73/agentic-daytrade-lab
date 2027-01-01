# 0011. Free-tier providers only: Groq removed

- Status: Accepted
- Date: 2026-12-31
- Supersedes in part: [0004](0004-llm-providers-ollama-groq-gemini.md) (Groq as a provider) and the Groq parts of [0005](0005-coding-agent.md)

## Context

ADR 0004 routed the orchestrator's calls across three free providers: local Ollama, and the Groq and Gemini free tiers.
ADR 0005 had Aider code on the same providers, and its benchmark (`adl-bench`) ran `aider-groq` as one of the free options.

Two things changed:
- **Round 1 of the benchmark** (18 Dec 2026, ten closed issues) had `aider-groq` passing **1 of 10**, and that one failed the merged PR's reference tests.
  Groq's free tier caps a minute at 8,000 tokens, which forced a smaller repo map and a shorter checklist, and still cut runs short.
- **Groq's free tier now asks for a paid plan:** a call sends us to Groq's site to buy one.

The owner, 2026-12-31 (translated from Portuguese):

> "Also remove Groq from the solution. It does not work on the free plan: it sends us to their site to buy a plan. The idea is to do AI on free tiers."

> **2027-01-01, amended:** Ollama left the coding chain and the heavy tier: light work only.
> Aider codes on Gemini Flash, then Flash-Lite, then Claude Code (the premium step, on by default, capped at `ADL_PREMIUM_RUNS_PER_DAY`).
> The heavy tier is `gemini → gemini-lite`. See "Amendment, 2027-01-01" below.

## Decision

The project's AI runs on free tiers only:
- **Ollama**, local: the light tier, and the heavy tier's last resort;
- **Gemini's free tier**: the heavy tier first, and Aider's first coding models (`gemini-flash-latest`, then `gemini-flash-lite-latest`).

The tiers (`agentic_daytrade_lab/llm.py`, settings `ADL_LIGHT_PROVIDERS`, `ADL_HEAVY_PROVIDERS`):
- light: `ollama` (was `ollama → groq`);
- heavy: `gemini → ollama` (was `groq → gemini → ollama`).

Aider's coding order (`orchestrator/develop.py`): `gemini → gemini-lite → ollama` (was `gemini → gemini-lite → groq → ollama`).

**Claude Code** stays as the capped premium step (ADR 0005): reached only when every free model has failed, the owner has turned it on (`ADL_PREMIUM_ENABLED`) and today's cap (`ADL_PREMIUM_RUNS_PER_DAY`) is not used up.
It is also the benchmark's reference (`adl-bench --option claude-code`, only when named).

Removed with Groq: the `GROQ_API_KEY` and `ADL_GROQ_MODEL` settings, the `langchain-groq` dependency, Groq's default daily token quota (`ADL_PROVIDER_DAY_TOKENS` is now empty by default), Aider's smaller repo map for Groq, and the benchmark's `aider-groq` option.
An old `.env` that still names `groq` in a provider list or quota loses it with a warning, instead of failing every command that reads the settings.

## Consequences

- **No paid provider is reachable without the owner's switch:** the free chain is Ollama and Gemini, and Claude Code needs `ADL_PREMIUM_ENABLED`.
- **Less redundancy:** the light tier has no cloud fallback by default, and the heavy tier one cloud provider.
  When Ollama is down the light work fails (the weekly analyst report falls back to statistics only); with no Google key the heavy tier is Ollama alone, as before.
  Adding `gemini` to `ADL_LIGHT_PROVIDERS` is a setting, not code, if the light tier needs a fallback; it spends Gemini's small free daily quota.
- **The benchmark keeps its history:** `adl-bench` still reads round 1's `aider-groq` rows from `runs.jsonl` and shows them in `results.md` as "aider-groq (removed 2026-12-31)"; `--option aider-groq` is refused with that reason.
- **Another free hosted tier** (ADR 0004's reserve list: OpenRouter's free models, Cerebras, Mistral, GitHub Models) can be added the same way, after a benchmark round shows it works on the free plan.

## Amendment, 2027-01-01: Ollama does light work only

**Why.** Benchmark round 2 (#425), with the engineering guidelines: the local `qwen2.5-coder:7b` passed none of its 5 runs (mypy and ruff errors, or no file changed), and each run held about 5 GB of the machine's 16 GB and most of its CPU for 15–100 minutes. Flash-Lite passed 6 of 10 in 1–6 minutes a run. The owner (translated from Portuguese): "It is clear it doesn't fit for coding. Let's keep it only for light tasks", and the third slot "is now officially taken by Claude Code". No other free provider is tried: the project's aim is to study LangChain, LangGraph and Langfuse, not to rank free models.

**The chain now:**
- light: `ollama` (unchanged);
- heavy: `gemini → gemini-lite` (was `gemini → ollama`). `gemini-lite` is a provider of its own (Flash-Lite, `ADL_GEMINI_LITE_MODEL`), with its own, larger free daily quota;
- Aider's coding order: `gemini → gemini-lite` (was `gemini → gemini-lite → ollama`), then **Claude Code**, the premium step: on by default (`ADL_PREMIUM_ENABLED`, was off), at most `ADL_PREMIUM_RUNS_PER_DAY` (2) runs a UTC day.

**Consequences.**
- **One vendor for the free steps:** Google. A Google outage or a used-up quota sends the card to Claude Code, or, past its cap, to Blocked.
- **The Claude subscription is spent without a switch**, within the daily cap; `ADL_PREMIUM_ENABLED=false` turns it off.
- **With no Google key** there is no free coder: the card goes straight to the premium step.
- **The benchmark keeps Ollama's history:** `aider-ollama` is no longer a default option, and still runs when named.
