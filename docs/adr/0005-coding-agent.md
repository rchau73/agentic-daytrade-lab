# 0005. Which agent writes the code

- Status: Proposed
- Date: 2026-12-16

## Context

The orchestrator (ADR 0003) plans; the next step is an agent that edits files, runs the tests and opens a pull request.
The sibling Go project uses Claude Code for this, which costs subscription usage on every ticket.
The question: can a free or local model do this work, and save that usage?

## Options

| Option | Models | Notes |
|--------|--------|-------|
| Our own LangGraph "dev" node with file and git tools | Any (ADR 0004) | Most control and the best portfolio evidence; the most work |
| [Aider](https://aider.chat) | Any, including Ollama, Groq and Gemini (via LiteLLM) | Open source, git-native (a commit per change), scriptable from Python or the CLI |
| [OpenHands](https://github.com/All-Hands-AI/OpenHands) | Any | Open source, runs the agent in a Docker sandbox; heavier |
| Goose, opencode, Cline, Continue | Any | Open-source agents (CLI or IDE) |
| Claude Code / Claude Agent SDK | Claude | Strongest results today; uses the paid subscription |

## Proposed decision

A hybrid, routed by difficulty:
- the orchestrator's light work (triage, summaries, CI log reading, review checklists) runs on Ollama and never touches the subscription;
- code changes go to Aider driven by the heavy tier (Groq → Gemini → Ollama);
- after `max_attempts` failures the orchestrator escalates — first to a person, and optionally to Claude Code as a "premium" tier, opt-in per run.

## Consequences

- Most tokens of the SDLC (triage, reading, summarising, reviewing) move off the subscription.
- Local 7–14B models on 16 GB will not match a frontier model on multi-file changes; the retry-then-escalate graph is what makes them usable, and the traces will show the success rate per tier.
- To decide: run the same ten real issues through each option and record pass rate, attempts and cost before accepting this ADR.
