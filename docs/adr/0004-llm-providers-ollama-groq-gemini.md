# 0004. Free LLMs: local Ollama, Groq and Gemini free tiers, routed by tier

- Status: Accepted; superseded in part by [0011](0011-free-tier-providers-only.md) (Groq)
- Date: 2026-12-16

> **2026-12-31:** Groq was removed ([ADR 0011](0011-free-tier-providers-only.md)): its free tier now asks for a paid plan.
> The tiers today are light `ollama` and heavy `gemini → ollama`. The text below is the decision as it was taken.

## Context

The project must run on free accounts and free libraries, on a MacBook Pro M1 Pro with 16 GB of memory.
The orchestrator makes two kinds of calls:
- **light** — triage, labels, summaries of logs and diffs: many short calls, where privacy and zero cost matter more than raw quality;
- **heavy** — plans, code, conflict resolution: fewer calls, where quality decides whether the work succeeds.

Free-tier limits and model names change often; the figures below were checked when writing and must be rechecked before relying on them.

## Options

| | Ollama (local) | Groq (free tier) | Google Gemini API (free tier) | Paid frontier API (e.g. Claude) |
|---|---|---|---|---|
| Cost | Free; electricity | Free within rate limits | Free within rate limits | Per token / subscription |
| Models | Open weights: Qwen2.5-Coder, Llama 3.x, Mistral/Devstral, gpt-oss… | Hosted open weights (Llama 3.3 70B, gpt-oss, Qwen…) | Gemini Flash / Flash-Lite (Pro is limited or paid) | Frontier models |
| Quality for code | 7–14B models on 16 GB: good at triage and summaries, weak at multi-file changes | 70B-class: good | Good; very long context (whole files, long logs) | Best |
| Speed | Roughly 20–40 tokens/s for a 7–8B model on an M1 Pro; slower for 14B | Very fast (LPU hardware) | Fast | Fast |
| Limits | Your RAM: ~14B Q4 is the practical ceiling on 16 GB alongside an IDE | Requests per minute and tokens per minute/day per model; a large prompt hits them quickly | Requests per minute and per day per model | Budget |
| Privacy | Nothing leaves the machine | Prompts go to Groq | Free-tier prompts may be used by Google to improve its products | Per provider terms |
| Availability | Offline; no account | Account + key; free tier can change | Account + key; free tier can change and is not available in every region | Paid account |
| Tool calling / JSON | Depends on the model; small models often wrap JSON in prose | Supported | Supported, with native structured output | Strong |

## Decision

Route by tier, each tier an ordered list of providers, the first configured one answering and the others as fallbacks (`Runnable.with_fallbacks`, `agentic_daytrade_lab/llm.py`):
- light: `ollama → groq`
- heavy: `groq → gemini → ollama`

A cloud provider without a key is left out, so the project runs with Ollama alone and no account at all.
The orders are settings (`ADL_LIGHT_PROVIDERS`, `ADL_HEAVY_PROVIDERS`), not code.
Model replies are parsed defensively (JSON inside prose or fences is accepted; anything else is a failed attempt with feedback; ADR 0003), because small local models are the least reliable at strict formats.

## Consequences

- **Zero cost, and it works offline**, at the price of quality on the heavy tier when only Ollama is available: expect more retries and more escalations to a person.
- **No single vendor:** Groq's or Google's free tier changing or rate-limiting moves the work to the next provider instead of stopping it.
- **Privacy:** only this public repository's code and issues are sent to cloud providers; secrets never are (the `.env` is ignored, and prompts are built from issues and diffs only).
  Gemini's free tier may train on prompts, which is acceptable for public code and not for anything private.
- **Rate limits shape the design:** the heavy tier is called once per plan attempt, not per line, and long logs are summarised on the light tier first.
- **Measured, not assumed:** traces (Langfuse, a later ADR) will record which provider answered, latency, tokens and whether the answer passed, so the routing can be tuned on data.

## Alternatives kept in reserve

- Other free hosted tiers usable through the same LangChain interface: OpenRouter's free models, Cerebras, Mistral's free tier, GitHub Models (free for prototyping with a GitHub account), Hugging Face Inference credits.
- Other local runtimes: LM Studio and llama.cpp (both serve an OpenAI-compatible API on a Mac).
- A paid frontier model as an opt-in "premium" heavy tier for work the free models fail (ADR 0005).
