# Engineering guides

How code is written, tested and shipped in this repository.

**Who they are for:** the AI coding agents (Aider on Ollama, Groq or Gemini; any LangChain or LangGraph agent; Claude Code) and the people who review their pull requests.
Read them as a junior developer would: every rule has a reason and a real example from this repository, a file path and a snippet, the right way and the wrong way.

**Why they exist:** the owner wants the LangGraph workflow (`src/agentic_daytrade_lab/orchestrator/`) to write code again with free and local models.
Those models forget things.
These guides, and the checklist above all, are what they must not forget.

## The order to read

| # | Guide | Read it when | Time |
|---|---|---|---|
| 0 | [for-ai-agents.md](for-ai-agents.md) | Always, first: how to work here, the repository's patterns, worktrees, when to stop | 8 min |
| 1 | [architecture.md](architecture.md) | Before any change in `src/` | 10 min |
| 2 | [code-guide.md](code-guide.md) | Before writing Python or TypeScript | 10 min |
| 3 | [testing.md](testing.md) | Before writing or changing a test | 8 min |
| 4 | [performance-and-reliability.md](performance-and-reliability.md) | Anything in the bot, a recorder or a store | 8 min |
| 5 | [security.md](security.md) | Anything with keys, HTTP, the monitor or an outside service | 5 min |
| 6 | [observability.md](observability.md) | Any new behaviour: how will we know it ran? | 5 min |
| 7 | [checklist.md](checklist.md) | At the end: fill it in the pull request body | 3 min |

A small local model with a short context reads only the **compact checklist** at the top of [checklist.md](checklist.md).
The coding step sends it in every brief (`AGENT_CHECKLIST` in `src/agentic_daytrade_lab/orchestrator/coding.py`).

Related reading, already in the repository:
- [docs/process.md](../process.md): who does what, what waits for the owner, deploys;
- [docs/adr/](../adr/README.md): the architecture decisions 0001–0010, especially 0003 (LangGraph), 0004 (providers), 0005 (the coding agent), 0006 (rules before model judgement) and 0008 (the monitor and its generated schema);
- [docs/diagrams/](../diagrams/README.md): the system design and the state diagrams.

## The "never do" list

One page, in one place: [AGENTS.md](../../AGENTS.md), "Never do". Breaking any of these stops the pull request.
The compact checklist repeats the most important ones because it is the prompt a small model gets.
